import json, sqlite3, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import clean_recipes as C
import fix_pantry as F


def card(id, recipe, name=None, stock=False, description=''):
    return {'id': id, 'name': name or id, 'description': description, 'recipe': recipe, 'in_stock': stock}


def setup(tmp_path, cards, standard=(), out=()):
    conn = sqlite3.connect(tmp_path / 'lloid.db')
    conn.execute('CREATE TABLE cocktails (id, name, data, is_local, created_at, updated_at)')
    (tmp_path / 'pantry.json').write_text(json.dumps({'standard': list(standard), 'specialty': cards, 'standard_out_of_stock': list(out)}))
    return conn


def fixes(cards=(), drop=None, staples=()):
    return {'cards': list(cards), 'drop': drop or {}, 'staples_with_card': list(staples)}


def test_edits_keep_other_words_and_stock_and_run_once(tmp_path):
    conn = setup(tmp_path, [card('a', '- 1 g mali acid\r\n\r\nMy own note.\r\nMakes: 8 oz', stock=True)])
    f = fixes([{'id': 'a', 'edits': [['mali acid', 'malic acid'], ['gone', 'x']], 'add': 'Keep cold.', 'source': 'Book'}])
    p, changed, _ = F.plan(conn, tmp_path, f)
    new = p['files']['pantry.json']['specialty'][0]
    assert new['recipe'] == '- 1 g malic acid\n\nMy own note.\n\nKeep cold.\n\nMAKES 8 oz\nSource: Book'
    assert new['in_stock'] and p['skipped'] == ['a: gone']
    folder = C.apply(conn, tmp_path, p, F.NOTE)
    assert not F.plan(conn, tmp_path, f)[0]['files']
    assert C.undo(conn, tmp_path, folder) == []
    assert 'mali acid' in json.loads((tmp_path / 'pantry.json').read_text())['specialty'][0]['recipe']


def test_duplicates_go_only_when_nothing_is_lost(tmp_path):
    cards = [card('stub', 'old'), card('used', 'old', stock=True), card('Grenadine', 'r', stock=True), card('Lime', 'r')]
    conn = setup(tmp_path, cards, ['grenadine', 'lime', 'salt'])
    p, _, twice = F.plan(conn, tmp_path, fixes(drop={'stub': 'old', 'used': 'old'}, staples=['grenadine', 'lime']))
    new = p['files']['pantry.json']
    assert {c['id'] for c in new['specialty']} == {'used', 'Grenadine', 'Lime'}
    assert twice == ['grenadine'] and new['standard'] == ['lime', 'salt']


def test_new_cards_start_out_of_stock_and_never_replace_one(tmp_path):
    conn = setup(tmp_path, [card('mine', 'my way', name='Ginger Syrup', stock=True)])
    new = [{'name': n, 'description': '', 'recipe': 'book way'} for n in ('Ginger Syrup', 'Cumin Syrup')]
    p, _, _ = F.plan(conn, tmp_path, {**fixes(), 'new': new})
    got = {c['name']: (c['recipe'], c['in_stock']) for c in p['files']['pantry.json']['specialty']}
    assert got == {'Ginger Syrup': ('my way', True), 'Cumin Syrup': ('book way', False)}
    C.apply(conn, tmp_path, p, F.NOTE)
    assert not F.plan(conn, tmp_path, {**fixes(), 'new': new})[0]['files']


def test_a_recipe_only_fills_an_empty_card(tmp_path):
    f = {'recipe': 'wash it'}
    assert F.fix(card('a', ''), f)[0]['recipe'] == 'wash it'
    assert F.fix(card('a', 'my way'), f)[0]['recipe'] == 'my way'
