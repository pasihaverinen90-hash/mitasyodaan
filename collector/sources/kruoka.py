from .base import Source


class KRuokaSource(Source):
    id = "kruoka"
    name = "K-Ruoka"
    base_url = "https://www.k-ruoka.fi"
    listing_urls = ["https://www.k-ruoka.fi/reseptit"]
    sitemap_urls = ["https://www.k-ruoka.fi/sitemap-https.xml"]
    sitemap_child_pattern = r"resep"
    recipe_url_pattern = r"^https://www\.k-ruoka\.fi/reseptit/[^/?#]+$"
    notes = (
        "Sivusto palauttaa automaattisille pyynnöille HTTP 403 ja CAPTCHA-tarkistuksen "
        "(tarkistettu 2026-12-04). Estoa ei ohiteta: lähde ohitetaan ja tila merkitään "
        "'blocked'. Kerääjä toimii, jos sivusto myöhemmin sallii pääsyn."
    )
