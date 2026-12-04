"""Tietomalli kerätylle reseptille."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Ingredient:
    raw_text: str                    # lähteen alkuperäinen rivi sellaisenaan
    name: str                        # ainesosan nimi (ilman määrää ja yksikköä)
    quantity: float | None = None    # None = lähde ei ilmoita määrää
    quantity_max: float | None = None  # vaihteluvälin yläraja, esim. "1-2 dl"
    unit: str | None = None
    group: str | None = None         # esim. "Kastike", "Lisäksi"
    text: str = ""                   # näytettävä rivi ilman tuotemerkkejä

    def __post_init__(self) -> None:
        if not self.text:
            self.text = self.raw_text


@dataclass
class Step:
    text: str
    section: str | None = None


@dataclass
class Recipe:
    source_id: str
    url: str
    name: str
    description: str | None = None
    ingredients: list[Ingredient] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    servings: int | None = None
    servings_text: str | None = None
    prep_time_min: int | None = None
    cook_time_min: int | None = None
    total_time_min: int | None = None
    dish_type: str | None = None          # ensisijainen ruokalaji lähteen omalla nimellä
    course: str | None = None             # yhtenäistetty ruokalaji (ks. normalize.py)
    categories: list[str] = field(default_factory=list)
    cuisines: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    diets: dict[str, str] = field(default_factory=dict)  # kanoninen -> lähteen merkintä
    image_url: str | None = None
    image_credit: str | None = None
    author: str | None = None
    date_published: str | None = None
    extraction_method: str = "json-ld"

    # Kentät, joiden puuttuminen merkitään tietokantaan.
    TRACKED = (
        "ingredients", "steps", "servings", "prep_time_min", "total_time_min",
        "dish_type", "categories", "diets", "image_url",
    )

    def missing_fields(self) -> list[str]:
        missing = [f for f in self.TRACKED if not getattr(self, f)]
        if "servings" in missing and self.servings_text:
            # Saanto on ilmoitettu muuna kuin annoksina (esim. "24 kpl", "1 l").
            missing.remove("servings")
        return missing
