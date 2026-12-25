"""O jogo 3D: terreno, mundo para o ecrã, a volta (física, GPS, rolo, .fit) e o servidor."""
import json
import math
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.game import PLACES, Game
from ergquest.play.ride import Ride
from ergquest.play.server import serve
from ergquest.play.world import Terrain, World

_WORLD = None


def world() -> World:
    global _WORLD
    if _WORLD is None:
        _WORLD = World()
    return _WORLD


class TerrainTest(unittest.TestCase):
    def test_heights_are_sane(self):
        t = Terrain()
        g = world().g
        x, y = g.projection.to_xy(38.7062, -9.1444)           # Cais do Sodré, à beira-rio
        self.assertLess(t.height(x, y), 8)
        x, y = g.projection.to_xy(38.7126, -9.1335)           # Castelo de São Jorge
        self.assertGreater(t.height(x, y), 40)

    def test_patch(self):
        p = Terrain().patch(0, 0, 300, stride=2)
        self.assertEqual(len(p["dm"]), p["nx"] * p["ny"])
        self.assertEqual(p["step"], 120)


class WorldTest(unittest.TestCase):
    def test_road_heights_follow_profile_and_junctions(self):
        w = world()
        e = next(e for e in w.g.edges.values() if e.length > 200 and e.highway != "ferry")
        hs = w.heights(e)
        self.assertEqual(len(hs), len(e.points))
        self.assertAlmostEqual(hs[0], w.g.junctions[e.a].ele, delta=0.01)
        self.assertAlmostEqual(hs[-1], w.g.junctions[e.b].ele, delta=0.01)
        x, y, z, heading = w.at(e, True, 0)
        self.assertAlmostEqual(z, hs[0], delta=0.01)
        self.assertTrue(0 <= heading < 360)

    def test_area_has_roads_and_terrain(self):
        a = world().area(0, 0, 600)
        self.assertGreater(len(a["roads"]), 50)
        r = a["roads"][0]
        for k in ("id", "hw", "w", "dense", "pts"):
            self.assertIn(k, r)
        self.assertEqual(len(r["pts"][0]), 3)
        self.assertGreater(max(r["dense"] for r in a["roads"]), 30)     # a Baixa é cidade densa
        self.assertIn("terrain", a)
        self.assertIn("terrain_far", a)


class RideTest(unittest.TestCase):
    def test_ride_to_destination_controls_trainer_and_records(self):
        w = world()
        g = w.g
        start = g.nearest(*g.projection.to_xy(*PLACES["Cais do Sodré"]), sport="bike").id
        dest = g.nearest(*g.projection.to_xy(*PLACES["Miradouro de Santa Luzia"]), sport="bike").id
        r = Ride.start(w, start, 75, 250, wall=1_700_000_000)
        r.go_to(dest, "Miradouro de Santa Luzia")
        self.assertGreater(r.route_left_m(), 500)
        grades = []
        for _ in range(4 * 60 * 20):
            r.step(0.25, 250, 85, 140)
            c = r.trainer_command()
            if c is not None:
                grades.append(c)
            if r.arrived:
                break
        self.assertTrue(r.arrived)
        self.assertGreater(r.ascent_m, 30)
        self.assertTrue(grades and max(grades) > 2)
        st = r.state()
        self.assertEqual(st["destination"], "Miradouro de Santa Luzia")
        with tempfile.TemporaryDirectory() as d:
            path = r.finish(d, "teste")
            self.assertTrue(path.exists() and path.stat().st_size > 1000)

    def test_turn_around(self):
        w = world()
        g = w.g
        start = g.nearest(*g.projection.to_xy(*PLACES["Rossio"]), sport="bike").id
        r = Ride.start(w, start, 75, 250)
        for _ in range(40):
            r.step(0.25, 200)
        before = r.nav.edge.id, r.nav.forward
        r.turn("trás")
        self.assertNotEqual((r.nav.edge.id, r.nav.forward), before)


class GameServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.httpd = serve(self.game, 0)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.game.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            body = r.read()
            return json.loads(body) if r.headers.get("Content-Type", "").startswith("application/json") else body

    def post(self, path, data):
        req = urllib.request.Request(self.base + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def test_pages_and_static(self):
        self.assertIn(b"three.module.min.js", self.get("/"))
        self.assertGreater(len(self.get("/static/three.module.min.js")), 100_000)
        self.assertIn(b"<html", self.get("/aparelhos").lower())

    def test_services_and_brick_endpoints(self):
        self.post("/api/jogo/start", {"place": "Cais do Sodré", "mode": "teclado"})
        self.post("/api/jogo/offers", {})
        st = self.get("/api/jogo/state")["jobs"]["quests"]
        self.assertEqual(sorted(st["kinds"]), ["perseguicao", "recado"])   # o táxi só no nível 8
        q = st["offers"][0]
        self.post("/api/jogo/servico", {"id": q["id"]})
        self.assertEqual(self.get("/api/jogo/state")["jobs"]["quests"]["active"]["id"], q["id"])
        with self.assertRaises(urllib.error.HTTPError):
            self.post("/api/jogo/troca", {})                                 # com um serviço em curso, não
        self.post("/api/jogo/servico/abandonar", {})
        self.game.close()                                   # passos à mão, para haver registos no .fit
        for k in range(1, 120):
            self.game.tick(k * 0.5)
        self.post("/api/jogo/troca", {})
        t0 = self.game.now()
        for k in range(1, 120):
            self.game.tick(t0 + k * 0.5)
        st = self.get("/api/jogo/state")
        self.assertEqual(st["sport"], "run")
        self.assertEqual(st["brick"]["part"], 2)
        self.post("/api/jogo/stop", {})
        acts = self.get("/api/jogo/atividades")
        self.assertEqual(len(acts["items"]), 2)
        self.assertIn("form", acts)

    def test_keyboard_ride_and_finish(self):
        places = self.get("/api/jogo/places")["places"]
        cais = next(p for p in places if p["name"] == "Cais do Sodré")
        self.assertTrue(cais["open"])
        self.post("/api/jogo/start", {"place": "Cais do Sodré", "mode": "teclado"})
        self.post("/api/jogo/watts", {"delta": 50})
        self.post("/api/jogo/goto", {"place": "Praça do Comércio"})
        self.game.close()                                   # passos à mão, sem o relógio
        for k in range(4 * 120):
            self.game.tick(k * 0.25)
        st = self.get("/api/jogo/state")
        self.assertEqual(st["virtual_w"], 200)
        self.assertGreater(st["ride"]["distance_km"], 0.5)
        self.assertEqual(st["ride"]["power_w"], 200)
        a = self.get(f"/api/jogo/area?x={st['ride']['x']}&y={st['ride']['y']}&r=400&b=300")
        self.assertTrue(a["roads"])
        self.assertGreater(a["city"]["nb"], 50)                              # os edifícios reais vêm com o pedaço
        self.assertTrue(self.get("/api/jogo/profile")["profile"])
        res = self.post("/api/jogo/stop", {})["result"]
        self.assertTrue(res["fit"] and Path(res["fit"]).exists())
        self.assertGreater(res["xp"], 0)
        self.assertTrue((Path(self.tmp.name) / "jogador.json").exists())
        # o histórico: a volta aparece com o resumo, o gráfico, o percurso e o .fit
        lst = self.get("/api/jogo/atividades")
        self.assertEqual(len(lst["items"]), 1)
        a = lst["items"][0]
        self.assertEqual((a["kind"], a["sport"], a["title"]), ("volta", "bike", "Volta livre"))
        self.assertAlmostEqual(a["distance_km"], res["distance_km"], delta=0.02)
        self.assertEqual(a["xp"], res["xp"])
        self.assertEqual(a["avg_power"], 200)
        self.assertEqual(lst["totals"]["7 dias"]["count"], 1)
        d = self.get("/api/jogo/atividade?id=" + urllib.parse.quote(a["id"]))
        self.assertTrue(d["series"] and d["track"])
        self.assertEqual(d["series"][-1]["p"], 200)
        self.assertEqual(self.get("/api/jogo/atividade.fit?id=" + urllib.parse.quote(a["id"])),
                         Path(res["fit"]).read_bytes())
        for bad in ("../jogador", "..%2Fjogador", "nada"):
            with self.assertRaises(urllib.error.HTTPError):
                self.get("/api/jogo/atividade?id=" + bad)
        self.post("/api/jogo/atividade/apagar", {"id": a["id"]})
        self.assertFalse(Path(res["fit"]).exists() or Path(res["fit"]).with_suffix(".json").exists())
        self.assertEqual(self.get("/api/jogo/atividades")["items"], [])

    def test_closed_zone_refused(self):
        closed = [p for p in self.get("/api/jogo/places")["places"] if not p["open"]]
        if not closed:
            self.skipTest("todos os sítios abertos")
        req = urllib.request.Request(self.base + "/api/jogo/start",
                                     json.dumps({"place": closed[0]["name"]}).encode())
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 400)

    def test_devices_drive_ride_and_trainer(self):
        for d in self.bench.scan(0.1):
            if d["address"] in ("SIM:01", "SIM:02"):
                self.bench.connect(d["address"])
        self.game.start("Cais do Sodré", "aparelhos", 0.5)
        self.game.go_to("Miradouro de Santa Luzia")
        self.game.close()
        sent = []
        self.bench.grade = lambda address, g: sent.append((address, g))
        for k in range(4 * 240):
            if k % 4 == 0:
                self.bench.backend.emit_once()
            self.game.tick(k * 0.25)
        st = self.game.state()
        self.assertIsNotNone(st["ride"]["power_w"])
        self.assertGreater(st["ride"]["distance_km"], 0.3)
        self.assertTrue(sent and sent[0][0] == "SIM:01")


if __name__ == "__main__":
    unittest.main()


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game.close()

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def ride_until(self, cond, k0=1, limit=4 * 3600):
        k = k0
        while k < limit and not cond():
            self.game.tick(k * 0.25)
            k += 1
        return k

    def test_offers_are_real_places_with_personal_deadlines(self):
        self.game.start("Cais do Sodré", "teclado")
        self.game.tick(0.0)
        offers = self.game.state()["jobs"]["offers"]
        self.assertEqual([o["effort"]["zone"] for o in offers], [2, 3, 4, 5, 6])    # um de cada zona
        for o in offers:
            self.assertIn(o["kind"], ("food", "parcel"))
            self.assertTrue(0.2 <= o["leg_km"] <= 9)
            self.assertGreater(o["deadline_s"], o["expected_s"])     # a margem do nível
            if o["kind"] == "parcel":
                self.assertGreater(o["cargo_kg"], 0)
        # o mesmo jogador no mesmo sítio recebe os mesmos pedidos
        again = Game(self.bench, Path(self.tmp.name), world=world())
        again.close()
        again.start("Cais do Sodré", "teclado")
        again.tick(0.0)
        self.assertEqual([o["source"] for o in again.state()["jobs"]["offers"]], [o["source"] for o in offers])

    def test_full_delivery_gives_stars_and_xp(self):
        self.game.start("Cais do Sodré", "teclado")
        self.game.tick(0.0)
        offer = self.game.state()["jobs"]["offers"][0]
        self.game.accept(offer["id"])
        self.assertEqual(self.game.ride.destination_name, offer["pickup"]["name"])     # o GPS vai à recolha
        self.game.nudge_watts(80)
        k = self.ride_until(lambda: self.game.state()["jobs"]["active"][0]["state"] == "picked_up")
        self.assertEqual(self.game.ride.destination_name, offer["dropoff"]["name"])    # e depois à entrega
        self.game.pause(True)
        held = self.game.state()["jobs"]["active"][0]["left_s"]
        for i in range(40):
            self.game.tick(k * 0.25 + i)                                               # 40 s em pausa
        self.assertEqual(self.game.state()["jobs"]["active"][0]["left_s"], held)
        self.game.pause(False)
        k += 200
        self.ride_until(lambda: not self.game.state()["jobs"]["active"], k)
        done = self.game.state()["jobs"]["done"]
        self.assertEqual(len(done), 1)
        self.assertGreaterEqual(done[0]["stars"], 4)
        res = self.game.stop()
        self.assertEqual(len(res["deliveries"]), 1)
        saved = json.loads((Path(self.tmp.name) / "jogador.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["jobs_done"].get(offer["kind"]), 1)
        self.assertEqual(saved["ratings"], [done[0]["stars"]])
        self.assertGreater(res["xp"], 25)

    def test_unfinished_job_counts_as_abandon(self):
        self.game.start("Rossio", "teclado")
        self.game.tick(0.0)
        self.game.accept(self.game.state()["jobs"]["offers"][0]["id"])
        for k in range(1, 200):
            self.game.tick(k * 0.25)
        res = self.game.stop()
        self.assertEqual(res["abandoned"], 1)
        saved = json.loads((Path(self.tmp.name) / "jogador.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["abandons"], 1)

    def test_parcel_weighs_on_the_bike(self):
        self.game.start("Cais do Sodré", "teclado")
        self.game.tick(0.0)
        c = self.game.courier
        job = next((j for j in c.jobs.values() if j.order.cargo_kg > 0), None)
        if job is None:
            self.skipTest("sem encomendas nesta ronda")
        c.accept(job.order.id, 1.0)
        c.board.pick_up(job.order.id, 2.0)
        self.game.tick(0.25)
        self.assertEqual(self.game.ride.extra_kg, job.order.cargo_kg)


class GuideTest(unittest.TestCase):
    """A primeira vez a jogar: as boas-vindas e a volta guiada até à primeira entrega."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game.close()

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def run_guide(self, sport):
        g = self.game
        g.start(None, "teclado", sport=sport, guide=True)
        if sport != "run":
            g.nudge_watts(50)
        seen, arrived_at, offers_before = [], None, 0
        k = 1
        while k < 4 * 3600:
            g.tick(k * 0.25)
            k += 1
            st = g.state()
            step = st["guide"]["step"] if st["guide"] else None
            if not seen or seen[-1] != step:
                seen.append(step)
            if step in ("painel", "esforco", "gps", "cruzamentos"):
                offers_before += len(st["jobs"]["offers"]) + len(st["jobs"]["quests"]["offers"])
                self.assertIsNotNone(st["jobs"]["held"])
            if step == "telemovel" and arrived_at is None:
                arrived_at = (g.ride.arrived, g.ride.distance_m)
                self.assertEqual(st["jobs"]["quests"]["offers"], [])       # no guia, só entregas
            if step == "telemovel" and st["jobs"]["offers"]:
                g.accept(min(st["jobs"]["offers"], key=lambda o: o["to_pickup_km"] + o["leg_km"])["id"])
            if step == "fim":
                break
        return seen, arrived_at, offers_before

    def test_first_time_welcome_and_estimate(self):
        g = self.game
        v = g.guide_view()
        self.assertTrue(v["first"])
        self.assertEqual(v["routes"]["bike"], {"from": "Praça do Comércio", "to": "Rossio", "trip": "da Praça do Comércio ao Rossio"})
        v = g.guide_welcome({"sport": "bike", "weight_kg": "72", "unknown": True})
        self.assertFalse(v["first"])
        self.assertIsNone(v["ride"])                                          # a volta guiada ainda por fazer
        self.assertEqual((v["athlete"]["weight_kg"], v["athlete"]["ftp_w"]), (72.0, 180.0))   # 2,5 W/kg
        g.guide_welcome({"sport": "run", "weight_kg": 72, "run_pace": "4:45"})
        self.assertEqual(g.athlete_view()["run_pace"], "4:45")
        with self.assertRaises(ValueError):
            g.guide_welcome({"sport": "bike", "weight_kg": 72, "ftp_w": 9000})
        again = Game(self.bench, Path(self.tmp.name), world=world())         # fica guardado
        again.close()
        self.assertFalse(again.guide_view()["first"])
        # quem já jogava (com XP) não vê as boas-vindas
        other = tempfile.TemporaryDirectory()
        try:
            (Path(other.name) / "jogador.json").write_text(json.dumps({"xp": {"bike": 300}}), encoding="utf-8")
            old = Game(self.bench, Path(other.name), world=world())
            old.close()
            self.assertFalse(old.guide_view()["first"])
        finally:
            other.cleanup()

    def test_guided_ride_to_first_delivery(self):
        seen, arrived, held = self.run_guide("bike")
        self.assertEqual(seen, ["painel", "esforco", "gps", "cruzamentos", "telemovel", "recolha", "entrega", "fim"])
        self.assertTrue(arrived[0])                                           # chegou mesmo ao Rossio
        self.assertLess(arrived[1], 1500)
        self.assertEqual(held, 0)                                             # o telemóvel calado até lá
        g = self.game
        self.assertEqual(len(g.courier.done), 1)
        self.assertIsNone(g.guide_next())                                     # «Fechar»
        self.assertIsNone(g.state()["guide"])
        self.assertEqual(g.guide_view()["ride"], "done")
        res = g.stop()
        self.assertEqual(len(res["deliveries"]), 1)

    def test_guided_ride_rowing_and_running(self):
        for sport in ("row", "run"):
            seen, arrived, held = self.run_guide(sport)
            self.assertEqual(seen[-1], "fim", sport)
            self.assertTrue(arrived[0], sport)
            self.assertEqual(held, 0, sport)
            self.game.stop()

    def test_next_and_skip(self):
        g = self.game
        g.start(None, "teclado", guide=True)
        g.tick(0.25)
        self.assertEqual(g.state()["guide"]["step"], "painel")
        self.assertTrue(g.state()["guide"]["can_next"])
        g.guide_next()
        g.guide_next()
        g.guide_next()
        v = g.state()["guide"]
        self.assertEqual(v["step"], "cruzamentos")                            # este só passa ao chegar
        self.assertFalse(v["can_next"])
        self.assertIn("{esquerda}", v["text"])                                # a página põe as teclas do atleta
        g.guide_next()
        self.assertEqual(g.state()["guide"]["step"], "cruzamentos")
        g.guide_skip()
        self.assertIsNone(g.state()["guide"])
        self.assertEqual(g.guide_view()["ride"], "skipped")
        self.assertIsNone(g.state()["jobs"]["held"])
        for k in range(2, 6):
            g.tick(k * 0.25)
        self.assertTrue(g.state()["jobs"]["offers"])                          # sem guia, os pedidos voltam

    def test_gps_reaches_rossio_by_bike(self):
        """Os sentidos únicos obrigam a sair da zona aberta para chegar ao ponto do Rossio: o GPS leva ao ponto
        alcançável mais perto (antes dizia que não havia caminho)."""
        g = self.game
        g.start("Praça do Comércio", "teclado")
        g.go_to("Rossio")
        self.assertEqual(g.ride.destination_name, "Rossio")
        self.assertIsNotNone(g.ride.destination)
        j = g.world.g.junctions[g.ride.destination]
        x, y = g.world.g.projection.to_xy(*PLACES["Rossio"])
        self.assertLess(math.hypot(j.x - x, j.y - y), 150)


class RunRowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game.close()

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_run_speed_follows_effort_on_hills(self):
        from ergquest.play.ride import run_speed
        flat = run_speed(3.0, 1.0, 1.0)
        self.assertAlmostEqual(flat, 3.0)
        self.assertLess(run_speed(3.0, 1.0, 8.0), flat * 0.8)          # a rua sobe mais do que a passadeira
        self.assertGreater(run_speed(3.0, 1.0, -4.0), flat)            # a descer
        self.assertAlmostEqual(run_speed(3.0, 8.0, 8.0), 3.0)          # passadeira à inclinação da rua
        self.assertLess(run_speed(3.0, 0.0, 0.0, 75, 5), 3.0)          # carga

    def test_places_per_sport(self):
        row = {p["name"]: p for p in self.game.places("row")}
        self.assertTrue(row["Cais do Sodré (doca)"]["open"])
        self.assertFalse(row["Montijo (cais)"]["open"])                # outra margem: abre mais tarde
        run = {p["name"]: p for p in self.game.places("run")}
        self.assertTrue(run["Rossio"]["open"])

    def test_run_with_manual_treadmill(self):
        self.game.start("Rossio", "aparelhos", 0.5, "run")             # sem passadeira ligada: manual
        self.assertTrue(self.game.manual_treadmill and self.bench.treadmill_on)
        self.game.nudge_watts(25)
        self.game.nudge_incline(1)
        self.assertEqual(self.bench.treadmill.speed_kmh, 9.5)
        self.assertEqual(self.bench.treadmill.incline_pct, 0.5)
        for k in range(4 * 120):
            self.game.tick(k * 0.25)
        st = self.game.state()
        self.assertEqual(st["sport"], "run")
        r = st["ride"]
        self.assertGreater(r["distance_km"], 0.15)
        self.assertEqual(r["treadmill_kmh"], 9.5)
        self.assertIsNotNone(r["pace_s_km"])
        self.assertTrue(st["jobs"]["offers"])
        self.assertTrue(all(o["kind"] == "express" for o in st["jobs"]["offers"]))
        res = self.game.stop()
        self.assertEqual(res["sport"], "run")
        self.assertFalse(self.bench.treadmill_on)
        saved = json.loads((Path(self.tmp.name) / "jogador.json").read_text(encoding="utf-8"))
        self.assertGreater(saved["xp"].get("run", 0), 0)
        self.assertEqual(saved["xp"].get("bike", 0), 0)

    def test_row_ferry_between_docks(self):
        self.game.start("Cais do Sodré (doca)", "teclado", 0.5, "row")
        self.game.tick(0.0)
        offers = self.game.state()["jobs"]["offers"]
        self.assertTrue(offers)
        self.assertTrue(all(o["kind"] == "ferry" for o in offers))
        self.assertTrue(offers[0]["dropoff"]["name"].startswith("Cais"))
        self.game.accept(offers[0]["id"])
        k = 1
        while k < 4 * 3000 and self.game.state()["jobs"]["active"]:
            self.game.tick(k * 0.25)
            k += 1
        done = self.game.state()["jobs"]["done"]
        self.assertEqual(len(done), 1)
        self.assertIn("smoothness", done[0]["detail"])
        r = self.game.state()["ride"]
        self.assertEqual(r["grade"], 0.0)
        self.assertIsNotNone(r["pace_s_500"])
        res = self.game.stop()
        self.assertEqual(res["sport"], "row")
        self.assertIn("remada", res["fit"])

    def test_row_power_from_rower_moves_boat(self):
        for d in self.bench.scan(0.1):
            if d["address"] == "SIM:03":
                self.bench.connect("SIM:03")
        self.game.start("Cais do Sodré (doca)", "aparelhos", 0.5, "row")
        for k in range(4 * 60):
            if k % 4 == 0:
                self.bench.backend.emit_once()
            self.game.tick(k * 0.25)
        r = self.game.state()["ride"]
        self.assertGreater(r["power_w"], 0)
        self.assertGreater(r["speed_kmh"], 5)
        self.assertGreater(r["distance_km"], 0.08)
        self.assertIsNone(r["trainer_grade"])


class TrainingInWorldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game._ensure_loop = lambda: None            # passos à mão
        self.sent = []
        self.bench.grade = lambda a, g: self.sent.append(("grade", g))

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def connect(self, *addresses):
        for d in self.bench.scan(0.1):
            if d["address"] in addresses:
                self.bench.connect(d["address"])

    def run_for(self, seconds, emit=True):
        for k in range(int(seconds * 4)):
            if emit and k % 4 == 0:
                self.bench.backend.emit_once()
            self.game.tick(k * 0.25)

    def workout(self, sport, name=None):
        ws = self.game.workouts(sport)
        return next(w for w in ws if name is None or w["name"] == name)

    def test_erg_on_holds_watts_and_no_grade(self):
        self.connect("SIM:01", "SIM:02")
        erg = []
        orig = self.bench.erg
        self.bench.erg = lambda a, w: (erg.append(w), orig(a, w))
        self.game.start("Cais do Sodré", "aparelhos", 0.5, "bike", self.workout("bike")["id"], True)
        self.run_for(120)
        st = self.game.state()
        t = st["training"]
        self.assertEqual(t["mode"], "erg")
        self.assertTrue(erg)
        self.assertFalse(self.sent)                                   # o declive não vai ao rolo
        self.assertIsNotNone(t["target_w"])
        self.assertGreater(st["ride"]["distance_km"], 0.3)            # o mundo anda com os watts
        self.assertTrue(all(not o.get("training_pick") for o in st["ride"]["options"]))
        res = self.game.stop()
        self.assertEqual(res["training"]["name"], t["name"])
        self.assertIsNone(self.bench.desk.live)
        self.assertEqual(len(list((Path(self.tmp.name) / "atividades").glob("*.fit"))), 1)   # só o .fit da volta

    def test_erg_off_feels_road_and_suggests_branch(self):
        self.connect("SIM:01")
        self.game.start("Rossio", "aparelhos", 0.5, "bike", self.workout("bike")["id"], False)
        picks = 0
        for k in range(4 * 300):
            if k % 4 == 0:
                self.bench.backend.emit_once()
            self.game.tick(k * 0.25)
            if k % 20 == 0:
                opts = self.game.ride.options()
                picks += any(o.get("training_pick") for o in opts)
        t = self.game.state()["training"]
        self.assertEqual(t["mode"], "manual")
        self.assertTrue(self.sent)                                    # o rolo sente a estrada
        self.assertGreater(picks, 0)
        self.assertIn("aquecimento", t["block"])

    def test_gps_destination_wins_over_training_hint(self):
        self.game.start("Cais do Sodré", "teclado", 0.5, "bike", self.workout("bike")["id"], False)
        self.game.go_to("Praça do Comércio")
        for k in range(4 * 60):
            self.game.tick(k * 0.25)
            self.assertTrue(all(not o.get("training_pick") for o in self.game.ride.options()))

    def test_row_levels_follow_workout(self):
        self.connect("SIM:03")
        lv = []
        orig = self.bench.set_level
        self.bench.set_level = lambda a, l: (lv.append(l), orig(a, l))
        self.game.start("Cais do Sodré (doca)", "aparelhos", 0.5, "row",
                        self.workout("row", "Remo por níveis")["id"], False)
        self.run_for(330)
        self.assertIn(3, lv)                                          # aquecimento no nível 3
        self.assertIn(8, lv)                                          # bloco ativo no nível 8
        self.assertEqual(self.game.state()["training"]["equipment"], "Domyos 500B (15 níveis, Bluetooth)")

    def test_short_workout_finishes_and_ride_goes_on(self):
        from ergquest.training.blocks import Block, Workout
        w = self.bench.desk.library.save(Workout("Curto", "bike", "manual", [Block(dur=30, lo=60)]))
        self.game.start("Cais do Sodré", "teclado", 0.5, "bike", w.id, False)
        self.run_for(60, emit=False)
        st = self.game.state()
        self.assertTrue(st["training"]["finished"])
        self.assertIsNotNone(self.game.ride)
        self.assertTrue(any("Treino terminado" in e["text"] for e in st["ride"]["events"]))
        self.assertIsNone(self.bench.desk.live)

    def test_wrong_sport_workout_refused(self):
        with self.assertRaises(ValueError):
            self.game.start("Cais do Sodré", "teclado", 0.5, "bike", self.workout("row")["id"], False)
        self.assertIsNone(self.game.ride)


class DeadEndTest(unittest.TestCase):
    def test_one_way_dead_end_turns_around(self):
        from ergquest.world.navigation import Navigator
        g = world().g
        e = next(e for e in g.edges.values() if e.oneway == 1 and e.bike and e.mode == "road"
                 and not [o for o in g.outgoing(e.b, "bike") if o[0].id != e.id])
        nav = Navigator(g, "bike", e, True, 0.0)
        nav.advance(e.length + 5)
        self.assertFalse(nav.forward)
        self.assertTrue(any("meia-volta" in m for m in nav.log))


class GpsRulesTest(unittest.TestCase):
    """Volta livre: o atleta escolhe nas setas quando quiser. Com GPS: segue a rota."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world())
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_free_ride_arrows_mark_the_next_junction(self):
        self.game.start("Cais do Sodré", "teclado")
        self.game.turn("esquerda")
        st = self.game.state()["ride"]
        self.assertFalse(st["gps"])
        self.assertEqual(st["pending"], "esquerda")

    def test_gps_ride_ignores_arrows(self):
        self.game.start("Cais do Sodré", "teclado")
        self.game.go_to("Praça do Comércio")
        route = list(self.game.ride.nav.route)
        for a in ("esquerda", "direita", "trás"):
            self.game.turn(a)
        st = self.game.state()["ride"]
        self.assertTrue(st["gps"])
        self.assertIsNone(st["pending"])
        self.assertEqual(self.game.ride.nav.route, route)
        self.assertTrue(any("GPS ligado" in e["text"] for e in st["events"]))

    def test_toggle_gps_with_mission(self):
        self.game.start("Cais do Sodré", "teclado")
        self.game.tick(0.0)
        oid = self.game.state()["jobs"]["offers"][0]["id"]
        self.game.accept(oid)
        self.assertTrue(self.game.ride.gps_on)
        self.assertFalse(self.game.toggle_gps())             # desliga: volta livre
        for k in range(1, 20):
            self.game.tick(k * 0.25)
        self.assertFalse(self.game.ride.gps_on)              # a missão não volta a ligar o GPS sozinha
        self.game.turn("direita")
        self.assertEqual(self.game.ride.nav.pending, "direita")
        self.assertTrue(self.game.toggle_gps())              # liga: segue a missão
        self.assertTrue(self.game.ride.gps_on)
        self.assertIsNone(self.game.ride.nav.pending)


class VenueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=True)
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def test_every_venue_is_a_closed_circuit(self):
        import math
        from ergquest.world import metro
        for v in metro.VENUES:
            c = self.game.circuit(v.id)
            tol = 0.15 if v.kind == "crit_rua" else 0.02
            self.assertAlmostEqual(c.lap_m, v.lap_m, delta=v.lap_m * tol, msg=v.id)
            step = max(math.dist(a[:2], b[:2]) for a, b in zip(c.pts, c.pts[1:] + c.pts[:1]))
            self.assertLess(step, 400, v.id)                  # fechado, sem saltos
            view = c.view()
            self.assertEqual(len(view["pts"][0]), 4)
            if v.kind == "velodromo":
                self.assertEqual(max(b for *_, b in view["pts"]), 42.0)
                self.assertEqual(c.grade(10), 0.0)
            if v.kind == "crit_rua":
                self.assertTrue(view["streets"])

    def test_velodrome_counts_laps_and_writes_fit(self):
        self.game.virtual_w = 350
        self.game.start(None, "teclado", venue="v-tejo")
        st = self.game.state()
        self.assertIsNone(st["jobs"])                         # no recinto não há entregas
        self.assertEqual(st["ride"]["venue"]["lap_m"], 250)
        self.game.turn("esquerda")
        self.assertIsNone(self.game.ride.nav.pending)
        k = 1
        while self.game.ride.lap_times.__len__() < 3 and k < 4000:
            self.game.tick(k * 0.25)
            k += 1
        v = self.game.state()["ride"]["venue"]
        self.assertEqual(v["laps"], 3)
        self.assertLess(v["best_s"], 30)                      # 250 m a ~40 km/h
        with self.assertRaises(ValueError):
            self.game.accept("x")
        res = self.game.stop()
        self.assertEqual(len(res["laps"]), 3)
        self.assertEqual(res["venue"]["name"], "Velódromo do Tejo")
        self.assertTrue(res["fit"].endswith("Velódromo do Tejo.fit"))

    def test_indoor_crit_has_a_ramp_each_lap(self):
        self.game.start(None, "teclado", venue="cc-alcantara")
        c = self.game.ride.circuit
        grades = [c.grade(s) for s in range(0, int(c.lap_m), 25)]
        self.assertAlmostEqual(max(grades), 1.5, delta=0.1)
        self.assertAlmostEqual(min(grades), -1.5, delta=0.1)

    def test_run_track_and_rules(self):
        with self.assertRaises(ValueError):
            self.game.start(None, "teclado", sport="run", venue="v-tejo")     # velódromo não é para correr
        self.game.start(None, "teclado", sport="run", venue="pa-jamor")
        for k in range(1, 200):
            self.game.tick(k * 0.25)
        self.assertGreater(self.game.ride.v, 1.5)
        self.assertEqual(self.game.state()["ride"]["venue"]["kind"], "pista_aberta")
        self.game.stop()

    def test_closed_by_level_without_test_mode(self):
        g = Game(self.bench, Path(self.tmp.name), world=world())
        g._ensure_loop = lambda: None
        vs = {v["id"]: v for v in g.venues("bike")}
        self.assertFalse(vs["v-tejo"]["open"])
        with self.assertRaises(ValueError):
            g.start(None, "teclado", venue="v-tejo")
        runs = {v["id"]: v for v in g.venues("run")}
        self.assertTrue(runs["pc-terreiro"]["open"])         # a pista da Baixa abre logo


class VenueServerTest(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world(), open_all=True)
            game._ensure_loop = lambda: None
            httpd = serve(game, 0)
            port = httpd.server_address[1]
            try:
                get = lambda p: json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}{p}").read())
                vs = get("/api/jogo/venues?sport=bike")["venues"]
                self.assertEqual({v["kind"] for v in vs}, {"velodromo", "crit_coberto", "crit_rua"})
                c = get("/api/jogo/circuit?id=v-tejo")
                self.assertEqual(c["kind"], "velodromo")
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/jogo/start", method="POST",
                                             data=json.dumps({"venue": "cr-parque", "mode": "teclado"}).encode(),
                                             headers={"Content-Type": "application/json"})
                self.assertTrue(json.loads(urllib.request.urlopen(req).read())["ok"])
                self.assertEqual(get("/api/jogo/state")["ride"]["venue"]["id"], "cr-parque")
                game.stop()
            finally:
                httpd.shutdown()
                httpd.server_close()
                bench.backend.close()
                bench.recorder.close()


class ArrowsEverySportTest(unittest.TestCase):
    """As setas escolhem o caminho também a correr e a remar (sem comando)."""

    def test_run_and_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world())
            game._ensure_loop = lambda: None
            try:
                for sport, place in (("run", "Cais do Sodré"), ("row", "Cais do Sodré (doca)")):
                    game.start(place, "teclado", sport=sport)
                    game.turn("direita")
                    self.assertEqual(game.ride.nav.pending, "direita", sport)
                    before = game.ride.nav.forward
                    game.turn("trás")
                    self.assertNotEqual(game.ride.nav.forward, before, sport)
                    game.stop()
            finally:
                bench.backend.close()
                bench.recorder.close()


class InsideLevelAreaTest(unittest.TestCase):
    """Nenhuma entrega (recolha, entrega e o caminho todo) sai da área aberta pelo nível."""

    def test_offers_stay_inside(self):
        import random
        from ergquest.game.progression import Profile
        from ergquest.play.deliveries import Courier
        from ergquest.world.access import Access
        g = world().g
        prof = Profile("eu", 75.0, jobs_done={"food": 50, "parcel": 50, "express": 50, "ferry": 50})
        made = 0
        for sport, level in (("bike", 1), ("bike", 3), ("run", 1), ("run", 4), ("row", 1), ("row", 5)):
            acc = Access.for_level(level, sport)
            c = Courier(world(), prof, access=acc, sport=sport)
            # pontos perto da fronteira da área: onde o perigo é maior
            starts = [j for j in g.junctions.values() if j.id in c._net and c._open(j.id)
                      and any(not acc.can_use(g, e, f) for e, f in g.outgoing(j.id, sport))]
            for j in random.Random(level).sample(starts, min(6, len(starts))):
                for job in c.refresh(j.x, j.y, j.id):
                    made += 1
                    r1, r2 = c._route(j.id, job.pickup.junction), c._route(job.pickup.junction, job.dropoff.junction)
                    self.assertIn(c._zone(job.pickup.junction), acc.zones)
                    self.assertIn(c._zone(job.dropoff.junction), acc.zones)
                    for eid, fwd in (r1 or []) + (r2 or []):
                        self.assertTrue(acc.can_use(g, g.edges[eid], fwd), (sport, level, eid))
        self.assertGreater(made, 10)

    def test_gps_refuses_closed_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world())
            game._ensure_loop = lambda: None
            try:
                game.start("Cais do Sodré", "teclado")
                closed = [p["name"] for p in game.places("bike") if not p["open"]]
                self.assertTrue(closed)
                with self.assertRaises(ValueError):
                    game.go_to(closed[0])
                self.assertIsNone(game.ride.destination)
                game.stop()
            finally:
                bench.backend.close()
                bench.recorder.close()


class OptionsTest(unittest.TestCase):
    def test_defaults_limits_and_binds(self):
        from ergquest.play import options as om, ride as ride_mod, game as game_mod
        with tempfile.TemporaryDirectory() as tmp:
            o = om.Options(Path(tmp) / "opcoes.json")
            self.assertEqual(o.get("cartoes_m"), 120)
            o.update({"cartoes_m": 9999, "passadeira_inicio_kmh": "10,5".replace(",", "."), "rolo_intervalo_s": 3})
            self.assertEqual(o.get("cartoes_m"), 400)                    # limite
            self.assertEqual(ride_mod.OPTIONS_AHEAD_M, 400)              # aplicado ao módulo
            self.assertEqual(game_mod.RUN_START_KMH, 10.5)
            self.assertEqual(ride_mod.GRADE_SEND_S, 3)
            again = om.Options(Path(tmp) / "opcoes.json")                # gravado (só o que muda)
            self.assertEqual(again.get("cartoes_m"), 400)
            self.assertNotIn("dificuldade", json.loads((Path(tmp) / "opcoes.json").read_text()))
            o.reset()
            self.assertEqual(ride_mod.OPTIONS_AHEAD_M, 120)
            self.assertEqual(ride_mod.GRADE_SEND_S, 2.0)

    def test_uploads_exist_but_stay_off(self):
        from ergquest.play import options as om
        with tempfile.TemporaryDirectory() as tmp:
            o = om.Options(Path(tmp) / "opcoes.json")
            keys = ("envio_intervals", "envio_strava", "envio_trainingpeaks", "envio_garmin")
            o.update({k: True for k in keys})
            self.assertEqual([o.get(k) for k in keys], [False] * 4)
            names = {x["key"]: x for g in o.view()["groups"] for x in g["options"]}
            self.assertTrue(all(not names[k]["available"] for k in keys))

    def test_duplicate_keys_refused(self):
        from ergquest.play import options as om
        with tempfile.TemporaryDirectory() as tmp:
            o = om.Options(Path(tmp) / "opcoes.json")
            with self.assertRaises(ValueError):
                o.update({"tecla_gps": "p"})                             # já é a pausa
            o.update({"tecla_gps": "n"})
            self.assertEqual(o.get("tecla_gps"), "n")

    def test_profile_and_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world())
            game._ensure_loop = lambda: None
            httpd = serve(game, 0)
            port = httpd.server_address[1]
            post = lambda p, b: json.loads(urllib.request.urlopen(urllib.request.Request(
                f"http://127.0.0.1:{port}{p}", method="POST", data=json.dumps(b).encode(),
                headers={"Content-Type": "application/json"})).read())
            try:
                v = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jogo/opcoes").read())
                self.assertEqual([g["id"] for g in v["groups"]], ["jogo", "graficos", "som", "aparelhos", "teclas", "comando", "ligacoes"])
                self.assertEqual(v["athlete"]["run_pace"], "5:00")
                r = post("/api/jogo/perfil", {"athlete": {"weight_kg": "68,5", "ftp_w": 280, "run_pace": "4:30"}})
                self.assertEqual(r["result"]["run_pace"], "4:30")
                self.assertEqual(game.athlete().weight_kg, 68.5)
                self.assertEqual(game.athlete().run_pace_s_km, 270)
                bad = urllib.request.Request(f"http://127.0.0.1:{port}/api/jogo/perfil", method="POST",
                                             data=json.dumps({"athlete": {"ftp_w": 5000}}).encode())
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(bad)
                post("/api/jogo/opcoes", {"values": {"camara": "longe", "tecla_pausa": "k"}})
                st = game.state()
                self.assertEqual(st["client"]["camara"], "longe")
                self.assertEqual(st["client"]["tecla_pausa"], "k")
                post("/api/jogo/opcoes/repor", {"group": "teclas"})
                self.assertEqual(game.state()["client"]["tecla_pausa"], "p")
                self.assertEqual(game.state()["client"]["camara"], "longe")
            finally:
                game.options.reset()
                httpd.shutdown()
                httpd.server_close()
                bench.backend.close()
                bench.recorder.close()


class GraphicsOptionsTest(unittest.TestCase):
    def test_choices_defaults_and_client(self):
        from ergquest.play import options as om
        with tempfile.TemporaryDirectory() as tmp:
            o = om.Options(Path(tmp) / "opcoes.json")
            self.assertEqual((o.get("graficos_estilo"), o.get("graficos_qualidade"), o.get("graficos_hora")),
                             ("realista", "auto", "tarde"))
            o.update({"graficos_estilo": "ilustrado", "graficos_qualidade": "ultra", "graficos_hora": "noite"})
            self.assertEqual(o.get("graficos_estilo"), "ilustrado")
            self.assertEqual(o.get("graficos_qualidade"), "auto")                # escolha que não existe
            self.assertEqual(o.get("graficos_hora"), "noite")
            names = {x["key"]: x for g in o.view()["groups"] for x in g["options"]}
            self.assertEqual([c[0] for c in names["graficos_estilo"]["choices"]], ["realista", "ilustrado", "retro"])
            self.assertEqual(o.get("graficos_tempo"), "nuvens")
            self.assertEqual([c[0] for c in names["graficos_tempo"]["choices"]],
                             ["real", "limpo", "nuvens", "nublado", "chuva", "nevoeiro"])
            self.assertEqual([c[0] for c in names["graficos_qualidade"]["choices"]],
                             ["auto", "muito_baixa", "baixa", "media", "alta"])
            o.update({"graficos_tempo": "chuva"})
            self.assertEqual(o.get("graficos_tempo"), "chuva")
            self.assertIn("NVIDIA", names["graficos_qualidade"]["hint"])

    def test_state_and_module_are_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world())
            game._ensure_loop = lambda: None
            from ergquest.play.tempo import Weather
            game.weather = Weather(lambda: RealWeatherTest.RAIN)          # sem ir à Internet
            httpd = serve(game, 0)
            port = httpd.server_address[1]
            try:
                d = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jogo/tempo").read())
                self.assertTrue(d["ok"])
                self.assertGreater(d["rain"], 0.5)
                game.options.update({"graficos_hora": "por_do_sol", "graficos_fps": True})
                client = game.state()["client"]
                self.assertEqual(client["graficos_hora"], "por_do_sol")
                self.assertIs(client["graficos_fps"], True)
                self.assertEqual(client["graficos_estilo"], "realista")
                r = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/graficos.js")
                body = r.read().decode("utf-8")
                self.assertEqual(r.headers["Cache-Control"], "no-cache")      # atualizações chegam logo
                self.assertIn("export class Graphics", body)
                page = urllib.request.urlopen(f"http://127.0.0.1:{port}/jogo").read().decode("utf-8")
                self.assertIn('from "/static/graficos.js"', page)
                self.assertIn('from "/static/transito.js"', page)
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/transito.js").read().decode("utf-8")
                self.assertIn("export class Traffic", body)
                self.assertIn('from "/static/pose.js"', page)
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/pose.js").read().decode("utf-8")
                self.assertIn("export function bikePose", body)
                self.assertIn('from "/static/som.js"', page)
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/som.js").read().decode("utf-8")
                self.assertIn("export class Sound", body)
                self.assertIn('from "/static/vida.js"', page)
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/vida.js").read().decode("utf-8")
                self.assertIn("export class Vida", body)
                self.assertIn('from "/static/veiculos.js"', page)
                body = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/veiculos.js").read().decode("utf-8")
                self.assertIn("export function makeVehicle", body)
                vida = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jogo/vida").read())
                self.assertIn("28E", [l["id"] for l in vida["lines"]])
                self.assertIn('id="onui"', page)                              # o online: desafios e conversas
                self.assertIn('id="nearbox"', page)
                on = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/online").read())
                self.assertFalse(on["on"])                                    # ainda não ligado a nenhum servidor
                self.assertEqual(on["nearby"], [])
                self.assertIn('id="statui"', page)                            # as estatísticas
                st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/estatisticas").read())
                self.assertIn("sports", st)
                bo = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/bots/opcoes?sport=row").read())
                self.assertIn("salvamento", json.dumps(bo))                   # os desafios contra bots
                self.assertIn('id="welcome"', page)                          # as boas-vindas da primeira vez
                guia = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jogo/guia").read())
                self.assertIn("first", guia)
                self.assertEqual(guia["routes"]["row"]["to"], "Cais do Sodré (doca)")
                self.assertEqual((client["som_geral"], client["som_atleta"]), (70, 80))
                self.assertEqual(client["transito"], "normal")
                r = urllib.request.urlopen(f"http://127.0.0.1:{port}/static/three.module.min.js")
                self.assertIn("max-age", r.headers["Cache-Control"])
            finally:
                game.options.reset()
                httpd.shutdown()
                httpd.server_close()
                bench.backend.close()
                bench.recorder.close()


class CityTest(unittest.TestCase):
    """A cidade real (Overture): edifícios, uso do solo, árvores, marcos e a ponte."""

    def test_buildings_decode_around_baixa(self):
        import array, base64
        c = world().city
        self.assertIsNotNone(c)
        self.assertGreater(c.head["buildings"], 50000)
        a = c.around(0, 0, 1500, 600)
        b = array.array("h"); b.frombytes(base64.b64decode(a["buildings"]))
        k, n = 0, 0
        while k < len(b):                                                   # o formato que o cliente lê
            h, flags, nr = b[k], b[k + 1], b[k + 2]
            self.assertTrue(25 <= h <= 3000 and 1 <= nr < 50)
            pts = sum(b[k + 3:k + 3 + nr])
            xs = b[k + 3 + nr:k + 3 + nr + 2 * pts]
            self.assertLess(max(abs(v) for v in xs), 10000)                   # dm à volta do centro (raio + células)
            k += 3 + nr + 2 * pts
            n += 1
        self.assertEqual(n, a["nb"])
        self.assertGreater(n, 2000)
        self.assertGreater(a["nt"], 100)
        g = a["ground"]
        self.assertEqual(len(base64.b64decode(g["data"])), g["nx"] * g["ny"])

    def test_ground_classes(self):
        c, P = world().city, world().g.projection
        self.assertEqual(c.ground_at(*P.to_xy(38.7285, -9.1545)), "relva")        # Parque Eduardo VII
        self.assertEqual(c.ground_at(*P.to_xy(38.7250, -9.1900)), "mata")         # Monsanto
        self.assertEqual(c.ground_at(*P.to_xy(38.7139, -9.1394)), "calcada")      # Rossio

    def test_landmarks_and_arch_on_rua_augusta(self):
        marks = {m["id"]: m for m in world().area(0, -200, 600, buildings_m=200)["city"]["marks"]}
        self.assertTrue({"arco-augusta", "santa-justa", "ponte-25-abril", "cristo-rei"} <= set(marks))
        arco = marks["arco-augusta"]
        self.assertAlmostEqual(abs(arco["heading"]), 74, delta=10)            # virado para a rua, que passa por baixo
        g = world().g
        self.assertTrue(any(e.name == "Rua Augusta" and _near_line(e.points, arco["x"], arco["y"]) for e in g.edges.values()))

    def test_bridge_deck_is_high(self):
        w = world()
        bridge = next(m for m in w.bridges if m["id"] == "ponte-25-abril")
        self.assertGreater(max(z for z in bridge["deck"] if z is not None), 70)
        for e in w.g.edges.values():
            if e.lock == "ponte-25-abril" and e.length > 3000:
                zs = w.heights(e)
                self.assertGreater(min(zs[2:-2]), 40)                          # nunca desce ao rio
                self.assertAlmostEqual(zs[0], w.g.junctions[e.a].ele, delta=0.5)
                self.assertAlmostEqual(zs[-1], w.g.junctions[e.b].ele, delta=0.5)
                self.assertLess(max(abs(gr) for _, gr in e.profile), 4.5)
                self.assertAlmostEqual(sum(l for l, _ in e.profile), e.length, delta=1)

    def test_client_knows_every_style_and_weather(self):
        import re
        from ergquest.play import options as om
        js = (Path(__file__).resolve().parents[1] / "ergquest/play/static/graficos.js").read_text(encoding="utf-8")
        opts = {o.key: o for o in om.OPTIONS}
        styles = re.search(r'const STYLES = \[([^\]]*)\]', js).group(1)
        self.assertEqual(re.findall(r'"(\w+)"', styles), [c[0] for c in opts["graficos_estilo"].choices])
        block = js[js.index("const WEATHER = {"):js.index("};", js.index("const WEATHER = {"))]
        weathers = re.findall(r"^  (\w+): \{", block, re.M)
        self.assertEqual(["real"] + weathers, [c[0] for c in opts["graficos_tempo"].choices])
        # cada nível de qualidade tem os seus raios no cliente
        levels = [c[0] for c in opts["graficos_qualidade"].choices if c[0] != "auto"]
        self.assertEqual(re.findall(r'"(\w+)"', re.search(r'const LEVELS = \[([^\]]*)\]', js).group(1)), levels)
        for table in ("QUALITY", "PROPS_M", "SCATTER_MAX", "BUILDINGS_M", "FAR_M", "LOD_M", "RAIN_DROPS"):
            body = re.search(r"const %s = \{(.*?)\};" % table, js, re.S).group(1)
            self.assertEqual(re.findall(r"(\w+): ", body)[:len(levels)] if table != "QUALITY" else
                             re.findall(r"^  (\w+): \{", body, re.M), levels, table)
        self.assertIn('"graficos_tempo"', (Path(__file__).resolve().parents[1] / "ergquest/play/jogo.html").read_text(encoding="utf-8"))

    def test_far_city_blocks(self):
        from ergquest.play.cidade import BLOCK_M, City
        c = City()
        a, n = c.blocks(0, 0, 1000, 3000)
        self.assertGreater(n, 1000)                                    # Lisboa vê-se ao longe
        rec = [a[k:k + 4] for k in range(0, len(a), 4)]
        for dx, dy, side, h in rec:
            self.assertTrue(1000 - BLOCK_M < math.hypot(dx, dy) <= 3000 + BLOCK_M)
            self.assertTrue(0 < side <= BLOCK_M * 10 and 0 < h < 3000)
        self.assertEqual(c.blocks(0, 0, 1000, 900)[1], 0)
        self.assertGreater(sum(h for *_, h in rec) / n, 60)            # alturas médias plausíveis (dm)
        page = (Path(__file__).resolve().parents[1] / "ergquest/play/jogo.html").read_text(encoding="utf-8")
        self.assertIn("f=${GFX.farRadius}", page)

    def test_client_asks_for_buildings_by_quality(self):
        js = (Path(__file__).resolve().parents[1] / "ergquest/play/static/graficos.js").read_text(encoding="utf-8")
        self.assertIn("export const BUILDINGS_M", js)
        page = (Path(__file__).resolve().parents[1] / "ergquest/play/jogo.html").read_text(encoding="utf-8")
        self.assertIn("b=${GFX.buildingsRadius}", page)


class TrafficTest(unittest.TestCase):
    """O trânsito e as faixas (static/transito.js), corridos em Node: os carros dão 1,5 m, esperam atrás quando
    não há espaço, param nos cruzamentos, nunca se tocam; e a animação segue a cadência dos aparelhos."""

    def test_roads_carry_one_way_and_keyboard_cadence_stops_without_watts(self):
        w = world()
        x, y = w.g.projection.to_xy(38.7105, -9.1385)
        roads = w.roads(x, y, 400, "bike")
        self.assertTrue(all(r["one"] in (-1, 0, 1) for r in roads))
        self.assertTrue(any(r["one"] for r in roads))                       # a Baixa tem sentidos únicos
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=w)
            game.close()
            try:
                game.start("Cais do Sodré", "teclado")
                for k in range(1, 9):
                    game.tick(k * 0.25)
                self.assertTrue(50 <= game.ride.cadence <= 95)                      # sai da velocidade e da mudança
                game.virtual_w = 0.0
                for k in range(9, 13):
                    game.tick(k * 0.25)
                self.assertEqual(game.ride.cadence, 0.0)                         # sem watts: a rodar sem pedalar
            finally:
                bench.backend.close()
                bench.recorder.close()

    def test_traffic_simulation(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("sem Node.js")
        root = Path(__file__).resolve().parents[1]
        w = world()
        x, y = w.g.projection.to_xy(38.7105, -9.1385)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "ruas.json"
            f.write_text(json.dumps({"x": x, "y": y, "roads": w.roads(x, y, 700, "bike")}), encoding="utf-8")
            res = subprocess.run([node, str(root / "tests/transito_sim.mjs"), str(root / "ergquest/play/static/transito.js"),
                                  str(f)], capture_output=True, text=True, encoding="utf-8", timeout=300)
        self.assertEqual(res.returncode, 0, res.stderr)
        d = json.loads(res.stdout)
        # ultrapassa a bicicleta com 1,5 m, sem lhe tocar
        self.assertTrue(d["pass"]["passed"])
        self.assertGreaterEqual(d["pass"]["minGap"], 1.45)
        self.assertEqual(d["pass"]["overlaps"], 0)
        # numa rua estreita não ultrapassa: fica atrás, à velocidade dela
        self.assertEqual((d["narrow"]["overlaps"], d["narrow"]["alongside"]), (0, 0))
        self.assertGreater(d["narrow"]["minBehind"], 4)
        self.assertAlmostEqual(d["narrow"]["carV"], 3, delta=0.5)
        # no cruzamento, para e deixa a bicicleta passar primeiro
        self.assertTrue(d["junction"]["stopped"] and d["junction"]["waitedFirst"])
        self.assertEqual(d["junction"]["overlaps"], 0)
        self.assertGreater(d["junction"]["minD"], 4)
        # a cadência: a dos aparelhos (0 = sem pedalar) ou um ritmo normal para a velocidade
        g = d["gait"]
        self.assertEqual((g["bikeReal"], g["bikeCoast"], g["runReal"], g["rowReal"], g["still"]), (92, 0, 88, 28, 0))
        self.assertTrue(75 <= g["bikeNone"] <= 98 and 77 <= g["runNone"] <= 98 and 18 <= g["rowNone"] <= 34)
        self.assertTrue(g["walk"])
        self.assertEqual(g["sweep"], [1, 0, -1, 0])                         # remada: ataque, meio, fim, regresso
        # 16 atletas e 30 carros em 5 minutos na Baixa: os carros nunca se tocam e quase nunca param de vez
        dense = d["dense"]
        self.assertEqual(dense["carCar"], 0)
        self.assertGreater(dense["moving"], 0.85)
        self.assertLess(dense["athCarFrames"], dense["frames"] * 0.01)


    def test_body_poses(self):
        """Os corpos (static/pose.js), em Node: os pés seguem os pedais, um pé está sempre no chão a correr, as
        mãos chegam aos punhos dos remos e os ossos encaixam uns nos outros (anca-joelho-tornozelo, ombro-cotovelo-mão)."""
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("sem Node.js")
        root = Path(__file__).resolve().parents[1]
        res = subprocess.run([node, str(root / "tests/pose_check.mjs"), str(root / "ergquest/play/static/pose.js")],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        d = json.loads(res.stdout)
        self.assertEqual(d["nan"], 0)
        self.assertLess(d["pedal"], 0.005)
        self.assertLess(d["joints"], 0.001)
        self.assertAlmostEqual(d["ground"], BODY_ANKLE, delta=0.005)
        self.assertAlmostEqual(d["air"], BODY_ANKLE, delta=0.005)
        self.assertLess(d["oar"], 0.04)

    def test_city_life(self):
        """A vida na cidade (static/vida.js com o trânsito), em Node: os elétricos, ascensores e cacilheiros
        andam e param nas paragens; param antes de um atleta na via; as ruas estreitas com carris ficam só para
        o elétrico; quem anda a pé fica no passeio e só atravessa quando não vem ninguém; e, na Baixa e em
        Santos, nada toca em nada."""
        import gzip
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("sem Node.js")
        root = Path(__file__).resolve().parents[1]
        vida = root / "data/lisboa-vida.json.gz"
        if not vida.exists():
            self.skipTest("sem os dados da vida na cidade")
        w = world()
        sites = []
        for name, lat, lon, line in (("Baixa", 38.7105, -9.1370, "28E"), ("Santos", 38.7070, -9.1560, "15E")):
            x, y = w.g.projection.to_xy(lat, lon)
            sites.append({"name": name, "x": x, "y": y, "line": line, "roads": w.roads(x, y, 700, "bike")})
        with tempfile.TemporaryDirectory() as tmp:
            fv, fs = Path(tmp) / "vida.json", Path(tmp) / "sitios.json"
            fv.write_bytes(gzip.decompress(vida.read_bytes()))
            fs.write_text(json.dumps(sites), encoding="utf-8")
            res = subprocess.run([node, str(root / "tests/vida_check.mjs"), str(root / "ergquest/play/static/vida.js"),
                                  str(root / "ergquest/play/static/transito.js"), str(fv), str(fs)],
                                 capture_output=True, text=True, encoding="utf-8", timeout=600)
        self.assertEqual(res.returncode, 0, res.stderr)
        d = json.loads(res.stdout)
        s = d["solo"]
        # as linhas todas: 8 de elétrico e metro, 4 ascensores, 6 carreiras de cacilheiros
        self.assertEqual(s["lines"], 18)
        self.assertEqual((s["nan"], s["tt"]), (0, 0))
        self.assertEqual(s["cablesBothEnds"], s["cables"])
        self.assertGreater(s["dwells"], 40)
        self.assertGreater(s["ends"], 10)
        for kind, km in (("remodelado", 0.8), ("articulado", 2), ("mst", 3), ("ascensor", 0.5), ("cacilheiro", 2)):
            self.assertGreater(s["minTravel"][kind], km * 1000, kind)
        # um elétrico para antes do atleta na via (e toca o sino); depois segue
        st = d["stop"]
        self.assertGreater(st["minGap"], 0.5)
        self.assertGreater(st["after"], st["stoppedAt"] + 100)
        self.assertGreater(st["bells"], 0)
        # o cacilheiro para longe do remador; o ascensor: carros em sentidos opostos que param os dois
        self.assertGreater(d["ferry"]["minGap"], 8)
        self.assertEqual(d["ferry"]["v"], 0)
        c = d["cable"]
        self.assertTrue(c["opposite"] and c["moving"] and c["held"] and c["sameSpeed"])
        self.assertGreater(c["gap"], 0.5)
        # rua estreita com carris: sem carros; larga: com carros
        self.assertEqual(d["rails"], {"narrow": [True, False], "wide": [True, True]})
        p = d["walk"]
        self.assertTrue(p["onSidewalk"] and p["rightSide"] and p["done"])
        self.assertGreater(p["waited"], 1)
        self.assertEqual(p["crossedWhileNear"], 0)
        for site in d["sites"]:
            self.assertEqual(site["bad"], {"tc": 0, "ta": 0, "cw": 0, "tw": 0, "aw": 0, "nan": 0}, site["name"])
            self.assertGreater(site["maxWalkers"], 20, site["name"])
            self.assertGreater(site["crossing"], 0, site["name"])

    def test_sound_rules(self):
        """O som (static/som.js), em Node: dois passos por passada e uma entrada e saída da pá por remada, à
        cadência; o sinal certo para cada mensagem; os sinos às horas; vento, roda livre, calçada, pássaros,
        gaivotas e grilos onde e quando devem; nada da cidade nos recintos cobertos."""
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("sem Node.js")
        root = Path(__file__).resolve().parents[1]
        res = subprocess.run([node, str(root / "tests/som_check.mjs"), str(root / "ergquest/play/static/som.js")],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        d = json.loads(res.stdout)
        self.assertEqual(d["steps"], round(d["cycles"]) * 2)
        self.assertEqual(d["row"], [round(d["cycles"])] * 2)
        self.assertEqual(d["still"], 0)
        self.assertEqual(d["order"], [0, 1])
        c = d["cues"]
        want = ["curva", "telemovel", "recolha", "recolha", "sucesso", "segmento", "meta", "recorde", "recorde", "falhou",
                "contagem", "partida", "volta", "volta", "alerta", "mudanca", "grupo", None, None]
        self.assertEqual(list(c.values()), want)
        self.assertEqual(d["bells"], [10, 12, 1, 0, 1, 0])
        self.assertEqual(d["surface"], ["calcada", "asfalto", "terra", "madeira", "tartan", "agua"])
        self.assertEqual(d["att"], sorted(d["att"], reverse=True))
        self.assertAlmostEqual(d["fw"], 89.9, delta=0.2)
        m = d["mix"]
        self.assertEqual(m["null"], 0)
        self.assertLess(m["windSlowFast"][0] * 5, m["windSlowFast"][1])
        self.assertEqual(m["coast"], [True, 0, 0, True])          # a pedalar: corrente; sem pedalar: roda livre
        self.assertEqual(m["calcada"], [True, 0])
        self.assertEqual(m["park"], [True, 0, True])              # pássaros de dia, grilos à noite
        self.assertEqual(m["river"], [True, True, 0])
        self.assertEqual(m["indoor"], [0, 0, 0])
        self.assertEqual(m["row"], [True, True, 0])
        self.assertEqual(m["run"], [0, 0])


BODY_ANKLE = 0.07                 # a altura do tornozelo com o pé no chão (BODY.ankle)


def _near_line(pts, x, y, tol=1.0):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy or 1.0
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
        if (x1 + dx * t - x) ** 2 + (y1 + dy * t - y) ** 2 < tol * tol:
            return True
    return False


class ActivitiesTest(unittest.TestCase):
    def test_reads_fit_without_summary_and_other_devices(self):
        import struct
        from ergquest.play.activities import Activities
        from ergquest.shared import fit, fitread
        with tempfile.TemporaryDirectory() as tmp:
            t0 = 1_700_000_000
            ss = [fit.Sample(t=t0 + i, power_w=150 + i % 50, hr_bpm=120 + i % 30, speed_mps=3.0,
                             distance_m=3.0 * i, altitude_m=5.0) for i in range(400)]
            p = fit.write_activity(Path(tmp) / "20231114-221320-limiar-2x20.fit", "row", ss, "Limiar")
            d = fitread.read(p)
            self.assertEqual((d.sport, d.start, len(d.records)), ("row", t0, 400))
            self.assertAlmostEqual(d.records[10]["speed"], 3.0)
            item = Activities(tmp).list(ftp_w=250)["items"][0]
            self.assertEqual((item["title"], item["kind"], item["sport"]), ("Limiar 2x20", "fit", "row"))
            self.assertEqual(item["duration_s"], 399)
            # um .fit doutro aparelho: cabeçalho de 12 bytes, big-endian e tempo comprimido
            body = bytearray()
            body += bytes([0x40, 0, 1]) + struct.pack(">H", 20) + bytes([2, 253, 4, 0x86, 7, 2, 0x84])
            body += bytes([0x00]) + struct.pack(">IH", 1_000_000_000, 250)
            body += bytes([0x41, 0, 1]) + struct.pack(">H", 20) + bytes([1, 7, 2, 0x84])
            for k in range(1, 4):                                      # tempo comprimido +k s
                body += bytes([0x80 | (1 << 5) | ((1_000_000_000 + k) & 0x1F)]) + struct.pack(">H", 260 + k)
            raw = struct.pack("<BBHI4s", 12, 0x10, 100, len(body), b".FIT") + bytes(body) + b"\0\0"
            q = Path(tmp) / "garmin.fit"
            q.write_bytes(raw)
            r = fitread.read(q)
            self.assertEqual([x["power"] for x in r.records], [250, 261, 262, 263])
            self.assertEqual([x["t"] - r.records[0]["t"] for x in r.records], [0, 1, 2, 3])
            (Path(tmp) / "estragado.fit").write_bytes(b"isto nao e um fit")
            items = Activities(tmp).list()["items"]
            self.assertEqual(len(items), 3)
            self.assertFalse(next(i for i in items if i["id"] == "estragado")["readable"])


class RealWeatherTest(unittest.TestCase):
    RAIN = {"current": {"time": "2026-12-14T15:00", "temperature_2m": 13.2, "precipitation": 1.4, "weather_code": 63,
                        "cloud_cover": 100, "visibility": 6000, "is_day": 1},
            "daily": {"sunrise": ["2026-12-14T07:45"], "sunset": ["2026-12-14T17:16"]}}

    def test_sky_from_open_meteo(self):
        from ergquest.play import tempo
        clear = tempo.sky({"weather_code": 0, "cloud_cover": 3, "precipitation": 0, "visibility": 30000})
        self.assertEqual((clear["rain"], clear["grey"], clear["fog"]), (0, 0, 1.0))
        self.assertLess(clear["cover"], 0.1)
        rain = tempo.sky(self.RAIN["current"])
        self.assertGreater(rain["rain"], 0.6)
        self.assertGreaterEqual(rain["grey"], 0.75)
        self.assertEqual(rain["wet"], 1.0)
        self.assertEqual(rain["name"], "chuva")
        fog = tempo.sky({"weather_code": 45, "cloud_cover": 80, "visibility": 400})
        self.assertGreaterEqual(fog["fog"], 6)
        self.assertEqual(fog["rain"], 0)

    def test_cache_and_offline(self):
        from ergquest.play import tempo
        calls, t = [], [0.0]

        def fetch():
            calls.append(1)
            if len(calls) == 1:
                raise OSError("sem rede")
            return self.RAIN
        w = tempo.Weather(fetch)
        self.assertFalse(w.now(lambda: t[0])["ok"])
        t[0] = 60
        self.assertFalse(w.now(lambda: t[0])["ok"])                     # não insiste antes de 2 minutos
        t[0] = tempo.RETRY_S + 1
        d = w.now(lambda: t[0])
        self.assertTrue(d["ok"])
        self.assertEqual(d["sunset"], "2026-12-14T17:16")
        self.assertIn("Open-Meteo", d["attribution"])
        t[0] += tempo.CACHE_S - 10
        w.now(lambda: t[0])
        self.assertEqual(len(calls), 2)                                  # 10 minutos de cache
        self.assertIn("latitude=38.711", tempo.URL.format(lat=tempo.LAT, lon=tempo.LON))
