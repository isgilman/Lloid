"""Punches in two sizes, for the Single / Batch switch on the recipe page.

Only one size is stored: the recipe as its source wrote it. The other is worked out
here each time the page opens, so a corrected recipe corrects both. Pure functions.
"""
import re
from fractions import Fraction

CUPS = 6                # a bowl is garnished for six punch cups
DRINKS = 4              # full-size drinks in a bowl. Death & Co. says each bowl serves 4 to 6
SALINE = 5              # drops in any one drink; a bowl's recipe carries the same five
_BERRY = re.compile(r'raspberr|blackberr', re.I)
_TOPPER = re.compile(r'club soda|soda water|champagne|sparkling|prosecco|cava|ginger beer', re.I)
_LAST = re.compile(r'\s*(?:Garnish with|Serve with)\b[^.]*\.\s*$', re.I)
_SINGULAR = {'wheels': 'wheel', 'slices': 'slice', 'wedges': 'wedge', 'crescents': 'crescent', 'twists': 'twist',
             'leaves': 'leaf', 'sticks': 'stick', 'raspberries': 'raspberry', 'blackberries': 'blackberry'}
_MARKS = {Fraction(1, 8): '⅛', Fraction(1, 4): '¼', Fraction(3, 8): '⅜', Fraction(1, 2): '½',
          Fraction(5, 8): '⅝', Fraction(3, 4): '¾', Fraction(7, 8): '⅞', Fraction(1, 3): '⅓', Fraction(2, 3): '⅔'}


def _number(text):
    """'1½' → 3/2; None for ranges and words."""
    text = str(text or '').strip()
    for value, mark in _MARKS.items():
        text = text.replace(mark, f' {value}')
    try:
        return sum((Fraction(p) for p in text.split()), Fraction(0)) or None
    except (ValueError, ZeroDivisionError):
        return None


def _write(n):
    whole, rest = divmod(n, 1)
    if rest and rest not in _MARKS:
        return f'{float(n):.2f}'.rstrip('0').rstrip('.')
    return f'{whole or ""}{_MARKS[rest]}' if rest else str(whole)


def _nearest(n, step):
    return max(step, step * int(n / step + Fraction(1, 2)))


def _ounces(n):
    """The nearest quarter ounce; an eighth where a quarter would be well off."""
    quarter = _nearest(n, Fraction(1, 4))
    return quarter if abs(quarter - n) <= n / 20 else _nearest(n, Fraction(1, 8))


def _smaller(ing, by):
    """(amount, unit) for one drink."""
    amount, unit = _smaller_amount(ing, by), ing.get('unit') or ''
    n = _number(ing.get('amount'))
    if n and unit.lower() == 'oz' and Fraction(5, 32) < n / by < Fraction(7, 32):
        return '1', 'barspoon'          # 1/6 oz; the nearest jigger marks are a third off
    return amount, unit


def _smaller_amount(ing, by):
    n, unit = _number(ing.get('amount')), (ing.get('unit') or '').lower().strip()
    if not n:
        return ing.get('amount') or ''
    if 'saline' in ing['name'].lower():
        return ing['amount']
    if unit in ('oz', 'ounce', 'ounces'):
        return _write(_ounces(n / by))
    if unit.startswith('barspoon') or unit == 'tsp' or 'cube' in ing['name'].lower():
        return _write(_nearest(n / by, Fraction(1, 2)))
    return _write(_nearest(n / by, Fraction(1)))


def _larger(ing, by):
    n = _number(ing.get('amount'))
    return _write(n * by) if n else ing.get('amount') or ''


def _divisor(cocktail):
    """How many full-size drinks the bowl makes."""
    small = re.search(r'two straws|serves 2\b', f"{cocktail.get('instructions')} {cocktail.get('notes')}", re.I)
    return 2 if small else DRINKS


def _one_garnish(text):
    def fewer(m):
        n = max(1, round(int(m[1]) / CUPS))
        return f'{n}{m[2] if n > 1 else _singular(m[2])}'
    return re.sub(r'\b(\d+)([^\d,]*)', fewer, text or '')


def _singular(words):
    return re.sub(r'\w+', lambda w: _SINGULAR.get(w[0], w[0]), words)


def _lower_first(text):
    return text[:1].lower() + text[1:]


def _scaled_steps(text, by):
    def fewer(m):
        n = _number(m[1])
        return f'{_write(_ounces(n / by))} oz' if n else m[0]
    return re.sub(r'([\d½¼¾⅓⅔⅛⅜⅝⅞]+(?: [½¼¾⅓⅔⅛⅜⅝⅞])?) ounces?\b', fewer, text)


def _single_steps(cocktail, by, garnish):
    text = _LAST.sub('', (cocktail.get('instructions') or '').strip())
    # What is left of a topper needs no number: it is all that remains.
    text = re.sub(r'the remaining [^ ]+ ounces of ', 'the remaining ', text)
    text = re.sub(r'\bPour the champagne into a punch bowl over 1 large block of ice, then strain the contents of the pitcher over the top',
                  'Pour the champagne into a double rocks glass over 1 large ice cube, then strain the rest over the top', text)
    text = text.replace('Roll the drink into another pitcher and repeat until',
                        'Roll the drink back and forth between two shaker tins until')
    strain = 'Double strain' if any(_BERRY.search(i['name']) for i in cocktail['ingredients']) else 'Strain'
    text = re.sub(r'\bStrain into a (?:small )?punch bowl over (?:1 large block of ice|ice cubes)',
                  f'{strain} into a double rocks glass over 1 large ice cube', text)
    vessel = 'shaker tin' if 'shaker tins' in text else 'mixing glass'
    text = re.sub(r'\bpitcher\b', vessel, text)
    text = _scaled_steps(text, by)
    return f'{text} Garnish with {_lower_first(garnish)}.' if garnish else text


def _batch_steps(cocktail):
    text = (cocktail.get('instructions') or '').strip()
    names = [i['name'] for i in cocktail['ingredients']]
    if any(re.search(r'\begg\b', n, re.I) for n in names) or not re.search(r'\bshake|\bwhip|\bstir (?:with|over) ice', text, re.I):
        return f'Make this one glass by glass, sharing the amounts out evenly.\n\n{text}'
    tops = [n for n in names if _TOPPER.search(n)]
    top = _lower_first(' and '.join(tops)).replace('club Soda', 'club soda')
    steps = [f'In a pitcher, combine {f"everything except the {top}" if top else "all the ingredients"}.',
             'Fill the pitcher three-quarters full with ice cubes. Stir until cold.',
             'Strain into a punch bowl over 1 large block of ice.']
    if top:
        steps.append(f'Top with the {top}.')
    last = ', garnishing each glass' if cocktail.get('garnish') else ''
    return ' '.join(steps + [f'Serve with a ladle and punch glasses{last}.'])


def is_punch(cocktail):
    names = f"{cocktail.get('name')} {cocktail.get('glass')}".lower()
    return bool(re.search(r'\bpunch\b', names)) or 'punch' in (cocktail.get('tags') or [])


def sizes(cocktail):
    """{'written': which size the recipe is, 'single': {...}, 'batch': {...}}, or None.

    Pro versions are carbonated by the bottle, and milk punch is clarified by the
    batch, so neither has a sensible other size."""
    if not is_punch(cocktail) or cocktail.get('pro_of') or not cocktail.get('ingredients'):
        return None
    if 'curd' in (cocktail.get('instructions') or '').lower():
        return None
    ings = cocktail['ingredients']
    written = {'glass': cocktail.get('glass') or '', 'garnish': cocktail.get('garnish') or '',
               'steps': cocktail.get('instructions') or '', 'amounts': [(i.get('amount') or '', i.get('unit') or '') for i in ings]}
    if 'punch bowl' in written['glass'].lower():
        by = _divisor(cocktail)
        garnish = _one_garnish(written['garnish'])
        single = {'glass': 'Double Rocks', 'garnish': garnish, 'steps': _single_steps(cocktail, by, garnish),
                  'amounts': [_smaller(i, by) for i in ings],
                  'about': f"One full-size drink, {'half' if by == 2 else 'a quarter'} of the bowl."}
        return {'written': 'batch', 'single': single,
                'batch': {**written, 'about': f"One bowl for {'2' if by == 2 else '4 to 6'} people."}}
    batch = {'glass': 'Punch Bowl', 'garnish': written['garnish'] and f"Per glass: {written['garnish']}",
             'steps': _batch_steps(cocktail), 'amounts': [(_larger(i, DRINKS), i.get('unit') or '') for i in ings],
             'about': f'{DRINKS} full-size drinks.'}
    if batch['steps'].startswith('Make this one glass'):
        batch['glass'] = written['glass']
    return {'written': 'single', 'single': {**written, 'about': 'One drink.'}, 'batch': batch}
