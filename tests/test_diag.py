"""Diagnóstico dos aparelhos e lista dos testes com os aparelhos reais."""
import json
import tempfile
import unittest
import urllib.request
import zipfile
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.bench.diagnostic import Diagnostic, erg_response
from ergquest.bench.testes import STEPS, Checklist
from ergquest.devices import domyos
from ergquest.play.game import Game
from ergquest.play.server import serve

try:
    from .test_play import world
except ImportError:
    from test_play import world


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class DiagCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, clock=self.clock, home=self.tmp.name)
        self.bench.scan()

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def run_session(self, seconds=60, levels=True):
        b = self.bench
        d = Diagnostic(b, Path(self.tmp.name) / "diagnostico", clock=self.clock)
        d.start("teste", {"sport": "bike"})
        b.erg("SIM:01", 150)
        for i in range(seconds):
            if i == 20:
                b.erg("SIM:01", 250)
            if i == 30:
                b.erg("SIM:01", 180)
            if i == 40:
                b.grade("SIM:01", 4.5)
            if levels and i in (5, 25, 45):
                b.set_level("SIM:03", {5: 3, 25: 8, 45: 12}[i])
            b.backend.emit_once()
            if "SIM:03" in b.links:
                b.backend.write("SIM:03", domyos.CH_WRITE, domyos.POLL, False)
            d.sample({"w": 1})
            self.clock.t += 1.0
        return d, d.stop({"deliveries": 0})


class DiagnosticTest(DiagCase):
    def test_report_answers_the_questions(self):
        for a in ("SIM:01", "SIM:02", "SIM:03"):
            self.bench.connect(a)
        d, rep = self.run_session()
        devs = rep["devices"]
        kickr = next(n for n in devs if "KICKR" in n)
        self.assertEqual(devs[kickr]["kinds"], ["trainer"])
        self.assertAlmostEqual(devs[kickr]["rate_hz"], 2.0, delta=0.2)      # potência + FTMS a cada segundo
        self.assertEqual(devs[kickr]["gaps"], 0)
        polar = next(n for n in devs if "Polar" in n)
        self.assertTrue(devs[polar]["rr"])
        self.assertEqual(len(rep["erg"]["steps"]), 3)
        self.assertLessEqual(rep["erg"]["median_settle_s"], 3)
        self.assertEqual(rep["erg"]["not_reached"], 0)
        self.assertEqual(rep["grade"]["commands"], 1)
        self.assertEqual([l["level"] for l in rep["levels"]], [3, 8, 12])
        ws = [l["avg_w"] for l in rep["levels"]]
        self.assertEqual(ws, sorted(ws))                                      # mais nível, mais watts
        self.assertTrue(all(state == "ok" for state, _ in rep["findings"]), rep["findings"])
        folder = Path(rep["folder"])
        for f in ("eventos.log", "notificacoes.csv", "leituras.csv", "comandos.csv", "jogo.csv",
                  "relatorio.txt", "relatorio.json"):
            self.assertTrue((folder / f).exists(), f)
        text = (folder / "relatorio.txt").read_text(encoding="utf-8")
        self.assertIn("ERG — alvo a alvo", text)
        self.assertIn("nível 12", text)
        cmds = (folder / "comandos.csv").read_text(encoding="utf-8")
        self.assertIn(",erg,250.0,", cmds)
        self.assertIn(",declive,4.5,", cmds)
        self.assertIn(",nivel,8.0,", cmds)
        self.assertIn("05 fa 00", cmds)                                       # os bytes do ERG de 250 W
        # o banco de testes volta a ser o que era
        self.assertNotIn("erg", self.bench.__dict__)
        self.assertNotIn("write", self.bench.backend.__dict__)
        self.assertNotEqual(self.bench.recorder.dir, folder)
        # sessões e relatório
        sid = folder.name
        self.assertEqual(d.sessions()[0]["id"], sid)
        self.assertEqual(d.report(sid)["seconds"], 60.0)
        with self.assertRaises(ValueError):
            d.report("../segredos")

    def test_zip_has_no_addresses_nor_serials(self):
        self.bench.connect("SIM:01")
        b = self.bench
        d = Diagnostic(b, Path(self.tmp.name) / "diagnostico", clock=self.clock)
        d.start("teste")
        b.recorder.raw("ANT+ rolo 54321", "ANT+", "fe-c", bytes.fromhex("50ffff0112345678"))   # página 80
        b.recorder.raw("ANT+ rolo 54321", "ANT+", "fe-c", bytes.fromhex("10190000000000ff"))
        for _ in range(10):
            b.backend.emit_once()
            self.clock.t += 1
        rep = d.stop()
        z = zipfile.ZipFile(rep["zip"])
        everything = "".join(z.read(n).decode("utf-8") for n in z.namelist())
        self.assertNotIn("SIM:01", everything)
        self.assertNotIn("54321", everything)
        self.assertNotIn("5A2B", everything)                                  # o sufixo do nome do KICKR
        self.assertNotIn("50 ff ff 01", everything)
        self.assertIn("página de identificação omitida", everything)
        self.assertIn("10 19 00", everything)
        self.assertIn("aparelho-", everything)
        self.assertIn("SIM:01", (Path(rep["folder"]) / "notificacoes.csv").read_text(encoding="utf-8"))  # só no .zip

    def test_trouble_is_reported(self):
        self.bench.connect("SIM:01")
        b = self.bench
        d = Diagnostic(b, Path(self.tmp.name) / "diagnostico", clock=self.clock)
        d.start("teste")
        b.erg("SIM:01", 200)
        for i in range(40):
            if i < 10 or i > 25:                                              # 15 s sem dados
                b.backend.emit_once()
            self.clock.t += 1
        b.log("KICKR: resposta ao comando 0x05: comando não suportado")
        b.log("KICKR: não consegui ler 2ad2 (00 01): curto demais")
        rep = d.stop()
        states = dict((t.split(":")[0], s) for s, t in rep["findings"])
        self.assertIn("aviso", [s for s, t in rep["findings"] if "falha" in t])
        self.assertTrue(any(s == "problema" and "não consegui ler" in t for s, t in rep["findings"]))
        self.assertTrue(any("recusou" in t and "ERG (watts)" in t for s, t in rep["findings"]))
        self.assertTrue(states)

    def test_erg_response_slow_trainer(self):
        cmds = [(0.0, "rolo", "erg", 150), (30.0, "rolo", "erg", 300)]
        power = [(float(t), 150 if t < 30 else min(300, 150 + 15 * (t - 30))) for t in range(0, 80)]
        r = erg_response(cmds, power)
        self.assertEqual(r["steps"][1]["to"], 300)
        self.assertAlmostEqual(r["steps"][1]["settle_s"], 11, delta=2)       # sobe 15 W/s: ~10 s + 3 leituras
        r = erg_response(cmds, [(float(t), 150) for t in range(80)])
        self.assertEqual(r["not_reached"], 1)


class ChecklistTest(DiagCase):
    def test_steps_marked_from_report_and_by_hand(self):
        for a in ("SIM:01", "SIM:02", "SIM:03"):
            self.bench.connect(a)
        _, rep = self.run_session()
        c = Checklist(Path(self.tmp.name) / "testes.json")
        passed = c.update_from(rep, "s1")
        self.assertIn("Ligar o rolo", passed)
        self.assertIn("Os níveis mudam por Bluetooth", passed)
        items = {i["id"]: i for g in c.view()["groups"] for i in g["items"]}
        self.assertEqual(items["rolo-ligar"]["state"], "feito")
        self.assertEqual(items["remo-niveis"]["state"], "confirmar")          # os dados dizem que sim; falta sentir
        self.assertEqual(items["rolo-erg"]["state"], "feito")                 # 3 alvos, todos alcançados
        self.assertEqual(items["fc-estavel"]["state"], "por_fazer")           # só 1 minuto
        self.assertIn("W", items["remo-niveis"]["evidence"])
        c.tick("remo-niveis", True, "nível 12 bem mais pesado")
        c.tick("remo-watts", True, "jogo 150 W / Domyos 146 W")
        c2 = Checklist(Path(self.tmp.name) / "testes.json")                   # fica gravado
        items = {i["id"]: i for g in c2.view()["groups"] for i in g["items"]}
        self.assertEqual(items["remo-niveis"]["state"], "feito")
        self.assertEqual(items["remo-watts"]["note"], "jogo 150 W / Domyos 146 W")
        # um resultado pior depois de um bom não apaga o bom
        bad = {**rep, "devices": {k: {**v, "gaps": 3} for k, v in rep["devices"].items()}}
        c2.update_from(bad, "s2")
        items = {i["id"]: i for g in c2.view()["groups"] for i in g["items"]}
        self.assertEqual(items["rolo-ligar"]["state"], "feito")
        text = c2.text()
        self.assertIn("✔ Ligar o rolo", text)
        self.assertIn("nota: jogo 150 W / Domyos 146 W", text)
        z = zipfile.ZipFile(__import__("io").BytesIO(c2.bundle(Path(self.tmp.name) / "diagnostico")))
        self.assertIn("testes.txt", z.namelist())
        self.assertTrue(any(n.startswith("gravacoes/diagnostico-") for n in z.namelist()))
        with self.assertRaises(ValueError):
            c2.tick("nao-existe", True)
        self.assertEqual(len({s.id for s in STEPS}), len(STEPS))

    def test_failure_shows(self):
        c = Checklist(Path(self.tmp.name) / "testes.json")
        rep = {"devices": {"rolo": {"kinds": ["trainer"], "notifications": 50, "rate_hz": 1.0, "gaps": 4,
                                    "max_gap_s": 6.0, "power_w": {"avg": 150, "max": 200, "zeros_pct": 0}}}}
        c.update_from(rep)
        items = {i["id"]: i for g in c.view()["groups"] for i in g["items"]}
        self.assertEqual(items["rolo-ligar"]["state"], "falhou")
        self.assertIn("4 falha", items["rolo-ligar"]["evidence"])


class GameDiagTest(DiagCase):
    def test_ride_with_option_records_and_reports(self):
        b = self.bench
        b.connect("SIM:01")
        b.connect("SIM:02")
        g = Game(b, Path(self.tmp.name), world=world(), open_all=True)
        g._ensure_loop = lambda: None
        g.diag.clock = self.clock
        try:
            g.options.update({"diagnostico": True})
            g.start("Praça do Comércio", mode="aparelhos", sport="bike")
            self.assertTrue(g.diag.active)
            for i in range(120):
                b.backend.emit_once()
                self.clock.t += 0.5
                g.tick(self.clock.t)
            res = g.stop()
            self.assertFalse(g.diag.active)
            dg = res["diagnostic"]
            self.assertTrue(Path(dg["zip"]).exists())
            self.assertIn("Ligar o rolo", dg["passed"])
            folder = Path(g.diag.root) / dg["id"]
            rows = (folder / "jogo.csv").read_text(encoding="utf-8").splitlines()
            self.assertGreater(len(rows), 50)
            self.assertIn("declive_rolo", rows[0])
            rep = json.loads((folder / "relatorio.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["info"]["sport"], "bike")
            self.assertGreater(rep["grade"].get("commands", 0), 0)            # o declive foi pedido ao rolo
            # sem a opção: nada grava
            g.options.update({"diagnostico": False})
            g.start("Praça do Comércio", mode="aparelhos", sport="bike")
            self.assertFalse(g.diag.active)
            g.stop()
            # à mão, com o servidor
            httpd = serve(g, 0)
            port = httpd.server_address[1]
            try:
                def post(path, body):
                    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST",
                                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
                    return json.loads(urllib.request.urlopen(req).read())["result"]
                get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{port}{path}").read()
                self.assertTrue(post("/api/diagnostico", {"on": True})["active"])
                for _ in range(5):
                    b.backend.emit_once()
                    self.clock.t += 1
                r = post("/api/diagnostico", {"on": False})
                self.assertFalse(r["active"])
                v = json.loads(get("/api/diagnostico"))
                self.assertEqual(len(v["sessions"]), 2)
                self.assertGreater(v["checklist"]["total"], 10)
                sid = v["sessions"][0]["id"]
                self.assertIn("text", json.loads(get(f"/api/diagnostico/relatorio?id={sid}")))
                self.assertEqual(get(f"/api/diagnostico/zip?id={sid}")[:2], b"PK")
                self.assertEqual(get("/api/testes/tudo.zip")[:2], b"PK")
                c = post("/api/testes/marcar", {"id": "geral-fit", "done": True, "note": "abre no intervals"})
                self.assertIn("geral-fit", [i["id"] for gr in c["groups"] for i in gr["items"] if i["state"] == "feito"])
                self.assertEqual(post("/api/testes/repor", {})["done"], 0)
            finally:
                httpd.shutdown()
                httpd.server_close()
        finally:
            g.close()


if __name__ == "__main__":
    unittest.main()
