from .base import Source


class YhteishyvaSource(Source):
    id = "yhteishyva"
    name = "Yhteishyvä"
    base_url = "https://yhteishyva.fi"
    listing_urls = ["https://yhteishyva.fi/listaus/reseptit"]
    # "Näytä lisää" toimii JavaScriptillä; loput URL:t sivustokartasta.
    sitemap_urls = ["https://yhteishyva.fi/sitemap.xml"]
    sitemap_child_pattern = r"recipe-sitemap"
    recipe_url_pattern = r"^https://yhteishyva\.fi/reseptit/[^/?#]+/[A-Za-z0-9]+$"
