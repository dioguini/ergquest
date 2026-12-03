"""Mundo aberto: a atividade contínua, as trocas de desporto e o ponto de partida.

* **Mundo aberto** — entra-se no mapa e anda-se (corre-se, pedala-se, rema-se)
  sem obrigação de destino. Tudo o que se faz conta: é sempre uma atividade.
* **Uma modalidade = uma atividade = um .fit.** Trocar de desporto fecha a
  atividade em curso (e escreve o seu .fit) e abre outra.
* **Começar** de quatro maneiras: um ponto escolhido no mapa, um ponto
  aleatório (numa zona aberta para esse desporto), uma rota predefinida do
  jogo, ou uma rota criada na hora (pontos marcados no mapa).
* **Direção** — setas do teclado ou um controlador (ver `game.controls`).
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..shared.fit import Sample, write_activity
from ..world import metro
from ..world.navigation import fastest_route

START_KINDS = ("ponto", "aleatorio", "rota", "rota-criada")


@dataclass(frozen=True)
class StartSpec:
    kind: str                                         # ponto | aleatorio | rota | rota-criada
    point: tuple[float, float] | None = None          # (lat, lon) para "ponto"
    route_id: str | None = None                       # para "rota"
    waypoints: tuple[tuple[float, float], ...] = ()   # para "rota-criada"


@dataclass
class Start:
    junction: int
    route: list[tuple[int, bool]] = field(default_factory=list)   # vazio = mundo aberto, sem rota
    label: str = ""


class StartError(ValueError):
    pass


def _snap(g, lat: float, lon: float, sport: str, access) -> int:
    """O sítio do mapa mais próximo do ponto marcado; recusa-o se estiver numa zona fechada."""
    x, y = g.projection.to_xy(lat, lon)
    sp = "row" if sport == "row" else "bike"
    j = g.nearest(x, y, sport=sp, where=(lambda j: j.id < 0) if sp == "row" else None)
    if j is None:
        raise StartError("não há sítio para este desporto perto desse ponto")
    if access is not None and j.zone and j.zone not in access.zones:
        z = metro.any_zone(j.zone)
        raise StartError(f"esse ponto fica na zona {z.name}, que abre no nível {z.level}")
    return j.id


def _chain(g, points: list[int], mover, access) -> list[tuple[int, bool]]:
    route: list[tuple[int, bool]] = []
    for a, b in zip(points, points[1:]):
        if a == b:
            continue
        leg = fastest_route(g, a, b, mover, 0.75, access=access)
        if leg is None:
            raise StartError("a rota passa por uma zona, ponte ou travessia ainda fechada para ti")
        route += leg
    return route


def resolve_start(g, spec: StartSpec, sport: str, mover, access=None, rng: random.Random | None = None) -> Start:
    """Onde começa a sessão e, se for o caso, a rota a seguir."""
    rng = rng or random.Random()
    if spec.kind == "ponto":
        if spec.point is None:
            raise StartError("escolhe um ponto no mapa")
        return Start(_snap(g, *spec.point, sport, access), label="ponto escolhido")
    if spec.kind == "aleatorio":
        sp = "row" if sport == "row" else "bike"
        cands = sorted(j for j in g.main_network(sp) if j > 0 or sp == "row")
        cands = [j for j in cands if access is None or g.junctions[j].zone in access.zones]
        if sp == "row":
            cands = [j for j in cands if j < 0]
        if not cands:
            raise StartError("não há zonas abertas para este desporto")
        return Start(rng.choice(cands), label="ponto aleatório")
    if spec.kind == "rota":
        r = metro.ROUTE.get(spec.route_id or "")
        if r is None:
            raise StartError("rota desconhecida")
        if sport not in r.sports:
            raise StartError(f"a rota {r.name} não é de {sport}")
        if r.climb:
            pts = _climb_points(g, r.climb)
        else:
            pts = [_snap(g, lat, lon, sport, None) for lat, lon in r.waypoints]
        return Start(pts[0], _chain(g, pts, mover, access), label=r.name)
    if spec.kind == "rota-criada":
        if len(spec.waypoints) < 2:
            raise StartError("marca pelo menos dois pontos no mapa")
        pts = [_snap(g, lat, lon, sport, access) for lat, lon in spec.waypoints]
        return Start(pts[0], _chain(g, pts, mover, access), label="rota criada")
    raise StartError(f"forma de começar desconhecida: {spec.kind}")


def _climb_points(g, name: str) -> list[int]:
    """Base de subida → cume → base do outro lado, a partir dos troços da serra no grafo."""
    edges = [e for e in g.edges.values() if e.highway == "serra" and e.name == name]
    if not edges:
        raise StartError(f"a serra {name} não está neste mapa")
    ends = {j for e in edges for j in (e.a, e.b)}
    summit = max(ends, key=lambda j: g.junctions[j].ele)
    bases = sorted(ends - {summit})
    up = next(e for e in edges if summit in (e.a, e.b) and e.a in bases)
    first = up.a
    other = next((b for b in bases if b != first), first)
    return [first, summit, other]


# ---------------------------------------------------------------- atividades
@dataclass
class Activity:
    sport: str                                       # bike | run | row | gym
    started_at: float
    start_label: str = ""
    in_world: bool = True
    estimated: bool = False
    samples: list[Sample] = field(default_factory=list)
    ended_at: float | None = None
    fit_path: Path | None = None

    def add(self, sample: Sample) -> None:
        self.samples.append(sample)

    @property
    def fit_sport(self) -> str:
        return "bike_indoor" if self.sport == "bike" and not self.in_world else self.sport

    def summary(self) -> dict:
        dist = max((s.distance_m for s in self.samples if s.distance_m is not None), default=0.0)
        return {"desporto": self.sport, "amostras": len(self.samples), "distancia_m": round(dist),
                "duracao_s": round((self.ended_at or (self.samples[-1].t if self.samples else self.started_at))
                                   - self.started_at), "estimado": self.estimated, "fit": str(self.fit_path or "")}


class ActivityLog:
    """Gere as atividades de uma ida ao jogo: cada troca de desporto fecha uma e abre outra."""

    def __init__(self, folder: str | Path, clock=time.time):
        self.folder = Path(folder)
        self.clock = clock
        self.current: Activity | None = None
        self.done: list[Activity] = []

    def start(self, sport: str, label: str = "", in_world: bool = True, estimated: bool = False) -> Activity:
        if self.current is not None:
            raise RuntimeError("já há uma atividade em curso: termina-a ou troca de desporto")
        self.current = Activity(sport, self.clock(), label, in_world, estimated)
        return self.current

    def finish(self) -> Activity | None:
        a = self.current
        if a is None:
            return None
        a.ended_at = self.clock()
        if a.samples:
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(a.started_at))
            a.fit_path = write_activity(self.folder / f"ergquest-{stamp}-{a.sport}.fit", a.fit_sport, a.samples)
        self.done.append(a)
        self.current = None
        return a

    def swap(self, sport: str, estimated: bool = False) -> tuple[Activity | None, Activity]:
        """Troca de desporto: a atividade em curso fecha (com o seu .fit) e começa outra."""
        old = self.current
        label = old.start_label if old else ""
        in_world = old.in_world if old else True
        closed = self.finish()
        return closed, self.start(sport, f"{label} (continuação)" if label else "", in_world, estimated)
