"""Pedais de potência (Favero Assioma Duo): Bluetooth, ANT+, equalização com o rolo e .fit."""
import struct
import tempfile
import time
import unittest

from ergquest.devices import ant, ble, pedals
from ergquest.devices.hub import Device, Hub, Kind
from ergquest.shared import fit
from ergquest.training import metrics
from ergquest.training.blocks import Block, Context, Workout
from ergquest.training.equipment import ATHLETE_DEFAULT
from ergquest.training.live import LiveTraining, Reading


class BluetoothTest(unittest.TestCase):
    def test_cps_measurement_with_balance_and_crank(self):
        r = ble.parse_cycling_power(pedals.sim_cps(250, (10, 2048), 48.5))
        self.assertEqual(r.power_w, 250)
        self.assertEqual(r.extra["balance_left"], 48.5)
        self.assertEqual(r.extra["crank"], (10, 2048))
        self.assertAlmostEqual(ble.cadence_from_crank((9, 1350), (10, 2048)), 88.0, delta=0.1)

    def test_control_point(self):
        self.assertEqual(pedals.cmd_offset_compensation(), b"\x0c")
        ok = pedals.parse_control_response(bytes([0x20, 0x0C, 0x01]) + struct.pack("<h", -12))
        self.assertEqual((ok["ok"], ok["offset"]), (True, -12))
        self.assertIn("desvio -12", pedals.response_text(ok))
        crank = pedals.parse_control_response(bytes([0x20, 0x05, 0x01]) + struct.pack("<H", 345))
        self.assertEqual(crank["crank_mm"], 172.5)
        bad = pedals.parse_control_response(bytes([0x20, 0x0C, 0x04]))
        self.assertIn("falhou", pedals.response_text(bad))
        self.assertIsNone(pedals.parse_control_response(b"\x01\x02"))

    def test_recognised_by_name(self):
        self.assertTrue(pedals.looks_like("ASSIOMA51234"))
        self.assertFalse(pedals.looks_like("KICKR CORE"))
        self.assertEqual(ble.classify([ble.SVC_CP]), ["power_meter"])


class AntTest(unittest.TestCase):
    def test_power_page_balance(self):
        r = ant.decode_power(pedals.sim_ant_power(240, 90, 49, 1, 1000))
        self.assertEqual((r.power_w, r.cadence, r.extra["balance_left"]), (240, 90, 49))
        right = bytearray(pedals.sim_ant_power(240, 90, 0, 1, 1000))
        right[2] = 0x80 | 52                                      # 52 % da direita → 48 % da esquerda
        self.assertEqual(ant.decode_power(bytes(right)).extra["balance_left"], 48)
        none = bytearray(right)
        none[2] = 0xFF
        self.assertNotIn("balance_left", ant.decode_power(bytes(none)).extra)

    def test_te_ps_and_calibration(self):
        r = ant.decode_power(pedals.sim_ant_te_ps(78, 80.5, 22, 24))
        self.assertEqual((r.extra["te_left"], r.extra["te_right"], r.extra["ps_left"], r.extra["ps_right"]),
                         (78, 80.5, 22, 24))
        self.assertEqual(pedals.ant_page_calibration()[:2], b"\x01\xaa")
        cal = ant.decode_power(bytes([0x01, 0xAC, 0, 0xFF, 0xFF, 0xFF]) + struct.pack("<h", -9))
        self.assertEqual(cal.extra["calibration"], {"ok": True, "offset": -9})


class HubTest(unittest.TestCase):
    def test_pedals_win_power_and_balance(self):
        now = [0.0]
        kickr = Device("k", "KICKR", Kind.TRAINER, "ble", "k", True)
        assioma = Device("a", "ASSIOMA", Kind.POWER_METER, "ble", "a")
        hub = Hub([kickr, assioma], clock=lambda: now[0])
        hub.feed("k", ble.Reading(power_w=260, cadence=90))
        hub.feed("a", ble.parse_cycling_power(pedals.sim_cps(250, (1, 1), 49)))
        live = hub.live("bike")
        self.assertEqual((live.power_w, live.sources["power_w"]), (250, "ASSIOMA"))
        self.assertEqual(live.pedals["balance_left"], 49)
        self.assertEqual(hub.metric_of(Kind.TRAINER, "power_w"), 260)
        self.assertEqual(hub.live("row").pedals, {})              # no remo os pedais não contam
        now[0] = 10
        self.assertEqual(hub.live().pedals, {})                   # dados velhos não contam


class PowerMatchTest(unittest.TestCase):
    def test_converges_and_is_limited(self):
        pm = pedals.PowerMatch()
        for _ in range(30):
            pm.feed(208, 200)                                     # o rolo lê 4 % a mais
        self.assertAlmostEqual(pm.ratio, 1.04, places=3)
        self.assertEqual(pm.offset_w_per_100, 4.0)
        self.assertEqual(pm.command(200, None, True), 208)
        self.assertEqual(pm.command(250, 208, True), 260)         # bloco novo: salta logo
        self.assertEqual(pm.command(200, 190, False), 195)        # depois corrige aos poucos (5 W)
        for _ in range(60):
            pm.feed(300, 200)
        self.assertAlmostEqual(pm.ratio, 1.15)                    # limitado a ±15 %
        pm2 = pedals.PowerMatch()
        pm2.feed(30, 30)                                          # a soltar as pernas: ignora
        pm2.feed(None, 200)
        self.assertEqual(pm2.ratio, 1.0)


class LiveAndFitTest(unittest.TestCase):
    def test_pedal_metrics_and_fit_fields(self):
        from garmin_fit_sdk import Decoder, Stream
        w = Workout("x", "bike", "erg", [Block(dur=30, lo=80)])
        lt = LiveTraining(w, Context(ftp_w=250), ATHLETE_DEFAULT[0], wall_clock=lambda: 1.7e9)
        for t in range(31):
            lt.step(float(t), Reading(200, 140, 90, 9.0, None,
                                      pedals={"balance_left": 48.0, "te_left": 78.0, "te_right": 80.5,
                                              "ps_left": 22.0, "ps_right": 24.5}))
        s = lt.stats
        self.assertEqual(metrics.formatted("balance", s), "48/52")
        self.assertEqual(metrics.formatted("avg_balance", s), "48/52")
        self.assertEqual(metrics.formatted("torque_eff", s), "78/80")
        self.assertEqual(metrics.formatted("pedal_smooth", s), "22/24")
        with tempfile.TemporaryDirectory() as d:
            path = lt.finish(d)
            msgs, errors = Decoder(Stream.from_file(str(path))).read(convert_types_to_strings=False)
        self.assertEqual(errors, [])
        rec = msgs["record_mesgs"][5]
        self.assertEqual(rec["power"], 200)
        self.assertEqual(rec["left_right_balance"], 0x80 | 52)    # 52 % da perna direita
        self.assertEqual((rec["left_torque_effectiveness"], rec["right_torque_effectiveness"]), (78.0, 80.5))
        self.assertEqual((rec["left_pedal_smoothness"], rec["right_pedal_smoothness"]), (22.0, 24.5))

    def test_fit_without_pedals_has_no_balance(self):
        from garmin_fit_sdk import Decoder, Stream
        with tempfile.TemporaryDirectory() as d:
            p = fit.write_activity(f"{d}/a.fit", "bike", [fit.Sample(1.7e9 + i, power_w=150) for i in range(5)])
            msgs, errors = Decoder(Stream.from_file(str(p))).read()
        self.assertEqual(errors, [])
        self.assertNotIn("left_right_balance", msgs["record_mesgs"][0])


class BenchPowerMatchTest(unittest.TestCase):
    """KICKR em ERG + Assioma no banco simulado: o alvo é cumprido nos pedais."""

    def test_erg_target_measured_at_pedals(self):
        from ergquest.bench.backend import SimBackend
        from ergquest.bench.core import Bench
        with tempfile.TemporaryDirectory() as d:
            bench = Bench(lambda log: SimBackend(log, period=3600), d, home=d)
            try:
                for dev in bench.scan(0.1):
                    bench.connect(dev["address"])
                desk = bench.desk
                saved = desk.save_workout({**Workout("ERG 200", "bike", "erg", [Block(dur=600, lo=80)]).to_dict(),
                                           "id": ""})                   # FTP 250 → 200 W
                desk.start(saved["id"], "kickr-core", thread=False)
                for t in range(90):
                    bench.backend.emit_once()
                    desk.step(1000.0 + t)
                st = bench.state()
                pm = st["training"]["power_match"]
                self.assertAlmostEqual(pm["ratio"], 1.04, delta=0.015)       # arredondado a 2 casas, com o ruído dos aparelhos simulados
                self.assertAlmostEqual(pm["sent"], 208, delta=3)         # o rolo recebe mais 4 %
                self.assertAlmostEqual(st["live"]["power_w"], 200, delta=8)   # e os pedais marcam o alvo
                self.assertTrue(any("ERG 20" in e for e in bench.events))
                desk.stop()
                desk.start(saved["id"], "kickr-core", thread=False, power_match=False)
                self.assertIsNone(bench.state()["training"]["power_match"])
                desk.stop()
            finally:
                bench.backend.close()
                bench.recorder.close()
                time.sleep(0.05)


if __name__ == "__main__":
    unittest.main()
