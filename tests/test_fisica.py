"""A física do jogo contra o que se conhece da estrada, da pista e da água."""
import tempfile
import unittest
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.game import Game
from ergquest.play.world import World
from ergquest.shared import load, physics
from ergquest.shared.movement import PEDICAB, SINGLE_SCULL, Bike, Rower

_W = None


def world():
    global _W
    _W = _W or World()
    return _W


def ride(watts, grade, seconds, dt=0.1, v=0.0, mass=84.0, cda=0.32):
    for _ in range(round(seconds / dt)):
        v = physics.step_velocity(mass, cda, 0.004, v, watts, grade / 100, dt, 0.5)
    return v


class CyclingTest(unittest.TestCase):
    def test_known_speeds(self):
        b = Bike(75, 250)
        self.assertAlmostEqual(b.speed(200, 0) * 3.6, 34.2, delta=1.0)          # 200 W em plano, em posição de estrada
        self.assertAlmostEqual(b.speed(200, 8) * 3.6, 10.2, delta=0.5)          # e numa rampa de 8 %
        # numa rampa forte quase tudo é peso: watts ≈ massa · g · subida por segundo
        v = b.speed(300, 12)
        self.assertAlmostEqual(84 * 9.80665 * v * 0.12 / 300, 0.95, delta=0.05)

    def test_the_step_does_not_depend_on_the_rate_of_the_readings(self):
        for grade in (0, 6, -5):
            ref = ride(250, grade, 5, 0.05)
            for dt in (0.25, 1.0):
                self.assertAlmostEqual(ride(250, grade, 5, dt), ref, delta=0.15)
        self.assertLess(ride(250, 0, 1, 1.0) * 3.6, 12)                          # nada de 0 a 21 km/h num segundo

    def test_steady_state_matches_the_power_balance(self):
        for grade in (0, 4, 10):
            v = ride(220, grade, 240)
            self.assertAlmostEqual(physics.power_required(84, 0.32, 0.004, v, grade / 100), 220, delta=1)

    def test_heavier_is_slower_up_and_faster_down(self):
        self.assertLess(ride(220, 6, 90, mass=104), ride(220, 6, 90))
        self.assertGreater(ride(0, -6, 90, mass=104, v=5), ride(0, -6, 90, v=5))

    def test_coasting(self):
        self.assertGreater(physics.speed_from_power(84, 0.32, 0.004, 0, -0.06) * 3.6, 45)     # a descer anda-se sem pedalar
        self.assertEqual(physics.speed_from_power(84, 0.32, 0.004, 0, 0.0), 0.0)
        self.assertLess(ride(0, 0, 20, v=10), 8.5)                                              # em plano, abranda
        self.assertGreater(ride(0, 0, 20, v=10), 5)
        self.assertLess(ride(0, 8, 5, v=8), 4.5)                                                # e a subir, depressa

    def test_cadence_follows_speed_and_gears(self):
        flat, w = physics.pedalling(9.0, 200, 0)
        self.assertTrue(80 <= flat <= 95 and w == 200)
        climb, _ = physics.pedalling(1.6, 200, 15)
        self.assertLess(climb, 55)                                       # na mudança mais leve, a cadência cai com a velocidade
        cad, w = physics.pedalling(22.0, 200, -10)                       # a 79 km/h já não há mudança para isto
        self.assertEqual((cad, w), (0.0, 0.0))
        self.assertEqual(physics.pedalling(9.0, 0, 0), (0.0, 0.0))

    def test_the_trainer_feels_the_load(self):
        light = physics.load_grade(6, 4, 84, 0.32, 0.004, 84)
        self.assertAlmostEqual(light, 0, places=6)
        heavy = physics.load_grade(6, 4, 75 + PEDICAB.mass_kg + 150, PEDICAB.cda, PEDICAB.crr, 84)
        # a força do riquexó carregado é a que o rolo dá ao atleta com a bicicleta de estrada
        m = 75 + PEDICAB.mass_kg + 150
        want = physics.power_required(m, PEDICAB.cda, PEDICAB.crr, 4, 0.06)
        got = physics.power_required(84, 0.32, 0.004, 4, (6 + heavy) / 100)
        self.assertAlmostEqual(got / want, 1, delta=0.03)


class RunningRowingTest(unittest.TestCase):
    def test_running_downhill_is_only_a_little_faster(self):
        f = load.grade_factor
        self.assertTrue(0.85 <= f(-9) <= 0.92)
        self.assertAlmostEqual(f(-18), 1.0, delta=0.02)
        self.assertGreater(f(-25), 1.1)
        self.assertAlmostEqual(f(0), 1.0)
        self.assertAlmostEqual(f(-0.1), f(0.1), delta=0.02)               # sem degrau ao passar pelo plano
        self.assertAlmostEqual(f(10), 1.66, delta=0.05)                   # a subir, Minetti

    def test_the_boat_has_mass(self):
        r = Rower(76, 200)
        v = 0.0
        for _ in range(240):
            v = r.step(v, 200, 0.25)
        self.assertAlmostEqual(v, (200 / 2.8) ** (1 / 3), delta=0.15)      # o ritmo do Concept2: P = 2,8·v³
        after = [v := r.step(v, 0, 0.25) for _ in range(80)]
        self.assertTrue(after[3] > 3.0 and after[19] < after[3])          # sem remar desliza, e vai parando
        self.assertLess(after[-1], 1.0)
        a = b = 0.0
        for _ in range(8):
            a, b = r.step(a, 200, 0.25), r.step(b, 200, 0.25, 75)
        self.assertLess(b, a)                                              # mais pesado embala mais devagar
        self.assertAlmostEqual(Rower(76, 200, SINGLE_SCULL).step(2.0, 150, 1.0),
                               self._fine(r, 2.0, 150), delta=0.02)

    @staticmethod
    def _fine(r, v, w):
        for _ in range(20):
            v = r.step(v, w, 0.05)
        return v


class GamePhysicsTest(unittest.TestCase):
    def test_keyboard_coasts_down_and_turns_slowly(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            g = Game(bench, Path(tmp), world=world())
            g.close()
            try:
                g.start("Praça do Comércio", "teclado")
                t = 0.0
                while t < 40:
                    t += 0.25
                    g.tick(t)
                g.ride.v = 9.0
                try:
                    g.turn("trás")
                except ValueError:
                    return
                self.assertLessEqual(g.ride.v, 1.6)                        # ninguém dá meia-volta a 30 km/h
            finally:
                bench.backend.close()
                bench.recorder.close()

    def test_docks_are_on_the_water(self):
        w = world()
        self.assertGreater(len(w.docks), 80)
        for jid, (x, y) in w.docks.items():
            self.assertTrue(w.terrain.water.at(x, y), jid)
            e, fwd = w.g.outgoing(jid, "row")[0]
            sx, sy, _, _ = w.at(e, fwd, 0)
            self.assertAlmostEqual(sx, x, delta=0.5)
            self.assertAlmostEqual(sy, y, delta=0.5)


if __name__ == "__main__":
    unittest.main()
