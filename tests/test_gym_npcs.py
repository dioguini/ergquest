"""Ginásio (registo, importação, gravação com FC, Robustez e os seus efeitos) e NPCs no mundo."""
import base64
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.game import strength
from ergquest.game.progression import xp_for_level
from ergquest.play import npcs as npc_mod
from ergquest.play.activities import Activities
from ergquest.play.game import Game
from ergquest.play.gym import Gym, rpe_load
from ergquest.play.server import serve
from ergquest.shared import fit, fitread
from tests.test_play import world


class FakeHub:
    def __init__(self, hr=None):
        self.hr = hr

    def metric_of(self, kind, metric):
        return self.hr


def day(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


class GymTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.acts = Activities(Path(self.tmp.name) / "atividades")
        self.gym = Gym(self.acts, FakeHub(), lambda: type("A", (), {"lthr": 160})())

    def tearDown(self):
        self.gym.cancel_live()
        self.tmp.cleanup()

    def test_manual_session_is_a_real_fit(self):
        out = self.gym.log_manual(day(1), "07:30", 45, "forca", 7, "agachamento 5×5")
        fd = fitread.read(self.acts.folder / f"{out['id']}.fit")
        self.assertEqual(fd.sport, "gym")
        self.assertAlmostEqual(fd.session["timer_ms"] / 60000, 45, delta=0.1)
        a = self.acts.list()["items"][0]
        self.assertEqual((a["kind"], a["kind_label"], a["title"]), ("ginasio", "Ginásio", "Ginásio · Força (pesos)"))
        self.assertAlmostEqual(a["tss"], rpe_load(45, 7), delta=0.1)
        self.assertIsNone(a["avg_hr"])
        d = self.acts.detail(a["id"])
        self.assertEqual(d["extra"]["gym"]["source"], "manual")
        self.assertEqual(d["extra"]["gym"]["note"], "agachamento 5×5")
        # vale 70 %: uma sessão à mão numa semana
        self.assertAlmostEqual(self.gym.robustness(), 0.6 * 0.7 / 8 + 0.4 / 4, places=2)

    def test_bad_input(self):
        for args in ((day(1), "07:30", 2, "forca", 6), (day(1), "07:30", 40, "forca", 11),
                     (day(1), "07:30", 40, "yoga?", 6), ("ontem", "07:30", 40, "forca", 6),
                     ((date.today() + timedelta(days=3)).isoformat(), "07:30", 40, "forca", 6)):
            with self.assertRaises(ValueError):
                self.gym.log_manual(*args)

    def test_regular_sessions_give_full_robustness_and_it_decays(self):
        for n in (1, 4, 8, 11, 15, 18, 22, 25):
            self.gym.log_manual(day(n), "18:00", 50, "funcional", 7)
        v = self.gym.view()
        self.assertEqual(v["weeks"], [1, 2, 3, 4])
        self.assertAlmostEqual(v["robustness"], 0.6 * 5.6 / 8 + 0.4, places=2)
        self.assertEqual(v["xp_mult"], round(strength.xp_multiplier(v["robustness"]), 2))
        self.assertTrue(any(x["ok"] and "riquexó" in x["what"] for x in v["next"]))
        later = date.today() + timedelta(days=20)
        self.assertLess(self.gym.robustness(later), v["robustness"])          # sem ginásio, desce
        self.assertEqual(self.gym.robustness(date.today() + timedelta(days=40)), 0.0)

    def test_short_sessions_do_not_count(self):
        self.gym.log_manual(day(1), "18:00", 15, "core", 5)
        self.assertEqual(self.gym.robustness(), 0.0)
        self.assertEqual(self.gym.view()["recent"][0]["weight"], 0.0)

    def test_live_with_hr_counts_in_full(self):
        self.gym.hub.hr = 128
        self.gym.start_live("forca")
        self.gym._stop.set()                                  # passos à mão
        t0 = self.gym.live["t0"]
        for k in range(1, 30 * 60):
            self.gym.sample(t0 + k)
        self.assertEqual(self.gym.live_view()["avg_hr"], 128)
        with self.assertRaises(ValueError):
            self.gym.start_live("forca")                      # já está a gravar
        out = self.gym.stop_live(rpe=7)
        self.assertTrue(out["with_hr"])
        fd = fitread.read(self.acts.folder / f"{out['id']}.fit")
        self.assertEqual(fd.sport, "gym")
        self.assertTrue(all(r.get("hr") == 128 for r in fd.records[1:]))
        a = self.acts.list()["items"][0]
        self.assertAlmostEqual(a["tss"], 30 / 60 * (128 / 160) ** 2 * 100, delta=1.0)
        self.assertAlmostEqual(self.gym.robustness(), 0.6 * 1 / 8 + 0.4 / 4, places=2)

    def test_live_refused_during_ride_and_too_short(self):
        with self.assertRaises(ValueError):
            self.gym.start_live("forca", busy=True)
        self.gym.start_live("forca")
        self.gym._stop.set()
        with self.assertRaises(ValueError):
            self.gym.stop_live()                              # menos de um minuto

    def test_import(self):
        src = Path(self.tmp.name) / "garmin.fit"
        t0 = time.time() - 2 * 86400
        fit.write_activity(src, "gym", [fit.Sample(t0 + k, hr_bpm=120 + k % 10) for k in range(0, 40 * 60, 5)])
        out = self.gym.import_fit("Treino de força.fit", src.read_bytes())
        self.assertEqual(out["sport"], "gym")
        a = self.acts.list()["items"][0]
        self.assertIsNotNone(a["avg_hr"])
        self.assertGreater(a["tss"], 0)
        self.assertGreater(self.gym.robustness(), 0.6 * 0.7 / 8 + 0.1)  # com FC vale mais do que à mão
        with self.assertRaises(ValueError):
            self.gym.import_fit("outra vez.fit", src.read_bytes())      # duplicada
        with self.assertRaises(ValueError):
            self.gym.import_fit("x.fit", b"isto nao e um fit")
        bike = Path(self.tmp.name) / "volta.fit"
        fit.write_activity(bike, "bike", [fit.Sample(t0 + 9000 + k, power_w=200) for k in range(600)])
        r0 = self.gym.robustness()
        self.assertEqual(self.gym.import_fit("../../volta.fit", bike.read_bytes())["sport"], "bike")
        self.assertEqual(self.gym.robustness(), r0)                   # só o ginásio dá Robustez
        self.assertFalse(any(p.name.startswith(".") for p in self.acts.folder.iterdir()))


class GymInGameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.game.gym.cancel_live()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_robustness_drives_xp_cargo_and_taxi_licence(self):
        g = self.game
        g.player.xp["bike"] = xp_for_level(8) + 10
        st = g.state("bike")
        self.assertEqual(st["level"], 8)
        self.assertEqual(st["robustness"]["value"], 0.0)
        self.assertEqual(st["robustness"]["xp_mult"], 0.85)
        g.start("Cais do Sodré", "teclado")
        g.tick(0.0)
        g.new_offers()
        qs = g.state()["jobs"]["quests"]
        self.assertNotIn("taxi", qs["kinds"])
        self.assertTrue(any("Robustez" in t and "nível" not in t for t in qs["locked"]))
        g.stop()
        for n in (1, 3, 8, 10, 15, 17):
            g.gym_log({"date": day(n), "time": "07:00", "minutes": 50, "type": "forca", "rpe": 7})
        st = g.state("bike")
        self.assertGreater(st["robustness"]["value"], 0.5)
        self.assertEqual(st["robustness"]["extra_slots"], 1)
        self.assertGreater(st["robustness"]["max_cargo_kg"], 6)
        g.start("Cais do Sodré", "teclado")
        g.tick(0.0)
        g.new_offers()
        self.assertIn("taxi", g.state()["jobs"]["quests"]["kinds"])
        self.assertGreater(g.courier.board.slots, 1)
        g.virtual_w = 200
        for k in range(1, 240):
            g.tick(k * 0.5)
        res = g.stop()
        self.assertEqual(res["xp_mult"], round(strength.xp_multiplier(g.player.robustness), 2))
        # apagar as sessões tira a Robustez
        for a in g.activities.list()["items"]:
            if a["sport"] == "gym":
                g.delete_activity(a["id"])
        self.assertEqual(g.player.robustness, 0.0)

    def test_no_ride_while_recording(self):
        g = self.game
        g.gym_start({"type": "forca"})
        g.gym._stop.set()
        with self.assertRaises(ValueError):
            g.start("Cais do Sodré", "teclado")
        g.gym_stop({"cancel": True})
        g.start("Cais do Sodré", "teclado")
        with self.assertRaises(ValueError):
            g.gym_start({"type": "forca"})                    # e não se grava ginásio a meio de uma volta
        g.stop()


class GymServerTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world())
            httpd = serve(game, 0)
            base = f"http://127.0.0.1:{httpd.server_address[1]}"

            def post(path, data):
                req = urllib.request.Request(base + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as r:
                    return json.loads(r.read())["result"]
            try:
                r = post("/api/jogo/ginasio/registar", {"date": day(2), "time": "19:15", "minutes": 40, "type": "core", "rpe": 5})
                self.assertGreater(r["robustness"], 0)
                src = Path(tmp) / "relogio.fit"
                fit.write_activity(src, "gym", [fit.Sample(time.time() - 86400 + k, hr_bpm=110) for k in range(0, 1800, 10)])
                r = post("/api/jogo/ginasio/importar", {"name": "relogio.fit", "data": base64.b64encode(src.read_bytes()).decode()})
                self.assertEqual(r["sport"], "gym")
                with self.assertRaises(urllib.error.HTTPError):
                    post("/api/jogo/ginasio/importar", {"name": "x.fit", "data": "%%%"})
                with urllib.request.urlopen(base + "/api/jogo/ginasio") as resp:
                    v = json.loads(resp.read())
                self.assertEqual(len(v["recent"]), 2)
                self.assertIn("forca", v["types"])
                with urllib.request.urlopen(base + "/api/jogo/state") as resp:
                    st = json.loads(resp.read())
                self.assertEqual(st["robustness"]["value"], v["robustness"])
            finally:
                game.close()
                httpd.shutdown()
                httpd.server_close()
                bench.backend.close()
                bench.recorder.close()


class NpcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def ride(self, seconds, step=0.5, t0=0.0):
        k = 1
        while k * step <= seconds:
            self.game.tick(t0 + k * step)
            k += 1
        return t0 + seconds

    def test_crowd_moves_inside_the_open_area(self):
        g = self.game
        g.start("Cais do Sodré", "teclado")
        g.virtual_w = 180
        self.ride(180)
        crowd = g.crowd
        # repõem-se de 2 em 2 s: entretanto algum pode ter saído da área ou chegado a um beco
        self.assertLessEqual(len(crowd.npcs), npc_mod.COUNT)
        self.assertGreaterEqual(len(crowd.npcs), npc_mod.COUNT - 2)
        gg = g.world.g
        acc = {k: g.access(k) for k in ("bike", "run", "row")}
        for n in crowd.npcs:
            self.assertTrue(n.edge.allows(n.kind, n.fwd))
            self.assertTrue(acc[n.kind].can_use(gg, n.edge, n.fwd), (n.kind, n.edge.id))
            self.assertLess(n.v, npc_mod.MAX_BIKE_MPS + 0.01)
            self.assertTrue(60 <= n.hr <= 200)
            if n.kind != "run":
                self.assertIsNotNone(n.power_w)
        moved = [n for n in crowd.npcs if n.km > 0.1]
        self.assertGreater(len(moved), len(crowd.npcs) // 2)
        view = g.state()["npcs"]
        self.assertTrue(view)
        self.assertEqual([v["d"] for v in view], sorted(v["d"] for v in view))
        self.assertTrue(all(v["d"] <= npc_mod.VIEW_M for v in view))
        self.assertEqual(set(view[0]), {"id", "k", "n", "c", "x", "y", "z", "h", "v", "w", "hr", "cad", "d", "wave", "street"})
        g.stop()
        self.assertIsNone(g.crowd)

    def test_never_against_one_ways_or_outside(self):
        """Sementes fixas: num sentido único sem saída, o NPC não volta para trás em contramão."""
        from ergquest.world.access import Access
        w = world()
        acc = {k: Access.for_level(1, k) for k in ("bike", "run", "row")}
        j = w.g.nearest(-900, -500, "bike")
        for seed in range(4):
            crowd = npc_mod.Crowd(w, lambda s: acc[s], seed=seed, count=20)
            for k in range(1, 400):
                crowd.tick(k * 0.5, 0.5, j.x, j.y, "bike")
                for n in crowd.npcs:
                    self.assertTrue(n.edge.allows(n.kind, n.fwd), (seed, k, n.kind, n.edge.id))
                    self.assertTrue(acc[n.kind].can_use(w.g, n.edge, n.fwd), (seed, k, n.kind, n.edge.id))

    def test_wave_gives_an_errand(self):
        g = self.game
        g.start("Cais do Sodré", "teclado")
        g.virtual_w = 150
        t = self.ride(10)
        # um NPC da mesma modalidade mesmo à frente do atleta
        nav = g.ride.nav
        n = next(x for x in g.crowd.npcs if x.kind == "bike") if any(x.kind == "bike" for x in g.crowd.npcs) \
            else g.crowd._spawn("bike", *g.ride.position()[:2])
        if n not in g.crowd.npcs:
            g.crowd.npcs.append(n)
        n.kind, n.edge, n.fwd, n.s = "bike", nav.edge, nav.forward, min(nav.edge.length, nav.offset_m + 30)
        n.base, n.drift = 0.0, 0.0
        g.crowd.stop_waving()                                 # outro pode já ter acenado na volta até aqui
        g.quests.offers = [o for o in g.quests.offers if not o.id.startswith("recado-npc-")]
        g.crowd._last_wave = -1e9
        g._tick_crowd(t + 0.5, 0.5)
        offers = g.quests.offers
        self.assertTrue(offers and offers[0].id.startswith("recado-npc-"), [o.id for o in offers])
        self.assertTrue(n.waving)
        self.assertIn(n.name, offers[0].title)
        self.assertTrue(any("acenou" in e.text for e in g.ride.events))
        # um aceno de cada vez (a cada 4 min no máximo)
        g._tick_crowd(t + 1.0, 0.5)
        self.assertEqual(sum(1 for x in g.crowd.npcs if x.waving), 1)
        g.accept_quest(offers[0].id)
        self.assertFalse(n.waving)                            # segue caminho
        g.stop()

    def test_off_and_not_in_venues(self):
        g = self.game
        g.options.update({"npcs": 0})
        g.start("Cais do Sodré", "teclado")
        self.assertIsNone(g.crowd)
        self.assertIsNone(g.state()["npcs"])
        g.stop()
        g.options.update({"npcs": 6})
        g.start("Cais do Sodré", "teclado")
        self.ride(20)
        self.assertEqual(len(g.crowd.npcs), 6)
        g.stop()
        g.open_all = True
        g.start(None, "teclado", venue="v-tejo")
        self.assertIsNone(g.crowd)
        g.stop()


if __name__ == "__main__":
    unittest.main()
