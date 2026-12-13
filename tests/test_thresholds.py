"""Limiares automáticos: curva de potência, estimativas, sugestões e testes no jogo."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.activities import Activities
from ergquest.play.game import Game
from ergquest.shared import fit
from ergquest.training import athlete as athlete_mod
from ergquest.training import thresholds as T
from ergquest.training.blocks import Block, Workout
from tests.test_play import world

DAY = 86400


def ride_fit(folder: Path, name: str, start: float, powers=None, hrs=None, speeds=None, sport="bike", side=None):
    n = len(powers or speeds)
    samples = []
    for i in range(n):
        samples.append(fit.Sample(start + i, power_w=powers[i] if powers else None,
                                  hr_bpm=hrs[i] if hrs else None,
                                  speed_mps=speeds[i] if speeds else None,
                                  distance_m=sum(speeds[:i]) if speeds else None, altitude_m=10.0))
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{name}.fit"
    fit.write_activity(p, sport, samples)
    if side is not None:
        p.with_suffix(".json").write_text(json.dumps({"sport": sport, "kind": "volta", "title": name, **side}),
                                          encoding="utf-8")
    return p


class SeriesTest(unittest.TestCase):
    def test_best_mean_does_not_cross_gaps(self):
        s = [100.0] * 10 + [None] + [300.0] * 5 + [200.0] * 10
        self.assertEqual(T.best_mean(s, 5), (300.0, 11))
        self.assertIsNone(T.best_mean([1.0, None, 1.0], 2))
        self.assertAlmostEqual(T.best_mean(s, 10)[0], 250.0)

    def test_per_second_fills_short_gaps(self):
        recs = [{"t": 0, "power": 100}, {"t": 1, "power": 110}, {"t": 4, "power": 120}, {"t": 20, "power": 130}]
        s = T.per_second(recs, "power")
        self.assertEqual(s[:5], [100.0, 110.0, 110.0, 110.0, 120.0])
        self.assertIsNone(s[10])
        self.assertEqual(s[-1], 130.0)


class EstimateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.acts = Activities(self.home / "atividades")
        self.now = time.time()
        self.thr = T.Thresholds(self.acts, self.home / "limiares.json", clock=lambda: self.now)
        self.ath = athlete_mod.Athlete(ftp_w=250, row_ftp_w=200, run_pace_s_km=300, lthr=160, weight_kg=70)

    def tearDown(self):
        self.tmp.cleanup()

    def est(self):
        items = self.acts.list()["items"]
        return self.thr.estimate(items, self.ath)

    def test_ftp_from_twenty_minutes_and_only_measured(self):
        p = [150.0] * 600 + [300.0] * 1200 + [150.0] * 300
        hr = [130] * 600 + [170] * 1200 + [140] * 300
        ride_fit(self.acts.folder, "2026-12-01_100000_volta", self.now - 5 * DAY, p, hr, side={"measured": True})
        ride_fit(self.acts.folder, "2026-12-02_100000_teclado", self.now - 4 * DAY, [500.0] * 1500, side={"measured": False})
        ride_fit(self.acts.folder, "2026-12-03_100000_antiga", self.now - 3 * DAY, [450.0] * 1500, side={})
        ride_fit(self.acts.folder, "2026-01-01_100000_velha", self.now - 200 * DAY, [400.0] * 1500, side={"measured": True})
        got = self.est()
        e = got["estimates"]["ftp_w"]
        self.assertEqual(e["value"], 285)
        self.assertIn("20 min", e["source"])
        self.assertEqual(got["curve"]["bike"][1200]["v"], 300.0)
        self.assertAlmostEqual(got["estimates"]["lthr"]["value"], round(0.95 * 170))
        sug = {s["key"]: s for s in self.thr.suggestions(got["estimates"], self.ath)}
        self.assertEqual(sug["ftp_w"]["value"], 285)
        self.assertIn("250 W → 285 W", sug["ftp_w"]["text"])
        self.assertNotIn("lthr", sug)                       # 162 é a 1 % de 160: não vale a pena
        # ignorar: só volta com um esforço melhor
        self.thr.dismiss("ftp_w", 285)
        self.assertNotIn("ftp_w", {s["key"] for s in self.thr.suggestions(self.est()["estimates"], self.ath)})
        ride_fit(self.acts.folder, "2026-12-05_100000_melhor", self.now - DAY, [320.0] * 1300, side={"measured": True})
        sug = {s["key"]: s for s in self.thr.suggestions(self.est()["estimates"], self.ath)}
        self.assertEqual(sug["ftp_w"]["value"], 304)

    def test_external_fit_counts_and_no_suggestion_down(self):
        ride_fit(self.acts.folder, "relogio", self.now - 2 * DAY, [200.0] * 1300)          # sem resumo: .fit de fora
        got = self.est()
        self.assertEqual(got["estimates"]["ftp_w"]["value"], 190)
        self.assertEqual(self.thr.suggestions(got["estimates"], self.ath), [])           # não se sugere descer

    def test_rowing_and_running(self):
        ride_fit(self.acts.folder, "remo", self.now - 2 * DAY, [230.0] * 1300, sport="row", side={"measured": True})
        ride_fit(self.acts.folder, "corrida", self.now - DAY, speeds=[3.6] * 1900, hrs=[172] * 1900, sport="run",
                 side={"measured": True})
        got = self.est()["estimates"]
        self.assertEqual(got["row_ftp_w"]["value"], round(0.95 * 230))
        self.assertAlmostEqual(got["run_pace_s_km"]["value"], round(1000 / 3.6), delta=2)
        self.assertEqual(got["lthr"]["value"], 172)
        keys = {s["key"] for s in self.thr.suggestions(got, self.ath)}
        self.assertEqual(keys, {"row_ftp_w", "run_pace_s_km", "lthr"})


class TestsTest(unittest.TestCase):
    def samples(self, powers=None, speeds=None, hrs=None):
        n = len(powers or speeds)
        return [fit.Sample(1000.0 + i, power_w=powers[i] if powers else None, hr_bpm=hrs[i] if hrs else None,
                           speed_mps=speeds[i] if speeds else None, grade_pct=0.0) for i in range(n)]

    def test_workouts_are_valid(self):
        for tid, (sport, name, _) in T.TESTS.items():
            w = T.test_workout(tid)
            w.validate()
            self.assertEqual((w.id, w.sport, w.name), (tid, sport, name))
        ramp = T.test_workout("teste-rampa-bike")
        self.assertEqual(ramp.mode, "erg")
        self.assertGreaterEqual(max(b.lo for b in ramp.flat() if b.lo), 160)
        free = [b for b in T.test_workout("teste-20-bike").flat() if b.lo is None]
        self.assertEqual(sum(b.dur for b in free), 1200)

    def test_evaluate(self):
        steps = [100.0 + 20 * (k // 60) for k in range(15 * 60)]          # rampa: 15 degraus de 1 min
        r = T.evaluate_test("teste-rampa-bike", self.samples(steps))
        self.assertEqual(r["values"]["ftp_w"], round(0.75 * 380))
        self.assertIsNone(T.evaluate_test("teste-rampa-bike", self.samples([200.0] * 120)))
        r = T.evaluate_test("teste-20-bike", self.samples([150.0] * 900 + [280.0] * 1200, hrs=[120] * 900 + [168] * 1200))
        self.assertEqual(r["values"], {"ftp_w": 266, "lthr": round(0.95 * 168)})
        r = T.evaluate_test("teste-20-row", self.samples([210.0] * 1300))
        self.assertEqual(r["values"], {"row_ftp_w": 200})
        r = T.evaluate_test("teste-30-run", self.samples(speeds=[3.5] * 1900, hrs=[160] * 600 + [175] * 1300))
        self.assertEqual(r["values"]["run_pace_s_km"], 286)
        self.assertEqual(r["values"]["lthr"], 175)


class GameThresholdsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.game.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_ramp_test_in_game_then_apply(self):
        g = self.game
        r = g.thresholds_test({"id": "teste-rampa-bike"})
        self.assertEqual((r["workout"], r["sport"], r["erg"]), ("teste-rampa-bike", "bike", True))
        g.start("Cais do Sodré", "teclado", 0.5, "bike", workout_id=r["workout"])
        t = 0.0
        for k in range(4 * 60 * 14):                       # 14 minutos: a potência sobe 20 W por minuto
            g.virtual_w = 100 + 20 * (k // 240)
            t += 0.25
            g.tick(t)
        res = g.stop()
        self.assertEqual(res["test"]["test"], "teste-rampa-bike")
        ftp = res["test"]["values"]["ftp_w"]
        self.assertGreater(ftp, 230)
        self.assertFalse(res["measured"])                  # teclado
        v = g.thresholds_view()
        sug = {s["key"]: s for s in v["suggestions"]}
        self.assertEqual(sug["ftp_w"]["from"], "teste")
        self.assertEqual(sug["ftp_w"]["value"], ftp)
        v = g.thresholds_apply({"key": "ftp_w", "value": ftp})
        self.assertEqual(g.athlete().ftp_w, ftp)
        self.assertNotIn("ftp_w", {s["key"] for s in v["suggestions"]})
        g.thresholds_apply({"key": "run_pace_s_km", "value": 281})
        self.assertEqual(g.athlete().run_pace_s_km, 281)
        with self.assertRaises(ValueError):
            g.thresholds_apply({"key": "peso", "value": 1})
        # a volta no modo teclado não conta para as estimativas
        self.assertNotIn("ftp_w", g.thresholds_view()["estimates"])

    def test_free_blocks_run_in_the_world(self):
        g = self.game
        w = Workout("Livre", "bike", "manual", [Block("active", dur=120, lo=None, cue="no máximo"), Block("cooldown", dur=60, lo=50)])
        g.desk.library.save(w)
        g.start("Cais do Sodré", "teclado", 0.5, "bike", workout_id=w.id)
        t = 0.0
        for _ in range(4 * 200):
            t += 0.25
            g.tick(t)
        st = g.state()
        self.assertTrue(st["training"]["finished"])
        g.stop()


if __name__ == "__main__":
    unittest.main()
