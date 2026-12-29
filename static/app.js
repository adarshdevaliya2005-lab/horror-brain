const $ = id => document.getElementById(id);
const deck = $("deck");
const state = {cards: [], last: null, ticket: 0, rating: null, saving: Promise.resolve(), lib: null, allCountries: false};
const noFilters = () => ({weirdness: "mixed", abroad: false, country: [], decade: [], kind: [], min_imdb: 0});
let filters = noFilters();
try { filters = {...filters, ...JSON.parse(localStorage.getItem("filters") || "{}")}; } catch {}

// ---------- small helpers ----------
async function api(path, options) {
  const r = await fetch(path, options);
  if (!r.ok) throw new Error("The app hit a problem (" + r.status + ")");
  return r.json();
}
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
let toastTimer;
function toast(text, ms = 2600) {
  $("toast").textContent = text; $("toast").hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").hidden = true, ms);
}
const trouble = e => toast(e.message + ". Is the Terminal window still open?", 6000);
const metaLine = m => [m.year, m.countries.slice(0, 2).join(", "), m.runtime && m.runtime + " min", m.director].filter(Boolean).join("  ·  ");
const short = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n);

// ---------- cards ----------
function makeCard(m) {
  const card = el("article", "card"); card.movie = m;
  const img = el("img"); img.alt = "Poster for " + m.title; img.draggable = false;
  img.onload = () => img.classList.add("ok"); img.onerror = () => { img.remove(); card.classList.add("noposter"); };
  img.src = m.poster;

  const over = el("div", "over"), line = el("p"); // shown on phones, where there's no side panel
  if (m.imdb) line.append(el("i", "", "★ "), `IMDb ${m.imdb.toFixed(1)}   `);
  line.append([m.year, m.countries[0]].filter(Boolean).join("  ·  "));
  over.append(el("h2", "", m.title), line, el("p", "", m.why));

  const story = el("div", "story"), wiki = el("a", "", "Read more on Wikipedia"), more = el("p");
  wiki.href = "https://en.wikipedia.org/wiki/" + encodeURIComponent(m.id); wiki.target = "_blank"; wiki.rel = "noopener"; more.append(wiki);
  story.append(el("h2", "", m.title), el("p", "", m.plot), el("p", "soft", metaLine(m)));
  const kinds = [...new Set([...m.moods, ...m.tags])].join(", "); if (kinds) story.append(el("p", "soft", kinds));
  const spoil = el("button", "btn dark spoil", "Read the full plot (spoilers)");
  spoil.onclick = async () => {
    spoil.disabled = true; spoil.textContent = "Digging it up…";
    try {
      const {plot} = await api("/api/plot/" + encodeURIComponent(m.id));
      if (plot.length) spoil.replaceWith(...plot.map(p => el("p", "", p))); else spoil.replaceWith(el("p", "soft", "Wikipedia has no full plot for this one."));
    } catch { spoil.disabled = false; spoil.textContent = "Couldn't reach Wikipedia. Try again"; }
  };
  story.append(spoil, more);

  card.append(el("div", "blank", m.title), img, over);
  for (const [k, text] of [["like", "I like it"], ["skip", "Nope"], ["watched", "Seen it"], ["saved", "Save it"]]) card.append(el("div", "stamp " + k, text));
  card.append(story); drag(card);
  return card;
}
function describe(m) {
  $("title").textContent = m.title; $("meta").textContent = metaLine(m);
  $("teaser").textContent = m.plot; $("why").textContent = m.why;
  const scores = $("scores"); scores.replaceChildren();
  const add = (tag, value, label, star) => {
    const box = el(tag), s = el("strong"); if (star) s.append(el("i", "", "★ ")); s.append(value); box.append(s, el("span", "", label)); scores.append(box); return box;
  };
  if (m.imdb) { const a = add("a", m.imdb.toFixed(1), `IMDb, ${short(m.votes)} votes`, true); a.href = `https://www.imdb.com/title/${m.imdb_id}/`; a.target = "_blank"; a.rel = "noopener"; }
  if (m.rt != null) add("div", m.rt + "%", "Rotten Tomatoes");
  if (m.predicted) add("div", m.predicted.toFixed(1), "my guess for you");
  document.querySelectorAll(".about > *").forEach((e, i) => { e.style.animation = "none"; e.offsetWidth; e.style.animation = ""; e.style.animationDelay = i * 35 + "ms"; });
}
let shown = null;
function layout() {
  state.cards.forEach((c, i) => { c.dataset.depth = Math.min(i, 2); c.style.zIndex = 10 - i; c.inert = i > 0; c.style.opacity = i > 2 ? 0 : ""; });
  const top = state.cards[0]?.movie;
  $("actions").querySelectorAll("button").forEach(b => b.disabled = !top);
  $("about").style.visibility = $("trailer").style.visibility = top ? "" : "hidden";
  if (top && top !== shown) {
    shown = top; describe(top);
    $("trailer").href = "https://www.youtube.com/results?search_query=" + encodeURIComponent(`${top.title} ${top.year} horror trailer`);
  }
}
async function refill(fresh = false) {
  const ticket = ++state.ticket;
  await state.saving;
  if (ticket !== state.ticket) return;
  const keep = fresh ? [] : state.cards.slice(0, 2); // leave what you can see, re-pick what's behind it
  const q = new URLSearchParams({count: 4 - keep.length, weirdness: filters.weirdness, abroad: filters.abroad, min_imdb: filters.min_imdb});
  for (const k of ["country", "decade", "kind"]) filters[k].forEach(v => q.append(k, v));
  keep.forEach(c => q.append("exclude", c.movie.id));
  let cards;
  try { cards = (await api("/api/deck?" + q)).cards; } catch (e) { return trouble(e); }
  if (ticket !== state.ticket) return;
  state.cards.filter(c => !keep.includes(c)).forEach(c => c.remove());
  deck.querySelector(".empty")?.remove();
  state.cards = [...keep, ...cards.map(makeCard)];
  state.cards.forEach(c => { if (!c.isConnected) deck.prepend(c); });
  if (!state.cards.length) {
    const box = el("div", "empty"), b = el("button", "btn red", "Clear the filters");
    b.onclick = () => { filters = noFilters(); filtersChanged(); };
    box.append(el("h2", "", "Nothing left alive in here"), el("p", "", "No more films match these filters."), b); deck.append(box);
  }
  layout();
}

// ---------- swiping ----------
function drag(card) {
  let start = null, dx = 0, dy = 0, track = [];
  const stamp = Object.fromEntries(["like", "skip", "watched", "saved"].map(k => [k, card.querySelector(".stamp." + k)]));
  const aim = () => Math.abs(dx) >= Math.abs(dy) ? (dx > 0 ? "like" : "skip") : (dy < 0 ? "watched" : "saved");
  const paint = () => {
    card.style.transform = `translate(${dx}px,${dy}px) rotate(${dx * .045 * (start?.low ? -1 : 1)}deg)`;
    const to = aim(); for (const k in stamp) stamp[k].style.opacity = k === to ? Math.min(Math.max(Math.abs(dx), Math.abs(dy)) / 110, 1) : 0;
  };
  card.reset = () => { dx = dy = 0; card.style.transform = ""; for (const k in stamp) stamp[k].style.opacity = 0; };
  card.addEventListener("pointerdown", e => {
    if (e.button || card !== state.cards[0] || start) return;
    start = {x: e.clientX, y: e.clientY, id: e.pointerId, low: e.offsetY > card.clientHeight * .6}; track = [];
    if (e.target.closest("a, button")) { start = null; return; }
    if (!card.classList.contains("open")) card.setPointerCapture(e.pointerId);
  });
  card.addEventListener("pointermove", e => {
    if (!start || e.pointerId !== start.id) return;
    if (card.classList.contains("open")) { if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > 8) start.scrolled = true; return; }
    dx = e.clientX - start.x; dy = e.clientY - start.y;
    if (Math.hypot(dx, dy) > 6) card.classList.add("drag");
    track.push([e.timeStamp, e.clientX, e.clientY]); track = track.filter(t => e.timeStamp - t[0] < 90);
    if (card.classList.contains("drag")) paint();
  });
  const end = e => {
    if (!start || e.pointerId !== start.id) return;
    const moved = card.classList.contains("drag"), scrolled = start.scrolled, [t0, x0, y0] = track[0] || [e.timeStamp, e.clientX, e.clientY];
    const time = Math.max(e.timeStamp - t0, 16), side = Math.abs(dx) >= Math.abs(dy);
    const speed = side ? (e.clientX - x0) / time * Math.sign(dx) : (e.clientY - y0) / time * Math.sign(dy);
    card.classList.remove("drag"); start = null;
    if (e.type === "pointercancel") return card.reset();
    if (!moved) { if (!scrolled && !e.target.closest?.("a, button") && !getSelection().toString()) { card.classList.toggle("open"); Sound.play("tap"); } return; }
    const far = Math.max(Math.abs(dx), Math.abs(dy)) > card.clientWidth * .28;
    if (!far && !(speed > .6 && Math.hypot(dx, dy) > 24)) return card.reset();
    const to = aim(); if (to === "watched") { card.reset(); openRating(card.movie); } else answer(to, dy);
  };
  card.addEventListener("pointerup", end); card.addEventListener("pointercancel", end);
  card.addEventListener("lostpointercapture", e => { if (start) end(new PointerEvent("pointercancel", {pointerId: e.pointerId})); });
}
function answer(status, dy = 0, rating = null) {
  const card = state.cards.shift(); if (!card) return;
  Sound.play(status);
  card.classList.remove("open"); card.querySelectorAll(".stamp").forEach(s => s.style.opacity = s.classList.contains(status) ? 1 : 0);
  card.style.zIndex = 20; card.classList.add(status === "saved" ? "bury" : "out"); card.getBoundingClientRect(); // makes the exit animate
  if (status === "saved") { // sinks into The Crypt
    const a = deck.getBoundingClientRect(), b = $("openCrypt").getBoundingClientRect();
    card.style.transform = `translate(${b.x + b.width / 2 - a.x - a.width / 2}px,${b.y + b.height / 2 - a.y - a.height / 2}px) scale(.06)`;
  } else {
    const x = innerWidth * .7 + card.clientWidth, side = status === "like" ? 1 : -1;
    card.style.transform = status === "watched" ? `translateY(${-innerHeight}px)` : `translate(${side * x}px,${dy * 1.6}px) rotate(${side * 20}deg)`;
  }
  card.style.opacity = 0; setTimeout(() => card.remove(), 620);
  layout(); save(card.movie, status, rating);
}
function save(movie, status, rating) {
  state.saving = state.saving.then(() => api("/api/feedback", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({movie_id: movie.id, status, rating})}))
    .then(() => { state.last = movie; $("undo").hidden = false; count(); }).catch(trouble);
  refill(); return state.saving;
}
const actions = {
  skip: () => answer("skip"), like: () => answer("like"), save: () => answer("saved"),
  rate: () => state.cards[0] && openRating(state.cards[0].movie),
};
document.querySelectorAll("[data-do]").forEach(b => b.onclick = () => actions[b.dataset.do]());
$("undo").onclick = async () => {
  $("undo").hidden = true;
  try {
    await state.saving; const m = state.last; await api("/api/feedback/" + encodeURIComponent(m.id), {method: "DELETE"});
    const back = state.cards.find(c => c.movie.id === m.id) || makeCard(m);
    state.cards = [back, ...state.cards.filter(c => c !== back)]; deck.append(back); layout(); count(); refill();
  } catch (e) { trouble(e); }
};
addEventListener("keydown", e => {
  if (e.key === "Escape") return closeAll();
  if (!$("shade").hidden || e.repeat || e.metaKey || e.ctrlKey) return;
  const act = {ArrowLeft: actions.skip, ArrowRight: actions.like, ArrowUp: actions.rate, ArrowDown: actions.save, " ": () => state.cards[0]?.classList.toggle("open")}[e.key];
  if (!act || e.key === " " && document.activeElement.matches("button, a")) return;
  e.preventDefault(); act();
});
// A click for every button that doesn't have its own sound.
document.addEventListener("click", e => { if (e.target.closest("button, a") && !e.target.closest('[data-do="skip"], [data-do="like"], [data-do="save"]')) Sound.play("tap"); });

// ---------- panels ----------
let returnTo = null;
function open(id) { returnTo ??= document.activeElement; $("shade").hidden = false; $(id).hidden = false; $(id).scrollTop = 0; $("app").inert = true; $(id).querySelector("input, button")?.focus({preventScroll: true}); }
function closeAll() { for (const id of ["shade", "rate", "filters", "crypt"]) $(id).hidden = true; $("app").inert = false; returnTo?.focus?.({preventScroll: true}); returnTo = null; }
$("shade").onclick = closeAll; document.querySelectorAll("[data-close]").forEach(b => b.onclick = closeAll);

const words = [[1.5, "I want my evening back"], [2.4, "Barely a scare"], [3.2, "It was alright"], [3.9, "Good fun"], [4.5, "Really got me"], [5, "Slept with the lights on"]];
function paintRating() {
  const v = Number($("range").value); $("rateValue").textContent = v.toFixed(1);
  $("fillRect").setAttribute("width", v * 24); $("rateWord").textContent = words.find(([top]) => v <= top)[1];
}
$("range").oninput = () => { paintRating(); Sound.play("tick"); };
function openRating(movie, value = 3) { closeAll(); state.rating = movie; $("rateTitle").textContent = movie.title; $("range").value = value; paintRating(); open("rate"); }
$("rate").onsubmit = e => {
  e.preventDefault(); const m = state.rating, r = Number($("range").value); closeAll();
  if (state.cards[0]?.movie.id === m.id) answer("watched", 0, r); else { Sound.play("watched"); save(m, "watched", r); toast(`${m.title}: ${r.toFixed(1)}`); }
};
async function count() { try { const me = await api("/api/me"); $("cryptCount").textContent = me.saved.length; return me; } catch (e) { trouble(e); } }
function shelf(items) {
  const grid = el("div", "grid");
  for (const m of items) {
    const b = el("button", "mini"), pic = el("span", "pic"), img = el("img"), text = el("span", "", m.title);
    img.src = m.poster; img.alt = ""; img.loading = "lazy"; img.onerror = () => img.remove(); pic.append(img);
    if (m.rating) pic.append(el("span", "num", m.rating.toFixed(1)));
    text.append(el("small", "", [m.year, m.imdb && "IMDb " + m.imdb.toFixed(1)].filter(Boolean).join("  ·  ")));
    b.append(pic, text); b.setAttribute("aria-label", "Rate " + m.title); b.onclick = () => openRating(m, m.rating || 3); grid.append(b);
  }
  return grid;
}
$("openCrypt").onclick = async () => {
  await state.saving; const me = await count(); if (!me) return;
  const body = $("cryptBody"); body.replaceChildren();
  const part = (title, ...nodes) => body.append(el("h3", "", title), ...nodes);
  part("Waiting to be watched", me.saved.length ? shelf(me.saved) : el("p", "", "Nothing buried yet. Save a film and it rests here until you're brave enough. Tap it once you've seen it to rate it."));
  if (me.liked.length) part("You liked the look of", shelf(me.liked));
  if (me.watched.length) part("Seen and rated", shelf(me.watched));
  if (me.taste.likes.length) {
    const list = (items, cls) => { const u = el("ul", "words" + cls); items.forEach(x => u.append(el("li", "", x))); return u; };
    part("Your taste so far", list(me.taste.likes.map(x => x.name), ""));
    if (me.taste.dislikes.length) body.append(list(["Less keen on:", ...me.taste.dislikes.map(x => x.name)], " no"));
  }
  part("Am I any good at this?", el("p", "", me.score ? `Over ${me.score.count} ratings, my guesses missed by ${me.score.brain} on average. IMDb's score missed by ${me.score.crowd}.${me.score.count < 10 ? " Too few to trust yet." : ""}` : "Rate films you've seen and I'll check my guesses against you."));
  open("crypt");
};

// ---------- filters ----------
function filtersChanged() {
  try { localStorage.setItem("filters", JSON.stringify(filters)); } catch {}
  const n = filters.country.length + filters.decade.length + filters.kind.length + (filters.abroad ? 1 : 0) + (filters.min_imdb ? 1 : 0) + (filters.weirdness !== "mixed" ? 1 : 0);
  $("filterCount").textContent = n; $("filterCount").hidden = !n;
  drawFilters(); refill(true);
}
function drawFilters() {
  const lib = state.lib, body = $("filterBody"); if (!lib) return;
  const focus = document.activeElement?.dataset?.key; body.replaceChildren();
  const group = (title, options, note) => {
    const box = el("div", "opts");
    for (const [label, on, pick, extra] of options) { const b = el("button", "", label); b.type = "button"; b.dataset.key = title + label; if (extra) b.append(el("small", "", extra)); if (on != null) b.setAttribute("aria-pressed", on); b.onclick = pick; box.append(b); }
    body.append(el("h3", "", title), box); if (note) body.append(el("p", "note", note));
  };
  const toggle = (key, value) => () => { filters[key] = filters[key].includes(value) ? filters[key].filter(v => v !== value) : [...filters[key], value]; if (key === "country") filters.abroad = false; filtersChanged(); };
  group("How weird?", [["classics", "The famous ones"], ["mixed", "A mix"], ["weird", "Weird shit only"]].map(([k, name]) => [name, filters.weirdness === k, () => { filters.weirdness = k; filtersChanged(); }]));
  const some = state.allCountries ? lib.countries : lib.countries.filter((c, i) => i < 18 || filters.country.includes(c.name));
  group("Where from?", [["Anywhere", !filters.abroad && !filters.country.length, () => { filters.abroad = false; filters.country = []; filtersChanged(); }],
    ["Anywhere but America", filters.abroad, () => { filters.abroad = !filters.abroad; filters.country = []; filtersChanged(); }, lib.abroad.toLocaleString()],
    ...some.map(c => [c.name, filters.country.includes(c.name), toggle("country", c.name), c.films.toLocaleString()]),
    ...(some.length < lib.countries.length ? [[`All ${lib.countries.length} countries`, null, () => { state.allCountries = true; drawFilters(); }]] : [])]);
  group("What kind?", lib.kinds.map(k => [k.name, filters.kind.includes(k.key), toggle("kind", k.key)]));
  group("When?", lib.decades.filter(d => d >= 1920).map(d => [d + "s", filters.decade.includes(d), toggle("decade", d)]));
  body.append(el("h3", "", "Lowest IMDb score"));
  const row = el("div", "slide"), input = el("input"), value = el("b"), say = () => value.textContent = Number(input.value) ? Number(input.value).toFixed(1) + "+" : "Any";
  Object.assign(input, {type: "range", min: 0, max: 8.5, step: .5, value: filters.min_imdb, disabled: !lib.rated}); input.setAttribute("aria-label", "Lowest IMDb score"); say();
  input.oninput = () => { say(); Sound.play("tick"); }; input.onchange = () => { filters.min_imdb = Number(input.value); filtersChanged(); };
  row.append(input, value); body.append(row); if (!lib.rated) body.append(el("p", "note", "Scores are still on their way."));
  if (focus) [...body.querySelectorAll("button")].find(b => b.dataset.key === focus)?.focus({preventScroll: true});
}
$("openFilters").onclick = () => { drawFilters(); open("filters"); };
$("clear").onclick = () => { filters = noFilters(); filtersChanged(); };
$("sound").setAttribute("aria-pressed", Sound.on);
$("sound").onclick = () => $("sound").setAttribute("aria-pressed", Sound.toggle());

// ---------- the library, which grows while you swipe ----------
async function drawWall() {
  try {
    const posters = await api("/api/wall"); $("wall").replaceChildren(...posters.map(src => { const i = el("img"); i.alt = ""; i.onerror = () => i.style.visibility = "hidden"; i.src = src; return i; }));
  } catch {}
}
async function watchLibrary() {
  let lib; try { lib = await api("/api/library"); } catch { return setTimeout(watchLibrary, 8000); }
  const before = state.lib; state.lib = lib;
  if (before && (before.films !== lib.films || before.rated !== lib.rated)) {
    if (!before.rated && lib.rated) { toast("IMDb scores are in"); drawWall(); refill(true); } else refill();
  }
  if (!before || before.films !== lib.films || before.rated !== lib.rated) if ($("filters").hidden) drawFilters();
  $("progress").textContent = lib.building ? lib.message + (lib.total ? ` ${Math.round(lib.done / lib.total * 100)}%` : "")
    : lib.error ? "Couldn't fetch more films. Restart to try again." : `${lib.films.toLocaleString()} films`;
  if (lib.building || !before) setTimeout(watchLibrary, 4000);
}
drawWall(); watchLibrary(); count(); filtersChanged();
