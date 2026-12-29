#!/usr/bin/env python3
"""Correct the pantry's recipe cards from tools/pantry_fixes.json.

    python3 tools/fix_pantry.py                  preview, changes nothing
    python3 tools/fix_pantry.py --apply          back up, then change
    python3 tools/fix_pantry.py --undo FOLDER    put pantry.json back

Each fix replaces a few words, and only where those words still stand once, so a card
edited since the check keeps its edits. New cards start as not in stock. Nothing changes what is marked in stock. Stop
Lloid first: it keeps no lock that a script can see.
"""
import argparse, json, re, sqlite3, sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import clean_recipes as C
from matching import clean

NOTE = 'pantry'
PLACEHOLDER = re.compile(r'house-made (syrup|infusion|bitters|shrub|preparation|oleo saccharum|infused (spirit|liqueur))$')


def tidy(text):
    """The wording every card shares: hyphen bullets, 'MAKES', turbinado, no stray spaces."""
    text = re.sub(r'^• ', '- ', text.replace('\r\n', '\n'), flags=re.M)
    text = re.sub(r'^-[ \u00a0]+', '- ', text, flags=re.M)
    text = re.sub(r'^Makes:? ', 'MAKES ', text, flags=re.M)
    text = re.sub(r'\b([Dd])emerara (?=sugar|syrup|simple syrup)', lambda m: 'Turbinado ' if m[1] == 'D' else 'turbinado ', text, flags=re.I)
    return re.sub(r'[ \t]+$', '', text, flags=re.M).strip()


def fix(card, f):
    """(the corrected card, the words that were not found)"""
    new, lost = {**card, 'recipe': tidy(card['recipe'])}, []
    if not new['recipe']:
        new['recipe'] = f.get('recipe', '')  # for a card with no recipe, never over one
    for old, to in f.get('edits', []):
        if new['recipe'].count(old) == 1 and not (to and to in new['recipe'] and old in to):
            new['recipe'] = new['recipe'].replace(old, to)
        elif not to or to not in new['recipe']:
            lost.append(old)
    if f.get('add') and f['add'] not in new['recipe']:
        # Before the 'MAKES' and 'Source' lines, which close a card.
        body, end = re.match(r'(.*?)((?:\n+(?:MAKES|Source)\b[^\n]*)*)\Z', new['recipe'].rstrip(), re.S).groups()
        new['recipe'] = f"{body.rstrip()}\n\n{f['add']}" + (f"\n\n{end.strip()}" if end else '')
    if f.get('source') and 'Source:' not in new['recipe']:
        new['recipe'] = new['recipe'].rstrip() + ('\n' if re.search(r'\nMAKES [^\n]*\Z', new['recipe']) else '\n\n') + f"Source: {f['source']}"
    for k in ('name', 'description'):
        if k in f and new.get(k, '') == f[k][0]:
            new[k] = f[k][1]
    return new, lost


def plan(conn, data, fixes):
    old = json.loads((data / 'pantry.json').read_text(encoding='utf-8'))
    by_id, cards, changed, lost = {f['id']: f for f in fixes['cards']}, [], [], []
    linked = {i.get('pantry_id') for (d,) in conn.execute('SELECT data FROM cocktails') for i in json.loads(d).get('ingredients', [])}
    for card in old['specialty']:
        drop = fixes['drop'].get(card['id'])
        if drop and not card['in_stock'] and card['id'] not in linked and card['recipe'] == drop:
            changed.append((card, None))
            continue
        new, missing = fix({**card, 'recipe': card.get('recipe') or ''}, by_id.get(card['id'], {}))
        if PLACEHOLDER.match(new.get('description') or ''):
            new['description'] = ''
        lost += [f"{card['name']}: {m[:60]}" for m in missing]
        if new != card:
            changed.append((card, new))
        cards.append(new)
    # Cards for what drinks use, once: never over one that is there under the same name.
    have, ids = {clean(c['name']) for c in cards}, {c['id'] for c in cards}
    for n in fixes.get('new', []):
        cid = re.sub(r'[^a-z0-9]+', '-', clean(n['name']))
        if clean(n['name']) not in have and cid not in ids:
            cards.append({'id': cid, **n, 'in_stock': False, 'created_at': f'{date.today()}'})
            changed.append((None, cards[-1]))
    cards.sort(key=lambda s: s['name'].lower())
    # A staple that also has a card shows its stock twice. Drop the staple if both say the same.
    out, stock = {clean(x) for x in old.get('standard_out_of_stock', [])}, {clean(c['name']): c['in_stock'] for c in cards}
    twice = [s for s in old['standard'] if s in fixes['staples_with_card'] and stock.get(clean(s)) == (clean(s) not in out)]
    new = {**old, 'standard': sorted(s for s in old['standard'] if s not in twice), 'specialty': cards,
           'standard_out_of_stock': [s for s in old.get('standard_out_of_stock', []) if s not in twice]}
    return {'cocktails': [], 'skipped': lost, 'merged': [], 'notes': [], 'settings': [],
            'files': {'pantry.json': new} if new != old else {}}, changed, twice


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
        left = C.undo(conn, data, Path(a.undo) if Path(a.undo).is_dir() else data / a.undo)
        C.close(conn)
        return print('Left alone, because it was edited since: pantry.json' if left else 'Put back.')
    p, changed, twice = plan(conn, data, json.loads((HERE / 'pantry_fixes.json').read_text(encoding='utf-8')))
    added = [new['name'] for old, new in changed if not old]
    print(f"{len(changed) - len(added)} cards change, {len(added)} are new.")
    if added:
        print(f"New, not in stock: {'; '.join(added)}")
    for old, new in changed:
        if not old:
            continue
        what = ', '.join(k for k in ('name', 'description', 'recipe') if new and new.get(k) != old.get(k))
        print(f"  {old['name']}: " + (what + (f" -> {new['name']}" if new['name'] != old['name'] else '') if new else 'dropped, a duplicate'))
    if twice:
        print(f"No longer staples, because they have a card with the same stock: {', '.join(twice)}")
    if p['skipped']:
        print('Not found, so left alone:\n  ' + '\n  '.join(p['skipped']))
    if not p['files']:
        print('Nothing to do.')
    elif a.apply:
        print(f"Done. Backup, also for --undo: {C.apply(conn, data, p, NOTE).name}")
    else:
        print('Preview only. Add --apply to change it.')
    C.close(conn)


if __name__ == '__main__':
    main()
