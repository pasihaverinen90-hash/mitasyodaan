"""Komentorivi: python -m collector <komento> [valinnat]"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import sys
from pathlib import Path

from .db import Database
from .http import DEFAULT_USER_AGENT, PoliteClient
from .runner import Collector
from .sources import REGISTRY, SOURCES, get_sources

DEFAULT_DB = Path("data/recipes.db")
DEFAULT_LOG = Path("logs/collector.log")


def setup_logging(verbose: bool, log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(fmt)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    file_handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=3,
                                                        encoding="utf-8")
    file_handler.setFormatter(fmt)
    file_handler.setLevel(logging.DEBUG)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.handlers[:] = [console, file_handler]
    for noisy in ("urllib3", "charset_normalizer"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def cmd_collect(args) -> int:
    ids = [s.strip() for s in args.sources.split(",")] if args.sources else None
    sources = get_sources(ids)
    db = Database(args.db)
    client = PoliteClient(user_agent=args.user_agent, min_delay=args.delay)
    collector = Collector(db, client, limit=args.limit, refresh=args.refresh, retry_failed=args.retry_failed)
    try:
        results = collector.run(sources)
    except KeyboardInterrupt:
        return 130
    finally:
        db.close()
    print("\nYhteenveto:")
    for sid, st in results.items():
        flag = " (ESTETTY)" if st.blocked else ""
        print(f"  {sid:12} uusia {st.saved_new:3}  päivitetty {st.updated:3}  duplikaatteja {st.duplicates:3}  "
              f"ei reseptiä {st.not_recipe:3}  virheitä {st.failed:3}{flag}")
        if st.missing_fields:
            print(f"  {'':12} puuttuvia tietoja: " + ", ".join(f"{k} {v}" for k, v in st.missing_fields.items()))
    print(f"\nHTTP-pyyntöjä: {client.request_count}")
    return 0


def cmd_sources(args) -> int:
    for cls in SOURCES:
        print(f"{cls.id:12} {cls.name:12} {cls.base_url}")
        if cls.notes:
            print(f"{'':25} huom: {cls.notes}")
    return 0


def cmd_stats(args) -> int:
    db = Database(args.db)
    for sid, s in db.stats().items():
        msg = f"  ({s['message']})" if s["message"] else ""
        hidden = f" (+{s['hidden']} piilotettua)" if s["hidden"] else ""
        print(f"{sid:12} reseptejä {s['recipes']:5}{hidden}  tila {s['status']}{msg}")
        if s["queue"]:
            print(f"{'':12} jono: " + ", ".join(f"{k} {v}" for k, v in sorted(s["queue"].items())))
    return 0


def _fmt_time(r) -> str:
    if r["total_time_min"]:
        return f"{r['total_time_min']} min"
    return "aika ?"


def cmd_search(args) -> int:
    db = Database(args.db)
    rows = db.search(ingredients=args.ingredient or [], dish_type=args.dish_type, category=args.category,
                     course=args.course, max_time=args.max_time, diets=args.diet or [], text=args.text,
                     status="hidden" if args.hidden else "active", limit=args.limit)
    for r in rows:
        diets = f" [{r['diets']}]" if r["diets"] else ""
        print(f"#{r['id']:<5} {r['name']}  ({r['source_id']}, {r['course'] or r['dish_type'] or 'ruokalaji ?'}, "
              f"{_fmt_time(r)}){diets}\n       {r['url']}")
    print(f"\n{len(rows)} reseptiä")
    return 0


def cmd_show(args) -> int:
    db = Database(args.db)
    d = db.recipe_detail(args.id)
    if not d:
        print("Reseptiä ei löytynyt", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return 0
    r = d["recipe"]
    print(f"{r['name']}\n{r['url']}  (kerätty {r['collected_at']})")
    print(f"Annoksia: {r['servings_text'] or '–'} | valmistelu {r['prep_time_min'] or '–'} min | "
          f"kokonaisaika {r['total_time_min'] or '–'} min | ruokalaji {r['dish_type'] or '–'}")
    if d["diets"]:
        print("Ruokavaliot: " + ", ".join(x["diet"] for x in d["diets"]))
    print("\nAinekset:")
    group = None
    for i in d["ingredients"]:
        if i["group_name"] != group:
            group = i["group_name"]
            if group:
                print(f"  {group}:")
        print(f"  - {i['text'] or i['raw_text']}")
    print("\nValmistus:")
    for s in d["steps"]:
        print(f"  {s['position']}. {s['text']}")
    missing = json.loads(r["missing_fields"])
    if missing:
        print(f"\nLähteestä puuttuvat tiedot: {', '.join(missing)}")
    return 0


def cmd_normalize(args) -> int:
    from .normalize import renormalize_database
    db = Database(args.db)
    stats = renormalize_database(db)
    print(f"Käsitelty {stats['recipes']} reseptiä: {stats['ingredients_changed']} ainesriviä muuttui, "
          f"{stats['headers_removed']} ryhmäotsikkoriviä siirrettiin ryhmiksi, "
          f"{stats['steps_changed']} ohjevaihetta siistittiin.")
    return 0


def cmd_brands(args) -> int:
    from .brands import looks_branded
    db = Database(args.db)
    rows = db.conn.execute(
        "SELECT r.id, r.source_id, i.raw_text, i.text FROM recipe_ingredients i "
        "JOIN recipes r ON r.id=i.recipe_id ORDER BY r.source_id, r.id").fetchall()
    suspicious = [r for r in rows if looks_branded(r["text"] or r["raw_text"])]
    changed = [r for r in rows if r["text"] and r["text"] != r["raw_text"]]
    if args.changed:
        for r in changed:
            print(f"#{r['id']:<5} {r['source_id']:11} {r['raw_text']}\n{'':18} -> {r['text']}")
    print(f"{len(changed)} riviltä poistettu tuotemerkki.")
    if suspicious:
        print("\nRivit, joissa saattaa yhä olla tuotemerkki (lisää sääntö collector/brands.py):")
        for r in suspicious:
            print(f"#{r['id']:<5} {r['source_id']:11} {r['text']}")
    else:
        print("Ei epäilyttäviä rivejä.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m collector", description="Reseptikirjaston sisällönkerääjä")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"tietokanta (oletus {DEFAULT_DB})")
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG, help=f"lokitiedosto (oletus {DEFAULT_LOG})")
    parser.add_argument("-v", "--verbose", action="store_true", help="näytä debug-loki")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("collect", help="kerää reseptejä")
    c.add_argument("--sources", help=f"pilkuilla erotetut lähteet ({', '.join(REGISTRY)}); oletus kaikki")
    c.add_argument("--limit", type=int, default=None,
                   help="tallennettavien reseptien enimmäismäärä lähdettä kohden tässä ajossa")
    c.add_argument("--test", action="store_const", const=5, dest="limit",
                   help="testikeräys: 5 reseptiä lähdettä kohden")
    c.add_argument("--delay", type=float, default=3.0,
                   help="vähimmäisväli sekunteina pyyntöjen välillä samaan sivustoon (oletus 3)")
    c.add_argument("--refresh", action="store_true", help="kerää jo kerätyt reseptit uudelleen")
    c.add_argument("--retry-failed", action="store_true", help="yritä epäonnistuneita URL:eja uudelleen")
    c.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    c.set_defaults(func=cmd_collect)

    s = sub.add_parser("sources", help="listaa lähteet")
    s.set_defaults(func=cmd_sources)

    st = sub.add_parser("stats", help="keräyksen tilanne lähteittäin")
    st.set_defaults(func=cmd_stats)

    se = sub.add_parser("search", help="hae reseptejä")
    se.add_argument("-i", "--ingredient", action="append", help="raaka-aine (voi antaa useasti)")
    se.add_argument("-d", "--dish-type", help="lähteen ruokalaji, esim. pääruoka")
    se.add_argument("-k", "--course", help="yhtenäistetty ruokalaji, esim. Pääruoat, Keitot")
    se.add_argument("--hidden", action="store_true", help="hae piilotetuista ('ei jatkossa')")
    se.add_argument("-c", "--category", help="kategoria tai tunniste")
    se.add_argument("-t", "--max-time", type=int, help="kokonaisaika enintään (min)")
    se.add_argument("--diet", action="append",
                    help="ruokavalio, esim. gluteeniton, laktoositon, maidoton, kasvis, vegaaninen")
    se.add_argument("-q", "--text", help="haku nimestä ja kuvauksesta")
    se.add_argument("--limit", type=int, default=50)
    se.set_defaults(func=cmd_search)

    n = sub.add_parser("normalize", help="aja tuotemerkkien poisto ja ruokalajit uudelleen (ei verkkohakuja)")
    n.set_defaults(func=cmd_normalize)

    b = sub.add_parser("brands", help="raportti tuotemerkeistä ainesriveillä")
    b.add_argument("--changed", action="store_true", help="näytä myös muutetut rivit")
    b.set_defaults(func=cmd_brands)

    sh = sub.add_parser("show", help="näytä resepti")
    sh.add_argument("id", type=int)
    sh.add_argument("--json", action="store_true")
    sh.set_defaults(func=cmd_show)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.verbose, args.log_file)
    return args.func(args)
