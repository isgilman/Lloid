import pytest


@pytest.fixture
def pros(lloid):
    """The starting pro versions, on whichever regular recipes this data has."""
    if not lloid._db.get_cocktail('ward-8-pro'):
        lloid._db.save_cocktail({'id': 'ward-8-pro', 'name': 'Ward 8 (Acid-Adjusted)', 'ingredients': []})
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
    client.post('/cocktails/jungle-bird-pro/feedback', json={'tried': True}, data=None)
    pros._db.set_feedback('jungle-bird-pro', tried=True)
    assert 'Not tasted yet' not in client.get('/cocktails/jungle-bird-pro').get_data(as_text=True)


def test_deleted_pro_stays_deleted_and_regular_is_untouched(pros):
    before = pros._db.get_cocktail('killdevil-punch')
    pros._db.delete_cocktail('killdevil-punch-pro')
    pros.add_pro_versions()
    assert pros._db.get_cocktail('killdevil-punch-pro') is None
    assert pros._db.get_cocktail('killdevil-punch') == before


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
