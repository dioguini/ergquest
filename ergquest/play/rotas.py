"""Rotas próprias a partir de um .gpx: o traçado do atleta posto em cima do mapa do jogo.

1. **Ler** o .gpx (trilho `trk`, rota `rte` ou, à falta deles, os pontos `wpt`).
2. **Sobrepor** ao mapa: cada ponto do traçado (de 20 em 20 m) procura a rua mais
   perto onde se pode andar neste desporto. A mais de 50 m de qualquer rua, o ponto
   fica **fora do mapa**; perto de uma rua de uma zona ainda fechada (ou de uma
   ponte ou travessia bloqueada), fica **fechado**.
3. **Encaixar** nas ruas: as ruas que o traçado acompanha formam um corredor;
   entre pontos de passagem (de 250 em 250 m) segue-se o caminho mais curto que
   prefere o corredor. O resultado é uma sequência de ruas com sentido, como um
   segmento.
4. **Só se guarda** se tudo estiver no mapa disponível para o atleta: nenhuma rua
   fechada pelo nível e quase nada fora do mapa (o GPS do relógio tem ruído; até
   5 % do traçado pode fugir). Se não, diz-se onde e porquê.

As rotas guardam-se em `~/ErgQuest/rotas.json`, com o traçado original (para se
voltar a encaixar se o mapa mudar). Cada rota corre como um segmento: tempo,
recorde pessoal e fantasma.
"""
from __future__ import annotations

import heapq
import json
import math
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

from ..world import metro
from ..world.graph import _seg_dist
from .segments import Segment

MAX_BYTES = 20 * 1024 * 1024
MAX_POINTS = 200_000
STEP_M = 20.0                 # um ponto do traçado de 20 em 20 m
OFF_MAP_M = 50.0              # mais longe do que isto de qualquer rua: fora do mapa
CORRIDOR_M = 35.0             # as ruas a menos disto do traçado são as do corredor
# no rio o mapa tem poucas linhas (a faixa de cada zona), longe umas das outras: mais folga
ROW_TOL = {"off": 300.0, "corridor": 200.0, "near": 600.0}
ANCHOR_M = 250.0              # pontos de passagem
MAX_OFF_SHARE = 0.05          # até 5 % fora do mapa (ruído do GPS, um atalho por um parque)
MIN_M = 300.0
MAX_M = 200_000.0
CELL_M = 400.0                # a grelha do mundo (World._cells)


# ------------------------------------------------------------------ ler o .gpx
def parse_gpx(data: bytes | str) -> tuple[str, list[tuple[float, float]]]:
    """(nome, [(lat, lon)]) de um .gpx. Erro com uma frase clara se não der."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("o ficheiro é grande demais (máximo 20 MB)")
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise ValueError("o ficheiro não parece um .gpx (tem declarações que não se aceitam)")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as err:
        raise ValueError(f"o ficheiro não é um .gpx válido ({err})") from None
    if _local(root.tag) != "gpx":
        raise ValueError("o ficheiro não é um .gpx")

    def points(tag: str) -> list[tuple[float, float]]:
        out = []
        for el in root.iter():
            if _local(el.tag) == tag:
                try:
                    lat, lon = float(el.get("lat")), float(el.get("lon"))
                except (TypeError, ValueError):
                    continue
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    out.append((lat, lon))
                if len(out) > MAX_POINTS:
                    raise ValueError("o traçado tem pontos a mais")
        return out

    pts = points("trkpt") or points("rtept") or points("wpt")
    if len(pts) < 2:
        raise ValueError("o .gpx não tem um trilho (precisa de pelo menos 2 pontos)")
    name = ""
    for el in root.iter():
        if _local(el.tag) == "name" and (el.text or "").strip():
            name = el.text.strip()
            break
    return name[:60], pts


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def to_gpx(name: str, latlon: list[tuple[float, float]]) -> str:
    """Um .gpx mínimo (para os testes e para exportar)."""
    esc = name.replace("&", "&amp;").replace("<", "&lt;")
    pts = "".join(f'<trkpt lat="{la:.6f}" lon="{lo:.6f}"/>' for la, lo in latlon)
    return (f'<?xml version="1.0" encoding="UTF-8"?><gpx version="1.1" creator="ErgQuest" '
            f'xmlns="http://www.topografix.com/GPX/1/1"><trk><name>{esc}</name><trkseg>{pts}</trkseg></trk></gpx>')


# ------------------------------------------------------------------ geometria
def _resample(pts: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    if not pts:
        return []
    out = [pts[0]]
    carry = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg == 0:
            continue
        d = step - carry
        while d <= seg:
            t = d / seg
            out.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
            d += step
        carry = seg - (d - step)
    if math.hypot(out[-1][0] - pts[-1][0], out[-1][1] - pts[-1][1]) > 1.0:
        out.append(pts[-1])
    return out


def _length(pts) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def _edge_dist(e, x: float, y: float) -> float:
    p = e.points
    return min(_seg_dist(x, y, a[0], a[1], b[0], b[1]) for a, b in zip(p, p[1:])) if len(p) > 1 else math.inf


def _cells(world) -> dict[tuple[int, int], list[int]]:
    """Índice das ruas por quadrícula, com as ruas compridas e retas (pontes, avenidas) em todas as
    quadrículas por onde passam (o do mundo só as tem onde estão os pontos)."""
    cells = world.__dict__.get("_rotas_cells")
    if cells is None:
        cells = {}
        for e in world.g.edges.values():
            seen = set()
            for x, y in _resample(e.points, CELL_M / 4):
                c = (int(x // CELL_M), int(y // CELL_M))
                if c not in seen:
                    seen.add(c)
                    cells.setdefault(c, []).append(e.id)
        world.__dict__["_rotas_cells"] = cells
    return cells


def _edges_near(world, x: float, y: float) -> set[int]:
    cells = _cells(world)
    ci, cj = int(x // CELL_M), int(y // CELL_M)
    ids: set[int] = set()
    for i in (ci - 1, ci, ci + 1):
        for j in (cj - 1, cj, cj + 1):
            ids.update(cells.get((i, j), ()))
    return ids


def _usable(e, sport: str) -> bool:
    return e.allows(sport, True) or e.allows(sport, False)


# ------------------------------------------------------------------ encaixar no mapa
def match(world, sport: str, latlon: list[tuple[float, float]], access) -> dict:
    """Sobrepõe o traçado ao mapa do nível e encaixa-o nas ruas.

    Devolve {"ok", "problems", "path", "length_m", "ascent_m", "gpx_m", "trace", "shares", ...}.
    `trace`: [[x, y, estado]] com estado "aberta" | "fechada" | "fora"."""
    g = world.g
    proj = g.projection
    raw = [proj.to_xy(la, lo) for la, lo in latlon]
    gpx_m = _length(raw)
    problems: list[str] = []
    if gpx_m < MIN_M:
        return _fail(f"o traçado é curto demais ({gpx_m:.0f} m; mínimo {MIN_M:.0f} m)", gpx_m)
    if gpx_m > MAX_M:
        return _fail(f"o traçado é longo demais ({gpx_m / 1000:.0f} km; máximo {MAX_M / 1000:.0f} km)", gpx_m)
    s, w, n, e_ = metro.BOX
    inside = sum(1 for la, lo in latlon if s <= la <= n and w <= lo <= e_)
    if inside < len(latlon) * 0.5:
        return _fail("o traçado não é na Área Metropolitana de Lisboa (o mapa do jogo)", gpx_m)
    samples = _resample(raw, STEP_M)
    row = sport == "row"
    off_m = ROW_TOL["off"] if row else OFF_MAP_M
    corr_m = ROW_TOL["corridor"] if row else CORRIDOR_M
    near_m = ROW_TOL["near"] if row else 80.0

    # 1. cada ponto: a rua mais perto (neste desporto) e o estado
    near_cache: dict[tuple[int, int], set[int]] = {}
    corridor: dict[int, float] = {}            # aresta → distância mínima ao traçado
    states: list[str] = []
    reasons: dict[str, float] = {}
    for x, y in samples:
        key = (int(x // CELL_M), int(y // CELL_M))
        ids = near_cache.get(key)
        if ids is None:
            ids = near_cache[key] = {i for i in _edges_near(world, x, y) if _usable(g.edges[i], sport)}
        dists = []
        for eid in ids:
            d = _edge_dist(g.edges[eid], x, y)
            dists.append((d, eid))
            if d <= corr_m and d < corridor.get(eid, math.inf):
                corridor[eid] = d
        best_d = min(dists)[0] if dists else math.inf
        if best_d > off_m:
            states.append("fora")
            continue
        # aberta se alguma das ruas aqui (a mais perto e as que estão quase tão perto) se pode usar
        close = [g.edges[eid] for d, eid in sorted(dists) if d <= max(best_d + 15.0, min(corr_m, off_m))]
        if any((e.allows(sport, True) and access.can_use(g, e, True)) or
               (e.allows(sport, False) and access.can_use(g, e, False)) for e in close):
            states.append("aberta")
        else:
            e = close[0]
            why = access.reason(g, e, True) or access.reason(g, e, False) or "zona fechada"
            reasons[why] = reasons.get(why, 0.0) + STEP_M
            states.append("fechada")
    n_pts = len(samples)
    off = states.count("fora") / n_pts
    closed = states.count("fechada") / n_pts
    trace = _thin([[round(x, 1), round(y, 1), st] for (x, y), st in zip(samples, states)])
    base = {"gpx_m": round(gpx_m), "trace": trace, "shares": {"aberta": round(1 - off - closed, 3),
                                                              "fechada": round(closed, 3), "fora": round(off, 3)}}
    for why, m in sorted(reasons.items(), key=lambda kv: -kv[1]):
        if m < 60.0:              # um ponto ou dois ao lado de uma ponte ou travessia: o caminho decide
            continue
        problems.append(f"passa por {why} ({m / 1000:.1f} km)".replace(".", ","))
    if off > MAX_OFF_SHARE:
        problems.append(f"{off * gpx_m / 1000:.1f} km do traçado não estão no mapa do jogo".replace(".", ",")
                        + (" (o remo é só no rio)" if sport == "row" else " (caminhos que o mapa não tem, ou fora das ruas)"))
    if problems:
        return {**base, "ok": False, "problems": problems, "path": [], "length_m": 0, "ascent_m": 0}

    # 2. o corredor: quanto de cada rua acompanha o traçado, e em que sentido (nas avenidas com duas
    #    faixas de sentido único, só a faixa do sentido do traçado conta)
    TG = max(50.0, corr_m + STEP_M)
    tgrid: dict[tuple[int, int], list[tuple[float, float, float, float]]] = {}
    for i, (x, y) in enumerate(samples):
        a_, b_ = samples[max(0, i - 2)], samples[min(n_pts - 1, i + 2)]
        hx, hy = b_[0] - a_[0], b_[1] - a_[1]
        hn = math.hypot(hx, hy) or 1.0
        tgrid.setdefault((int(x // TG), int(y // TG)), []).append((x, y, hx / hn, hy / hn, i))
    R2 = (corr_m + STEP_M / 2) ** 2

    def follows(x: float, y: float, dx: float, dy: float) -> bool:
        ci, cj = int(x // TG), int(y // TG)
        for i in (ci - 1, ci, ci + 1):
            for j in (cj - 1, cj, cj + 1):
                for px, py, hx, hy, _ in tgrid.get((i, j), ()):
                    if (px - x) ** 2 + (py - y) ** 2 <= R2 and hx * dx + hy * dy > 0.3:
                        return True
        return False

    def turns_at(x: float, y: float) -> bool:
        """O traçado dá meia-volta aqui (dois pontos próximos no tempo, em sentidos opostos)?"""
        ci, cj = int(x // TG), int(y // TG)
        near = [p for i in (ci - 1, ci, ci + 1) for j in (cj - 1, cj, cj + 1) for p in tgrid.get((i, j), ())
                if (p[0] - x) ** 2 + (p[1] - y) ** 2 <= (corr_m + 10.0) ** 2]
        return any(abs(a[4] - b[4]) <= 12 and a[2] * b[2] + a[3] * b[3] < -0.3 for a in near for b in near)

    share: dict[tuple[int, bool], float] = {}
    for eid in corridor:
        e = g.edges[eid]
        pts = _resample(e.points, 15.0)
        if len(pts) < 2:
            continue
        for fwd in (True, False):
            if not e.allows(sport, fwd):
                continue
            hit = 0
            for k, (x, y) in enumerate(pts):
                a_, b_ = pts[max(0, k - 1)], pts[min(len(pts) - 1, k + 1)]
                dx, dy = b_[0] - a_[0], b_[1] - a_[1]
                dn = math.hypot(dx, dy) or 1.0
                s_ = 1.0 if fwd else -1.0
                hit += follows(x, y, s_ * dx / dn, s_ * dy / dn)
            share[(eid, fwd)] = hit / len(pts)

    # 3. pontos de passagem e caminho entre eles
    net = g.main_network(sport)
    good = [(g.edges[eid], fwd) for (eid, fwd), f in share.items() if f >= 0.5]

    ends: dict[int, None] = {}
    for e, fwd in good:
        for jid in (e.a, e.b):
            if jid in net:
                ends[jid] = None
    jgrid: dict[tuple[int, int], list[int]] = {}
    for jid in ends:
        j = g.junctions[jid]
        jgrid.setdefault((int(j.x // near_m), int(j.y // near_m)), []).append(jid)

    def candidates(x: float, y: float) -> list[tuple[int, float]]:
        ci, cj = int(x // near_m), int(y // near_m)
        out = []
        for i in (ci - 1, ci, ci + 1):
            for j in (cj - 1, cj, cj + 1):
                for jid in jgrid.get((i, j), ()):
                    jj = g.junctions[jid]
                    d = math.hypot(jj.x - x, jj.y - y)
                    if d <= near_m:
                        out.append((jid, d))
        return out

    every = max(1, int(ANCHOR_M / STEP_M))
    idx = list(range(0, n_pts, every))
    if idx[-1] != n_pts - 1:
        idx.append(n_pts - 1)
    first = candidates(*samples[0])
    if not first:
        return {**base, "ok": False, "path": [], "length_m": 0, "ascent_m": 0,
                "problems": ["o início do traçado não fica numa rua do mapa"]}
    cur = min(first, key=lambda c: c[1])[0]
    path: list[tuple[int, bool]] = []
    last_i = 0
    for k, i in enumerate(idx[1:], 1):
        cands = candidates(*samples[i])
        if not cands:
            if k == len(idx) - 1:
                return {**base, "ok": False, "path": [], "length_m": 0, "ascent_m": 0,
                        "problems": ["o fim do traçado não fica numa rua do mapa"]}
            continue
        # o ponto de passagem é o que se alcança melhor a partir do anterior (assim não se salta
        # entre a avenida e a ciclovia ao lado dela)
        reach = _corridor_costs(g, cur, {c for c, _ in cands}, sport, share, access, (i - last_i) * STEP_M * 3)
        scored = [(reach[c][0] + 4.0 * d, c) for c, d in cands if c in reach]
        if not scored:
            if k == len(idx) - 1:
                return {**base, "ok": False, "path": [], "length_m": 0, "ascent_m": 0,
                        "problems": ["não há caminho pelas ruas abertas até ao fim do traçado "
                                     "(sentidos proibidos, ou uma zona fechada pelo meio)"]}
            continue
        cost, nxt = min(scored)
        if cost > 1.4 * (i - last_i) * STEP_M + 200.0 and k < len(idx) - 1:
            continue          # só se lá chega às voltas (uma rua comprida sem cruzamento perto): fica para o seguinte
        last_i = i
        if nxt != cur:
            path += _unwind(reach, cur, nxt)
            cur = nxt
    path = _drop_spurs(g, path, turns_at)
    if not path:
        return {**base, "ok": False, "path": [], "length_m": 0, "ascent_m": 0,
                "problems": ["o traçado não chega a sair do sítio"]}
    length, ascent = _measure(g, path)
    on = sum(g.edges[eid].length for eid, fwd in path if share.get((eid, fwd), 0) >= 0.5) / length if length else 0.0
    if on < 0.8 or length > gpx_m * 1.35 + 300:
        problems.append("as ruas do mapa não acompanham o traçado (o jogo teria de dar voltas que o .gpx não dá)")
    out = {**base, "ok": not problems, "problems": problems, "path": [[eid, fwd] for eid, fwd in path],
           "length_m": round(length), "ascent_m": round(ascent),
           "loop": g.end_of(g.edges[path[-1][0]], path[-1][1]) == g.end_of(g.edges[path[0][0]], not path[0][1])}
    return out


def _fail(msg: str, gpx_m: float) -> dict:
    return {"ok": False, "problems": [msg], "path": [], "length_m": 0, "ascent_m": 0, "gpx_m": round(gpx_m),
            "trace": [], "shares": {}}


def _thin(trace: list, limit: int = 1500) -> list:
    """No máximo `limit` pontos, mas sem perder as mudanças de estado."""
    if len(trace) <= limit:
        return trace
    step = math.ceil(len(trace) / limit)
    return [p for i, p in enumerate(trace)
            if i % step == 0 or i == len(trace) - 1 or p[2] != trace[i - 1][2]
            or (i + 1 < len(trace) and p[2] != trace[i + 1][2])]


def _corridor_costs(g, src: int, targets: set[int], sport: str, share: dict[tuple[int, bool], float], access,
                    reach_m: float) -> dict[int, tuple[float, int, int, bool]]:
    """Dijkstra a partir de `src` pelas ruas abertas, com as do corredor muito mais baratas (as outras
    custam 21 vezes o comprimento). Para quando chega a todos os `targets` ou passa do alcance.
    Devolve {interseção: (custo, anterior, aresta, sentido)}."""
    best: dict[int, tuple[float, int, int, bool]] = {src: (0.0, -1, -1, True)}
    left = set(targets) - {src}
    limit = 21.0 * (reach_m + 1500.0)
    heap = [(0.0, src)]
    done: set[int] = set()
    while heap and left:
        c, j = heapq.heappop(heap)
        if j in done:
            continue
        done.add(j)
        left.discard(j)
        if c > limit:
            break
        for e, fwd in g.outgoing(j, sport, access):
            k = g.end_of(e, fwd)
            f = share.get((e.id, fwd), 0.0)
            w = e.length * (1.0 if f >= 0.6 else 1.0 + 20.0 * (1.0 - f))
            if c + w < best.get(k, (math.inf,))[0]:
                best[k] = (c + w, j, e.id, fwd)
                heapq.heappush(heap, (c + w, k))
    return {j: v for j, v in best.items() if j in done}


def _unwind(reach: dict, src: int, dst: int) -> list[tuple[int, bool]]:
    path, j = [], dst
    while j != src:
        _, pj, eid, fwd = reach[j]
        path.append((eid, fwd))
        j = pj
    return path[::-1]


def _drop_spurs(g, path: list[tuple[int, bool]], turns_at) -> list[tuple[int, bool]]:
    """Tira os vai-e-volta que vêm do encaixe (entrar numa rua e voltar logo para trás), mas só quando o
    traçado não dá meia-volta nesse sítio (uma ida e volta a sério fica)."""
    out: list[tuple[int, bool]] = []
    for step in path:
        if out and out[-1][0] == step[0] and out[-1][1] != step[1]:
            turn = g.junctions[g.end_of(g.edges[out[-1][0]], out[-1][1])]
            if not turns_at(turn.x, turn.y):
                out.pop()
                continue
        out.append(step)
    return out


def _measure(g, path) -> tuple[float, float]:
    length = ascent = 0.0
    for eid, fwd in path:
        e = g.edges[eid]
        length += e.length
        ascent += e.ascent(fwd)
    return length, ascent


def as_segment(world, rid: str, name: str, sport: str, path: list) -> Segment:
    """A rota como um segmento (tempo, recorde e fantasma)."""
    g = world.g
    path = [(int(eid), bool(fwd)) for eid, fwd in path]
    cum, total, rise = [], 0.0, 0.0
    ascent = 0.0
    for eid, fwd in path:
        e = g.edges[eid]
        cum.append(total)
        for seg_len, gr in e.profile_dir(fwd):
            dz = seg_len * gr / 100
            rise += dz
            ascent += max(0.0, dz)
        total += e.length
    first, last = g.edges[path[0][0]], g.edges[path[-1][0]]
    return Segment(rid, name, sport, "rota", path, total, ascent, rise / total * 100 if total else 0.0,
                   g.end_of(first, not path[0][1]), g.end_of(last, path[-1][1]), cum)


def valid_path(g, path: list, sport: str) -> bool:
    """O caminho ainda existe neste mapa e é contínuo (o mapa pode ter mudado desde que se guardou)."""
    prev_end = None
    for eid, fwd in path:
        e = g.edges.get(int(eid))
        if e is None or not e.allows(sport, bool(fwd)):
            return False
        start = g.end_of(e, not fwd)
        if prev_end is not None and start != prev_end:
            return False
        prev_end = g.end_of(e, fwd)
    return bool(path)


def map_view(world, sport: str, access, trace: list, margin_m: float = 300.0, max_edges: int = 6000) -> dict:
    """As ruas à volta do traçado, com a cor da zona e se estão abertas: o mapa do nível por baixo da rota."""
    g = world.g
    cells: set[tuple[int, int]] = set()
    for x, y, *_ in trace:
        ci, cj = int(x // CELL_M), int(y // CELL_M)
        r = 1 if margin_m <= CELL_M else 2
        for i in range(ci - r, ci + r + 1):
            for j in range(cj - r, cj + r + 1):
                cells.add((i, j))
    ids: set[int] = set()
    index = _cells(world)
    for c in cells:
        ids.update(index.get(c, ()))
    roads = []
    for eid in sorted(ids):
        e = g.edges[eid]
        if not _usable(e, sport):
            continue
        open_ = (e.allows(sport, True) and access.can_use(g, e, True)) or \
                (e.allows(sport, False) and access.can_use(g, e, False))
        z = access._zone_at(g, e, True) or access._zone_at(g, e, False)
        zz = (metro.ZONE.get(z) or metro.ROW_ZONE.get(z)) if z else None
        pts = e.points if len(e.points) <= 6 else e.points[::max(1, len(e.points) // 6)] + [e.points[-1]]
        roads.append({"o": 1 if open_ else 0, "h": zz.hue if zz else 0,
                      "p": [[round(x), round(y)] for x, y in pts]})
        if len(roads) >= max_edges:
            break
    zones = {}
    for z in metro.ladder(sport):
        zones[z.id] = {"name": z.name, "level": z.level, "hue": z.hue, "open": z.id in access.zones}
    return {"roads": roads, "zones": zones}


# ------------------------------------------------------------------ guardar
class Routes:
    """`rotas.json`: as rotas do atleta."""

    def __init__(self, path: str | Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.items: list[dict] = list(d.get("routes", []))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"routes": self.items}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, rid: str) -> dict | None:
        return next((r for r in self.items if r["id"] == rid), None)

    def add(self, name: str, sport: str, res: dict, latlon: list[tuple[float, float]]) -> dict:
        plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
        base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:24] or "rota"
        rid, k = f"rota-{base}", 2
        while self.get(rid):
            rid, k = f"rota-{base}-{k}", k + 1
        keep = latlon[:: max(1, len(latlon) // 2000)]
        r = {"id": rid, "name": name, "sport": sport, "created": round(self.clock()), "path": res["path"],
             "length_m": res["length_m"], "ascent_m": res["ascent_m"], "gpx_m": res["gpx_m"],
             "loop": res.get("loop", False), "latlon": [[round(a, 6), round(b, 6)] for a, b in keep]}
        self.items.append(r)
        self.save()
        return r

    def remove(self, rid: str) -> None:
        self.items = [r for r in self.items if r["id"] != rid]
        self.save()

    def rename(self, rid: str, name: str) -> dict:
        r = self.get(rid)
        if r is None:
            raise ValueError("rota desconhecida")
        r["name"] = name.strip()[:60] or r["name"]
        self.save()
        return r
