"""A análise do treino no terreno: cada subida, contra o alvo, a vez anterior e a categoria."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

try:
    from .test_play import world
except ImportError:                                   # unittest discover (Windows)
    from test_play import world

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import analise
from ergquest.play.game import Game
from ergquest.training.athlete import Athlete

DAY0 = datetime(2025, 12, 22, 9, tzinfo=timezone.utc).timestamp()


class TrackerTest(unittest.TestCase):
    def test_each_repeat_of_a_climb(self):
        terrain = {"climbs": [{"key": "c", "name": "Calçada", "start": 0, "end": 500, "grade": 8.0, "target": 105}],
                   "warm": True, "laps": 2, "route": "r"}
        trk = analise.ClimbTracker(terrain)
        got, t = [], 0.0
        for lap in (1, 2, 3, 4):                      # aquecimento, 2 repetições e o regresso
            for step in range(0, 121):
                t += 1.0
                got += trk.update(lap, step * 5.0, t, 250.0, 150)
        self.assertEqual([e["lap"] for _, e in got], [1, 2])
        for _, e in got:
            self.assertAlmostEqual(e["t"], 100.0, delta=2.0)
            self.assertEqual((e["w"], e["hr"]), (250, 150))
        a = Athlete()
        m = analise.measure(got[0][1], terrain["climbs"][0], "bike", a)
        self.assertAlmostEqual(m["wkg"], 250 / a.weight_kg, places=2)
        self.assertEqual(m["pct"], round(250 / a.ftp_w * 100))

    def test_entering_half_way_does_not_count(self):
        trk = analise.ClimbTracker({"climbs": [{"key": "c", "start": 100, "end": 400}], "warm": False, "laps": 1})
        out = []
        for i in range(60):
            out += trk.update(1, 200.0 + 5 * i, float(i), 200.0, None)
        self.assertEqual(out, [])

    def test_stronger_or_not(self):
        base = {"t": 200.0, "hr": 160}
        self.assertIn("primeira vez", analise.verdict(base, None))
        self.assertIn("mais forte", analise.verdict({"t": 190.0, "hr": 160}, base))
        self.assertIn("mais lento", analise.verdict({"t": 215.0, "hr": 160}, base))
        self.assertIn("menos", analise.verdict({"t": 200.5, "hr": 152}, base))
        self.assertIn("igual", analise.verdict({"t": 200.5, "hr": 160}, base))


class GameClimbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.g = Game(self.bench, Path(self.tmp.name), world=world())
        self.g._ensure_loop = lambda: None
        self.day = [DAY0]
        self.g.wall = lambda: self.day[0]
        self.clock = 0.0

    def tearDown(self):
        self.g.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def session(self, rep, watts):
        g = self.g
        g.start(rep["place"], "teclado", 0.5, "bike", workout_id=rep["workout"], erg=False)
        g.virtual_w = watts
        for _ in range(8000):
            self.clock += 1.0
            g.tick(self.clock)
            if g.ride.course_lap > 3:
                break
        return g.stop(), g.last_result

    def test_hill_repeats_are_analysed_and_compared(self):
        g = self.g
        seg = next(s for s in g.segments.values() if s.sport == "bike" and s.kind == "subida"
                   and not s.locked(g.world, g.access("bike")) and s.length < 900)
        rep = g.repeats_create({"segment": seg.id, "sport": "bike", "n": 2, "pct": 105})
        _, first = self.session(rep, 260)
        self.assertEqual(len(first["climbs"]), 1)
        c = first["climbs"][0]
        self.assertEqual((c["name"], len(c["reps"]), c["prev"]), (seg.name, 2, None))
        self.assertIn("primeira vez", c["verdict"])
        self.assertTrue(1 <= c["pos"] <= c["of"])
        self.day[0] += 7 * 86400
        _, second = self.session(rep, 300)
        d = second["climbs"][0]
        self.assertIn("mais forte", d["verdict"])
        self.assertLess(d["avg"]["t"], c["avg"]["t"])
        self.assertLessEqual(d["pos"], c["pos"])
        view = g.climbs_view("bike")["climbs"]
        self.assertEqual((len(view), view[0]["n"]), (1, 2))
        self.assertGreater(view[0]["last"]["wkg"], view[0]["first"]["wkg"])
        self.assertEqual(g.stats_view()["climbs"]["bike"][0]["key"], seg.id)


if __name__ == "__main__":
    unittest.main()
