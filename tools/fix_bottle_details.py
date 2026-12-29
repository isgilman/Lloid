#!/usr/bin/env python3
"""Correct and fill in bottle details, from a checked list of changes.

    python3 tools/fix_bottle_details.py            show what would change, change nothing
    python3 tools/fix_bottle_details.py --apply    back up, then correct
    python3 tools/fix_bottle_details.py --undo FOLDER   put back what one run changed

A value changes only if the shelf still holds the old one, so anything edited
since the check is left alone. Bottle names, stock, Use, tasting notes, flavor
tags and rankings are never touched. Run it on the Mac, where the live data is.
"""
import argparse, csv, json, os, sqlite3, sys, tempfile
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


def reverse(ch):
    """The same list with old and new swapped, for --undo."""
    d = ch['distilleries']
    return {**{k: [{**c, 'old': c['new'], 'new': c['old']} for c in ch[k]] for k in ('csv', 'details', 'notes')},
            'distilleries': {'edit': [{**c, 'old': c['new'], 'new': c['old']} for c in d['edit']],
                             'add': [], 'remove': d['add']}}


def run(data, changes, apply):
    shelf, places, db = data / 'bar_inventory.csv', data / 'distilleries.json', data / 'lloid.db'
    done = {'csv': [], 'details': [], 'notes': [], 'distilleries': {'edit': [], 'add': [], 'remove': []}}
    left = []

    with open(shelf, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows, columns = list(reader), reader.fieldnames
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

    conn = sqlite3.connect(db, timeout=20)
    try:
        if apply:
            conn.execute('BEGIN IMMEDIATE')
        notes = {}
        for name in {c['bottle'] for k in ('details', 'notes') for c in changes[k]}:
            row = conn.execute('SELECT spirit_details FROM bottle_notes WHERE bottle_name=?', (name,)).fetchone()
            if row:
                notes[name] = json.loads(row[0] or '{}')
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
        for c in changes['notes']:
            text = (notes.get(c['bottle']) or {}).get('notes') or ''
            if text.count(c['old']) != 1:
                left.append((c['bottle'], 'notes', c['new'], c['new'] in text))
                continue
            notes[c['bottle']]['notes'] = text.replace(c['old'], c['new'])
            touched.add(c['bottle'])
            done['notes'].append(c)

        folder = None
        total = sum(len(done[k]) for k in ('csv', 'details', 'notes')) + sum(map(len, done['distilleries'].values()))
        if apply and total:
            folder = data / f'bottle-details-{datetime.now():%Y%m%d-%H%M%S-%f}.backup'   # git ignores Data/*.backup*
            folder.mkdir()
            for f in (shelf, places):
                (folder / f.name).write_bytes(f.read_bytes())
            source = sqlite3.connect(db, timeout=20)   # reads what was there before this run
            backup_db(source, folder / 'lloid.db')
            source.close()
            dump(folder / 'changes.json', done)
            for name in touched:
                conn.execute('UPDATE bottle_notes SET spirit_details=? WHERE bottle_name=?',
                             (json.dumps(notes[name], ensure_ascii=False), name))

            def rows_out(f):
                w = csv.DictWriter(f, fieldnames=columns)
                w.writeheader()
                w.writerows(rows)
            write(shelf, rows_out, newline='')
            dump(places, book)
    except BaseException:
        conn.rollback()
        conn.close()
        raise
    if apply:
        close(conn)
    else:
        conn.close()
    return done, left, total, folder


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--apply', action='store_true')
    p.add_argument('--undo', metavar='FOLDER')
    p.add_argument('--data', default=str(HERE.parent / 'Data'))
    a = p.parse_args()
    data = Path(a.data)
    if a.undo:
        changes = reverse(json.loads((Path(a.undo) / 'changes.json').read_text(encoding='utf-8')))
    else:
        changes = json.loads((HERE / 'bottle_details.json').read_text(encoding='utf-8'))
    apply = a.apply or bool(a.undo)
    done, left, total, folder = run(data, changes, apply)
    for c in done['csv']:
        print(f"{c['bottle']}: {c['field']} {c['old'] or '(blank)'} -> {c['new'] or '(blank)'}")
    for c in done['details']:
        print(f"{c['bottle']}: {c['key'].replace('_', ' ')} updated")
    for c in done['notes']:
        print(f"{c['bottle']}: a fact in the notes corrected")
    already = sum(1 for x in left if x[3])
    for name, field, new, ok in left:
        if not ok:
            print(f'Left alone, edited since: {name}: {field}')
    bottles = len({c['bottle'] for k in ('csv', 'details', 'notes') for c in done[k]})
    print(f"\n{total} changes on {bottles} bottles{'' if apply else ' would be made'}, {already} already done.")
    if folder:
        print(f'Backup: {folder}\nTo undo: python3 tools/fix_bottle_details.py --undo "{folder}"')
    elif total and not apply:
        print('Nothing was changed. Add --apply to make these changes.')


if __name__ == '__main__':
    main()
