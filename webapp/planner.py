"""Ruokalista: seuraavien ruokien arvonta reseptikirjastosta.

Voimassa on yksi ruokalista kerrallaan (taulu `plans`, `archived_at IS NULL`). Listalla
on paikkoja (`plan_items`), joihin arvotaan resepti:

- Lukittua paikkaa uudelleenarvonta ei muuta.
- Paikalle voi valita rajauksen (CHOICES): mikä vain, kana, jauheliha, liha, kala,
  kasvisruoka tai keitto.
- "Ruoka loppui – suunnittele seuraavat" arkistoi nykyisen listan ja arpoo uuden.

Arvonnan säännöt:

- Mukana ovat vain aktiiviset reseptit. "Ei jatkossa" -merkityt ja poistetut eivät tule.
- Ruoaksi kelpaavat pääruoat ja keitot. Salaatit ja reseptit, joiden ruokalajia lähde ei
  kerro, kelpaavat, jos niistä löytyy pääraaka-aine (kana, jauheliha, liha tai kala) tai
  jos ne ovat keittoja.
- Sama resepti ei tule listalle kahdesti. Kahden edellisen listan ruokia vältetään, jos
  muita on tarjolla.
- "Mikä vain" -paikkoihin suositaan eri pääraaka-ainetta kuin listan muissa ruoissa.

Pääraaka-aine päätellään reseptin nimestä ja ainesten nimistä (_TAGS). Päättely on arvio,
jota käytetään vain arvonnassa. Sitä ei tallenneta tietokantaan.
"""

from __future__ import annotations

import random
import re
import sqlite3
from collections import defaultdict

from collector.db import Database, now

CHOICES = {
    "": "Mikä vain",
    "kana": "Kana",
    "jauheliha": "Jauheliha",
    "liha": "Liha",
    "kala": "Kala",
    "kasvis": "Kasvisruoka",
    "keitto": "Keitto",
}
DEFAULT_COUNT = 3
MAX_ITEMS = 7
RECENT_PLANS = 2  # näin monen edellisen ruokalistan ruokia vältetään

PROTEINS = frozenset({"kana", "jauheliha", "liha", "kala"})
MEAL_COURSES = {"Pääruoat", "Keitot"}
MAYBE_MEAL_COURSES = {None, "Salaatit"}
VEG_DIETS = {"kasvis", "vegaaninen"}

# Ainesrivit, jotka eivät kerro pääraaka-ainetta: liemet ja kastikkeet (kanaliemi,
# kalakastike), kalamata-oliivit, kasvisproteiinit (kasvisnakki, kaurajauhis) ja pastat
# ("simpukka tai makaroni" on pastan muoto).
_IGNORE_LINE = re.compile(r"liemi|lient|fondi|kastike|kalamata|kasvis|vege|vegaan|soija|kaura|tofu|härkäpap|pasta")
_TAGS = [
    ("jauheliha", re.compile(r"jauhel|jauhis")),
    ("kana", re.compile(r"(?<!rk)kana(?!n?mun)|broiler|kalkkun|chicken")),  # ei porkkana, kananmuna
    ("kala", re.compile(
        # \bkala: ei ranskalaiset, pikalasagne; ei kalamon-oliivi tai kalamauste
        r"\bkala(?!mata|mon|mauste)|tonnikal|mustekal|savukal|lohi|lohta|lohe|tursk|seiti|silak|muikku|"
        r"muikut|muikkuj|\bkuha|\bahven|\bsiika|\bsiian|\bhauki|\bhauen|makrill|sardiin|kampel|pangasius|"
        r"tilapia|katkarap|\brapu|\bravu|simpuk|kalmar|äyriäi|salmon|\bfish|shrimp|prawn|\btuna\b")),
    ("liha", re.compile(
        r"liha(?!is)|possu|\bporsa|\bsian|\bsika|\bnaud|\bnauta|\bhärä|\bhärkä|\blamma|\blampa|"
        r"kinkku|kinkun|pekoni|makkar|nakki|nakke|nakit|kassler|entrecote|kebab|salami|chorizo|"
        r"\bporo|\bhirv|\briista|meetvursti|\bbeef\b|\bpork\b|\bbacon\b")),
]
_SOUP = re.compile(r"keitto|soppa|\bsoup")


def classify(name: str, course: str | None, ingredient_names: list[str], diets: set[str]) -> frozenset[str]:
    """Reseptin tunnisteet arvontaa varten: pääraaka-aineet (kana, jauheliha, liha, kala),
    kasvis (ei lihaa eikä kalaa) ja keitto."""
    tags: set[str] = set()
    for i, text in enumerate([name, *ingredient_names]):
        text = (text or "").lower()
        if i > 0 and _IGNORE_LINE.search(text):
            continue
        found = {tag for tag, pattern in _TAGS if pattern.search(text)}
        if found & {"jauheliha", "kana", "kala"}:  # "naudan jauhelihaa", "kananlihaa": ei erikseen lihaa
            found.discard("liha")
        tags |= found
    if diets & VEG_DIETS:  # lähteen merkintä voittaa päättelyn
        tags -= PROTEINS
    if not tags & PROTEINS:
        tags.add("kasvis")
    if course == "Keitot" or _SOUP.search((name or "").lower()):
        tags.add("keitto")
    return frozenset(tags)


def is_meal(course: str | None, tags: frozenset[str], diets: set[str]) -> bool:
    if course in MEAL_COURSES:
        return True
    if course in MAYBE_MEAL_COURSES:  # kasvismerkintä ei riitä: niissä on myös lisukkeita
        return bool(tags & (PROTEINS | {"keitto"}))
    return False


class Planner:
    def __init__(self, db: Database, rng: random.Random | None = None):
        self.conn = db.conn
        self.rng = rng or random.Random()
        self._pool: dict[int, frozenset[str]] | None = None

    # --- reseptien luokittelu ----------------------------------------------------------------
    def _classified(self, recipe_ids: list[int] | None = None) -> dict[int, tuple[frozenset[str], bool]]:
        """Resepti -> (tunnisteet, kelpaako ruoaksi). Oletuksena kaikki aktiiviset reseptit."""
        if recipe_ids is None:
            cond, params = "r.status = 'active'", []
        elif not recipe_ids:
            return {}
        else:
            cond, params = f"r.id IN ({','.join('?' * len(recipe_ids))})", list(recipe_ids)
        ingredients: dict[int, list[str]] = defaultdict(list)
        for rid, name in self.conn.execute(
                f"SELECT i.recipe_id, i.name_lower FROM recipe_ingredients i "
                f"JOIN recipes r ON r.id = i.recipe_id WHERE {cond}", params):
            ingredients[rid].append(name)
        diets: dict[int, set[str]] = defaultdict(set)
        for rid, diet in self.conn.execute(
                f"SELECT d.recipe_id, d.diet FROM recipe_diets d JOIN recipes r ON r.id = d.recipe_id "
                f"WHERE {cond}", params):
            diets[rid].add(diet)
        out = {}
        for rid, name, course in self.conn.execute(f"SELECT r.id, r.name, r.course FROM recipes r WHERE {cond}",
                                                   params):
            tags = classify(name, course, ingredients[rid], diets[rid])
            out[rid] = (tags, is_meal(course, tags, diets[rid]))
        return out

    def pool(self) -> dict[int, frozenset[str]]:
        """Arvottavat reseptit ja niiden tunnisteet."""
        if self._pool is None:
            self._pool = {rid: tags for rid, (tags, meal) in self._classified().items() if meal}
        return self._pool

    # --- ruokalista -----------------------------------------------------------------------------
    def current(self) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM plans WHERE archived_at IS NULL ORDER BY id DESC LIMIT 1").fetchone()

    def _rows(self, plan_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, position, recipe_id, choice, locked FROM plan_items WHERE plan_id = ? "
            "ORDER BY position, id", (plan_id,)).fetchall()

    def item(self, item_id: int) -> sqlite3.Row | None:
        """Paikka, jos se kuuluu voimassa olevaan ruokalistaan."""
        plan = self.current()
        if not plan:
            return None
        return self.conn.execute("SELECT * FROM plan_items WHERE id = ? AND plan_id = ?",
                                 (item_id, plan["id"])).fetchone()

    def items(self) -> list[dict]:
        """Voimassa olevan ruokalistan paikat reseptin tietoineen näyttämistä varten."""
        plan = self.current()
        if not plan:
            return []
        rows = self.conn.execute(
            """SELECT p.id, p.position, p.recipe_id, p.choice, p.locked,
                      r.name, r.image_url, r.course, r.total_time_min, r.prep_time_min, r.cook_time_min,
                      r.servings_text, r.status
               FROM plan_items p LEFT JOIN recipes r ON r.id = p.recipe_id
               WHERE p.plan_id = ? ORDER BY p.position, p.id""", (plan["id"],)).fetchall()
        classified = self._classified([r["recipe_id"] for r in rows if r["recipe_id"]])
        out = []
        for r in rows:
            tags = classified.get(r["recipe_id"], (frozenset(), False))[0]
            out.append({**dict(r), "tags": [t for t in CHOICES if t and t in tags]})
        return out

    def recipe_ids(self) -> set[int]:
        plan = self.current()
        return {r["recipe_id"] for r in self._rows(plan["id"]) if r["recipe_id"]} if plan else set()

    def _recent_recipe_ids(self) -> set[int]:
        rows = self.conn.execute(
            """SELECT recipe_id FROM plan_items WHERE recipe_id IS NOT NULL AND plan_id IN
               (SELECT id FROM plans WHERE archived_at IS NOT NULL ORDER BY id DESC LIMIT ?)""",
            (RECENT_PLANS,))
        return {row[0] for row in rows}

    def new_plan(self, count: int = DEFAULT_COUNT) -> int:
        """Arkistoi nykyisen ruokalistan ja arpoo uuden."""
        ts = now()
        with self.conn:
            self.conn.execute("UPDATE plans SET archived_at = ? WHERE archived_at IS NULL", (ts,))
            plan_id = self.conn.execute("INSERT INTO plans (created_at) VALUES (?)", (ts,)).lastrowid
            self.conn.executemany("INSERT INTO plan_items (plan_id, position) VALUES (?, ?)",
                                  [(plan_id, pos) for pos in range(1, count + 1)])
        self.reroll()
        return plan_id

    def reroll(self, item_ids: list[int] | None = None) -> None:
        """Arpoo paikat uudelleen: annetut tai kaikki lukitsemattomat. Lukittuja ei muuteta."""
        plan = self.current()
        if not plan:
            return
        rows = self._rows(plan["id"])
        targets = [r for r in rows if not r["locked"] and (item_ids is None or r["id"] in item_ids)]
        if not targets:
            return
        pool = self.pool()
        target_ids = {r["id"] for r in targets}
        chosen = {r["id"]: r["recipe_id"] for r in rows if r["id"] not in target_ids}
        previous = {r["recipe_id"] for r in targets if r["recipe_id"]}
        recent = self._recent_recipe_ids()
        with self.conn:
            for row in targets:
                taken = {rid for rid in chosen.values() if rid}
                used = set().union(*(pool.get(rid, frozenset()) for rid in taken))
                recipe_id = self._pick(pool, row["choice"], taken, previous, recent, used)
                chosen[row["id"]] = recipe_id
                self.conn.execute("UPDATE plan_items SET recipe_id = ? WHERE id = ?", (recipe_id, row["id"]))

    def _pick(self, pool: dict[int, frozenset[str]], choice: str, taken: set[int], previous: set[int],
              recent: set[int], used: set[str]) -> int | None:
        """Arpoo reseptin. Ehdokkaat rajataan tärkeysjärjestyksessä, ja kevennetään vain, jos
        ehdokkaita ei muuten jää: 1) arvonta vaihtaa ruoan (ei paikan aiempaa ruokaa),
        2) ei edellisten listojen ruokia, 3) eri pääraaka-aine kuin listan muissa ruoissa."""
        candidates = sorted(rid for rid, tags in pool.items()
                            if rid not in taken and (not choice or choice in tags))
        changed = [rid for rid in candidates if rid not in previous]
        fresh = [rid for rid in changed if rid not in recent]

        def varied(group: list[int]) -> list[int]:
            return [rid for rid in group if not ((pool[rid] - {choice}) & used)]

        for group in (varied(fresh), fresh, varied(changed), changed, candidates):
            if group:
                return self.rng.choice(group)
        return None

    def set_choice(self, item_id: int, choice: str) -> None:
        if choice not in CHOICES:
            raise ValueError(choice)
        with self.conn:
            self.conn.execute("UPDATE plan_items SET choice = ? WHERE id = ?", (choice, item_id))
        self.reroll([item_id])

    def toggle_lock(self, item_id: int) -> None:
        with self.conn:
            self.conn.execute("UPDATE plan_items SET locked = 1 - locked WHERE id = ?", (item_id,))

    def replace(self, item_id: int) -> None:
        """Avaa lukituksen ja arpoo paikkaan uuden ruoan (esim. kun ruoka merkitään "ei jatkossa")."""
        with self.conn:
            self.conn.execute("UPDATE plan_items SET locked = 0 WHERE id = ?", (item_id,))
        self.reroll([item_id])

    def remove(self, item_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM plan_items WHERE id = ?", (item_id,))

    def add(self, recipe_id: int | None = None) -> int | None:
        """Lisää paikan. Annettu resepti lisätään lukittuna, muuten paikkaan arvotaan ruoka.
        Palauttaa paikan id:n, tai None, jos listalla on jo MAX_ITEMS ruokaa."""
        plan = self.current()
        with self.conn:
            plan_id = plan["id"] if plan else self.conn.execute(
                "INSERT INTO plans (created_at) VALUES (?)", (now(),)).lastrowid
            rows = self._rows(plan_id)
            if recipe_id is not None:
                for r in rows:
                    if r["recipe_id"] == recipe_id:
                        return r["id"]
            if len(rows) >= MAX_ITEMS:
                return None
            position = max((r["position"] for r in rows), default=0) + 1
            item_id = self.conn.execute(
                "INSERT INTO plan_items (plan_id, position, recipe_id, locked) VALUES (?, ?, ?, ?)",
                (plan_id, position, recipe_id, 1 if recipe_id is not None else 0)).lastrowid
        if recipe_id is None:
            self.reroll([item_id])
        return item_id
