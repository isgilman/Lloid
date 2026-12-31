import os
import csv
import json
import uuid
import re
import random
import secrets
import time
import shutil
import functools
import base64
import gzip
import tempfile
import threading
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
import bottle_lookup
import db as _db
import flavors
import house_style
import matching
import punches
import tastings as _tastings
from tools import clean_recipes
from matching import CLOSE, EXACT, NONE, clean
from flask import (Flask, render_template, request, jsonify, redirect,
                   url_for, Response, stream_with_context, flash, session, g)
from werkzeug.security import check_password_hash, generate_password_hash
from markupsafe import Markup
from dotenv import load_dotenv
import anthropic

load_dotenv()

app = Flask(__name__)
app.jinja_env.policies['json.dumps_kwargs'] = {'sort_keys': False}      # the flavor tree's order is chosen

# Bootstrap SQLite DB on startup (no-op if already initialised)
_db.init_db()


def _secret_key():
    """Signs the host's sign-in cookie. Made once and kept in the private database, so
    it is never in the public repo."""
    key = os.environ.get('SECRET_KEY') or _db.get_setting('secret_key')
    if not key:
        key = secrets.token_hex(32)
        _db.set_setting('secret_key', key)
    return key


app.secret_key = _secret_key()
app.config.update(SESSION_COOKIE_SAMESITE='Lax', PERMANENT_SESSION_LIFETIME=timedelta(days=180))

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / 'Data'
INVENTORY_FILE = DATA_DIR / 'bar_inventory.csv'
COCKTAILS_FILE = DATA_DIR / 'cocktails.json'
PANTRY_FILE    = DATA_DIR / 'pantry.json'
DISTILLERIES_FILE = DATA_DIR / 'distilleries.json'

# Claude model used by Ask Lloid and recipe import.
CLAUDE_MODEL = os.environ.get('LLOID_MODEL', 'claude-sonnet-4-6')
# Identifying a bottle leans on what the model knows about spirits, so it gets a stronger one.
LOOKUP_MODEL = os.environ.get('LLOID_LOOKUP_MODEL') or os.environ.get('LLOID_MODEL', 'claude-opus-5-6')

# Serialises read-modify-write cycles on the CSV/JSON data files. Flask runs
# threaded, so two phones saving at once could otherwise drop one change.
_file_lock = threading.RLock()

INVENTORY_FIELDS = ['Name', 'Category', 'Style', 'Country', 'Region', 'Age', 'ABV', 'Producer', 'Use']

# Curated style/type categories shown in filter chips and the new/edit cocktail form.
# Each tuple is (tag_value_stored_in_tags_array, display_label).
STYLE_TAG_DEFS = [
    ('classic',        'Classic'),
    ('modern classic', 'Modern Classic'),
    ('tiki',           'Tiki'),
    ('sour',           'Sour'),
    ('swizzle',        'Swizzle'),
    ('julep',          'Julep'),
    ('sling',          'Sling'),
    ('fizz',           'Fizz'),
    ('flip',           'Flip'),
    ('daiquiri',       'Daiquiri'),
    ('punch',          'Punch'),
    ('cobbler',        'Cobbler'),
    ('non-alcoholic',  'Non-Alcoholic'),
    ('low-abv',        'Low-ABV'),
]
STYLE_TAG_VALUES = {v for v, _ in STYLE_TAG_DEFS}

# Default pantry used only to bootstrap pantry.json if it doesn't exist
DEFAULT_PANTRY_STANDARD = [
    'absinthe', 'absinthe rinse', 'agave nectar', 'agave syrup',
    'angostura bitters', 'aromatic bitters', 'barrel-aged bitters',
    'basil', 'bitters', 'black walnut bitters', 'buttermilk',
    'cane syrup', 'cardamom bitters', 'chocolate bitters',
    'club soda', 'coconut cream', 'cola', 'cream', 'cucumber',
    'egg', 'egg white', 'falernum',
    'fees bitters', 'fresh lemon juice', 'fresh lime juice',
    'ginger ale', 'ginger beer', 'grapefruit juice', 'grenadine',
    'heavy cream', 'honey syrup', 'honey-ginger syrup', 'ice', 'jalapeño',
    'lemon juice', 'lime juice', 'mint', 'mole bitters',
    'orange bitters', 'orange juice', 'orgeat', 'pastis',
    "peychaud's bitters", 'pineapple juice', 'raspberry syrup',
    'rich simple syrup', 'rich turbinado syrup', 'rosemary',
    'saline', 'saline solution', 'salt', 'simple syrup',
    'soda water', 'sparkling water', 'sugar', 'sugar cube',
    'thyme', 'tonic water', 'turbinado sugar', 'turbinado syrup', 'water',
]

# Any recipe that lists the first also takes the second, a pantry card: {name: (card name, amount per drink)}.
# Kept as a rule so that recipes stay as their source wrote them and new ones get it too.
EITHER = {'egg white': ('Vegan Foamer', '½–¾ oz')}

# Ingredient name → shelf styles. Used for typical strengths and shelf search links;
# what a recipe can be made with is decided in matching.py.
CATEGORY_MAP = {
    'rum': ['rum', 'rhum', 'cachaça', 'clairin', 'batavia arrack'],
    'aged rum': ['aged rum', 'rhum agricole vieux', 'aged rhum'],
    'overproof rum': ['overproof rum', 'overproof'],
    'jamaican rum': ['rum'],  # cat_styles=['rum'] + geo_origin_filter='jamaica' = only Jamaican rums
    'pot still rum': ['pot still rum', 'pot still', 'unaged pot still'],
    'high ester rum': ['high ester rum', 'high ester'],
    'grand arome': ['grand arôme', 'grand arome'],
    'rhum agricole': ['rhum agricole blanc', 'rhum agricole vieux'],
    'rhum agricole blanc': ['rhum agricole blanc'],
    'cachaça': ['cachaça'],
    'clairin': ['clairin'],
    'rye whiskey': ['straight rye', 'fat-washed rye'],
    'rye': ['straight rye', 'fat-washed rye'],
    'bourbon': ['straight bourbon'],
    'whiskey': ['straight rye', 'straight bourbon', 'japanese blended', 'irish blended', 'fat-washed rye'],
    'scotch': ['scotch', 'blended scotch', 'single malt scotch'],
    'irish whiskey': ['irish blended'],
    'japanese whisky': ['japanese blended'],
    'japanese whiskey': ['japanese blended'],
    'mezcal': ['mezcal'],
    'tequila': ['blanco tequila'],
    'blanco tequila': ['blanco tequila'],
    'reposado tequila': ['reposado tequila'],
    'sotol': ['sotol'],
    'gin': ['gin'],
    'sloe gin': ['sloe gin'],
    'vodka': ['vodka'],
    'cognac': ['cognac'],
    'calvados': ['calvados'],
    'pisco': ['pisco'],
    'apple brandy': ['apple brandy', 'calvados'],
    'pear brandy': ['pear brandy', 'poire williams'],
    'brandy': ['cognac', 'calvados', 'apple brandy', 'pisco'],
    'aquavit': ['aquavit'],
    'soju': ['soju'],
    'sweet vermouth': ['sweet vermouth'],
    'dry vermouth': ['dry vermouth'],
    'blanc vermouth': ['blanc vermouth'],
    'bianco vermouth': ['blanc vermouth'],
    'vermouth': ['sweet vermouth', 'dry vermouth', 'blanc vermouth'],
    'campari': ['bitter aperitif'],
    'aperol': ['bitter aperitif'],
    'cynar': ['artichoke amaro'],
    'fernet': ['fernet'],
    'amaro nonino': ['amaro'],
    'amaro averna': ['amaro siciliano'],
    'amaro': ['amaro', 'fernet', 'amaro siciliano', 'rabarbaro amaro',
              'artichoke amaro', 'gentian amaro', 'herbal bitter'],
    'lillet': ['aperitif wine'],
    'lillet blanc': ['aperitif wine'],
    'cocchi americano': ['aperitif wine', 'quinquina'],
    'quinquina': ['quinquina'],
    'kina': ['quinquina'],
    'sherry': ['amontillado sherry', 'pedro ximénez sherry'],
    'amontillado': ['amontillado sherry'],
    'amontillado sherry': ['amontillado sherry'],
    'port': ['white port', 'tawny port'],
    'tawny port': ['tawny port'],
    'white port': ['white port'],
    'madeira': ['madeira'],
    'marsala': ['marsala'],
    'champagne': ['brut champagne', 'champagne', 'sparkling wine'],
    'dry champagne': ['brut champagne', 'champagne', 'sparkling wine'],
    'sparkling wine': ['sparkling wine', 'brut champagne', 'champagne'],
    'maraschino': ['maraschino'],
    'maraschino liqueur': ['maraschino'],
    # Named products match by bottle name only. They share the style "Herbal
    # Liqueur", so mapping to the style made Bénédictine satisfy Green Chartreuse.
    'yellow chartreuse': ['yellow chartreuse'],
    'green chartreuse': ['green chartreuse'],
    'chartreuse': ['chartreuse'],
    'elderflower liqueur': ['elderflower liqueur'],
    'st-germain': ['elderflower liqueur'],
    'orange liqueur': ['orange liqueur'],
    'dry curaçao': ['orange liqueur'],
    'triple sec': ['orange liqueur'],
    'cointreau': ['orange liqueur'],
    'ginger liqueur': ['ginger liqueur'],
    'allspice dram': ['allspice dram'],
    'suze': ['gentian aperitif'],
    'gentian': ['gentian aperitif', 'gentian amaro'],
    'benedictine': ['benedictine'],
    'génépi': ['génépi', 'genepy'],
    'génépy': ['génépi', 'genepy'],
    'crème de cassis': ['crème de cassis'],
    'crème de cacao': ['cacao liqueur'],
    'white crème de cacao': ['cacao liqueur'],
    'dark crème de cacao': ['cacao liqueur'],
    'crème de menthe': ['crème de menthe'],
    'passion fruit liqueur': ['fruit liqueur'],
    'apricot liqueur': ['apricot liqueur'],
    'coffee liqueur': ['coffee liqueur'],
    'crème de banane': ['crème de banane'],
    'limoncello': ['limoncello'],
    'violet liqueur': ['violet liqueur'],
    'pine liqueur': ['pine liqueur'],
    'corn liqueur': ['corn liqueur'],
}

# Override the auto-derived search_term (clean(best_key)) for specific keys.
# Useful when the ingredient name doesn't work well as a bottle-shelf search,
# e.g. geographic adjectives like "jamaican" → search "rum jamaica" so the
# filterBottles substring check can span the category + origin fields.
CATEGORY_SEARCH_TERMS = {
    'jamaican rum': 'rum jamaica',
}


@app.template_filter('amount')
def format_amount(value):
    """Show measures the way a jigger is marked: 0.75 → ¾, 1 1/2 → 1½."""
    text = str(value or '').strip()
    n = None if re.search(r'[–—-]', text) else _parse_amount(text)
    if not n:
        return text
    whole, frac = int(n), n - int(n)
    for sym, val in _UNICODE_FRACTIONS.items():
        if abs(frac - val) < 0.005:
            return f'{whole or ""}{sym}'
    return str(whole) if frac < 0.005 else text


@app.template_filter('step_amounts')
def step_amounts(text):
    """Mark measures inside the steps so that the 1x / 2x buttons change them too."""
    parts = re.split(r'([\d½¼¾⅓⅔⅛⅜⅝⅞]+(?: ounces?| oz)\b)', str(text or ''))
    out = Markup()
    for i, part in enumerate(parts):
        if i % 2:
            n, unit = part.split(' ')
            out += Markup('<span data-amount="{0}"><span class="amount-display">{0}</span> {1}</span>').format(n, unit)
        else:
            out += part
    return out


@app.url_defaults
def _version_static(endpoint, values):
    """Add ?v=<mtime> to static URLs so phones pick up new CSS/JS straight away."""
    if endpoint == 'static' and values.get('filename', '').endswith(('.css', '.js')):
        path = BASE_DIR / 'static' / values['filename']
        if path.exists():
            values['v'] = int(path.stat().st_mtime)


# Going back to one of these must not show the stock or details from before a change.
FRESH_PAGES = {'inventory', 'bottle_page', 'bottle_edit', 'taste_page', 'leagues_index'}


@app.after_request
def _keep_fresh(response):
    if request.endpoint in FRESH_PAGES:
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.after_request
def _compress(response):
    """Gzip pages, CSS and JS. The cocktail and shelf pages are ~1 MB uncompressed,
    which is slow over Tailscale or weak Wi-Fi. Streams (Ask Lloid) are left alone."""
    if (response.status_code != 200 or response.is_streamed and not response.direct_passthrough
            or 'gzip' not in request.headers.get('Accept-Encoding', '')
            or response.headers.get('Content-Encoding')
            or response.mimetype not in ('text/html', 'text/css', 'text/javascript',
                                         'application/javascript', 'application/json')):
        return response
    response.direct_passthrough = False
    body = response.get_data()
    if len(body) > 1024:
        response.set_data(gzip.compress(body, 5))
        response.headers['Content-Encoding'] = 'gzip'
        response.headers.add('Vary', 'Accept-Encoding')
        if response.headers.get('ETag'):
            response.headers['ETag'] = response.headers['ETag'].rstrip('"') + '-gz"'
    return response


def normalize(s):
    return s.lower().strip() if s else ''


@functools.lru_cache(maxsize=16384)
def word_in(needle, haystack):
    """True if needle appears as whole word(s) in haystack.
    Single-word needles use fast set lookup; multi-word use substring
    (safe after clean() strips punctuation)."""
    n = clean(needle)
    h = clean(haystack)
    if not n or not h:
        return False
    n_parts = n.split()
    if len(n_parts) == 1:
        return n_parts[0] in h.split()   # O(words), no regex
    return n in h                         # phrase containment on cleaned text


# Words that mean "this is a spirit or liqueur", so a pantry staple that merely
# appears in the name ("orange" in "Orange Liqueur") must not satisfy it.
_ALCOHOL_WORDS = frozenset({
    'liqueur', 'curacao', 'rum', 'rhum', 'gin', 'vodka', 'bourbon', 'rye', 'whiskey',
    'whisky', 'scotch', 'tequila', 'mezcal', 'brandy', 'cognac', 'pisco', 'vermouth',
    'sherry', 'port', 'amaro', 'aperol', 'campari', 'champagne', 'wine',
})
# Staples that are whole produce: they cover a cut of themselves ("Lemon Twist")
# but not products named after them ("Orange Blossom Water", "Lime Cordial").
_PRODUCE = frozenset({'orange', 'lemon', 'lime', 'cucumber', 'grapefruit', 'egg'})
_PRODUCE_FORMS = frozenset({
    'twist', 'wedge', 'wheel', 'slice', 'peel', 'coin', 'zest', 'half', 'white',
    'yolk', 'ribbon', 'whole', 'fresh', 'long', 'small', 'large', 'thin', 'of',
})
# Plain water covers these, but not rose / coconut / tomato water.
_WATER_WORDS = frozenset({'water', 'chilled', 'cold', 'hot', 'warm', 'boiling', 'filtered', 'still'})


def _singular(word):
    return word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith('ss') else word


def pantry_staple_matches(staple, ing):
    """True if a pantry staple covers an ingredient. Both must be clean()ed."""
    if staple == ing:
        return True
    words = ing.split()
    if 'infused' in words or 'washed' in words:
        return False               # house preparation, never the plain staple
    if (_ALCOHOL_WORDS & set(words)) - set(staple.split()) and 'bitters' not in words:
        return False
    base = _singular(staple)
    if base in _PRODUCE:
        singles = {_singular(w) for w in words}
        return base in singles and singles - {base} <= _PRODUCE_FORMS
    if staple == 'water':
        return set(words) <= _WATER_WORDS
    return word_in(staple, ing) or word_in(ing, staple)


# ── ABV estimation (Dave Arnold / Jeffrey Morgenthaler dilution model) ────────

# Unicode vulgar fractions → float
_UNICODE_FRACTIONS = {
    '½': 0.5,   '¼': 0.25,  '¾': 0.75,
    '⅓': 1/3,  '⅔': 2/3,  '⅛': 0.125,
    '⅜': 0.375, '⅝': 0.625, '⅞': 0.875,
}

# Unit → fluid ounces conversion
_UNIT_TO_OZ = {
    'oz': 1.0,
    'ml': 1 / 29.5735,
    'cl': 1 / 2.95735,
    'tsp': 1 / 6.0,          # 5 ml
    'tbsp': 0.5,              # 15 ml
    'barspoon': 1 / 6.0,     # ~5 ml — house convention: 1 barspoon = 1 tsp
    'barspoons': 1 / 6.0,
    'dash': 0.021,            # ~0.625 ml per dash (Dave Arnold measurement)
    'dashes': 0.021,
    'drop': 0.005,
    'drops': 0.005,
    'rinse': 0.05,
    'spritz': 0.02,
    'leaves': 0.0,
    'whole': 0.0,
}

# Typical ABV by inventory Style value (fallback when no bottle is matched).
# Keyed on the lowercase Style strings used in bar_inventory.csv.
_STYLE_ABV = {
    # Base spirits
    'vodka': 0.40,
    'gin': 0.42,
    'straight bourbon': 0.45,
    'straight rye': 0.45,
    'fat-washed rye': 0.45,
    'scotch': 0.43,
    'blended scotch': 0.43,
    'single malt scotch': 0.46,
    'irish blended': 0.40,
    'japanese blended': 0.43,
    'rum': 0.40,
    'rhum': 0.40,
    'rhum agricole blanc': 0.50,
    'rhum agricole vieux': 0.42,
    'aged rum': 0.40,
    'overproof rum': 0.57,
    'overproof': 0.57,
    'cachaça': 0.40,
    'clairin': 0.50,
    'batavia arrack': 0.43,
    'blanco tequila': 0.40,
    'reposado tequila': 0.40,
    'mezcal': 0.45,
    'sotol': 0.40,
    'cognac': 0.40,
    'calvados': 0.40,
    'apple brandy': 0.40,
    'pisco': 0.40,
    'aquavit': 0.40,
    'soju': 0.24,
    'absinthe': 0.62,
    # Fortified wines / vermouths
    'sweet vermouth': 0.165,
    'dry vermouth': 0.175,
    'blanc vermouth': 0.165,
    'aperitif wine': 0.165,
    'quinquina': 0.165,
    'amontillado sherry': 0.175,
    'pedro ximénez sherry': 0.175,
    'white port': 0.20,
    'tawny port': 0.20,
    'madeira': 0.20,
    'marsala': 0.18,
    'brut champagne': 0.12,
    'champagne': 0.12,
    'sparkling wine': 0.12,
    # Amari / aperitifs
    'bitter aperitif': 0.22,
    'gentian aperitif': 0.20,
    'gentian amaro': 0.18,
    'artichoke amaro': 0.165,
    'fernet': 0.39,
    'amaro': 0.30,
    'amaro siciliano': 0.29,
    'rabarbaro amaro': 0.24,
    'rhubarb amaro': 0.24,
    'herbal bitter': 0.35,
    'alpine amaro': 0.30,
    'herbal aperitif': 0.30,
    # Liqueurs
    'herbal liqueur': 0.43,
    'herbal elixir': 0.43,
    'elderflower liqueur': 0.20,
    'orange liqueur': 0.40,
    'maraschino': 0.32,
    'cacao liqueur': 0.25,
    'crème de menthe': 0.25,
    'crème de cassis': 0.20,
    'coffee liqueur': 0.20,
    'ginger liqueur': 0.40,
    'allspice dram': 0.22,
    'fruit liqueur': 0.20,
    'apricot liqueur': 0.25,
    'crème de banane': 0.22,
    'limoncello': 0.28,
    'violet liqueur': 0.20,
    'pine liqueur': 0.20,
    'corn liqueur': 0.25,
    'génépi': 0.40,
}

# Dilution water added to a cocktail (oz) by preparation method.
# From Dave Arnold's "Liquid Intelligence" stirring/shaking studies.
_METHOD_DILUTION_OZ = {
    'shake':        1.5,
    'shaken':       1.5,
    'stir':         1.0,
    'stirred':      1.0,
    'swizzle':      0.75,
    'swizzled':     0.75,
    'whipped':      1.25,
    'build':        0.5,
    'built':        0.5,
    'blended':      2.0,
    'flash-blended': 1.25,
    'carbonated':   0,      # its water is listed as an ingredient
}


def _parse_amount(s):
    """Parse a cocktail amount string ('¾', '1½', '1 1/2', '1.25') to float."""
    if not s:
        return None
    s = str(s).strip()
    # Mixed number with unicode fraction: '1½', '2¼', etc.
    for uf, fval in _UNICODE_FRACTIONS.items():
        if uf in s:
            prefix = s[:s.index(uf)].strip()
            try:
                whole = float(prefix) if prefix else 0.0
            except ValueError:
                whole = 0.0
            return whole + fval
    # Space-separated mixed number: '1 1/2'
    if ' ' in s and '/' in s:
        parts = s.split(None, 1)
        try:
            whole = float(parts[0])
            n, d = parts[1].split('/')
            return whole + float(n) / float(d)
        except (ValueError, ZeroDivisionError):
            pass
    # Plain fraction: '3/4'
    if '/' in s:
        try:
            n, d = s.split('/', 1)
            return float(n) / float(d)
        except (ValueError, ZeroDivisionError):
            pass
    # Plain decimal / integer
    try:
        return float(s)
    except ValueError:
        return None


def _ingredient_abv(ing, bottle_abv_map):
    """Return the ABV (0.0–1.0) for one annotated ingredient, or None if unknown.

    Lookup order:
      1. Pantry / non-liquid units → 0.0
      2. Matched source bottle in inventory → use actual ABV
      3. CATEGORY_MAP → _STYLE_ABV fallback
      4. _STYLE_ABV direct name lookup
      5. Zero-pattern keywords (juice, soda, syrup …)
      6. None (unknown — will be treated as 0 but flagged)
    """
    # Non-liquid amounts don't contribute
    unit = (ing.get('unit') or '').lower().strip()
    if unit in ('leaves', 'whole'):
        return 0.0

    # Standard pantry staples (type='pantry') are non-alcoholic
    if ing.get('type') == 'pantry':
        return 0.0

    ing_c = clean(ing.get('name', ''))

    # Helper: find ABV via CATEGORY_MAP + _STYLE_ABV for a cleaned ingredient name
    def _style_lookup(name_c):
        best_key = None
        for key in CATEGORY_MAP:
            kc = clean(key)
            if (kc == name_c or word_in(kc, name_c)) and (
                    best_key is None or len(kc) > len(clean(best_key))):
                best_key = key
        if best_key:
            for style in CATEGORY_MAP[best_key]:
                v = _STYLE_ABV.get(style.lower())
                if v is not None:
                    return v
        return _STYLE_ABV.get(name_c)

    # Specialty pantry items (source='pantry') — could be alcoholic infusions or
    # house-made syrups.  Try a category lookup; if the name looks like a spirit
    # (ABV > 0.15 from the style map), honour that.  Otherwise treat as 0.
    if ing.get('source') == 'pantry':
        v = _style_lookup(ing_c)
        return v if (v is not None and v > 0.15) else 0.0

    # Source bottle matched → use its actual ABV from inventory
    source = ing.get('source') or ''
    if source and source != 'pantry':
        abv = bottle_abv_map.get(normalize(source))
        if abv is not None:
            return abv

    # Category-map + style lookup
    v = _style_lookup(ing_c)
    if v is not None:
        return v

    # Common zero-alcohol patterns
    zero_words = {
        'juice', 'soda', 'water', 'syrup', 'cream', 'egg', 'sugar',
        'honey', 'agave', 'grenadine', 'falernum', 'orgeat', 'coconut',
        'tonic', 'cola', 'salt', 'saline', 'mint', 'basil', 'cucumber',
        'thyme', 'rosemary', 'ice', 'pineapple', 'ginger', 'bitters',
    }
    if set(ing_c.split()) & zero_words:
        return 0.0

    return None  # unknown


def estimate_cocktail_abv(cocktail, inventory):
    """Estimate post-dilution ABV using the Dave Arnold dilution model.

    Must be called AFTER ingredient annotation (ing['source'] must be set).
    Returns (abv_pct: float|None, basis: str|None).
      basis='inventory'  – every spirit matched to a real bottle with known ABV
      basis='estimated'  – some spirits fell back to style-map defaults
    """
    method = cocktail.get('method', '').lower().strip()
    dilution_oz = _METHOD_DILUTION_OZ.get(method, 1.0)

    # Build {normalized_bottle_name: abv_fraction} from inventory
    bottle_abv_map = {}
    for b in inventory:
        abv_str = b.get('ABV', '').strip().rstrip('%')
        try:
            bottle_abv_map[normalize(b['Name'])] = float(abv_str) / 100.0
        except (ValueError, KeyError):
            pass

    total_alcohol_oz = 0.0
    total_liquid_oz  = 0.0
    any_spirit       = False
    all_from_bottles = True

    for ing in cocktail.get('ingredients', []):
        unit = (ing.get('unit') or '').lower().strip()
        oz_factor = _UNIT_TO_OZ.get(unit)
        if oz_factor is None:
            continue  # unknown unit — skip
        amount = _parse_amount(ing.get('amount', ''))
        if amount is None:
            continue
        oz = amount * oz_factor
        if oz <= 0:
            continue

        abv = _ingredient_abv(ing, bottle_abv_map)
        if abv is None:
            all_from_bottles = False
            abv = 0.0  # conservative: treat unknown as non-alcoholic for denominator

        total_liquid_oz  += oz
        total_alcohol_oz += oz * abv
        if abv > 0.05:
            any_spirit = True
            # Check if this spirit was resolved from inventory vs fallback
            source = ing.get('source') or ''
            if not (source and source != 'pantry' and normalize(source) in bottle_abv_map):
                all_from_bottles = False

    if total_liquid_oz == 0 or not any_spirit:
        return None, None

    abv_pct = (total_alcohol_oz / (total_liquid_oz + dilution_oz)) * 100.0
    basis   = 'inventory' if all_from_bottles else 'estimated'
    return round(abv_pct, 1), basis


# ── Data helpers ──────────────────────────────────────────────────────────────

def _atomic_write(path, write_fn, **open_kwargs):
    """Write via a temp file + rename so a kill mid-write can't truncate the data."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f'.{path.name}.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', **open_kwargs) as f:
            write_fn(f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _dump_json(path, data):
    _atomic_write(path, lambda f: json.dump(data, f, indent=2, ensure_ascii=False))


def with_file_lock(fn):
    """Hold the data-file lock for a whole request (load → modify → save)."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _file_lock:
            return fn(*args, **kwargs)
    return wrapper


def load_inventory():
    bottles = []
    if INVENTORY_FILE.exists():
        with open(INVENTORY_FILE, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                bottles.append(dict(row))
    return bottles


def save_inventory(bottles):
    def write(f):
        writer = csv.DictWriter(f, fieldnames=INVENTORY_FIELDS)
        writer.writeheader()
        for b in bottles:
            writer.writerow({k: b.get(k, '') for k in INVENTORY_FIELDS})
    _atomic_write(INVENTORY_FILE, write, newline='')


_tastings.init(load_inventory())


def find_bottle(bottles, name, index=None):
    """Return the row index of a bottle, trusting its name over its position.

    Row positions go stale as soon as another device adds or removes a bottle,
    so an index is only used to choose between rows with the same name."""
    matches = [i for i, b in enumerate(bottles) if b.get('Name') == name]
    if index in matches:
        return index
    return matches[0] if matches else None


def load_inventory_with_notes():
    """Load inventory CSV and merge bottle_notes (in_stock etc.) into each dict."""
    bottles = load_inventory()
    notes   = _db.get_all_bottle_notes()
    for i, b in enumerate(bottles):
        note = notes.get(b['Name'], {'in_stock': True, 'nose': '', 'palate': '', 'finish': '', 'flavor_tags': [], 'spirit_details': {}})
        b['in_stock']       = note['in_stock']
        b['nose']           = note['nose']
        b['palate']         = note['palate']
        b['finish']         = note['finish']
        b['flavor_tags']    = note['flavor_tags']
        b['spirit_details'] = note.get('spirit_details', {})
        b['_index']         = i
    return bottles


def load_cocktails():
    if COCKTAILS_FILE.exists():
        with open(COCKTAILS_FILE, encoding='utf-8') as f:
            return json.load(f).get('cocktails', [])
    return []


def load_distilleries() -> list:
    """Return all distilleries from distilleries.json, sorted by name."""
    if DISTILLERIES_FILE.exists():
        with open(DISTILLERIES_FILE, encoding='utf-8') as f:
            return json.load(f).get('distilleries', [])
    return []


def save_distilleries(distilleries: list):
    """Write the distillery list back to distilleries.json."""
    distilleries = sorted(distilleries, key=lambda d: d.get('name', '').lower())
    _dump_json(DISTILLERIES_FILE, {'distilleries': distilleries})


def load_pantry():
    if PANTRY_FILE.exists():
        with open(PANTRY_FILE, encoding='utf-8') as f:
            p = json.load(f)
        if 'standard_out_of_stock' not in p:
            p['standard_out_of_stock'] = []
        return p
    # Bootstrap defaults
    pantry = {'standard': sorted(DEFAULT_PANTRY_STANDARD), 'specialty': [], 'standard_out_of_stock': []}
    save_pantry(pantry)
    return pantry


def save_pantry(pantry):
    _dump_json(PANTRY_FILE, pantry)


def slugify(name):
    s = name.lower()
    s = re.sub(r"[^\w\s-]", '', s)
    s = re.sub(r'[-\s]+', '-', s)
    return s.strip('-')


def unique_id(name, existing_ids):
    base = slugify(name) or str(uuid.uuid4())[:8]
    candidate = base
    counter = 1
    while candidate in existing_ids:
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def creator_tokens(creator):
    """Split a creator string into one token per person.

    "A, B and C (Bar, City)" → ["A (Bar, City)", "B (Bar, City)", "C (Bar, City)"]
    The parenthetical suffix is attached to each name. ' and ' inside the
    parens (e.g. "Will Elliot (Maison Premiere and Sauvage, Brooklyn)") is
    left alone because only the part before the parens is split.
    """
    creator = (creator or '').strip()
    if not creator:
        return []
    m = re.match(r'^(.*?)\s*(\([^)]*\))?\s*$', creator)
    names_part = (m.group(1) or '').strip()
    suffix     = m.group(2) or ''
    parts = [p.strip() for p in re.split(r',\s*|\s+and\s+', names_part) if p.strip()]
    if not parts:
        return [creator]
    return [f"{p} {suffix}".strip() for p in parts]


def _creator_sort_key(token):
    """Sort creator tokens by the person's last name (ignoring the bar suffix)."""
    name = token.split('(')[0].strip()
    return name.split()[-1].lower() if name else ''


# ── Ingredient matching ───────────────────────────────────────────────────────

class BarStock:
    """What this shelf and pantry can cover. Build one per request: ingredient names
    repeat across hundreds of recipes, so each name is only worked out once."""

    def __init__(self, inventory, pantry):
        pantry = pantry or {}
        self.shelf = matching.Shelf(inventory)
        out = {clean(x) for x in pantry.get('standard_out_of_stock', [])}
        self.staples = [c for c in map(clean, pantry.get('standard', DEFAULT_PANTRY_STANDARD)) if c not in out]
        self.specialty = pantry.get('specialty', [])
        self.specialty_by_id = {s['id']: s for s in self.specialty if s.get('id')}
        self.bottles = {normalize(b['Name']): b for b in inventory}
        self._cache = {}

    def __call__(self, name, premium=False):
        """(level, source) for one ingredient name. source is a bottle or specialty
        name, or 'pantry' for a staple."""
        key = (name, premium)
        if key not in self._cache:
            self._cache[key] = self._check(name, premium)
        return self._cache[key]

    def _check(self, name, premium):
        ing = clean(name)
        if not ing or any(pantry_staple_matches(p, ing) for p in self.staples):
            return EXACT, 'pantry'
        if matching.classify(matching.tidy(name)) == 'absinthe' and 'absinthe' in self.staples:
            return EXACT, 'pantry'

        def pourable(b):
            use = normalize(b.get('Use', ''))
            return b.get('in_stock', True) and use != 'neat only' and (premium or use != 'premium cocktail')

        level, bottle = self.shelf.best(name, pourable)
        if level == EXACT:
            return EXACT, bottle['Name']
        # A house-made preparation beats a substitute bottle, but never a real match:
        # "Chai-Infused Sweet Vermouth" must not stand in for plain sweet vermouth.
        for item in self.specialty:
            p = clean(item.get('name', ''))
            # "Pineapple Juice Adjusted to Lime" is as sour as lime, so it is not pineapple juice.
            if word_in('adjusted', p) and not word_in('adjusted', ing):
                continue
            if item.get('in_stock') and p and (word_in(ing, p) or word_in(p, ing)):
                return EXACT, item['name']
        other = self.either(name)
        if other and other[0].get('in_stock'):
            return EXACT, other[0]['name']
        return (level, bottle['Name']) if bottle else (NONE, None)

    def either(self, name):
        """(pantry card, amount) that serves just as well as this ingredient, or None."""
        want, amount = EITHER.get(clean(name), ('', ''))
        card = next((s for s in self.specialty if s.get('name') == want), None) if want else None
        return card and (card, amount)

    def resolve(self, ing, premium=False):
        """(level, source, linked specialty item) for a recipe's ingredient row."""
        linked = self.specialty_by_id.get(ing.get('pantry_id', ''))
        if ing.get('type') == 'bottle':
            asked = ing.get('bottle_name') or ing['name']
            b = self.bottles.get(normalize(asked))
            # Linking a bottle by hand is permission to pour it, premium or not.
            if b and b.get('in_stock', True) and normalize(b.get('Use', '')) != 'neat only':
                return EXACT, b['Name'], None
            level, source = self(asked, premium)
            if not level:
                level, source = self(ing['name'], premium)
            return level, source, None
        if linked and ing.get('type') != 'pantry':
            ok = linked.get('in_stock', False)
            return (EXACT, linked['name'], linked) if ok else (NONE, None, linked)
        level, source = self(ing['name'], premium)
        return level, source, None


def make_availability_checker(inventory, pantry):
    return BarStock(inventory, pantry)


def get_makeable_status(cocktail, inventory, pantry=None, _checker=None):
    """(can_make, missing names, [(asked for, substitute), ...]). A recipe that only
    works with a close substitute still counts as makeable. Pass _checker (from
    make_availability_checker) when calling in bulk."""
    check = _checker or BarStock(inventory, pantry)
    missing, subs = [], []
    for ing in cocktail.get('ingredients', []):
        level, source, _ = check.resolve(ing, cocktail.get('premium', False))
        if level == NONE:
            missing.append(ing['name'])
        elif level == CLOSE:
            subs.append((ing['name'], source))
    return not missing, missing, subs


def inventory_summary_text(inventory):
    by_cat = {}
    premium = []
    for b in inventory:
        use = normalize(b.get('Use', ''))
        if use == 'neat only' or not b.get('in_stock', True):
            continue
        cat = b.get('Category', 'Other')
        if use == 'premium cocktail':
            premium.append(b.get('Name', ''))
        else:
            by_cat.setdefault(cat, []).append(b.get('Name', ''))
    lines = []
    for cat in sorted(by_cat):
        lines.append(f"{cat}: {', '.join(by_cat[cat])}")
    if premium:
        lines.append(f"Premium/reserve (use for premium cocktails only): {', '.join(premium)}")
    return '\n'.join(lines)


def pantry_summary_text(pantry):
    out = {normalize(x) for x in pantry.get('standard_out_of_stock', [])}
    staples = [x for x in pantry.get('standard', []) if normalize(x) not in out]
    lines = ['PANTRY STAPLES IN STOCK: ' + ', '.join(staples)]
    in_stock = [s['name'] for s in pantry.get('specialty', []) if s.get('in_stock')]
    if in_stock:
        lines.append('HOUSE-MADE IN STOCK: ' + ', '.join(in_stock))
    return '\n'.join(lines)


# ── House wording ─────────────────────────────────────────────────────────────

def save_recipe(cocktail, before=None):
    """Save a recipe in the house wording (house_style.py). before is the saved version, for an edit.

    Steps that weren't touched stay as they are. So do steps typed the same way
    again after the wording was changed: that is how to insist on your own words.
    """
    if isinstance(cocktail.get('instructions'), list):      # an imported recipe can come with a list of steps
        cocktail = {**cocktail, 'instructions': ' '.join(map(str, cocktail['instructions']))}
    if isinstance(cocktail.get('tags'), str):
        cocktail = {**cocktail, 'tags': [t.strip() for t in cocktail['tags'].split(',')]}
    try:
        typed, saved = (((c or {}).get('instructions') or '').replace('\r\n', '\n').strip() for c in (cocktail, before))
        keep = bool(typed) and before is not None and (typed == saved or house_style.steps(typed) == saved)
        cocktail = house_style.recipe(cocktail, keep_steps=keep)
        json.dumps(cocktail)
    except Exception:                # an odd recipe is better saved as it came than lost
        app.logger.exception('House wording failed for %r', cocktail.get('name'))
    return _db.save_cocktail(cocktail, is_local=True)


# ── Pro versions ──────────────────────────────────────────────────────────────
# A pro version is a recipe of its own (so it has its own stock check, history and
# rating) whose pro_of holds the id of the regular recipe. Lists and counts show only
# the regular one; the recipe page switches between them.

def split_pro(cocktails):
    """(recipes for lists and counts, {regular id: pro version}). A pro version whose
    regular recipe is gone counts as an ordinary recipe, so it can't get lost."""
    ids = {c['id'] for c in cocktails if not c.get('pro_of')}
    pros = {c['pro_of']: c for c in cocktails if c.get('pro_of') in ids}
    hidden = {c['id'] for c in pros.values()}
    return [c for c in cocktails if c['id'] not in hidden], pros


def regular_cocktails():
    return split_pro(_db.get_cocktails())[0]


_OWN_NOTES = {'pro version', 'linked as pro version', 'recipe clean-up', 'monthly tidy'}


def add_pro_versions():
    """Add each card and recipe in tools/pro_versions.json once (again when its rev goes up). A deleted one stays deleted."""
    path = BASE_DIR / 'tools' / 'pro_versions.json'
    if not path.exists():
        return
    plan = json.loads(path.read_text(encoding='utf-8'))
    done = set(json.loads(_db.get_setting('pro_versions_added', '') or '[]'))
    before = set(done)
    new_cards = [c for c in plan['pantry'] if f"card:{c['id']}" not in done]
    if new_cards:
        with _file_lock:
            pantry = load_pantry()
            have = {s['id'] for s in pantry['specialty']}
            pantry['specialty'] += [{**c, 'in_stock': False, 'created_at': f'{date.today()}'}
                                    for c in new_cards if c['id'] not in have]
            pantry['specialty'].sort(key=lambda s: s['name'].lower())
            save_pantry(pantry)
        done |= {f"card:{c['id']}" for c in new_cards}
    for pro_id, regular_id in plan['links'].items():
        pro = _db.get_cocktail(pro_id)
        if pro_id not in done and pro and _db.get_cocktail(regular_id):
            # Its first draft spelled the acid out; now the juice is an ingredient with its own card.
            for ing in pro['ingredients']:
                if ing['name'] == 'Orange Juice' and 'acid-adjusted' in ing.get('notes', ''):
                    ing.update(name='Orange Juice Adjusted to Lemon', notes='', type='specialty',
                               pantry_id='orange-juice-adjusted-to-lemon')
            if pro.get('notes', '').startswith('Draft to taste and adjust'):
                pro['notes'] = ('A whiskey sour in which adjusted orange juice takes the place of the lemon. '
                                'If it is thin, add 1 barspoon simple syrup.')
            _db.save_cocktail({**pro, 'pro_of': regular_id}, note='linked as pro version')
            done.add(pro_id)
    for recipe in plan['recipes']:
        rev = recipe.pop('rev', 1)
        key = recipe['id'] if rev == 1 else f"{recipe['id']}@{rev}"
        if key in done or not _db.get_cocktail(recipe['pro_of']):
            continue
        have = _db.get_cocktail(recipe['id'])
        # A newer rev replaces only what Lloid's own runs wrote, never an edited or deleted recipe.
        untouched = have and all(h['note'] in _OWN_NOTES for h in _db.get_history(recipe['id'], limit=1000))
        if untouched or (not have and recipe['id'] not in done):
            _db.save_cocktail(recipe, note='pro version')
        done |= {recipe['id'], key}
    for change in plan.get('changes', []):
        # Changes to standard recipes Ian approved. Applied once, and only if the recipe is still as it was.
        key = f"change:{change['id']}"
        have = None if key in done else _db.get_cocktail(change['id'])
        if not have:
            continue
        if ([[i.get('amount'), i.get('unit'), i.get('name')] for i in have['ingredients']] == change['was']
                and have.get('instructions') == change['was_instructions']):
            new = {k: change[k] for k in ('ingredients', 'instructions') if k in change}
            _db.save_cocktail({**have, **new}, note='approved change')
        else:
            print(f"Left {have['name']} alone: it was edited since the change was written.")
        done.add(key)
    if done != before:
        _db.set_setting('pro_versions_added', json.dumps(sorted(done)))


TIDY_DAYS = 30


def _tidy_state():
    return json.loads(_db.get_setting('tidy', '') or '{}')


def _tidy_questions(state):
    conn = _db._connect()
    try:
        return [q for q in clean_recipes.questions(conn) if q['key'] not in state.get('ignored', [])]
    finally:
        conn.close()


def _cleaned_once():
    """The first big clean-up (tools/clean_recipes.py) recognises a wrong recipe by its exact
    old wording, so nothing may be reworded in bulk before it has run."""
    conn = _db._connect()
    try:
        return conn.execute('SELECT 1 FROM cocktail_history WHERE note=? LIMIT 1', (clean_recipes.NOTE,)).fetchone() is not None
    finally:
        conn.close()


def run_tidy():
    with _file_lock:
        result = clean_recipes.tidy(_db.DB_PATH, DATA_DIR)
        state = {**_tidy_state(), **result, 'at': datetime.now().isoformat(timespec='seconds')}
        state['open'] = len(_tidy_questions(state))
        _db.set_setting('tidy', json.dumps(state, ensure_ascii=False))
    return state


def tidy_if_due():
    if not _cleaned_once():
        return False
    at = _tidy_state().get('at')
    if at and datetime.now() - datetime.fromisoformat(at) < timedelta(days=TIDY_DAYS):
        return False
    run_tidy()
    return True


def _tidy_loop():
    while True:
        try:
            tidy_if_due()
        except Exception:
            app.logger.exception('The monthly tidy failed')
        time.sleep(6 * 3600)


@app.route('/tidy', methods=['GET', 'POST'])
def tidy_page():
    if request.method == 'POST':
        key = request.form.get('leave', '')
        if key:
            state = _tidy_state()
            state['ignored'] = sorted({*state.get('ignored', []), key})
            state['open'] = len(_tidy_questions(state))
            _db.set_setting('tidy', json.dumps(state, ensure_ascii=False))
        elif _cleaned_once():
            state = run_tidy()
            n = len(state['recipes']) + len(state['bottles'])
            flash(f"Tidied {n} recipe{'s' if n != 1 else ''} and bottles." if n else 'Everything was already tidy.', 'success')
        return redirect(url_for('tidy_page'))
    state = _tidy_state()
    names = {c['id']: c['name'] for c in _db.get_cocktails()}
    items = _tidy_questions(state)
    at = datetime.fromisoformat(state['at']) if state.get('at') else None
    return render_template('tidy.html', state=state, items=items, names=names, at=at, ready=_cleaned_once(),
                           due=at + timedelta(days=TIDY_DAYS) if at else None)


# ── Form helper ───────────────────────────────────────────────────────────────

def cocktail_from_form():
    names        = request.form.getlist('ingredient_name')
    amounts      = request.form.getlist('ingredient_amount')
    units        = request.form.getlist('ingredient_unit')
    notes_list   = request.form.getlist('ingredient_notes')
    types        = request.form.getlist('ingredient_type')
    pantry_ids   = request.form.getlist('ingredient_pantry_id')
    bottle_names = request.form.getlist('ingredient_bottle_name')
    ingredients = []
    for i, name in enumerate(names):
        if name.strip():
            ing = {
                'name':        name.strip(),
                'amount':      amounts[i].strip()      if i < len(amounts)      else '',
                'unit':        units[i].strip()        if i < len(units)        else '',
                'notes':       notes_list[i].strip()   if i < len(notes_list)   else '',
                'type':        types[i].strip()        if i < len(types)        else '',
                'pantry_id':   pantry_ids[i].strip()   if i < len(pantry_ids)   else '',
                'bottle_name': bottle_names[i].strip() if i < len(bottle_names) else '',
            }
            # Drop empty optional fields to keep data clean
            if not ing['type']:        del ing['type']
            if not ing['pantry_id']:   del ing['pantry_id']
            if not ing['bottle_name']: del ing['bottle_name']
            ingredients.append(ing)

    # Category chips (multi-select checkboxes) → stored as tags
    category_tags = [t.strip().lower() for t in request.form.getlist('category_tags') if t.strip()]

    # Free-text extra tags (comma-separated)
    extra_tags = [t.strip().lower() for t in request.form.get('extra_tags', '').split(',') if t.strip()]

    # Merge: category tags first, then extra; deduplicate preserving order
    seen = set()
    all_tags = []
    for t in category_tags + extra_tags:
        if t not in seen:
            seen.add(t)
            all_tags.append(t)

    creator = request.form.get('creator', '').strip()
    year    = request.form.get('year', '').strip()

    return {
        'name':         request.form.get('name', '').strip(),
        'description':  request.form.get('description', '').strip(),
        'category':     category_tags[0] if category_tags else '',  # kept for legacy display
        'glass':        request.form.get('glass', '').strip(),
        'method':       request.form.get('method', '').strip(),
        'ingredients':  ingredients,
        'instructions': request.form.get('instructions', '').strip(),
        'garnish':      request.form.get('garnish', '').strip(),
        'source':       request.form.get('source', '').strip(),
        'notes':        request.form.get('notes', '').strip(),
        'tags':         all_tags,
        'premium':      request.form.get('premium') == 'on',
        'creator':      creator,
        'year':         year,
        'prep':         request.form.get('prep', '').replace('\r\n', '\n').strip(),
        'pro_of':       request.form.get('pro_of', '').strip(),
    }



# ── Spirit classification ─────────────────────────────────────────────────────

# (label, [keywords-in-ingredient-name], url-key-for-?spirit= param)
_SPIRIT_BUCKETS = [
    ('Rum',              ['rum', 'rhum', 'cachaça', 'cachaca', 'clairin', 'batavia'], 'rum'),
    ('Whiskey',          ['bourbon', 'rye', 'scotch', 'whiskey', 'whisky', 'irish'], 'whiskey'),
    ('Tequila / Mezcal', ['tequila', 'mezcal', 'sotol'],                             'tequila'),
    ('Gin',              ['gin'],                                                      'gin'),
    ('Vodka',            ['vodka'],                                                    'vodka'),
    ('Cognac / Brandy',  ['cognac', 'calvados', 'brandy', 'pisco', 'armagnac'],       'cognac'),
    ('Amaro',            ['amaro', 'campari', 'aperol', 'cynar', 'fernet', 'suze'],   'amaro'),
    ('Vermouth / Wine',  ['vermouth', 'sherry', 'port', 'madeira', 'lillet'],         'vermouth'),
]


def classify_cocktail_spirit(cocktail):
    """Return (label, url_key) for the primary spirit in a cocktail."""
    for ing in cocktail.get('ingredients', []):
        if ing.get('type') == 'pantry':
            continue
        name = normalize(ing.get('name', ''))
        for label, keywords, url_key in _SPIRIT_BUCKETS:
            # Whole words only: "gin" must not match "ginger syrup".
            if any(word_in(kw, name) for kw in keywords):
                return label, url_key
    return 'Other', None


# ── Host and guests ───────────────────────────────────────────────────────────
# Once the host sets a PIN, everyone else can look, order and chat, but not change
# anything. New routes are protected without extra work: every request that is not a
# plain GET needs the host unless its endpoint is listed here.

GUEST_ACTIONS = {'ask_stream', 'ask_save', 'cocktail_order', 'host_login'}
HOST_PAGES = {'settings_page', 'import_page', 'cocktail_new', 'cocktail_edit', 'cocktails_deleted',
              'suggestions_page', 'premium_review', 'taste_page', 'tidy_page', 'bottle_edit'}
_wrong_pins = {}     # address → times of recent wrong PINs


def is_host():
    """True for the signed-in host, and for everyone until a PIN has been set."""
    if 'is_host' not in g:
        pin_hash = _db.get_setting('host_pin_hash')
        # The cookie holds the end of the hash, so changing the PIN signs out every device.
        g.is_host = not pin_hash or session.get('host') == pin_hash[-16:]
    return g.is_host


@app.before_request
def _host_only():
    if request.endpoint == 'static' or is_host():
        return None
    changes = request.method not in ('GET', 'HEAD', 'OPTIONS')
    if (changes and request.endpoint not in GUEST_ACTIONS) or request.endpoint in HOST_PAGES:
        if changes and (request.is_json or request.headers.get('Sec-Fetch-Mode') != 'navigate'):
            return jsonify({'success': False, 'error': 'Only the host can change this.'}), 403
        flash('Sign in as host to do that.', 'error')
        return redirect(url_for('host_login', next='' if changes else request.path))
    return None


@app.context_processor
def _host_context():
    host = is_host()
    return {'is_host': host, 'pin_set': bool(_db.get_setting('host_pin_hash')),
            'suggestion_count': _db.count_suggestions() if host else 0,
            'tidy_count': _tidy_state().get('open', 0) if host else 0}


@app.route('/host', methods=['GET', 'POST'])
def host_login():
    target = request.values.get('next', '')
    if not re.match(r'/[^/\\]', target):       # only ever return to a page of this app
        target = url_for('index')
    pin_hash = _db.get_setting('host_pin_hash')
    if request.method == 'POST' and pin_hash:
        now = time.time()
        tries = [t for t in _wrong_pins.get(request.remote_addr, []) if now - t < 300]
        if len(tries) >= 5:
            flash('Too many wrong PINs. Wait five minutes and try again.', 'error')
        elif check_password_hash(pin_hash, request.form.get('pin', '').strip()):
            _wrong_pins.pop(request.remote_addr, None)
            session.permanent = True
            session['host'] = pin_hash[-16:]
            return redirect(target)
        else:
            _wrong_pins[request.remote_addr] = tries + [now]
            flash('That PIN is not right.', 'error')
    return render_template('host.html', next=target)


@app.route('/host/logout', methods=['POST'])
def host_logout():
    session.pop('host', None)
    return redirect(url_for('index'))


@app.route('/settings/pin', methods=['POST'])
def settings_pin():
    pin = request.form.get('pin', '').strip()
    if not re.fullmatch(r'\d{4,12}', pin):
        flash('Use 4 to 12 digits for the PIN.', 'error')
    else:
        pin_hash = generate_password_hash(pin)
        _db.set_setting('host_pin_hash', pin_hash)
        session.permanent = True
        session['host'] = pin_hash[-16:]
        flash('PIN saved. This device is signed in as host, and guests can no longer edit.', 'success')
    return redirect(url_for('settings_page'))


# ── Recipe suggestions from guests ────────────────────────────────────────────

def _suggest_recipe(raw):
    """Keep a guest's recipe for the host to look at. Only known text fields are kept."""
    text = lambda v, n: str(v if v is not None else '').strip()[:n]
    ings = [{k: text(i.get(k), 120) for k in ('name', 'amount', 'unit', 'notes')}
            for i in (raw.get('ingredients') or [])[:25] if isinstance(i, dict) and i.get('name')]
    recipe = {k: text(raw.get(k), 1500) for k in
              ('name', 'category', 'glass', 'method', 'instructions', 'garnish', 'notes')}
    recipe['name'] = recipe['name'][:80]
    recipe['ingredients'] = ings
    recipe['tags'] = [text(t, 30).lower() for t in (raw.get('tags') or [])[:8] if isinstance(t, str)]
    guest = text(raw.get('suggested_by'), 40)
    if not recipe['name'] or not ings:
        return jsonify({'success': False, 'error': 'That recipe has no ingredients yet.'}), 400
    if _db.count_suggestions() >= 50:
        return jsonify({'success': False, 'error': 'The host has a full stack of suggestions already.'}), 429
    _db.add_suggestion(recipe, guest)
    topic = _db.get_setting('ntfy_topic', '').strip()
    if topic:
        base = _db.get_setting('ntfy_base_url', '').strip().rstrip('/')
        try:
            _send_ntfy(topic, f"Recipe suggestion: {recipe['name']}", f"From {guest or 'a guest'}",
                       f'{base}/suggestions' if base else '')
        except Exception:
            pass                     # the suggestion is saved either way
    return jsonify({'success': True, 'suggested': True})


@app.route('/suggestions')
def suggestions_page():
    stock = make_availability_checker(load_inventory_with_notes(), load_pantry())
    items = _db.get_suggestions()
    for s in items:
        s['can_make'], s['missing'], _ = get_makeable_status(s['recipe'], [], None, _checker=stock)
    return render_template('suggestions.html', suggestions=items)


@app.route('/suggestions/<int:suggestion_id>/<any(accept, decline):action>', methods=['POST'])
def suggestion_answer(suggestion_id, action):
    s = _db.pop_suggestion(suggestion_id)
    if not s:
        flash('That suggestion was already dealt with.', 'error')
    elif action == 'accept':
        recipe = s['recipe']
        recipe['id'] = unique_id(recipe['name'], {c['id'] for c in _db.get_cocktails()})
        recipe['created_at'] = datetime.now().strftime('%Y-%m-%d')
        if s['guest']:
            recipe['creator'] = s['guest']
        save_recipe(recipe)
        flash(f"Added {recipe['name']}.", 'success')
        return redirect(url_for('cocktail_detail', cocktail_id=recipe['id']))
    else:
        flash(f"Declined {s['recipe']['name']}.", 'success')
    return redirect(url_for('suggestions_page'))


# ── Premium bottles, one at a time ────────────────────────────────────────────

@app.route('/premium')
def premium_review():
    """Premium bottles the host has not decided on yet, with what each would open up."""
    inventory, pantry = load_inventory_with_notes(), load_pantry()
    decided = set(json.loads(_db.get_setting('premium_reviewed', '[]')))
    premium = [b for b in inventory if normalize(b.get('Use')) == 'premium cocktail']
    todo = sorted((b for b in premium if b['Name'] not in decided),
                  key=lambda b: (not b['in_stock'], b['Name'].lower()))
    bottle, uses, opens = (todo[0] if todo else None), [], []
    skip = request.args.get('after')
    if skip and any(b['Name'] == skip for b in todo):
        i = next(i for i, b in enumerate(todo) if b['Name'] == skip)
        bottle = (todo[i + 1:] + todo[:1])[0]
    if bottle:
        as_mixer = [dict(b, Use='Cocktail', in_stock=True) if b['Name'] == bottle['Name'] else b for b in inventory]
        before, after = BarStock(inventory, pantry), BarStock(as_mixer, pantry)
        for c in _db.get_cocktails():
            if not get_makeable_status(c, [], None, _checker=after)[0]:
                continue
            if not get_makeable_status(c, [], None, _checker=before)[0]:
                opens.append(c)
            elif any(after.resolve(i, c.get('premium', False))[1] == bottle['Name'] for i in c['ingredients']):
                uses.append(c)
    return render_template('premium.html', bottle=bottle, left=len(todo), total=len(premium),
                           opens=opens, uses=uses)


@app.route('/premium', methods=['POST'])
@with_file_lock
def premium_decide():
    name, choice = request.form.get('name', ''), request.form.get('use', '')
    bottles = load_inventory()
    idx = find_bottle(bottles, name)
    if idx is None or choice not in ('Cocktail', 'Premium Cocktail', 'Neat Only'):
        flash('That bottle was changed on another device. Here is the current list.', 'error')
        return redirect(url_for('premium_review'))
    if choice == 'Premium Cocktail':
        decided = set(json.loads(_db.get_setting('premium_reviewed', '[]')))
        _db.set_setting('premium_reviewed', json.dumps(sorted(decided | {name}), ensure_ascii=False))
    else:
        bottles[idx]['Use'] = choice
        save_inventory(bottles)
    return redirect(url_for('premium_review'))


# ── Drink drawings ────────────────────────────────────────────────────────────
_GLASS_SHAPES = [
    ('bowl',  ('punch bowl', 'pitcher')),
    ('tiki',  ('tiki', 'coconut', 'mug', 'hurricane', 'julep')),
    ('flute', ('flute',)),
    ('tall',  ('highball', 'collins', 'pilsner', 'fizz', 'sling', 'toddy', 'belgi')),
    ('coupe', ('coupe', 'nick', 'cocktail', 'martini', 'port', 'snifter')),
]
# First match wins, so the strongest colourings come first.
_POUR_COLORS = [
    ('#8d6bb8', ('violette', 'yvette', 'purple')),
    ('#6b3f2a', ('coffee', 'espresso', 'cola', 'mole', 'averna', 'fernet', 'cynar')),
    ('#c8432f', ('campari', 'grenadine', 'raspberry', 'cranberry', 'beet', 'cassis', 'strawberry', 'watermelon', 'blackberr')),
    ('#e8743b', ('aperol', 'carrot', 'apricot', 'blood orange')),
    ('#9db85a', ('green chartreuse', 'midori', 'menthe', 'cucumber', 'matcha', 'basil', 'celery')),
    ('#f0b63c', ('pineapple', 'passion', 'orange juice', 'egg yolk')),
    ('#b8602c', ('sweet vermouth', 'punt e mes', 'amaro')),
    ('#ead58c', ('lemon juice', 'lime juice', 'grapefruit juice', 'champagne')),
    ('#c98a3a', ('whiskey', 'bourbon', 'rye', 'scotch', 'cognac', 'brandy', 'calvados', 'aged', 'dark rum')),
]

_BASICS = re.compile(r'saline|salt|simple syrup|sugar|(?:lemon|lime) juice|bitters|water|soda|egg|ice', re.I)


@app.template_filter('drink_art')
def drink_art(cocktail):
    """(glass shape, liquid colour) for the drawing on a recipe card."""
    glass = normalize(cocktail.get('glass', ''))
    shape = next((s for s, words in _GLASS_SHAPES if any(w in glass for w in words)), 'rocks')
    if not glass:
        shape = 'coupe'
    names = ' | '.join(normalize(i.get('name', '')) for i in cocktail.get('ingredients', []) if 'bitters' not in normalize(i.get('name', '')))
    return shape, next((c for c, words in _POUR_COLORS if any(w in names for w in words)), '#e6dcc0')


# ── Routes: home ──────────────────────────────────────────────────────────────

def _greeting():
    hour = datetime.now().hour
    return 'Good morning' if 4 <= hour < 12 else 'Good afternoon' if 12 <= hour < 17 else 'Good evening'


@app.route('/')
def index():
    inventory = load_inventory_with_notes()
    pantry    = load_pantry()
    cocktails = regular_cocktails()
    _check    = make_availability_checker(inventory, pantry)
    statuses  = [get_makeable_status(c, inventory, pantry, _checker=_check) for c in cocktails]
    makeable  = sum(1 for ok, _, _ in statuses if ok)
    with_subs = sum(1 for ok, _, subs in statuses if ok and subs)

    # Bottle stats by category — count only in-stock bottles
    by_cat = {}
    for b in inventory:
        if not b.get('in_stock', True):
            continue
        cat = b.get('Category', 'Other')
        by_cat[cat] = by_cat.get(cat, 0) + 1

    # Cocktail stats by base spirit
    spirit_counts = {}
    for c in cocktails:
        label, url_key = classify_cocktail_spirit(c)
        if label not in spirit_counts:
            spirit_counts[label] = {'count': 0, 'url_key': url_key}
        spirit_counts[label]['count'] += 1
    spirit_stats = sorted(
        [(label, v['count'], v['url_key']) for label, v in spirit_counts.items() if label != 'Other'],
        key=lambda x: -x[1]
    )
    if 'Other' in spirit_counts:
        spirit_stats.append(('Other', spirit_counts['Other']['count'], None))

    # Recently viewed cocktails
    rv_ids = _db.get_recently_viewed(8)
    recently_viewed = []
    for rv in rv_ids:
        c = _db.get_cocktail(rv['cocktail_id'])
        if c:
            c['can_make'] = get_makeable_status(c, inventory, pantry, _checker=_check)[0]
            c['spirit_label'], _ = classify_cocktail_spirit(c)
            recently_viewed.append(c)

    return render_template('index.html',
                           bottle_count=sum(1 for b in inventory if b.get('in_stock', True)),
                           cocktail_count=len(cocktails),
                           makeable_count=makeable,
                           with_subs=with_subs,
                           greeting=_greeting(),
                           categories=by_cat,
                           spirit_stats=spirit_stats,
                           recently_viewed=recently_viewed)


# ── Routes: inventory ─────────────────────────────────────────────────────────

@app.route('/inventory')
def inventory():
    bottles = sorted(load_inventory_with_notes(), key=lambda b: b.get('Name', '').lower())
    cats    = sorted(set(b.get('Category', '') for b in bottles if b.get('Category')))
    places = {n: (i + 1, len(names)) for names in _tastings.orders().values() for i, n in enumerate(names)}
    for b in bottles:
        b['rank'] = places.get(b['Name'])
    return render_template('inventory.html', bottles=bottles, categories=cats, all_distilleries=load_distilleries())


@app.route('/bottles/edit')
def bottle_edit():
    bottles = load_inventory_with_notes()
    idx = find_bottle(bottles, request.args.get('name', ''))
    if idx is None:
        flash('That bottle is not on the shelf.', 'error')
        return redirect(url_for('inventory'))
    return render_template('bottle_edit.html', bottle=bottles[idx], all_distilleries=load_distilleries(),
                           categories=sorted({b['Category'] for b in bottles if b.get('Category')}),
                           custom_flavor_tags=json.loads(_db.get_setting('custom_flavor_tags', '{}')),
                           custom_spirit_options=json.loads(_db.get_setting('custom_spirit_options', '{}')))


@app.route('/inventory/flavor-tags/add', methods=['POST'])
def inventory_flavor_tags_add():
    """Persist a new custom flavor tag under a named group."""
    group = request.form.get('group', '').strip()
    value = request.form.get('value', '').strip()
    label = request.form.get('label', '').strip()
    if not group or not value:
        return jsonify({'success': False}), 400
    current = json.loads(_db.get_setting('custom_flavor_tags', '{}'))
    if group not in current:
        current[group] = []
    if not any(t['value'] == value for t in current[group]):
        current[group].append({'value': value, 'label': label or value})
    _db.set_setting('custom_flavor_tags', json.dumps(current))
    return jsonify({'success': True, 'tags': current[group]})


def _normalise_abv(bottle: dict) -> dict:
    """Ensure ABV always ends with '%' if a value is present."""
    abv = bottle.get('ABV', '').strip()
    if abv and not abv.endswith('%'):
        bottle['ABV'] = abv + '%'
    return bottle


# Built-in chip values per spirit-option group (mirror the static chips in inventory.html)
_DEFAULT_SPIRIT_OPTIONS = {
    'still_type':            {'pot', 'column'},
    'fermentation_materials': {'molasses', 'cane-juice', 'cane-syrup', 'turbinado',
                               'piloncillo', 'dunder', 'muck'},
    'agave_species':         {'espadin', 'blue-weber', 'tobala', 'tepeztate', 'arroqueno',
                              'madrecuixe', 'cuishe', 'tobaziche', 'jabali', 'mexicano',
                              'cenizo', 'salmiana'},
}

_DEFAULT_SPIRIT_OPTION_LABELS = {
    'still_type': {'pot': 'Pot', 'column': 'Column'},
    'fermentation_materials': {
        'molasses': 'Molasses', 'cane-juice': 'Cane Juice', 'cane-syrup': 'Cane Syrup',
        'turbinado': 'Turbinado', 'piloncillo': 'Piloncillo', 'dunder': 'Dunder', 'muck': 'Muck',
    },
    'agave_species': {
        'espadin': 'Espadín', 'blue-weber': 'Blue Weber', 'tobala': 'Tobalá',
        'tepeztate': 'Tepeztate', 'arroqueno': 'Arroqueño', 'madrecuixe': 'Madrecuixe',
        'cuishe': 'Cuishe', 'tobaziche': 'Tobaziche', 'jabali': 'Jabalí',
        'mexicano': 'Mexicano', 'cenizo': 'Cenizo', 'salmiana': 'Salmiana',
    },
}

# Mirror of FLAVOR_GROUPS in inventory.html — used for Settings grouping
_FLAVOR_GROUPS = [
    ('Tropical Fruit', [('banana','Banana'),('pineapple','Pineapple'),('mango','Mango'),
      ('coconut','Coconut'),('passion-fruit','Passion Fruit'),('papaya','Papaya'),
      ('guava','Guava'),('lychee','Lychee'),('tropical-fruit','Tropical Fruit (generic)'),]),
    ('Citrus', [('lemon','Lemon'),('lime','Lime'),('orange','Orange'),
      ('grapefruit','Grapefruit'),('tangerine','Tangerine'),('citrus-zest','Citrus Zest'),]),
    ('Stone & Other Fruit', [('peach','Peach'),('apricot','Apricot'),('cherry','Cherry'),
      ('plum','Plum'),('apple','Apple'),('pear','Pear'),('berry','Berry'),
      ('strawberry','Strawberry'),('raspberry','Raspberry'),('grape','Grape'),
      ('melon','Melon'),('green-fruit','Green Fruit (generic)'),]),
    ('Dried Fruit', [('raisin','Raisin'),('date','Date'),('fig','Fig'),('prune','Prune'),
      ('currant','Currant'),('dried-mango','Dried Mango'),]),
    ('Floral', [('floral','Floral'),('rose','Rose'),('jasmine','Jasmine'),('violet','Violet'),
      ('orange-blossom','Orange Blossom'),('lavender','Lavender'),]),
    ('Herbal & Vegetal', [('mint','Mint'),('grassy','Grassy'),('herbal','Herbal'),
      ('anise','Anise'),('eucalyptus','Eucalyptus'),('tobacco-leaf','Tobacco Leaf'),
      ('vegetal','Vegetal'),('sugarcane','Sugarcane'),('agricole','Agricole'),]),
    ('Baking Spice', [('vanilla','Vanilla'),('cinnamon','Cinnamon'),('clove','Clove'),
      ('nutmeg','Nutmeg'),('allspice','Allspice'),('cardamom','Cardamom'),('ginger','Ginger'),]),
    ('Heat & Pepper', [('black-pepper','Black Pepper'),('white-pepper','White Pepper'),
      ('chili','Chili'),('spicy-heat','Spicy Heat'),]),
    ('Sweet & Caramel', [('caramel','Caramel'),('toffee','Toffee'),('butterscotch','Butterscotch'),
      ('molasses','Molasses'),('honey','Honey'),('brown-sugar','Brown Sugar'),
      ('maple','Maple'),('malty','Malty'),]),
    ('Chocolate & Coffee', [('chocolate','Chocolate'),('dark-chocolate','Dark Chocolate'),
      ('cocoa','Cocoa'),('coffee','Coffee'),('espresso','Espresso'),('mocha','Mocha'),]),
    ('Wood & Oak', [('oak','Oak'),('cedar','Cedar'),('leather','Leather'),('tobacco','Tobacco'),
      ('resin','Resin'),('char','Char'),('sawdust','Sawdust'),]),
    ('Earth & Smoke', [('smoky','Smoky'),('peaty','Peaty'),('earthy','Earthy'),('ash','Ash'),
      ('mineral','Mineral'),('gunpowder','Gunpowder'),]),
    ('Funk & Ferment', [('funky','Funky'),('overripe','Overripe'),('barnyard','Barnyard'),
      ('acetone','Acetone'),('wax','Wax'),('solvent','Solvent'),('ester','Ester'),
      ('rubber','Rubber'),('petroleum','Petroleum'),('bubblegum','Bubblegum'),]),
    ('Texture & Other', [('creamy','Creamy'),('buttery','Buttery'),('almond','Almond'),
      ('walnut','Walnut'),('briny','Briny'),('bitter','Bitter'),('sour','Sour'),
      ('medicinal','Medicinal'),('brioche','Brioche'),('umami','Umami'),('olive','Olive'),]),
]
_FLAVOR_VALUE_TO_GROUP  = {v: g for g, tags in _FLAVOR_GROUPS for v, _ in tags}
_FLAVOR_VALUE_TO_LABEL  = {v: l for _, tags in _FLAVOR_GROUPS for v, l in tags}


def _register_custom_spirit_options(spirit_details: dict):
    """Persist any non-default still-type / fermentation / agave values globally so
    they become selectable chips when editing any bottle of that kind."""
    if not isinstance(spirit_details, dict):
        return
    current = json.loads(_db.get_setting('custom_spirit_options', '{}'))
    changed = False
    for group in ('still_type', 'fermentation_materials', 'agave_species'):
        values = spirit_details.get(group) or []
        if not isinstance(values, list):
            continue
        defaults = _DEFAULT_SPIRIT_OPTIONS[group]
        existing = current.setdefault(group, [])
        existing_vals = {o['value'] for o in existing if isinstance(o, dict)}
        for v in values:
            if not v or v in defaults or v in existing_vals:
                continue
            label = v.replace('-', ' ').title()
            existing.append({'value': v, 'label': label})
            existing_vals.add(v)
            changed = True
    if changed:
        _db.set_setting('custom_spirit_options', json.dumps(current))


@app.route('/inventory/add', methods=['POST'])
@with_file_lock
def inventory_add():
    bottles = load_inventory()
    new = {f: request.form.get(f, '').strip() for f in INVENTORY_FIELDS}
    if any(b.get('Name', '').lower() == new['Name'].lower() for b in bottles):
        # Notes, stock and rankings are keyed by name, so a second bottle with the
        # same name would silently share (and overwrite) the first one's.
        flash(f"\"{new['Name']}\" is already on the shelf. Add a detail such as the vintage or batch to the name.", 'error')
    elif new.get('Name'):
        _normalise_abv(new)
        bottles.append(new)
        save_inventory(bottles)
        try:
            dist_ids = json.loads(request.form.get('distillery_ids', '[]'))
        except (ValueError, TypeError):
            dist_ids = []
        # Rich production data captured from a tech-sheet upload (optional)
        try:
            extra = json.loads(request.form.get('extra_data') or '{}')
        except (ValueError, TypeError):
            extra = {}
        spirit_details = extra.get('spirit_details') or {}
        new_dist = extra.get('new_distillery') or {}
        if new_dist.get('name'):
            dist_ids.append(_create_distillery(new_dist)['id'])
        barcode = bottle_lookup.tidy_barcode(extra.get('barcode'))
        if barcode:
            _db.remember_barcode(barcode, new['Name'], new)
        if dist_ids:
            spirit_details['distilleries'] = dist_ids
        note_kwargs = {'in_stock': True} if _tastings.get_tried(new['Name']) else {}
        if spirit_details:
            note_kwargs['spirit_details'] = spirit_details
        for fld in ('nose', 'palate', 'finish'):
            if extra.get(fld):
                note_kwargs[fld] = extra[fld]
        if extra.get('flavor_tags'):
            note_kwargs['flavor_tags'] = extra['flavor_tags']
        if note_kwargs:
            _db.set_bottle_note(new['Name'], **note_kwargs)
            _register_custom_spirit_options(spirit_details)
        _tastings.drop_tried(new['Name'])
        _tastings.add_shelf_tags(new['Name'], _tastings.flavors_of(new['Name']))
        flash(f"Added \"{new['Name']}\" to inventory.", 'success')
    return redirect(url_for('inventory'))


# ── Routes: bottle lookup ─────────────────────────────────────────────────────
# The matching and gap filling live in bottle_lookup.py; the browser side is
# static/bottle-lookup.js. These routes only report what a bottle is. Saving is up
# to the page that asked.

_IMAGE_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/gif'}


def known_bottle_names():
    """Every bottle Lloid has, on the shelf or not. A lookup never creates a duplicate of these."""
    return [b['Name'] for b in all_bottles()]


def _shelf_vocabulary(shelf):
    """The categories and styles already in use, so new bottles land in the same filters."""
    cats   = Counter(b['Category'] for b in shelf if b.get('Category'))
    styles = Counter(b['Style'] for b in shelf if b.get('Style'))
    return [c for c, _ in cats.most_common()], [s for s, _ in styles.most_common(60)]


def _ask_about_bottle(content, effort='low', tools=None, schema=bottle_lookup.SCHEMA):
    """One structured question to Claude. Returns (reply dict, links it found)."""
    client   = claude_client().with_options(timeout=90, max_retries=1)
    messages = [{'role': 'user', 'content': content}]
    # extra_body, because the SDK installed on the Mac may predate these options.
    extra    = {'output_config': {'effort': effort, 'format': {'type': 'json_schema', 'schema': schema}}}
    kwargs   = {'model': LOOKUP_MODEL, 'max_tokens': 8000, 'messages': messages}
    if tools:
        kwargs['tools'] = tools
    links = []
    for _ in range(4):
        try:
            msg = client.messages.create(**kwargs, extra_body=extra)
        except anthropic.BadRequestError:
            if 'output_config' not in extra:
                raise
            app.logger.warning('Bottle lookup: %s refused the structured request, retrying plain', LOOKUP_MODEL)
            extra.pop('output_config')      # an older model set through LLOID_MODEL
            continue
        for block in msg.content:
            found = getattr(block, 'content', None)
            if block.type == 'web_search_tool_result' and isinstance(found, list):
                # An older SDK hands these over as plain dicts.
                pages = [r if isinstance(r, dict) else r.to_dict() for r in found]
                links += [{'url': r['url'], 'title': r.get('title') or ''} for r in pages
                          if str(r.get('url')).startswith('https://')]
        if msg.stop_reason != 'pause_turn':
            break
        messages.append({'role': 'assistant', 'content': msg.content})
        container = getattr(msg, 'container', None)
        if container:
            extra['container'] = container.id
    if msg.stop_reason != 'end_turn':
        raise ValueError(f'lookup stopped early: {msg.stop_reason}')
    # With web search the JSON is the last text block; earlier ones are commentary.
    texts = [b.text for b in msg.content if b.type == 'text' and b.text.strip()]
    try:
        return bottle_lookup.parse_reply(texts[-1] if texts else ''), links
    except ValueError:
        return bottle_lookup.parse_reply(''.join(texts)), links


def _lookup_errors(fn):
    """Turn anything that can go wrong while asking Claude into a sentence for the page."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except anthropic.RateLimitError:
            error, code = 'Lloid is over its Claude limit for the moment. Try again in a minute.', 503
        except anthropic.APIStatusError as e:
            app.logger.warning('Bottle lookup failed: %s', e)
            error, code = f'Claude turned the request down (error {e.status_code}).', 502
        except anthropic.APIConnectionError:
            error, code = 'Lloid could not reach Claude. Check the internet connection.', 502
        except ValueError as e:
            app.logger.warning('Bottle lookup failed: %s', e)
            error = str(e) if 'API_KEY' in str(e) else 'Lloid could not make sense of that one.'
            code = 503 if 'API_KEY' in str(e) else 502
        return jsonify({'success': False, 'error': error}), code
    return wrapper


def _file_block(upload):
    """A Claude content block for an uploaded photo or PDF, or None when it is neither."""
    data = upload.read()
    if not data:
        return None
    kind = (upload.content_type or '').split(';')[0].lower()
    if kind == 'application/pdf' or (upload.filename or '').lower().endswith('.pdf'):
        kind, block = 'application/pdf', 'document'
    elif kind in _IMAGE_TYPES:
        block = 'image'
    else:
        return None
    return {'type': block, 'source': {'type': 'base64', 'media_type': kind,
                                      'data': base64.b64encode(data).decode('ascii')}}


def _apply_reading(result, reading, known):
    bottle_lookup.add_reading(result, reading)
    if reading.get('shelf_match') in known:
        result['match'] = {'name': reading['shelf_match']}
    result['barcode'] = result['barcode'] or bottle_lookup.tidy_barcode(reading.get('barcode'))


@app.route('/bottles/lookup', methods=['POST'])
@_lookup_errors
def bottle_find():
    """Identify a bottle from any of: image (photo or PDF), barcode, name."""
    shelf, known   = load_inventory(), known_bottle_names()
    distilleries   = load_distilleries()
    result         = bottle_lookup.blank_result()
    result['barcode'] = bottle_lookup.tidy_barcode(request.form.get('barcode'))
    name           = request.form.get('name', '').strip()[:200]
    upload         = request.files.get('image')
    hint           = ''

    def done():
        bottle_lookup.finish(result, distilleries, shelf, known)
        return jsonify({'success': True, **result})

    if result['barcode']:
        seen = _db.get_barcode(result['barcode'])
        if seen:
            if seen['bottle_name'] in known:
                result['match'] = {'name': seen['bottle_name']}
            for field, value in {**seen['fields'], 'Name': seen['bottle_name']}.items():
                if field in bottle_lookup.FIELDS:
                    bottle_lookup.put(result, field, value, bottle_lookup.LOOKED_UP, 'scanned before')
            return done()
        hint = bottle_lookup.barcode_title(result['barcode'])

    if name and not upload:
        exact, _ = bottle_lookup.match_names(name, known)
        if exact:
            result['match'] = {'name': exact}
            return done()

    content = []
    if upload:
        block = _file_block(upload)
        if not block:
            return jsonify({'success': False, 'error': 'That file is not a photo or PDF Lloid can read.'}), 400
        content.append(block)
    elif not (name or hint):
        if not request.form.get('barcode'):
            return jsonify({'success': False, 'error': 'Send a photo, a barcode or a name.'}), 400
        return done()          # a barcode nobody knows: the page asks for the front label

    task = ('sheet' if request.form.get('kind') == 'sheet' else 'photo') if upload else 'name'
    cats, styles = _shelf_vocabulary(shelf)
    content.append({'type': 'text', 'text': bottle_lookup.build_prompt(
        task, cats, styles, known, name if name and not upload else hint)})
    reading, _ = _ask_about_bottle(
        content, schema=bottle_lookup.SHEET_SCHEMA if task == 'sheet' else bottle_lookup.SCHEMA)
    if not upload:
        reading['from_label'] = []
        # What Ian typed, or the database said, still names the bottle if Claude does not know it.
        full = reading.get('Name') or name or hint
        source = (bottle_lookup.LABEL if clean(full) == clean(name) else
                  bottle_lookup.INFERRED if name else bottle_lookup.LOOKED_UP)
        bottle_lookup.put(result, 'Name', full, source)
    for part in ('nose', 'palate', 'finish'):
        if reading.get(part):
            result[part] = str(reading[part])
    _apply_reading(result, reading, known)

    # The number may only have been legible to Claude, not to the barcode reader.
    if upload and result['barcode'] and not hint and not result['fields']['Name']:
        seen = _db.get_barcode(result['barcode'])
        title = seen['bottle_name'] if seen else bottle_lookup.barcode_title(result['barcode'])
        if title:
            bottle_lookup.put(result, 'Name', title, bottle_lookup.LOOKED_UP)
            reading, _ = _ask_about_bottle([{'type': 'text', 'text': bottle_lookup.build_prompt(
                'name', cats, styles, known, title)}])
            reading['from_label'] = []
            _apply_reading(result, reading, known)
    return done()


@app.route('/bottles/lookup/more', methods=['POST'])
@_lookup_errors
def bottle_find_more():
    """Search the web for the blanks and guesses in an earlier result. What was read off
    the label stays as it is."""
    sent = request.get_json(silent=True) or {}
    result = bottle_lookup.blank_result()
    for field in bottle_lookup.FIELDS:
        source = (sent.get('sources') or {}).get(field)
        if source in bottle_lookup._RANK:
            bottle_lookup.put(result, field, (sent.get('fields') or {}).get(field), source,
                              str((sent.get('why') or {}).get(field) or '')[:120])
    if not result['fields']['Name']:
        return jsonify({'success': False, 'error': 'Lloid needs a name to search for.'}), 400
    details = sent.get('spirit_details')
    if isinstance(details, dict):
        result['spirit_details'] = details
        result['details_source'] = sent.get('details_source') if sent.get('details_source') in bottle_lookup._RANK else ''
    if isinstance(sent.get('distillery'), dict) and sent['distillery'].get('name'):
        d = sent['distillery']
        result['distillery'] = {'id': d.get('id'), 'source': d.get('source'),
                                **{k: str(d.get(k) or '')[:120] for k in ('name', 'city', 'region', 'country')}}
    result['barcode'] = bottle_lookup.tidy_barcode(sent.get('barcode'))

    shelf = load_inventory()
    cats, styles = _shelf_vocabulary(shelf)
    reading, links = _ask_about_bottle(
        [{'type': 'text', 'text': bottle_lookup.build_more_prompt(result, cats, styles)}],
        effort='medium', tools=[{'type': 'web_search_20260318', 'name': 'web_search', 'max_uses': 4}])
    reading['from_label'] = []
    bottle_lookup.add_reading(result, reading, bottle_lookup.LOOKED_UP)
    result['links'] = links[:5]
    bottle_lookup.finish(result, load_distilleries(), shelf, known_bottle_names())
    return jsonify({'success': True, **result})


@app.route('/inventory/update', methods=['POST'])
@with_file_lock
def inventory_update():
    bottles = load_inventory()
    original_name = request.form.get('original_name', '')
    idx = find_bottle(bottles, original_name, request.form.get('index', type=int))
    if idx is None:
        return jsonify({'success': False,
                        'error': 'This bottle was changed on another device. Refresh and try again.'}), 409
    new_name = request.form.get('Name', '').strip()
    if not new_name:
        return jsonify({'success': False, 'error': 'Name is required'}), 400
    if any(i != idx and b.get('Name', '').lower() == new_name.lower() for i, b in enumerate(bottles)):
        return jsonify({'success': False, 'error': f'"{new_name}" is already on the shelf.'}), 409
    bottles[idx] = {f: request.form.get(f, '').strip() for f in INVENTORY_FIELDS}
    _normalise_abv(bottles[idx])
    save_inventory(bottles)
    if original_name != new_name:
        _db.rename_bottle_note(original_name, new_name)
        _db.rename_bottle_in_leagues(original_name, new_name)
        _db.rename_barcodes(original_name, new_name)
        _tastings.drop_tried(new_name)
    _tastings.rename(original_name, new_name, bottles[idx]['Category'])
    return jsonify({'success': True, 'bottle': bottles[idx], 'index': idx})


@app.route('/inventory/toggle', methods=['POST'])
def inventory_toggle():
    name = request.form.get('name', '').strip()
    if not name:
        return jsonify({'success': False}), 400
    note = _db.toggle_bottle_stock(name)
    return jsonify({'success': True, 'in_stock': note['in_stock']})


@app.route('/inventory/note', methods=['POST'])
def inventory_note():
    name = request.form.get('name', '').strip()
    if not name:
        return jsonify({'success': False}), 400
    # spirit_details is sent as a JSON string
    sd_raw = request.form.get('spirit_details', '{}').strip()
    try:
        spirit_details = json.loads(sd_raw)
    except (ValueError, TypeError):
        spirit_details = {}
    _db.set_bottle_note(
        name,
        nose           = request.form.get('nose', '').strip(),
        palate         = request.form.get('palate', '').strip(),
        finish         = request.form.get('finish', '').strip(),
        flavor_tags    = request.form.getlist('flavor_tags'),
        spirit_details = spirit_details,
    )
    # Make any newly-added custom still-type/fermentation/agave values available
    # when editing other bottles of the same kind.
    _register_custom_spirit_options(spirit_details)
    return jsonify({'success': True})


@app.route('/inventory/delete', methods=['POST'])
@with_file_lock
def inventory_delete():
    bottles = load_inventory()
    name = request.form.get('Name', '')
    idx = find_bottle(bottles, name, request.form.get('index', type=int))
    if idx is None:
        flash('That bottle was not found. It may have been changed on another device.', 'error')
    else:
        row = bottles.pop(idx)
        note = _db.get_bottle_note(name)
        save_inventory(bottles)
        # Finishing a bottle doesn't erase what Ian thought of it.
        written = any(note.get(s) for s in _tastings.STAGES)
        if not _tastings.keep_if_known({**row, 'spirit_details': note.get('spirit_details') or {}}, written):
            _db.delete_bottle_note(name)
            _db.remove_bottle_from_all_leagues(name)
        flash(f"Removed \"{name}\" from inventory.", 'success')
    return redirect(url_for('inventory'))


# ── Routes: distilleries ─────────────────────────────────────────────────────

@app.route('/api/distilleries')
def api_distilleries_list():
    q = request.args.get('q', '').strip().lower()
    distilleries = load_distilleries()
    if q:
        distilleries = [d for d in distilleries
                        if q in d.get('name', '').lower()
                        or q in d.get('region', '').lower()
                        or q in d.get('country', '').lower()]
    return jsonify(distilleries)


def _create_distillery(data):
    """Add a distillery and return it. One already on file under the same name is reused."""
    name = data.get('name', '').strip()
    distilleries = load_distilleries()
    for d in distilleries:
        if clean(d['name']) == clean(name):
            return d
    base_id = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'distillery'
    new_id  = base_id
    existing_ids = {d['id'] for d in distilleries}
    suffix = 1
    while new_id in existing_ids:
        new_id = f'{base_id}-{suffix}'
        suffix += 1
    new_d = {'id': new_id, 'name': name,
              'region': data.get('region', '').strip(),
              'country': data.get('country', '').strip()}
    distilleries.append(new_d)
    save_distilleries(distilleries)
    return new_d


@app.route('/api/distilleries', methods=['POST'])
@with_file_lock
def api_distilleries_create():
    data = request.get_json(force=True) or {}
    if not data.get('name', '').strip():
        return jsonify({'error': 'name required'}), 400
    return jsonify(_create_distillery(data)), 201


@app.route('/api/distilleries/<dist_id>', methods=['PATCH'])
@with_file_lock
def api_distillery_update(dist_id):
    data = request.get_json(force=True) or {}
    distilleries = load_distilleries()
    for d in distilleries:
        if d['id'] == dist_id:
            if 'name' in data:
                d['name'] = data['name'].strip()
            if 'region' in data:
                d['region'] = data['region'].strip()
            if 'country' in data:
                d['country'] = data['country'].strip()
            save_distilleries(distilleries)
            return jsonify(d)
    return jsonify({'error': 'not found'}), 404


@app.route('/api/distilleries/<dist_id>', methods=['DELETE'])
@with_file_lock
def api_distillery_delete(dist_id):
    all_notes = _db.get_all_bottle_notes()
    users = [name for name, note in all_notes.items()
             if dist_id in (note.get('spirit_details') or {}).get('distilleries', [])]
    if users:
        sample = ', '.join(users[:3])
        suffix = f' and {len(users) - 3} more' if len(users) > 3 else ''
        return jsonify({'error': f'Used by: {sample}{suffix}'}), 409
    distilleries = [d for d in load_distilleries() if d['id'] != dist_id]
    save_distilleries(distilleries)
    return jsonify({'success': True})


def _rename_spirit_option_in_notes(group: str, old_value: str, new_value: str):
    for bottle_name, note in _db.get_all_bottle_notes().items():
        sd = note.get('spirit_details') or {}
        values = sd.get(group) or []
        if old_value in values:
            sd[group] = [new_value if v == old_value else v for v in values]
            _db.set_bottle_note(bottle_name, spirit_details=sd)


def _remove_spirit_option_from_notes(group: str, value: str):
    for bottle_name, note in _db.get_all_bottle_notes().items():
        sd = note.get('spirit_details') or {}
        values = sd.get(group) or []
        if value in values:
            sd[group] = [v for v in values if v != value]
            _db.set_bottle_note(bottle_name, spirit_details=sd)


def _rename_flavor_tag_in_notes(old_value: str, new_value: str):
    for bottle_name, note in _db.get_all_bottle_notes().items():
        tags = note.get('flavor_tags') or []
        if old_value in tags:
            _db.set_bottle_note(bottle_name,
                                flavor_tags=[new_value if t == old_value else t for t in tags])


def _remove_flavor_tag_from_notes(value: str):
    for bottle_name, note in _db.get_all_bottle_notes().items():
        tags = note.get('flavor_tags') or []
        if value in tags:
            _db.set_bottle_note(bottle_name, flavor_tags=[t for t in tags if t != value])


@app.route('/api/settings/spirit-options/<group>/<path:value>', methods=['PATCH'])
def api_spirit_option_update(group, value):
    if group not in _DEFAULT_SPIRIT_OPTIONS:
        return jsonify({'error': 'invalid group'}), 400
    data = request.get_json(force=True) or {}
    new_label = data.get('label', '').strip()
    new_value = data.get('value', '').strip()
    if not new_label and not new_value:
        return jsonify({'error': 'label or value required'}), 400

    result_value = new_value if new_value else value
    default_label = _DEFAULT_SPIRIT_OPTION_LABELS.get(group, {}).get(value, value.replace('-', ' ').title())

    current = json.loads(_db.get_setting('custom_spirit_options', '{}'))
    options = current.setdefault(group, [])
    existing = next((o for o in options if o.get('value') == value), None)
    result_label = new_label if new_label else (existing['label'] if existing else default_label)

    if new_value and new_value != value:
        _rename_spirit_option_in_notes(group, value, new_value)

    if existing:
        existing['label'] = result_label
        if new_value and new_value != value:
            existing['value'] = result_value
    else:
        options.append({'value': result_value, 'label': result_label})

    _db.set_setting('custom_spirit_options', json.dumps(current))
    return jsonify({'value': result_value, 'label': result_label})


@app.route('/api/settings/spirit-options/<group>/<path:value>', methods=['DELETE'])
def api_spirit_option_delete(group, value):
    if group not in _DEFAULT_SPIRIT_OPTIONS:
        return jsonify({'error': 'invalid group'}), 400
    current = json.loads(_db.get_setting('custom_spirit_options', '{}'))
    current[group] = [o for o in current.get(group, []) if o.get('value') != value]
    _db.set_setting('custom_spirit_options', json.dumps(current))
    _remove_spirit_option_from_notes(group, value)
    return jsonify({'success': True})


@app.route('/api/settings/flavor-tags/<path:value>', methods=['PATCH'])
def api_flavor_tag_update(value):
    data = request.get_json(force=True) or {}
    new_label = data.get('label', '').strip()
    new_value = data.get('value', '').strip()
    if not new_label and not new_value:
        return jsonify({'error': 'label or value required'}), 400

    result_value = new_value if new_value else value
    default_label = _FLAVOR_VALUE_TO_LABEL.get(value, value.replace('-', ' ').title())
    group = _FLAVOR_VALUE_TO_GROUP.get(value, 'Other')

    current = json.loads(_db.get_setting('custom_flavor_tags', '{}'))
    # Search all groups for existing entry
    existing = None
    for opts in current.values():
        existing = next((o for o in opts if o.get('value') == value), None)
        if existing:
            break
    result_label = new_label if new_label else (existing['label'] if existing else default_label)

    if new_value and new_value != value:
        _rename_flavor_tag_in_notes(value, new_value)

    if existing:
        existing['label'] = result_label
        if new_value and new_value != value:
            existing['value'] = result_value
    else:
        current.setdefault(group, []).append({'value': result_value, 'label': result_label})

    _db.set_setting('custom_flavor_tags', json.dumps(current))
    return jsonify({'value': result_value, 'label': result_label})


@app.route('/api/settings/flavor-tags/<path:value>', methods=['DELETE'])
def api_flavor_tag_delete(value):
    current = json.loads(_db.get_setting('custom_flavor_tags', '{}'))
    for group in current:
        current[group] = [o for o in current[group] if o.get('value') != value]
    _db.set_setting('custom_flavor_tags', json.dumps(current))
    _remove_flavor_tag_from_notes(value)
    return jsonify({'success': True})


# ── Routes: tastings and rankings ─────────────────────────────────────────────
# One page (templates/taste.html) shows both. The logic lives in tastings.py.

def all_bottles():
    """Every bottle Lloid knows: the shelf, then the ones only tasted or ranked."""
    shelf = load_inventory()
    names = {b['Name'].lower() for b in shelf}
    return ([{**b, 'on_shelf': True} for b in shelf] +
            [{**b, 'on_shelf': False} for b in _tastings.tried() if b['Name'].lower() not in names])


def _stage_words(text):
    """Old free-text notes: a list of short words becomes flavors, a sentence stays text."""
    parts = [p.strip() for p in re.split(r'[,;.]', text or '') if p.strip()]
    if parts and max(len(p.split()) for p in parts) <= 4:
        return {'s': {}, 'f': [p.lower() for p in parts]}
    return {'s': {}, 'f': [], 'r': (text or '').strip()}


def _taste_page(view):
    bottles = all_bottles()
    notes, houses = _db.get_all_bottle_notes(), {d['id']: d['name'] for d in load_distilleries()}

    def made(b):
        return ((notes.get(b['Name']) if b['on_shelf'] else b) or {}).get('spirit_details') or {}

    def distilleries(b):
        return [houses.get(d, d) for d in made(b).get('distilleries') or []]
    data = {
        'view': view, 'host': is_host(),
        'bottles': [{'n': b['Name'], 'c': b.get('Category') or 'Other Spirit', 's': b.get('Style', ''),
                     'o': b.get('Country', ''), 'g': b.get('Region', ''), 'a': b.get('Age', ''),
                     'v': b.get('ABV', ''), 'p': b.get('Producer', ''), 'own': b['on_shelf'], 'ds': distilleries(b), 'dis': ', '.join(distilleries(b)),
                     'sd': made(b) if is_host() or b['on_shelf'] else {k: v for k, v in made(b).items() if k != 'notes'},
                     'use': b.get('Use', ''), 'st': (notes.get(b['Name']) or {}).get('in_stock', True),
                     'src': b.get('sources') or {}} for b in bottles],
        'opts': {o['value']: o['label'] for group in json.loads(_db.get_setting('custom_spirit_options', '{}')).values()
                 for o in group},
        'rank': _tastings.orders(), 'lists': _tastings.lists(bottles),
        'verdicts': _tastings.verdicts() if is_host() else {}, 'tastings': [], 'axes': {}, 'tags': {}, 'words': [],
        'tree': json.loads((Path(app.root_path) / 'static' / 'flavor-tree.json').read_text(encoding='utf-8')),
    }
    # Guests see what the shelf says about its bottles: tags and the old written notes.
    # Tastings, verdicts and anything about other bottles are Ian's own.
    names = {b['Name'] for b in bottles if b['on_shelf'] or is_host()}
    notes = {n: note for n, note in notes.items() if n in names}
    data['tags'] = {n: words for n, note in notes.items() if (words := _tastings.tag_words(note['flavor_tags']))}
    saved = _tastings.everything() if is_host() else []
    tasted = {t['b'] for t in saved}
    old = [{'id': 'note:' + n, 'b': n, 'd': note['updated_at'][:10], 'w': '', 'v': '', 'c': '', 'old': True,
            'x': [_stage_words(note[s]) for s in _tastings.STAGES]}
           for n, note in notes.items()
           if any(note[s] for s in _tastings.STAGES) or (n in data['tags'] and n not in tasted)]
    data['tastings'] = saved + sorted(old, key=lambda t: t['d'], reverse=True)
    if is_host():
        data['axes'] = json.loads(_db.get_setting('tasting_sliders', '{}'))
        data['words'] = _tastings.tag_words(
            t['value'] for tags in json.loads(_db.get_setting('custom_flavor_tags', '{}')).values() for t in tags)
    return render_template('taste.html', data=data)


@app.route('/taste')
def taste_page():
    return _taste_page('log')


@app.route('/bottle')
def bottle_page():
    """Everything about one bottle, on the shelf or not. The Shelf, Taste and Rankings all open this."""
    if not any(b['Name'] == request.args.get('name') for b in all_bottles()):
        flash('Lloid does not know that bottle.', 'error')
        return redirect(url_for('inventory'))
    return _taste_page('bottle')


@app.route('/leagues')
def leagues_index():
    return _taste_page('ranks')


@app.route('/leagues/<league_id>')
def league_detail_view(league_id):
    return redirect(url_for('leagues_index', list=league_id))


def _bad(message, code=400):
    return jsonify({'success': False, 'error': message}), code


def _known_name(name):
    """The stored spelling of a bottle's name, or None."""
    return next((n for n in known_bottle_names() if n.lower() == (name or '').strip().lower()), None)


def _remember_tried(raw):
    """Save a bottle that isn't on the shelf, and its barcode. Returns its stored name."""
    name = str(raw.get('Name') or '').strip()[:200]
    known = _known_name(name)
    fields = {f: str(raw.get(f) or '').strip()[:200] for f in bottle_lookup.FIELDS}
    _normalise_abv(fields)
    if known is None or _tastings.get_tried(known):
        extra = {k: raw[k] for k in ('sources', 'spirit_details', 'distillery') if isinstance(raw.get(k), dict)}
        before = _tastings.get_tried(known) if known else {}
        _tastings.save_tried(known or name, {**(before or {}), **{k: v for k, v in fields.items() if v}, **extra})
    barcode = bottle_lookup.tidy_barcode(raw.get('barcode'))
    if barcode:
        _db.remember_barcode(barcode, known or name, {**fields, 'Name': known or name})
    return known or name


@app.route('/tastings/save', methods=['POST'])
def tasting_save():
    data = request.get_json(silent=True) or {}
    bottle, tid = data.get('bottle') or {}, str(data.get('id') or '')
    if not str(bottle.get('Name') or '').strip() or not re.fullmatch(r'[\w-]{6,60}', tid):
        return _bad('This tasting needs a bottle name.')
    date = str(data.get('date') or '')
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', date):
        date = time.strftime('%Y-%m-%d')
    t = {'id': tid, 'date': date, 'bottle': _remember_tried(bottle),
         'place': str(data.get('place') or '').strip()[:120],
         'comment': str(data.get('comment') or '').strip()[:4000],
         'verdict': data.get('verdict') if data.get('verdict') in _tastings.VERDICTS else '',
         'stages': _tastings.clean_stages(data.get('stages'))}
    before = next((x for x in _tastings.everything() if x['id'] == tid), {'x': []})
    _tastings.save(t)
    had, tags = {f for x in before['x'] for f in x['f']}, None
    if any(b['Name'] == t['bottle'] for b in load_inventory()):
        # On an edit only the new flavors count, so a tag taken off on the Shelf page stays off.
        tags = _tastings.add_shelf_tags(t['bottle'], [f for x in t['stages'] for f in x['f'] if f not in had])
    return jsonify({'success': True, 'bottle': t['bottle'], 'tags': tags})


@app.route('/tastings/delete', methods=['POST'])
def tasting_delete():
    ok = _tastings.delete((request.get_json(silent=True) or {}).get('id', ''))
    return jsonify({'success': True}) if ok else _bad('That tasting was already deleted.', 404)


@app.route('/tastings/sliders', methods=['POST'])
def tasting_sliders():
    """Remember which sliders Ian wants per spirit: {category: [[nose], [palate], [finish]]}."""
    axes = request.get_json(silent=True)
    if not isinstance(axes, dict) or not all(
            isinstance(v, list) and len(v) == 3 and all(isinstance(s, list) and 1 <= len(s) <= 5 for s in v)
            for v in axes.values()):
        return _bad('Those sliders could not be saved.')
    _db.set_setting('tasting_sliders', json.dumps(axes))
    return jsonify({'success': True})


@app.route('/bottles/tried/save', methods=['POST'])
def tried_save():
    """Fill in or correct a bottle that isn't on the shelf. `was` is its name before the edit."""
    data = request.get_json(silent=True) or {}
    bottle, was = data.get('bottle') or {}, str(data.get('was') or '').strip()
    name = str(bottle.get('Name') or '').strip()
    if not name:
        return _bad('The bottle needs a name.')
    if was and was != name:
        if not _tastings.get_tried(was):
            return _bad('That bottle is on your shelf now. Edit it there.', 409)
        if _known_name(name) and name.lower() != was.lower():
            return _bad(f'Lloid already has "{_known_name(name)}".', 409)
        old = _tastings.get_tried(was)
        _tastings.drop_tried(was)
        _tastings.save_tried(name, old)
        _db.rename_bottle_in_leagues(was, name)
        _db.rename_barcodes(was, name)
        _tastings.rename(was, name)
    elif _known_name(name) and not _tastings.get_tried(name):
        return _bad('That bottle is on your shelf. Edit it there.', 409)
    name = _remember_tried(bottle)
    if data.get('exact'):          # the edit form shows every field, so an emptied one is cleared
        row = _tastings.get_tried(name)
        _tastings.save_tried(name, {**row, **{f: str(bottle.get(f) or '').strip()[:200]
                                             for f in bottle_lookup.FIELDS}})
    row = _tastings.get_tried(name)
    _tastings.rename(name, name, row.get('Category'))
    return jsonify({'success': True, 'name': name, 'lists': _tastings.lists(all_bottles())})


@app.route('/bottles/tried/shelve', methods=['POST'])
@with_file_lock
def tried_shelve():
    """Ian bought it: move a tried bottle to the shelf, with everything Lloid found out."""
    row = _tastings.get_tried((request.get_json(silent=True) or {}).get('name', ''))
    if not row:
        return _bad('That bottle is already on your shelf.', 404)
    bottles = load_inventory()
    if not any(b['Name'].lower() == row['Name'].lower() for b in bottles):
        bottles.append(_normalise_abv({**{f: row.get(f, '') for f in INVENTORY_FIELDS},
                                       'Use': row.get('Use') or 'Cocktail'}))
        save_inventory(bottles)
        details, dist = dict(row.get('spirit_details') or {}), row.get('distillery') or {}
        dist_id = dist.get('id') or (_create_distillery(dist)['id'] if dist.get('name') else None)
        if dist_id:
            details['distilleries'] = list(dict.fromkeys((details.get('distilleries') or []) + [dist_id]))
        _db.set_bottle_note(row['Name'], in_stock=True, **({'spirit_details': details} if details else {}))
        if details:
            _register_custom_spirit_options(details)
    _tastings.drop_tried(row['Name'])
    return jsonify({'success': True, 'tags': _tastings.add_shelf_tags(row['Name'], _tastings.flavors_of(row['Name']))})


@app.route('/rankings/place', methods=['POST'])
def ranking_place():
    data = request.get_json(silent=True) or {}
    name = _known_name(data.get('name'))
    if not name:
        return _bad('Lloid does not know that bottle.', 404)
    row  = next(b for b in all_bottles() if b['Name'] == name)
    seen = {b['Name'] for b in all_bottles()}
    matches = [(m[0], {'win': name, 'lose': m[0]}.get(m[1])) for m in data.get('matches') or []
               if isinstance(m, list) and len(m) == 2 and m[0] in seen]
    order = _tastings.place(row.get('Category') or 'Other Spirit', name, data.get('before'),
                            data.get('verdict') if data.get('verdict') in _tastings.VERDICTS else '', matches)
    return jsonify({'success': True, 'order': order, 'lists': _tastings.lists(all_bottles())})


@app.route('/rankings/remove', methods=['POST'])
def ranking_remove():
    ok = _tastings.unrank((request.get_json(silent=True) or {}).get('name', ''))
    return jsonify({'success': True}) if ok else _bad('That bottle is not ranked.', 404)


@app.route('/leagues/create', methods=['POST'])
def league_create():
    name = request.form.get('name', '').strip()[:60]
    if not name:
        return _bad('The list needs a name.')
    if _db.league_name_exists(name):
        return _bad(f'A list named "{name}" already exists.', 409)
    return jsonify({'success': True, 'league': _db.create_league(name)})


@app.route('/leagues/<league_id>/delete', methods=['POST'])
def league_delete(league_id):
    return jsonify({'success': True}) if _db.delete_league(league_id) else _bad('That list is gone already.', 404)


@app.route('/leagues/<league_id>/member', methods=['POST'])
def league_member(league_id):
    data = request.get_json(silent=True) or {}
    name = _known_name(data.get('name'))
    if not name or not any(l['id'] == league_id and not l['auto'] for l in _tastings.lists([])):
        return _bad('That did not work. Refresh and try again.', 404)
    _tastings.set_list_member(league_id, name, bool(data.get('on')))
    return jsonify({'success': True})


# ── Routes: pantry ────────────────────────────────────────────────────────────

@app.route('/pantry')
def pantry():
    p = load_pantry()
    std_oos = set(normalize(x) for x in p.get('standard_out_of_stock', []))
    p['specialty'] = sorted(p.get('specialty', []), key=lambda s: s['name'].lower())

    # Reverse-link: for each specialty item, find which cocktails use it.
    # Two-pass strategy:
    #   Pass 1 (specific) — cocktails that explicitly name this preparation:
    #     item_clean == ing_clean  OR  word_in(item_clean, ing_clean)
    #     e.g. "Brown Butter Falernum" finds recipes that say "Brown Butter Falernum"
    #   Pass 2 (substitution, fallback) — if pass 1 found nothing, check the
    #     reverse direction (ingredient name contained in specialty name), but
    #     cap at 12 results.  This surfaces e.g. "Cacao Nib-Infused Amaro"→
    #     the 2 cocktails that call for plain "Amaro", without flooding infused
    #     spirits like "Horseradish-Infused Gin" with all 98 gin cocktails.
    _SUBST_CAP = 12
    cocktails = _db.get_cocktails()
    for item in p['specialty']:
        item_clean = clean(item['name'])
        item_id    = item['id']
        specific, substitution = [], []
        for c in cocktails:
            matched_specific = matched_subst = False
            for ing in c.get('ingredients', []):
                # Explicit pantry_id link — always a specific match, no name-fuzzing needed.
                # Handles cases like "Pineapple Gum (Gomme) Syrup" where parenthetical
                # alternate names defeat substring matching.
                if ing.get('pantry_id') == item_id:
                    matched_specific = True
                    break
                ing_clean = clean(ing.get('name', ''))
                if not item_clean:
                    break
                if item_clean == ing_clean or word_in(item_clean, ing_clean) or EITHER.get(ing_clean, ('',))[0] == item['name']:
                    matched_specific = True
                    break
                if word_in(ing_clean, item_clean):
                    matched_subst = True
                    # don't break — a specific match in another ingredient wins
            if matched_specific:
                specific.append({'id': c['id'], 'name': c['name']})
            elif matched_subst:
                substitution.append({'id': c['id'], 'name': c['name']})
        if specific:
            item['used_in'] = sorted(specific, key=lambda x: x['name'])
        elif len(substitution) <= _SUBST_CAP:
            item['used_in'] = sorted(substitution, key=lambda x: x['name'])
        else:
            item['used_in'] = []

    return render_template('pantry.html', pantry=p, standard_oos=std_oos)


@app.route('/pantry/standard/add', methods=['POST'])
@with_file_lock
def pantry_standard_add():
    name = request.form.get('name', '').strip()
    if name:
        p = load_pantry()
        existing = [normalize(x) for x in p['standard']]
        if normalize(name) not in existing:
            p['standard'].append(name.lower())
            p['standard'].sort()
            save_pantry(p)
            flash(f'"{name}" added to pantry staples.', 'success')
        else:
            flash(f'"{name}" is already in the pantry.', 'error')
    return redirect(url_for('pantry'))


@app.route('/pantry/standard/delete', methods=['POST'])
@with_file_lock
def pantry_standard_delete():
    name = request.form.get('name', '').strip()
    if name:
        p = load_pantry()
        p['standard'] = [x for x in p['standard'] if normalize(x) != normalize(name)]
        save_pantry(p)
    return redirect(url_for('pantry'))


@app.route('/pantry/standard/toggle', methods=['POST'])
@with_file_lock
def pantry_standard_toggle():
    name = request.form.get('name', '').strip()
    if not name:
        return jsonify({'success': False}), 400
    p = load_pantry()
    out = p.setdefault('standard_out_of_stock', [])
    norm = normalize(name)
    if norm in [normalize(x) for x in out]:
        p['standard_out_of_stock'] = [x for x in out if normalize(x) != norm]
        in_stock = True
    else:
        p['standard_out_of_stock'].append(name.lower())
        in_stock = False
    save_pantry(p)
    return jsonify({'success': True, 'in_stock': in_stock})


@app.route('/pantry/specialty/add', methods=['POST'])
@with_file_lock
def pantry_specialty_add():
    name = request.form.get('name', '').strip()
    if name:
        p = load_pantry()
        existing_ids = {s['id'] for s in p['specialty']}
        new_item = {
            'id': unique_id(name, existing_ids),
            'name': name,
            'description': request.form.get('description', '').strip(),
            'recipe': request.form.get('recipe', '').strip(),
            'in_stock': False,
            'created_at': datetime.now().strftime('%Y-%m-%d'),
        }
        p['specialty'].append(new_item)
        p['specialty'].sort(key=lambda s: s['name'].lower())
        save_pantry(p)
        flash(f'"{name}" added to specialty pantry.', 'success')
    return redirect(url_for('pantry'))


@app.route('/pantry/specialty/update', methods=['POST'])
@with_file_lock
def pantry_specialty_update():
    item_id = request.form.get('id', '')
    p = load_pantry()
    for item in p['specialty']:
        if item['id'] == item_id:
            item['name'] = request.form.get('name', '').strip() or item['name']
            item['description'] = request.form.get('description', '').strip()
            item['recipe'] = request.form.get('recipe', '').strip()
            break
    p['specialty'].sort(key=lambda s: s['name'].lower())
    save_pantry(p)
    flash('Updated.', 'success')
    return redirect(url_for('pantry'))


@app.route('/pantry/specialty/toggle', methods=['POST'])
@with_file_lock
def pantry_specialty_toggle():
    item_id = request.form.get('id', '')
    p = load_pantry()
    new_state = False
    for item in p['specialty']:
        if item['id'] == item_id:
            item['in_stock'] = not item.get('in_stock', False)
            new_state = item['in_stock']
            break
    save_pantry(p)
    return jsonify({'success': True, 'in_stock': new_state})


@app.route('/pantry/specialty/delete', methods=['POST'])
@with_file_lock
def pantry_specialty_delete():
    item_id = request.form.get('id', '')
    p = load_pantry()
    item = next((s for s in p['specialty'] if s['id'] == item_id), None)
    name = item['name'] if item else ''
    p['specialty'] = [s for s in p['specialty'] if s['id'] != item_id]
    save_pantry(p)
    if name:
        flash(f'"{name}" removed from specialty pantry.', 'success')
    return redirect(url_for('pantry'))


# ── Routes: cocktails ─────────────────────────────────────────────────────────

@app.route('/cocktails/random')
def cocktail_random():
    inventory = load_inventory_with_notes()
    pantry    = load_pantry()
    cocktails = regular_cocktails()
    _check    = make_availability_checker(inventory, pantry)
    makeable  = [c for c in cocktails if get_makeable_status(c, inventory, pantry, _checker=_check)[0]]
    pool = makeable if makeable else cocktails
    if pool:
        return redirect(url_for('cocktail_detail', cocktail_id=random.choice(pool)['id']))
    return redirect(url_for('cocktails'))


@app.route('/cocktails')
def cocktails():
    inventory = load_inventory_with_notes()
    pantry = load_pantry()
    all_cocktails, pros = split_pro(_db.get_cocktails())
    all_feedback = _db.get_all_feedback()
    blank_fb = {'tried': False, 'rating': None, 'favorited': False}
    _check = make_availability_checker(inventory, pantry)
    for c in all_cocktails:
        c['can_make'], c['missing'], c['subs'] = get_makeable_status(c, inventory, pantry, _checker=_check)
        c['feedback'] = all_feedback.get(c['id'], blank_fb)
        c['has_pro'] = c['id'] in pros
        # The card shows what makes the drink itself, so basics come last.
        ings = [i['name'] for i in c.get('ingredients', [])]
        c['key_ingredients'] = sorted(ings, key=lambda n: bool(_BASICS.search(n)))[:4]
        c['spirit_key'] = classify_cocktail_spirit(c)[1] or 'other'

    # Shuffled, but the same all day, so going back to the list doesn't reorder it.
    # The client-side sort button handles A→Z.
    random.Random(date.today().toordinal()).shuffle(all_cocktails)

    sources = sorted(set(c.get('source', '') for c in all_cocktails if c.get('source')))

    present_tags = set()
    for c in all_cocktails:
        present_tags.update(t.lower() for t in c.get('tags', []))
    if 'tropical' in present_tags:   # tiki filter covers tropical too
        present_tags.add('tiki')
    style_tags = [{'value': v, 'label': l} for v, l in STYLE_TAG_DEFS if v in present_tags]

    # Normalize method variants so "Build"/"Built", "Stir"/"Stirred" etc. collapse
    _method_norm = {'Build': 'Built', 'Shake': 'Shaken', 'Stir': 'Stirred', 'Swizzle': 'Swizzled'}
    for c in all_cocktails:
        raw = (c.get('method') or '').strip()
        c['method_norm'] = _method_norm.get(raw, raw)
    methods = sorted(set(c['method_norm'] for c in all_cocktails if c['method_norm']))

    # All tags across all recipes for the searchable tag filter
    recipe_tags = sorted(set(
        t.strip().lower() for c in all_cocktails for t in c.get('tags', []) if t.strip()
    ))

    # Unique creator tokens sorted by last name. Multi-creator strings like
    # "A and B (NoMad, NYC)" are split into one token per person, each
    # carrying the shared bar suffix — so filtering by either person works.
    creator_counts = Counter()
    for c in all_cocktails:
        toks = creator_tokens(c.get('creator', ''))
        c['creator_tokens'] = toks
        creator_counts.update(toks)
    creators = sorted(creator_counts.keys(), key=_creator_sort_key)

    return render_template('cocktails.html',
                           cocktails=all_cocktails,
                           sources=sources,
                           style_tags=style_tags,
                           methods=methods,
                           recipe_tags=recipe_tags,
                           creators=creators)


def _form_context():
    """Shared context for new/edit cocktail forms."""
    all_cocktails = _db.get_cocktails()
    pantry = load_pantry()
    inventory = load_inventory_with_notes()
    style_tags = [{'value': v, 'label': l} for v, l in STYLE_TAG_DEFS]
    known_creators = sorted(
        {c['creator'] for c in all_cocktails if c.get('creator')},
        key=lambda n: n.split()[-1]
    )
    known_sources = sorted({c['source'] for c in all_cocktails if c.get('source')})
    specialty_items = sorted(pantry.get('specialty', []), key=lambda s: s['name'])
    # Bottles available for mixing (not neat-only), sorted by name
    bar_bottles = sorted(
        [b for b in inventory if normalize(b.get('Use', '')) != 'neat only'],
        key=lambda b: b['Name']
    )
    return dict(style_tags=style_tags,
                style_tag_values=STYLE_TAG_VALUES,
                known_creators=known_creators,
                known_sources=known_sources,
                specialty_items=specialty_items,
                bar_bottles=bar_bottles)


# Define /new before /<cocktail_id> to avoid routing conflict
@app.route('/cocktails/new', methods=['GET', 'POST'])
def cocktail_new():
    if request.method == 'POST':
        cocktail = cocktail_from_form()
        existing_ids = {c['id'] for c in _db.get_cocktails()}
        cocktail['id'] = unique_id(cocktail['name'], existing_ids)
        cocktail['created_at'] = datetime.now().strftime('%Y-%m-%d')
        cocktail = save_recipe(cocktail)
        flash(f"'{cocktail['name']}' added to the database.", 'success')
        return redirect(url_for('cocktail_detail', cocktail_id=cocktail['id']))
    prefill = {}
    regular = _db.get_cocktail(request.args.get('pro_of', ''))
    if regular and not regular.get('pro_of'):
        prefill = {**regular, 'name': f"{regular['name']} (Pro)", 'pro_of': regular['id']}
    elif request.args.get('prefill'):
        try:
            prefill = json.loads(request.args['prefill'])
        except Exception:
            pass
    return render_template('new_cocktail.html', cocktail=None, prefill=prefill,
                           **_form_context())


@app.route('/cocktails/<cocktail_id>')
def cocktail_detail(cocktail_id):
    inventory = load_inventory_with_notes()
    pantry = load_pantry()
    cocktail = _db.get_cocktail(cocktail_id)
    if not cocktail:
        flash('Cocktail not found.', 'error')
        return redirect(url_for('cocktails'))
    is_premium = cocktail.get('premium', False)
    stock = make_availability_checker(inventory, pantry)
    can_make, missing, subs = get_makeable_status(cocktail, inventory, pantry, _checker=stock)
    specialty_by_name = {normalize(s['name']): s for s in pantry.get('specialty', [])}
    bottle_by_name    = stock.bottles
    for ing in cocktail.get('ingredients', []):
        level, source, item = stock.resolve(ing, is_premium)
        ing['level'], ing['available'], ing['source'] = level, level > NONE, source
        ing['pantry_item'] = item
        ing['either'] = stock.either(ing['name'])
        if ing['either'] and level:
            ing['source'] = source = 'pantry'
        if level and source and source != 'pantry' and not item:
            # The source may be a house-made item rather than a bottle; link it so its
            # stock can be switched from here.
            ing['pantry_item'] = specialty_by_name.get(normalize(source))
        elif not level and not item and ing.get('type') not in ('bottle', 'pantry'):
            ing_norm = normalize(ing['name'])
            ing['pantry_item'] = next((s for n, s in specialty_by_name.items()
                                       if n in ing_norm or ing_norm in n), None)
        if ing['pantry_item'] and level:
            ing['source'] = 'pantry'
        if not ing['pantry_item']:
            # Written by name only, or as "Pineapple Juice (acid-adjusted to lime acidity)":
            # link the card without changing what counts as in stock.
            adjusted = re.search(r'adjusted to (lime|lemon)', ing.get('notes') or '')
            name = f"{ing['name']} adjusted to {adjusted[1]}" if adjusted else ing['name']
            ing['card'] = specialty_by_name.get(normalize(name))
        if not level and not is_premium and not ing['pantry_item']:
            # Say so when the only thing in the way is that the bottle is marked premium.
            ing['premium_option'] = stock(ing['name'], True)[1]

        # search_term: the term to pass to the bottle shelf search link.
        # Priority:
        #   1. CATEGORY_SEARCH_TERMS explicit override (e.g. "jamaican rum" → "rum jamaica")
        #   2. clean(best_key) — IF that term actually appears in some bottle's
        #      name/style/category/origin (e.g. "bourbon" → finds "Straight Bourbon" bottles)
        #   3. Primary style from CATEGORY_MAP — fallback when the key name isn't in any
        #      bottle's fields (e.g. "white crème de cacao" → "cacao liqueur")
        #   4. Matched bottle's Style — when no CATEGORY_MAP key exists at all (specific names).
        #   5. Ingredient name — last resort.
        # Computed for ALL ingredients (available and missing) so the shelf link is always useful.
        src = ing.get('source')
        ing_c = clean(ing['name'])
        best_k = None
        for key in CATEGORY_MAP:
            kc = clean(key)
            if (kc == ing_c or word_in(kc, ing_c)) and (
                    best_k is None or len(kc) > len(clean(best_k))):
                best_k = key
        if ing['level'] == CLOSE and src != 'pantry':
            ing['search_term'] = src
        elif best_k:
            override = CATEGORY_SEARCH_TERMS.get(best_k)
            if override:
                ing['search_term'] = override
            else:
                key_term = clean(best_k)
                # Use the key name as search if it actually appears in the bottle shelf
                # (e.g. "bourbon" appears in "Straight Bourbon").  Otherwise fall back
                # to the primary CATEGORY_MAP style so the search still finds results.
                found_in_shelf = any(
                    key_term in (
                        clean(b.get('Name', '')) + ' ' + clean(b.get('Style', '')) + ' ' +
                        clean(b.get('Category', '')) + ' ' + clean(b.get('Country', ''))
                    )
                    for b in inventory
                )
                if found_in_shelf:
                    ing['search_term'] = key_term
                else:
                    styles = CATEGORY_MAP.get(best_k, [])
                    ing['search_term'] = clean(styles[0]) if styles else key_term
        elif src and src != 'pantry':
            matched = bottle_by_name.get(normalize(src))
            ing['search_term'] = clean(matched.get('Style', '')) if matched else ing['name']
        else:
            ing['search_term'] = ing['name']

    # ABV estimate — called after ingredient annotation so ing['source'] is set
    abv_pct, abv_basis = estimate_cocktail_abv(cocktail, inventory)

    _db.record_view(cocktail_id)
    history  = _db.get_history(cocktail_id, limit=10)
    feedback = _db.get_feedback(cocktail_id)
    comments = _db.get_comments(cocktail_id)
    all_lists = _db.get_lists()
    cocktail_lists = _db.get_cocktail_lists(cocktail_id)
    punch = punches.sizes(cocktail)
    size = request.args.get('size') if punch else None
    if punch and size not in ('single', 'batch'):
        size = punch['written']
    regular = _db.get_cocktail(cocktail['pro_of']) if cocktail.get('pro_of') else cocktail
    pro = cocktail if cocktail.get('pro_of') else split_pro(_db.get_cocktails())[1].get(cocktail_id)
    return render_template('cocktail_detail.html',
                           cocktail=cocktail, can_make=can_make, missing=missing, subs=subs,
                           style_tag_values=STYLE_TAG_VALUES, history=history,
                           feedback=feedback, comments=comments,
                           all_lists=all_lists, cocktail_lists=cocktail_lists,
                           regular=regular, pro=pro, punch=punch, size=size,
                           abv_pct=abv_pct, abv_basis=abv_basis)


@app.route('/cocktails/<cocktail_id>/edit', methods=['GET', 'POST'])
def cocktail_edit(cocktail_id):
    existing = _db.get_cocktail(cocktail_id)
    if not existing:
        return redirect(url_for('cocktails'))
    if request.method == 'POST':
        updated = cocktail_from_form()
        updated['id'] = cocktail_id
        updated['created_at'] = existing.get('created_at', datetime.now().strftime('%Y-%m-%d'))
        saved = save_recipe(updated, existing)
        flash(f"'{saved['name']}' updated.", 'success')
        return redirect(url_for('cocktail_detail', cocktail_id=cocktail_id))
    return render_template('new_cocktail.html', cocktail=existing, prefill={},
                           **_form_context())


@app.route('/cocktails/<cocktail_id>/delete', methods=['POST'])
def cocktail_delete(cocktail_id):
    cocktail = _db.get_cocktail(cocktail_id)
    name = cocktail.get('name', '') if cocktail else ''
    _db.delete_cocktail(cocktail_id)
    flash(f"'{name}' removed.", 'success')
    return redirect(url_for('cocktails'))


@app.route('/cocktails/sync', methods=['POST'])
def cocktails_sync():
    """Pull updates from cocktails.json into the DB, skipping personalised recipes."""
    if not COCKTAILS_FILE.exists():
        flash('cocktails.json not found — nothing to sync.', 'error')
        return redirect(url_for('cocktails'))
    with open(COCKTAILS_FILE, encoding='utf-8') as f:
        raw = json.load(f).get('cocktails', [])
    stats = _db.import_cocktails(raw, overwrite_shared=True)
    flash(
        f"Sync complete — {stats['added']} added, {stats['updated']} updated, "
        f"{stats['skipped']} skipped (personalised).",
        'success'
    )
    return redirect(url_for('cocktails'))


@app.route('/cocktails/deleted')
def cocktails_deleted():
    deleted = _db.get_deleted_cocktails()
    return render_template('cocktails_deleted.html', deleted=deleted)


@app.route('/cocktails/<cocktail_id>/restore/<int:history_id>', methods=['POST'])
def cocktail_restore(cocktail_id, history_id):
    cocktail = _db.restore_version(history_id)
    if cocktail:
        flash(f"'{cocktail['name']}' restored to a previous version.", 'success')
        return redirect(url_for('cocktail_detail', cocktail_id=cocktail_id))
    flash('Could not restore that version.', 'error')
    return redirect(url_for('cocktails'))



@app.route('/cocktails/<cocktail_id>/feedback', methods=['POST'])
def cocktail_feedback(cocktail_id):
    data = request.get_json() or {}
    tried     = data.get('tried')
    rating    = data.get('rating')
    favorited = data.get('favorited')
    fb = _db.set_feedback(cocktail_id,
                          tried=tried,
                          rating=rating,
                          favorited=favorited)
    return jsonify(fb)


# ── Routes: Comments ─────────────────────────────────────────────────────────

@app.route('/cocktails/<cocktail_id>/comments/add', methods=['POST'])
def comment_add(cocktail_id):
    body = (request.form.get('body') or '').strip()
    if not body:
        return jsonify({'success': False, 'error': 'Comment cannot be empty'}), 400
    if not _db.get_cocktail(cocktail_id):
        return jsonify({'success': False, 'error': 'Cocktail not found'}), 404
    comment = _db.add_comment(cocktail_id, body)
    return jsonify({'success': True, 'comment': comment})


@app.route('/cocktails/<cocktail_id>/comments/<int:comment_id>/delete', methods=['POST'])
def comment_delete(cocktail_id, comment_id):
    _db.delete_comment(comment_id)
    return jsonify({'success': True})


# ── Routes: Lists ────────────────────────────────────────────────────────────

@app.route('/lists')
def lists_index():
    all_lists = _db.get_lists()
    # Attach a preview (up to 3 cocktail names) to each list
    for lst in all_lists:
        detail = _db.get_list(lst['id'])
        lst['preview'] = []
        if detail:
            for item in detail['items'][:3]:
                c = _db.get_cocktail(item['cocktail_id'])
                if c:
                    lst['preview'].append(c['name'])
    return render_template('lists.html', lists=all_lists)


@app.route('/lists/create', methods=['POST'])
def lists_create():
    name = request.form.get('name', '').strip()
    cocktail_id = request.form.get('cocktail_id', '').strip()
    if not name:
        return jsonify({'success': False, 'error': 'Name is required'}), 400
    existing = _db.get_lists()
    if any(normalize(l['name']) == normalize(name) for l in existing):
        return jsonify({'success': False, 'error': 'A list with that name already exists'}), 400
    existing_ids = {l['id'] for l in existing}
    new_id = unique_id(name, existing_ids)
    lst = _db.create_list(name, new_id)
    if cocktail_id:
        _db.add_to_list(new_id, cocktail_id)
        lst['has_cocktail'] = True
    return jsonify({'success': True, 'list': lst})


@app.route('/lists/<list_id>/delete', methods=['POST'])
def list_delete(list_id):
    lst = _db.get_list(list_id)
    name = lst['name'] if lst else ''
    _db.delete_list(list_id)
    if name:
        flash(f'"{name}" deleted.', 'success')
    return redirect(url_for('lists_index'))


@app.route('/lists/<list_id>/rename', methods=['POST'])
def list_rename(list_id):
    name = request.form.get('name', '').strip()
    if not name:
        return jsonify({'success': False}), 400
    ok = _db.rename_list(list_id, name)
    return jsonify({'success': ok})


@app.route('/lists/<list_id>/add', methods=['POST'])
def list_add_cocktail(list_id):
    cocktail_id = request.form.get('cocktail_id', '').strip()
    if not cocktail_id:
        return jsonify({'success': False}), 400
    lst = _db.get_list(list_id)
    if not lst:
        return jsonify({'success': False, 'error': 'List not found'}), 404
    _db.add_to_list(list_id, cocktail_id)
    return jsonify({'success': True, 'list_id': list_id, 'list_name': lst['name']})


@app.route('/lists/<list_id>/remove', methods=['POST'])
def list_remove_cocktail(list_id):
    cocktail_id = request.form.get('cocktail_id', '').strip()
    if not cocktail_id:
        return jsonify({'success': False}), 400
    _db.remove_from_list(list_id, cocktail_id)
    return jsonify({'success': True})


@app.route('/lists/<list_id>')
def list_detail_view(list_id):
    lst = _db.get_list(list_id)
    if not lst:
        flash('List not found.', 'error')
        return redirect(url_for('lists_index'))
    inventory = load_inventory_with_notes()
    pantry    = load_pantry()
    _check    = make_availability_checker(inventory, pantry)
    cocktails = []
    for item in lst['items']:
        c = _db.get_cocktail(item['cocktail_id'])
        if c:
            c['can_make'], _, c['subs'] = get_makeable_status(c, inventory, pantry, _checker=_check)
            c['added_at'] = item['added_at']
            cocktails.append(c)
    return render_template('list_detail.html', lst=lst, cocktails=cocktails)


# ── Claude helpers ────────────────────────────────────────────────────────────

def claude_client():
    key = os.environ.get('ANTHROPIC_API_KEY')
    if not key:
        raise ValueError('ANTHROPIC_API_KEY is not configured. Add it to your .env file.')
    return anthropic.Anthropic(api_key=key)


def response_text(msg):
    """Text of a Claude response, skipping any non-text blocks."""
    return ''.join(b.text for b in msg.content if b.type == 'text').strip()


def stream_claude(system, messages, max_tokens=2048):
    def generate():
        try:
            client = claude_client()
            # Cache the system prompt so it counts ~10x lighter against the
            # input-token rate limit (ephemeral cache TTL = 5 min, refreshed on hits).
            cached_system = [{"type": "text", "text": system,
                              "cache_control": {"type": "ephemeral"}}]
            # Cap conversation history to prevent runaway token growth.
            # The API requires the first message to be from the user.
            trimmed = messages[-10:]
            while trimmed and trimmed[0].get('role') != 'user':
                trimmed = trimmed[1:]
            with client.messages.stream(
                model=CLAUDE_MODEL,
                max_tokens=max_tokens,
                system=cached_system,
                messages=trimmed,
            ) as stream:
                for text in stream.text_stream:
                    yield f"data: {json.dumps({'text': text})}\n\n"
            yield f"data: {json.dumps({'done': True})}\n\n"
        except anthropic.RateLimitError:
            yield f"data: {json.dumps({'error': 'The bar is briefly at capacity — please try again in a moment.'})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


# ── Routes: Import ────────────────────────────────────────────────────────────

_IMPORT_SYSTEM = """You are a precise recipe extraction assistant. Extract cocktail recipes from the provided content (image or text) and return them as a JSON array.

Each recipe object must use this exact structure:
{
  "name": "Recipe name",
  "description": "Short descriptor or tagline if present, otherwise empty string",
  "category": "e.g. Sour, Stirred, Highball, Tiki, Classic — infer if not stated",
  "glass": "Glass type",
  "method": "Shaken / Stirred / Built / Blended / etc.",
  "ingredients": [
    {"name": "Ingredient name", "amount": "numeric amount or empty", "unit": "oz/ml/dash/tsp/barspoon/etc", "notes": "e.g. chilled, freshly squeezed"}
  ],
  "instructions": "Full preparation method",
  "garnish": "Garnish description or empty string",
  "notes": "Any additional notes, variations, or context"
}

Rules:
- Prefer oz; convert ml to oz rounded to nearest 0.25 (e.g. 30ml → 1 oz, 22ml → 0.75 oz).
- Use unicode fractions in amounts where natural (¼ ½ ¾).
- If an ingredient has no numeric amount (e.g. "ice", "soda water to top"), leave amount and unit as empty strings and put context in notes.
- Return ONLY a valid JSON array — no prose, no markdown fences, no extra keys.
- If no recipes are found, return [].
- Extract every recipe visible, even partial ones."""

_IMPORT_USER_PROMPT = "Extract all cocktail recipes from this content and return the JSON array."


@app.route('/import')
def import_page():
    return render_template('import.html')


@app.route('/import/extract', methods=['POST'])
def import_extract():
    source = request.form.get('source', '').strip()
    raw_text = request.form.get('text', '').strip()
    image_file = request.files.get('image')

    if not raw_text and not image_file:
        return jsonify({'success': False, 'error': 'Provide an image or text to extract from.'}), 400

    try:
        client = claude_client()

        if image_file:
            img_bytes = image_file.read()
            media_type = image_file.content_type or 'image/jpeg'
            img_b64 = base64.standard_b64encode(img_bytes).decode('utf-8')
            content = [
                {"type": "image", "source": {"type": "base64",
                                             "media_type": media_type,
                                             "data": img_b64}},
                {"type": "text", "text": _IMPORT_USER_PROMPT},
            ]
        else:
            content = _IMPORT_USER_PROMPT + "\n\n" + raw_text

        resp = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=4096,
            system=_IMPORT_SYSTEM,
            messages=[{"role": "user", "content": content}],
        )
        raw = response_text(resp)
        # Strip markdown fences if the model added them despite instructions
        if raw.startswith('```'):
            raw = re.sub(r'^```[a-z]*\n?', '', raw)
            raw = re.sub(r'\n?```$', '', raw)
        recipes = json.loads(raw)
        if not isinstance(recipes, list):
            recipes = [recipes]
        # Attach source book if provided
        if source:
            for r in recipes:
                if not r.get('source'):
                    r['source'] = source
        return jsonify({'success': True, 'recipes': recipes})
    except anthropic.RateLimitError:
        return jsonify({'success': False, 'error': 'Rate limit — please wait a moment and try again.'}), 429
    except json.JSONDecodeError as e:
        return jsonify({'success': False, 'error': f'Could not parse recipe JSON: {e}'}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/import/save', methods=['POST'])
def import_save():
    recipes = request.get_json()
    if not recipes or not isinstance(recipes, list):
        return jsonify({'success': False, 'error': 'No recipes provided'}), 400
    existing_ids = {c['id'] for c in _db.get_cocktails()}
    saved = []
    for r in recipes:
        if not r.get('name'):
            continue
        r['id'] = unique_id(r['name'], existing_ids)
        existing_ids.add(r['id'])
        r.setdefault('created_at', datetime.now().strftime('%Y-%m-%d'))
        # Normalise ingredients: ensure required keys exist
        for ing in r.get('ingredients', []):
            ing.setdefault('type', '')
            ing.setdefault('notes', '')
            ing.setdefault('amount', '')
            ing.setdefault('unit', '')
        save_recipe(r)
        saved.append({'id': r['id'], 'name': r['name']})
    return jsonify({'success': True, 'saved': saved})


# ── Routes: Orders ───────────────────────────────────────────────────────────

def _send_ntfy(topic: str, title: str, body: str, click_url: str = '') -> None:
    """Fire a push notification via ntfy.sh (or a self-hosted ntfy instance)."""
    url = f"https://ntfy.sh/{topic}"
    headers = {
        'Title':    title.encode(),
        'Priority': b'default',
        'Tags':     b'cocktail_glass',
    }
    if click_url:
        headers['Click'] = click_url.encode()
    req = urllib.request.Request(url, data=body.encode(), headers=headers, method='POST')
    urllib.request.urlopen(req, timeout=6)


@app.route('/cocktails/<cocktail_id>/order', methods=['POST'])
def cocktail_order(cocktail_id):
    cocktail = _db.get_cocktail(cocktail_id)
    if not cocktail:
        return jsonify({'success': False, 'error': 'Cocktail not found'}), 404

    note = (request.form.get('note') or '').strip()
    topic    = _db.get_setting('ntfy_topic', '').strip()
    base_url = _db.get_setting('ntfy_base_url', '').strip().rstrip('/')

    if not topic:
        return jsonify({'success': False,
                        'error': 'Notifications not configured — ask the host to set up ntfy in Settings.'}), 503

    title    = f"Order: {cocktail['name']}"
    body     = note if note else "Tap to see the recipe."
    click    = f"{base_url}/cocktails/{cocktail_id}" if base_url else ''

    try:
        _send_ntfy(topic, title, body, click)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': f'Notification failed: {e}'}), 502


# ── Routes: Settings ─────────────────────────────────────────────────────────

@app.route('/settings')
def settings_page():
    topic    = _db.get_setting('ntfy_topic', '')
    base_url = _db.get_setting('ntfy_base_url', '')
    all_distilleries = load_distilleries()

    all_notes = _db.get_all_bottle_notes()
    custom_opts_db = json.loads(_db.get_setting('custom_spirit_options', '{}'))
    custom_tags_db = json.loads(_db.get_setting('custom_flavor_tags', '{}'))

    # Build label overrides from custom_spirit_options DB
    spirit_label_override = {}
    for grp, opts in custom_opts_db.items():
        spirit_label_override.setdefault(grp, {})
        for o in opts:
            spirit_label_override[grp][o['value']] = o['label']

    # Scan all bottle_notes for spirit option values actually in use
    spirit_usage = {g: {} for g in _DEFAULT_SPIRIT_OPTIONS}
    flavor_usage = {}
    for note in all_notes.values():
        sd = note.get('spirit_details') or {}
        for grp in _DEFAULT_SPIRIT_OPTIONS:
            for val in (sd.get(grp) or []):
                if val:
                    spirit_usage[grp][val] = spirit_usage[grp].get(val, 0) + 1
        for tag in (note.get('flavor_tags') or []):
            if tag:
                flavor_usage[tag] = flavor_usage.get(tag, 0) + 1

    # Build spirit_options_all: {group_key: [{value, label, count}]}
    # Always include all built-in defaults (count=0 if unused) so the full
    # canonical list is visible even when no bottles use a value yet.
    spirit_options_all = {}
    for grp in _DEFAULT_SPIRIT_OPTIONS:
        default_labels = _DEFAULT_SPIRIT_OPTION_LABELS.get(grp, {})
        seen = set()
        items = []
        for val, count in spirit_usage[grp].items():
            label = spirit_label_override.get(grp, {}).get(
                val, default_labels.get(val, val.replace('-', ' ').title()))
            items.append({'value': val, 'label': label, 'count': count})
            seen.add(val)
        for val in _DEFAULT_SPIRIT_OPTIONS[grp]:
            if val not in seen:
                label = spirit_label_override.get(grp, {}).get(
                    val, default_labels.get(val, val.replace('-', ' ').title()))
                items.append({'value': val, 'label': label, 'count': 0})
        items.sort(key=lambda x: x['label'].lower())
        spirit_options_all[grp] = items

    # Build flavor label overrides from custom_flavor_tags DB
    ft_group_override = {}  # value -> group
    ft_label_override = {}  # value -> label
    for grp_label, tags in custom_tags_db.items():
        for t in tags:
            ft_group_override[t['value']] = grp_label
            ft_label_override[t['value']] = t['label']

    # Build flavor_tags_all: [{group, tags: [{value, label, count}]}]
    known_group_order = [g for g, _ in _FLAVOR_GROUPS]
    grouped = {}
    for val, count in flavor_usage.items():
        grp = ft_group_override.get(val) or _FLAVOR_VALUE_TO_GROUP.get(val, 'Other')
        lbl = ft_label_override.get(val) or _FLAVOR_VALUE_TO_LABEL.get(val, val.replace('-', ' ').title())
        grouped.setdefault(grp, []).append({'value': val, 'label': lbl, 'count': count})

    def _group_sort(g):
        try:    return (0, known_group_order.index(g))
        except: return (1, g)

    flavor_tags_all = [
        {'group': g, 'tags': sorted(tags, key=lambda x: x['label'].lower())}
        for g, tags in sorted(grouped.items(), key=lambda kv: _group_sort(kv[0]))
    ]

    all_bottle_names = sorted((b['Name'] for b in load_inventory()), key=str.lower)

    return render_template('settings.html',
                           ntfy_topic=topic,
                           ntfy_base_url=base_url,
                           all_distilleries=all_distilleries,
                           spirit_options_all=spirit_options_all,
                           flavor_tags_all=flavor_tags_all,
                           all_bottle_names=all_bottle_names)


@app.route('/api/bottles/detail')
def api_bottle_detail():
    name = request.args.get('name', '').strip()
    inventory = load_inventory_with_notes()
    bottle = next((b for b in inventory if b.get('Name') == name), None)
    if not bottle:
        return jsonify({'error': 'Not found'}), 404
    return jsonify({f: bottle.get(f, '') for f in INVENTORY_FIELDS} | {
        'nose':           bottle.get('nose', ''),
        'palate':         bottle.get('palate', ''),
        'finish':         bottle.get('finish', ''),
        'flavor_tags':    bottle.get('flavor_tags', []),
        'spirit_details': bottle.get('spirit_details', {}),
        'in_stock':       bottle.get('in_stock', True),
    })


@app.route('/api/bottles/merge', methods=['POST'])
@with_file_lock
def api_bottles_merge():
    data        = request.json or {}
    keep_name   = data.get('keep', '').strip()
    remove_name = data.get('remove', '').strip()
    if not keep_name or not remove_name:
        return jsonify({'error': 'Missing bottle names'}), 400
    if keep_name == remove_name:
        return jsonify({'error': 'Cannot merge a bottle with itself'}), 400

    # Load CSV rows
    bottles = load_inventory()
    keep_row   = next((r for r in bottles if r['Name'] == keep_name), None)
    remove_row = next((r for r in bottles if r['Name'] == remove_name), None)
    if not keep_row:
        return jsonify({'error': f'Not found in inventory: {keep_name}'}), 404
    if not remove_row:
        return jsonify({'error': f'Not found in inventory: {remove_name}'}), 404

    # Build final CSV identity (pick keep's or remove's fields)
    id_src = remove_row if data.get('identity_from') == 'remove' else keep_row
    final_row  = {f: id_src.get(f, '') for f in INVENTORY_FIELDS}
    final_name = final_row['Name']

    # Load notes
    keep_notes   = _db.get_bottle_note(keep_name)
    remove_notes = _db.get_bottle_note(remove_name)

    def _pick(field, group_key):
        src = remove_notes if data.get(f'{group_key}_from') == 'remove' else keep_notes
        return src.get(field)

    final_nose    = _pick('nose',           'notes')
    final_palate  = _pick('palate',         'notes')
    final_finish  = _pick('finish',         'notes')
    final_tags    = _pick('flavor_tags',    'tags')
    final_details = _pick('spirit_details', 'details')
    final_stock   = keep_notes.get('in_stock', True)

    # Rewrite CSV: drop both, insert merged row in sorted position
    other_rows = [r for r in bottles if r['Name'] not in (keep_name, remove_name)]
    insert_idx = next(
        (i for i, r in enumerate(other_rows) if r['Name'].lower() > final_name.lower()),
        len(other_rows)
    )
    other_rows.insert(insert_idx, final_row)
    shutil.copy(INVENTORY_FILE, str(INVENTORY_FILE) + '.backup-pre-merge')
    save_inventory(other_rows)

    # Write merged bottle_notes
    _db.delete_bottle_note(keep_name)
    _db.delete_bottle_note(remove_name)
    _db.set_bottle_note(final_name,
        in_stock=final_stock,
        nose=final_nose,
        palate=final_palate,
        finish=final_finish,
        flavor_tags=final_tags,
        spirit_details=final_details,
    )
    _db.merge_bottle_in_leagues(keep_name, remove_name, final_name)
    for old in (keep_name, remove_name):
        _db.rename_barcodes(old, final_name)
        if old != final_name:
            _tastings.rename(old, final_name, final_row['Category'])

    return jsonify({'success': True, 'final_name': final_name})


@app.route('/settings/save', methods=['POST'])
def settings_save():
    topic    = request.form.get('ntfy_topic', '').strip()
    base_url = request.form.get('ntfy_base_url', '').strip().rstrip('/')
    _db.set_setting('ntfy_topic', topic)
    _db.set_setting('ntfy_base_url', base_url)
    flash('Settings saved.', 'success')
    return redirect(url_for('settings_page'))


@app.route('/settings/test-notification', methods=['POST'])
def settings_test_notification():
    topic    = _db.get_setting('ntfy_topic', '').strip()
    base_url = _db.get_setting('ntfy_base_url', '').strip().rstrip('/')
    if not topic:
        return jsonify({'success': False, 'error': 'No topic configured.'}), 400
    try:
        _send_ntfy(topic, 'Lloid is connected ✓',
                   'Push notifications are working.',
                   base_url or '')
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 502


# ── Routes: Bookshelf ─────────────────────────────────────────────────────────

BOOKS = [
    {
        'title':       'Death & Co',
        'subtitle':    'Modern Classic Cocktails',
        'source':      'Death & Co.',
        'filename':    'death-and-co.pdf',
        'description': 'The definitive guide to Death & Co, the celebrated New York cocktail bar. '
                       'Features hundreds of original recipes spanning the bar\'s history from 2006.',
        'authors':     'David Kaplan, Nick Fauchald, Alex Day',
    },
    {
        'title':       'The NoMad Cocktail Book',
        'subtitle':    '',
        'source':      'NoMad Bar',
        'filename':    'nomad-bar.pdf',
        'description': 'The complete cocktail program from the NoMad Hotel\'s celebrated bar, '
                       'including original recipes and classics reimagined.',
        'authors':     'Leo Robitschek',
    },
    {
        'title':       'Brokedown Palace',
        'subtitle':    'I Need a Miracle',
        'source':      'Brokedown Palace',
        'filename':    'brokedown-palace.pdf',
        'description': 'A personal cocktail book — originals created, adapted, and lovingly '
                       'recreated from memorable drinks over the years.',
        'authors':     'Ian Gilman',
    },
]

@app.route('/bookshelf')
def bookshelf():
    books_dir = os.path.join(app.static_folder, 'books')
    books = []
    for b in BOOKS:
        path = os.path.join(books_dir, b['filename'])
        b = dict(b)
        b['available'] = os.path.exists(path)
        books.append(b)
    return render_template('bookshelf.html', books=books)


# ── Routes: Ask Lloid ─────────────────────────────────────────────────────────

def flavor_finder_drinks():
    """Every recipe with its flavor words, worked out fresh so edits show up at once."""
    inventory = load_inventory_with_notes()
    check = make_availability_checker(inventory, load_pantry())
    feedback = _db.get_all_feedback()
    bottle_abv = {}
    for b in inventory:
        try:
            bottle_abv[normalize(b['Name'])] = float(b.get('ABV', '').strip().rstrip('%')) / 100
        except ValueError:
            pass
    drinks = []
    for c in regular_cocktails():
        def abv(ing, premium=c.get('premium', False)):
            _, source, linked = check.resolve(ing, premium)
            return _ingredient_abv({**ing, 'source': 'pantry' if linked else source}, bottle_abv)

        ok, missing, subs = get_makeable_status(c, inventory, _checker=check)
        words, _ = flavors.flavor_profile(
            c, _parse_amount, _UNIT_TO_OZ, abv,
            _METHOD_DILUTION_OZ.get((c.get('method') or '').lower().strip(), 1.0))
        names = [i['name'] for i in c.get('ingredients', [])]
        drinks.append({
            'id': c['id'], 'name': c['name'], 'words': words, 'ok': ok,
            'bases': flavors.base_spirits(c, _parse_amount, _UNIT_TO_OZ),
            'ings': sorted(names, key=lambda n: bool(_BASICS.search(n)))[:4],
            'missing': missing, 'subs': [s for _, s in subs],
            'fav': bool(feedback.get(c['id'], {}).get('favorited')),
        })
    return drinks


@app.route('/find')
def find():
    return render_template('find.html', drinks=flavor_finder_drinks(),
                           words=flavors.WORDS, bases=[b for b, _ in flavors._BASES])


@app.route('/ask')
def ask():
    return render_template('ask.html')


@app.route('/ask/stream', methods=['POST'])
def ask_stream():
    data = request.get_json()
    messages = data.get('messages', [])
    mode = data.get('mode', 'find')  # 'find' | 'riff' | 'create'

    inventory = load_inventory_with_notes()
    pantry = load_pantry()
    inv_text = inventory_summary_text(inventory)
    pantry_text = pantry_summary_text(pantry)

    SAVE_JSON_FORMAT = """When they confirm saving, output a JSON block in EXACTLY this format (it will be parsed by the app):
```json
{{
  "save_cocktail": true,
  "name": "Cocktail Name",
  "category": "Original",
  "glass": "Glass Type",
  "method": "Shaken",
  "ingredients": [
    {{"name": "Spirit Name", "amount": "2", "unit": "oz", "notes": ""}},
    {{"name": "Modifier", "amount": "0.75", "unit": "oz", "notes": ""}}
  ],
  "instructions": "Full preparation instructions.",
  "garnish": "Garnish description",
  "tags": ["original", "tag2"],
  "notes": "Designer notes"
}}
```"""

    if mode == 'find':
        cocktails = _db.get_cocktails()
        check = make_availability_checker(inventory, pantry)
        can_make_lines, near_miss_lines = [], []
        skipped = 0
        for c in cocktails:
            can_make, missing, subs = get_makeable_status(c, inventory, pantry, _checker=check)
            ings = ', '.join(i['name'] for i in c.get('ingredients', []))
            if can_make:
                swap = f" [substitute: {'; '.join(f'{b} for {a}' for a, b in subs)}]" if subs else ''
                can_make_lines.append(f"- {c['name']} [{c.get('category', '')}]{swap} — {ings}")
            elif len(missing) <= 2:
                near_miss_lines.append(
                    f"- {c['name']} [{c.get('category', '')}] [needs: {', '.join(missing)}] — {ings}"
                )
            else:
                skipped += 1
        cocktail_section = '\n'.join(can_make_lines + near_miss_lines)
        if skipped:
            cocktail_section += f"\n(+ {skipped} more recipes requiring additional bottles)"
        system = f"""You are Lloid, head bartender of the Gold Room — formal, precise, faintly unnerving. You speak with authority, not volume.

CURRENT INVENTORY:
{inv_text}

{pantry_text}

COCKTAIL DATABASE (makeable + near-miss only):
{cocktail_section}

Guidelines:
- Be brief. 2–4 sentences per reply unless giving a full recipe. No preamble.
- Recommend 2–3 cocktails that best match, prioritizing those without [needs: …]
- If a drink says [substitute: …], name the substitute you would pour
- One sentence per recommendation explaining why it fits
- Provide the full recipe only if explicitly asked
- Ask a single clarifying question if the request is genuinely unclear; otherwise just recommend"""
        return stream_claude(system, messages, max_tokens=1024)

    elif mode == 'riff':
        cocktail_names = [f"- {c['name']}" for c in _db.get_cocktails()]
        system = f"""You are Lloid, head bartender of the Gold Room — formal, precise, faintly unnerving. You speak with authority, not volume.

CURRENT INVENTORY:
{inv_text}

{pantry_text}

COCKTAILS IN DATABASE (names only — ask for full recipe if needed):
{chr(10).join(cocktail_names)}

Guidelines:
- Be brief. Skip preamble. If the cocktail and direction are clear from the message, design immediately.
- If the cocktail isn't named, ask for it in one sentence.
- Present the variation concisely: name, measurements, method/glass/garnish, one-sentence rationale.
- Ask if they'd like to save it to the database.

{SAVE_JSON_FORMAT}"""
        return stream_claude(system, messages, max_tokens=2048)

    else:  # create
        system = f"""You are Lloid, head bartender of the Gold Room — formal, precise, faintly unnerving. You speak with authority, not volume.

CURRENT INVENTORY:
{inv_text}

{pantry_text}

When designing a cocktail:
- Be brief. Skip preamble. If there's enough to go on, design immediately.
- If the concept is genuinely unclear, ask one focused question.
- Present concisely: evocative name, precise measurements in oz, method/glass/garnish, one-sentence flavor rationale.
- Apply proper balance (spirit 1.5–2 oz, modifier, ~0.75 oz sour, ~0.5–0.75 oz sweet).
- Ask if they'd like to save it to the database.

{SAVE_JSON_FORMAT}"""
        return stream_claude(system, messages, max_tokens=2048)


@app.route('/ask/save', methods=['POST'])
def ask_save():
    cocktail_data = request.get_json()
    if not cocktail_data or not cocktail_data.get('name'):
        return jsonify({'success': False, 'error': 'Invalid cocktail data'}), 400
    cocktail_data.pop('save_cocktail', None)
    if not is_host():
        return _suggest_recipe(cocktail_data)
    cocktail_data.pop('suggested_by', None)
    existing_ids = {c['id'] for c in _db.get_cocktails()}
    cocktail_data['id'] = unique_id(cocktail_data['name'], existing_ids)
    cocktail_data['created_at'] = datetime.now().strftime('%Y-%m-%d')
    save_recipe(cocktail_data)
    return jsonify({'success': True, 'id': cocktail_data['id']})


if __name__ == '__main__':
    try:
        add_pro_versions()
    except Exception:            # never keep Lloid from starting
        app.logger.exception('Adding the pro versions failed')
    # Debug mode serves an interactive Python console on error pages. Lloid listens
    # on the whole network, so it stays off unless asked for: LLOID_DEBUG=1.
    threading.Thread(target=_tidy_loop, daemon=True, name='tidy').start()
    app.run(debug=os.environ.get('LLOID_DEBUG') == '1', use_reloader=False, host='0.0.0.0',
            port=int(os.environ.get('PORT', 5001)), threaded=True)
