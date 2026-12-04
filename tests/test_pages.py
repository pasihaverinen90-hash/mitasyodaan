import json
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidTag

from collector.db import Database
from collector.models import Ingredient, Recipe, Step
from webapp import pages

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "testisalasana-123"


class PagesBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        original = pages.ITERATIONS
        pages.ITERATIONS = 1000  # testit nopeiksi; oikea arvo 600 000
        self.addCleanup(setattr, pages, "ITERATIONS", original)
        self.db_path = self.tmp / "t.db"
        db = Database(self.db_path)
        db.conn.execute("INSERT INTO sources (id, name, base_url) VALUES ('test', 'Testilähde', 'https://t')")
        db.save_recipe(Recipe(
            source_id="test", url="https://t/1", name="Uunilohi", course="Pääruoat", total_time_min=30,
            servings_text="4", ingredients=[Ingredient("500 g lohifileetä", "lohifileetä", 500, None, "g"),
                                            Ingredient("0.5 tl suolaa", "suolaa", 0.5, None, "tl")],
            steps=[Step("Paista uunissa.")], diets={"gluteeniton": "Gluteeniton"}))
        hidden = db.save_recipe(Recipe(source_id="test", url="https://t/2", name="Piilotettu", course="Pääruoat"))
        db.set_status(hidden, "hidden")
        db.close()
        self.out = self.tmp / "site" / "data.bin"

    def build(self, **kwargs):
        return pages.build(self.db_path, self.out, PASSWORD, **kwargs)

    def library(self, password=PASSWORD):
        return json.loads(zlib.decompress(pages.decrypt(self.out.read_bytes(), password)))

    def test_export_contains_active_recipes_for_browser(self):
        stats = self.build()
        self.assertEqual((stats["recipes"], stats["meals"]), (1, 1))
        recipe = self.library()["recipes"][0]
        self.assertEqual(recipe["name"], "Uunilohi")
        self.assertEqual(recipe["servings"], "4 annosta")
        self.assertEqual(recipe["time"], 30)
        self.assertEqual(recipe["tags"], ["kala"])
        self.assertTrue(recipe["meal"])
        self.assertEqual([i["t"] for i in recipe["ingredients"]], ["500 g lohifileetä", "0,5 tl suolaa"])
        self.assertEqual(recipe["steps"], [{"s": None, "t": "Paista uunissa."}])
        self.assertEqual(recipe["diets"], ["gluteeniton"])
        self.assertTrue((self.out.parent / "style.css").read_text(encoding="utf-8").startswith("/* Kopio"))

    def test_wrong_password_and_short_password(self):
        self.build()
        with self.assertRaises(InvalidTag):
            self.library("väärä-salasana-123")
        with self.assertRaises(SystemExit):
            pages.build(self.db_path, self.out, "lyhyt")

    def test_salt_is_kept_between_builds(self):
        self.build()
        first = self.out.read_bytes()
        self.build()
        second = self.out.read_bytes()
        self.assertEqual(first[:24], second[:24])  # tunniste, kierrokset ja suola samat
        self.assertNotEqual(first[24:36], second[24:36])  # IV aina uusi
        self.build(new_salt=True)
        self.assertNotEqual(first[8:24], self.out.read_bytes()[8:24])

    @unittest.skipUnless(shutil.which("node"), "Node.js puuttuu")
    def test_browser_code_can_decrypt(self):
        """Purkaa tiedoston samalla koodilla kuin selain (site/vault.js, Web Crypto)."""
        self.build()
        script = (
            "import { readFileSync } from 'node:fs';"
            f"import {{ openWithPassword }} from '{(ROOT / 'site' / 'vault.js').as_uri()}';"
            "const b = readFileSync(process.argv[1]);"
            "const buffer = b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);"
            "try {"
            "  const { library } = await openWithPassword(buffer, process.argv[2]);"
            "  console.log(JSON.stringify(library.recipes.map((r) => r.name)));"
            "} catch (e) { console.log(e.name); }"
        )

        def run(password):
            result = subprocess.run(["node", "--input-type=module", "-e", script, str(self.out), password],
                                    capture_output=True, text=True, check=True, timeout=60)
            return result.stdout.strip()

        self.assertEqual(run(PASSWORD), '["Uunilohi"]')
        self.assertEqual(run("väärä-salasana-123"), "OperationError")


if __name__ == "__main__":
    unittest.main()
