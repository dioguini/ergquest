"""Terreno do jogo: grelha de altitudes do chão em toda a Área Metropolitana.

    python tools/build_terrain.py

Lê os mosaicos Copernicus GLO-30 em data/raw/ (os mesmos de build_metro.py) e
grava data/lisboa-terreno.bin.gz: uma grelha regular, nas coordenadas do grafo
(metros à volta da Baixa), com a altitude em decímetros (int16, little-endian).

O Copernicus é um modelo de superfície (inclui edifícios e árvores). Em cada
célula fica o **mínimo** dos píxeis de 30 m à volta, que fica mais perto do
chão. A água (rio e mar) fica a ≤ 0 m: o jogo desenha-a assim.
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

from ergquest.world import dem  # noqa: E402
from ergquest.world.graph import COPERNICUS  # noqa: E402
from ergquest.world.osm import EARTH_R, Projection  # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "lisboa-terreno.bin.gz"
TILES = ("N38W010", "N38W009", "N39W010", "N39W009")
STEP_M = 60.0
PROJ = Projection(38.711, -9.137)                 # a mesma do grafo
BOUNDS = (-31400.0, -32600.0, 39200.0, 45200.0)   # x0, y0, x1, y1 (um pouco além das estradas)


def main() -> None:
    tiles = [dem.Tile.from_geotiff(RAW / f"cop30_{t}.tif") for t in TILES]
    x0, y0, x1, y1 = BOUNDS
    nx = int(math.ceil((x1 - x0) / STEP_M)) + 1
    ny = int(math.ceil((y1 - y0) / STEP_M)) + 1
    xs = x0 + np.arange(nx) * STEP_M
    ys = y0 + np.arange(ny) * STEP_M
    lat0 = math.radians(PROJ.lat0)
    R = EARTH_R
    lats = PROJ.lat0 + np.degrees(ys / R)
    lons = PROJ.lon0 + np.degrees(xs / (R * math.cos(lat0)))
    best = np.full((ny, nx), np.inf)
    # mínimo de uma vizinhança de ±1 píxel (≈ 90 m × 90 m) em cada célula
    for t in tiles:
        g = np.nan_to_num(t.grid, nan=0.0)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                r = np.round((t.top - lats) / t.step).astype(int)[:, None] + dr
                c = np.round((lons - t.west) / t.step).astype(int)[None, :] + dc
                inside = (r >= 0) & (r < t.n) & (c >= 0) & (c < t.n)
                rr = np.clip(r, 0, t.n - 1)
                cc = np.clip(c, 0, t.n - 1)
                v = np.where(inside, g[rr, cc], np.inf)
                best = np.minimum(best, v)
    grid = np.where(np.isfinite(best), best, 0.0)
    grid = np.clip(grid, -20, 3000)
    dm = np.round(grid * 10).astype("<i2")
    header = {"x0": x0, "y0": y0, "step": STEP_M, "nx": nx, "ny": ny, "unit": "dm",
              "source": "Copernicus GLO-30 (mínimo de 3×3 píxeis por célula)",
              "attribution": COPERNICUS}
    head = json.dumps(header, ensure_ascii=False).encode("utf-8")
    with gzip.open(OUT, "wb", compresslevel=9) as f:
        f.write(struct.pack("<I", len(head)) + head + dm.tobytes())
    print(f"{OUT.name}: {nx}×{ny} células de {STEP_M:.0f} m, {OUT.stat().st_size / 1e6:.1f} MB, "
          f"{grid.min():.0f}…{grid.max():.0f} m, água {np.mean(grid <= 0.5):.0%}")


if __name__ == "__main__":
    main()
