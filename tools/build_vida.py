"""Constrói as carreiras da cidade: elétricos, ascensores, Metro Sul do Tejo e cacilheiros.

    python tools/build_vida.py

Entrada (em data/raw/vida/, descarrega-se do Overture se faltar): os carris de
elétrico, metro ligeiro e ascensores e as carreiras fluviais. Cada linha de
elétrico é o caminho mais curto pelos carris reais entre as paragens que a
definem; a altitude é a da estrada que lhe fica por baixo (ou a do terreno).
Saída: data/lisboa-vida.json.gz.
"""
from __future__ import annotations

import gzip
import heapq
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import pyarrow.parquet as pq  # noqa: E402

from ergquest.world.graph import ATTRIBUTION  # noqa: E402
from ergquest.world.metrobuild import parse_wkb_linestring  # noqa: E402
from ergquest.world.osm import Projection  # noqa: E402

RAW = ROOT / "data" / "raw" / "vida"
OUT = ROOT / "data" / "lisboa-vida.json.gz"
BOX = (38.60, -9.33, 38.80, -8.95)                     # sul, oeste, norte, este
PROJ = Projection(38.711, -9.137)                       # a mesma do grafo (centro da Baixa)

# paragens (lat, lon) que definem cada linha, por ordem; entre elas segue-se o carril
P = {
    "figueira": (38.7137, -9.1385), "martim_moniz": (38.7155, -9.1360), "anjos": (38.7235, -9.1353),
    "sapadores": (38.7230, -9.1315), "graca": (38.7182, -9.1298), "voz_operario": (38.7140, -9.1285),
    "rodrigues_freitas": (38.7155, -9.1320), "portas_sol": (38.7120, -9.1300), "se": (38.7100, -9.1335),
    "conceicao": (38.7103, -9.1367), "chiado": (38.7106, -9.1433), "calhariz": (38.7104, -9.1465),
    "sao_bento": (38.7127, -9.1530), "estrela": (38.7139, -9.1597), "prazeres": (38.7148, -9.1677),
    "comercio": (38.7083, -9.1360), "cais_sodre": (38.7062, -9.1450), "santos": (38.7065, -9.1560),
    "alcantara": (38.7035, -9.1750), "calvario": (38.7045, -9.1785), "ajuda": (38.7075, -9.1985),
    "belem": (38.6975, -9.2030), "alges": (38.6995, -9.2270), "principe_real": (38.7167, -9.1488),
    "rato": (38.7203, -9.1540), "amoreiras": (38.7234, -9.1586), "campolide": (38.7290, -9.1610),
    "lapa": (38.7095, -9.1600),
    # Metro Sul do Tejo
    "cacilhas": (38.6875, -9.1475), "pragal": (38.6655, -9.1717), "corroios": (38.6355, -9.1500),
    "universidade": (38.6610, -9.2040),
}
TRAMS = [
    # id, nome, tipo de veículo, paragens, volta (True) ou vaivém, carros em serviço
    ("28E", "Martim Moniz – Campo de Ourique", "remodelado",
     ["martim_moniz", "anjos", "sapadores", "graca", "voz_operario", "portas_sol", "se", "conceicao", "chiado", "calhariz", "sao_bento", "estrela",
      "prazeres"], False, 5),
    ("12E", "Praça da Figueira – Castelo (circular)", "remodelado",
     ["figueira", "martim_moniz", "rodrigues_freitas", "portas_sol", "se", "conceicao", "figueira"], True, 2),
    ("15E", "Praça da Figueira – Algés", "articulado",
     ["figueira", "comercio", "cais_sodre", "santos", "alcantara", "belem", "alges"], False, 4),
    ("18E", "Cais do Sodré – Ajuda", "remodelado", ["cais_sodre", "santos", "alcantara", "calvario", "ajuda"],
     False, 2),
    ("24E", "Camões – Campolide", "remodelado", ["chiado", "principe_real", "rato", "amoreiras", "campolide"],
     False, 2),
    ("25E", "Praça da Figueira – Campo de Ourique", "remodelado",
     ["comercio", "cais_sodre", "santos", "lapa", "estrela", "prazeres"], False, 2),
    ("MST1", "Cacilhas – Corroios", "mst", ["cacilhas", "corroios"], False, 3),
    ("MST3", "Cacilhas – Universidade", "mst", ["cacilhas", "pragal", "universidade"], False, 2),
]
STOP_GAP = 380.0          # entre as paragens que definem a linha, uma paragem a cada ~380 m
FERRY_CARS = {"Cacilhas – Cais do Sodré": 2, "Barreiro – Terreiro do Paço": 2, "Seixal – Cais do Sodré": 1,
              "Montijo – Cais do Sodré": 1, "Trafaria – Belém": 1, "Porto Brandão – Belém": 1}
CLASS = {"tram": "tram", "light_rail": "mst", "funicular": "funicular"}


def ensure_inputs() -> Path:
    p = RAW / "segments.parquet"
    if not p.exists():
        import pyarrow.compute as pc
        import overture
        RAW.mkdir(parents=True, exist_ok=True)
        rel = overture.latest_release()
        print(f"→ Overture {rel}: carris e carreiras fluviais")
        t = overture.read_bbox(rel, "transportation", "segment", BOX,
                               ["id", "names", "subtype", "class", "connectors", "geometry"])
        keep = pc.or_(pc.and_(pc.equal(t["subtype"], "rail"), pc.is_in(t["class"], pc.array(list(CLASS)))),
                      pc.equal(t["subtype"], "water"))
        pq.write_table(t.filter(keep), p)
    return p


def xy(lat, lon):
    return PROJ.to_xy(lat, lon)


def length(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def cut(pts, cum, s0, s1):
    """A parte de uma polilinha entre as distâncias s0 < s1."""
    def at(s):
        for k in range(len(pts) - 1):
            if cum[k + 1] >= s or k == len(pts) - 2:
                seg = cum[k + 1] - cum[k] or 1.0
                t = min(1.0, max(0.0, (s - cum[k]) / seg))
                return (pts[k][0] + (pts[k + 1][0] - pts[k][0]) * t, pts[k][1] + (pts[k + 1][1] - pts[k][1]) * t)
        return pts[-1]
    mid = [pts[k] for k in range(len(pts)) if s0 < cum[k] < s1]
    return [at(s0)] + mid + [at(s1)]


class Tracks:
    """O grafo dos carris: nós nos conectores do Overture, arestas entre conectores seguidos."""

    def __init__(self, rows):
        self.pos: dict[str, tuple[float, float]] = {}
        self.adj: dict[str, list[tuple[str, float, list]]] = {}
        for r in rows:
            pts = [xy(lat, lon) for lon, lat in parse_wkb_linestring(r["geometry"])]
            cum = [0.0]
            for a, b in zip(pts, pts[1:]):
                cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
            L = cum[-1]
            cons = sorted(r.get("connectors") or [], key=lambda c: c["at"])
            for c1, c2 in zip(cons, cons[1:]):
                s0, s1 = c1["at"] * L, c2["at"] * L
                piece = cut(pts, cum, s0, s1)
                a, b = c1["connector_id"], c2["connector_id"]
                self.pos.setdefault(a, piece[0])
                self.pos.setdefault(b, piece[-1])
                w = max(s1 - s0, 0.01)
                self.adj.setdefault(a, []).append((b, w, piece))
                self.adj.setdefault(b, []).append((a, w, piece[::-1]))

    def nearest(self, p):
        return min(self.pos, key=lambda n: (self.pos[n][0] - p[0]) ** 2 + (self.pos[n][1] - p[1]) ** 2)

    def path(self, a, b):
        dist, prev, todo = {a: 0.0}, {}, [(0.0, a)]
        while todo:
            d, n = heapq.heappop(todo)
            if n == b:
                break
            if d > dist[n]:
                continue
            for m, w, piece in self.adj.get(n, ()):
                if d + w < dist.get(m, 1e18):
                    dist[m] = d + w
                    prev[m] = (n, piece)
                    heapq.heappush(todo, (d + w, m))
        if b not in dist:
            raise ValueError("sem caminho")
        out, n = [], b
        while n != a:
            n0, piece = prev[n]
            out = piece[1:] + out if out else piece[1:]
            n = n0
        return [self.pos[a]] + out

    def centred(self, pts):
        """Nas linhas de via dupla (duas vias paralelas a ~3 m), o ponto passa para o meio das duas:
        o jogo põe cada sentido de um dos lados do eixo."""
        if not hasattr(self, "_grid"):
            self._grid = {}
            for n, outs in self.adj.items():
                for m, _, piece in outs:
                    for (x1, y1), (x2, y2) in zip(piece, piece[1:]):
                        for i in range(int(min(x1, x2) // 10) - 1, int(max(x1, x2) // 10) + 2):
                            for j in range(int(min(y1, y2) // 10) - 1, int(max(y1, y2) // 10) + 2):
                                self._grid.setdefault((i, j), set()).add((x1, y1, x2, y2))
        out = []
        for k, (x, y) in enumerate(pts):
            a, b = pts[max(0, k - 1)], pts[min(len(pts) - 1, k + 1)]
            tx, ty = b[0] - a[0], b[1] - a[1]
            tl = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tl, ty / tl
            best = None
            for x1, y1, x2, y2 in self._grid.get((int(x // 10), int(y // 10)), ()):
                dx, dy = x2 - x1, y2 - y1
                L = math.hypot(dx, dy) or 1.0
                if abs(dx * tx + dy * ty) / L < 0.94:
                    continue
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (L * L)))
                qx, qy = x1 + dx * t, y1 + dy * t
                lat = abs((qx - x) * ty - (qy - y) * tx)
                if 1.6 <= lat <= 5.0 and (best is None or lat < best[0]):
                    best = (lat, qx, qy)
            out.append(((x + best[1]) / 2, (y + best[2]) / 2) if best else (x, y))
        # suaviza a passagem entre via dupla e via única
        sm = []
        for k in range(len(out)):
            ks = range(max(0, k - 3), min(len(out), k + 4))
            sm.append((sum(out[i][0] for i in ks) / len(ks), sum(out[i][1] for i in ks) / len(ks)))
        sm[0], sm[-1] = out[0], out[-1]
        return sm

    def ends(self):
        """Os dois nós mais afastados (os topos de um ascensor)."""
        ns = list(self.pos)
        return max(((a, b) for a in ns for b in ns),
                   key=lambda ab: math.dist(self.pos[ab[0]], self.pos[ab[1]]))


def resample(pts, step):
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    L = cum[-1]
    n = max(1, round(L / step))
    out, k = [], 0
    for i in range(n + 1):
        s = L * i / n
        while k < len(pts) - 2 and cum[k + 1] < s:
            k += 1
        seg = cum[k + 1] - cum[k] or 1.0
        t = min(1.0, max(0.0, (s - cum[k]) / seg))
        out.append((pts[k][0] + (pts[k + 1][0] - pts[k][0]) * t, pts[k][1] + (pts[k + 1][1] - pts[k][1]) * t))
    return out


def dedupe(pts):
    out = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, out[-1]) > 0.05:
            out.append(p)
    return out


class Heights:
    """Altitude de um ponto: a das estradas por baixo (até 12 m; de preferência as que vão no mesmo sentido),
    senão a do terreno. Onde há mais do que uma (um viaduto por cima), escolhe-se a que continua a anterior."""

    def __init__(self):
        from ergquest.play.world import World
        self.w = World()

    def candidates(self, x, y, tx, ty):
        w, out = self.w, []
        ci, cj = int(x // 400), int(y // 400)
        for i in (ci - 1, ci, ci + 1):
            for j in (cj - 1, cj, cj + 1):
                for eid in w._cells.get((i, j), ()):
                    e = w.g.edges[eid]
                    if e.mode == "water":
                        continue
                    zs = w.heights(e)
                    for k, ((x1, y1), (x2, y2)) in enumerate(zip(e.points, e.points[1:])):
                        dx, dy = x2 - x1, y2 - y1
                        L2 = dx * dx + dy * dy or 1.0
                        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
                        d = math.hypot(x1 + dx * t - x, y1 + dy * t - y)
                        if d < 12:
                            out.append((d, zs[k] + (zs[k + 1] - zs[k]) * t, abs(dx * tx + dy * ty) / math.sqrt(L2) > 0.75))
        par = [q[:2] for q in out if q[2]]
        return par or [q[:2] for q in out if q[0] < 6]

    def profile(self, pts, water=False):
        if water:
            return [0.0] * len(pts)
        zs, prev = [], None
        for k, (x, y) in enumerate(pts):
            a, b = pts[max(0, k - 1)], pts[min(len(pts) - 1, k + 1)]
            tl = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
            c = self.candidates(x, y, (b[0] - a[0]) / tl, (b[1] - a[1]) / tl)
            if not c:
                z = self.w.terrain.height(x, y)
            elif prev is None:
                z = min(c)[1]
            else:                                   # a que continua a anterior (sem saltar para o viaduto)
                z = min(c, key=lambda q: abs(q[1] - prev) + q[0] * 0.05)[1]
            zs.append(z)
            prev = z
        # tira os picos que sobrem (mediana de 7) e suaviza
        med = [sorted(zs[max(0, k - 3):k + 4])[len(zs[max(0, k - 3):k + 4]) // 2] for k in range(len(zs))]
        return smooth(med, 3)


def smooth(zs, k=3):
    out = []
    for i in range(len(zs)):
        a, b = max(0, i - k), min(len(zs), i + k + 1)
        out.append(sum(zs[a:b]) / (b - a))
    return out


def stops_along(pts, marks, gap):
    """Distâncias (m) das paragens: as que definem a linha e outras pelo meio, a ~gap."""
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    at = []
    for m in marks:
        k = min(range(len(pts)), key=lambda i: math.dist(pts[i], m))
        at.append(cum[k])
    at = sorted(set(round(s, 1) for s in at))
    out = []
    for s0, s1 in zip(at, at[1:]):
        n = max(1, round((s1 - s0) / gap))
        out += [round(s0 + (s1 - s0) * i / n, 1) for i in range(n)]
    out.append(at[-1])
    return out


def line(id_, name, kind, pts, stops, loop, cars, H, step=4.0, water=False):
    pts = resample(dedupe(pts), step)
    zs = H.profile(pts, water)
    return {"id": id_, "name": name, "kind": kind, "loop": loop, "cars": cars,
            "len": round(length(pts), 1), "stops": stops(pts),
            "pts": [[round(x, 1), round(y, 1), round(z, 1)] for (x, y), z in zip(pts, zs)]}


def main() -> None:
    t0 = time.time()
    rows = [r for r in pq.read_table(ensure_inputs()).to_pylist() if r.get("geometry")]
    print(f"→ {len(rows)} segmentos")
    H = Heights()
    print(f"→ mundo carregado ({time.time() - t0:.0f}s)")
    lines = []
    tram = Tracks([r for r in rows if r.get("class") == "tram"])
    mst = Tracks([r for r in rows if r.get("class") == "light_rail"])
    for id_, name, kind, stops, loop, cars in TRAMS:
        T = mst if kind == "mst" else tram
        marks = [xy(*P[s]) for s in stops]
        nodes = [T.nearest(m) for m in marks]
        pts: list = []
        for a, b in zip(nodes, nodes[1:]):
            leg = T.path(a, b)
            pts += leg if not pts else leg[1:]
        pts = T.centred(resample(dedupe(pts), 4.0))
        if loop:
            pts = pts[:-1] + [pts[0]] if math.dist(pts[0], pts[-1]) < 30 else pts
        lines.append(line(id_, name, kind, pts, lambda p, m=marks: stops_along(p, m, STOP_GAP), loop, cars, H))
        print(f"  {id_}: {lines[-1]['len'] / 1000:.1f} km, {len(lines[-1]['stops'])} paragens")
    fun: dict[str, list] = {}
    for r in rows:
        if r.get("class") == "funicular":
            fun.setdefault((r.get("names") or {}).get("primary") or "Ascensor", []).append(r)
    for name, rs in sorted(fun.items()):
        T = Tracks(rs)
        a, b = T.ends()
        pts = T.path(a, b)
        zz = H.profile(pts)
        if zz[0] > zz[-1]:                        # de baixo para cima
            pts = pts[::-1]
        id_ = name.split()[-1].lower()
        lines.append(line(id_, name, "ascensor", pts, lambda p: [0.0, round(length(p), 1)], False, 2, H, 2.0))
        print(f"  {name}: {lines[-1]['len']:.0f} m, desnível "
              f"{lines[-1]['pts'][-1][2] - lines[-1]['pts'][0][2]:.0f} m")
    for r in rows:
        if r.get("subtype") != "water":
            continue
        name = (r.get("names") or {}).get("primary") or "Carreira"
        pts = [xy(lat, lon) for lon, lat in parse_wkb_linestring(r["geometry"])]
        if name not in FERRY_CARS:
            continue
        id_ = "fluvial-" + "-".join(w.split()[0].lower() for w in name.split(" – "))
        lines.append(line(id_, name, "cacilheiro", pts,
                          lambda p: [0.0, round(length(p), 1)], False, FERRY_CARS[name], H, 20.0, True))
        print(f"  {name}: {lines[-1]['len'] / 1000:.1f} km")
    out = {"attribution": f"{ATTRIBUTION} via Overture Maps Foundation", "lines": lines}
    OUT.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode(), 9))
    print("✔", OUT.relative_to(ROOT), f"{OUT.stat().st_size / 1024:.0f} kB ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
