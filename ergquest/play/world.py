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
from .cidade import CITY_FILE, MARK_REACH, City

DATA = Path(__file__).resolve().parents[2] / "data"
GRAPH_FILE = DATA / "lisboa-metro.json.gz"
TERRAIN_FILE = DATA / "lisboa-terreno.bin.gz"
WATER_FILE = DATA / "lisboa-agua.bin.gz"
CELL_M = 400.0                                  # grelha do índice espacial das estradas
LAND_MIN = 1.0                                  # a terra nunca desce abaixo disto (o plano da água está a 0,2 m)
ROAD_MIN = 1.2                                  # e as ruas passam um palmo acima
SURFACE = 0.2                                   # o rio: os barcos e as docas andam à tona
NEAR_STEP_M = 20.0                              # o terreno perto, mais fino (a margem do rio fica no sítio)

# largura (m) com que cada tipo de estrada se desenha
WIDTHS = {"motorway": 14, "trunk": 12, "primary": 10, "secondary": 8, "tertiary": 7, "residential": 5,
          "unclassified": 5, "living_street": 4, "service": 3.5, "pedestrian": 4, "cycleway": 2.5,
          "ligação": 6, "serra": 6, "cais": 3, "rio": 0}


class Water:
    """Onde há rio e mar (um bit por célula de 20 m, feito por tools/build_water.py)."""

    def __init__(self, path: Path = WATER_FILE):
        raw = gzip.decompress(Path(path).read_bytes())
        n = struct.unpack_from("<I", raw)[0]
        head = json.loads(raw[4:4 + n])
        self.x0, self.y0, self.step = head["x0"], head["y0"], head["step"]
        self.nx, self.ny = head["nx"], head["ny"]
        self.row = (self.nx + 7) // 8
        self.bits = raw[4 + n:]

    def at(self, x: float, y: float) -> bool:
        i, j = int((x - self.x0) // self.step), int((y - self.y0) // self.step)
        if not (0 <= i < self.nx and 0 <= j < self.ny):
            return False
        return bool(self.bits[j * self.row + (i >> 3)] >> (7 - (i & 7)) & 1)


class Terrain:
    """Grelha regular de altitudes do chão (decímetros), com interpolação bilinear.

    Com a máscara de água (`use_water`), o rio fica a zero ou menos e a terra
    nunca abaixo de LAND_MIN: o modelo de terreno dá cotas negativas a ruas
    ribeirinhas, que apareciam alagadas.
    """

    water: Water | None = None
    town: tuple | None = None                 # o retângulo da cidade: aí a máscara é fiável em todo o lado
    dry: frozenset = frozenset()              # fora dele, os nós junto a ruas em terra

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

    def use_water(self, water: Water, g: CityGraph, town: tuple | None = None) -> None:
        self.water, self.town = water, town
        dry = set()
        for e in g.edges.values():
            if e.mode != "road":
                continue
            for x, y in e.points:
                i, j = int((x - self.x0) // self.step), int((y - self.y0) // self.step)
                for a, b in ((i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)):
                    if 0 <= a < self.nx and 0 <= b < self.ny and self.dm[b * self.nx + a] < LAND_MIN * 10:
                        dry.add(b * self.nx + a)
        self.dry = frozenset(dry)

    def _ground(self, h: float, x: float, y: float) -> float:
        """A cota depois de saber se ali é água ou terra."""
        if self.water is None:
            return h
        if self.water.at(x, y):
            return min(h, 0.0)
        if h >= LAND_MIN:
            return h
        t = self.town
        if t is not None and t[0] <= x <= t[2] and t[1] <= y <= t[3]:
            return LAND_MIN
        k = round((y - self.y0) / self.step) * self.nx + round((x - self.x0) / self.step)
        return LAND_MIN if k in self.dry else h

    def height(self, x: float, y: float) -> float:
        return self._ground(self._raw_height(x, y), x, y)

    def _raw_height(self, x: float, y: float) -> float:
        fx, fy = (x - self.x0) / self.step, (y - self.y0) / self.step
        i, j = math.floor(fx), math.floor(fy)
        tx, ty = fx - i, fy - j
        a = self._at(i, j) * (1 - tx) + self._at(i + 1, j) * tx
        b = self._at(i, j + 1) * (1 - tx) + self._at(i + 1, j + 1) * tx
        return a * (1 - ty) + b * ty

    def fine(self, cx: float, cy: float, half_m: float, step: float = NEAR_STEP_M) -> dict:
        """Como `patch`, mas numa grelha mais apertada (o terreno junto ao atleta)."""
        x0 = max(self.x0, math.floor((cx - half_m) / step) * step)
        y0 = max(self.y0, math.floor((cy - half_m) / step) * step)
        x1 = min(self.x0 + (self.nx - 1) * self.step, math.ceil((cx + half_m) / step) * step)
        y1 = min(self.y0 + (self.ny - 1) * self.step, math.ceil((cy + half_m) / step) * step)
        nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
        h = [round(10 * self.height(x0 + i * step, y0 + j * step)) for j in range(ny) for i in range(nx)]
        return {"x0": x0, "y0": y0, "step": step, "nx": nx, "ny": ny, "dm": h}

    def patch(self, cx: float, cy: float, half_m: float, stride: int = 1) -> dict:
        """Um quadrado de terreno centrado em (cx, cy): alturas em dm, linha a linha (de sul para norte)."""
        i0 = max(0, int((cx - half_m - self.x0) / self.step))
        j0 = max(0, int((cy - half_m - self.y0) / self.step))
        i1 = min(self.nx - 1, int(math.ceil((cx + half_m - self.x0) / self.step)))
        j1 = min(self.ny - 1, int(math.ceil((cy + half_m - self.y0) / self.step)))
        cols = list(range(i0, i1 + 1, stride))
        rows = list(range(j0, j1 + 1, stride))
        h = [self.dm[j * self.nx + i] for j in rows for i in cols]
        if self.water is not None:
            s = self.step
            h = [round(10 * self._ground(v / 10, self.x0 + i * s, self.y0 + j * s))
                 for v, (j, i) in zip(h, ((j, i) for j in rows for i in cols))]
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


# ---------------------------------------------------------------- pontes
# O perfil das estradas vem do modelo de terreno e, sobre o rio, desce até à água.
# Nas pontes suspensas o tabuleiro sobe até esta cota a meio do vão principal (m).
BRIDGE_DECK = {"ponte-25-abril": {"apex": 72.0, "main": 1013.0, "side": 483.0, "tower": 190.0}}
BRIDGE_STEP_M = 20.0


def _along(pts: list, step: float):
    """(s, x, y, índice do troço) a passo fixo ao longo da polilinha."""
    cum = [0.0]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(x2 - x1, y2 - y1))
    total, s, k, out = cum[-1], 0.0, 0, []
    n = max(1, round(total / step))
    for q in range(n + 1):
        s = total * q / n
        while k < len(pts) - 2 and cum[k + 1] < s:
            k += 1
        t = 0.0 if cum[k + 1] == cum[k] else (s - cum[k]) / (cum[k + 1] - cum[k])
        out.append((s, pts[k][0] + (pts[k + 1][0] - pts[k][0]) * t, pts[k][1] + (pts[k + 1][1] - pts[k][1]) * t, k))
    return out, total


def raise_bridges(g: CityGraph, terrain: "Terrain") -> list[dict]:
    """Põe o tabuleiro das pontes suspensas à altura certa (muda o perfil das arestas) e devolve onde estão.

    O tabuleiro faz duas meias parábolas: das cotas das pontas até ao topo, a meio do troço sobre a água.
    Onde o perfil original já é mais alto (os viadutos em terra), fica o original.
    """
    found: dict[str, list] = {}
    for e in g.edges.values():
        spec = BRIDGE_DECK.get(e.lock or "")
        if not spec or e.mode != "road" or len(e.points) < 2:
            continue
        samples, total = _along(e.points, BRIDGE_STEP_M)
        wet = [s for s, x, y, _ in samples if terrain.height(x, y) <= 1.0]
        if len(wet) < 10:
            continue
        sc, L = (wet[0] + wet[-1]) / 2, total
        z0, z1, apex = g.junctions[e.a].ele, g.junctions[e.b].ele, spec["apex"]
        orig = edge_heights(g, e)
        cum = [0.0]
        for (x1, y1), (x2, y2) in zip(e.points, e.points[1:]):
            cum.append(cum[-1] + math.hypot(x2 - x1, y2 - y1))

        def at(s, k):
            t = 0.0 if cum[k + 1] == cum[k] else (s - cum[k]) / (cum[k + 1] - cum[k])
            return orig[k] + (orig[k + 1] - orig[k]) * t

        def deck(s):
            if s <= sc:
                return apex - (apex - z0) * ((sc - s) / sc) ** 2 if sc > 0 else apex
            return apex - (apex - z1) * ((s - sc) / (L - sc)) ** 2 if L > sc else apex
        zs = [max(at(s, k), deck(s)) for s, _, _, k in samples]
        scale = e.length / total if total else 1.0
        prof = []
        for (sa, *_), (sb, *_), za, zb in zip(samples, samples[1:], zs, zs[1:]):
            ln = (sb - sa) * scale
            prof.append((ln, 0.0 if ln <= 0 else (zb - za) / ln * 100))
        e.profile = prof
        found.setdefault(e.lock, []).append((e, samples, zs, sc))
    marks = []
    for lock, parts in found.items():
        spec = BRIDGE_DECK[lock]
        # o eixo: a média dos centros e das direções das faixas (todas viradas para o mesmo lado)
        cs, ds = [], []
        for e, samples, zs, sc in parts:
            i = min(range(len(samples)), key=lambda q: abs(samples[q][0] - sc))
            a, b = samples[max(0, i - 1)], samples[min(len(samples) - 1, i + 1)]
            dx, dy = b[1] - a[1], b[2] - a[2]
            n = math.hypot(dx, dy) or 1.0
            d = (dx / n, dy / n)
            if ds and d[0] * ds[0][0] + d[1] * ds[0][1] < 0:
                d = (-d[0], -d[1])
            cs.append((samples[i][1], samples[i][2]))
            ds.append(d)
        cx, cy = sum(c[0] for c in cs) / len(cs), sum(c[1] for c in cs) / len(cs)
        ux, uy = sum(d[0] for d in ds), sum(d[1] for d in ds)
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        # a cota do tabuleiro ao longo do eixo (de 25 em 25 m), pelas faixas que lá passam
        tz, half = [], 0.0
        reach = spec["main"] / 2 + spec["side"]
        for e, samples, zs, sc in parts:
            for (s, x, y, _), z in zip(samples, zs):
                t, o = (x - cx) * ux + (y - cy) * uy, -(x - cx) * uy + (y - cy) * ux
                if abs(o) < 40:
                    tz.append((t, z))
                    if abs(t) <= reach:
                        half = max(half, abs(o))
        deck_z = []
        for q in range(-round(reach / 25), round(reach / 25) + 1):
            t = q * 25.0
            near = [z for tt, z in tz if abs(tt - t) <= 20]
            deck_z.append(round(sum(near) / len(near), 1) if near else None)
        marks.append({"id": lock, "kind": "ponte", "x": cx, "y": cy, "dir": [ux, uy], "half": half,
                      "deck": deck_z, "deck_step": 25.0, **spec})
    return marks


class World:
    def __init__(self, graph: CityGraph | None = None, terrain: Terrain | None = None, city: City | None = None):
        self.g = graph or CityGraph.load(GRAPH_FILE)
        self.terrain = terrain or Terrain()
        self.city = city or (City() if CITY_FILE.exists() else None)
        self.bridges = raise_bridges(self.g, self.terrain)
        self.docks: dict[int, tuple[float, float]] = {}
        if terrain is None and WATER_FILE.exists():            # depois das pontes: elas procuram o vão sobre a água
            c = self.city
            town = (c.x0, c.y0, c.x0 + c.gnx * c.gstep, c.y0 + c.gny * c.gstep) if c else None
            self.terrain.use_water(Water(), self.g, town)
            self.docks = self._float_docks()
        self._z: dict[int, list[float]] = {}
        self._cells: dict[tuple[int, int], list[int]] = {}
        for e in self.g.edges.values():
            seen = set()
            for x, y in e.points:
                c = (int(x // CELL_M), int(y // CELL_M))
                if c not in seen:
                    seen.add(c)
                    self._cells.setdefault(c, []).append(e.id)

    def _float_docks(self) -> dict[int, tuple[float, float]]:
        """No mapa a doca é a interseção de rua mais perto do rio, e a ligação ao canal vinha de terra:
        o barco começava no empedrado. Aqui a ligação passa a começar na primeira água.
        Devolve {interseção: (x, y) na água}; as ruas ficam como estão."""
        g, wet, out = self.g, self.terrain.water.at, {}
        for j in g.docks():
            for e, fwd in g.outgoing(j.id, "row"):
                pts = e.points if fwd else e.points[::-1]
                (ax, ay), (bx, by) = pts[0], pts[1]
                if len(pts) != 2:
                    continue
                flat = math.dist(pts[0], pts[1])
                at = lambda s: (ax + (bx - ax) * s / flat, ay + (by - ay) * s / flat)
                s = next((s for s in range(0, int(flat * 0.8), 5) if wet(*at(s)) and wet(*at(s + 10))), None)
                if s is None:                               # sapal ou salina: o mapa não tem lá água
                    continue
                p = at(s + 10)
                left = [p, pts[1]]
                e.points = left if fwd else left[::-1]
                e.length = max(20.0, e.length * (1 - (s + 10) / flat))
                e.profile = [(e.length, 0.0)]
                out[j.id] = p
        return out

    def route_costs(self, who: str) -> dict:
        """{(rua, sentido): segundos} já calculados para este atleta (só os dois últimos)."""
        costs = self.__dict__.setdefault("_costs", {})
        mine = costs.pop(who, {})
        costs[who] = mine
        while len(costs) > 2:
            costs.pop(next(iter(costs)))
        return mine

    def heights(self, e: Edge) -> list[float]:
        z = self._z.get(e.id)
        if z is None:
            z = edge_heights(self.g, e)
            if self.terrain.water is not None:
                z = [max(v, ROAD_MIN) for v in z] if e.mode == "road" else [SURFACE] * len(z)
            self._z[e.id] = z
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

    def stretch(self, e: Edge, forward: bool, a: float, b: float) -> list[tuple[float, float, float]]:
        """Os pontos da rua entre `a` e `b` metros (no sentido dado), com as pontas."""
        pts, zs = e.points, self.heights(e)
        if not forward:
            pts, zs = pts[::-1], zs[::-1]
        total = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts, pts[1:])) or 1.0
        out, d = [self.at(e, forward, a)[:3]], 0.0
        for k in range(1, len(pts)):
            d += math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1])
            if a < d * (e.length or total) / total < b:
                out.append((pts[k][0], pts[k][1], zs[k]))
        out.append(self.at(e, forward, b)[:3])
        return out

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
                        "mode": e.mode, "one": e.oneway, "ok": e.allows(sport, True) or e.allows(sport, False),
                        "pts": [[round(x, 1), round(y, 1), round(z, 1)] for (x, y), z in zip(e.points, zs)]})
        return out

    def area(self, cx: float, cy: float, radius_m: float = 1500.0, sport: str = "bike",
             buildings_m: float = 900.0, far_m: float = 0.0) -> dict:
        """O que o cliente precisa para desenhar à volta de (cx, cy)."""
        far = self.terrain.patch(cx, cy, radius_m * 3, stride=2)
        near = self.terrain.fine(cx, cy, radius_m * 1.05)
        out = {"cx": cx, "cy": cy, "radius": radius_m, "roads": self.roads(cx, cy, radius_m, sport),
               "terrain": near, "terrain_far": far}
        if self.city:
            c = out["city"] = self.city.around(cx, cy, radius_m, buildings_m, far_m)
            c["marks"] = [self._snap(m) for m in c["marks"]] + [
                m for m in self.bridges if math.hypot(m["x"] - cx, m["y"] - cy) <= MARK_REACH + m["main"]]
        return out

    def _snap(self, m: dict) -> dict:
        """Um marco que está numa rua (o arco da Rua Augusta) fica no eixo dela, virado para ela."""
        if not m.get("road"):
            return m
        best = None
        for e in self.g.edges.values():
            if e.name != m["road"]:
                continue
            for (x1, y1), (x2, y2) in zip(e.points, e.points[1:]):
                dx, dy = x2 - x1, y2 - y1
                L2 = dx * dx + dy * dy or 1.0
                t = max(0.0, min(1.0, ((m["x"] - x1) * dx + (m["y"] - y1) * dy) / L2))
                px, py = x1 + dx * t, y1 + dy * t
                d = math.hypot(px - m["x"], py - m["y"])
                if d < 60 and (best is None or d < best[0]):
                    best = (d, px, py, math.degrees(math.atan2(dy, dx)))
        if not best:
            return m
        return {**m, "x": best[1], "y": best[2], "heading": best[3]}
