"""Remove version-history rows that record no change.

Every "Sync" used to save a copy of all recipes, changed or not, which made up
most of lloid.db. This drops 'update' rows identical to the version before them.
Nothing in the current recipes is touched, and every distinct version is kept.

    python prune_history.py          # report only
    python prune_history.py --apply  # back up lloid.db, then prune

Stop the server before using --apply.
"""
import sqlite3
import sys
from datetime import datetime

from db import DB_PATH


def redundant_ids(conn):
    ids, last = [], {}
    for hid, cid, name, data, action in conn.execute(
            "SELECT history_id, cocktail_id, name, data, action FROM cocktail_history ORDER BY history_id"):
        if action == 'update' and last.get(cid) == (name, data):
            ids.append(hid)
        # Compare with the last version that was live; a delete ends the run.
        last[cid] = None if action == 'delete' else (name, data)
    return ids


def main(apply):
    conn = sqlite3.connect(str(DB_PATH))
    total = conn.execute("SELECT COUNT(*) FROM cocktail_history").fetchone()[0]
    ids = redundant_ids(conn)
    print(f'{len(ids)} of {total} history rows record no change.')
    if not apply:
        print('Nothing changed. Run with --apply to remove them.')
        return
    backup = DB_PATH.with_name(f'lloid-backup-{datetime.now():%Y%m%d-%H%M%S}.db')
    dest = sqlite3.connect(str(backup))
    conn.backup(dest)
    dest.close()
    print(f'Backup: {backup}')
    conn.executemany("DELETE FROM cocktail_history WHERE history_id=?", [(i,) for i in ids])
    conn.commit()
    conn.execute("VACUUM")
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.commit()
    conn.close()
    print(f'Done. lloid.db is now {DB_PATH.stat().st_size / 1e6:.1f} MB.')


if __name__ == '__main__':
    main('--apply' in sys.argv)
