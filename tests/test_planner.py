import random
import tempfile
import unittest
from pathlib import Path

from collector.db import Database
from collector.models import Ingredient, Recipe, Step
from webapp.planner import MAX_ITEMS, Planner, classify


class ClassifyTests(unittest.TestCase):
    CASES = [
        # (nimi, ruokalaji, ainekset, ruokavaliot) -> tunnisteet
        (("Porkkanasosekeitto", "Keitot", ["porkkanaa", "kanalientä", "kananmunaa"], set()), {"kasvis", "keitto"}),
        (("Joulukana", "Pääruoat", ["kokonainen broileri", "porkkanaa"], set()), {"kana"}),
        (("Lasagne", "Pääruoat", ["sika-nauta jauhelihaa", "pekonia", "lasagnelevyjä"], set()),
         {"jauheliha", "liha"}),
        (("Karjalanpaisti", "Pääruoat", ["karjalanpaistilihaa", "lihaliemi"], set()), {"liha"}),
        (("Pikalasagne", None, ["ranskalaisia perunoita", "kalamon-oliivi", "kalakastiketta"], set()), {"kasvis"}),
        (("Kalakeitto", None, ["kirjolohta", "kalalientä"], set()), {"kala", "keitto"}),
        (("Pulled pork sliders", None, ["porsaan lapaa"], set()), {"liha"}),
        (("Kasvisbolognese", "Pääruoat", ["kaurajauhista", "kasvisnakkeja"], {"vegaaninen"}), {"kasvis"}),
        (("Tomaattipasta", "Pääruoat", ["pientä pastaa (esim. simpukka tai makaroni)"], set()), {"kasvis"}),
    ]

    def test_cases(self):
        for args, expected in self.CASES:
            with self.subTest(name=args[0]):
                self.assertEqual(set(classify(*args)), expected)


def recipe(url, name, course, *ingredients, diets=None):
    return Recipe(source_id="test", url=url, name=name, course=course,
                  ingredients=[Ingredient(i, i) for i in ingredients], steps=[Step("Valmista.")],
                  diets=diets or {})


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "t.db")
        self.db.conn.execute("INSERT INTO sources (id, name, base_url) VALUES ('test', 'Testi', 'https://t')")
        save = self.db.save_recipe
        self.kana = [save(recipe("https://t/1", "Kanakastike", "Pääruoat", "400 g kanan rintafileetä")),
                     save(recipe("https://t/2", "Uunikana", "Pääruoat", "broilerin koipia")),
                     save(recipe("https://t/3", "Chicken taco", None, "kananfileitä"))]
        self.jauheliha = save(recipe("https://t/4", "Makaronilaatikko", "Pääruoat", "jauhelihaa"))
        self.kala = save(recipe("https://t/5", "Uunilohi", "Pääruoat", "lohifileetä"))
        self.keitto = save(recipe("https://t/6", "Porkkanasosekeitto", "Keitot", "porkkanaa", "kanalientä"))
        self.muffin = save(recipe("https://t/7", "Mustikkamuffinssit", None, "sokeria", "kananmunaa"))
        self.cake = save(recipe("https://t/8", "Suklaakakku", "Leivonnaiset", "suklaata"))
        self.hidden = save(recipe("https://t/9", "Lihapullat", "Pääruoat", "jauhelihaa"))
        self.db.set_status(self.hidden, "hidden")
        self.meals = {*self.kana, self.jauheliha, self.kala, self.keitto}

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def planner(self, seed=0):
        return Planner(self.db, random.Random(seed))

    def ids(self, planner):
        return [i["recipe_id"] for i in planner.items()]

    def test_pool_has_only_active_meals(self):
        self.assertEqual(set(self.planner().pool()), self.meals)

    def test_new_plan_has_distinct_meals_with_varied_main_ingredients(self):
        for seed in range(20):
            self.db.conn.execute("DELETE FROM plans")  # ei edellisiä listoja, joita pitäisi välttää
            planner = self.planner(seed)
            planner.new_plan()
            ids = self.ids(planner)
            self.assertEqual(len(set(ids)), 3)
            self.assertTrue(set(ids) <= self.meals)
            tags = [planner.pool()[rid] for rid in ids]
            self.assertFalse(tags[0] & tags[1] or tags[0] & tags[2] or tags[1] & tags[2], (seed, ids))

    def test_locked_slot_survives_reroll(self):
        planner = self.planner()
        planner.new_plan()
        first = planner.items()[0]
        planner.toggle_lock(first["id"])
        for seed in range(10):
            p = self.planner(seed)
            p.reroll()
            self.assertEqual(self.ids(p)[0], first["recipe_id"])

    def test_reroll_changes_unlocked_slot(self):
        planner = self.planner()
        planner.new_plan()
        item = planner.items()[1]
        planner.reroll([item["id"]])
        self.assertNotEqual(self.ids(planner)[1], item["recipe_id"])

    def test_choice(self):
        planner = self.planner()
        planner.new_plan(count=1)
        first = planner.items()[0]["id"]
        planner.set_choice(first, "keitto")
        self.assertEqual(self.ids(planner), [self.keitto])
        second = planner.add()
        self.assertNotEqual(self.ids(planner)[1], self.keitto)
        planner.set_choice(second, "keitto")  # ainoa keitto on jo listalla
        self.assertIsNone(self.ids(planner)[1])
        with self.assertRaises(ValueError):
            planner.set_choice(first, "jälkiruoka")

    def test_reroll_never_returns_same_meal_when_others_exist(self):
        planner = self.planner()
        planner.new_plan()
        planner.new_plan()  # edellinen lista: kaikki muut ruoat ovat "äskettäin syötyjä"
        item = planner.items()[0]
        for seed in range(10):
            p = self.planner(seed)
            before = self.ids(p)[0]
            p.reroll([item["id"]])
            self.assertNotEqual(self.ids(p)[0], before)

    def test_previous_plan_is_avoided(self):
        planner = self.planner()
        planner.new_plan()
        first = set(self.ids(planner))
        planner.new_plan()
        self.assertFalse(first & set(self.ids(planner)))  # 6 ruokaa: seuraavat 3 ovat eri

    def test_deleted_recipe_leaves_empty_slot(self):
        planner = self.planner()
        planner.new_plan()
        rid = self.ids(planner)[0]
        self.db.delete_recipe(rid)
        self.assertIsNone(self.ids(planner)[0])

    def test_add_specific_recipe_and_limit(self):
        planner = self.planner()
        item_id = planner.add(self.cake)  # ei arvonnassa, mutta käyttäjä saa lisätä
        self.assertEqual(planner.add(self.cake), item_id)  # ei kahdesti
        self.assertEqual([(i["recipe_id"], i["locked"]) for i in planner.items()], [(self.cake, 1)])
        for _ in range(MAX_ITEMS - 1):
            self.assertIsNotNone(planner.add())
        self.assertIsNone(planner.add())
        self.assertEqual(len(planner.items()), MAX_ITEMS)


if __name__ == "__main__":
    unittest.main()
