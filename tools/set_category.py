#!/usr/bin/env python3
"""Move one shelf bottle to another category.

    python3 tools/set_category.py "BOTTLE" OLD NEW           show what would change
    python3 tools/set_category.py "BOTTLE" OLD NEW --apply   back up, then change

Notes, tags, tastings and barcodes go by the bottle's name, so they stay as they
are. Its place in the old category's ranking becomes the same standing in the new
one. Nothing happens unless the bottle is in OLD now. To undo, swap OLD and NEW,
or use the backup. Run it on the Mac, where the live data is.
"""
import argparse, csv, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]
import db                                                           # noqa: E402
import tastings                                                     # noqa: E402
from fix_bottle_details import backup_db, close, write              # noqa: E402


def place(name):
    return next((f'#{names.index(name) + 1} of {len(names)} in {cat}'
                 for cat, names in tastings.orders().items() if name in names), 'not ranked')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('bottle')
    p.add_argument('old')
    p.add_argument('new')
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    shelf = db.DB_PATH.parent / 'bar_inventory.csv'
    with open(shelf, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows, columns = list(reader), reader.fieldnames
    mine = [r for r in rows if r['Name'] == a.bottle]
    if len(mine) != 1:
        sys.exit(f'{len(mine)} bottles are named "{a.bottle}". Nothing was changed.')
    if mine[0]['Category'] != a.old:
        sys.exit(f"It is in {mine[0]['Category']}, not {a.old}. Nothing was changed.")
    if a.new not in {r['Category'] for r in rows}:
        sys.exit(f'No bottle is in {a.new}, so check the spelling. Nothing was changed.')
    print(f'{a.bottle}: {a.old} -> {a.new}. Now {place(a.bottle)}.')
    if not a.apply:
        return print('Nothing was changed. Add --apply to make this change.')

    folder = shelf.parent / f'category-{datetime.now():%Y%m%d-%H%M%S-%f}.backup'     # git ignores Data/*.backup*
    folder.mkdir()
    (folder / shelf.name).write_bytes(shelf.read_bytes())
    conn = db._connect()
    backup_db(conn, folder / 'lloid.db')
    close(conn)

    mine[0]['Category'] = a.new

    def rows_out(f):
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    write(shelf, rows_out, newline='')
    tastings.rename(a.bottle, a.bottle, a.new)
    close(db._connect())
    print(f'Done. It is {place(a.bottle)}.\nBackup: {folder}')


if __name__ == '__main__':
    main()
