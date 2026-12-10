"""Entregas no mundo 3D: o telemóvel de pedidos (`OrderBoard`) ligado às ruas reais.

* **Onde se recolhe:** cada bairro (quadrícula de 1,5 km) tem os seus
  estabelecimentos fictícios, cada um sempre no mesmo restaurante (ou café, para as
  encomendas) do mapa. Quantos estão abertos segue a regra de progressão
  (`Profile.available_sources`): começa-se com um de cada tipo por bairro e abrem
  mais com trabalhos feitos e com o nível.
* **Para onde se leva:** uma porta numa rua aberta a 1–4 km da recolha.
* **Prazo:** o tempo que *este* atleta leva a fazer o caminho todo (até à recolha e
  depois até à entrega, com as rampas reais) à intensidade do nível, com a margem
  do nível (ver `game/missions.py`).
* **No caminho:** o GPS leva à recolha e depois à entrega; a comida arrefece desde a
  recolha; as encomendas pesam na bicicleta. Ao chegar, as estrelas.

O relógio (`now`) é o do jogo: em pausa o prazo congela e a comida quase não arrefece.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..game import missions
from ..game.cities import Sport
from ..game.missions import BoardError, Kind, OrderBoard, State, food_temperature
from ..game.progression import Profile
from ..shared.movement import Bike, ascent
from ..world.navigation import fastest_route, route_profile
from .world import World

CELL_M = 1500.0                     # um "bairro"
ARRIVE_M = 25.0
OFFERS = 3
REFRESH_AFTER_M = 1200.0            # ofertas novas quando o atleta se afasta deste tanto
PICKUP_KINDS = {Kind.FOOD: ("restaurant", "fast_food"), Kind.PARCEL: ("cafe",)}


@dataclass
class Stop:
    junction: int
    name: str                       # «Tasca do Farol» / «Rua da Prata, 23»
    street: str
    x: float
    y: float
    z: float


@dataclass
class Job:
    """O que o mundo acrescenta a um `Order`: onde se recolhe e onde se entrega."""
    order: missions.Order
    pickup: Stop
    dropoff: Stop
    to_pickup_m: float
    leg_m: float
    ascent_m: float

    @property
    def next_stop(self) -> Stop | None:
        st = self.order.state
        if st in (State.OFFERED, State.ACCEPTED):
            return self.pickup
        if st is State.PICKED_UP:
            return self.dropoff
        return None


def _rng(*parts):
    return missions._rng(*parts)


class Courier:
    """As entregas de um jogador numa volta."""

    def __init__(self, world: World, profile: Profile, player_id: str = "eu", access=None):
        from ..game import strength
        self.world = world
        self.profile = profile
        self.access = access
        self.bike = Bike(profile.weight_kg, profile.ftp_w)
        level = profile.level_in("bike")
        self.board = OrderBoard(player_id, level, lambda s, i: self.bike.speed_at(i, 0.0), profile.robustness,
                                strength.max_cargo_kg(profile.robustness), movers={Sport.BIKE: self.bike})
        self.jobs: dict[str, Job] = {}
        self.done: list[dict] = []          # entregas terminadas nesta volta (para o XP e o ecrã)
        self.abandons = 0
        self._offer_xy: tuple[float, float] | None = None
        self._anchors: dict[tuple[int, int], list] = {}
        for a in world.g.anchors:
            self._anchors.setdefault((int(a.x // CELL_M), int(a.y // CELL_M)), []).append(a)
        self._net = world.g.main_network("bike")

    # ------------------------------------------------------------ onde
    def _open(self, jid: int) -> bool:
        if jid not in self._net:
            return False
        z = self.world.g.junctions[jid].zone
        return self.access is None or not z or z in self.access.zones

    def _stop(self, jid: int, name: str | None = None, rng=None) -> Stop:
        g = self.world.g
        j = g.junctions[jid]
        street = next((e.name for e, _ in g.outgoing(jid, "bike") if e.name), "") or "rua sem nome"
        if name is None:
            name = f"{street}, {rng.randint(1, 180) if rng else 1}"
        return Stop(jid, name, street, j.x, j.y, j.ele)

    def sources_near(self, x: float, y: float) -> list[tuple[missions.Source, Stop]]:
        """Estabelecimentos abertos para este jogador nos bairros à volta de (x, y)."""
        ci, cj = int(x // CELL_M), int(y // CELL_M)
        out = []
        for i in range(ci - 1, ci + 2):
            for j in range(cj - 1, cj + 2):
                anchors = self._anchors.get((i, j), [])
                if not anchors:
                    continue
                zone = self.world.g.junctions[anchors[0].junction].zone or "z"
                srcs = missions.sources_for("lisboa", f"{zone}.{i}.{j}", (Kind.FOOD, Kind.PARCEL), per_kind=4)
                for src in self.profile.available_sources(srcs):
                    places = [a for a in anchors if a.kind in PICKUP_KINDS[src.kind] and self._open(a.junction)]
                    if not places:
                        continue
                    a = _rng("loja", src.id).choice(sorted(places, key=lambda a: a.junction))
                    out.append((src, self._stop(a.junction, src.name)))
        return out

    def _dropoff(self, pickup: Stop, rng) -> Stop | None:
        g = self.world.g
        for _ in range(12):
            d, ang = rng.uniform(1000, 3500), rng.uniform(0, 2 * math.pi)
            j = g.nearest(pickup.x + d * math.cos(ang), pickup.y + d * math.sin(ang), "bike", within=300,
                          where=lambda j: self._open(j.id))
            if j is not None and j.id != pickup.junction:
                return self._stop(j.id, rng=rng)
        return None

    def _route(self, a: int, b: int):
        if a == b:
            return []
        return fastest_route(self.world.g, a, b, self.bike, 0.75, access=self.access)

    # ------------------------------------------------------------ ofertas
    def needs_offers(self, x: float, y: float) -> bool:
        if self.board.offers():
            return self._offer_xy is None or math.dist(self._offer_xy, (x, y)) > REFRESH_AFTER_M
        return True

    def refresh(self, x: float, y: float, here: int) -> list[Job]:
        """Ofertas novas à volta do atleta (`here`: a interseção à frente dele)."""
        self.board.round += 1
        for o in self.board.offers():
            del self.board.orders[o.id]
            self.jobs.pop(o.id, None)
        self._offer_xy = (x, y)
        rng = _rng("ofertas", self.board.player_id, self.board.round, int(x // 100), int(y // 100))
        cands = self.sources_near(x, y)
        cands = [c for c in cands if math.dist((c[1].x, c[1].y), (x, y)) < 2500]
        rng.shuffle(cands)
        made = []
        for src, pickup in cands:
            if len(made) >= OFFERS:
                break
            drop = self._dropoff(pickup, rng)
            if drop is None:
                continue
            r1, r2 = self._route(here, pickup.junction), self._route(pickup.junction, drop.junction)
            if r1 is None or r2 is None or not r2:
                continue
            p1, p2 = route_profile(self.world.g, r1), route_profile(self.world.g, r2)
            leg = sum(l for l, _ in p2)
            if not 800 <= leg <= 6000:
                continue
            cargo = round(rng.uniform(0.5, min(6.0, self.board.max_cargo_kg)), 1) if src.kind is Kind.PARCEL else 0.0
            o = self.board.make_order(src, cargo_kg=cargo, tag=str(len(made)), profile=p1 + p2)
            job = Job(o, pickup, drop, round(sum(l for l, _ in p1)), round(leg), round(ascent(p1 + p2)))
            self.jobs[o.id] = job
            made.append(job)
        return made

    # ------------------------------------------------------------ ciclo de vida
    def accept(self, oid: str, now: float) -> Job:
        self.board.accept(oid, now)
        return self.jobs[oid]

    def current(self) -> Job | None:
        """A missão que o GPS segue: a mais antiga em curso."""
        act = sorted(self.board.active(), key=lambda o: o.accepted_at or 0)
        return self.jobs[act[0].id] if act else None

    def arrive(self, x: float, y: float, now: float, at_junction: int | None = None) -> list[str]:
        """O atleta está em (x, y) (e parado em `at_junction`, se o GPS diz que chegou):
        recolhe e entrega o que houver ali."""
        msgs = []
        for o in sorted(self.board.active(), key=lambda o: o.accepted_at or 0):
            job = self.jobs[o.id]
            stop = job.next_stop
            if stop is None or (at_junction != stop.junction and math.dist((x, y), (stop.x, stop.y)) > ARRIVE_M):
                continue
            if o.state is State.ACCEPTED:
                self.board.pick_up(o.id, now)
                what = "a comida" if o.kind is Kind.FOOD else f"a encomenda ({o.cargo_kg:g} kg)"
                msgs.append(f"Recolheste {what} em {job.pickup.name}. Leva a {job.dropoff.name}")
            else:
                d = self.board.deliver(o.id, now)
                self.profile.record_job(o.kind.value)
                self.done.append(self.job_view(job, now))
                extra = f" · {d.detail['temperature_c']:.0f} °C" if "temperature_c" in d.detail else ""
                msgs.append(f"Entregue em {job.dropoff.name}: {'★' * d.stars}{'☆' * (5 - d.stars)}{extra}")
        return msgs

    def abandon(self, oid: str, now: float) -> dict:
        res = self.board.abandon(oid, now)
        self.abandons += 1
        self.profile.abandons += 1
        return res

    def pause(self, now: float) -> None:
        self.board.pause(now)

    def resume(self, now: float) -> None:
        self.board.resume(now)

    @property
    def carried_kg(self) -> float:
        return self.board.carried_kg()

    def stars(self) -> list[int]:
        return [d["stars"] for d in self.done]

    # ------------------------------------------------------------ ecrã
    def job_view(self, job: Job, now: float) -> dict:
        o = job.order
        if self.board.paused_since is not None:          # em pausa o relógio da missão está parado
            now = self.board.paused_since
        v = {
            "id": o.id, "kind": o.kind.value, "source": o.source.name, "state": o.state.value,
            "pickup": {"name": job.pickup.name, "street": job.pickup.street,
                       "x": round(job.pickup.x, 1), "y": round(job.pickup.y, 1), "z": round(job.pickup.z, 1)},
            "dropoff": {"name": job.dropoff.name, "street": job.dropoff.street,
                        "x": round(job.dropoff.x, 1), "y": round(job.dropoff.y, 1), "z": round(job.dropoff.z, 1)},
            "to_pickup_km": round(job.to_pickup_m / 1000, 2), "leg_km": round(job.leg_m / 1000, 2),
            "ascent_m": job.ascent_m, "cargo_kg": o.cargo_kg,
            "deadline_s": round(o.deadline_s), "expected_s": round(o.expected_s),
            "intensity_pct": round(o.intensity * 100),
        }
        if o.state in (State.ACCEPTED, State.PICKED_UP):
            v["left_s"] = round(o.deadline_s - o.elapsed(now))
        if o.kind is Kind.FOOD and o.picked_at is not None:
            end = o.finished_at if o.finished_at is not None else now
            v["temperature_c"] = round(food_temperature(end - o.picked_at - o.hot_paused_s, o.hot_paused_s,
                                                        self.board.diff.cooling), 1)
        if o.state is State.DONE:
            v["stars"] = o.stars
            v["detail"] = o.detail
            v["minutes"] = round(o.elapsed(now) / 60, 1)
        return v

    def state(self, now: float) -> dict:
        return {
            "slots": self.board.slots, "level": self.board.level,
            "offers": [self.job_view(self.jobs[o.id], now) for o in self.board.offers()],
            "active": [self.job_view(self.jobs[o.id], now)
                       for o in sorted(self.board.active(), key=lambda o: o.accepted_at or 0)],
            "done": self.done[-5:], "carried_kg": self.carried_kg,
            "paused": self.board.paused_since is not None,
        }


__all__ = ["Courier", "Job", "Stop", "BoardError"]
