"""O mundo que o jogo desenha: estradas com altitude e terreno, à volta do atleta.

Tudo em metros, nas coordenadas do grafo (x para este, y para norte, centradas
na Baixa). A altitude de cada ponto de uma estrada integra o perfil (declives)
da aresta a partir da cota da interseção de partida, por isso a estrada que se
vê é exatamente a que o rolo sente.
"""
from __future__ import annotations

import gzip
import json
import math
import struct
from array import array
from pathlib import Path

from ..world.graph import CityGraph, Edge

DATA = Path(__file__).resolve().parents[2] / "data"
GRAPH_FILE = DATA / "lisboa-metro.json.gz"
TERRAIN_FILE = DATA / "lisboa-terreno.bin.gz"
CELL_M = 400.0                                  # grelha do índice espacial das estradas

# largura (m) com que cada tipo de estrada se desenha
WIDTHS = {"motorway": 14, "trunk": 12, "primary": 10, "secondary": 8, "tertiary": 7, "residential": 5,
          "unclassified": 5, "living_street": 4, "service": 3.5, "pedestrian": 4, "cycleway": 2.5,
          "ligação": 6, "serra": 6, "cais": 3, "rio": 0}


class Terrain:
    """Grelha regular de altitudes do chão (decímetros), com interpolação bilinear."""

    def __init__(self, path: Path = TERRAIN_FILE):
        raw = gzip.decompress(Path(path).read_bytes())
        n = struct.unpack_from("<I", raw)[0]
        head = json.loads(raw[4:4 + n])
        self.x0, self.y0, self.step = head["x0"], head["y0"], head["step"]
        self.nx, self.ny = head["nx"], head["ny"]
        self.attribution = head.get("attribution", "")
        self.dm = array("h")
        self.dm.frombytes(raw[4 + n:])
        if struct.pack("=h", 1) != struct.pack("<h", 1):
            self.dm.byteswap()

    def _at(self, i: int, j: int) -> float:
        i = min(max(i, 0), self.nx - 1)
        j = min(max(j, 0), self.ny - 1)
        return self.dm[j * self.nx + i] / 10

    def height(self, x: float, y: float) -> float:
        fx, fy = (x - self.x0) / self.step, (y - self.y0) / self.step
        i, j = math.floor(fx), math.floor(fy)
        tx, ty = fx - i, fy - j
        a = self._at(i, j) * (1 - tx) + self._at(i + 1, j) * tx
        b = self._at(i, j + 1) * (1 - tx) + self._at(i + 1, j + 1) * tx
        return a * (1 - ty) + b * ty

    def patch(self, cx: float, cy: float, half_m: float, stride: int = 1) -> dict:
        """Um quadrado de terreno centrado em (cx, cy): alturas em dm, linha a linha (de sul para norte)."""
        i0 = max(0, int((cx - half_m - self.x0) / self.step))
        j0 = max(0, int((cy - half_m - self.y0) / self.step))
        i1 = min(self.nx - 1, int(math.ceil((cx + half_m - self.x0) / self.step)))
        j1 = min(self.ny - 1, int(math.ceil((cy + half_m - self.y0) / self.step)))
        cols = list(range(i0, i1 + 1, stride))
        rows = list(range(j0, j1 + 1, stride))
        h = [self.dm[j * self.nx + i] for j in rows for i in cols]
        return {"x0": self.x0 + i0 * self.step, "y0": self.y0 + j0 * self.step, "step": self.step * stride,
                "nx": len(cols), "ny": len(rows), "dm": h}


def edge_heights(g: CityGraph, e: Edge) -> list[float]:
    """Altitude de cada ponto da aresta (no sentido a → b), pelo perfil de declives."""
    pts = e.points
    cum = [0.0]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(x2 - x1, y2 - y1))
    total = cum[-1] or 1.0
    scale = e.length / total if e.length else 1.0
    z0 = g.junctions[e.a].ele
    marks = [(0.0, z0)]                          # (distância, cota) no fim de cada troço do perfil
    d, z = 0.0, z0
    for length, grade in e.profile:
        d += length
        z += length * grade / 100
        marks.append((d, z))
    out, k = [], 0
    for c in cum:
        s = c * scale
        while k + 1 < len(marks) - 1 and marks[k + 1][0] < s:
            k += 1
        (da, za), (db, zb) = marks[k], marks[min(k + 1, len(marks) - 1)]
        t = 0.0 if db <= da else min(1.0, max(0.0, (s - da) / (db - da)))
        out.append(za + (zb - za) * t)
    # a cota da outra ponta é a da interseção: distribui o erro de arredondamento
    err = g.junctions[e.b].ele - out[-1]
    return [z + err * (c / total) for z, c in zip(out, cum)]


class World:
    def __init__(self, graph: CityGraph | None = None, terrain: Terrain | None = None):
        self.g = graph or CityGraph.load(GRAPH_FILE)
        self.terrain = terrain or Terrain()
        self._z: dict[int, list[float]] = {}
        self._cells: dict[tuple[int, int], list[int]] = {}
        for e in self.g.edges.values():
            seen = set()
            for x, y in e.points:
                c = (int(x // CELL_M), int(y // CELL_M))
                if c not in seen:
                    seen.add(c)
                    self._cells.setdefault(c, []).append(e.id)

    def heights(self, e: Edge) -> list[float]:
        z = self._z.get(e.id)
        if z is None:
            z = self._z[e.id] = edge_heights(self.g, e)
        return z

    def at(self, e: Edge, forward: bool, offset_m: float) -> tuple[float, float, float, float]:
        """(x, y, z, rumo em graus a partir do este, sentido anti-horário) a `offset_m` do início no sentido dado."""
        pts, zs = e.points, self.heights(e)
        if not forward:
            pts, zs = pts[::-1], zs[::-1]
        total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])) or 1.0
        s = max(0.0, min(offset_m, e.length)) * total / (e.length or total)
        d = 0.0
        for k in range(len(pts) - 1):
            (x1, y1), (x2, y2) = pts[k], pts[k + 1]
            seg = math.hypot(x2 - x1, y2 - y1)
            if d + seg >= s or k == len(pts) - 2:
                t = 0.0 if seg == 0 else min(1.0, max(0.0, (s - d) / seg))
                head = math.degrees(math.atan2(y2 - y1, x2 - x1))
                return x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, zs[k] + (zs[k + 1] - zs[k]) * t, head
            d += seg
        x, y = pts[-1]
        return x, y, zs[-1], 0.0

    def roads(self, cx: float, cy: float, radius_m: float, sport: str = "bike") -> list[dict]:
        """As estradas (arestas) com algum ponto a menos de `radius_m`: pontos com altitude."""
        r = int(math.ceil(radius_m / CELL_M))
        ci, cj = int(cx // CELL_M), int(cy // CELL_M)
        ids: set[int] = set()
        for i in range(ci - r, ci + r + 1):
            for j in range(cj - r, cj + r + 1):
                ids.update(self._cells.get((i, j), ()))
        out = []
        r2 = radius_m * radius_m
        for eid in sorted(ids):
            e = self.g.edges[eid]
            if e.mode == "water" and sport != "row":
                continue
            if not any((x - cx) ** 2 + (y - cy) ** 2 <= r2 for x, y in e.points):
                continue
            zs = self.heights(e)
            mx, my = e.points[len(e.points) // 2]
            dense = len(self._cells.get((int(mx // CELL_M), int(my // CELL_M)), ()))
            out.append({"id": e.id, "hw": e.highway, "name": e.name, "w": WIDTHS.get(e.highway, 5), "dense": dense,
                        "mode": e.mode, "ok": e.allows(sport, True) or e.allows(sport, False),
                        "pts": [[round(x, 1), round(y, 1), round(z, 1)] for (x, y), z in zip(e.points, zs)]})
        return out

    def area(self, cx: float, cy: float, radius_m: float = 1500.0, sport: str = "bike") -> dict:
        """O que o cliente precisa para desenhar à volta de (cx, cy)."""
        far = self.terrain.patch(cx, cy, radius_m * 3, stride=2)
        near = self.terrain.patch(cx, cy, radius_m * 1.05)
        return {"cx": cx, "cy": cy, "radius": radius_m, "roads": self.roads(cx, cy, radius_m, sport),
                "terrain": near, "terrain_far": far}
