"""Tuotemerkkien poisto: brändituotteet korvataan yleisnimillä.

Ainesosat halutaan yleisniminä ("voita", "kookosmaitoa"), ei brändituotteina
("Arla® Meijerivoita", "Santa Maria kookosmaitoa"). Rivi käsitellään vaiheittain:

1. PRODUCT_RULES: tunnetut tuotenimet korvataan yleisnimellä (Apetina → salaattijuusto).
2. COMPANY_BRANDS: valmistajien ja tuotesarjojen nimet poistetaan (Valio, Arla, ...).
3. Vain riveillä, joista edellä poistettiin jotain:
   MARKETING (markkinointisanat, esim. "Kunnon", "original") poistetaan,
   ENGLISH_TERMS (englanninkieliset tuotenimet ja maut) suomennetaan, ja
   isot alkukirjaimet muutetaan pieniksi.

Säännöt ovat sanastoja, joita täydennetään tarpeen mukaan. Komento
`python -m collector brands` listaa rivit, joissa on yhä merkkejä tuotemerkeistä,
ja `python -m collector normalize` ajaa säännöt uudelleen koko tietokannalle.
"""

from __future__ import annotations

import re
from typing import Callable

Replacement = str | Callable[[re.Match[str]], str]

# --- 1. Tunnetut tuotenimet -> yleisnimi (järjestyksellä on väliä: tarkimmat ensin) ---------
_PRODUCT_RULES: list[tuple[str, Replacement]] = [
    # Arla
    (r"(?:Arla®?\s+)?Apetina®?\s+Original\s+pala\s*-?\s*juusto", "salaattijuusto"),
    (r"(?:Arla®?\s+)?Apetina®?\s+Original[\s-]*kuutiot", "salaattijuustokuutiot"),
    (r"(?:Arla®?\s+)?Apetina®?\s+Original\s+pala(?:\s+Classic)?", "salaattijuusto"),
    (r"(?:Arla®?\s+)?Apetina®?\s+Snack\s+(.+)$", r"marinoitua salaattijuustoa (\1)"),
    (r"(?:Arla®?\s+)?Apetina®?", ""),  # Apetina-raasteet: pelkkä merkki pois
    (r"Meijerivoi", "voi"),
    (r"Castello®?\s+Cheddar(?:\s+Medium\s+Mature)?", "cheddaria"),
    (r"Ruokakerma\s+(Chili|Sitruuna|Valkosipuli)", lambda m: m.group(1).lower() + "ruokakerma"),
    (r"Paprika & chili kuohkea tuorejuusto", "kuohkea tuorejuusto (paprika-chili)"),
    (r"Tuorejuusto Valkosipuli & yrtit kuohkea", "kuohkea tuorejuusto (valkosipuli-yrtti)"),
    (r"Tsatsiki jogurttikastike", "tsatsiki"),
    # Valio
    (r"Eila®?\s+(?=\S+[aä]\b)", "laktoositonta "),
    (r"Eila®?\s+", "laktoositon "),
    (r"(?i:AURA)®?\s+juusto", "sinihomejuusto"),
    (r"(?:Hienoin\s+)?Alppi\s+Kreivi®?\s+juusto", "alppijuusto"),
    (r"Koskenlaskija®?\s+cheddar\s+viipale", "cheddar-sulatejuustoviipale"),
    (r"Oivariini®?", "voi-kasviöljylevite"),
    (r"Luomu™", "luomu"),
    (r"kuorrutetta vanilja", "vaniljakuorrutetta"),
    (r"maustettua rahkaa kuningatar", "kuningatarrahkaa"),
    (r"kermaviilidippiä American", "kermaviilidippiä"),
    # Snellman
    (r"Maatiaispossun", "porsaan"),
    (r"\bjauhis\b", "jauheliha"),
    (r"Salamisnack", "salamisnacks"),
    # Findus
    (r"Kullanrapeat kalafileitä", "leivitettyjä kalafileitä"),
    (r"Chicken Shop Crispy Chicken,\s*(\d+\s*kpl)\s+kananfileitä", r"rapeaksi leivitettyjä kananfileitä (\1)"),
    (r"(?:Thai|Classik|Classic) Style wok-vihanneksia", "wokkivihanneksia"),
    # Muut
    (r"Juhla Mokka", "kahvia"),
    (r"Härkis®?", "härkäpapurouhe"),
    (r"Saimaan Tuore(?:en)?\s*-?", ""),
    (r"\s*\((?:Lotus\s+)?Biscoff\)", ""),
    (r"Lasagne Rapide\s*-?", ""),
    (r"Classico\s*-?", ""),
    (r"Mehevä\s+", ""),
    (r"(\w+) jauhoseos", r"\1jauhoseos"),
]

# --- 2. Valmistajat ja tuotesarjat (isot kirjaimet merkitsevät) -------------------------------
COMPANY_BRANDS = [
    "Santa Maria", "Snellman", "Valio Keittiön", "Valio", "Arla", "Findus", "Barilla", "Tuoppi",
    "Viola", "Koskenlaskija", "Hedelmätarha", "Lempi", "Muhkea", "Verraton", "Hienoin",
    "Pirkka", "Rainbow", "K-Menu", "Kotimaista", "Atria", "HK", "Saarioinen", "Kariniemen",
    "Felix", "Heinz", "Knorr", "Maggi", "Kikkoman", "Blue Dragon", "Poppamies", "Old El Paso",
    "Fazer", "Myllyn Paras", "Dr. Oetker", "Meira", "Paulig", "Dansukker", "Oatly", "Alpro",
    "Keiju", "Becel", "Philadelphia", "Ingman", "Planti", "Gold&Green", "Quorn", "Pouttu",
    "Hälsans Kök", "Milbona", "Chef Select", "Vitasia", "Freshona", "Combino", "Baresa",
    "Lovilio", "Pikok", "Kesko", "Juhla",
]

# --- 3a. Markkinointisanat (vain brändiriveillä) ------------------------------------------------
MARKETING = [
    "Kunnon", "Murea & lihaisa", "Ohuen ohut", "nopea ja murea", "nopeat ja rapeat", "nopeat",
    "original", "Original", "Classic", "classic",
]

# --- 3b. Englanninkieliset tuotenimet ja maut (vain brändiriveillä, kirjainkoko ei merkitse) ----
_ENGLISH_TERMS: list[tuple[str, str]] = [
    ("Cooking Sauce Spice Butter Chicken", "butter chicken -kastike"),
    ("Cooking Sauce Spice Korma", "korma-kastike"),
    ("Cooking Sauce Dark Soy & Garlic", "soija-valkosipulikastike"),
    ("Tikka Masala Cooking Sauce", "tikka masala -kastike"),
    ("Asian Wok Teriyaki & Sesame oil", "teriyaki-seesamikastike"),
    ("Wok Sauce Sweet & Sour", "hapanimeläkastike"),
    ("Wok Sauce Sweet Korean Black Pepper", "korealainen mustapippurikastike"),
    ("Stir Fry Sweet Chili Garlic", "makea chili-valkosipulikastike"),
    ("Topping Sauce Sweet Chili Mayo", "makea chilimajoneesi"),
    ("Topping Sauce Crispy Chili Mayo", "rapea chilimajoneesi"),
    ("Topping Sauce Sesame & Soy Mayo", "seesami-soijamajoneesi"),
    ("Topping Sauce Hot Kimchi Style", "kimchikastike"),
    ("Topping Sauce Korean BBQ", "korealainen BBQ-kastike"),
    ("Topping Sauce Sweet Mango & Chili", "makea mango-chilikastike"),
    ("BBQ Sauce Sweet & Fruity", "makea BBQ-kastike"),
    ("BBQ Sauce Garlic & Black Pepper", "valkosipuli-mustapippuri-BBQ-kastike"),
    ("BBQ Sauce", "BBQ-kastike"),
    ("Sweet Chili Sauce Originalia", "makeaa chilikastiketta"),
    ("Sweet Chili Sauce", "makea chilikastike"),
    ("Mango Chutney", "mangochutney"),
    ("Fish Sauce", "kalakastike"),
    ("Thai Soya Sauce", "soijakastike"),
    ("Soy Sauce", "soijakastike"),
    ("Rice Vinegar", "riisiviinietikka"),
    ("Chunky Salsa Medium", "salsakastike"),
    ("Chunky Salsa", "salsakastike"),
    ("Green Curry Paste", "vihreä currytahna"),
    ("Red Curry Paste", "punainen currytahna"),
    ("Paneng Red Curry mausteseosta", "paneng-currymausteseosta"),
    ("Garam Masala Spice Mix", "garam masala -mausteseos"),
    ("Taco Spice Mix", "tacomausteseos"),
    ("Spice Mix", "mausteseos"),
    ("Rub Allround", "grillimausteseos"),
    ("Seafood & Fish", "kalamausteseos"),
    ("Mango Curry", "mangocurrymauste"),
    ("Crispy Coating Garlic Ginger", "valkosipuli-inkivääripaneerausseos"),
    ("Crispy Coating", "paneerausseos"),
    ("Raita", "raitamausteseos"),
    ("Rock Salt", "karkeaa suolaa"),
    ("Tellicherry Black Pepper", "mustapippuria"),
    ("Naan Bread Garlic", "valkosipulinaan-leipä"),
    ("Naan Bread Mini", "pientä naan-leipää"),
    ("Naan Bread", "naan-leipää"),
    ("Soft Tortilla Large (6-pack)", "isoja vehnätortilloja (6 kpl)"),
    ("Soft Tortilla", "vehnätortilloja"),
    ("Asian Wrap Rice Flour & Wheat Small", "pieniä riisijauho-vehnätortilloja"),
    ("Herbs & garlic", "(yrtti-valkosipuli)"),
    ("Italian style", "(italialainen maustus)"),
    ("Korean style", "(korealainen maustus)"),
    ("sweet Seoul", "(makea korealainen maustus)"),
    ("spicy", "(tulinen)"),
    ("garlic", "(valkosipuli)"),
]


def _compile_alternation(words: list[str], flags: int = 0) -> re.Pattern[str]:
    alts = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?<![\w-])(?:{alts})\s*[®™]?(?![\w])", flags)


PRODUCT_RULES = [(re.compile(p), r) for p, r in _PRODUCT_RULES]
_COMPANY_RE = _compile_alternation(COMPANY_BRANDS)
_MARKETING_RE = _compile_alternation(MARKETING)
ENGLISH_TERMS = [(re.compile(rf"(?<!\w){re.escape(en)}(?!\w)", re.I), fi)
                 for en, fi in sorted(_ENGLISH_TERMS, key=lambda t: len(t[0]), reverse=True)]

# Ohjeteksteistä poistetaan vain valmistajien nimet (myös taivutetut), ei tuotenimiä.
# Valmistajien nimet taivutettuina: Snellman, Snellmanin, Snellmanilla, Valion, Arlalta, ...
_VOWEL_CASES = r"(?:n|a|ta|lla|lta|lle|ssa|sta|an|on)?"
_CONSONANT_CASES = r"(?:i(?:n|a|lla|lta|lle|ssa|sta|in))?"
_STEP_BRANDS_RE = re.compile(
    rf"(?<![\w-])(?:Santa Maria{_VOWEL_CASES}|Snellman{_CONSONANT_CASES}|Valio{_VOWEL_CASES}|"
    rf"Arla{_VOWEL_CASES}|Findus{_CONSONANT_CASES}|Barilla{_VOWEL_CASES}|Tuop(?:pi|in|pia|illa|ilta|ille))"
    r"\s*[®™]?(?![\w])\s*"
)


def _tidy(text: str, join_hyphens: bool = True) -> str:
    text = re.sub(r"[®™]", "", text)
    if join_hyphens:  # vain lähteen tekstille, ei suomennoksille ("tikka masala -kastike")
        text = re.sub(r"(?<=\w)\s+-\s*(?=\w)", "-", text)    # "Mozzarella -juusto" -> "Mozzarella-juusto"
        text = re.sub(r"(^|\s)-(?=\w)", r"\1", text)          # irrallinen yhdysmerkki alussa
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\s+,", ",", text)
    return re.sub(r"\s{2,}", " ", text).strip(" ,")


def _lowercase_words(text: str) -> str:
    def low(m: re.Match[str]) -> str:
        w = m.group(0)
        return w.lower() if w[0].isupper() and (len(w) == 1 or w[1:].islower()) else w
    return re.sub(r"\b\w+\b", low, text)


def debrand(text: str) -> str:
    """Palauttaa rivin ilman tuotemerkkejä. Rivit, joissa merkkejä ei ole, palautetaan
    sellaisinaan."""
    original = text
    for pattern, repl in PRODUCT_RULES:
        text = pattern.sub(repl, text)
    text = _COMPANY_RE.sub(" ", text)
    if text == original and not re.search(r"[®™]", text):
        return original
    text = _tidy(_MARKETING_RE.sub(" ", text))
    for pattern, fi in ENGLISH_TERMS:
        text = pattern.sub(fi, text)
    return _lowercase_words(_tidy(text, join_hyphens=False))


def clean_prose(text: str | None) -> str | None:
    """Ohjeet ja kuvaukset: poistetaan valmistajien nimet ja ®/™-merkit, muu teksti säilyy."""
    if not text:
        return text
    cleaned = _STEP_BRANDS_RE.sub("", text)
    cleaned = re.sub(r"[®™]", "", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


_SUSPICIOUS_RE = re.compile(r"[®™]|(?:\b[A-Z][a-z]+\b\s+){2,}")


def looks_branded(text: str) -> bool:
    """Karkea tarkistus raporttia varten: ®/™, tunnettu merkki tai useita peräkkäisiä
    isolla alkavia (usein englanninkielisiä) sanoja."""
    return bool(_SUSPICIOUS_RE.search(text) or _COMPANY_RE.search(text))
