#!/usr/bin/env python3
"""Correct the book recipes, then write every recipe, ingredient and tag one way.

    python3 tools/clean_recipes.py                 show what would change, change nothing
    python3 tools/clean_recipes.py --apply         back up, then change
    python3 tools/clean_recipes.py --undo FOLDER   put back what one run changed

Corrections from the books are in clean_recipes.json. One applies only if the
recipe is still what it was when it was checked, so a recipe edited since only
gets the house wording (house_style.py). A personal recipe whose steps were
rewritten by hand keeps those steps. Run it on the Mac, where the live data is.
Running it again changes nothing.
"""
import argparse, difflib, hashlib, json, re, shutil, sqlite3, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import house_style as H                                             # noqa: E402
from fix_bottle_details import backup_db, close, dump        # noqa: E402

NOTE = 'recipe clean-up'
AUTO = 'monthly tidy'
WORDING_ONLY = {'corrections': [], 'merges': [], 'additions': []}
META = ('id', 'is_local', 'created_at', 'updated_at')
# Pantry entries are matched to recipes by name, so they are renamed with them.
PANTRY = {'demerara sugar': 'turbinado sugar', 'demerara syrup': 'turbinado syrup', 'rich demerara syrup': 'rich turbinado syrup'}
SPECIALTY = [(r'\bPassionfruit\b', 'Passion Fruit'), (r'\bGum \(Gomme\)', 'Gum'), (r'\bDemerara (?=Syrup|Sugar)', 'Turbinado ')]


def fingerprint(d):
    core = [d.get(k) or '' for k in ('name', 'glass', 'method', 'garnish', 'instructions')]
    rows = [[str(g.get(k) or '') for k in ('name', 'amount', 'unit', 'notes')] for g in d.get('ingredients') or []]
    return hashlib.sha1(json.dumps([core, rows], ensure_ascii=False).encode()).hexdigest()[:16]


def clean(data, keep_steps=False, fix=None):
    """Return (new data, 'fixed' | 'edited' | None)."""
    new = H.recipe(data, keep_steps=keep_steps)
    if not fix:
        return new, None
    if fingerprint(data) == fix['was']:
        return {**new, **fix['set']}, 'fixed'
    return new, None if all(new.get(k) == v for k, v in fix['set'].items()) else 'edited'


def steps_of(d):
    return str(d.get('instructions') or '').strip()


def blob(c):
    return {k: v for k, v in c.items() if k not in META}


def palette():
    """Every tag value that the shelf page already offers."""
    page = HERE.parent / 'templates' / 'inventory.html'
    return set(re.findall(r"\{\s*value:\s*'([^']+)'", page.read_text(encoding='utf-8'))) if page.exists() else set()


def flavor_words():
    tree = json.loads((HERE.parent / 'static' / 'flavor-tree.json').read_text(encoding='utf-8'))
    return {w.lower() for groups in tree.values() for words in groups.values() for w in words}


def plan(conn, data, todo, auto=False):
    """Everything that would change, as {'cocktails': [...], ...}. Reads only.

    auto is the app's own monthly run: it leaves alone a recipe that was put back
    to an earlier version, and flavor tags picked by hand.
    """
    conn.row_factory = sqlite3.Row
    fixes = {c['id']: c for c in todo['corrections']}
    rows = {r['id']: r for r in conn.execute('SELECT * FROM cocktails')}
    out = {'cocktails': [], 'skipped': [], 'merged': [], 'notes': [], 'settings': [], 'files': {}}

    dropped = {}
    for m in todo['merges']:
        for old in m['drop']:
            if old in rows and m['keep'] in rows:
                dropped[old] = m['keep']
                r = rows[old]
                out['merged'].append({'id': old, 'into': m['keep'], 'row': dict(r)})

    steps = {}
    for r in conn.execute("SELECT cocktail_id, data FROM cocktail_history"):
        if r['cocktail_id'] in rows and rows[r['cocktail_id']]['is_local']:
            steps.setdefault(r['cocktail_id'], set()).add(steps_of(json.loads(r['data'])))
    final, restored = {}, set()
    if auto:
        restored = {r['cocktail_id'] for r in conn.execute(
            'SELECT cocktail_id, note FROM cocktail_history WHERE history_id IN (SELECT MAX(history_id) FROM cocktail_history GROUP BY cocktail_id)')
            if r['note'] == 'restored from history'}
    for cid, r in rows.items():
        if cid in dropped:
            continue
        old = json.loads(r['data'])
        if cid in restored:
            final[cid] = (old, r['is_local'])
            continue
        keep = bool(r['is_local']) and bool(steps.get(cid, set()) - {steps_of(old)})
        try:
            new, how = clean(old, keep, fixes.get(cid))
        except (AttributeError, TypeError, ValueError):             # an oddly shaped recipe stays as it is
            new, how = old, None
        if how == 'edited':
            out['skipped'].append(r['name'])
        final[cid] = (new, r['is_local'])
        if new != old or r['name'] != new['name']:
            out['cocktails'].append({'id': cid, 'old': dict(r), 'name': new['name'], 'data': new, 'fixed': how == 'fixed'})
    for c in todo['additions']:
        seen = conn.execute('SELECT 1 FROM cocktail_history WHERE cocktail_id=?', (c['id'],)).fetchone()
        if c['id'] not in rows and not seen:                        # one that was deleted since stays deleted
            out['cocktails'].append({'id': c['id'], 'old': None, 'name': c['name'], 'data': blob(c), 'is_local': c.get('is_local', 0), 'fixed': False})
            final[c['id']] = (blob(c), c.get('is_local', 0))

    # cocktails.json: Settings > sync copies it over the shared recipes, so it has to say the same.
    path = data / 'cocktails.json'
    if path.exists():
        old = json.loads(path.read_text(encoding='utf-8'))
        items = []
        for c in old['cocktails']:
            if c['id'] in dropped or (c['id'] not in rows and any(c['id'] in m['drop'] for m in todo['merges'])):
                continue
            meta = {k: c[k] for k in c if k in META}
            new = final[c['id']][0] if c['id'] in final and not final[c['id']][1] else clean(blob(c), False, fixes.get(c['id']))[0]
            items.append({**{k: meta[k] for k in ('id',) if k in meta}, **new, **{k: v for k, v in meta.items() if k != 'id'}})
        have = {c['id'] for c in items}
        items += [c for c in todo['additions'] if not c.get('is_local') and c['id'] not in have and c['id'] in final]
        if {**old, 'cocktails': items} != old:
            out['files']['cocktails.json'] = {**old, 'cocktails': items}

    path = data / 'pantry.json'
    if path.exists():
        old = json.loads(path.read_text(encoding='utf-8'))
        new = json.loads(json.dumps(old))
        for k in ('standard', 'standard_out_of_stock'):
            if k in new:
                new[k] = list(dict.fromkeys(PANTRY.get(x, x) for x in new[k]))
        for s in new.get('specialty', []):
            for pat, rep in SPECIALTY:
                s['name'] = re.sub(pat, rep, s['name'])
        if new != old:
            out['files']['pantry.json'] = new

    known, used = flavor_words(), {}
    for r in conn.execute('SELECT bottle_name, nose, palate, finish, flavor_tags FROM bottle_notes'):
        texts = [r['nose'], r['palate'], r['finish']]
        tags = json.loads(r['flavor_tags'] or '[]')
        new_tags = H.bottle_tags(tags, [] if auto else texts, known)
        new = [H.note_text(t) for t in texts]
        for t in new_tags:
            used[t] = 1
        if new != texts or (new_tags != tags and new_tags != sorted(tags)):
            out['notes'].append({'bottle': r['bottle_name'], 'old': [*texts, r['flavor_tags']],
                                 'new': [*new, json.dumps(new_tags, ensure_ascii=False)]})
    # Tags the page doesn't know would vanish when a bottle is edited, so list them as custom ones.
    row = conn.execute("SELECT value FROM settings WHERE key='custom_flavor_tags'").fetchone()
    old = json.loads(row['value']) if row and row['value'] else {}
    new, seen = {}, palette()
    for group, tags in old.items():
        for t in tags:
            v = H._TAG_MERGE.get(t['value'], t['value'])
            if v not in H.DROPPED_TAGS and v not in seen:
                seen.add(v)
                new.setdefault(group, []).append(t if v == t['value'] else {'value': v, 'label': v.replace('-', ' ').title()})
    for v in sorted(set(used) - seen):
        new.setdefault('Texture & Other', []).append({'value': v, 'label': v.replace('-', ' ').title()})
    if new != old:
        out['settings'].append({'key': 'custom_flavor_tags', 'old': row['value'] if row else None, 'new': json.dumps(new, ensure_ascii=False)})
    return out


def changes(p):
    return any(p[k] for k in ('cocktails', 'merged', 'notes', 'settings', 'files'))


def merge_rows(conn, old, keep, now):
    """Move the rating, lists and comments of a duplicate to the recipe that stays."""
    a = conn.execute('SELECT * FROM feedback WHERE cocktail_id=?', (old,)).fetchone()
    b = conn.execute('SELECT * FROM feedback WHERE cocktail_id=?', (keep,)).fetchone()
    if a:
        tried, fav = max(a['tried'], b['tried'] if b else 0), max(a['favorited'], b['favorited'] if b else 0)
        conn.execute('INSERT OR REPLACE INTO feedback (cocktail_id, tried, rating, favorited, updated_at) VALUES (?,?,?,?,?)',
                     (keep, tried, (b['rating'] if b else None) or a['rating'], fav, now))
        conn.execute('DELETE FROM feedback WHERE cocktail_id=?', (old,))
    conn.execute('UPDATE OR IGNORE list_items SET cocktail_id=? WHERE cocktail_id=?', (keep, old))
    conn.execute('DELETE FROM list_items WHERE cocktail_id=?', (old,))
    conn.execute('UPDATE cocktail_comments SET cocktail_id=? WHERE cocktail_id=?', (keep, old))
    conn.execute('DELETE FROM recently_viewed WHERE cocktail_id=?', (old,))


def history(conn, cid, name, data, action, now, note):
    conn.execute('INSERT INTO cocktail_history (cocktail_id, name, data, action, saved_at, note) VALUES (?,?,?,?,?,?)',
                 (cid, name, data, action, now, note))


def apply(conn, data, p, note=NOTE):
    stamp = datetime.now()
    now, folder = stamp.strftime('%Y-%m-%dT%H:%M:%S'), data / f"{note.replace(' ', '-')}-{stamp:%Y%m%d-%H%M%S-%f}.backup"
    folder.mkdir()
    backup_db(conn, folder / 'lloid.db')
    for f in p['files']:
        shutil.copy2(data / f, folder / f)
    kept = {}
    for m in p['merged']:                                           # rows that --undo gives back to the duplicate
        kept[m['id']] = {t: [dict(r) for r in conn.execute(f'SELECT * FROM {t} WHERE cocktail_id=?', (m['id'],))]
                         for t in ('feedback', 'list_items', 'cocktail_comments')}
    dump(folder / 'changes.json', {**p, 'files': {f: digest(new) for f, new in p['files'].items()}, 'kept': kept, 'note': note})
    with conn:
        for c in p['cocktails']:
            text = json.dumps(c['data'], ensure_ascii=False)
            if c['old']:
                if not conn.execute('UPDATE cocktails SET name=?, data=?, updated_at=? WHERE id=? AND data=?',
                                    (c['name'], text, now, c['id'], c['old']['data'])).rowcount:
                    continue                                        # edited in the app since plan() read it
                # The app shows the newest rows as earlier versions, so make sure the old one is among them.
                last = conn.execute('SELECT data FROM cocktail_history WHERE cocktail_id=? ORDER BY history_id DESC LIMIT 1', (c['id'],)).fetchone()
                if not last or json.loads(last['data']) != json.loads(c['old']['data']):
                    history(conn, c['id'], c['old']['name'], c['old']['data'], 'update', now, f'before {note}')
            else:
                conn.execute('INSERT INTO cocktails (id, name, data, is_local, created_at, updated_at) VALUES (?,?,?,?,?,?)',
                             (c['id'], c['name'], text, c['is_local'], now[:10], now))
            history(conn, c['id'], c['name'], text, 'update' if c['old'] else 'create', now, note)
        for m in p['merged']:
            merge_rows(conn, m['id'], m['into'], now)
            history(conn, m['id'], m['row']['name'], m['row']['data'], 'delete', now, f"{note}: same drink as {m['into']}")
            conn.execute('DELETE FROM cocktails WHERE id=?', (m['id'],))
        for n in p['notes']:
            conn.execute('UPDATE bottle_notes SET nose=?, palate=?, finish=?, flavor_tags=? '
                         'WHERE bottle_name=? AND nose=? AND palate=? AND finish=? AND flavor_tags=?', (*n['new'], n['bottle'], *n['old']))
        for s in p['settings']:
            conn.execute('INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (s['key'], s['new']))
        for f, new in p['files'].items():
            dump(data / f, new)
    return folder


def digest(content):
    return hashlib.sha1(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def undo(conn, data, folder):
    """Put back each thing that still is what the run made it."""
    conn.row_factory = sqlite3.Row
    log = json.loads((folder / 'changes.json').read_text(encoding='utf-8'))
    note = log.get('note', NOTE)
    now, left = datetime.now().strftime('%Y-%m-%dT%H:%M:%S'), []
    with conn:
        for c in log['cocktails']:
            r = conn.execute('SELECT data FROM cocktails WHERE id=?', (c['id'],)).fetchone()
            if not r or json.loads(r['data']) != c['data']:
                left.append(c['name'])
            elif c['old']:
                o = c['old']
                conn.execute('UPDATE cocktails SET name=?, data=?, updated_at=? WHERE id=?', (o['name'], o['data'], now, c['id']))
                history(conn, c['id'], o['name'], o['data'], 'update', now, f'undo {note}')
            else:
                conn.execute('DELETE FROM cocktails WHERE id=?', (c['id'],))
                conn.execute('DELETE FROM cocktail_history WHERE cocktail_id=? AND note=?', (c['id'], note))
        for m in log['merged']:
            r = m['row']
            conn.execute(f"INSERT OR IGNORE INTO cocktails ({','.join(r)}) VALUES ({','.join('?' * len(r))})", list(r.values()))
            for table, rows in log['kept'][m['id']].items():
                for x in rows:
                    if table == 'cocktail_comments':
                        conn.execute('UPDATE cocktail_comments SET cocktail_id=? WHERE id=?', (m['id'], x['id']))
                    else:
                        x = {k: v for k, v in x.items() if k != 'id'}
                        conn.execute(f"INSERT OR IGNORE INTO {table} ({','.join(x)}) VALUES ({','.join('?' * len(x))})", list(x.values()))
        for n in log['notes']:
            conn.execute('UPDATE bottle_notes SET nose=?, palate=?, finish=?, flavor_tags=? WHERE bottle_name=? AND nose=? AND palate=? AND finish=? AND flavor_tags=?',
                         (*n['old'], n['bottle'], *n['new']))
        for s in log['settings']:
            conn.execute('UPDATE settings SET value=? WHERE key=? AND value=?', (s['old'] or '{}', s['key'], s['new']))
        for f, made in log['files'].items():
            if digest(json.loads((data / f).read_text(encoding='utf-8'))) == made:
                shutil.copy2(folder / f, data / f)
            else:
                left.append(f)
    return left


def questions(conn):
    """Things that need a person: [{'key', 'text', 'ids'}]. Changes nothing."""
    conn.row_factory = sqlite3.Row
    out, names, used = [], {}, {}
    for r in conn.execute('SELECT id, name, data FROM cocktails ORDER BY name'):
        d = json.loads(r['data'])
        names.setdefault(re.sub(r'\W|_', '', H.key(r['name'])), []).append(r)
        for g in d.get('ingredients') or []:
            used.setdefault(H.plain(g.get('name')), []).append(r['id'])
        steps = steps_of(d).strip(' .')
        if not d.get('ingredients') or not steps:
            out.append({'key': f"empty:{r['id']}", 'ids': [r['id']], 'text': f"{r['name']} has no {'steps' if d.get('ingredients') else 'ingredients'}."})
        elif re.search(r'\b(?:with|the|an?|and|into|to|of|over)$', steps):
            out.append({'key': f"cut:{r['id']}", 'ids': [r['id']], 'text': f"The steps for {r['name']} seem to stop halfway."})
    for same in names.values():
        if len(same) > 1:
            ids = [r['id'] for r in same]
            out.append({'key': 'same:' + '|'.join(sorted(ids)), 'ids': ids, 'text': f"{same[0]['name']} has {len(same)} entries."})
    by_length = {}
    for n in used:
        by_length.setdefault(len(n.split()), []).append(n)
    for rare, ids in sorted(used.items()):
        if len(ids) > 2:
            continue
        words = rare.lower().split()
        for other in by_length[len(words)]:
            differ = [(a, b) for a, b in zip(words, other.lower().split()) if a != b]
            if len(differ) == 1 and (len(used[other]), other) > (len(ids), rare) and min(map(len, differ[0])) > 3 \
                    and set(differ[0]) != {'aged', 'unaged'} and difflib.SequenceMatcher(None, *differ[0]).ratio() >= .8:
                out.append({'key': f'name:{rare}|{other}', 'ids': sorted(set(ids)), 'text': f'Is “{rare}” the same as “{other}”?'})
                break
    return out


def tidy(db_path, data):
    """The app's monthly run: wording only, never the book corrections. Returns what changed."""
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        p = plan(conn, data, WORDING_ONLY, auto=True)
        if not p['cocktails']:                                      # that file only mirrors the recipes
            p['files'].pop('cocktails.json', None)
        folder = apply(conn, data, p, AUTO).name if changes(p) else ''
    finally:
        close(conn)
    if folder:                                                      # each backup holds the whole database
        mine = sorted(d for d in data.glob(f"{AUTO.replace(' ', '-')}-*.backup") if (d / 'changes.json').exists())
        for old in mine[:-3]:
            shutil.rmtree(old)
    return {'recipes': sorted(c['name'] for c in p['cocktails']), 'bottles': sorted(n['bottle'] for n in p['notes']), 'folder': folder}


def report(p):
    fixed = [c['name'] for c in p['cocktails'] if c['fixed']]
    renamed = [f"{c['old']['name']} -> {c['name']}" for c in p['cocktails'] if c['old'] and H.key(c['old']['name']) != H.key(c['name'])]
    added = [c['name'] for c in p['cocktails'] if not c['old']]
    print(f"{len(p['cocktails'])} recipes change: {len(fixed)} corrected from their source, the rest wording only.")
    for title, names in (('Added', added), ('Renamed', renamed), ('Duplicates merged', [f"{m['row']['name']} ({m['id']} into {m['into']})" for m in p['merged']]),
                         ('Edited since the check, so only the wording changes', p['skipped'])):
        if names:
            print(f"{title} ({len(names)}): {'; '.join(names)}")
    print(f"{len(p['notes'])} bottles get tidied tasting words. Files to rewrite: {', '.join(p['files']) or 'none'}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--undo', metavar='FOLDER')
    ap.add_argument('--data', default=str(HERE.parent / 'Data'), help=argparse.SUPPRESS)
    a = ap.parse_args()
    data = Path(a.data)
    if not (data / 'lloid.db').exists():
        sys.exit(f"No lloid.db in {data}")
    conn = sqlite3.connect(data / 'lloid.db', timeout=30)
    if a.undo:
        folder = Path(a.undo) if Path(a.undo).is_dir() else data / a.undo
        left = undo(conn, data, folder)
        close(conn)
        print('Put back.' + (f" Left alone, because they were edited since: {'; '.join(left)}" if left else ''))
        return
    p = plan(conn, data, json.loads((HERE / 'clean_recipes.json').read_text(encoding='utf-8')))
    if not changes(p):
        print('Recipes are already clean. Nothing to do.')
    else:
        report(p)
        if a.apply:
            print(f"Done. Backup, also for --undo: {apply(conn, data, p).name}")
        else:
            print('Preview only. Add --apply to change it.')
    close(conn)


if __name__ == '__main__':
    main()
