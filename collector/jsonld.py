"""schema.org/Recipe JSON-LD -tiedon poiminta ja muunto Recipe-olioksi."""

from __future__ import annotations

import json
import logging
import re
from typing import Iterator

from bs4 import BeautifulSoup

from . import parsing as p
from .models import Recipe, Step

log = logging.getLogger(__name__)


def _types(obj: dict) -> list[str]:
    t = obj.get("@type") or obj.get("type") or []
    return [str(x) for x in p.as_list(t)]


def _walk(obj: object) -> Iterator[dict]:
    if isinstance(obj, list):
        for item in obj:
            yield from _walk(item)
    elif isinstance(obj, dict):
        yield obj
        for key in ("@graph", "mainEntity", "mainEntityOfPage"):
            if isinstance(obj.get(key), (dict, list)):
                yield from _walk(obj[key])


# Kentät, joiden arvona osa sivustoista käyttää HTML:ää ilman lainausmerkkien
# escapointia (rikkoo JSON:n, esim. Santa Maria).
_HTML_FIELDS = ("recipeInstructions", "description")


def repair_json(text: str) -> str:
    """Yrittää korjata JSON:n, jossa HTML-kentissä on escapoimattomia lainausmerkkejä.
    Kentän arvo luetaan seuraavaan `"avain":`-riviin asti ja escapoidaan uudelleen."""
    for field in _HTML_FIELDS:
        pattern = re.compile(
            rf'("{field}"\s*:\s*")(.*?)("\s*,?\s*\n\s*(?:"[@A-Za-z]+"\s*:|\}}))',
            re.S,
        )

        def _fix(m: re.Match[str]) -> str:
            escaped = json.dumps(m.group(2), ensure_ascii=False)[1:-1]
            return m.group(1) + escaped + m.group(3)

        text = pattern.sub(_fix, text, count=1)
    return text


def find_recipe_jsonld(html: str, allow_repair: bool = False) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        raw = tag.string or tag.get_text() or ""
        try:
            data = json.loads(raw, strict=False)
        except json.JSONDecodeError:
            if not allow_repair:
                continue
            try:
                data = json.loads(repair_json(raw), strict=False)
                log.debug("JSON-LD korjattiin onnistuneesti")
            except json.JSONDecodeError as exc:
                log.debug("JSON-LD:n korjaus epäonnistui: %s", exc)
                continue
        for obj in _walk(data):
            if "Recipe" in _types(obj):
                return obj
    return None


def _image_url(value: object) -> str | None:
    for item in p.as_list(value):
        if isinstance(item, str) and item.strip():
            return item.strip()
        if isinstance(item, dict):
            url = item.get("url") or item.get("contentUrl")
            if url:
                return str(url).strip()
    return None


def _author(value: object) -> str | None:
    names = []
    for item in p.as_list(value):
        name = item.get("name") if isinstance(item, dict) else item
        if name and str(name).strip():
            names.append(p.clean_text(name))
    return ", ".join(names) or None


def parse_instructions(value: object, section: str | None = None) -> list[Step]:
    """Tukee merkkijonoa (myös HTML), HowToStep- ja HowToSection-rakenteita."""
    steps: list[Step] = []
    if isinstance(value, str):
        if "<li" in value.lower():
            soup = BeautifulSoup(value, "html.parser")
            for li in soup.find_all("li"):
                text = p.clean_text(li.get_text(" "))
                if text:
                    steps.append(Step(text, section))
        else:
            if "<" in value:
                value = BeautifulSoup(value.replace("<br", "\n<br"), "html.parser").get_text("\n")
            for line in re.split(r"\n+", value):
                text = p.clean_text(line)
                if text:
                    steps.append(Step(text, section))
        return steps
    for item in p.as_list(value):
        if isinstance(item, str):
            steps.extend(parse_instructions(item, section))
        elif isinstance(item, dict):
            types = _types(item)
            if "HowToSection" in types or "itemListElement" in item:
                name = p.clean_text(item.get("name")) or section
                steps.extend(parse_instructions(item.get("itemListElement"), name))
            else:
                text = p.clean_text(item.get("text") or item.get("name"))
                if text:
                    steps.append(Step(text, section))
    return steps


def recipe_from_jsonld(data: dict, url: str, source_id: str) -> Recipe:
    servings, servings_text = p.parse_yield(data.get("recipeYield"))
    categories = p.split_terms(data.get("recipeCategory"))
    cuisines = p.split_terms(data.get("recipeCuisine"))
    keywords = p.split_terms(data.get("keywords"))

    diets: dict[str, str] = {}
    for label in p.as_list(data.get("suitableForDiet")):
        diet = p.diet_for(str(label))
        if diet:
            diets.setdefault(diet, str(label))
    tags: list[str] = []
    for kw in keywords:
        diet = p.diet_for(kw)
        if diet:
            diets.setdefault(diet, kw)
        elif kw not in categories and kw not in cuisines:
            tags.append(kw)

    recipe = Recipe(
        source_id=source_id,
        url=url,
        name=p.clean_text(data.get("name") or data.get("headline")),
        description=p.clean_text(data.get("description")) or None,
        ingredients=p.parse_ingredient_lines([(str(i), None) for i in p.as_list(data.get("recipeIngredient"))]),
        steps=parse_instructions(data.get("recipeInstructions")),
        servings=servings,
        servings_text=servings_text,
        prep_time_min=p.parse_iso_duration(data.get("prepTime")),
        cook_time_min=p.parse_iso_duration(data.get("cookTime")),
        total_time_min=p.parse_iso_duration(data.get("totalTime")),
        dish_type=categories[0] if categories else None,
        categories=categories,
        cuisines=cuisines,
        tags=tags,
        diets=diets,
        image_url=_image_url(data.get("image")),
        author=_author(data.get("author")),
        date_published=str(data.get("datePublished")) if data.get("datePublished") else None,
        extraction_method="json-ld",
    )
    return recipe
