"""Treino ligado ao terreno: troços da rota, prémios de montanha e metas volantes, N× uma subida."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

try:
    from .test_play import world
except ImportError:                                   # unittest discover (Windows)
    from test_play import world

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import terreno
from ergquest.play.game import Game
from ergquest.play.segments import build
from ergquest.training.blocks import Workout

_SEGS = None


def segs():
    global _SEGS
    if _SEGS is None:
        _SEGS = build(world())
    return _SEGS


class SectionsTest(unittest.TestCase):
    def test_a_climb_is_a_climb_and_rowing_is_flat(self):
        g, s = world().g, segs()["graca"]
        secs = terreno.sections(g, s.path, "bike")
        self.assertTrue(any(x["kind"] == "subida" for x in secs))
        self.assertAlmostEqual(secs[0]["start"], 0.0)
        for a, b in zip(secs, secs[1:]):
            self.assertAlmostEqual(a["end"], b["start"])                  # sem buracos
        self.assertAlmostEqual(secs[-1]["end"], s.length, delta=30)
        self.assertEqual([x["kind"] for x in terreno.sections(g, s.path, "row")], ["plano"])

    def test_mountain_prize_on_the_climb(self):
        g, s = world().g, segs()["graca"]
        pts = terreno.points(g, s.path, "bike")
        pm = [p for p in pts if p["kind"] == "pm"]
        self.assertEqual(len(pm), 1)
        self.assertIn("Prémio de montanha", pm[0]["name"])
        self.assertGreater(pm[0]["gain"], 8)
        self.assertTrue(pm[0]["points"])
        self.assertEqual(terreno.points(g, s.path, "row"), [])                 # tão curto: nada

    def test_layout_workout_and_expected_block(self):
        secs = [{"kind": "plano", "start": 0, "end": 300, "length": 300},
                {"kind": "subida", "start": 300, "end": 800, "length": 500},
                {"kind": "descida", "start": 800, "end": 1000, "length": 200}]
        lay = terreno.terrain_layout(secs, 105, 75, 50)
        self.assertEqual([(round(x[0]), x[1]) for x in lay], [(300, 75), (500, 105), (200, 50)])
        w = terreno.terrain_workout("T", "bike", "rota-x", "X", 1000, lay, 2, warm=True, wid="terreno-x")
        self.assertEqual(w.id, "terreno-x")
        self.assertEqual(w.terrain["per_lap"], 3)
        self.assertEqual(Workout.from_dict(w.to_dict()).terrain, w.terrain)    # fica gravado com o treino
        T = w.terrain
        self.assertEqual(terreno.expected_block(T, 1, 650)[0], 0)              # a volta de aquecimento
        self.assertEqual(terreno.expected_block(T, 2, 10)[0], 1)               # 2.ª volta: o plano
        idx, into = terreno.expected_block(T, 2, 650)
        self.assertEqual((idx, round(into)), (2, 350))                         # a subida, 350 m dentro
        self.assertEqual(terreno.expected_block(T, 3, 900)[0], 6)              # 3.ª volta: a descida
        self.assertIsNone(terreno.expected_block(T, 4, 10))                    # acabou: o arrefecimento


class _GameBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.g = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.g._ensure_loop = lambda: None

    def tearDown(self):
        self.g.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()


class RepeatsTest(_GameBase):
    def test_n_times_a_climb_follows_the_road(self):
        g = self.g
        m = g.repeats_create({"segment": "graca", "n": 2, "pct": 110, "sport": "bike"})
        self.assertTrue(m["place"].startswith("rota:"))
        r = g.routes.get(m["route"])
        self.assertEqual((r.get("extra") or r).get("auto", r.get("auto")), "repeticoes")
        again = g.repeats_create({"segment": "graca", "n": 3, "pct": 105, "sport": "bike"})
        self.assertEqual(again["route"], m["route"])                           # a mesma rota, outra vez
        w = g.desk.library.get(again["workout"])
        self.assertEqual(w.terrain["laps"], 3)
        self.assertEqual(w.terrain["route"], m["route"])
        g.start(again["place"], mode="teclado", sport="bike", workout_id=again["workout"])
        seen, t = [], 0.0
        while t < 3600 and not g.training["finished"]:
            t += 0.5
            lt = g.desk.live
            g.virtual_w = 260 if lt and lt.last and (lt.last.target_pct or 0) > 80 else 150
            g.tick(t)
            if lt and (not seen or seen[-1][0] != lt.run.idx):
                seen.append((lt.run.idx, g.ride.course_view()["lap"], round(g.ride.course_view()["done_m"])))
        self.assertTrue(g.training["finished"], seen)
        per = w.terrain["per_lap"]
        for k in range(3):                                                     # cada subida começa no início da volta
            i = 1 + k * per
            hit = [s for s in seen if s[0] == i]
            self.assertTrue(hit, seen)
            self.assertEqual(hit[0][1], k + 2)
            self.assertLess(hit[0][2], 60)

    def test_coach_suggests_a_climb_for_a_key_session(self):
        rp = self.g.suggest_repeats("vo2", "bike", 60)
        self.assertIsNotNone(rp)
        self.assertGreaterEqual(rp["n"], 3)
        self.assertIn("×", rp["title"])
        self.assertIsNone(self.g.suggest_repeats("resistencia", "bike", 60))
        self.assertIsNone(self.g.suggest_repeats("vo2", "row", 60))


class TerrainWorkoutTest(_GameBase):
    def test_terrain_workout_on_a_route_and_points_in_the_view(self):
        g = self.g
        m = g.repeats_create({"segment": "graca", "n": 2, "pct": 110, "sport": "bike"})
        made = g.terrain_create({"route": m["route"], "climb": 108, "flat": 70, "down": 50, "laps": 2})
        self.assertEqual(made["workout"], "terreno-" + m["route"][:32])
        w = g.desk.library.get(made["workout"])
        self.assertTrue(any(b.lo == 108 for b in w.flat()))
        rv = {r["id"]: r for r in g.routes_view("bike")["routes"]}[m["route"]]
        self.assertTrue(any(p["kind"] == "pm" for p in rv["points"]))
        self.assertIn("ranking", rv)
        with self.assertRaises(ValueError):
            g.terrain_create({"route": "nao-existe"})

    def test_coach_today_can_be_on_the_street(self):
        g = self.g
        g.coach_save({"settings": {"started": "2025-01-06", "hours": 8}})
        v = g.coach_view(date.today())
        self.assertIn("days", v["week"])                                      # o plano decora-se sem erros
        del v


if __name__ == "__main__":
    unittest.main()
