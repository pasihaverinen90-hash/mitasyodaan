import unittest

from collector import parsing as p
from collector.jsonld import find_recipe_jsonld, parse_instructions, recipe_from_jsonld, repair_json
from collector.robots import RobotsRules


class IngredientTests(unittest.TestCase):
    def check(self, raw, quantity, unit, name, quantity_max=None):
        ing = p.parse_ingredient(raw)
        self.assertEqual((ing.quantity, ing.quantity_max, ing.unit, ing.name), (quantity, quantity_max, unit, name))
        self.assertEqual(ing.raw_text, p.clean_text(raw))

    def test_basic_units(self):
        self.check("400 g kantarelleja", 400, "g", "kantarelleja")
        self.check("0,5 tl suolaa", 0.5, "tl", "suolaa")
        self.check("1 loraus oliiviöljyä", 1, "loraus", "oliiviöljyä")

    def test_fractions_and_ranges(self):
        self.check("1½ dl sokeria", 1.5, "dl", "sokeria")
        self.check("½ kesäkurpitsa", 0.5, None, "kesäkurpitsa")
        self.check("1-2 rkl öljyä", 1, "rkl", "öljyä", quantity_max=2)

    def test_no_unit_and_no_quantity(self):
        self.check("2 punasipulia", 2, None, "punasipulia")
        self.check("suolaa ja pippuria", None, None, "suolaa ja pippuria")
        # "l" ei saa tarttua sanan alkuun
        self.check("1 limeä", 1, None, "limeä")

    def test_separate_amount(self):
        ing = p.parse_amount_and_name("100 g", "pekonia", "Lisäksi")
        self.assertEqual((ing.quantity, ing.unit, ing.name, ing.group), (100, "g", "pekonia", "Lisäksi"))
        ing = p.parse_amount_and_name("2 tlk (à 250 ml)", "kookosmaitoa")
        self.assertEqual((ing.quantity, ing.unit, ing.name), (2, "tlk", "(à 250 ml) kookosmaitoa"))
        ing = p.parse_amount_and_name("", "suolaa")
        self.assertIsNone(ing.quantity)
        self.assertEqual(ing.raw_text, "suolaa")


class TimeAndYieldTests(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(p.parse_iso_duration("PT1H20M"), 80)
        self.assertIsNone(p.parse_iso_duration("PT0M"))  # nolla = ei ilmoitettu
        self.assertIsNone(p.parse_iso_duration("PT00M"))
        self.assertIsNone(p.parse_iso_duration(None))

    def test_finnish(self):
        self.assertEqual(p.parse_finnish_duration("1 t\n 10 min"), 70)
        self.assertEqual(p.parse_finnish_duration("45 min"), 45)
        self.assertIsNone(p.parse_finnish_duration("nopea"))

    def test_yield(self):
        self.assertEqual(p.parse_yield("8, 8 annosta"), (8, "8 annosta"))
        self.assertEqual(p.parse_yield(["4"]), (4, "4"))
        self.assertEqual(p.parse_yield("24 kpl"), (None, "24 kpl"))
        self.assertEqual(p.parse_yield(None), (None, None))


class NormalizeTests(unittest.TestCase):
    def test_url(self):
        self.assertEqual(p.normalize_url("http://WWW.Valio.fi/reseptit/a/?utm=1#x"), "https://www.valio.fi/reseptit/a/")

    def test_name(self):
        self.assertEqual(p.normalize_name("Chili con carne!"), p.normalize_name("chili  con carne"))

    def test_diets(self):
        self.assertEqual(p.diet_for("https://schema.org/GlutenFreeDiet"), "gluteeniton")
        self.assertEqual(p.diet_for("Munaton"), "kananmunaton")
        self.assertIsNone(p.diet_for("Arkiruoka"))


class JsonLdTests(unittest.TestCase):
    HTML = """<html><script type="application/ld+json">
    {"@context":"https://schema.org","@graph":[{"@type":"WebPage"},{"@type":"Recipe",
     "name":"Testikeitto","recipeYield":"4 annosta","totalTime":"PT30M",
     "recipeCategory":"Keitot","keywords":"Gluteeniton, Arki",
     "recipeIngredient":["2 dl vettä","suolaa"],
     "recipeInstructions":[{"@type":"HowToSection","name":"Keitto","itemListElement":[
        {"@type":"HowToStep","text":"Keitä."}]}],
     "image":{"@type":"ImageObject","url":"https://example.com/k.jpg"}}]}
    </script></html>"""

    def test_graph_recipe(self):
        data = find_recipe_jsonld(self.HTML)
        r = recipe_from_jsonld(data, "https://example.com/r", "test")
        self.assertEqual(r.name, "Testikeitto")
        self.assertEqual(r.servings, 4)
        self.assertEqual(r.total_time_min, 30)
        self.assertEqual(r.dish_type, "Keitot")
        self.assertEqual(r.diets, {"gluteeniton": "Gluteeniton"})
        self.assertEqual(r.tags, ["Arki"])
        self.assertEqual([s.section for s in r.steps], ["Keitto"])
        self.assertEqual(r.image_url, "https://example.com/k.jpg")
        self.assertIn("prep_time_min", r.missing_fields())
        self.assertIsNone(r.ingredients[1].quantity)

    def test_html_instructions(self):
        steps = parse_instructions("<ol><li>Yksi</li><li><span>Kaksi</span></li></ol>")
        self.assertEqual([s.text for s in steps], ["Yksi", "Kaksi"])

    def test_repair_unescaped_html(self):
        broken = '{\n"@type": "Recipe",\n"name": "X",\n"recipeInstructions": "<ol><li><span class="a">Tee</span></li></ol> ",\n"nutrition": {}\n}'
        import json
        data = json.loads(repair_json(broken))
        self.assertEqual(data["name"], "X")
        self.assertIn('class="a"', data["recipeInstructions"])


class RobotsTests(unittest.TestCase):
    TXT = """User-agent: *
Disallow: /hakutulokset/*page=
Allow: /hakutulokset/?content-kind=recipes$
Disallow: /reseptit/?
Disallow: /private
Allow: /private/ok

User-agent: otherbot
Disallow: /
Crawl-delay: 9

User-agent: *
Crawl-delay: 2
"""

    def test_rules(self):
        r = RobotsRules(self.TXT, "mitasyodaan-recipe-collector")
        self.assertTrue(r.is_allowed("https://x.fi/hakutulokset/?content-kind=recipes"))
        self.assertFalse(r.is_allowed("https://x.fi/hakutulokset/?content-kind=recipes&page=2"))
        self.assertFalse(r.is_allowed("https://x.fi/reseptit/?q=1"))
        self.assertTrue(r.is_allowed("https://x.fi/reseptit/chili/"))
        self.assertFalse(r.is_allowed("https://x.fi/private/x"))
        self.assertTrue(r.is_allowed("https://x.fi/private/ok"))
        self.assertEqual(r.crawl_delay, 2)

    def test_specific_agent(self):
        r = RobotsRules(self.TXT, "otherbot")
        self.assertFalse(r.is_allowed("https://x.fi/reseptit/chili/"))
        self.assertEqual(r.crawl_delay, 9)


if __name__ == "__main__":
    unittest.main()
