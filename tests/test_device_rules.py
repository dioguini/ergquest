"""Regras dos aparelhos: valores inválidos, pedais parados, prioridades, aparelhos perdidos."""
import struct
import tempfile
import time
import unittest

from ergquest.devices import ant, ble, sim
from ergquest.devices.hub import Device, Hub, Kind
from ergquest.devices.stall import StallDetector


class BluetoothRulesTest(unittest.TestCase):
    def test_short_packets_do_not_crash(self):
        r = ble.parse_indoor_bike(bytes([0x44, 0x00, 0x10]))       # velocidade cortada a meio
        self.assertIsNone(r.speed_mps)
        self.assertIsNone(ble.parse_cycling_power(b"\x00").power_w)

    def test_rower_resistance_kcal_and_feature(self):
        data = struct.pack("<HBHhHHB", 0x0080 | 0x0100, 48, 120, 80, 55, 600, 10)
        r = ble.parse_rower(data)
        self.assertEqual((r.cadence, r.stroke_count, r.extra["resistance"], r.extra["kcal"]), (24, 120, 8, 55))
        f = ble.parse_ftms_feature(struct.pack("<II", (1 << 1) | (1 << 14), (1 << 3) | (1 << 13)))
        self.assertEqual((f["cadence"], f["power"], f["erg"], f["sim"], f["spindown"]), (True, True, True, True, False))
        self.assertFalse(ble.parse_ftms_feature(b"\x00")["erg"])
        self.assertEqual(ble.cmd_target_resistance(8), bytes([0x04, 80]))
        self.assertIn("controlo não permitido", ble.response_text(0x05, 0x05))

    def test_cadence_noise_and_csc(self):
        self.assertIsNone(ble.cadence_from_crank((0, 0), (10, 1024)))           # 600 rpm: ruído
        self.assertIsNone(ble.cadence_from_crank((5, 100), (5, 100)))           # notificação repetida
        r = ble.parse_csc(struct.pack("<BIHHH", 0x03, 100, 1024, 50, 1024))
        self.assertEqual((r.extra["csc_wheel"], r.extra["crank"]), ((100, 1024), (50, 1024)))
        self.assertAlmostEqual(ble.speed_from_wheel((100, 0), (104, 1024)), 4 * ble.WHEEL_M)
        self.assertEqual(ble.classify([ble.SVC_CSC]), ["speed_cadence"])

    def test_stall_detector(self):
        now = [0.0]
        st = StallDetector(clock=lambda: now[0])
        self.assertTrue(st.fresh("c", 1))
        now[0] = 2.9
        self.assertTrue(st.fresh("c", 1))
        now[0] = 3.1
        self.assertFalse(st.fresh("c", 1))
        self.assertTrue(st.fresh("c", 2))


class AntRulesTest(unittest.TestCase):
    def test_invalid_values(self):
        self.assertIsNone(ant.decode_hr(sim.ant_hr(0)).hr_bpm)
        self.assertIsNone(ant.decode_hr(bytes([0x84, 0, 0, 0, 0, 0, 0, 0xFF])).hr_bpm)
        self.assertEqual(ant.decode_hr(bytes([0x84, 0, 0, 0, 0, 0, 0, 140])).hr_bpm, 140)
        self.assertIsNone(ant.decode_fec(sim.ant_fec_trainer(0x0FFF, 90)).power_w)
        g = ant.decode_fec(bytes([0x10, 25, 40, 0, 0xFF, 0xFF, 0xFF, 0]))
        self.assertEqual((g.speed_mps, g.hr_bpm), (None, None))
        t = ant.decode_fec(bytes([0x19, 7, 90, 0, 0, 200, 0x10, 0]))
        self.assertTrue(t.extra["calibration_needed"])
        self.assertIsNone(ant.decode_power(bytes([0x10, 1, 0xFF, 90, 0, 0, 0xFF, 0xFF])).power_w)

    def test_combined_smoothness_and_torque(self):
        r = ant.decode_power(bytes([0x13, 3, 150, 152, 46, 0xFE, 0xFF, 0xFF]))
        self.assertEqual((r.extra["te_left"], r.extra["ps_combined"]), (75, 23))
        self.assertNotIn("ps_left", r.extra)
        a = ant.decode_power(bytes([0x12, 10, 0, 90, 0, 0]) + struct.pack("<H", 1000))
        b = ant.decode_power(bytes([0x12, 12, 0, 90, 0, 0]) + struct.pack("<H", 3560))
        self.assertAlmostEqual(ant.torque_from_crank(a.extra["crank_torque"], b.extra["crank_torque"]), 40.0)

    def test_exclusion_list_and_reopen(self):
        frames = ant.open_channel(3, ant.PROFILES["power"], exclude=(23456,))
        ids = [ant.parse_messages(f)[0][0][0] for f in frames]
        self.assertIn(ant.MSG_ADD_TO_LIST, ids)
        self.assertIn(ant.MSG_CONFIG_LIST, ids)
        re = ant.reopen_channel(3, ant.PROFILES["power"], 45678)
        msgs = [ant.parse_messages(f)[0][0] for f in re]
        self.assertEqual(msgs[0][0], ant.MSG_UNASSIGN)
        self.assertIn((ant.MSG_SEARCH_TIMEOUT, bytes([3, ant.SEARCH_FOREVER])), msgs)
        self.assertEqual(ant.parse_channel_id(struct.pack("<BHBB", 3, 45678, 0x8B, 5)), (3, 45678, 11))


class HubRulesTest(unittest.TestCase):
    def test_ant_wins_ties_and_lost_devices(self):
        now = [0.0]
        pm_ble = Device("b", "Assioma (Bluetooth)", Kind.POWER_METER, "ble")
        pm_ant = Device("a", "Assioma (ANT+)", Kind.POWER_METER, "ant")
        hub = Hub([pm_ble, pm_ant], clock=lambda: now[0])
        hub.feed("a", ble.Reading(power_w=200))
        now[0] = 0.5
        hub.feed("b", ble.Reading(power_w=205))                 # mais recente, mas por Bluetooth
        self.assertEqual(hub.live().sources["power_w"], "Assioma (ANT+)")
        self.assertEqual(hub.lost_and_back(), ([], []))
        now[0] = 5.2
        hub.feed("b", ble.Reading(power_w=210))
        self.assertEqual(hub.live().power_w, 210)               # o ANT+ calou-se: fica o Bluetooth
        self.assertEqual(hub.lost_and_back(), (["Assioma (ANT+)"], []))
        self.assertEqual(hub.lost_and_back(), ([], []))         # avisa uma vez
        hub.feed("a", ble.Reading(power_w=201))
        self.assertEqual(hub.lost_and_back(), ([], ["Assioma (ANT+)"]))


class BenchBluetoothRulesTest(unittest.TestCase):
    def test_stopped_pedals_go_to_zero_and_features(self):
        from ergquest.bench.backend import SimBackend
        from ergquest.bench.core import Bench
        with tempfile.TemporaryDirectory() as d:
            bench = Bench(lambda log: SimBackend(log, period=3600), d, home=d)
            try:
                for dev in bench.scan(0.1):
                    bench.connect(dev["address"])
                kickr = next(l for l in bench.state()["links"] if l["name"].startswith("KICKR"))
                self.assertTrue(kickr["features"]["erg"] and kickr["features"]["sim"])
                self.assertTrue(any("aceita ERG" in e for e in bench.events))
                bench.backend.emit_once()
                bench.backend.emit_once()
                self.assertGreater(bench.state()["live"]["power_w"], 100)
                bench.backend.pedaling = False
                bench.backend.emit_once()
                time.sleep(3.2)
                bench.backend.emit_once()
                live = bench.state()["live"]
                self.assertEqual((live["power_w"], live["cadence"]), (0, 0))      # parado: zero, não o último valor
            finally:
                bench.backend.close()
                bench.recorder.close()


if __name__ == "__main__":
    unittest.main()
