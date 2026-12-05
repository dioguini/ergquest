import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.devices import domyos
from ergquest.bench.core import Bench
from ergquest.bench.server import serve
from ergquest.devices.hub import Kind


class BenchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def connect_all(self):
        found = self.bench.scan(0.1)
        for d in found:
            self.bench.connect(d["address"])
        return found

    def test_scan_recognises_devices(self):
        found = {d["name"]: d["kinds"] for d in self.connect_all()}
        self.assertEqual(found["KICKR CORE 5A2B (simulado)"], ["trainer"])
        self.assertEqual(found["Polar H10 8C3D (simulado)"], ["heart_rate"])
        self.assertEqual(found["DOMYOS-ROW-500 (simulado)"], ["domyos"])
        self.assertEqual(found["ASSIOMA51234 (simulado)"], ["power_meter"])
        links = {l["name"]: l for l in self.bench.state()["links"]}
        self.assertTrue(links["KICKR CORE 5A2B (simulado)"]["control"])          # controlo pedido ao ligar
        self.assertTrue(links["DOMYOS-ROW-500 (simulado)"]["estimated"])

    def test_erg_live_data_and_checks(self):
        self.connect_all()
        self.bench.erg("SIM:01", 230)
        self.bench.backend.emit_once()
        st = self.bench.state()
        self.assertAlmostEqual(st["live"]["power_w"], 230 / 1.04, delta=10)        # medida nos pedais (simulador: rolo +4 %)
        self.assertAlmostEqual(self.bench.hub.metric_of(Kind.TRAINER, "power_w"), 230, delta=10)
        self.assertIsNotNone(st["live"]["cadence"])
        self.assertIsNotNone(st["live"]["hr_bpm"])
        self.assertTrue(st["checks"]["bike"]["ok"] and st["checks"]["bike"]["erg"] and st["checks"]["bike"]["ranked"])
        self.assertTrue(st["checks"]["row"]["ok"])
        self.assertFalse(st["checks"]["row"]["ranked"])
        self.assertFalse(st["checks"]["run"]["ok"])
        self.bench.treadmill_action("on")
        self.assertTrue(self.bench.state()["checks"]["run"]["ok"])

    def test_capture_files(self):
        self.connect_all()
        self.bench.record(True, "resistência 5")
        self.bench.backend.emit_once()
        self.bench.write_hex("SIM:03", domyos.CH_WRITE, "f0 c8 01 b9")
        self.bench.set_marker("ritmo 24")
        self.bench.backend.emit_once()
        import time
        time.sleep(1.3)                                  # a Domyos responde às consultas de 0,5 s
        self.bench.record(False)
        d = self.bench.recorder.dir
        raw = (d / "notificacoes.csv").read_text(encoding="utf-8").splitlines()
        self.assertTrue(raw[0].startswith("t_s,aparelho"))
        self.assertTrue(any("ritmo 24" in r and "1e4d" in r for r in raw))           # notificações da Domyos
        self.assertTrue(any("ritmo 24" in r for r in raw))
        self.assertIn("escrito f0 c8 01 b9", (d / "eventos.log").read_text(encoding="utf-8"))
        self.assertIn("DOMYOS", (d / "aparelhos.json").read_text(encoding="utf-8"))

    def test_assioma_pedals_over_bluetooth(self):
        import time
        self.connect_all()
        self.bench.erg("SIM:01", 208)
        for _ in range(3):
            self.bench.backend.emit_once()
            time.sleep(0.05)
        st = self.bench.state()
        link = next(l for l in st["links"] if l["name"].startswith("ASSIOMA"))
        self.assertEqual(link["pedal_info"]["crank_mm"], 172.5)                  # pedido ao ligar
        self.assertAlmostEqual(link["reading"]["balance_left"], 48.5, delta=1.1)
        self.assertAlmostEqual(link["reading"]["cadence"], 88, delta=1)          # das pedaladas acumuladas
        self.assertEqual(st["live"]["sources"]["power_w"], link["name"])          # os pedais mandam na potência
        self.assertAlmostEqual(st["live"]["power_w"], 200, delta=5)
        self.assertIn("balance_left", st["live"]["pedals"])
        self.bench.calibrate("SIM:04")
        self.assertIn("desvio -12", self.bench.state()["power_meters"][0]["info"]["calibration"])
        with self.assertRaises(ValueError):
            self.bench.calibrate("SIM:02")                                         # a banda não calibra

    def test_domyos_protocol_and_level(self):
        import time
        self.connect_all()
        time.sleep(1.2)
        link = next(l for l in self.bench.state()["links"] if l["rower"])
        self.assertEqual(link["level"], 1)
        self.assertAlmostEqual(link["reading"]["power_w"], 72, delta=6)     # (60 + 12·1) W pela Concept2
        self.bench.set_level("SIM:03", 9)
        time.sleep(1.2)
        link = next(l for l in self.bench.state()["links"] if l["rower"])
        self.assertEqual(link["level"], 9)
        self.assertAlmostEqual(link["reading"]["power_w"], 168, delta=10)
        with self.assertRaises(ValueError):
            self.bench.set_level("SIM:01", 3)                                 # o KICKR não é um remo

    def test_http_api(self):
        httpd = serve(self.bench, 0)
        port = httpd.server_address[1]
        try:
            def call(path, body=None):
                req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.read().decode("utf-8")
            self.assertIn("Banco de testes ErgQuest", call("/"))
            call("/api/scan", {"timeout": 0.1})
            call("/api/connect", {"address": "SIM:02"})
            call("/api/treadmill", {"action": "on"})
            call("/api/treadmill", {"action": "nudge_speed", "value": 0.5})
            st = json.loads(call("/api/state"))
            self.assertEqual(st["treadmill"]["speed_kmh"], 0.5)
            self.assertEqual(len(st["links"]), 1)
            with self.assertRaises(urllib.error.HTTPError):
                call("/api/erg", {"address": "SIM:99", "watts": 100})
        finally:
            httpd.shutdown()


class AntBenchTest(unittest.TestCase):
    def setUp(self):
        import time as _t
        self.time = _t
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)

    def tearDown(self):
        self.bench.ant_stop()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def wait(self, cond, timeout=5.0):
        end = self.time.monotonic() + timeout
        while self.time.monotonic() < end:
            if cond():
                return True
            self.time.sleep(0.1)
        return False

    def test_sim_stick_channels_and_erg(self):
        self.bench.record(True, "ant")
        self.bench.ant_start()
        self.assertTrue(self.wait(lambda: "ant-fe-c-23456" in [c["address"] for c in self.bench.state()["controllables"]]))
        st = self.bench.state()
        names = {c["device"] for c in st["ant"]["channels"]}
        self.assertIn("ANT+ FE-C 23456", names)
        self.assertIn("ANT+ FC 34567", names)
        self.assertTrue(st["ant"]["running"])
        self.assertIn("ant-fe-c-23456", [c["address"] for c in st["controllables"]])
        self.bench.erg("ant-fe-c-23456", 260)
        trainer_w = lambda: self.bench.hub.metric_of(Kind.TRAINER, "power_w") or 0     # noqa: E731
        self.assertTrue(self.wait(lambda: abs(trainer_w() - 260) < 2))
        # os pedais (canal 2) têm prioridade na potência: o simulador lê 4 % abaixo do rolo
        self.assertTrue(self.wait(lambda: abs((self.bench.state()["live"]["power_w"] or 0) - 250) < 2))
        self.assertTrue(self.wait(lambda: "te_left" in self.bench.state()["live"]["pedals"]))
        self.assertEqual(self.bench.state()["live"]["pedals"]["balance_left"], 49)
        self.assertTrue(self.bench.state()["checks"]["bike"]["ok"])
        self.bench.grade("ant-fe-c-23456", 6)
        self.assertTrue(self.wait(lambda: abs(trainer_w() - 230) < 2))
        self.bench.calibrate("ant-power-45678")
        self.assertTrue(self.wait(lambda: "desvio -9" in (self.bench.ant_calibration or "")))
        self.bench.record(False)
        chans = {c["channel"]: c for c in self.bench.state()["ant"]["channels"]}
        self.assertEqual(chans[2]["device_number"], 23456)                          # o KICKR também emite potência
        self.assertIn("do rolo", chans[2]["device"])
        self.assertEqual(chans[3]["device_number"], 45678)                          # o canal que o exclui acha os pedais
        self.assertNotIn("ant-power-23456", [d.id for d in self.bench.devices()])
        raw = (self.bench.recorder.dir / "notificacoes.csv").read_text(encoding="utf-8")
        self.assertIn("ant:fe-c", raw)
        self.bench.ant_stop()
        self.assertFalse(self.bench.state()["ant"]["running"])


    def test_stopped_pedals_and_closed_channel(self):
        self.bench.ant_start()
        self.assertTrue(self.wait(lambda: 3 in self.bench.ant.channels
                                  and self.bench.ant.channels[3]["device_number"] == 45678))
        live_w = lambda: self.bench.state()["live"]["power_w"]                     # noqa: E731
        self.assertTrue(self.wait(lambda: (live_w() or 0) > 100))
        self.bench.ant.io.pedaling = False                     # pedais parados a repetir a última página
        self.assertTrue(self.wait(lambda: live_w() == 0 and self.bench.state()["live"]["cadence"] == 0, 6))
        self.bench.ant.io.pedaling = True
        self.assertTrue(self.wait(lambda: (live_w() or 0) > 100))
        self.bench.ant.io.close_channel_remotely(3)            # os pedais adormeceram e a procura acabou
        self.assertTrue(self.wait(lambda: 3 in self.bench.ant.io.open_channels))
        self.assertEqual(self.bench.ant.io.wanted[3], 45678)   # reaberto a procurar os mesmos pedais
        self.assertTrue(any("canal 3 fechou" in e for e in self.bench.events))


class AntKeyTest(unittest.TestCase):
    def test_key_is_saved_locally_and_validated(self):
        from ergquest.devices import ant
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "antplus.key"
            with self.assertRaises(ValueError):
                ant.save_network_key("12 34", key_file=f)
            k = ant.save_network_key("01 23 45 67 89 ab cd ef", key_file=f)
            self.assertEqual(k, bytes.fromhex("0123456789abcdef"))
            self.assertEqual(ant.network_key(key_file=f), k)
            self.assertEqual(ant.request_channel_id(2), ant.message(0x4D, bytes([2, 0x51])))
