"""A Volta a Lisboa: uma prova por etapas contra bots, em ciclismo, corrida ou remo.

* **3 a 5 etapas**, uma por dia (ou dia sim, dia não): um **contrarrelógio** curto a abrir,
  etapas **planas** com metas volantes e etapas de **montanha** com chegada em alto (no remo, a
  montanha dá lugar a uma etapa de **fundo**, mais comprida). Os percursos saem do mapa de Lisboa
  (na prova o mapa abre-se todo) e ficam os mesmos do princípio ao fim.
* **O pelotão** — 7 bots que ficam de etapa para etapa, cada um com o seu perfil: o **trepador**
  (leve, forte a subir), o **rolador** (pesado, forte no plano), o **sprinter** (arranca nas metas
  volantes e na chegada) e os **completos**. Cada dia tem a sua forma: há dias bons e há faltas.
* **Classificações** — 🟡 **geral** (soma dos tempos, menos as bonificações: 10/6/4 s na chegada
  das etapas em linha e 3/2/1 s nas metas volantes), ⛰ **montanha** (pontos nos prémios de
  montanha, pela categoria) e ⚡ **pontos** (chegada e metas volantes). Quem lidera veste a
  camisola.
* **Tática** — os trepadores atacam nos prémios de montanha, o sprinter guarda-se na roda até aos últimos
  300 m e, nas etapas planas, quem está mais atrasado na geral tenta uma fuga.
* **Em direto** — a posição, as diferenças, o grupo, a geral virtual e os próximos prémios; as camisolas
  veem-se na estrada e no fim de cada etapa há pódio.
* Uma etapa só conta quando se chega ao fim; desistir a meio deixa-a por fazer (repete-se).

Tudo fica em `volta.json` (a prova de cada desporto e as que já acabaram).
"""
from __future__ import annotations

import json
import random
import time
from datetime import date, timedelta
from pathlib import Path

from ..shared.movement import Bike, Rower, Runner
from . import bots as bt

N_RIDERS = 7
PROFILES = {
    "trepador": {"name": "trepador", "kg": 0.88, "wkg": 1.03, "climb": 1.05, "flat": 0.97, "kick": 1.05},
    "rolador": {"name": "rolador", "kg": 1.12, "wkg": 0.97, "climb": 0.95, "flat": 1.04, "kick": 1.06},
    "sprinter": {"name": "sprinter", "kg": 1.05, "wkg": 0.98, "climb": 0.96, "flat": 1.0, "kick": 1.15},
    "completo": {"name": "completo", "kg": 1.0, "wkg": 1.0, "climb": 1.0, "flat": 1.0, "kick": 1.08},
}
LINEUP = ("trepador", "rolador", "sprinter", "completo", "trepador", "rolador", "completo")
KINDS = {"cri": ("Contrarrelógio", "⏱"), "plana": ("Plana", "➖"), "montanha": ("Montanha", "⛰"), "fundo": ("Fundo", "🌊")}
STAGE_PLAN = {
    "bike": {3: ("cri", "plana", "montanha"), 4: ("cri", "plana", "montanha", "plana"),
             5: ("cri", "plana", "montanha", "plana", "montanha")},
    "run": {3: ("cri", "plana", "montanha"), 4: ("cri", "plana", "montanha", "plana"),
            5: ("cri", "plana", "montanha", "plana", "montanha")},
    "row": {3: ("cri", "plana", "fundo"), 4: ("cri", "plana", "fundo", "plana"),
            5: ("cri", "plana", "fundo", "plana", "fundo")},
}
TARGET_MIN = {"cri": 8.0, "plana": 22.0, "montanha": 22.0, "fundo": 30.0}
FINISH_POINTS = {"plana": (25, 20, 16, 14, 12, 10, 8, 6), "montanha": (15, 12, 10, 8, 6, 5, 4, 3),
                 "fundo": (20, 16, 13, 10, 8, 6, 4, 2), "cri": (10, 8, 6, 5, 4, 3, 2, 1)}
FINISH_BONUS = (10, 6, 4)
SPRINT_BONUS = (3, 2, 1)
KICK_M = 300.0
RHYTHMS = {"diaria": ("Uma etapa por dia", 1), "alternada": ("Dia sim, dia não", 2)}
TOUR_XP, GC_WIN_XP = 50, 100
JERSEYS = {"geral": ("🟡", "camisola amarela"), "montanha": ("⛰", "camisola da montanha"),
           "pontos": ("⚡", "camisola dos pontos")}
JERSEY_COLORS = {"geral": "#ffd400", "montanha": "#d7263d", "pontos": "#1fa35b"}
ME = bt.LocalLink.me
SPLIT_M, GROUP_S = 25.0, 3.0


def fmt(s: float) -> str:
    s = max(0.0, s)
    h, r = divmod(int(round(s)), 3600)
    m, x = divmod(r, 60)
    return f"{h}:{m:02d}:{x:02d}" if h else f"{m}:{x:02d}"


def fmt_gap(s: float) -> str:
    return "—" if s <= 0.5 else "+" + fmt(s)


# ------------------------------------------------------------------ o pelotão
def make_riders(sport: str, athlete, level: str, seed: int) -> list[dict]:
    rng = random.Random(f"volta:{seed}")
    factor = bt.LEVELS.get(level, bt.LEVELS["igual"])[1]
    names = rng.sample(bt.BOT_NAMES, N_RIDERS)
    out = []
    for i, (nm, prof) in enumerate(zip(names, LINEUP)):
        p = PROFILES[prof]
        w = athlete.weight_kg * p["kg"] * rng.uniform(0.95, 1.05)
        f = factor * rng.uniform(0.96, 1.04)
        if sport == "bike":
            thr = athlete.ftp_w / athlete.weight_kg * p["wkg"] * w
        elif sport == "row":
            thr = athlete.row_ftp_w / athlete.weight_kg * p["wkg"] * w
        else:
            thr = 1000.0 / athlete.run_pace_s_km * p["wkg"]
        out.append({"pid": f"bot-{i}", "name": nm, "color": bt.COLORS[i % len(bt.COLORS)], "profile": prof,
                    "weight_kg": round(w, 1), "thr": round(thr, 3), "factor": round(f, 3)})
    return out


def day_form(tour_id: str, stage: int, pid: str) -> tuple[float, str | None]:
    """A forma do dia: em geral perto de 1; às vezes um dia bom, às vezes uma falta."""
    rng = random.Random(f"{tour_id}:{stage}:{pid}")
    x = rng.random()
    if x < 0.07:
        return round(rng.uniform(0.9, 0.94), 3), "dia mau"
    if x > 0.93:
        return round(rng.uniform(1.03, 1.05), 3), "dia bom"
    return round(rng.gauss(1.0, 0.012), 3), None


def mover_of(r: dict, sport: str):
    if sport == "bike":
        return Bike(r["weight_kg"], r["thr"])
    if sport == "row":
        return Rower(r["weight_kg"], r["thr"])
    return Runner(r["weight_kg"], r["thr"])


class TourBot(bt.Bot):
    """Um bot da Volta: o perfil (subir, rolar, arrancar), a forma do dia e a tática mexem no ritmo."""

    prof: dict = None
    profile: str = "completo"
    zones: list = None
    stage_kind: str = "plana"
    stage_len: float = 0.0
    plan: list = ()                 # a tática: (de, até, ritmo, o que se anuncia)
    told: set = None
    pack: list = None               # o pelotão (os outros bots) e onde vai o atleta: a roda de alguém
    shared: dict = None

    def step(self, dt: float, t: float) -> list[str]:
        if self.done_t is not None or self.out or self.leg_i >= len(self.legs) or self.wait > 0:
            return super().step(dt, t)
        leg = self.legs[self.leg_i]
        gr = leg.track.grade(self.s)
        p = self.prof or PROFILES["completo"]
        m = p["climb"] if gr >= 3 else p["flat"] if abs(gr) < 2 else 1.0
        if self.stage_kind != "cri":
            if any(a <= self.s <= b for a, b in (self.zones or [])):
                m *= p["kick"]
            else:
                gap = self.wheel_gap()
                if self.sport == "bike" and abs(gr) < 3 and gap is not None and gap <= WHEEL_M[1]:
                    m *= DRAFT_BOOST                        # na roda: o mesmo esforço dá mais velocidade no plano
                if self.profile == "sprinter" and self.sport != "row" and self.s < self.stage_len - KICK_M:
                    if gap is None or gap > CHASE_M:
                        m *= 0.96                           # o sprinter não puxa: guarda-se para o fim
                    elif gap > WHEEL_M[1]:
                        m *= 1.05                           # e não larga a roda de quem vai à frente
        for i, (a, b, mult, label) in enumerate(self.plan):
            if a <= self.s < b:
                m *= mult
                if label and i not in self.told:
                    self.told.add(i)
                    (self.shared or {}).get("news", []).append((self.pid, label))
        base = self.intensity
        self.intensity = base * m
        try:
            return super().step(dt, t)
        finally:
            self.intensity = base

    def wheel_gap(self) -> float | None:
        """Metros até à roda mais próxima à frente (de um bot ou do atleta)."""
        ahead = [o.s for o in (self.pack or []) if o is not self and o.leg_i == self.leg_i and o.done_t is None]
        you = (self.shared or {}).get("player")
        if you is not None:
            ahead.append(you)
        return min((a - self.s for a in ahead if a - self.s >= WHEEL_M[0]), default=None)


DRAFT_BOOST = 1.1
WHEEL_M = (2.0, 25.0)
CHASE_M = 80.0


def tactics(tour: dict, n: int, kind: str, points: list[dict], length: float) -> dict[str, list]:
    """O plano de cada bot para a etapa: ataques dos trepadores e fugas de quem já perdeu muito tempo."""
    plans: dict[str, list] = {r["pid"]: [] for r in tour["riders"]}
    if kind == "cri":
        return plans
    for r in tour["riders"]:
        if r["profile"] != "trepador":
            continue
        for p in points:
            if p["kind"] == "pm" and random.Random(f"{tour['id']}:{n}:{r['pid']}:{p['key']}").random() < 0.75:
                plans[r["pid"]] += [(p["start"], p["end"], 1.07, "atacou na subida!"),
                                    (p["end"], p["end"] + 400.0, 0.96, None)]
    if kind in ("plana", "fundo"):
        rng = random.Random(f"{tour['id']}:{n}:fuga")
        gc = [x["pid"] for x in Tours.standings(tour)["geral"] if not x["you"]]
        profiles = {r["pid"]: r["profile"] for r in tour["riders"]}
        cands = [pid for pid in gc[::-1] if profiles[pid] != "sprinter"][:2]        # os últimos da geral
        if not cands:                                                               # 1.ª etapa: um rolador tenta
            cands = [rng.choice([pid for pid, pr in profiles.items() if pr in ("rolador", "completo")])]
        a = length * rng.uniform(0.15, 0.3)
        for pid in cands:
            plans[pid] += [(a, a + 0.3 * length, 1.07, "lançou uma fuga!"),
                           (a + 0.3 * length, length - KICK_M, 0.97, None)]        # o esforço paga-se
    return plans


def stage_bots(tour: dict, n: int, kind: str, minutes: float, points: list[dict], length: float) -> list[TourBot]:
    out = []
    zones = [(p["start"], p["end"]) for p in points if p["kind"] == "mv"] + [(max(0.0, length - KICK_M), length + 1)]
    inten = bt.race_intensity(minutes)
    plans = tactics(tour, n, kind, points, length)
    for r in tour["riders"]:
        form, _ = day_form(tour["id"], n, r["pid"])
        b = TourBot(r["pid"], r["name"], r["color"], mover_of(r, tour["sport"]), round(r["factor"] * form, 3), inten, [],
                    seed=random.Random(f"{tour['id']}:{n}:{r['pid']}:s").uniform(0, 6.28), sport=tour["sport"])
        b.prof, b.profile, b.zones, b.stage_kind = PROFILES[r["profile"]], r["profile"], zones, kind
        b.stage_len, b.plan, b.told = length, plans[r["pid"]], set()
        out.append(b)
    shared = {"player": None, "news": []}
    for b in out:
        b.pack, b.shared = out, shared
    return out


def wearing(t: dict) -> dict[str, str]:
    """Quem veste o quê: cada um só uma camisola (amarela, pontos, montanha — a seguinte passa ao segundo)."""
    st, out = Tours.standings(t), {}
    for key in ("geral", "pontos", "montanha"):
        pid = next((r["pid"] for r in st[key] if r["pid"] not in out), None)
        if pid is not None:
            out[pid] = key
    return out


# ------------------------------------------------------------------ uma etapa a decorrer
class StageLive:
    """Quem passou primeiro em cada prémio de montanha e meta volante (e a que horas)."""

    def __init__(self, points: list[dict], length: float):
        self.points = points
        self.length = length
        self.cross: dict[str, dict[str, float]] = {p["key"]: {} for p in points}
        self.splits: dict[str, list[tuple[float, float]]] = {}      # (metros, hora) de cada um, para as diferenças
        self.at: dict[str, tuple[float, float]] = {}

    def update(self, who: str, d: float, t: float) -> list[tuple[dict, int]]:
        """`who` vai em `d` metros: devolve os pontos que acabou de passar (e em que lugar)."""
        sp = self.splits.setdefault(who, [(0.0, 0.0)])
        if d > sp[-1][0] and (d >= sp[-1][0] + SPLIT_M or d >= self.length - 1):
            sp.append((d, t))
        self.at[who] = (d, t)
        out = []
        for p in self.points:
            c = self.cross[p["key"]]
            if who not in c and d >= p["end"]:
                c[who] = t
                out.append((p, len(c)))
        return out

    def time_at(self, who: str, d: float) -> float:
        """A que horas `who` passou nos `d` metros (já lá passou)."""
        pts = self.splits.get(who, [(0.0, 0.0)])
        if d > pts[-1][0]:
            pts = [*pts, self.at.get(who, pts[-1])]
        for (d0, t0), (d1, t1) in zip(pts, pts[1:]):
            if d <= d1:
                return t0 + (t1 - t0) * (d - d0) / ((d1 - d0) or 1.0)
        return pts[-1][1]

    def gap(self, a: str, b: str) -> float:
        """Segundos que `a` vai atrás de `b` (negativo: à frente), no último sítio por onde os dois passaram."""
        d = min(self.at.get(a, (0.0, 0.0))[0], self.at.get(b, (0.0, 0.0))[0])
        return self.time_at(a, d) - self.time_at(b, d) if d > 0 else 0.0

    def order(self) -> list[str]:
        def key(who):
            d = self.at[who][0]
            return (0, self.time_at(who, self.length)) if d >= self.length - 1 else (1, -d)
        return sorted(self.at, key=key)

    def situation(self, me: str, names: dict[str, str], gc_before: dict[str, float]) -> dict | None:
        """Como está a corrida para `me`: o lugar, as diferenças, o grupo, a geral virtual e o que vem aí."""
        if me not in self.at:
            return None
        order = self.order()
        lead, i = order[0], order.index(me)
        groups = [[order[0]]]
        for prev, who in zip(order, order[1:]):
            if self.gap(who, prev) > GROUP_S:
                groups.append([])
            groups[-1].append(who)
        g = next(k for k, x in enumerate(groups) if me in x)
        bonus = {p: a["bonus"] for p, a in self.awards().items()}
        virtual = {p: gc_before.get(p, 0.0) + max(0.0, self.gap(p, lead)) - bonus.get(p, 0)
                   for p in order if not gc_before or p in gc_before}
        v = sorted(virtual, key=lambda p: (virtual[p], order.index(p)))
        d = self.at[me][0]
        coming = []
        for kind in ("pm", "mv"):
            p = min((p for p in self.points if p["kind"] == kind and p["end"] > d), key=lambda p: p["end"], default=None)
            if p is not None:
                first = next(iter(sorted(self.cross[p["key"]].items(), key=lambda kv: kv[1])), None)
                coming.append({"kind": kind, "name": p["name"].split(" (")[0], "cat": p.get("cat"),
                               "in_m": round(p["end"] - d), "first": names.get(first[0]) if first else None})
        out = {"place": i + 1, "of": len(order), "leader": names.get(lead, lead),
               "gap_s": round(self.gap(me, lead)) if i else 0,
               "lead_s": round(self.gap(order[1], me)) if not i and len(order) > 1 else None,
               "group": [names.get(p, p) for p in groups[g] if p != me],
               "ahead_s": round(self.gap(groups[g][0], groups[g - 1][-1])) if g else None,
               "behind_s": round(self.gap(groups[g + 1][0], groups[g][-1])) if g + 1 < len(groups) else None,
               "virtual": None, "next": coming,
               "order": [{"pid": p, "name": names.get(p, p), "you": p == me,
                          "gap_s": round(max(0.0, self.gap(p, lead))), "group": k}
                         for k, grp in enumerate(groups) for p in grp]}
        if me in virtual:
            out["virtual"] = {"name": names.get(v[0], v[0]), "you": v[0] == me, "place": v.index(me) + 1,
                              "gap_s": round(virtual[me] - virtual[v[0]])}
        return out

    def awards(self) -> dict[str, dict]:
        """Por pessoa: pontos de montanha, pontos (metas volantes) e bonificações."""
        out: dict[str, dict] = {}
        for p in self.points:
            order = sorted(self.cross[p["key"]].items(), key=lambda kv: kv[1])
            for i, (who, _) in enumerate(order):
                a = out.setdefault(who, {"kom": 0, "pts": 0, "bonus": 0})
                if i < len(p["points"]):
                    a["kom" if p["kind"] == "pm" else "pts"] += p["points"][i]
                if p["kind"] == "mv" and i < len(SPRINT_BONUS):
                    a["bonus"] += SPRINT_BONUS[i]
        return out


# ------------------------------------------------------------------ a prova
class Tours:
    def __init__(self, path: str | Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.current: dict[str, dict] = dict(d.get("current") or {})
        self.history: list[dict] = list(d.get("history") or [])

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"current": self.current, "history": self.history}, ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def get(self, sport: str) -> dict | None:
        return self.current.get(sport)

    def create(self, sport: str, stages: list[dict], riders: list[dict], level: str, rhythm: str, today: date,
               seed: int) -> dict:
        if self.current.get(sport):
            raise ValueError("já há uma Volta a decorrer neste desporto: acaba-a ou abandona-a primeiro")
        if rhythm not in RHYTHMS:
            raise ValueError("ritmo desconhecido")
        what = {"bike": "Ciclismo", "run": "Corrida", "row": "Remo"}[sport]
        n = 1 + sum(1 for h in self.history if h["sport"] == sport)
        t = {"id": f"volta-{sport}-{seed}", "sport": sport, "name": f"Volta a Lisboa · {what}" + (f" · {n}.ª edição" if n > 1 else ""),
             "created": round(self.clock()), "start": today.isoformat(), "level": level, "rhythm": rhythm,
             "riders": riders, "stages": stages, "status": "a_decorrer"}
        self.current[sport] = t
        self.save()
        return t

    def abandon(self, sport: str) -> None:
        t = self.current.pop(sport, None)
        if t is not None:
            t["status"] = "abandonada"
            t["ended"] = round(self.clock())
            self.history.append(self._summary(t))
            del self.history[:-30]
        self.save()

    # -------------------------------------------------------------- o calendário
    @staticmethod
    def next_stage(t: dict, today: date) -> tuple[int | None, str | None, date | None]:
        """(índice da etapa a fazer, porque não se pode hoje, quando se pode)."""
        gap = RHYTHMS[t["rhythm"]][1]
        for i, s in enumerate(t["stages"]):
            if s.get("result"):
                continue
            last = max((date.fromisoformat(x["done_date"]) for x in t["stages"] if x.get("done_date")), default=None)
            when = date.fromisoformat(t["start"]) if last is None else last + timedelta(days=gap)
            when = max(when, date.fromisoformat(t["start"]))
            if today < when:
                return i, ("amanhã" if when - today == timedelta(days=1) else f"a {when.strftime('%d/%m')}"), when
            return i, None, today
        return None, None, None

    @classmethod
    def dates(cls, t: dict, today: date) -> dict[int, str]:
        """O dia de cada etapa por fazer (para o plano do treinador)."""
        out = {}
        i, _, when = cls.next_stage(t, today)
        if i is None:
            return out
        gap = RHYTHMS[t["rhythm"]][1]
        for k in range(i, len(t["stages"])):
            out[k] = (when + timedelta(days=gap * (k - i))).isoformat()
        return out

    # -------------------------------------------------------------- uma etapa acabada
    def finish_stage(self, sport: str, i: int, times: dict[str, float], awards: dict[str, dict], today: date) -> dict:
        """`times`: segundos de cada um (quem não acabou: None). Devolve o resultado da etapa."""
        t = self.current[sport]
        st = t["stages"][i]
        names = {r["pid"]: r["name"] for r in t["riders"]}
        names[ME] = "Tu"
        order = sorted((p for p in times if times[p] is not None), key=lambda p: times[p])
        rows = []
        pts_table = FINISH_POINTS[st["kind"]]
        for k, pid in enumerate(order):
            a = awards.get(pid, {})
            bonus = a.get("bonus", 0) + (FINISH_BONUS[k] if st["kind"] != "cri" and k < len(FINISH_BONUS) else 0)
            rows.append({"pid": pid, "name": names.get(pid, pid), "place": k + 1, "t": round(times[pid], 1),
                         "gap": round(times[pid] - times[order[0]], 1), "bonus": bonus, "kom": a.get("kom", 0),
                         "pts": a.get("pts", 0) + (pts_table[k] if k < len(pts_table) else 0)})
        st["result"] = {"rows": rows, "winner": rows[0]["name"] if rows else None}
        st["done_date"] = today.isoformat()
        if all(s.get("result") for s in t["stages"]):
            t["status"] = "terminada"
        self.save()
        return st["result"]

    def close_if_done(self, sport: str) -> dict | None:
        t = self.current.get(sport)
        if t is None or t["status"] != "terminada":
            return None
        t["ended"] = round(self.clock())
        self.history.append(self._summary(t))
        del self.history[:-30]
        del self.current[sport]
        self.save()
        return t

    # -------------------------------------------------------------- as classificações
    @staticmethod
    def standings(t: dict) -> dict:
        names = {r["pid"]: r["name"] for r in t["riders"]}
        names[ME] = "Tu"
        prof = {r["pid"]: PROFILES[r["profile"]]["name"] for r in t["riders"]}
        done = [s for s in t["stages"] if s.get("result")]
        gc: dict[str, float] = {}
        kom: dict[str, int] = {}
        pts: dict[str, int] = {}
        stages_of: dict[str, int] = {}
        for s in done:
            for r in s["result"]["rows"]:
                gc[r["pid"]] = gc.get(r["pid"], 0.0) + r["t"] - r["bonus"]
                kom[r["pid"]] = kom.get(r["pid"], 0) + r["kom"]
                pts[r["pid"]] = pts.get(r["pid"], 0) + r["pts"]
                stages_of[r["pid"]] = stages_of.get(r["pid"], 0) + 1
        full = [p for p in gc if stages_of.get(p) == len(done)]          # só quem acabou todas conta na geral

        def row(pid, v, extra):
            return {"pid": pid, "name": names.get(pid, pid), "you": pid == ME, "profile": prof.get(pid), **extra, "v": v}
        g = sorted(full, key=lambda p: gc[p])
        general = [row(p, gc[p], {"place": i + 1, "t": round(gc[p], 1), "gap": round(gc[p] - gc[g[0]], 1)})
                   for i, p in enumerate(g)]
        mountain = [row(p, kom[p], {"place": i + 1, "points": kom[p]})
                    for i, p in enumerate(sorted(kom, key=lambda p: (-kom[p], gc.get(p, 1e9)))) if kom[p] > 0]
        points = [row(p, pts[p], {"place": i + 1, "points": pts[p]})
                  for i, p in enumerate(sorted(pts, key=lambda p: (-pts[p], gc.get(p, 1e9)))) if pts[p] > 0]
        return {"geral": general, "montanha": mountain, "pontos": points, "stages_done": len(done)}

    @classmethod
    def leaders(cls, t: dict) -> dict[str, str | None]:
        s = cls.standings(t)
        return {k: (s[k][0]["pid"] if s[k] else None) for k in ("geral", "montanha", "pontos")}

    def _summary(self, t: dict) -> dict:
        s = self.standings(t)
        me = next((r for r in s["geral"] if r["you"]), None)
        return {"id": t["id"], "name": t["name"], "sport": t["sport"], "status": t["status"], "start": t["start"],
                "ended": t.get("ended"), "stages": len(t["stages"]),
                "winner": s["geral"][0]["name"] if s["geral"] else None,
                "place": me["place"] if me else None, "of": len(s["geral"]),
                "jerseys": [k for k in ("geral", "montanha", "pontos") if s[k] and s[k][0]["you"]],
                "level": t["level"]}
