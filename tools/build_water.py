"""Máscara de água: onde há rio e mar, numa grelha fina sobre o terreno.

    python tools/build_water.py

Lê os polígonos de oceano, baía, estreito e rio do Overture (data/raw/cidade/
water.parquet, o mesmo de build_city.py) e grava data/lisboa-agua.bin.gz: um
bit por célula de 20 m, nas coordenadas do grafo. O jogo usa-a para só desenhar
água onde há água: o modelo de terreno, sozinho, dá cotas de zero ou menos a
ruas ribeirinhas que ficavam alagadas.
"""
from __future__ import annotations

import gzip
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from build_city import ATTRIBUTION, PROJ, RAW, wkb  # noqa: E402
from build_terrain import BOUNDS  # noqa: E402

OUT = ROOT / "data" / "lisboa-agua.bin.gz"
STEP_M = 20.0
CLASSES = {"ocean", "bay", "strait", "river", "lagoon", "canal"}


def polygons() -> list[list[list[tuple[float, float]]]]:
    import pyarrow.parquet as pq
    out = []
    for r in pq.read_table(RAW / "water.parquet").to_pylist():
        if (r.get("class") or "") in CLASSES:
            for kind, rings in wkb(r["geometry"]):
                if kind == 3:
                    out.append([[PROJ.to_xy(lat, lon) for lon, lat in ring] for ring in rings])
    return out


def fill(grid: np.ndarray, rings: list) -> None:
    """Marca (par–ímpar) as células cujo centro cai dentro dos anéis."""
    x0, y0 = BOUNDS[0], BOUNDS[1]
    ny, nx = grid.shape
    a = []
    for ring in rings:
        p = np.array(ring, dtype=float)
        a.append(np.hstack([p, np.roll(p, -1, axis=0)]))
    s = np.vstack(a)
    ax, ay, bx, by = ((s[:, 0] - x0) / STEP_M, (s[:, 1] - y0) / STEP_M,
                      (s[:, 2] - x0) / STEP_M, (s[:, 3] - y0) / STEP_M)
    keep = ay != by
    ax, ay, bx, by = ax[keep], ay[keep], bx[keep], by[keep]
    lo, hi = max(0, int(math.floor(min(ay.min(), by.min())))), min(ny - 1, int(math.ceil(max(ay.max(), by.max()))))
    for j in range(lo, hi + 1):
        y = j + 0.5
        m = (ay <= y) != (by <= y)
        if not m.any():
            continue
        xs = np.sort(ax[m] + (y - ay[m]) * (bx[m] - ax[m]) / (by[m] - ay[m]))
        for p, q in zip(xs[::2], xs[1::2]):
            i0, i1 = max(0, int(math.ceil(p - 0.5))), min(nx, int(math.floor(q - 0.5)) + 1)
            if i1 > i0:
                grid[j, i0:i1] = True


def main() -> None:
    x0, y0, x1, y1 = BOUNDS
    nx, ny = int(math.ceil((x1 - x0) / STEP_M)), int(math.ceil((y1 - y0) / STEP_M))
    grid = np.zeros((ny, nx), dtype=bool)
    polys = polygons()
    for rings in polys:
        fill(grid, rings)
    header = {"x0": x0, "y0": y0, "step": STEP_M, "nx": nx, "ny": ny, "attribution": ATTRIBUTION}
    head = json.dumps(header, ensure_ascii=False).encode("utf-8")
    body = np.packbits(grid, axis=1).tobytes()                 # cada linha começa num byte novo
    with OUT.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as f:
        f.write(struct.pack("<I", len(head)) + head + body)
    print(f"{OUT.name}: {len(polys)} polígonos, {nx}×{ny} células de {STEP_M:.0f} m, "
          f"{grid.mean():.0%} de água, {OUT.stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
