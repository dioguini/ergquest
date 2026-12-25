"""Pedidos por zona de treino, vento e maré, turnos, clientes habituais e histórias."""
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.game.esforco import EASY, EFFORTS, ZONE_XP, ZONES, Meter, zone_of, zone_score, zone_xp
from ergquest.play.ambiente import Ambient, tidal_flow, tide
from ergquest.play.clientes import STORIES, STORY_XP, Clients, client_key
from ergquest.play.game import Game
from ergquest.play.server import serve
from ergquest.play.tempo import Weather
from ergquest.play.turnos import MINUTES, PLANS, Shift
from ergquest.play.world import World
from ergquest.shared.movement import Bike, Rower, Runner
from ergquest.shared.physics import power_required, wind_grade

_W = None
PLACE = {"bike": "Praça do Comércio", "run": "Rossio", "row": "Terreiro do Paço (cais)"}


def world():
    global _W
    _W = _W or World()
    return _W


class Base(unittest.TestCase):
    def game(self, sport="bike", place=None, open_all=False, **options):
        tmp = tempfile.TemporaryDirectory()
        bench = Bench(lambda log: SimBackend(log, period=3600), tmp.name, home=tmp.name)
        g = Game(bench, Path(tmp.name), world=world(), open_all=open_all)
        g._ensure_loop = lambda: None
        self.addCleanup(tmp.cleanup)
        self.addCleanup(bench.recorder.close)
        self.addCleanup(bench.backend.close)
        self.addCleanup(g.close)
        if options:
            g.options.update(options)
        g.start(place or PLACE[sport], mode="teclado", sport=sport)
        g.t = 0.0
        g.tick(0.0)
        return g

    @staticmethod
    def push(g, x):
        """Vai a esta fração do limiar."""
        if g.sport == "run":
            g.bench.treadmill_action("speed", round(x * g.courier.threshold * 3.6, 1))
        else:
            g.virtual_w = x * g.courier.threshold

    @staticmethod
    def run_for(g, seconds, until=lambda: False):
        end = g.t + seconds
        while g.t < end and not until():
            g.t += 0.25
            g.tick(g.t)

    def deliver(self, g, order, intensity):
        self.push(g, EASY[g.sport])
        g.accept(order.id)
        self.run_for(g, 1500, lambda: order.state.value == "picked_up")
        self.push(g, intensity)
        self.run_for(g, 2400, lambda: order.state.value == "done")
        self.assertEqual(order.state.value, "done")


class EffortTest(unittest.TestCase):
    def test_zones_follow_the_threshold(self):
        for sport in EFFORTS:
            for z in ZONES:
                self.assertEqual(zone_of(sport, EFFORTS[sport][z].target), z)
            secs = [EFFORTS[sport][z].secs for z in ZONES]
            self.assertTrue(all(a[1] > b[1] and a[0] > b[0] for a, b in zip(secs, secs[1:])))    # mais duro, mais curto
        self.assertEqual(EFFORTS["bike"][5].range_text("bike", 200), "210–240 W")
        self.assertEqual(EFFORTS["bike"][5].range_text("bike", 300), "315–360 W")

    def test_the_meter_counts_time_in_the_zone(self):
        m = Meter(EFFORTS["bike"][4])
        for _ in range(400):
            m.tick(0.25, 0.97, 0.0)
        self.assertGreater(m.share, 0.8)
        low = Meter(EFFORTS["bike"][4])
        for _ in range(400):
            low.tick(0.25, 0.7, 0.0)
        self.assertEqual(low.share, 0)
        self.assertTrue(low.view()["low"])
        self.assertEqual(zone_xp(1.0), ZONE_XP)
        self.assertEqual(zone_xp(0.2), 0)
        self.assertGreater(zone_score(1.0, 1.0), zone_score(1.0, 0.0))


class ZoneOrdersTest(Base):
    def test_there_is_always_one_of_each_zone_at_level_one(self):
        for sport in PLACE:
            g = self.game(sport)
            self.run_for(g, 12)
            offers = g.state()["jobs"]["offers"]
            self.assertLessEqual({2, 3, 4, 5, 6}, {o["effort"]["zone"] for o in offers}, sport)
            by = {o.zone: o for o in reversed(g.courier.board.offers())}
            self.assertGreater(by[2].effort_s, by[4].effort_s)
            self.assertGreater(by[4].effort_s, by[5].effort_s)
            self.assertGreater(by[5].effort_s, by[6].effort_s)
            for o in by.values():
                self.assertGreater(o.effort_limit_s, o.effort_s)
                self.assertAlmostEqual(o.deadline_s, o.approach_limit_s + o.effort_limit_s, delta=1)
            if sport == "bike":
                self.assertGreater(by[5].cooling, by[2].cooling)                       # a comida dura o que dura o esforço

    def test_the_zone_taken_comes_back(self):
        g = self.game()
        self.run_for(g, 8)
        o = next(o for o in g.courier.board.offers() if o.zone == 6)
        self.deliver(g, o, EFFORTS["bike"][6].target)
        self.run_for(g, 25)
        self.assertIn(6, {o.zone for o in g.courier.board.offers()})

    def test_the_right_effort_is_on_time_and_pays(self):
        g = self.game()
        self.run_for(g, 8)
        o = next(o for o in g.courier.board.offers() if o.zone == 5)
        self.deliver(g, o, EFFORTS["bike"][5].target)
        self.assertEqual((o.stars, o.detail["punctuality"]), (5, 1.0))
        self.assertGreater(o.detail["zone_share"], 0.8)
        e = g.stop()["efforts"]
        self.assertEqual((e["items"][0]["zone"], e["items"][0]["xp"]), (5, e["xp"]))
        self.assertGreater(e["xp"], 0)

    def test_too_easy_is_late(self):
        g = self.game("run")
        self.run_for(g, 8)
        o = next(o for o in g.courier.board.offers() if o.zone == 5)
        self.deliver(g, o, 0.8)
        self.assertLess(o.detail["punctuality"], 1.0)
        self.assertLess(o.stars, 5)
        self.assertEqual(g.stop()["efforts"]["xp"], 0)

    def test_urgent_errands_are_short_and_hard(self):
        import random
        g = self.game(open_all=True)
        x, y, _, _ = g.ride.position()
        q = None
        for i in range(12):
            q = q or g.quests._urgent(random.Random(i), x, y, g.ride.nav.junction_ahead)
        self.assertIn(q.zone, (4, 5, 6))
        self.assertTrue(q.urgent and len(q.stops) == 2)
        self.assertLess(q.effort_limit_s, 700)
        g.quests.offers = [q]
        g.accept_quest(q.id)
        self.push(g, 0.6)
        self.run_for(g, 1500, lambda: q.visited)
        self.push(g, EFFORTS["bike"][q.zone].target)
        self.run_for(g, 900, lambda: q.state == "done")
        self.assertEqual((q.state, q.stars), ("done", 5))


class WeatherTest(Base):
    def test_wind_in_the_power_balance(self):
        self.assertGreater(power_required(80, .32, .005, 8, 0, 4), power_required(80, .32, .005, 8, 0))
        self.assertLess(power_required(80, .32, .005, 8, 0, -4), power_required(80, .32, .005, 8, 0))
        self.assertGreater(wind_grade(8, 4, 80), 0)
        self.assertLess(wind_grade(8, -4, 80), 0)
        self.assertLessEqual(abs(wind_grade(12, 30, 60)), 4)

    def test_wind_and_current_change_the_speed(self):
        for m in (Bike(250, 75), Runner(4.0, 75), Rower(200, 75)):
            still = m.speed_at(0.75, 0.0)
            self.assertLess(m.speed_at(0.75, 0.0, head=5), still)
            self.assertGreater(m.speed_at(0.75, 0.0, head=-5), still)
        self.assertAlmostEqual(Rower(200, 75).speed_at(0.75, 0.0, flow=0.5) - Rower(200, 75).speed_at(0.75, 0.0), 0.5, delta=0.05)

    def test_two_tides_a_day(self):
        t0 = 1767225600
        h = [tide(t0 + 600 * i)[0] for i in range(6 * 24 * 14)]
        tops = [i for i in range(1, len(h) - 1) if h[i - 1] < h[i] >= h[i + 1]]
        self.assertAlmostEqual((tops[-1] - tops[0]) / (len(tops) - 1) / 6, 12.42, delta=0.1)     # horas entre preia-mares
        flows = [tidal_flow(t0 + 600 * i) for i in range(144)]
        self.assertTrue(min(flows) < -0.2 and max(flows) > 0.2)

    def test_real_weather_and_the_xp_of_bad_weather(self):
        real = {"ok": True, "wind": 12.0, "wind_from": 270, "rain": 1.0}
        a = Ambient(world(), "bike", "real", 0, real)
        self.assertTrue(a.real)
        self.assertGreater(a.head(180, 1.0), 5)                         # vem de oeste: contra quem vai para oeste
        self.assertLess(a.head(0, 1.0), -5)
        self.assertAlmostEqual(a.xp_pct, 0.35, delta=0.01)
        self.assertGreater(a.crr_x, 1.0)
        self.assertEqual(Ambient(world(), "bike", "limpo", 0).xp_pct, 0)

    def test_the_game_feels_it_and_the_option_turns_it_off(self):
        g = self.game(graficos_tempo="chuva")
        self.run_for(g, 5)
        s = g.state()
        self.assertGreater(s["env"]["wind_kmh"], 10)
        self.assertGreater(s["env"]["xp_pct"], 0)
        g.options.update({"tempo_fisica": False})
        self.run_for(g, 1)
        self.assertIsNone(g.ride.env)
        self.assertIsNone(g.state()["env"])
        row = self.game("row")
        self.assertIn("maré", row.state()["env"]["tide"])

    def test_real_wind_reaches_the_ride(self):
        g = self.game()
        g.weather = Weather(lambda: {"current": {"weather_code": 61, "cloud_cover": 90, "precipitation": 2,
                                                 "wind_speed_10m": 11, "wind_direction_10m": 200}})
        g.weather.now()
        g.options.update({"graficos_tempo": "real"})
        g._env = None
        self.run_for(g, 1)
        self.assertEqual((g.state()["env"]["wind_kmh"], g.state()["env"]["real"]), (40, True))


class ShiftTest(Base):
    def test_the_plan(self):
        for plan in PLANS:
            s = Shift(60, plan)
            self.assertEqual(s.next_zone(), 2)                      # aquecer
            zones = []
            for _ in range(5):
                s.took("x")
                zones.append(s.next_zone())
            self.assertEqual(zones, list((PLANS[plan][2] * 5)[:5]))
            s.t = 55 * 60
            self.assertEqual(s.next_zone(), 2)                      # voltar à calma
            s.t = 59 * 60
            self.assertIsNone(s.next_zone())
        with self.assertRaises(ValueError):
            Shift(45, "misto")

    def test_a_whole_shift(self):
        g = self.game("run")
        self.run_for(g, 2)
        g.shift_start(30, "sprints")
        self.assertEqual(g.state()["jobs"]["held"], "turno")

        def pace():
            j = g.courier.jobs.get(g.turno.job_id) if g.turno and g.turno.job_id else None
            hard = j is not None and j.order.state.value == "picked_up"
            self.push(g, EFFORTS["run"][j.order.zone].target if hard else EASY["run"])
            return g.turno is None
        self.run_for(g, 45 * 60, pace)
        self.assertIsNone(g.turno)
        r = g.stop()["shifts"][0]
        self.assertTrue(r["complete"])
        self.assertGreaterEqual(r["n"], 3)
        self.assertGreater(r["zones"]["6"], 60)
        self.assertGreater(r["xp"], 0)
        self.assertLess(abs(r["done_min"] - 30), 6)
        self.assertEqual(g.shift_log.done(), 1)

    def test_stopping_early_has_no_shift_xp(self):
        g = self.game()
        self.run_for(g, 2)
        g.shift_start(MINUTES[0], "vo2")
        self.run_for(g, 3)
        self.assertEqual(len(g.courier.board.active()), 1)
        with self.assertRaises(ValueError):
            g.shift_start(30, "vo2")
        self.assertEqual(g.shift_stop()["xp"], 0)
        self.assertEqual(len(g.courier.board.active()), 1)          # o pedido em curso continua


class ClientsTest(Base):
    def test_the_relationship_grows_and_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            c = Clients(Path(d) / "clientes.json")
            ups = [c.served("loja.1", "Tasca", "bike", 5, "2026-01-01") for _ in range(5)]
            self.assertEqual(ups, [None, 1, None, None, 2])
            c.served("loja.1", "Tasca", "bike", 2, "2026-01-02")
            self.assertEqual((c.level("loja.1"), c.people["loja.1"]["n"]), (2, 6))
            c.let_down("loja.1")
            self.assertEqual(c.level("loja.1"), 1)
            c.save()
            self.assertEqual(Clients(Path(d) / "clientes.json").people, c.people)
        self.assertEqual(client_key("vizinho.3", "Casa de Rui"), client_key("servico", "Recado urgente de Rui"))
        self.assertIsNone(client_key("surpresa.1", "Boia"))

    def test_a_chapter_a_day(self):
        with tempfile.TemporaryDirectory() as d:
            c = Clients(Path(d) / "x.json")
            first = c.chapter("bike", "2026-01-01")
            self.assertEqual(first["n"], 1)
            self.assertFalse(c.told(first, 2, "2026-01-01")["ok"])
            self.assertIsNone(c.chapter("bike", "2026-01-01"))
            for day in range(2, 6):
                ch = c.chapter("bike", f"2026-01-0{day}")
                self.assertEqual((ch["story"], ch["n"]), (first["story"], day - 1))
                r = c.told(ch, 5, f"2026-01-0{day}")
                self.assertIsNone(c.chapter("bike", f"2026-01-0{day}"))
            self.assertEqual((r["done"], r["xp"]), (True, STORY_XP))
            self.assertNotEqual(c.chapter("bike", "2026-01-09")["story"], first["story"])
            self.assertEqual(c.counts()["historias"], 1)

    def test_stories_are_whole(self):
        for sport, _, who, kind, chapters in STORIES.values():
            self.assertIn(sport, PLACE)
            self.assertTrue(who and kind and len(chapters) >= 4)
            self.assertGreaterEqual(len({c[0] for c in chapters}), 4)      # cada capítulo treina outra zona

    def test_the_story_is_met_on_the_road(self):
        g = self.game(open_all=True)
        s = None
        for _ in range(20):
            s = s or g.surprises.spawn(g.ride, g.now())
        self.assertEqual(s.thing.story["n"], 1)
        s.seen = True
        g.accept(s.thing.order.id)
        o = s.thing.order
        self.push(g, EASY["bike"])
        self.run_for(g, 1500, lambda: o.state.value == "picked_up")
        self.push(g, EFFORTS["bike"][o.zone].target)
        self.run_for(g, 2400, lambda: o.state.value == "done")
        self.assertEqual(g.clients.stories[s.thing.story["story"]]["ch"], 1)
        self.assertEqual(g.stop()["stories"][0]["n"], 1)


class ServerTest(Base):
    def test_endpoints(self):
        g = self.game()
        srv = serve(g, 0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def call(path, body=None):
            req = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=10).read())
        self.assertEqual(len(call("/api/turnos")["plans"]), len(PLANS))
        self.assertEqual(len(call("/api/clientes")["stories"]), len(STORIES))
        call("/api/jogo/turno", {"minutes": 30, "plan": "limiar"})
        self.assertIsNotNone(g.turno)
        call("/api/jogo/turno/parar", {})
        self.assertIsNone(g.turno)
        call("/api/jogo/mais", {"sign": 1})                        # as mudanças continuam a ser as mudanças
        self.assertTrue(threading.active_count())


if __name__ == "__main__":
    unittest.main()
