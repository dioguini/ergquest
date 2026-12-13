"""Corridas e pelotões contra NPCs, com vácuo; o rival dos segmentos."""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import racing as R
from ergquest.play import segments as seg_mod
from ergquest.play.game import Game
from ergquest.play.server import serve
from ergquest.play.venues import circuit_for
from ergquest.shared import physics
from ergquest.shared.movement import Bike
from ergquest.world import metro
from ergquest.world.navigation import Navigator
from tests.test_play import world


class DraftTest(unittest.TestCase):
    def test_saving_falls_with_distance(self):
        self.assertEqual(R.draft_saving(None), 0.0)
        self.assertEqual(R.draft_saving(2.0), R.DRAFT_MAX)
        self.assertLess(R.draft_saving(5.0), R.DRAFT_MAX)
        self.assertGreater(R.draft_saving(5.0), 0.0)
        self.assertEqual(R.draft_saving(12.0), 0.0)
        self.assertGreater(R.draft_saving(2.0, ahead_n=6), R.DRAFT_MAX)          # no meio do pelotão
        self.assertLessEqual(R.draft_saving(2.0, ahead_n=40), R.DRAFT_GROUP_MAX)

    def test_relief_is_the_air_saved_as_grade(self):
        rel = R.grade_relief(0.35, 11.0, 84.0)
        force = 0.35 * 0.5 * physics.RHO * physics.DEFAULT_CDA * 121
        self.assertAlmostEqual(rel, force / (84 * physics.G) * 100, places=6)
        self.assertGreater(rel, 0.5)
        self.assertEqual(R.grade_relief(0.0, 11.0, 84.0), 0.0)

    def test_draft_in_world_needs_same_line_and_direction(self):
        me = (0.0, 0.0, 0.0)                                   # a ir para leste
        self.assertEqual(R.draft_in_world(*me, [(2.0, 0.0, 0.0, "Rui")]), (R.DRAFT_MAX, "Rui"))
        self.assertEqual(R.draft_in_world(*me, [(2.0, 0.0, 180.0, "Rui")])[0], 0.0)   # vem no outro sentido
        self.assertEqual(R.draft_in_world(*me, [(2.0, 3.0, 0.0, "Rui")])[0], 0.0)     # noutra faixa
        self.assertEqual(R.draft_in_world(*me, [(-2.0, 0.0, 0.0, "Rui")])[0], 0.0)    # vem atrás

    def test_same_watts_go_faster_on_a_wheel(self):
        v0 = v1 = 8.0
        for _ in range(240):
            v0 = physics.step_velocity(84, 0.32, 0.004, v0, 220, 0.0, 0.25)
            v1 = physics.step_velocity(84, 0.32 * (1 - 0.35), 0.004, v1, 220, 0.0, 0.25)
        self.assertGreater(v1 * 3.6, v0 * 3.6 + 4)


class RaceEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.circuit = circuit_for(world(), metro.VENUE["v-tejo"])

    def run_race(self, watts, cat="C", laps=12, seed=3):
        race = R.Race(self.circuit, cat, laps, player_weight=70, seed=seed)
        pd = pv = t = 0.0
        msgs = []
        while race.state != "terminada" and t < 3600:
            frozen = race.frozen()
            race.tick(0.25, pd, pv)
            if frozen and not race.frozen():
                pv = R.LAUNCH_MPS
            if not race.frozen():
                gap, _, n, _ = race.pack.ahead_of(pd, R.PLAYER)
                s = R.draft_saving(gap, n)
                pv = physics.step_velocity(79, 0.32 * (1 - s), 0.004, pv, watts, 0.0, 0.25)
                pd += pv * 0.25
            t += 0.25
            msgs += race.drain()
        return race, pd, msgs

    def test_categories_and_laps(self):
        self.assertEqual(R.suggested_category(150, 75), "E")
        self.assertEqual(R.suggested_category(230, 70), "C")
        self.assertEqual(R.suggested_category(400, 70), "A")
        self.assertGreater(R.laps_for(250, "longa", "C"), R.laps_for(250, "curta", "C"))
        with self.assertRaises(ValueError):
            R.category("Z")
        race = R.Race(self.circuit, "B", 10, seed=1)
        wkg = [r.ftp_w / r.weight_kg for r in race.pack.riders]
        self.assertTrue(all(3.35 <= x <= 4.05 for x in wkg))
        self.assertEqual(len(race.pack.riders), 15)

    def test_countdown_then_a_full_race(self):
        race, pd, msgs = self.run_race(250)
        self.assertEqual(msgs[:4], ["🏁 4…", "🏁 3…", "🏁 2…", "🏁 1…"])
        self.assertTrue(msgs[4].startswith("🏁 Partida!"))
        self.assertIn("🔔 Última volta!", msgs)
        self.assertTrue(any("ataca" in m for m in msgs))
        self.assertTrue(any(m.startswith("🏁 Chegaste em") for m in msgs))
        res = race.result(pd)
        self.assertTrue(res["finished"])
        self.assertEqual(res["field"], 16)
        times = [r["time"] for r in res["table"]]
        self.assertEqual(times, sorted(times))
        self.assertEqual([r["pos"] for r in res["table"]], list(range(1, 17)))
        # o pelotão anda junto: muitos chegam a poucos segundos do vencedor
        self.assertGreaterEqual(sum(1 for r in res["table"] if r["gap_s"] is not None and r["gap_s"] < 10), 5)

    def test_stronger_rider_places_better(self):
        weak, pd_w, _ = self.run_race(150)
        strong, pd_s, _ = self.run_race(320)
        self.assertGreater(weak.result(pd_w)["place"], strong.result(pd_s)["place"])
        self.assertLessEqual(strong.result(pd_s)["place"], 3)
        self.assertEqual(R.race_stars(1, 16), [5, 5, 5])
        self.assertEqual(R.race_stars(3, 16), [5, 5])
        self.assertEqual(R.race_stars(8, 16), [5])
        self.assertEqual(R.race_stars(12, 16), [])
        self.assertEqual(R.race_stars(None, 16), [])

    def test_followers_use_less_power_than_the_leader(self):
        race = R.Race(self.circuit, "C", 20, seed=5)
        race.countdown = 0.0
        for _ in range(4 * 90):
            race.tick(0.25, -1000.0, 0.0)                      # o atleta muito atrás: só os NPCs
        front = race.pack.front_group()
        self.assertGreaterEqual(len(front), 5)
        drafting = [r for r in front[1:] if r.draft >= 0.3]
        self.assertTrue(drafting)
        rel = sum(r.power_w / r.ftp_w for r in drafting) / len(drafting)
        self.assertLess(rel, R.PACE[0])


class GameRaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.game.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_race_in_a_velodrome(self):
        g = self.game
        opts = g.race_options("v-tejo")
        self.assertEqual(len(opts["categories"]), 5)
        with self.assertRaises(ValueError):
            g.start(None, "teclado", sport="run", venue="pa-jamor", race={"cat": "C"})
        g.start(None, "teclado", 0.5, "bike", venue="v-tejo", race={"cat": "E", "length": "curta", "laps": 6})
        st = g.state()
        self.assertEqual(st["race"]["state"], "partida")
        self.assertEqual(len(st["npcs"]), 15)
        g.virtual_w = 160                                      # primeiro no pelotão…
        t = 0.0
        for _ in range(8):                                     # 2 s de contagem: ninguém sai do sítio
            t += 0.25
            g.tick(t)
        self.assertEqual(g.ride.distance_m, 0.0)
        drafted = relief = 0
        while g.state()["race"]["state"] != "terminada" and t < 1200:
            t += 0.25
            if t > 100:
                g.virtual_w = 330                              # …depois ataca
            g.tick(t)
            r = g.ride.state()
            drafted = max(drafted, r["draft"])
            relief = max(relief, r["draft_relief"])
        self.assertGreater(drafted, 0)
        self.assertGreater(relief, 0)
        res = g.stop()
        race = res["race"]
        self.assertTrue(race["finished"])
        self.assertLessEqual(race["place"], 3)                 # 330 W numa corrida de iniciação
        self.assertTrue(race["keyboard"])
        self.assertEqual(g.records.data["races"][-1]["place"], race["place"])
        acts = g.activities.list()["items"]
        self.assertEqual(acts[0]["kind"], "corrida")
        self.assertIn("Corrida: Velódromo do Tejo (E)", acts[0]["title"])
        self.assertEqual(g.race_options()["recent"][0]["venue"], "Velódromo do Tejo")

    def test_abandoned_race_counts_as_dnf(self):
        g = self.game
        g.start(None, "teclado", 0.5, "bike", venue="v-tejo", race={"cat": "C", "length": "curta"})
        t = 0.0
        for _ in range(4 * 30):
            t += 0.25
            g.tick(t)
        res = g.stop()
        self.assertFalse(res["race"]["finished"])
        self.assertIsNone(res["race"]["place"])
        self.assertIn("desistência", g.activities.list()["items"][0]["title"])

    def test_trainer_feels_less_grade_on_a_wheel(self):
        g = self.game
        g.start("Cais do Sodré", "aparelhos", 1.0, "bike")
        ride = g.ride
        ride.v = 11.0
        base = ride.draft_relief()
        ride.draft = 0.35
        self.assertEqual(base, 0.0)
        self.assertGreater(ride.draft_relief(), 0.8)
        ride._last_send_t, ride.trainer_grade = -1e9, None
        ride.t = 10.0
        with_draft = ride.trainer_command()
        ride.draft = 0.0
        ride._last_send_t, ride.trainer_grade = -1e9, None
        without = ride.trainer_command()
        self.assertAlmostEqual(without - with_draft, round(ride.v and R.grade_relief(0.35, 11.0, ride.weight_kg + 9.0), 1), delta=0.15)
        g.stop()

    def test_group_ride_to_a_place(self):
        g = self.game
        with self.assertRaises(ValueError):
            g.group_start({"pace": "z2"})                      # ainda não começaste
        g.start("Cais do Sodré", "teclado", 0.5, "bike")
        with self.assertRaises(ValueError):
            g.group_start({"pace": "sprint"})
        v = g.group_start({"pace": "z2"})
        self.assertEqual(v["state"], "espera")
        self.assertEqual(g.ride.destination_name, v["destination"])
        with self.assertRaises(ValueError):
            g.group_start({"pace": "z2"})                      # já vais num
        g.virtual_w = 170
        t, joined, drafted = 0.0, False, 0
        for _ in range(4 * 60 * 25):
            t += 0.25
            g.tick(t)
            st = g.state()
            if st["group"] and st["group"]["state"] == "contigo":
                joined = True
                drafted = max(drafted, st["ride"]["draft"])
            if g.group is None:
                break
        self.assertTrue(joined)
        self.assertGreater(drafted, 0)
        texts = [e.text for e in g.ride.events]
        self.assertTrue(any("Entraste no grupo" in x for x in texts))
        self.assertTrue(any("com o grupo" in x or "O grupo chegou" in x for x in texts))
        self.assertIsNone(g.group)
        g.stop()

    def test_group_leave_and_server(self):
        g = self.game
        httpd = serve(g, 0)
        port = httpd.server_address[1]

        def call(path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req).read())
        try:
            opts = call("/api/jogo/corridas?venue=v-tejo")
            self.assertIn(opts["suggested"], [c["id"] for c in opts["categories"]])
            self.assertEqual(set(opts["lengths"][0]["laps"]), {"E", "D", "C", "B", "A"})
            call("/api/jogo/start", {"place": "Cais do Sodré", "mode": "teclado", "sport": "bike"})
            got = call("/api/jogo/grupo", {"pace": "tranquilo"})["result"]
            self.assertEqual(got["pace"], "tranquilo")
            self.assertEqual(call("/api/jogo/state")["group"]["pace_name"], "Z2 tranquilo")
            call("/api/jogo/grupo/sair", {})
            self.assertIsNone(call("/api/jogo/state")["group"])
            call("/api/jogo/stop", {})
            call("/api/jogo/start", {"venue": "v-tejo", "mode": "teclado", "sport": "bike",
                                     "race": {"cat": "D", "length": "media"}})
            st = call("/api/jogo/state")
            self.assertEqual(st["race"]["cat"], "D")
            self.assertEqual(st["race"]["laps"], R.laps_for(250, "media", "D"))
            call("/api/jogo/stop", {})
        finally:
            httpd.shutdown()
            httpd.server_close()


class RivalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.game.close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def ride_segment(self, seg_id, watts):
        g = self.game
        seg = g.segments[seg_id]
        g.start("Praça do Comércio", "teclado", 0.5, "bike")
        g.seg_tracker.keyboard = False                         # como se fosse com aparelhos
        nav = Navigator.at(g.world.g, seg.start, "bike", route=seg.path, access=g.ride.nav.access)
        nav._enter()
        g.ride.nav = nav
        g.ride.go_to(None)
        nav.route = list(seg.path[1:])
        g.virtual_w = watts
        t, gaps = 0.0, []
        for _ in range(4 * 900):
            t += 0.25
            g.tick(t)
            act = g.state()["segments"]["active"]
            if act and act[0].get("rival"):
                gaps.append(act[0]["rival"])
            if g.seg_tracker.done:
                break
        return g.stop(), gaps

    def test_rival_is_made_to_measure_and_gets_stronger(self):
        res, gaps = self.ride_segment("castelo", 400)
        seg = self.game.segments["castelo"]
        r = self.game.records.data["rivals"]["castelo"]
        done = res["segments"][0]
        self.assertTrue(gaps and gaps[-1]["pos"])
        self.assertTrue(done["rival"]["beaten"])                # 400 W contra 95 % de 250 W
        self.assertEqual(r["level"], 1)
        self.assertAlmostEqual(r["t"], round(done["t"] * seg_mod.RIVAL_STEP, 1), delta=0.11)
        self.assertEqual(len(r["beaten"]), 1)
        self.assertEqual(done["rival"]["next"]["name"], r["name"])
        a = self.game.athlete()
        first = seg_mod._rival_shape(seg, self.game.world.g, Bike(a.weight_kg, a.ftp_w))[-1][0]
        self.assertAlmostEqual(r["beaten"][0]["t"], first, delta=0.2)
        view = {s["id"]: s for s in self.game.segments_view("bike")["segments"]}
        self.assertEqual(view["castelo"]["rival"]["level"], 1)
        self.assertEqual(view["castelo"]["rival"]["beaten"], 1)
        # o rival novo é mais rápido do que o teu tempo: a 150 W já não se ganha
        res, _ = self.ride_segment("castelo", 150)
        self.assertFalse(res["segments"][0]["rival"]["beaten"])
        self.assertEqual(self.game.records.data["rivals"]["castelo"]["level"], 1)

    def test_keyboard_beats_do_not_count(self):
        g = self.game
        seg = g.segments["castelo"]
        g.start("Praça do Comércio", "teclado", 0.5, "bike")
        nav = Navigator.at(g.world.g, seg.start, "bike", route=seg.path, access=g.ride.nav.access)
        nav._enter()
        g.ride.nav = nav
        nav.route = list(seg.path[1:])
        g.virtual_w = 450
        t = 0.0
        while not g.seg_tracker.done and t < 600:
            t += 0.25
            g.tick(t)
        res = g.stop()
        self.assertTrue(res["segments"][0]["rival"]["beaten"])
        self.assertNotIn("next", res["segments"][0]["rival"])
        self.assertEqual(g.records.data["rivals"]["castelo"]["level"], 0)


if __name__ == "__main__":
    unittest.main()
