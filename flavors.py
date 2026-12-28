"""Flavor words for cocktails, worked out from the recipe itself.

Nothing is stored and no recipe is edited: each word gets a strength from the
ingredients, their amounts and the estimated ABV. A word counts at 1.0 or more.
Tags a person put on a recipe count too; booze-free needs both.
"""
import re
import unicodedata

# word, group. Order is the display order inside a group.
WORDS = [
    ('boozy', 'Strength'), ('light', 'Strength'), ('booze-free', 'Strength'),
    ('refreshing', 'Feel'), ('bubbly', 'Feel'), ('creamy', 'Feel'),
    ('bitter', 'Taste'), ('tart', 'Taste'), ('sweet', 'Taste'), ('dry', 'Taste'), ('savory', 'Taste'),
    ('fruity', 'Fruit'), ('tropical', 'Fruit'), ('berry', 'Fruit'), ('orange', 'Fruit'), ('grapefruit', 'Fruit'),
    ('apple & pear', 'Fruit'), ('cherry', 'Fruit'), ('peach & apricot', 'Fruit'),
    ('herbal', 'Garden'), ('floral', 'Garden'), ('minty', 'Garden'), ('anise', 'Garden'),
    ('warm spice', 'Spice & smoke'), ('ginger', 'Spice & smoke'), ('hot & spicy', 'Spice & smoke'),
    ('smoky', 'Spice & smoke'), ('funky', 'Spice & smoke'),
    ('nutty', 'Rich'), ('coffee', 'Rich'), ('chocolate', 'Rich'), ('vanilla', 'Rich'), ('honey & maple', 'Rich'),
]

# pattern -> strength per half ounce. Every matching pattern applies.
_RULES = [(re.compile(p), w) for p, w in [
    # bitter
    (r'campari|suze|salers|gran classico|cynar|zucca|sfumato|rabarbaro|fernet|unicum|china china|amer picon|bitter liqueur|zwack', {'bitter': 1.4}),
    (r'\bamaro\b|\bamari\b|averna|ramazzotti|nardini amaro|amer\b', {'bitter': .9, 'herbal': .5}),
    (r'nonino|montenegro|meletti|cardamaro|amaro ciociaro|lucano', {'bitter': -.25}),
    (r'aperol|bonal|quinquina|punt e mes|chinato|byrrh|cocchi americano', {'bitter': .7}),
    (r'tonic water|\bipa\b|pale ale', {'bitter': .4}),
    (r'aperol|campari', {'orange': .4}),
    (r'fernet', {'minty': .7, 'herbal': .7}),
    # sour, savory, dry
    (r'(lemon|lime|yuzu|calamansi|kalamansi)(?!.*(syrup|liqueur|twist|leaf|verbena|wheel|infused)).*|verjus|vinegar|shrub|acid phosphate|gastrique', {'tart': .62}),
    (r'celery|tomato|pepper juice|bell pepper|mushroom|chicken|horseradish|olive|cumin|mustard|beet|avocado|poblano|sugar snap|miso|dill\b|curry|curried', {'savory': 1.1}),
    (r'fino|manzanilla', {'dry': .8, 'savory': .3, 'nutty': .3}),
    (r'dry vermouth', {'dry': 1.0}),
    (r'chenin|sauvignon|riesling|chardonnay', {'dry': .7}),
    (r'champagne|sparkling ros|sparkling wine|prosecco', {'dry': .4}),
    (r'amontillado|palo cortado|oloroso|india solera', {'nutty': .75, 'dry': .3}),
    (r'cream sherry|madeira|marsala|pedro xim', {'nutty': .6}),
    # bubbles
    (r'champagne(?! vinegar)|sparkling|prosecco|soda|seltzer|tonic water|\bbeer\b|lager|pilsner|\bipa\b|stout|\bale\b|hard .*cider|weisse', {'bubbly': 1.2}),
    # fruit
    (r'pineapple|passion ?fruit|chinola|mango|papaya|guava|banana(?! chip)|coconut|coco lopez|lychee', {'tropical': 1, 'fruity': .75}),
    (r'orgeat|falernum', {'tropical': .3}),
    (r'raspberr|strawberr|blackberr|blueberr|cranberr|lingonberr|cassis|currant|yvette|framboise|sloe|pomegranate|grenadine|pinot noir|cabernet|bergerac', {'berry': 1.1, 'fruity': .8}),
    (r'orange juice|orange marmalade|solerno|curacao|triple sec|cointreau|grand marnier|orange liqueur|royal combier|shrubb|elixir combier', {'orange': 1.1, 'fruity': .4}),
    (r'grapefruit(?!.*twist|.*coin)|pamplemousse', {'grapefruit': 1, 'fruity': .4}),
    (r"donn'?s (mix|remix)|don'?s remix", {'grapefruit': .8, 'warm spice': .8}),
    (r"donn'?s spices", {'vanilla': 1, 'warm spice': 1}),
    (r'apple(?!ton)(?<!pineapple)|calvados|\bpear\b|pommeau|\bcider\b', {'apple & pear': .75, 'fruity': .45}),
    (r'\bcherry\b|maraschino|kirsch', {'cherry': 1.0, 'fruity': .35}),
    (r'peach|apricot|nectarine|pecher|\bplum\b|piche', {'peach & apricot': 1.2, 'fruity': .8}),
    (r'watermelon|melon|cantaloupe|\bfig\b|grapes|rhubarb', {'fruity': 1}),
    # garden
    (r'chartreuse|strega|genep|becherovka|izarra|stone pine|zirbenz|douglas fir|eucalyptus|galliano(?! rist)', {'herbal': 1.3}),
    (r'benedictine|drambuie|dell.erborista', {'herbal': .8, 'honey & maple': .5}),
    (r'basil|\bsage\b|thyme|rosemary|tarragon|cilantro|verbena|lemongrass|\bdill\b|shiso|cucumber|chareau|matcha|green tea|kaffir', {'herbal': 1}),
    (r'\bgin\b|genever|aquavit', {'herbal': .3}),
    (r'blanc vermouth|bianco|lillet|cocchi', {'floral': .35, 'herbal': .3}),
    (r'st\.?[ -]germain|elderflower|violette|yvette|\brose\b(?!.*sparkling)|rose hip|jasmine|lavender|hibiscus|chamomile|orange blossom|gardenia|geranium', {'floral': 1.3}),
    (r'lillet rose|sparkling rose|pamplemousse rose', {'floral': -.9}),
    (r'\bmint\b|menthe', {'minty': 1.3}),
    (r'absinthe|pernod|anisette|pastis|fennel|star anise|galliano(?! rist)|pacharan|herbsaint', {'anise': 1.3}),
    # spice and smoke
    (r'cinnamon|allspice', {'warm spice': 1.8}),
    (r'falernum|spiced|clove|nutmeg|cardamom|\bchai\b|pumpkin|becherovka|krupnik|squash|spice 94|jerk|pimento', {'warm spice': .95}),
    (r'ginger', {'ginger': 1.3}),
    (r'jalapeno|chil[ei]|\bhellfire\b|habanero|tabasco|poblano|horseradish|peppercorn|black pepper|spicy(?! ginger)|ancho', {'hot & spicy': 1.3}),
    (r'mezcal|islay|laphroaig|lagavulin|caol ila|lapsang|bowmore|chipotle|crema de mezcal', {'smoky': 1.1}),
    (r'jamaica|clairin|batavia|arrack|rum fire|agricole|smith (&|and) cross|grand arome|funky|cane juice rum|neisson|swedish punsch|navy.*rum', {'funky': .8}),
    # rich
    (r'orgeat|amaretto|noyaux|walnut|pecan|almond|hazelnut|frangelico|\bnut\b', {'nutty': 1.0}),
    (r'coffee|espresso|cold brew(?!.*oolong)|galliano rist|caffe', {'coffee': 1.3}),
    (r'cacao|chocolate|xocolatl|\bmole\b', {'chocolate': 1.2}),
    (r'vanilla|tuaca', {'vanilla': 1.2}),
    (r'honey(?!crisp|crisp| nut)|maple|krupnik', {'honey & maple': 1.1}),
    (r'(heavy |whole )?\bcream\b(?! sherry)|coco lopez|coconut (cream|milk)|cream of coconut|\bmilk\b|oatmilk|yogurt|horchata|buttermilk|creme fraiche|egg yolk|whole egg|^eggs?\b(?! white)|pumpkin (puree|butter)|ice cream|marshmallow', {'creamy': 1.2}),
]]
# Used only when the app's own lookup has no ABV for an ingredient.
_ABV = [(re.compile(p), v) for p, v in [
    (r'syrup|juice|bitters|soda|shrub|orgeat|falernum|puree|vinegar|\bbeans\b|\btea$|nonalcoholic|seedlip', 0.0),
    (r'chartreuse|genep|absinthe|overproof|151|navy', .5),
    (r'genever|aquavit|\bgin\b|vodka|tequila|mezcal|sotol|pisco|\brum\b|rhum|rye|bourbon|whisk|scotch|cognac|brandy|calvados|armagnac|arrack|cachaca|clairin|kirsch', .42),
    (r'amaro|benedictine|fernet|strega|drambuie|triple sec|cointreau|marnier|unicum|becherovka|galliano|china china', .33),
    (r'liqueur|creme de|curacao|dram|combier|germain|campari|shochu|punsch|yvette|heering|tuaca|frangelico|amaretto|noyaux', .24),
    (r'vermouth|sherry|\bport\b|madeira|marsala|quinquina|lillet|bonal|suze|cynar|aperol|punt e mes|chinato|pineau|cocchi|cardamaro', .17),
    (r'champagne|wine|chardonnay|riesling|pinot|cabernet|sauvignon|chenin|rioja|sparkling ros|\bsake\b', .12),
    (r'beer|lager|pilsner|stout|\bipa\b|\bale\b|cider|weisse', .05)]]
# "booze-free" is a promise to someone who isn't drinking, so it needs both a
# non-alcoholic tag and every ingredient on this list. The list alone isn't enough:
# a few imported recipes lost their spirit and would look alcohol-free.
_ZERO = re.compile(r"syrup|juice|soda|seltzer|water|tonic|ginger (ale|beer)|\bmilk\b|cream$|creme fraiche|yogurt|honey|sugar|\bsalt\b|saline|\beggs?\b|egg white|yolk|"
                   r"mint|basil|cucumber|\btea$|cold brew|coffee|orgeat|puree|vinegar|verjus|twist|wedge|wheel|slice|leaf|leaves|berries|strawberry|shrub|cardamom|"
                   r"nonalcoholic|seedlip|cinnamon stick|nectar|hot chocolate|\bice$|celery|apple cider|horchata|cordial")
_ALCOHOL = re.compile(r"bitters|liqueur|infused (?!.*(syrup|honey|cream|buttermilk))|creme de|\brum\b|\bgin\b|vermouth|sherry|amaro|champagne(?! vinegar)|\bbeer(?<!ginger beer)|vodka|whisk|extract|tincture")
_SUGAR = [(re.compile(p), s) for p, s in [
    (r'syrup|grenadine|orgeat|falernum|gomme|nectar|molasses|coco lopez|cream of coconut|cordial|oleo|don.*(spices)|jam\b|sugar', 1),
    (r"liqueur|creme de|chartreuse|st\.?[ -]germain|cointreau|marnier|triple sec|curacao|maraschino|benedictine|heering|drambuie|strega|allspice dram|amaretto|galliano|aperol|campari|yvette|pedro xim|punsch|frangelico|tuaca", .55),
    (r'cream sherry|\bport\b|sweet vermouth|blanc vermouth|amaro|madeira|cynar|moscatel', .3),
    (r'pineapple juice|orange juice|apple juice|cider|watermelon', .2)]]
_JUICE = re.compile(r'(lemon|lime|yuzu|kalamansi)(?!.*(syrup|liqueur|twist|leaf|verbena|wheel|wedge|infused|cordial))|vinegar|acid phosphate')
_FRESH = re.compile(r'\bmint\b|cucumber|watermelon|grapefruit juice|celery|coconut water|basil')
_DECOR = re.compile(r'twist|wedge|wheel|coin\b|for (rimming|garnish)|slice\b|^dash$|^ounce$|garnish')

# Words people already use in recipe tags.
_TAGS = {'boozy': 'boozy', 'spirit-forward': 'boozy', 'low-abv': 'light', 'session': 'light', 'non-alcoholic': 'booze-free',
         'bitter': 'bitter', 'fruity': 'fruity', 'tropical': 'tropical', 'tiki': 'tropical', 'herbal': 'herbal', 'spicy': 'hot & spicy',
         'spiced': 'warm spice', 'spice': 'warm spice', 'funky': 'funky', 'refreshing': 'refreshing', 'sparkling': 'bubbly',
         'champagne': 'bubbly', 'savory': 'savory', 'umami': 'savory', 'coffee': 'coffee', 'chocolate': 'chocolate', 'cacao': 'chocolate',
         'grapefruit': 'grapefruit', 'banana': 'tropical', 'coconut': 'tropical', 'pineapple': 'tropical', 'mango': 'tropical',
         'cream': 'creamy', 'creamy': 'creamy', 'floral': 'floral', 'lavender': 'floral', 'violet': 'floral', 'smoky': 'smoky',
         'mint': 'minty', 'minty': 'minty', 'anise': 'anise', 'honey': 'honey & maple', 'maple': 'honey & maple', 'cherry': 'cherry',
         'pear': 'apple & pear', 'apple': 'apple & pear', 'strawberry': 'berry', 'cassis': 'berry', 'cinnamon': 'warm spice', 'orange': 'orange'}


def _plain(s):
    s = unicodedata.normalize('NFKD', (s or '').lower().replace('’', "'"))
    return ''.join(c for c in s if not unicodedata.combining(c))


def flavor_profile(cocktail, parse_amount, unit_oz, abv_of, dilution=1.0):
    """Return ({word: strength}, abv_percent or None)."""
    rows = []
    for ing in cocktail.get('ingredients', []):
        name = _plain(ing.get('name'))
        if not name:
            continue
        unit = (ing.get('unit') or '').lower().strip()
        amount = parse_amount(ing.get('amount') or '')
        oz = amount * unit_oz[unit] if amount and unit in unit_oz and unit not in ('leaves', 'whole') else None
        rows.append((ing, name, unit, amount, oz))
    total = sum(r[4] or 0 for r in rows)
    # Punches and batches: scale to one drink.
    scale = 4.5 / total if total > 9 else 1.0
    score, sugar, acid, alcohol, liquid = {}, 0.0, 0.0, 0.0, 0.0
    fresh, unsure = False, False
    zero = bool(rows)
    for ing, name, unit, amount, oz in rows:
        abv = 0.0
        if not _ZERO.search(name) or _ALCOHOL.search(name):
            zero = False
            if not oz and unit in ('', 'oz') and 'bitters' not in name and not name.startswith('rinse'):
                if re.search(r'champagne|sparkling|prosecco', name):
                    oz = 2.0 / scale        # "top with"
                elif not _DECOR.search(name):
                    unsure = True           # a spirit with no amount written down
        elif not oz and re.search(r'soda|seltzer|tonic|ginger (ale|beer)', name):
            oz = 2.0 / scale
        if oz:
            oz *= scale
            abv = abv_of(ing)
            if not abv:
                abv = next((v for pat, v in _ABV if pat.search(name)), abv or 0.0)
            liquid += oz
            alcohol += oz * abv
        if 'twist' in name or _DECOR.search(name):
            continue
        small = unit.startswith(('dash', 'drop', 'rinse', 'spritz')) or name.startswith('rinse') or 'bitters' in name
        if name.startswith('rinse'):
            # "Rinse a coupe with X and dump. Stir ..." is a recipe line, so read only X.
            name = re.split(r' and dump', name)[0]
        if small:
            factor = .4 if unit.startswith('drop') else .55
            if re.search(r'absinthe|islay|laphroaig|mezcal|chartreuse', name) and not unit.startswith('drop'):
                factor = .8
        elif oz:
            factor = min(2.0, (oz / .5) ** .8)
        else:
            factor = .9
        for pat, words in _RULES:
            if pat.search(name):
                for w, v in words.items():
                    score[w] = score.get(w, 0) + v * factor
        if _FRESH.search(name) and not small:
            fresh = True
        if oz and not small:
            if _JUICE.search(name):
                acid += oz
            for pat, s in _SUGAR:
                if pat.search(name) and not re.search(r'(syrup|sugar).*infused', name):
                    sugar += oz * s
                    break
    pct = round(100 * alcohol / (liquid + dilution), 1) if liquid else None
    # Balance of sugar and acid decides tart and sweet, not either one alone.
    score['tart'] = 1 + max(0, min(1.5, (acid - sugar) * 2)) if acid >= .5 and acid >= sugar - .1 else 0
    if sugar >= .5 and sugar - acid >= .45:
        score['sweet'] = 1 + min(1.5, sugar - acid - .45)
    if score.get('dry', 0) and sugar > .35:
        score['dry'] = 0
    if pct is not None:
        if pct >= 25 and score.get('creamy', 0) < 1 or pct >= 18 and acid < .3 and score.get('bubbly', 0) < 1:
            # No juice to hide behind: a Negroni drinks strong at 21%.
            score['boozy'] = max(1, 1 + (pct - 24) / 6)
        elif 1.5 <= pct <= 13 and not zero and not unsure:
            score['light'] = 1 + (13 - pct) / 8
    if (score.get('bubbly', 0) >= 1 or fresh) and acid >= .4 and (pct or 0) < 25 and score.get('creamy', 0) < 1:
        score['refreshing'] = 1 + .5 * (score.get('bubbly', 0) >= 1) + .5 * fresh
    for t in cocktail.get('tags') or []:
        w = _TAGS.get(_plain(t).strip())
        if w:
            score[w] = max(score.get(w, 0), 1.4)
    marked = any('non-alcoholic' in _plain(t) for t in [cocktail.get('category')] + list(cocktail.get('tags') or []))
    if any(_TAGS.get(_plain(t).strip()) == 'light' for t in cocktail.get('tags') or []):
        score.pop('boozy', None)
    if zero and marked:
        score.pop('light', None)
        score['booze-free'] = 2
    else:
        score.pop('booze-free', None)
    return {w: round(min(score[w], 3), 2) for w, _ in WORDS if score.get(w, 0) >= 1}, pct


_BASES = [(b, re.compile(p)) for b, p in [
    ('Gin', r'\bgin\b|genever'), ('Rum', r'\brum\b|rhum|cachaca|clairin|arrack'),
    ('Whiskey', r'whisk|bourbon|\brye\b|scotch'), ('Agave', r'tequila|mezcal|sotol'),
    ('Brandy', r'cognac|brandy|calvados|armagnac|pisco|kirsch'), ('Aquavit', r'aquavit'), ('Vodka', r'vodka|shochu|soju'),
    ('Amaro', r'\bamaro\b|campari|aperol|cynar|fernet|suze|averna|unicum'),
    ('Sherry & vermouth', r'sherry|vermouth|\bport\b|madeira|lillet|quinquina'), ('Bubbles', r'champagne(?! vinegar)|sparkling')]]


def base_spirits(cocktail, parse_amount, unit_oz):
    """Spirits poured at half the size of the largest pour or more.

    Wine and amaro only count as the base when the drink has no spirit.
    """
    pours = {}
    for ing in cocktail.get('ingredients', []):
        name = _plain(ing.get('name'))
        amount = parse_amount(ing.get('amount') or '')
        oz = (amount or 0) * unit_oz.get((ing.get('unit') or '').lower().strip(), 0)
        if oz < .4 or re.search(r'syrup|bitters|liqueur|amaretto|pineau', name):
            continue
        for base, pat in _BASES:
            # "Coffee-Infused Sweet Vermouth" is a vermouth: read what follows "infused".
            if pat.search(re.split(r'infused ', name)[-1]):
                pours[base] = pours.get(base, 0) + oz
                break
    strong = {b: v for b, v in pours.items() if b not in ('Amaro', 'Sherry & vermouth', 'Bubbles')}
    pool = strong or pours
    top = max(pool.values(), default=0)
    return [b for b, v in pool.items() if v >= top / 2]
