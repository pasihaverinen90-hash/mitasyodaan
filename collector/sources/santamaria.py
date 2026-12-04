from bs4 import BeautifulSoup

from .base import Source


class SantaMariaSource(Source):
    id = "santamaria"
    name = "Santa Maria"
    base_url = "https://www.santamariaworld.com"
    listing_urls = ["https://www.santamariaworld.com/fi/reseptit/"]
    recipe_url_pattern = r"^https://www\.santamariaworld\.com/fi/reseptit/[^/?#]+/$"
    # Sivuston JSON-LD sisältää valmistusohjeissa escapoimatonta HTML:ää.
    repair_jsonld = True

    def link_selector(self) -> str:
        # Listauksessa on myös teemasivuja (esim. /fi/reseptit/aasia/); reseptikortit
        # tunnistetaan luokasta.
        return "a.sm-recipe-card__link[href], a.sm-recipe-card__image-link[href]"

    def next_listing_url(self, html: str, page_url: str, page_no: int) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        a = soup.select_one('a[href*="/fi/reseptit/LoadMore?page="]')
        if not a:
            return None
        return "https://www.santamariaworld.com" + a["href"] if a["href"].startswith("/") else a["href"]

    def postprocess(self, recipe, html):
        super().postprocess(recipe, html)
        if recipe.image_url:
            recipe.image_url = recipe.image_url.replace(".com//", ".com/")
