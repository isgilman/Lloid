#!/usr/bin/env python3
"""Correct and fill in bottle details, from a checked list of changes.

    python3 tools/fix_bottle_details.py            show what would change, change nothing
    python3 tools/fix_bottle_details.py --apply    back up, then correct
    python3 tools/fix_bottle_details.py --undo FOLDER   put back what one run changed
    --list NAME.json   use another list in tools/ (bottle_details.json is the first audit,
                       bottle_answers.json is Ian's answers to what it left open,
                       bottle_labels.json comes from approved US labels at ttbonline.gov,
                       bottle_deep_dive.json has every bottle's facts in one format)

A value changes only if the shelf still holds the old one, so anything edited
since the check is left alone. Stock, Use, tasting notes, flavor tags and rankings
are never edited. A list may also rename a bottle or merge a duplicate (`renames`,
`merges`); notes, tags, tastings and rankings then follow the bottle. `facts` rewrites
the production notes as "Label: value" lines and keeps Ian's own remarks word for word.
The repo is public, so a list names those remarks by position and never quotes them. Run it on the Mac, where the live data is.
"""
import argparse, csv, hashlib, json, os, sqlite3, sys, tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = {'Style', 'Country', 'Region', 'Age', 'ABV', 'Producer'}


def write(path, fn, **kw):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f'.{path.name}.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', **kw) as f:
            fn(f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def dump(path, data):
    write(path, lambda f: json.dump(data, f, indent=2, ensure_ascii=False))


def backup_db(conn, target):
    copy = sqlite3.connect(target)
    with copy:
        conn.backup(copy)
    copy.close()


def close(conn):
    """The server keeps its own connection open, so leave no WAL behind."""
    conn.commit()
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    conn.commit()
    conn.close()


# Every table that names a bottle, and the columns that do. Newer ones may not exist yet.
NAMED = {'bottle_notes': ['bottle_name'], 'league_members': ['bottle_name'],
         'elo_matches': ['bottle_a', 'bottle_b', 'winner'], 'bottle_barcodes': ['bottle_name'],
         'tastings': ['bottle_name'], 'rankings': ['bottle_name'], 'tried_bottles': ['name']}


def named_rows(conn, names):
    """{table: rows that mention one of these bottles}, to compare and to restore."""
    out = {}
    for table, cols in NAMED.items():
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            marks = ','.join('?' * len(names))
            rows = conn.execute(f"SELECT * FROM {table} WHERE " + ' OR '.join(f'{c} IN ({marks})' for c in cols),
                                list(names) * len(cols)).fetchall()
            out[table] = sorted((list(r) for r in rows), key=repr)
    return out


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def with_facts(text, c):
    """The notes as fact lines, a blank line, then the kept parts of the old text."""
    parts = text.split(' | ')
    return '\n\n'.join(t for t in ('\n'.join(c['facts']), '\n'.join(parts[i] for i in c['keep'])) if t)


def rename(conn, tables, old, new):
    for table in tables:
        for col in NAMED[table]:
            conn.execute(f'UPDATE {table} SET {col}=? WHERE {col}=?', (new, old))


def merge(conn, tables, keep, gone, note, tried=False):
    """Fold `gone` into `keep`. Nothing Ian wrote is dropped: differing notes are joined."""
    cols = ['in_stock', 'nose', 'palate', 'finish', 'flavor_tags', 'spirit_details']
    get = lambda n: conn.execute(f"SELECT {','.join(cols)} FROM bottle_notes WHERE bottle_name=?", (n,)).fetchone()
    a, b = get(keep), get(gone)
    if a and b:
        texts = [' | '.join(dict.fromkeys(t for t in (a[i], b[i]) if t)) for i in (1, 2, 3)]
        tags = list(dict.fromkeys(json.loads(a[4] or '[]') + json.loads(b[4] or '[]')))
        details = json.loads(a[5] or '{}')
        details['notes'] = ' | '.join(t for t in (details.get('notes'), note) if t)
        conn.execute('UPDATE bottle_notes SET in_stock=?, nose=?, palate=?, finish=?, flavor_tags=?, spirit_details=? '
                     'WHERE bottle_name=?', (max(a[0], b[0]), *texts, json.dumps(tags, ensure_ascii=False),
                                             json.dumps(details, ensure_ascii=False), keep))
        conn.execute('DELETE FROM bottle_notes WHERE bottle_name=?', (gone,))
    faced = lambda n: conn.execute('SELECT COUNT(*) FROM elo_matches WHERE ? IN (bottle_a, bottle_b)', (n,)).fetchone()[0]
    better = tried and faced(gone) > faced(keep)
    # In a ranking that has both, the better-tested score stays (as in the app's own merge).
    for league, n in conn.execute('SELECT league_id, match_count FROM league_members WHERE bottle_name=?', (gone,)).fetchall():
        kept = conn.execute('SELECT match_count FROM league_members WHERE league_id=? AND bottle_name=?', (league, keep)).fetchone()
        if kept:
            conn.execute('DELETE FROM league_members WHERE league_id=? AND bottle_name=?', (league, gone if kept[0] >= n else keep))
    if 'tried_bottles' in tables:
        conn.execute('DELETE FROM tried_bottles WHERE name=?', (gone,))
    if 'rankings' in tables and conn.execute('SELECT COUNT(*) FROM rankings WHERE bottle_name IN (?,?)', (keep, gone)).fetchone()[0] == 2:
        conn.execute('DELETE FROM rankings WHERE bottle_name=?', (keep if better else gone,))
    rename(conn, tables, gone, keep)
    conn.execute('DELETE FROM elo_matches WHERE bottle_a = bottle_b')


def reverse(ch):
    """The same list with old and new swapped, for --undo."""
    d = ch['distilleries']
    return {**{k: [{**c, 'old': c['new'], 'new': c['old']} for c in ch[k]] for k in ('csv', 'details', 'notes')},
            'distilleries': {'edit': [{**c, 'old': c['new'], 'new': c['old']} for c in d['edit']],
                             'add': [], 'remove': d['add']},
            'restore': ch.get('moved'), 'drop': ch.get('created', [])}


def run(data, changes, apply):
    shelf, places, db = data / 'bar_inventory.csv', data / 'distilleries.json', data / 'lloid.db'
    done = {'csv': [], 'details': [], 'notes': [], 'distilleries': {'edit': [], 'add': [], 'remove': []}}
    left = []

    with open(shelf, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows, columns = list(reader), reader.fieldnames
    restore = changes.get('restore')
    if restore:                             # undo: names first, since the field changes go by the old ones
        for r in restore['renames']:
            for row in rows:
                if row['Name'] == r['new']:
                    row['Name'] = r['old']
        for m in (m for m in restore['merges'] if 'row' in m):
            rows.insert(min(m['at'], len(rows)), m['row'])
    # On a later run the bottles already have their new names.
    here = {r['Name'] for r in rows}
    now = {r['old']: r['new'] for r in changes.get('renames', []) if r['old'] not in here and r['new'] in here}
    changes = {**changes, **{k: [{**c, 'bottle': now.get(c['bottle'], c['bottle'])} for c in changes[k]]
                             for k in ('csv', 'details', 'notes', 'facts') if k in changes}}
    for c in changes['csv']:
        same = [r for r in rows if r['Name'] == c['bottle']]
        if c['field'] not in FIELDS:
            sys.exit(f"Refusing to change {c['field']}")
        if len(same) == 1 and (same[0][c['field']] or '') == c['old']:
            same[0][c['field']] = c['new']
            done['csv'].append(c)
        else:
            left.append((c['bottle'], c['field'], c['new'], bool(same) and same[0][c['field']] == c['new']))

    book = json.loads(places.read_text(encoding='utf-8'))
    entries = book['distilleries']
    for c in changes['distilleries']['edit']:
        for d in entries:
            if d['id'] == c['id']:
                if (d.get(c['field']) or '') == (c['old'] or ''):
                    d[c['field']] = c['new']
                    done['distilleries']['edit'].append(c)
                else:
                    left.append((d['name'], c['field'], c['new'], d.get(c['field']) == c['new']))
    for new in changes['distilleries']['add']:
        if new['id'] in {d['id'] for d in entries}:
            left.append((new['name'], 'new distillery', '', True))
        else:
            entries.append(new)
            done['distilleries']['add'].append(new)
    for gone in changes['distilleries'].get('remove', []):
        if gone in entries:
            entries.remove(gone)
            done['distilleries']['remove'].append(gone)

    conn = sqlite3.connect(db, timeout=20, isolation_level=None)
    try:
        conn.execute('BEGIN IMMEDIATE')     # a preview is rolled back
        if restore:
            if named_rows(conn, restore['names']) != restore['after']:
                conn.rollback()
                sys.exit('Some renamed or merged bottles were tasted, ranked or edited since, so nothing was undone. '
                         'The full backup is in the folder you named.')
            for table, cols in NAMED.items():
                if table in restore['after']:
                    marks = ','.join('?' * len(restore['names']))
                    conn.execute(f'DELETE FROM {table} WHERE ' + ' OR '.join(f'{c} IN ({marks})' for c in cols),
                                 restore['names'] * len(cols))
                    for row in restore['before'][table]:
                        conn.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)
        notes = {}
        shelf_now, created = {r['Name'] for r in rows}, []
        for name in {c['bottle'] for k in ('details', 'notes', 'facts') for c in changes.get(k, [])}:
            row = conn.execute('SELECT spirit_details FROM bottle_notes WHERE bottle_name=?', (name,)).fetchone()
            if row:
                notes[name] = json.loads(row[0] or '{}')
            elif name in shelf_now:             # a shelf bottle without notes yet; the app treats it as in stock
                notes[name] = {}
                created.append(name)
        touched = set()
        for c in changes['details']:
            held = notes.get(c['bottle'])
            if held is None or (held.get(c['key']) or None) != (c['old'] or None):
                left.append((c['bottle'], c['key'], c['new'], held is not None and held.get(c['key']) == c['new']))
                continue
            if c['new'] is None:
                held.pop(c['key'], None)
            else:
                held[c['key']] = c['new']
            touched.add(c['bottle'])
            done['details'].append(c)
        for c in changes.get('facts', []):
            text = (notes.get(c['bottle']) or {}).get('notes') or ''
            if c['bottle'] not in notes or fingerprint(text) != c['old']:
                left.append((c['bottle'], 'notes', '', text.startswith('\n'.join(c['facts']) or '\0')))
                continue
            new = with_facts(text, c)
            notes[c['bottle']]['notes'] = new
            touched.add(c['bottle'])
            done['details'].append({'bottle': c['bottle'], 'key': 'notes', 'old': text or None, 'new': new or None})
        for c in changes['notes']:
            text = (notes.get(c['bottle']) or {}).get('notes') or ''
            if not c['old'] and c['bottle'] in notes and c['new'] not in text:      # add a line
                c = {**c, 'new': (' | ' if text else '') + c['new']}
                notes[c['bottle']]['notes'] = text + c['new']
                touched.add(c['bottle'])
                done['notes'].append(c)
                continue
            if not c['old'] or text.count(c['old']) != 1:
                left.append((c['bottle'], 'notes', c['new'], c['new'] in text))
                continue
            notes[c['bottle']]['notes'] = text.replace(c['old'], c['new'])
            if not notes[c['bottle']]['notes']:
                del notes[c['bottle']]['notes']
            touched.add(c['bottle'])
            done['notes'].append(c)

        moves = {'renames': [], 'merges': []}
        shelf_names = [r['Name'] for r in rows]
        for r in changes.get('renames', []):
            if shelf_names.count(r['old']) == 1 and r['new'] not in shelf_names:
                moves['renames'].append(r)
            else:
                left.append((r['old'], 'name', r['new'], r['new'] in shelf_names and r['old'] not in shelf_names))
        for m in changes.get('merges', []):
            if shelf_names.count(m['keep']) == 1 and shelf_names.count(m['gone']) == 1:
                moves['merges'].append(m)
            elif (shelf_names.count(m['keep']) == 1 and m['gone'] not in shelf_names
                  and conn.execute("SELECT 1 FROM sqlite_master WHERE name='tried_bottles'").fetchone()
                  and conn.execute('SELECT 1 FROM tried_bottles WHERE name=?', (m['gone'],)).fetchone()):
                moves['merges'].append({**m, 'tried': True})        # tasted or ranked, never on the shelf
            else:
                left.append((m['gone'], 'merge', m['keep'], m['keep'] in shelf_names and m['gone'] not in shelf_names))

        folder = None
        total = sum(len(done[k]) for k in ('csv', 'details', 'notes')) + sum(map(len, done['distilleries'].values()))
        total += len(moves['renames']) + len(moves['merges']) + (len(restore['renames']) + len(restore['merges']) if restore else 0)
        if apply and total:
            folder = data / f'bottle-details-{datetime.now():%Y%m%d-%H%M%S-%f}.backup'   # git ignores Data/*.backup*
            folder.mkdir()
            for f in (shelf, places):
                (folder / f.name).write_bytes(f.read_bytes())
            source = sqlite3.connect(db, timeout=20)   # reads what was there before this run
            backup_db(source, folder / 'lloid.db')
            source.close()
            done['created'] = sorted(set(created) & touched)
            for name in done['created']:
                conn.execute('INSERT INTO bottle_notes (bottle_name, updated_at) VALUES (?,?)',
                             (name, datetime.now().isoformat(timespec='seconds')))
            for name in touched:
                conn.execute('UPDATE bottle_notes SET spirit_details=? WHERE bottle_name=?',
                             (json.dumps(notes[name], ensure_ascii=False), name))
            for name in changes.get('drop', []):    # undo: a row this tool added, if nothing else is in it
                conn.execute("DELETE FROM bottle_notes WHERE bottle_name=? AND in_stock=1 AND nose='' AND palate='' "
                             "AND finish='' AND flavor_tags='[]' AND spirit_details='{}'", (name,))
            if moves['renames'] or moves['merges']:
                names = sorted({r[k] for r in moves['renames'] for k in ('old', 'new')}
                               | {m[k] for m in moves['merges'] for k in ('keep', 'gone')})
                before = named_rows(conn, names)
                gone = []
                for m in reversed(moves['merges']):
                    if m.get('tried'):
                        gone.insert(0, m)
                        merge(conn, before, m['keep'], m['gone'], m.get('note', ''), True)
                        continue
                    at = [r['Name'] for r in rows].index(m['gone'])
                    gone.insert(0, {**m, 'at': at, 'row': rows.pop(at)})
                    merge(conn, before, m['keep'], m['gone'], m.get('note', ''))
                for r in moves['renames']:
                    next(x for x in rows if x['Name'] == r['old'])['Name'] = r['new']
                    rename(conn, before, r['old'], r['new'])
                done['moved'] = {'names': names, 'before': before, 'after': named_rows(conn, names),
                                 'renames': moves['renames'], 'merges': gone}
            dump(folder / 'changes.json', done)

            def rows_out(f):
                w = csv.DictWriter(f, fieldnames=columns)
                w.writeheader()
                w.writerows(rows)
            write(shelf, rows_out, newline='')
            dump(places, book)
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        conn.close()
        raise
    if apply:
        close(conn)
    else:
        conn.rollback()
        conn.close()
    done.update(moves)
    return done, left, total, folder


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--apply', action='store_true')
    p.add_argument('--undo', metavar='FOLDER')
    p.add_argument('--list', default='bottle_details.json')
    p.add_argument('--data', default=str(HERE.parent / 'Data'))
    a = p.parse_args()
    data = Path(a.data)
    if a.undo:
        changes = reverse(json.loads((Path(a.undo) / 'changes.json').read_text(encoding='utf-8')))
    else:
        changes = json.loads((HERE / a.list).read_text(encoding='utf-8'))
    apply = a.apply or bool(a.undo)
    done, left, total, folder = run(data, changes, apply)
    for c in done['csv']:
        print(f"{c['bottle']}: {c['field']} {c['old'] or '(blank)'} -> {c['new'] or '(blank)'}")
    for c in done['details']:
        print(f"{c['bottle']}: {c['key'].replace('_', ' ')} updated")
    for c in done['notes']:
        print(f"{c['bottle']}: a fact in the notes corrected")
    for r in done['renames']:
        print(f"Renamed: {r['old']} -> {r['new']}")
    for m in done['merges']:
        print(f"Merged: {m['gone']} -> {m['keep']}")
    already = sum(1 for x in left if x[3])
    for name, field, new, ok in left:
        if not ok:
            print(f'Left alone, edited since: {name}: {field}')
    bottles = len({c['bottle'] for k in ('csv', 'details', 'notes') for c in done[k]}
                  | {r['old'] for r in done['renames']} | {m['keep'] for m in done['merges']})
    print(f"\n{total} changes on {bottles} bottles{'' if apply else ' would be made'}, {already} already done.")
    if folder:
        print(f'Backup: {folder}\nTo undo: python3 tools/fix_bottle_details.py --undo "{folder}"')
    elif total and not apply:
        print('Nothing was changed. Add --apply to make these changes.')


if __name__ == '__main__':
    main()
