"""Recintos no jogo 3D: velódromos, crits (cobertos e de rua) e pistas de atletismo.

Cada recinto é um circuito fechado (`Circuit`): uma linha de pontos (x, y, z) com
a inclinação lateral da pista (o *banking* dos velódromos). Não há cruzamentos:
o atleta dá voltas, e o jogo conta-as (última, melhor, média).

* **Velódromo (250 m)** — oval com retas e curvas a 42°; plano, coberto.
* **Pista de atletismo (200 m coberta, 400 m ao ar livre)** — oval normalizada; corre-se na pista 1.
* **Crit coberto (~900 m)** — circuito num pavilhão, com uma rampa a 1,5 % que sobe e desce em cada volta.
* **Crit de rua (1,6–2,2 km)** — um circuito fechado em ruas reais de Lisboa, à volta do sítio do recinto
  (a altimetria é a das ruas).

`VenueRide` é uma `Ride` sobre o circuito: a mesma física, FIT, TSS e treinos.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

from ..world import metro
from .ride import Ride

SHAPES = {                       # (raio das curvas, inclinação nas curvas, nas retas, largura) por tipo
    "velodromo": (22.0, 42.0, 12.0, 7.0),
    "pista_coberta": (17.2, 10.0, 0.0, 6.0),     # as cobertas de 200 m têm curvas inclinadas
    "pista_aberta": (36.5, 0.0, 0.0, 9.8),
}
KIND_LABEL = metro.VENUE_KINDS
CRIT_ROADS = {"primary", "secondary", "tertiary", "residential", "unclassified", "trunk", "living_street"}


@dataclass
class Circuit:
    id: str
    name: str
    kind: str
    sport: str
    indoor: bool
    pts: list[tuple[float, float, float]]          # fechado: o último liga ao primeiro
    bank: list[float]                              # graus, por ponto
    width: float
    streets: list[str] = field(default_factory=list)
    cum: list[float] = field(default_factory=list)

    def __post_init__(self):
        self.cum = [0.0]
        n = len(self.pts)
        for i in range(n):
            a, b = self.pts[i], self.pts[(i + 1) % n]
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))

    @property
    def lap_m(self) -> float:
        return self.cum[-1]

    def _seg(self, s: float) -> tuple[int, float]:
        s %= self.lap_m
        lo, hi = 0, len(self.pts) - 1
        while lo < hi:                                 # o último i com cum[i] <= s
            mid = (lo + hi + 1) // 2
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid - 1
        seg = self.cum[lo + 1] - self.cum[lo]
        return lo, 0.0 if seg <= 0 else (s - self.cum[lo]) / seg

    def at(self, s: float) -> tuple[float, float, float, float]:
        """(x, y, z, rumo) a `s` metros da meta."""
        i, t = self._seg(s)
        a, b = self.pts[i], self.pts[(i + 1) % len(self.pts)]
        head = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, head

    def bank_at(self, s: float) -> float:
        i, t = self._seg(s)
        return self.bank[i] + (self.bank[(i + 1) % len(self.bank)] - self.bank[i]) * t

    def grade(self, s: float, window_m: float = 40.0) -> float:
        """Declive (%) médio nos `window_m` à volta de `s`."""
        z1 = self.at(s + window_m / 2)[2]
        z0 = self.at(s - window_m / 2)[2]
        return (z1 - z0) / window_m * 100

    def view(self) -> dict:
        """O que o cliente desenha."""
        return {"id": self.id, "name": self.name, "kind": self.kind, "kind_name": KIND_LABEL.get(self.kind, self.kind),
                "sport": self.sport, "indoor": self.indoor, "width": self.width, "lap_m": round(self.lap_m, 1),
                "pts": [[round(x, 2), round(y, 2), round(z, 2), round(b, 1)] for (x, y, z), b in zip(self.pts, self.bank)],
                "streets": self.streets}


# ---------------------------------------------------------------- formas
def oval(cx: float, cy: float, z: float, lap_m: float, radius: float, bank_turn: float, bank_straight: float,
         step: float = 2.0, angle: float = 0.0) -> tuple[list, list]:
    """Oval de `lap_m` (duas retas + duas meias-voltas de raio `radius`), sentido anti-horário."""
    straight = max(10.0, (lap_m - 2 * math.pi * radius) / 2)
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    pts, bank = [], []
    ease = 12.0                                         # metros de transição da inclinação
    total = 2 * straight + 2 * math.pi * radius
    s = 0.0
    while s < total - 1e-6:
        # meta a meio da reta de baixo; percorre: reta de baixo (para este), curva, reta de cima, curva
        u = (s + straight / 2) % total
        if u < straight:
            lx, ly, into = -straight / 2 + u, -radius, min(u, straight - u)
            b = bank_straight + (bank_turn - bank_straight) * max(0.0, 1 - into / ease)
        elif u < straight + math.pi * radius:
            a = (u - straight) / radius - math.pi / 2
            lx, ly, b = straight / 2 + radius * math.cos(a), radius * math.sin(a), bank_turn
        elif u < 2 * straight + math.pi * radius:
            v = u - straight - math.pi * radius
            lx, ly, into = straight / 2 - v, radius, min(v, straight - v)
            b = bank_straight + (bank_turn - bank_straight) * max(0.0, 1 - into / ease)
        else:
            a = (u - 2 * straight - math.pi * radius) / radius + math.pi / 2
            lx, ly, b = -straight / 2 + radius * math.cos(a), radius * math.sin(a), bank_turn
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, z))
        bank.append(b)
        s += step
    return pts, bank


def hall_loop(cx: float, cy: float, z: float, lap_m: float, step: float = 2.0) -> tuple[list, list]:
    """Crit coberto: um retângulo de cantos redondos, com uma chicane, e uma rampa de 1,5 % por volta."""
    r = 14.0
    w = (lap_m - 2 * math.pi * r) / 2 * 0.62             # as retas compridas
    h = (lap_m - 2 * math.pi * r) / 2 - w                # as curtas
    corners = [(w / 2, -h / 2, -90), (w / 2, h / 2, 0), (-w / 2, h / 2, 90), (-w / 2, -h / 2, 180)]
    pts: list[tuple[float, float]] = []
    for k, (qx, qy, a0) in enumerate(corners):
        # reta até ao canto e depois o quarto de círculo
        px, py = (-w / 2, -h / 2 - r) if k == 0 else pts[-1]
        ex, ey = qx + r * math.cos(math.radians(a0)), qy + r * math.sin(math.radians(a0))
        n = max(1, int(math.hypot(ex - px, ey - py) / step))
        for i in range(1, n + 1):
            t = i / n
            x, y = px + (ex - px) * t, py + (ey - py) * t
            if k == 2:                                   # chicane na reta de cima
                y -= 5.0 * math.sin(math.pi * t) ** 2 * math.sin(2 * math.pi * t)
            pts.append((x, y))
        for i in range(1, 11):
            a = math.radians(a0 + 9 * i)
            pts.append((qx + r * math.cos(a), qy + r * math.sin(a)))
    pts = pts[:-1]
    total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1]))
    out, s = [], 0.0
    q = total / 4
    for i, (x, y) in enumerate(pts):
        # sobe 1,5 % no primeiro quarto, plano, desce no terceiro, plano
        if s < q:
            dz = s * 0.015
        elif s < 2 * q:
            dz = q * 0.015
        elif s < 3 * q:
            dz = (3 * q - s) * 0.015
        else:
            dz = 0.0
        out.append((cx + x, cy + y, z + dz))
        s += math.dist(pts[i], pts[(i + 1) % len(pts)])
    return out, [0.0] * len(out)


# ---------------------------------------------------------------- crit de rua
def _shortest(g, src: int, dst: int, sport: str, banned: set[int], near) -> list[tuple] | None:
    best, prev, heap = {src: 0.0}, {}, [(0.0, src)]
    while heap:
        d, j = heapq.heappop(heap)
        if j == dst:
            break
        if d > best.get(j, math.inf):
            continue
        for e, fwd in g.outgoing(j, sport):
            if e.id in banned or e.mode != "road":
                continue
            k = g.end_of(e, fwd)
            if not near(k):
                continue
            nd = d + e.length * (1.0 if e.highway in CRIT_ROADS else 4.0)     # crits em ruas a sério
            if nd < best.get(k, math.inf):
                best[k], prev[k] = nd, (j, e, fwd)
                heapq.heappush(heap, (nd, k))
    if dst not in best:
        return None
    out, j = [], dst
    while j != src:
        pj, e, fwd = prev[j]
        out.append((e, fwd))
        j = pj
    return out[::-1]


def street_loop(world, cx: float, cy: float, lap_m: float) -> list[tuple] | None:
    """Um circuito fechado em ruas reais perto de (cx, cy), com ~`lap_m`: ida a um ponto e volta por outras ruas."""
    g = world.g
    good = lambda jid: sum(1 for e, _ in g.outgoing(jid, "bike") if e.highway in CRIT_ROADS) >= 2
    starts = sorted((j for j in g.junctions.values() if math.hypot(j.x - cx, j.y - cy) <= 400 and good(j.id)),
                    key=lambda j: math.hypot(j.x - cx, j.y - cy))[:3]
    best, best_score = None, math.inf
    for st in starts:
        loop, score = _loop_from(g, st, lap_m, good)
        if loop is not None and score < best_score:
            best, best_score = loop, score
    return best


def _loop_from(g, st, lap_m: float, good):
    start, sx, sy = st.id, st.x, st.y
    reach = lap_m * 0.6
    near = lambda j: math.hypot(g.junctions[j].x - sx, g.junctions[j].y - sy) <= reach
    lo, hi = lap_m / 7, lap_m / 2.6
    cands = [j for j in g.junctions.values() if lo <= math.hypot(j.x - sx, j.y - sy) <= hi and good(j.id)]
    cands.sort(key=lambda j: (round(math.atan2(j.y - sy, j.x - sx), 1), j.id))
    best, best_score = None, math.inf
    for w in cands[:: max(1, len(cands) // 40)]:
        out = _shortest(g, start, w.id, "bike", set(), near)
        if not out:
            continue
        back = _shortest(g, w.id, start, "bike", {e.id for e, _ in out}, near)
        if not back:
            continue
        loop = out + back
        length = sum(e.length for e, _ in loop)
        visits = [start] + [g.end_of(e, f) for e, f in loop]
        repeats = len(visits) - len(set(visits)) - 1          # voltar a passar no mesmo cruzamento
        small = sum(e.length for e, _ in loop if e.highway not in CRIT_ROADS) / length
        score = abs(length - lap_m) / lap_m + 0.15 * max(0, repeats) + 0.002 * len(loop) + small
        if score < best_score:
            best, best_score = loop, score
    return best, best_score


def loop_circuit(world, cid: str, name: str, sport: str, loop: list[tuple]) -> Circuit:
    """Um crit de rua a partir de um circuito de ruas reais (`street_loop`)."""
    pts: list[tuple[float, float, float]] = []
    names: list[str] = []
    for e, fwd in loop:
        seq = list(zip(e.points, world.heights(e)))
        if not fwd:
            seq.reverse()
        for (x, y), h in seq[:-1]:
            if not pts or math.hypot(x - pts[-1][0], y - pts[-1][1]) > 0.5:
                pts.append((x, y, h))
        if e.name and (not names or names[-1] != e.name) and e.name not in names:
            names.append(e.name)
    return Circuit(cid, name, "crit_rua", sport, False, pts, [0.0] * len(pts), 8.0, names)


def circuit_for(world, v: metro.VenueDef) -> Circuit:
    proj = world.g.projection
    cx, cy = proj.to_xy(*v.where)
    z = round(world.terrain.height(cx, cy), 1)
    if v.kind == "crit_rua":
        loop = street_loop(world, cx, cy, v.lap_m)
        if loop is None:
            raise ValueError(f"não encontrei ruas fechadas para {v.name}")
        return loop_circuit(world, v.id, v.name, v.sport, loop)
    if v.kind == "crit_coberto":
        pts, bank = hall_loop(cx, cy, z, v.lap_m)
        return Circuit(v.id, v.name, v.kind, v.sport, v.indoor, pts, bank, 8.0)
    radius, bt, bs, width = SHAPES[v.kind]
    pts, bank = oval(cx, cy, z, v.lap_m, radius, bt, bs, step=1.0 if v.lap_m <= 250 else 2.0)
    return Circuit(v.id, v.name, v.kind, v.sport, v.indoor, pts, bank, width)


# ---------------------------------------------------------------- andar no circuito
@dataclass
class LoopNav:
    """O "navegador" de um circuito: só para a frente, sem cruzamentos."""
    circuit: Circuit
    s: float = 0.0
    travelled_m: float = 0.0
    laps: int = 0
    log: list[str] = field(default_factory=list)
    route: list = field(default_factory=list)
    pending: str | None = None
    access: object | None = None

    @property
    def remaining_on_edge(self) -> float:
        return self.circuit.lap_m - self.s

    def grade(self, window_m: float = 40.0) -> float:
        return self.circuit.grade(self.s, window_m)

    def advance(self, metres: float) -> list[str]:
        self.s += metres
        self.travelled_m += metres
        while self.s >= self.circuit.lap_m:
            self.s -= self.circuit.lap_m
            self.laps += 1
            self.log.append(f"volta:{self.laps}")
        return []


@dataclass
class VenueRide(Ride):
    circuit: Circuit | None = None
    lap_times: list[float] = field(default_factory=list)
    _lap_start: float = 0.0

    @classmethod
    def at_venue(cls, world, circuit: Circuit, weight_kg: float, ftp_w: float, difficulty: float = 0.5,
                 wall: float | None = None, sport: str = "bike", run_threshold_mps: float = 3.33,
                 row_ftp_w: float = 200.0) -> "VenueRide":
        import time as _t
        r = cls(world, LoopNav(circuit), weight_kg, ftp_w, difficulty, sport=sport, run_threshold_mps=run_threshold_mps,
                row_ftp_w=row_ftp_w, start_wall=wall if wall is not None else _t.time(), circuit=circuit)
        r._street = circuit.name
        r.say(f"{circuit.name} · {KIND_LABEL.get(circuit.kind, circuit.kind)} · volta de {circuit.lap_m:.0f} m")
        return r

    def turn(self, arrow: str) -> None:
        self.say("Circuito fechado: aqui não há cruzamentos — é dar voltas")

    def go_to(self, junction, name: str = "") -> None:
        if junction is not None:
            self.say("No recinto não há GPS: termina a sessão para sair para a cidade")

    def step(self, dt, power_w, *args, **kw) -> None:
        n = len(self.nav.log)
        super().step(dt, power_w, *args, **kw)
        for msg in self.nav.log[n:]:
            if msg.startswith("volta:"):
                lap = self.t - self._lap_start
                self._lap_start = self.t
                best = not self.lap_times or lap < min(self.lap_times)
                self.lap_times.append(lap)
                self.say(f"Volta {len(self.lap_times)} · {fmt_lap(lap)}" + (" · a melhor!" if best and len(self.lap_times) > 1 else ""))
        del self.nav.log[:-20]

    def position(self):
        return self.circuit.at(self.nav.s)

    def options(self) -> list[dict]:
        return []

    def zone_name(self) -> str:
        x, y, _, _ = self.position()
        return metro.zone_of(*self.world.g.projection.to_latlon(x, y))

    def ahead_profile(self, metres: float = 2000.0) -> list[list[float]]:
        """Uma volta (ou 2 km) daqui para a frente."""
        metres = min(metres, max(self.circuit.lap_m, 200.0))
        return [[round(d), round(self.circuit.at(self.nav.s + d)[2], 1)] for d in range(0, int(metres) + 1, 10)]

    def route_points(self, limit_m: float = 3000.0) -> list:
        return []

    def path_around(self, back: float = 25.0, ahead: float = 45.0) -> tuple[list, float]:
        return [], 0.0                          # nos recintos não há esquinas de casas

    def state(self) -> dict:
        out = super().state()
        out["venue"] = self.venue_state()
        out["to_junction_m"] = out["venue"]["to_line_m"]
        return out

    def venue_state(self) -> dict:
        laps = self.lap_times
        return {"id": self.circuit.id, "name": self.circuit.name, "kind": self.circuit.kind,
                "kind_name": KIND_LABEL.get(self.circuit.kind, self.circuit.kind), "indoor": self.circuit.indoor,
                "lap_m": round(self.circuit.lap_m), "laps": len(laps), "lap_now_s": round(self.t - self._lap_start, 1),
                "last_s": round(laps[-1], 1) if laps else None, "best_s": round(min(laps), 1) if laps else None,
                "to_line_m": round(self.nav.remaining_on_edge), "bank": round(self.circuit.bank_at(self.nav.s), 1)}


def fmt_lap(s: float) -> str:
    m, r = divmod(s, 60)
    return f"{int(m)}:{r:04.1f}" if m else f"{r:.1f} s"
