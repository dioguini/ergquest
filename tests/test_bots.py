"""Desafios contra bots: crit, sprint, entrega, táxi, recado, apanhar o ladrão e salvar uma vida."""
import tempfile
import unittest
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import bots as bt
from ergquest.play.game import Game

try:
    from .test_play import world
except ImportError:
    from test_play import world


class BotsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.game._ensure_loop = lambda: None
        self.t = 0.0

    def tearDown(self):
        self.game.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def play(self, spec, watts, limit=2 * 3600, until_done=True):
        g = self.game
        g.bots_create({"mode": "teclado", "seed": 1, **spec})
        g.virtual_w = watts
        if spec.get("sport") == "run":
            self.bench.treadmill_action("speed", watts)
        ch = g.challenge
        while self.t < limit:
            self.t += 0.5
            g.tick(self.t)
            if ch.duel.status == "terminado" and (not until_done or ch.phase in ("acabou", "fora")):
                break
        return ch

    def finish(self):
        res = self.game.stop()
        return res, self.game.bot_history.items[-1]


class BotsTest(BotsCase):
    def test_countdown_freezes(self):
        g = self.game
        g.bots_create({"kind": "sprint", "sport": "bike", "place": "Cais do Sodré", "bots": 2, "mode": "teclado"})
        g.virtual_w = 300
        for t in (0.0, 2.0, 5.0, 9.0):
            g.tick(t)
            self.assertEqual(g.ride.distance_m, 0.0)
        self.assertEqual(g.challenge.duel.status, "agendado")
        for k in range(1, 30):
            g.tick(9.0 + k)
        self.assertEqual(g.challenge.duel.status, "a_decorrer")
        self.assertGreater(g.ride.distance_m, 10)
        g.stop()

    def test_sprint_strong_wins(self):
        ch = self.play({"kind": "sprint", "sport": "bike", "place": "Cais do Sodré", "bots": 2, "level": "facil"}, 400)
        res, hist = self.finish()
        self.assertEqual(ch.duel.c["result"]["winner"], "eu", ch.duel.c["result"])
        self.assertEqual(hist["result"]["ranking"][0]["pid"], "eu")
        self.assertGreater(hist["xp_got"], 0)
        self.assertEqual(res["challenge"]["won"], True)

    def test_sprint_weak_loses_and_time_is_kept(self):
        ch = self.play({"kind": "sprint", "sport": "bike", "place": "Cais do Sodré", "bots": 1, "level": "dificil"}, 120)
        r = ch.duel.c["result"]
        self.assertTrue(r["winner"].startswith("bot-"))
        mine = next(x for x in r["ranking"] if x["pid"] == "eu")
        self.assertTrue(mine["late"])                         # acabou a rota depois: o tempo fica
        self.finish()

    def test_crit_against_bots(self):
        ch = self.play({"kind": "crit", "sport": "bike", "venue": "cc-alcantara", "laps": 2, "bots": 3}, 380)
        r = ch.duel.c["result"]
        self.assertEqual(len(r["ranking"]), 4)
        self.assertEqual(r["winner"], "eu")
        self.finish()

    def test_delivery_parallel(self):
        ch = self.play({"kind": "entrega", "sport": "bike", "place": "Cais do Sodré", "bots": 2, "level": "facil"}, 380)
        r = ch.duel.c["result"]
        self.assertIn(r["winner"], [p["id"] for p in ch.duel.c["people"]])
        self.assertIsNotNone(ch.rating)
        self.finish()

    def test_taxi_and_errand(self):
        for kind in ("taxi", "recado"):
            ch = self.play({"kind": kind, "sport": "bike", "place": "Estrela", "bots": 1, "level": "facil"}, 380)
            self.assertEqual(ch.duel.status, "terminado")
            self.assertTrue(ch.config["title"])
            res, hist = self.finish()
            self.assertEqual(hist["kind"], kind)
            self.assertEqual(res["quests"][0]["kind"], bt.QUEST_OF[kind])

    def test_thief_bot_catches_first(self):
        ch = self.play({"kind": "ladrao", "sport": "bike", "place": "Estrela", "bots": 3, "level": "dificil"}, 150)
        r = ch.duel.c["result"]
        self.assertTrue(r["winner"].startswith("bot-"), r)
        res, _ = self.finish()
        self.assertEqual(res["abandoned"], 0)                  # perder para um bot não é abandonar

    def test_thief_player_catches(self):
        ch = self.play({"kind": "ladrao", "sport": "bike", "place": "Estrela", "bots": 1, "level": "facil"}, 420)
        self.assertEqual(ch.duel.c["result"]["winner"], "eu", ch.duel.c["result"])
        self.finish()

    def test_rescue_rowing(self):
        ch = self.play({"kind": "salvamento", "sport": "row", "place": "Cais do Sodré (doca)", "bots": 1,
                        "level": "facil"}, 360)
        self.assertEqual(ch.duel.c["result"]["winner"], "eu", ch.duel.c["result"])
        res, _ = self.finish()
        self.assertEqual(res["quests"][0]["state"], "done")

    def test_quit_gives_win_to_bot(self):
        g = self.game
        g.bots_create({"kind": "sprint", "sport": "bike", "place": "Cais do Sodré", "bots": 2, "mode": "teclado"})
        for k in range(40):
            g.tick(float(k))
        g.stop()
        it = g.bot_history.items[-1]
        self.assertTrue(it["result"]["winner"].startswith("bot-"))
        self.assertEqual(it["result"]["reason"], "desististe")

    def test_daily_xp_cap(self):
        h = bt.BotHistory(Path(self.tmp.name) / "x.json")
        self.assertEqual(h.grant(120, "2026-01-01"), 120)
        self.assertEqual(h.grant(120, "2026-01-01"), 80)
        self.assertEqual(h.grant(50, "2026-01-01"), 0)
        self.assertEqual(h.grant(50, "2026-01-02"), 50)

    def test_options(self):
        o = self.game.bots_options("row")
        self.assertEqual([k["id"] for k in o["kinds"]], ["sprint", "entrega", "taxi", "salvamento"])
        o = self.game.bots_options("run")
        self.assertIn("ladrao", [k["id"] for k in o["kinds"]])



class AerobicTest(unittest.TestCase):
    def samples(self, n, **kw):
        from ergquest.shared.fit import Sample
        return [Sample(float(i), **kw) for i in range(n)]

    def test_bike_formula(self):
        from ergquest.training.aerobia import estimate
        e = estimate("bike", self.samples(320, power_w=300.0), 75.0, threshold=250.0)
        self.assertAlmostEqual(e["vo2max"], 16.6 + 8.87 * 4.0, places=1)
        self.assertTrue(e["maximal"])
        self.assertEqual(e["window_s"], 300)

    def test_short_effort_is_corrected_down(self):
        from ergquest.training.aerobia import estimate
        e = estimate("bike", self.samples(200, power_w=300.0), 75.0, threshold=250.0)
        self.assertLess(e["value"], 300)
        self.assertIsNone(estimate("bike", self.samples(100, power_w=300.0), 75.0))

    def test_submaximal_and_run_row(self):
        from ergquest.training.aerobia import estimate
        e = estimate("bike", self.samples(300, power_w=200.0), 75.0, threshold=250.0)
        self.assertFalse(e["maximal"])
        r = estimate("run", self.samples(300, speed_mps=4.5, grade_pct=0.0), 70.0, threshold=4.0)
        self.assertAlmostEqual(r["vo2max"], 3.5 + 0.2 * 270, places=1)
        w = estimate("row", self.samples(300, power_w=300.0), 80.0, threshold=260.0)
        self.assertGreater(w["vo2max"], 50)

    def test_store_trend_only_counts_real(self):
        from ergquest.training.aerobia import AerobicStore
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        st = AerobicStore(Path(tmp.name) / "aerobia.json")
        st.add({"sport": "bike", "vo2max": 50.0, "maximal": True, "band": "muito boa"}, "perseguicao", True, at=1)
        st.add({"sport": "bike", "vo2max": 70.0, "maximal": True, "band": "excelente"}, "perseguicao", False, at=2)
        v = AerobicStore(Path(tmp.name) / "aerobia.json").view()["bike"]
        self.assertEqual(v["best"]["vo2max"], 50.0)            # a de teclado não conta
        self.assertEqual(v["last"]["vo2max"], 70.0)
        self.assertEqual(len(v["trend"]), 1)


class StatsTest(BotsCase):
    def test_stats_after_rides(self):
        self.play({"kind": "sprint", "sport": "bike", "place": "Cais do Sodré", "bots": 1, "level": "facil"}, 400)
        self.finish()
        st = self.game.stats_view()
        b = st["sports"]["bike"]
        self.assertEqual(b["all"]["count"], 1)
        self.assertGreater(b["d7"]["km"], 0)
        self.assertEqual(len(b["weeks"]), 12)
        self.assertGreater(b["weeks"][-1]["km"], 0)
        self.assertEqual(st["bots"]["total"], 1)
        self.assertEqual(st["bots"]["wins"], 1)
        self.assertIn("robustness", st["gym"])
        acts = self.game.activities.list()["items"]
        self.assertEqual(acts[0]["kind"], "desafio")


if __name__ == "__main__":
    unittest.main()
