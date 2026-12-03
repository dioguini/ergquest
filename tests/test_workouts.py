"""Componente de treino: blocos, formatos, biblioteca, ERG por resistência, execução, métricas e layouts."""
import json
import random
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from ergquest.devices import domyos
from ergquest.training import athlete, equipment, formats, layouts, metrics, rowing
from ergquest.training.blocks import Block, Context, Repeat, Workout, estimate, starters
from ergquest.training.equipment import ATHLETE_DEFAULT, Equipment
from ergquest.training.library import Library
from ergquest.training.live import LiveTraining, Reading
from ergquest.training.resistance_erg import ErgByResistance
from ergquest.training.session import TrainingRun

EQ = {e.id: e for e in ATHLETE_DEFAULT}


class RowingTest(unittest.TestCase):
    def test_concept2_formulas(self):
        self.assertAlmostEqual(rowing.watts_from_pace(120), 202.5, delta=0.1)       # 2:00/500 m ≈ 203 W
        self.assertAlmostEqual(rowing.pace_from_watts(202.5), 120, delta=0.05)
        self.assertEqual(rowing.kcal_per_hour(200), 1100)
        self.assertAlmostEqual(rowing.kcal_total(200 * 3600, 3600), 1100)
        self.assertEqual(rowing.pace_text(125.3), "2:05.3")
        self.assertEqual(rowing.parse_pace("2:05.3"), 125.3)


class DomyosTest(unittest.TestCase):
    def test_frames_and_status(self):
        self.assertEqual(domyos.POLL.hex(), "f0ac9c")
        cmd = domyos.cmd_resistance(9)
        self.assertTrue(domyos.valid(cmd))
        self.assertEqual((len(cmd), cmd[10]), (23, 9))
        self.assertEqual(domyos.cmd_resistance(40)[10], 15)                 # limitado ao nível 15
        self.assertEqual([len(c) for c in domyos.chunks(cmd)], [20, 3])
        r = domyos.parse_status(domyos.build_status(strokes=120, pace_s=120, spm=24, distance_dm=12345, level=7, hr=150))
        self.assertAlmostEqual(r.power_w, 202.5, delta=0.2)
        self.assertEqual((r.stroke_count, r.distance_m, r.hr_bpm, r.extra["resistance"]), (120, 1234.5, 150, 7))
        self.assertIsNone(domyos.parse_status(b"\xf0\xac\x9c"))


class BlocksTest(unittest.TestCase):
    def test_flat_repeat_ramp_and_json(self):
        w = Workout("x", "bike", "erg", [Block("warmup", dur=600, lo=50, hi=70),
                                         Repeat(3, [Block(dur=60, lo=120), Block("rest", dur=60, lo=50)])])
        self.assertEqual(len(w.flat()), 7)
        self.assertEqual(w.flat()[0].at(0.5), 60)
        back = Workout.from_dict(json.loads(json.dumps(w.to_dict())))
        self.assertEqual(back.to_dict(), w.to_dict())

    def test_validation(self):
        with self.assertRaises(ValueError):
            Workout("x", "swim", items=[Block()]).validate()
        with self.assertRaises(ValueError):
            Workout("x", "bike").validate()
        with self.assertRaises(ValueError):
            Workout("x", "row", items=[Block(resistance=0)]).validate()

    def test_context_views(self):
        row, run = Context("row", row_ftp_w=200), Context("run", run_pace_s_km=300)
        self.assertEqual(row.watts(100), 200)
        self.assertAlmostEqual(row.pace(100), rowing.pace_from_watts(200))
        self.assertEqual(run.speed_kmh(100), 12.0)
        self.assertIn("/500 m", row.text(90))
        self.assertAlmostEqual(run.pct_from_pace(250), 120)

    def test_estimate(self):
        w = Workout("1h limiar", "bike", items=[Block(dur=3600, lo=100)])
        e = estimate(w, Context())
        self.assertEqual((e["seconds"], e["tss"], e["if"]), (3600, 100.0, 1.0))
        self.assertEqual(e["zones"][3], 3600)


class FormatsTest(unittest.TestCase):
    ZWO = """<workout_file><name>Z</name><workout>
      <Warmup Duration="300" PowerLow="0.5" PowerHigh="0.75"/>
      <IntervalsT Repeat="3" OnDuration="60" OffDuration="60" OnPower="1.2" OffPower="0.5"/>
      <SteadyState Duration="600" Power="0.9" Cadence="90"/>
      <FreeRide Duration="120"/></workout></workout_file>"""

    def test_zwo_roundtrip(self):
        w = formats.import_text("z.zwo", self.ZWO, Context())
        self.assertEqual(w.name, "Z")
        self.assertEqual(sum(b.dur for b in w.flat()), 300 + 360 + 600 + 120)
        again = formats.parse_zwo(formats.export(w, "zwo", Context()))
        self.assertEqual([(b.dur, b.lo) for b in again.flat()], [(b.dur, b.lo) for b in w.flat()])

    def test_erg_file_uses_ftp(self):
        w = Workout("e", "bike", items=[Block(dur=600, lo=80)])
        text = formats.export(w, "erg", Context(ftp_w=300))
        self.assertIn("FTP = 300", text)
        self.assertIn("240", text)
        back = formats.import_text("e.erg", text, Context(ftp_w=300))
        self.assertAlmostEqual(back.flat()[0].lo, 80, delta=0.5)

    def test_unsafe_and_unsupported(self):
        with self.assertRaises(ValueError):
            formats.import_text("x.zwo", '<!DOCTYPE x [<!ENTITY a "b">]><workout_file/>', Context())
        with self.assertRaises(ValueError):
            formats.import_text("x.fit", "", Context())
        with self.assertRaises(ValueError):
            formats.export(starters()[1], "zwo", Context())          # remo não vai para .zwo


class LibraryTest(unittest.TestCase):
    def test_seed_save_delete(self):
        with tempfile.TemporaryDirectory() as d:
            lib = Library(d)
            self.assertEqual(len(lib.all()), len(starters()))
            w = lib.save(Workout("meu", "row", "manual", [Block(dur=60, lo=80, resistance=5)]))
            self.assertEqual(lib.get(w.id).flat()[0].resistance, 5)
            self.assertEqual(len(lib.all("row")), 3)
            (Path(d) / "estragado.json").write_text("{", encoding="utf-8")
            self.assertEqual(len(lib.all()), len(starters()) + 1)     # o estragado ignora-se
            lib.delete(w.id)
            with self.assertRaises(ValueError):
                lib.get("../fora")


def rower(level, rng):
    """Remador simulado na Domyos: a potência sobe com o nível (≈ 12 W por nível)."""
    return (60 + 12 * level) * rng.uniform(0.92, 1.08)


class ResistanceErgTest(unittest.TestCase):
    def test_starts_at_level_1_and_converges_gradually(self):
        rng = random.Random(3)
        c = ErgByResistance(15, threshold_w=200)
        self.assertEqual(c.level, 1)
        c.set_target(168, 0)
        changes = []
        for t in range(0, 300):
            new = c.update(float(t), rower(c.level, rng))
            if new is not None:
                changes.append((t, new))
        self.assertTrue(changes)
        self.assertGreaterEqual(changes[0][0], 20)                         # espera a habituação
        steps = [b - a for (_, a), (_, b) in zip([(0, 1)] + changes, changes)]
        self.assertTrue(all(abs(s) <= 2 for s in steps))                   # sobe aos poucos
        self.assertIn(c.level, (8, 9, 10))
        avg = sum(rower(c.level, random.Random(0)) for _ in range(50)) / 50
        self.assertLessEqual(abs(avg - 168), 3 * c.band_w)

    def test_band_avoids_changes(self):
        c = ErgByResistance(15, threshold_w=200, tolerance_pct=10, level=5)
        c.set_target(125, 0)
        for t in range(0, 120):
            self.assertIsNone(c.update(float(t), 120 + (t % 3)))           # 120 W dentro de ±20 W

    def test_stopped_athlete_does_not_move_level(self):
        c = ErgByResistance(15, threshold_w=200)
        c.set_target(200, 0)
        self.assertTrue(all(c.update(float(t), 5.0) is None for t in range(100)))
        self.assertEqual(c.level, 1)

    def test_learns_and_jumps_on_new_block(self):
        c = ErgByResistance(15, threshold_w=200, level=1)
        c.learned = {2: 84.0, 8: 156.0}
        self.assertEqual(c.predict(168), 9)
        self.assertEqual(c.set_target(168, 0), 7)                          # salto máximo de 6
        self.assertEqual(c.log[-1][2], "novo bloco: nível previsto")


class SessionTest(unittest.TestCase):
    def test_ftms_erg_sends_watts_once_per_change(self):
        w = Workout("x", "bike", "erg", [Block(dur=60, lo=100), Block(dur=60, lo=50)])
        run = TrainingRun(w, Context(ftp_w=200), EQ["kickr-core"])
        cmds = [c for t in range(0, 120) for c in run.tick(float(t), 200).commands]
        self.assertEqual([(c.kind, c.value) for c in cmds], [("erg_watts", 200), ("erg_watts", 100)])
        self.assertTrue(run.tick(121.0).finished)

    def test_manual_levels_on_domyos_follow_blocks(self):
        run = TrainingRun(starters()[2], Context("row"), EQ["domyos-500b"])
        levels = [c.value for t in range(0, 2000) for c in run.tick(float(t), 150).commands if c.kind == "level"]
        self.assertEqual(levels[:4], [3, 8, 3, 8])

    def test_dumb_trainer_gets_prompts_not_commands(self):
        w = Workout("x", "bike", "manual", [Block(dur=60, lo=60, resistance=2), Block(dur=60, lo=90, resistance=4)])
        run = TrainingRun(w, Context(), EQ["rolo-classico"])
        ticks = [run.tick(float(t), None) for t in range(0, 120)]
        self.assertFalse(any(t.commands for t in ticks))
        self.assertEqual([t.prompt for t in ticks if t.prompt], ["põe o rolo no nível 2 de 5", "põe o rolo no nível 4 de 5"])
        with self.assertRaises(ValueError):
            TrainingRun(Workout("e", "bike", "erg", [Block()]), Context(), EQ["rolo-classico"])   # sem potência, sem ERG

    def test_treadmill_prompts_capped_to_athlete_machine(self):
        w = Workout("x", "run", "manual", [Block(dur=120, lo=150, incline=12)])
        run = TrainingRun(w, Context("run", run_pace_s_km=240), EQ["passadeira"])
        prompts = [t.prompt for t in (run.tick(float(s)) for s in range(0, 60)) if t.prompt]
        self.assertTrue(prompts)
        self.assertIn("18", prompts[0])                                     # 22,5 km/h pedidos → 18 máx.

    def test_sport_mismatch(self):
        with self.assertRaises(ValueError):
            TrainingRun(starters()[0], Context(), EQ["domyos-500b"])


class EquipmentAthleteTest(unittest.TestCase):
    def test_defaults_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "eq.json"
            items = equipment.load(p)
            self.assertEqual({e.id for e in items}, set(EQ))
            self.assertTrue(EQ["domyos-500b"].erg_possible)
            self.assertFalse(EQ["passadeira"].erg_possible)
            with self.assertRaises(ValueError):
                equipment.save([Equipment("x", "x", "row", "ble_levels", levels=1)], p)
            a = athlete.Athlete(ftp_w=280, row_ftp_w=230)
            athlete.save(a, Path(d) / "a.json")
            self.assertEqual(athlete.load(Path(d) / "a.json").context("row").watts(100), 230)


class MetricsLayoutsTest(unittest.TestCase):
    def test_catalog_and_values(self):
        row = {m.id for m in metrics.catalog("row")}
        self.assertTrue({"pace_500", "spm", "split_500", "dps", "resistance"} <= row)
        self.assertNotIn("cadence", row)
        self.assertNotIn("pace_500", {m.id for m in metrics.catalog("bike")})
        s = {"speed_mps": 4.0, "power": 250, "ftp": 250, "weight_kg": 75, "elapsed": 3725}
        self.assertEqual(metrics.formatted("pace_500", s), "2:05.0")
        self.assertEqual(metrics.formatted("speed", s), "14.4")
        self.assertEqual(metrics.formatted("pct_ftp", s), "100")
        self.assertEqual(metrics.formatted("elapsed", s), "1:02:05")
        self.assertEqual(metrics.formatted("hr", s), "—")

    def test_layouts_validate_save_reset(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            data = layouts.load(p)
            self.assertEqual(set(data), {"bike", "run", "row"})
            saved = layouts.save("row", {"pages": [{"cols": 2, "rows": 2, "slots": ["pace_500", "cadence", "spm"]}],
                                         "enabled": ["pace_500", "spm", "nada"]}, p)
            self.assertEqual(saved["pages"][0]["slots"], ["pace_500", None, "spm", None])   # cadência não é do remo
            self.assertEqual(saved["enabled"], ["pace_500", "spm"])
            self.assertEqual(layouts.load(p)["row"], saved)
            with self.assertRaises(ValueError):
                layouts.save("row", {"pages": [{"cols": 7, "rows": 1}]}, p)
            self.assertEqual(layouts.reset("row", p), layouts.defaults("row"))


class LiveTrainingTest(unittest.TestCase):
    def test_domyos_erg_workout_end_to_end(self):
        rng = random.Random(1)
        lt = LiveTraining(starters()[1], Context("row", row_ftp_w=200), EQ["domyos-500b"], wall_clock=lambda: 1.7e9)
        lv, d, strokes, t = 1, 0.0, 0.0, 0
        while True:
            p = rower(lv, rng)
            v = (p / 2.8) ** (1 / 3)
            d += v
            strokes += 26 / 60
            tick = lt.step(float(t), Reading(p, 140, 26, v, d, int(strokes), lv))
            if t == 0:
                self.assertEqual([(c.kind, c.value) for c in tick.commands], [("level", 1)])   # começa no nível 1
            for c in tick.commands:
                lv = int(c.value)
            if tick.finished:
                break
            t += 1
        self.assertAlmostEqual(t, sum(b.dur for b in lt.run.blocks), delta=2)
        s = lt.stats
        self.assertGreater(s["load"], 20)
        self.assertAlmostEqual(s["distance"], d / 1000, delta=0.01)
        self.assertAlmostEqual(s["dps"], d / int(strokes), delta=0.2)
        self.assertGreater(lt.run.compliance(), 40)
        view = lt.view(layouts.defaults("row"))
        self.assertEqual(len(view["tiles"]), 12)
        self.assertEqual(view["done_s"], view["total_s"])
        with tempfile.TemporaryDirectory() as dd:
            path = lt.finish(dd)
            raw = path.read_bytes()
            self.assertEqual(raw[8:12], b".FIT")
            self.assertIn("remo-por-potencia", path.name)


class BenchTrainingTest(unittest.TestCase):
    def setUp(self):
        from ergquest.bench.backend import SimBackend
        from ergquest.bench.core import Bench
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)

    def tearDown(self):
        self.bench.desk.stop()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_domyos_erg_by_resistance_through_bench(self):
        desk = self.bench.desk
        wid = next(w["id"] for w in desk.catalog()["workouts"] if w["name"] == "Remo por potência 5×4′")
        with self.assertRaises(RuntimeError):
            desk.start(wid, "domyos-500b", thread=False)                    # Domyos ainda não ligada
        for dev in self.bench.scan(0.1):
            self.bench.connect(dev["address"])
        time.sleep(1.2)
        desk.start(wid, "domyos-500b", tolerance_pct=5, settle_s=10, thread=False)
        for t in range(0, 500):
            desk.step(1000.0 + t)
            if t % 60 == 0:
                time.sleep(0.6)                                             # deixa o simulador responder
        st = self.bench.state()["training"]
        self.assertTrue(st["running"])
        self.assertTrue(st["device"].startswith("DOMYOS"))
        self.assertGreater(st["erg_res"]["level"], 1)
        time.sleep(1.2)                                                     # a Domyos confirma na consulta seguinte
        link = next(l for l in self.bench.state()["links"] if l["rower"])
        self.assertEqual(link["level"], st["erg_res"]["level"])               # o remo recebeu o nível
        out = desk.stop()
        self.assertTrue(out["fit"].endswith(".fit"))
        self.assertTrue(Path(out["fit"]).exists())

    def test_kickr_erg_and_http(self):
        from ergquest.bench.server import serve
        for dev in self.bench.scan(0.1):
            self.bench.connect(dev["address"])
        httpd = serve(self.bench, 0)
        port = httpd.server_address[1]

        def call(path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.read().decode("utf-8")
        try:
            self.assertIn("Treinos ErgQuest", call("/treinos"))
            cat = json.loads(call("/api/catalog"))
            self.assertEqual(len(cat["workouts"]), len(starters()))
            new = Workout("Curto", "bike", "erg", [Block(dur=30, lo=100), Block(dur=30, lo=50)]).to_dict()
            new["id"] = ""
            saved = json.loads(call("/api/workout/save", {"workout": new}))["result"]
            exp = json.loads(call("/api/workout/export", {"id": saved["id"], "format": "zwo"}))["result"]
            self.assertIn("<SteadyState", exp["text"])
            call("/api/athlete/save", {"athlete": {"ftp_w": 300, "row_ftp_w": 220, "run_pace_s_km": 280,
                                                   "lthr": 170, "weight_kg": 70}})
            call("/api/layout/save", {"sport": "bike", "layout": {"pages": [{"cols": 2, "rows": 2,
                                                                             "slots": ["power", "target", "hr", "elapsed"]}]}})
            call("/api/train/start", {"workout": saved["id"], "equipment": "kickr-core", "mode": "erg"})
            time.sleep(1.5)
            st = json.loads(call("/api/state"))["training"]
            self.assertEqual((st["cols"], st["rows"]), (2, 2))
            self.assertEqual(st["tiles"][1]["value"], "100 % · 300 W")
            self.assertIn("ERG 300 W", "\n".join(self.bench.events))       # o KICKR recebeu os watts
            res = json.loads(call("/api/train/stop", {}))["result"]
            self.assertIn("elapsed", res["summary"])
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
