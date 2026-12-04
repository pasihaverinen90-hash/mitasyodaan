"""Reseptikirjaston verkkokäyttöliittymä (Flask).

Käynnistys: python -m webapp  (ks. README). Sovellus on tarkoitettu omaan käyttöön:
oletuksena se kuuntelee vain paikallista osoitetta eikä siinä ole kirjautumista.
"""

from __future__ import annotations

import math
import re
import os
import secrets
from pathlib import Path
from urllib.parse import urlencode

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for

from collector.db import Database
from collector.normalize import COURSES

from .planner import CHOICES, MAX_ITEMS, Planner

PAGE_SIZE = 40
TIME_CHOICES = [20, 30, 45, 60, 90]
DEFAULT_DB = Path("data/recipes.db")


def create_app(db_path: str | Path | None = None) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = str(db_path or os.environ.get("RESEPTI_DB", DEFAULT_DB))
    app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(16)
    Database(app.config["DB_PATH"]).close()  # luo tai päivittää skeeman käynnistyksessä

    def db() -> Database:
        if "db" not in g:
            g.db = Database(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    # --- apufunktiot templateille ----------------------------------------------------------
    @app.template_filter("minutes")
    def minutes_filter(value):
        if not value:
            return None
        h, m = divmod(int(value), 60)
        return f"{h} h {m} min" if h and m else (f"{h} h" if h else f"{m} min")

    @app.template_filter("fi_numbers")
    def fi_numbers(text):
        """Desimaalipiste pilkuksi näytössä: "0.5 tl" -> "0,5 tl"."""
        return re.sub(r"(?<!\d\.)(\d)\.(\d)", r"\1,\2", text or "")

    @app.template_filter("servings")
    def servings_filter(text):
        return f"{text} annosta" if text and text.strip().isdigit() else text

    @app.template_filter("total_time")
    def total_time_filter(r):
        """Kokonaisaika; jos sitä ei ole ilmoitettu, valmistelu + kypsennys (kuten haussa)."""
        if r["total_time_min"]:
            return r["total_time_min"]
        if r["prep_time_min"] and r["cook_time_min"]:
            return r["prep_time_min"] + r["cook_time_min"]
        return None

    @app.context_processor
    def helpers():
        def url_with(**changes):
            args = request.args.to_dict(flat=False)
            for key, value in changes.items():
                if value is None:
                    args.pop(key, None)
                else:
                    args[key] = [str(value)]
            query = urlencode(args, doseq=True)
            return request.path + (f"?{query}" if query else "")

        return {"url_with": url_with, "counts": _counts(db())}

    def safe_next(default: str) -> str:
        target = request.values.get("next") or ""
        return target if target.startswith("/") and not target.startswith("//") else default

    # --- sivut -------------------------------------------------------------------------------
    def recipe_list(status: str, template_title: str):
        filters = {
            "query": request.args.get("q", "").strip() or None,
            "course": request.args.get("course") or None,
            "diets": request.args.getlist("diet"),
            "max_time": request.args.get("max_time", type=int),
            "source": request.args.get("source") or None,
            "status": status,
        }
        total = db().count(**filters)
        pages = max(1, math.ceil(total / PAGE_SIZE))
        page = min(max(1, request.args.get("page", 1, type=int)), pages)
        rows = db().search(limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE, **filters)
        return render_template(
            "index.html", title=template_title, status=status, rows=rows, total=total, page=page,
            pages=pages, filters=filters, facets=db().facets(status), courses=COURSES,
            time_choices=TIME_CHOICES, current_url=request.full_path.rstrip("?"),
        )

    @app.get("/reseptit")
    def recipes():
        return recipe_list("active", "Reseptit")

    @app.get("/piilotetut")
    def hidden():
        return recipe_list("hidden", "Ei jatkossa")

    @app.get("/resepti/<int:recipe_id>")
    def recipe(recipe_id: int):
        detail = db().recipe_detail(recipe_id)
        if not detail:
            abort(404)
        back = safe_next(url_for("recipes"))
        return render_template("recipe.html", d=detail, r=detail["recipe"], back=back,
                               in_plan=recipe_id in Planner(db()).recipe_ids(),
                               current_url=request.full_path.rstrip("?"))

    # --- toiminnot ---------------------------------------------------------------------------
    @app.post("/resepti/<int:recipe_id>/piilota")
    def hide(recipe_id: int):
        detail = db().recipe_detail(recipe_id) or abort(404)
        db().set_status(recipe_id, "hidden")
        flash(detail["recipe"]["name"], f"hidden:{recipe_id}")
        return redirect(safe_next(url_for("recipes")))

    @app.post("/resepti/<int:recipe_id>/palauta")
    def restore(recipe_id: int):
        detail = db().recipe_detail(recipe_id) or abort(404)
        db().set_status(recipe_id, "active")
        flash(f"Palautettu: {detail['recipe']['name']}", "info")
        return redirect(safe_next(url_for("recipes")))

    @app.post("/resepti/<int:recipe_id>/poista")
    def delete(recipe_id: int):
        detail = db().recipe_detail(recipe_id) or abort(404)
        db().delete_recipe(recipe_id)
        flash(f"Poistettu pysyvästi: {detail['recipe']['name']}", "info")
        target = safe_next(url_for("recipes"))
        if target.startswith(f"/resepti/{recipe_id}"):
            target = url_for("recipes")
        return redirect(target)

    # --- ruokalista ----------------------------------------------------------------------------
    def to_slot(item_id: int | None):
        return redirect(url_for("plan") + (f"#paikka-{item_id}" if item_id else ""))

    def plan_item(planner: Planner, item_id: int):
        return planner.item(item_id) or abort(404)

    @app.get("/")
    def plan():
        planner = Planner(db())
        return render_template("plan.html", title="Ruokalista", items=planner.items(), choices=CHOICES,
                               pool_size=len(planner.pool()), max_items=MAX_ITEMS,
                               current_url=url_for("plan"))

    @app.post("/ruokalista/uusi")
    def plan_new():
        Planner(db()).new_plan()
        return to_slot(None)

    @app.post("/ruokalista/arvo")
    def plan_reroll():
        Planner(db()).reroll()
        return to_slot(None)

    @app.post("/ruokalista/lisaa")
    def plan_add():
        recipe_id = request.form.get("recipe_id", type=int)
        detail = None
        if recipe_id is not None:
            detail = db().recipe_detail(recipe_id) or abort(404)
        item_id = Planner(db()).add(recipe_id)
        if item_id is None:
            flash(f"Ruokalistalla voi olla enintään {MAX_ITEMS} ruokaa.", "info")
        elif detail:
            flash(f"Lisätty ruokalistalle: {detail['recipe']['name']}", "info")
            return redirect(safe_next(url_for("plan")))
        return to_slot(item_id)

    @app.post("/ruokalista/<int:item_id>/vaihda")
    def plan_reroll_item(item_id: int):
        planner = Planner(db())
        item = plan_item(planner, item_id)
        choice = request.form.get("choice")
        if choice in CHOICES and choice != item["choice"]:
            planner.set_choice(item_id, choice)
        else:
            planner.reroll([item_id])
        return to_slot(item_id)

    @app.post("/ruokalista/<int:item_id>/lukitse")
    def plan_lock(item_id: int):
        planner = Planner(db())
        plan_item(planner, item_id)
        planner.toggle_lock(item_id)
        return to_slot(item_id)

    @app.post("/ruokalista/<int:item_id>/poista")
    def plan_remove(item_id: int):
        planner = Planner(db())
        plan_item(planner, item_id)
        planner.remove(item_id)
        return to_slot(None)

    @app.post("/ruokalista/<int:item_id>/ei-jatkossa")
    def plan_hide(item_id: int):
        """Merkitsee paikan ruoan "ei jatkossa" ja arpoo tilalle uuden."""
        planner = Planner(db())
        item = plan_item(planner, item_id)
        if item["recipe_id"]:
            detail = db().recipe_detail(item["recipe_id"])
            db().set_status(item["recipe_id"], "hidden")
            flash(detail["recipe"]["name"], f"hidden:{item['recipe_id']}")
        planner.replace(item_id)
        return to_slot(item_id)

    return app


def _counts(db: Database) -> dict[str, int]:
    rows = db.conn.execute("SELECT status, COUNT(*) FROM recipes GROUP BY status").fetchall()
    counts = {row[0]: row[1] for row in rows}
    return {"active": counts.get("active", 0), "hidden": counts.get("hidden", 0)}
