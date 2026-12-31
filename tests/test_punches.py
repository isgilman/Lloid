import punches

BOWL = {
    'id': 'test-bowl', 'name': 'Test Bowl Punch', 'glass': 'Punch Bowl', 'garnish': '12 raspberries', 'tags': ['punch'],
    'instructions': 'In a pitcher, muddle the sugar cubes with the raspberries and 3 ounces of the club soda until the sugar is '
                    'fully broken up. Add everything except the remaining club soda and fill the pitcher three-quarters full with '
                    'ice cubes. Stir until cold. Strain into a punch bowl over 1 large block of ice. Top with the remaining 6 ounces '
                    'of club soda. Garnish with the raspberries and serve with a ladle and punch glasses.',
    'ingredients': [{'name': n, 'amount': a, 'unit': u, 'notes': ''} for a, u, n in (
        ('5', 'drops', 'Saline Solution'), ('5', 'dashes', 'Angostura Bitters'), ('9', '', 'Sugar Cube'), ('¾', 'oz', 'Absinthe'),
        ('4½', 'oz', 'Lime Juice'), ('6', 'oz', 'Aged Rum'), ('15', '', 'Raspberries'), ('9', 'oz', 'Club Soda'))]}
GLASS = {'id': 'test-glass', 'name': 'Test Glass Punch', 'glass': 'Snifter', 'garnish': '',
         'instructions': 'Shake with ice. Strain into a snifter. Top with club soda.',
         'ingredients': [{'name': 'Rum', 'amount': '1½', 'unit': 'oz'}, {'name': 'Club Soda', 'amount': '1', 'unit': 'oz'}]}


def test_a_bowl_becomes_one_drink():
    s = punches.sizes(BOWL)
    assert s['written'] == 'batch' and s['batch']['steps'] == BOWL['instructions']
    one = s['single']
    assert one['amounts'] == [('5', 'drops'), ('1', 'dashes'), ('2½', ''), ('1', 'barspoon'), ('1⅛', 'oz'), ('1½', 'oz'),
                              ('4', ''), ('2¼', 'oz')]
    assert one['garnish'] == '2 raspberries'
    assert '¾ oz of the club soda' in one['steps'] and 'Double strain into a double rocks glass' in one['steps']
    assert not any(w in one['steps'].lower() for w in ('pitcher', 'bowl', 'ladle', 'ounce'))


def test_one_drink_becomes_a_bowl():
    s = punches.sizes(GLASS)
    assert s['written'] == 'single' and s['batch']['amounts'] == [('6', 'oz'), ('4', 'oz')]
    assert 'everything except the club soda' in s['batch']['steps'] and s['batch']['glass'] == 'Punch Bowl'


def test_no_switch_where_it_makes_no_sense():
    assert punches.sizes({**GLASS, 'name': 'Daiquiri'}) is None
    assert punches.sizes({**BOWL, 'pro_of': 'x'}) is None
    assert punches.sizes({**BOWL, 'instructions': 'Let the milk curdle.'}) is None


def test_page_opens_as_written_and_at_the_size_asked_for(lloid, client):
    lloid._db.save_cocktail(dict(BOWL))
    page = client.get('/cocktails/test-bowl').get_data(as_text=True)
    assert 'data-size-now="batch"' in page and 'data-amount="6"' in page
    page = client.get('/cocktails/test-bowl?size=single').get_data(as_text=True)
    assert 'data-size-now="single"' in page and 'data-amount="1½"' in page
    assert 'data-size-now="batch"' in client.get('/cocktails/test-bowl?size=huge').get_data(as_text=True)
    lloid._db.delete_cocktail('test-bowl')
