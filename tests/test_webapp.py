import re
import tempfile
import unittest
from pathlib import Path

from collector.db import Database
from collector.models import Ingredient, Recipe, Step
from webapp import create_app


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
        page = self.html("/")
        self.assertIn("Voikastike", page)
        self.assertIn("Uunilohi", page)
        self.assertIn("Voikastike", self.html("/?q=voita"))  # haku raaka-aineella
        self.assertNotIn("Uunilohi", self.html("/?q=kastike"))
        self.assertIn("2 reseptiä", self.html("/?diet=gluteeniton&course=P%C3%A4%C3%A4ruoat&max_time=30"))
        self.assertIn("Ei reseptejä", self.html("/?max_time=10"))

    def test_recipe_page_shows_generic_ingredients_and_steps(self):
        page = self.html(f"/resepti/{self.rid}")
        self.assertIn("25 g voita", page)
        self.assertNotIn("Meijerivoi", page)
        self.assertIn("Sulata voi.", page)
        self.assertIn("https://t/r/1", page)

    def test_hide_and_restore(self):
        resp = self.client.post(f"/resepti/{self.rid}/piilota", data={"next": "/"}, follow_redirects=True)
        page = resp.get_data(as_text=True)
        self.assertIn("Kumoa", page)
        self.assertNotIn('class="card-title">Voikastike', page)
        self.assertIn("Voikastike", self.html("/piilotetut"))
        self.client.post(f"/resepti/{self.rid}/palauta", data={"next": "/"})
        self.assertIn('class="card-title">Voikastike', self.html("/"))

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
        self.assertTrue(re.match(r"^/$|^http://localhost/$", resp.headers["Location"]))


if __name__ == "__main__":
    unittest.main()
