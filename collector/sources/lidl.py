import re

from bs4 import BeautifulSoup

from .. import parsing as p
from ..models import Step
from .base import Source

_STEP_NUMBER = re.compile(r"^\d{1,2}[.)]\s*")


class LidlSource(Source):
    id = "lidl"
    name = "Lidl"
    base_url = "https://reseptit.lidl.fi"
    listing_urls = ["https://reseptit.lidl.fi/kategoriat/arkiruoka"]
    sitemap_urls = ["https://reseptit.lidl.fi/sitemap.xml"]
    recipe_url_pattern = r"^https://reseptit\.lidl\.fi/reseptit/[^/?#]+$"

    def postprocess(self, recipe, html):
        super().postprocess(recipe, html)
        if recipe.steps:
            return
        # Osassa resepteistä JSON-LD:n recipeInstructions on tyhjä lista, vaikka ohje
        # näkyy sivulla: <ol data-rid="cooking-step"><p>1. ...</p>...</ol>
        soup = BeautifulSoup(html, "html.parser")
        ol = soup.select_one('ol[data-rid="cooking-step"]')
        if not ol:
            return
        for el in ol.find_all(["li", "p"], recursive=False):
            text = _STEP_NUMBER.sub("", p.clean_text(el.get_text(" ")))
            if text:
                recipe.steps.append(Step(text))
        if recipe.steps:
            recipe.extraction_method = "json-ld+html"
