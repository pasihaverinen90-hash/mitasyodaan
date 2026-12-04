"""Kohtelias HTTP-asiakas: robots.txt, pyyntöväli, uudelleenyritykset ja estojen tunnistus."""

from __future__ import annotations

import logging
import time
from urllib.parse import urlsplit

import requests

from .robots import RobotsRules

log = logging.getLogger(__name__)

USER_AGENT_TOKEN = "mitasyodaan-recipe-collector"
# Yhteystietoja (sähköposti, repo-URL) ei lisätä oletuksena; ne voi antaa
# asetuksella --user-agent, jos haluaa sivustojen ylläpitäjien tavoittavan.
DEFAULT_USER_AGENT = f"Mozilla/5.0 (compatible; {USER_AGENT_TOKEN}/0.1; henkilokohtainen reseptikirjasto)"

# Merkkijonot, jotka viittaavat CAPTCHA- tai bottitarkistussivuun.
_BLOCK_MARKERS = (
    "captcha",
    "cf-challenge",
    "challenge-platform",
    "just a moment...",
    "attention required",
    "access denied",
)


class FetchError(Exception):
    """Pyyntö epäonnistui myös uudelleenyritysten jälkeen."""


class RobotsDisallowed(Exception):
    """robots.txt kieltää osoitteen."""


class BlockedError(Exception):
    """Sivusto esti pääsyn (esim. CAPTCHA tai 401/403). Ei yritetä ohittaa."""


class PoliteClient:
    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        min_delay: float = 3.0,
        timeout: float = 30.0,
        max_retries: int = 3,
    ):
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "fi-FI,fi;q=0.9,en;q=0.5",
            }
        )
        self.min_delay = min_delay
        self.timeout = timeout
        self.max_retries = max_retries
        self._robots: dict[str, RobotsRules] = {}
        self._last_request: dict[str, float] = {}
        self.request_count = 0

    # --- robots.txt -------------------------------------------------------
    def robots_for(self, url: str) -> RobotsRules:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            robots_url = origin + "/robots.txt"
            try:
                resp = self._request(robots_url)
                if resp.status_code == 200:
                    rules = RobotsRules(resp.text, USER_AGENT_TOKEN)
                elif 400 <= resp.status_code < 500 and resp.status_code not in (401, 403, 429):
                    rules = RobotsRules.allow_all(USER_AGENT_TOKEN)  # ei robots.txt:tä
                else:
                    log.warning("robots.txt %s palautti %s: ei haeta sivustolta", robots_url, resp.status_code)
                    rules = RobotsRules.disallow_all(USER_AGENT_TOKEN)
            except requests.RequestException as exc:
                log.warning("robots.txt %s ei saatu (%s): ei haeta sivustolta", robots_url, exc)
                rules = RobotsRules.disallow_all(USER_AGENT_TOKEN)
            self._robots[origin] = rules
            if rules.crawl_delay:
                log.info("%s: Crawl-delay %ss", origin, rules.crawl_delay)
        return self._robots[origin]

    # --- pyynnöt ------------------------------------------------------------
    def _wait(self, host: str) -> None:
        delay = self.min_delay
        rules = self._robots.get(f"https://{host}") or self._robots.get(f"http://{host}")
        if rules and rules.crawl_delay:
            delay = max(delay, rules.crawl_delay)
        last = self._last_request.get(host)
        if last is not None:
            remaining = delay - (time.monotonic() - last)
            if remaining > 0:
                time.sleep(remaining)

    def _request(self, url: str) -> requests.Response:
        host = urlsplit(url).netloc
        self._wait(host)
        try:
            return self.session.get(url, timeout=self.timeout, allow_redirects=True)
        finally:
            self._last_request[host] = time.monotonic()
            self.request_count += 1

    def get(self, url: str) -> requests.Response:
        if not self.robots_for(url).is_allowed(url):
            raise RobotsDisallowed(url)

        last_error: str = ""
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self._request(url)
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                log.warning("Yritys %d/%d epäonnistui %s: %s", attempt, self.max_retries, url, last_error)
                time.sleep(min(60, 5 * 2 ** (attempt - 1)))
                continue

            if resp.status_code in (401, 403) or self._looks_blocked(resp):
                raise BlockedError(f"{url}: HTTP {resp.status_code}, pääsy estetty (CAPTCHA/bottisuojaus)")
            if resp.status_code == 429 or resp.status_code >= 500:
                wait = self._retry_after(resp) or min(120, 10 * 2 ** (attempt - 1))
                last_error = f"HTTP {resp.status_code}"
                log.warning("%s: %s, odotetaan %ss (yritys %d/%d)", url, last_error, wait, attempt, self.max_retries)
                time.sleep(wait)
                continue
            if resp.status_code >= 400:
                raise FetchError(f"{url}: HTTP {resp.status_code}")
            final = resp.url
            if final != url and not self.robots_for(final).is_allowed(final):
                raise RobotsDisallowed(final)
            resp.encoding = resp.encoding if resp.encoding and resp.encoding.lower() != "iso-8859-1" else "utf-8"
            return resp
        raise FetchError(f"{url}: {last_error or 'tuntematon virhe'}")

    @staticmethod
    def _retry_after(resp: requests.Response) -> float | None:
        value = resp.headers.get("Retry-After")
        if value and value.isdigit():
            return min(float(value), 300.0)
        return None

    @staticmethod
    def _looks_blocked(resp: requests.Response) -> bool:
        if resp.status_code == 200 and len(resp.content) > 60_000:
            # Tavallinen sisältösivu voi mainita esim. reCAPTCHAn lomakkeessa.
            return False
        head = resp.text[:5000].lower()
        if resp.status_code == 200:
            return "<title>just a moment" in head or "<title>attention required" in head
        return any(m in resp.text.lower() for m in _BLOCK_MARKERS)
