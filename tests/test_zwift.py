"""Comandos da Zwift (Click, Play, Ride): protocolo, banco de testes e jogo."""
import tempfile
import unittest
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.devices import zwift as z


class ProtocolTest(unittest.TestCase):
    def test_click(self):
        self.assertEqual(z.decode(z.CH_ASYNC, bytes.fromhex("3708001001")).pressed, {"plus"})
        self.assertEqual(z.decode(z.CH_ASYNC, bytes.fromhex("3708011000")).pressed, {"minus"})
        self.assertEqual(z.decode(z.CH_ASYNC, bytes.fromhex("3708011001")).pressed, set())

    def test_play_sides_and_paddle(self):
        m = z.decode(z.CH_ASYNC, z.build_play("r", {"a", "y"}))
        self.assertEqual((m.side, m.pressed), ("r", {"a", "y"}))
        m = z.decode(z.CH_ASYNC, z.build_play("l", {"left"}, paddle=-80))
        self.assertEqual((m.side, m.pressed, m.analog), ("l", {"left"}, {"paddle_l": -80}))

    def test_ride_bitmap(self):
        m = z.decode(z.CH_ASYNC, z.build_ride({"down", "shift_up_r", "power_l"}))
        self.assertEqual(m.pressed, {"down", "shift_up_r", "power_l"})
        self.assertEqual(z.decode(z.CH_ASYNC, z.build_ride()).pressed, set())
        # bits desconhecidos a 1 não contam
        self.assertEqual(z.decode(z.CH_ASYNC, bytes([0x23]) + z._enc(1, 0xFFFFFFFF & ~0x4)).pressed, {"right"})

    def test_other_messages(self):
        self.assertEqual(z.decode(z.CH_ASYNC, z.build_battery(73)).battery, 73)
        self.assertEqual(z.decode(z.CH_ASYNC, b"\x15").kind, "keepalive")
        self.assertEqual(z.decode(z.CH_SYNC_TX, b"RideOn\x01\x03").kind, "rideon")
        self.assertEqual(z.decode(z.CH_ASYNC, b"\x99\x08\x01").kind, "unknown")
        self.assertEqual(z.model_from_manufacturer(bytes([0x09, 0x01])), "Zwift Click")
        self.assertIn("0x42", z.model_from_manufacturer(bytes([0x42])))

    def test_edges_and_paddle_hysteresis(self):
        b = z.Buttons()
        feed = lambda raw: b.feed(z.CH_ASYNC, raw)[1]
        self.assertEqual(feed(z.build_ride({"a"})), ["a"])
        self.assertEqual(feed(z.build_ride({"a"})), [])                  # repetido: não conta outra vez
        self.assertEqual(feed(z.build_ride({"a", "b"})), ["b"])
        self.assertEqual(feed(z.build_ride()), [])
        self.assertEqual(feed(z.build_ride(paddles={"paddle_r": 70})), ["paddle_r"])
        self.assertEqual(feed(z.build_ride(paddles={"paddle_r": 40})), [])   # ainda carregada (histerese)
        self.assertEqual(feed(z.build_ride(paddles={"paddle_r": 10})), [])
        self.assertEqual(feed(z.build_ride(paddles={"paddle_r": 65})), ["paddle_r"])
        self.assertEqual(b.presses, 4)

    def test_protobuf_errors_are_reported(self):
        with self.assertRaises(ValueError):
            z.fields(b"\x0a\x09\x01")                                      # comprimento a mais
        with self.assertRaises((ValueError, IndexError)):
            z.fields(b"\x08\xff")


class BenchControllerTest(unittest.TestCase):
    def test_scan_connect_handshake_and_press(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            try:
                found = {d["address"]: d for d in bench.scan(0.1)}
                self.assertEqual(found["SIM:05"]["kinds"], ["controller"])
                self.assertEqual(found["SIM:06"]["model"], "Zwift Ride (direito)")
                got = []
                bench.controller_hook = lambda button, name: got.append((button, name))
                self.assertEqual(bench.connect("SIM:06")["kinds"], ["controller"])
                st = next(l for l in bench.state()["links"] if l["address"] == "SIM:06")
                self.assertTrue(st["controller"]["ready"])
                self.assertEqual(st["controller"]["battery"], 64)
                self.assertNotIn("SIM:06", [d.id for d in bench.devices()])      # não é um aparelho de medida
                bench.press("SIM:06", "left")
                bench.press("SIM:06", "paddle_r")
                self.assertEqual([b for b, _ in got], ["left", "paddle_r"])
                bench.connect("SIM:05")
                bench.press("SIM:05", "plus")
                self.assertEqual(got[-1], ("plus", "Zwift Click (simulado)"))
                with self.assertRaises(ValueError):
                    bench.press("SIM:05", "a")
                self.assertTrue(any("botão +" in e for e in bench.state()["events"]))
            finally:
                bench.backend.close()
                bench.recorder.close()


class GameControllerTest(unittest.TestCase):
    def setUp(self):
        from ergquest.play.game import Game
        from tests.test_play import world
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.game._ensure_loop = lambda: None
        self.bench.scan(0.1)
        for a in ("SIM:01", "SIM:05", "SIM:06"):
            self.bench.connect(a)

    def tearDown(self):
        self.game.options.reset()
        self.game.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def events(self):
        return [e["text"] for e in self.game.ride.state()["events"]]

    def test_navigation_gears_gps_and_offers(self):
        g = self.game
        self.bench.press("SIM:06", "left")                       # sem volta: nada acontece
        g.start("Cais do Sodré", "aparelhos", 0.5)
        g.tick(0.0)
        self.bench.press("SIM:06", "right")
        self.assertEqual(g.ride.nav.pending, "direita")
        self.bench.press("SIM:06", "up")
        self.assertEqual(g.ride.nav.pending, "em frente")
        # mudanças virtuais: o rolo recebe logo o declive com a mudança
        sent = []
        real = self.bench.grade
        self.bench.grade = lambda addr, pct: (sent.append(pct), real(addr, pct))
        g.tick(0.25)
        base = g.ride.trainer_grade
        for _ in range(4):
            self.bench.press("SIM:05", "plus")
        self.assertEqual(g.ride.gear, 16)
        g.tick(0.5)
        self.assertAlmostEqual(sent[-1], round(base + 2.0, 1), delta=0.31)
        self.bench.press("SIM:06", "paddle_l")
        self.assertEqual(g.ride.gear, 15)
        self.assertIn("Mudança 15 · +1,5 %", self.events())
        # pedidos: Y escolhe o seguinte, A aceita o escolhido
        offers = g.courier.board.offers()
        self.assertGreaterEqual(len(offers), 2)
        self.bench.press("SIM:06", "y")
        self.assertEqual(g.state()["jobs"]["picked"], 1)
        self.bench.press("SIM:06", "a")
        self.assertEqual([o.id for o in g.courier.board.active()], [offers[1].id])
        self.assertTrue(g.ride.gps_on)
        self.bench.press("SIM:06", "b")                           # GPS desligado: volta livre
        self.assertFalse(g.ride.gps_on)
        self.bench.press("SIM:06", "b")
        self.assertTrue(g.ride.gps_on)
        st = g.state()
        self.assertEqual({c["name"] for c in st["controllers"]}, {"Zwift Click (simulado)", "Zwift Ride (simulado)"})
        g.stop()

    def test_mapping_comes_from_options(self):
        g = self.game
        g.options.update({"cmd_plus": "pausa", "cmd_minus": "nada"})
        g.start("Cais do Sodré", "teclado")
        self.bench.press("SIM:05", "plus")
        self.assertTrue(g.paused)
        self.bench.press("SIM:05", "minus")
        self.assertTrue(g.paused)
        self.bench.press("SIM:05", "plus")
        self.assertFalse(g.paused)
        w = g.virtual_w
        self.bench.press("SIM:06", "shift_up_r")                   # modo teclado: + é potência
        self.assertEqual(g.virtual_w, w + 25)
        g.stop()

    def test_every_button_has_an_option(self):
        from ergquest.play import options as om
        for b in z.BUTTONS:
            self.assertIn("cmd_" + b, om.BY_KEY)
        acts = {a for a, _ in om.CMD_ACTIONS}
        self.assertTrue(set(om.CMD_DEFAULTS.values()) <= acts)


if __name__ == "__main__":
    unittest.main()
