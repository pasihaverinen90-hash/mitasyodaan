// Selainversion (site/) logiikan testit: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";

import * as P from "../../site/planner.js";
import { facets, filterRecipes } from "../../site/library.js";

function seeded(seed) { // mulberry32
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const recipe = (id, name, tags, meal = true, extra = {}) => ({
  id, name, tags, meal, course: "Pääruoat", time: 30, source: "Testi", diets: [], ingredients: [], steps: [], ...extra,
});
const RECIPES = [
  recipe(1, "Kanakastike", ["kana"]), recipe(2, "Uunikana", ["kana"]), recipe(3, "Chicken taco", ["kana"]),
  recipe(4, "Makaronilaatikko", ["jauheliha"]), recipe(5, "Uunilohi", ["kala"]),
  recipe(6, "Porkkanasosekeitto", ["kasvis", "keitto"], true, { course: "Keitot" }),
  recipe(7, "Mustikkamuffinssit", ["kasvis"], false, { course: null }),
];
const MEALS = new Set([1, 2, 3, 4, 5, 6]);
const ids = (state) => state.plan.items.map((it) => it.recipe);

function planned(seed = 0, count = 3) {
  const state = P.emptyState();
  const pool = P.buildPool(RECIPES, state.hidden);
  P.newPlan(state, pool, seeded(seed), count);
  return { state, pool };
}

test("arvonnassa vain ruoat, ei piilotettuja", () => {
  assert.deepEqual([...P.buildPool(RECIPES, [2]).keys()].sort(), [1, 3, 4, 5, 6]);
});

test("uusi lista: eri ruoat ja eri pääraaka-aineet", () => {
  for (let seed = 0; seed < 30; seed++) {
    const { state, pool } = planned(seed);
    const got = ids(state);
    assert.equal(new Set(got).size, 3);
    assert.ok(got.every((id) => MEALS.has(id)));
    const tags = got.map((id) => pool.get(id));
    for (let i = 0; i < 3; i++) {
      for (let j = i + 1; j < 3; j++) assert.ok(![...tags[i]].some((t) => tags[j].has(t)), `siemen ${seed}: ${got}`);
    }
  }
});

test("lukittu pysyy, lukitsematon vaihtuu", () => {
  const { state, pool } = planned();
  const [first, second] = state.plan.items;
  P.toggleLock(state, first.id);
  const before = [first.recipe, second.recipe];
  for (let seed = 0; seed < 10; seed++) {
    P.reroll(state, pool, seeded(seed));
    assert.equal(first.recipe, before[0]);
  }
  const old = second.recipe;
  P.reroll(state, pool, seeded(99), [second.id]);
  assert.notEqual(second.recipe, old);
});

test("edellisen listan ruokia vältetään, ja vaihto antaa aina eri ruoan", () => {
  const { state, pool } = planned();
  const first = new Set(ids(state));
  P.newPlan(state, pool, seeded(1));
  assert.ok(ids(state).every((id) => !first.has(id)));
  const it = state.plan.items[0];
  for (let seed = 0; seed < 10; seed++) {
    const before = it.recipe;
    P.reroll(state, pool, seeded(seed), [it.id]);
    assert.notEqual(it.recipe, before);
  }
});

test("rajaus", () => {
  const { state, pool } = planned(0, 1);
  const first = state.plan.items[0].id;
  P.setChoice(state, pool, seeded(0), first, "keitto");
  assert.deepEqual(ids(state), [6]);
  const second = P.add(state, pool, seeded(0));
  assert.notEqual(P.slot(state, second).recipe, 6);
  P.setChoice(state, pool, seeded(0), second, "keitto"); // ainoa keitto on jo listalla
  assert.equal(P.slot(state, second).recipe, null);
  assert.throws(() => P.setChoice(state, pool, seeded(0), first, "jälkiruoka"));
});

test("tietyn reseptin lisäys ja enimmäismäärä", () => {
  const state = P.emptyState();
  const pool = P.buildPool(RECIPES, []);
  const id = P.add(state, pool, seeded(0), 7); // muffinssit eivät ole arvonnassa, mutta lisätä saa
  assert.equal(P.add(state, pool, seeded(0), 7), id);
  assert.deepEqual(state.plan.items.map((it) => [it.recipe, it.locked]), [[7, true]]);
  for (let i = 1; i < P.MAX_ITEMS; i++) assert.notEqual(P.add(state, pool, seeded(i)), null);
  assert.equal(P.add(state, pool, seeded(0)), null);
});

test("ei jatkossa ja palautus", () => {
  const { state } = planned();
  P.hide(state, 4);
  assert.equal(P.buildPool(RECIPES, state.hidden).has(4), false);
  P.restore(state, 4);
  assert.deepEqual(state.hidden, []);
});

test("jakolinkki säilyttää ruoat, rajaukset ja lukitukset", () => {
  const { state, pool } = planned(3);
  P.toggleLock(state, state.plan.items[0].id);
  P.setChoice(state, pool, seeded(2), state.plan.items[1].id, "kala");
  const known = new Set(RECIPES.map((r) => r.id));
  const decoded = P.decodePlan(P.encodePlan(state.plan), known);
  assert.deepEqual(decoded, state.plan.items.map(({ recipe, choice, locked }) => ({ recipe, choice, locked })));
  assert.deepEqual(P.decodePlan("999,abc,5~xx!", new Set([5])),
    [{ recipe: null, choice: "", locked: false }, { recipe: 5, choice: "", locked: true }]);
  const other = P.emptyState();
  P.importPlan(other, decoded);
  assert.deepEqual(ids(other), ids(state));
});

test("haku ja suodattimet", () => {
  const recipes = [
    recipe(1, "Porkkanasosekeitto", [], true,
      { course: "Keitot", source: "A", ingredients: [{ n: "porkkanaa" }, { n: "kananmunaa" }] }),
    recipe(2, "Uunikana", [], true,
      { time: 60, source: "B", diets: ["gluteeniton"], ingredients: [{ n: "kanankoipia" }] }),
    recipe(3, "Salaatti", [], false, { course: null, time: null, source: "A", ingredients: [{ n: "salaattia" }] }),
  ];
  const names = (filters, hidden = []) =>
    filterRecipes(recipes, { status: "active", ...filters }, hidden).map((r) => r.name);
  assert.deepEqual(names({ q: "kana" }), ["Uunikana"]); // ei porkkanaa eikä kananmunaa
  assert.deepEqual(names({ q: "porkkana keitto" }), ["Porkkanasosekeitto"]);
  assert.deepEqual(names({ course: "-" }), ["Salaatti"]);
  assert.deepEqual(names({ maxTime: 45 }), ["Porkkanasosekeitto"]);
  assert.deepEqual(names({ diets: ["gluteeniton"] }), ["Uunikana"]);
  assert.deepEqual(names({}, [2]), ["Porkkanasosekeitto", "Salaatti"]);
  assert.deepEqual(filterRecipes(recipes, { status: "hidden" }, [2]).map((r) => r.name), ["Uunikana"]);
  assert.deepEqual(facets(recipes).courses, [["Keitot", 1], ["Pääruoat", 1], [null, 1]]);
});
