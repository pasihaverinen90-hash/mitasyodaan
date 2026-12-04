"""SQLite-tietokanta resepteille, keräysjonolle ja ajojen kirjanpidolle."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Recipe
from .parsing import normalize_name, normalize_url

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    base_url      TEXT NOT NULL,
    listing_urls  TEXT NOT NULL DEFAULT '[]',     -- JSON
    status        TEXT NOT NULL DEFAULT 'ok',     -- ok | blocked | error
    status_message TEXT,
    discovery_state TEXT,                         -- JSON, jatkamista varten
    updated_at    TEXT
);

CREATE TABLE IF NOT EXISTS recipes (
    id              INTEGER PRIMARY KEY,
    source_id       TEXT NOT NULL REFERENCES sources(id),
    url             TEXT NOT NULL UNIQUE,         -- normalisoitu alkuperäinen osoite
    name            TEXT NOT NULL,
    name_normalized TEXT NOT NULL,
    description     TEXT,
    servings        INTEGER,
    servings_text   TEXT,
    prep_time_min   INTEGER,
    cook_time_min   INTEGER,
    total_time_min  INTEGER,
    dish_type       TEXT,                         -- lähteen oma ruokalaji
    course          TEXT,                         -- yhtenäistetty ruokalaji (normalize.py)
    image_url       TEXT,                         -- vain linkki, kuvaa ei ladata
    image_credit    TEXT,
    author          TEXT,
    date_published  TEXT,
    missing_fields  TEXT NOT NULL DEFAULT '[]',   -- JSON: lähteestä puuttuneet tiedot
    possible_duplicate_of INTEGER REFERENCES recipes(id),
    status          TEXT NOT NULL DEFAULT 'active', -- active | hidden ("ei jatkossa")
    status_changed_at TEXT,
    extraction_method TEXT,
    first_collected_at TEXT NOT NULL,
    collected_at    TEXT NOT NULL                 -- viimeisin keräyspäivä
);
CREATE INDEX IF NOT EXISTS idx_recipes_name ON recipes(name_normalized);
CREATE INDEX IF NOT EXISTS idx_recipes_source ON recipes(source_id);

CREATE TABLE IF NOT EXISTS recipe_ingredients (
    id           INTEGER PRIMARY KEY,
    recipe_id    INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    group_name   TEXT,
    raw_text     TEXT NOT NULL, -- lähteen rivi sellaisenaan
    text         TEXT,          -- näytettävä rivi ilman tuotemerkkejä
    quantity     REAL,          -- NULL = ei ilmoitettu
    quantity_max REAL,
    unit         TEXT,
    name         TEXT NOT NULL,
    name_lower   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ingredients_name ON recipe_ingredients(name_lower);
CREATE INDEX IF NOT EXISTS idx_ingredients_recipe ON recipe_ingredients(recipe_id);

CREATE TABLE IF NOT EXISTS recipe_steps (
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL,
    section   TEXT,
    text      TEXT NOT NULL,
    PRIMARY KEY (recipe_id, position)
);

CREATE TABLE IF NOT EXISTS recipe_categories (
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('category', 'cuisine', 'tag')),
    value     TEXT NOT NULL,
    value_lower TEXT NOT NULL,
    PRIMARY KEY (recipe_id, kind, value)
);
CREATE INDEX IF NOT EXISTS idx_categories_value ON recipe_categories(value_lower);

CREATE TABLE IF NOT EXISTS recipe_diets (
    recipe_id    INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    diet         TEXT NOT NULL,     -- kanoninen nimi, esim. 'gluteeniton'
    source_label TEXT NOT NULL,     -- lähteen oma merkintä
    PRIMARY KEY (recipe_id, diet)
);
CREATE INDEX IF NOT EXISTS idx_diets ON recipe_diets(diet);

CREATE TABLE IF NOT EXISTS crawl_queue (
    url           TEXT PRIMARY KEY,
    source_id     TEXT NOT NULL REFERENCES sources(id),
    status        TEXT NOT NULL DEFAULT 'pending',
        -- pending | done | failed | duplicate | not_recipe | disallowed
        -- | rejected (käyttäjä poisti reseptin: ei kerätä uudelleen)
    attempts      INTEGER NOT NULL DEFAULT 0,
    last_error    TEXT,
    recipe_id     INTEGER REFERENCES recipes(id),
    discovered_at TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_queue_status ON crawl_queue(source_id, status);

CREATE TABLE IF NOT EXISTS crawl_runs (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'running',  -- running | finished | interrupted | failed
    arguments   TEXT,
    stats       TEXT
);

-- Ruokalista (webapp/planner.py): yksi voimassa kerrallaan, vanhat arkistoituina.
CREATE TABLE IF NOT EXISTS plans (
    id          INTEGER PRIMARY KEY,
    created_at  TEXT NOT NULL,
    archived_at TEXT                              -- NULL = voimassa oleva ruokalista
);

CREATE TABLE IF NOT EXISTS plan_items (
    id         INTEGER PRIMARY KEY,
    plan_id    INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    recipe_id  INTEGER REFERENCES recipes(id) ON DELETE SET NULL,
    choice     TEXT NOT NULL DEFAULT '',          -- arvonnan rajaus: '' = mikä vain, kana, kala, ...
    locked     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_plan_items ON plan_items(plan_id, position);
"""


# Sarakkeet, jotka lisätään vanhaan (versio 1) tietokantaan.
_ADDED_COLUMNS = [
    ("recipes", "course", "TEXT"),
    ("recipes", "status", "TEXT NOT NULL DEFAULT 'active'"),
    ("recipes", "status_changed_at", "TEXT"),
    ("recipe_ingredients", "text", "TEXT"),
]
_POST_MIGRATION = """
CREATE INDEX IF NOT EXISTS idx_recipes_status ON recipes(status);
CREATE INDEX IF NOT EXISTS idx_recipes_course ON recipes(course);
UPDATE recipe_ingredients SET text = raw_text WHERE text IS NULL;
"""


# Hakusana -> nimen tai aineksen osat, joita ei lasketa osumaksi (kana ≠ porkkana, kananmuna).
_FALSE_FRIENDS = {
    "kana": ["kananmun", "porkkan"],
    "muna": ["munakoiso"],
    "kala": ["kalakastike", "kalaliemi"],
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self.conn.commit()

    def _migrate(self) -> None:
        for table, column, decl in _ADDED_COLUMNS:
            existing = {row[1] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        self.conn.executescript(_POST_MIGRATION)

    def close(self) -> None:
        self.conn.close()

    # --- lähteet ---------------------------------------------------------------------
    def upsert_source(self, source) -> None:
        self.conn.execute(
            """INSERT INTO sources (id, name, base_url, listing_urls, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, base_url=excluded.base_url,
                   listing_urls=excluded.listing_urls""",
            (source.id, source.name, source.base_url, json.dumps(source.listing_urls), now()),
        )
        self.conn.commit()

    def set_source_status(self, source_id: str, status: str, message: str | None = None) -> None:
        self.conn.execute("UPDATE sources SET status=?, status_message=?, updated_at=? WHERE id=?",
                          (status, message, now(), source_id))
        self.conn.commit()

    def get_discovery_state(self, source_id: str) -> dict | None:
        row = self.conn.execute("SELECT discovery_state FROM sources WHERE id=?", (source_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

    def save_discovery_state(self, source_id: str, state: dict | None) -> None:
        self.conn.execute("UPDATE sources SET discovery_state=?, updated_at=? WHERE id=?",
                          (json.dumps(state) if state is not None else None, now(), source_id))
        self.conn.commit()

    # --- jono --------------------------------------------------------------------------
    def enqueue(self, source_id: str, urls: list[str]) -> int:
        ts = now()
        cur = self.conn.executemany(
            "INSERT OR IGNORE INTO crawl_queue (url, source_id, discovered_at, updated_at) VALUES (?, ?, ?, ?)",
            [(normalize_url(u), source_id, ts, ts) for u in urls],
        )
        self.conn.commit()
        return cur.rowcount

    def next_pending(self, source_id: str, limit: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT url FROM crawl_queue WHERE source_id=? AND status='pending' "
            "ORDER BY discovered_at, rowid LIMIT ?", (source_id, limit)).fetchall()
        return [r[0] for r in rows]

    def mark(self, url: str, status: str, error: str | None = None, recipe_id: int | None = None) -> None:
        self.conn.execute(
            """UPDATE crawl_queue SET status=?, last_error=?, recipe_id=COALESCE(?, recipe_id),
                   attempts=attempts+1, updated_at=? WHERE url=?""",
            (status, error, recipe_id, now(), normalize_url(url)),
        )
        self.conn.commit()

    def requeue_failed(self, source_id: str, max_attempts: int) -> int:
        cur = self.conn.execute(
            "UPDATE crawl_queue SET status='pending', updated_at=? "
            "WHERE source_id=? AND status='failed' AND attempts < ?", (now(), source_id, max_attempts))
        self.conn.commit()
        return cur.rowcount

    def requeue_done(self, source_id: str) -> int:
        cur = self.conn.execute(
            "UPDATE crawl_queue SET status='pending', updated_at=? WHERE source_id=? AND status='done'",
            (now(), source_id))
        self.conn.commit()
        return cur.rowcount

    # --- reseptit ----------------------------------------------------------------------------
    def find_duplicate(self, recipe: Recipe) -> tuple[str, sqlite3.Row] | None:
        """('url', rivi) jos sama osoite on jo tallennettu; ('name_same_source', rivi), jos
        samasta lähteestä löytyy samanniminen resepti eri osoitteella; ('name_other_source',
        rivi), jos samanniminen resepti on toisesta lähteestä."""
        url = normalize_url(recipe.url)
        row = self.conn.execute("SELECT id, source_id, url FROM recipes WHERE url=?", (url,)).fetchone()
        if row:
            return "url", row
        name = normalize_name(recipe.name)
        row = self.conn.execute(
            "SELECT id, source_id, url FROM recipes WHERE name_normalized=? AND source_id=? LIMIT 1",
            (name, recipe.source_id)).fetchone()
        if row:
            return "name_same_source", row
        row = self.conn.execute(
            "SELECT id, source_id, url FROM recipes WHERE name_normalized=? ORDER BY id LIMIT 1",
            (name,)).fetchone()
        if row:
            return "name_other_source", row
        return None

    def save_recipe(self, recipe: Recipe, possible_duplicate_of: int | None = None) -> int:
        """Lisää reseptin tai päivittää saman URL:n reseptin. Palauttaa reseptin id:n."""
        url = normalize_url(recipe.url)
        ts = now()
        values = dict(
            source_id=recipe.source_id, url=url, name=recipe.name,
            name_normalized=normalize_name(recipe.name), description=recipe.description,
            servings=recipe.servings, servings_text=recipe.servings_text,
            prep_time_min=recipe.prep_time_min, cook_time_min=recipe.cook_time_min,
            total_time_min=recipe.total_time_min, dish_type=recipe.dish_type, course=recipe.course,
            image_url=recipe.image_url, image_credit=recipe.image_credit, author=recipe.author,
            date_published=recipe.date_published,
            missing_fields=json.dumps(recipe.missing_fields(), ensure_ascii=False),
            possible_duplicate_of=possible_duplicate_of,
            extraction_method=recipe.extraction_method, collected_at=ts,
        )
        with self.conn:
            row = self.conn.execute("SELECT id FROM recipes WHERE url=?", (url,)).fetchone()
            if row:
                recipe_id = row[0]
                sets = ", ".join(f"{k}=:{k}" for k in values)
                self.conn.execute(f"UPDATE recipes SET {sets} WHERE id=:id", {**values, "id": recipe_id})
                for table in ("recipe_ingredients", "recipe_steps", "recipe_categories", "recipe_diets"):
                    self.conn.execute(f"DELETE FROM {table} WHERE recipe_id=?", (recipe_id,))
            else:
                values["first_collected_at"] = ts
                cols = ", ".join(values)
                params = ", ".join(f":{k}" for k in values)
                recipe_id = self.conn.execute(f"INSERT INTO recipes ({cols}) VALUES ({params})", values).lastrowid

            self.conn.executemany(
                """INSERT INTO recipe_ingredients
                   (recipe_id, position, group_name, raw_text, text, quantity, quantity_max, unit, name, name_lower)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(recipe_id, i, ing.group, ing.raw_text, ing.text, ing.quantity, ing.quantity_max, ing.unit,
                  ing.name, ing.name.lower()) for i, ing in enumerate(recipe.ingredients, 1)],
            )
            self.conn.executemany(
                "INSERT INTO recipe_steps (recipe_id, position, section, text) VALUES (?, ?, ?, ?)",
                [(recipe_id, i, s.section, s.text) for i, s in enumerate(recipe.steps, 1)],
            )
            cats = ([("category", c) for c in recipe.categories] + [("cuisine", c) for c in recipe.cuisines]
                    + [("tag", t) for t in recipe.tags])
            self.conn.executemany(
                "INSERT OR IGNORE INTO recipe_categories (recipe_id, kind, value, value_lower) VALUES (?, ?, ?, ?)",
                [(recipe_id, k, v, v.lower()) for k, v in cats],
            )
            self.conn.executemany(
                "INSERT INTO recipe_diets (recipe_id, diet, source_label) VALUES (?, ?, ?)",
                [(recipe_id, d, label) for d, label in recipe.diets.items()],
            )
        return recipe_id

    # --- ajot ---------------------------------------------------------------------------------
    def start_run(self, arguments: dict) -> int:
        cur = self.conn.execute("INSERT INTO crawl_runs (started_at, arguments) VALUES (?, ?)",
                                (now(), json.dumps(arguments, ensure_ascii=False)))
        self.conn.commit()
        return cur.lastrowid

    def finish_run(self, run_id: int, status: str, stats: dict) -> None:
        self.conn.execute("UPDATE crawl_runs SET finished_at=?, status=?, stats=? WHERE id=?",
                          (now(), status, json.dumps(stats, ensure_ascii=False), run_id))
        self.conn.commit()

    # --- käyttäjän toiminnot ---------------------------------------------------------------------
    def set_status(self, recipe_id: int, status: str) -> bool:
        """active = mukana, hidden = "ei jatkossa" (palautettavissa)."""
        if status not in ("active", "hidden"):
            raise ValueError(status)
        cur = self.conn.execute("UPDATE recipes SET status=?, status_changed_at=? WHERE id=?",
                                (status, now(), recipe_id))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_recipe(self, recipe_id: int) -> bool:
        """Poistaa reseptin pysyvästi. Osoite jää jonoon tilaan 'rejected', jotta kerääjä ei
        tuo reseptiä takaisin."""
        row = self.conn.execute("SELECT url, source_id FROM recipes WHERE id=?", (recipe_id,)).fetchone()
        if not row:
            return False
        ts = now()
        with self.conn:
            self.conn.execute(
                """INSERT INTO crawl_queue (url, source_id, status, last_error, discovered_at, updated_at)
                   VALUES (?, ?, 'rejected', 'käyttäjä poisti reseptin', ?, ?)
                   ON CONFLICT(url) DO UPDATE SET status='rejected', last_error=excluded.last_error,
                       recipe_id=NULL, updated_at=excluded.updated_at""",
                (row["url"], row["source_id"], ts, ts))
            # Saman reseptin nimiduplikaatit (eri osoitteet) eivät myöskään palaa.
            self.conn.execute(
                "UPDATE crawl_queue SET status='rejected', recipe_id=NULL, updated_at=? WHERE recipe_id=?",
                (ts, recipe_id))
            self.conn.execute("UPDATE recipes SET possible_duplicate_of=NULL WHERE possible_duplicate_of=?",
                              (recipe_id,))
            self.conn.execute("DELETE FROM recipes WHERE id=?", (recipe_id,))
        return True

    # --- haku ja raportit -------------------------------------------------------------------------
    @staticmethod
    def _filters(query: str | None = None, ingredients: list[str] = (), dish_type: str | None = None,
                 course: str | None = None, category: str | None = None, max_time: int | None = None,
                 diets: list[str] = (), source: str | None = None, text: str | None = None,
                 status: str | None = "active") -> tuple[str, list]:
        where, params = [], []
        if status:
            where.append("r.status = ?")
            params.append(status)
        for word in (query or "").lower().split():
            # Vapaa haku: jokaisen sanan pitää löytyä nimestä tai jonkin aineksen nimestä.
            # Yhdyssanojen harhaosumat rajataan pois aineksista (kana ≠ kananmuna).
            false_friends = [f"%{x}%" for x in _FALSE_FRIENDS.get(word, [])]
            not_name = "".join(" AND r.name_normalized NOT LIKE ?" for _ in false_friends)
            not_ingredient = "".join(" AND i.name_lower NOT LIKE ?" for _ in false_friends)
            where.append(f"((r.name_normalized LIKE ?{not_name}) OR EXISTS (SELECT 1 FROM recipe_ingredients i "
                         f"WHERE i.recipe_id=r.id AND i.name_lower LIKE ?{not_ingredient}))")
            params += [f"%{word}%", *false_friends, f"%{word}%", *false_friends]
        for ing in ingredients:
            ing = ing.lower()
            false_friends = [f"%{x}%" for x in _FALSE_FRIENDS.get(ing, [])]
            not_ingredient = "".join(" AND i.name_lower NOT LIKE ?" for _ in false_friends)
            where.append("EXISTS (SELECT 1 FROM recipe_ingredients i WHERE i.recipe_id=r.id "
                         f"AND i.name_lower LIKE ?{not_ingredient})")
            params += [f"%{ing}%", *false_friends]
        if dish_type:
            where.append("LOWER(r.dish_type) LIKE ?")
            params.append(f"%{dish_type.lower()}%")
        if course:
            if course == "-":
                where.append("r.course IS NULL")
            else:
                where.append("r.course = ?")
                params.append(course)
        if category:
            where.append("(LOWER(r.dish_type) LIKE ? OR EXISTS (SELECT 1 FROM recipe_categories c "
                         "WHERE c.recipe_id=r.id AND c.value_lower LIKE ?))")
            params += [f"%{category.lower()}%"] * 2
        if max_time is not None:
            # Kokonaisaika; jos sitä ei ole ilmoitettu, valmistelu + kypsennys jos molemmat tiedossa.
            where.append("COALESCE(r.total_time_min, r.prep_time_min + r.cook_time_min) <= ?")
            params.append(max_time)
        for diet in diets:
            where.append("EXISTS (SELECT 1 FROM recipe_diets d WHERE d.recipe_id=r.id AND d.diet=?)")
            params.append(diet.lower())
        if source:
            where.append("r.source_id = ?")
            params.append(source)
        if text:
            where.append("(r.name_normalized LIKE ? OR LOWER(r.description) LIKE ?)")
            params += [f"%{text.lower()}%"] * 2
        return (" WHERE " + " AND ".join(where)) if where else "", params

    def search(self, limit: int = 50, offset: int = 0, **filters) -> list[sqlite3.Row]:
        where, params = self._filters(**filters)
        sql = ("SELECT r.*, s.name AS source_name, "
               "(SELECT GROUP_CONCAT(diet, ', ') FROM recipe_diets d WHERE d.recipe_id=r.id) AS diets "
               "FROM recipes r JOIN sources s ON s.id = r.source_id" + where +
               " ORDER BY r.name COLLATE NOCASE LIMIT ? OFFSET ?")
        return self.conn.execute(sql, [*params, limit, offset]).fetchall()

    def count(self, **filters) -> int:
        where, params = self._filters(**filters)
        return self.conn.execute("SELECT COUNT(*) FROM recipes r" + where, params).fetchone()[0]

    def facets(self, status: str = "active") -> dict[str, list[tuple[str | None, int]]]:
        """Suodattimien vaihtoehdot ja reseptimäärät."""
        q = lambda sql: [(row[0], row[1]) for row in self.conn.execute(sql, (status,))]  # noqa: E731
        return {
            "courses": q("SELECT course, COUNT(*) FROM recipes WHERE status=? GROUP BY course "
                         "ORDER BY COUNT(*) DESC"),
            "diets": q("SELECT d.diet, COUNT(*) FROM recipe_diets d JOIN recipes r ON r.id=d.recipe_id "
                       "WHERE r.status=? GROUP BY d.diet ORDER BY COUNT(*) DESC"),
            "sources": q("SELECT s.id || '|' || s.name, COUNT(*) FROM recipes r JOIN sources s "
                         "ON s.id=r.source_id WHERE r.status=? GROUP BY s.id ORDER BY s.name"),
        }

    def recipe_detail(self, recipe_id: int) -> dict | None:
        r = self.conn.execute(
            "SELECT r.*, s.name AS source_name FROM recipes r JOIN sources s ON s.id=r.source_id "
            "WHERE r.id=?", (recipe_id,)).fetchone()
        if not r:
            return None
        q = lambda sql: self.conn.execute(sql, (recipe_id,)).fetchall()  # noqa: E731
        return {
            "recipe": dict(r),
            "ingredients": [dict(x) for x in q("SELECT * FROM recipe_ingredients WHERE recipe_id=? ORDER BY position")],
            "steps": [dict(x) for x in q("SELECT * FROM recipe_steps WHERE recipe_id=? ORDER BY position")],
            "categories": [dict(x) for x in q("SELECT kind, value FROM recipe_categories WHERE recipe_id=? "
                                              "ORDER BY rowid")],
            "diets": [dict(x) for x in q("SELECT diet, source_label FROM recipe_diets WHERE recipe_id=? "
                                         "ORDER BY diet")],
        }

    def stats(self) -> dict:
        out = {}
        for row in self.conn.execute(
                "SELECT s.id, s.status, s.status_message, "
                "(SELECT COUNT(*) FROM recipes r WHERE r.source_id=s.id AND r.status='active') AS recipes, "
                "(SELECT COUNT(*) FROM recipes r WHERE r.source_id=s.id AND r.status='hidden') AS hidden "
                "FROM sources s ORDER BY s.id"):
            queue = dict(self.conn.execute(
                "SELECT status, COUNT(*) FROM crawl_queue WHERE source_id=? GROUP BY status", (row["id"],)).fetchall())
            out[row["id"]] = {"status": row["status"], "message": row["status_message"],
                              "recipes": row["recipes"], "hidden": row["hidden"], "queue": queue}
        return out
