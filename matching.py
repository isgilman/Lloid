"""Decide whether a bottle on the shelf covers what a recipe asks for.

Every ingredient name and every bottle is first turned into the same kind of
description (a class such as 'rye' or 'red bitter'; rums also get origin, age and
strength). Those descriptions are compared, never the wording, so "Smith & Cross",
"Aged Jamaican Rum" and "aged rum" are judged by the same rules.

Three results:
    EXACT  the bottle asked for, or any bottle of the kind asked for
    CLOSE  a different bottle that keeps the drink recognisable
    NONE   nothing suitable

To change what may stand in for what, edit CLOSE_TO (and _rum_level for rum). A class
that is not listed there has no substitute.
"""
import functools
import re
import unicodedata

NONE, CLOSE, EXACT = 0, 1, 2


@functools.lru_cache(maxsize=8192)
def clean(s):
    """Lowercase, strip accents and punctuation: "St-Germain" == "St. Germain"."""
    s = unicodedata.normalize('NFD', (s or '').lower().strip())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', s)).strip()


# ── Classes ───────────────────────────────────────────────────────────────────
# (class, pattern) on clean()ed text. First match wins, so specific comes first.
_RULES = [(c, re.compile(r'\b(?:%s)\b' % p)) for c, p in [
    # Named products that stand for themselves
    ('green chartreuse',  r'green chartreuse'),
    ('yellow chartreuse', r'yellow chartreuse'),
    ('chartreuse elixir', r'chartreuse elixir\w*'),
    ('any chartreuse',    r'chartreuse'),
    ('benedictine',       r'benedictine'),
    ('coffee liqueur',    r'galliano ristretto|(?:coffee|cafe) liqueur|(?:creme de|caffe) (?:moka|cafe)|kahlua'),
    ('galliano',          r'galliano'),
    ('strega',            r'strega'),
    ('vanilla liqueur',   r'licor 43|tuaca'),
    ('drambuie',          r'drambuie'),
    ('pimms',             r'pimm s'),
    ('swedish punsch',    r'(?:swedish )?punsch'),
    ('batavia arrack',    r'batavia arrac?k'),
    ('absinthe',          r'absinthe'),
    # Bitters, amari, aperitivi
    ('aperol',            r'aperol'),
    ('red bitter',        r'campari|gran classico|bruto americano|red bitter|bitter aperitif'),
    ('mint fernet',       r'branca menta'),
    ('fernet',            r'fernet'),
    ('artichoke amaro',   r'cynar|artichoke amaro'),
    ('rhubarb amaro',     r'rabarbaro|sfumato|zucca|rhubarb amaro|erborista'),
    ('orange amaro',      r'amer picon|bigallet|china china'),
    ('gentian amaro',     r'gentian amaro'),
    ('gentian',           r'suze|salers|gentian \w+'),
    ('amaro',             r'amaro|averna|ramazzotti'),
    # Aromatized wine
    ('dark quinquina',    r'bonal|byrrh'),
    ('chinato',           r'chinato'),
    ('pink aperitif',     r'lillet (?:rose|rouge)|americano rosa'),
    ('white aperitif',    r'lillet|cocchi americano|kina|quinquina|caperitif|caperetif'),
    ('sweet vermouth',    r'sweet vermouth|punt e mes|carpano|(?:rosso|formula) vermouth|vermouth rosso|rouge vermouth'),
    ('dry vermouth',      r'dry vermouth'),
    ('blanc vermouth',    r'(?:blanc|bianco) vermouth|vermouth bianco'),
    ('any vermouth',      r'vermouth'),
    # Fortified and sparkling wine
    ('dry sherry',        r'fino sherry|manzanilla|fino'),
    ('nutty sherry',      r'amontillado|palo cortado|oloroso'),
    ('sweet sherry',      r'cream sherry|pedro ximenez|px|moscatel|east india|india solera'),
    ('any sherry',        r'sherry'),
    ('white port',        r'white port'),
    ('marsala',           r'marsala'),
    ('madeira',           r'(?<!aged )madeira(?! rum)'),
    ('sparkling wine',    r'(?<!grande )champagne(?! \w*sop)|sparkling (?:wine|rose)|prosecco|cava|cremant'),
    # Fruit, nut and spice liqueurs
    ('orange liqueur',    r'cointreau|triple sec|curacao|grand marnier|(?:orange|yuzu|rhum agricole) liqueur|creole shrubb|royal combier'),
    ('maraschino',        r'maraschino'),
    ('cherry liqueur',    r'cherry (?:heering|liqueur)|heering'),
    ('cassis',            r'cassis'),
    ('berry liqueur',     r'(?:black|rasp|straw)berry liqueur|chambord|creme de mure'),
    ('stone fruit liqueur', r'(?:apricot|peach) (?:liqueur|brandy)|orchard apricot|creme de peche'),
    ('banana liqueur',    r'banana liqueur|creme de banane'),
    ('melon liqueur',     r'melon liqueur|midori'),
    ('passion fruit liqueur', r'passion ?fruit liqueur|chinola'),
    ('pear liqueur',      r'pear liqueur'),
    ('grapefruit liqueur', r'pamplemousse'),
    ('lemon liqueur',     r'limoncello'),
    ('coconut liqueur',   r'coconut liqueur'),
    ('corn liqueur',      r'corn liqueur|licor de elote'),
    ('almond liqueur',    r'amaretto|noyaux'),
    ('hazelnut liqueur',  r'frangelico'),
    ('walnut liqueur',    r'walnut liqueur|nocino'),
    ('cacao',             r'creme de cacao|cacao liqueur|chocolate liqueur'),
    ('mint liqueur',      r'creme de menthe'),
    ('violet liqueur',    r'violette|violet liqueur|yvette'),
    ('elderflower',       r'elderflower liqueur|st germain'),
    ('ginger liqueur',    r'ginger liqueur|domaine de canton'),
    ('allspice dram',     r'allspice dram|pimento dram'),
    ('genepy',            r'genep[iy]'),
    ('pine liqueur',      r'pine liqueur|zirbenz|alpine liqueur|douglas fir'),
    ('chile liqueur',     r'ancho reyes|chile liqueur'),
    ('mezcal liqueur',    r'crema de mezcal'),
    # Whiskey
    ('smoky scotch',      r'islay|laphroaig|caol ila|bowmore|lagavulin|ardbeg'),
    ('malt scotch',       r'single malt scotch|single malt'),
    ('light whisky',      r'scotch|famous grouse|irish(?: \w+)?|jameson|japanese|toki|hakashu|suntory'),
    ('rye',               r'rye'),
    ('bourbon',           r'bourbon|wheat whiskey|oat whiskey'),
    ('any whiskey',       r'whisk(?:e)?y'),
    # Agave
    ('reposado',          r'reposado(?: tequila)?'),
    ('anejo',             r'anejo tequila|tequila anejo|extra anejo'),
    ('blanco',            r'(?:blanco|plata|silver) tequila|tequila (?:blanco|plata|ocho plata)'),
    ('any tequila',       r'tequila'),
    ('mezcal',            r'mezcal|des?tilado de (?:agave|maguey)|distilado de maguey'),
    ('sotol',             r'sotol'),
    # Gin and friends
    ('sloe gin',          r'sloe gin'),
    ('genever',           r'genever|genevieve'),
    ('old tom gin',       r'old tom'),
    ('strong gin',        r'navy strength gin'),
    ('gin',               r'gin|new western'),
    ('aquavit',           r'aquavit|brennivin'),
    ('vodka',             r'(?<!chocolate )vodka'),
    ('soju',              r'soju|shochu'),
    # Fruit brandy
    ('calvados',          r'calvados'),
    ('apple brandy',      r'apple brandy|applejack'),
    ('pear brandy',       r'pear (?:brandy|eau de vie)|poire williams'),
    ('kirsch',            r'kirsch\w*'),
    ('pisco',             r'pisco'),
    ('grape brandy',      r'cognac|armagnac|brandy'),
    # Rum: details come from _rum_profile
    ('rum',               r'rum|rhum|cachaca|clairin|aguardiente|agiardiente|charanda|cane juice'),
    ('red port',          r'(?:tawny|ruby) port|port'),
]]

# What may stand in for a class when the class itself is not on the shelf.
CLOSE_TO = {
    'amaro':               ['orange amaro'],
    'orange amaro':        ['amaro'],
    'rhubarb amaro':       ['amaro'],
    'gentian':             ['gentian amaro'],
    'gentian amaro':       ['gentian'],
    'white aperitif':      ['pink aperitif'],
    'pink aperitif':       ['white aperitif'],
    'dry sherry':          ['nutty sherry'],
    'nutty sherry':        ['dry sherry'],
    'marsala':             ['madeira'],
    'madeira':             ['marsala'],
    'cassis':              ['berry liqueur'],
    'berry liqueur':       ['cassis'],
    'strega':              ['yellow chartreuse'],
    'rye':                 ['bourbon'],
    'bourbon':             ['rye'],
    'blanco':              ['reposado'],
    'reposado':            ['blanco', 'anejo'],
    'anejo':               ['reposado'],
    'old tom gin':         ['gin'],
    'strong gin':          ['gin'],
    'gin':                 ['old tom gin', 'strong gin'],
    'calvados':            ['apple brandy'],
    'apple brandy':        ['calvados'],
}

# Recipe wording that accepts several classes outright.
_ANY = {
    'any chartreuse': ['green chartreuse', 'yellow chartreuse'],
    'any vermouth':   ['sweet vermouth', 'dry vermouth', 'blanc vermouth'],
    'any sherry':     ['nutty sherry', 'dry sherry'],
    'any whiskey':    ['rye', 'bourbon', 'light whisky'],
    'any tequila':    ['blanco', 'reposado', 'anejo'],
}

# Members of one class that differ enough to count as a substitute, not a match.
# The first variant found in a name is its variant; no variant fits any of them.
_VARIANTS = {
    'light whisky':        ['scotch', 'grouse', 'irish', 'jameson', 'japanese', 'suntory'],
    'nutty sherry':        ['amontillado', 'palo cortado', 'oloroso'],
    'dry sherry':          ['fino', 'manzanilla'],
    'red port':            ['tawny', 'ruby'],
    'stone fruit liqueur': ['apricot', 'peach', 'peche'],
    'berry liqueur':       ['blackberry', 'raspberry', 'strawberry'],
    'almond liqueur':      ['amaretto', 'noyaux'],
    'violet liqueur':      ['yvette', 'violet'],
    'grape brandy':        ['cognac', 'armagnac', 'jerez'],
    'soju':                ['soju', 'shochu'],
    'gin':                 ['london dry', 'new western'],
    'orange liqueur':      ['yuzu', 'curacao', 'blood orange', 'triple sec', 'cointreau', 'agricole', 'shrubb'],
    'sweet sherry':        ['pedro', 'px', 'cream', 'moscatel', 'india'],
    'pink aperitif':       ['rosa', 'rose', 'rouge'],
    'chile liqueur':       ['verde'],
    'white aperitif':      ['lillet', 'americano'],
}
# "Orange Liqueur" and "Gin" are generic: any variant is what was asked for.

_NOT_SPIRITS = frozenset('''juice syrup bitters bitter infused washed soda cider puree oleo cordial shrub
vinegar beer ale coffee brewed tea cream milk jam sugar water saccharum tincture butter sauce marmalade gomme
gum honey nectar sake'''.split())
_NOT_SPIRITS_OK = re.compile(r'red bitter|gran classico bitter|bitter aperitif|coffee liqueur|cream sherry|cane juice rum')

# Words that describe a kind of bottle rather than name one.
_GENERIC = frozenset('''a an the of de du des and or style type dry sweet blanc bianco blanco white red rosso rouge
dark light gold golden amber aged lightly unaged filtered molasses cane blended blend multi country single pot column
still malt straight proof 100 151 overproof navy strength london old tom new western islay joven anejo reposado plata
silver extra black liqueur creme licor vsop vs xo rum rhum agricole vieux ambre gin vodka whiskey whisky bourbon rye
scotch irish japanese tequila mezcal sotol cognac armagnac brandy calvados apple pear cherry pisco acholado aquavit
genever sloe absinthe vermouth sherry fino manzanilla amontillado palo cortado oloroso cream pedro ximenez moscatel px
port tawny ruby madeira marsala rainwater champagne sparkling wine rose quinquina kina amaro fernet bitter aperitif
gentian rhubarb artichoke orange curacao triple sec maraschino cassis cacao menthe violette violet elderflower ginger
allspice dram genepi genepy apricot peach banana banane melon passion fruit corn coffee pine alpine chile coconut
walnut blackberry raspberry strawberry soju shochu kirsch batavia arrack arrak swedish punsch clairin cachaca grand
arome jamaican jamaica guyanese guyana demerara barbados barbadian cuban cuba martinique saint st lucia haitian haiti
high ester low bodied mint noyaux amaretto liquor spirit'''.split())


def tidy(name):
    """Drop measures and instructions that leaked into an ingredient name."""
    s = clean(name)
    m = re.match(r'rinse a .*? with (?:the )?(.+?) and dump\b', s)
    if m:
        return m.group(1)
    s = re.sub(r'[¼-¾⅐-⅞]', ' ', s).strip()
    s = re.sub(r'^(?:\d+|scant|dash|dashes|small|ounces?|oz)\b\s*', '', s)
    while re.match(r'(?:\d+|scant|ounces?|oz)\s+\D', s) and not re.match(r'(?:100|151|43)\b', s):
        s = re.sub(r'^\S+\s+', '', s)
    return re.sub(r'\bof the\b', 'of', s)


@functools.lru_cache(maxsize=8192)
def classify(text):
    for cls, rx in _RULES:
        if rx.search(text):
            return cls
    return None


def _variant(cls, text):
    return next((v for v in _VARIANTS.get(cls, ()) if re.search(r'\b%s' % v, text)), None)


# ── Rum ───────────────────────────────────────────────────────────────────────

_ORIGINS = {
    'jamaica': 'jamaica|smith cross|appleton|hampden|worthy park|wray|rum fire|doctor bird',
    'guyana': 'guyan|demerara|el dorado|lemon hart|hamilton 151|port mourant',
    'barbados': 'barbad|mount gay|doorly|real mccoy|foursquare',
    'cuba': 'cuba|havana club', 'saint lucia': 'lucia|chairman', 'martinique': 'martinique|clement|neisson',
    'haiti': 'haiti|barbancourt', 'nicaragua': 'flor de cana', 'grenada': 'grenad|rivers? antoine',
}
_CANE = [('agricole', 'agricole|clement|neisson'), ('clairin', 'clairin'), ('cachaca', 'cachaca'),
         ('cane', 'aguardiente|agiardiente|charanda|cane juice|cane spirit')]
_LIGHT = r'light|white|silver|blanca|extra (?:dry|seco)|3 (?:year|anos)|mccoy 3|cana brava'


def _rum_profile(text, age='', abv=None, is_bottle=False):
    origin = next((o for o, p in _ORIGINS.items() if re.search(r'\b(?:%s)' % p, text)), None)
    cane = next((c for c, p in _CANE if re.search(p, text)), None)
    age = clean(age)
    if 'unaged' in text or age == 'unaged' or re.search(r'\bblanc\b', text) or cane in ('clairin', 'cachaca') and not re.search(r'\b(?:aged|reserva|amburana)\b', text) \
            or re.search(r'wray|rum fire|rivers? antoine', text):
        years = 'unaged'
    elif re.search(r'\b(?:%s)\b' % _LIGHT, text) or 'lightly' in text:
        years = 'light'
    elif age or re.search(r'\b(?:aged|dark|gold|vieux|ambre|navy|year|anejo|black|vsop|demerara)\b', text) \
            or is_bottle or origin and not re.fullmatch(r'(?:\w+ )?(?:pot still )?(?:jamaican|guyana) rum', text):
        years = 'aged'
    else:
        years = None
    funk = bool(re.search(r'high ester|grand arome', text))
    if abv:
        proof = 151 if abv >= 70 else abv * 2
    else:
        proof = 151 if '151' in text else 126 if re.search(r'overproof|navy strength|rum fire|wray', text) else None
    return {'origin': origin, 'cane': cane, 'years': years, 'funk': funk, 'proof': proof}


def _rum_level(want, have):
    """(level, distance) between a requested rum and a bottle. Distance ranks equal levels."""
    level, dist = EXACT, 0
    # Fresh-cane-juice rums and molasses rums taste nothing alike.
    if want['cane']:
        if not have['cane']:
            return NONE, 0
        if want['cane'] != have['cane']:
            level, dist = CLOSE, 3
    elif have['cane']:
        if want['origin'] or want['years'] or want['proof']:
            return NONE, 0
        level, dist = CLOSE, 5
    order = ['unaged', 'light', 'aged']
    if want['years'] and want['years'] != have['years']:
        gap = abs(order.index(want['years']) - order.index(have['years']))
        if gap > 1 and want['cane'] != have['cane'] or gap > 1 and not want['cane']:
            return NONE, 0
        level, dist = CLOSE, dist + 2 * gap
    if want['origin'] != 'jamaica' and have['funk'] and not want['funk'] and not want['cane']:
        level, dist = CLOSE, dist + 4
    if want['funk'] and not have['funk']:
        if have['origin'] != 'jamaica':
            return NONE, 0
        level, dist = CLOSE, dist + 1
    if want['origin'] and want['origin'] != have['origin'] and not want['cane']:
        if want['origin'] == 'jamaica' and not have['funk'] or have['origin'] == 'jamaica' or have['funk']:
            return NONE, 0           # Jamaican funk neither replaces nor is replaced
        level, dist = CLOSE, dist + 1
    strong = have['proof'] or 80
    if want['proof'] and want['proof'] >= 120:
        if strong < (120 if want['proof'] >= 151 else 100):
            return NONE, 0
        if strong < (140 if want['proof'] >= 151 else 114):
            level, dist = CLOSE, dist + 1
    elif strong >= 120 and not (want['cane'] or have['years'] == 'unaged'):
        level, dist = CLOSE, dist + 3   # far stronger than the recipe expects
    return level, dist


# ── Requests and bottles ──────────────────────────────────────────────────────

@functools.lru_cache(maxsize=4096)
def _describe_bottle(name, style, category, country, region, age, abv):
    n, s = clean(name), clean(style)
    text = f'{n} {s}'
    try:
        strength = float(str(abv).strip().rstrip('%'))
    except ValueError:
        strength = None
    if clean(category) == 'rum' and s != 'batavia arrack':
        return 'rum', _rum_profile(f'{text} {clean(country)} {clean(region)}', age, strength, True)
    own = {'pimms', 'mint fernet', 'red bitter', 'aperol', 'rhubarb amaro', 'orange amaro', 'yellow chartreuse',
           'green chartreuse', 'chartreuse elixir', 'benedictine', 'galliano', 'vanilla liqueur', 'maraschino',
           'pink aperitif', 'white aperitif', 'gentian', 'orange liqueur'}
    cls = classify(n)
    if cls not in own:
        cls = classify(s) or cls or classify(clean(category))
    return cls, _variant(cls, text)


def describe_bottle(b):
    return _describe_bottle(b.get('Name', ''), b.get('Style', ''), b.get('Category', ''), b.get('Country', ''),
                            b.get('Region', ''), b.get('Age', ''), b.get('ABV', ''))


@functools.lru_cache(maxsize=8192)
def _names(text):
    """The words in a name that identify a product rather than a kind of product."""
    return tuple(w for w in text.split()
                 if len(w) > 1 and w not in _GENERIC and w not in ('year', 'years') and not w.isdigit())


def _requests(ing_name):
    """Split "X or Y" into separate requests; the last word is shared ("Navy or Demerara rum")."""
    raw = re.split(r',?\s+or\s+', ing_name)
    parts = [p for p in (tidy(r) for r in raw) if p]
    if len(parts) > 1:
        tail = parts[-1].split()[-1]
        parts = [p if classify(p) else f'{p} {tail}' for p in parts]
    return parts


class Shelf:
    """Every known bottle, described once. Out-of-stock bottles still matter: a recipe
    that names one is judged by that bottle's origin, age and strength."""

    def __init__(self, inventory):
        self.rows = []
        for b in inventory:
            cls, detail = describe_bottle(b)
            name = clean(b.get('Name', ''))
            try:
                abv = float(str(b.get('ABV', '')).strip().rstrip('%'))
            except ValueError:
                abv = 45
            # Among equals, pour the ordinary-strength everyday bottle first.
            odd = (cls == 'rum' and (detail['origin'] == 'jamaica' or detail['cane'] is not None
                                     or detail['years'] == 'unaged')) or detail == 'yuzu'
            order = (b.get('Use') != 'Cocktail', odd, max(0, abv - 50), name)
            self.rows.append((b, name, cls, detail, order))

    def _named_in(self, ing, cls):
        """Row of the bottle this ingredient names, if we know it."""
        for row in self.rows:
            name = row[1]
            if name and (ing == name or f' {name} ' in f' {ing} ' and _names(name) and cls in (None, row[2])
                         or _names(ing) and f' {ing} ' in f' {name} ' and cls in (None, row[2])):
                return row
        return None

    def _levels(self, ing):
        """Yield (level, distance, row) for each bottle that covers one tidy()ed ingredient."""
        words = set(ing.split())
        if words & {'infused', 'washed'}:
            return                       # a house preparation, never the plain bottle
        spirit = not words & _NOT_SPIRITS or _NOT_SPIRITS_OK.search(ing)
        cls = classify(ing) if spirit else None
        names = _names(ing)
        twin = self._named_in(ing, cls) if spirit or names else None
        want, detail = (twin[2], twin[3]) if twin else (cls, _variant(cls, ing))
        if want == 'rum':
            detail = dict(detail if twin else _rum_profile(ing))
            if twin and (detail['proof'] or 0) < 120:
                detail['proof'] = None   # ordinary strength is not a requirement
        for row in self.rows:
            _, name, have, have_detail, _ = row
            if twin and name == twin[1]:
                yield EXACT, -1, row
                continue
            if not want:
                continue
            same_brand = bool(names) and names[0] in name.split() and not twin
            if want == have == 'rum':
                level, dist = _rum_level(detail, have_detail)
            elif have == want:
                differs = have_detail != detail and (detail or names and have == 'chile liqueur')
                level, dist = (CLOSE, 1) if differs else (EXACT, 0)
            elif have in _ANY.get(want, ()):
                level, dist = EXACT, 0
            elif have in CLOSE_TO.get(want, ()):
                level, dist = CLOSE, 2 + CLOSE_TO[want].index(have)
            else:
                continue
            if level and names and not same_brand:
                level = CLOSE            # the recipe asked for a different brand
            if level:
                yield level, dist - same_brand, row

    def best(self, ing_name, usable):
        """(level, bottle) for the best bottle that usable(bottle) allows."""
        top, pick = None, None
        for ing in _requests(ing_name):
            for level, dist, row in self._levels(ing):
                key = (-level, dist) + row[4]
                if (top is None or key < top) and usable(row[0]):
                    top, pick = key, row[0]
        return (-top[0], pick) if top else (NONE, None)
