// Tastings and rankings. One small app: S is the state, V draws a view, A handles taps.
// Buttons carry data-a (which action) and data-v (its argument); draw() repaints the view.
{
const D = TASTE, HOST = D.host;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt() + ';');
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const STG = ['Nose', 'Palate', 'Finish'];
const VER = [['love', 'Love it'], ['like', 'Like it'], ['okay', 'It’s okay'], ['dislike', 'Not for me']];
const KINDS = ['Rum', 'Whiskey', 'Agave Spirit', 'Gin', 'Brandy', 'Cognac', 'Amaro / Aperitif', 'Vodka', 'Other Spirit'];
const F = {Name: 'n', Category: 'c', Style: 's', Country: 'o', Region: 'g', Age: 'a', ABV: 'v', Producer: 'p'};

// Slider → fill color
const AX = {Sweet: '#a8622a', Fruity: '#b0413f', Funky: '#6f6a1e', Spice: '#a34a22', Vegetal: '#3f7a47', Umami: '#7d4a63', Oak: '#80553a', Smoky: '#5d5f70', Bitter: '#54622e', Salty: '#35707c', Floral: '#91508a', Length: '#8a4b57', Warmth: '#b4482f', Dryness: '#7a6552'};
// Flavor family → [open color, icon color, icon]. The words are in static/flavor-tree.json.
const FAM = {
  Sweet: ['#a8622a', '#f0a860', 'M4 12h16l-2 7H6zM8 12V8h4v4M12 12V5h4v7'],
  Fruit: ['#b0413f', '#ff8f88', 'M12 8c-5-3-8 1-7 6s5 7 7 5c2 2 6 0 7-5s-2-9-7-6zM12 8c0-3 1-4 3-5'],
  Tropical: ['#96741a', '#f5d052', 'M12 9c-4 0-5 3-5 6s2 6 5 6 5-3 5-6-1-6-5-6zM12 9V4M12 8 7 4M12 8l5-4M8 13l8 5M16 13l-8 5'],
  'Dried fruit': ['#754062', '#dc9cc6', 'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM16 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM11 20a3 3 0 1 0 0-6 3 3 0 0 0 0 6z'],
  Vegetal: ['#3f7a47', '#8fd49a', 'M12 21v-9M12 12C12 7 8 5 4 5c0 5 3 7 8 7zM12 15c0-4 3-6 8-6 0 4-3 6-8 6z'],
  Spice: ['#a34a22', '#ffa274', 'M14 4l6 6-9 4-1-1zM5 15v.1M8 19v.1M4 20v.1M10 16v.1'],
  Funk: ['#6f6a1e', '#d8d066', 'M10 3h4M11 3v6l-6 9c-1 2 0 3 2 3h10c2 0 3-1 2-3l-6-9V3M8 15h8'],
  Cask: ['#80553a', '#dfae8b', 'M7 3h10c2 6 2 12 0 18H7C5 15 5 9 7 3zM5.600 9h12.800M5.600 15h12.800'],
  Roasted: ['#6a4a3d', '#d4aa98', 'M5 9h12v6c0 3-2 5-5 5h-2c-3 0-5-2-5-5zM17 11h1.500a2 2 0 0 1 0 5H17M9 3v3M13 3v3'],
  Savory: ['#35707c', '#8ccddb', 'M3 8c3-3 6 3 9 0s6 3 9 0M3 13c3-3 6 3 9 0s6 3 9 0M3 18c3-3 6 3 9 0s6 3 9 0'],
  Smoke: ['#5d5f70', '#bcc0d6', 'M12 21c-4 0-6-3-6-6 0-4 4-5 4-11 4 2 8 6 8 11 0 3-2 6-6 6z'],
  Mouthfeel: ['#8a4b57', '#f0a4b2', 'M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z']};
// Starting sliders per spirit: [nose, palate, finish]. Ian's own choice (D.axes) wins.
const DEF = {
  Rum: [['Sweet', 'Fruity', 'Funky', 'Spice', 'Vegetal'], ['Sweet', 'Spice', 'Umami', 'Funky', 'Oak'], ['Length', 'Warmth', 'Dryness', 'Sweet', 'Spice']],
  Whiskey: [['Sweet', 'Fruity', 'Spice', 'Oak', 'Smoky'], ['Sweet', 'Spice', 'Oak', 'Smoky', 'Salty'], ['Length', 'Warmth', 'Dryness', 'Sweet', 'Spice']],
  other: [['Sweet', 'Fruity', 'Floral', 'Vegetal', 'Spice'], ['Sweet', 'Bitter', 'Spice', 'Vegetal', 'Salty'], ['Length', 'Warmth', 'Dryness', 'Sweet', 'Bitter']]};

const ic = p => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${p}"/></svg>`;
const BACK = ic('M15 5l-7 7 7 7'), DOWN = ic('M6 9l6 6 6-6'), UP = ic('M6 15l6-6 6 6'), PLUS = ic('M12 5v14M5 12h14'), FILTER = ic('M4 7h16M7 12h10M10 17h4'), CAMERA = ic('M4 8h3l2-3h6l2 3h3v11H4zM12 16a3 3 0 1 0 0-6 3 3 0 0 0 0 6z');
const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(x => String(x).padStart(2, '0')).join('-'); };
const nice = d => { const [y, m, x] = d.split('-'); return new Date(y, m - 1, x).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'}); };
const norm = s => (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[’‘]/g, "'");
const newId = () => 't' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

// ── State ────────────────────────────────────────────────────────────────────
const B = new Map(D.bottles.map(b => [b.n, b])), R = D.rank, T = D.tastings;
const S = {v: D.view === 'ranks' ? 'ranks' : 'pick', st: [], cur: null, q: '', cat: '', list: '', fl: {}, lq: '', lf: {}, busy: false};
const found = {};                    // lookup results still open to a closer look, by bottle name
const DRAFT = 'lloid-tasting-draft'; // a tasting survives a locked phone or a lost connection
try { S.cur = HOST ? JSON.parse(localStorage.getItem(DRAFT)) : null; } catch (e) { /* no storage */ }
if (S.cur && S.cur.look === 'wait') S.cur.look = '';
if (S.cur && S.cur.nb && !B.has(S.cur.nb.n)) B.set(S.cur.nb.n, S.cur.nb);
const keep = () => {
  if (S.cur) S.cur.nb = S.cur.b && B.get(S.cur.b) && !B.get(S.cur.b).own ? B.get(S.cur.b) : null;
  try { S.cur ? localStorage.setItem(DRAFT, JSON.stringify(S.cur)) : localStorage.removeItem(DRAFT); } catch (e) { /* no storage */ }
};
const topCat = () => Object.keys(R).sort((a, b) => R[b].length - R[a].length)[0] || 'Rum';
S.cat = topCat();

const bot = n => B.get(n) || {n, c: topCat(), src: {}};
const meta = b => [b.s || b.c, b.o, b.a && b.a !== 'NAS' ? b.a : '', b.v].filter(Boolean).join(', ');
const verd = n => (T.find(t => t.b === n && t.v) || {}).v || D.verdicts[n] || '';
const vname = v => (VER.find(x => x[0] === v) || ['', ''])[1];
const kind = () => S.cur.b ? bot(S.cur.b).c : S.cur.kind || topCat();
function sliders(c, i) {
  const l = (D.axes[c] || DEF[c] || DEF.other)[i], s = S.cur ? S.cur.x[i].s : {};
  const extra = Object.keys(s).filter(a => !l.includes(a));   // rated before the spirit was known
  return extra.length ? [...l.filter(a => s[a]), ...extra, ...l.filter(a => !s[a])].slice(0, 5) : l;
}
const spots = [];
for (const [f, g] of Object.entries(D.tree)) for (const l of Object.values(g)) for (const n of l) spots.push([n, f]);
[...new Set([...D.words, ...Object.values(D.tags).flat()])].forEach(w => { if (!spots.some(s => s[0] === w)) spots.push([w, '']); });   // tags Ian made: found by searching
const famOf = Object.fromEntries(spots);
const often = STG.map((_, i) => {
  const n = {};
  T.forEach(t => (t.x[i]?.f || []).forEach(w => { if (famOf[w]) n[w] = (n[w] || 0) + 1; }));
  return Object.keys(n).sort((a, b) => n[b] - n[a]).slice(0, 10);
});

async function api(url, body) {
  let data;
  try {
    const form = body instanceof FormData;
    const res = await fetch(url, {method: 'POST', body: form ? body : JSON.stringify(body), headers: form ? {} : {'Content-Type': 'application/json'}});
    data = await res.json();
  } catch (e) {
    data = {error: 'Could not reach Lloid. Check your connection and try again.'};
  }
  if (!data.success) { showToast(data.error || 'That did not save. Try again.', 'error'); return null; }
  if (data.lists) D.lists = data.lists;
  return data;
}

// ── Filters on a ranking ─────────────────────────────────────────────────────
// Each group reads the options a bottle has from its details. Any option within a group
// counts ("Jamaica or Haiti"); every group with a choice must match ("Jamaica" and "Unaged").
const tidy = s => (s || '').trim();
const abv = b => parseFloat((/\d+(\.\d+)?/.exec(b.v) || [])[0]) || 0;
// Youngest age stated, in years. "Blend of 7 year rye (90%)" is 7; "29 months" is under 5.
const years = b => {
  const n = [...(b.a || '').matchAll(/(\d+(?:\.\d+)?)(?!\s*%|\d|\.\d)/g)].map(m => +m[1]);
  return n.length ? Math.min(...n) / (/month/i.test(b.a) ? 12 : 1) : null;
};
const unaged = b => /unaged|\bblanco?\b|\bplata\b/i.test([b.n, b.s, b.a].join(' ')) && !years(b);
const band = (n, l) => (l.find(x => n < x[0]) || l[l.length - 1])[1];
const PLACE = [[/^(united states.*|u\.?s\.?a?\.?)$/i, 'USA'], [/multi/i, 'Several countries'], [/^r[ée]union/i, 'Réunion'], [/^trinidad/i, 'Trinidad and Tobago']];
const TYPES = [['Agricole', /agricole/i], ['Clairin', /clairin/i], ['Cachaça', /cacha/i], ['Charanda', /charanda/i], ['Aguardiente de caña', /ag[ui]*ardiente/i], ['Arrack', /arrack/i], ['High ester', /high ester|grand ar[oô]me/i], ['Pot still', /\bpot\b/i], ['Cane juice', /cane juice/i],
  ['Bourbon', /bourbon/i], ['Wheated', /wheated/i], ['Rye', /\brye\b/i], ['Wheat whiskey', /wheat whisk/i], ['Scotch', /scotch/i], ['Irish', /irish/i], ['Japanese', /japanese/i], ['Single barrel', /single barrel/i], ['Cask strength', /cask strength/i], ['Cask finished', /finished/i],
  ['Tequila', /tequila/i], ['Mezcal', /mezcal/i], ['Sotol', /sotol/i], ['Destilado de agave', /d[ei]stilado/i]];
const styleOf = b => {
  const hit = TYPES.filter(t => t[1].test(b.s)).map(t => t[0]);
  // Plain "Aged Rum" says nothing the aging filter doesn't
  return hit.length ? hit : b.s && !/^(lightly )?(un)?aged|^rh?um$/i.test(b.s) ? [cap(tidy(b.s))] : [];
};
const YEARS = [[5, 'Under 5 years'], [10, '5 to 9 years'], [16, '10 to 15 years'], [1e9, '16 years and up']];
const PROOF = [[43, 'Under 43%'], [50, '43 to 49.9%'], [57, '50 to 56.9%'], [63, '57 to 62.9%'], [1e9, '63% and up']];
const FILT = {
  country: ['Country', b => { const o = tidy(b.o); return o ? [(PLACE.find(p => p[0].test(o)) || [0, o])[1]] : []; }],
  style: ['Style', styleOf],
  aging: ['Aging', b => unaged(b) ? ['Unaged'] : years(b) || b.c === 'Whiskey' || /\baged|vieux|vsop|sous bois|reposado|a[ñn]ejo/i.test(b.n + ' ' + b.s) ? ['Aged'] : [], ['Unaged', 'Aged']],
  years: ['Age', b => years(b) ? [band(years(b), YEARS)] : [], YEARS.map(x => x[1])],
  abv: ['ABV', b => abv(b) ? [band(abv(b), PROOF)] : [], PROOF.map(x => x[1])],
  region: ['Region', b => { const g = tidy((b.g || '').split(',').pop().replace(/\(.*/, '')); return g ? [g] : []; }],
  maker: ['Producer', b => tidy(b.p) ? [tidy(b.p).replace(/ (estate|distill(ery|ing|ers)( ltd)?|bourbon company|whiske?y co\.?)$/i, '')] : []],
  shelf: ['Bottle', b => [b.own ? 'On the shelf' : 'Not on the shelf'], ['On the shelf', 'Not on the shelf']]
};
const picked = () => Object.entries(S.fl).flatMap(([g, l]) => l.map(o => [g, o]));
const inList = () => D.lists.find(l => l.id === S.list);
// The chosen spirit's ranking, best first, after the filters. `but` leaves one group out, for its counts.
const filtered = but => (R[S.cat] || []).filter(n => (!inList() || inList().members.includes(n)) &&
  Object.entries(S.fl).every(([g, l]) => g === but || !l.length || FILT[g][1](bot(n)).some(o => l.includes(o))));

// ── Pieces ───────────────────────────────────────────────────────────────────
const back = (t, extra = '') => `<div class="t-row"><button class="t-icon t-back" data-a="back" aria-label="Back">${BACK}</button><div class="t-grow">${t}</div>${extra}</div>`;
const home = () => HOST ? `<div class="t-seg">${[['pick', 'Taste'], ['log', 'Tastings'], ['ranks', 'Rankings']].map(([v, l]) => `<button data-a="home" data-v="${v}" aria-pressed="${S.v === v}">${l}</button>`).join('')}</div>` : '<h1>Bottle rankings</h1>';
const chips = (l, on, act = 'flav') => l.map(n => `<button class="t-chip" data-a="${act}" data-v="${esc(n)}" aria-pressed="${!!on(n)}">${esc(cap(n))}</button>`).join('');
const bitem = (b, act, left = '', right = '', under = '') => `<button class="t-item" data-a="${act}" data-v="${esc(b.n)}">${left}<span class="t-grow"><b>${esc(b.n)}</b><span class="t-sm t-dim">${esc(meta(b))}</span>${under}</span>${right}</button>`;
const verds = v => `<div class="t-verd">${VER.map(([k, l]) => `<button data-a="verd" data-v="${k}" aria-pressed="${k === v}">${l}</button>`).join('')}</div>`;
// Flavor words as small labels, tinted and ordered by family
const FAMS = Object.keys(D.tree), famAt = w => (FAMS.indexOf(famOf[w]) + 99) % 99;
const labels = l => `<div class="t-wrap t-tags">${[...l].sort((a, b) => famAt(a) - famAt(b)).map(w => `<span style="--l:${(FAM[famOf[w]] || [0, 'var(--text)'])[1]}">${esc(cap(w))}</span>`).join('')}</div>`;
// What a tasting's flavors are: the shelf tags for old notes, the picked flavors for new ones
const tagsOf = t => [...new Set(t.old && D.tags[t.b] ? D.tags[t.b] : t.x.flatMap(x => x.f))];
const bottleTags = n => D.tags[n] || [...new Set(T.filter(t => t.b === n).flatMap(t => t.x.flatMap(x => x.f)))];
const some = (l, n) => l.length > n ? labels(l.slice(0, n)).replace(/<\/div>$/, `<span>+${l.length - n}</span></div>`) : labels(l);
const when = t => `${t.old ? `From ${HOST ? 'your' : 'the'} bottle notes, last edited ` : ''}${nice(t.d)}${t.w ? ' at ' + esc(t.w) : ''}`;
const sl = (a, n) => `<div class="t-sl ${n ? 'on' : ''}" role="slider" tabindex="0" data-k="${a}" aria-label="${a}" aria-valuemin="0" aria-valuemax="5" aria-valuenow="${n}" aria-valuetext="${n || 'Not rated'}" style="--c:${AX[a] || '#80553a'}"><i style="width:${n * 20}%"></i><span>${a}</span><div class="t-nums" aria-hidden="true">${[1, 2, 3, 4, 5].map(k => `<b class="${k === n ? 'on' : ''}">${k}</b>`).join('')}</div></div>`;
// The bottle's details as a small table: value first in size, label above it
function facts(b) {
  const age = b.a && b.a !== 'NAS' ? (/^[\d.]+$/.test(b.a) ? b.a + ' years' : b.a) : '', same = b.dis && norm(b.dis).includes(norm(b.p));
  const rows = [['Style', b.s || b.c], ['Country', b.o, b.g], ['ABV', b.v], ['Age', age], ['Distillery', b.dis, '', 1], ['Producer', same ? '' : b.p, '', 1]].filter(x => x[1]);
  return `<dl class="t-facts">${rows.map(([l, v, sub, wide]) => `<div${wide ? ' class="wide"' : ''}><dt>${l}</dt><dd>${esc(v)}${sub && sub !== v ? `<small>${esc(sub)}</small>` : ''}</dd></div>`).join('')}</dl>`;
}
// How it was made, from the bottle's spirit details. Empty when Lloid knows nothing beyond the distillery.
// Notes that start with "Label: value" lines join the table; a fact about a field already there goes under it.
const UNDER = {Distillation: 'Still', Fermentation: 'Made from', 'Mash bill': 'Mash bill', Agave: 'Agave', Casks: 'Barrel'};
function factLines(notes) {
  const lines = (notes || '').split('\n'), out = [];
  while (lines.length) {
    const m = /^([A-Z][A-Za-z ]{2,17}): (\S.*)$/.exec(lines[0]);
    if (!m) break;
    out.push([m[1], m[2]]);
    lines.shift();
  }
  return [out, lines.join('\n').trim()];
}
function made(b) {
  const d = b.sd || {}, list = v => [].concat(v || []).map(x => D.opts[x] || cap(String(x).replace(/-/g, ' '))).join(', ');
  const mash = m => (m || []).map(r => r.grain + (r.pct != null ? ` ${r.pct}%` : '')).join(', ');
  const rows = [['Still', list(d.still_type)], ['Made from', list(d.fermentation_materials)], ['Agave', list(d.agave_species)], ['Mash bill', cap(mash(d.mash_bill))],
    ...(d.blend_components || []).map((c, i) => [i ? '' : 'Blend', [c.pct != null ? c.pct + '%' : '', (c.age || '').replace(/^(\d+) years?$/, '$1-year-old'), c.origin, c.style].filter(Boolean).join(' '), cap(mash(c.mash_bill))]),
    ['Barrel', cap(d.barrel_type || '')], ['Barrel fill', list(d.barrel_fill)], ['Time in barrel', d.barrel_duration], ['Aging climate', list(d.barrel_climate)]].filter(r => r[1]);
  const [known, words] = factLines(d.notes);
  for (const [l, v] of known) {
    const at = rows.find(r => r[0] === UNDER[l]);
    if (at) at[2] = [at[2], cap(v)].filter(Boolean).join('. ');
    else rows.push([l, cap(v)]);
  }
  if (!rows.length && !words) return '';
  return `<h2>How it’s made</h2>${rows.length ? `<dl class="t-made">${rows.map(([l, v, sub]) => `<div><dt>${l}</dt><dd>${esc(v)}${sub ? `<small>${esc(sub)}</small>` : ''}</dd></div>`).join('')}</dl>` : ''}${words ? `<p class="t-sm" style="white-space:pre-line">${esc(words)}</p>` : ''}`;
}
const USES = {'Neat Only': 'For drinking neat', 'Premium Cocktail': 'For premium cocktails'};
const shelf = b => `<div class="t-row t-stock">${HOST ? `<button class="stock-toggle ${b.st ? 'stock-toggle-on' : ''}" role="switch" aria-checked="${b.st}" aria-label="In stock" data-a="stock" data-v="${esc(b.n)}"><span class="stock-toggle-knob"></span></button>` : ''}<b>${b.st ? 'In stock' : 'Out of stock'}</b><span class="t-dim">${USES[b.use] || 'For cocktails'}</span></div>`;
function about(b, big) {
  const guesses = Object.keys(F).filter(f => (b.src || {})[f] === 'inferred' && b[F[f]]).map(f => f.toLowerCase());
  return (big ? `<h1>${esc(b.n)}</h1>` : `<b class="t-name">${esc(b.n)}</b>`) +
    facts(b) +
    `${big && b.own ? shelf(b) : ''}<p class="t-sm" style="margin-top:6px">${b.own ? (big ? '' : 'On your shelf') : HOST ? 'Not on your shelf' : 'Not on the shelf'}${guesses.length ? `. <span class="t-guess">Lloid guessed the ${guesses.join(', ').replace(/, ([^,]*)$/, ' and $1')}.</span>` : ''}</p>`;
}
function tcard(t) {
  const parts = t.x.map((x, i) => {
    const s = Object.entries(x.s || {});
    if (!s.length && !x.f.length && !x.r) return '';
    return `<p style="font-weight:650;margin:8px 0 6px">${STG[i]}</p>` +
      (s.length ? `<div class="t-mini">${s.map(([a, n]) => `<span>${esc(a)}</span><div role="img" aria-label="${n} of 5"><i style="width:${n * 20}%;--c:${AX[a] || '#80553a'}"></i></div><b aria-hidden="true">${n}</b>`).join('')}</div>` : '') +
      (x.f.length ? labels(x.f) : '') + (x.r ? `<p class="t-sm">${esc(x.r)}</p>` : '');
  }).join('');
  return `<div class="t-card"><p class="t-sm t-dim">${when(t)}${t.v ? ', ' + vname(t.v).toLowerCase() : ''}</p>${parts || (t.c ? '' : '<p style="margin-top:6px">No sliders or flavors this time.</p>')}${t.c ? `<p style="margin-top:10px;white-space:pre-line">${esc(t.c)}</p>` : ''}` +
    (t.old || S.v === 'saved' ? '' : `<div class="t-row" style="margin-top:6px"><button class="t-link" data-a="edit" data-v="${t.id}">Edit</button><button class="t-link" data-a="del" data-v="${t.id}">${S.sure === t.id ? 'Tap again to delete' : 'Delete'}</button></div>`) + '</div>';
}
// Where a ranked bottle stands in its spirit and in each named list
function places(b) {
  const r = R[b.c] || [], k = r.indexOf(b.n);
  if (k < 0) return [];
  return [[b.c, k + 1, r.length], ...D.lists.filter(l => l.members.includes(b.n)).map(l => {
    const m = r.filter(n => l.members.includes(n));
    return [l.name, m.indexOf(b.n) + 1, m.length];
  })];
}
const pchips = l => `<div class="t-wrap">${l.map(([n, p, c]) => `<span class="t-chip"><b>#${p}</b> of ${c} ${esc(n)}</span>`).join('')}</div>`;

function results() {
  const q = norm(S.q.trim());
  if (!q) {
    const rec = [...new Set(T.map(t => t.b))].filter(n => B.has(n)).slice(0, 6);
    return rec.length ? '<h2>Recent</h2>' + rec.map(n => { const l = tagsOf(T.find(t => t.b === n)); return bitem(bot(n), 'start', '', '', l.length ? some(l, 5) : ''); }).join('') : '';
  }
  const w = q.split(/\s+/), hit = [...B.values()].filter(b => { const h = norm([b.n, b.o, b.s, b.p].join(' ')); return w.every(x => h.includes(x)); });
  const known = [...B.keys()].some(n => norm(n) === q);
  return (known ? '' : `<button class="t-item" data-a="typed"><span class="t-num">${PLUS}</span><span class="t-grow"><b>Taste “${esc(S.q.trim())}”</b><span class="t-sm t-dim">Lloid looks up the details while you taste</span></span></button>`) +
    (hit.length ? '<h2>In Lloid</h2>' + hit.slice(0, 12).map(b => bitem(b, 'start')).join('') : '');
}
function flavors() {
  const x = S.cur.x[S.cur.p], on = n => x.f.includes(n), q = norm((S.fq || '').trim());
  if (q) {
    const h = spots.map(s => s[0]).filter(n => norm(n).includes(q)).slice(0, 14);
    return `<div class="t-wrap">${chips(h, on)}${h.some(n => norm(n) === q) ? '' : `<button class="t-chip" data-a="addf">${PLUS}Add “${esc(S.fq.trim())}”</button>`}</div>`;
  }
  const fams = Object.keys(D.tree), rows = [];
  for (let i = 0; i < fams.length; i += 4) {
    const four = fams.slice(i, i + 4);
    rows.push(`<div class="t-fam">${four.map(f => {
      const c = x.f.filter(n => famOf[n] === f).length, [open, tint, icon] = FAM[f];
      return `<button data-a="fam" data-v="${f}" aria-expanded="${S.fam === f}" style="--c:${open};--l:${tint}">${ic(icon)}${f}${c ? `<sup aria-label="${c} picked">${c}</sup>` : ''}</button>`;
    }).join('')}</div>`);
    if (four.includes(S.fam)) rows.push(`<div class="t-sub">${Object.entries(D.tree[S.fam]).map(([s, l]) => {
      const o = S.sub === s, c = l.filter(on).length;
      return `<div><button class="t-hd" data-a="sub" data-v="${esc(s)}" aria-expanded="${o}"><span class="t-grow">${esc(s)}</span><span class="t-sm t-dim">${c ? c + ' picked' : l.length}</span>${DOWN}</button>${o ? `<div class="t-wrap">${chips(l, on)}</div>` : ''}</div>`;
    }).join('')}</div>`);
  }
  const usual = often[S.cur.p], tags = D.tags[S.cur.b] || [];
  return (tags.length ? `<p class="t-sm t-dim" style="margin-bottom:8px">Your tags for this bottle</p><div class="t-scroll" style="margin-bottom:16px">${chips(tags, on)}</div>` : '') + (usual.length ? `<p class="t-sm t-dim" style="margin-bottom:8px">You often pick</p><div class="t-scroll" style="margin-bottom:16px">${chips(usual, on)}</div>` : '') + rows.join('');
}
// What the lookup has to say, shown above the sliders
function news() {
  const c = S.cur, near = (c.near || []).filter(n => n !== c.b);
  if (c.look === 'wait') return `<p class="t-note" role="status">${c.b ? 'Looking up this bottle.' : 'Reading the label.'} Go ahead and taste.</p>`;
  return (c.full ? `<div class="t-note" role="status">Filled in from ${c.full === 'old' ? 'your bottle notes' : 'your tasting on ' + nice(c.full)}. Change what’s different this time. <button class="t-link" data-a="empty">Start blank</button></div>` : '') +
    (c.say ? `<div class="t-note" role="status">${esc(c.say)}</div>` : '') +
    (near.length ? `<div class="t-note">Is it one of these?<div class="t-wrap">${near.map(n => `<button class="t-chip" data-a="is" data-v="${esc(n)}">${esc(n)}</button>`).join('')}<button class="t-chip" data-a="isnt">No</button></div></div>` : '') +
    (c.askKind ? `<div class="t-note">What kind of spirit is it?<div class="t-wrap">${KINDS.map(k => `<button class="t-chip" data-a="kind" data-v="${k}">${k}</button>`).join('')}</div></div>` : '');
}

// ── Searching the tastings ───────────────────────────────────────────────────
// The Shelf's filters, offering only what was tasted. Search reads the bottle's details, how it was
// made, the flavors, the verdict, the notes and the place; every word typed has to be there.
const LOGF = {cat: ['All categories', b => [b.c]], country: ['All countries', FILT.country[1]], dis: ['All distilleries', b => b.ds || []]};
const texts = v => v && typeof v === 'object' ? Object.values(v).map(texts).join(' ') : String(v ?? '');
const hay = t => { const b = bot(t.b), {distilleries, ...sd} = b.sd || {}; return norm([b.n, b.c, b.s, b.o, b.g, b.p, b.dis, texts(sd), tagsOf(t).join(' '), t.v && vname(t.v), t.w, t.c, ...t.x.map(x => x.r)].join(' ')); };
const pick = ([k, [all, get]]) => {
  const opts = [...new Set(T.flatMap(t => get(bot(t.b))))].filter(Boolean).sort((a, b) => a.localeCompare(b)), on = S.lf[k] || '';
  return opts.length < 2 && !on ? '' : `<select class="filter-select" id="lf-${k}" aria-label="${all}"><option value="">${all}</option>${opts.map(o => `<option ${o === on ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select>`;
};
function logged() {
  const w = norm(S.lq).split(/\s+/).filter(Boolean), on = Object.entries(LOGF).filter(([k]) => S.lf[k]);
  const l = T.filter(t => on.every(([k, [, get]]) => get(bot(t.b)).includes(S.lf[k])) && (!w.length || (h => w.every(x => h.includes(x)))(hay(t))));
  const narrowed = w.length || on.length;
  return `<div class="t-row" style="min-height:44px"><p class="t-sm t-dim t-grow" role="status">${narrowed ? `${l.length} of ${T.length}` : T.length} ${T.length === 1 ? 'tasting' : 'tastings'}</p>${narrowed ? '<button class="t-link" data-a="clearlog">Clear</button>' : ''}</div>` +
    (l.map(t => `<button class="t-card" data-a="bottle" data-v="${esc(t.b)}"><b class="t-name">${esc(t.b)}</b><span class="t-sm t-dim">${when(t)}${t.v ? ', ' + vname(t.v).toLowerCase() : ''}</span>${tagsOf(t).length ? some(tagsOf(t), 8) : '<span class="t-sm t-dim" style="display:block;margin-top:8px">No tags</span>'}</button>`).join('') || '<p style="margin-top:10px">No tastings match your search.</p>');
}

// ── Views: each returns [top, main, foot] ────────────────────────────────────
const V = {
  pick: () => [home(), `<h1 style="margin:14px 0 12px">What are you drinking?</h1>
    <p class="t-dim" style="margin:-4px 0 14px">Anything you like, here or out. It won’t go on your shelf unless you add it.</p>
    ${S.cur ? `<div class="t-card"><p class="t-sm t-dim">Not saved yet</p><b class="t-name">${esc(S.cur.b || 'Unnamed bottle')}</b><div class="t-row" style="margin-top:12px"><button class="btn btn-primary t-grow" data-a="resume">Continue</button><button class="btn" data-a="discard">${S.sure === 'draft' ? 'Tap again to discard' : 'Discard'}</button></div></div>` : ''}
    <input type="text" id="q" placeholder="Bottle name" autocomplete="off" aria-label="Bottle name" value="${esc(S.q)}">
    <button class="btn t-full" style="margin-top:10px" data-a="photo">${CAMERA}Photograph the label or barcode</button>
    <div id="res">${results()}</div>`, ''],
  taste() {
    const t = S.cur, b = t.b ? bot(t.b) : null, i = t.p;
    const top = back(`<button data-a="rename" class="t-full" aria-label="Change the bottle"><b style="display:block;line-height:1.2">${b ? esc(b.n) : t.look === 'wait' ? 'Reading the label…' : 'Name this bottle'}</b><span class="t-sm t-dim">${b && meta(b) !== b.c ? esc(meta(b)) : 'Tap to change'}</span></button>`,
      `<button class="btn btn-primary" style="min-height:44px" data-a="save" ${S.busy ? 'disabled' : ''}>Save</button>`) +
      `<div class="t-seg" style="margin-top:8px">${[...STG, 'Wrap up'].map((s, k) => `<button data-a="step" data-v="${k}" aria-pressed="${k === i}">${s}</button>`).join('')}</div>`;
    if (i === 3) return [top, `<div id="news">${news()}</div><h2>How was it?</h2>${verds(t.v)}<h2>Your notes</h2><textarea id="cm" placeholder="Anything you want to remember" aria-label="Your notes">${esc(t.c)}</textarea><h2>Where</h2><input type="text" id="wh" placeholder="Bar, friend’s house" aria-label="Where" value="${esc(t.w)}">`,
      `<button class="btn btn-primary t-full" data-a="save" ${S.busy ? 'disabled' : ''}>Save tasting</button>`];
    const x = t.x[i];
    return [top, `<div id="news">${news()}</div><div class="t-row"><p class="t-grow t-dim t-sm">Tap or slide. Skip any you like.</p><button class="t-link" data-a="axes">Change sliders</button></div>` +
      sliders(kind(), i).map(a => sl(a, x.s[a] || 0)).join('') +
      `<h2 style="margin-bottom:4px">Flavors</h2><div class="t-scroll t-tray" aria-label="Picked flavors">${x.f.length ? x.f.map(n => `<button class="t-chip" aria-pressed="true" data-a="flav" data-v="${esc(n)}" aria-label="Remove ${esc(n)}">${esc(cap(n))} <span aria-hidden="true">×</span></button>`).join('') : '<span class="t-dim t-sm">Nothing picked yet</span>'}</div>
      <input type="text" id="fq" placeholder="Search or add a flavor" aria-label="Search or add a flavor" autocomplete="off" style="margin:6px 0 10px" value="${esc(S.fq)}"><div id="fres">${flavors()}</div>`,
      `<button class="btn t-full" data-a="step" data-v="${i + 1}">${i < 2 ? 'Next: ' + STG[i + 1].toLowerCase() : 'Wrap up'}</button>`];
  },
  axes() {
    const i = S.cur.p, l = sliders(kind(), i);
    return [back(`<h1>${STG[i]} sliders</h1>`), `<p class="t-dim" style="margin:6px 0 16px">Pick up to five for ${esc(kind().toLowerCase())}. Lloid remembers them for next time.</p><div class="t-wrap">${chips(Object.keys(AX), n => l.includes(n), 'axis')}</div><p class="t-sm" style="margin-top:16px">${l.length} of 5 chosen${S.full ? '. Take one off to add another.' : ''}</p>`,
      '<button class="btn btn-primary t-full" data-a="back">Done</button>'];
  },
  rename: () => [back('<h1>Which bottle is it?</h1>'), `${S.cur.look === 'wait' ? `<div class="t-note" role="status">Lloid is still ${S.cur.b ? 'looking it up' : 'reading the label'}. You can wait or type the name.</div>` : S.cur.say ? `<div class="t-note">${esc(S.cur.say)}</div>` : ''}
    <input type="text" id="nm" placeholder="Bottle name" aria-label="Bottle name" autocomplete="off" value="${esc(S.nm)}"><div id="nres">${named()}</div>`,
    `<button class="btn btn-primary t-full" data-a="named">${S.saveNext ? 'Save tasting' : 'Done'}</button>`],
  saved() {
    const t = T.find(x => x.id === S.sid), b = bot(t.b), v = verd(b.n), r = R[b.c] || [];
    return ['<h1>Saved</h1>', `<div class="t-card">${about(b)}</div>${tcard(t)}${v ? '' : `<h2>How was it?</h2>${verds()}`}
      <div class="t-stack" style="margin-top:16px">${v ? `<button class="btn btn-primary" data-a="rank" data-v="${esc(b.n)}">${r.includes(b.n) ? 'Rank it again' : 'Rank it'}${r.length > 2 ? `, about ${Math.ceil(Math.log2(r.length + 1))} taps` : ''}</button>` : ''}
      ${b.own ? '' : `<button class="btn" data-a="own" data-v="${esc(b.n)}">Add to my shelf</button><button class="btn" data-a="details" data-v="${esc(b.n)}">Check the details</button>`}<button class="btn" data-a="home" data-v="log">Done</button></div>`, ''];
  },
  bottle() {
    const b = bot(S.b), pl = places(b), ts = T.filter(t => t.b === b.n && !(t.old && t.x.every(x => !x.f.length && !x.r))), tags = bottleTags(b.n), mine = D.lists.filter(l => !l.auto);
    return [back(''), about(b, 1) + (HOST ? `<div class="t-stack" style="margin:16px 0"><div class="t-row"><button class="btn btn-primary t-grow" data-a="start" data-v="${esc(b.n)}">${ts.length ? 'Taste again' : 'Taste'}</button><button class="btn t-grow" data-a="rank" data-v="${esc(b.n)}">${pl.length ? 'Rank again' : 'Rank it'}</button></div>
      ${b.own ? `<button class="btn" data-a="editown" data-v="${esc(b.n)}">Edit details</button>` : `<div class="t-row"><button class="btn t-grow" data-a="own" data-v="${esc(b.n)}">Add to my shelf</button><button class="btn t-grow" data-a="details" data-v="${esc(b.n)}">Edit details</button></div>`}</div>` : '') +
      made(b) +
      (tags.length ? `<h2>Tags</h2>${labels(tags)}` : '') + (HOST || ts.length ? `<h2>${HOST ? 'Tastings' : 'Tasting notes'}</h2>${ts.map(tcard).join('') || '<p class="t-dim">No tastings yet.</p>'}` : '') +
      (pl.length ? `<h2>Where it ranks</h2>${pchips(pl)}` : '') +
      (HOST && pl.length ? `${!mine.length ? '' : S.lists === b.n ? `<h2>Your lists</h2><p class="t-sm t-dim" style="margin-bottom:10px">Tap a list to put this bottle on it or take it off.</p><div class="t-wrap">${mine.map(l => { const on = l.members.includes(b.n); return `<button class="t-chip" data-a="member" data-v="${esc(l.id)}" aria-pressed="${on}">${on ? '✓' : PLUS} ${esc(l.name)}</button>`; }).join('')}</div>` : `<button class="t-link" style="margin-top:8px;display:block" data-a="lists">Change which of your lists it’s on</button>`}<button class="t-link" style="margin-top:8px" data-a="unrank">${S.sure === 'unrank' ? 'Tap again to take it out of the rankings' : 'Take out of the rankings'}</button>` : ''), ''];
  },
  details() {
    const b = bot(S.b), src = b.src || {};
    return [back('<h1>Bottle details</h1>'), Object.keys(F).map(f => `<label class="t-field">${f}${src[f] === 'inferred' && b[F[f]] ? ' <span class="t-guess">(a guess, please check)</span>' : ''}<input type="text" id="f-${f}" autocomplete="off" value="${esc(b[F[f]])}" ${f === 'Category' ? 'list="t-kinds"' : ''}></label>`).join('') +
      `<datalist id="t-kinds">${[...new Set([...KINDS, ...[...B.values()].map(x => x.c)])].map(k => `<option value="${esc(k)}">`).join('')}</datalist>` +
      `<button class="btn t-full" style="margin-top:18px" data-a="more" ${S.busy ? 'disabled' : ''}>${S.busy ? 'Searching the web…' : 'Search the web for what’s missing'}</button>`,
      `<button class="btn btn-primary t-full" data-a="fix" ${S.busy ? 'disabled' : ''}>Save details</button>`];
  },
  log: () => [home() + (T.length ? `<input type="search" id="lq" placeholder="Search tastings…" aria-label="Search tastings" autocomplete="off" enterkeyhint="search" style="margin-top:10px" value="${esc(S.lq)}">
    <div class="t-scroll" style="margin-top:7px">${Object.entries(LOGF).map(pick).join('')}</div>` : ''), T.length ? `<div id="lres">${logged()}</div>` : '<p class="t-dim" style="margin-top:20px">Nothing tasted yet. What’ll it be?</p>', ''],
  ranks() {
    const cats = Object.keys(R).filter(c => R[c].length).sort((a, b) => R[b].length - R[a].length), r = R[S.cat] || [], f = inList(), on = picked(), l = filtered(), some = f || on.length;
    const off = (g, o, t) => `<button class="t-chip" aria-pressed="true" data-a="unfilt" data-v="${esc(g + '|' + o)}" aria-label="Remove ${esc(t)}">${esc(t)} <span aria-hidden="true">×</span></button>`;
    return [home() + `<div class="t-scroll" style="margin-top:10px">${chips(cats, n => n === S.cat, 'cat')}</div>`,
      `<div class="t-wrap" style="margin:3px 0 12px"><button class="t-chip" data-a="filter">${FILTER}Filter</button>${f ? off('list', f.id, f.name) : ''}${on.map(([g, o]) => off(g, o, o)).join('')}${on.length + !!f > 1 ? '<button class="t-link" data-a="clear">Clear all</button>' : ''}</div>
      <p class="t-sm t-dim">${some ? `${l.length} of ${r.length} bottles, best first` : `${r.length} ${r.length === 1 ? 'bottle' : 'bottles'}, best first`}${f && !f.auto && HOST ? '. Open a bottle to add it to this list or take it off.' : ''}</p>` +
      (l.length ? l.map((n, i) => bitem(bot(n), 'bottle', `<span class="t-num">${i + 1}</span>`, some ? `<span class="t-sm t-dim">#${r.indexOf(n) + 1} overall</span>` : '')).join('') : `<p style="margin-top:20px">${on.length ? 'No ranked bottle fits all of that. Take a filter off.' : 'No bottles here yet.'}</p>`) +
      (HOST && f && !f.auto ? `<button class="t-link" style="margin-top:14px" data-a="droplist">${S.sure === 'list' ? 'Tap again to delete. The bottles keep their ranks.' : 'Delete this list'}</button>` : ''), ''];
  },
  filter() {
    const r = (R[S.cat] || []).map(bot), n = filtered().length, mine = D.lists.filter(l => !l.auto || l.id === S.list);
    const chip = (a, v, t, c, on) => `<button class="t-chip" data-a="${a}" data-v="${esc(v)}" aria-pressed="${on}" ${c || on ? '' : 'disabled'}>${esc(t)}<span class="t-ct">${c}</span></button>`;
    const groups = Object.entries(FILT).map(([g, [title, get, order]]) => {
      const all = {}, now = {}, on = S.fl[g] || [];
      r.forEach(b => get(b).forEach(o => { all[o] = (all[o] || 0) + 1; }));
      filtered(g).forEach(x => get(bot(x)).forEach(o => { now[o] = (now[o] || 0) + 1; }));
      const opts = order ? order.filter(o => all[o]) : Object.keys(all).sort((a, b) => all[b] - all[a] || a.localeCompare(b));
      if (opts.length < 2 && !on.length) return '';
      const cut = opts.length > 10 && S.more !== g ? opts.filter((o, i) => i < 8 || on.includes(o)) : opts;
      return `<h2>${title}</h2><div class="t-wrap">${cut.map(o => chip('filt', g + '|' + o, o, now[o] || 0, on.includes(o))).join('')}${cut.length < opts.length ? `<button class="t-link" data-a="morefilt" data-v="${g}">${opts.length - cut.length} more</button>` : ''}</div>`;
    }).join('');
    return [back(`<h1>Filter ${esc(S.cat.toLowerCase())}</h1>`, picked().length || S.list ? '<button class="t-link" data-a="clear">Clear all</button>' : ''),
      groups + (mine.length || HOST ? `<h2>${HOST ? 'Your lists' : 'Lists'}</h2><div class="t-wrap">${mine.map(l => { const c = r.filter(b => l.members.includes(b.n)).length; return `<button class="t-chip" data-a="list" data-v="${esc(l.id)}" aria-pressed="${l.id === S.list}">${esc(l.name)}<span class="t-ct">${c}</span></button>`; }).join('')}${HOST ? `<button class="t-chip" data-a="newlist">${PLUS}New list</button>` : ''}</div>` : ''),
      `<button class="btn btn-primary t-full" data-a="back">Show ${n} ${n === 1 ? 'bottle' : 'bottles'}</button>`];
  },
  newlist: () => [back('<h1>New list</h1>'), '<input type="text" id="ln" maxlength="60" placeholder="Rums for a Daiquiri" aria-label="List name" autocomplete="off" style="margin-top:12px"><p class="t-sm t-dim" style="margin-top:10px">Then open any ranked bottle to add it.</p>', '<button class="btn btn-primary t-full" data-a="makelist">Create list</button>'],
  duel() {
    const d = S.du, r = d.r, b = bot(d.b), o = bot(r[d.m]), n = r.length + 1;
    return [back('<b style="font-size:17px">Which do you prefer?</b>', d.h.length ? '<button class="t-link" data-a="undo">Undo</button>' : ''),
      `<div class="t-range" aria-hidden="true"><i style="left:${d.lo / n * 100}%;width:${(d.hi - d.lo + 1) / n * 100}%"></i></div><p class="t-sm t-dim">Somewhere from #${d.lo + 1} to #${d.hi + 1} of ${n}</p>
      <div class="t-duel"><button data-a="win" data-v="1"><b>${esc(b.n)}</b><span class="t-sm t-dim">${esc(meta(b))}</span></button><button data-a="win" data-v="0"><b>${esc(o.n)}</b><span class="t-sm t-dim">${esc(meta(o))}</span></button></div>
      <div class="t-stack"><button class="btn" data-a="same">About the same</button><button class="btn" data-a="skip">I don’t remember that one</button></div>`, ''];
  },
  ranked() {
    const b = bot(S.b), r = R[b.c], k = r.indexOf(b.n), a = Math.max(0, k - 2), more = places(b).slice(1);
    return [`<h1>${esc(b.n)}</h1>`, `<div class="t-row" style="align-items:baseline;margin:10px 0"><span class="t-big">#${k + 1}</span><span class="t-dim">of ${r.length} in ${esc(b.c.toLowerCase())}</span></div>${more.length ? pchips(more) : ''}
      <h2>Its neighbors</h2>${r.slice(a, k + 3).map((n, i) => `<div class="t-item ${n === b.n ? 't-me' : ''}"><span class="t-num">${a + i + 1}</span><b class="t-grow">${esc(n)}</b>${n === b.n ? `<button class="t-icon" data-a="nudge" data-v="-1" aria-label="Move up">${UP}</button><button class="t-icon" data-a="nudge" data-v="1" aria-label="Move down">${DOWN}</button>` : ''}</div>`).join('')}
      <div class="t-stack" style="margin-top:18px">${b.own ? '' : `<button class="btn" data-a="own" data-v="${esc(b.n)}">Add to my shelf</button>`}<button class="btn btn-primary" data-a="home" data-v="ranks">Done</button></div>`, ''];
  }
};
function named() {
  const q = norm((S.nm || '').trim());
  const hit = q.length > 1 ? [...B.values()].filter(b => q.split(/\s+/).every(x => norm(b.n).includes(x))).slice(0, 6) : (S.cur.near || []).map(bot);
  return hit.length ? '<h2>In Lloid</h2>' + hit.map(b => bitem(b, 'pickname')).join('') : '';
}

// ── Drawing and history ──────────────────────────────────────────────────────
const HOMES = {pick: 1, log: 1, ranks: 1};
let last = '', lastV = '';
const leftAt = {};                   // how far down each list was, for coming back to it
function draw(fromPop) {
  const [t, m, f] = V[S.v](), id = [S.v, S.cur?.p, S.v === 'duel' ? '' : S.b, S.cat, S.list].join('|'), y = scrollY;
  const sx = [...document.querySelectorAll('#t .t-scroll')].map(e => e.scrollLeft);
  const a = document.activeElement, sel = !a ? '' : a.id ? '#' + CSS.escape(a.id) : a.dataset.a ? `#t [data-a="${a.dataset.a}"]${a.dataset.v != null ? `[data-v="${CSS.escape(a.dataset.v)}"]` : ''}` : '';
  $('#t-top').innerHTML = t; $('#t-main').innerHTML = m; $('#t-foot').innerHTML = f;
  document.body.classList.toggle('t-focus', !HOMES[S.v] && S.v !== 'bottle');
  if (id === last) {
    document.querySelectorAll('#t .t-scroll').forEach((e, i) => { e.scrollLeft = sx[i] || 0; });
    scrollTo({top: y, behavior: 'instant'});
    if (sel) $(sel)?.focus({preventScroll: true});
  } else {
    if (lastV) leftAt[lastV] = y;
    scrollTo({top: fromPop && HOMES[S.v] && leftAt[S.v] || 0, behavior: 'instant'});
    document.querySelectorAll('#t .t-scroll:not(.t-tray) [aria-pressed=true]').forEach(e => { e.parentNode.scrollLeft = e.offsetLeft - e.parentNode.offsetLeft - 60; });
  }
  if (lastV && lastV !== S.v && !fromPop) history.pushState({}, '');
  last = id; lastV = S.v; keep();
}
function goBack() {
  S.v = S.st.pop() || (HOST ? 'pick' : 'ranks');
  S.full = false; S.sure = ''; S.saveNext = false;
  if (S.v === 'taste' && !S.cur) S.v = 'log';
}
addEventListener('popstate', () => { goBack(); draw(true); });
const go = v => { S.st.push(S.v); S.v = v; };
// Two taps for anything that can't be undone
const sure = key => { if (S.sure === key) { S.sure = ''; return true; } S.sure = key; return false; };

// ── Looking up a bottle ──────────────────────────────────────────────────────
const fromFields = (r, n) => ({n, own: false, src: r.sources || {}, sd: r.spirit_details, dist: r.distillery, bar: r.barcode, ...Object.fromEntries(Object.entries(F).filter(([f]) => f !== 'Name').map(([f, k]) => [k, (r.fields || {})[f] || '']))});
const toFields = b => ({...Object.fromEntries(Object.entries(F).map(([f, k]) => [f, b[k] || ''])), sources: b.src || {}, ...(b.sd ? {spirit_details: b.sd} : {}), ...(b.dist ? {distillery: b.dist} : {}), ...(b.bar ? {barcode: b.bar} : {})});
const guess = n => /whisk|bourbon|\brye\b|scotch|\bmalt\b/i.test(n) ? 'Whiskey' : /amaro|fernet/i.test(n) ? 'Amaro / Aperitif' : /tequila|mezcal/i.test(n) ? 'Agave Spirit' : /\bgin\b/i.test(n) ? 'Gin' : /rh?um|cacha/i.test(n) ? 'Rum' : /cognac/i.test(n) ? 'Cognac' : /brandy|armagnac/i.test(n) ? 'Brandy' : '';

async function lookUp(what) {
  const c = S.cur, id = c.id, typed = c.b;
  c.look = 'wait';
  let r = null, err = '';
  try { r = await BottleLookup.find(what); } catch (e) { err = e.message; }
  const live = S.cur && S.cur.id === id;
  // The bottle may have been renamed, or the tasting saved, while this was running.
  const name = live ? S.cur.b : (T.find(t => t.id === id) || {}).b;
  if (live) { S.cur.look = ''; S.cur.near = []; S.cur.say = ''; }
  if (r && r.match && B.has(r.match.name) && r.match.name !== typed) {
    if (live && !name) { S.cur.b = r.match.name; refill(); }
    else if (live && name === typed) S.cur.near = [r.match.name];
  } else if (r && r.status !== 'match') {
    const label = (r.fields || {}).Name || '', target = name || label;
    if (target && (!B.has(target) || B.get(target).look)) {
      const b = {...fromFields(r, target)};
      b.c = b.c || (B.get(target) || {}).c || guess(target);
      if (live) S.cur.askKind = !b.c;
      b.c = b.c || topCat();
      B.set(target, b); found[target] = r;
      if (live) { S.cur.b = target; S.cur.near = (r.similar || []).filter(n => B.has(n)); }
      else if (name && await api('/bottles/tried/save', {bottle: toFields(b)})) showToast('Filled in the details of ' + name);
    } else if (live && !target) {
      S.cur.kind = (r.fields || {}).Category || '';
      S.cur.bar = r.barcode;
      if (r.barcode) BottleLookup.keepBarcode(r.barcode);
      S.cur.say = r.barcode ? 'No database knows this barcode. Type the name, or photograph the front label.' : 'Lloid could not tell what this is. Tap the name above to type it.';
    }
  }
  if (err && live) { S.cur.say = err + ' You can keep tasting.'; S.cur.askKind = !!S.cur.b && !guess(S.cur.b); }
  if (!live) { if (HOMES[S.v] || S.v === 'saved' || S.v === 'bottle') draw(); return; }
  if (S.v === 'rename' && !S.nm && S.cur.b) S.nm = S.cur.b;
  // Don't repaint under a finger or a keyboard: only the header and the note change.
  if (S.v === 'taste' && (g || /INPUT|TEXTAREA/.test(document.activeElement?.tagName))) { $('#t-top').innerHTML = V.taste()[0]; $('#news').innerHTML = news(); keep(); }
  else draw();
}
// Tasting a bottle again starts from the last time: sliders, flavors, verdict and notes.
// Old notes kept nose, palate and finish as text. Lists of words become flavors, sentences go
// to the notes, and shelf tags that no list mentions go under palate.
const blank = c => !c.v && !c.c && c.x.every(x => !x.f.length && !Object.keys(x.s).length);
function refill() {
  const c = S.cur, t = T.find(t => t.b === c.b && t.id !== c.id && (!blank(t) || t.x.some(x => x.r) || (t.old && D.tags[t.b])));
  if (!t || !blank(c)) return;
  c.x = t.x.map(x => ({s: {...x.s}, f: [...x.f]}));
  c.v = verd(t.b);
  c.c = [t.c, ...t.x.map((x, i) => x.r ? `${STG[i]}: ${x.r}` : '')].filter(Boolean).join('\n');
  if (t.old) {
    const said = c.x.flatMap(x => x.f);
    c.x[1].f.push(...(D.tags[t.b] || []).filter(w => !said.some(f => w.includes(f) || f.includes(w.replace(/(ies|s)$/, '')))));
  }
  c.full = t.old ? 'old' : t.d;
}
const begin = b => { S.cur = {id: newId(), b, p: 0, d: today(), x: [0, 1, 2].map(() => ({s: {}, f: []})), v: '', c: '', w: '', near: [], say: '', look: ''}; S.fam = S.sub = S.fq = ''; refill(); go('taste'); };
function nameIt(n) {                 // the bottle in hand is called n
  const c = S.cur, had = c.b && B.get(c.b);
  if (!B.has(n)) {
    const b = had && !had.own && !T.some(t => t.b === had.n) ? {...had, n} : {n, c: c.kind || guess(n), own: false, src: {}, bar: c.bar, look: true};
    if (!b.c) { c.askKind = true; b.c = topCat(); }
    B.set(n, b);
    if (had && b.sd !== undefined && found[had.n]) found[n] = found[had.n];
  }
  c.b = n; c.say = ''; c.near = [];
  refill();
}

// ── Ranking ──────────────────────────────────────────────────────────────────
// Each answer halves the stretch of the list where the bottle can go, so 148 bottles take
// 7 or 8. "About the same" settles it at once; "don't remember" asks about a neighbor instead.
const nextM = d => { const ok = [], mid = (d.lo + d.hi - 1) / 2; for (let i = d.lo; i < d.hi; i++) if (!d.sk.includes(i)) ok.push(i); return ok.sort((a, b) => Math.abs(a - mid) - Math.abs(b - mid))[0]; };
function step() {
  const d = S.du;
  if (d.lo >= d.hi) return place(d.lo);
  const m = nextM(d);
  if (m == null) return place((d.lo + d.hi) >> 1);
  d.m = m;
}
async function putAt(name, r, at, matches) {
  const c = bot(name).c, data = await api('/rankings/place', {name, before: r[at] ?? null, verdict: verd(name), matches});
  if (!data) return false;
  R[c] = data.order;
  return true;
}
async function place(at) {
  const d = S.du;
  if (S.busy) return;
  S.busy = true;
  const ok = await putAt(d.b, d.r, at, d.log);
  S.busy = false;
  if (!ok) { if (d.h.length) A.undo(); else goBack(); return draw(); }
  S.b = d.b; S.du = null; S.v = 'ranked'; S.st = ['ranks']; S.cat = bot(d.b).c; A.clear();
  draw();
}
const snap = d => { const {h, r, ...o} = d; d.h.push(JSON.stringify(o)); };

// ── Taps ─────────────────────────────────────────────────────────────────────
const camera = document.createElement('input');
camera.type = 'file'; camera.accept = 'image/*'; camera.id = 't-camera'; camera.hidden = true;
document.body.append(camera);
camera.onchange = () => { const f = camera.files[0]; camera.value = ''; if (f) { begin(''); lookUp({file: f}); draw(); } };

const A = {
  home(v) { S.st = []; S.v = v; S.sure = ''; },
  back() { if (history.length > 1) history.back(); else location.href = '/inventory'; return false; },
  photo() { camera.click(); return false; },
  typed() { const n = S.q.trim(); S.q = ''; begin(''); nameIt(n); lookUp({name: n}); },
  start(n) { S.q = ''; begin(n); },
  resume() { S.fam = S.sub = S.fq = ''; go('taste'); },
  discard() { if (sure('draft')) S.cur = null; },
  step(v) { S.cur.p = +v; S.fq = S.fam = S.sub = ''; },
  axes() { go('axes'); },
  axis(a) {
    const c = kind(), i = S.cur.p, all = JSON.parse(JSON.stringify(D.axes[c] || DEF[c] || DEF.other)), l = sliders(c, i).slice(), k = l.indexOf(a);
    S.full = false;
    if (k >= 0) { if (l.length > 1) { l.splice(k, 1); delete S.cur.x[i].s[a]; } } else if (l.length < 5) l.push(a); else S.full = true;
    all[i] = l; D.axes[c] = all;
    if (!S.full) api('/tastings/sliders', D.axes);
  },
  flav(n) { const f = S.cur.x[S.cur.p].f, k = f.indexOf(n); k < 0 ? f.push(n) : f.splice(k, 1); },
  addf() { const n = S.fq.trim().toLowerCase(); if (!S.cur.x[S.cur.p].f.includes(n)) A.flav(n); S.fq = ''; },
  fam(f) { S.fam = S.fam === f ? '' : f; S.sub = S.fam ? Object.keys(D.tree[f])[0] : ''; },
  sub(s) { S.sub = S.sub === s ? '' : s; },
  is(n) { S.cur.b = n; S.cur.near = []; S.cur.askKind = false; refill(); },
  empty() { const c = S.cur; c.x = [0, 1, 2].map(() => ({s: {}, f: []})); c.v = c.c = c.full = ''; },
  isnt() { S.cur.near = []; },
  kind(k) { S.cur.askKind = false; if (S.cur.b) bot(S.cur.b).c = k; else S.cur.kind = k; },
  rename() { S.nm = S.cur.b || ''; go('rename'); },
  pickname(n) { S.nm = n; return A.named(); },
  named() {
    const n = S.nm.trim(), next = S.saveNext, known = [...B.keys()].find(k => k.toLowerCase() === n.toLowerCase());
    if (!n) { showToast('Give the bottle a name first.', 'error'); return; }
    const fresh = !known && !S.cur.b;
    nameIt(known || n);
    if (fresh && S.cur.look !== 'wait') lookUp({name: n});
    S.saveNext = false;
    if (next) return A.save();
    return A.back();
  },
  async save() {
    const t = S.cur;
    if (S.busy) return;
    if (!t.b) { S.nm = ''; if (S.v !== 'rename') go('rename'); S.saveNext = true; return; }
    S.busy = true; draw();
    const b = bot(t.b), data = await api('/tastings/save', {id: t.id, date: t.d, place: t.w, verdict: t.v, comment: t.c, stages: t.x, bottle: b.own ? {Name: b.n, barcode: b.bar} : toFields(b)});
    S.busy = false;
    if (!data) return;               // still a draft; the message says why
    const row = {id: t.id, b: data.bottle, d: t.d, w: t.w.trim(), v: t.v, c: t.c.trim(), x: t.x}, k = T.findIndex(x => x.id === t.id);
    if (data.tags) D.tags[data.bottle] = data.tags;
    if (data.bottle !== b.n && !B.has(data.bottle)) B.set(data.bottle, {...b, n: data.bottle});
    k < 0 ? T.unshift(row) : T.splice(k, 1, row);
    S.sid = t.id; S.cur = null; S.st = []; S.v = 'saved';
  },
  async verd(v) {
    if (S.v !== 'saved') { S.cur.v = S.cur.v === v ? '' : v; return; }
    const t = T.find(x => x.id === S.sid);
    if (await api('/tastings/save', {id: t.id, date: t.d, place: t.w, verdict: v, comment: t.c, stages: t.x, bottle: {Name: t.b}})) t.v = v;
  },
  edit(id) { const t = T.find(x => x.id === id); S.cur = {...JSON.parse(JSON.stringify(t)), p: 0, near: [], say: '', look: '', full: ''}; delete S.cur.old; S.fam = S.sub = S.fq = ''; go('taste'); },
  async del(id) { if (sure(id) && await api('/tastings/delete', {id})) T.splice(T.findIndex(t => t.id === id), 1); },
  async own(n) { const data = await api('/bottles/tried/shelve', {name: n}); if (data) { Object.assign(bot(n), {own: true, st: true}); if (data.tags.length) D.tags[n] = data.tags; showToast('Added to your shelf'); } },
  bottle(n) { S.b = n; S.lists = ''; go('bottle'); },
  editown(n) { location.replace('/bottles/edit?name=' + encodeURIComponent(n)); return false; },
  async stock(n) { const fd = new FormData(); fd.append('name', n); const data = await api('/inventory/toggle', fd); if (data) bot(n).st = data.in_stock; },
  details(n) { S.b = n; go('details'); },
  async fix() {
    const was = S.b, b = {...bot(was)}, src = {...b.src};
    for (const [f, k] of Object.entries(F)) { const v = $('#f-' + f).value.trim(); if (v !== (b[k] || '')) delete src[f]; else if (src[f] === 'inferred') src[f] = 'checked'; b[k] = v; }
    b.src = src; b.c = b.c || 'Other Spirit';
    const data = await api('/bottles/tried/save', {bottle: toFields(b), was, exact: true});
    if (!data) return false;
    B.delete(was); B.set(b.n, b); S.b = b.n;
    T.forEach(t => { if (t.b === was) t.b = b.n; });
    if (D.verdicts[was]) D.verdicts[b.n] = D.verdicts[was];
    if (was !== b.n || Object.keys(R).some(c => c !== b.c && R[c].includes(was))) { location.replace('/bottle?name=' + encodeURIComponent(b.n)); return false; }
    return A.back();
  },
  async more() {
    const n = S.b;
    S.busy = true; draw();
    try {
      const r = await BottleLookup.more(found[n] || await BottleLookup.find({name: n})), b = bot(n), f = fromFields(r, n);
      for (const k of Object.values(F)) if (k !== 'n' && !f[k]) f[k] = b[k];
      B.set(n, f); found[n] = r;
      showToast('Check what it found, then save');
    } catch (e) { showToast(e.message, 'error'); }
    S.busy = false;
  },
  cat(c) { S.cat = c; A.clear(); },
  list(l) { S.list = S.list === l ? '' : l; S.sure = ''; },
  filter() { S.more = ''; go('filter'); },
  filt(v) { const k = v.indexOf('|'), g = v.slice(0, k), o = v.slice(k + 1), l = S.fl[g] || []; S.fl[g] = l.includes(o) ? l.filter(x => x !== o) : [...l, o]; },
  unfilt(v) { if (v.startsWith('list|')) A.list(S.list); else A.filt(v); },
  clear() { S.fl = {}; S.list = ''; S.sure = ''; },
  clearlog() { S.lq = ''; S.lf = {}; },
  morefilt(g) { S.more = g; },
  newlist() { go('newlist'); },
  async makelist() {
    const fd = new FormData(); fd.append('name', $('#ln').value.trim());
    const data = await api('/leagues/create', fd);
    if (!data) return false;
    D.lists.push({id: data.league.id, name: data.league.name, auto: false, members: []}); S.list = data.league.id; S.fl = {};
    S.v = 'ranks'; S.st = [];
  },
  async droplist() { if (sure('list') && await api(`/leagues/${S.list}/delete`, {})) { D.lists = D.lists.filter(l => l.id !== S.list); S.list = ''; } },
  lists() { S.lists = S.b; },
  async member(id) {
    const l = D.lists.find(x => x.id === id), on = !l.members.includes(S.b);
    if (await api(`/leagues/${id}/member`, {name: S.b, on})) on ? l.members.push(S.b) : l.members.splice(l.members.indexOf(S.b), 1);
  },
  async unrank() { if (sure('unrank') && await api('/rankings/remove', {name: S.b})) { const c = bot(S.b).c; R[c] = R[c].filter(n => n !== S.b); } },
  rank(n) {
    const r = (R[bot(n).c] || []).filter(x => x !== n), v = verd(n), peers = r.map((x, i) => v && verd(x) === v ? i : -1).filter(i => i >= 0);
    go('duel');
    S.du = {b: n, r, lo: 0, hi: r.length, sk: [], log: [], h: [], m: 0};
    if (!r.length) { place(0); return false; }
    step();
    if (peers.length) S.du.m = peers[peers.length >> 1];   // start among bottles you like as much
  },
  win(v) { const d = S.du; snap(d); d.log.push([d.r[d.m], v === '1' ? 'win' : 'lose']); v === '1' ? d.hi = d.m : d.lo = d.m + 1; step(); },
  same() { const d = S.du; snap(d); d.log.push([d.r[d.m], 'same']); place(d.m + 1); },
  skip() { const d = S.du; snap(d); d.sk.push(d.m); step(); },
  undo() { const {h, r} = S.du; S.du = {...JSON.parse(h.pop()), h, r}; },
  async nudge(v) { const r = R[bot(S.b).c], k = r.indexOf(S.b), rest = r.filter(n => n !== S.b), at = k + +v; if (at >= 0 && at <= rest.length && !S.busy) { S.busy = true; await putAt(S.b, rest, at, []); S.busy = false; } }
};
document.addEventListener('click', async e => {
  const b = e.target.closest('#t [data-a]');
  if (!b) return;
  if (S.busy && b.dataset.a !== 'back') return;
  if (await A[b.dataset.a](b.dataset.v) !== false && !(S.v === 'duel' && S.busy)) draw();
});
document.addEventListener('input', e => {
  const {id, value: v} = e.target;
  if (id === 'q') { S.q = v; $('#res').innerHTML = results(); }
  if (id === 'lq' || id.startsWith('lf-')) { id === 'lq' ? S.lq = v : S.lf[id.slice(3)] = v; $('#lres').innerHTML = logged(); scrollTo({top: 0, behavior: 'instant'}); }
  if (id === 'fq') { S.fq = v; $('#fres').innerHTML = flavors(); }
  if (id === 'nm') { S.nm = v; $('#nres').innerHTML = named(); }
  if (id === 'cm') S.cur.c = v;
  if (id === 'wh') S.cur.w = v;
  keep();
});

// ── Sliders: tap or drag sideways; dragging up or down still scrolls ─────────
let g = null;
function setS(el, n) {
  const a = el.dataset.k, s = S.cur.x[S.cur.p].s;
  if ((s[a] || 0) === n) return;
  n ? s[a] = n : delete s[a];
  el.classList.toggle('on', !!n);
  el.querySelector('i').style.width = n * 20 + '%';
  el.querySelectorAll('.t-nums b').forEach((b, k) => b.classList.toggle('on', k + 1 === n));
  el.setAttribute('aria-valuenow', n); el.setAttribute('aria-valuetext', n || 'Not rated');
  keep();
}
const at = (e, el) => { const r = el.getBoundingClientRect(), f = (e.clientX - r.left) / r.width; return f < .03 ? 0 : Math.max(1, Math.min(5, Math.ceil(f * 5))); };
document.addEventListener('pointerdown', e => { const el = e.target.closest('.t-sl'); if (el) g = {el, x: e.clientX, y: e.clientY, on: false, was: +el.getAttribute('aria-valuenow')}; });
document.addEventListener('pointermove', e => {
  if (!g) return;
  if (!g.on && Math.abs(e.clientX - g.x) > 6) { g.on = true; try { g.el.setPointerCapture(e.pointerId); } catch (_) { /* gone */ } }
  if (g.on) setS(g.el, at(e, g.el));
});
document.addEventListener('pointerup', e => { if (g && !g.on && Math.abs(e.clientY - g.y) < 10) { const n = at(e, g.el); setS(g.el, n === g.was ? 0 : n); } g = null; });
document.addEventListener('pointercancel', () => { g = null; });
document.addEventListener('keydown', e => {
  const el = e.target.closest?.('.t-sl');
  if (!el) return;
  const n = +el.getAttribute('aria-valuenow'), k = {ArrowRight: n + 1, ArrowUp: n + 1, ArrowLeft: n - 1, ArrowDown: n - 1, Home: 0, End: 5}[e.key];
  if (k != null) { e.preventDefault(); setS(el, Math.max(0, Math.min(5, k))); }
});

// ── Start: /bottle shows one bottle; other links open a bottle, a tasting or a ranking ────────
{
  const p = new URLSearchParams(location.search), l = D.lists.find(x => x.id === p.get('list'));
  if (l) { S.list = l.id; S.cat = Object.keys(R).find(c => R[c].some(n => l.members.includes(n))) || S.cat; }
  S.q = (HOST && p.get('q')) || '';     // a name typed on the Shelf
  if (D.view === 'bottle') { S.b = p.get('name'); S.v = 'bottle'; } else if (p.size) history.replaceState({}, '', location.pathname);
  const [what] = ['start', 'rank', 'bottle'].filter(k => B.has(p.get(k)));
  if (what && (HOST || what === 'bottle')) A[what](p.get(what));
  draw();
}
}
