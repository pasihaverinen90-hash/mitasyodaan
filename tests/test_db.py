import tempfile
import unittest
from pathlib import Path

from collector.db import Database
from collector.models import Ingredient, Recipe, Step
from collector.runner import Collector, SourceStats
from collector.sources.base import Source


class FakeSource(Source):
    id = "fake"
    name = "Fake"
    base_url = "https://fake.example"
    recipe_url_pattern = r"^https://fake\.example/r/"


class FakeResponse:
    def __init__(self, url, text):
        self.url, self.text = url, text


class FakeClient:
    request_count = 0

    def __init__(self, pages):
        self.pages = pages

    def get(self, url):
        return FakeResponse(url, self.pages[url])


def recipe_html(name):
    return ('<script type="application/ld+json">{"@type":"Recipe","name":"%s",'
            '"recipeIngredient":["1 dl maitoa"],"recipeInstructions":"Sekoita.",'
            '"suitableForDiet":"https://schema.org/GlutenFreeDiet","totalTime":"PT20M",'
            '"recipeCategory":"Pääruoat"}</script>' % name)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "t.db")
        self.source = FakeSource()
        self.db.upsert_source(self.source)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def make(self, url, name, source_id="fake"):
        return Recipe(source_id=source_id, url=url, name=name,
                      ingredients=[Ingredient("2 dl kermaa", "kermaa", 2, None, "dl")],
                      steps=[Step("Sekoita.")], total_time_min=20, dish_type="Pääruoat",
                      diets={"gluteeniton": "Gluteeniton"})

    def test_save_update_and_search(self):
        rid = self.db.save_recipe(self.make("https://fake.example/r/1", "Kermakastike"))
        rid2 = self.db.save_recipe(self.make("https://fake.example/r/1?x=1", "Kermakastike"))
        self.assertEqual(rid, rid2)  # sama URL -> päivitys, ei uutta riviä
        self.assertEqual(len(self.db.search(ingredients=["kerma"])), 1)
        self.assertEqual(len(self.db.search(max_time=15)), 0)
        self.assertEqual(len(self.db.search(diets=["gluteeniton"], dish_type="pääruo")), 1)
        detail = self.db.recipe_detail(rid)
        self.assertEqual(len(detail["ingredients"]), 1)

    def test_search_skips_false_friends(self):
        soup = self.make("https://fake.example/r/2", "Porkkanasosekeitto")
        soup.ingredients = [Ingredient("500 g porkkanaa", "porkkanaa", 500, None, "g"),
                            Ingredient("1 kananmuna", "kananmuna", 1)]
        chicken = self.make("https://fake.example/r/3", "Uunikana")
        chicken.ingredients = [Ingredient("600 g kanankoipia", "kanankoipia", 600, None, "g")]
        self.db.save_recipe(soup)
        self.db.save_recipe(chicken)
        for filters in ({"ingredients": ["kana"]}, {"query": "kana"}):
            with self.subTest(filters=filters):
                self.assertEqual([r["name"] for r in self.db.search(**filters)], ["Uunikana"])

    def test_duplicate_detection(self):
        self.db.save_recipe(self.make("https://fake.example/r/1", "Kermakastike"))
        kind, _ = self.db.find_duplicate(self.make("https://fake.example/r/1", "Muu"))
        self.assertEqual(kind, "url")
        kind, _ = self.db.find_duplicate(self.make("https://fake.example/r/2", "kermakastike!"))
        self.assertEqual(kind, "name_same_source")
        self.db.conn.execute("INSERT INTO sources (id, name, base_url) VALUES ('other','O','x')")
        kind, _ = self.db.find_duplicate(self.make("https://o.example/1", "Kermakastike", "other"))
        self.assertEqual(kind, "name_other_source")

    def test_runner_limit_resume_and_duplicates(self):
        pages = {
            "https://fake.example/r/1": recipe_html("Puuro"),
            "https://fake.example/r/2": recipe_html("Puuro"),       # samanniminen -> duplikaatti
            "https://fake.example/r/3": "<html>ei reseptiä</html>",
            "https://fake.example/r/4": recipe_html("Keitto"),
        }
        self.db.enqueue("fake", list(pages))
        self.db.save_discovery_state("fake", {"done": True})
        collector = Collector(self.db, FakeClient(pages), limit=1)
        stats = collector.collect_source(self.source)
        self.assertEqual(stats.saved_new, 1)
        # Jatketaan: loput jonosta käsitellään, jo kerättyä ei haeta uudelleen.
        stats = Collector(self.db, FakeClient(pages)).collect_source(self.source)
        self.assertEqual((stats.saved_new, stats.duplicates, stats.not_recipe), (1, 1, 1))
        queue = self.db.stats()["fake"]["queue"]
        self.assertEqual(queue, {"done": 2, "duplicate": 1, "not_recipe": 1})


if __name__ == "__main__":
    unittest.main()
