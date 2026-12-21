"""Segmentos de Lisboa com recordes pessoais e fantasma, e voltas recorde nos recintos.

Um **segmento** é um troço fixo da cidade (a Avenida da Liberdade a subir, a
marginal até Belém, a rampa do Castelo…), traçado uma vez no mapa real como
uma sequência de ruas com sentido. Conta quando se entra pela interseção de
partida e se passa por todas as ruas pela ordem até à de chegada; sair do
traçado (ou fazer pausa) anula a tentativa.

O tempo de cada passagem guarda-se em ~/ErgQuest/segmentos.json, com a
potência e a FC médias e os W/kg. O melhor tempo guarda também o seu traçado
(tempo ↔ distância): é o **fantasma** que se vê na estrada e que dá a
diferença, segundo a segundo, para o recorde.

Nos **recintos** (velódromos, crits, pistas) o mesmo com cada volta: a melhor
volta de sempre fica guardada e corre ao teu lado como fantasma.

No modo teclado os tempos não contam para os recordes (o fantasma aparece na
mesma).
"""
from __future__ import annotations

import heapq
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..world import metro

# ------------------------------------------------------------------ os segmentos de Lisboa
# (id, nome, modalidade, tipo, pontos de passagem (lat, lon), ruas a preferir no traçado)
LIBERDADE = ((38.7157, -9.1415), (38.7200, -9.1453), (38.7232, -9.1477))
DEFS = (
    ("liberdade", "Avenida da Liberdade", "bike", "subida", LIBERDADE, ("Avenida da Liberdade",)),
    ("marginal-belem", "Marginal: Cais do Sodré → Belém", "bike", "plano",
     ((38.7063, -9.1460), (38.7066, -9.1525), (38.7036, -9.1680), (38.7004, -9.1783), (38.6961, -9.1993),
      (38.6937, -9.2155)), ("24 de Julho", "Avenida da Índia")),
    ("infante", "Sprint da Infante D. Henrique", "bike", "sprint",
     ((38.7092, -9.1305), (38.7130, -9.1232)), ("Avenida Infante Dom Henrique",)),
    ("graca", "Subida à Graça", "bike", "subida",
     ((38.7155, -9.1365), (38.7166, -9.1310)), ()),
    ("castelo", "Rampa do Castelo", "bike", "subida",
     ((38.7105, -9.1330), (38.7126, -9.1335)), ()),
    ("estrela", "Calçada da Estrela", "bike", "subida",
     ((38.7112, -9.1527), (38.7134, -9.1593)), ("Calçada da Estrela",)),
    ("liberdade-run", "Avenida da Liberdade (a correr)", "run", "subida", LIBERDADE, ("Avenida da Liberdade",)),
    ("ribeira-run", "Ribeira das Naus", "run", "plano",
     ((38.7066, -9.1417), (38.7076, -9.1331)), ("Ribeira das Naus",)),
    ("castelo-run", "Subida ao Castelo (a correr)", "run", "subida",
     ((38.7105, -9.1330), (38.7126, -9.1335)), ()),
    ("tejo-baixa", "Rio: Cais do Sodré → Terreiro do Paço", "row", "plano",
     ((38.7052, -9.1455), (38.7087, -9.1284)), ()),
    ("tejo-belem", "Rio: Alcântara → Belém", "row", "plano",
     ((38.6999, -9.1655), (38.6934, -9.2227)), ()),
)
KIND_NAMES = {"subida": "subida", "plano": "plano", "sprint": "sprint", "rota": "rota"}
NEAR_M = 400                      # a partir daqui avisa-se que há um segmento à frente
MAX_EFFORTS = 100
TRACE_EVERY_S = 1.0


@dataclass
class Segment:
    id: str
    name: str
    sport: str
    kind: str
    path: list[tuple[int, bool]]                  # (aresta, sentido)
    length: float
    ascent: float
    grade: float                                  # declive médio (%)
    start: int                                    # interseção de partida
    end: int
    cum: list[float] = field(default_factory=list)   # distância no início de cada aresta

    def view(self, world, access=None) -> dict:
        g = world.g
        pts = []
        for eid, fwd in self.path:
            e = g.edges[eid]
            p = e.points if fwd else e.points[::-1]
            pts += [[round(x, 1), round(y, 1)] for x, y in (p if not pts else p[1:])]
        step = max(1, len(pts) // 80)
        pts = pts[::step] + ([pts[-1]] if pts and (len(pts) - 1) % step else [])
        sx, sy, sz, sh = world.at(g.edges[self.path[0][0]], self.path[0][1], 0.0)
        last = g.edges[self.path[-1][0]]
        ex, ey, ez, eh = world.at(last, self.path[-1][1], last.length)
        lock = self.locked(world, access) if access is not None else None
        return {"id": self.id, "name": self.name, "sport": self.sport, "kind": self.kind,
                "kind_name": KIND_NAMES[self.kind], "length_m": round(self.length), "ascent_m": round(self.ascent),
                "grade": round(self.grade, 1), "pts": pts, "start": [round(sx, 1), round(sy, 1), round(sz, 1), round(sh, 1)],
                "end": [round(ex, 1), round(ey, 1), round(ez, 1), round(eh, 1)], "open": lock is None, "locked": lock}

    def locked(self, world, access) -> str | None:
        g = world.g
        for eid, fwd in self.path:
            e = g.edges[eid]
            if not access.can_use(g, e, fwd):
                return access.reason(g, e, fwd) or "zona fechada"
        return None

    def point_at(self, world, d: float) -> tuple[float, float, float, float]:
        d = max(0.0, min(d, self.length))
        i = max(0, min(len(self.path) - 1, _bisect(self.cum, d)))
        eid, fwd = self.path[i]
        return world.at(world.g.edges[eid], fwd, d - self.cum[i])


def _bisect(cum: list[float], d: float) -> int:
    lo, hi = 0, len(cum) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if cum[mid] <= d:
            lo = mid
        else:
            hi = mid - 1
    return lo


def _shortest(g, src: int, dst: int, sport: str, prefer: tuple[str, ...]) -> list[tuple[int, bool]] | None:
    """O caminho mais curto (as ruas preferidas custam menos: o traçado segue a avenida)."""
    best = {src: 0.0}
    prev: dict[int, tuple[int, int, bool]] = {}
    heap = [(0.0, src)]
    while heap:
        c, j = heapq.heappop(heap)
        if j == dst:
            break
        if c > best.get(j, math.inf):
            continue
        for e, fwd in g.outgoing(j, sport):
            k = g.end_of(e, fwd)
            w = e.length * (0.35 if prefer and e.name and any(p.lower() in e.name.lower() for p in prefer) else 1.0)
            if c + w < best.get(k, math.inf):
                best[k] = c + w
                prev[k] = (j, e.id, fwd)
                heapq.heappush(heap, (c + w, k))
    if dst not in best:
        return None
    path, j = [], dst
    while j != src:
        pj, eid, fwd = prev[j]
        path.append((eid, fwd))
        j = pj
    return path[::-1]


def build(world, defs=DEFS) -> dict[str, Segment]:
    """Traça os segmentos no mapa (uma vez por arranque: é rápido)."""
    g = world.g
    out: dict[str, Segment] = {}
    for sid, name, sport, kind, ways, prefer in defs:
        net = g.main_network(sport)
        if sport == "row":
            js = [g.nearest(*g.projection.to_xy(lat, lon), where=lambda j: j.id in net) for lat, lon in ways]
        else:
            js = [g.nearest(*g.projection.to_xy(lat, lon), sport=sport, where=lambda j: j.id in net) for lat, lon in ways]
        if any(j is None for j in js):
            continue
        path: list[tuple[int, bool]] = []
        ok = True
        for a, b in zip(js, js[1:]):
            if a.id == b.id:
                continue
            part = _shortest(g, a.id, b.id, sport, prefer)
            if part is None:
                ok = False
                break
            path += part
        while path and g.edges[path[0][0]].highway == "cais":         # no remo: só a faixa do rio (sem a doca)
            path.pop(0)
        while path and g.edges[path[-1][0]].highway == "cais":
            path.pop()
        if not ok or not path:
            continue
        cum, total, ascent, rise = [], 0.0, 0.0, 0.0
        for eid, fwd in path:
            e = g.edges[eid]
            cum.append(total)
            for seg_len, gr in e.profile_dir(fwd):
                dz = seg_len * gr / 100
                rise += dz
                ascent += max(0.0, dz)
            total += e.length
        first = g.edges[path[0][0]]
        out[sid] = Segment(sid, name, sport, kind, path, total, ascent, rise / total * 100 if total else 0.0,
                           g.end_of(first, not path[0][1]), g.end_of(g.edges[path[-1][0]], path[-1][1]), cum)
    return out


# ------------------------------------------------------------------ os recordes
class Records:
    """~/ErgQuest/segmentos.json: as passagens de cada segmento e as voltas de cada recinto."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = {"segments": {}, "venues": {}, "races": [], "rivals": {}}
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = {"segments": dict(d.get("segments") or {}), "venues": dict(d.get("venues") or {}),
                             "races": list(d.get("races") or []), "rivals": dict(d.get("rivals") or {})}
            except (OSError, ValueError):
                pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def _box(self, group: str, key: str) -> dict:
        return self.data[group].setdefault(key, {"efforts": [], "best": None})

    def best(self, group: str, key: str) -> dict | None:
        return (self.data[group].get(key) or {}).get("best")

    def add(self, group: str, key: str, effort: dict, trace: list) -> dict:
        """Junta uma passagem. Devolve {rank, pb, previous}."""
        box = self._box(group, key)
        prev = box["best"]["t"] if box["best"] else None
        box["efforts"].append(effort)
        box["efforts"] = sorted(box["efforts"], key=lambda e: e["t"])[:MAX_EFFORTS]
        rank = 1 + sum(1 for e in box["efforts"] if e["t"] < effort["t"])
        pb = prev is None or effort["t"] < prev
        if pb:
            box["best"] = {**effort, "trace": trace}
        self.save()
        return {"rank": rank, "pb": pb, "previous": prev, "count": len(box["efforts"])}

    def efforts(self, group: str, key: str) -> list[dict]:
        return list((self.data[group].get(key) or {}).get("efforts") or [])


def fmt_time(s: float) -> str:
    m, r = divmod(max(0.0, s), 60)
    return f"{int(m)}:{r:04.1f}" if m else f"{r:.1f} s"


def fmt_gap(s: float) -> str:
    return ("+" if s >= 0 else "−") + fmt_time(abs(s)).replace(".", ",")


def _t_at_d(trace: list, d: float) -> float | None:
    """Tempo do fantasma quando passou na distância `d` (o traçado é [[t, d], …], d a crescer)."""
    if not trace:
        return None
    if d <= trace[0][1]:
        return trace[0][0]
    for (t0, d0), (t1, d1) in zip(trace, trace[1:]):
        if d0 <= d <= d1:
            return t0 + (t1 - t0) * ((d - d0) / (d1 - d0) if d1 > d0 else 0.0)
    return trace[-1][0]


def _d_at_t(trace: list, t: float) -> float:
    if not trace:
        return 0.0
    if t <= trace[0][0]:
        return trace[0][1]
    for (t0, d0), (t1, d1) in zip(trace, trace[1:]):
        if t0 <= t <= t1:
            return d0 + (d1 - d0) * ((t - t0) / (t1 - t0) if t1 > t0 else 0.0)
    return trace[-1][1]


# ------------------------------------------------------------------ o rival de cada segmento
RIVAL_NAMES = ("Zé", "Lurdes", "Fausto", "Graça", "Albano", "Custódia", "Renato", "Fernanda", "Sérgio", "Odete",
               "Valter", "Glória")
RIVAL_TITLES = ("o rival da casa", "o habitué", "o dono do segmento", "a lenda do bairro")
RIVAL_START = 0.95        # o primeiro rival anda a 95 % do teu limiar, sempre igual
RIVAL_STEP = 0.97         # cada rival novo é 3 % mais rápido do que o teu melhor tempo


def _rival_shape(seg: Segment, g, mover) -> list:
    """[[t, d], …] a ritmo constante (o rival não acelera nem quebra: dosear é contigo)."""
    t = d = 0.0
    out = [[0.0, 0.0]]
    for eid, fwd in seg.path:
        for length, gr in g.edges[eid].profile_dir(fwd) or [(g.edges[eid].length, 0.0)]:
            v = max(mover.speed_at(RIVAL_START, 0.0 if seg.sport == "row" else gr), 0.5)
            t += length / v
            d += length
            out.append([t, d])
    step = max(1, len(out) // 120)
    return [[round(a, 2), round(b, 1)] for a, b in out[::step]] + ([[round(t, 2), round(d, 1)]] if (len(out) - 1) % step else [])


def rival_for(records: "Records", seg: Segment, g, mover) -> dict:
    """O rival deste segmento (cria o primeiro à medida do atleta, na primeira vez)."""
    box = records.data.setdefault("rivals", {})
    r = box.get(seg.id)
    if r is None or not r.get("shape"):
        shape = _rival_shape(seg, g, mover)
        i = sum(map(ord, seg.id)) % len(RIVAL_NAMES)
        r = box[seg.id] = {"level": 0, "name": RIVAL_NAMES[i], "t": round(shape[-1][0], 1), "shape": shape, "beaten": []}
        records.save()
    return r


def rival_trace(r: dict) -> list:
    shape = r["shape"]
    k = r["t"] / shape[-1][0] if shape and shape[-1][0] > 0 else 1.0
    return [[a * k, b] for a, b in shape]


def rival_title(r: dict) -> str:
    return RIVAL_TITLES[min(r["level"], len(RIVAL_TITLES) - 1)]


def beat_rival(records: "Records", seg_id: str, your_t: float) -> dict:
    """Bateste o rival: chega um novo, 3 % mais rápido do que o teu tempo (ou do que o anterior)."""
    r = records.data["rivals"][seg_id]
    r["beaten"] = (r.get("beaten") or []) + [{"name": r["name"], "t": r["t"], "at": round(time.time())}]
    i = (RIVAL_NAMES.index(r["name"]) + 5) % len(RIVAL_NAMES) if r["name"] in RIVAL_NAMES else 0
    r.update(level=r["level"] + 1, name=RIVAL_NAMES[i], t=round(min(r["t"], your_t) * RIVAL_STEP, 1))
    records.save()
    return r


# ------------------------------------------------------------------ as tentativas na volta
@dataclass
class Attempt:
    seg: Segment
    i: int                     # a aresta do traçado em que vai
    t0: float                  # tempo da volta na partida
    d0: float                  # distância (do navegador) na partida
    trace: list = field(default_factory=list)
    energy: float = 0.0        # J (potência × tempo)
    hr_sum: float = 0.0
    hr_t: float = 0.0
    secs: float = 0.0
    last_trace_t: float = -1e9
    rival: dict | None = None
    rival_tr: list | None = None


class SegmentTracker:
    """Segue a volta na cidade: começa, acompanha e acaba (ou anula) as tentativas."""

    def __init__(self, segments: dict[str, Segment], records: Records, sport: str, weight_kg: float,
                 keyboard: bool = False, clock=time.time, ranker=None):
        """`ranker(seg, t)`: o texto da tabela da categoria («na categoria C ficarias em 37.º de 201»)."""
        self.segments = {k: s for k, s in segments.items() if s.sport == sport}
        self.by_first: dict[tuple[int, bool], list[Segment]] = {}
        for s in self.segments.values():
            self.by_first.setdefault(s.path[0], []).append(s)
        self.records = records
        self.weight_kg = weight_kg
        self.keyboard = keyboard
        self.clock = clock
        self.ranker = ranker
        self.active: list[Attempt] = []
        self.done: list[dict] = []                 # as passagens desta volta (vão para o resumo da atividade)
        self._prev: tuple[float, float] | None = None     # (t, distância) no passo anterior

    def cancel(self, why: str) -> list[str]:
        msgs = [f"🏁 {a.seg.name}: {why} — não conta" for a in self.active]
        self.active = []
        self._prev = None
        return msgs

    def tick(self, ride) -> list[str]:
        nav = ride.nav
        t, dist = ride.t, nav.travelled_m
        entries = list(getattr(nav, "trail", []))
        if hasattr(nav, "trail"):
            nav.trail.clear()
        prev = self._prev or (t, dist)
        self._prev = (t, dist)

        def t_at(x: float) -> float:
            if dist <= prev[1]:
                return t
            return prev[0] + (t - prev[0]) * max(0.0, min(1.0, (x - prev[1]) / (dist - prev[1])))
        msgs: list[str] = []
        for eid, fwd, at, junction in entries:
            for a in list(self.active):
                if a.i == len(a.seg.path) - 1:
                    msgs.append(self._finish(a, t_at(at)))
                    self.active.remove(a)
                elif (eid, fwd) == a.seg.path[a.i + 1]:
                    a.i += 1
                else:
                    self.active.remove(a)
                    msgs.append(f"🗺 Saíste da rota {a.seg.name}: o tempo não conta" if a.seg.kind == "rota"
                                else f"🏁 Saíste do segmento {a.seg.name}: não conta")
            for s in (self.by_first.get((eid, fwd), []) if junction else []):
                if any(a.seg.id == s.id for a in self.active):
                    continue
                if s.kind == "rota" and (getattr(ride, "arrived", False) or
                                         [tuple(c) for c in (getattr(ride, "course", None) or [])] != list(s.path)):
                    continue                          # uma rota só conta quando o GPS a está a seguir
                a = Attempt(s, 0, t_at(at), at)
                a.trace.append([0.0, 0.0])
                try:
                    a.rival = rival_for(self.records, s, ride.world.g, ride.mover)
                    a.rival_tr = rival_trace(a.rival)
                except Exception:                     # sem rival (mundo de testes sem perfis): segue sem ele
                    a.rival = None
                self.active.append(a)
                best = self.records.best("segments", s.id)
                msgs.append(f"{'🗺 Rota' if s.kind == 'rota' else '🏁 Segmento'}: {s.name} · {s.length / 1000:.1f} km".replace(".", ",")
                            + (f" · {s.grade:.1f} %".replace(".", ",") if abs(s.grade) >= 1 else "")
                            + (f" · recorde {fmt_time(best['t'])}" if best else " · primeira vez: marca o tempo")
                            + (f" · rival: {a.rival['name']} ({fmt_time(a.rival['t'])})" if a.rival else ""))
        dt = t - prev[0]
        for a in self.active:
            if dt > 0:
                a.energy += (ride.power_w or 0.0) * dt
                if ride.hr_bpm:
                    a.hr_sum += ride.hr_bpm * dt
                    a.hr_t += dt
                a.secs += dt
            el = t - a.t0
            if el - a.last_trace_t >= TRACE_EVERY_S:
                a.trace.append([round(el, 2), round(dist - a.d0, 1)])
                a.last_trace_t = el
        return msgs

    def _finish(self, a: Attempt, t_end: float) -> str:
        el = max(0.1, t_end - a.t0)
        a.trace.append([round(el, 2), round(a.seg.length, 1)])
        avg_w = a.energy / a.secs if a.secs else None
        eff = {"t": round(el, 2), "at": round(self.clock()), "avg_w": round(avg_w) if avg_w else None,
               "wkg": round(avg_w / self.weight_kg, 2) if avg_w and self.weight_kg else None,
               "avg_hr": round(a.hr_sum / a.hr_t) if a.hr_t else None,
               "kmh": round(a.seg.length / el * 3.6, 1)}
        summary = {"id": a.seg.id, "name": a.seg.name, **eff}
        rv = ""
        if a.rival is not None:
            won = el < a.rival["t"]
            summary["rival"] = {"name": a.rival["name"], "t": a.rival["t"], "beaten": won}
            if won and not self.keyboard:
                old = a.rival["name"]
                nxt = beat_rival(self.records, a.seg.id, el)
                summary["rival"]["next"] = {"name": nxt["name"], "t": nxt["t"], "title": rival_title(nxt)}
                rv = f" · 🥇 Bateste {old}! Novo rival: {nxt['name']}, {rival_title(nxt)} ({fmt_time(nxt['t'])})"
            elif not won:
                rv = f" · {a.rival['name']} ganhou por {fmt_time(el - a.rival['t'])}"
        if self.keyboard:
            summary["keyboard"] = True
            self.done.append(summary)
            best = self.records.best("segments", a.seg.id)
            return f"🏁 {a.seg.name}: {fmt_time(el)}" + (f" ({fmt_gap(el - best['t'])})" if best else "") \
                + " · ⌨ modo teclado: não conta para o recorde"
        r = self.records.add("segments", a.seg.id, eff, a.trace)
        summary.update(pb=r["pb"], rank=r["rank"], previous=r["previous"])
        cat = ""
        if self.ranker is not None:
            try:
                cat = self.ranker(a.seg, el) or ""
            except Exception:                         # sem perfis (mundo de testes): sem tabela
                cat = ""
            summary["category"] = cat or None
        self.done.append(summary)
        cat = f" · {cat}" if cat else ""
        if r["pb"]:
            return f"🏆 Recorde pessoal: {a.seg.name} · {fmt_time(el)}" + (
                f" ({fmt_gap(el - r['previous'])})" if r["previous"] is not None else "") + cat + rv
        return f"🏁 {a.seg.name}: {fmt_time(el)} ({fmt_gap(el - r['previous'])} do recorde) · {r['rank']}.º melhor de {r['count']}" + cat + rv

    def view(self, world, x: float, y: float) -> dict:
        """As tentativas em curso (com o fantasma) e os segmentos perto."""
        act = []
        for a in self.active:
            el = (self._prev[0] if self._prev else a.t0) - a.t0
            d = (self._prev[1] if self._prev else a.d0) - a.d0
            best = self.records.best("segments", a.seg.id)
            item = {"id": a.seg.id, "name": a.seg.name, "length_m": round(a.seg.length), "done_m": round(d),
                    "elapsed_s": round(el, 1), "best_s": best["t"] if best else None, "gap_s": None, "ghost": None}
            if best and best.get("trace"):
                tg = _t_at_d(best["trace"], d)
                item["gap_s"] = round(el - tg, 1) if tg is not None else None
                gx, gy, gz, gh = a.seg.point_at(world, _d_at_t(best["trace"], el))
                item["ghost"] = [round(gx, 1), round(gy, 1), round(gz, 1), round(gh, 1)]
            if a.rival is not None and a.rival_tr:
                tr = _t_at_d(a.rival_tr, d)
                rx, ry, rz, rh = a.seg.point_at(world, _d_at_t(a.rival_tr, el))
                item["rival"] = {"name": a.rival["name"], "title": rival_title(a.rival), "t": a.rival["t"],
                                 "gap_s": round(el - tr, 1) if tr is not None else None,
                                 "pos": [round(rx, 1), round(ry, 1), round(rz, 1), round(rh, 1)]}
            act.append(item)
        near = []
        if not self.active:
            g = world.g
            for s in self.segments.values():
                j = g.junctions[s.start]
                dd = math.hypot(j.x - x, j.y - y)
                if dd <= NEAR_M:
                    best = self.records.best("segments", s.id)
                    near.append({"id": s.id, "name": s.name, "d": round(dd), "best_s": best["t"] if best else None})
            near.sort(key=lambda n: n["d"])
        return {"active": act, "near": near[:2]}


class LapTracker:
    """Nos recintos: a melhor volta de sempre e o seu fantasma."""

    def __init__(self, records: Records, venue_id: str, weight_kg: float, keyboard: bool = False, clock=time.time):
        self.records, self.venue = records, venue_id
        self.weight_kg, self.keyboard, self.clock = weight_kg, keyboard, clock
        self.trace: list = [[0.0, 0.0]]
        self.laps_seen = 0
        self._energy = self._secs = 0.0
        self._last_t = None

    def tick(self, ride) -> list[str]:
        el = ride.t - ride._lap_start
        msgs = []
        dt = 0.0 if self._last_t is None else ride.t - self._last_t
        self._last_t = ride.t
        if len(ride.lap_times) > self.laps_seen:
            self.laps_seen = len(ride.lap_times)
            lap = ride.lap_times[-1]
            trace = self.trace + [[round(lap, 2), round(ride.circuit.lap_m, 1)]]
            avg_w = self._energy / self._secs if self._secs else None
            eff = {"t": round(lap, 2), "at": round(self.clock()), "avg_w": round(avg_w) if avg_w else None,
                   "wkg": round(avg_w / self.weight_kg, 2) if avg_w and self.weight_kg else None,
                   "lap": self.laps_seen}
            if not self.keyboard:
                r = self.records.add("venues", self.venue, eff, trace)
                if r["pb"] and r["previous"] is not None:
                    msgs.append(f"🏆 Volta recorde no recinto: {fmt_time(lap)} ({fmt_gap(lap - r['previous'])})")
                elif r["pb"]:
                    msgs.append(f"🏆 Primeira volta registada: {fmt_time(lap)} — é o fantasma da próxima")
            self.trace = [[0.0, 0.0]]
            self._energy = self._secs = 0.0
        if dt > 0:
            self._energy += (ride.power_w or 0.0) * dt
            self._secs += dt
        if not self.trace or el - self.trace[-1][0] >= TRACE_EVERY_S:
            self.trace.append([round(el, 2), round(ride.nav.s, 1)])
        return msgs

    def view(self, ride) -> dict:
        best = self.records.best("venues", self.venue)
        el = ride.t - ride._lap_start
        out = {"best_s": best["t"] if best else None, "gap_s": None, "ghost": None}
        if best and best.get("trace"):
            tg = _t_at_d(best["trace"], ride.nav.s)
            out["gap_s"] = round(el - tg, 1) if tg is not None else None
            gx, gy, gz, gh = ride.circuit.at(_d_at_t(best["trace"], el))
            out["ghost"] = [round(gx, 1), round(gy, 1), round(gz, 1), round(gh, 1)]
        return out
