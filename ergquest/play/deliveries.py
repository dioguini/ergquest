"""Entregas no mundo 3D: o telemóvel de pedidos (`OrderBoard`) ligado às ruas reais.

Por modalidade: de bicicleta, comida (🍲) e encomendas (📦) de restaurantes e lojas;
a correr, entregas expresso (💊 farmácias e floristas); a remar, carga entre docas
(⚓), em que conta também a suavidade das remadas.

* **Onde se recolhe:** cada bairro (quadrícula de 1,5 km) tem os seus
  estabelecimentos fictícios, cada um sempre no mesmo restaurante (ou café, para as
  encomendas) do mapa. Quantos estão abertos segue a regra de progressão
  (`Profile.available_sources`): começa-se com um de cada tipo por bairro e abrem
  mais com trabalhos feitos e com o nível.
* **Um pedido por zona de treino:** há sempre um de cada, de Z2 a Z6 (ver `game/esforco.py`). A zona
  decide a distância (o tempo que se aguenta nela), o prazo e a que ritmo a comida arrefece.
* **Para onde se leva:** uma porta numa rua aberta a essa distância; no rio, uma doca ou um barco.
* **À medida que se anda:** as ofertas seguem o atleta. As que ficam para trás (ou fora do
  raio de procura) saem e entram outras da zona onde ele está agora; as que ainda servem
  ficam, com a distância e o prazo acertados. O raio pode ser alargado (×2, ×4).
* **Prazo:** até à recolha, com folga, para ir com calma; da recolha à entrega, o tempo que
  *este* atleta leva no fundo da zona, com as rampas, o vento e a carga. Conta da recolha.
* **No caminho:** o GPS leva à recolha e depois à entrega; a comida arrefece desde a
  recolha; as encomendas pesam na bicicleta. Ao chegar, as estrelas.

O relógio (`now`) é o do jogo: em pausa o prazo congela e a comida quase não arrefece.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ..game import errands, missions
from ..game.cities import Sport
from ..game.esforco import EASY, EFFORTS, HARD, ZONES, Meter
from ..game.missions import BoardError, Kind, OrderBoard, State, food_temperature
from ..game.progression import Profile
from ..shared.movement import Bike, Rower, Runner, ascent, time_for
from ..world.navigation import edge_time, fastest_route, fastest_routes, path_back, reachable, route_profile
from .clientes import client_key
from .world import World

CELL_M = 1500.0                     # um "bairro"
ARRIVE_M = 25.0
OFFERS = {"perto": 5, "medio": 5, "longe": 6}         # um por zona de treino; o que sobra é à sorte
RADIUS_X = {"perto": 1, "medio": 2, "longe": 4}     # o raio de procura, em vezes NEAR_M
REFRESH_AFTER_M = 1200.0            # ao fim disto sem novidades, a oferta mais longe dá lugar a outra
AWAY_M = {"bike": 600, "run": 350, "row": 900}      # afastou-se isto de uma oferta: ficou para trás
PICKUP_KINDS = {Kind.FOOD: ("restaurant", "fast_food"), Kind.PARCEL: ("cafe",),
                Kind.EXPRESS: ("cafe", "fast_food"), Kind.FERRY: ("dock",)}
SPORT_KINDS = {"bike": (Kind.FOOD, Kind.PARCEL), "run": (Kind.EXPRESS,), "row": (Kind.FERRY,)}
DROP_M = {"bike": (1000, 3500), "run": (500, 2000), "row": (800, 4000)}
COAST_PCT = -3.0                    # daqui para baixo não se consegue pôr a potência toda
HARD_NEAR_M = {"bike": 1300, "run": 600, "row": 1600}      # a recolha de um esforço duro é ali perto
REST_S = {2: 90, 3: 120, 4: 150, 5: 180, 6: 150}               # num turno, a recuperação antes de cada esforço
MISS_MAX = {2: .75, 3: .65, 4: .45, 5: .4, 6: .4}      # nas zonas pequenas aceita-se um esforço mais curto
COAST_MAX = {2: .5, 3: .35, 4: .22, 5: .12, 6: .08}  # quanto do esforço (em tempo) pode ser a descer assim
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
    meter: Meter | None = None                      # o tempo na zona, desde a recolha
    story: dict | None = None                       # o capítulo de uma história (clientes.py)
    client: str | None = None                       # quem é o cliente (None: não se guarda)
    weather_pct: float = 0.0                        # o XP a mais por andar com mau tempo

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
        self.env = None                     # o vento e a corrente (ambiente.py): entram nos prazos
        self.zone_plan: list[int] | None = None        # um turno só pede estas zonas
        self.clients = None                 # os clientes habituais (clientes.py)
        self.threshold = {"bike": profile.ftp_w, "run": profile.run_threshold_mps, "row": profile.row_ftp_w}[sport]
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
        """Desafios de entrega: uma porta (ou doca) à distância de um desafio, igual para todos."""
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

    def seconds(self, route, intensity: float, extra_kg: float = 0.0, mover=None, first_m: float = 0.0) -> float:
        """Quanto este atleta leva a fazer `route` a esta intensidade, com as rampas, o vento e a corrente."""
        mover, g, env = mover or self.mover, self.world.g, self.env
        t = first_m / max(mover.speed_at(intensity, 0.0, extra_kg), 0.1) if first_m > 0 else 0.0
        if env is None:
            return t + time_for(mover, route_profile(g, route), intensity, extra_kg)
        for eid, fwd in route:
            e = g.edges[eid]
            head, flow = env.on(e, fwd)
            for ln, gr in e.profile_dir(fwd):
                t += ln / max(mover.speed_at(intensity, gr, extra_kg, head, flow), 0.1)
        return t

    def _coasting(self, route, intensity: float) -> float:
        """A parte do tempo passada em descidas onde não dá para fazer a potência toda."""
        down = total = 0.0
        for ln, gr in route_profile(self.world.g, route):
            t = ln / max(self.mover.speed_at(intensity, gr), 0.1)
            total += t
            down += t if gr < COAST_PCT else 0.0
        return down / total if total else 0.0

    def effort_leg(self, pickup: Stop, zone: int, rng, extra_kg: float = 0.0, mover=None, cap_s: float | None = None):
        """(entrega, caminho) para um esforço desta zona a partir da recolha, ou None. Das portas a que
        se chega no tempo da zona, a que melhor serve: sem grandes descidas pelo meio."""
        m, e = mover or self.mover, EFFORTS[self.sport][zone]
        lo, hi = e.secs
        if cap_s is not None and cap_s < hi:                            # um turno a acabar: mais curto
            lo, hi = min(lo, cap_s * 0.5), cap_s
        # as contas das ruas são a 75 %: passa-se o tempo da zona para essa escala
        k = m.speed_at(e.target, 0.0, extra_kg) / self.mover.speed_at(0.75, 0.0)
        far, prev = reachable(self.world.g, pickup.junction, self.mover, hi * k * 1.05, self.access, self._costs)
        spots = [(t, j) for j, t in far.items() if j != pickup.junction and self._open(j)]
        if not spots:
            return None
        inside = [j for t, j in spots if lo * k <= t <= hi * k * 0.95]
        if self.sport == "row" and zone <= 4:                         # as cargas maiores vão para outra doca
            inside = [j for j in inside if self.world.g.junctions[j].dock] or inside
        short = not inside                                           # a zona aberta não dá para mais: o mais longe possível
        if short:
            spots.sort(key=lambda s: abs(s[0] - lo * k))
            inside = [j for _, j in spots[:6]]
        best = None
        for jid in rng.sample(sorted(inside), min(6, len(inside))):
            route = path_back(prev, pickup.junction, jid)
            t = self.seconds(route, e.target, extra_kg, mover)
            miss = max(0.0, lo - t) / lo + max(0.0, t - hi) / hi + max(0.0, self._coasting(route, e.target) - COAST_MAX[zone])
            if best is None or miss < best[0]:
                best = (miss, jid, route)
            if miss <= 0:
                break
        if best[0] > MISS_MAX[zone] or not self.inside(best[2], stops=(best[1],)):
            return None
        return self._drop_stop(best[1], rng), best[2]

    def _drop_stop(self, jid: int, rng) -> Stop:
        if self.sport != "row" or self.world.g.junctions[jid].dock:
            return self._stop(jid, rng=rng) if self.sport != "row" else self._stop(jid)
        j = self.world.g.junctions[jid]                                 # no meio da água: um barco à espera
        at = self._landmark(j.x, j.y, "Cais").removeprefix("Cais perto de ").removeprefix("Cais de ")
        return Stop(jid, f"Barco de {rng.choice(errands.NPC_NAMES)}", f"ao largo de {at}", j.x, j.y, 0.0)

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
        zones = self.missing_zones()
        if self.zone_plan is None:
            while len(self.board.offers()) + len(zones) < OFFERS[self.radius]:
                zones.append(_rng("zona", self.board.round, len(zones)).choice(ZONES))
        want = min(most, len(zones))
        if want <= 0:
            return []
        self.board.round += 1
        rng = _rng("ofertas", self.board.player_id, self.board.round, int(x // 100), int(y // 100))
        have = {o.source.id for o in self.board.orders.values() if o.state is not State.DONE}
        doors = {self.jobs[o.id].pickup.junction for o in self.board.orders.values() if o.id in self.jobs}
        cands = [c for c in self.sources_near(x, y) if c[0].id not in have and c[1].junction not in doors]
        rng.shuffle(cands)
        if self.clients is not None:                   # os clientes habituais primeiro (mas nem sempre)
            cands.sort(key=lambda c: -self.clients.level(c[0].id) if rng.random() < 0.6 else 0)
        if self.radius != "perto":                     # raio maior: metade das ofertas vem mesmo de mais longe
            near = [c for c in cands if math.dist((c[1].x, c[1].y), (x, y)) < NEAR_M[self.sport]]
            far = [c for c in cands if c not in near]
            mixed = [c for pair in zip(far, near) for c in pair]
            cands = mixed + [c for c in far + near if c not in mixed]
        made: list[Job] = []
        for zone in zones:                             # um pedido para cada zona em falta
            if len(made) >= want:
                break
            for n in range(8):
                # para um esforço duro, uma recolha ali perto (senão era mais caminho do que esforço)
                cap = HARD_NEAR_M[self.sport] * (1.6 if zone == 4 else 1) * RADIUS_X[self.radius] ** 0.5 if zone >= 4 else math.inf
                k = next((i for i, c in enumerate(cands) if math.dist((c[1].x, c[1].y), (x, y)) <= cap), None)
                if k is not None and n < 4:
                    src, spot = cands.pop(k)
                    pick = self._stop(spot.junction, src.name)
                else:                                  # sem mais lojas por aqui: alguém da rua (ou do rio)
                    got = self._neighbour(rng, x, y, doors | {j.pickup.junction for j in made}, min(cap, NEAR_M[self.sport]) * 0.7)
                    if got is None:
                        break
                    src, pick = got
                job = self.make_job(src, pick, here, first_m, rng, f"z{zone}", zone=zone)
                if job is not None:
                    job.near = math.dist((job.pickup.x, job.pickup.y), (x, y))
                    made.append(job)
                    break
                if not src.id.startswith("vizinho") and zone != zones[-1]:
                    cands.append((src, spot))          # não deu para esta zona: pode servir para outra
        if made:
            self._offer_xy = (x, y)
        return made

    def missing_zones(self) -> list[int]:
        """As zonas de treino sem um pedido à espera."""
        have = [o.zone for o in self.board.offers()]
        return [z for z in (self.zone_plan or ZONES) if z not in have]

    def _neighbour(self, rng, x: float, y: float, taken, far: float) -> tuple[missions.Source, Stop] | None:
        """Quando não há lojas livres: a casa (ou o barco) de alguém ali perto."""
        g = self.world.g
        for _ in range(8):
            d, ang = rng.uniform(min(150, far / 2), far), rng.uniform(0, 2 * math.pi)
            j = g.nearest(x + d * math.cos(ang), y + d * math.sin(ang), self.sport, within=250,
                          where=lambda j: self._open(j.id) and j.id not in taken)
            if j is None:
                continue
            return self._someone(j.id, rng)
        return None

    def _someone(self, jid: int, rng) -> tuple[missions.Source, Stop]:
        kind = {"bike": Kind.PARCEL, "run": Kind.EXPRESS, "row": Kind.FERRY}[self.sport]
        pick = self._drop_stop(jid, rng)
        pick.name = f"{'Barco' if self.sport == 'row' else 'Casa'} de {rng.choice(errands.NPC_NAMES)}"
        return missions.Source(f"vizinho.{jid}", pick.name, kind, "lisboa", "rua"), pick

    def shift_job(self, zone: int, x: float, y: float, here: int, first_m: float, cap_s: float, rng) -> Job | None:
        """O pedido seguinte de um turno: na zona pedida, com a recolha ao tempo de recuperar (REST_S)."""
        self.board.round += 1
        k = self.mover.speed_at(EASY[self.sport], 0.0) / self.mover.speed_at(0.75, 0.0)
        want = max(20.0, REST_S[zone] * k - first_m / self.mover.speed_at(0.75, 0.0))
        far, _ = reachable(self.world.g, here, self.mover, want * 1.8, self.access, self._costs)
        shops = {spot.junction: src for src, spot in self.sources_near(x, y, HARD_NEAR_M[self.sport] * 1.5)
                 if spot.junction in far and spot.junction != here}
        near = sorted((j for j in far if j != here and self._open(j)), key=lambda j: abs(far[j] - want) - 40 * (j in shops))
        picks = near[:3] + (rng.sample(near[3:12], min(4, len(near[3:12]))) if len(near) > 3 else [])
        for n, j in enumerate(picks):
            if j in shops:
                src, pick = shops[j], self._stop(j, shops[j].name)
            else:
                src, pick = self._someone(j, rng)
            job = self.make_job(src, pick, here, first_m, rng, f"turno{self.board.round}.{n}", zone=zone, cap_s=cap_s)
            if job is not None:
                return job
        return None

    def make_job(self, src: missions.Source, pickup: Stop, here: int, first_m: float, rng, tag: str = "s",
                 zone: int | None = None, cap_s: float | None = None) -> Job | None:
        """Um pedido desta origem para treinar a zona `zone` (à sorte, se não vier dita), ou None se não der."""
        zone = zone or rng.choice(ZONES)
        r1 = self._route(here, pickup.junction)
        if r1 is None or not self.inside(r1, stops=(pickup.junction,)):
            return None                                                   # nunca fora da área do nível
        cargo = round(rng.uniform(0.5, min(6.0, self.board.max_cargo_kg)), 1) if src.kind is Kind.PARCEL else 0.0
        got = self.effort_leg(pickup, zone, rng, extra_kg=cargo, cap_s=cap_s)
        if got is None:
            return None
        drop, r2 = got
        p2 = route_profile(self.world.g, r2)
        p1 = [(first_m, 0.0)] * (first_m > 0) + route_profile(self.world.g, r1)
        o = self.board.make_effort_order(
            src, zone, lambda part, i: self.seconds(r2, i, cargo) if part == "esforco" else
            self.seconds(r1, i, first_m=first_m), sum(l for l, _ in p1 + p2), cargo, tag)
        job = Job(o, pickup, drop, round(sum(l for l, _ in p1)), round(sum(l for l, _ in p2)), round(ascent(p1 + p2)), r2)
        job.client = client_key(src.id, src.name)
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
        o = job.order
        if o.zone:
            o.route_m = sum(l for l, _ in p1 + p2)
            self.board.set_approach(o, self.seconds(r1, EASY[self.sport], first_m=first_m))
        else:
            self.board.retime(o, p1 + p2)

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
        job = self.jobs[oid]
        job.weather_pct = self.env.xp_pct if self.env is not None else 0.0
        return job

    def crowded(self, job: Job) -> str | None:
        """Porque é que este pedido não se junta aos que já estão em curso (None: cabe)."""
        act = self.board.active()
        if act and max(o.zone or 0 for o in act + [job.order]) >= HARD:
            return "um esforço em Z5 ou Z6 faz-se sozinho: um pedido de cada vez"
        return None

    def measure(self, dt: float, intensity: float | None, grade: float) -> None:
        """O tempo na zona dos pedidos que vão na mala."""
        for o in self.board.active():
            m = self.jobs[o.id].meter if o.id in self.jobs else None
            if m is not None and o.state is State.PICKED_UP and self.board.paused_since is None:
                m.tick(dt, intensity, grade)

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
                if o.zone:
                    job.meter = Meter(o.effort)
                    msgs.append(f"Recolheste {what}. Agora {o.effort.label}: {_mmss(o.effort_limit_s)} até {job.dropoff.name} "
                                f"({o.effort.range_text(self.sport, self.threshold)})")
                    if self.clients is not None and (hi := self.clients.hello(job.client)):
                        msgs.append(f"🤝 {job.pickup.name}: «{hi}»")
                else:
                    msgs.append(f"Recolheste {what} em {job.pickup.name}. Leva a {job.dropoff.name}")
            else:
                d = self.board.deliver(o.id, now, smoothness=smoothness, zone_share=job.meter.share if job.meter else None)
                self.profile.record_job(o.kind.value)
                self.done.append(self.job_view(job, now))
                extra = f" · {d.detail['temperature_c']:.0f} °C" if "temperature_c" in d.detail else ""
                if "smoothness" in d.detail:
                    extra = f" · remada {d.detail['smoothness'] * 100:.0f} % suave"
                if "zone_share" in d.detail:
                    extra += f" · Z{o.zone}: {d.detail['zone_share'] * 100:.0f} % na zona"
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
        if o.zone:
            v["effort"] = {**o.effort.view(self.sport, self.threshold), "secs": round(o.effort_s),
                           "limit_s": round(o.effort_limit_s), "approach_s": round(o.approach_limit_s),
                           **(job.meter.view() if job.meter else {})}
        if self.clients is not None and (known := self.clients.view_of(job.client)):
            v["client"] = known
        if job.story:
            v["story"] = {k: job.story[k] for k in ("title", "n", "of")}
        if job.weather_pct:
            v["weather_pct"] = round(job.weather_pct * 100)
        if o.state in (State.ACCEPTED, State.PICKED_UP):
            limit = o.approach_limit_s if o.zone and o.state is State.ACCEPTED else o.deadline_s
            v["left_s"] = round(limit - o.elapsed(now))
        if o.kind is Kind.FOOD and o.picked_at is not None:
            end = o.finished_at if o.finished_at is not None else now
            v["temperature_c"] = round(food_temperature(end - o.picked_at - o.hot_paused_s, o.hot_paused_s,
                                                        o.cooling or self.board.diff.cooling), 1)
        if o.state is State.DONE:
            v["stars"] = o.stars
            v["detail"] = o.detail
            v["minutes"] = round(o.elapsed(now) / 60, 1)
        return v

    def state(self, now: float) -> dict:
        return {
            "radius": {"value": self.radius, "km": {k: NEAR_M[self.sport] * x / 1000 for k, x in RADIUS_X.items()}},
            "slots": self.board.slots, "level": self.board.level,
            "offers": [self.job_view(self.jobs[o.id], now) for o in sorted(self.board.offers(), key=lambda o: o.zone or 0)],
            "active": [self.job_view(self.jobs[o.id], now)
                       for o in sorted(self.board.active(), key=lambda o: o.accepted_at or 0)],
            "done": self.done[-5:], "carried_kg": self.carried_kg,
            "paused": self.board.paused_since is not None,
        }


def _mmss(s: float) -> str:
    s = max(0, round(s))
    return f"{s // 60}:{s % 60:02d}"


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
