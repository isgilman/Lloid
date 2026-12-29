"""House wording and the recipe clean-up script, on made-up data."""
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
TOOLS = ROOT / 'tools'


def load(name, folder=TOOLS):
    spec = importlib.util.spec_from_file_location(name, folder / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sys.path.insert(0, str(TOOLS))
H, clean = load('house_style', ROOT), load('clean_recipes')


def recipe(name='Test Sour', amount='0.75', steps='Shake all the ingredients with ice, then strain into a coupe. No garnish.', **k):
    return {'name': name, 'source': 'X', 'glass': 'Coupe', 'method': 'Shake', 'garnish': '', 'instructions': steps, 'notes': '', 'tags': [],
            'ingredients': [{'name': 'lemon juice', 'amount': amount, 'unit': 'oz', 'notes': ''},
                            {'name': 'Demerara Syrup', 'amount': '1/2', 'unit': 'oz', 'notes': ''}], **k}


@pytest.mark.parametrize('old, new', [
    ('Shake all the ingredients with ice, then double strain into a coupe. No garnish.', 'Shake with ice. Double strain into a chilled coupe.'),
    ('Stir all the ingredients over ice, then strain into a double rocks glass over 1 large ice cube.',
     'Stir with ice until chilled. Strain into a double rocks glass over a large ice cube.'),
    ('Shake with ice, then strain into a highball glass filled with ice cubes.', 'Shake with ice. Strain into a highball glass over cracked ice.'),
])
def test_steps(old, new):
    assert H.steps(old) == new
    assert H.steps(new) == new


@pytest.mark.parametrize('old, new', [
    ('Demerara Syrup', 'Turbinado Syrup'), ('Cinnamon Bark Syrup', 'Cinnamon Syrup'), ('Acacia Honey Syrup', 'Honey Syrup'),
    ('Cane Sugar Syrup', 'Cane Syrup'), ('Aged Demerara Rum', 'Aged Demerara Rum'), ('Passionfruit Syrup', 'Passion Fruit Syrup')])
def test_ingredient_names(old, new):
    assert H.ingredient({'name': old, 'amount': '1', 'unit': 'oz'})['name'] == new


def test_corrections_are_already_in_house_style():
    todo = json.loads((TOOLS / 'clean_recipes.json').read_text(encoding='utf-8'))
    for c in todo['additions']:
        assert H.recipe(c) == c
    for c in todo['corrections']:
        for g in c['set'].get('ingredients', []):
            assert H.ingredient(g) == g, c['id']
    kept, dropped = {m['keep'] for m in todo['merges']}, {x for m in todo['merges'] for x in m['drop']}
    assert not kept & dropped


@pytest.fixture
def data(tmp_path):
    conn = sqlite3.connect(tmp_path / 'lloid.db')
    conn.executescript('''
        CREATE TABLE cocktails (id TEXT PRIMARY KEY, name TEXT, data TEXT, is_local INTEGER, created_at TEXT, updated_at TEXT);
        CREATE TABLE cocktail_history (history_id INTEGER PRIMARY KEY AUTOINCREMENT, cocktail_id TEXT, name TEXT, data TEXT, action TEXT, saved_at TEXT, note TEXT);
        CREATE TABLE feedback (cocktail_id TEXT PRIMARY KEY, tried INTEGER DEFAULT 0, rating TEXT, favorited INTEGER DEFAULT 0, updated_at TEXT);
        CREATE TABLE list_items (id INTEGER PRIMARY KEY AUTOINCREMENT, list_id TEXT, cocktail_id TEXT, added_at TEXT, UNIQUE(list_id, cocktail_id));
        CREATE TABLE cocktail_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, cocktail_id TEXT, body TEXT, created_at TEXT);
        CREATE TABLE recently_viewed (cocktail_id TEXT PRIMARY KEY, viewed_at TEXT);
        CREATE TABLE bottle_notes (bottle_name TEXT, nose TEXT, palate TEXT, finish TEXT, flavor_tags TEXT);
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);''')
    rows = {'wrong': (recipe(), 0), 'edited': (recipe('Edited', '1'), 0), 'mine': (recipe('Mine', steps='Shake it MY way.'), 1),
            'keep': (recipe('Twin'), 0), 'drop': (recipe('Twin'), 0)}
    for i, (d, local) in rows.items():
        conn.execute('INSERT INTO cocktails VALUES (?,?,?,?,?,?)', (i, d['name'], json.dumps(d), local, '2026-01-01', 'x'))
    conn.execute("INSERT INTO cocktail_history (cocktail_id, name, data, action, saved_at) VALUES ('mine','Mine',?,'create','x')", (json.dumps(recipe('Mine')),))
    conn.execute("INSERT INTO feedback VALUES ('drop', 1, 'like', 0, 'x')")
    conn.execute("INSERT INTO list_items (list_id, cocktail_id, added_at) VALUES ('l', 'drop', 'x')")
    conn.execute("INSERT INTO cocktail_comments (cocktail_id, body, created_at) VALUES ('drop', 'nice', 'x')")
    conn.execute("INSERT INTO bottle_notes VALUES ('B', 'vanilla, Pineapple , pineapple', 'Creme brulee', '', '[\"value\"]')")
    conn.execute("INSERT INTO settings VALUES ('custom_flavor_tags', '{\"Texture & Other\": [{\"value\": \"value\", \"label\": \"Value\"}]}')")
    conn.commit()
    conn.close()
    clean.dump(tmp_path / 'cocktails.json', {'cocktails': [{'id': i, **d, 'created_at': '2026-01-01'} for i, (d, _) in rows.items()]})
    clean.dump(tmp_path / 'pantry.json', {'standard': ['demerara syrup', 'salt'], 'standard_out_of_stock': [], 'specialty': [{'id': 'p', 'name': 'Passionfruit Syrup'}]})
    return tmp_path


def fix(i, old, amount='½'):
    right = H.recipe(recipe(old['name'], amount))
    return {'id': i, 'was': clean.fingerprint(old), 'set': {'ingredients': right['ingredients']}}


TODO = {'corrections': [fix('wrong', recipe()), fix('edited', recipe('Edited', '9')), fix('mine', recipe('Mine', steps='Shake it MY way.'))],
        'merges': [{'keep': 'keep', 'drop': ['drop']}],
        'additions': [{'id': 'new', **H.recipe(recipe('New'))}]}


def run(data, todo=TODO):
    conn = sqlite3.connect(data / 'lloid.db')
    p = clean.plan(conn, data, todo)
    folder = clean.apply(conn, data, p) if clean.changes(p) else None
    clean.close(conn)
    return p, folder


def rows(data, sql):
    conn = sqlite3.connect(data / 'lloid.db')
    out = conn.execute(sql).fetchall()
    conn.close()
    return out


def test_apply_repeat_and_undo(data):
    before = {t: sorted(rows(data, f'SELECT * FROM {t}'), key=str) for t in ('bottle_notes', 'settings')}
    recipes = rows(data, 'SELECT id, name, data, is_local FROM cocktails ORDER BY id')
    files = {f: (data / f).read_text() for f in ('cocktails.json', 'pantry.json')}
    p, folder = run(data)
    now = {i: json.loads(d) for i, d in rows(data, 'SELECT id, data FROM cocktails')}
    assert set(now) == {'wrong', 'edited', 'mine', 'keep', 'new'}
    assert now['wrong']['ingredients'][0] == {'name': 'Lemon Juice', 'amount': '½', 'unit': 'oz', 'notes': ''}
    assert now['edited']['ingredients'][0]['amount'] == '1' and p['skipped'] == ['Edited']   # edited since the check: wording only
    assert now['mine']['instructions'] == 'Shake it MY way.' and now['mine']['ingredients'][0]['amount'] == '½'
    assert rows(data, 'SELECT cocktail_id, tried, rating FROM feedback') == [('keep', 1, 'like')]
    assert rows(data, 'SELECT cocktail_id FROM list_items') == [('keep',)] == rows(data, 'SELECT cocktail_id FROM cocktail_comments')
    assert rows(data, "SELECT action FROM cocktail_history WHERE cocktail_id='drop'") == [('delete',)]
    shared = {c['id']: c for c in json.loads((data / 'cocktails.json').read_text())['cocktails']}
    assert 'drop' not in shared and shared['wrong']['ingredients'] == now['wrong']['ingredients'] and 'new' in shared
    pantry = json.loads((data / 'pantry.json').read_text())
    assert pantry['standard'] == ['turbinado syrup', 'salt'] and pantry['specialty'][0]['name'] == 'Passion Fruit Syrup'
    assert json.loads(rows(data, 'SELECT flavor_tags FROM bottle_notes')[0][0]) == ['crème-brûlée', 'pineapple', 'vanilla']

    assert run(data)[1] is None

    conn = sqlite3.connect(data / 'lloid.db')
    assert clean.undo(conn, data, folder) == []
    clean.close(conn)
    assert rows(data, 'SELECT id, name, data, is_local FROM cocktails ORDER BY id') == recipes
    assert {t: sorted(rows(data, f'SELECT * FROM {t}'), key=str) for t in before} == before
    assert {f: (data / f).read_text() for f in files} == files
    assert rows(data, "SELECT cocktail_id FROM cocktail_comments") == [('drop',)]


def test_a_deleted_addition_stays_deleted(data):
    run(data)
    conn = sqlite3.connect(data / 'lloid.db')
    conn.execute("DELETE FROM cocktails WHERE id='new'")
    clean.close(conn)
    p, _ = run(data)
    assert not any(c['id'] == 'new' for c in p['cocktails'])


def test_undo_keeps_a_pantry_changed_since(data):
    _, folder = run(data)
    clean.dump(data / 'pantry.json', {'standard': ['gin'], 'specialty': []})
    conn = sqlite3.connect(data / 'lloid.db')
    assert clean.undo(conn, data, folder) == ['pantry.json']
    clean.close(conn)
    assert json.loads((data / 'pantry.json').read_text())['standard'] == ['gin']


def test_monthly_tidy(data):
    conn = sqlite3.connect(data / 'lloid.db')
    conn.execute("INSERT INTO cocktail_history (cocktail_id, name, data, action, saved_at, note) VALUES ('keep','Twin',?,'update','x','restored from history')", (json.dumps(recipe('Twin')),))
    conn.execute("UPDATE bottle_notes SET flavor_tags='[\"figs\", \"smoky\"]'")
    clean.close(conn)
    first = clean.tidy(data / 'lloid.db', data)
    assert first['recipes'] == ['Edited', 'Mine', 'Test Sour', 'Twin'] and first['bottles'] == ['B']
    now = {i: json.loads(d) for i, d in rows(data, 'SELECT id, data FROM cocktails')}
    assert now['wrong']['ingredients'][0]['amount'] == '¾'                  # wording only, never another amount
    assert now['mine']['instructions'] == 'Shake it MY way.'
    assert now['keep'] == recipe('Twin')                                    # put back by hand, so left alone
    assert rows(data, 'SELECT flavor_tags FROM bottle_notes')[0][0] == '["fig", "smoky"]'     # hand-picked tags stay
    assert clean.tidy(data / 'lloid.db', data) == {'recipes': [], 'bottles': [], 'folder': ''}


def test_questions(data):
    conn = sqlite3.connect(data / 'lloid.db')
    for i, name in enumerate(['Orgeat Sirup', 'Orgeat Syrup', 'Orgeat Syrup', 'Orgeat Syrup']):
        d = {**recipe(f'Q{i}', steps='Shake and strain into a.' if i == 1 else 'Shake.'), 'ingredients': [{'name': name}]}
        conn.execute('INSERT INTO cocktails VALUES (?,?,?,0,?,?)', (f'q{i}', d['name'], json.dumps(d), 'x', 'x'))
    texts = [q['text'] for q in clean.questions(conn)]
    conn.close()
    assert texts == ['The steps for Q1 seem to stop halfway.', 'Twin has 2 entries.', 'Is “Orgeat Sirup” the same as “Orgeat Syrup”?']


def test_app_saves_in_house_wording(lloid, client):
    form = {'name': 'House Test', 'method': 'Shake', 'instructions': 'Shake all the ingredients with ice, then strain into a coupe. No garnish.',
            'ingredient_name': ['cinnamon bark syrup'], 'ingredient_amount': ['0.75'], 'ingredient_unit': ['ounces'], 'ingredient_notes': ['']}
    cid = client.post('/cocktails/new', data=form).headers['Location'].rsplit('/', 1)[1]
    got = lloid._db.get_cocktail(cid)
    tidy = 'Shake with ice. Strain into a chilled coupe.'
    assert got['ingredients'] == [{'name': 'Cinnamon Syrup', 'amount': '¾', 'unit': 'oz', 'notes': ''}]
    assert (got['instructions'], got['method'], got['glass']) == (tidy, 'Shaken', 'Coupe')
    client.post(f'/cocktails/{cid}/edit', data=form)                        # typed the same way again: Ian's words win
    assert lloid._db.get_cocktail(cid)['instructions'] == form['instructions']
    r = client.post('/import/save', json=[{'name': 'Odd', 'ingredients': [{'name': 'gin', 'amount': 2, 'unit': None}], 'tags': None, 'garnish': None, 'instructions': None}])
    assert r.json['success']
    saved = lloid._db.get_cocktail(r.json['saved'][0]['id'])
    assert saved['ingredients'][0]['name'] == 'Gin' and saved['ingredients'][0]['amount'] == '2'
    r = client.post('/import/save', json=[{'name': 'Odder', 'ingredients': [{'name': 5}], 'tags': 'sour', 'instructions': ['a', 'b']}])
    assert lloid._db.get_cocktail(r.json['saved'][0]['id'])['instructions'] == 'A b.'


def test_monthly_run_waits_for_the_first_clean_up(lloid, client):
    assert lloid.tidy_if_due() is False
    conn = lloid._db._connect()
    conn.execute("INSERT INTO cocktail_history (cocktail_id, name, data, action, saved_at, note) VALUES ('x','X','{}','update','x',?)", (lloid.clean_recipes.NOTE,))
    conn.commit()
    conn.close()
    assert lloid.tidy_if_due() is True and lloid.tidy_if_due() is False
    assert client.get('/tidy').status_code == client.get('/').status_code == 200


def test_credits(data):
    credits = load('fix_credits')
    fixes = [{'id': i, 'name': i, 'was': {'creator': ''}, 'set': {'creator': 'Ann (Bar, Town)'}, 'why': ''} for i in ('wrong', 'mine', 'gone')]
    fixes.append({'id': 'keep', 'name': 'keep', 'was': {'creator': 'Someone'}, 'set': {'creator': 'Bo'}, 'why': ''})
    conn = sqlite3.connect(data / 'lloid.db')
    before = rows(data, 'SELECT id, name, data FROM cocktails ORDER BY id')
    p = credits.plan(conn, data, fixes)
    assert ([c['id'] for c in p['cocktails']], [f['id'] for f in p['held']], len(p['skipped'])) == (['wrong'], ['mine'], 1)
    folder = clean.apply(conn, data, p, credits.NOTE)
    assert not credits.plan(conn, data, fixes)['cocktails']
    assert [c['id'] for c in credits.plan(conn, data, fixes, personal=True)['cocktails']] == ['mine']
    assert clean.undo(conn, data, folder) == []
    clean.close(conn)
    assert rows(data, 'SELECT id, name, data FROM cocktails ORDER BY id') == before


def test_a_bar_is_one_creator():
    assert H.creator('The Port of Call, Mystic, CT') == 'The Port of Call (Mystic, CT)'
    for same in ('Ann Lee, Bo Kim and Cy Poe (NoMad, NYC)', 'Ann Lee, Bo Kim', 'Ian', ''):
        assert H.creator(same) == same
