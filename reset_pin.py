"""Forgot the host PIN? Run `python reset_pin.py`, then set a new one in Settings."""
import sqlite3

import db

if db.get_setting('host_pin_hash'):
    db.set_setting('host_pin_hash', '')
    conn = sqlite3.connect(str(db.DB_PATH))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.commit()
    conn.close()
    print('PIN removed. Everyone can edit until you set a new one in Settings.')
else:
    print('No PIN is set.')
