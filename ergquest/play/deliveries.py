"""Entregas no mundo 3D: o telemóvel de pedidos (`OrderBoard`) ligado às ruas reais.

Por modalidade: de bicicleta, comida (🍲) e encomendas (📦) de restaurantes e lojas;
a correr, entregas expresso (💊 farmácias e floristas); a remar, carga entre docas
(⚓), em que conta também a suavidade das remadas.

* **Onde se recolhe:** cada bairro (quadrícula de 1,5 km) tem os seus
  estabelecimentos fictícios, cada um sempre no mesmo restaurante (ou café, para as
  encomendas) do mapa. Quantos estão abertos segue a regra de progressão
  (`Profile.available_sources`): começa-se com um de cada tipo por bairro e abrem
  mais com trabalhos feitos e com o nível.
* **Para onde se leva:** uma porta numa rua aberta a 1–4 km da recolha.
* **À medida que se anda:** as ofertas seguem o atleta. As que ficam para trás (ou fora do
  raio de procura) saem e entram outras da zona onde ele está agora; as que ainda servem
  ficam, com a distância e o prazo acertados. O raio pode ser alargado (×2, ×4).
* **Prazo:** o tempo que *este* atleta leva a fazer o caminho todo (até à recolha e
  depois até à entrega, com as rampas reais) à intensidade do nível, com a margem
  do nível (ver `game/missions.py`).
* **No caminho:** o GPS leva à recolha e depois à entrega; a comida arrefece desde a
  recolha; as encomendas pesam na bicicleta. Ao chegar, as estrelas.

O relógio (`now`) é o do jogo: em pausa o prazo congela e a comida quase não arrefece.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ..game import missions
from ..game.cities import Sport
from ..game.missions import BoardError, Kind, OrderBoard, State, food_temperature
from ..game.progression import Profile
from ..shared.movement import Bike, Rower, Runner, ascent
from ..world.navigation import edge_time, fastest_route, fastest_routes, route_profile
from .world import World

CELL_M = 1500.0                     # um "bairro"
ARRIVE_M = 25.0
OFFERS = {"perto": 3, "medio": 4, "longe": 5}
RADIUS_X = {"perto": 1, "medio": 2, "longe": 4}     # o raio de procura, em vezes NEAR_M
REFRESH_AFTER_M = 1200.0            # ao fim disto sem novidades, a oferta mais longe dá lugar a outra
AWAY_M = {"bike": 600, "run": 350, "row": 900}      # afastou-se isto de uma oferta: ficou para trás
PICKUP_KINDS = {Kind.FOOD: ("restaurant", "fast_food"), Kind.PARCEL: ("cafe",),
                Kind.EXPRESS: ("cafe", "fast_food"), Kind.FERRY: ("dock",)}
SPORT_KINDS = {"bike": (Kind.FOOD, Kind.PARCEL), "run": (Kind.EXPRESS,), "row": (Kind.FERRY,)}
LEG_M = {"bike": (800, 6000), "run": (400, 3000), "row": (700, 5000)}
DROP_M = {"bike": (1000, 3500), "run": (500, 2000), "row": (800, 4000)}
NEAR_M = {"bike": 2500, "run": 1500, "row": 4000}
SPORT_ENUM = {"bike": Sport.BIKE, "run": Sport.RUN, "row": Sport.ROW}


@dataclass(frozen=True)
class Spot:
    """Um sítio onde pode haver um estabelecimento (restaurante, café ou doca)."""
    kind: str
    junction: int
    x: float
    y: float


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
    route: list = field(default_factory=list)       # da recolha à entrega: [(aresta, sentido)]
    near: float = math.inf                          # o mais perto que o atleta já esteve da recolha
    bonus_xp: int = 0                               # só nas surpresas da rua
    text: str = ""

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

    def __init__(self, world: World, profile: Profile, player_id: str = "eu", access=None, sport: str = "bike",
                 landmarks: dict[str, tuple[float, float]] | None = None):
        from ..game import strength
        self.world = world
        self.profile = profile
        self.access = access
        self.sport = sport
        self.landmarks = landmarks or {}
        movers = {Sport.BIKE: Bike(profile.weight_kg, profile.ftp_w),
                  Sport.RUN: Runner(profile.weight_kg, profile.run_threshold_mps),
                  Sport.ROW: Rower(profile.weight_kg, profile.row_ftp_w)}
        self.mover = movers[SPORT_ENUM[sport]]
        # o tempo de cada rua para este atleta: guarda-se no mundo e serve para as voltas seguintes
        self._costs = world.route_costs(repr(self.mover))
        level = profile.level_in(sport)
        self.board = OrderBoard(player_id, level, lambda s, i: movers[s].speed_at(i, 0.0), profile.robustness,
                                strength.max_cargo_kg(profile.robustness), movers=movers)
        self.jobs: dict[str, Job] = {}
        self.done: list[dict] = []          # entregas terminadas nesta volta (para o XP e o ecrã)
        self.abandons = 0
        self._offer_xy: tuple[float, float] | None = None
        self.radius = "perto"
        g = world.g
        self._net = g.main_network(sport)
        spots: list[Spot] = []
        if sport == "row":
            spots = [Spot("dock", j.id, *world.docks.get(j.id, (j.x, j.y))) for j in g.docks() if j.id in self._net]
        else:
            spots = [Spot(a.kind, a.junction, a.x, a.y) for a in g.anchors]
        self._anchors: dict[tuple[int, int], list[Spot]] = {}
        for a in spots:
            self._anchors.setdefault((int(a.x // CELL_M), int(a.y // CELL_M)), []).append(a)
        self._docks = spots if sport == "row" else []

    # ------------------------------------------------------------ onde
    def _zone(self, jid: int) -> str:
        g = self.world.g
        z = g.junctions[jid].zone
        if self.sport == "row" and not z.startswith("r-"):            # doca: conta a zona do rio ao lado
            zs = sorted(g.junctions[g.end_of(e, f)].zone for e, f in g.outgoing(jid, "row"))
            z = next((x for x in zs if x.startswith("r-")), z)
        return z

    def _open(self, jid: int) -> bool:
        if jid not in self._net:
            return False
        z = self._zone(jid)
        return self.access is None or not z or z in self.access.zones

    def _stop(self, jid: int, name: str | None = None, rng=None) -> Stop:
        g = self.world.g
        j = g.junctions[jid]
        if self.sport == "row":
            street = self._landmark(j.x, j.y, "Cais")
            if name is None:
                name = street
        else:
            street = _street_name(g, jid, self.sport) or self._landmark(j.x, j.y, "Caminho")
            if name is None:
                name = f"{street}, {rng.randint(1, 180) if rng else 1}" if not street.startswith("Caminho") else street
        if self.sport == "row":                                   # na água: a doca é onde a ligação começa
            return Stop(jid, name, street, *self.world.docks.get(jid, (j.x, j.y)), 0.0)
        return Stop(jid, name, street, j.x, j.y, j.ele)

    def _landmark(self, x: float, y: float, what: str) -> str:
        """«Cais de Belém», «Caminho perto do Rossio»: o sítio conhecido mais próximo."""
        if not self.landmarks:
            return what
        name, (lx, ly) = min(self.landmarks.items(), key=lambda kv: math.dist(kv[1], (x, y)))
        name = name.split(" (")[0]
        if what == "Cais":
            if name.startswith(("Cais", "Doca")):
                return name if math.dist((lx, ly), (x, y)) < 1500 else f"Cais perto de {name}"
            return f"Cais de {name}" if math.dist((lx, ly), (x, y)) < 1500 else f"Cais perto de {name}"
        return f"{what} perto de {name}"

    @property
    def radius_m(self) -> float:
        return NEAR_M[self.sport] * RADIUS_X[self.radius]

    def sources_near(self, x: float, y: float, within: float | None = None) -> list[tuple[missions.Source, Spot]]:
        """Estabelecimentos abertos para este jogador nos bairros à volta de (x, y), até `within` metros."""
        within = within or self.radius_m
        n = math.ceil(within / CELL_M)
        ci, cj = int(x // CELL_M), int(y // CELL_M)
        out = []
        for i in range(ci - n, ci + n + 1):
            for j in range(cj - n, cj + n + 1):
                anchors = self._anchors.get((i, j), [])
                if not anchors:
                    continue
                zone = self._zone(anchors[0].junction) or "z"
                srcs = missions.sources_for("lisboa", f"{zone}.{i}.{j}", SPORT_KINDS[self.sport], per_kind=4)
                for src in self.profile.available_sources(srcs):
                    places = [a for a in anchors if a.kind in PICKUP_KINDS[src.kind] and self._open(a.junction)]
                    if not places:
                        continue
                    a = _rng("loja", src.id).choice(sorted(places, key=lambda a: a.junction))
                    if math.dist((a.x, a.y), (x, y)) < within:
                        out.append((src, a))
        return out

    def _dropoff(self, pickup: Stop, rng) -> Stop | None:
        g = self.world.g
        lo, hi = DROP_M[self.sport]
        if self.sport == "row":                                       # outra doca, a 0,8–4 km
            docks = sorted((d for d in self._docks if d.junction != pickup.junction and self._open(d.junction)
                            and lo <= math.dist((d.x, d.y), (pickup.x, pickup.y)) <= hi), key=lambda d: d.junction)
            return self._stop(rng.choice(docks).junction) if docks else None
        for _ in range(12):
            d, ang = rng.uniform(lo, hi), rng.uniform(0, 2 * math.pi)
            j = g.nearest(pickup.x + d * math.cos(ang), pickup.y + d * math.sin(ang), self.sport, within=300,
                          where=lambda j: self._open(j.id))
            if j is not None and j.id != pickup.junction:
                return self._stop(j.id, rng=rng)
        return None

    def _route(self, a: int, b: int):
        if a == b:
            return []
        return fastest_route(self.world.g, a, b, self.mover, 0.75, access=self.access, costs=self._costs)

    def inside(self, *routes, stops=()) -> bool:
        """Tudo dentro da área do nível: as paragens e cada rua dos caminhos (zonas, pontes, travessias)."""
        if self.access is None:
            return True
        if not all(self._open(j) for j in stops):
            return False
        g = self.world.g
        return all(self.access.can_use(g, g.edges[eid], fwd) for r in routes for eid, fwd in r)

    # ------------------------------------------------------------ ofertas
    def needs_offers(self, x: float, y: float) -> bool:
        if self.board.offers():
            return self._offer_xy is None or math.dist(self._offer_xy, (x, y)) > REFRESH_AFTER_M
        return True

    def refresh(self, x: float, y: float, here: int, first_m: float = 0.0) -> list[Job]:
        """Tudo de novo à volta do atleta (`here`: a interseção à frente dele, a `first_m` metros)."""
        for o in self.board.offers():
            self._drop(o.id)
        return self._fill(x, y, here, first_m)

    def update(self, x: float, y: float, here: int, first_m: float = 0.0, keep=(), most: int = 9) -> list[Job]:
        """O atleta andou: saem as ofertas que ficaram para trás ou fora do raio, entram (até `most`)
        outras da zona onde está agora. Devolve as novas. `keep`: as que ele está a ver no ecrã."""
        offers = [self.jobs[o.id] for o in self.board.offers()]
        dist = {}
        for job in offers:
            d = dist[job.order.id] = math.dist((job.pickup.x, job.pickup.y), (x, y))
            job.near = min(job.near, d)
            if job.order.id not in keep and (d > self.radius_m or d > job.near + AWAY_M[self.sport]):
                self._drop(job.order.id)
        left = [j for j in offers if j.order.id in self.jobs]
        if len(left) >= OFFERS[self.radius] and self.needs_offers(x, y):
            far = max((j for j in left if j.order.id not in keep), key=lambda j: dist[j.order.id], default=None)
            if far is not None:
                self._drop(far.order.id)
        made = self._fill(x, y, here, first_m, most)
        new = {j.order.id for j in made}
        stay = [self.jobs[o.id] for o in self.board.offers() if o.id not in new]
        if stay:                                                      # as que ficam: distância e prazo de agora
            routes = fastest_routes(self.world.g, here, {j.pickup.junction for j in stay}, self.mover, 0.75,
                                    access=self.access, costs=self._costs)
            for j in stay:
                self.retime(j, here, first_m, routes[j.pickup.junction])
        return made

    def _drop(self, oid: str) -> None:
        self.board.orders.pop(oid, None)
        self.jobs.pop(oid, None)

    def _fill(self, x: float, y: float, here: int, first_m: float, most: int = 9) -> list[Job]:
        want = min(most, OFFERS[self.radius] - len(self.board.offers()))
        if want <= 0:
            return []
        self.board.round += 1
        rng = _rng("ofertas", self.board.player_id, self.board.round, int(x // 100), int(y // 100))
        have = {o.source.id for o in self.board.orders.values() if o.state is not State.DONE}
        doors = {self.jobs[o.id].pickup.junction for o in self.board.orders.values() if o.id in self.jobs}
        cands = [c for c in self.sources_near(x, y) if c[0].id not in have and c[1].junction not in doors]
        rng.shuffle(cands)
        if self.radius != "perto":                     # raio maior: metade das ofertas vem mesmo de mais longe
            near = [c for c in cands if math.dist((c[1].x, c[1].y), (x, y)) < NEAR_M[self.sport]]
            far = [c for c in cands if c not in near]
            mixed = [c for pair in zip(far, near) for c in pair]
            cands = mixed + [c for c in far + near if c not in mixed]
        made: list[Job] = []
        for src, spot in cands[:12 + 2 * want]:
            if len(made) >= want:
                break
            if any(j.pickup.junction == spot.junction for j in made):
                continue
            job = self.make_job(src, self._stop(spot.junction, src.name), here, first_m, rng, str(len(made)))
            if job is not None:
                job.near = math.dist((job.pickup.x, job.pickup.y), (x, y))
                made.append(job)
        if made:
            self._offer_xy = (x, y)
        return made

    def make_job(self, src: missions.Source, pickup: Stop, here: int, first_m: float, rng, tag: str = "s") -> Job | None:
        """Um pedido desta origem para uma porta à distância certa, ou None se não der."""
        drop = self._dropoff(pickup, rng)
        if drop is None:
            return None
        r2 = self._route(pickup.junction, drop.junction)
        if not r2:
            return None
        p2 = route_profile(self.world.g, r2)
        leg = sum(l for l, _ in p2)
        if not LEG_M[self.sport][0] <= leg <= LEG_M[self.sport][1]:
            return None
        r1 = self._route(here, pickup.junction)
        if r1 is None or not self.inside(r1, r2, stops=(pickup.junction, drop.junction)):
            return None                                                   # nunca fora da área do nível
        p1 = [(first_m, 0.0)] * (first_m > 0) + route_profile(self.world.g, r1)
        cargo = round(rng.uniform(0.5, min(6.0, self.board.max_cargo_kg)), 1) if src.kind is Kind.PARCEL else 0.0
        o = self.board.make_order(src, cargo_kg=cargo, tag=tag, profile=p1 + p2)
        job = Job(o, pickup, drop, round(sum(l for l, _ in p1)), round(leg), round(ascent(p1 + p2)), r2)
        self.jobs[o.id] = job
        return job

    def retime(self, job: Job, here: int, first_m: float = 0.0, r1=None) -> None:
        """A distância, a subida e o prazo contados de onde o atleta está agora."""
        r1 = self._route(here, job.pickup.junction) if r1 is None else r1
        if r1 is None or not job.route or job.order.state is not State.OFFERED:
            return
        p1 = [(first_m, 0.0)] * (first_m > 0) + route_profile(self.world.g, r1)
        p2 = route_profile(self.world.g, job.route)
        job.to_pickup_m, job.ascent_m = round(sum(l for l, _ in p1)), round(ascent(p1 + p2))
        self.board.retime(job.order, p1 + p2)

    def warm(self, x: float, y: float, stop=lambda: False) -> None:
        """Conta já o tempo das ruas à volta (noutra linha de execução): as primeiras rotas longas
        não fazem o jogo esperar."""
        g, r = self.world.g, self.radius_m * 1.2
        near = []
        for e in list(g.edges.values()):
            a = g.junctions[e.a]
            d = math.dist((a.x, a.y), (x, y))
            if d < r and (e.allows(self.sport, True) or e.allows(self.sport, False)):
                near.append((d, e))
        near.sort(key=lambda t: t[0])
        for i, (_, e) in enumerate(near):
            for fwd in (True, False):
                if (e.id, fwd) not in self._costs and e.allows(self.sport, fwd):
                    self._costs[(e.id, fwd)] = edge_time(self.mover, e, fwd, 0.75)
            if i % 100 == 0:
                if stop():
                    return
                time.sleep(0.001)

    def hide(self, job: Job) -> None:
        """Uma surpresa da rua: existe, mas não está no telemóvel."""
        self._drop(job.order.id)

    def unhide(self, job: Job) -> None:
        self.board.orders[job.order.id] = job.order
        self.jobs[job.order.id] = job

    # ------------------------------------------------------------ ciclo de vida
    def accept(self, oid: str, now: float) -> Job:
        self.board.accept(oid, now)
        return self.jobs[oid]

    def force_job(self, src: missions.Source, pickup: Stop, dropoff: Stop, cargo_kg: float, now: float) -> Job:
        """Um pedido dado de fora (o desafio de entrega): já aceite e recolhido aqui, na loja."""
        r = self._route(pickup.junction, dropoff.junction) or []
        prof = route_profile(self.world.g, r) if r else None
        crow = math.dist((pickup.x, pickup.y), (dropoff.x, dropoff.y))
        o = self.board.make_order(src, route_m=max(100.0, crow), cargo_kg=min(cargo_kg, self.board.max_cargo_kg),
                                  tag=f"desafio{len(self.jobs)}", profile=prof)
        job = Job(o, pickup, dropoff, 0, round(sum(l for l, _ in prof) if prof else crow),
                  round(ascent(prof) if prof else 0))
        self.jobs[o.id] = job
        for a in self.board.active():                  # o desafio vem primeiro
            self.board.abandon(a.id, now)
        self.board.accept(o.id, now)
        self.board.pick_up(o.id, now)
        return job

    def current(self) -> Job | None:
        """A missão que o GPS segue: a mais antiga em curso."""
        act = sorted(self.board.active(), key=lambda o: o.accepted_at or 0)
        return self.jobs[act[0].id] if act else None

    def arrive(self, x: float, y: float, now: float, at_junction: int | None = None,
               smoothness: float | None = None) -> list[str]:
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
                what = {Kind.FOOD: "a comida", Kind.EXPRESS: "a entrega expresso",
                        Kind.FERRY: "a carga"}.get(o.kind, f"a encomenda ({o.cargo_kg:g} kg)")
                msgs.append(f"Recolheste {what} em {job.pickup.name}. Leva a {job.dropoff.name}")
            else:
                d = self.board.deliver(o.id, now, smoothness=smoothness)
                self.profile.record_job(o.kind.value)
                self.done.append(self.job_view(job, now))
                extra = f" · {d.detail['temperature_c']:.0f} °C" if "temperature_c" in d.detail else ""
                if "smoothness" in d.detail:
                    extra = f" · remada {d.detail['smoothness'] * 100:.0f} % suave"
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
            "intensity_pct": round(o.intensity * 100), "bonus_xp": job.bonus_xp,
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
            "radius": {"value": self.radius, "km": {k: NEAR_M[self.sport] * x / 1000 for k, x in RADIUS_X.items()}},
            "slots": self.board.slots, "level": self.board.level,
            "offers": [self.job_view(self.jobs[o.id], now) for o in self.board.offers()],
            "active": [self.job_view(self.jobs[o.id], now)
                       for o in sorted(self.board.active(), key=lambda o: o.accepted_at or 0)],
            "done": self.done[-5:], "carried_kg": self.carried_kg,
            "paused": self.board.paused_since is not None,
        }


def _street_name(g, jid: int, sport: str) -> str:
    """A rua com nome desta interseção, ou de uma vizinha (caminhos e becos não têm nome)."""
    seen, frontier = {jid}, [jid]
    for _ in range(3):
        nxt = []
        for j in frontier:
            for e, f in g.outgoing(j, sport):
                if e.name:
                    return e.name
                k = g.end_of(e, f)
                if k not in seen:
                    seen.add(k)
                    nxt.append(k)
        frontier = nxt
    return ""


__all__ = ["Courier", "Job", "Stop", "BoardError"]
