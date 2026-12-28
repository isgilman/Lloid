"""Bottle lookup, with Claude and the barcode databases replaced by canned answers."""
import io
import json

import pytest

import bottle_lookup as bl

DISTILLERIES = [
    {'id': 'hampden', 'name': 'Hampden Estate', 'region': 'Trelawny', 'country': 'Jamaica'},
    {'id': 'long-pond', 'name': 'Long Pond Distillery', 'region': 'Trelawny', 'country': 'Jamaica'},
    {'id': 'mgp', 'name': 'MGP Ingredients', 'region': 'Lawrenceburg, Indiana', 'country': 'USA'},
    {'id': 'havana', 'name': 'Cuba Ron S.A. (Havana Club)', 'region': 'Mayabeque', 'country': 'Cuba'},
]
HAMPDEN = {'Name': 'Hampden Estate 8 Year', 'Category': 'Rum', 'Style': 'Aged Rum', 'Age': '8 years',
           'ABV': '46.0 % vol', 'Country': '', 'Region': '', 'Producer': '',
           'distillery': {'name': 'Hampden Estate', 'city': '', 'region': '', 'country': ''},
           'spirit_details': {'still_type': ['Pot'], 'mash_bill': [], 'barrel_type': '', 'notes': ''},
           'barcode': '', 'shelf_match': '', 'from_label': ['Name', 'Age', 'ABV', 'distillery']}


@pytest.fixture
def ask(lloid, monkeypatch):
    """Queue replies; records what was asked."""
    calls, replies = [], []
    lloid._db.set_setting('host_pin_hash', '')     # another test may have set a PIN

    def fake(content, **kwargs):
        calls.append((content, kwargs))
        return dict(replies.pop(0)), kwargs.get('tools') and [{'url': 'https://example.com/a', 'title': 'A'}] or []
    monkeypatch.setattr(lloid, '_ask_about_bottle', fake)
    monkeypatch.setattr(bl, '_get_json', lambda url: {})
    monkeypatch.setattr(bl, 'barcode_title', lambda code: '')
    return calls, replies


def photo(**data):
    return {'image': (io.BytesIO(b'jpeg'), 'bottle.jpg', 'image/jpeg'), **data}


@pytest.mark.parametrize('code, tidy', [
    ('080686834106', '0080686834106'), ('036000291452', '0036000291452'), ('5 010677 850100', '5010677850100'),
    ('036000291453', ''), ('hello', ''), (None, '')])
def test_barcode_checksum(code, tidy):
    assert bl.tidy_barcode(code) == tidy


@pytest.mark.parametrize('fn, raw, tidy', [
    (bl.tidy_age, '12 Years Old', '12'), (bl.tidy_age, '8 years', '8'), (bl.tidy_age, 'NAS', 'NAS'),
    (bl.tidy_age, '4-5 years', '4-5 years'), (bl.tidy_abv, '46.0 % vol', '46%'), (bl.tidy_abv, '57,18%', '57.18%'),
    (bl.tidy_abv, 'unknown', ''), (bl.tidy_abv, '114 proof', ''), (bl.tidy_country, 'United States', 'USA')])
def test_tidy(fn, raw, tidy):
    assert fn(raw) == tidy


def test_near_names_are_offered_not_picked():
    known = ['Hampden 8 Marks Collection HLCF 2022', 'Smith & Cross', 'Rhum J.M VSOP']
    assert bl.match_names('Hampden 8 Marks Collection LROK 2022', known) == (None, [known[0]])
    assert bl.match_names('rhum jm vsop', known)[0] == 'Rhum J.M VSOP'
    assert bl.match_names('Smith & Cross Traditional Jamaica Rum', known) == (None, ['Smith & Cross'])


def filled(**fields):
    r = bl.blank_result()
    for f, v in fields.items():
        bl.put(r, f, v, bl.LABEL)
    return bl.fill_gaps(r, DISTILLERIES, [])


def test_distillery_fills_place_as_a_guess():
    r = filled(Name='Hampden Estate Great House')
    assert (r['fields']['Country'], r['fields']['Region']) == ('Jamaica', 'Trelawny')
    assert r['sources']['Country'] == bl.INFERRED and 'Hampden' in r['why']['Country']
    assert filled(Name='Havana Club 7')['fields']['Country'] == 'Cuba'


def test_place_fills_country():
    assert filled(Name='Mystery Rum', Region='Trelawny')['fields']['Country'] == 'Jamaica'


def test_label_wins_over_the_distillery():
    r = filled(Name='Hampden Style Rum', Country='Fiji')
    assert r['fields']['Country'] == 'Fiji' and not r['fields']['Region'] and not r['distillery']


def test_two_distilleries_agree_only_on_country():
    r = filled(Name='Hampden & Long Pond Blend')
    assert r['fields']['Country'] == 'Jamaica' and not r['fields']['Region'] and not r['distillery']


def test_photo_marks_read_and_guessed_fields(client, ask):
    ask[1].append(HAMPDEN)
    r = client.post('/bottles/lookup', data=photo()).get_json()
    assert r['success'] and r['status'] == 'found'
    assert (r['fields']['Age'], r['fields']['ABV'], r['fields']['Region']) == ('8', '46%', 'Trelawny')
    assert r['sources']['ABV'] == 'label' and r['sources']['Country'] == 'inferred'
    assert r['distillery']['id'] == 'hampden-estate' and r['spirit_details'] == {'still_type': ['pot']}


def test_bottle_already_on_the_shelf(client, ask):
    ask[1].append({**HAMPDEN, 'shelf_match': 'Smith & Cross'})
    r = client.post('/bottles/lookup', data=photo()).get_json()
    assert r['status'] == 'match' and r['match'] == {'name': 'Smith & Cross', 'on_shelf': True}
    # A name typed the way the shelf has it needs no question to Claude.
    r = client.post('/bottles/lookup', data={'name': 'smith & cross'}).get_json()
    assert r['match']['name'] == 'Smith & Cross' and r['fields']['Country'] == 'Jamaica' and len(ask[0]) == 1


def test_made_up_shelf_match_is_ignored(client, ask):
    ask[1].append({**HAMPDEN, 'shelf_match': 'Not a bottle'})
    assert client.post('/bottles/lookup', data=photo()).get_json()['match'] is None


def test_unknown_barcode_asks_for_the_label(client, ask):
    r = client.post('/bottles/lookup', data={'barcode': '036000291452'}).get_json()
    assert r['status'] == 'not_found' and r['barcode'] == '0036000291452' and not ask[0]


def test_barcode_is_remembered(lloid, client, ask):
    extra = {'barcode': '036000291452', 'new_distillery': {'name': 'Tiny Still', 'region': 'Nadi', 'country': 'Fiji'}}
    client.post('/inventory/add', data={'Name': 'Test Rum One', 'Category': 'Rum', 'Country': 'Fiji', 'Region': '',
                                        'extra_data': json.dumps(extra)})
    assert lloid._db.get_bottle_note('Test Rum One')['spirit_details']['distilleries'] == ['tiny-still']
    r = client.post('/bottles/lookup', data={'barcode': '0036000291452'}).get_json()
    assert r['match'] == {'name': 'Test Rum One', 'on_shelf': True}
    client.post('/inventory/update', data={'original_name': 'Test Rum One', 'Name': 'Test Rum Two', 'Category': 'Rum'})
    r = client.post('/bottles/lookup', data={'barcode': '036000291452'}).get_json()
    assert r['match']['name'] == 'Test Rum Two'
    client.post('/inventory/delete', data={'Name': 'Test Rum Two'})
    r = client.post('/bottles/lookup', data={'barcode': '036000291452'}).get_json()
    assert r['match'] is None and r['fields']['Country'] == 'Fiji' and not ask[0]


def test_web_search_never_overwrites_the_label(client, ask):
    sent = {'fields': {'Name': 'Mystery Rum', 'ABV': '50%', 'Country': 'Fiji'},
            'sources': {'Name': 'label', 'ABV': 'label', 'Country': 'inferred'}}
    ask[1].append({**HAMPDEN, 'ABV': '46%', 'Country': 'Panama', 'distillery': {}, 'from_label': ['ABV']})
    r = client.post('/bottles/lookup/more', json=sent).get_json()
    assert r['fields']['ABV'] == '50%' and r['fields']['Name'] == 'Mystery Rum'
    assert r['fields']['Country'] == 'Panama' and r['sources']['Country'] == 'looked_up' and r['links']


def test_better_distillery_takes_its_place_along(client, ask):
    sent = {'fields': {'Name': 'Mystery Rum', 'Country': 'Fiji', 'Region': 'Western'},
            'sources': {'Name': 'label', 'Country': 'inferred', 'Region': 'inferred'},
            'why': {'Country': 'from Tiny Still', 'Region': 'from Tiny Still'},
            'distillery': {'name': 'Tiny Still', 'source': 'inferred'}}
    ask[1].append({**HAMPDEN, 'Name': '', 'from_label': []})
    r = client.post('/bottles/lookup/more', json=sent).get_json()
    assert (r['fields']['Country'], r['fields']['Region']) == ('Jamaica', 'Trelawny')
    assert r['distillery']['source'] == 'looked_up'


def test_bad_requests(client, ask):
    assert client.post('/bottles/lookup', data={}).status_code == 400
    bad = {'image': (io.BytesIO(b'x'), 'a.txt', 'text/plain')}
    assert client.post('/bottles/lookup', data=bad).status_code == 400
