"""Lloid's house style for recipes: one way to write each step, amount, unit, glass,
garnish, ingredient and tag.

Pure functions, no files. Every rule gives the same answer when run on its own output,
so tools/clean_recipes.py can be run again after new recipes are imported.
"""
import re
import unicodedata
from fractions import Fraction

# ── Small helpers ────────────────────────────────────────────────────────────

_SMALL = {'a', 'an', 'and', 'the', 'of', 'in', 'on', 'at', 'to', 'for', 'or', 'with', 'de', 'du', 'des', 'la', 'le', 'y', 'à', 'au'}


def plain(text):
    text = str(text or '').replace('’', "'").replace('‘', "'").replace('\u2009', ' ').replace('\u00a0', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def _fix_caps(text):
    """Queen'S Head -> Queen's Head, 18Th -> 18th."""
    text = re.sub(r"(?<=[A-Za-z])'(S|T|Re|Ll|Ve|D|M)\b", lambda m: "'" + m[1].lower(), text)
    return re.sub(r'\b(\d+)(Th|St|Nd|Rd)\b', lambda m: m[1] + m[2].lower(), text)


def cocktail_name(name):
    words = re.sub(r'–passionfruit', '–Passionfruit', _fix_caps(plain(name))).split(' ')
    out = [w.lower() if 0 < i and w.lower() in _SMALL and w[:1].isupper() and not words[i - 1].endswith((':', '#')) else w
           for i, w in enumerate(words)]
    return ' '.join(out)


# ── Amounts and units ────────────────────────────────────────────────────────

_GLYPHS = {Fraction(1, 4): '¼', Fraction(1, 2): '½', Fraction(3, 4): '¾', Fraction(1, 3): '⅓', Fraction(2, 3): '⅔',
           Fraction(1, 8): '⅛', Fraction(3, 8): '⅜', Fraction(5, 8): '⅝', Fraction(7, 8): '⅞'}
_VALUES = {v: k for k, v in _GLYPHS.items()}


def number(text):
    """'1 1/2', '1.5', '1½' -> Fraction(3, 2). None when it isn't one plain number."""
    text = plain(str(text if text is not None else ''))
    m = re.fullmatch(r'(\d+)?\s*([¼½¾⅓⅔⅛⅜⅝⅞])', text)
    if m:
        return int(m[1] or 0) + _VALUES[m[2]]
    m = re.fullmatch(r'(?:(\d+)\s+)?(\d+)/([1-9]\d*)', text)
    if m:
        return int(m[1] or 0) + Fraction(int(m[2]), int(m[3]))
    if re.fullmatch(r'\d+(\.\d+)?|\.\d+', text):
        value = Fraction(text)
        whole = value.numerator // value.denominator
        for f in _GLYPHS:
            if abs(value - whole - f) < Fraction(1, 80):
                return whole + f
        return value
    return None


def amount(text):
    text = plain(str(text if text is not None else ''))
    value = number(text)
    if value is None or value == 0:
        return '' if value == 0 else text
    whole, rest = divmod(value, 1)
    if not rest:
        return str(whole)
    return (str(whole) if whole else '') + _GLYPHS[rest] if rest in _GLYPHS else text


def unit(text, amount_text):
    u = plain(text).lower().rstrip('.')
    u = {'ounce': 'oz', 'ounces': 'oz', 'teaspoon': 'barspoon', 'teaspoons': 'barspoon', 'tsp': 'barspoon'}.get(u, u)
    stem = {'dashes': 'dash', 'drops': 'drop', 'barspoons': 'barspoon'}.get(u, u)
    if stem in ('dash', 'drop', 'barspoon'):
        value = number(amount_text)
        many = value > 1 if value is not None else bool(re.search(r'[–-]', amount_text or ''))
        return {'dash': 'dashes'}.get(stem, stem + 's') if many else stem
    return u


# ── Glasses and methods ──────────────────────────────────────────────────────

_GLASS = {
    'coupe or rocks': 'Coupe or Rocks', 'cocktail glass': 'Coupe', 'cocktail': 'Coupe', 'martini': 'Martini', 'martini glass': 'Martini',
    'single rocks': 'Rocks', 'single rocks glass': 'Rocks', 'old fashioned': 'Double Rocks', 'old-fashioned': 'Double Rocks',
    'negroni': 'Double Rocks', 'negroni or double rocks': 'Double Rocks', 'rocks or negroni': 'Double Rocks',
    'mai tai': 'Double Rocks', 'fizz': 'Fizz', 'champagne flute': 'Flute', 'nick & nora or coupe': 'Nick & Nora',
    'coupe or nick & nora': 'Nick & Nora', 'nick and nora': 'Nick & Nora', 'julep cup': 'Julep Tin', 'tiki': 'Tiki Mug',
    'tiki mug': 'Tiki Mug', 'coconut mug': 'Coconut Mug', 'belgium': 'Belgian Beer', 'sling': 'Sling', 'toddy': 'Toddy',
    'port': 'Port', 'footed pilsner': 'Pilsner', 'brandy snifter': 'Snifter', 'small snifter or rocks': 'Snifter',
    'hurricane glass or tiki mug': 'Hurricane', 'mai tai or large rocks (16 oz)': 'Double Rocks',
    'brandy snifter or large tiki mug': 'Snifter', 'brandy snifter or large tiki mug (20 oz+)': 'Snifter',
    'tiki mug or large glass (16 oz)': 'Tiki Mug', 'tiki mug, or large (16 oz+)': 'Tiki Mug',
    'skull or 16 to 18 ounce tiki mug': 'Tiki Mug', 'festive mug': 'Mug', 'copper gnome or double rocks': 'Double Rocks',
    'black highball by st×lzle': 'Highball', 'black highball by stölzle': 'Highball', 'punch bowl': 'Punch Bowl',
    'explosion vessel': 'Sharing Vessel', 'wine': 'Wine', 'white wine': 'Wine',
}
# What the original said, when the short name loses something worth knowing.
_GLASS_NOTE = re.compile(r'mai tai|tiki mug|snifter|hurricane|gnome|st.lzle|explosion|16|festive|or nick|or coupe', re.I)


def glass(text):
    """(house name, note about the original glass or '')."""
    original = plain(text)
    key = re.sub(r'\s+glass$', '', original.lower())
    name = _GLASS.get(key) or _GLASS.get(original.lower())
    if not name:
        name = re.sub(r'\s+glass$', '', original, flags=re.I).title().replace("'S", "'s") if original else ''
    changed = name.lower() != key
    note = f'Glass: {original[:1].lower() + original[1:]}.' if changed and _GLASS_NOTE.search(original) and name.lower() not in (
        original.lower(), 'nick & nora') else ''
    return name, note


# The words that the recipe form offers.
_METHOD = {'shake': 'Shaken', 'stir': 'Stirred', 'build': 'Built', 'blend': 'Blended', 'swizzle': 'Swizzled', 'whip': 'Whipped',
           'flash blended': 'Flash-blended', 'flash-blend': 'Flash-blended', 'flash blend': 'Flash-blended'}


def method(text, steps):
    text = plain(text)
    text = _METHOD.get(text.lower(), text)
    if text:
        return text
    s = steps.lower()
    for word, pattern in [('Flash-blended', r'flash.blend'), ('Blended', r'\bblend'), ('Swizzled', r'^(?!.*\bshake\b).*swizzle'),
                          ('Whipped', r'\bwhip with|\bwhip \('), ('Shaken', r'\bshak'), ('Stirred', r'\bstir'), ('Whipped', r'\bwhip'),
                          ('Built', r'\bbuild|\btop with|\bpour|\badd')]:
        if re.search(pattern, s, re.S):
            return word
    return ''


# ── Steps ────────────────────────────────────────────────────────────────────

_GLASS_WORD = (r"(?:chilled |rinsed |large |small )*(?:nick (?:&|and) nora(?: glass)?(?: or coupe)?|coupe(?: glass)?(?: or nick & nora(?: glass)?)?|"
               r"(?:mai tai|double rocks|single rocks|rocks|old[- ]fashioned|highball|collins|pilsner|martini|cocktail|fizz|cobbler|belgium|"
               r"sling|port|white wine|wine|toddy|julep|negroni|hurricane|snifter|footed pilsner)(?: glass)?|champagne flute|flute|snifter|"
               r"julep tin|tiki mug|coconut mug|rooster cup|teacup|punch bowl|mug)")


def _glass_words(text):
    text = re.sub(r'\bnick and nora\b', 'Nick & Nora', text, flags=re.I)
    text = re.sub(r'\b(an? )?old[- ]fashioned glass\b', lambda m: ('a ' if m[1] else '') + 'double rocks glass', text, flags=re.I)
    text = re.sub(r'\bcoupe glass\b', 'coupe', text)
    text = re.sub(r'\bPilsner glass\b', 'pilsner glass', text)
    text = re.sub(r'\b(?:a hot )?cocktail glass\b', lambda m: 'a hot coupe' if 'hot' in m[0] else 'coupe', text)
    text = re.sub(r'\b(?:Negroni or double rocks|rocks or Negroni|Negroni) glass\b', 'double rocks glass', text)
    text = re.sub(r'\bsingle rocks glass\b', 'rocks glass', text)
    text = re.sub(r'\b[Cc]hampagne (?:flute|glass)\b', 'flute', text)
    text = re.sub(r'\ban (?=double rocks)', 'a ', text)
    return re.sub(r'\bBelgium glass\b', 'Belgian beer glass', text)


def _join_tin_steps(steps):
    """The NoMad writes tin, ice, lid and strain as separate sentences. Say each once."""
    out, ice, dry = [], {}, False
    tin = r'(?:the |each |a )?(?:cocktail )?(?:tins?|shaker)'
    cubes = r'(?:1¼ inch )?(?:ice cubes|ice|cubes)'
    for s in steps:
        low = s.rstrip('.').lower()
        m = (re.fullmatch(r'in a (?:chilled )?(?:cocktail tin|mixing glass|shaker),? combine all (?:of )?(?:the )?ingredients(?: except (.*))?', low)
             or re.fullmatch(r'combine all (?:of )?(?:the )?ingredients(?: except (.*?))? in a (?:chilled )?(?:cocktail tin|mixing glass|shaker|cocktail shaker)', low))
        if m:
            left = m[1] or ''
            left = re.sub(r"(?:,? and )?(?:the )?(?:(?:remaining )?garnish(?:es)?|[\w'’ ]*\btwists?|[\w ]*\bcherry|[\w ]*garnish)$", '', left).strip()
            left = re.sub(r'^the ', '', left)
            if left:
                raw = re.search(re.escape(left), s, re.I)
                out.append(('except', raw[0] if raw else left))
            continue
        m = re.fullmatch(r'(?:place|add) a 2 inch ice cube (?:in|to) (?:a|the) (.*? glass)', low)
        if m:
            ice[m[1].replace('chilled ', '')] = 'a large ice cube'
            continue
        m = re.fullmatch(r'fill (?:a|the) (.*?) with (1¼ inch ice cubes|ice cubes|ice|crushed ice|cracked ice|pebble ice)', low)
        if m and not re.search(r'tin|shaker|mixing|halfway|vessel|pitcher|mold', m[1]):
            ice[m[1].replace('chilled ', '')] = m[2] if m[2].split()[0] in ('crushed', 'pebble') else 'cracked ice'
            continue
        if re.fullmatch(rf'(?:then )?fill {tin}(?: halfway)? with {cubes}', low):
            continue
        if re.fullmatch(rf'(?:carefully )?open {tin}(?:,)? and fill (?:it )?with {cubes}', low):
            continue
        if re.fullmatch(rf'(?:then )?(?:fill {tin} with {cubes},? ?(?:then )?)?(?:cover|seal)?(?: {tin}| it)?(?: again)?(?: and)? ?shake(?: again)?(?: vigorously)?', low):
            if dry and out and out[-1] == ('step', 'Dry shake.'):
                out[-1] = ('step', 'Dry shake, then shake with ice.')
            else:
                out.append(('step', 'Shake with ice.'))
            continue
        if re.fullmatch(rf'(?:cover|seal)?(?: {tin})?(?: and)? ?dry shake(?: vigorously)?(?: (?:again )?to emulsify the .*)?', low):
            out.append(('step', 'Dry shake.'))
            dry = True
            continue
        if re.fullmatch(rf'add three {cubes} to {tin}', low):
            continue
        if re.fullmatch(rf'(?:add three {cubes} to {tin},? ?)?cover(?: {tin})? and whip(?: vigorously)?', low):
            out.append(('step', 'Whip (a short shake) with three ice cubes.'))
            continue
        if re.fullmatch(rf'fill (?:the|a) (?:mixing )?glass with {cubes},? and stir', low):
            out.append(('step', 'Stir with ice until chilled.'))
            continue
        m = re.match(r'strain the cocktails? into (?:a|the) (.*?)(?: using a hawthorne strainer( and a? ?fine tea strainer)?)?(?=$|\.|,| and | then | over | add )(.*)', s.rstrip('.'), re.I)
        if m:
            where, fine, rest = m[1], m[2], m[3]
            key = where.lower().replace('chilled ', '')
            over = ice.pop(key, None) or ice.pop(key + ' glass', None)
            if not over and re.fullmatch(r'(?: glass)?', '') and len(ice) == 1 and key in next(iter(ice)):
                over = ice.pop(next(iter(ice)))
            rest = re.sub(r' over (?:a|the) 2 inch (?:ice )?cube', ' over a large ice cube', rest)
            line = f"{'Double strain' if fine else 'Strain'} into a {where}"
            if over and not re.search(r' over (?:a large|\w+ ice)', rest):
                line += f' over {over}'
            more = re.match(r'(?:,| and| then)+ top with additional crushed ice(?: to reach the rim of the glass)?$', rest)
            if more:
                out += [('step', line + '.'), ('step', 'Top with more crushed ice.')]
            else:
                rest = re.sub(r'^ add ', ', add ', rest)
                m2 = re.match(r'^(?: and|,? then) (express|garnish|top|spritz|add|squeeze|flame) (.*)$', rest, re.I)
                if m2:
                    out += [('step', line + '.'), ('step', f'{m2[1].capitalize()} {m2[2]}.')]
                else:
                    out.append(('step', line + rest + '.'))
            continue
        out.append(('step', s))
    # Ice that no strain step used: say it where it was said.
    lead = [('step', f'Fill a {k} with {v}.' if v != 'a large ice cube' else f'Place a large ice cube in a {k}.') for k, v in ice.items()]
    out = lead + out
    left = next((v for k, v in out if k == 'except'), '')
    result, used = [], False
    for kind, s in out:
        if kind == 'except':
            continue
        if left and not used and re.match(r'(Dry shake|Shake|Stir|Whip)\b', s):
            verb = re.match(r'(Dry shake, then shake|Dry shake|Shake|Stir|Whip \(a short shake\)|Whip)', s)[1]
            s = f'{verb} everything except the {left}' + s[len(verb):] if verb != 'Dry shake, then shake' else \
                f'Dry shake everything except the {left}, then shake with ice.'
            used = True
        result.append(s)
    return result


_TWIST = r'(lemon|orange|grapefruit|lime)'
_STEP_RULES = [(re.compile(p, re.I), r) for p, r in [
    (r'\bcrusshed\b', 'crushed'), (r'\bcollin glass', 'Collins glass'), (r'Shake over over and doubled strain into', 'Shake with ice. Double strain into a'),
    (r'\bcumber\b', 'cucumber'), (r'\bcollins glass', 'Collins glass'), (r'^Shaken and double strain', 'Shake with ice. Double strain'),
    # nothing to do
    (r'(?:^|(?<=\. ))No(?: garnish)?\.?$', ''), (r'(?:^|(?<=\. ))No garnish\.', ''), (r', served up\b', ''),
    (r'\band Top with', 'and top with'), (r'\bAdd (?:the )?remaining ingredients \(except (?:the )?([^)]*)\) and fill', r'Add everything except the \1 and fill'),(r'(?:^|(?<=\. ))None\.$', ''),
    # shake
    (r'^Combine all (?:the )?ingredients (?:in a (?:cocktail )?shaker with ice|over ice in a cocktail shaker|over ice|with ice)(?:\. Shake| and shake)(?: hard| well| vigorously)?(?: until (?:very )?well[- ]chilled)?(?:, about 12–15 seconds)?(?= and |\.)', 'Shake with ice'),
    (r'\bShake (?:all )?(?:of )?(?:the |main |all )*ingredients (with|over) ice\b', 'Shake with ice'),
    (r'\bWet shake all (?:the )?ingredients(?: over small ice)?\b(?! \(except)', 'Shake with ice'),
    (r'\bShake all (?:the )?ingredients \(except (?:the )?([^)]*)\) with ice', r'Shake everything except the \1 with ice'),
    (r'\bWet shake all (?:the )?ingredients \(except (?:the )?([^)]*)\)(?: over small ice)?', r'Shake everything except the \1 with ice'),
    (r'\bDry shake all (?:the )?ingredients \(except (?:the )?([^)]*)\),? then shake again with ice', r'Dry shake everything except the \1, then shake with ice'),
    (r'\bDry shake all (?:the )?ingredients,? then shake again with ice', 'Dry shake, then shake with ice'),
    (r'\bDry shake all (?:the )?ingredients \(except (?:the )?([^)]*)\)', r'Dry shake everything except the \1'),
    (r'\bDry shake all (?:the )?ingredients', 'Dry shake'),
    (r'\bShake over (?!pebble|cracked|crushed|small|a )ice\b', 'Shake with ice'),
    (r'\bShort shake all (?:the )?ingredients \(except (?:the )?([^)]*)\) with 3 ice cubes', r'Short shake everything except the \1 with three ice cubes'),
    (r'\bShort shake all (?:the )?ingredients with 3 ice cubes', 'Short shake with three ice cubes'),
    (r'\bwith 3 ice cubes', 'with three ice cubes'),
    (r'\bAdd (?:the )?remaining ingredients and (short )?shake with (ice|three ice cubes)', r'Add the rest and \1shake with \2'),
    (r'\bAdd (?:the )?remaining ingredients \(except (?:the )?([^)]*)\) and (short )?shake with (ice|three ice cubes)', r'Add everything except the \1 and \2shake with \3'),
    (r'\bAdd (?:the )?remaining ingredients and stir (?:over|with) ice', 'Add the rest and stir with ice until chilled'),
    # stir
    (r'^Combine all (?:the )?ingredients (?:in a mixing glass with ice|over ice)(?:\. Stir| and stir)(?: until (?:very )?well[- ]chilled)?(?:, about [\d–]+ seconds)?(?= and |\.)', 'Stir with ice until chilled'),
    (r'^Combine all (?:the )?ingredients in a mixing glass(?:\. Stir| and stir)(?: (?:until (?:the glass becomes frosty|the sides are frosty))|(?: briefly)?(?: for)?(?: approximately)? \(?(?:ten|10-20|10|10-15) seconds\)?)', 'Stir with ice until chilled'),
    (r'\bStir (?:all )?(?:of )?(?:the |main |all )*ingredients(?: over ice| with ice)?(?= and | *,? then |\.)', 'Stir with ice until chilled'),
    (r'\bStir all (?:the )?ingredients \(except (?:the )?([^)]*)\) (?:over|with) ice', r'Stir everything except the \1 with ice until chilled'),
    (r'\bStir (?:the )?remaining ingredients \(except (?:the )?([^)]*)\) (?:over|with) ice', r'Stir the rest, except the \1, with ice until chilled'),
    (r'\bStir (?:the )?remaining ingredients (?:over|with) ice', 'Stir the rest with ice until chilled'),
    (r'\bShake (?:the )?remaining ingredients \(except (?:the )?([^)]*)\) (?:over|with) ice', r'Shake the rest, except the \1, with ice'),
    (r'\bShake (?:the )?remaining ingredients (?:over|with) ice', 'Shake the rest with ice'),
    (r'\b(Stir) over ice\b(?! until)', r'\1 with ice until chilled'),
    # flash blend
    (r'\bFlash-blend', 'Flash blend'), (r'\bFlash blend all (?:the |main )*ingredients\b(?! \(| except)', 'Flash blend'),
    # split "..., then strain ..." and "... and strain ..." into two sentences
    (r'(?<=[a-z)])(?<!ouble)(?<!Fine),? (?:and )?(?:then )?(double[- ]strain|fine[- ]strain|strain) ((?:in)?to |over )', lambda m: f". {m[1].capitalize().replace('-', ' ')} {m[2]}"),
    (r'(?<=[a-z)]),? (?:and )?(?:then )?open pour (?=in)', '. Open pour '),
    (r'\bDouble-strain', 'Double strain'), (r'\bFine[- ]strain', 'Double strain'),
    # serving ice
    (r'\b(?:over|with) (?:one|1|a) (?:very )?large (?:ice )?cube\b', 'over a large ice cube'), (r'\bover large cube\b', 'over a large ice cube'),
    (r'\bover (?:a|the) 2 inch (?:ice )?cube', 'over a large ice cube'),
    (r'\bfilled with (crushed|pebble|cracked|shaved) ice', r'over \1 ice'), (r'\bfilled with ice(?: cubes)?\b', 'over cracked ice'),
    (r'\b((?:rocks|highball|collins|fizz|pilsner|tumbler)(?: glass)?) over (?:fresh )?ice\b', r'\1 over cracked ice'),
    (r'\bStrain over fresh ice', 'Strain into a rocks glass over cracked ice'), (r'\binto (?:an )?ice-filled (Collins )?glass', r'into a \1glass over cracked ice'),
    (r'\bFill (a|the) (highball|rocks|double rocks|collins|fizz|pilsner|mai tai)( glass)? with (?:1¼ inch )?(?:ice cubes|ice)\b', r'Fill \1 \2 glass with cracked ice'),
    (r'\bFill the glass with (?:1¼ inch )?(?:ice cubes|ice)\b(?! and stir)', 'Fill the glass with cracked ice'),
    (r'\b(?:Add|Put) (?:three )?1¼ inch ice cubes to the (?:shaker|tin)(?: with the liquid ingredients)?\. ', ''),
    (r'\bwith 1¼ inch ice cubes', 'with ice cubes'), (r'\ba 2 inch ice cube', 'a large ice cube'),
    (r'\badditional crushed ice', 'more crushed ice'), (r'\bcrushed or cracked ice', 'cracked ice'), (r'\bcracked or crushed ice', 'cracked ice'),
    (r'\bcrushed or pebble ice|\bpebble or crushed ice', 'crushed ice'), (r'\bpebble ice', 'crushed ice'),
    # chilled stemware
    (r'\binto (?:a |an |the )?(?:chilled )?(coupe(?: or Nick & Nora)?|Nick & Nora(?: or coupe)?|martini(?= glass)|port(?= glass))( glass)?\b(?! rimmed| over)',
     lambda m: 'into a chilled ' + (m[1].lower() if 'ora' not in m[1].lower() else 'Nick & Nora') + (
         ' glass' if m[1].lower() in ('martini', 'port') else '')),
    # twists
    (rf'(?:Squeeze|Express)(?: the oils (?:from|of))? (?:the |a )?{_TWIST} (?:twist|peel) (?:over|on)(?: the)? (?:drink|cocktail|glass|surface|top)(?: of the drink)?,?(?: and| then)+ discard(?: it| the twist)?', r'Express the \1 twist over the drink and discard'),
    (rf'(?:Squeeze|Express)(?: the)? oils (?:from|of) the {_TWIST} twist over the (?:drink|cocktail|glass|top of the drink)', r'Express the \1 twist over the drink'),
    (rf'(?:Squeeze|Express) (?:the |an? )?{_TWIST} twist (?:over the (?:drink|cocktail|glass)|on top)', r'Express the \1 twist over the drink'),
    (rf'Express (?:the |an? )?{_TWIST} twist and discard', r'Express the \1 twist over the drink and discard'),
    (rf'Express (?:the |an? )?{_TWIST} (?:twist|peel) and garnish(?: with it)?', r'Express the \1 twist over the drink and drop it in'),
    (rf'Express the {_TWIST} twist over the drink and(?: then)? (?:drop it into the (?:glass|drink)|garnish with it|insert it in the cocktail|place (?:it|the twist) (?:in|into) the (?:drink|glass)|lay it in)\b', r'Express the \1 twist over the drink and drop it in'),
    (r'Rub the twist on the rim of the glass and drop it into the glass,? leaving the flesh side up', 'Rub it on the rim and drop it in'),
    (rf'Express the {_TWIST} twist over the drink\. Rub it on the rim', r'Express the \1 twist over the drink, rub it on the rim'),
    # topping, rinsing, garnish
    (r'\bTop with (?:the )?(champagne|club soda|soda water)', lambda m: 'Top with ' + {'soda water': 'club soda', 'champagne': 'champagne'}.get(m[1].lower(), m[1].lower())),
    (r'\bRinse a (?:chilled )?(coupe|Nick & Nora|rocks|double rocks|martini)( glass)? with (?:the )?(.+?) and (?:dump|discard(?: the excess)?)(?=\.)', r'Rinse a \1\2 with \3 and discard'),
    (r'\binto the rinsed glass', 'into the glass'),
    (r'\bmint plouche', 'mint bouquet'), (r'\bUsing an atomizer rinse a (?:chilled )?(coupe|.*? glass) with six sprays of (.*?)(?=\.)', r'Spray a chilled \1 six times with \2'),
    (r'\bRinse a (coupe|.*? glass) with six sprays of (.*?) from an atomizer', r'Spray a chilled \1 six times with \2'),
    (r'\bin the center of the ice and serve', 'and serve'), (r'\bserve with a straw', 'serve with a straw'),
    (r'\bAdd the bitters and swizzle them into the top of the drink', 'Swizzle the bitters into the top of the drink'),
    (r'\bcocktail shaker\b', 'shaker'), (r'\bcocktail tin\b', 'shaker'),
    (r'\bstrain into glass\b', 'Strain into the glass'), (r'\bshake again with ice', 'shake with ice'),
]]


def steps(text):
    text = plain((text or '').replace('\n', ' '))
    text = re.sub(r'\s*\ufffd\s*(?=[a-z])', ' and ', text)
    text = re.sub(r'\b([Dd])emerara(?! rum| or| dry)\b', lambda m: 'turbinado' if m[1] == 'd' else 'Turbinado', text)
    text = re.sub(r'ingredients except the egg white in a (cocktail tin|shaker)(?:,? then|\.|,)? add the egg white to the tin', r'ingredients in a \1', text, flags=re.I)
    text = re.sub(r'(\d|[¼½¾])\s*-\s*inch\b', r'\1 inch', text)
    text = re.sub(r'\b((?:[Ii]n|[Cc]ombine)[^.,]*(?:cocktail tin|mixing glass|shaker)), (?=combine all)', r'\1 ', text)
    text = re.sub(r'\b(ice cubes|ice|cubes|tin|it),? cover(?: the tin)?,? (again,? )?and (shake|whip)', r'\1. Cover \2and \3', text)
    text = re.sub(r'\b(In a (?:small |large )?(?:shaker|cocktail tin|mixing glass|(?:double )?rocks glass|small saucepan|pitcher)) (?=[a-z]+ )', r'\1, ', text)
    # The import dropped commas: "Fill the tin with ice cover and shake."
    text = re.sub(r'\b(ice cubes|ice|cubes|tin|it) cover( again)? and (shake|whip|dry shake)', r'\1. Cover\2 and \3', text)
    text = re.sub(r'\bice cover(?: the tin)? and', 'ice. Cover and', text)
    parts = [s for s in re.split(r'(?<=[.!?])\s+', _glass_words(text)) if s]
    text = ' '.join(_join_tin_steps(parts))
    for _ in range(3):
        before = text
        for pattern, new in _STEP_RULES:
            text = pattern.sub(new, text)
        text = re.sub(r"((?:, |\band |\bor |\bcools, ))(Shake|Top|Flash|Strain|Double strain|Dry shake|Stir|Garnish)\b(?= with| into| over| blend| on)", lambda m: m[1] + m[2].lower(), text)
        text = re.sub(r'\s+', ' ', text).strip()
        if text == before:
            break
    text = re.sub(r'\s+([.,])', r'\1', text)
    text = re.sub(r'\.{2,}', '.', text)
    text = re.sub(r'(^|(?<=[.!?] ))([a-z])', lambda m: m[1] + m[2].upper(), text)
    if text and text[-1] not in '.!?)"”':
        text += '.'
    return text


# ── Ingredients ──────────────────────────────────────────────────────────────

def key(text):
    """Accents, case, hyphens and curly quotes don't make a different ingredient."""
    text = unicodedata.normalize('NFKD', plain(text).lower())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', re.sub(r"[-–.,()']", ' ', text)).strip()


# One spelling each. "name <- other names"; "other name = note" also moves a brand to the note.
_MERGES = """
Cinnamon Syrup <- Cinnamon Bark Syrup | Ceylon Cinnamon Syrup | Cassia Cinnamon Syrup
Honey Syrup <- Acacia Honey Syrup
Cane Syrup <- Cane Sugar Syrup
Turbinado Syrup <- Demerara Syrup | Demerara Simple Syrup | Turbinado Simple Syrup | Rich Demerara Syrup = rich (2:1) | Rich Turbinado Syrup = rich (2:1)
Turbinado Sugar <- Demerara Sugar
Turbinado Sugar Cube <- Demerara Sugar Cube | Demerara Sugar Cubes | Turbinado Sugar Cubes
Espresso-Infused Turbinado Syrup <- Espresso-Infused Demerara Syrup
Sugar Cube <- White Sugar Cube = white | White Sugar Cubes = white | Sugar Cubes
Agave Syrup <- Agave Nectar = undiluted nectar
Maple Syrup <- Grade A Maple Syrup = Grade A | Grade B Maple Syrup = Grade B
Passion Fruit Syrup <- Passionfruit Syrup
Pineapple Gum Syrup <- Pineapple Gomme | Pineapple Gomme Syrup
Saline Solution <- Saline | Saline Solution (20%) = 20% | 20% Saline Solution = 20%
Lemon Juice <- Fresh Lemon Juice
Lime Juice <- Fresh Lime Juice
Club Soda <- Soda Water | Seltzer Water | Seltzer | Seagram's Club Soda = Seagram's
Tonic Water <- Fever Tree Tonic Water = Fever-Tree
Ginger Ale <- Fever Tree Ginger Ale = Fever-Tree
Champagne <- Dry Champagne | Duc de Romet Champagne = Duc de Romet
Allspice Dram <- St. Elizabeth Allspice Dram = St. Elizabeth | St. Elizabeth's Allspice Dram = St. Elizabeth
Amaro Averna <- Averna
Amaro CioCiaro <- Amaro Ciociaro | Paolucci Amaro Ciociaro = Paolucci
Amaro Nardini <- Nardini Amaro
Amaro Dell'Erborista <- Dell'Erborista Amaro
Amaro Ramazzotti <- Ramazzotti | Ramazzotti Amaro
Cherry Heering <- Coons Cherry Heering
Bénédictine <- Bénédictine D.O.M.
Batavia Arrack <- Batavia Arrak
Génépi <- Génépy | Dolin Genepy des Alpes Liqueur = Dolin
Maraschino Liqueur <- Maraschino | Luxardo Maraschino Liqueur = Luxardo
Crème Yvette <- Creme Yvette, Plus More for Topping the Drink = plus more to top
White Crème de Cacao <- Marie Brizard White Crème de Cacao = Marie Brizard
Peach Liqueur <- Massenez Crème de Pêche = Massenez | Massenez Crème de Píche = Massenez
Tiki Bitters <- Bittermens 'Elemakule Tiki Bitters = Bittermens 'Elemakule
Islay Scotch <- Islay Single Malt Scotch
Lime Twist <- Lime Twists
Aged St. Lucia Rum <- Aged Saint Lucia Rum
Chili Bitters <- Chile Bitters
Walnut Liqueur <- Nux Alpina Walnut Liqueur = Nux Alpina
Pamplemousse Liqueur <- Combier Pamplemousse Rose Liqueur = Combier
Swedish Punsch <- Kronan Swedish Punsch = Kronan
Amaretto <- Lazzaroni Amaretto = Lazzaroni
Suze <- Suze Saveur D'Autrefois Liqueur
Salers Gentiane <- Salers Gentien Aperitif
St-Germain <- St Germain | St. Germain
Chinola Passion Fruit Liqueur <- Chinola Passion Fruit
Cream of Coconut <- Coco Lopez = Coco López
Verjus Blanc <- Fusion Verjus Blanc = Fusion | Fusion Verjus Blanc Juice = Fusion
Pineau des Charentes <- Pasquet Pineau des Charentes = Pasquet | Paul Marie Fils Pineau des Charentes = Paul-Marie & Fils
Punt e Mes <- Punt E Mes
Sweet Vermouth <- Antica Formula Vermouth = Carpano Antica | Carpano = Carpano Antica | Contratto Rosso Vermouth = Contratto
Blanc Vermouth <- Dolin de Chambery Blanc Vermouth = Dolin | Contratta Vermouth Bianco = Contratto | Contratto Vermouth Bianco = Contratto
Absinthe <- Pernod Absinthe = Pernod | St. George Absinthe = St. George
Gin <- Beefeater Gin = Beefeater | Tanqueray Gin = Tanqueray | Plymouth Gin = Plymouth | Dorothy Parker Gin = Dorothy Parker | Old Raj Gin = Old Raj | Anchor Genevieve Gin = Anchor Genevieve
Bourbon <- Bulleit Bourbon = Bulleit | Elijah Craig Bourbon = Elijah Craig 12-Year | Old Weller Antique 107 Bourbon = Old Weller Antique 107
Wheat Whiskey <- Bernheim Wheat Whiskey = Bernheim
Irish Whiskey <- Bushmills Irish Whiskey = Bushmills
Rye Whiskey <- 100-Proof Rye Whiskey = 100 proof
Japanese Whisky <- Japanese Whiskey | Suntory Hakashu 12-Year Whisky = Suntory Hakushu 12-Year
Islay Scotch <- Bowmore 12-Year Scotch = Bowmore 12-Year | Caol Ila 12-Year Scotch = Caol Ila 12-Year
Blended Scotch <- Chivas 12 Year Scotch = Chivas 12-Year
Calvados <- Busnel VSOP Calvados = Busnel VSOP | Christian Drouin Calvados Sélection = Christian Drouin Sélection
Cognac <- Courvoisier Cognac = Courvoisier | Guillon-Painturaud Cognac Grande Champagne VSOP = Guillon-Painturaud Grande Champagne VSOP
Brandy de Jerez <- Lustau Brandy de Jerez Solera Reserva = Lustau Solera Reserva
Pisco <- Caravedo Pisco = Caravedo | La Diablada Pisco = La Diablada | Waqar Pisco = Waqar
Blanco Tequila <- Tequila Blanco | Cabrito Blanco Tequila = Cabrito | Tequila Ocho Plata = Tequila Ocho Plata | Azul Blanco Tequila = Siembra Azul | El Tesoro Platinum Tequila = El Tesoro Platinum
Reposado Tequila <- Pueblo Viejo Reposado Tequila = Pueblo Viejo
Mezcal <- Los Amantes Joven Mezcal = Los Amantes Joven | Los Nahuales Mezcal = Los Nahuales
Sotol <- Por Siempre Sotol = Por Siempre
Cachaça <- Avuá Amburana Cachaça = Avuá Amburana
Amontillado Sherry <- Lustau Amontillado Sheery = Lustau
Cream Sherry <- East India Solera Sherry = Lustau East India Solera | India Solera Sherry = Lustau East India Solera
Madeira <- Sandeman Rainwater Madeira = Sandeman Rainwater | Blandy's 5-Year Malmsey Madeira = Blandy's 5-Year Malmsey
Ruby Port <- Sandeman Ruby Port = Sandeman
Aged Rum <- Flor de Caña 7-Year Rum = Flor de Caña 7-Year | El Dorado 12-Year Rum = El Dorado 12-Year | Mount Gay Eclipse Rum = Mount Gay Eclipse | Santa Teresa Rum = Santa Teresa 1796 | English Harbour Rum = English Harbour
Lightly Aged Rum <- Flor de Caña Extra-Dry White Rum = Flor de Caña Extra-Dry White | El Dorado 3-Year Rum = El Dorado 3-Year | Caña Brava Rum = Caña Brava
Aged Guyanese Rum <- Lemon Hart Original Rum = Lemon Hart Original
Overproof Rum <- Lemon Hart 151 Rum = Lemon Hart 151
Unaged Jamaican Overproof Rum <- Unaged Overproof Jamaican Rum | Hampden Rum Fire = Hampden Rum Fire
Aged Rhum Agricole <- Saint James Rhum Vieux Agricole = Saint James Vieux | St. James Royal Ambre Rhum Agricole = Saint James Royal Ambré | Rhum Agricole Ambre = ambré
Rhum Agricole Blanc <- Neisson Rhum Agricole Blanc = Neisson
Pineapple Rum <- Plantation Pineapple Rum = Plantation
Pedro Ximénez Sherry <- Pedro Ximenez Sherry
Don's Remix <- Donn's Remix
Kalamansi Purée <- Boiron Kalamansi Puree = Boiron
Almond Milk <- Pacific Organic Unsweetened Almond Milk = Pacific Organic, unsweetened
Oat Milk <- Oatly Oatmilk = Oatly
Coconut Water <- Harmless Harvest Coconut Water or Fresh Coconut Water Do Not Used Pasteurized = Harmless Harvest or fresh, not pasteurized
Jasmine Green Tea <- In Pursuit of Tea Jasmine Pearl Green Tea = In Pursuit of Tea Jasmine Pearl
Egg <- Whole Egg
Mint Leaves <- Mint Leaf | 6 to 8 Mint Leaf
Lime Wedge <- Lime Wedges
Strawberry <- Medium Strawberry = medium
Blackberries <- Medium Blackberries = medium
Cardamom Pods <- Cardamom Pod
Kaffir Lime Leaf <- Fresh Kaffir Lime Leaf = fresh | Small Fresh Kaffir Lime Leaf = small, fresh
Curry Leaf <- Fresh Curry Leaf = fresh
Kosher Salt <- Pinch of Kosher Salt | Small Pinch of Kosher Salt = small
Water <- Chilled Water = chilled
"""
_CANON = {}
for _line in _MERGES.strip().splitlines():
    _name, _others = _line.split(' <- ')
    _CANON[key(_name)] = (_name, '')
    for _o in _others.split(' | '):
        _o, _, _note = _o.partition(' = ')
        _CANON[key(_o)] = (_name, _note)
for _name in ('Angostura Bitters', "Peychaud's Bitters", 'Orange Bitters', 'Mole Bitters', 'Chili Bitters', 'Cachaça', 'Crème de Cacao',
              'Crème de Banane', 'Crème de Cassis', 'Crème de Menthe', 'Crème de Violette', 'Crème de Noyaux', 'White Crème de Menthe',
              'Sparkling Rosé', 'Lillet Rosé', 'IPA', 'Green Flash IPA', 'Yellow Chartreuse V.E.P.', 'Green Chartreuse V.E.P.',
              'Dry Curaçao', 'Orange Curaçao', 'Curaçao', 'Créole Shrubb', "Donn's Mix #1", "Donn's Spices #2", 'Avocado Oil-Washed Tequila'):
    _CANON.setdefault(key(_name), (_name, ''))


def _title(name):
    words = _fix_caps(name).split(' ')
    out = []
    for i, w in enumerate(words):
        if i and w.lower() in _SMALL:
            out.append(w.lower())
        elif w[:1].islower():
            out.append('-'.join(p[:1].upper() + p[1:] if p not in _SMALL else p for p in w.split('-')))
        else:
            out.append(w)
    text = ' '.join(out)
    for a, b in ((r'\bPassionfruit\b', 'Passion Fruit'), (r'\bJalapeno\b', 'Jalapeño'), (r'\bPuree\b', 'Purée'), (r'\bCreme\b', 'Crème'),
                 (r'\bIpa\b', 'IPA'), (r'\bGrapfruit\b', 'Grapefruit'), (r'\bLacto-strawberry\b', 'Lacto-Strawberry'), (r'\bNavy-strength\b', 'Navy-Strength'), (r'\bNavy-style\b', 'Navy-Style'), (r'\bVsop\b', 'VSOP'), (r'\bCana\b(?= )', 'Caña'), (r'\bPunt E Mes\b', 'Punt e Mes'), (r'\bCachaca\b', 'Cachaça')):
        text = re.sub(a, b, text)
    return text


def note(text):
    text = plain(text)
    text = re.sub(r"\bSt\. Elizabeth's\b", 'St. Elizabeth', text)
    text = re.sub(r'\bFlor de Cana\b', 'Flor de Caña', text)
    text = re.sub(r"\bBittermens Elemakule\b", "Bittermens 'Elemakule", text)
    # "1:1 coconut water" stays; "0.5 oz" becomes "½ oz".
    return re.sub(r'(?<![\d.])(\d*\.\d+|\d+ \d/\d|\d/\d)(?= ?(?:oz|ounce|tsp|barspoon))', lambda m: amount(m[1]), text)


def ingredient(row):
    row = dict(row)
    name, extra = plain(row.get('name')), ''
    have = plain(str(row.get('amount') if row.get('amount') is not None else ''))
    m = re.match(r'(?:(\d+(?:\.\d+)?|\d*[¼½¾]) )?(ounces?|teaspoons?|dash(?:es)?|drops?) (?!of\b)(\S.*)', name, re.I)
    if m and (m[1] or m[2].lower().startswith('dash')):     # "¾ ounce Campari", "Dash Angostura Bitters"
        name = m[3]
        row['amount'] = have = have or m[1] or '1'
        row['unit'] = plain(row.get('unit')) or m[2]
    name = re.sub(r"^House (Orange Bitters|Peychaud's Bitters)$", r'\1', _title(name))
    if key(name) in _CANON:
        name, extra = _CANON[key(name)]
    row['name'] = name
    text = note(row.get('notes'))
    if name.endswith('Juice') and text.lower() == 'fresh':
        text = ''
    if extra and key(extra) not in key(text):
        text = f'{extra}, {text}' if text else extra
    row['notes'] = text
    row['amount'] = amount(have)
    row['unit'] = unit(row.get('unit') or '', row['amount'])
    return row


# ── Garnish ──────────────────────────────────────────────────────────────────

_PROPER = re.compile(r"\b(angostura|peychaud's|thai|kaffir|fuji|granny smith|anjou|bartlett|underberg|dok|laphroaig|maldon|tellicherry|"
                     r"fee brothers|clear creek|douglas fir|scotch|islay|saturn|pedro|tristar)\b", re.I)


def garnish(text):
    text = _fix_caps(plain(text)).strip(' .')
    text = re.sub(r"^'", '', text)
    text = re.sub(r'\(?\bsee this page\)?|\bthis page\b', '', text, flags=re.I)
    text = re.sub(r'\bwht\b', 'wheel', text)
    text = re.sub(r'\bpassionfruit\b', 'passion fruit', re.sub(r'\bsoda water\b', 'club soda', text, flags=re.I), flags=re.I)
    text = re.sub(r'\bhouse (?=Peychaud)', '', text, flags=re.I)
    text = re.sub(r'\b(?:freshly )?grated (?=nutmeg)|^freshly (?=grated)', 'grated ', text, flags=re.I).replace('grated grated', 'grated')
    text = re.sub(r'^none(?:,? or (?:a )?(.*)|\b.*)?$', lambda m: f'{m[1]} (optional)' if m[1] else '', text, flags=re.I)
    text = text.lower()
    text = re.sub(r"(?<=[a-z])(,)? ?\bplouche", r'\1 bouquet', text)
    text = re.sub(r'\bplouche', 'bouquet', text)
    text = re.sub(r'(^|, | and |, and )(?:1|one) (?!or\b|of\b)', r'\1', text)
    text = re.sub(r'(^|, | and )(\d*\.\d+)', lambda m: m[1] + amount(m[2]), text)
    text = re.sub(r'\b(lemon|orange|grapefruit|lime) peel\b', r'\1 twist', text)
    text = re.sub(r'^(?:freshly )?grated nutmeg$|^nutmeg$', 'grated nutmeg', text)
    text = re.sub(r'^lime zest$|^grated lime zest$', 'grated lime zest', text)
    text = re.sub(r'^dash (?=angostura)', '1 dash ', text)
    text = _PROPER.sub(lambda m: m[1].upper() if m[1] == 'dok' else ' '.join(w[:1].upper() + w[1:] for w in m[1].split(' ')), text)
    text = re.sub(r'\s+', ' ', re.sub(r'\s+([,.])', r'\1', text)).strip(' ,')
    return text[:1].upper() + text[1:]


# ── Tags ─────────────────────────────────────────────────────────────────────

_TAG = {'whisky': 'whiskey', 'apple-brandy': 'apple brandy', 'egg-white': 'egg white', 'equal-parts': 'equal parts', 'split-base': 'split base',
        'passionfruit': 'passion fruit', 'rhum-agricole': 'agricole', 'spice': 'spiced', 'minty': 'mint', 'cream': 'creamy',
        'flash-blend': 'flash-blended', 'flash-blender': 'flash-blended', 'low-abv-ish': 'low-abv', 'session': 'low-abv', 'light': 'low-abv',
        'swedish-punsch': 'swedish punsch', 'multi-rum': 'split base', 'multi-spirit': 'split base', 'new-orleans': 'new orleans',
        'old fashioned riff': 'old fashioned', 'mai-tai': 'mai tai', 'serves-two': 'serves two', 'corpse-reviver-riff': 'corpse reviver',
        'infusion': 'house infusion', 'curaçao': 'curacao'}
_METHOD_TAGS = {'shaken', 'stirred', 'built', 'blended', 'flash-blended', 'batched'}
_KEEP_TAGS = {'non-alcoholic'}      # the Mood page's booze-free word depends on it


def tags(items, ingredients):
    names = ' '.join(key(g.get('name')) for g in ingredients)
    out = []
    for t in items or []:
        t = plain(t).lower()
        t = _TAG.get(t, t)
        if t.endswith('-riff'):
            t = t[:-5].replace('-', ' ')
        if not t or t in _METHOD_TAGS or (t not in _KEEP_TAGS and re.search(rf'\b{re.escape(key(t))}\b', names)):
            continue
        if t not in out:
            out.append(t)
    return out


# ── A whole recipe ───────────────────────────────────────────────────────────

def creator(text):
    """A place is one credit: "The Port of Call, Mystic, CT" -> "The Port of Call (Mystic, CT)".
    Commas outside brackets separate people, so it used to be filed under three names."""
    return re.sub(r'^([^(),]+), ([^(),]+, [A-Z]{2})$', r'\1 (\2)', plain(text))


def recipe(data, keep_steps=False):
    """keep_steps leaves the instructions exactly as they are (Ian's own rewrites)."""
    data = dict(data)
    data['name'] = cocktail_name(data.get('name'))
    data['ingredients'] = [ingredient(g) for g in data.get('ingredients') or []]
    if not keep_steps:
        data['instructions'] = steps(data.get('instructions'))
    text = data.get('instructions') or ''
    data['method'] = method(data.get('method'), text)
    low = text.lower()
    if data['method'] == 'Stirred' and re.search(r'\bshak', low) and not re.search(r'\bstir', low):
        data['method'] = 'Shaken'
    elif data['method'] == 'Shaken' and re.search(r'\bstir\b.*\bstrain', low) and not re.search(r'\bshak', low):
        data['method'] = 'Stirred'
    name, about = glass(data.get('glass'))
    data['glass'] = name or glass_from_steps(text)
    into = re.findall(r'\binto (?:a|an|the) (?:chilled )?(double rocks|fizz) glass', low)
    if into and not keep_steps:                 # the steps name the exact glass
        data['glass'] = {('Rocks', 'double rocks'): 'Double Rocks', ('Highball', 'fizz'): 'Fizz'}.get((data['glass'], into[-1]), data['glass'])
    if about and about not in (data.get('notes') or ''):
        data['notes'] = f"{plain_end(data.get('notes'))}{about}"
    data['garnish'] = garnish(data.get('garnish'))
    if data.get('creator'):
        data['creator'] = creator(data['creator'])
    if (data.get('category') or '').islower():
        data['category'] = data['category'].title()
    data['tags'] = tags(data.get('tags'), data['ingredients'])
    return data


def plain_end(text):
    text = (text or '').strip()
    return '' if not text else text + (' ' if text[-1] in '.!?' else '. ')


def glass_from_steps(text):
    for name, pattern in (('Nick & Nora', r'nick & nora'), ('Double Rocks', r'double rocks'), ('Rocks', r'rocks glass'), ('Highball', r'highball'),
                          ('Pilsner', r'pilsner'), ('Collins', r'collins'), ('Flute', r'flute'), ('Fizz', r'fizz glass'), ('Martini', r'martini'),
                          ('Julep Tin', r'julep tin'), ('Tiki Mug', r'tiki mug'), ('Coconut Mug', r'coconut mug'), ('Punch Bowl', r'punch bowl'),
                          ('Snifter', r'snifter'), ('Port', r'port glass'), ('Wine', r'wine glass'), ('Coupe', r'coupe')):
        if re.search(pattern, text, re.I):
            return name
    return ''


# ── Tasting notes on bottles ─────────────────────────────────────────────────

_NOTE_WORDS = {'esters': 'ester', 'peaches': 'peach', 'figs': 'fig', 'dried figs': 'dried figs', 'litchi': 'lychee', 'flowery': 'floral',
               'minty': 'mint', 'tobacco leaf': 'tobacco', 'red fruit': 'red fruits', 'creme brulee': 'crème brûlée', 'demarara sugar': 'demerara sugar',
               'tropical fruit': 'tropical fruits', 'green peppers': 'green pepper', 'mushrooms': 'mushroom', 'grapes': 'grape', 'pastries': 'pastry',
               'dates': 'date', 'biscuits': 'biscuit', 'currants': 'currant', 'peppercorn': 'black pepper'}
# Flavor word -> the shelf page's tag for it, where the two differ.
_WORD_TAG = {'tropical fruits': 'tropical-fruit', 'brine': 'briny', 'grass': 'grassy', 'solvents': 'solvent', 'spicy': 'spicy-heat',
             'heavy spice': 'spicy-heat', 'spice': 'baking-spices', 'peppery': 'black-pepper', 'peat': 'peaty', 'green fruits': 'green-fruit', 'dried figs': 'fig',
             'dried dates': 'date', 'candied fruits': 'candied-fruit', 'berries': 'berry', 'salty': 'briny', 'nail polish': 'nail-polish',
             'cherry cough syrup': 'medicinal', 'cough syrup': 'medicinal', 'peppermint': 'mint', 'spearmint': 'mint', 'leathery': 'leather'}
_NOT_FLAVORS = {'', 'alcoholic', 'alcohol', 'intense', 'dry', 'round', 'short', 'medium', 'short to medium', 'light', 'sharp', 'astringent', 'hot',
                'full bodied', 'mild', 'warm', 'velvety', 'strong', 'delicious', 'complex', 'bright', 'juicy', 'oily', 'pungent', 'dark', 'long',
                'cocktails', 'value', 'values', 'not great', 'not too great', 'sweeter', 'savory', 'rotten', 'musty', 'after rain'}
_TAG_MERGE = {'esters': 'ester', 'peaches': 'peach', 'figs': 'fig', 'litchi': 'lychee', 'flowery': 'floral', 'minty': 'mint',
              'tobacco-leaf': 'tobacco', 'red-fruit': 'red-fruits', 'creme-brulee': 'crème-brûlée', 'peppery': 'black-pepper'}
DROPPED_TAGS = {'cocktails', 'value', 'values'}


def note_words(text):
    """The words of a note written as a list, or None when it is written as sentences."""
    text = plain(text)
    items = [x.strip(' .') for x in text.split(',')]
    if not text or re.search(r'[.;!?](?=\s)', text) or any(len(x.split()) > 3 for x in items):
        return None
    return items


def note_text(text):
    """Same words, one spelling. Sentences are left exactly as written."""
    items = note_words(text)
    if items is None:
        return text
    fixed = [_NOTE_WORDS.get(x.lower(), x) for x in items if x]
    return ', '.join(x[:1].upper() + x[1:].lower() if x.lower() == x or x.istitle() or x[1:].islower() else x[:1].upper() + x[1:] for x in fixed)


def shelf_tag(word):
    """The shelf page's tag for one flavor word, or '' for a word such as "dry" that isn't a flavor."""
    w = plain(str(word)).lower()
    w = _NOTE_WORDS.get(w, w)
    if w in _NOT_FLAVORS:
        return ''
    tag = _WORD_TAG.get(w, w.replace(' ', '-'))
    return _TAG_MERGE.get(tag, tag)


def bottle_tags(current, notes, known):
    """Tags from the written notes when all of them are lists; otherwise the current tags, merged.

    known is the set of words in static/flavor-tree.json.
    """
    written = [n for n in notes if plain(n)]
    lists = [note_words(n) for n in written]
    if written and None not in lists:
        out = []
        for word in (w for items in lists for w in items):
            w = word.lower()
            w = _NOTE_WORDS.get(w, w)
            if w in _NOT_FLAVORS or (w not in known and w not in _WORD_TAG):
                continue
            out.append(_WORD_TAG.get(w, w.replace(' ', '-')))
        if len(set(out)) >= 2:
            return sorted(set(out))
    return sorted({_TAG_MERGE.get(t, t) for t in (plain(x).lower().replace(' ', '-') for x in current) if t and t not in DROPPED_TAGS})
