import re

from .base import Source


class SnellmanSource(Source):
    id = "snellman"
    name = "Snellman"
    base_url = "https://snellman.fi"
    listing_urls = ["https://snellman.fi/fi/reseptit/"]
    sitemap_urls = ["https://snellman.fi/sitemap_index.xml"]
    sitemap_child_pattern = r"recipe|resept"
    recipe_url_pattern = r"^https://snellman\.fi/fi/reseptit/(?!page/)[^/?#]+/$"

    def next_listing_url(self, html: str, page_url: str, page_no: int) -> str | None:
        # Sivutus: /fi/reseptit/page/2/, /page/3/, ...
        target = f"https://snellman.fi/fi/reseptit/page/{page_no + 1}/"
        return target if re.search(re.escape(target), html) else None
