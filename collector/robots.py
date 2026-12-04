"""robots.txt-tulkki, joka tukee Googlen laajennuksia (`*`, `$`, Allow, Crawl-delay).

Pythonin oma urllib.robotparser ei tue jokerimerkkejä, joita mm. Valio, K-Ruoka ja
Snellman käyttävät, joten käytämme omaa toteutusta (RFC 9309 + Googlen tulkinta):

* Käyttäjäagentille valitaan tarkimmin vastaava ryhmä, muuten `*`-ryhmä.
  Saman agentin useat ryhmät yhdistetään.
* Pisin vastaava sääntö voittaa; tasapelissä Allow voittaa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)
    crawl_delay: float | None = None


def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
    return re.compile(regex + ("$" if anchored else ""))


class RobotsRules:
    def __init__(self, text: str, user_agent_token: str):
        self.token = user_agent_token.lower()
        groups = self._parse(text)
        specific = [g for g in groups if any(a != "*" and a in self.token for a in g.agents)]
        chosen = specific or [g for g in groups if "*" in g.agents]
        self.rules: list[tuple[bool, str, re.Pattern[str]]] = []
        self.crawl_delay: float | None = None
        for g in chosen:
            for allow, pat in g.rules:
                self.rules.append((allow, pat, _pattern_to_regex(pat)))
            if g.crawl_delay is not None:
                self.crawl_delay = max(self.crawl_delay or 0, g.crawl_delay)

    @classmethod
    def allow_all(cls, token: str) -> "RobotsRules":
        return cls("", token)

    @classmethod
    def disallow_all(cls, token: str) -> "RobotsRules":
        return cls("User-agent: *\nDisallow: /", token)

    @staticmethod
    def _parse(text: str) -> list[_Group]:
        groups: list[_Group] = []
        current: _Group | None = None
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, value = (p.strip() for p in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if current is None or not last_was_agent:
                    current = _Group()
                    groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if current is None:
                continue  # esim. Sitemap ennen ensimmäistä ryhmää
            if key in ("allow", "disallow"):
                if value:  # tyhjä Disallow = salli kaikki
                    current.rules.append((key == "allow", value))
            elif key == "crawl-delay":
                try:
                    current.crawl_delay = float(value)
                except ValueError:
                    pass
        return groups

    def is_allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        best: tuple[int, bool] | None = None
        for allow, pat, regex in self.rules:
            if regex.match(path):
                key = (len(pat), allow)
                if best is None or key > best:
                    best = key
        return True if best is None else best[1]
