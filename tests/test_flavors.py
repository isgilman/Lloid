import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import flavors

UNITS = {'oz': 1.0, 'dash': .021, 'barspoon': 1 / 6}


def words(ings, tags=(), abv=lambda i: None):
    c = {'tags': list(tags), 'ingredients': [{'amount': a, 'unit': u, 'name': n} for a, u, n in ings]}
    return flavors.flavor_profile(c, lambda s: float(s) if s else None, UNITS, abv)[0]


def test_negroni_is_boozy_and_bitter():
    w = words([('1', 'oz', 'Gin'), ('1', 'oz', 'Campari'), ('1', 'oz', 'Sweet Vermouth')])
    assert {'boozy', 'bitter'} <= set(w) and 'refreshing' not in w


def test_booze_free_needs_tag_and_clean_ingredients():
    clean = [('1', 'oz', 'Lime Juice'), ('1', 'oz', 'Ginger Syrup'), ('2', 'oz', 'Club Soda')]
    assert 'booze-free' in words(clean, ['non-alcoholic'])
    assert 'booze-free' not in words(clean)                       # may have lost its spirit on import
    for extra in ('Aperol', 'Angostura Bitters', 'Amaretto', 'Some New Bottle', 'Dry Champagne'):
        assert 'booze-free' not in words(clean + [('', '', extra)], ['non-alcoholic']), extra


def test_infused_vermouth_is_not_a_spirit_base():
    c = {'ingredients': [{'amount': '2', 'unit': 'oz', 'name': 'Coffee-Infused Dry Vermouth'}]}
    assert flavors.base_spirits(c, float, UNITS) == ['Sherry & vermouth']


def test_pineapple_is_not_apple():
    assert 'apple & pear' not in words([('2', 'oz', 'Pineapple Juice')])
