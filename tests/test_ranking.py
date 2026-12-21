"""Rankings por categoria de W/kg, offline: categorias E–A, a população de cada segmento e subir de categoria."""
import tempfile
import unittest
from pathlib import Path

try:
    from .test_play import world
except ImportError:                                   # unittest discover (Windows)
    from test_play import world

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import ranking
from ergquest.play.game import Game
from ergquest.training.athlete import Athlete


def athlete(ftp=250.0, kg=75.0, row=200.0, pace=300):
    return Athlete(weight_kg=kg, ftp_w=ftp, row_ftp_w=row, run_pace_s_km=pace)


class CategoryTest(unittest.TestCase):
    def test_bands_by_sport(self):
        self.assertEqual(ranking.category("bike", athlete(ftp=250, kg=75)), "C")       # 3,33 W/kg
        self.assertEqual(ranking.category("bike", athlete(ftp=150, kg=75)), "E")       # abaixo da E fica na E
        self.assertEqual(ranking.category("bike", athlete(ftp=400, kg=75)), "A")       # acima da A fica na A
        self.assertEqual(ranking.category("row", athlete(row=200, kg=75)), "B")        # 2,67 W/kg
        self.assertEqual(ranking.category("run", athlete(pace=300)), "D")               # 5:00 /km
        self.assertEqual(ranking.category("run", athlete(pace=225)), "A")

    def test_describe_says_what_is_missing(self):
        d = ranking.describe("bike", athlete(ftp=250, kg=75))
        self.assertEqual((d["cat"], d["next"]["cat"]), ("C", "B"))
        self.assertEqual(d["next"]["gap"], 5)                                           # 3,4 W/kg × 75 kg = 255 W
        self.assertIsNone(ranking.describe("bike", athlete(ftp=400))["next"])
        self.assertIn("4:50", ranking.describe("run", athlete(pace=300))["next"]["need"])


class PopulationTest(unittest.TestCase):
    def setUp(self):
        from ergquest.play.segments import build
        self.seg = build(world())["graca"]

    def pop(self, cid):
        return ranking.population(world().g, self.seg.id, self.seg.path, "bike", cid)

    def test_population_is_fixed_sorted_and_faster_up_the_categories(self):
        c = self.pop("C")
        self.assertEqual(len(c), ranking.FIELD_N)
        self.assertEqual([r["t"] for r in c], sorted(r["t"] for r in c))
        ranking._CACHE.clear()
        self.assertEqual(c, self.pop("C"))                                              # sempre os mesmos
        lo, hi = ranking.band("bike", "C")
        self.assertTrue(all(lo <= r["wkg"] <= hi for r in c))
        med = {k: self.pop(k)[len(c) // 2]["t"] for k in ranking.ORDER}
        self.assertEqual(sorted(med.values(), reverse=True), [med[k] for k in ranking.ORDER])

    def test_table_puts_you_in_your_place(self):
        c = self.pop("C")
        mine = c[49]["t"] + 0.05                                                        # um pouco atrás do 50.º
        tb = ranking.table(world().g, self.seg.id, self.seg.path, "bike", "C", mine)
        self.assertEqual(tb["you"]["pos"], 51)
        self.assertEqual(tb["n"], ranking.FIELD_N + 1)
        self.assertEqual(len(tb["top"]), 10)
        you = [r for r in tb["around"] if r.get("you")]
        self.assertEqual(you[0]["pos"], 51)
        self.assertEqual([r["pos"] for r in tb["around"]], list(range(tb["around"][0]["pos"], tb["around"][0]["pos"] + len(tb["around"]))))
        fast = ranking.table(world().g, self.seg.id, self.seg.path, "bike", "C", c[0]["t"] - 1)
        self.assertTrue(fast["top"][0].get("you"))
        self.assertEqual(fast["around"], [])
        self.assertIn("categoria C", ranking.place_text(world().g, self.seg.id, self.seg.path, "bike", "C", mine))


class CategoryLogTest(unittest.TestCase):
    def test_promotion_message_when_the_threshold_goes_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = ranking.CategoryLog(Path(tmp) / "categorias.json")
            a = athlete(ftp=250, kg=75)
            self.assertEqual(log.check(a, 1000.0), [])                                  # a primeira vez só guarda
            a.ftp_w = 260                                                               # 3,47 W/kg: B
            msgs = log.check(a, 2000.0)
            self.assertEqual(len(msgs), 1)
            self.assertIn("categoria B de ciclismo", msgs[0])
            self.assertEqual(log.check(a, 3000.0), [])
            again = ranking.CategoryLog(Path(tmp) / "categorias.json")                 # fica gravado
            self.assertEqual(again.check(a, 4000.0), [])


class GameRankingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.g = Game(self.bench, Path(self.tmp.name), world=world())
        self.g._ensure_loop = lambda: None

    def tearDown(self):
        self.g.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_views_and_table(self):
        g = self.g
        v = {s["id"]: s for s in g.segments_view("bike")["segments"]}
        r = v["graca"]["ranking"]
        self.assertEqual(r["cat"], ranking.category("bike", g.athlete()))
        self.assertIsNone(r["place"])
        tb = g.ranking_table("graca", "A")
        self.assertEqual((tb["name"], tb["cat"]), (v["graca"]["name"], "A"))
        self.assertEqual(tb["cat_name"], "Categoria A")
        self.assertEqual([c["cat"] for c in tb["cats"]], list(ranking.ORDER))
        with self.assertRaises(ValueError):
            g.ranking_table("nao-existe")
        self.assertIn("bike", g.categories_view()["sports"])

    def test_saving_a_higher_ftp_announces_the_new_category(self):
        g = self.g
        a = g.athlete()
        g.save_athlete({"weight_kg": 75, "ftp_w": 200})                                # D
        out = g.save_athlete({"ftp_w": 260})                                             # B
        self.assertTrue(any("Subiste" in m and "B" in m for m in out["category_msgs"]), out["category_msgs"])
        self.assertEqual(g.save_athlete({"ftp_w": 262})["category_msgs"], [])
        del a


if __name__ == "__main__":
    unittest.main()
