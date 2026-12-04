import unittest

from collector import parsing as p
from collector.brands import clean_prose, debrand
from collector.models import Recipe
from collector.normalize import course_for, prepare_recipe


class DebrandTests(unittest.TestCase):
    CASES = {
        "25 g Arla® Meijerivoita": "25 g voita",
        "2 dl Arla® Kevytmaitoa": "2 dl kevytmaitoa",
        "1 pussi Arla® Muhkea Mozzarella -juustoraastetta": "1 pussi mozzarella-juustoraastetta",
        "1 pkt Apetina® Original pala Classic": "1 pkt salaattijuusto",
        "1 l Valio Eila® rasvatonta piimää": "1 l laktoositonta rasvatonta piimää",
        "½ pkt (à 170 g) Valio AURA® juustoa": "½ pkt (à 170 g) sinihomejuustoa",
        "1 dl Valio Keittiön vispikermaa": "1 dl vispikermaa",
        "2 rkl Santa Maria Fish Sauce": "2 rkl kalakastike",
        "1 purkki Santa Maria Cooking Sauce Spice Butter Chicken": "1 purkki butter chicken -kastike",
        "1 paketti Santa Maria Soft Tortilla Original Large (6-pack)": "1 paketti isoja vehnätortilloja (6 kpl)",
        "1.5 tl Santa Maria Inkivääri, jauhettu": "1.5 tl inkivääri, jauhettu",
        "1 kpl Snellman Kevyt sika-nauta-herne jauhis 9 % 400 g": "1 kpl kevyt sika-nauta-herne jauheliha 9 % 400 g",
        "1 kpl Snellman Kunnon nakki 400 g": "1 kpl nakki 400 g",
        "1 kpl Snellman Maatiaispossun rapeat nugetit spicy 200g": "1 kpl porsaan rapeat nugetit (tulinen) 200g",
        "1 kpl (150 g) Saimaan Tuore -kirjolohifilee": "1 kpl (150 g) kirjolohifilee",
        "1 pss (450 g) Tuoppi Mehevä Maustekakku jauhoseos": "1 pss (450 g) maustekakkujauhoseos",
        "400 g Barilla Classico -pastakastiketta": "400 g pastakastiketta",
        "250 g (1 pkt) karamellisoituja keksejä (Lotus Biscoff)": "250 g (1 pkt) karamellisoituja keksejä",
    }

    def test_known_products(self):
        for raw, expected in self.CASES.items():
            with self.subTest(raw=raw):
                self.assertEqual(debrand(raw), expected)

    def test_generic_lines_untouched(self):
        for line in ["2 dl vettä", "1-2 rkl öljyä", "Thai-basilikaa", "200 g Mangoa kuutioituna",
                     "1 prk Borlotti-papuja", "suolaa ja pippuria"]:
            with self.subTest(line=line):
                self.assertEqual(debrand(line), line)

    def test_parsed_ingredient_keeps_original(self):
        ing = p.parse_ingredient("25 g Arla® Meijerivoita")
        self.assertEqual(ing.raw_text, "25 g Arla® Meijerivoita")
        self.assertEqual(ing.text, "25 g voita")
        self.assertEqual((ing.quantity, ing.unit, ing.name), (25, "g", "voita"))

    def test_steps(self):
        self.assertEqual(clean_prose("Paista Snellmanin nakit ja lisää Santa Maria Taco Sauce."),
                         "Paista nakit ja lisää Taco Sauce.")
        self.assertEqual(clean_prose("Sekoita voi ja sokeri."), "Sekoita voi ja sokeri.")
        self.assertEqual(clean_prose("Mehevä Snellman Porsaan lehtipihvi."), "Mehevä Porsaan lehtipihvi.")
        self.assertEqual(clean_prose("Meillä Snellmanilla hyväksi todettu."), "Meillä hyväksi todettu.")
        self.assertEqual(clean_prose("Valion ja Arlan tuotteet"), "ja tuotteet")
        self.assertEqual(clean_prose("Valiokunta ja Arlanda"), "Valiokunta ja Arlanda")  # ei muita sanoja


class GroupHeaderTests(unittest.TestCase):
    def test_header_lines_become_groups(self):
        lines = [("2 dl vettä", None), ("1 kpl Lisäksi", None), ("1 dl jogurttia", None),
                 ("Kastike:", None), ("1 rkl sinappia", None)]
        result = p.parse_ingredient_lines(lines)
        self.assertEqual([(i.group, i.text) for i in result],
                         [(None, "2 dl vettä"), ("Lisäksi", "1 dl jogurttia"), ("Kastike", "1 rkl sinappia")])

    def test_prepare_recipe_applies_headers_for_html_sources(self):
        # HTML-jäsentimet (Sydänmerkki, Martat) eivät käytä parse_ingredient_lines-funktiota.
        recipe = Recipe(source_id="t", url="https://t/1", name="Testi", ingredients=[
            p.parse_ingredient("2 dl vettä"), p.parse_ingredient("Lisäksi"),
            p.parse_ingredient("tilliä"), p.parse_ingredient("1 rkl öljyä", "Kastike")])
        prepare_recipe(recipe)
        self.assertEqual([(i.group, i.text) for i in recipe.ingredients],
                         [(None, "2 dl vettä"), ("Lisäksi", "tilliä"), ("Kastike", "1 rkl öljyä")])

    def test_ingredient_named_like_word_is_kept(self):
        self.assertIsNone(p.ingredient_group_header("pesto"))
        self.assertIsNone(p.ingredient_group_header("2 dl kastiketta:"))


class CourseTests(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(course_for("Pääruoat", []), "Pääruoat")
        self.assertEqual(course_for("Illallinen", ["Pääruoka"]), "Pääruoat")
        self.assertEqual(course_for("makeat leivonnaiset", []), "Leivonnaiset")
        self.assertEqual(course_for(None, ["Joulu", "Keitot"]), "Keitot")
        self.assertIsNone(course_for(None, ["Joulu"]))  # ei arvata


if __name__ == "__main__":
    unittest.main()
