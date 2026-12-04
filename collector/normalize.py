"""Reseptin yhtenäistäminen ennen tallennusta: ruokalaji, tuotemerkit ohjeista.

Sama käsittely voidaan ajaa jälkikäteen koko tietokannalle (`python -m collector
normalize`), koska lähteen alkuperäiset ainesrivit säilytetään (`raw_text`).
Näin sääntöjen parannukset saadaan voimaan hakematta sivuja uudelleen.
"""

from __future__ import annotations

import logging

from .brands import clean_prose
from .models import Ingredient, Recipe
from .parsing import ingredient_group_header, parse_ingredient_lines

log = logging.getLogger(__name__)

# Yhtenäistetty ruokalaji -> lähteiden käyttämät nimet (pienillä kirjaimilla).
_COURSE_ALIASES: dict[str, list[str]] = {
    "Pääruoat": [
        "pääruoat", "pääruoka", "illallinen", "lounas", "uuniruoat", "uuniruoka",
        "uuni- ja pataruoat", "pataruoat", "pastaruoat", "pastaruoka", "pasta", "pastat",
        "pastat, wokit ja kastikkeet", "wokit", "wokki", "pihvit", "paisti ja fileet",
        "lihapullat", "laatikot", "laatikkoruoat", "kiusaukset", "pizzat", "pizza",
        "hampurilaiset", "burgerit", "tortillat", "tacot", "risotot", "vuoat", "vuokaruoat",
        "kulhot", "pyttipannut", "kastikeruoat", "curryt",
    ],
    "Keitot": ["keitot", "keitto"],
    "Salaatit": ["salaatit", "salaatti", "pääruokasalaatit"],
    "Lisukkeet": ["lisukkeet", "lisuke", "lisäkkeet", "lisäke"],
    "Kastikkeet ja dipit": ["kastikkeet", "kastike", "dipit ja levitteet", "dipit", "levitteet"],
    "Aamu- ja välipalat": [
        "välipalat", "välipala", "iltapala", "iltapalat", "brunssi", "aamupala", "aamupalat",
        "aamiainen", "välipalat ja jälkiruoat", "pikkusuolaiset", "alkupalat", "alkuruoat",
        "alkuruoka", "smoothiet", "puurot", "voileivät",
    ],
    "Leivonnaiset": [
        "makeat leivonnaiset", "suolaiset leivonnaiset", "suolainen leivonta", "makea leivonta",
        "leivonnaiset", "leivonta", "kakut", "kakku", "pullat", "keksit", "piirakat", "leivät",
        "leipä", "sämpylät", "muffinssit", "pikkuleivät", "täytekakut",
    ],
    "Jälkiruoat": ["jälkiruoat", "jälkiruoka", "jäätelöt"],
    "Juomat": ["juomat", "juoma"],
}
COURSES = list(_COURSE_ALIASES)
_ALIAS_TO_COURSE = {alias: course for course, aliases in _COURSE_ALIASES.items() for alias in aliases}


def course_for(dish_type: str | None, categories: list[str]) -> str | None:
    """Yhtenäistetty ruokalaji lähteen ruokalajista tai kategorioista. None, jos lähde
    ei kerro ruokalajia tunnistettavasti (ruokalajia ei arvata nimestä)."""
    for value in [dish_type, *categories]:
        if value and value.strip().lower() in _ALIAS_TO_COURSE:
            return _ALIAS_TO_COURSE[value.strip().lower()]
    return None


def apply_group_headers(ingredients: list[Ingredient]) -> list[Ingredient]:
    """Ryhmäotsikkorivit ("1 kpl Lisäksi", "Kastike:") pois aineksista; otsikko annetaan
    ryhmäksi seuraaville riveille, joilla ei ole omaa ryhmää (kuten parse_ingredient_lines)."""
    out: list[Ingredient] = []
    current: str | None = None
    for ing in ingredients:
        header = ingredient_group_header(ing.raw_text)
        if header:
            current = header
            continue
        if ing.group is None:
            ing.group = current
        out.append(ing)
    return out


def prepare_recipe(recipe: Recipe) -> Recipe:
    """Kutsutaan jokaiselle reseptille ennen tallennusta."""
    recipe.ingredients = apply_group_headers(recipe.ingredients)
    recipe.course = course_for(recipe.dish_type, recipe.categories)
    recipe.description = clean_prose(recipe.description)
    for step in recipe.steps:
        step.text = clean_prose(step.text) or step.text
    return recipe


def renormalize_database(db) -> dict[str, int]:
    """Ajaa ainesrivien jäsennyksen, tuotemerkkien poiston ja ruokalajin uudelleen kaikille
    tallennetuille resepteille. Ei tee verkkohakuja."""
    conn = db.conn
    stats = {"recipes": 0, "ingredients_changed": 0, "headers_removed": 0, "steps_changed": 0}
    recipe_rows = conn.execute("SELECT id, dish_type, description FROM recipes").fetchall()
    with conn:
        for r in recipe_rows:
            rid = r["id"]
            stats["recipes"] += 1
            old = conn.execute(
                "SELECT raw_text, group_name, text, name, quantity, quantity_max, unit "
                "FROM recipe_ingredients WHERE recipe_id=? ORDER BY position", (rid,)).fetchall()
            new = parse_ingredient_lines([(row["raw_text"], row["group_name"]) for row in old])
            stats["headers_removed"] += len(old) - len(new)
            before = [tuple(row)[2:] for row in old]
            after = [(i.text, i.name, i.quantity, i.quantity_max, i.unit) for i in new]
            stats["ingredients_changed"] += sum(1 for a, b in zip(before, after) if a != b)
            conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id=?", (rid,))
            conn.executemany(
                """INSERT INTO recipe_ingredients
                   (recipe_id, position, group_name, raw_text, text, quantity, quantity_max, unit, name, name_lower)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(rid, pos, i.group, i.raw_text, i.text, i.quantity, i.quantity_max, i.unit, i.name,
                  i.name.lower()) for pos, i in enumerate(new, 1)],
            )
            for step in conn.execute("SELECT position, text FROM recipe_steps WHERE recipe_id=?", (rid,)).fetchall():
                cleaned = clean_prose(step["text"]) or step["text"]
                if cleaned != step["text"]:
                    stats["steps_changed"] += 1
                    conn.execute("UPDATE recipe_steps SET text=? WHERE recipe_id=? AND position=?",
                                 (cleaned, rid, step["position"]))
            categories = [row[0] for row in conn.execute(
                "SELECT value FROM recipe_categories WHERE recipe_id=? AND kind='category' ORDER BY rowid",
                (rid,))]
            conn.execute("UPDATE recipes SET course=?, description=? WHERE id=?",
                         (course_for(r["dish_type"], categories), clean_prose(r["description"]), rid))
    log.info("Normalisointi valmis: %s", stats)
    return stats
