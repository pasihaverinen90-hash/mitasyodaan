"""Näyttömuotoilut. Käytössä sekä Flask-sivuilla että Pages-version viennissä (pages.py)."""

from __future__ import annotations

import re


def fi_numbers(text: str | None) -> str:
    """Desimaalipiste pilkuksi näytössä: "0.5 tl" -> "0,5 tl"."""
    return re.sub(r"(?<!\d\.)(\d)\.(\d)", r"\1,\2", text or "")


def servings(text: str | None) -> str | None:
    """Pelkkä luku saa perään sanan "annosta": "4" -> "4 annosta"."""
    return f"{text} annosta" if text and text.strip().isdigit() else text


def total_time(r) -> int | None:
    """Kokonaisaika; jos sitä ei ole ilmoitettu, valmistelu + kypsennys (kuten haussa)."""
    if r["total_time_min"]:
        return r["total_time_min"]
    if r["prep_time_min"] and r["cook_time_min"]:
        return r["prep_time_min"] + r["cook_time_min"]
    return None


def minutes(value) -> str | None:
    if not value:
        return None
    h, m = divmod(int(value), 60)
    return f"{h} h {m} min" if h and m else (f"{h} h" if h else f"{m} min")
