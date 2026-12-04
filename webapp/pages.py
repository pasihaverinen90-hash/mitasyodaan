"""Pages-version rakennus: reseptikirjasto salattuna staattiselle selainversiolle (site/).

GitHub Pages näyttää vain staattisia tiedostoja, ja sivu on julkinen. Siksi reseptit viedään
yhteen tiedostoon (site/data.bin), joka on pakattu (zlib) ja salattu salasanalla:

    "MSS1" | PBKDF2-kierrokset (uint32) | suola (16 tavua) | IV (12 tavua) | AES-256-GCM-salattu data

Avain johdetaan salasanasta PBKDF2-HMAC-SHA256:lla. Selain tekee saman Web Crypto
-rajapinnalla (site/vault.js). Suola otetaan edellisestä tiedostosta, joten avain pysyy
samana ja laitteille muistettu avain toimii päivityksen jälkeenkin. Jos salasana vaihtuu,
laitteet kysyvät uuden salasanan.

Käyttö (repon juuressa):
    python -m webapp.pages        # salasana tiedostosta .pages-salasana (ei mene gittiin)
    git add site && git commit -m "Päivitä reseptit" && git push    # GitHub Actions julkaisee
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import struct
import sys
import unicodedata
import zlib
from collections import defaultdict
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from collector.db import Database, now

from .formatting import fi_numbers, servings, total_time
from .planner import CHOICES, Planner

MAGIC = b"MSS1"
ITERATIONS = 600_000
HEADER = struct.Struct(">4sI16s12s")  # tunniste, kierrokset, suola, IV
MIN_PASSWORD_LENGTH = 12
STYLE_SOURCE = Path(__file__).resolve().parent / "static" / "style.css"
STYLE_NOTE = "/* Kopio tiedostosta webapp/static/style.css (python -m webapp.pages). Muokkaa alkuperäistä. */\n"


def export_library(db: Database) -> dict:
    """Aktiiviset reseptit selainversion muodossa. Arvonnan tunnisteet (tags, meal) lasketaan
    samalla tavalla kuin Flask-versiossa."""
    conn = db.conn
    classified = Planner(db).classified()
    active = "JOIN recipes r ON r.id = x.recipe_id WHERE r.status = 'active'"
    ingredients: dict[int, list[dict]] = defaultdict(list)
    for row in conn.execute(f"SELECT x.recipe_id, x.group_name, COALESCE(x.text, x.raw_text), x.name_lower "
                            f"FROM recipe_ingredients x {active} ORDER BY x.recipe_id, x.position"):
        ingredients[row[0]].append({"g": row[1], "t": fi_numbers(row[2]), "n": row[3]})
    steps: dict[int, list[dict]] = defaultdict(list)
    for row in conn.execute(f"SELECT x.recipe_id, x.section, x.text FROM recipe_steps x {active} "
                            f"ORDER BY x.recipe_id, x.position"):
        steps[row[0]].append({"s": row[1], "t": row[2]})
    diets: dict[int, list[str]] = defaultdict(list)
    for row in conn.execute(f"SELECT x.recipe_id, x.diet FROM recipe_diets x {active} ORDER BY x.diet"):
        diets[row[0]].append(row[1])
    recipes = []
    for r in conn.execute("SELECT r.*, s.name AS source_name FROM recipes r JOIN sources s ON s.id = r.source_id "
                          "WHERE r.status = 'active' ORDER BY r.name COLLATE NOCASE"):
        tags, meal = classified.get(r["id"], (frozenset(), False))
        recipes.append({
            "id": r["id"], "name": r["name"], "url": r["url"], "source": r["source_name"],
            "course": r["course"], "time": total_time(r), "servings": servings(r["servings_text"]),
            "image": r["image_url"], "description": r["description"],
            "ingredients": ingredients[r["id"]], "steps": steps[r["id"]], "diets": diets[r["id"]],
            "tags": [t for t in CHOICES if t and t in tags], "meal": meal,
        })
    return {"version": 1, "generated": now(), "recipes": recipes}


def derive_key(password: str, salt: bytes, iterations: int) -> bytes:
    data = unicodedata.normalize("NFC", password).encode("utf-8")
    return hashlib.pbkdf2_hmac("sha256", data, salt, iterations, dklen=32)


def encrypt(payload: bytes, password: str, salt: bytes, iterations: int = ITERATIONS) -> bytes:
    iv = secrets.token_bytes(12)
    key = derive_key(password, salt, iterations)
    return HEADER.pack(MAGIC, iterations, salt, iv) + AESGCM(key).encrypt(iv, payload, None)


def decrypt(blob: bytes, password: str) -> bytes:
    magic, iterations, salt, iv = HEADER.unpack_from(blob)
    if magic != MAGIC:
        raise ValueError("Tuntematon tiedostomuoto")
    return AESGCM(derive_key(password, salt, iterations)).decrypt(iv, blob[HEADER.size:], None)


def previous_salt(path: Path) -> tuple[bytes, int] | None:
    try:
        magic, iterations, salt, _iv = HEADER.unpack_from(path.read_bytes())
    except (FileNotFoundError, struct.error):
        return None
    return (salt, iterations) if magic == MAGIC else None


def build(db_path: Path, out: Path, password: str, new_salt: bool = False) -> dict:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"Salasanan pitää olla vähintään {MIN_PASSWORD_LENGTH} merkkiä. Salattu tiedosto "
                         "on julkisesti ladattavissa, joten lyhyt salasana on arvattavissa.")
    db = Database(db_path)
    try:
        library = export_library(db)
    finally:
        db.close()
    payload = zlib.compress(json.dumps(library, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    previous = None if new_salt else previous_salt(out)
    salt, iterations = previous or (secrets.token_bytes(16), ITERATIONS)
    blob = encrypt(payload, password, salt, iterations)
    if decrypt(blob, password) != payload:  # varmistus ennen kirjoitusta
        raise RuntimeError("Salauksen tarkistus epäonnistui")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    (out.parent / "style.css").write_text(STYLE_NOTE + STYLE_SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
    return {"recipes": len(library["recipes"]), "meals": sum(r["meal"] for r in library["recipes"]),
            "bytes": len(blob), "new_salt": previous is None}


def read_password(path: Path) -> str:
    if os.environ.get("RESEPTI_SALASANA"):
        return os.environ["RESEPTI_SALASANA"]
    if path.exists():
        return path.read_text(encoding="utf-8").rstrip("\r\n")
    if sys.stdin.isatty():
        import getpass
        password = getpass.getpass("Pages-version salasana: ")
        if password != getpass.getpass("Salasana uudelleen: "):
            raise SystemExit("Salasanat eivät täsmää.")
        return password
    raise SystemExit(f"Salasana puuttuu. Kirjoita se tiedostoon {path} (ei mene gittiin) "
                     "tai ympäristömuuttujaan RESEPTI_SALASANA.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m webapp.pages",
                                     description="Rakentaa salatun Pages-version reseptikirjastosta")
    parser.add_argument("--db", type=Path, default=Path("data/recipes.db"))
    parser.add_argument("--out", type=Path, default=Path("site/data.bin"))
    parser.add_argument("--password-file", type=Path, default=Path(".pages-salasana"))
    parser.add_argument("--new-salt", action="store_true",
                        help="uusi suola: kaikki laitteet kysyvät salasanan uudelleen")
    args = parser.parse_args(argv)
    stats = build(args.db, args.out, read_password(args.password_file), args.new_salt)
    print(f"{args.out}: {stats['recipes']} reseptiä, joista arvonnassa {stats['meals']}, "
          f"{stats['bytes'] // 1024} kt salattuna{' (uusi suola)' if stats['new_salt'] else ''}.")
    print("Julkaise: git add site && git commit -m \"Päivitä reseptit\" && git push")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
