"""Run with: python -m pytest tests   (works on a temporary copy of the data)."""
import csv
import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope='module')
def lloid(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('lloid')
    for name in ('app.py', 'db.py'):
        shutil.copy(ROOT / name, tmp)
    for name in ('templates', 'static'):
        shutil.copytree(ROOT / name, tmp / name, ignore=shutil.ignore_patterns('books'))
    (tmp / 'Data').mkdir()
    for name in ('bar_inventory.csv', 'cocktails.json', 'distilleries.json', 'pantry.json'):
        shutil.copy(ROOT / 'Data' / name, tmp / 'Data')
    sys.path.insert(0, str(tmp))
    app = importlib.import_module('app')
    assert Path(app.__file__).parent == tmp   # never touch the real data
    yield app
    sys.path.remove(str(tmp))


@pytest.fixture
def client(lloid):
    return lloid.app.test_client()


def names(lloid):
    return [b['Name'] for b in lloid.load_inventory()]


@pytest.mark.parametrize('path', [
    '/', '/cocktails', '/cocktails/new', '/cocktails/deleted', '/inventory', '/leagues',
    '/pantry', '/lists', '/settings', '/import', '/ask', '/bookshelf'])
def test_pages_load(client, path):
    assert client.get(path).status_code == 200


def test_every_recipe_page_loads(lloid, client):
    for c in lloid._db.get_cocktails()[::20]:
        assert client.get(f"/cocktails/{c['id']}").status_code == 200, c['name']


@pytest.mark.parametrize('staple, ingredient, covered', [
    ('orange', 'orange liqueur', False), ('orange', 'orange twist', True),
    ('orange', 'orange blossom water', False), ('lemons', 'lemon twist', True),
    ('limes', 'lime cordial', False), ('water', 'rose water', False),
    ('water', 'hot water', True), ('jalapeno', 'jalapeno infused blanco tequila', False),
    ('orange bitters', 'orange bitters', True), ('mint', 'mint sprig', True),
])
def test_pantry_staples(lloid, staple, ingredient, covered):
    assert lloid.pantry_staple_matches(staple, ingredient) is covered


def bottle(name, category, style, **kw):
    return {'Name': name, 'Category': category, 'Style': style, 'Use': 'Cocktail', 'in_stock': True, **kw}


@pytest.mark.parametrize('ingredient, shelf, found', [
    ('Champagne', bottle('Trijol VS', 'Brandy', 'Cognac', Country='France', Region='Grande Champagne'), False),
    ('Green Chartreuse', bottle('Bénédictine D.O.M.', 'Liqueur', 'Herbal Liqueur'), False),
    ('Benedictine', bottle('Bénédictine D.O.M.', 'Liqueur', 'Herbal Liqueur'), True),
    ('Sloe Gin', bottle("Hendrick's", 'Other Spirit', 'Gin'), False),
    ('Pear Brandy', bottle('Caravedo', 'Brandy', 'Pisco'), False),
    ('Unaged Rum', bottle('Old One', 'Rum', 'Rum', Age='12'), False),
    ('Aged Jamaican Rum', bottle('Old One', 'Rum', 'Rum', Age='12', Country='Jamaica'), True),
])
def test_bottle_matching(lloid, ingredient, shelf, found):
    check = lloid.make_availability_checker([shelf], {'standard': [], 'specialty': []})
    assert bool(check(ingredient)[0]) is found


@pytest.mark.parametrize('raw, shown', [
    ('0.75', '¾'), ('1 1/2', '1½'), ('3/4', '¾'), ('2', '2'), ('2–3', '2–3'),
    ('1.1', '1.1'), ('', ''), ('a pinch', 'a pinch')])
def test_amounts(lloid, raw, shown):
    assert lloid.format_amount(raw) == shown


def test_stale_page_cannot_edit_or_delete_the_wrong_bottle(lloid, client):
    rows = lloid.load_inventory()
    first, second = rows[0]['Name'], rows[1]['Name']
    # The page thinks `second` is still on row 0.
    r = client.post('/inventory/update', data={**rows[1], 'index': 0, 'original_name': second, 'ABV': '41%'})
    assert r.get_json()['success']
    after = lloid.load_inventory()
    assert after[0]['Name'] == first and after[1]['ABV'] == '41%'
    client.post('/inventory/delete', data={'index': 0, 'Name': 'No such bottle'})
    assert names(lloid)[0] == first
    r = client.post('/inventory/update', data={'index': 0, 'original_name': 'Gone', 'Name': 'X'})
    assert r.status_code == 409


def test_duplicate_bottle_refused(lloid, client):
    before = names(lloid)
    client.post('/inventory/add', data={'Name': before[0].upper()})
    assert names(lloid) == before


def test_merge_keeps_rankings(lloid, client):
    keep, gone = names(lloid)[2:4]
    lid = client.post('/leagues/create', data={'name': 'Merge test'}).get_json()['league']['id']
    with lloid._db._connect() as conn:
        conn.execute("INSERT INTO league_members (league_id, bottle_name, elo_score, match_count) "
                     "VALUES (?,?,1700,9)", (lid, gone))
    r = client.post('/api/bottles/merge', json={'keep': keep, 'remove': gone})
    assert r.get_json()['success']
    members = lloid._db.get_league(lid)['members']
    assert [(m['bottle_name'], m['match_count']) for m in members] == [(keep, 9)]
    assert gone not in names(lloid)


def test_sync_skips_unchanged_and_protects_personal(lloid, client):
    db = lloid._db
    def count():
        with db._connect() as conn:
            return conn.execute('SELECT COUNT(*) FROM cocktail_history').fetchone()[0]
    with db._connect() as conn:
        cid = conn.execute('SELECT id FROM cocktails LIMIT 1').fetchone()[0]
        conn.execute("UPDATE cocktails SET is_local=1, data=json_set(data, '$.name', 'Mine') WHERE id=?", (cid,))
    before = count()
    client.post('/cocktails/sync')
    assert count() == before
    assert db.get_cocktail(cid)['name'] == 'Mine'


def test_apostrophes_survive_in_confirms(lloid, client):
    c = next(c for c in lloid._db.get_cocktails() if "'" in c['name'])
    html = client.get(f"/cocktails/{c['id']}").get_data(as_text=True)
    assert 'data-confirm="Delete ' in html
    assert "return confirm('" not in html


def test_debugger_is_off_by_default():
    assert "debug=os.environ.get('LLOID_DEBUG') == '1'" in (ROOT / 'app.py').read_text()


def test_gzip(client):
    r = client.get('/cocktails', headers={'Accept-Encoding': 'gzip'})
    assert r.headers['Content-Encoding'] == 'gzip' and len(r.data) < 200_000


def test_csv_stays_well_formed(lloid):
    with open(lloid.INVENTORY_FILE, newline='', encoding='utf-8') as f:
        assert csv.DictReader(f).fieldnames == lloid.INVENTORY_FIELDS
    json.loads(lloid.PANTRY_FILE.read_text(encoding='utf-8'))
