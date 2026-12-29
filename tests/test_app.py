"""Run with: python -m pytest tests   (works on a temporary copy of the data)."""
import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


def names(lloid):
    return [b['Name'] for b in lloid.load_inventory()]


@pytest.mark.parametrize('path', [
    '/', '/cocktails', '/cocktails/new', '/cocktails/deleted', '/inventory', '/leagues', '/taste',
    '/pantry', '/lists', '/settings', '/import', '/ask', '/find', '/bookshelf'])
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
    assert next(l for l in lloid._tastings.lists([]) if l['id'] == lid)['members'] == [keep]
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


# ── Substitutes ───────────────────────────────────────────────────────────────

JAMAICAN = bottle('Smith & Cross', 'Rum', 'Aged', Country='Jamaica', Age='NAS', ABV='57%')
BAJAN = bottle("Doorly's 8", 'Rum', 'Aged', Country='Barbados', Age='8', ABV='40%')
UNAGED = bottle('Wray & Nephew White Overproof', 'Rum', 'Unaged Overproof', Country='Jamaica', Age='Unaged', ABV='63%')
AVERNA = bottle('Amaro Averna', 'Amaro / Aperitif', 'Amaro', Country='Italy')
YELLOW = bottle('Yellow Chartreuse', 'Herbal / Spice Liqueur', 'Herbal Liqueur')
OTHER_JAMAICAN = bottle('Appleton Estate Signature Blend', 'Rum', 'Aged Rum', Country='Jamaica', ABV='40%')
NO, CLOSE, EXACT = 0, 1, 2


@pytest.mark.parametrize('ingredient, shelf, level', [
    ('Smith & Cross', [JAMAICAN], EXACT), ('Aged Jamaican Rum', [JAMAICAN], EXACT), ('Aged Rum', [JAMAICAN], EXACT),
    ('Aged Jamaican Rum', [BAJAN], NO), ('Aged Rum', [UNAGED], NO), ('El Dorado 12-Year Rum', [BAJAN], CLOSE),
    ('Amaro Montenegro', [AVERNA], CLOSE), ('Averna', [AVERNA], EXACT), ('Fernet-Branca', [AVERNA], NO),
    ('Green Chartreuse', [YELLOW], NO), ('Campari', [bottle('Aperol', 'Amaro / Aperitif', 'Bitter Aperitif')], NO),
    ('Campari', [bottle('Bruto Americano', 'Amaro / Aperitif', 'Bitter Aperitif')], CLOSE),
    ('Jalapeño-Infused Blanco Tequila', [bottle('Ocho', 'Agave Spirit', 'Blanco Tequila')], NO),
    ('Apricot Juice', [bottle('Orchard Apricot', 'Fruit Liqueur', 'Apricot Liqueur')], NO),
])
def test_levels(lloid, ingredient, shelf, level):
    assert lloid.make_availability_checker(shelf, {'standard': [], 'specialty': []})(ingredient)[0] == level


@pytest.mark.parametrize('available', [OTHER_JAMAICAN, UNAGED, BAJAN])
def test_wording_does_not_change_the_answer(lloid, available):
    """A recipe naming Smith & Cross and one asking for its kind agree on can / can't make."""
    shelf = [dict(JAMAICAN, in_stock=False), available]
    check = lloid.make_availability_checker(shelf, {'standard': [], 'specialty': []})
    assert bool(check('Smith & Cross')[0]) is bool(check('Aged Jamaican Rum')[0])


def test_premium_bottles_wait_for_premium_drinks(lloid):
    shelf = [dict(JAMAICAN, Use='Premium Cocktail')]
    check = lloid.make_availability_checker(shelf, {'standard': [], 'specialty': []})
    assert check('Aged Rum') == (NO, None) and check('Aged Rum', True)[0] == EXACT


def test_premium_review_changes_one_bottle(lloid, client):
    before = {b['Name']: b['Use'] for b in lloid.load_inventory()}
    name = next(n for n, use in before.items() if use == 'Premium Cocktail')
    client.post('/premium', data={'name': name, 'use': 'Cocktail'})
    after = {b['Name']: b['Use'] for b in lloid.load_inventory()}
    assert {n for n in after if after[n] != before[n]} == {name}


# ── Host and guests (last: these set a PIN on the shared test copy) ───────────

def test_guests_cannot_change_anything(lloid, client):
    assert client.post('/settings/pin', data={'pin': 'abc'}).status_code == 302
    assert not lloid._db.get_setting('host_pin_hash')
    client.post('/settings/pin', data={'pin': '4242'})
    guest = lloid.app.test_client()
    allowed = set()
    for rule in lloid.app.url_map.iter_rules():
        methods = rule.methods - {'GET', 'HEAD', 'OPTIONS'}
        if not methods or rule.endpoint == 'static':
            continue
        url = rule.build({a: 1 if a in ('history_id', 'comment_id', 'suggestion_id') else 'accept' if a == 'action' else 'x'
                          for a in rule.arguments})[1]
        for m in methods:
            if guest.open(url, method=m, json={}).status_code != 403:
                allowed.add(rule.endpoint)
    assert allowed == lloid.GUEST_ACTIONS
    for page in ('/settings', '/import', '/cocktails/new', '/premium', '/suggestions'):
        assert guest.get(page).status_code == 302
    for page in ('/', '/cocktails', '/inventory', '/pantry', '/lists', '/ask', '/find', '/host'):
        assert guest.get(page).status_code == 200
    assert client.get('/settings').status_code == 200      # the host still can


def test_wrong_pins_are_limited_and_right_pin_works(lloid):
    c = lloid.app.test_client()
    lloid._wrong_pins.clear()
    r = c.post('/host', data={'pin': '4242', 'next': '//evil.example'})
    assert r.location == '/' and c.get('/settings').status_code == 200
    bad = lloid.app.test_client()
    for _ in range(5):
        bad.post('/host', data={'pin': '0000'})
    bad.post('/host', data={'pin': '4242'})
    assert bad.get('/settings').status_code == 302
    lloid._wrong_pins.clear()


def test_guest_recipe_waits_for_the_host(lloid, client):
    lloid._wrong_pins.clear()
    guest, host = lloid.app.test_client(), lloid.app.test_client()
    host.post('/host', data={'pin': '4242'})
    recipe = {'name': 'Room 237', 'ingredients': [{'name': 'Gin', 'amount': '2', 'unit': 'oz'}],
              'is_local': 0, 'suggested_by': 'Wendy'}
    count = len(lloid._db.get_cocktails())
    assert guest.post('/ask/save', json=recipe).get_json()['suggested']
    assert len(lloid._db.get_cocktails()) == count
    assert b'Room 237' in host.get('/suggestions').data
    sid = lloid._db.get_suggestions()[0]['id']
    assert guest.post(f'/suggestions/{sid}/accept').status_code in (302, 403)
    host.post(f'/suggestions/{sid}/accept')
    saved = next(c for c in lloid._db.get_cocktails() if c['name'] == 'Room 237')
    assert saved['is_local'] and saved['creator'] == 'Wendy' and not lloid._db.get_suggestions()


def test_secret_key_is_not_the_public_default(lloid):
    assert len(lloid.app.secret_key) >= 32 and 'dev-key' not in lloid.app.secret_key


def test_adjusted_juice_does_not_cover_the_plain_juice(lloid):
    pantry = {'standard': [], 'specialty': [
        {'id': 'x', 'name': 'Pineapple Juice Adjusted to Lime', 'in_stock': True}]}
    stock = lloid.BarStock([], pantry)
    assert stock('Pineapple Juice')[0] == 0
    assert stock('Pineapple Juice Adjusted to Lime')[0] == 2


def test_egg_white_or_vegan_foamer(lloid, client):
    foamer = {'id': 'vegan-foamer', 'name': 'Vegan Foamer', 'recipe': '', 'in_stock': True}
    def level(name, eggs, foam):
        return lloid.BarStock([], {'standard': ['egg white'] if eggs else [], 'specialty': [{**foamer, 'in_stock': foam}]})(name)[0]
    assert level('Egg White', True, False) and level('Egg White', False, True)
    assert not level('Egg White', False, False)
    assert not level('Egg Yolk', False, True) and not level('Egg', False, True)

    before = lloid.load_pantry()
    drink = next(c for c in lloid._db.get_cocktails() if any(i['name'].lower() == 'egg white' for i in c['ingredients']))
    try:
        lloid.save_pantry({**before, 'specialty': [s for s in before['specialty'] if s['id'] != 'vegan-foamer'] + [foamer]})
        page = client.get(f"/cocktails/{drink['id']}").text
        assert '#card-vegan-foamer' in page and '½–¾ oz' in page
        assert f"/cocktails/{drink['id']}" in client.get('/pantry').text.split('card-vegan-foamer')[1]
    finally:
        lloid.save_pantry(before)
