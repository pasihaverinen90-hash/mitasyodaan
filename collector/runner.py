"""Keräyksen ohjaus: URL-osoitteiden löytäminen, jono, tallennus ja jatkaminen.

Kaikki tila (löydetyt URL:t, kunkin URL:n tila ja löytämisen eteneminen)
tallennetaan tietokantaan heti, joten keskeytetty ajo (Ctrl+C, verkkokatko,
kaatuminen) jatkuu seuraavalla käynnistyskerralla siitä mihin jäätiin.
"""

from __future__ import annotations

import logging
import traceback
from dataclasses import asdict, dataclass, field

from .db import Database
from .http import BlockedError, FetchError, PoliteClient, RobotsDisallowed
from .normalize import prepare_recipe
from .sources import Source

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
MAX_CONSECUTIVE_FAILURES = 10


@dataclass
class SourceStats:
    saved_new: int = 0
    updated: int = 0
    duplicates: int = 0
    not_recipe: int = 0
    failed: int = 0
    disallowed: int = 0
    blocked: bool = False
    missing_fields: dict[str, int] = field(default_factory=dict)


class Collector:
    def __init__(self, db: Database, client: PoliteClient, limit: int | None = None,
                 refresh: bool = False, retry_failed: bool = False):
        self.db = db
        self.client = client
        self.limit = limit          # tallennettavia reseptejä per lähde (None = kaikki)
        self.refresh = refresh      # kerää jo kerätyt uudelleen
        self.retry_failed = retry_failed

    def run(self, sources: list[Source]) -> dict[str, SourceStats]:
        run_id = self.db.start_run({"sources": [s.id for s in sources], "limit": self.limit,
                                    "refresh": self.refresh, "retry_failed": self.retry_failed})
        results: dict[str, SourceStats] = {}
        status = "finished"
        try:
            for source in sources:
                results[source.id] = self.collect_source(source)
        except KeyboardInterrupt:
            status = "interrupted"
            log.warning("Keräys keskeytettiin. Tila on tallennettu, jatka ajamalla sama komento uudelleen.")
            raise
        except Exception:
            status = "failed"
            raise
        finally:
            self.db.finish_run(run_id, status, {k: asdict(v) for k, v in results.items()}
                               | {"_requests": self.client.request_count})
        return results

    # --------------------------------------------------------------------------------------
    def collect_source(self, source: Source) -> SourceStats:
        stats = SourceStats()
        self.db.upsert_source(source)
        log.info("=== %s (%s) ===", source.name, source.id)
        if source.notes:
            log.info("[%s] huom: %s", source.id, source.notes)

        if self.retry_failed:
            n = self.db.requeue_failed(source.id, MAX_ATTEMPTS)
            log.info("[%s] %d epäonnistunutta URL:ia palautettiin jonoon", source.id, n)
        if self.refresh:
            n = self.db.requeue_done(source.id)
            log.info("[%s] %d kerättyä URL:ia merkittiin kerättäväksi uudelleen", source.id, n)

        state = self.db.get_discovery_state(source.id) or source.initial_discovery_state()
        discovery = None if state.get("done") else source.discover(self.client, state)
        consecutive_failures = 0

        try:
            while self.limit is None or stats.saved_new + stats.updated < self.limit:
                pending = self.db.next_pending(source.id, 20)
                if not pending:
                    if discovery is None:
                        break
                    try:
                        urls, state = next(discovery)
                    except StopIteration:
                        discovery = None
                        continue
                    added = self.db.enqueue(source.id, urls)
                    self.db.save_discovery_state(source.id, state)
                    if added:
                        log.info("[%s] %d uutta URL:ia jonoon", source.id, added)
                    if state.get("done"):
                        discovery = None
                    continue

                for url in pending:
                    if self.limit is not None and stats.saved_new + stats.updated >= self.limit:
                        break
                    ok = self.process_url(source, url, stats)
                    consecutive_failures = 0 if ok else consecutive_failures + 1
                    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                        raise RuntimeError(f"{MAX_CONSECUTIVE_FAILURES} peräkkäistä virhettä, lähde keskeytetään")
        except BlockedError as exc:
            stats.blocked = True
            log.error("[%s] pääsy estetty, lähde ohitetaan (estoa ei yritetä ohittaa): %s", source.id, exc)
            self.db.set_source_status(source.id, "blocked", str(exc))
            return stats
        except (FetchError, RobotsDisallowed, RuntimeError) as exc:
            log.error("[%s] keräys keskeytyi: %s", source.id, exc)
            self.db.set_source_status(source.id, "error", str(exc))
            return stats

        self.db.set_source_status(source.id, "ok", None)
        log.info("[%s] valmis: %s", source.id, asdict(stats))
        return stats

    def process_url(self, source: Source, url: str, stats: SourceStats) -> bool:
        """Palauttaa False, jos käsittely epäonnistui virheeseen."""
        try:
            resp = self.client.get(url)
            recipe = source.parse_recipe(resp.text, url)
        except RobotsDisallowed:
            stats.disallowed += 1
            self.db.mark(url, "disallowed", "robots.txt kieltää")
            log.info("[%s] robots.txt kieltää: %s", source.id, url)
            return True
        except BlockedError:
            raise
        except FetchError as exc:
            stats.failed += 1
            self.db.mark(url, "failed", str(exc))
            log.warning("[%s] haku epäonnistui: %s", source.id, exc)
            return False
        except Exception as exc:  # jäsennysvirhe tms.: kirjataan ja jatketaan
            stats.failed += 1
            self.db.mark(url, "failed", f"{type(exc).__name__}: {exc}")
            log.error("[%s] virhe käsiteltäessä %s: %s", source.id, url, exc)
            log.debug(traceback.format_exc())
            return False

        if recipe is not None:
            prepare_recipe(recipe)
        if recipe is None or not recipe.name:
            stats.not_recipe += 1
            self.db.mark(url, "not_recipe", "sivulta ei löytynyt reseptiä")
            log.info("[%s] ei reseptiä: %s", source.id, url)
            return True

        dup = self.db.find_duplicate(recipe)
        possible_dup = None
        if dup:
            kind, row = dup
            if kind == "name_same_source":
                stats.duplicates += 1
                self.db.mark(url, "duplicate", f"samanniminen resepti jo tallennettu: {row['url']}", row["id"])
                log.info("[%s] duplikaatti (nimi): %s = %s", source.id, url, row["url"])
                return True
            if kind == "name_other_source":
                possible_dup = row["id"]
                log.info("[%s] samanniminen resepti myös lähteessä %s (id %s): tallennetaan, merkitään",
                         source.id, row["source_id"], row["id"])

        recipe_id = self.db.save_recipe(recipe, possible_duplicate_of=possible_dup)
        if dup and dup[0] == "url":
            stats.updated += 1
        else:
            stats.saved_new += 1
        for f in recipe.missing_fields():
            stats.missing_fields[f] = stats.missing_fields.get(f, 0) + 1
        self.db.mark(url, "done", None, recipe_id)
        missing = recipe.missing_fields()
        log.info("[%s] tallennettu #%d %s (%d ainesosaa, %d vaihetta)%s", source.id, recipe_id, recipe.name,
                 len(recipe.ingredients), len(recipe.steps), f"; puuttuu: {', '.join(missing)}" if missing else "")
        return True
