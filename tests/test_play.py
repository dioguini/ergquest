"""O jogo 3D: terreno, mundo para o ecrã, a volta (física, GPS, rolo, .fit) e o servidor."""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.game import PLACES, Game
from ergquest.play.ride import Ride
from ergquest.play.server import serve
from ergquest.play.world import Terrain, World

_WORLD = None


def world() -> World:
    global _WORLD
    if _WORLD is None:
        _WORLD = World()
    return _WORLD


class TerrainTest(unittest.TestCase):
    def test_heights_are_sane(self):
        t = Terrain()
        g = world().g
        x, y = g.projection.to_xy(38.7062, -9.1444)           # Cais do Sodré, à beira-rio
        self.assertLess(t.height(x, y), 8)
        x, y = g.projection.to_xy(38.7126, -9.1335)           # Castelo de São Jorge
        self.assertGreater(t.height(x, y), 40)

    def test_patch(self):
        p = Terrain().patch(0, 0, 300, stride=2)
        self.assertEqual(len(p["dm"]), p["nx"] * p["ny"])
        self.assertEqual(p["step"], 120)


class WorldTest(unittest.TestCase):
    def test_road_heights_follow_profile_and_junctions(self):
        w = world()
        e = next(e for e in w.g.edges.values() if e.length > 200 and e.highway != "ferry")
        hs = w.heights(e)
        self.assertEqual(len(hs), len(e.points))
        self.assertAlmostEqual(hs[0], w.g.junctions[e.a].ele, delta=0.01)
        self.assertAlmostEqual(hs[-1], w.g.junctions[e.b].ele, delta=0.01)
        x, y, z, heading = w.at(e, True, 0)
        self.assertAlmostEqual(z, hs[0], delta=0.01)
        self.assertTrue(0 <= heading < 360)

    def test_area_has_roads_and_terrain(self):
        a = world().area(0, 0, 600)
        self.assertGreater(len(a["roads"]), 50)
        r = a["roads"][0]
        for k in ("id", "hw", "w", "dense", "pts"):
            self.assertIn(k, r)
        self.assertEqual(len(r["pts"][0]), 3)
        self.assertGreater(max(r["dense"] for r in a["roads"]), 30)     # a Baixa é cidade densa
        self.assertIn("terrain", a)
        self.assertIn("terrain_far", a)


class RideTest(unittest.TestCase):
    def test_ride_to_destination_controls_trainer_and_records(self):
        w = world()
        g = w.g
        start = g.nearest(*g.projection.to_xy(*PLACES["Cais do Sodré"]), sport="bike").id
        dest = g.nearest(*g.projection.to_xy(*PLACES["Miradouro de Santa Luzia"]), sport="bike").id
        r = Ride.start(w, start, 75, 250, wall=1_700_000_000)
        r.go_to(dest, "Miradouro de Santa Luzia")
        self.assertGreater(r.route_left_m(), 500)
        grades = []
        for _ in range(4 * 60 * 20):
            r.step(0.25, 250, 85, 140)
            c = r.trainer_command()
            if c is not None:
                grades.append(c)
            if r.arrived:
                break
        self.assertTrue(r.arrived)
        self.assertGreater(r.ascent_m, 30)
        self.assertTrue(grades and max(grades) > 2)
        st = r.state()
        self.assertEqual(st["destination"], "Miradouro de Santa Luzia")
        with tempfile.TemporaryDirectory() as d:
            path = r.finish(d, "teste")
            self.assertTrue(path.exists() and path.stat().st_size > 1000)

    def test_turn_around(self):
        w = world()
        g = w.g
        start = g.nearest(*g.projection.to_xy(*PLACES["Rossio"]), sport="bike").id
        r = Ride.start(w, start, 75, 250)
        for _ in range(40):
            r.step(0.25, 200)
        before = r.nav.edge.id, r.nav.forward
        r.turn("trás")
        self.assertNotEqual((r.nav.edge.id, r.nav.forward), before)


class GameServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.httpd = serve(self.game, 0)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.game.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            body = r.read()
            return json.loads(body) if r.headers.get("Content-Type", "").startswith("application/json") else body

    def post(self, path, data):
        req = urllib.request.Request(self.base + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def test_pages_and_static(self):
        self.assertIn(b"three.module.min.js", self.get("/"))
        self.assertGreater(len(self.get("/static/three.module.min.js")), 100_000)
        self.assertIn(b"<html", self.get("/aparelhos").lower())

    def test_keyboard_ride_and_finish(self):
        places = self.get("/api/jogo/places")["places"]
        cais = next(p for p in places if p["name"] == "Cais do Sodré")
        self.assertTrue(cais["open"])
        self.post("/api/jogo/start", {"place": "Cais do Sodré", "mode": "teclado"})
        self.post("/api/jogo/watts", {"delta": 50})
        self.post("/api/jogo/goto", {"place": "Praça do Comércio"})
        self.game.close()                                   # passos à mão, sem o relógio
        for k in range(4 * 120):
            self.game.tick(k * 0.25)
        st = self.get("/api/jogo/state")
        self.assertEqual(st["virtual_w"], 200)
        self.assertGreater(st["ride"]["distance_km"], 0.5)
        self.assertEqual(st["ride"]["power_w"], 200)
        a = self.get(f"/api/jogo/area?x={st['ride']['x']}&y={st['ride']['y']}&r=400")
        self.assertTrue(a["roads"])
        self.assertTrue(self.get("/api/jogo/profile")["profile"])
        res = self.post("/api/jogo/stop", {})["result"]
        self.assertTrue(res["fit"] and Path(res["fit"]).exists())
        self.assertGreater(res["xp"], 0)
        self.assertTrue((Path(self.tmp.name) / "jogador.json").exists())

    def test_closed_zone_refused(self):
        closed = [p for p in self.get("/api/jogo/places")["places"] if not p["open"]]
        if not closed:
            self.skipTest("todos os sítios abertos")
        req = urllib.request.Request(self.base + "/api/jogo/start",
                                     json.dumps({"place": closed[0]["name"]}).encode())
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 400)

    def test_devices_drive_ride_and_trainer(self):
        for d in self.bench.scan(0.1):
            if d["address"] in ("SIM:01", "SIM:02"):
                self.bench.connect(d["address"])
        self.game.start("Cais do Sodré", "aparelhos", 0.5)
        self.game.go_to("Miradouro de Santa Luzia")
        self.game.close()
        sent = []
        self.bench.grade = lambda address, g: sent.append((address, g))
        for k in range(4 * 240):
            if k % 4 == 0:
                self.bench.backend.emit_once()
            self.game.tick(k * 0.25)
        st = self.game.state()
        self.assertIsNotNone(st["ride"]["power_w"])
        self.assertGreater(st["ride"]["distance_km"], 0.3)
        self.assertTrue(sent and sent[0][0] == "SIM:01")


if __name__ == "__main__":
    unittest.main()
