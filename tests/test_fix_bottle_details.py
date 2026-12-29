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


def test_the_real_list_is_well_formed():
    ch = json.loads((ROOT / 'tools' / 'bottle_details.json').read_text(encoding='utf-8'))
    assert {c['field'] for c in ch['csv']} <= fix.FIELDS
    for kind, key in (('csv', 'field'), ('details', 'key')):
        seen = [(c['bottle'], c[key]) for c in ch[kind]]
        assert len(seen) == len(set(seen))
        assert all(c['old'] != c['new'] for c in ch[kind])
