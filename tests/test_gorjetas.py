"""Gorjetas, avaliação do estafeta e datas especiais (XP a dobrar ou a triplicar)."""
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import eventos as ev
from ergquest.play import gorjetas as gj
from ergquest.play.game import Game

try:
    from .test_play import world
except ImportError:
    from test_play import world


class Always(random.Random):
    def random(self):
        return 0.0


class Never(random.Random):
    def random(self):
        return 0.999


class EventsTest(unittest.TestCase):
    def test_easter_and_holidays(self):
        self.assertEqual(ev.easter(2024), date(2024, 3, 31))
        self.assertEqual(ev.easter(2026), date(2026, 4, 5))
        self.assertEqual(ev.easter(2027), date(2027, 3, 28))
        pt = ev.holidays("PT", 2026)
        self.assertEqual(len(pt), 13)
        self.assertEqual(pt[date(2026, 4, 3)], "Sexta-feira Santa")
        self.assertEqual(pt[date(2026, 6, 4)], "Corpo de Deus")
        self.assertEqual(pt[date(2026, 4, 25)], "Dia da Liberdade")
        us = ev.holidays("US", 2026)
        self.assertEqual(us[date(2026, 11, 26)], "Thanksgiving")
        self.assertEqual(us[date(2026, 5, 25)], "Memorial Day")
        gb = ev.holidays("GB", 2026)
        self.assertEqual(gb[date(2026, 4, 6)], "Easter Monday")
        self.assertEqual(gb[date(2026, 8, 31)], "Summer bank holiday")

    def test_multipliers(self):
        for d in (date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 31), date(2027, 1, 1)):
            e = ev.event_on(d)
            self.assertEqual((e.kind, e.xp_mult, e.tip_mult), ("festa", 3, 2), d)
        e = ev.event_on(date(2026, 4, 25))
        self.assertEqual((e.kind, e.xp_mult, e.tip_mult, e.name), ("feriado", 2, 2, "Dia da Liberdade"))
        self.assertEqual(ev.event_on(date(2026, 10, 31)).name, "Halloween")
        self.assertEqual(ev.event_on(date(2026, 4, 5)).name, "Páscoa")
        self.assertEqual(ev.event_on(date(2026, 2, 17)).name, "Carnaval")
        self.assertEqual(ev.event_on(date(2026, 6, 13)).name, "Santo António (Lisboa)")
        self.assertIsNone(ev.event_on(date(2026, 6, 13), "US") if not ev._surprise(date(2026, 6, 13)) else None)
        self.assertEqual(ev.event_on(date(2026, 11, 26), "US").name, "Thanksgiving")
        # dias-surpresa: alguns por ano, sempre os mesmos
        year = [date(2027, 1, 1) + timedelta(days=k) for k in range(365)]
        surprises = [d for d in year if (e := ev.event_on(d)) is not None and e.kind == "surpresa"]
        self.assertTrue(5 <= len(surprises) <= 30, len(surprises))
        self.assertEqual(surprises, [d for d in year if (e := ev.event_on(d)) is not None and e.kind == "surpresa"])
        up = ev.upcoming(date(2026, 12, 19), "PT", 4)
        self.assertEqual([e.name for e in up], ["Consoada", "Natal", "Passagem de Ano", "Ano Novo"])


class TipsTest(unittest.TestCase):
    def test_only_high_ratings_and_only_some_kinds(self):
        self.assertEqual(gj.tip_chance(4.69, 5.0), 0.0)
        self.assertAlmostEqual(gj.tip_chance(4.7, 4.5), 0.35)
        self.assertAlmostEqual(gj.tip_chance(5.0, 4.5), 0.65)
        self.assertAlmostEqual(gj.tip_chance(5.0, 4.95), 0.75)
        for kind in ("parcel", "express", "chase", "ferry", "perseguicao", "salvamento"):
            self.assertIsNone(gj.maybe_tip(Always(), kind, 5.0, 5.0), kind)
        self.assertIsNotNone(gj.maybe_tip(Always(), "tour", 4.8, 4.8))      # passageiros no remo
        self.assertIsNone(gj.maybe_tip(Always(), "food", 4.6, 5.0))
        self.assertIsNone(gj.maybe_tip(Never(), "food", 5.0, 5.0))       # nem sempre
        t = gj.maybe_tip(Always(), "taxi", 5.0, 4.8, km=4.0)
        self.assertEqual(t["xp"], round((10 + 6) * 1.3))
        self.assertEqual(gj.maybe_tip(Always(), "taxi", 5.0, 4.8, km=4.0, mult=2)["xp"], t["xp"] * 2)
        self.assertLessEqual(gj.tip_xp("taxi", 5.0, km=50), gj.MAX_XP)
        rng = random.Random(3)
        n = sum(1 for _ in range(2000) if gj.maybe_tip(rng, "food", 4.85, 4.8))
        self.assertAlmostEqual(n / 2000, 0.5, delta=0.05)

    def test_courier_rating_is_last_100(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = gj.Ratings(Path(tmp) / "avaliacoes.json")
            self.assertIsNone(r.average())
            for _ in range(100):
                r.add("food", 3.0)
            for _ in range(100):
                r.add("taxi", 5.0, {"xp": 12})
            r.save()
            r2 = gj.Ratings(Path(tmp) / "avaliacoes.json")
            self.assertEqual(r2.average(), 5.0)                               # só as últimas 100
            v = r2.view()
            self.assertEqual((v["tips_n"], v["tips_xp"], v["count"], v["tip_rate"]), (100, 1200, 200, 1.0))


class GameTipsTest(unittest.TestCase):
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

    def ride(self, when, seconds=900, rng=None):
        g = self.g
        g.wall = lambda: when
        g.start("Praça do Comércio", mode="teclado", sport="bike")
        if rng is not None:
            g._tip_rng = rng
        g.virtual_w = 250
        t = 0.0
        while t < seconds:
            t += 0.5
            g.tick(t)
        return g

    def test_christmas_triples_xp_and_doubles_tips(self):
        xmas = datetime(2026, 12, 25, 10).timestamp()
        g = self.ride(xmas, 300, Always())
        # entregas e serviços fingidos: comida 5,0, encomenda 5,0 (sem gorjeta), táxi 4,9, recado 4,5
        g.courier.done.append({"kind": "food", "state": "done", "leg_km": 2.0, "detail": {"rating": 5.0}, "stars": 5})
        g.courier.done.append({"kind": "parcel", "state": "done", "leg_km": 2.0, "detail": {"rating": 5.0}, "stars": 5})
        g.quests.done.append({"kind": "taxi", "state": "done", "km": 3.0, "detail": {"rating": 4.9}, "stars": 5})
        g.quests.done.append({"kind": "recado", "state": "done", "km": 1.0, "detail": {"rating": 4.5}, "stars": 4})
        g._rate_jobs(g.ride)
        self.assertEqual([t["kind"] for t in g._tips], ["food", "taxi"])
        self.assertEqual(g._tips[0]["xp"], gj.tip_xp("food", 5.0, 2.0, 2))
        self.assertEqual(len(g.ratings.items), 4)
        st = g.state()
        self.assertEqual(st["event"]["name"], "Natal")
        self.assertIsNotNone(st["courier_rating"]["average"])
        xp0 = g.player.xp.get("bike", 0.0)
        res = g.stop()
        self.assertEqual(res["event"]["xp_mult"], 3)
        self.assertGreater(res["xp"], 0)
        self.assertEqual(res["xp_event"], res["xp"] * 2 // 3)                # a parte a mais: 2 de cada 3
        self.assertEqual(res["tips"]["n"], 2)
        tips_xp = res["tips"]["xp"]
        rw = res["rewards"]["xp"]
        self.assertEqual(res["rewards"]["mult"], 3)
        self.assertAlmostEqual(g.player.xp.get("bike", 0.0) - xp0, res["xp"] + tips_xp + rw, delta=1)
        v = g.achievements_view()
        evm = [m for m in v["missions"] if m["scope"] == "evento"]
        self.assertEqual(len(evm), 1)
        self.assertIn("Natal", evm[0]["text"])
        self.assertEqual(v["events"]["today"]["name"], "Natal")

    def test_ordinary_day_no_multiplier_and_rare_tips(self):
        day = datetime(2026, 12, 16, 10).timestamp()                          # uma quarta-feira qualquer
        self.assertIsNone(ev.event_on(date(2026, 12, 16)))
        g = self.ride(day, 200, Never())
        g.courier.done.append({"kind": "food", "state": "done", "leg_km": 2.0, "detail": {"rating": 5.0}, "stars": 5})
        g._rate_jobs(g.ride)
        self.assertEqual(g._tips, [])                                          # 5,0 mas sem sorte
        res = g.stop()
        self.assertIsNone(res["event"])
        self.assertEqual(res["xp_event"], 0)
        self.assertEqual(res["tips"]["n"], 0)
        self.assertIsNone(g.state()["event"])

    def test_real_ride_rates_deliveries(self):
        day = datetime(2026, 12, 16, 10).timestamp()
        g = self.g
        g.wall = lambda: day
        g.start("Praça do Comércio", mode="teclado", sport="bike")
        g._tip_rng = Always()
        g.virtual_w = 320
        t = 0.0
        while t < 1800:
            t += 0.5
            g.tick(t)
            b = g.courier.board
            if b.offers() and not b.active():
                try:
                    g.accept(b.offers()[0].id)
                except Exception:
                    pass
        res = g.stop()
        self.assertTrue(res["deliveries"])
        self.assertEqual(len(g.ratings.items), len(res["deliveries"]) + sum(1 for q in res["quests"] if q["state"] == "done"
                                                                               and (q.get("detail") or {}).get("rating")))
        food = [d for d in res["deliveries"] if d["kind"] == "food" and d["detail"]["rating"] >= 4.7]
        self.assertEqual(res["tips"]["n"], len(food) + sum(1 for q in res["quests"] if q["kind"] in ("taxi", "recado")
                                                           and q["state"] == "done" and q["detail"]["rating"] >= 4.7))


if __name__ == "__main__":
    unittest.main()
