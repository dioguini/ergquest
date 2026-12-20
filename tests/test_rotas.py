"""Rotas próprias a partir de um .gpx: ler, sobrepor ao mapa do nível, encaixar nas ruas e fazer no jogo."""
import random
import tempfile
import unittest
from pathlib import Path

try:
    from .test_play import world
except ImportError:                                   # unittest discover (Windows)
    from test_play import world

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import rotas
from ergquest.play.game import Game
from ergquest.play.segments import build
from ergquest.world.access import Access

_SEGS = None


def segs():
    global _SEGS
    if _SEGS is None:
        _SEGS = build(world())
    return _SEGS


def latlon(path, noise=6.0, seed=1):
    """O traçado de um caminho do mapa, como viria de um relógio (com ruído de GPS)."""
    g, rng, out = world().g, random.Random(seed), []
    for eid, fwd in path:
        e = g.edges[eid]
        pts = e.points if fwd else e.points[::-1]
        for x, y in (pts if not out else pts[1:]):
            out.append(g.projection.to_latlon(x + rng.gauss(0, noise), y + rng.gauss(0, noise)))
    return out


class ParseTest(unittest.TestCase):
    def test_track_route_and_waypoints(self):
        name, pts = rotas.parse_gpx(rotas.to_gpx("Volta & <Graça>", [(38.71, -9.13), (38.72, -9.14)]))
        self.assertEqual(name, "Volta & <Graça>")
        self.assertEqual(pts, [(38.71, -9.13), (38.72, -9.14)])
        rte = b'<gpx xmlns="http://www.topografix.com/GPX/1/0"><rte><rtept lat="38.7" lon="-9.1"/><rtept lat="38.8" lon="-9.2"/></rte></gpx>'
        self.assertEqual(len(rotas.parse_gpx(rte)[1]), 2)
        wpt = '<gpx><wpt lat="38.7" lon="-9.1"/><wpt lat="38.71" lon="-9.11"/><wpt lat="x" lon="1"/></gpx>'
        self.assertEqual(rotas.parse_gpx(wpt)[1], [(38.7, -9.1), (38.71, -9.11)])

    def test_rejects_what_is_not_a_track(self):
        for bad, why in ((b"<gpx/>", "trilho"), (b"isto nao e xml", "válido"), (b"<kml></kml>", "não é um .gpx"),
                         (b'<?xml version="1.0"?><!DOCTYPE gpx [<!ENTITY a "x">]><gpx>&a;</gpx>', "declarações")):
            with self.assertRaises(ValueError) as cm:
                rotas.parse_gpx(bad)
            self.assertIn(why, str(cm.exception))


class MatchTest(unittest.TestCase):
    def test_fits_and_follows_the_streets(self):
        s = segs()["graca"]
        r = rotas.match(world(), "bike", latlon(s.path), Access.for_level(1, "bike"))
        self.assertTrue(r["ok"], r["problems"])
        self.assertAlmostEqual(r["length_m"], s.length, delta=s.length * 0.05)
        self.assertEqual(r["shares"]["aberta"], 1.0)
        self.assertTrue(rotas.valid_path(world().g, r["path"], "bike"))

    def test_dual_carriageway_keeps_the_right_side(self):
        s = segs()["marginal-belem"]                 # a 24 de Julho: duas faixas de sentido único e uma ciclovia
        r = rotas.match(world(), "bike", latlon(s.path), Access.for_level(40, "bike"))
        self.assertTrue(r["ok"], r["problems"])
        self.assertAlmostEqual(r["length_m"], s.length, delta=s.length * 0.03)

    def test_closed_zone_is_refused_with_the_reason(self):
        s = segs()["marginal-belem"]
        r = rotas.match(world(), "bike", latlon(s.path), Access.for_level(1, "bike"))
        self.assertFalse(r["ok"])
        self.assertTrue(any("Zona Centro" in p and "nível 3" in p for p in r["problems"]), r["problems"])
        self.assertGreater(r["shares"]["fechada"], 0.5)
        self.assertEqual(r["path"], [])
        self.assertIn("fechada", {p[2] for p in r["trace"]})

    def test_off_the_map(self):
        g = world().g
        porto = [(41.15 + i * 0.0005, -8.61) for i in range(40)]
        self.assertIn("Área Metropolitana", rotas.match(world(), "bike", porto, Access.everything("bike"))["problems"][0])
        on_land = latlon(segs()["liberdade"].path)
        r = rotas.match(world(), "row", on_land, Access.everything("row"))
        self.assertFalse(r["ok"])
        self.assertIn("remo é só no rio", r["problems"][0])
        tiny = [g.projection.to_latlon(0, 0), g.projection.to_latlon(50, 0)]
        self.assertIn("curto", rotas.match(world(), "bike", tiny, Access.everything("bike"))["problems"][0])

    def test_rowing_on_the_river(self):
        s = segs()["tejo-baixa"]
        r = rotas.match(world(), "row", latlon(s.path, noise=40.0), Access.for_level(1, "row"))
        self.assertTrue(r["ok"], r["problems"])
        self.assertAlmostEqual(r["length_m"], s.length, delta=s.length * 0.1)

    def test_out_and_back_is_kept(self):
        s = segs()["graca"]
        g = world().g
        back = [(eid, not fwd) for eid, fwd in reversed(s.path) if g.edges[eid].allows("run", not fwd)]
        one = rotas.match(world(), "run", latlon(s.path, noise=4.0), Access.everything("run"))
        r = rotas.match(world(), "run", latlon(s.path + back, noise=4.0), Access.everything("run"))
        self.assertTrue(r["ok"], r["problems"])
        self.assertGreater(r["length_m"], one["length_m"] * 1.8)   # ida e volta: não se apaga a volta


class GameRoutesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.g = Game(self.bench, Path(self.tmp.name), world=world())          # nível 1: só a Baixa
        self.g._ensure_loop = lambda: None
        self.gpx = rotas.to_gpx("Subida à Graça", latlon(segs()["graca"].path))

    def tearDown(self):
        self.g.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def ride_until(self, seconds, watts=300):
        g = self.g
        g.virtual_w = watts
        t = 0.0
        while t < seconds and not g.ride.arrived:
            t += 0.5
            g.tick(t)
        return t

    def test_check_save_and_ride_from_the_start(self):
        g = self.g
        chk = g.routes_check({"gpx": self.gpx, "sport": "bike"})
        self.assertTrue(chk["ok"])
        self.assertEqual(chk["name"], "Subida à Graça")
        self.assertTrue(chk["map"]["roads"])
        self.assertTrue(any(r["o"] for r in chk["map"]["roads"]))
        self.assertTrue(any(not r["o"] for r in chk["map"]["roads"]))     # o mapa mostra também o que está fechado
        self.assertTrue(chk["map"]["zones"]["n-baixa"]["open"])
        r = g.routes_save({"gpx": self.gpx, "sport": "bike", "name": "A minha Graça"})
        self.assertEqual(r["id"], "rota-a-minha-graca")
        v = g.routes_view("bike")["routes"]
        self.assertEqual([x["name"] for x in v], ["A minha Graça"])
        self.assertTrue(v[0]["open"])
        self.assertEqual(g.routes_view("run")["routes"], [])
        g.start("rota:" + r["id"], mode="teclado", sport="bike")
        st = g.state()["ride"]
        self.assertTrue(st["course"]["started"])
        self.assertEqual(st["destination"], "fim de A minha Graça")
        t = self.ride_until(600)
        self.assertTrue(g.ride.arrived, t)
        self.assertEqual(g.ride.course_view()["done_m"], g.ride.course_view()["length_m"])
        res = g.stop()
        mine = [x for x in res["segments"] if x["id"] == r["id"]]
        self.assertEqual(len(mine), 1)
        self.assertTrue(mine[0]["keyboard"])                               # no teclado não conta para o recorde
        # outra vez, com aparelhos simulados: o tempo fica como recorde
        g.records.add("segments", r["id"], {"t": 500.0, "at": 1}, [[0, 0], [500, 891]])
        self.assertEqual(g.routes_view("bike")["routes"][0]["best"]["t"], 500.0)
        self.assertIn("A minha Graça", {s.name for s in g.route_segments().values()})

    def test_follow_during_a_ride_and_resume_after_gps_off(self):
        g = self.g
        rid = g.routes_save({"gpx": self.gpx, "sport": "bike"})["id"]
        g.start("Praça do Comércio", mode="teclado", sport="bike")
        g.go_to("rota:" + rid)                                             # pelo painel do GPS
        c = g.state()["ride"]["course"]
        self.assertFalse(c["started"])                                     # primeiro vai-se ao início
        self.assertGreater(g.ride.route_left_m(), c["length_m"])
        g.virtual_w = 300
        t = 0.0
        while t < 900 and not g.ride.course_i:
            t += 0.5
            g.tick(t)
        self.assertTrue(g.ride.course_view()["started"])
        self.assertFalse(g.toggle_gps())                                   # volta livre: a rota fica de lado
        self.assertIsNone(g.ride.course)
        self.assertTrue(g.toggle_gps())                                    # e retoma-se onde se ia
        self.assertIsNotNone(g.ride.course)
        self.assertTrue(any("De volta à rota" in e.text for e in g.ride.events))
        self.ride_until(900)
        self.assertTrue(g.ride.arrived)
        g.go_to(None)
        self.assertIsNone(g.ride._course_saved)
        g.stop()

    def test_refuses_routes_outside_the_level_map(self):
        g = self.g
        gpx = rotas.to_gpx("Marginal", latlon(segs()["marginal-belem"].path))
        chk = g.routes_check({"gpx": gpx, "sport": "bike"})
        self.assertFalse(chk["ok"])
        self.assertEqual(chk["level"], 1)
        with self.assertRaises(ValueError) as cm:
            g.routes_save({"gpx": gpx, "sport": "bike"})
        self.assertIn("não cabe no teu mapa", str(cm.exception))
        self.assertEqual(g.routes.items, [])
        with self.assertRaises(ValueError):
            g.routes_check({"gpx": "<gpx/>", "sport": "bike"})

    def test_wrong_sport_delete_and_map_change(self):
        g = self.g
        rid = g.routes_save({"gpx": self.gpx, "sport": "bike"})["id"]
        with self.assertRaises(ValueError):
            g.start("rota:" + rid, mode="teclado", sport="run")
        m = g.route_map(rid)
        self.assertTrue(m["pts"] and m["map"]["roads"])
        # o mapa mudou (uma rua deixou de existir): volta-se a encaixar o traçado guardado
        g.routes.items[0]["path"][0][0] = -1
        g._route_segs = None
        self.assertIn(rid, g.route_segments())
        self.assertTrue(rotas.valid_path(world().g, g.routes.get(rid)["path"], "bike"))
        g.routes_rename({"id": rid, "name": "Graça ao domingo"})
        self.assertEqual(g.routes_view("bike")["routes"][0]["name"], "Graça ao domingo")
        g.routes_delete({"id": rid})
        self.assertEqual(g.routes_view("bike")["routes"], [])
        self.assertEqual(rotas.Routes(Path(self.tmp.name) / "rotas.json").items, [])


if __name__ == "__main__":
    unittest.main()
