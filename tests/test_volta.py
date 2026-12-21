"""Volta a Lisboa: etapas contra o mesmo pelotão de bots, geral por tempo, camisolas e o Treinador."""
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

try:
    from .test_play import world
except ImportError:                                   # unittest discover (Windows)
    from test_play import world

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import volta
from ergquest.play.game import Game
from ergquest.training.athlete import Athlete

DAY0 = datetime(2025, 12, 22, 9, tzinfo=timezone.utc).timestamp()            # uma segunda-feira


class RidersTest(unittest.TestCase):
    def test_same_riders_for_the_same_tour(self):
        a = Athlete()
        r1, r2 = volta.make_riders("bike", a, "igual", 7), volta.make_riders("bike", a, "igual", 7)
        self.assertEqual(r1, r2)
        self.assertEqual(len(r1), len(volta.LINEUP))
        self.assertEqual(len({r["name"] for r in r1}), len(r1))
        climbers = [r for r in r1 if r["profile"] == "trepador"]
        rollers = [r for r in r1 if r["profile"] == "rolador"]
        self.assertLess(max(r["weight_kg"] for r in climbers), min(r["weight_kg"] for r in rollers))

    def test_day_form_has_good_and_bad_days(self):
        forms = [volta.day_form("volta-x", n, f"bot-{i}") for n in range(1, 30) for i in range(7)]
        self.assertTrue(all(0.89 <= f <= 1.06 for f, _ in forms))
        self.assertIn("dia mau", {w for _, w in forms})
        self.assertIn("dia bom", {w for _, w in forms})
        self.assertEqual(volta.day_form("volta-x", 3, "bot-2"), volta.day_form("volta-x", 3, "bot-2"))


class ToursTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tours = volta.Tours(Path(self.tmp.name) / "volta.json", clock=lambda: DAY0)
        self.riders = volta.make_riders("bike", Athlete(), "igual", 3)
        stages = [{"n": i + 1, "kind": k, "kind_name": volta.KINDS[k][0], "icon": volta.KINDS[k][1], "name": f"E{i + 1}",
                   "path": [], "length_m": 5000, "ascent_m": 50, "minutes": 10, "points": []}
                  for i, k in enumerate(("cri", "plana", "montanha"))]
        self.t = self.tours.create("bike", stages, self.riders, "igual", "alternada", date(2025, 12, 22), 3)

    def tearDown(self):
        self.tmp.cleanup()

    def times(self, base, me):
        out = {r["pid"]: base + 5 * i for i, r in enumerate(self.riders)}
        out[volta.ME] = me
        return out

    def test_stage_days_and_one_stage_per_day(self):
        d0 = date(2025, 12, 22)
        self.assertEqual(volta.Tours.next_stage(self.t, d0)[:2], (0, None))
        self.assertEqual(volta.Tours.dates(self.t, d0), {0: "2025-12-22", 1: "2025-12-24", 2: "2025-12-26"})
        self.tours.finish_stage("bike", 0, self.times(600, 590), {}, d0)
        i, why, when = volta.Tours.next_stage(self.t, d0)
        self.assertEqual((i, when), (1, date(2025, 12, 24)))                  # ritmo alternado: dia sim, dia não
        self.assertTrue(why)
        self.assertEqual(volta.Tours.next_stage(self.t, date(2025, 12, 24))[:2], (1, None))

    def test_general_by_time_with_bonuses_and_jerseys(self):
        d0 = date(2025, 12, 22)
        res = self.tours.finish_stage("bike", 0, self.times(600, 590), {}, d0)
        self.assertEqual(res["winner"], "Tu")
        self.assertEqual(res["rows"][0]["bonus"], 0)                          # no contrarrelógio não há bonificações
        res = self.tours.finish_stage("bike", 1, self.times(900, 930), {"bot-0": {"pts": 6, "bonus": 3}},
                                      date(2025, 12, 24))
        self.assertEqual(res["rows"][0]["bonus"], volta.FINISH_BONUS[0] + 3)
        st = volta.Tours.standings(self.t)
        gc = {r["pid"]: r for r in st["geral"]}
        first = self.riders[0]["pid"]
        self.assertEqual(gc[first]["t"], 600 + 900 - (volta.FINISH_BONUS[0] + 3))
        self.assertEqual(st["geral"][0]["place"], 1)
        self.assertEqual(st["pontos"][0]["pid"], first)
        lead = volta.Tours.leaders(self.t)
        self.assertEqual(lead["geral"], st["geral"][0]["pid"])
        times = self.times(1200, 1100)
        times[first] = None                                                   # não acabou: sai da geral
        self.tours.finish_stage("bike", 2, times, {volta.ME: {"kom": 10}}, date(2025, 12, 26))
        st = volta.Tours.standings(self.t)
        self.assertNotIn(first, [r["pid"] for r in st["geral"]])
        self.assertEqual(st["montanha"][0]["pid"], volta.ME)
        self.assertEqual(self.t["status"], "terminada")
        summary = self.tours.close_if_done("bike")
        self.assertIsNotNone(summary)
        self.assertIsNone(self.tours.get("bike"))
        self.assertEqual(self.tours.history[-1]["stages"], 3)
        again = volta.Tours(Path(self.tmp.name) / "volta.json")
        self.assertEqual(len(again.history), 1)


class LiveTest(unittest.TestCase):
    def test_gaps_groups_virtual_and_next_points(self):
        pts = [{"key": "mv1", "kind": "mv", "name": "⚡ Meta volante 1 (x)", "cat": None, "start": 300, "end": 500,
                "points": [6, 4, 2]},
               {"key": "pm1", "kind": "pm", "name": "⛰ Prémio de montanha 1", "cat": "3", "start": 800, "end": 900,
                "points": [4, 2, 1]}]
        live = volta.StageLive(pts, 1000)
        speed = {"a": 10.0, "b": 9.9, "eu": 8.0}
        for t in range(1, 71):
            for who, v in speed.items():
                live.update(who, min(1000.0, v * t), float(t))
        self.assertEqual(live.order(), ["a", "b", "eu"])
        self.assertAlmostEqual(live.gap("eu", "a"), 14.0, delta=0.5)          # aos 560 m: 70 s contra 56 s
        self.assertAlmostEqual(live.gap("a", "eu"), -14.0, delta=0.5)
        L = live.situation("eu", {"a": "Ana", "b": "Rui", "eu": "Tu"}, {"a": 100.0, "b": 90.0, "eu": 60.0})
        self.assertEqual((L["place"], L["of"], L["leader"]), (3, 3, "Ana"))
        self.assertEqual(L["gap_s"], 14)
        self.assertEqual((L["group"], L["ahead_s"], L["behind_s"]), ([], 13, None))
        self.assertEqual([r["group"] for r in L["order"]], [0, 0, 1])         # os dois da frente vão juntos
        # geral virtual: tempo que já trazia, mais o atraso de agora, menos a meta volante
        self.assertTrue(L["virtual"]["you"])
        self.assertEqual([p["kind"] for p in L["next"]], ["pm"])
        self.assertEqual((L["next"][0]["in_m"], L["next"][0]["first"]), (340, None))

    def test_climbers_attack_and_the_last_in_gc_break_away(self):
        a = Athlete()
        riders = volta.make_riders("bike", a, "igual", 11)
        tour = {"id": "volta-x", "sport": "bike", "riders": riders, "stages": []}
        climbs = [{"key": f"pm{i}", "kind": "pm", "start": 1000 * i, "end": 1000 * i + 600} for i in range(1, 9)]
        plans = volta.tactics(tour, 1, "montanha", climbs, 10000)
        for r in riders:
            labels = {x[3] for x in plans[r["pid"]] if x[3]}
            self.assertEqual(labels, {"atacou na subida!"} if r["profile"] == "trepador" else set())
        self.assertFalse(any(volta.tactics(tour, 1, "cri", climbs, 10000).values()))
        # depois de uma etapa, foge quem está mais atrás na geral (menos o sprinter)
        rows = [{"pid": r["pid"], "t": 600.0 + 10 * i, "bonus": 0, "kom": 0, "pts": 0} for i, r in enumerate(riders)]
        tour["stages"] = [{"result": {"rows": rows}}]
        plans = volta.tactics(tour, 2, "plana", [], 10000)
        away = [pid for pid, p in plans.items() if any(x[3] == "lançou uma fuga!" for x in p)]
        self.assertEqual(sorted(away), sorted([riders[6]["pid"], riders[5]["pid"]]))

    def test_one_jersey_each(self):
        tour = {"riders": volta.make_riders("bike", Athlete(), "igual", 1),
                "stages": [{"result": {"rows": [{"pid": "bot-0", "t": 500, "bonus": 0, "kom": 5, "pts": 20},
                                                {"pid": volta.ME, "t": 510, "bonus": 0, "kom": 3, "pts": 12}]}}]}
        self.assertEqual(volta.wearing(tour), {"bot-0": "geral", volta.ME: "pontos"})


class GameTourTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.g = Game(self.bench, Path(self.tmp.name), world=world())
        self.g._ensure_loop = lambda: None
        self.day = [DAY0]
        self.g.wall = lambda: self.day[0]

    def tearDown(self):
        self.g.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_create_coach_and_run_a_stage(self):
        g = self.g
        v = g.tour_create({"sport": "bike", "stages": 3, "level": "igual", "rhythm": "diaria", "seed": 5})
        T = v["tour"]
        self.assertEqual([s["kind"] for s in T["stages"]], ["cri", "plana", "montanha"])
        self.assertTrue(all(s["length_m"] > 500 for s in T["stages"]))
        self.assertEqual(T["stages"][0]["points"], [])                        # o contrarrelógio não tem metas
        self.assertTrue(T["next"]["available"])
        with self.assertRaises(ValueError):
            g.tour_create({"sport": "bike"})                                  # uma de cada vez
        # o Treinador põe as etapas no plano
        g.coach_save({"settings": {"started": "2025-12-15", "hours": 8}})
        days = {d["date"]: d for d in g.coach_view(date(2025, 12, 22))["week"]["days"]}
        self.assertEqual(days["2025-12-22"]["cat"], "prova")
        self.assertEqual(days["2025-12-22"]["tour"]["n"], 1)
        self.assertEqual(days["2025-12-24"]["tour"]["n"], 3)
        self.assertTrue(g.coach_today()["tour"], "bike")
        # a 1.ª etapa (contrarrelógio), em modo teclado
        g.tour_stage_start({"sport": "bike", "mode": "teclado", "seed": 3})
        ch = g.challenge
        self.assertEqual(ch.kind, "etapa")
        self.assertEqual(len(ch.bots), len(volta.LINEUP))
        g.virtual_w = 300
        t = 0.0
        seen = None
        while t < 2400 and not ch.stage_closed:
            t += 0.5
            g.tick(t)
            if ch.phase == "corrida" and not ch.stage_closed and t > 60:
                seen = g.state()["tour_live"]["live"]
        self.assertTrue(ch.stage_closed)
        self.assertEqual(seen["of"], len(volta.LINEUP) + 1)
        self.assertIn(True, [r["you"] for r in seen["order"]])
        pod = g.state()["podium"]
        self.assertEqual((pod["stage"], pod["final"]), (1, False))
        self.assertEqual([r["place"] for r in pod["rows"][:3]], [1, 2, 3])
        self.assertIn("geral", [j["key"] for j in pod["jerseys"]])
        g.stop()
        v = g.tour_view("bike")
        s1 = v["tour"]["stages"][0]
        self.assertTrue(s1["done"])
        self.assertEqual(len(s1["rows"]), len(volta.LINEUP) + 1)
        self.assertIsNotNone(s1["you"])
        self.assertEqual(len(v["tour"]["standings"]["geral"]), len(volta.LINEUP) + 1)
        self.assertFalse(v["tour"]["next"]["available"])                      # a próxima é amanhã
        with self.assertRaises(ValueError):
            g.tour_stage_start({"sport": "bike", "mode": "teclado"})
        self.day[0] += 86400
        self.assertTrue(g.tour_view("bike")["tour"]["next"]["available"])
        g.tour_abandon({"sport": "bike"})
        self.assertIsNone(g.tour_view("bike")["tour"])
        self.assertEqual(g.tour_view("bike")["history"][0]["status"], "abandonada")

    def test_rowing_tour_has_no_mountains(self):
        v = self.g.tour_create({"sport": "row", "stages": 3, "seed": 2})
        self.assertEqual([s["kind"] for s in v["tour"]["stages"]], ["cri", "plana", "fundo"])
        self.assertFalse(any(p["kind"] == "pm" for s in v["tour"]["stages"] for p in s["points"]))


if __name__ == "__main__":
    unittest.main()
