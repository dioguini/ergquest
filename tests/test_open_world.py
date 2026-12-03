import math
import random
import tempfile
import unittest
from pathlib import Path

from ergquest.devices.manual import ManualController, ManualSetup
from ergquest.game.activity import ActivityLog, StartError, StartSpec, resolve_start
from ergquest.game.controls import Action, action_for, apply
from ergquest.shared.fit import Sample, crc16, write_activity
from ergquest.shared.movement import Bike
from ergquest.world import metro, osm
from ergquest.world.access import Access
from ergquest.world.graph import build
from ergquest.world.navigation import Navigator
from tests.test_world import PROJ, bairro, elevation

try:
    from garmin_fit_sdk import Decoder, Stream
except ImportError:      # o SDK oficial só é preciso para esta verificação
    Decoder = None


def samples(n=120, t0=1764500000.0):
    return [Sample(t0 + i, 180 + 10 * math.sin(i / 7), 135, 86, 8.5, 8.5 * i, 20 + 0.1 * i, 1.0,
                   38.7075 + i * 1e-5, -9.1365) for i in range(n)]


class FitTest(unittest.TestCase):
    def test_crc_reference(self):
        self.assertEqual(crc16(b"123456789"), 0xBB3D)              # CRC-16/ARC, o mesmo do FIT

    @unittest.skipIf(Decoder is None, "sem garmin-fit-sdk")
    def test_official_sdk_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write_activity(Path(tmp) / "a.fit", "row", samples())
            self.assertTrue(Decoder(Stream.from_file(str(p))).check_integrity())
            msgs, errors = Decoder(Stream.from_file(str(p))).read()
        self.assertEqual(errors, [])
        s = msgs["session_mesgs"][0]
        self.assertEqual((s["sport"], s["sub_sport"]), ("rowing", "indoor_rowing"))
        self.assertEqual(len(msgs["record_mesgs"]), 120)
        self.assertAlmostEqual(s["total_distance"], 8.5 * 119, delta=0.5)


class ActivityTest(unittest.TestCase):
    def test_each_sport_is_its_own_activity_and_fit(self):
        clock = [1764500000.0]
        with tempfile.TemporaryDirectory() as tmp:
            log = ActivityLog(tmp, clock=lambda: clock[0])
            a = log.start("bike", "Volta à Baixa")
            for s in samples(60):
                a.add(s)
            clock[0] += 60
            closed, b = log.swap("run", estimated=True)
            self.assertEqual(closed.sport, "bike")
            self.assertTrue(closed.fit_path.exists())
            self.assertEqual((b.sport, b.estimated, b.start_label), ("run", True, "Volta à Baixa (continuação)"))
            for s in samples(30, t0=clock[0]):
                b.add(s)
            clock[0] += 31
            done = log.finish()
            self.assertNotEqual(done.fit_path, closed.fit_path)
            self.assertEqual(len(list(Path(tmp).glob("*.fit"))), 2)
            self.assertEqual(log.done[1].summary()["desporto"], "run")
            with self.assertRaises(RuntimeError):
                log.start("row")
                log.start("row")

    def test_screen_only_bike_is_indoor_cycling(self):
        log = ActivityLog(tempfile.gettempdir())
        a = log.start("bike", in_world=False)
        self.assertEqual(a.fit_sport, "bike_indoor")


class StartTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = build(osm.parse(bairro()), elevation, center=(PROJ.lat0, PROJ.lon0))
        for j in cls.g.junctions.values():
            j.zone = "n-baixa" if j.y < 100 else "n-centro"

    def test_four_ways_to_start(self):
        bike = Bike(70, 250)
        acc = Access.for_level(3)
        p = resolve_start(self.g, StartSpec("ponto", point=PROJ.to_latlon(190, 10)), "bike", bike, acc)
        self.assertEqual(p.junction, 2)
        self.assertEqual(p.route, [])                                        # mundo aberto, sem rota
        r = resolve_start(self.g, StartSpec("aleatorio"), "bike", bike, acc, random.Random(3))
        self.assertIn(r.junction, self.g.main_network("bike"))
        made = resolve_start(self.g, StartSpec("rota-criada", waypoints=(PROJ.to_latlon(0, 0), PROJ.to_latlon(400, 0))),
                             "bike", bike, acc)
        self.assertEqual((made.junction, self.g.end_of(self.g.edges[made.route[-1][0]], made.route[-1][1])), (1, 3))
        with self.assertRaises(StartError):                                  # zona Centro fechada no nível 1
            resolve_start(self.g, StartSpec("rota-criada", waypoints=(PROJ.to_latlon(0, 0), PROJ.to_latlon(0, 200))),
                          "bike", bike, Access.for_level(1))
        with self.assertRaises(StartError):
            resolve_start(self.g, StartSpec("rota", route_id="tejo-oriente"), "bike", bike, acc)   # rota de remo
        with self.assertRaises(StartError):
            resolve_start(self.g, StartSpec("voar"), "bike", bike, acc)

    def test_predefined_routes_catalog(self):
        self.assertTrue(any("row" in r.sports for r in metro.ROUTES))
        self.assertTrue(any(r.climb == "Serra Grande" for r in metro.ROUTES))


class VenueTest(unittest.TestCase):
    def test_three_of_each_spread_over_zones(self):
        by = {}
        for v in metro.VENUES:
            by.setdefault(v.kind, []).append(v)
        for k in ("pista_coberta", "pista_aberta", "velodromo", "crit_coberto"):
            self.assertEqual(len(by[k]), 3, k)
            self.assertGreater(len({v.zone for v in by[k]}), 1, k)          # não estão todos na mesma zona
        self.assertEqual(metro.VENUE["pc-terreiro"].zone, "n-baixa")         # corrida coberta logo ao nível 1
        self.assertEqual(sum(l for l, _ in metro.VENUE["v-tejo"].lap_profile()), 250)
        crit = metro.VENUE["cc-alcantara"].lap_profile()
        self.assertAlmostEqual(sum(l * g for l, g in crit), 0.0)            # uma volta acaba onde começa


class ManualTest(unittest.TestCase):
    def test_treadmill(self):
        c = ManualController(ManualSetup("treadmill", max_speed_kmh=16, max_incline_pct=10))
        t = c.target(grade_pct=4.3, speed_kmh=12.46)
        self.assertEqual((t.incline_pct, t.speed_kmh, t.capped), (4.5, 12.5, False))
        t = c.target(grade_pct=14, speed_kmh=18)
        self.assertEqual((t.incline_pct, t.speed_kmh, t.capped), (10.0, 16.0, True))
        self.assertIn("vai até 10 %", t.text)

    def test_trainer_and_rower_levels(self):
        tr = ManualController(ManualSetup("trainer", levels=10))
        self.assertEqual([tr.target(g).level for g in (-5, -2, 5, 12, 20)], [1, 1, 6, 10, 10])
        row = ManualController(ManualSetup("rower", "Domyos 500B", levels=16, cruise_level=6))
        self.assertEqual(row.target().level, 6)
        self.assertEqual(row.target(load=1.5).level, 9)
        self.assertIn("mais pesado", row.target(load=1.5).text)
        with self.assertRaises(ValueError):
            ManualController(ManualSetup("rower", levels=0))                 # o atleta tem de indicar os níveis

    def test_prompts_do_not_nag(self):
        c = ManualController(ManualSetup("trainer", levels=10))
        self.assertIsNotNone(c.update(0, grade_pct=0))
        self.assertIsNone(c.update(5, grade_pct=8))                         # mudança grande, mas cedo demais
        self.assertIsNotNone(c.update(20, grade_pct=8))
        self.assertIsNone(c.update(40, grade_pct=8.3))                      # mesmo nível: nada a dizer


class ControlsTest(unittest.TestCase):
    def test_keys_and_buttons(self):
        self.assertIs(action_for("teclado", "ArrowLeft"), Action.LEFT)
        self.assertIs(action_for("controlador", "RIGHT"), Action.RIGHT)
        self.assertIsNone(action_for("teclado", "x"))
        g = build(osm.parse(bairro()), elevation, center=(PROJ.lat0, PROJ.lon0))
        nav = Navigator(g, "run", next(e for e in g.edges.values() if e.name == "Avenida Ribeirinha"), True)
        self.assertEqual(apply(Action.LEFT, nav), "próxima interseção: esquerda")
        self.assertEqual(nav.pending, "esquerda")
        apply(Action.U_TURN, nav)
        self.assertIn("meia-volta", nav.log)
