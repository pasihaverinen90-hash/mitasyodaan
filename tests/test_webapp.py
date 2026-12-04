import re
import tempfile
import unittest
from pathlib import Path

from collector.db import Database
from collector.models import Ingredient, Recipe, Step
from webapp import create_app
from webapp.planner import Planner


def make_recipe(url, name, **extra):
    return Recipe(source_id="test", url=url, name=name,
                  ingredients=[Ingredient("25 g Arla® Meijerivoita", "voita", 25, None, "g", text="25 g voita"),
                               Ingredient("suolaa", "suolaa")],
                  steps=[Step("Sulata voi.")], total_time_min=20, course="Pääruoat",
                  diets={"gluteeniton": "Gluteeniton"}, **extra)


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "t.db"
        db = Database(path)
        db.conn.execute("INSERT INTO sources (id, name, base_url) VALUES ('test', 'Testilähde', 'https://t')")
        self.rid = db.save_recipe(make_recipe("https://t/r/1", "Voikastike"))
        self.rid2 = db.save_recipe(make_recipe("https://t/r/2", "Uunilohi"))
        db.enqueue("test", ["https://t/r/1", "https://t/r/2"])
        db.mark("https://t/r/1", "done", None, self.rid)
        db.close()
        self.db_path = path
        self.client = create_app(path).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def html(self, url):
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        return resp.get_data(as_text=True)

    def test_list_and_filters(self):
        page = self.html("/reseptit")
        self.assertIn("Voikastike", page)
        self.assertIn("Uunilohi", page)
        self.assertIn("Voikastike", self.html("/reseptit?q=voita"))  # haku raaka-aineella
        self.assertNotIn("Uunilohi", self.html("/reseptit?q=kastike"))
        self.assertIn("2 reseptiä", self.html("/reseptit?diet=gluteeniton&course=P%C3%A4%C3%A4ruoat&max_time=30"))
        self.assertIn("Ei reseptejä", self.html("/reseptit?max_time=10"))

    def test_recipe_page_shows_generic_ingredients_and_steps(self):
        page = self.html(f"/resepti/{self.rid}")
        self.assertIn("25 g voita", page)
        self.assertNotIn("Meijerivoi", page)
        self.assertIn("Sulata voi.", page)
        self.assertIn("https://t/r/1", page)

    def test_hide_and_restore(self):
        resp = self.client.post(f"/resepti/{self.rid}/piilota", data={"next": "/reseptit"}, follow_redirects=True)
        page = resp.get_data(as_text=True)
        self.assertIn("Kumoa", page)
        self.assertNotIn('class="card-title">Voikastike', page)
        self.assertIn("Voikastike", self.html("/piilotetut"))
        self.client.post(f"/resepti/{self.rid}/palauta", data={"next": "/reseptit"})
        self.assertIn('class="card-title">Voikastike', self.html("/reseptit"))

    def test_delete_marks_url_rejected(self):
        resp = self.client.post(f"/resepti/{self.rid}/poista", data={"next": f"/resepti/{self.rid}"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.client.get(f"/resepti/{self.rid}").status_code, 404)
        db = Database(self.db_path)
        status = db.conn.execute("SELECT status FROM crawl_queue WHERE url='https://t/r/1'").fetchone()[0]
        self.assertEqual(status, "rejected")
        self.assertEqual(db.requeue_done("test"), 0)  # --refresh ei palauta poistettua
        self.assertEqual(db.enqueue("test", ["https://t/r/1"]), 0)  # eikä uusi löytö
        db.close()

    def test_open_redirect_blocked(self):
        resp = self.client.post(f"/resepti/{self.rid2}/piilota", data={"next": "//evil.example/"})
        self.assertTrue(re.match(r"^(http://localhost)?/reseptit$", resp.headers["Location"]))

    def plan_items(self):
        db = Database(self.db_path)
        try:
            return Planner(db).items()
        finally:
            db.close()

    def test_plan_flow(self):
        self.assertIn("Ruoka loppui", self.html("/"))  # ei vielä ruokalistaa
        self.client.post("/ruokalista/uusi")
        items = self.plan_items()
        self.assertEqual(len(items), 3)
        self.assertEqual({i["recipe_id"] for i in items if i["recipe_id"]}, {self.rid, self.rid2})  # vain 2 reseptiä
        page = self.html("/")
        self.assertIn("Uunilohi", page)
        self.assertIn("Tähän ei löytynyt reseptiä", page)

        first = items[0]
        self.client.post(f"/ruokalista/{first['id']}/lukitse")
        self.client.post("/ruokalista/arvo")
        self.assertEqual(self.plan_items()[0]["recipe_id"], first["recipe_id"])  # lukittu pysyy

        self.client.post(f"/ruokalista/{items[2]['id']}/poista")
        self.assertEqual(len(self.plan_items()), 2)
        self.client.post("/ruokalista/lisaa")
        self.assertEqual(len(self.plan_items()), 3)

    def test_plan_choice_and_hide(self):
        self.client.post("/ruokalista/uusi")
        slot, *others = self.plan_items()
        for other in others:  # yksi paikka, jotta Uunilohi on varmasti vapaana
            self.client.post(f"/ruokalista/{other['id']}/poista")
        self.client.post(f"/ruokalista/{slot['id']}/vaihda", data={"choice": "kala"})
        slot = self.plan_items()[0]
        self.assertEqual((slot["choice"], slot["recipe_id"]), ("kala", self.rid2))  # Uunilohi
        resp = self.client.post(f"/ruokalista/{slot['id']}/ei-jatkossa", follow_redirects=True)
        self.assertIn("Kumoa", resp.get_data(as_text=True))
        self.assertIsNone(self.plan_items()[0]["recipe_id"])  # ei muita kalaruokia
        self.assertIn("Uunilohi", self.html("/piilotetut"))

    def test_add_from_recipe_page(self):
        page = self.html(f"/resepti/{self.rid}")
        self.assertIn("Lisää ruokalistalle", page)
        resp = self.client.post("/ruokalista/lisaa", data={"recipe_id": self.rid, "next": f"/resepti/{self.rid}"})
        self.assertTrue(resp.headers["Location"].endswith(f"/resepti/{self.rid}"))
        self.assertIn("Ruokalistalla", self.html(f"/resepti/{self.rid}"))
        items = self.plan_items()
        self.assertEqual([(i["recipe_id"], i["locked"]) for i in items], [(self.rid, 1)])
        self.assertEqual(self.client.post(f"/ruokalista/{items[0]['id'] + 99}/lukitse").status_code, 404)


if __name__ == "__main__":
    unittest.main()
