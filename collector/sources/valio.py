from .base import Source


class ValioSource(Source):
    id = "valio"
    name = "Valio"
    base_url = "https://www.valio.fi"
    # Listaus https://www.valio.fi/hakutulokset/?content-kind=recipes renderöidään
    # JavaScriptillä eikä sisällä reseptilinkkejä HTML:ssä. Siksi URL:t haetaan
    # robots.txt:n ilmoittamista sivustokartoista.
    listing_urls: list[str] = []
    sitemap_urls = ["https://www.valio.fi/sitemap_index.xml"]
    sitemap_child_pattern = r"vl_recipe-sitemap\d*\.xml$"
    recipe_url_pattern = r"^https://www\.valio\.fi/reseptit/[^/?#]+/$"
