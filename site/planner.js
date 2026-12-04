// Ruokalistan arvonta selaimessa. Säännöt ovat samat kuin Flask-versiossa (webapp/planner.py):
// 1) arvottu ruoka vaihtuu, 2) kahden edellisen listan ruokia ei toisteta,
// 3) listalle eri pääraaka-aineita. Ehtoja kevennetään vain, jos sopivia ei muuten ole.
// Tila on tavallinen olio, jonka app.js tallentaa selaimen localStorageen.

export const CHOICES = [
  ["", "Mikä vain"], ["kana", "Kana"], ["jauheliha", "Jauheliha"], ["liha", "Liha"],
  ["kala", "Kala"], ["kasvis", "Kasvisruoka"], ["keitto", "Keitto"],
];
export const CHOICE_LABELS = Object.fromEntries(CHOICES);
export const DEFAULT_COUNT = 3;
export const MAX_ITEMS = 7;
export const RECENT_PLANS = 2;

export function emptyState() {
  return { plan: null, history: [], hidden: [], nextId: 1 };
}

/** Arvottavat reseptit: ruoaksi kelpaavat (meal), joita ei ole merkitty "ei jatkossa". */
export function buildPool(recipes, hidden) {
  const hiddenSet = new Set(hidden);
  const pool = new Map();
  for (const r of recipes) {
    if (r.meal && !hiddenSet.has(r.id)) pool.set(r.id, new Set(r.tags));
  }
  return pool;
}

export function pick(pool, choice, taken, previous, recent, used, rng) {
  const candidates = [...pool.keys()]
    .filter((id) => !taken.has(id) && (!choice || pool.get(id).has(choice)))
    .sort((a, b) => a - b);
  const changed = candidates.filter((id) => !previous.has(id));
  const fresh = changed.filter((id) => !recent.has(id));
  const varied = (group) => group.filter((id) => ![...pool.get(id)].some((t) => t !== choice && used.has(t)));
  for (const group of [varied(fresh), fresh, varied(changed), changed, candidates]) {
    if (group.length) return group[Math.floor(rng() * group.length)];
  }
  return null;
}

export function slot(state, slotId) {
  return state.plan?.items.find((it) => it.id === slotId) ?? null;
}

export function planRecipeIds(state) {
  return new Set((state.plan?.items ?? []).map((it) => it.recipe).filter((id) => id != null));
}

/** Arpoo paikat uudelleen: annetut tai kaikki lukitsemattomat. Lukittuja ei muuteta. */
export function reroll(state, pool, rng, slotIds = null) {
  const items = state.plan?.items ?? [];
  const targets = items.filter((it) => !it.locked && (slotIds === null || slotIds.includes(it.id)));
  if (!targets.length) return;
  const targetIds = new Set(targets.map((it) => it.id));
  const chosen = new Map(items.filter((it) => !targetIds.has(it.id)).map((it) => [it.id, it.recipe]));
  const previous = new Set(targets.map((it) => it.recipe).filter((id) => id != null));
  const recent = new Set(state.history.flat());
  for (const it of targets) {
    const taken = new Set([...chosen.values()].filter((id) => id != null));
    const used = new Set([...taken].flatMap((id) => [...(pool.get(id) ?? [])]));
    it.recipe = pick(pool, it.choice, taken, previous, recent, used, rng);
    chosen.set(it.id, it.recipe);
  }
}

function newSlot(state, recipe = null, locked = false) {
  return { id: state.nextId++, recipe, choice: "", locked };
}

function archive(state) {
  const ids = (state.plan?.items ?? []).map((it) => it.recipe).filter((id) => id != null);
  if (ids.length) state.history = [ids, ...state.history].slice(0, RECENT_PLANS);
}

/** "Ruoka loppui – suunnittele seuraavat": nykyinen lista historiaan ja uusi arvonta. */
export function newPlan(state, pool, rng, count = DEFAULT_COUNT) {
  archive(state);
  state.plan = { items: Array.from({ length: count }, () => newSlot(state)) };
  reroll(state, pool, rng);
}

export function setChoice(state, pool, rng, slotId, choice) {
  if (!(choice in CHOICE_LABELS)) throw new Error(`Tuntematon rajaus: ${choice}`);
  const it = slot(state, slotId);
  if (!it) return;
  it.choice = choice;
  reroll(state, pool, rng, [slotId]);
}

export function toggleLock(state, slotId) {
  const it = slot(state, slotId);
  if (it) it.locked = !it.locked;
}

/** Avaa lukituksen ja arpoo paikkaan uuden ruoan. */
export function replace(state, pool, rng, slotId) {
  const it = slot(state, slotId);
  if (!it) return;
  it.locked = false;
  reroll(state, pool, rng, [slotId]);
}

export function remove(state, slotId) {
  if (state.plan) state.plan.items = state.plan.items.filter((it) => it.id !== slotId);
}

/** Lisää paikan: annettu resepti lukittuna, muuten arvottu. null, jos lista on täynnä. */
export function add(state, pool, rng, recipeId = null) {
  if (!state.plan) state.plan = { items: [] };
  if (recipeId != null) {
    const existing = state.plan.items.find((it) => it.recipe === recipeId);
    if (existing) return existing.id;
  }
  if (state.plan.items.length >= MAX_ITEMS) return null;
  const it = newSlot(state, recipeId, recipeId != null);
  state.plan.items.push(it);
  if (recipeId == null) reroll(state, pool, rng, [it.id]);
  return it.id;
}

export function hide(state, recipeId) {
  if (!state.hidden.includes(recipeId)) state.hidden.push(recipeId);
}

export function restore(state, recipeId) {
  state.hidden = state.hidden.filter((id) => id !== recipeId);
}

// Jakolinkki: paikat pilkuin eroteltuina, esim. "12~kana!,45,,78"
// (reseptin id, ~rajaus, ! = lukittu; tyhjä id = tyhjä paikka).
export function encodePlan(plan) {
  return (plan?.items ?? [])
    .map((it) => `${it.recipe ?? ""}${it.choice ? `~${it.choice}` : ""}${it.locked ? "!" : ""}`)
    .join(",");
}

export function decodePlan(text, knownIds) {
  const items = [];
  for (const part of String(text).split(",").slice(0, MAX_ITEMS)) {
    const m = /^(\d*)(?:~([a-z]+))?(!)?$/.exec(part.trim());
    if (!m) continue;
    const recipe = m[1] ? Number(m[1]) : null;
    items.push({
      recipe: recipe != null && knownIds.has(recipe) ? recipe : null,
      choice: m[2] && m[2] in CHOICE_LABELS ? m[2] : "",
      locked: Boolean(m[3]),
    });
  }
  return items;
}

/** Korvaa oman ruokalistan jaetulla (nykyinen lista siirtyy historiaan). */
export function importPlan(state, items) {
  archive(state);
  state.plan = { items: items.map((it) => ({ ...newSlot(state), ...it })) };
}
