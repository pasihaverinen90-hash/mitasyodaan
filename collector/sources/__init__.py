"""Reseptilähteiden rekisteri. Uusi lähde lisätään tuomalla sen luokka ja
lisäämällä se SOURCES-listaan (ks. README, "Uuden lähteen lisääminen")."""

from .arla import ArlaSource
from .base import Source
from .kruoka import KRuokaSource
from .lidl import LidlSource
from .martat import MartatSource
from .santamaria import SantaMariaSource
from .snellman import SnellmanSource
from .sydanmerkki import SydanmerkkiSource
from .valio import ValioSource
from .yhteishyva import YhteishyvaSource

SOURCES: list[type[Source]] = [
    ValioSource,
    LidlSource,
    KRuokaSource,
    ArlaSource,
    YhteishyvaSource,
    SnellmanSource,
    SantaMariaSource,
    SydanmerkkiSource,
    MartatSource,
]

REGISTRY: dict[str, type[Source]] = {cls.id: cls for cls in SOURCES}


def get_sources(ids: list[str] | None = None) -> list[Source]:
    if not ids:
        return [cls() for cls in SOURCES]
    unknown = [i for i in ids if i not in REGISTRY]
    if unknown:
        raise ValueError(f"Tuntematon lähde: {', '.join(unknown)}. Saatavilla: {', '.join(REGISTRY)}")
    return [REGISTRY[i]() for i in ids]
