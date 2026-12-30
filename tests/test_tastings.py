"""Tastings, rankings and bottles that are not on the shelf."""
import json

import pytest


@pytest.fixture
def T(lloid):
    return lloid._tastings


def taste(client, name, tid='tasting-1', **kw):
    return client.post('/tastings/save', json={
        'id': tid, 'date': '2026-12-28', 'stages': [{'s': {'Sweet': 3}, 'f': ['banana']}, {}, {}],
        'bottle': {'Name': name, 'Category': 'Rum', **kw.pop('fields', {})}, **kw})


def test_tasting_away_from_the_shelf(lloid, client, T):
    shelf = len(lloid.load_inventory())
    r = taste(client, 'Bar Rum 9', verdict='love', place='A bar', fields={'Country': 'Jamaica', 'barcode': '5000267024011'})
    assert r.get_json() == {'success': True, 'bottle': 'Bar Rum 9', 'tags': None}
    assert len(lloid.load_inventory()) == shelf                  # so Can Make is unchanged
    assert 'Bar Rum 9' in lloid.known_bottle_names()             # so a lookup finds it again
    assert taste(client, 'bar rum 9').get_json()['bottle'] == 'Bar Rum 9'
    assert len([t for t in T.everything() if t['b'] == 'Bar Rum 9']) == 1       # same id, no double
    assert T.get_tried('Bar Rum 9')['Country'] == 'Jamaica'      # a later save never blanks details

    assert client.post('/bottles/tried/shelve', json={'name': 'Bar Rum 9'}).get_json()['success']
    row = next(b for b in lloid.load_inventory() if b['Name'] == 'Bar Rum 9')
    assert (row['Country'], row['Use']) == ('Jamaica', 'Cocktail')
    assert T.get_tried('Bar Rum 9') is None

    client.post('/inventory/delete', data={'Name': 'Bar Rum 9'})  # finished the bottle
    assert T.get_tried('Bar Rum 9')['Country'] == 'Jamaica'
    assert any(t['b'] == 'Bar Rum 9' for t in T.everything())


def test_bad_tastings_are_refused_or_cleaned(client, T):
    assert taste(client, '').status_code == 400
    assert taste(client, 'X', tid='../../x').status_code == 400
    assert T.clean_stages([{'s': {'Sweet': 9, 'Oak': 2, 'Funky': True}, 'f': ['a', 'a', ' ']}]) == [
        {'s': {'Oak': 2}, 'f': ['a']}, {'s': {}, 'f': []}, {'s': {}, 'f': []}]


def test_one_order_feeds_every_list(client, T):
    for i, n in enumerate(['R1', 'R2', 'R3']):
        taste(client, n, tid=f'rank-test-{i}', fields={'Country': 'Jamaica' if n != 'R2' else 'Cuba'})
    lid = client.post('/leagues/create', data={'name': 'Favorites'}).get_json()['league']['id']
    client.post('/leagues/create', data={'name': 'Jamaican Rum'})
    client.post(f'/leagues/{lid}/member', json={'name': 'R2', 'on': True})

    def place(name, before=None, matches=()):
        return client.post('/rankings/place', json={'name': name, 'before': before, 'matches': matches}).get_json()
    place('R1'), place('R2')
    got = place('R3', 'R1', [['R1', 'win'], ['R2', 'same'], ['nobody', 'win']])
    assert [n for n in got['order'] if n in ('R1', 'R2', 'R3')] == ['R3', 'R1', 'R2']
    lists = {l['name']: l['members'] for l in got['lists']}
    assert {'R1', 'R3'} <= set(lists['Jamaican Rum']) and 'R2' not in lists['Jamaican Rum']
    assert lists['Favorites'] == ['R2']
    assert client.post('/leagues/jamaican-rum/member', json={'name': 'R2', 'on': True}).status_code == 404

    client.post('/bottles/tried/save', json={'was': 'R1', 'bottle': {'Name': 'R1 renamed', 'Category': 'Gin'}, 'exact': True})
    assert T.orders()['Gin'] == ['R1 renamed']                   # a new category moves its rank
    assert T.get_tried('R1 renamed').get('Country') in ('', None)
    assert any(t['b'] == 'R1 renamed' for t in T.everything())


def test_old_scores_become_the_first_order(lloid, T):
    with lloid._db._connect() as conn:
        for t in ('rankings', 'league_members', 'leagues'):
            conn.execute(f'DELETE FROM {t}')
        conn.executemany("INSERT INTO leagues VALUES (?,?,?,?,'x')", [
            ('cat-rum', 'Rum', 1, 'Rum'), ('apple', 'Apple', 0, None)])
        conn.executemany('INSERT INTO league_members VALUES (?,?,?,5,?)', [
            ('cat-rum', 'Low', 1200, 'okay'), ('cat-rum', 'High', 1700, 'love'), ('cat-rum', 'Gone', 1500, 'like'),
            ('apple', 'Calvados A', 1400, 'like'), ('apple', 'High', 1000, 'love')])
        conn.commit()
    T._seed([{'Name': 'Low', 'Category': 'Rum'}, {'Name': 'High', 'Category': 'Rum'}, {'Name': 'Calvados A', 'Category': 'Calvados'}])
    assert T.orders() == {'Rum': ['High', 'Gone', 'Low'], 'Calvados': ['Calvados A']}
    assert T.verdicts()['High'] == 'love'
    assert T.get_tried('Gone')['Category'] == 'Rum'


def test_guests_see_rankings_but_not_tastings(lloid, client):
    from werkzeug.security import generate_password_hash
    taste(client, 'Private Rum', tid='secret-one', comment='only for Ian')
    lloid._db.set_setting('host_pin_hash', generate_password_hash('1234'))
    try:
        guest = lloid.app.test_client()
        page = guest.get('/leagues')
        assert page.status_code == 200 and b'only for Ian' not in page.data
        assert guest.get('/taste').status_code == 302
        for url in ('/tastings/save', '/rankings/place', '/bottles/tried/shelve', '/leagues/x/member'):
            assert guest.post(url, json={}).status_code == 403
    finally:
        lloid._db.set_setting('host_pin_hash', '')


def test_flavor_tree_is_three_levels(lloid):
    tree = json.loads((lloid.DATA_DIR.parent / 'static' / 'flavor-tree.json').read_text(encoding='utf-8'))
    words = [w for groups in tree.values() for words in groups.values() for w in words]
    assert len(words) == len(set(words)) and len(tree) == 12


def test_first_start_backs_up_the_database(lloid, T):
    copies = list(T._db.DB_PATH.parent.glob('lloid-backup-*-before-rankings.db'))
    assert len(copies) == 1                                      # and not again on later starts
    T.init(lloid.load_inventory())
    assert list(T._db.DB_PATH.parent.glob('lloid-backup-*-before-rankings.db')) == copies


def test_shelf_tags_show_on_the_tasting_page(lloid, client, T):
    name = lloid.load_inventory()[0]['Name']
    lloid._db.set_bottle_note(name, spirit_details={'distilleries': ['hampden-estate']}, flavor_tags=['spicy-heat', 'dark-chocolate', 'briny', 'value'])
    page = client.get('/taste').get_data(as_text=True)
    data = json.JSONDecoder().raw_decode(page[page.index('const TASTE = ') + 14:])[0]
    assert data['tags'][name] == ['spicy', 'dark chocolate', 'brine']
    assert next(b for b in data['bottles'] if b['n'] == name)['dis'] == 'Hampden Estate'
    assert next(b for b in data['bottles'] if b['n'] == name)['ds'] == ['Hampden Estate']         # for the distillery filter
    assert any(t['b'] == name for t in data['tastings'])          # listed even without written notes
    assert lloid._db.get_all_bottle_notes()[name]['flavor_tags'][0] == 'spicy-heat'    # stored tags untouched


def test_tasting_flavors_become_shelf_tags(lloid, client, T):
    name, note = lloid.load_inventory()[1]['Name'], lloid._db
    note.set_bottle_note(name, nose='Old words', flavor_tags=['briny'])
    dated = note.get_all_bottle_notes()[name]['updated_at']

    def save(*flavors):
        return client.post('/tastings/save', json={'id': 'tags-test-1', 'date': '2026-12-28', 'bottle': {'Name': name},
                                                   'stages': [{'f': list(flavors)}, {}, {}]}).get_json()['tags']
    tags = lambda: note.get_bottle_note(name)['flavor_tags']
    assert save('salty', 'spicy', 'dried figs', 'dry', 'Pine sap') == ['brine', 'spicy', 'dried figs', 'pine sap']
    assert tags() == ['briny', 'spicy-heat', 'fig', 'pine-sap']          # one spelling, no near-doubles
    note.set_bottle_note(name, flavor_tags=['briny', 'fig'])             # taken off on the Shelf page
    save('salty', 'spicy', 'dried figs', 'banana')
    assert tags() == ['briny', 'fig', 'banana']                          # an edit doesn't bring it back
    assert note.get_all_bottle_notes()[name]['updated_at'] >= dated
    page = client.get('/taste').get_data(as_text=True)
    data = json.JSONDecoder().raw_decode(page[page.index('const TASTE = ') + 14:])[0]
    assert len([t for t in data['tastings'] if t['b'] == name]) == 2     # the old words and this tasting
    note.set_bottle_note(name, nose='')
    page = client.get('/taste').get_data(as_text=True)
    data = json.JSONDecoder().raw_decode(page[page.index('const TASTE = ') + 14:])[0]
    assert len([t for t in data['tastings'] if t['b'] == name]) == 1     # tags alone don't make a second one
    T.delete('tags-test-1')

    taste(client, 'Bar Rum Tags', tid='tags-test-2')
    assert client.post('/bottles/tried/shelve', json={'name': 'Bar Rum Tags'}).get_json()['tags'] == ['banana']


def test_taste_page_carries_spirit_details(lloid, client):
    name = lloid.load_inventory()[2]['Name']
    lloid._db.set_bottle_note(name, spirit_details={'still_type': ['pot'], 'notes': 'Made in a shed'})
    page = client.get('/taste').get_data(as_text=True)
    data = json.JSONDecoder().raw_decode(page[page.index('const TASTE = ') + 14:])[0]
    assert next(b for b in data['bottles'] if b['n'] == name)['sd'] == {'still_type': ['pot'], 'notes': 'Made in a shed'}


def bottle_data(c, name):
    page = c.get('/bottle', query_string={'name': name})
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    return json.JSONDecoder().raw_decode(text[text.index('const TASTE = ') + 14:])[0]


def test_one_page_for_every_bottle(lloid, client):
    taste(client, 'Page Rum', tid='page-rum-1', comment='only for Ian')
    shelf = lloid.load_inventory()[3]['Name']
    lloid._db.set_bottle_note(shelf, in_stock=False, nose='Shelf nose', flavor_tags=['briny'])
    data = bottle_data(client, shelf)
    mine = next(b for b in data['bottles'] if b['n'] == shelf)
    assert mine['st'] is False and mine['use'] and data['view'] == 'bottle'
    assert not next(b for b in bottle_data(client, 'Page Rum')['bottles'] if b['n'] == 'Page Rum')['own']
    assert client.get('/bottle?name=Nope').status_code == 302
    edit = client.get('/bottles/edit', query_string={'name': shelf})
    assert edit.status_code == 200 and 'Shelf nose' in edit.get_data(as_text=True)
    assert client.get('/bottles/edit?name=Page+Rum').status_code == 302      # not on the shelf


def test_guests_see_the_shelf_side_of_a_bottle(lloid, client):
    from werkzeug.security import generate_password_hash
    name = lloid.load_inventory()[4]['Name']
    lloid._db.set_bottle_note(name, nose='Shelf nose', flavor_tags=['briny'])
    taste(client, name, tid='guest-page-1', comment='only for Ian', verdict='love')
    taste(client, 'Page Rum', tid='guest-page-2', comment='only for Ian')
    lloid._db.set_bottle_note('Page Rum', nose='private words')
    lloid._db.set_setting('host_pin_hash', generate_password_hash('1234'))
    try:
        guest = lloid.app.test_client()
        data = bottle_data(guest, name)
        assert data['tags'][name][0] == 'brine' and data['verdicts'] == {}
        assert [t['x'][0]['f'] for t in data['tastings'] if t['b'] == name] == [['shelf nose']]
        assert all(t['old'] for t in data['tastings'])
        assert 'only for Ian' not in json.dumps(data) and 'private words' not in json.dumps(data)
        assert guest.get('/bottles/edit', query_string={'name': name}).status_code == 302
    finally:
        lloid._db.set_setting('host_pin_hash', '')
