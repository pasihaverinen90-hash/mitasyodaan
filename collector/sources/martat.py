"""Martat (Marttaliitto): reseptisivuilla ei ole schema.org/Recipe JSON-LD:tä.

Rakenne (h-recipe-mikroformaatti, tarkistettu 2026-12-04):
* `.single-recipe-header h1` nimi, `.single-recipe-header .text` annosmäärä ("4 annosta")
* `.keywords a` avainsanat; linkin hakuparametri kertoo tyypin
  (recipe_classes = ruokalaji, diets = ruokavalio, seasonals/ingredients/... = tunniste)
* `.instructions` sisältää reseptin vapaana, vaihtelevasti muotoiltuna tekstinä:
  - ainekset kappaleina tai <div>-riveinä (<br>-rivinvaihdoin); ryhmäotsikot
    lihavoituna/kursiivina tai kaksoispisteeseen päättyvinä ("Liemi:", *pesto*)
  - valmistusvaiheet numeroituna listana (<ol>) tai riveinä "1. ...", "2. ..."
  - resepti voi koostua useasta osiosta (ainekset + vaiheet, "Kuorrute:" + vaiheet)
  - vinkit listoina tai kappaleina
* `.p-ingredient` ("Pääraaka-aineet") on ravintolaskennan nimikkeistö, joka ei vastaa
  reseptin aineksia, joten sitä EI käytetä ainesosina.
* Valmistusaikoja sivuilla ei ole.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from .. import parsing as p
from ..models import Recipe, Step
from .base import Source

_QTY_START = re.compile(r"^(?:n\.\s*|noin\s+)?(?:\d|[½¼¾⅓⅔⅛])")
_NUMBERED_STEP = re.compile(r"^(\d{1,2})[.)]\s*(?=[^\d\s])(?=.{15,})")
_SKIP_LINES = re.compile(r"^(testattu marttakeittiössä|resepti:|kuva:|ohje:)", re.I)
_EMPHASIS = {"strong", "b", "em", "i"}
_BLOCKS = {"p", "div", "section", "article", "blockquote", "figure", "h3", "h4", "h5", "h6"}


@dataclass
class _Line:
    kind: str            # "text" | "ol" | "ul" | "header"
    text: str
    emphasized: bool = False
    list_id: int = 0     # saman listan kohdat


def _tokenize(container: Tag) -> list[_Line]:
    """Muuttaa sisällön riveiksi dokumentin järjestyksessä. Rivi katkeaa <br>-tagiin
    ja lohkoelementtien rajoille; listojen kohdat ovat omia rivejään."""
    lines: list[_Line] = []
    buf: list[str] = []
    emph: list[bool] = []
    list_counter = 0

    def flush() -> None:
        text = p.clean_text("".join(buf))
        if text:
            lines.append(_Line("text", text, bool(emph) and all(emph)))
        buf.clear()
        emph.clear()

    def walk(el: Tag, in_emphasis: bool) -> None:
        nonlocal list_counter
        for child in el.children:
            if isinstance(child, NavigableString):
                if child.strip():
                    buf.append(str(child))
                    emph.append(in_emphasis)
                else:
                    buf.append(" ")
                continue
            if not isinstance(child, Tag) or child.name in ("script", "style", "h2"):
                continue
            if child.name == "br":
                flush()
            elif child.name in ("ol", "ul"):
                flush()
                list_counter += 1
                for li in child.find_all("li", recursive=False):
                    text = p.clean_text(li.get_text(" "))
                    if text:
                        lines.append(_Line(child.name, text, list_id=list_counter))
            elif child.name in ("h3", "h4", "h5", "h6"):
                flush()
                text = p.clean_text(child.get_text(" "))
                if text:
                    lines.append(_Line("header", text, True))
            elif child.name in _BLOCKS:
                flush()
                walk(child, in_emphasis)
                flush()
            else:  # inline-elementti (span, strong, a, ...)
                walk(child, in_emphasis or child.name in _EMPHASIS)

    walk(container, False)
    flush()
    return [ln for ln in lines if not _SKIP_LINES.match(ln.text)]


def _as_header(line: _Line) -> tuple[str, str] | None:
    """Palauttaa (ryhmän nimi, saman rivin loppuosa), jos rivi on ryhmäotsikko."""
    text = line.text
    if _QTY_START.match(text) or len(text) > 60:
        return None
    if line.kind == "header" or line.emphasized or text.endswith((":", "esim.", ",")):
        return text.rstrip(":,").strip(), ""
    if ":" in text:  # "Koristeeksi: yrttejä"
        head, rest = (s.strip() for s in text.split(":", 1))
        if head and len(head) < 30:
            return head, rest
    return None


class MartatSource(Source):
    id = "martat"
    name = "Martat"
    base_url = "https://www.martat.fi"
    # Reseptilistaus (https://www.martat.fi/reseptit/#/?...) renderöidään JavaScriptillä
    # eikä sisällä reseptilinkkejä, joten URL:t luetaan sivustokartasta.
    listing_urls: list[str] = []
    sitemap_urls = ["https://www.martat.fi/sitemap.xml"]
    recipe_url_pattern = r"^https://www\.martat\.fi/reseptit/(?!page/)[^/?#]+/$"

    def parse_recipe(self, html: str, url: str) -> Recipe | None:
        soup = BeautifulSoup(html, "html.parser")
        root = soup.select_one(".h-recipe")
        title = soup.select_one(".single-recipe-header h1")
        if not root or not title:
            return None

        recipe = Recipe(source_id=self.id, url=url, name=p.clean_text(title.get_text()),
                        extraction_method="html", author="Martat")
        header = soup.select_one(".single-recipe-header")
        desc = header.find("p") if header else None
        recipe.description = p.clean_text(desc.get_text(" ")) if desc else None
        yield_el = soup.select_one(".single-recipe-header .buttons .text")
        if yield_el:
            recipe.servings, recipe.servings_text = p.parse_yield(yield_el.get_text())

        self._parse_keywords(soup, recipe)
        container = soup.select_one(".instructions")
        if container:
            self._parse_body(_tokenize(container), recipe)

        photo = soup.select_one(".u-photo")
        og = soup.find("meta", property="og:image")
        if photo and p.clean_text(photo.get_text()).startswith("http"):
            recipe.image_url = p.clean_text(photo.get_text())
        elif og and og.get("content"):
            recipe.image_url = og["content"]
        published = soup.find("meta", property="article:published_time")
        recipe.date_published = published.get("content") if published else None
        return recipe

    @staticmethod
    def _parse_keywords(soup: BeautifulSoup, recipe: Recipe) -> None:
        for a in soup.select(".keywords a[href]"):
            label = p.clean_text(a.get_text())
            if not label:
                continue
            fragment = urlsplit(a["href"]).fragment  # "/?search=&diets=vegaaninen&..."
            params = parse_qs(fragment.split("?", 1)[-1])
            if params.get("diets"):
                recipe.diets.setdefault(p.diet_for(label) or label.lower(), label)
            elif params.get("recipe_classes") or params.get("recipeClasses"):
                if label not in recipe.categories:
                    recipe.categories.append(label)
            elif label not in recipe.tags:
                recipe.tags.append(label)
        recipe.dish_type = recipe.categories[0] if recipe.categories else None

    @staticmethod
    def _parse_body(lines: list[_Line], recipe: Recipe) -> None:
        has_steps = any(ln.kind == "ol" or _NUMBERED_STEP.match(ln.text) for ln in lines)
        # Ohjeen jälkeen aineksia luetaan vain uuden ryhmäotsikon alta (esim. "Kuorrute:");
        # muuten ohjeen jälkeinen teksti on vinkkejä.
        collecting_ingredients = True
        group: str | None = None
        steps_section: str | None = None   # osion nimi vaiheille ("Kuorrute")
        ul_lists: dict[int, list[str]] = {}
        for ln in lines:
            if ln.kind == "ul":
                ul_lists.setdefault(ln.list_id, []).append(ln.text)

        handled_lists: set[int] = set()
        for ln in lines:
            if ln.kind == "ol":
                recipe.steps.append(Step(ln.text, steps_section))
                collecting_ingredients = False
                continue
            m = _NUMBERED_STEP.match(ln.text)
            if m and ln.kind == "text":
                recipe.steps.append(Step(ln.text[m.end():].strip(), steps_section))
                collecting_ingredients = False
                continue
            if ln.kind == "ul":
                if ln.list_id in handled_lists:
                    continue
                handled_lists.add(ln.list_id)
                items = ul_lists[ln.list_id]
                # Ainesosaluettelo vain, jos valtaosa riveistä alkaa määrällä; muuten vinkkejä.
                if collecting_ingredients and sum(bool(_QTY_START.match(i)) for i in items) * 2 >= len(items):
                    recipe.ingredients.extend(p.parse_ingredient(i, group) for i in items)
                continue

            header = _as_header(ln)
            if header:
                group, rest = header
                group = group or None
                if recipe.steps:
                    steps_section = group
                collecting_ingredients = True
                if rest:
                    recipe.ingredients.append(p.parse_ingredient(rest, group))
                continue
            if not collecting_ingredients:
                continue  # vinkki tai muu ohjeen jälkeinen teksti
            if len(ln.text) > 80 and not _QTY_START.match(ln.text):
                # Proosaa ainesten seassa: valmistusohje, jos muuta ohjetta ei ole.
                if not has_steps:
                    recipe.steps.append(Step(ln.text))
                continue
            if not _QTY_START.match(ln.text) and ln.text.endswith((".", "!", "?")) and len(ln.text) > 40:
                continue  # johdanto- tai vinkkivirke
            recipe.ingredients.append(p.parse_ingredient(ln.text, group))
