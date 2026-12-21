"""O terreno de uma rota: subidas, planos e descidas, prémios de montanha, metas volantes e
treinos que seguem o terreno.

* **Secções** — o perfil da rota em troços de 25 m, suavizado em 100 m: a subir (≥ 3 %), a descer
  (≤ −3 %) ou plano; troços com menos de 150 m juntam-se ao vizinho.
* **Prémios de montanha** (⛰) — as subidas que ganham pelo menos 8 m, por categoria do desnível:
  4.ª (≥ 8 m), 3.ª (≥ 25 m), 2.ª (≥ 50 m), 1.ª (≥ 100 m) e especial (≥ 200 m).
* **Metas volantes** (⚡) — nas rotas com 2 km ou mais, no fim de um plano perto de meio da rota
  (e a um e dois terços, com 8 km ou mais): conta o sprint dos últimos 250 m.
* Cada um tem o seu tempo e recorde (dentro da rota, enquanto o GPS a segue).

**Treinos no terreno** — blocos por distância que acompanham as secções da rota, volta a volta:
«sobe a 105 % em cada subida, 75 % no plano, recupera nas descidas»; ou **N× uma subida**
(sobe a fundo, desce a recuperar, outra vez). O jogo acerta o bloco pelo sítio da rota onde se
vai, por isso um desvio ou uma meia-volta não desalinham o treino.
"""
from __future__ import annotations

import math

from ..training.blocks import Block, Repeat, Workout

BIN_M = 25.0
SMOOTH_BINS = 4
CLIMB_PCT = 3.0
MIN_SECTION_M = 150.0
KOM_MIN_GAIN = 8.0
KOM_CATS = ((200.0, "E", "especial"), (100.0, "1", "1.ª"), (50.0, "2", "2.ª"), (25.0, "3", "3.ª"), (8.0, "4", "4.ª"))
KOM_POINTS = {"E": (20, 15, 12, 10, 8, 6, 4, 2), "1": (10, 8, 6, 4, 2, 1), "2": (5, 3, 2, 1), "3": (2, 1), "4": (1,)}
SPRINT_M = 250.0
SPRINT_POINTS = (6, 4, 2)
KIND_NAMES = {"subida": "subida", "plano": "plano", "descida": "descida"}


def profile(g, path) -> list[tuple[float, float]]:
    return [p for eid, fwd in path for p in g.edges[int(eid)].profile_dir(bool(fwd))] or \
        [(g.edges[int(eid)].length, 0.0) for eid, _ in path]


def _bins(prof: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """(comprimento, declive) em troços de 25 m (o último pode ser mais curto)."""
    out, acc_l, acc_dz = [], 0.0, 0.0
    for length, gr in prof:
        rest = length
        while rest > 1e-6:
            take = min(rest, BIN_M - acc_l)
            acc_l += take
            acc_dz += take * gr / 100
            rest -= take
            if acc_l >= BIN_M - 1e-6:
                out.append((acc_l, acc_dz / acc_l * 100))
                acc_l, acc_dz = 0.0, 0.0
    if acc_l > 1e-6:
        out.append((acc_l, acc_dz / acc_l * 100))
    return out


def sections(g, path, sport: str = "bike") -> list[dict]:
    """As secções da rota (subida, plano, descida), com início e fim em metros."""
    prof = profile(g, path)
    total = sum(l for l, _ in prof)
    if sport == "row" or total <= 0:
        return [{"kind": "plano", "start": 0.0, "end": total, "length": total, "gain": 0.0, "grade": 0.0}]
    bins = _bins(prof)
    k = SMOOTH_BINS // 2
    smooth = []
    for i in range(len(bins)):
        win = bins[max(0, i - k):i + k]
        L = sum(l for l, _ in win)
        smooth.append(sum(l * gr for l, gr in win) / L if L else 0.0)
    runs: list[list] = []                                   # [tipo, comprimento, [índices]]
    for i, gr in enumerate(smooth):
        kind = "subida" if gr >= CLIMB_PCT else "descida" if gr <= -CLIMB_PCT else "plano"
        if runs and runs[-1][0] == kind:
            runs[-1][1] += bins[i][0]
            runs[-1][2].append(i)
        else:
            runs.append([kind, bins[i][0], [i]])
    while len(runs) > 1:                                    # os troços curtos juntam-se ao vizinho
        j = min(range(len(runs)), key=lambda q: runs[q][1])
        if runs[j][1] >= MIN_SECTION_M:
            break
        n = j - 1 if j > 0 else j + 1
        if 0 < j < len(runs) - 1 and runs[j + 1][1] > runs[j - 1][1]:
            n = j + 1
        a, b = (n, j) if n < j else (j, n)
        kind = runs[n][0]
        runs[a:b + 1] = [[kind, runs[a][1] + runs[b][1], runs[a][2] + runs[b][2]]]
        merged = []
        for r in runs:
            if merged and merged[-1][0] == r[0]:
                merged[-1] = [r[0], merged[-1][1] + r[1], merged[-1][2] + r[2]]
            else:
                merged.append(r)
        runs = merged
    out, d = [], 0.0
    for kind, length, idx in runs:
        gain = sum(max(0.0, bins[i][0] * bins[i][1] / 100) for i in idx)
        rise = sum(bins[i][0] * bins[i][1] / 100 for i in idx)
        out.append({"kind": kind, "start": round(d, 1), "end": round(d + length, 1), "length": round(length, 1),
                    "gain": round(gain, 1), "grade": round(rise / length * 100, 1) if length else 0.0})
        d += length
    return out


def kom_category(gain: float) -> tuple[str, str] | None:
    for lo, cid, name in KOM_CATS:
        if gain >= lo:
            return cid, name
    return None


def points(g, path, sport: str = "bike") -> list[dict]:
    """Os prémios de montanha e as metas volantes da rota, pela ordem."""
    secs = sections(g, path, sport)
    total = secs[-1]["end"] if secs else 0.0
    out = []
    n_kom = 0
    for s in secs:
        if s["kind"] == "subida" and s["gain"] >= KOM_MIN_GAIN and s["grade"] >= 2.0 and sport != "row":
            cat = kom_category(s["gain"])
            n_kom += 1
            out.append({"key": f"pm{n_kom}", "kind": "pm", "cat": cat[0], "cat_name": cat[1],
                        "name": f"⛰ Prémio de montanha {n_kom} ({cat[1]} categoria)" if cat[0] != "E" else
                        f"⛰ Prémio de montanha {n_kom} (categoria especial)",
                        "start": s["start"], "end": s["end"], "length": s["length"], "gain": s["gain"],
                        "grade": s["grade"], "points": list(KOM_POINTS[cat[0]])})
    if total >= 2000:
        fracs = (1 / 3, 2 / 3) if total >= 8000 else (1 / 2,)
        flats = [s for s in secs if s["kind"] == "plano" and s["length"] >= SPRINT_M + 20]
        used = []
        for f in fracs:
            want = total * f
            best = None
            for s in flats:
                at = min(max(want, s["start"] + SPRINT_M), s["end"] - 10.0)    # num plano, o mais perto possível
                if at - SPRINT_M < 300 or at > total - 300 or any(abs(at - u) < 1000 for u in used):
                    continue
                if best is None or abs(at - want) < abs(best - want):
                    best = at
            if best is not None and abs(best - want) <= total * 0.3:
                used.append(best)
        for i, at in enumerate(sorted(used)):
            out.append({"key": f"mv{i + 1}", "kind": "mv", "cat": None, "cat_name": None,
                        "name": f"⚡ Meta volante {i + 1}", "start": round(at - SPRINT_M, 1), "end": round(at, 1),
                        "length": SPRINT_M, "gain": 0.0, "grade": 0.0, "points": list(SPRINT_POINTS)})
    out.sort(key=lambda p: p["end"])
    return out


# ------------------------------------------------------------------ treinos no terreno
def _merge(blocks: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    out: list[list] = []
    for length, pct, kind in blocks:
        if out and out[-1][1] == pct and out[-1][2] == kind:
            out[-1][0] += length
        else:
            out.append([length, pct, kind])
    return [tuple(x) for x in out]


def terrain_layout(secs: list[dict], climb: float, flat: float, down: float) -> list[tuple[float, float, str]]:
    """(metros, % do limiar, tipo de bloco) por secção, juntando as vizinhas com o mesmo alvo."""
    pct = {"subida": climb, "plano": flat, "descida": down}
    kind = {"subida": "active", "plano": "active", "descida": "rest"}
    return _merge([(s["length"], pct[s["kind"]], kind[s["kind"]]) for s in secs if s["length"] > 0])


def terrain_workout(name: str, sport: str, rid: str, route_name: str, lap_m: float, layout: list,
                    laps: int, warm: bool = True, wid: str | None = None, label: str = "") -> Workout:
    """Um treino por distância que acompanha a rota: (aquecimento numa volta) + `laps` voltas + arrefecimento."""
    if not 1 <= laps <= 30:
        raise ValueError("entre 1 e 30 voltas")
    mode = "manual" if sport == "run" else "erg"
    items: list = []
    if warm:
        items.append(Block("warmup", "distance", round(lap_m), lo=55 if sport != "run" else 72,
                           hi=68 if sport != "run" else 78, cue="volta de aquecimento"))
    rep = [Block(k, "distance", round(length), lo=round(p), cue="") for length, p, k in layout]
    items.append(Repeat(laps, rep) if laps > 1 else rep[0] if len(rep) == 1 else Repeat(1, rep))
    items.append(Block("cooldown", "time", 300, lo=55 if sport != "run" else 72, hi=45 if sport != "run" else 65))
    starts, d = [], 0.0
    for length, _, _ in layout:
        starts.append(round(d, 1))
        d += length
    w = Workout(name, sport, mode, items, label or f"No terreno da rota {route_name}")
    if wid:
        w.id = wid
    w.terrain = {"route": rid, "lap_m": round(lap_m, 1), "starts": starts, "per_lap": len(layout),
                 "warm": bool(warm), "laps": laps}
    return w


def expected_block(terrain: dict, lap: int, done_m: float) -> tuple[int, float] | None:
    """O bloco em que se devia estar (índice, metros já feitos nele) pela volta e pelo sítio da rota."""
    per, starts = terrain["per_lap"], terrain["starts"]
    warm = 1 if terrain.get("warm") else 0
    if lap <= warm:
        return 0, done_m
    k = lap - 1 - warm
    if k >= terrain["laps"]:
        return None                                       # já no arrefecimento: segue o tempo
    i = max(0, sum(1 for s in starts if s <= done_m + 1e-6) - 1)
    return warm + k * per + i, done_m - starts[i]


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
