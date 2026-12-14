"""A cidade à volta do atleta: edifícios reais, uso do solo, árvores e marcos.

Os dados vêm de data/lisboa-cidade.bin.gz (feito por tools/build_city.py a
partir do Overture Maps). Tudo em metros nas coordenadas do grafo. Para o
cliente, os edifícios e as árvores vão em inteiros de 16 bits (decímetros, à
volta do centro pedido) codificados em base64. São milhares por pedido e assim
o JSON fica pequeno.

Os marcos (ponte, Cristo Rei, Torre de Belém…) são desenhados pelo cliente. O
servidor só diz onde estão e para onde estão virados.
"""
from __future__ import annotations

import base64
import gzip
import json
import math
import struct
import sys
from array import array
from pathlib import Path

from ..world.osm import Projection

CITY_FILE = Path(__file__).resolve().parents[2] / "data" / "lisboa-cidade.bin.gz"
PROJ = Projection(38.711, -9.137)                 # a mesma do grafo

# classes da grelha do uso do solo (o índice é o valor de cada célula)
GROUND = ("urbano", "relva", "mata", "campo", "calcada", "areia", "mato", "agua", "ferrovia", "cemiterio",
          "canteiro", "terra", "parque")

# marcos desenhados à mão: posição real; clear_m tira os edifícios do Overture que lá estão
LANDMARKS = (
    {"id": "cristo-rei", "name": "Cristo Rei", "lat": 38.67862, "lon": -9.17111, "heading": 90, "clear_m": 30},
    {"id": "torre-belem", "name": "Torre de Belém", "lat": 38.69159, "lon": -9.21597, "heading": -100,
     "clear_m": 22},
    {"id": "padrao", "name": "Padrão dos Descobrimentos", "lat": 38.69366, "lon": -9.20568, "heading": -95,
     "clear_m": 32},
    {"id": "arco-augusta", "name": "Arco da Rua Augusta", "lat": 38.70830, "lon": -9.13668, "road": "Rua Augusta",
     "clear_m": 12},
    {"id": "santa-justa", "name": "Elevador de Santa Justa", "lat": 38.71212, "lon": -9.13936, "heading": 0,
     "clear_m": 7},
)
BLOCK_M = 50.0                # a cidade ao longe: uma caixa por célula de 50 m com o que lá está construído
BLOCK_MIN = 0.08              # fração construída mínima para a célula ter caixa
FAR_MAX_M = 5000.0
MARK_REACH = 6000.0           # os marcos veem-se de longe (até aos cantos do terreno distante)


def _arr(code: str, raw: bytes) -> array:
    a = array(code)
    a.frombytes(raw)
    if sys.byteorder != "little":
        a.byteswap()
    return a


def _b64(a: array) -> str:
    if sys.byteorder != "little":
        a = array(a.typecode, a)
        a.byteswap()
    return base64.b64encode(a.tobytes()).decode("ascii")


class City:
    def __init__(self, path: Path = CITY_FILE):
        raw = gzip.decompress(Path(path).read_bytes())
        n = struct.unpack_from("<I", raw)[0]
        h = self.head = json.loads(raw[4:4 + n])
        body = raw[4 + n:]
        sec = {k: body[o:o + s] for k, (o, s) in h["sections"].items()}
        self.x0, self.y0, self.cell = h["x0"], h["y0"], h["cell"]
        self.nx, self.ny = h["nx"], h["ny"]
        self.b_index, self.b = _arr("I", sec["b_index"]), _arr("i", sec["b"])
        self.t_index, self.t = _arr("I", sec["t_index"]), _arr("i", sec["t"])
        self.gstep, self.gnx, self.gny = h["ground_step"], h["ground_nx"], h["ground_ny"]
        self.ground = sec["ground"]
        self.attribution = h.get("attribution", "")
        self._blocks = None
        self.marks = []
        for m in LANDMARKS:
            x, y = PROJ.to_xy(m["lat"], m["lon"])
            self.marks.append({k: v for k, v in m.items() if k not in ("lat", "lon")} | {"x": x, "y": y})

    # ---------------------------------------------------------------- células
    def _cells(self, cx: float, cy: float, r: float):
        i0, i1 = max(0, int((cx - r - self.x0) // self.cell)), min(self.nx - 1, int((cx + r - self.x0) // self.cell))
        j0, j1 = max(0, int((cy - r - self.y0) // self.cell)), min(self.ny - 1, int((cy + r - self.y0) // self.cell))
        r2 = (r + self.cell * 0.75) ** 2
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                mx, my = self.x0 + (i + 0.5) * self.cell, self.y0 + (j + 0.5) * self.cell
                if (mx - cx) ** 2 + (my - cy) ** 2 <= r2:
                    yield j * self.nx + i

    def buildings(self, cx: float, cy: float, r: float) -> tuple[array, int]:
        """Registos [altura, bandeiras, nº de anéis, nº de pontos por anel…, x, y…] em dm à volta de (cx, cy)."""
        out, n = array("h"), 0
        ox, oy = round(cx * 10), round(cy * 10)
        lim = 32000
        b = self.b
        for c in self._cells(cx, cy, r):
            k, end = self.b_index[c], self.b_index[c + 1]
            while k < end:
                nr = b[k + 2]
                npts = sum(b[k + 3:k + 3 + nr])
                head = 3 + nr
                xs = b[k + head:k + head + 2 * npts]
                rel = [v - (ox if q % 2 == 0 else oy) for q, v in enumerate(xs)]
                if max(rel) < lim and min(rel) > -lim:
                    out.extend(b[k:k + head].tolist())
                    out.extend(rel)
                    n += 1
                k += head + 2 * npts
        return out, n

    def trees(self, cx: float, cy: float, r: float) -> tuple[array, int]:
        out = array("h")
        ox, oy = round(cx * 10), round(cy * 10)
        r2 = (r * 10) ** 2
        t = self.t
        for c in self._cells(cx, cy, r):
            for k in range(self.t_index[c], self.t_index[c + 1], 3):
                dx, dy = t[k] - ox, t[k + 1] - oy
                if dx * dx + dy * dy <= r2:
                    out.extend((dx, dy, t[k + 2]))
        return out, len(out) // 3

    def ground_patch(self, cx: float, cy: float, r: float) -> dict:
        s = self.gstep
        i0 = max(0, int((cx - r - self.x0) // s))
        i1 = min(self.gnx, int(math.ceil((cx + r - self.x0) / s)))
        j0 = max(0, int((cy - r - self.y0) // s))
        j1 = min(self.gny, int(math.ceil((cy + r - self.y0) / s)))
        nx, ny = max(0, i1 - i0), max(0, j1 - j0)
        rows = b"".join(self.ground[j * self.gnx + i0:j * self.gnx + i1] for j in range(j0, j1))
        return {"x0": self.x0 + i0 * s, "y0": self.y0 + j0 * s, "step": s, "nx": nx, "ny": ny,
                "classes": list(GROUND), "data": base64.b64encode(rows).decode("ascii")}

    def ground_at(self, x: float, y: float) -> str:
        i, j = int((x - self.x0) // self.gstep), int((y - self.y0) // self.gstep)
        if 0 <= i < self.gnx and 0 <= j < self.gny:
            return GROUND[self.ground[j * self.gnx + i]]
        return GROUND[0]

    def _block_grid(self) -> list[tuple[float, float, int, int]]:
        """As caixas da cidade ao longe (calculadas uma vez): (x, y, lado em dm, altura em dm) por célula de BLOCK_M.

        A caixa tem a área construída da célula (um quadrado centrado) e a altura média pesada pela área,
        por isso as colinas cheias de prédios veem-se ao longe com a densidade e a altura certas.
        """
        if self._blocks is None:
            acc: dict[tuple[int, int], list[float]] = {}
            b, k, end = self.b, 0, len(self.b)
            while k < end:
                h, nr = b[k] / 10, b[k + 2]
                ns = b[k + 3:k + 3 + nr]
                k += 3 + nr
                n0 = ns[0]
                xs, ys = b[k:k + 2 * n0:2], b[k + 1:k + 2 * n0:2]
                k += 2 * sum(ns)
                a2 = sum(xs[i - 1] * ys[i] - xs[i] * ys[i - 1] for i in range(n0))
                area = abs(a2) / 200.0                       # dm² → m²
                cx, cy = sum(xs) / n0 / 10, sum(ys) / n0 / 10
                cell = acc.setdefault((int(cx // BLOCK_M), int(cy // BLOCK_M)), [0.0, 0.0])
                cell[0] += area
                cell[1] += area * h
            full = BLOCK_M * BLOCK_M
            self._blocks = [((i + 0.5) * BLOCK_M, (j + 0.5) * BLOCK_M, round(10 * math.sqrt(min(a, full))), round(10 * ah / a))
                            for (i, j), (a, ah) in acc.items() if a >= BLOCK_MIN * full]
        return self._blocks

    def blocks(self, cx: float, cy: float, inner: float, outer: float) -> tuple[array, int]:
        """[dx m, dy m, lado dm, altura dm] das células entre `inner` e `outer` metros de (cx, cy)."""
        out = array("h")
        i2, o2 = inner * inner, min(outer, FAR_MAX_M) ** 2
        for x, y, side, h in self._block_grid():
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            if i2 < d2 <= o2:
                out.extend((round(x - cx), round(y - cy), side, min(h, 32000)))
        return out, len(out) // 4

    def around(self, cx: float, cy: float, radius: float, buildings_m: float, far_m: float = 0.0) -> dict:
        b, nb = self.buildings(cx, cy, min(buildings_m, 3000.0))
        f, nf = self.blocks(cx, cy, buildings_m, far_m) if far_m > buildings_m else (array("h"), 0)
        t, nt = self.trees(cx, cy, min(radius, 3000.0))
        marks = [m for m in self.marks if math.hypot(m["x"] - cx, m["y"] - cy) <= MARK_REACH]
        box = [self.x0, self.y0, self.x0 + self.nx * self.cell, self.y0 + self.ny * self.cell]
        return {"cx": cx, "cy": cy, "box": box, "buildings": _b64(b), "nb": nb, "trees": _b64(t), "nt": nt,
                "blocks": _b64(f), "nf": nf, "block_m": BLOCK_M,
                "ground": self.ground_patch(cx, cy, radius * 1.05), "marks": marks,
                "attribution": self.attribution}
