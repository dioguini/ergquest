"""Ruas secas e sem paredes em cima: o rio não entra pela cidade e nada se desenha no meio das ruas."""
import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

from ergquest.play.ride import Ride
from ergquest.play.world import ROAD_MIN, SURFACE, WATER_FILE, World
from tests.test_play import world

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(WATER_FILE.exists(), "sem a máscara da água")
class WaterTest(unittest.TestCase):
    def setUp(self):
        self.w: World = world()
        self.xy = self.w.g.projection.to_xy

    def test_river_stays_wet_and_city_stays_dry(self):
        t = self.w.terrain
        self.assertLessEqual(t.height(*self.xy(38.6950, -9.1500)), 0)         # o Tejo, a meio
        self.assertGreater(t.height(*self.xy(38.7118, -9.1352)), SURFACE)      # Baixa
        self.assertGreater(t.height(*self.xy(38.7080, -9.1465)), SURFACE)      # Boqueirão dos Ferreiros

    def test_no_street_under_water(self):
        x, y = self.xy(38.7080, -9.1465)
        low = [p for r in self.w.area(x, y, 600)["roads"] if r.get("mode") == "road"
               for p in r["pts"] if p[2] < ROAD_MIN - 0.05]
        self.assertEqual(low, [])


class CornerTest(unittest.TestCase):
    def test_path_follows_the_streets(self):
        """O caminho que vai para o ecrã passa pelo atleta e segue pelas ruas, também depois de uma esquina."""
        w = world()
        ride = Ride.start(w, w.g.edges[19929].a, 75.0, 250.0)
        turned = 0
        for i in range(400):
            eid = ride.nav.edge.id
            ride.step(0.5, 250.0, 85.0)
            turned += ride.nav.edge.id != eid
            s = ride.state()
            pts, at = s["path"], s["path_at"]
            self.assertGreater(len(pts), 1)
            d, here = 0.0, None
            for a, b in zip(pts, pts[1:]):
                seg = math.dist(a[:2], b[:2])
                if here is None and d + seg >= at - 0.01:
                    t = max(0.0, min(1.0, (at - d) / (seg or 1.0)))
                    here = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                d += seg
            self.assertLess(math.dist(here or pts[-1][:2], (s["x"], s["y"])), 1.0, i)
        self.assertGreater(turned, 5)


class WallsTest(unittest.TestCase):
    def test_nothing_crosses_walls(self):
        """static/paredes.js, em Node: as paredes que raspam a rua saem do corredor, os edifícios atravessados
        abrem passagem e a câmara não entra neles."""
        node = shutil.which("node")
        if not node:
            self.skipTest("sem Node.js")
        res = subprocess.run([node, str(ROOT / "tests/paredes_check.mjs"), str(ROOT / "ergquest/play/static/paredes.js")],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        d = json.loads(res.stdout)
        self.assertTrue(d["farSame"])
        self.assertGreaterEqual(d["grazeMinY"], 3.0)
        self.assertFalse(d["grazePass"])
        self.assertTrue(d["pass"])
        self.assertEqual(d["ceil"], d["clearM"])
        self.assertEqual((d["lifted"], d["kept"], d["jambs"]), (2, 6, 2))
        self.assertEqual(d["shed"], 0)
        self.assertTrue(d["bridgeSame"])
        self.assertLess(d["wall"], 1)
        self.assertEqual((d["arch"], d["above"]), (1, 1))
        self.assertTrue(d["slope"])


if __name__ == "__main__":
    unittest.main()
