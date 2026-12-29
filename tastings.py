"""Tastings, bottle rankings, and bottles Ian has tried but doesn't own.

- A tasting is one sitting with one bottle: sliders and flavors for nose, palate and finish,
  a verdict, a comment and a place. Any number per bottle.
- Each spirit category has ONE order (`rankings`). Lists such as "Jamaican Rum" are views of
  that order, so a match-up counts in every list that holds both bottles.
- `tried_bottles` holds bottles that are not on the shelf. They stay out of bar_inventory.csv
  because every row there counts toward Can Make.
"""
import json
import re
import sqlite3
from datetime import datetime

import db as _db
import house_style

VERDICTS = ('love', 'like', 'okay', 'dislike')
STAGES   = ('nose', 'palate', 'finish')

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tastings (
    id          TEXT PRIMARY KEY,
    bottle_name TEXT NOT NULL,
    tasted_on   TEXT NOT NULL,
    place       TEXT NOT NULL DEFAULT '',
    verdict     TEXT NOT NULL DEFAULT '',
    comment     TEXT NOT NULL DEFAULT '',
    stages      TEXT NOT NULL DEFAULT '[]',
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tried_bottles (
    name       TEXT PRIMARY KEY COLLATE NOCASE,
    data       TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rankings (
    bottle_name TEXT PRIMARY KEY,
    category    TEXT NOT NULL,
    position    INTEGER NOT NULL,
    verdict     TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL
);
"""


def _now():
    return datetime.now().strftime('%Y-%m-%dT%H:%M:%S')


# ── Lists that fill themselves ────────────────────────────────────────────────
# list id → does this bottle belong? Lists not named here hold what Ian puts in them.

def _field(field, pattern):
    rx = re.compile(pattern, re.I)
    return lambda b: bool(rx.search(b.get(field) or ''))


def _abv(b):
    m = re.search(r'[\d.]+', b.get('ABV') or '')
    return float(m.group()) if m else 0


def _rum(test):
    return lambda b: b.get('Category') == 'Rum' and test(b)


RULES = {
    'jamaican-rum':            _rum(_field('Country', 'Jamaica')),
    'mexican-rum':             _rum(_field('Country', 'Mexico')),
    'barbados-rum':            _rum(_field('Country', 'Barbados')),
    'guyana-rum':              _rum(_field('Country', 'Guyana')),
    'clairin-and-haitian-rum': _rum(_field('Country', 'Haiti')),
    'worthy-park-rum':         _rum(lambda b: 'worthy park' in (b.get('Name', '') + b.get('Producer', '')).lower()),
    'rhum-agricole':           _rum(_field('Style', 'agricole')),
    'cacha-a':                 _rum(_field('Style', 'cacha')),
    'unaged-rum':              _rum(lambda b: 'unaged' in (b.get('Style', '') + b.get('Age', '')).lower()),
    'aged-rum':                _rum(_field('Style', r'\baged')),
    'overproof-rum':           _rum(lambda b: _abv(b) >= 57),
    'rye-whiskey':             _field('Style', r'\brye\b'),
    'bourbon':                 _field('Style', 'bourbon'),
    'wheated-bourbon':         _field('Style', 'wheated bourbon'),
    'mezcal':                  _field('Style', 'mezcal'),
}


# ── The shelf's flavor tags, in the words the tasting screens use ─────────────

_TAG_WORDS = {
    'spicy-heat': 'spicy', 'tropical-fruit': 'tropical fruits', 'solvent': 'solvents', 'berry': 'berries',
    'briny': 'brine', 'grassy': 'grass', 'green-fruit': 'green fruits', 'date': 'dried dates', 'fig': 'dried figs',
    'peaty': 'peat', 'candied-fruit': 'candied fruits', 'tobacco-leaf': 'tobacco', 'lime-zest': 'lime peel',
    'esters': 'ester', 'pepper': 'black pepper', 'biscuits': 'biscuit',
}
_NOT_TAGS = {'cocktails', 'value', 'values'}       # left behind by an old bug


def tag_words(tags):
    words = (_TAG_WORDS.get(t, t.replace('-', ' ')) for t in tags if t and t not in _NOT_TAGS)
    return list(dict.fromkeys(words))


def add_shelf_tags(name, words):
    """Add flavors picked in a tasting to a shelf bottle's tags. Never takes one away."""
    now = _db.get_bottle_note(name)['flavor_tags']
    new = [t for t in dict.fromkeys(house_style.shelf_tag(w) for w in words) if t and t not in now]
    if new:
        with _db._connect() as conn:       # leaves updated_at alone: it dates the written notes
            row = conn.execute("UPDATE bottle_notes SET flavor_tags=? WHERE bottle_name=?",
                               (json.dumps(now + new, ensure_ascii=False), name)).rowcount
            conn.commit()
        if not row:
            _db.set_bottle_note(name, flavor_tags=new)
    return tag_words(now + new)


def flavors_of(name):
    return [f for t in everything() if t['b'] == name for x in t['x'] for f in x['f']]


# ── Set-up ────────────────────────────────────────────────────────────────────

def init(shelf):
    """Create the tables and, once, carry the old ELO order over. The old tables are kept."""
    with _db._connect() as conn:
        conn.executescript(_SCHEMA)
    if not _db.get_setting('rankings_seeded'):
        _backup()
        _seed(shelf)
        _db.set_setting('rankings_seeded', _now())
    if not _db.get_setting('tasting_tags_added'):       # tastings saved before their flavors became shelf tags
        for b in shelf:
            add_shelf_tags(b['Name'], flavors_of(b['Name']))
        _db.set_setting('tasting_tags_added', _now())


def _backup():
    """Copy the whole database before the first start with the new rankings. Git ignores the copy."""
    target = _db.DB_PATH.with_name(f'lloid-backup-{datetime.now():%Y%m%d-%H%M%S}-before-rankings.db')
    with _db._connect() as conn:
        copy = sqlite3.connect(str(target))
        conn.backup(copy)
        copy.close()


def _seed(shelf):
    cats = {b['Name']: b.get('Category', '') for b in shelf}
    with _db._connect() as conn:
        rows = conn.execute("""
            SELECT m.bottle_name AS name, m.tier, l.category, l.is_default
            FROM league_members m JOIN leagues l ON l.id = m.league_id
            ORDER BY l.is_default DESC, m.elo_score DESC, m.match_count DESC, m.bottle_name
        """).fetchall()
        # A bottle's own category list decides its place; other lists only add bottles it misses.
        own    = [r for r in rows if r['is_default'] and r['category'] == cats.get(r['name'], r['category'])]
        others = [r for r in rows if r not in own]
        order, seen = {}, set()
        for r in own + others:
            cat = cats.get(r['name']) or r['category']
            if not cat or r['name'] in seen:
                continue
            seen.add(r['name'])
            order.setdefault(cat, []).append(r)
            if r['name'] not in cats:          # ranked once, since taken off the shelf
                conn.execute("INSERT OR IGNORE INTO tried_bottles VALUES (?,?,?)",
                             (r['name'], json.dumps({'Category': cat}), _now()))
        for cat, members in order.items():
            conn.executemany("INSERT OR IGNORE INTO rankings VALUES (?,?,?,?,?)",
                             [(r['name'], cat, i, r['tier'] or '', _now()) for i, r in enumerate(members)])
        conn.commit()


# ── Bottles not on the shelf ──────────────────────────────────────────────────

def tried():
    with _db._connect() as conn:
        rows = conn.execute("SELECT name, data FROM tried_bottles").fetchall()
    return [{**json.loads(r['data']), 'Name': r['name']} for r in rows]


def get_tried(name):
    return next((b for b in tried() if b['Name'].lower() == name.lower()), None)


def save_tried(name, data):
    data = {k: v for k, v in data.items() if k != 'Name' and v}
    with _db._connect() as conn:
        conn.execute("INSERT INTO tried_bottles VALUES (?,?,?) "
                     "ON CONFLICT(name) DO UPDATE SET data=excluded.data",
                     (name, json.dumps(data, ensure_ascii=False), _now()))
        conn.commit()


def drop_tried(name):
    with _db._connect() as conn:
        conn.execute("DELETE FROM tried_bottles WHERE name=?", (name,))
        conn.commit()


def keep_if_known(row, known=False):
    """Called when a bottle leaves the shelf: what was tasted or ranked is still remembered."""
    name = row['Name']
    with _db._connect() as conn:
        known = known or any(conn.execute(f"SELECT 1 FROM {t} WHERE bottle_name=?", (name,)).fetchone()
                    for t in ('tastings', 'rankings'))
    if known:
        save_tried(name, row)
    return known


def rename(old, new, category=None):
    """Follow a rename or merge (`new` may already exist) and a change of category."""
    with _db._connect() as conn:
        conn.execute("UPDATE tastings SET bottle_name=? WHERE bottle_name=?", (new, old))
        if old != new:
            if conn.execute("SELECT 1 FROM rankings WHERE bottle_name=?", (new,)).fetchone():
                conn.execute("DELETE FROM rankings WHERE bottle_name=?", (old,))
            else:
                conn.execute("UPDATE rankings SET bottle_name=? WHERE bottle_name=?", (new, old))
        row = conn.execute("SELECT category, position FROM rankings WHERE bottle_name=?", (new,)).fetchone()
        if row and category and category != row['category']:
            # Same standing in the new spirit: a bottle halfway down stays halfway down.
            old_n = conn.execute("SELECT COUNT(*) FROM rankings WHERE category=?", (row['category'],)).fetchone()[0]
            names = _order(conn, category)
            names.insert(int((row['position'] + .5) / max(old_n, 1) * len(names) + .5), new)
            _write(conn, category, names)
        conn.commit()


# ── Tastings ──────────────────────────────────────────────────────────────────

def clean_stages(raw):
    """Keep only what the screens can produce: up to 5 sliders of 1 to 5, and short flavor words."""
    out = []
    for stage in (list(raw or []) + [{}, {}, {}])[:3]:
        sliders = {str(k)[:20]: v for k, v in (stage.get('s') or {}).items()
                   if type(v) is int and 1 <= v <= 5}
        flavors = [str(f).strip()[:40] for f in stage.get('f') or [] if str(f).strip()]
        out.append({'s': dict(list(sliders.items())[:5]), 'f': list(dict.fromkeys(flavors))[:40]})
    return out


def save(t):
    """Insert or replace. The phone makes the id, so a repeated save can't create a double."""
    with _db._connect() as conn:
        conn.execute("INSERT OR REPLACE INTO tastings VALUES (?,?,?,?,?,?,?,?)",
                     (t['id'], t['bottle'], t['date'], t['place'], t['verdict'], t['comment'],
                      json.dumps(t['stages'], ensure_ascii=False), _now()))
        if t['verdict']:
            conn.execute("UPDATE rankings SET verdict=? WHERE bottle_name=?", (t['verdict'], t['bottle']))
        conn.commit()


def delete(tasting_id):
    with _db._connect() as conn:
        n = conn.execute("DELETE FROM tastings WHERE id=?", (tasting_id,)).rowcount
        conn.commit()
    return n > 0


def everything():
    with _db._connect() as conn:
        rows = conn.execute("SELECT * FROM tastings ORDER BY tasted_on DESC, updated_at DESC").fetchall()
    return [{'id': r['id'], 'b': r['bottle_name'], 'd': r['tasted_on'], 'w': r['place'],
             'v': r['verdict'], 'c': r['comment'], 'x': json.loads(r['stages'])} for r in rows]


# ── Rankings ──────────────────────────────────────────────────────────────────

def _order(conn, category):
    return [r[0] for r in conn.execute(
        "SELECT bottle_name FROM rankings WHERE category=? ORDER BY position, bottle_name", (category,))]


def _write(conn, category, names):
    conn.executemany(
        "INSERT INTO rankings (bottle_name, category, position, updated_at) VALUES (?,?,?,?) "
        "ON CONFLICT(bottle_name) DO UPDATE SET category=excluded.category, position=excluded.position",
        [(n, category, i, _now()) for i, n in enumerate(names)])


def orders():
    """{category: [bottle names, best first]}"""
    out = {}
    with _db._connect() as conn:
        for r in conn.execute("SELECT category, bottle_name FROM rankings ORDER BY category, position, bottle_name"):
            out.setdefault(r['category'], []).append(r['bottle_name'])
    return out


def verdicts():
    with _db._connect() as conn:
        return {r[0]: r[1] for r in conn.execute("SELECT bottle_name, verdict FROM rankings WHERE verdict<>''")}


def place(category, name, before=None, verdict='', matches=()):
    """Put a bottle just above `before` (last if None) and log the match-ups that led there."""
    with _db._connect() as conn:
        names = [n for n in _order(conn, category) if n != name]
        names.insert(names.index(before) if before in names else len(names), name)
        _write(conn, category, names)
        if verdict:
            conn.execute("UPDATE rankings SET verdict=? WHERE bottle_name=?", (verdict, name))
        conn.executemany(
            "INSERT INTO elo_matches (league_id, bottle_a, bottle_b, winner, timestamp) VALUES (?,?,?,?,?)",
            [('cat-' + _db._league_slug(category), name, other, winner, _now()) for other, winner in matches])
        conn.commit()
    return names


def unrank(name):
    with _db._connect() as conn:
        n = conn.execute("DELETE FROM rankings WHERE bottle_name=?", (name,)).rowcount
        conn.commit()
    return n > 0


def lists(bottles):
    """The named lists: [{id, name, auto, members: [names]}]. Only ranked members have a place."""
    with _db._connect() as conn:
        rows = conn.execute("SELECT id, name FROM leagues WHERE is_default=0 ORDER BY name").fetchall()
        kept = {}
        for r in conn.execute("SELECT league_id, bottle_name FROM league_members"):
            kept.setdefault(r[0], []).append(r[1])
    out = []
    for r in rows:
        rule    = RULES.get(r['id'])
        members = [b['Name'] for b in bottles if rule(b)] if rule else []
        members += [n for n in kept.get(r['id'], []) if n not in members]
        out.append({'id': r['id'], 'name': r['name'], 'auto': bool(rule), 'members': members})
    return out


def set_list_member(list_id, name, on):
    with _db._connect() as conn:
        if on:
            conn.execute("INSERT OR IGNORE INTO league_members (league_id, bottle_name) VALUES (?,?)", (list_id, name))
        else:
            conn.execute("DELETE FROM league_members WHERE league_id=? AND bottle_name=?", (list_id, name))
        conn.commit()
