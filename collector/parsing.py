"""Yleiset jäsennysapurit: tekstin siivous, ajat, annosmäärät, ainesosat, ruokavaliot.

Periaate: mitään ei arvata. Jos määrää, yksikköä tai aikaa ei voi lukea
yksiselitteisesti lähteestä, kenttä jää tyhjäksi (None) ja alkuperäinen teksti
säilytetään.
"""

from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .brands import debrand
from .models import Ingredient

# --- teksti ------------------------------------------------------------------

def clean_text(value: object) -> str:
    """Poistaa HTML-tagit ja entiteetit sekä tiivistää välilyönnit."""
    if value is None:
        return ""
    text = str(value)
    if "<" in text and ">" in text:
        text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def normalize_name(name: str) -> str:
    """Reseptin nimi duplikaattivertailua varten: pienet kirjaimet, ei välimerkkejä."""
    text = clean_text(name).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_url(url: str) -> str:
    """Kanoninen muoto: https, pienet kirjaimet isäntänimessä, ei kyselyä eikä fragmenttia."""
    parts = urlsplit(url.strip())
    return urlunsplit(("https", parts.netloc.lower(), parts.path or "/", "", ""))


def as_list(value: object) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def split_terms(value: object) -> list[str]:
    """Pilkuilla erotettu merkkijono tai lista -> siistit termit, järjestys säilyttäen."""
    out: list[str] = []
    for item in as_list(value):
        if isinstance(item, dict):
            item = item.get("name") or ""
        for part in str(item).split(","):
            term = clean_text(part)
            if term and term not in out:
                out.append(term)
    return out


# --- ajat ----------------------------------------------------------------------

_ISO_DURATION = re.compile(
    r"^P(?:(?P<d>\d+(?:\.\d+)?)D)?(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?(?:(?P<s>\d+(?:\.\d+)?)S)?)?$",
    re.I,
)


def parse_iso_duration(value: object) -> int | None:
    """ISO 8601 -kesto minuutteina. Nolla tulkitaan puuttuvaksi (lähteet käyttävät
    "PT0M"-arvoa, kun aikaa ei ole ilmoitettu)."""
    if not value or not isinstance(value, str):
        return None
    m = _ISO_DURATION.match(value.strip())
    if not m:
        return None
    d, h, mi, s = (float(m.group(k) or 0) for k in "dhms")
    minutes = round(d * 1440 + h * 60 + mi + s / 60)
    return minutes or None


def parse_finnish_duration(text: str) -> int | None:
    """Esim. "1 t 10 min", "45 min", "1,5 h", "2 tuntia" -> minuutit."""
    if not text:
        return None
    t = clean_text(text).lower().replace(",", ".")
    hours = re.search(r"(\d+(?:\.\d+)?)\s*(?:h|t|tunti|tuntia|tuntiä)\b", t)
    mins = re.search(r"(\d+)\s*(?:min|minuuttia|minuutti)\b", t)
    if not hours and not mins:
        return None
    total = (float(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
    return round(total) or None


# --- annosmäärä ------------------------------------------------------------------

def parse_yield(value: object) -> tuple[int | None, str | None]:
    """recipeYield voi olla luku, merkkijono tai lista ("8", "8 annosta").
    Palauttaa (annoksia, alkuperäinen teksti)."""
    items = [clean_text(part) for v in as_list(value) for part in str(v).split(",") if clean_text(part)]
    if not items:
        return None, None
    # Suositaan tekstiä, jossa on yksikkö (esim. "8 annosta") alkuperäiseksi tekstiksi.
    raw = next((i for i in items if re.search(r"[^\d\s]", i)), items[0])
    m = re.search(r"\d+", raw)
    servings = int(m.group()) if m else None
    if servings is not None and re.search(r"\b(kpl|kappaletta|pala|palaa|cm|l|dl|g|kg)\b", raw.lower()):
        servings = None  # esim. "24 kpl" tai "1 l" ei ole annosmäärä
    return servings, raw


# --- ainesosat ----------------------------------------------------------------------

_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": 0.125, "⅕": 0.2}

UNITS = [
    # massa ja tilavuus
    "kg", "g", "mg", "l", "dl", "cl", "ml", "rkl", "tl", "mm", "kkp", "maustemitta", "maustemittaa",
    # pakkaukset ja kappaleet (perus- ja partitiivimuodot)
    "kpl", "pkt", "prk", "pss", "tlk", "rs", "plo", "ps", "pak", "kuppi",
    "paketti", "pakettia", "purkki", "purkkia", "pussi", "pussia", "tölkki", "tölkkiä",
    "rasia", "rasiaa", "pullo", "pulloa", "nippu", "nippua", "ruukku", "ruukkua",
    "annos", "annosta", "viipale", "viipaletta", "siivu", "siivua", "pala", "palaa",
    "levy", "levyä", "tanko", "tankoa", "oksa", "oksaa", "kynsi", "kynttä", "lehti", "lehteä",
    "varsi", "vartta", "kourallinen", "kourallista", "ripaus", "hyppysellinen", "loraus",
    "tilkka", "nokare", "kupillinen", "lasillinen", "cm",
]
_UNIT_RE = "|".join(sorted((re.escape(u) for u in UNITS), key=len, reverse=True))
_NUM = r"(?:\d+(?:[.,]\d+)?\s*[½¼¾⅓⅔⅛⅕]?|[½¼¾⅓⅔⅛⅕]|\d+/\d+)"
_INGREDIENT_RE = re.compile(
    rf"^(?:(?:n\.|noin|ca\.?)\s*)?(?P<q>{_NUM})(?:\s*(?:-|–|—)\s*(?P<q2>{_NUM}))?"
    rf"(?:\s*(?P<unit>{_UNIT_RE})\.?(?=\s|$|\)))?\s*(?P<name>.*)$",
    re.I,
)
_AMOUNT_ONLY_RE = re.compile(
    rf"^(?:(?:n\.|noin|ca\.?)\s*)?(?P<q>{_NUM})(?:\s*(?:-|–|—)\s*(?P<q2>{_NUM}))?"
    rf"(?:\s*(?P<unit>{_UNIT_RE})\.?)?\s*(?P<rest>.*)$",
    re.I,
)


def _to_number(text: str | None) -> float | None:
    if not text:
        return None
    t = text.strip().replace(",", ".").replace(" ", "")
    if "/" in t:
        a, b = t.split("/", 1)
        try:
            return float(a) / float(b)
        except (ValueError, ZeroDivisionError):
            return None
    value = 0.0
    if t and t[-1] in _FRACTIONS:
        value += _FRACTIONS[t[-1]]
        t = t[:-1]
    if t:
        try:
            value += float(t)
        except ValueError:
            return None
    return round(value, 4)


def parse_ingredient(raw: str, group: str | None = None) -> Ingredient:
    """Jäsentää ainesosarivin. `raw_text` säilyttää lähteen rivin sellaisenaan, `text` on
    sama rivi ilman tuotemerkkejä, ja määrä, yksikkö ja nimi luetaan siitä."""
    original = clean_text(raw)
    text = debrand(original)
    m = _INGREDIENT_RE.match(text)
    if not m or not m.group("name"):
        return Ingredient(raw_text=original, text=text, name=text, group=group)
    return Ingredient(
        raw_text=original,
        text=text,
        name=m.group("name").strip(" ,"),
        quantity=_to_number(m.group("q")),
        quantity_max=_to_number(m.group("q2")),
        unit=m.group("unit").lower() if m.group("unit") else None,
        group=group,
    )


def parse_amount_and_name(amount: str, name: str, group: str | None = None) -> Ingredient:
    """Kun lähde antaa määrän ja nimen erikseen (esim. Sydänmerkki)."""
    amount, name = clean_text(amount), clean_text(name)
    raw = f"{amount} {name}".strip()
    generic = debrand(name) if name else name
    text = f"{amount} {generic}".strip()
    m = _AMOUNT_ONLY_RE.match(amount) if amount else None
    if not m:
        # Määrää ei voi tulkita yksiselitteisesti: säilytetään vain teksti.
        return Ingredient(raw_text=raw, text=text, name=generic or text, group=group)
    # Määräkentän lisätarkenne (esim. "2 tlk (à 250 ml)") siirretään nimen alkuun.
    rest = m.group("rest").strip()
    return Ingredient(
        raw_text=raw,
        text=text,
        name=f"{rest} {generic}".strip() if rest else generic,
        quantity=_to_number(m.group("q")),
        quantity_max=_to_number(m.group("q2")),
        unit=m.group("unit").lower() if m.group("unit") else None,
        group=group,
    )


# Sanat, jotka ainesosalistassa ovat ryhmäotsikoita, eivät aineksia. Osa sivustoista
# merkitsee ne aineksiksi (esim. Snellman: "1 kpl Lisäksi").
_GROUP_HEADER_WORDS = {
    "lisäksi", "tarjoiluun", "tarjoilu", "koristeluun", "koristeeksi", "koristelu", "pinnalle",
    "päälle", "täytteeseen", "pohjaan", "kastikkeeseen", "kuorrutukseen", "marinadiin",
}


def ingredient_group_header(text: str) -> str | None:
    """Palauttaa ryhmän nimen, jos rivi on ryhmäotsikko ("Kastike:", "Lisäksi")."""
    core = re.sub(r"^1\s*kpl\s+", "", clean_text(text)).strip()
    if core.endswith(":"):
        name = core[:-1].strip()
        if name and len(name) <= 40 and not _INGREDIENT_RE.match(name):
            return name
        return None
    return core if core.lower() in _GROUP_HEADER_WORDS else None


def parse_ingredient_lines(lines: list[tuple[str, str | None]]) -> list[Ingredient]:
    """Jäsentää (rivi, ryhmä) -parit. Ryhmäotsikkorivit poistetaan ja niiden nimi annetaan
    seuraaville riveille, joilla ei ole omaa ryhmää."""
    out: list[Ingredient] = []
    current: str | None = None
    for raw, group in lines:
        if not clean_text(raw):
            continue
        header = ingredient_group_header(raw)
        if header:
            current = header
            continue
        out.append(parse_ingredient(raw, group or current))
    return out


# --- ruokavaliot ----------------------------------------------------------------------

# Lähteen merkintä (pienillä kirjaimilla) -> kanoninen ruokavalio.
DIET_ALIASES = {
    "gluteeniton": "gluteeniton", "glutenfreediet": "gluteeniton", "gluteenittomat reseptit": "gluteeniton",
    "laktoositon": "laktoositon", "laktoosittomat reseptit": "laktoositon",
    "vähälaktoosinen": "vähälaktoosinen", "lowlactosediet": "vähälaktoosinen",
    "maidoton": "maidoton", "maidottomat reseptit": "maidoton",
    "kananmunaton": "kananmunaton", "munaton": "kananmunaton",
    "vegaaninen": "vegaaninen", "vegaani": "vegaaninen", "vega": "vegaaninen", "vegan": "vegaaninen",
    "vegandiet": "vegaaninen", "vegaaniset reseptit": "vegaaninen",
    "kasvis": "kasvis", "kasvisruoka": "kasvis", "kasvisruoat": "kasvis", "kasvis (lakto-ovo)": "kasvis",
    "lakto-ovo": "kasvis", "vegetariandiet": "kasvis", "kasvisreseptit": "kasvis",
    "pähkinätön": "pähkinätön",
    "vähäkalorinen": "vähäkalorinen", "lowcaloriediet": "vähäkalorinen",
    "vähärasvainen": "vähärasvainen", "lowfatdiet": "vähärasvainen",
    "vähäsuolainen": "vähäsuolainen", "lowsaltdiet": "vähäsuolainen",
    "diabeticdiet": "diabeetikoille", "halaldiet": "halal", "kosherdiet": "kosher",
    "hinduidiet": "hindu",
}


def diet_for(label: str) -> str | None:
    key = clean_text(label).lower()
    key = key.rsplit("/", 1)[-1]  # https://schema.org/GlutenFreeDiet -> glutenfreediet
    return DIET_ALIASES.get(key)
