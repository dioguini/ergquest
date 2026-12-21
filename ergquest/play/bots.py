"""Desafios contra bots (sem servidor: tudo no computador do atleta).

Os mesmos desafios do online — **crit**, **sprint** e **entrega** —, a **corrida na tua rota**
(uma rota do atleta, do início ao fim; os bots doseiam pela duração) e os serviços da
cidade feitos à corrida: **táxi** e **recado** (o mesmo serviço para todos; ganha o primeiro a
acabar com 4,6 ou mais de avaliação), **apanhar o ladrão** (bicicleta e corrida: o mesmo
ladrão para todos, ganha quem o apanhar; se fugir, quem ficou mais perto) e **salvar uma
vida** (remo: ganha quem chegar primeiro à pessoa na água; se os bombeiros chegarem antes,
quem estava mais perto).

Os bots são atletas com a forma do próprio atleta (FTP, ritmo de limiar, FTP de remo e peso)
vezes a dificuldade (fácil 88 %, igual 100 %, difícil 108 %, com ±4 % de bot para bot). Andam
pelas mesmas ruas, ao ritmo de cada tipo de desafio, com as paragens (recolhas, passageiros) e
o peso que levam. A partida é com contagem de 10 s.

O XP vem do resultado (ganhar: 80 + 10 por cada bot além do primeiro, até 120; acabar: 15),
com um limite de 200 por dia (os mapas abrem-se a jogar, não a ganhar a bots). O histórico
fica em `desafios-bots.json`.
"""
from __future__ import annotations

import json
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path

from ..shared.movement import PEDICAB, WATER_TAXI, Bike, Rower, Runner
from .desafios import ChallengeRun

KINDS = {"crit": "Crit", "sprint": "Sprint", "rota": "Na tua rota", "entrega": "Entrega mais rápida", "taxi": "Táxi",
         "recado": "Recado", "ladrao": "Apanhar o ladrão", "salvamento": "Salvar uma vida", "etapa": "Etapa da Volta"}
SPORT_KINDS = {"bike": ("crit", "sprint", "rota", "entrega", "taxi", "recado", "ladrao"),
               "run": ("crit", "sprint", "rota", "entrega", "recado", "ladrao"),
               "row": ("sprint", "rota", "entrega", "taxi", "salvamento")}
QUEST_OF = {"taxi": "taxi", "recado": "recado", "ladrao": "perseguicao", "salvamento": "salvamento"}
LEVELS = {"facil": ("Fácil", 0.88), "igual": ("Igual a ti", 1.0), "dificil": ("Difícil", 1.08)}
INTENSITY = {"crit": 1.0, "sprint": 1.05, "rota": 1.0, "etapa": 1.0, "entrega": 0.92, "taxi": 0.88, "recado": 0.92, "ladrao": 1.08,
             "salvamento": 1.06}
BOT_NAMES = ("Rita", "Tiago", "Inês", "Duarte", "Marta", "Gonçalo", "Beatriz", "Afonso", "Leonor", "Vasco",
             "Carolina", "Rodrigo")
COLORS = ("#7ad7ff", "#ff9ad5", "#b0ff7a", "#ffb36b", "#c9a6ff")
MAX_BOTS = 5
COUNTDOWN_S = 10.0
RATING_MIN = 4.6
MAX_S = 3600.0
CATCH_M = 6.0
MAX_MPS = {"bike": 16.0, "run": 7.0}           # a descer também se trava (ruas da cidade)
WIN_XP, WIN_EXTRA, WIN_MAX, PLACE_XP, DAILY_XP = 80, 10, 120, 15, 200
DWELL = {"entrega": 20.0, "taxi": 15.0, "recado": 12.0, "salvamento": 10.0}


def race_intensity(minutes: float) -> float:
    """A que fração do limiar se faz uma corrida desta duração (uma hora é o limiar: mais curta, mais
    forte; mais comprida, mais devagar)."""
    return max(0.85, min(1.15, (60.0 / max(minutes, 1.0)) ** 0.07))


# ---------------------------------------------------------------- caminhos
class Track:
    """Um caminho aberto (pontos x, y, z): `at(s)` e `grade(s)`, como os circuitos."""

    def __init__(self, pts: list[tuple[float, float, float]]):
        if len(pts) < 2:
            pts = list(pts) + list(pts) if pts else [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0)]
        self.pts = pts
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))

    @property
    def length(self) -> float:
        return self.cum[-1]

    @classmethod
    def route(cls, world, route, start: tuple[float, float, float] | None = None) -> "Track":
        g = world.g
        pts: list[tuple[float, float, float]] = [start] if start else []
        for eid, fwd in route or []:
            e = g.edges[eid]
            seq = list(zip(e.points, world.heights(e)))
            if not fwd:
                seq.reverse()
            for (x, y), h in seq:
                if not pts or math.hypot(x - pts[-1][0], y - pts[-1][1]) > 0.5:
                    pts.append((x, y, h))
        return cls(pts)

    def _seg(self, s: float) -> tuple[int, float]:
        s = max(0.0, min(s, self.length))
        lo, hi = 0, len(self.pts) - 2
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid - 1
        seg = self.cum[lo + 1] - self.cum[lo]
        return lo, 0.0 if seg <= 0 else (s - self.cum[lo]) / seg

    def at(self, s: float) -> tuple[float, float, float, float]:
        i, t = self._seg(s)
        a, b = self.pts[i], self.pts[i + 1]
        head = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, head

    def grade(self, s: float, window_m: float = 40.0) -> float:
        z1 = self.at(s + window_m / 2)[2]
        z0 = self.at(s - window_m / 2)[2]
        return (z1 - z0) / window_m * 100


@dataclass
class Leg:
    track: object                   # Track ou Circuit (no crit: várias voltas ao circuito)
    length: float
    extra_kg: float = 0.0
    dwell_s: float = 0.0            # parado no fim (a recolha, os passageiros a entrar)
    end: str | None = None          # o que acontece ao chegar ao fim
    mover: object = None            # outro veículo (o riquexó, o bote-táxi)


@dataclass
class Bot:
    pid: str
    name: str
    color: str
    mover: object
    factor: float
    intensity: float
    legs: list[Leg]
    seed: float = 0.0
    leg_i: int = 0
    s: float = 0.0
    wait: float = 0.0
    v: float = 0.0
    done_t: float | None = None
    rating: float | None = None
    laps: int = 0
    lap_m: float | None = None
    out: bool = False
    pos: tuple = (0.0, 0.0, 0.0, 0.0)
    sport: str = "bike"

    @property
    def progress(self) -> float:
        """Metros feitos (para quem vai à frente)."""
        return sum(l.length for l in self.legs[:self.leg_i]) + self.s

    @property
    def total(self) -> float:
        return sum(l.length for l in self.legs)

    def step(self, dt: float, t: float) -> list[str]:
        """Anda `dt` segundos; devolve o que aconteceu (fins de troço, voltas)."""
        if self.done_t is not None or self.out or self.leg_i >= len(self.legs):
            self.v = 0.0
            return []
        out = []
        leg = self.legs[self.leg_i]
        if self.wait > 0:
            self.wait -= dt
            self.v = 0.0
            if self.wait <= 0:
                out += self._next(t)
            return out
        wobble = 1.0 + 0.03 * math.sin(t / 41.0 + self.seed) + 0.015 * math.sin(t / 9.0 + 2 * self.seed)
        inten = self.intensity * self.factor * wobble
        mover = leg.mover or self.mover
        self.v = max(0.5, min(MAX_MPS.get(self.sport, 99.0),
                              mover.speed_at(inten, leg.track.grade(self.s), leg.extra_kg)))
        self.s = min(leg.length, self.s + self.v * dt)
        if self.lap_m:
            n = min(int((self.s + 1e-6) // self.lap_m), round(leg.length / self.lap_m))
            while self.laps < n:
                self.laps += 1
                out.append("volta")
        self.pos = leg.track.at(self.s)
        if self.s >= leg.length - 1e-6:
            if leg.dwell_s > 0:
                self.wait = leg.dwell_s
                if leg.end:
                    out.append(leg.end)
            else:
                if leg.end:
                    out.append(leg.end)
                out += self._next(t)
        return out

    def _next(self, t: float) -> list[str]:
        self.leg_i += 1
        self.s, self.wait = 0.0, 0.0
        if self.leg_i >= len(self.legs):
            self.done_t = t
            return ["fim_bot"]
        self.pos = self.legs[self.leg_i].track.at(0.0)
        return []


def make_bots(n: int, level: str, sport: str, athlete, seed: int) -> list[Bot]:
    """Os bots com a forma do atleta vezes a dificuldade (±4 %)."""
    rng = random.Random(seed)
    factor = LEVELS.get(level, LEVELS["igual"])[1]
    names = rng.sample(BOT_NAMES, max(1, min(n, MAX_BOTS)))
    out = []
    for i, nm in enumerate(names):
        f = factor * rng.uniform(0.96, 1.04)
        w = athlete.weight_kg * rng.uniform(0.9, 1.1)
        if sport == "bike":
            mover = Bike(w, athlete.ftp_w * w / athlete.weight_kg)
        elif sport == "row":
            mover = Rower(w, athlete.row_ftp_w * w / athlete.weight_kg)
        else:
            mover = Runner(w, 1000.0 / athlete.run_pace_s_km)
        out.append(Bot(f"bot-{i}", nm, COLORS[i % len(COLORS)], mover, round(f, 3), 1.0, [], seed=rng.uniform(0, 6.28),
                       sport=sport))
    return out


def vehicle_mover(bot: Bot, sport: str):
    m = bot.mover
    if sport == "bike":
        return Bike(m.weight_kg, m.ftp_w, PEDICAB)
    if sport == "row":
        return Rower(m.weight_kg, m.ftp_w, WATER_TAXI)
    return None


# ---------------------------------------------------------------- as regras
class Duel:
    """As regras de um desafio contra bots (o mesmo formato dos desafios do servidor, para o ecrã)."""

    def __init__(self, cid: str, kind: str, sport: str, config: dict, start_at: float, me: str,
                 my_name: str, bots: list[Bot], level: str):
        people = [{"id": me, "name": my_name, "status": "aceite"}] + [
            {"id": b.pid, "name": f"🤖 {b.name}", "status": "aceite", "bot": True} for b in bots]
        self.me = me
        self.names = {p["id"]: p["name"] for p in people}
        self.c = {"id": cid, "kind": kind, "kind_name": KINDS[kind], "sport": sport, "config": config,
                  "start_at": start_at, "status": "agendado", "people": people, "events": [], "result": None,
                  "holder": None, "holder_name": None, "me": "aceite", "mode": "1v1" if len(bots) == 1 else "grupo",
                  "bots": True, "level": level, "level_name": LEVELS.get(level, LEVELS["igual"])[0],
                  "creator_name": my_name, "title": config.get("title", "")}

    @property
    def status(self) -> str:
        return self.c["status"]

    def tick(self, now: float) -> None:
        if self.c["status"] == "agendado" and now >= self.c["start_at"]:
            self.c["status"] = "a_decorrer"

    def event(self, pid: str, ev: dict, now: float) -> None:
        c = self.c
        typ = ev.get("type")
        t = round(float(ev["t"]) if ev.get("t") is not None else now - c["start_at"], 2)
        e = {"pid": pid, "name": self.names.get(pid, pid), "type": typ, "t": t}
        for k in ("lap", "rating", "stars", "gap_m", "detail", "laps"):
            if k in ev:
                e[k] = ev[k]
        if c["status"] == "terminado":
            self._late(pid, e)
            return
        if c["status"] != "a_decorrer":
            return
        if any(x["pid"] == pid and x["type"] in ("chegou", "fim", "entregue", "desistiu", "falhou", "apanhou", "salvou")
               for x in c["events"]) and typ not in ("volta",):
            return
        c["events"].append(e)

    def resolve(self, now: float, progress: dict[str, float], gaps: dict[str, float] | None = None) -> None:
        """Decide (quando já há vencedor). `progress`: metros de cada um; `gaps`: na fuga ou no
        salvamento, quanto faltava a cada um quando o desafio acabou sem ninguém lá chegar."""
        c = self.c
        if c["status"] != "a_decorrer":
            return
        t = now - c["start_at"]
        ev, kind = c["events"], c["kind"]
        everyone = [p["id"] for p in c["people"]]
        out = {x["pid"] for x in ev if x["type"] in ("desistiu", "falhou")}
        alive = [q for q in everyone if q not in out]

        def leader(who):
            return max(who or everyone, key=lambda q: progress.get(q, 0.0))

        if self.me in out:
            return self._finish(leader([q for q in everyone if q != self.me]), "desististe", progress)
        first = lambda typ: next((x for x in ev if x["type"] == typ), None)
        if kind in ("sprint", "rota", "etapa") and first("chegou"):
            return self._finish(first("chegou")["pid"], "chegou primeiro", progress)
        if kind == "crit" and first("fim"):
            return self._finish(first("fim")["pid"], "acabou as voltas primeiro", progress)
        if kind in ("entrega", "taxi", "recado"):
            good = next((x for x in ev if x["type"] == "entregue" and (x.get("rating") or 0) >= RATING_MIN), None)
            if good:
                why = f"acabou primeiro com {good['rating']:.1f}".replace(".", ",")
                return self._finish(good["pid"], why, progress)
            fins = [x for x in ev if x["type"] == "entregue"]
            if fins and len({x["pid"] for x in fins} | out) >= len(everyone):
                best = max(fins, key=lambda x: (x.get("rating") or 0, -x["t"]))
                return self._finish(best["pid"], "ninguém chegou a 4,6: a melhor avaliação", progress)
        if kind == "ladrao":
            if first("apanhou"):
                return self._finish(first("apanhou")["pid"], "apanhou o ladrão", progress)
            if first("fugiu") and gaps:
                q = min((q for q in alive if q in gaps), key=lambda q: gaps[q], default=leader(alive))
                return self._finish(q, f"o ladrão fugiu: ficou a {max(0, gaps.get(q, 0)):.0f} m", progress)
        if kind == "salvamento":
            if first("salvou"):
                return self._finish(first("salvou")["pid"], "chegou primeiro à pessoa", progress)
            if first("bombeiros") and gaps:
                q = min((q for q in alive if q in gaps), key=lambda q: gaps[q], default=leader(alive))
                return self._finish(q, f"os bombeiros chegaram primeiro: ficou a {max(0, gaps.get(q, 0)):.0f} m", progress)
        if t > float(c["config"].get("max_s") or MAX_S):
            return self._finish(leader(alive), "o tempo acabou", progress)

    def _finish(self, winner: str, why: str, progress: dict[str, float]) -> None:
        c = self.c
        key = {"sprint": "chegou", "rota": "chegou", "etapa": "chegou", "crit": "fim", "entrega": "entregue", "taxi": "entregue", "recado": "entregue",
               "ladrao": "apanhou", "salvamento": "salvou"}[c["kind"]]
        times = {}
        for x in c["events"]:
            if x["type"] == key:
                times.setdefault(x["pid"], x)
        gone = {x["pid"] for x in c["events"] if x["type"] in ("desistiu", "falhou")}
        everyone = [p["id"] for p in c["people"]]
        rest = sorted((q for q in everyone if q != winner and q not in times), key=lambda q: -progress.get(q, 0.0))
        order = [winner] + sorted((q for q in times if q != winner), key=lambda q: times[q]["t"]) \
            + [q for q in rest if q not in gone] + [q for q in rest if q in gone]
        ranking = []
        for i, q in enumerate(order):
            x = times.get(q)
            ranking.append({"pid": q, "name": self.names[q], "place": i + 1, "t": x["t"] if x else None,
                            "rating": x.get("rating") if x else None, "out": q in gone and q != winner,
                            "finished": x is not None, "bot": q != self.me})
        n = len(everyone)
        xp = {q: 0 for q in everyone}
        xp[winner] = min(WIN_MAX, WIN_XP + WIN_EXTRA * max(0, n - 2))
        for r in ranking[1:]:
            if not r["out"]:
                xp[r["pid"]] = PLACE_XP
        c["status"] = "terminado"
        c["result"] = {"winner": winner, "winner_name": self.names[winner], "reason": why, "ranking": ranking,
                       "xp": xp, "ended_at": time.time()}

    def _late(self, pid: str, e: dict) -> None:
        """Um tempo depois do fim (o sprint acaba no primeiro, mas os outros acabam a rota): fica guardado."""
        res = self.c["result"]
        if e["type"] not in ("chegou", "fim", "entregue", "apanhou", "salvou") or not res:
            return
        row = next((r for r in res["ranking"] if r["pid"] == pid), None)
        if row is None or row["t"] is not None or row["out"]:
            return
        row.update(t=e["t"], finished=True, late=True, rating=e.get("rating"))
        rest = sorted(res["ranking"][1:], key=lambda r: (r["t"] is None, r["t"] or 0))
        res["ranking"] = [res["ranking"][0]] + rest
        for i, r in enumerate(res["ranking"]):
            r["place"] = i + 1


class LocalLink:
    """Faz de servidor para o desafio contra bots (a mesma conversa que o `OnlineClient`)."""

    me = "eu"
    offset = 0.0

    def __init__(self, clock, duel: Duel):
        self.clock = clock
        self.duel = duel
        self.replies: dict[str, dict] = {}
        self.mine: dict = {}

    def server_now(self) -> float:
        return self.clock()

    def queue(self, cid: str, ev: dict) -> None:
        self.duel.event(self.me, ev, self.clock())
        if ev.get("type") == "recolha":                        # contra bots, cada um tem o seu pedido
            self.replies[cid] = {"type": "recolha", "granted": True, "challenge": self.duel.c}

    def keep_mine(self, cid: str, data: dict) -> None:
        self.mine = dict(data)


class BotRun(ChallengeRun):
    """Um desafio contra bots a decorrer (o mesmo fluxo que os desafios online, com bots)."""

    def __init__(self, duel: Duel, link: LocalLink, bots: list[Bot], keyboard: bool):
        super().__init__(duel.c, link.me, keyboard)
        self.duel, self.link, self.bots = duel, link, bots
        self.head_m = 0.0                     # ladrão: do sítio de partida ao sítio do roubo
        self.thief = None                     # (thief_s, path_m) do ladrão (o do jogador)
        self.gaps: dict[str, float] = {}
        self.saved = False
        self.quest = None                     # o serviço do jogador (táxi, recado, ladrão, salvamento)
        self.quest_closed = False
        self.beaten = False                   # um bot chegou primeiro e acabou-lhe o serviço
        self.last_t: float | None = None
        self.prog: dict[str, float] = {}
        self.xp_done = False
        self.xp_got = 0.0
        self.seed = 0
        self.armed = False

    def arm(self, now: float) -> None:
        """A partida fica para daqui a 10 s (no relógio do jogo, quando a volta já corre)."""
        self.armed = True
        self.start_at = now + COUNTDOWN_S
        self.c["start_at"] = self.start_at

    @property
    def title(self) -> str:
        t = self.config.get("title")
        return t if t else super().title

    def view(self, server_now: float) -> dict:
        v = super().view(server_now)
        v["kind_name"] = KINDS[self.kind]
        v["bots"] = True
        v["me"] = self.me
        v["level_name"] = self.c.get("level_name")
        live = [{"name": f"🤖 {b.name}", "d": round(b.progress), "total": round(b.total), "done": b.done_t is not None,
                 "t": round(b.done_t, 1) if b.done_t is not None else None, "laps": b.laps} for b in self.bots]
        v["live"] = sorted(live, key=lambda r: (not r["done"], r["t"] or 0, -r["d"]))
        return v


# ---------------------------------------------------------------- histórico e XP
class BotHistory:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.items: list[dict] = list(d.get("items", []))
        self.xp_days: dict[str, float] = dict(d.get("xp_days", {}))

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"items": self.items, "xp_days": self.xp_days}, ensure_ascii=False,
                                            indent=1), encoding="utf-8")
        except OSError:
            pass

    def grant(self, xp: float, day: str) -> float:
        """O XP que ainda cabe hoje."""
        left = max(0.0, DAILY_XP - self.xp_days.get(day, 0.0))
        got = min(left, max(0.0, xp))
        if got:
            self.xp_days[day] = self.xp_days.get(day, 0.0) + got
            for k in sorted(self.xp_days)[:-30]:
                del self.xp_days[k]
        return got

    def add(self, c: dict, mine: dict, xp: float) -> dict:
        keep = {k: c.get(k) for k in ("id", "kind", "kind_name", "sport", "config", "start_at", "status", "result",
                                     "people", "level", "level_name", "title")}
        keep["config"] = {k: v for k, v in (keep["config"] or {}).items() if k in ("title", "laps", "venue", "venue_name")}
        keep.update(mine=mine, xp_got=xp, bots=True)
        self.items = [i for i in self.items if i["id"] != c["id"]] + [keep]
        del self.items[:-200]
        self.save()
        return keep

    def stats(self) -> dict:
        """Por tipo: quantos, vitórias e pódios."""
        out: dict[str, dict] = {}
        for it in self.items:
            r = it.get("result") or {}
            row = out.setdefault(it["kind"], {"name": KINDS.get(it["kind"], it["kind"]), "n": 0, "wins": 0, "podiums": 0})
            row["n"] += 1
            place = next((x["place"] for x in r.get("ranking", []) if x["pid"] == LocalLink.me), None)
            if r.get("winner") == LocalLink.me:
                row["wins"] += 1
            if place is not None and place <= 3:
                row["podiums"] += 1
        return out


def say_result(r: dict, me: str) -> str:
    place = next((x["place"] for x in r["ranking"] if x["pid"] == me), None)
    if r["winner"] == me:
        return f"🏆 Ganhaste o desafio! ({r['reason']})"
    return f"⚔ {r['winner_name']} ganhou ({r['reason']})" + (f" · ficaste em {place}.º" if place else "")

