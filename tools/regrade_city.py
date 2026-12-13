"""Cotas das ruas de Lisboa a partir do chão, não dos telhados.

    python tools/regrade_city.py

Corre depois de build_metro.py e build_city.py. Reescreve, dentro da caixa da
cidade, a altitude das interseções e o perfil das ruas de
data/lisboa-metro.json.gz (e as subidas das rotas em data/metro-map.json).

O Copernicus GLO-30 é um modelo de **superfície**: num píxel de 30 m da Baixa
entram os telhados dos prédios pombalinos, e a Rua Augusta aparecia com rampas
de 15 %. Aqui:

1. Desenham-se as plantas dos edifícios (data/lisboa-cidade.bin.gz) na grelha
   do DEM e tira-se a cada píxel a altura média do que está construído nele;
   alisa-se 3×3 e nunca se passa acima do DEM original.
2. Cada interseção fica com a cota desse chão, mas resolvida em conjunto com as
   vizinhas (mínimos quadrados com uma mola por rua, proporcional a 1/comprimento).
   Uma interseção que ainda fique muito acima da solução das vizinhas perde peso
   e volta a resolver-se — os telhados que sobram são picos para cima; as colinas
   verdadeiras têm vizinhas à mesma altura e ficam.
3. O perfil de cada rua é a rampa entre as interseções, com a forma interior
   (lomba ou vale) do chão nas ruas longas — o mesmo método de graph.build.

As interseções fora da caixa não mudam e servem de fronteira. É idempotente: as
cotas saem sempre do DEM e dos edifícios, nunca dos valores já gravados.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ergquest.play.cidade import CITY_FILE, City  # noqa: E402
from ergquest.world import dem  # noqa: E402
from ergquest.world.osm import EARTH_R  # noqa: E402
from ergquest.world.graph import (MAX_GRADE, SHORT_EDGE_M, SMOOTH_M, STEP_M, CityGraph,  # noqa: E402
                                  _resample, _smooth, compress_profile)

GRAPH = ROOT / "data" / "lisboa-metro.json.gz"
TILE = ROOT / "data" / "raw" / "cop30_N38W010.tif"
BOX = (38.672, -9.240, 38.800, -9.085)      # sul, oeste, norte, este (a mesma de build_city.py)
SS = 4                                      # sobreamostragem das plantas em cada píxel
SPRING = 12.0                               # rigidez das ruas (m): mais = cotas mais alisadas
ROOF_TOL = 2.5                              # m acima da solução a partir dos quais a cota perde peso
ROOF_SCALE = 2.0                            # m: queda exponencial desse peso
ROUNDS = 6
SHAPE_GRADE = 6.0                           # % que a forma interior das ruas longas soma à rampa, no máximo
SKIP_HIGHWAYS = {"serra", "ligação"}        # perfis sintéticos (fora da cidade, mas por via das dúvidas)


def ground_grid(tile: dem.Tile, city: City, proj):
    """Recorte do DEM sobre a caixa e o 'chão': DEM − altura média construída em cada píxel."""
    s, w, n, e = BOX
    r0, r1 = int((tile.top - n) / tile.step) - 2, int((tile.top - s) / tile.step) + 3
    c0, c1 = int((w - tile.west) / tile.step) - 2, int((e - tile.west) / tile.step) + 3
    dsm = np.nan_to_num(np.asarray(tile.grid[r0:r1, c0:c1], dtype=np.float64), nan=0.0)
    h, wd = dsm.shape
    cov = np.zeros((h * SS, wd * SS), np.float32)
    b = city.b
    lat0, lon0 = proj.lat0, proj.lon0
    ky = 180 / math.pi / EARTH_R
    kx = ky / math.cos(math.radians(lat0))
    for cell in range(len(city.b_index) - 1):
        k, end = city.b_index[cell], city.b_index[cell + 1]
        while k < end:
            height = b[k] / 10
            nr = b[k + 2]
            ns = b[k + 3:k + 3 + nr]
            k += 3 + nr
            segs = []
            for cnt in ns:
                xy = np.asarray(b[k:k + 2 * cnt], dtype=np.float64).reshape(-1, 2) / 10
                k += 2 * cnt
                rows = ((tile.top - (lat0 + xy[:, 1] * ky)) / tile.step - r0) * SS
                cols = ((lon0 + xy[:, 0] * kx - tile.west) / tile.step - c0) * SS
                ring = np.stack([rows, cols], 1)
                segs.append(np.concatenate([ring, np.roll(ring, -1, 0)], 1))
            sg = np.concatenate(segs)
            y1, x1, y2, x2 = sg[:, 0], sg[:, 1], sg[:, 2], sg[:, 3]
            lo = max(0, int(math.floor(min(y1.min(), y2.min()))))
            hi = min(h * SS - 1, int(math.ceil(max(y1.max(), y2.max()))))
            for j in range(lo, hi + 1):
                yc = j + 0.5
                m = (y1 <= yc) != (y2 <= yc)
                if not m.any():
                    continue
                xs = np.sort(x1[m] + (yc - y1[m]) * (x2[m] - x1[m]) / (y2[m] - y1[m]))
                for a, bb in zip(xs[0::2], xs[1::2]):
                    i0 = max(0, int(math.ceil(a - 0.5)))
                    i1 = min(wd * SS - 1, int(math.floor(bb - 0.5)))
                    if i1 >= i0:
                        np.maximum(cov[j, i0:i1 + 1], height, out=cov[j, i0:i1 + 1])
    built = cov.reshape(h, SS, wd, SS).mean(axis=(1, 3))
    pad = np.pad(dsm - built, 1, mode="edge")
    smooth = sum(pad[1 + dr:1 + dr + h, 1 + dc:1 + dc + wd] for dr in (-1, 0, 1) for dc in (-1, 0, 1)) / 9
    ground = np.minimum(dsm, smooth)
    return ground, r0, c0, float(built[built > 0].mean()) if (built > 0).any() else 0.0


def sampler(grid, tile, r0, c0, proj):
    def at(x: float, y: float) -> float:
        lat, lon = proj.to_latlon(x, y)
        r = (tile.top - lat) / tile.step - r0
        c = (lon - tile.west) / tile.step - c0
        i = min(max(int(r), 0), grid.shape[0] - 2)
        j = min(max(int(c), 0), grid.shape[1] - 2)
        fr, fc = min(max(r - i, 0.0), 1.0), min(max(c - j, 0.0), 1.0)
        a = grid[i:i + 2, j:j + 2]
        return float((a[0, 0] * (1 - fc) + a[0, 1] * fc) * (1 - fr) + (a[1, 0] * (1 - fc) + a[1, 1] * fc) * fr)
    return at


def regrade(g: CityGraph, ground_at) -> dict:
    """Muda as cotas e os perfis dentro da caixa. Devolve um resumo."""
    s, w, n, e = BOX

    def inside(x, y):
        lat, lon = g.projection.to_latlon(x, y)
        return s < lat < n and w < lon < e

    free = [jid for jid, j in g.junctions.items() if inside(j.x, j.y)]
    idx = {jid: i for i, jid in enumerate(free)}
    springs = [ed for ed in g.edges.values() if ed.mode == "road" and ed.a != ed.b
               and (ed.a in idx or ed.b in idx) and ed.highway not in SKIP_HIGHWAYS]
    nf = len(free)
    d = np.array([ground_at(g.junctions[j].x, g.junctions[j].y) for j in free])
    # molas entre duas interseções livres, e molas presas a uma interseção fixa (fora da caixa)
    A, B, K = [], [], []
    fix_i, fix_z, fix_k = [], [], []
    for ed in springs:
        k = 1.0 / max(ed.length, 5.0)
        if ed.a in idx and ed.b in idx:
            A.append(idx[ed.a]); B.append(idx[ed.b]); K.append(k)
        else:
            inn, out = (ed.a, ed.b) if ed.a in idx else (ed.b, ed.a)
            fix_i.append(idx[inn]); fix_z.append(g.junctions[out].ele); fix_k.append(k)
    A, B, K = np.array(A, int), np.array(B, int), np.array(K)
    fix_i, fix_z, fix_k = np.array(fix_i, int), np.array(fix_z), np.array(fix_k)
    den = np.bincount(A, K, nf) + np.bincount(B, K, nf) + np.bincount(fix_i, fix_k, nf)
    fixed_num = np.bincount(fix_i, fix_k * fix_z, nf)
    weight = np.ones(nf)
    z = d.copy()
    for _ in range(ROUNDS):
        for _ in range(300):
            num = np.bincount(A, K * z[B], nf) + np.bincount(B, K * z[A], nf) + fixed_num
            z = (weight * d + SPRING * num) / (weight + SPRING * den)
        over = d - z
        weight = np.where(over <= ROOF_TOL, 1.0, np.maximum(0.02, np.exp(-(over - ROOF_TOL) / ROOF_SCALE)))
    before = {jid: g.junctions[jid].ele for jid in free}
    for jid, v in zip(free, z):
        g.junctions[jid].ele = round(float(v), 1)

    window = max(1, int(SMOOTH_M / STEP_M))
    redone = 0
    for ed in springs:
        samples = _resample(ed.points, STEP_M)
        total = samples[-1][2]
        if total < 1.0:
            continue
        ea, eb = g.junctions[ed.a].ele, g.junctions[ed.b].ele
        line = [ea + (eb - ea) * dd / total for _, _, dd in samples]
        if ed.length >= SHORT_EDGE_M:
            raw = [ground_at(x, y) for x, y, _ in samples]
            # mínimo a ±20 m (os restos de telhado são lombas estreitas) e média de 100 m;
            # a forma parte de 0 nas pontas e não muda mais de SHAPE_GRADE % de amostra
            # para amostra (sem degraus junto às interseções)
            raw = [min(raw[max(0, i - 2):i + 3]) for i in range(len(raw))]
            trend = [raw[0] + (raw[-1] - raw[0]) * dd / total for _, _, dd in samples]
            shape = _smooth([r - t for r, t in zip(raw, trend)], 2 * window)
            shape[0] = shape[-1] = 0.0
            for order in (range(1, len(shape)), range(len(shape) - 2, -1, -1)):
                for i in order:
                    j = i - 1 if order.step == 1 else i + 1
                    lim = abs(samples[i][2] - samples[j][2]) * SHAPE_GRADE / 100
                    shape[i] = min(max(shape[i], shape[j] - lim), shape[j] + lim)
            line = [a + sh for a, sh in zip(line, shape)]
        scale = ed.length / total
        prof = []
        for (_, _, d1), (_, _, d2), e1, e2 in zip(samples, samples[1:], line, line[1:]):
            seg = (d2 - d1) * scale
            if seg > 0:
                prof.append((seg, max(-MAX_GRADE, min(MAX_GRADE, (e2 - e1) / seg * 100))))
        if prof:
            ed.profile = compress_profile(prof)
            redone += 1
    moved = np.array([abs(g.junctions[j].ele - before[j]) for j in free])
    grades = np.array([abs(g.junctions[ed.b].ele - g.junctions[ed.a].ele) / ed.length * 100
                       for ed in springs if ed.length > 25 and ed.a in idx and ed.b in idx])
    return {"interseções": nf, "ruas": redone, "mudança_média_m": round(float(moved.mean()), 1) if nf else 0,
            "ruas_acima_de_12%": int((grades > 12).sum()), "ruas_acima_de_18%": int((grades > 18).sum())}


def main() -> None:
    t0 = time.time()
    if not CITY_FILE.exists():
        sys.exit(f"falta {CITY_FILE.relative_to(ROOT)}: corre primeiro tools/build_city.py")
    g = CityGraph.load(GRAPH)
    tile = dem.Tile.from_geotiff(TILE)
    ground, r0, c0, built = ground_grid(tile, City(), g.projection)
    print(f"→ chão: {ground.shape[1]}×{ground.shape[0]} píxeis, construído em média {built:.1f} m "
          f"onde há edifícios ({time.time() - t0:.0f}s)")
    report = regrade(g, sampler(ground, tile, r0, c0, g.projection))
    g.save(GRAPH)
    from ergquest.world import metromap
    metromap.save_data(g, ROOT / "data" / "metro-map.json")
    print("✔", GRAPH.relative_to(ROOT), report, f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
