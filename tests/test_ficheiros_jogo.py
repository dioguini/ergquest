"""Tudo o que a página do jogo importa ou carrega existe e é servido."""
import re
import unittest
from pathlib import Path

from ergquest.play import server

STATIC = Path(server.__file__).parent / "static"
PAGE = Path(server.__file__).parent / "jogo.html"


class FicheirosDoJogo(unittest.TestCase):
    def test_modules_are_served(self):
        texts = [PAGE.read_text(encoding="utf-8")] + [p.read_text(encoding="utf-8") for p in STATIC.glob("*.js")
                                                      if not p.name.startswith("three")]
        wanted = {m for t in texts for m in re.findall(r'(?:from\s+|import\()"(?:\./|/static/)([\w.]+\.js)"', t)}
        self.assertIn("graficos.js", wanted)
        for name in wanted:
            self.assertIn(name, server.STATIC, name)
            self.assertTrue((STATIC / name).exists(), name)

    def test_photos_are_served_and_light(self):
        photos = re.findall(r'photo\([^;]*?"(\w+)"\)', (STATIC / "graficos.js").read_text(encoding="utf-8"))
        self.assertGreaterEqual(set(photos), {"asfalto", "asfalto_n", "telha", "telha_n", "relva", "reboco"})
        names = set(photos) | {"folha_freixo", "folha_carvalho", "folha_pinheiro", "casca", "casca_n"}
        for n in names:
            self.assertEqual(server.STATIC.get(f"tex/{n}.webp"), "image/webp", n)
        self.assertLess(sum(p.stat().st_size for p in (STATIC / "tex").glob("*.webp")), 3_000_000)


if __name__ == "__main__":
    unittest.main()
