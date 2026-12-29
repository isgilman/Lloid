import pytest


@pytest.fixture
def pros(lloid):
    """The starting pro versions, on whichever regular recipes this data has."""
    if not lloid._db.get_cocktail('ward-8-pro'):
        lloid._db.save_cocktail({
            'id': 'ward-8-pro', 'name': 'Ward 8 (Acid-Adjusted)', 'notes': 'Draft to taste and adjust: ...',
            'ingredients': [{'name': 'Orange Juice', 'amount': '¾', 'unit': 'oz', 'notes': 'acid-adjusted to lemon strength'}]})
    lloid.add_pro_versions()
    return lloid


def test_pro_is_reached_from_its_regular_and_not_listed(pros, client):
    page = client.get('/cocktails').get_data(as_text=True)
    assert 'href="/cocktails/killdevil-punch"' in page
    assert 'href="/cocktails/killdevil-punch-pro"' not in page
    assert 'href="/cocktails/ward-8-pro"' not in page
    assert '/cocktails/killdevil-punch-pro"' in client.get('/cocktails/killdevil-punch').get_data(as_text=True)
    page = client.get('/cocktails/killdevil-punch-pro').get_data(as_text=True)
    assert 'Not tasted yet' in page and 'Make ahead' in page
    assert 'version-switch' not in client.get('/cocktails/negroni').get_data(as_text=True)


def test_untested_note_goes_once_tried(pros, client):
    pros._db.set_feedback('jungle-bird-pro', tried=True)
    assert 'Not tasted yet' not in client.get('/cocktails/jungle-bird-pro').get_data(as_text=True)


def test_deleted_pro_stays_deleted_and_regular_is_untouched(pros):
    before = pros._db.get_cocktail('killdevil-punch')
    pros._db.delete_cocktail('killdevil-punch-pro')
    pros.add_pro_versions()
    assert pros._db.get_cocktail('killdevil-punch-pro') is None
    assert pros._db.get_cocktail('killdevil-punch') == before
    pros._db.set_setting('pro_versions_added', '[]')
    pros.add_pro_versions()


def test_new_pro_version_from_the_recipe_page_and_edit_keeps_the_link(pros, client):
    assert 'name="pro_of" value="negroni"' in client.get('/cocktails/new?pro_of=negroni').get_data(as_text=True)
    form = {'name': 'Negroni (Pro)', 'pro_of': 'negroni', 'prep': 'Line one\r\nLine two',
            'ingredient_name': 'Gin', 'ingredient_amount': '1', 'ingredient_unit': 'oz'}
    client.post('/cocktails/new', data=form)
    made = pros._db.get_cocktail('negroni-pro')
    assert made['pro_of'] == 'negroni' and made['prep'] == 'Line one\nLine two'
    assert 'name="pro_of" value="negroni"' in client.get('/cocktails/negroni-pro/edit').get_data(as_text=True)


def test_pro_shows_up_again_if_its_regular_is_deleted(pros):
    listed, found = pros.split_pro([{'id': 'a', 'pro_of': 'gone'}, {'id': 'b'}, {'id': 'c', 'pro_of': 'b'}])
    assert [c['id'] for c in listed] == ['a', 'b'] and found['b']['id'] == 'c'


def test_prepared_juices_are_ingredients_with_their_own_card(pros, client):
    cards = {s['id']: s for s in pros.load_pantry()['specialty']}
    for recipe_id in ('killdevil-punch-pro', 'jungle-bird-pro', 'ward-8-pro'):
        recipe = pros._db.get_cocktail(recipe_id)
        linked = [i['pantry_id'] for i in recipe['ingredients'] if i.get('pantry_id')]
        assert linked and all(i in cards for i in linked)
        assert 'citric' not in str(recipe).lower() and 'pectinex' not in str(recipe).lower()
        page = client.get(f'/cocktails/{recipe_id}').get_data(as_text=True)
        assert all(f'/pantry#card-{i}' in page for i in linked)
    assert 'citric acid' in cards['pineapple-juice-adjusted-to-lime']['recipe']


def test_older_wording_links_to_the_card_too(pros, client):
    pros._db.save_cocktail({'id': 'old-words', 'name': 'Old Words', 'ingredients': [
        {'name': 'Pineapple Juice', 'amount': '1', 'unit': 'oz', 'notes': 'acid-adjusted to lime acidity'}]})
    page = client.get('/cocktails/old-words').get_data(as_text=True)
    pros._db.delete_cocktail('old-words')
    assert '/pantry#card-pineapple-juice-adjusted-to-lime' in page


def test_cards_are_added_once(pros):
    p = pros.load_pantry()
    p['specialty'] = [s for s in p['specialty'] if s['id'] != 'orange-juice-adjusted-to-lemon']
    pros.save_pantry(p)
    pros.add_pro_versions()
    ids = [s['id'] for s in pros.load_pantry()['specialty']]
    assert 'orange-juice-adjusted-to-lemon' not in ids and ids.count('clarified-lime-juice') == 1


def test_a_new_rev_corrects_only_an_unedited_recipe(pros):
    db = pros._db
    def old_install(edited):
        db.delete_cocktail('killdevil-punch-pro')
        with db._connect() as conn:
            conn.execute("DELETE FROM cocktail_history WHERE cocktail_id='killdevil-punch-pro'")
        old = {'id': 'killdevil-punch-pro', 'name': 'Old', 'pro_of': 'killdevil-punch', 'ingredients': [], 'prep': 'iSi'}
        db.save_cocktail(old, note='pro version')
        if edited:
            db.save_cocktail({**old, 'prep': 'my way'})
        done = [k for k in pros.json.loads(db.get_setting('pro_versions_added')) if '@' not in k]
        db.set_setting('pro_versions_added', pros.json.dumps(done))
        pros.add_pro_versions()
        return db.get_cocktail('killdevil-punch-pro')['prep']
    assert old_install(edited=True) == 'my way'
    assert 'carbonation cap' in old_install(edited=False)


def test_every_pro_recipe_is_complete(pros, client):
    plan = pros.json.loads((pros.BASE_DIR / 'tools' / 'pro_versions.json').read_text(encoding='utf-8'))
    cards = {c['id']: c['name'] for c in pros.load_pantry()['specialty'] + plan['pantry']}
    for r in plan['recipes']:
        for i in r['ingredients']:
            if i.get('pantry_id'):
                assert cards[i['pantry_id']] == i['name']
        if pros._db.get_cocktail(r['id']):
            assert client.get(f"/cocktails/{r['id']}").status_code == 200
        if r['method'] == 'Carbonated':
            assert 'never glass' in r['prep'] and any(i['name'] == 'Water' for i in r['ingredients'])


def test_an_approved_change_skips_an_edited_recipe(pros):
    db = pros._db
    plan = pros.json.loads((pros.BASE_DIR / 'tools' / 'pro_versions.json').read_text(encoding='utf-8'))
    change = next(c for c in plan['changes'] if c['id'] == 'shipwrecked')
    was = [{'amount': a, 'unit': u, 'name': n, 'notes': ''} for a, u, n in change['was']]

    def run(ingredients):
        db.save_cocktail({'id': 'shipwrecked', 'name': 'Shipwrecked', 'creator': 'Someone', 'year': '2020',
                          'instructions': change['was_instructions'], 'ingredients': ingredients})
        done = [k for k in pros.json.loads(db.get_setting('pro_versions_added')) if k != 'change:shipwrecked']
        db.set_setting('pro_versions_added', pros.json.dumps(done))
        pros.add_pro_versions()
        return db.get_cocktail('shipwrecked')
    edited = [{**was[0], 'amount': '2'}] + was[1:]
    assert run(edited)['ingredients'] == edited
    changed = run(was)
    assert changed['ingredients'] == change['ingredients']
    assert (changed['creator'], changed['year']) == ('Someone', '2020')
    db.save_cocktail({**changed, 'ingredients': was})
    pros.add_pro_versions()
    assert db.get_cocktail('shipwrecked')['ingredients'] == was
