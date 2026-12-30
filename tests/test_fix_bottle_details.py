"""The bottle correction script, on made-up data."""
import csv
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location('fix_bottle_details', ROOT / 'tools' / 'fix_bottle_details.py')
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)
COLS = ['Name', 'Category', 'Style', 'Country', 'Region', 'Age', 'ABV', 'Producer', 'Use']
CHANGES = {
    'csv': [{'bottle': 'A “B”', 'field': 'ABV', 'old': '', 'new': '50%'},
            {'bottle': 'C', 'field': 'Region', 'old': 'Wrong', 'new': 'Right'}],
    'details': [{'bottle': 'A “B”', 'key': 'still_type', 'old': None, 'new': ['pot']},
                {'bottle': 'C', 'key': 'mash_bill', 'old': [1], 'new': None}],
    'notes': [{'bottle': 'C', 'old': 'From X', 'new': 'From Y'}],
    'distilleries': {'edit': [{'id': 'd', 'field': 'region', 'old': '', 'new': 'R'}],
                     'add': [{'id': 'n', 'name': 'New', 'region': '', 'country': ''}]}}


@pytest.fixture
def data(tmp_path):
    with open(tmp_path / 'bar_inventory.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerow({'Name': 'A “B”', 'Use': 'Neat Only'})
        w.writerow({'Name': 'C', 'Region': 'Wrong'})
    fix.dump(tmp_path / 'distilleries.json', {'distilleries': [{'id': 'd', 'name': 'D', 'region': '', 'country': ''}]})
    conn = sqlite3.connect(tmp_path / 'lloid.db')
    conn.execute('CREATE TABLE bottle_notes (bottle_name TEXT, spirit_details TEXT, nose TEXT)')
    conn.executemany('INSERT INTO bottle_notes VALUES (?,?,?)', [
        ('A “B”', '{}', 'mine'), ('C', json.dumps({'mash_bill': [1], 'notes': 'From X | my own words'}), '')])
    conn.commit()
    conn.close()
    return tmp_path


def state(data):
    conn = sqlite3.connect(data / 'lloid.db')
    rows = {n: (json.loads(d), nose) for n, d, nose in conn.execute('SELECT * FROM bottle_notes')}
    conn.close()
    return ((data / 'bar_inventory.csv').read_bytes(), json.loads((data / 'distilleries.json').read_text()), rows)


def test_preview_changes_nothing_and_undo_restores(data):
    before = state(data)
    assert fix.run(data, CHANGES, False)[2] == 7
    assert state(data) == before
    done, left, total, folder = fix.run(data, CHANGES, True)
    assert total == 7 and not left
    rows = state(data)[2]
    assert rows['A “B”'] == ({'still_type': ['pot']}, 'mine')
    assert rows['C'][0] == {'notes': 'From Y | my own words'}
    assert folder.name.endswith('.backup')          # .gitignore keeps Data/*.backup* out of the public repo
    kept = sqlite3.connect(folder / 'lloid.db').execute("SELECT spirit_details FROM bottle_notes WHERE bottle_name='C'")
    assert 'From X' in kept.fetchone()[0]
    assert fix.run(data, CHANGES, True)[2] == 0     # a second run finds nothing to do
    fix.run(data, fix.reverse(json.loads((folder / 'changes.json').read_text())), True)
    assert state(data) == before


def test_edited_values_are_left_alone(data):
    path = data / 'bar_inventory.csv'
    path.write_bytes(path.read_bytes().replace(b'Wrong', b'Edited'))
    left = fix.run(data, CHANGES, True)[1]
    assert [x[:2] for x in left] == [('C', 'Region')]
    assert b'Edited' in path.read_bytes()


def test_rename_and_merge_keep_everything_and_undo(data):
    conn = sqlite3.connect(data / 'lloid.db')
    conn.executescript('''DROP TABLE bottle_notes;
        CREATE TABLE bottle_notes (bottle_name TEXT PRIMARY KEY, in_stock INT, nose TEXT, palate TEXT, finish TEXT,
                                   flavor_tags TEXT, spirit_details TEXT);
        INSERT INTO bottle_notes VALUES ('A “B”', 1, 'plum', '', 'long', '["x"]', '{}'),
                                        ('C', 0, 'fig', 'oak', 'long', '["x","y"]', '{}'), ('D', 1, '', '', '', '[]', '{}');
        CREATE TABLE league_members (league_id TEXT, bottle_name TEXT, elo_score INT, match_count INT, tier TEXT,
                                     PRIMARY KEY (league_id, bottle_name));
        INSERT INTO league_members VALUES ('r', 'A “B”', 1400, 2, ''), ('r', 'C', 1500, 9, 'love'), ('s', 'C', 1300, 1, '');
        CREATE TABLE elo_matches (id INTEGER PRIMARY KEY, bottle_a TEXT, bottle_b TEXT, winner TEXT);
        INSERT INTO elo_matches VALUES (1, 'A “B”', 'C', 'C'), (2, 'C', 'D', 'D');
        CREATE TABLE rankings (bottle_name TEXT PRIMARY KEY, position INT);
        INSERT INTO rankings VALUES ('A “B”', 1), ('C', 2), ('D', 3);
        CREATE TABLE tastings (id TEXT PRIMARY KEY, bottle_name TEXT);
        INSERT INTO tastings VALUES ('1', 'C'), ('2', 'D');''')
    conn.close()
    with open(data / 'bar_inventory.csv', 'a', newline='', encoding='utf-8') as f:
        csv.DictWriter(f, COLS).writerow({'Name': 'D'})
    tables = ('bottle_notes', 'league_members', 'elo_matches', 'rankings', 'tastings')

    def dump():
        conn = sqlite3.connect(data / 'lloid.db')
        out = {t: sorted(conn.execute(f'SELECT * FROM {t}').fetchall()) for t in tables}
        conn.close()
        return out, (data / 'bar_inventory.csv').read_bytes()

    before = dump()
    ch = {'csv': [{'bottle': 'D', 'field': 'ABV', 'old': '', 'new': '43%'}], 'details': [],
          'notes': [{'bottle': 'D', 'old': '', 'new': 'An estimate.'}], 'distilleries': {'edit': [], 'add': []},
          'renames': [{'old': 'D', 'new': 'Dé'}], 'merges': [{'keep': 'A “B”', 'gone': 'C', 'note': ''}]}
    assert fix.run(data, ch, False)[2] == 4 and dump() == before
    folder = fix.run(data, ch, True)[3]
    now = dump()[0]
    notes = {r[0]: r for r in now['bottle_notes']}
    assert set(notes) == {'A “B”', 'Dé'} and notes['A “B”'][1:6] == (1, 'plum | fig', 'oak', 'long', '["x", "y"]')
    assert now['league_members'] == [('r', 'A “B”', 1500, 9, 'love'), ('s', 'A “B”', 1300, 1, '')]
    assert now['elo_matches'] == [(2, 'A “B”', 'Dé', 'Dé')]
    assert [r[0] for r in now['rankings']] == ['A “B”', 'Dé'] and [r[1] for r in now['tastings']] == ['A “B”', 'Dé']
    done, left, total, _ = fix.run(data, ch, True)
    assert total == 0 and all(x[3] for x in left)
    fix.run(data, fix.reverse(json.loads((folder / 'changes.json').read_text(encoding='utf-8'))), True)
    assert dump() == before


@pytest.mark.parametrize('name', ['bottle_details.json', 'bottle_answers.json', 'bottle_labels.json'])
def test_the_real_list_is_well_formed(name):
    ch = json.loads((ROOT / 'tools' / name).read_text(encoding='utf-8'))
    assert {c['field'] for c in ch['csv']} <= fix.FIELDS
    for kind, key in (('csv', 'field'), ('details', 'key')):
        seen = [(c['bottle'], c[key]) for c in ch[kind]]
        assert len(seen) == len(set(seen))
        assert all(c['old'] != c['new'] for c in ch[kind])


def test_facts_keep_ians_words_and_undo(data):
    conn = sqlite3.connect(data / 'lloid.db')
    conn.execute('DROP TABLE bottle_notes')
    conn.execute("CREATE TABLE bottle_notes (bottle_name TEXT, in_stock INT DEFAULT 1, nose TEXT DEFAULT '', palate TEXT DEFAULT '', "
                 "finish TEXT DEFAULT '', flavor_tags TEXT DEFAULT '[]', spirit_details TEXT DEFAULT '{}', updated_at TEXT)")
    old = 'From X | my own; words'
    conn.execute('INSERT INTO bottle_notes (bottle_name, spirit_details) VALUES (?,?)', ('C', json.dumps({'notes': old})))
    conn.commit()
    dump = lambda: sqlite3.connect(data / 'lloid.db').execute(
        'SELECT bottle_name, in_stock, spirit_details FROM bottle_notes ORDER BY 1').fetchall()
    before = dump()
    facts = [{'bottle': 'C', 'old': fix.fingerprint(old), 'facts': ['Base: X', 'Bottles: 9'], 'keep': [1]},
             {'bottle': 'A “B”', 'old': fix.fingerprint(''), 'facts': ['Base: Y'], 'keep': []}]     # has no notes row yet
    changes = {'csv': [], 'details': [], 'notes': [], 'distilleries': {'edit': [], 'add': []}, 'facts': facts}
    folder = fix.run(data, changes, True)[3]
    got = {n: json.loads(d)['notes'] for n, _, d in dump()}
    assert got == {'C': 'Base: X\nBottles: 9\n\nmy own; words', 'A “B”': 'Base: Y'}
    _, left, total, _ = fix.run(data, changes, True)
    assert total == 0 and all(x[3] for x in left)
    fix.run(data, fix.reverse(json.loads((folder / 'changes.json').read_text())), True)
    assert dump() == before
    conn.execute("UPDATE bottle_notes SET spirit_details='{\"notes\": \"edited\"}' WHERE bottle_name='C'")
    conn.commit()
    _, left, _, _ = fix.run(data, changes, False)
    assert ('C', 'notes', '', False) in left                       # edited since: left alone


def test_merge_a_mistyped_tried_bottle(data):
    conn = sqlite3.connect(data / 'lloid.db')
    conn.executescript("""DROP TABLE bottle_notes;
        CREATE TABLE bottle_notes (bottle_name TEXT PRIMARY KEY, in_stock INT, nose TEXT, palate TEXT, finish TEXT,
                                   flavor_tags TEXT, spirit_details TEXT);
        INSERT INTO bottle_notes VALUES ('C', 1, 'fig', '', '', '[]', '{}');
        CREATE TABLE league_members (league_id TEXT, bottle_name TEXT, elo_score INT, match_count INT, verdict TEXT,
                                     PRIMARY KEY (league_id, bottle_name));
        CREATE TABLE elo_matches (id INTEGER PRIMARY KEY, league_id TEXT, bottle_a TEXT, bottle_b TEXT, winner TEXT, played_at TEXT);
        CREATE TABLE rankings (bottle_name TEXT PRIMARY KEY, category TEXT, position INT, verdict TEXT, updated_at TEXT);
        CREATE TABLE tried_bottles (name TEXT PRIMARY KEY, data TEXT, created_at TEXT);
        INSERT INTO rankings VALUES ('C', 'Rum', 9, '', ''), ('Typo C', 'Rum', 4, '', '');
        INSERT INTO tried_bottles VALUES ('Typo C', '{}', '');
        INSERT INTO elo_matches VALUES (1, 'l', 'Typo C', 'X', 'X', '');""")
    look = lambda: [conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ('rankings', 'tried_bottles', 'elo_matches', 'bottle_notes')]
    before = look()
    changes = {'csv': [], 'details': [], 'notes': [], 'distilleries': {'edit': [], 'add': []}, 'merges': [{'keep': 'C', 'gone': 'Typo C'}]}
    folder = fix.run(data, changes, True)[3]
    ranks, tried, matches, _ = look()
    assert [r[:3] for r in ranks] == [('C', 'Rum', 4)] and tried == [] and matches[0][2] == 'C'     # the better-tested place stays
    assert fix.run(data, changes, True)[2] == 0
    fix.run(data, fix.reverse(json.loads((folder / 'changes.json').read_text())), True)
    assert look() == before
