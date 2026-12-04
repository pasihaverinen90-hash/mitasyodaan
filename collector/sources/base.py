"""Lähdekohtaisten kerääjien pohjaluokka.

Uusi lähde = aliluokka, joka asettaa vähintään luokkamuuttujat `id`, `name`,
`base_url`, `recipe_url_pattern` ja jonkin löytämistavan (`listing_urls` ja/tai
`sitemap_urls`). Jos sivulla on schema.org/Recipe JSON-LD, `parse_recipe`
toimii sellaisenaan; muuten se ylikirjoitetaan (ks. sydanmerkki.py).
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from typing import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http import PoliteClient
from ..jsonld import find_recipe_jsonld, recipe_from_jsonld
from ..models import Recipe
from ..parsing import normalize_url

log = logging.getLogger(__name__)


class Source:
    id: str = ""
    name: str = ""
    base_url: str = ""
    # Listaussivut, joilta reseptilinkit haetaan ensin (sivutusta seurataan).
    listing_urls: list[str] = []
    # Sivustokartat, joihin siirrytään, kun listaussivut on käyty läpi.
    sitemap_urls: list[str] = []
    # Sivustokartta-indeksistä seurataan vain näihin osuvia alikarttoja.
    sitemap_child_pattern: str = r"."
    # Säännöllinen lauseke, johon yksittäisen reseptin URL osuu.
    recipe_url_pattern: str = ""
    # Listaussivuja enintään (suoja ikuista sivutusta vastaan).
    max_listing_pages: int = 200
    # Saako JSON-LD:tä yrittää korjata, jos se on rikkinäistä.
    repair_jsonld: bool = False
    # Huomautus dokumentaatioon / lokiin (esim. tunnettu pääsyesto).
    notes: str = ""

    def __init__(self) -> None:
        self._recipe_re = re.compile(self.recipe_url_pattern)
        self._child_re = re.compile(self.sitemap_child_pattern)

    # --- URL-osoitteiden löytäminen ------------------------------------------------
    def is_recipe_url(self, url: str) -> bool:
        return bool(self._recipe_re.match(url))

    def extract_recipe_links(self, html: str, page_url: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        links: list[str] = []
        for a in soup.select(self.link_selector()):
            href = a.get("href")
            if not href:
                continue
            url = normalize_url(urljoin(page_url, href))
            if self.is_recipe_url(url) and url not in links:
                links.append(url)
        return links

    def link_selector(self) -> str:
        return "a[href]"

    def next_listing_url(self, html: str, page_url: str, page_no: int) -> str | None:
        """Seuraavan listaussivun osoite. Oletuksena rel="next"."""
        soup = BeautifulSoup(html, "html.parser")
        nxt = soup.select_one('a[rel~="next"], link[rel~="next"]')
        return urljoin(page_url, nxt["href"]) if nxt and nxt.get("href") else None

    def initial_discovery_state(self) -> dict:
        return {
            "listing_queue": list(self.listing_urls),
            "listing_pages": 0,
            "sitemap_queue": list(self.sitemap_urls),
            "done": False,
        }

    def discover(self, client: PoliteClient, state: dict) -> Iterator[tuple[list[str], dict]]:
        """Tuottaa (löydetyt URL:t, uusi tila) -pareja sivu kerrallaan. Tila on
        JSON-sarjallistettava, joten keskeytynyt löytäminen jatkuu samasta kohdasta."""
        while state["listing_queue"] and state["listing_pages"] < self.max_listing_pages:
            page_url = state["listing_queue"].pop(0)
            state["listing_pages"] += 1
            resp = client.get(page_url)
            links = self.extract_recipe_links(resp.text, resp.url)
            nxt = self.next_listing_url(resp.text, resp.url, state["listing_pages"])
            if nxt and links:
                state["listing_queue"].insert(0, nxt)
            log.info("[%s] listaussivu %s: %d reseptilinkkiä", self.id, page_url, len(links))
            yield links, state

        while state["sitemap_queue"]:
            sm_url = state["sitemap_queue"].pop(0)
            resp = client.get(sm_url)
            children, locs = self._parse_sitemap(resp.content)
            state["sitemap_queue"][:0] = [c for c in children if self._child_re.search(c)]
            links = [normalize_url(u) for u in locs if self.is_recipe_url(normalize_url(u))]
            log.info("[%s] sivustokartta %s: %d reseptilinkkiä", self.id, sm_url, len(links))
            yield links, state

        state["done"] = True
        yield [], state

    @staticmethod
    def _parse_sitemap(content: bytes) -> tuple[list[str], list[str]]:
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            log.warning("Sivustokarttaa ei voitu jäsentää: %s", exc)
            return [], []
        locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
        if root.tag.endswith("sitemapindex"):
            return locs, []
        return [], locs

    # --- reseptisivun jäsennys ---------------------------------------------------------
    def parse_recipe(self, html: str, url: str) -> Recipe | None:
        """Palauttaa reseptin tai None, jos sivu ei ole resepti."""
        data = find_recipe_jsonld(html, allow_repair=self.repair_jsonld)
        if not data:
            return None
        recipe = recipe_from_jsonld(data, url, self.id)
        self.postprocess(recipe, html)
        return recipe

    def postprocess(self, recipe: Recipe, html: str) -> None:
        """Lähdekohtaiset täydennykset JSON-LD:n jälkeen (oletuksena ei mitään)."""
        if not recipe.image_url:
            soup = BeautifulSoup(html, "html.parser")
            og = soup.find("meta", property="og:image")
            if og and og.get("content"):
                recipe.image_url = og["content"]
