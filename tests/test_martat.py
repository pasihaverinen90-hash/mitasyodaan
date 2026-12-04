import unittest

from collector.sources.martat import MartatSource

HTML = """<html><head><meta property="og:image" content="https://www.martat.fi/k.jpg"></head><body>
<article class="h-recipe">
 <div class="single-recipe-header"><h1>Testirisotto</h1><p><p>Kuvaus.</p></p>
  <div class="buttons"><div class="button-container"><span class="text"> 4 annosta </span></div></div></div>
 <ul class="keywords">
  <li><a href="https://www.martat.fi/reseptit//#/?search=&recipe_classes=paaruoat&offset=0"><span>Pääruoat</span></a></li>
  <li><a href="https://www.martat.fi/reseptit//#/?search=&diets=gluteeniton&offset=0"><span>Gluteeniton</span></a></li>
  <li><a href="https://www.martat.fi/reseptit//#/?search=&seasonals=kevat&offset=0"><span>Kevät</span></a></li>
 </ul>
 <div class="col-md-6 instructions"><h2>Valmistusohje</h2><div class="e-instructions">
  <p><strong>Liemi:<br/></strong>8 dl vettä<br/>1 tl suolaa</p>
  <p><strong>Koristeeksi:</strong> yrttejä</p>
  <ul><li>Vinkki: riisin voi vaihtaa ohraan.</li></ul>
  <ol><li>Keitä liemi.</li><li>Lisää riisi.</li></ol>
  <p><em>Testattu Marttakeittiössä</em></p>
 </div></div>
 <div class="p-ingredient">1 kpl Kasvisliemikuutio</div>
</article></body></html>"""


class MartatTests(unittest.TestCase):
    def test_parse(self):
        r = MartatSource().parse_recipe(HTML, "https://www.martat.fi/reseptit/testirisotto/")
        self.assertEqual(r.name, "Testirisotto")
        self.assertEqual(r.servings, 4)
        self.assertEqual(r.dish_type, "Pääruoat")
        self.assertEqual(r.diets, {"gluteeniton": "Gluteeniton"})
        self.assertEqual(r.tags, ["Kevät"])
        self.assertEqual([(i.group, i.quantity, i.unit, i.name) for i in r.ingredients],
                         [("Liemi", 8, "dl", "vettä"), ("Liemi", 1, "tl", "suolaa"),
                          ("Koristeeksi", None, None, "yrttejä")])
        self.assertEqual([s.text for s in r.steps], ["Keitä liemi.", "Lisää riisi."])
        self.assertEqual(r.image_url, "https://www.martat.fi/k.jpg")
        self.assertIn("total_time_min", r.missing_fields())

    def test_recipe_urls(self):
        s = MartatSource()
        self.assertTrue(s.is_recipe_url("https://www.martat.fi/reseptit/parsarisotto/"))
        self.assertFalse(s.is_recipe_url("https://www.martat.fi/reseptit/page/2/"))
        self.assertFalse(s.is_recipe_url("https://www.martat.fi/teemat/kodin-juhlat/resepteja-juhliin/"))


if __name__ == "__main__":
    unittest.main()
