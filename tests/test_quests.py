"""Serviços no mundo 3D (táxi, recados, perseguições), o brick bicicleta ↔ corrida e a forma."""
import random
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play import quests as qm
from ergquest.play.activities import Activities, form, kind_of, title_of
from ergquest.play.game import Game
from tests.test_play import world


class GameCase(unittest.TestCase):
    open_all = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bench = Bench(lambda log: SimBackend(log, period=3600), self.tmp.name, home=self.tmp.name)
        self.game = Game(self.bench, Path(self.tmp.name), world=world(), open_all=self.open_all)
        self.game._ensure_loop = lambda: None

    def tearDown(self):
        self.bench.backend.close()
        self.bench.recorder.close()
        self.tmp.cleanup()

    def begin(self, sport, place, watts=250):
        g = self.game
        g.start(place, "teclado", sport=sport)
        g.virtual_w = watts
        if sport == "run":
            self.bench.treadmill_action("speed", 13)
        g.tick(0.0)
        g.new_offers()
        return g.state()["jobs"]["quests"]

    def take(self, kind, st):
        q = next(o for o in st["offers"] if o["kind"] == kind)
        self.game.accept_quest(q["id"])
        return q

    def ride_out(self, limit=3 * 3600, step=0.5):
        t = 0.0
        while t < limit:
            t += step
            self.game.tick(t)
            if self.game.state()["jobs"]["quests"]["active"] is None:
                return t
        self.fail("o serviço não acabou")


class OffersTest(GameCase):
    def test_kinds_per_sport(self):
        st = self.begin("bike", "Estrela")
        self.assertEqual(sorted(o["kind"] for o in st["offers"]), ["perseguicao", "recado", "taxi"])
        self.game.stop()
        st = self.begin("run", "Estrela")
        self.assertEqual(sorted(o["kind"] for o in st["offers"]), ["perseguicao", "recado"])
        self.game.stop()

    def test_one_thing_at_a_time(self):
        st = self.begin("bike", "Cais do Sodré")
        self.take("recado", st)
        offers = self.game.state()["jobs"]["offers"]
        if offers:                                            # com um serviço em curso, nada de entregas
            with self.assertRaises(ValueError):
                self.game.accept(offers[0]["id"])
        self.game.abandon_quest()
        self.assertIsNone(self.game.state()["jobs"]["quests"]["active"])


class LockedTaxiTest(GameCase):
    open_all = False

    def test_taxi_needs_level(self):
        st = self.begin("bike", "Cais do Sodré")
        self.assertNotIn("taxi", [o["kind"] for o in st["offers"]])
        self.assertTrue(any("nível 8" in t for t in st["locked"]))
        self.game.stop()


class FlowTest(GameCase):
    def test_pedicab_taxi(self):
        st = self.begin("bike", "Estrela")
        q = self.take("taxi", st)
        self.assertEqual(self.game.ride.vehicle.id, "pedicab")
        self.ride_out()
        self.assertIsNone(self.game.ride.vehicle)           # deixa o riquexó no fim
        res = self.game.stop()
        done = res["quests"]
        self.assertEqual(done[0]["kind"], "taxi")
        self.assertEqual(done[0]["state"], "done")
        self.assertGreaterEqual(done[0]["stars"], 1)
        self.assertNotIn("brake", str(done[0]["detail"]).lower())
        self.assertIn(q["title"], [d["title"] for d in done])

    def test_errand_any_order_then_home(self):
        st = self.begin("bike", "Cais do Sodré")
        self.take("recado", st)
        q = self.game.quests.active
        self.assertGreaterEqual(len(q.stops), 3)             # pelo menos duas lojas e a casa
        self.assertLessEqual(len(q.stops), 4)
        self.ride_out()
        res = self.game.stop()
        self.assertEqual(res["quests"][0]["state"], "done")
        self.assertEqual(sorted(q.visited), list(range(len(q.stops) - 1)))   # as lojas todas, e casa no fim

    def test_chase_caught_by_strong_rider(self):
        st = self.begin("bike", "Estrela", watts=330)
        self.take("perseguicao", st)
        self.ride_out()
        res = self.game.stop()
        self.assertEqual(res["quests"][0]["state"], "done")

    def test_chase_escapes_from_slow_rider(self):
        st = self.begin("bike", "Estrela", watts=60)
        self.take("perseguicao", st)
        self.ride_out()
        res = self.game.stop()
        self.assertEqual(res["quests"][0]["state"], "failed")
        self.assertEqual(res["abandoned"], 1)

    def test_water_taxi(self):
        st = self.begin("row", "Cais do Sodré (doca)", watts=200)
        self.assertEqual(sorted(o["kind"] for o in st["offers"]), ["salvamento", "taxi"])
        self.take("taxi", st)
        self.assertEqual(self.game.ride.vehicle.id, "water_taxi")
        self.ride_out()
        self.assertEqual(self.game.stop()["quests"][0]["state"], "done")

    def test_rescue_strong_rower(self):
        st = self.begin("row", "Cais do Sodré (doca)", watts=320)
        self.take("salvamento", st)
        q = self.game.quests.active
        self.assertGreater(q.detail["hold_s"], 60)
        self.ride_out()
        res = self.game.stop()
        done = res["quests"][0]
        self.assertEqual(done["state"], "done", done)
        self.assertGreaterEqual(done["stars"], 3)
        self.assertIn("reach_s", done["detail"])

    def test_rescue_too_slow(self):
        st = self.begin("row", "Cais do Sodré (doca)", watts=70)
        self.take("salvamento", st)
        self.ride_out()
        res = self.game.stop()
        self.assertEqual(res["quests"][0]["state"], "failed")

    def test_controller_picks_services_too(self):
        self.begin("bike", "Estrela")
        offers = self.game._all_offers()
        kinds = [k for k, _, _ in offers]
        self.assertIn("servico", kinds)
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k != "entrega"))   # entregas primeiro
        self.game.stop()


class RareTest(GameCase):
    def test_chases_are_rare(self):
        """Fora do modo «tudo aberto», a perseguição só aparece numa parte das procuras."""
        self.begin("bike", "Estrela")
        qs, ride = self.game.quests, self.game.ride
        qs.open_all = False
        x, y, _, _ = ride.position()
        seen = sum(any(q.kind == "perseguicao" for q in qs.refresh(x, y, ride.nav.junction_ahead)) for _ in range(30))
        self.assertGreater(seen, 2)
        self.assertLess(seen, 22)
        self.game.stop()


class InsideAreaTest(unittest.TestCase):
    """Os serviços (paragens e caminhos, a fuga do ladrão incluída) ficam dentro da área do nível."""

    def test_stays_inside(self):
        from ergquest.game.progression import Profile
        from ergquest.play.deliveries import Courier
        from ergquest.world.access import Access
        g = world().g
        prof = Profile("eu", 75.0, jobs_done={"food": 50, "parcel": 50, "express": 50, "ferry": 50})
        made = 0
        for sport, level in (("bike", 1), ("bike", 8), ("run", 1), ("run", 3), ("row", 12)):
            acc = Access.for_level(level, sport)
            c = Courier(world(), prof, access=acc, sport=sport)
            qs = qm.Quests(c, open_all=True)
            starts = [j for j in g.junctions.values() if j.id in c._net and c._open(j.id)
                      and any(not acc.can_use(g, e, f) for e, f in g.outgoing(j.id, sport))]
            for j in random.Random(level).sample(starts, min(4, len(starts))):
                for q in qs.refresh(j.x, j.y, j.id):
                    made += 1
                    for s in q.stops + ([q.detail["start"]] if q.kind == "perseguicao" else []):
                        self.assertIn(c._zone(s.junction), acc.zones, (sport, level, q.kind))
                    for eid, fwd in q.path:
                        self.assertTrue(acc.can_use(g, g.edges[eid], fwd), (sport, level, eid))
        self.assertGreater(made, 8)


class BrickTest(GameCase):
    def test_bike_to_run_two_files_and_transition(self):
        g = self.game
        g.start("Estrela", "teclado", sport="bike")
        g.virtual_w = 220
        for k in range(1, 240):
            g.tick(k * 0.5)
        g.transition()
        self.assertEqual(g.ride.sport, "run")
        self.assertEqual(g.state()["brick"]["part"], 2)
        t0 = g.now()
        for k in range(1, 20):                                # a passadeira começa parada: calçar os ténis
            g.tick(t0 + k * 0.5)
        self.assertIsNone(g.state()["brick"]["t2_s"])
        self.bench.treadmill_action("speed", 12)
        for k in range(20, 200):
            g.tick(t0 + k * 0.5)
        t2 = g.state()["brick"]["t2_s"]
        self.assertIsNotNone(t2)                              # a transição: até começar a correr
        self.assertGreater(t2, 9)
        self.assertLess(t2, 30)
        res = g.stop()
        self.assertIsNone(g.brick)
        acts = g.activities.list(250)["items"]
        self.assertEqual(len(acts), 2)
        self.assertEqual({a["sport"] for a in acts}, {"bike", "run"})
        self.assertEqual(len({a["brick"]["group"] for a in acts}), 1)
        self.assertEqual(sorted(a["brick"]["part"] for a in acts), [1, 2])
        self.assertEqual(res["brick"]["part"], 2)

    def test_refuses_with_service_running(self):
        st = self.begin("bike", "Estrela")
        self.take("recado", st)
        with self.assertRaises(ValueError):
            self.game.transition()


class FormTest(unittest.TestCase):
    def test_pmc(self):
        today = date(2026, 6, 30)
        now = time.mktime(today.timetuple()) + 12 * 3600
        items = [{"start": now - 86400 * i, "tss": 70.0} for i in range(0, 60)]
        f = form(items, days=90, today=today)
        self.assertEqual(len(f["days"]), 90)
        self.assertEqual(f["days"][-1]["date"], "2026-06-30")
        self.assertEqual(f["days"][0]["ctl"], 0.0)            # antes da 1.ª atividade
        self.assertGreater(f["ctl"], 40)                     # 60 dias a 70 TSS
        self.assertLess(f["ctl"], 70)
        self.assertGreater(f["atl"], f["ctl"])               # fadiga acima da fitness a construir
        self.assertEqual(f["week_load"], 490)
        rest = form(items[20:], days=90, today=today)        # 20 dias de descanso
        self.assertGreater(rest["tsb"], 5)
        self.assertIn(rest["state"], ("fresco", "transição"))

    def test_estimates_count_and_empty(self):
        f = form([], days=30, today=date(2026, 1, 1))
        self.assertEqual((f["ctl"], f["atl"], f["tsb"]), (0.0, 0.0, 0.0))
        now = time.time()
        f = form([{"start": now, "tss": None, "tss_est": 80}], days=7)
        self.assertEqual(f["days"][-1]["load"], 80)

    def test_list_includes_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Activities(Path(tmp)).list(250)
            self.assertIn("form", out)
            self.assertEqual(len(out["form"]["days"]), 90)


class CarriedTest(unittest.TestCase):
    def test_drop_and_pick(self):
        q = qm.Quest("r", "recado", "t", "x", [], [-1.5, 0.3, 0.0], 1, 0, 1, 1, 1)
        self.assertEqual(qm._carried(q), 1.5)                 # os livros saem de casa contigo
        q.visited = [0]
        self.assertEqual(qm._carried(q), 0.0)
        q.visited = [0, 1]
        self.assertAlmostEqual(qm._carried(q), 0.3)


class LabelsTest(unittest.TestCase):
    def test_service_titles(self):
        one = {"quests": [{"kind": "taxi", "title": "Táxi para Belém", "state": "done"}], "deliveries": []}
        self.assertEqual(kind_of(one), "servicos")
        self.assertEqual(title_of(one), "Táxi para Belém")
        mix = {"quests": [{"title": "a", "state": "done"}, {"title": "b", "state": "failed"}],
               "deliveries": [{"stars": 4}]}
        self.assertIn("serviços", title_of(mix).lower())


if __name__ == "__main__":
    unittest.main()
