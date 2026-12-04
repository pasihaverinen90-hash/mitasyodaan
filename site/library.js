// Reseptien haku ja suodatus selaimessa. Vastaa Flask-version hakua (collector/db.py).

// Hakusana -> nimen tai aineksen osat, joita ei lasketa osumaksi (kana ≠ porkkana, kananmuna).
const FALSE_FRIENDS = {
  kana: ["kananmun", "porkkan"],
  muna: ["munakoiso"],
  kala: ["kalakastike", "kalaliemi"],
};

function matchesWord(recipe, word) {
  const exclusions = FALSE_FRIENDS[word] ?? [];
  const ok = (text) => text.includes(word) && !exclusions.some((x) => text.includes(x));
  return ok(recipe.name.toLowerCase()) || recipe.ingredients.some((i) => ok(i.n ?? ""));
}

/**
 * Suodattimet: q (sanat, jokaisen pitää löytyä nimestä tai aineksista), course ("-" = ei tiedossa),
 * maxTime (min), source, diets (kaikkien pitää täsmätä), status ("active" tai "hidden").
 */
export function filterRecipes(recipes, filters, hidden) {
  const hiddenSet = new Set(hidden);
  const words = (filters.q ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const diets = filters.diets ?? [];
  return recipes.filter((r) =>
    (filters.status === "hidden" ? hiddenSet.has(r.id) : !hiddenSet.has(r.id))
    && words.every((w) => matchesWord(r, w))
    && (!filters.course || (filters.course === "-" ? !r.course : r.course === filters.course))
    && (!filters.maxTime || (r.time != null && r.time <= filters.maxTime))
    && (!filters.source || r.source === filters.source)
    && diets.every((d) => r.diets.includes(d)));
}

function counted(values) {
  const counts = new Map();
  for (const v of values) counts.set(v, (counts.get(v) ?? 0) + 1);
  return [...counts].sort(([a], [b]) => (a == null) - (b == null) || String(a ?? "").localeCompare(String(b ?? ""), "fi"));
}

/** Suodattimien vaihtoehdot ja määrät: ruokalajit (null = ei tiedossa), lähteet, ruokavaliot. */
export function facets(recipes) {
  return {
    courses: counted(recipes.map((r) => r.course ?? null)),
    sources: counted(recipes.map((r) => r.source)),
    diets: counted(recipes.flatMap((r) => r.diets)),
  };
}
