from .base import Source


class ArlaSource(Source):
    id = "arla"
    name = "Arla"
    base_url = "https://www.arla.fi"
    listing_urls = ["https://www.arla.fi/reseptit/kaikki-teemat/helppoa-arkiruokaa/"]
    # Listaus lataa lisää reseptejä JavaScriptillä; sen jälkeen käytetään sivustokarttaa.
    sitemap_urls = ["https://www.arla.fi/sitemap.index.xml"]
    sitemap_child_pattern = r"RecipeSitemap"
    # Yksi polkusegmentti /reseptit/<nimi>/; teemasivut ym. rajataan pois.
    recipe_url_pattern = r"^https://www\.arla\.fi/reseptit/(?!kaikki-teemat/|teemat/|haku/)[^/?#]+/$"
