# Lloid — Claude Code Context

## What this is

Lloid is Ian's personal home bar management app. It runs on a Mac on the local network during weekend bar hours (Fri/Sat/Sun) and is accessed by guests on mobile. Stack: Python/Flask + SQLite + Jinja2, with Claude AI for the "Ask Lloid" feature.

## How to run

```bash
python app.py          # dev server on port 5001
make start / make stop # or via Makefile
make update            # on the Mac: get the latest main from GitHub and restart
./start_lloid.sh       # production start (used by cron)
```

The server is also scheduled via crontab:
- Friday 3–11 PM, Saturday 3–11 PM, Sunday 3–8 PM

Preview server config is in `.claude/launch.json` (port 5001).

Debug mode is off unless `LLOID_DEBUG=1`: the server listens on the whole network and Werkzeug's debugger can run code. `LLOID_MODEL` overrides the Claude model.

`use_reloader=False` is set intentionally — the Flask reloader causes semaphore leaks when the server is killed by the cron stop script.

## Architecture

```
app.py          Flask routes + all business logic
db.py           SQLite persistence layer
matching.py     What each ingredient or bottle *is*, and which kinds can stand in for each other
bottle_lookup.py Works out what a bottle is from a photo, barcode or name
tastings.py     Tastings, rankings, and bottles tried but not owned
flavors.py      Flavor words for the Mood page, worked out from ingredients, amounts and ABV
punches.py      Single and batch sizes for punches
reset_pin.py    Clears a forgotten host PIN (run on the Mac)
static/
  style.css     All styles (dark theme, CSS custom properties)
  flavor-groups.js  The shelf's flavor tags by group, with colors
  app.js        Client-side filtering, sorting, feedback, toasts
templates/      Jinja2 templates (base.html + one per page)
Data/
  bar_inventory.csv   Bottle identity fields (source of truth for shelf)
  cocktails.json      Shared recipe catalog (bootstraps/syncs DB)
  pantry.json         Pantry staples + specialty items
  lloid.db            SQLite DB (gitignored — personal data)
reorder_ingredients.py  One-shot script: reorder recipe ingredients by build tier
harmonize.py    Bulk-normalizes cocktails.json
tools/fix_bottle_details.py  Corrects, renames and merges bottles from a checked list, --list NAME.json (dry run unless --apply; has --undo). A new table that names bottles goes in its NAMED
tools/set_category.py    Moves one bottle to another category; its place in the rankings follows (dry run unless --apply)
house_style.py          How recipes, ingredients and tags are worded (pure functions). `save_recipe()` in app.py applies it to every saved recipe; save through that, not `_db.save_cocktail`
tools/fix_pantry.py     Corrects the pantry's recipe cards from pantry_fixes.json, with a backup and --undo. Never changes what is in stock
tools/fix_credits.py    Corrects creator, bar, town and year from credits.json, with a backup and --undo. Ian's own recipes only with --personal.
                        A creator reads "Person (Bar, City)" or "Bar (City, ST)"; commas outside the brackets separate people
tools/clean_recipes.py  Book corrections from clean_recipes.json, merges, then house wording everywhere (dry run unless --apply; has --undo).
                        Ian asked for personal recipes to be included; ones whose steps Ian rewrote keep those steps.
                        `tidy()` is the app's monthly run (/tidy): wording only, never corrections, and not before the first clean-up has run on that database
prune_history.py        Drops no-change rows from version history (report only unless --apply)
tests/test_app.py       `python -m pytest tests` (runs on a temporary copy of the data)
```

## Data model: CSV vs SQLite split

**`Data/bar_inventory.csv`** — bottle identity (the "what is this bottle" fields):
```
INVENTORY_FIELDS = ['Name', 'Category', 'Style', 'Country', 'Region', 'Age', 'ABV', 'Producer', 'Use']
```
`Country` = country of origin (e.g. "Jamaica"). `Region` = state/province (e.g. "Michigan"). These replaced the old single `Origin` field.

**SQLite `bottle_notes` table** — per-bottle annotations:
- `in_stock` (bool) — affects "Can Make" across the whole app
- `nose`, `palate`, `finish` (text) — tasting notes
- `flavor_tags` (JSON list of strings)
- `spirit_details` (JSON blob — see below)

**SQLite `cocktails` table** — recipes stored as JSON blobs:
- `is_local` (0 or 1) — see critical constraint below
- `data` column holds the full recipe JSON

The live app edits the tracked files in `Data/` (shelf, pantry, distilleries), so the Mac's copies are always ahead of GitHub. Never put a `Data/` change in a commit meant for the Mac: `make update` refuses a pull that would overwrite one. Change data through the app or a script instead. The repo is public, so never commit the database, its backups or `.env`.

## CRITICAL: Never modify is_local=1 recipes

Recipes with `is_local=1` are Ian's personal/customised versions. They are protected from automated changes. **Do not update them in any bulk script, sync, or automated fix** unless Ian explicitly says to include them for a specific task.

The one exception made so far: the ingredient reorder script (`reorder_ingredients.py`) was explicitly authorized by Ian to run on all recipes including personalized ones.

## spirit_details JSON schema

Stored in `bottle_notes.spirit_details`. Structure:
```json
{
  "fermentation_materials": ["molasses", "cane-juice"],  // rum only
  "mash_bill": [{"grain": "corn", "pct": 75}, {"grain": "rye", "pct": 21}],  // whiskey (omit when blend_components present)
  "barrel_type": "ex-bourbon",
  "barrel_fill": "first-fill",
  "barrel_climate": "tropical",   // or "temperate"
  "barrel_duration": "5 years",
  "still_type": ["pot"],          // array: "pot", "column", "hybrid", or custom values
  "distilleries": ["distillery-slug"],  // internal reference slugs
  "blend_components": [           // use instead of top-level mash_bill for sourced blends
    {
      "pct": 90,
      "age": "7 years",
      "origin": "Indiana",
      "style": "Straight Rye Whiskey",
      "mash_bill": [{"grain": "rye", "pct": 51}, {"grain": "corn", "pct": 45}, {"grain": "malted barley", "pct": 4}]
    }
  ],
  "notes": "free text"
}
```

Valid fermentation materials for rum: `molasses`, `cane-juice`, `cane-syrup`, `turbinado`, `piloncillo`, `dunder`, `muck`

`notes` starts with facts, one per line as `Label: value`, then a blank line and Ian's own remarks. The bottle page shows the facts as rows (`factLines()` in `tasting.js`); Casks, Distillation, Fermentation and Mash bill go under the field they belong to. Labels in order: Distilled by, Made at, Sourced from, Since, Marque, Esters, Base, Flavored with, Grapes, Cane, Agave, Mash bill, Cooking, Milling, Fermentation, Distillation, Casks, Blend, Entry proof, Filtration, Sweetness, Additives, Altitude, Distilled, Batch, Bottled, Bottled by, Bottles, Strength, Good to know. Several casks in a row go in Casks. Only verified facts; an estimated strength says so. Wording: barrel types in sentence case ("New charred oak", "Ex-bourbon"), no fill for new oak, no climate on unaged spirits, ages as "7–9 years" or NAS, grains in lower case. `tools/bottle_deep_dive.json` holds the facts with their sources.

When `blend_components` is present (sourced blends, collaborative series), omit the top-level `mash_bill` — the per-component mash bills in `blend_components` are the source of truth. Each component should have `pct`, `age`, `origin`, `style`, and `mash_bill`.

## Ingredient matching and "Can Make"

`app.py:load_inventory_with_notes()` merges CSV + SQLite for every page load. `BarStock` in `app.py` answers "do we have this?" for one page load; it returns a level and what covers it:

- `EXACT`: the bottle asked for, or any bottle of the kind asked for
- `CLOSE`: a different bottle that keeps the drink recognisable. Always shown by name, never silently
- `NONE`

`EITHER` in app.py lists ingredients that a pantry card replaces outright: a recipe with Egg White also offers Vegan Foamer, and either one in stock is enough. Recipes keep saying "Egg White"; don't rewrite them.

`matching.py` turns every ingredient name and every bottle into a class (rums also get origin, cane, age, funk and proof) and compares those, never the wording. "Smith & Cross", "Aged Jamaican Rum" and "Aged Rum" must stay consistent with each other. To change what may stand in for what, edit `CLOSE_TO` (or `_rum_level` for rum); a class not listed there has no substitute. New products need a line in `_RULES`, specific before general.

`get_makeable_status()` returns `(ok, missing, subs)`. A premium bottle only counts in recipes marked premium. Reclassify premium bottles one at a time through `/premium`, never in bulk.

Pantry staples go through `pantry_staple_matches()`: a staple covers a cut of itself ("Lemon Twist") but not a liqueur, infusion or flavored water that contains its name. Named products (Green Chartreuse, Bénédictine) match by bottle name, never by shared style.

## Bottle lookup (photo, barcode or name)

`POST /bottles/lookup` identifies a bottle and `/bottles/lookup/more` searches the web for what is still missing. Pages call them through `static/bottle-lookup.js` (`BottleLookup.find`, `.more`), which shrinks the photo and reads any barcode in it. Neither route saves anything.

- Every field has a source: `label` (read), `looked_up` (database or web) or `inferred` (from the distillery, place or general knowledge). A better source is never overwritten by a worse one (`put()`), and pages must show `inferred` values as guesses
- `fill_gaps()` uses `distilleries.json` first, so a corrected distillery corrects later lookups. Its Region is "City, State"; the shelf's Region is only the last part
- Near matches ("Hampden 8 Marks LROK" and "HLCF") are offered in `similar`, never picked
- `known_bottle_names()` is every bottle Lloid has, on the shelf or not. Extend it if bottles are stored elsewhere
- Barcodes are remembered in `bottle_barcodes` when a bottle is saved. Unknown ones go to UPCitemdb (100 free lookups a day) and Open Food Facts; only the number is sent
- A live camera scanner needs https, and Lloid runs on http, so barcodes are read from a photo
- `LLOID_LOOKUP_MODEL` overrides the model. New request options go through `extra_body`, because the Mac's `anthropic` package may be older

## Tastings and rankings

`/bottle?name=` is the one page for every bottle, on the shelf or not, tasted or not. Shelf, Taste and Rankings all open it (`V.bottle` in `tasting.js`, data from `_taste_page()`), so a new bottle detail is added there and in the form, `/bottles/edit` (`bottle_edit.html`, shelf bottles only, host only). Shelf stays a separate list because it answers "what's in the bar" and guests use it. Guests see a shelf bottle's details, tags and old written notes there, never tastings, verdicts or comments. These pages are sent `no-store` (`FRESH_PAGES`) so going back never shows old stock.

`/taste` (host) and `/leagues` (everyone, rankings only) are one page: `templates/taste.html` + `static/tasting.js` + `static/tasting.css`. Tables and logic are in `tastings.py`.

- `tastings`: any number per bottle. Up to 5 sliders each for nose, palate and finish, flavors, verdict, comment, place. The phone makes the id, so a repeated save can't create a double. An unsaved tasting is kept in the phone's `localStorage`
- `tried_bottles`: tasted or ranked but not on the shelf. Never put these in `bar_inventory.csv`: every row there counts toward Can Make. `all_bottles()` returns both kinds
- `rankings`: ONE order per spirit category. Named lists (`leagues`, `is_default=0`) are views of it, so a match-up counts in every list. Lists in `tastings.RULES` fill themselves
- The Tastings list has the Shelf's search and filters, without In Stock (`LOGF`, `logged()` in `tasting.js`)
- A ranking can be filtered by country, style, aging, age, ABV, region, producer or own list. `FILT` in `tasting.js` reads the options from the bottle's details, so a corrected detail corrects the filter
- Cocktails is the most prominent button in the menus (raised, in the middle of the phone's bar); Taste is the clear second. Ian asked for both. Tasting must be easy to start from anywhere without adding a bottle first: keep that bar on bottle pages, and keep the "without adding" links on the Shelf
- Sliders show plain numbers, 1 to 5. Ian asked for no words such as "huge"
- A bottle is placed by halving the list (7 or 8 match-ups for 150 bottles). There is no score. The old ELO tables (`league_members.elo_score`, `elo_matches`) are kept; `_seed()` read the first order from them once
- `static/flavor-tree.json` holds the flavor words: family, group, word. Never more than three levels
- The shelf's `flavor_tags` stay in `bottle_notes`. `tag_words()` translates them to the tasting words, so a bottle's tags show on its page and as one-tap picks when it is tasted again. Flavors picked in a tasting are added to the tags of a shelf bottle (`add_shelf_tags()`, spelled by `house_style.shelf_tag()`), never removed. Lists show tags, never comments: Ian asked for that. `refill()` starts a repeat tasting from the last one, or from the old notes and tags. Give a new shelf tag that differs from its tasting word a line in `_TAG_WORDS`
- Deleting a bottle from the shelf keeps its tastings, notes and rank

## Mood page (flavor words)

`/find` (labeled "Mood" in the menus) shows a cloud of words (boozy, bitter, fruity...). `flavors.py` works them out on every page load, so a corrected recipe corrects its words and nothing is stored. To change what a word means, edit `_RULES`; to add or drop a word, edit `WORDS` and `ORDER` in `find.html`. "Booze-free" is a promise to someone who isn't drinking: it needs a `non-alcoholic` tag AND only ingredients on the `_ZERO` list. Don't loosen it. Ask Lloid (`/ask`) opens from it.

## Host and guests

Once a host PIN is set (Settings), `_host_only()` in `app.py` refuses every request that is not a plain GET unless its endpoint is in `GUEST_ACTIONS`, so new routes are protected by default. Pages only the host may open go in `HOST_PAGES`. In templates, give host controls the class `host-only`; that only hides them, the server does the refusing. Guests' recipes land in the `suggestions` table until the host accepts them.

## Creator token system

`creator_tokens(creator_string)` in `app.py` splits `"A, B and C (Bar, City)"` into individual tokens: `["A (Bar, City)", "B (Bar, City)", "C (Bar, City)"]`. These are stored as pipe-separated values in `data-creator` on cocktail cards, and JS splits on `|` for filter matching.

Creator format convention: `"Name (Bar Name, City)"`.

## Ingredient build order tiers

Defined in `reorder_ingredients.py` and used by `classify()`:
```
0  rinse/prep
1  dashes / drops / bitters
2  syrups & sweeteners
3  juices & non-alcoholic
4  low-ABV modifiers (<25%: vermouth, sherry, etc.)
5  spirits & high-proof (≥25%)
6  barspoons (tsp converted to barspoon)
7  toppers (champagne, soda, beer) & ice
8  garnish
```

Within tiers 1–5: volume ascending. All `tsp` units are canonical barspoon.

## JS filtering patterns

- `normSearch(s)` in `app.js` normalizes punctuation for comparison
- Filter data attributes use `|` as separator for multi-value fields (e.g. `data-creator`, `data-tags`)
- `filterBottles()` and `filterCocktails()` read from data attributes; spirit details fields (fermentation, mash bill, barrel, notes) are concatenated into the search index

## Authoritative external sources

- **Rum X** (rum-x.com) — authoritative source for rum production info (fermentation materials, distillery details)

## SQLite write safety

The production server keeps a long-lived connection to `lloid.db`. Any bulk write script that runs outside the server **must** checkpoint the WAL before closing, or the server's existing connection will see a malformed image:

```python
conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
conn.commit()
conn.close()
```

Always end bulk DB scripts with those three lines. `conn.commit()` + `conn.close()` alone is not sufficient — it leaves a 1.5MB+ WAL file that the server's open connection can't reconcile.

## Pro versions

A pro version (clarified, acid-adjusted, carbonated...) is a separate recipe whose `pro_of` holds the regular recipe's id. Only drinks that gain from it get one. Lists, counts, Mood and Surprise use `regular_cocktails()`, which leaves pro versions out; the recipe page switches between the two. `prep` holds make-ahead steps as plain lines. Clarified and acid-adjusted juices are plain ingredients linked (`pantry_id`) to their own house-made pantry card; acids, enzymes and spinning live only on that card. `tools/pro_versions.json` (cards and recipes) is added once each at startup; raising a recipe's `rev` there corrects an installed one, unless Ian has edited it. Pro drinks should be clear when possible: clarified juices, stirred, never shaken.

## Punches: one drink or a bowl

`punches.py` gives every punch (name, `punch` tag or Punch Bowl glass) a Single / Batch switch on its recipe page. Only the size the source wrote is stored; the other is worked out on each page load, so never store a second recipe for it. A bowl is four full-size drinks (Death & Co. says 4 to 6 people), and saline stays at 5 drops a drink. Its steps rewrite the house wording ("In a pitcher", "Strain into a punch bowl over 1 large block of ice"), so if `house_style.py` changes that wording, change `_single_steps()` too. `?size=single` opens that size. Pro versions and clarified milk punch have no switch.

## Key patterns to maintain

- Address a bottle by name, not row number: `find_bottle()` on the server, `bottleForCard()` in `inventory.html` and `/bottle?name=` in links. Row numbers go stale when another device edits the shelf, and `BOTTLES` is sorted while the CSV is not
- Write CSV/JSON data only through `_atomic_write()` / `_dump_json()`, and put `@with_file_lock` on routes that load, change and save
- Never put a name inside inline JS quotes ("Ti' Punch" breaks it). Use `data-confirm="..."` on forms, or `onclick='fn({{ value | tojson }})'`
- `getSpiritDetails()` starts from the stored object so fields the form doesn't show (e.g. `blend_components`) survive an edit
- Phone layout lives in one block at the end of `style.css` (max-width 760px): bottom tab bar, "More" sheet, sticky search, dialogs as bottom sheets. Inputs stay at 16px there or iOS zooms in
- Look: warm dark brown and amber, a nod to Lloyd's bar in *The Shining* (backlit bottles, hexagon carpet strip, dry bartender lines). Friendly, not horror. Use the variables at the top of `style.css`, not raw colors; headings use `--font-head`
- Fonts are in `static/fonts/` and third-party JS is vendored in `static/vendor/`, not loaded from a CDN

- Bottles always sorted alphabetically (`key=lambda b: b.get('Name', '').lower()`)
- `Use` field values: `Cocktail`, `Premium Cocktail`, `Neat Only`
- Curly apostrophes and quotes appear in some bottle names in the CSV (e.g. `Uncle John’s Apple Brandy`, `Eastern Kille Genepy L’epicca`, `The Rums of México – "Caldo"`) — match with the exact Unicode character when writing `set_bottle_note()` calls or any DB update keyed by bottle name
