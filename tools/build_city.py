"""Cidade do jogo: edifícios, uso do solo e árvores de Lisboa.

    python tools/build_city.py

Lê do Overture Maps (GeoParquet no S3 público). Lê só os grupos de linhas que
caem na caixa de Lisboa e guarda-os em data/raw/cidade/. Grava
data/lisboa-cidade.bin.gz nas coordenadas do grafo (metros à volta da Baixa):

- edifícios: contorno simplificado (0,6 m), com pátios, altura (real, pelo
  número de pisos ou estimada), forma do telhado e tipo;
- solo: uma grelha de 8 m com o uso do solo (relva, mata, campo de jogos,
  praça, areia, água, linha férrea…);
- árvores: as árvores e os alinhamentos de árvores mapeados.

Formato (little-endian): u32 com o tamanho do cabeçalho, o cabeçalho JSON e as
secções que ele descreve (início e tamanho em bytes, a contar do fim do cabeçalho).
"""
from __future__ import annotations

import gzip
import json
import math
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from ergquest.play.cidade import GROUND, LANDMARKS  # noqa: E402
from ergquest.world.osm import EARTH_R, Projection  # noqa: E402

RAW = ROOT / "data" / "raw" / "cidade"
OUT = ROOT / "data" / "lisboa-cidade.bin.gz"
BOX = (38.672, -9.240, 38.800, -9.085)            # sul, oeste, norte, este
PROJ = Projection(38.711, -9.137)                 # a mesma do grafo
CELL_M = 200.0                                    # índice espacial
GROUND_M = 8.0                                    # grelha do uso do solo
SIMPLIFY_M = 0.6
TREE_ROW_M = 8.0                                  # uma árvore a cada 8 m nos alinhamentos
ATTRIBUTION = ("Edifícios, uso do solo e árvores: © contribuidores do OpenStreetMap (ODbL) e "
               "outras fontes do Overture Maps Foundation (ODbL)")

INPUTS = {
    "building": ("buildings", ["id", "height", "num_floors", "roof_shape", "class", "is_underground",
                               "min_height", "geometry"]),
    "land_use": ("base", ["id", "subtype", "class", "geometry"]),
    "land": ("base", ["id", "subtype", "class", "geometry"]),
    "water": ("base", ["id", "subtype", "class", "geometry"]),
}

# tipos de edifício (3 bits)
KIND = {
    **dict.fromkeys(("apartments", "residential", "house", "detached", "terrace", "semi", "semidetached_house",
                     "dormitory", "dwelling_house", "bungalow", "allotment_house", "presbytery"), 1),
    **dict.fromkeys(("commercial", "office", "retail", "supermarket", "hotel"), 2),
    **dict.fromkeys(("industrial", "warehouse", "factory", "manufacture", "hangar", "storage_tank", "silo",
                     "service", "transportation", "train_station", "parking", "digester", "military"), 3),
    **dict.fromkeys(("church", "cathedral", "chapel", "monastery", "religious", "mosque", "synagogue",
                     "temple", "shrine"), 4),
    **dict.fromkeys(("civic", "public", "government", "school", "university", "college", "hospital", "library",
                     "kindergarten", "fire_station", "post_office", "sports_hall", "sports_centre", "stadium",
                     "grandstand", "pavilion"), 5),
    **dict.fromkeys(("shed", "garage", "garages", "kiosk", "hut", "toilets", "carport", "roof", "greenhouse",
                     "glasshouse", "outbuilding", "cabin", "guardhouse", "transformer_tower", "beach_hut",
                     "boathouse"), 6),
}
SKIP_CLASS = {"bridge_structure"}
ROOF = {**dict.fromkeys(("flat",), 1),
        **dict.fromkeys(("gabled", "hipped", "half_hipped", "pyramidal", "gambrel", "mansard", "saltbox",
                         "side_hipped", "skillion"), 2),
        **dict.fromkeys(("dome", "onion", "round", "spherical"), 3)}

# uso do solo → classe da grelha (os nomes estão em cidade.GROUND); a ordem de PAINT é a de pintura
G = {name: i for i, name in enumerate(GROUND)}
LAND_CLASS = {
    **dict.fromkeys(("grass", "park", "garden", "village_green", "recreation_ground", "golf_course", "fairway",
                     "green", "meadow", "grassland", "dog_park", "playground", "camp_site", "zoo"), "relva"),
    **dict.fromkeys(("wood", "forest", "tree"), "mata"),
    **dict.fromkeys(("pitch", "track", "stadium", "sports_centre", "tee", "running_track"), "campo"),
    **dict.fromkeys(("pedestrian", "plaza", "square", "marketplace", "footway"), "calcada"),
    **dict.fromkeys(("beach", "sand", "dune", "shingle", "bunker"), "areia"),
    **dict.fromkeys(("scrub", "heath", "shrub", "shrubbery", "farmland", "orchard", "vineyard", "allotments",
                     "farmyard", "plant_nursery", "greenhouse_horticulture", "wetland"), "mato"),
    **dict.fromkeys(("railway",), "ferrovia"),
    **dict.fromkeys(("cemetery", "grave_yard"), "cemiterio"),
    **dict.fromkeys(("flowerbed",), "canteiro"),
    **dict.fromkeys(("construction", "brownfield", "landfill", "bare_rock", "quarry", "dirt", "earth",
                     "greenfield"), "terra"),
    **dict.fromkeys(("parking", "parking_space"), "parque"),
}
SUBTYPE = {"grass": "relva", "park": "relva", "golf": "relva", "forest": "mata", "tree": "mata", "shrub": "mato",
           "sand": "areia", "cemetery": "cemiterio", "agriculture": "mato", "horticulture": "mato",
           "construction": "terra", "rock": "terra"}
WATER_SKIP = {"fairway", "shoal", "waterfall", "spring", "ocean", "sea", "bay", "strait", "river", "stream", "canal", "drain", "ditch", "estuary", "tidal_channel"}
PAINT = ("mato", "relva", "cemiterio", "mata", "terra", "campo", "parque", "calcada", "ferrovia", "areia",
         "canteiro", "agua")


# ------------------------------------------------------------------ WKB (sem dependências)
def wkb(b: bytes):
    """(tipo, coordenadas) de uma geometria WKB: 1 ponto, 2 linha, 3 polígono (lista de anéis)."""
    def rd(o):
        le = b[o] == 1
        e = "<" if le else ">"
        t = struct.unpack_from(e + "I", b, o + 1)[0] % 1000
        o += 5

        def pts(o):
            n = struct.unpack_from(e + "I", b, o)[0]
            v = struct.unpack_from(e + "%dd" % (2 * n), b, o + 4)
            return [(v[2 * k], v[2 * k + 1]) for k in range(n)], o + 4 + 16 * n
        if t == 1:
            x, y = struct.unpack_from(e + "2d", b, o)
            return [(1, (x, y))], o + 16
        if t == 2:
            p, o = pts(o)
            return [(2, p)], o
        if t == 3:
            n = struct.unpack_from(e + "I", b, o)[0]
            o += 4
            rings = []
            for _ in range(n):
                p, o = pts(o)
                rings.append(p)
            return [(3, rings)], o
        if t in (4, 5, 6, 7):
            n = struct.unpack_from(e + "I", b, o)[0]
            o += 4
            out = []
            for _ in range(n):
                g, o = rd(o)
                out += g
            return out, o
        raise ValueError(f"WKB tipo {t}")
    return rd(0)[0]


COSLAT = math.cos(math.radians(PROJ.lat0))


def xy(lon: float, lat: float) -> tuple[float, float]:
    return (math.radians(lon - PROJ.lon0) * EARTH_R * COSLAT, math.radians(lat - PROJ.lat0) * EARTH_R)


def simplify(p: list, tol: float) -> list:
    """Douglas–Peucker num anel aberto (sem o ponto repetido no fim)."""
    if len(p) < 4:
        return p
    keep = [False] * len(p)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        a, z = stack.pop()
        (x1, y1), (x2, y2) = p[a], p[z]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        best, k = -1.0, -1
        for i in range(a + 1, z):
            x, y = p[i]
            d = abs(dy * (x - x1) - dx * (y - y1)) / L if L > 1e-9 else math.hypot(x - x1, y - y1)
            if d > best:
                best, k = d, i
        if best > tol:
            keep[k] = True
            stack += [(a, k), (k, z)]
    return [q for q, f in zip(p, keep) if f]


def ring_xy(r: list, tol: float = SIMPLIFY_M) -> list:
    p = [xy(lon, lat) for lon, lat in r]
    if len(p) > 1 and p[0] == p[-1]:
        p = p[:-1]
    # o ponto mais afastado do primeiro também fica: o anel fecha bem
    if len(p) >= 4:
        far = max(range(len(p)), key=lambda i: (p[i][0] - p[0][0]) ** 2 + (p[i][1] - p[0][1]) ** 2)
        p = simplify(p[:far + 1], tol)[:-1] + simplify(p[far:] + [p[0]], tol)[:-1]
    return p


def area(p: list) -> float:
    return 0.5 * sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(p, p[1:] + p[:1]))


def hash01(s: str) -> float:
    return (zlib.crc32(s.encode()) & 0xFFFF) / 0xFFFF


# ------------------------------------------------------------------ entradas
def ensure_inputs() -> None:
    import overture
    RAW.mkdir(parents=True, exist_ok=True)
    rel = None
    for kind, (theme, cols) in INPUTS.items():
        p = RAW / f"{kind}.parquet"
        if p.exists():
            continue
        rel = rel or overture.latest_release()
        print(f"→ Overture {rel}: {theme}/{kind}")
        pq.write_table(overture.read_bbox(rel, theme, kind, BOX, cols), p)


# ------------------------------------------------------------------ edifícios
def landmark_zones() -> list[tuple[float, float, float]]:
    out = []
    for m in LANDMARKS:
        if m.get("clear_m"):
            x, y = xy(m["lon"], m["lat"])
            out.append((x, y, m["clear_m"]))
    return out


def buildings(x0: float, y0: float, ncx: int, ncy: int):
    t = pq.read_table(RAW / "building.parquet").to_pylist()
    zones = landmark_zones()
    raw = []
    for r in t:
        if r.get("is_underground") or (r.get("class") in SKIP_CLASS) or (r.get("min_height") or 0) > 3:
            continue
        for kind, geom in wkb(r["geometry"]):
            if kind != 3:
                continue
            rings = [ring_xy(g) for g in geom]
            outer = rings[0]
            if len(outer) < 3:
                continue
            a = area(outer)
            if abs(a) < 6:
                continue
            if a < 0:
                outer = outer[::-1]
            holes = []
            for h in rings[1:]:
                ah = area(h)
                if len(h) >= 3 and abs(ah) >= 10:
                    holes.append(h if ah < 0 else h[::-1])
            cx = sum(p[0] for p in outer) / len(outer)
            cy = sum(p[1] for p in outer) / len(outer)
            if any((cx - zx) ** 2 + (cy - zy) ** 2 < zr * zr for zx, zy, zr in zones):
                continue
            raw.append((r, outer, holes, abs(a), cx, cy))
    # densidade: edifícios por célula (para estimar os pisos que faltam)
    dens: dict[tuple[int, int], int] = {}
    for *_, cx, cy in raw:
        c = (int((cx - x0) // CELL_M), int((cy - y0) // CELL_M))
        dens[c] = dens.get(c, 0) + 1
    cells: dict[int, list[int]] = {}
    stats = {"altura": 0, "pisos": 0, "estimada": 0}
    for r, outer, holes, a, cx, cy in raw:
        ci, cj = int((cx - x0) // CELL_M), int((cy - y0) // CELL_M)
        if not (0 <= ci < ncx and 0 <= cj < ncy):
            continue
        kind = KIND.get(r.get("class") or "", 0)
        est = 0
        if r.get("height") and r["height"] > 1:
            h = r["height"]
            stats["altura"] += 1
        elif r.get("num_floors") and r["num_floors"] > 0:
            h = r["num_floors"] * 3.2 + 1.0
            stats["pisos"] += 1
        else:
            est = 1
            stats["estimada"] += 1
            u = hash01(r["id"])
            d = dens.get((ci, cj), 0)
            if kind == 6 or a < 25:
                h = 3.0 + u
            elif kind == 3:
                h = 7 + 5 * u
            elif kind == 4:
                h = 12 + 8 * u
            elif d >= 40:                          # tecido denso: 3 a 6 pisos
                h = (3 + int(u * 4)) * 3.2 + 1.0
            elif d >= 15:
                h = (2 + int(u * 3)) * 3.2 + 1.0
            else:
                h = (1 + int(u * 2)) * 3.2 + 1.0
        h = max(2.5, min(h, 300.0))
        roof = ROOF.get(r.get("roof_shape") or "", 0)
        flags = kind | roof << 3 | est << 5
        rec = [round(h * 10), flags, 1 + len(holes), len(outer)] + [len(q) for q in holes]
        for ring in [outer] + holes:
            for x, y in ring:
                rec += [round(x * 10), round(y * 10)]
        cells.setdefault(cj * ncx + ci, []).extend(rec)
    print(f"  edifícios: {sum(stats.values())} (altura {stats['altura']}, pisos {stats['pisos']}, "
          f"estimada {stats['estimada']})")
    return cells, sum(stats.values())


# ------------------------------------------------------------------ uso do solo
def fill(grid: np.ndarray, rings: list, val: int, gx0: float, gy0: float) -> None:
    """Pinta (par–ímpar) as células cujo centro cai dentro dos anéis."""
    ny, nx = grid.shape
    segs = []
    for r in rings:
        a = np.array(r, dtype=float)
        a[:, 0] = (a[:, 0] - gx0) / GROUND_M
        a[:, 1] = (a[:, 1] - gy0) / GROUND_M
        b = np.roll(a, -1, axis=0)
        segs.append(np.hstack([a, b]))
    s = np.vstack(segs)
    x1, y1, x2, y2 = s[:, 0], s[:, 1], s[:, 2], s[:, 3]
    j0 = max(0, int(math.floor(min(y1.min(), y2.min()))))
    j1 = min(ny - 1, int(math.ceil(max(y1.max(), y2.max()))))
    for j in range(j0, j1 + 1):
        yc = j + 0.5
        m = (y1 <= yc) != (y2 <= yc)
        if not m.any():
            continue
        xs = np.sort(x1[m] + (yc - y1[m]) * (x2[m] - x1[m]) / (y2[m] - y1[m]))
        for a, b in zip(xs[0::2], xs[1::2]):
            i0, i1 = max(0, int(math.ceil(a - 0.5))), min(nx - 1, int(math.floor(b - 0.5)))
            if i1 >= i0:
                grid[j, i0:i1 + 1] = val


def ground(gx0: float, gy0: float, gnx: int, gny: int) -> np.ndarray:
    polys: dict[str, list] = {k: [] for k in PAINT}
    for name in ("land_use", "land"):
        for r in pq.read_table(RAW / f"{name}.parquet").to_pylist():
            cls = LAND_CLASS.get(r.get("class") or "") or SUBTYPE.get(r.get("subtype") or "")
            if not cls:
                continue
            for kind, geom in wkb(r["geometry"]):
                if kind == 3:
                    polys[cls].append(geom)
    for r in pq.read_table(RAW / "water.parquet").to_pylist():
        if (r.get("class") or "") in WATER_SKIP or (r.get("subtype") or "") in ("ocean", "river"):
            continue
        for kind, geom in wkb(r["geometry"]):
            if kind == 3:
                polys["agua"].append(geom)
    grid = np.zeros((gny, gnx), dtype=np.uint8)
    for cls in PAINT:
        for geom in polys[cls]:
            fill(grid, [ring_xy(g, 1.0) for g in geom if len(g) >= 4], G[cls], gx0, gy0)
    counts = np.bincount(grid.ravel(), minlength=len(GROUND))
    print("  solo: " + ", ".join(f"{GROUND[i]} {c * GROUND_M ** 2 / 1e6:.2f} km²"
                                 for i, c in enumerate(counts) if i and c))
    return grid


# ------------------------------------------------------------------ árvores
def trees(x0: float, y0: float, ncx: int, ncy: int):
    cells: dict[int, list[int]] = {}
    n = 0

    def add(x, y, k):
        nonlocal n
        ci, cj = int((x - x0) // CELL_M), int((y - y0) // CELL_M)
        if 0 <= ci < ncx and 0 <= cj < ncy:
            cells.setdefault(cj * ncx + ci, []).extend((round(x * 10), round(y * 10), k))
            n += 1
    for r in pq.read_table(RAW / "land.parquet").to_pylist():
        c = r.get("class")
        if c not in ("tree", "tree_row"):
            continue
        for kind, geom in wkb(r["geometry"]):
            if kind == 1:
                add(*xy(*geom), 0)
            elif kind == 2:
                p = [xy(lon, lat) for lon, lat in geom]
                carry = TREE_ROW_M / 2
                for (ax, ay), (bx, by) in zip(p, p[1:]):
                    L = math.hypot(bx - ax, by - ay)
                    d = carry
                    while d < L:
                        add(ax + (bx - ax) * d / L, ay + (by - ay) * d / L, 1)
                        d += TREE_ROW_M
                    carry = d - L
    print(f"  árvores: {n}")
    return cells, n


# ------------------------------------------------------------------ escrita
def packed(cells: dict[int, list[int]], ncell: int) -> tuple[bytes, bytes]:
    index = np.zeros(ncell + 1, dtype="<u4")
    data = []
    off = 0
    for c in range(ncell):
        index[c] = off
        v = cells.get(c, ())
        data.extend(v)
        off += len(v)
    index[ncell] = off
    return index.tobytes(), np.array(data, dtype="<i4").tobytes()


def main() -> None:
    t0 = time.time()
    ensure_inputs()
    s, w, n, e = BOX
    x0, y0 = xy(w, s)
    x1, y1 = xy(e, n)
    x0, y0 = math.floor(x0 / CELL_M) * CELL_M, math.floor(y0 / CELL_M) * CELL_M
    ncx, ncy = int(math.ceil((x1 - x0) / CELL_M)), int(math.ceil((y1 - y0) / CELL_M))
    gnx, gny = int(round(ncx * CELL_M / GROUND_M)), int(round(ncy * CELL_M / GROUND_M))
    bcells, nb = buildings(x0, y0, ncx, ncy)
    tcells, nt = trees(x0, y0, ncx, ncy)
    grid = ground(x0, y0, gnx, gny)
    sections = {}
    blob = b""
    bi, bd = packed(bcells, ncx * ncy)
    ti, td = packed(tcells, ncx * ncy)
    for name, raw in (("b_index", bi), ("b", bd), ("t_index", ti), ("t", td), ("ground", grid.tobytes())):
        sections[name] = [len(blob), len(raw)]
        blob += raw
    header = {"x0": x0, "y0": y0, "cell": CELL_M, "nx": ncx, "ny": ncy, "ground_step": GROUND_M,
              "ground_nx": gnx, "ground_ny": gny, "ground_classes": list(GROUND), "buildings": nb, "trees": nt,
              "unit": "dm", "sections": sections, "attribution": ATTRIBUTION}
    head = json.dumps(header, ensure_ascii=False).encode("utf-8")
    with gzip.open(OUT, "wb", compresslevel=9) as f:
        f.write(struct.pack("<I", len(head)) + head + blob)
    print(f"{OUT.name}: {OUT.stat().st_size / 1e6:.1f} MB em {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
