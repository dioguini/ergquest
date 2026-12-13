"""Segmentos de Lisboa: traçado, tentativas, recordes, fantasma e voltas recorde nos recintos."""
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import segments as S
from ergquest.play.game import Game
from ergquest.play.ride import Ride
from ergquest.play.server import serve
from ergquest.play.venues import VenueRide, circuit_for
from ergquest.world import metro
from ergquest.world.access import Access
from ergquest.world.navigation import Navigator
from tests.test_play import world

_SEGS = None


def segs():
    global _SEGS
    if _SEGS is None:
        _SEGS = S.build(world())
    return _SEGS


def ride_on(seg, power=220.0):
    w = world()
    nav = Navigator.at(w.g, seg.start, seg.sport, route=seg.path)
    nav._enter()
    return Ride(w, nav, 75.0, 250.0, 0.5, sport=seg.sport, start_wall=0.0)


def run(ride, tracker, power, seconds, stop_on=None):
    msgs = []
    for _ in range(int(seconds * 4)):
        ride.step(0.25, power, 85.0, 140)
        msgs += tracker.tick(ride)
        if stop_on and any(stop_on in m for m in msgs):
            break
    return msgs


class BuildTest(unittest.TestCase):
    def test_all_lisbon_segments_are_traced(self):
        got = segs()
        self.assertEqual(set(got), {d[0] for d in S.DEFS})
        g = world().g
        for s in got.values():
            self.assertGreater(s.length, 200, s.id)
            self.assertEqual(s.cum[0], 0.0)
            for (e1, f1), (e2, f2) in zip(s.path, s.path[1:]):           # contínuo, no sentido permitido
                self.assertEqual(g.end_of(g.edges[e1], f1), g.end_of(g.edges[e2], not f2), s.id)
            for eid, fwd in s.path:
                self.assertTrue(g.edges[eid].allows(s.sport, fwd), s.id)
            self.assertEqual(s.start, g.end_of(g.edges[s.path[0][0]], not s.path[0][1]))
        self.assertGreater(got["liberdade"].grade, 2)                     # a avenida sobe
        self.assertGreater(got["castelo"].grade, 5)
        self.assertLess(abs(got["marginal-belem"].grade), 1)
        self.assertGreater(got["marginal-belem"].length, 5000)
        names = {g.edges[e].name for e, _ in got["liberdade"].path}
        self.assertIn("Avenida da Liberdade", names)
        self.assertTrue(all(g.edges[e].highway != "cais" for e, _ in got["tejo-baixa"].path))

    def test_open_by_level(self):
        w = world()
        lvl1 = Access.for_level(1, "bike")
        self.assertIsNone(segs()["castelo"].locked(w, lvl1))
        self.assertIn("nível", segs()["liberdade"].locked(w, lvl1))
        self.assertIsNone(segs()["liberdade"].locked(w, Access.everything("bike")))
        v = segs()["liberdade"].view(w, lvl1)
        self.assertFalse(v["open"])
        self.assertGreater(len(v["pts"]), 3)


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rec = S.Records(Path(self.tmp.name) / "segmentos.json")

    def tearDown(self):
        self.tmp.cleanup()

    def tracker(self, sport="bike", keyboard=False):
        return S.SegmentTracker(segs(), self.rec, sport, 75.0, keyboard, clock=lambda: 1_800_000_000)

    def test_record_then_ghost(self):
        seg = segs()["castelo"]
        tr = self.tracker()
        r = ride_on(seg)
        msgs = run(r, tr, 260, 600, stop_on="Recorde")
        self.assertTrue(any(m.startswith("🏁 Segmento: Rampa do Castelo") for m in msgs), msgs)
        self.assertTrue(any("🏆 Recorde pessoal: Rampa do Castelo" in m for m in msgs), msgs)
        first = self.rec.best("segments", "castelo")
        self.assertIsNotNone(first)
        self.assertGreater(first["avg_w"], 200)
        self.assertAlmostEqual(first["wkg"], first["avg_w"] / 75, places=1)
        self.assertEqual(first["trace"][-1][1], round(seg.length, 1))
        ts = [p[0] for p in first["trace"]]
        ds = [p[1] for p in first["trace"]]
        self.assertEqual(ts, sorted(ts))
        self.assertEqual(ds, sorted(ds))
        # a velocidade média bate com o tempo
        self.assertAlmostEqual(first["kmh"], seg.length / first["t"] * 3.6, delta=0.2)
        self.assertEqual(tr.done[0]["pb"], True)
        # segunda passagem mais forte: o fantasma vai atrás, a diferença é negativa, novo recorde
        tr2 = self.tracker()
        r2 = ride_on(seg)
        gaps, ghost = [], None
        for _ in range(2400):
            r2.step(0.25, 400, 90.0, 160)
            m = tr2.tick(r2)
            v = tr2.view(world(), *r2.position()[:2])
            if v["active"] and v["active"][0]["gap_s"] is not None:
                gaps.append(v["active"][0]["gap_s"])
                ghost = v["active"][0]["ghost"]
            if any("Recorde" in x for x in m):
                break
        self.assertTrue(gaps and gaps[-1] < 0, gaps[-5:])
        self.assertIsNotNone(ghost)
        best = self.rec.best("segments", "castelo")
        self.assertLess(best["t"], first["t"])
        # terceira mais lenta: não é recorde, diz a posição
        tr3 = self.tracker()
        msgs = run(ride_on(seg), tr3, 180, 900, stop_on="melhor de")
        self.assertTrue(any("do recorde) · 3.º melhor de 3" in m for m in msgs), msgs)
        saved = json.loads((Path(self.tmp.name) / "segmentos.json").read_text(encoding="utf-8"))
        self.assertEqual(len(saved["segments"]["castelo"]["efforts"]), 3)

    def test_keyboard_does_not_count(self):
        seg = segs()["castelo"]
        tr = self.tracker(keyboard=True)
        msgs = run(ride_on(seg), tr, 300, 600, stop_on="teclado")
        self.assertTrue(any("modo teclado" in m for m in msgs))
        self.assertIsNone(self.rec.best("segments", "castelo"))

    def fake(self):
        return SimpleNamespace(t=0.0, power_w=200.0, hr_bpm=None, nav=SimpleNamespace(trail=[], travelled_m=0.0))

    def test_leaving_the_route_cancels(self):
        seg = segs()["graca"]
        tr = self.tracker()
        r = self.fake()
        r.nav.trail.append((*seg.path[0], 0.0, True))
        self.assertTrue(any("Segmento" in m for m in tr.tick(r)))
        r.t, r.nav.travelled_m = 10.0, seg.cum[1]
        r.nav.trail.append((*seg.path[1], seg.cum[1], True))
        self.assertEqual(tr.tick(r), [])
        r.t, r.nav.travelled_m = 20.0, seg.cum[2] + 5
        r.nav.trail.append((seg.path[1][0], not seg.path[1][1], seg.cum[2] - 3, False))   # meia-volta
        msgs = tr.tick(r)
        self.assertTrue(any("Saíste do segmento" in m for m in msgs), msgs)
        self.assertEqual(tr.active, [])
        # entrar a meio de uma rua (meia-volta) não começa um segmento
        r.nav.trail.append((*seg.path[0], 100.0, False))
        tr.tick(r)
        self.assertEqual(tr.active, [])

    def test_pause_cancels(self):
        seg = segs()["graca"]
        tr = self.tracker()
        r = self.fake()
        r.nav.trail.append((*seg.path[0], 0.0, True))
        tr.tick(r)
        self.assertTrue(tr.cancel("pausa")[0].endswith("não conta"))
        self.assertEqual(tr.active, [])

    def test_interpolated_times(self):
        """O tempo de partida e de chegada interpola-se dentro do passo (não fica preso aos 0,25 s)."""
        seg = segs()["ribeira-run"]
        tr = self.tracker("run")
        r = self.fake()
        r.t, r.nav.travelled_m = 0.0, 0.0
        tr.tick(r)
        r.t, r.nav.travelled_m = 1.0, 10.0
        r.nav.trail.append((*seg.path[0], 4.0, True))
        tr.tick(r)
        self.assertAlmostEqual(tr.active[0].t0, 0.4)
        d, t = 10.0, 1.0
        for i in range(1, len(seg.path)):
            t, d = t + seg.length / len(seg.path) / 4, seg.cum[i] + 4.0 + 1.0
            r.t, r.nav.travelled_m = t, d
            r.nav.trail.append((*seg.path[i], seg.cum[i] + 4.0, True))
            tr.tick(r)
        r.t, r.nav.travelled_m = t + 10.0, seg.length + 4.0 + 10.0
        r.nav.trail.append((999999, True, seg.length + 4.0, True))
        msgs = tr.tick(r)
        self.assertTrue(any("Recorde pessoal" in m for m in msgs), msgs)
        el = tr.done[0]["t"]
        # chega a seg.length + 4 m: um ponto entre t e t + 10
        self.assertGreater(el, t - 0.4)
        self.assertLess(el, t + 10.0 - 0.4)


class LapTest(unittest.TestCase):
    def test_venue_best_lap_and_ghost(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = S.Records(Path(tmp) / "segmentos.json")
            v = next(x for x in metro.VENUES if x.sport == "bike")
            c = circuit_for(world(), v)
            r = VenueRide.at_venue(world(), c, 75.0, 250.0, wall=0.0)
            lt = S.LapTracker(rec, v.id, 75.0, clock=lambda: 1_800_000_000)
            msgs = []
            power = 220.0
            while len(r.lap_times) < 3 and r.t < 3600:
                r.step(0.25, power, 90.0, 150)
                msgs += lt.tick(r)
                if len(r.lap_times) == 1:
                    power = 320.0                     # a 2.ª volta mais rápida
                if len(r.lap_times) == 2:
                    power = 150.0
                    view = lt.view(r)
                    if view["gap_s"] is not None and r.t - r._lap_start > 20:
                        self.assertGreater(view["gap_s"], -1)        # mais devagar que a melhor
                        self.assertIsNotNone(view["ghost"])
            self.assertEqual(len(r.lap_times), 3)
            self.assertTrue(any("Primeira volta registada" in m for m in msgs), msgs)
            self.assertTrue(any("Volta recorde no recinto" in m for m in msgs), msgs)
            best = rec.best("venues", v.id)
            self.assertAlmostEqual(best["t"], min(r.lap_times), places=1)
            self.assertEqual(len(rec.efforts("venues", v.id)), 3)


class GameSegmentsTest(unittest.TestCase):
    def test_in_game_and_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world(), open_all=True)
            game._ensure_loop = lambda: None
            httpd = serve(game, 0)
            base = f"http://127.0.0.1:{httpd.server_address[1]}"

            def post(path, data):
                req = urllib.request.Request(base + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as r:
                    return json.loads(r.read())
            try:
                with urllib.request.urlopen(base + "/api/jogo/segmentos?sport=bike") as r:
                    v = json.loads(r.read())
                ids = [s["id"] for s in v["segments"]]
                self.assertIn("castelo", ids)
                self.assertTrue(all(s["sport"] == "bike" for s in v["segments"]))
                with self.assertRaises(urllib.error.HTTPError):
                    post("/api/jogo/segmento/ir", {"id": "castelo"})          # ainda não começou
                game.start("Praça do Comércio", "aparelhos", 0.5, "bike")
                post("/api/jogo/segmento/ir", {"id": "castelo"})
                self.assertEqual(game.ride.destination, game.segments["castelo"].start)
                with self.assertRaises(urllib.error.HTTPError):
                    post("/api/jogo/segmento/ir", {"id": "ribeira-run"})
                # pôr o atleta no início do segmento e fazê-lo
                seg = game.segments["castelo"]
                nav = Navigator.at(world().g, seg.start, "bike", route=seg.path, access=game.ride.nav.access)
                nav._enter()
                game.ride.nav = nav
                game.ride.go_to(None)
                nav.route = list(seg.path[1:])
                game.virtual_w = 300.0
                game.mode = "teclado"
                game.seg_tracker.keyboard = False
                t = 1000.0
                for _ in range(3000):
                    t += 0.25
                    game.tick(t)
                    if game.seg_tracker.done:
                        break
                st = game.state()
                self.assertIn("segments", st)
                res = game.stop()
                self.assertEqual(res["segments"][0]["id"], "castelo")
                self.assertTrue(res["segments"][0]["pb"])
                items = game.activities.list()["items"]
                self.assertEqual(items[0]["segments"], 1)
                self.assertEqual(items[0]["pbs"], 1)
                d = game.activities.detail(items[0]["id"])
                self.assertEqual(d["extra"]["segments"][0]["name"], "Rampa do Castelo")
                with urllib.request.urlopen(base + "/api/jogo/segmentos?sport=bike") as r:
                    v = json.loads(r.read())
                c = next(s for s in v["segments"] if s["id"] == "castelo")
                self.assertEqual(c["count"], 1)
                self.assertIsNotNone(c["best"]["t"])
            finally:
                game.close()
                httpd.shutdown()
                httpd.server_close()
                bench.backend.close()
                bench.recorder.close()          # no Windows, um ficheiro aberto não deixa apagar a pasta


if __name__ == "__main__":
    unittest.main()
