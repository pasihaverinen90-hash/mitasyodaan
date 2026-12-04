"""Sydänmerkki: sivuilla ei ole schema.org/Recipe JSON-LD:tä, joten resepti
jäsennetään HTML-rakenteesta (luokat single-recipe__*)."""

from __future__ import annotations

from bs4 import BeautifulSoup

from .. import parsing as p
from ..jsonld import find_recipe_jsonld
from ..models import Recipe, Step
from .base import Source


class SydanmerkkiSource(Source):
    id = "sydanmerkki"
    name = "Sydänmerkki"
    base_url = "https://www.sydanmerkki.fi"
    listing_urls = ["https://www.sydanmerkki.fi/reseptit"]
    sitemap_urls = ["https://www.sydanmerkki.fi/sitemap.xml"]
    # Kuluttajareseptit; "kiltaRecipes" ovat ammattilaisreseptejä.
    sitemap_child_pattern = r"section-recipes-"
    recipe_url_pattern = r"^https://www\.sydanmerkki\.fi/resepti/[^/?#]+$"

    def parse_recipe(self, html: str, url: str) -> Recipe | None:
        data = find_recipe_jsonld(html)
        if data:  # jos sivusto lisää JSON-LD:n myöhemmin, käytetään sitä
            return super().parse_recipe(html, url)

        soup = BeautifulSoup(html, "html.parser")
        title = soup.select_one("h1.single-recipe__title")
        if not title:
            return None

        recipe = Recipe(source_id=self.id, url=url, name=p.clean_text(title.get_text()),
                        extraction_method="html")
        desc = soup.select_one(".single-recipe__description")
        recipe.description = p.clean_text(desc.get_text(" ")) if desc else None

        # Ainekset: sama lista on sivulla useaan kertaan (työpöytä/mobiili/tulostus),
        # joten käytetään ensimmäistä.
        lst = soup.select_one("dl.single-recipe__ingredients__list")
        group = None
        if lst:
            for el in lst.find_all(["dt", "dd"], recursive=False):
                if el.name == "dt":
                    group = p.clean_text(el.get_text()) or None
                    continue
                amount = el.select_one(".single-recipe__ingredients__item__amount")
                name = el.select_one(".single-recipe__ingredients__item__name")
                ing = p.parse_amount_and_name(
                    amount.get_text() if amount else "", name.get_text() if name else "", group
                )
                if ing.raw_text:
                    recipe.ingredients.append(ing)

        steps_box = soup.select_one(".single-recipe__steps")
        if steps_box:
            for item in steps_box.select(".single-recipe__steps__item"):
                text = p.clean_text(item.get_text(" "))
                text = text.split(". ", 1)[1] if text[:3].rstrip(". ").isdigit() and ". " in text else text
                if text:
                    recipe.steps.append(Step(text))

        for meta in soup.select(".single-recipe__metadata__item"):
            label = p.clean_text(meta.select_one(".single-recipe__metadata__description").get_text()
                                 if meta.select_one(".single-recipe__metadata__description") else "")
            value_el = meta.select_one(".single-recipe__metadata__number")
            value = p.clean_text(value_el.get_text(" ")) if value_el else ""
            label_l = label.lower()
            if label_l.startswith("annoksia"):
                recipe.servings, recipe.servings_text = p.parse_yield(value)
            elif label_l.startswith("valmistusaika"):
                # Sivusto ilmoittaa yhden kokonaisajan.
                recipe.total_time_min = p.parse_finnish_duration(value)

        # Ruokavaliomerkinnät (esim. "Gluteeniton", "Munaton").
        for label_el in soup.select(".abbreviation-container .tooltip-description"):
            label = p.clean_text(label_el.get_text()).rstrip(",")
            diet = p.diet_for(label)
            if diet:
                recipe.diets.setdefault(diet, label)

        # Kategoriat ("Pääruoat", "Keitot", ...); ensimmäinen on ruokalaji.
        for pill in soup.select(".single-recipe__category-pills .link-list__pill"):
            value = p.clean_text(pill.get_text())
            if value and value not in recipe.categories:
                recipe.categories.append(value)
        recipe.dish_type = recipe.categories[0] if recipe.categories else None

        og = soup.find("meta", property="og:image")
        img = soup.select_one('img[itemprop="image"]')
        if img and img.get("src"):
            recipe.image_url = img["src"]
            recipe.image_credit = p.clean_text(img.get("alt")) or None
        elif og and og.get("content"):
            recipe.image_url = og["content"]
        date = soup.select_one('meta[itemprop="datePublished"]')
        recipe.date_published = date.get("content") if date else None
        recipe.author = "Sydänmerkki"
        return recipe
