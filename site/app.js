// Mitä sitä söisi – selainversio GitHub Pagesia varten. Reseptikirjasto on salattu
// (data.bin, ks. webapp/pages.py), ja ruokalista ja "ei jatkossa" -merkinnät tallentuvat
// tämän selaimen localStorageen. Sivut: #/ (ruokalista), #/reseptit, #/piilotetut,
// #/resepti/ID ja #/jaa?lista=... (jaetun ruokalistan tuonti).

import { forgetKey, openWithPassword, openWithStoredKey, rememberKey } from "./vault.js";
import * as P from "./planner.js";
import { facets, filterRecipes } from "./library.js";

const STATE_KEY = "mss-tila-v1";
const PAGE_SIZE = 40;
const TIME_CHOICES = [20, 30, 45, 60, 90];

let library = null;
let byId = new Map();
let state = loadState();
let flash = null; // { text, undo }
let shown = PAGE_SIZE;

// --- apufunktiot ------------------------------------------------------------------------------

/** Luo elementin. Tekstit lisätään tekstisolmuina, joten reseptien sisältö ei voi olla HTML:ää. */
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs ?? {})) {
    if (value == null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

function safeUrl(url) {
  return /^https?:\/\//i.test(url ?? "") ? url : null;
}

function minutes(value) {
  if (!value) return null;
  const hours = Math.floor(value / 60);
  const mins = value % 60;
  return hours && mins ? `${hours} h ${mins} min` : hours ? `${hours} h` : `${mins} min`;
}

function meta(r, ...extra) {
  return [r.course || "Ruokalaji ei tiedossa", minutes(r.time), ...extra].filter(Boolean).join(" · ");
}

function loadState() {
  try {
    return { ...P.emptyState(), ...JSON.parse(localStorage.getItem(STATE_KEY) ?? "{}") };
  } catch {
    return P.emptyState();
  }
}

function saveState() {
  localStorage.setItem(STATE_KEY, JSON.stringify(state));
}

const pool = () => P.buildPool(library.recipes, state.hidden);
const isHidden = (id) => state.hidden.includes(id);

/** Muuttaa tilaa, tallentaa ja piirtää sivun uudelleen. */
function act(change, message = null) {
  flash = message;
  change();
  saveState();
  render();
}

function route() {
  const [path, query = ""] = location.hash.replace(/^#/, "").split("?");
  return { path: path || "/", params: new URLSearchParams(query) };
}

// --- sivut ---------------------------------------------------------------------------------------

function flashView() {
  if (!flash) return [];
  const { text, undo } = flash;
  return [h("div", { class: "flash", role: "status" }, h("span", {}, text),
    undo ? h("button", { class: "link", onclick: () => act(undo) }, "Kumoa") : null)];
}

function thumb(r) {
  const src = safeUrl(r.image);
  return src
    ? h("img", { class: "thumb", src, alt: "", loading: "lazy", referrerpolicy: "no-referrer" })
    : h("span", { class: "thumb", "aria-hidden": "true" });
}

function planView() {
  const items = state.plan?.items ?? [];
  const available = pool();
  const draw = () => act(() => P.newPlan(state, pool(), Math.random));
  if (!items.length) {
    return h("section", { class: "hero" },
      h("h1", {}, "Mitä sitä söisi?"),
      h("p", {}, "Arvotaan kolme ruokaa reseptikirjastosta. Mieluisat voi lukita ja loput arpoa uudelleen."),
      h("button", { class: "big", onclick: draw }, "Ruoka loppui – suunnittele seuraavat"),
      h("p", { class: "hint" }, `Arvonnassa mukana ${available.size} ruokaa.`));
  }
  return h("section", {},
    h("h1", {}, "Seuraavat ruoat"),
    h("ol", { class: "plan" }, items.map(slotView)),
    h("div", { class: "plan-actions" },
      items.some((it) => !it.locked)
        ? h("button", { onclick: () => act(() => P.reroll(state, pool(), Math.random)) }, "Arvo lukitsemattomat uudelleen")
        : null,
      items.length < P.MAX_ITEMS
        ? h("button", { class: "secondary", onclick: () => act(() => P.add(state, pool(), Math.random)) }, "+ Lisää ruoka")
        : null,
      h("button", { class: "secondary", onclick: sharePlan }, "Jaa lista")),
    h("section", { class: "plan-new" },
      h("button", {
        class: "secondary",
        onclick: () => confirm("Arvotaanko kokonaan uusi ruokalista? Nykyinen lista korvataan.") && draw(),
      }, "Ruoka loppui – suunnittele seuraavat"),
      h("p", { class: "hint" }, `Arvonnassa mukana ${available.size} ruokaa. Kahden edellisen listan ruokia `
        + "vältetään. Ruokalista tallentuu tähän selaimeen; toiselle laitteelle sen saa Jaa lista -napilla.")));
}

function slotView(it) {
  const r = it.recipe != null ? byId.get(it.recipe) : null;
  const hidden = r && isHidden(r.id);
  const reroll = () => act(() => P.reroll(state, pool(), Math.random, [it.id]));
  return h("li", { class: `slot${it.locked ? " locked" : ""}`, id: `paikka-${it.id}` },
    r
      ? h("a", { class: "slot-main", href: `#/resepti/${r.id}?from=${encodeURIComponent("#/")}` },
        thumb(r),
        h("span", { class: "slot-text" },
          h("span", { class: "card-title" }, r.name),
          h("span", { class: "meta" }, meta(r, r.servings)),
          r.tags.length
            ? h("span", { class: "chips" }, r.tags.map((t) => h("span", { class: "chip" }, P.CHOICE_LABELS[t].toLowerCase())))
            : null,
          hidden ? h("span", { class: "badge" }, "Merkitty: ei jatkossa") : null))
      : h("p", { class: "slot-empty" }, "Tähän ei löytynyt reseptiä. Vaihda rajausta tai arvo uudelleen."),
    h("div", { class: "slot-controls" },
      h("form", { onsubmit: (e) => { e.preventDefault(); reroll(); } },
        h("select", {
          "aria-label": "Mitä tähän arvotaan",
          disabled: it.locked,
          onchange: (e) => act(() => P.setChoice(state, pool(), Math.random, it.id, e.target.value)),
        }, P.CHOICES.map(([key, label]) => h("option", { value: key, selected: key === it.choice }, label))),
        h("button", { class: "secondary", disabled: it.locked }, "Vaihda")),
      h("button", {
        class: "secondary",
        "aria-pressed": String(it.locked),
        onclick: () => act(() => P.toggleLock(state, it.id)),
      }, it.locked ? "Lukittu ✓" : "Lukitse")),
    h("div", { class: "slot-extra" },
      r && !hidden
        ? h("button", {
          class: "link",
          title: "Merkitse ruoka: ei jatkossa, ja arvo tilalle uusi",
          onclick: () => act(() => { P.hide(state, r.id); P.replace(state, pool(), Math.random, it.id); },
            { text: `Ei jatkossa: ${r.name}`, undo: () => P.restore(state, r.id) }),
        }, "Ei jatkossa")
        : null,
      h("button", { class: "link", onclick: () => act(() => P.remove(state, it.id)) }, "Poista listalta")));
}

async function sharePlan() {
  const url = `${location.origin}${location.pathname}#/jaa?lista=${P.encodePlan(state.plan)}`;
  if (navigator.share) {
    try {
      await navigator.share({ title: "Ruokalista", url });
    } catch {
      // jakaminen peruttiin
    }
    return;
  }
  try {
    await navigator.clipboard.writeText(url);
    flash = { text: "Linkki kopioitu. Avaa se toisella laitteella, niin ruokalista siirtyy sinne." };
  } catch {
    flash = { text: `Avaa tämä linkki toisella laitteella: ${url}` };
  }
  render();
}

function shareView(params) {
  const items = P.decodePlan(params.get("lista") ?? "", byId);
  return h("section", {},
    h("h1", {}, "Jaettu ruokalista"),
    items.length
      ? h("ol", {}, items.map((it) => h("li", {}, it.recipe != null ? byId.get(it.recipe).name : "(tyhjä paikka)")))
      : h("p", {}, "Linkissä ei ole ruokia."),
    h("p", { class: "hint" }, "Tuodaanko tämä ruokalista tähän selaimeen? Nykyinen listasi korvataan."),
    h("div", { class: "plan-actions" },
      items.length
        ? h("button", {
          onclick: () => {
            P.importPlan(state, items);
            saveState();
            location.hash = "#/";
          },
        }, "Tuo ruokalista")
        : null,
      h("a", { href: "#/" }, "Peruuta")));
}

function listView(status, path, params) {
  const filters = {
    q: params.get("q") ?? "",
    course: params.get("course") ?? "",
    maxTime: Number(params.get("max_time")) || null,
    source: params.get("source") ?? "",
    diets: params.getAll("diet"),
    status,
  };
  const inView = library.recipes.filter((r) => (status === "hidden") === isHidden(r.id));
  const options = facets(inView);
  const rows = filterRecipes(library.recipes, filters, state.hidden);
  const anyFilter = filters.course || filters.maxTime || filters.source || filters.diets.length;

  const submit = (e) => {
    e.preventDefault();
    const query = new URLSearchParams();
    for (const [key, value] of new FormData(e.target)) if (value) query.append(key, value);
    const qs = query.toString();
    location.hash = `#${path}${qs ? `?${qs}` : ""}`;
  };
  const select = (name, label, first, choices, current) =>
    h("label", {}, label,
      h("select", { name },
        h("option", { value: "" }, first),
        choices.map(([value, text]) => h("option", { value, selected: String(value) === String(current ?? "") }, text))));

  const form = h("form", { class: "filters", onsubmit: submit },
    h("input", {
      type: "search", name: "q", value: filters.q,
      placeholder: "Hae nimellä tai raaka-aineella", "aria-label": "Hae nimellä tai raaka-aineella",
    }),
    h("details", { open: Boolean(anyFilter) },
      h("summary", {}, "Suodattimet"),
      h("div", { class: "filter-grid" },
        select("course", "Ruokalaji", "Kaikki",
          options.courses.map(([course, n]) => [course ?? "-", `${course ?? "Ei tiedossa"} (${n})`]), filters.course),
        select("max_time", "Valmistusaika", "Mikä tahansa",
          TIME_CHOICES.map((t) => [t, `enintään ${minutes(t)}`]), filters.maxTime),
        select("source", "Lähde", "Kaikki", options.sources.map(([s, n]) => [s, `${s} (${n})`]), filters.source),
        options.diets.length
          ? h("fieldset", {},
            h("legend", {}, "Ruokavalio"),
            options.diets.map(([diet, n]) => h("label", { class: "check" },
              h("input", { type: "checkbox", name: "diet", value: diet, checked: filters.diets.includes(diet) }),
              ` ${diet[0].toUpperCase()}${diet.slice(1)} (${n})`)),
            h("p", { class: "hint" }, "Ruokavaliot ovat lähteen ilmoittamia, ja ne puuttuvat osasta reseptejä."))
          : null)),
    h("div", { class: "filter-actions" },
      h("button", { type: "submit" }, "Hae"),
      params.toString() ? h("a", { href: `#${path}` }, "Tyhjennä") : null));

  const here = location.hash || `#${path}`;
  return h("section", {},
    h("h1", {}, status === "hidden" ? "Ei jatkossa" : "Reseptit"),
    status === "hidden"
      ? h("p", { class: "hint" }, "Täällä ovat reseptit, jotka on merkitty \"ei jatkossa\" tässä selaimessa. "
        + "Ne eivät tule arvontaan, mutta ne voi palauttaa.")
      : null,
    form,
    h("p", { class: "result-count" }, rows.length ? `${rows.length} reseptiä` : "Ei reseptejä näillä ehdoilla."),
    h("ul", { class: "cards" }, rows.slice(0, shown).map((r) => h("li", { class: "card" },
      h("a", { class: "card-main", href: `#/resepti/${r.id}?from=${encodeURIComponent(here)}` },
        h("span", { class: "card-title" }, r.name),
        h("span", { class: "meta" }, meta(r, r.source)),
        r.diets.length ? h("span", { class: "chips" }, r.diets.map((d) => h("span", { class: "chip" }, d))) : null),
      status === "hidden"
        ? h("button", {
          class: "secondary",
          onclick: () => act(() => P.restore(state, r.id), { text: `Palautettu: ${r.name}` }),
        }, "Palauta")
        : h("button", {
          class: "secondary",
          title: "Merkitse: ei jatkossa",
          onclick: () => act(() => P.hide(state, r.id),
            { text: `Ei jatkossa: ${r.name}`, undo: () => P.restore(state, r.id) }),
        }, "Ei jatkossa")))),
    rows.length > shown
      ? h("div", { class: "pager" }, h("button", {
        class: "secondary",
        onclick: () => { shown += PAGE_SIZE; render(); },
      }, `Näytä lisää (${rows.length - shown})`))
      : null);
}

function recipeView(id, params) {
  const r = byId.get(id);
  if (!r) return h("p", {}, "Reseptiä ei löytynyt. ", h("a", { href: "#/reseptit" }, "Reseptilistaan"));
  const from = params.get("from");
  const back = from?.startsWith("#/") ? from : "#/reseptit";
  const hidden = isHidden(r.id);
  const inPlan = P.planRecipeIds(state).has(r.id);
  const source = safeUrl(r.url);
  const photo = safeUrl(r.image);

  let group = null;
  const ingredients = [];
  for (const i of r.ingredients) {
    if (i.g !== group) {
      group = i.g;
      if (group) ingredients.push(h("li", { class: "group" }, group));
    }
    ingredients.push(h("li", {}, h("label", { class: "check" }, h("input", { type: "checkbox" }), ` ${i.t}`)));
  }
  let section = null;
  const steps = [];
  for (const s of r.steps) {
    if (s.s !== section) {
      section = s.s;
      if (section) steps.push(h("li", { class: "group" }, section));
    }
    steps.push(h("li", {}, s.t));
  }
  const addToPlan = () => act(() => {
    if (P.add(state, pool(), Math.random, r.id) == null) {
      flash = { text: `Ruokalistalla voi olla enintään ${P.MAX_ITEMS} ruokaa.` };
    }
  }, { text: `Lisätty ruokalistalle: ${r.name}` });

  return h("article", { class: "recipe" },
    h("a", { class: "back", href: back }, "← Takaisin"),
    h("h1", {}, r.name),
    hidden ? h("p", { class: "badge" }, "Merkitty: ei jatkossa") : null,
    h("p", { class: "meta" }, meta(r, r.servings)),
    h("p", { class: "meta" }, "Lähde: ",
      source ? h("a", { href: source, target: "_blank", rel: "noopener noreferrer" }, `${r.source} ↗`) : r.source),
    inPlan
      ? h("p", { class: "plan-status" }, h("a", { href: "#/" }, "Ruokalistalla ✓"))
      : !hidden ? h("p", { class: "plan-status" }, h("button", { onclick: addToPlan }, "Lisää ruokalistalle")) : null,
    r.diets.length ? h("p", { class: "chips" }, r.diets.map((d) => h("span", { class: "chip" }, d))) : null,
    photo ? h("img", { class: "photo", src: photo, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null,
    r.description ? h("p", { class: "description" }, r.description) : null,
    h("section", {}, h("h2", {}, "Ainekset"),
      ingredients.length ? h("ul", { class: "ingredients" }, ingredients) : h("p", { class: "hint" }, "Lähde ei ilmoita aineksia.")),
    h("section", {}, h("h2", {}, "Valmistus"),
      steps.length
        ? h("ol", { class: "steps" }, steps)
        : h("p", { class: "hint" }, "Ohje: ", source ? h("a", { href: source, target: "_blank", rel: "noopener noreferrer" }, "katso alkuperäinen resepti ↗") : "ei saatavilla")),
    h("section", { class: "actions" },
      hidden
        ? h("button", { onclick: () => act(() => P.restore(state, r.id), { text: `Palautettu: ${r.name}` }) }, "Palauta reseptilistaan")
        : h("button", {
          class: "secondary",
          onclick: () => act(() => P.hide(state, r.id), { text: `Ei jatkossa: ${r.name}`, undo: () => P.restore(state, r.id) }),
        }, "Ei jatkossa"),
      h("p", { class: "hint" }, "\"Ei jatkossa\" piilottaa reseptin tässä selaimessa, ja sen voi palauttaa.")));
}

function updateNav(path) {
  for (const link of document.querySelectorAll("#nav a")) {
    if (link.dataset.route === path) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const hiddenCount = library.recipes.filter((r) => isHidden(r.id)).length;
  document.getElementById("count-active").textContent = library.recipes.length - hiddenCount;
  document.getElementById("count-hidden").textContent = hiddenCount;
}

function render() {
  const { path, params } = route();
  let view;
  if (path === "/") view = planView();
  else if (path === "/reseptit") view = listView("active", path, params);
  else if (path === "/piilotetut") view = listView("hidden", path, params);
  else if (path.startsWith("/resepti/")) view = recipeView(Number(path.split("/")[2]), params);
  else if (path === "/jaa") view = shareView(params);
  else view = h("p", {}, "Sivua ei löytynyt. ", h("a", { href: "#/" }, "Ruokalistaan"));
  document.getElementById("app").replaceChildren(...flashView(), view);
  updateNav(path);
}

// --- käynnistys ja salasana ---------------------------------------------------------------------

function open(lib) {
  library = lib;
  byId = new Map(lib.recipes.map((r) => [r.id, r]));
  document.body.classList.remove("locked");
  const foot = document.getElementById("foot");
  foot.replaceChildren(
    `Reseptit päivitetty ${new Date(lib.generated).toLocaleDateString("fi-FI")}. `,
    h("button", { class: "link", onclick: () => { forgetKey(); location.reload(); } }, "Unohda salasana tältä laitteelta"));
  foot.hidden = false;
  window.addEventListener("hashchange", () => {
    flash = null;
    shown = PAGE_SIZE;
    render();
    window.scrollTo(0, 0);
  });
  render();
}

function showUnlock(buffer, error = null) {
  document.body.classList.add("locked");
  const password = h("input", { type: "password", autocomplete: "current-password", required: true });
  const remember = h("input", { type: "checkbox", checked: true });
  const button = h("button", { type: "submit" }, "Avaa");
  const form = h("form", {
    class: "unlock",
    onsubmit: async (e) => {
      e.preventDefault();
      button.disabled = true;
      button.textContent = "Avataan…";
      try {
        const { library: lib, key } = await openWithPassword(buffer, password.value);
        await rememberKey(key, remember.checked);
        open(lib);
      } catch (err) {
        showUnlock(buffer, err?.name === "OperationError"
          ? "Väärä salasana."
          : `Avaaminen epäonnistui: ${err?.message ?? err}. Kokeile uudempaa selainta.`);
      }
    },
  },
  h("h1", {}, "Mitä sitä söisi?"),
  h("p", {}, "Reseptikirjasto on suojattu salasanalla."),
  error ? h("p", { class: "error", role: "alert" }, error) : null,
  h("label", {}, "Salasana", password),
  h("label", { class: "check" }, remember, " Muista tällä laitteella"),
  button);
  document.getElementById("app").replaceChildren(form);
  password.focus();
}

async function start() {
  let buffer;
  try {
    const response = await fetch("data.bin", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    buffer = await response.arrayBuffer();
  } catch (err) {
    document.getElementById("app").replaceChildren(
      h("p", {}, `Reseptikirjaston lataus epäonnistui (${err.message}).`));
    return;
  }
  const lib = await openWithStoredKey(buffer);
  if (lib) open(lib);
  else showUnlock(buffer);
}

start();
