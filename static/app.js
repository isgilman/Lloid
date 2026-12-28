/* ── Shell: confirm prompts, More sheet, back links ──────────────────────── */

// <form data-confirm="Delete X?"> asks first. The text lives in an attribute, so
// names with apostrophes ("Ti' Punch") can't break it the way inline JS did.
document.addEventListener('submit', e => {
  const msg = e.target.dataset.confirm;
  if (msg && !confirm(msg)) e.preventDefault();
});

function toggleMore(open) {
  const sheet = document.getElementById('more-sheet');
  open = open ?? !sheet.classList.contains('open');
  sheet.classList.toggle('open', open);
  document.getElementById('more-backdrop').classList.toggle('open', open);
  document.getElementById('more-btn').setAttribute('aria-expanded', open);
}

// "← Cocktails" returns to where you were in the list, filters and all, if that
// is where you came from.
document.addEventListener('click', e => {
  const link = e.target.closest('a.back-link');
  if (!link || e.metaKey || e.ctrlKey || e.shiftKey || !document.referrer) return;
  const from = new URL(document.referrer);
  if (from.origin === location.origin && from.pathname === link.pathname) {
    e.preventDefault();
    history.back();
  }
});

/** Markdown → HTML, or plain text if the library didn't load. */
function renderMarkdown(text) {
  if (window.marked) return marked.parse(text);
  const el = document.createElement('div');
  el.textContent = text;
  return el.innerHTML.replace(/\n/g, '<br>');
}

/* ── Shared streaming helper ─────────────────────────────────────────────── */

async function streamResponse(endpoint, messages, responseEl, extraData = {}) {
  let buffer = '';
  let fullText = '';

  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages, ...extraData }),
  });

  if (!res.ok) throw new Error(`Server error ${res.status}`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    let idx;
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const event = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);

      for (const line of event.split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try {
          const data = JSON.parse(line.slice(6));
          if (data.error) throw new Error(data.error);
          if (data.text) {
            fullText += data.text;
            responseEl.innerHTML = renderMarkdown(fullText);
            // Remove typing cursor if present
            const cursor = responseEl.querySelector('.typing-cursor');
            if (cursor) cursor.remove();
            // Scroll
            const msgs = responseEl.closest('.chat-messages');
            if (msgs) msgs.scrollTop = msgs.scrollHeight;
          }
        } catch (e) {
          if (e.message && !e.message.includes('JSON')) throw e;
        }
      }
    }
  }

  responseEl.classList.remove('streaming');
  return fullText;
}

/* ── Cocktails: sort ─────────────────────────────────────────────────────── */

let _savedOrder = null;   // null = currently in random/default order

function toggleSort() {
  const grid = document.getElementById('cocktail-grid');
  if (!grid) return;
  const btn = document.getElementById('cq-sort-btn');

  if (_savedOrder === null) {
    // Switch to A→Z: save current DOM order, then sort all cards by name
    const cards = [...grid.querySelectorAll('.cocktail-card')];
    _savedOrder = cards;
    cards
      .slice()
      .sort((a, b) => (a.dataset.name || '').localeCompare(b.dataset.name || ''))
      .forEach(c => grid.appendChild(c));
    if (btn) { btn.classList.add('active'); btn.textContent = 'A → Z ✓'; }
  } else {
    // Restore random order
    _savedOrder.forEach(c => grid.appendChild(c));
    _savedOrder = null;
    if (btn) { btn.classList.remove('active'); btn.textContent = 'A → Z'; }
  }
}

/* Deal the cards in a new random order. Filters hide cards in place, so they still
   apply, and any filter changed later works on the new order. */
let _shuffled = false;

function shuffleCocktails() {
  const grid = document.getElementById('cocktail-grid');
  if (!grid) return;
  const shown = c => c.style.display !== 'none';
  if (_savedOrder !== null) toggleSort();                 // leave A → Z
  const cards = [...grid.querySelectorAll('.cocktail-card')];
  const first = cards.find(shown);
  for (let i = cards.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [cards[i], cards[j]] = [cards[j], cards[i]];
  }
  // The top drink always changes, or a short list could look as if nothing happened.
  if (first && cards.find(shown) === first) cards.push(...cards.splice(cards.indexOf(first), 1));
  grid.append(...cards);
  _shuffled = true;
  window.scrollTo({ top: 0, behavior: 'instant' });
}

/* ── Cocktails: filter & search ──────────────────────────────────────────── */

let makeableOnly = false;
let exactOnly = false;       // leave out drinks that need a close substitute
let triedOnly = false;
let favoritedOnly = false;
let _spiritFilter = null;  // spirit key from ?spirit= (home page links)

function toggleMakeable() {
  makeableOnly = !makeableOnly;
  const btn = document.getElementById('cq-makeable-btn');
  if (btn) btn.classList.toggle('active', makeableOnly);
  const exact = document.getElementById('cq-exact-btn');
  if (exact) exact.style.display = makeableOnly ? '' : 'none';
  filterCocktails();
}

function toggleExact() {
  exactOnly = !exactOnly;
  document.getElementById('cq-exact-btn')?.classList.toggle('active', exactOnly);
  filterCocktails();
}

function toggleTriedFilter() {
  triedOnly = !triedOnly;
  const btn = document.getElementById('cq-tried-btn');
  if (btn) btn.classList.toggle('active', triedOnly);
  filterCocktails();
}

function toggleFavoritedFilter() {
  favoritedOnly = !favoritedOnly;
  const btn = document.getElementById('cq-fav-btn');
  if (btn) btn.classList.toggle('active', favoritedOnly);
  filterCocktails();
}

function toggleFilterPanel() {
  const panel = document.getElementById('filter-panel');
  if (!panel) return;
  const open = panel.style.display === 'none' || panel.style.display === '';
  panel.style.display = open ? 'block' : 'none';
  document.getElementById('cq-filter-btn')?.classList.toggle('panel-open', open);
}

function _filterTagChips(query) {
  const q = (query || '').toLowerCase().trim();
  document.querySelectorAll('#cq-recipe-tag-chips .filter-chip').forEach(chip => {
    const label = (chip.dataset.tagLabel || '').toLowerCase();
    const selected = chip.querySelector('input')?.checked;
    chip.style.display = (!q || selected || label.includes(q)) ? '' : 'none';
  });
}

function clearFilters() {
  document.querySelectorAll('[name="cq-tag"],[name="cq-source"],[name="cq-creator"],[name="cq-method"],[name="cq-recipe-tag"]')
    .forEach(el => { el.checked = false; });
  const tagSearch = document.getElementById('cq-tag-search');
  if (tagSearch) { tagSearch.value = ''; _filterTagChips(''); }
  _spiritFilter = null;
  filterCocktails();
}

function _removeFilter(type, value) {
  if (type === 'spirit') { _spiritFilter = null; filterCocktails(); return; }
  const nameMap = { tag: 'cq-tag', source: 'cq-source', creator: 'cq-creator', method: 'cq-method', 'recipe-tag': 'cq-recipe-tag' };
  const cb = document.querySelector(`[name="${nameMap[type]}"][value="${CSS.escape(value)}"]`);
  if (cb) { cb.checked = false; _filterTagChips(document.getElementById('cq-tag-search')?.value || ''); filterCocktails(); }
}

/** Normalize a search string: lowercase, trim whitespace, collapse
 *  punctuation/apostrophes to spaces so that e.g. "ti punch" matches
 *  "Ti' Punch" and a trailing space in the query is ignored. */
function normSearch(s) {
  return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
    .trim().replace(/['’‘`\-\.]/g, ' ').replace(/\s+/g, ' ').trim();
}

function filterCocktails() {
  const query = normSearch(document.getElementById('cq-search')?.value || '');

  const selectedTags        = [...document.querySelectorAll('[name="cq-tag"]:checked')].map(el => el.value);
  const selectedMethods     = [...document.querySelectorAll('[name="cq-method"]:checked')].map(el => el.value);
  const selectedRecipeTags  = [...document.querySelectorAll('[name="cq-recipe-tag"]:checked')].map(el => el.value);
  const selectedSources     = [...document.querySelectorAll('[name="cq-source"]:checked')].map(el => el.value);
  const selectedCreators    = [...document.querySelectorAll('[name="cq-creator"]:checked')].map(el => el.value);

  const cards = document.querySelectorAll('.cocktail-card');
  let visible = 0;

  cards.forEach(card => {
    const name        = normSearch(card.dataset.name || '');
    const cardTagsArr = (card.dataset.tags || '').split('|').filter(Boolean);
    const cardTagsStr = normSearch(card.dataset.tags || '');
    const cardSource  = card.dataset.source || '';
    const cardCreator = normSearch(card.dataset.creator || '');
    const makeable    = card.dataset.makeable === 'exact' || (card.dataset.makeable === 'close' && !exactOnly);
    const tried      = card.dataset.tried === 'true';
    const favorited  = card.dataset.favorited === 'true';
    const ings        = normSearch(card.dataset.ingredients || '');

    // Text search (name + tags + ingredients + creator)
    const matchQuery = !query
      || name.includes(query)
      || cardTagsStr.includes(query)
      || ings.includes(query)
      || cardCreator.includes(query);

    // Category filter: card must have ALL selected style tags (AND).
    // 'tiki' also matches the legacy 'tropical' tag.
    const matchTags = selectedTags.length === 0 || selectedTags.every(st =>
      st === 'tiki'
        ? cardTagsArr.includes('tiki') || cardTagsArr.includes('tropical')
        : cardTagsArr.includes(st)
    );

    // Method filter: OR — a cocktail has one method.
    const cardMethod = (card.dataset.method || '').toLowerCase();
    const matchMethod = selectedMethods.length === 0 || selectedMethods.includes(cardMethod);

    // Recipe tag filter: OR — broaden results by adding more tags.
    const matchRecipeTag = selectedRecipeTags.length === 0
      || selectedRecipeTags.some(rt => cardTagsArr.includes(rt));

    // Source filter: OR — a cocktail only belongs to one source.
    const matchSource = selectedSources.length === 0 || selectedSources.includes(cardSource);

    // Creator filter: OR — show cocktails by any of the selected creators.
    // data-creator holds |-separated per-person tokens; normSearch both sides
    // so punctuation differences (e.g. "No. 2") can't break the equality.
    const cardCreatorTokens = (card.dataset.creator || '').split('|')
      .map(normSearch).filter(Boolean);
    const matchCreator = selectedCreators.length === 0
      || selectedCreators.some(cr => cardCreatorTokens.includes(normSearch(cr)));

    // Can Make toggle
    const matchMake = !makeableOnly || makeable;
    const matchTried     = !triedOnly     || tried;
    const matchFavorited = !favoritedOnly || favorited;

    // Spirit filter: same base-spirit classification the home page counts use
    const matchSpirit = !_spiritFilter || card.dataset.spirit === _spiritFilter;

    const show = matchQuery && matchTags && matchMethod && matchRecipeTag && matchSource && matchCreator && matchMake && matchTried && matchFavorited && matchSpirit;
    card.style.display = show ? '' : 'none';
    if (show) visible++;
  });

  // Count label
  const label = document.getElementById('cocktail-count-label');
  if (label) {
    const total = cards.length;
    label.textContent = visible === total
      ? `${total} recipe${total !== 1 ? 's' : ''}`
      : `${visible} of ${total} recipes`;
  }

  const empty = document.getElementById('cq-empty');
  if (empty) empty.style.display = visible === 0 ? 'block' : 'none';

  // Sync chip visual active state
  document.querySelectorAll('.filter-chip').forEach(chip => {
    const cb = chip.querySelector('input[type="checkbox"]');
    chip.classList.toggle('active', !!cb?.checked);
  });

  // Filter count badge
  const totalActive = selectedTags.length + selectedMethods.length + selectedRecipeTags.length + selectedSources.length + selectedCreators.length;
  const badge = document.getElementById('cq-filter-count');
  if (badge) {
    badge.textContent = totalActive;
    badge.style.display = totalActive > 0 ? 'inline-flex' : 'none';
  }
  document.getElementById('cq-filter-btn')?.classList.toggle('active', totalActive > 0);

  // Active filter chips below the panel
  _renderActiveFilterChips(selectedTags, selectedMethods, selectedRecipeTags, selectedSources, selectedCreators);
}

function _renderActiveFilterChips(tags, methods, recipeTags, sources, creators) {
  const container = document.getElementById('active-filters');
  if (!container) return;
  container.innerHTML = '';

  const all = [
    ...(_spiritFilter ? [{ type: 'spirit', value: _spiritFilter,
        label: _spiritFilter.charAt(0).toUpperCase() + _spiritFilter.slice(1) }] : []),
    ...tags.map(v        => ({ type: 'tag',        value: v, label: v })),
    ...methods.map(v     => ({ type: 'method',     value: v, label: v })),
    ...recipeTags.map(v  => ({ type: 'recipe-tag', value: v, label: v })),
    ...sources.map(v     => ({ type: 'source',     value: v, label: v })),
    ...creators.map(v    => ({ type: 'creator',    value: v, label: v })),
  ];

  all.forEach(({ type, value, label }) => {
    const chip = document.createElement('span');
    chip.className = 'active-filter-chip';
    chip.textContent = label + ' ';
    const btn = document.createElement('button');
    btn.setAttribute('aria-label', 'Remove filter');
    btn.textContent = '×';
    btn.onclick = () => _removeFilter(type, value);
    chip.appendChild(btn);
    container.appendChild(chip);
  });
}


/* Remember filters and scroll position so the browser's Back returns to them. */
const _VIEW_KEY = 'lloid-cocktails-view';

function _saveCocktailView() {
  const checked = [...document.querySelectorAll('#filter-panel input:checked')].map(el => [el.name, el.value]);
  sessionStorage.setItem(_VIEW_KEY, JSON.stringify({
    q: document.getElementById('cq-search').value, checked, spirit: _spiritFilter,
    makeableOnly, exactOnly, triedOnly, favoritedOnly, sorted: _savedOrder !== null, y: window.scrollY,
    order: _shuffled ? (_savedOrder || [...document.querySelectorAll('.cocktail-card')]).map(c => c.getAttribute('href')) : null,
  }));
}

function _restoreCocktailView() {
  if (performance.getEntriesByType('navigation')[0]?.type !== 'back_forward') return;
  const v = JSON.parse(sessionStorage.getItem(_VIEW_KEY) || 'null');
  if (!v) return;
  document.getElementById('cq-search').value = v.q;
  document.querySelectorAll('#filter-panel input[type="checkbox"]').forEach(el => {
    el.checked = v.checked.some(([n, val]) => n === el.name && val === el.value);
  });
  _spiritFilter = v.spirit;
  if (v.makeableOnly !== makeableOnly) toggleMakeable();
  if (v.exactOnly) toggleExact();
  if (v.triedOnly !== triedOnly) toggleTriedFilter();
  if (v.favoritedOnly !== favoritedOnly) toggleFavoritedFilter();
  if (v.order) {
    const byHref = new Map([...document.querySelectorAll('.cocktail-card')].map(c => [c.getAttribute('href'), c]));
    document.getElementById('cocktail-grid').append(...v.order.map(h => byHref.get(h)).filter(Boolean));
    _shuffled = true;
  }
  if (v.sorted) toggleSort();
  requestAnimationFrame(() => window.scrollTo({ top: v.y, behavior: 'instant' }));
}


/* ── Cocktail feedback bar ───────────────────────────────────────────────── */

async function _postFeedback(payload) {
  const bar = document.getElementById('feedback-bar');
  if (!bar) return null;
  const id = bar.dataset.cocktailId;
  try {
    const res = await fetch('/cocktails/' + id + '/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return await res.json();
  } catch (e) {
    showToast('Error saving feedback', 'error');
    return null;
  }
}

function _applyFeedbackState(fb) {
  if (!fb) return;
  const bar = document.getElementById('feedback-bar');
  if (!bar) return;

  bar.dataset.tried     = fb.tried;
  bar.dataset.rating    = fb.rating || '';
  bar.dataset.favorited = fb.favorited;

  const triedBtn = document.getElementById('fb-tried-btn');
  if (triedBtn) {
    triedBtn.classList.toggle('active', fb.tried);
    triedBtn.textContent = fb.tried ? '✓ Tried' : 'Tried it?';
  }

  const ratingGroup = document.getElementById('fb-rating-group');
  if (ratingGroup) ratingGroup.classList.toggle('visible', fb.tried);

  const likeBtn    = document.getElementById('fb-like-btn');
  const dislikeBtn = document.getElementById('fb-dislike-btn');
  const needsBtn   = document.getElementById('fb-needs-btn');
  if (likeBtn)    likeBtn.classList.toggle('active-like',    fb.rating === 'like');
  if (dislikeBtn) dislikeBtn.classList.toggle('active-dislike', fb.rating === 'dislike');
  if (needsBtn)   needsBtn.classList.toggle('active-needs',  fb.rating === 'needs-work');

  const favBtn = document.getElementById('fb-fav-btn');
  if (favBtn) {
    favBtn.classList.toggle('active', fb.favorited);
    favBtn.textContent = fb.favorited ? '♥' : '♡';
  }
}

async function toggleTried() {
  const bar = document.getElementById('feedback-bar');
  if (!bar) return;
  const current = bar.dataset.tried === 'true';
  const fb = await _postFeedback({ tried: !current });
  if (fb) {
    _applyFeedbackState(fb);
    showToast(fb.tried ? 'Marked as tried!' : 'Removed from tried', 'success');
  }
}

async function setRating(rating) {
  const bar = document.getElementById('feedback-bar');
  if (!bar) return;
  const current = bar.dataset.rating;
  const newRating = current === rating ? '' : rating;
  const fb = await _postFeedback({ rating: newRating });
  if (fb) _applyFeedbackState(fb);
}

async function toggleFavorite() {
  const bar = document.getElementById('feedback-bar');
  if (!bar) return;
  const current = bar.dataset.favorited === 'true';
  const fb = await _postFeedback({ favorited: !current });
  if (fb) {
    _applyFeedbackState(fb);
    showToast(fb.favorited ? 'Added to favorites!' : 'Removed from favorites', 'success');
  }
}

/* ── Toast ────────────────────────────────────────────────────────────────── */

function showToast(message, type = 'success') {
  const existing = document.querySelector('.toast');
  if (existing) existing.remove();

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.textContent = message;

  document.body.appendChild(toast);
  requestAnimationFrame(() => {
    toast.classList.add('visible');
  });
  setTimeout(() => {
    toast.classList.remove('visible');
    setTimeout(() => toast.remove(), 200);
  }, 2500);
}

/* ── Auto-apply URL filter params ────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', () => {
  // If on cocktails page, apply any URL filters
  if (document.getElementById('cq-search')) {
    const params = new URLSearchParams(window.location.search);

    // ?filter=makeable
    if (params.get('filter') === 'makeable' && !makeableOnly) toggleMakeable();

    // ?spirit=rum — multi-keyword OR filter from home page stat links
    const spiritParam = params.get('spirit');
    if (spiritParam) _spiritFilter = spiritParam;

    // ?source=... pre-checks the matching source checkbox
    const srcParam = params.get('source');
    if (srcParam) {
      const cb = document.querySelector(`[name="cq-source"][value="${CSS.escape(srcParam)}"]`);
      if (cb) {
        cb.checked = true;
        const panel = document.getElementById('filter-panel');
        if (panel) panel.style.display = 'block';
      }
    }

    _restoreCocktailView();
    filterCocktails();
    window.addEventListener('pagehide', _saveCocktailView);
  }

  // If on inventory page, apply ?category= and/or ?search= URL params
  if (document.getElementById('bottle-grid')) {
    const params = new URLSearchParams(window.location.search);
    const catParam    = params.get('category');
    const searchParam = params.get('search');
    if (catParam) {
      const sel = document.getElementById('inv-category');
      if (sel) { sel.value = catParam; }
    }
    if (searchParam) {
      const inp = document.getElementById('inv-search');
      if (inp) { inp.value = searchParam; }
    }
    if ((catParam || searchParam) && typeof filterBottles === 'function') filterBottles();
  }

  // Wire up feedback rating buttons (avoids inline onclick with string args)
  document.querySelectorAll('.feedback-rating-btn').forEach(function(btn) {
    btn.addEventListener('click', function() { setRating(btn.dataset.rating); });
  });

  // Auto-dismiss flash messages
  document.querySelectorAll('.flash').forEach(el => {
    setTimeout(() => {
      el.style.transition = 'opacity 0.4s ease';
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 400);
    }, 3500);
  });
});
