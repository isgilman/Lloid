#!/usr/bin/env python3
"""Correct who made a drink, where and when, from tools/credits.json.

    python3 tools/fix_credits.py                          preview, changes nothing
    python3 tools/fix_credits.py --apply                  shared recipes only
    python3 tools/fix_credits.py --apply --personal       Ian's own recipes too
    python3 tools/fix_credits.py --undo FOLDER            put them back

A recipe whose credit is no longer the one that was checked is left alone.
"""
import argparse, json, sqlite3, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import clean_recipes as C

NOTE = 'credits'


def plan(conn, data, fixes, personal=False):
    conn.row_factory = sqlite3.Row
    out = {'cocktails': [], 'skipped': [], 'held': [], 'merged': [], 'notes': [], 'settings': [], 'files': {}}
    shared = {}
    for f in fixes:
        r = conn.execute('SELECT * FROM cocktails WHERE id=?', (f['id'],)).fetchone()
        if not r:
            continue
        d = json.loads(r['data'])
        now = {k: str(d.get(k) or '') for k in f['set']}
        if now == f['set']:
            pass
        elif now != f['was']:
            out['skipped'].append(r['name'])
        elif r['is_local'] and not personal:
            out['held'].append(f)
        else:
            out['cocktails'].append({'id': f['id'], 'old': dict(r), 'name': r['name'], 'data': {**d, **f['set']}, 'fix': f})
        if not r['is_local'] and now in (f['set'], f['was']):
            shared[f['id']] = f['set']
    # Settings > sync copies cocktails.json over the shared recipes, so it has to say the same.
    path = data / 'cocktails.json'
    if path.exists():
        old = json.loads(path.read_text(encoding='utf-8'))
        new = {**old, 'cocktails': [{**c, **shared.get(c['id'], {})} for c in old['cocktails']]}
        if new != old:
            out['files']['cocktails.json'] = new
    return out


def line(f):
    return f"  {f['name']}: " + '; '.join(f"{k} “{f['was'][k]}” → “{v}”" for k, v in f['set'].items()) + f"  ({f['why']})"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--personal', action='store_true', help="change Ian's own recipes too")
    ap.add_argument('--undo', metavar='FOLDER')
    ap.add_argument('--data', default=str(HERE.parent / 'Data'), help=argparse.SUPPRESS)
    a = ap.parse_args()
    data = Path(a.data)
    if not (data / 'lloid.db').exists():
        sys.exit(f"No lloid.db in {data}")
    conn = sqlite3.connect(data / 'lloid.db', timeout=30)
    if a.undo:
        left = C.undo(conn, data, Path(a.undo) if Path(a.undo).is_dir() else data / a.undo)
        C.close(conn)
        print('Put back.' + (f" Left alone, because they were edited since: {'; '.join(left)}" if left else ''))
        return
    p = plan(conn, data, json.loads((HERE / 'credits.json').read_text(encoding='utf-8')), a.personal)
    print(f"{len(p['cocktails'])} recipes get a corrected credit.")
    for c in p['cocktails']:
        print(line(c['fix']))
    if p['held']:
        print(f"{len(p['held'])} of Ian's own recipes are left alone without --personal:")
        for f in p['held']:
            print(line(f))
    if p['skipped']:
        print(f"Edited since the check, so left alone: {'; '.join(p['skipped'])}")
    if not (p['cocktails'] or p['files']):
        print('Nothing to do.')
    elif a.apply:
        print(f"Done. Backup, also for --undo: {C.apply(conn, data, p, NOTE).name}")
    else:
        print('Preview only. Add --apply to change it.')
    C.close(conn)


if __name__ == '__main__':
    main()
