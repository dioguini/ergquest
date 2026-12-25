"""Conquistas, missões do dia e da semana e objetivos por zona."""
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import conquistas as cq
from ergquest.play.game import Game

try:
    from .test_play import world
except ImportError:
    from test_play import world

NOW = datetime(2026, 12, 16, 18, 0).timestamp()          # uma quarta-feira


def item(sport="bike", km=10.0, start=NOW, **kw):
    return {"id": kw.pop("id", f"a{start}"), "sport": sport, "start": start, "duration_s": kw.pop("dur", 1800),
            "distance_km": km, "ascent_m": kw.pop("up", 100), "deliveries": kw.pop("deliv", 0),
            "dstars": kw.pop("dstars", []), "services": kw.pop("services", []), "pbs": kw.pop("pbs", 0),
            "zones": kw.pop("zones", {}), "brick": kw.pop("brick", None), "kind": "jogo", **kw}


class TallyTest(unittest.TestCase):
    def test_counts_everything(self):
        items = [item(deliv=3, dstars=[5, 4, 5], services=[["taxi", "done", 5], ["perseguicao", "done", 4],
                                                             ["salvamento", "failed", 1], ["recado", "done", 3]],
                      zones={"n-baixa": {"km": 3, "entregas": 2}}, pbs=2),
                 item("run", 5, NOW - 86400, up=50, zones={"n-centro": {"km": 5}}, brick={"group": "g1", "t2_s": 60}),
                 item("row", 4, NOW - 2 * 86400, dur=7200),
                 item("gym", 0, NOW - 3 * 86400)]
        bots = [{"result": {"winner": "eu"}, "level": "dificil"}, {"result": {"winner": "b1"}, "level": "igual"},
                {"result": {"winner": "eu"}, "level": "facil"}]
        aer = {"bike": {"best": {"vo2max": 51.2}}, "run": {"best": None}}
        v = cq.tally(items, bots, aer)
        self.assertEqual(v["entregas"], 3)
        self.assertEqual(v["cinco_estrelas"], 2)
        self.assertEqual((v["taxi"], v["ladroes"], v["vidas"], v["recados"]), (1, 1, 0, 1))
        self.assertEqual((v["km_bike"], v["km_run"], v["km_row"]), (10.0, 5.0, 4.0))
        self.assertEqual(v["subida"], 150)                                     # o remo não sobe
        self.assertEqual(v["longa"], 120)
        self.assertEqual((v["bots"], v["bots_dificil"]), (2, 1))
        self.assertEqual(v["recordes"], 2)
        self.assertEqual(v["bricks"], 1)
        self.assertEqual(v["ginasio"], 1)
        self.assertEqual(v["zonas"], 2)
        self.assertEqual(v["pulmao"], 51.2)

    def test_streak_of_weeks(self):
        start = datetime(2026, 11, 2, 9).timestamp()                          # uma segunda-feira
        items = []
        for w in (0, 1, 2, 4):                                                # a semana 3 falha
            for d in range(3):
                items.append(item(start=start + (w * 7 + d) * 86400))
        self.assertEqual(cq._streak(items), 3)
        self.assertEqual(cq._streak(items[:2]), 0)


class AchievementsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = NOW
        self.ach = cq.Achievements(Path(self.tmp.name) / "conquistas.json", clock=lambda: self.t)

    def tearDown(self):
        self.tmp.cleanup()

    def test_badges_once_per_tier(self):
        new = self.ach.new_badges({"entregas": 12, "km_bike": 1200})
        self.assertEqual(sorted((b["id"], b["tier"]) for b in new),
                         [("entregas", "bronze"), ("km_bike", "bronze"), ("km_bike", "prata")])
        self.assertEqual(sum(b["xp"] for b in new), 25 + 25 + 60)
        self.assertEqual(self.ach.new_badges({"entregas": 12, "km_bike": 1200}), [])
        self.ach.save()
        again = cq.Achievements(Path(self.tmp.name) / "conquistas.json")
        view = {b["id"]: b for b in again.badges_view({"entregas": 12, "km_bike": 1200})}
        self.assertEqual(view["km_bike"]["tier"], "prata")
        self.assertEqual(view["km_bike"]["next"], 5000)
        self.assertAlmostEqual(view["km_bike"]["frac"], 200 / 4000, places=3)
        self.assertIsNone(view["vidas"]["tier"])
        self.assertIn("12 entregas", view["entregas"]["what"])

    def test_missions_are_fixed_for_the_day_and_scale(self):
        a = self.ach.missions_view([], [], ["bike", "run"], {"bike": 1, "run": 1}, NOW)
        b = self.ach.missions_view([], [], ["bike", "run"], {"bike": 1, "run": 1}, NOW + 3600)
        self.assertEqual([m["id"] for m in a], [m["id"] for m in b])           # o mesmo dia, as mesmas
        self.assertEqual([m["scope"] for m in a], ["dia"] * 3 + ["semana"] * 3)
        tomorrow = self.ach.missions_view([], [], ["bike", "run"], {"bike": 1, "run": 1}, NOW + 86400)
        self.assertNotEqual([m["id"] for m in a[:3]], [m["id"] for m in tomorrow[:3]])
        self.assertEqual([m["id"] for m in a[3:]], [m["id"] for m in tomorrow[3:]])    # a semana é a mesma
        row_only = self.ach.missions_view([], [], ["row"], {"row": 1}, NOW)
        self.assertFalse(any(m["sport"] in ("bike", "run") for m in row_only))
        self.assertFalse(any("Sobe" in m["text"] for m in row_only))           # no rio não se sobe
        # o tamanho cresce com o nível
        m = cq.MISSION["d-km-bike"]
        self.assertLess(cq._amount(m, 1), cq._amount(m, 20))
        # dia e semana pedem coisas diferentes (sempre que há por onde escolher)
        for k in range(20):
            ms = self.ach.missions_view([], [], ["bike", "run", "row"], {}, NOW + k * 86400)
            day = {cq.MISSION[x["id"].split(":")[-1]].metric for x in ms[:3]}
            week = {cq.MISSION[x["id"].split(":")[-1]].metric for x in ms[3:]}
            self.assertFalse(day & week, (day, week))

    def test_missions_progress_and_claim(self):
        day = [m for m in self.ach.missions_view([], [], ["bike"], {"bike": 1}, NOW) if m["scope"] == "dia"]
        big = [item(km=200, up=5000, deliv=20, dstars=[5] * 20, dur=4 * 3600,
                    services=[["taxi", "done", 5], ["recado", "done", 5]] * 4, pbs=3,
                    zones={z: {"km": 1} for z in ("n-baixa", "n-centro", "n-norte", "n-este")})]
        bots = [{"result": {"winner": "eu"}, "start_at": NOW - 60}] * 5
        ms = self.ach.missions_view(big, bots, ["bike"], {"bike": 1}, NOW)
        self.assertTrue(all(m["done"] for m in ms if m["id"].split(":")[-1] not in ("s-raros", "s-desportos", "s-dias")), ms)
        got = self.ach.claim(ms)
        self.assertEqual(len(got), sum(1 for m in ms if m["done"]))
        self.assertEqual(self.ach.claim(self.ach.missions_view(big, bots, ["bike"], {"bike": 1}, NOW)), [])
        old = [item(km=200, start=NOW - 10 * 86400)]                           # fora da semana: não conta
        self.assertTrue(all(m["value"] == 0 for m in self.ach.missions_view(old, [], ["bike"], {"bike": 1}, NOW)
                            if "km" in m["id"]))
        self.assertTrue(day)

    def test_zones(self):
        items = [item(zones={"n-baixa": {"km": 20, "entregas": 6, "servicos": 4}}),
                 item(zones={"n-baixa": {"km": 6}, "r-baixa": {"km": 3, "entregas": 2}})]
        zs = {z["id"]: z for z in self.ach.zones_view(items, {"land": {"n-baixa"}, "row": set()})}
        self.assertTrue(zs["n-baixa"]["done"])
        self.assertTrue(zs["n-baixa"]["open"])
        self.assertFalse(zs["r-baixa"]["done"])
        self.assertEqual(zs["r-baixa"]["goals"][1]["value"], 3)
        self.assertEqual(len(zs), len(cq.metro.ZONES) + len(cq.metro.ROW_ZONES))
        new = self.ach.new_zones(list(zs.values()))
        self.assertEqual([z["id"] for z in new], ["n-baixa"])
        self.assertEqual(self.ach.new_zones(list(zs.values())), [])


class GameRewardsTest(unittest.TestCase):
    def test_ride_gives_zone_progress_and_mission_xp(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            g = Game(bench, Path(tmp), world=world(), open_all=True)
            g._ensure_loop = lambda: None
            try:
                g.start("Praça do Comércio", mode="teclado", sport="bike")
                g.virtual_w = 260
                t, said = 0.0, []
                while t < 1800:
                    t += 0.5
                    g.tick(t)
                    said += [m for m in g.ride.messages if m not in said] if hasattr(g.ride, "messages") else []
                    b = g.courier.board
                    if b.offers() and not b.active():
                        try:
                            g.accept(b.offers()[0].id)
                        except Exception:
                            pass
                xp_before = g.player.xp.get("bike", 0.0)
                res = g.stop()
                self.assertTrue(res["zones"])
                self.assertAlmostEqual(sum(z["km"] for z in res["zones"].values()), res["distance_km"], delta=0.3)
                self.assertGreaterEqual(sum(z["entregas"] for z in res["zones"].values()), len(res["deliveries"]))
                rw = res["rewards"]
                self.assertEqual(rw["xp"], sum(b["xp"] for b in rw["badges"]) + sum(m["xp"] for m in rw["missions"])
                                 + cq.ZONE_XP * len(rw["zones"]))
                self.assertGreaterEqual(g.player.xp.get("bike", 0.0), xp_before)
                v = g.achievements_view()
                self.assertEqual(len(v["missions"]), 6 + bool(v["events"]["today"]))   # nas datas especiais há mais uma
                self.assertEqual(sum(1 for m in v["missions"] if m["claimed"]), len(rw["missions"]))
                bz = next(z for z in v["zones"] if z["id"] in res["zones"])
                self.assertGreater(bz["goals"][1]["value"], 0)                 # os km desta volta contam
                # o resumo gravado tem as zonas: depois de reabrir conta na mesma
                items = g.activities.list()["items"]
                self.assertTrue(items[0]["zones"])
                self.assertEqual(cq.tally(items, [])["zonas"], len(res["zones"]))
            finally:
                g.close()
                bench.backend.close()
                bench.recorder.close()


if __name__ == "__main__":
    unittest.main()
