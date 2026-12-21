"""Os desafios contra outros atletas, do lado do jogo (o servidor está em `ergquest.server.hub`).

* `CritStore` — os crits criados pelo atleta (um sítio e o comprimento da volta: o circuito é
  feito em ruas reais, sempre o mesmo para o mesmo sítio e comprimento), em `crits.json`;
* `prepare` — completa um desafio novo: os pontos (partida, meta), o recinto ou o crit e, na
  entrega, a loja e a morada que o motor do jogo escolhe;
* `ChallengeRun` — o desafio a decorrer na volta: parado até à partida (com contagem), as
  voltas do crit, a chegada do sprint, a recolha e a entrega, e o que se manda ao servidor.

O mapa abre-se todo durante o desafio (quem é desafiado pode não ter lá chegado ainda).
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from ..game import missions
from ..world import metro
from .venues import loop_circuit, street_loop

KIND_NAMES = {"crit": "Crit", "sprint": "Sprint", "entrega": "Entrega mais rápida"}
LAP_M = (500, 6000)
SHOP_M = {"bike": (300, 1500), "run": (200, 900), "row": (500, 3000)}
ENTER_BEFORE_S = 600.0                 # pode-se entrar até 10 min antes da partida
CAD = {"bike": 85, "run": 168, "row": 26}


def fmt_t(s: float | None) -> str:
    if s is None:
        return "—"
    s = max(0.0, s)
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{int(s % 60):02d}" if s >= 3600 else f"{int(s // 60)}:{int(s % 60):02d}"


# ---------------------------------------------------------------- crits do atleta
class CritStore:
    def __init__(self, path: Path):
        self.path = path
        try:
            self.items: list[dict] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")

    def get(self, cid: str) -> dict | None:
        return next((c for c in self.items if c["id"] == cid), None)

    def add(self, crit: dict) -> dict:
        self.items = [c for c in self.items if c["id"] != crit["id"]] + [crit]
        self.save()
        return crit

    def delete(self, cid: str) -> None:
        self.items = [c for c in self.items if c["id"] != cid]
        self.save()


def crit_id(lat: float, lon: float, lap_m: float) -> str:
    h = hashlib.sha1(f"{lat:.5f},{lon:.5f},{round(lap_m)}".encode()).hexdigest()[:8]
    return "meu-" + h


def build_crit(world, spec: dict):
    """O circuito de um crit do atleta (`spec`: name, lat, lon, lap_m, sport)."""
    x, y = world.g.projection.to_xy(spec["lat"], spec["lon"])
    loop = street_loop(world, x, y, float(spec["lap_m"]))
    if loop is None:
        raise ValueError("não encontrei aqui ruas para fechar um circuito: escolhe outro sítio ou outro comprimento")
    return loop_circuit(world, spec["id"], spec["name"], spec.get("sport", "bike"), loop)


# ---------------------------------------------------------------- pontos
def point(world, name: str, lat: float, lon: float) -> dict:
    return {"name": name, "lat": round(lat, 6), "lon": round(lon, 6)}


def junction_at(world, pt: dict, sport: str) -> int:
    """A interseção (ou doca, no remo) da rede principal mais perto de um ponto."""
    g = world.g
    x, y = g.projection.to_xy(pt["lat"], pt["lon"])
    net = g.main_network(sport)
    if sport == "row":
        j = g.nearest(x, y, where=lambda j: j.dock and j.id in net)
    else:
        j = g.nearest(x, y, sport=sport, where=lambda j: j.id in net)
    if j is None:
        raise ValueError(f"não há caminho em {pt['name']}")
    return j.id


@dataclass
class Target:
    junction: int
    name: str


# ---------------------------------------------------------------- um desafio novo
def pick_shop(world, courier, start: dict, seed: str) -> dict:
    """A entrega: o motor escolhe uma loja (restaurante, café, doca) perto da partida e a morada."""
    g = world.g
    sx, sy = g.projection.to_xy(start["lat"], start["lon"])
    lo, hi = SHOP_M[courier.sport]
    rng = random.Random(int(hashlib.sha1(seed.encode()).hexdigest()[:12], 16))
    cands = [(src, st) for src, st in courier.sources_near(sx, sy) if lo <= math.hypot(st.x - sx, st.y - sy) <= hi]
    if not cands:
        cands = sorted(courier.sources_near(sx, sy), key=lambda c: math.hypot(c[1].x - sx, c[1].y - sy))[:4]
    rng.shuffle(cands)
    for src, shop in cands:
        drop = courier._dropoff(shop, rng)
        if drop is None or courier._route(shop.junction, drop.junction) is None:
            continue
        slat, slon = g.projection.to_latlon(shop.x, shop.y)
        dlat, dlon = g.projection.to_latlon(drop.x, drop.y)
        cargo = round(rng.uniform(0.5, 4.0), 1) if src.kind is missions.Kind.PARCEL else 0.0
        return {"shop": {"id": src.id, "name": src.name, "kind": src.kind.value, "zone": src.zone,
                         **point(world, src.name, slat, slon)},
                "drop": point(world, drop.name, dlat, dlon), "cargo_kg": cargo}
    raise ValueError("não encontrei uma loja aberta perto dessa partida: escolhe outro sítio")


# ---------------------------------------------------------------- o desafio a decorrer
class ChallengeRun:
    """O desafio em que o atleta entrou (uma volta especial, com o mapa todo aberto)."""

    def __init__(self, c: dict, me: str, keyboard: bool):
        self.c = c
        self.cid, self.kind, self.sport = c["id"], c["kind"], c["sport"]
        self.config = c.get("config") or {}
        self.start_at = float(c["start_at"])
        self.me = me
        self.keyboard = keyboard
        self.phase = "espera"                   # espera → corrida → (entrega: loja, recolha, pedido | fora) → acabou
        self.target: Target | None = None
        self.shop: Target | None = None
        self.laps_sent = 0
        self.finish_t: float | None = None
        self.job_id: str | None = None
        self.rating: float | None = None
        self.result: dict | None = None
        self.status = c["status"]
        self.link = None                        # quem faz de servidor: o OnlineClient ou, contra bots, o LocalLink
        self._said: set[str] = set()
        self._count = None

    @property
    def title(self) -> str:
        cfg = self.config
        if self.kind == "crit":
            n = int(cfg.get("laps") or 1)
            return f"Crit · {cfg.get('venue_name', '')} · {n} volta{'s' if n != 1 else ''}"
        if self.kind == "sprint":
            return f"Sprint · {cfg['start']['name']} → {cfg['finish']['name']}"
        if self.kind == "rota":
            return f"Na tua rota · {cfg.get('route_name', '')}"
        return f"Entrega · {cfg['shop']['name']}"

    def frozen(self, server_now: float) -> bool:
        return self.phase == "espera" and self.status not in ("cancelado", "terminado") and server_now < self.start_at

    def t(self, server_now: float) -> float:
        return round(server_now - self.start_at, 2)

    def countdown(self, server_now: float) -> list[str]:
        left = self.start_at - server_now
        mark = next((m for m in (60, 30, 10, 5, 3, 2, 1) if left <= m), None)
        if mark is not None and mark != self._count:
            self._count = mark
            return [f"⚔ Partida daqui a {mark} s"]
        return []

    def running(self) -> bool:
        return self.phase not in ("espera", "acabou", "fora") and self.status not in ("cancelado", "terminado")

    def finished(self) -> bool:
        return self.phase == "acabou"

    def progress(self, ride, x: float, y: float) -> dict:
        if self.kind == "crit":
            d = ride.distance_m
        else:
            tgt = self.target
            if tgt is None:
                d = 0.0
            else:
                j = ride.world.g.junctions[tgt.junction]
                d = -math.hypot(j.x - x, j.y - y) + (1e5 if self.phase == "pedido" else 0.0)
        return {"cid": self.cid, "d": round(d, 1), "phase": self.phase}

    def view(self, server_now: float) -> dict:
        res = self.result or {}
        mine = next((r for r in res.get("ranking", []) if r["pid"] == self.me), None)
        return {"id": self.cid, "kind": self.kind, "kind_name": self.c.get("kind_name") or KIND_NAMES.get(self.kind, self.kind), "title": self.title,
                "phase": self.phase, "status": self.status, "starts_in": round(self.start_at - server_now, 1),
                "t": self.t(server_now) if server_now >= self.start_at else None,
                "laps": self.config.get("laps"), "laps_done": self.laps_sent, "finish_t": self.finish_t,
                "target": self.target.name if self.target else None, "rating": self.rating,
                "holder_name": self.c.get("holder_name"), "result": res or None,
                "place": mine["place"] if mine else None, "won": res.get("winner") == self.me if res else None}

    def say_once(self, key: str, text: str) -> list[str]:
        if key in self._said:
            return []
        self._said.add(key)
        return [text]
