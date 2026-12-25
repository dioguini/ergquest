"""Pedidos que seguem o atleta, o raio, o resumo com altimetria e as surpresas da rua."""
import json
import math
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.game import Game
from ergquest.play.pedidos import SEE_M, xp_estimate
from ergquest.play.server import serve
from ergquest.play.world import World

_W = None


def world():
    global _W
    _W = _W or World()
    return _W


class PedidosTest(unittest.TestCase):
    def game(self, sport="bike", place="Praça do Comércio", open_all=True):
        tmp = tempfile.TemporaryDirectory()
        bench = Bench(lambda log: SimBackend(log, period=3600), tmp.name, home=tmp.name)
        g = Game(bench, Path(tmp.name), world=world(), open_all=open_all)
        g._ensure_loop = lambda: None
        self.addCleanup(tmp.cleanup)
        self.addCleanup(bench.recorder.close)
        self.addCleanup(bench.backend.close)
        self.addCleanup(g.close)
        g.start(place, mode="teclado", sport=sport)
        g.t = 0.0
        return g

    @staticmethod
    def run_for(g, seconds, until=lambda: False):
        end = g.t + seconds
        while g.t < end and not until():
            g.t += 0.25
            g.tick(g.t)

    def test_offers_follow_the_athlete(self):
        g = self.game()
        g.virtual_w = 260
        self.run_for(g, 1)
        c = g.courier
        first = {o.id for o in c.board.offers()}
        self.assertEqual(len(first), 5)
        g.go_to("Belém")
        self.run_for(g, 700)
        now = c.board.offers()
        self.assertGreater(g.ride.distance_m, 3000)
        self.assertNotEqual({o.id for o in now}, first)
        self.assertGreaterEqual(len(now), 2)
        x, y, _, _ = g.ride.position()
        for o in now:                                         # todas dentro do raio de onde ele está agora
            p = c.jobs[o.id].pickup
            self.assertLess(math.dist((p.x, p.y), (x, y)), c.radius_m + 250)
        self.assertEqual(set(c.jobs), {o.id for o in c.board.orders.values()})

    def test_offers_that_still_serve_stay(self):
        g = self.game()
        c = g.courier
        self.run_for(g, 1)
        x, y, _, _ = g.ride.position()
        ids = {o.id for o in c.board.offers()}
        c.update(x + 50, y + 50, g.ride.nav.junction_ahead)
        self.assertEqual({o.id for o in c.board.offers()}, ids)
        far = c.update(x - 9000, y + 6000, g.ride.nav.junction_ahead, keep={min(ids)})
        self.assertIn(min(ids), {o.id for o in c.board.offers()})        # a que está aberta no ecrã não foge
        self.assertEqual({o.id for o in c.board.offers()} & ids, {min(ids)})
        self.assertIsInstance(far, list)

    def test_the_radius_reaches_further_and_stays_chosen(self):
        g = self.game()
        self.run_for(g, 1)
        x, y, _, _ = g.ride.position()
        near = {s[0].id for s in g.courier.sources_near(x, y)}
        g.new_offers("longe")
        c = g.courier
        self.assertEqual(c.radius_m, 10000)
        self.assertTrue(near < {s[0].id for s in c.sources_near(x, y)})
        d = [math.dist((c.jobs[o.id].pickup.x, c.jobs[o.id].pickup.y), (x, y)) for o in c.board.offers()]
        self.assertGreaterEqual(len(d), 5)
        self.assertGreater(max(d), 2500)
        self.assertEqual(g.options.get("pedidos_raio"), "longe")
        self.assertEqual(g.state()["jobs"]["radius"]["value"], "longe")
        with self.assertRaises(ValueError):
            g.new_offers("lua")

    def test_a_wider_radius_never_leaves_the_level(self):
        g = self.game(open_all=False)
        g.new_offers("longe")
        for o in g.courier.board.offers():
            job = g.courier.jobs[o.id]
            self.assertTrue(g.courier.inside(job.route, stops=(job.pickup.junction, job.dropoff.junction)))

    def test_summary(self):
        for sport, place in (("bike", "Praça do Comércio"), ("run", "Praça do Comércio"), ("row", "Terreiro do Paço (cais)")):
            g = self.game(sport, place)
            self.run_for(g, 1)
            ids = [o.id for o in g.courier.board.offers()] + [q.id for q in g.quests.offers]
            self.assertTrue(ids)
            for oid in ids:
                v = g.job_summary(oid)
                prof = v["profile"]
                self.assertEqual(prof[0][0], 0)
                self.assertTrue(all(a[0] <= b[0] for a, b in zip(prof, prof[1:])))
                self.assertTrue(0 < v["split_m"] <= prof[-1][0] + 1)                 # o separador cai dentro do gráfico
                self.assertAlmostEqual(sum(l["km"] for l in v["legs"]), prof[-1][0] / 1000, delta=0.05)
                self.assertTrue(v["legs"][0]["name"] and v["title"] and v["origin_kind"])
                self.assertEqual(v["xp"]["total"], sum(v["xp"][k] for k in ("effort", "stars", "bonus", "zone", "weather")))
                self.assertEqual(v["xp"]["bonus"], 0)
                if v["service"] == "entrega":
                    self.assertAlmostEqual(v["split_m"] / 1000, v["to_pickup_km"], delta=0.05)
        with self.assertRaises(ValueError):
            g.job_summary("nada")

    def test_deadline_counts_from_where_you_accept(self):
        g = self.game()
        self.run_for(g, 1)
        o = g.courier.board.offers()[0]
        before = o.deadline_s
        g.courier.jobs[o.id].to_pickup_m, o.deadline_s = 1, 1.0                      # prazo de outro sítio
        g.accept(o.id)
        self.assertAlmostEqual(o.deadline_s, before, delta=before * 0.1)

    def spot(self, g):
        g.surprises._next_m = 0.0
        g.virtual_w = 220
        self.run_for(g, 900, until=lambda: bool(g.surprises.view(g.t)))
        v = g.surprises.view(g.t)
        self.assertTrue(v, "nenhuma surpresa")
        return v[0]

    def test_surprises_are_only_seen_on_the_street(self):
        for sport, place in (("bike", "Praça do Comércio"), ("run", "Praça do Comércio"), ("row", "Terreiro do Paço (cais)")):
            g = self.game(sport, place)
            v = self.spot(g)
            J = g.state()["jobs"]
            self.assertEqual([s["id"] for s in J["surprises"]], [v["id"]])
            self.assertNotIn(v["id"], [o["id"] for o in J["offers"]] + [q["id"] for q in J["quests"]["offers"]])
            p = v.get("pickup") or v["origin"]
            x, y, _, _ = g.ride.position()
            self.assertLessEqual(math.dist((p["x"], p["y"]), (x, y)), SEE_M[sport] + 15)
            s = g.job_summary(v["id"])
            self.assertGreater(s["xp"]["bonus"], 0)
            if g._event is None:
                self.assertAlmostEqual(s["xp"]["total"], 2 * (s["xp"]["effort"] + s["xp"]["stars"]), delta=0.25 * s["xp"]["total"])

    def test_surprise_pays_extra(self):
        g = self.game()
        v = self.spot(g)
        (g.accept if v["service"] == "entrega" else g.accept_quest)(v["id"])
        self.assertEqual(g.state()["jobs"]["surprises"], [])
        self.run_for(g, 3000, until=lambda: bool(g._surprise_xp))
        self.assertEqual(len(g._surprise_xp), 1)
        before = g.player.xp.get("bike", 0)
        res = g.stop()
        self.assertEqual(res["surprises"]["n"], 1)
        self.assertGreater(res["surprises"]["xp"], 50)
        self.assertGreaterEqual(g.player.xp["bike"] - before, res["surprises"]["xp"] + res["xp"] - 1)

    def test_a_surprise_left_behind_is_gone(self):
        g = self.game()
        v = self.spot(g)
        g.surprises.live.near = 0.0
        g.surprises.live.x += 5000
        self.run_for(g, 1)
        self.assertEqual(g.surprises.view(g.t), [])
        with self.assertRaises(ValueError):
            g.job_summary(v["id"])

    def test_no_surprises_in_a_challenge_or_guide(self):
        g = self.game()
        g.surprises._next_m = 0.0
        g.guide = type("G", (), {"holds_offers": False, "finished": False, "step": "x", "to": "", "view": lambda s: {},
                                 "tick": lambda s, *a, **k: []})()
        g._tick_jobs(1.0, 0.25)
        self.assertIsNone(g.surprises.live)
        g.guide = None

    def test_xp_estimate_matches_the_session_rules(self):
        e = xp_estimate(3600, 0.8, robustness=0.5)
        self.assertEqual((e["effort"], e["stars"]), (640, 200))                       # 64 TSS × 10 e 5 ★ × 40
        self.assertEqual(xp_estimate(3600, 0.8, robustness=0.5, event_mult=2, bonus=100)["total"], 1880)

    def test_http(self):
        g = self.game()
        self.run_for(g, 1)
        httpd = serve(g, 0)
        port = httpd.server_address[1]
        if not any(t.is_alive() and "serve_forever" in t.name for t in threading.enumerate()):
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        oid = g.courier.board.offers()[0].id
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jogo/pedido?id={urllib.request.quote(oid)}") as r:
            self.assertEqual(json.load(r)["id"], oid)
        with self.assertRaises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jogo/pedido?id=nada")
        self.assertEqual(err.exception.code, 404)
        err.exception.close()


if __name__ == "__main__":
    unittest.main()
