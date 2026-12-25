"""Serviços no mundo 3D, além das entregas: táxi, recados, perseguições e salvamentos.

Aparecem no telemóvel, por baixo dos pedidos de entrega, e só se faz um de cada vez
(nem ao mesmo tempo que uma entrega). Tudo dentro da área do nível, como as entregas.

* **Táxi** (bicicleta: 🛺 riquexó, a partir do nível 8; remo: bote-táxi, nível 12; os
  dois pedem a licença, que exige também Robustez 0,30, do ginásio):
  vais buscar o passageiro e levá-lo a um sítio conhecido. O riquexó (ou o bote) é
  mais pesado e tem mais arrasto; os passageiros e a bagagem somam-se à massa. As
  estrelas são pela pontualidade e por não ir mais devagar do que a pé nas subidas.
  Travagens e curvas não contam: num rolo não se simulam.
* **Recado** (bicicleta e corrida): um vizinho pede para passares por duas ou três
  lojas e levares o que lá houver a casa dele. A ordem é tua; o GPS sugere a loja
  mais perto. Cada compra pesa na bicicleta (ou na mochila). Casa no fim. Outros recados são
  **urgentes**: vai dizer (ou levar) uma coisa a alguém, já — curtos, em Z4, Z5 ou Z6.

Cada serviço treina uma zona (ver `game/esforco.py`): o táxi e as voltas às lojas em Z2 a Z4,
os recados urgentes em Z4 a Z6, a perseguição ao limiar e o salvamento acima dele.
* **Perseguição** (bicicleta e corrida): um ladrão foge para um sítio a 2–5 km. Foge
  ao teu ritmo de limiar (92–102 %, com o nível) e faz arrancadas, anunciadas 5 s antes
  (na passadeira és tu que carregas no «+»). Apanhas se o alcançares; foge se chegar
  ao destino ou se a diferença passar dos 300 m (só depois de 1,5 min de perseguição; a
  descer, o ladrão não passa dos 54 km/h de bicicleta nem dos 23 km/h a correr).
* **Salvar uma vida** (remo): alguém caiu ao rio a 400–1500 m. Tens de lá chegar antes do
  barco dos bombeiros (um prazo curto, ao teu ritmo de limiar ou acima); a pessoa agarra-se
  ao barco (+75 kg de arrasto) e levas-la à doca mais perto.

Perseguições e salvamentos são **raros** (cerca de 1 procura em 3) porque pedem tudo: são
também uma avaliação da capacidade aeróbia (o melhor esforço de 5 min dá uma estimativa do
VO2máx, ver `ergquest.training.aerobia`).

O relógio é o do jogo (em pausa, tudo para).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..game import errands, missions, taxi
from ..game.esforco import EASY, EFFORTS, START_S, Meter, blend, zone_score
from ..shared.movement import PEDICAB, WATER_TAXI, WALK_MPS, Bike, Rower, ascent, time_for
from ..world.navigation import route_profile
from .clientes import client_key
from .deliveries import ARRIVE_M, AWAY_M, RADIUS_X, Courier, Stop

VEHICLE = {"bike": PEDICAB, "row": WATER_TAXI}
TAXI_LEVEL = {s: taxi.LICENSES[v.id][0] for s, v in VEHICLE.items()}      # a licença pede também Robustez
SPORT_QUESTS = {"bike": ("taxi", "recado", "perseguicao"), "run": ("recado", "perseguicao"),
                "row": ("taxi", "salvamento")}
ICON = {"taxi": "🛺", "recado": "📝", "perseguicao": "🚨", "salvamento": "🛟"}
NAMES = {"taxi": "Táxi", "recado": "Recado", "perseguicao": "Apanhar o ladrão", "salvamento": "Salvar uma vida"}
RARE = ("perseguicao", "salvamento")   # pedem tudo: aparecem mais raramente (e avaliam a capacidade aeróbia)
RARE_P = 0.35
RESCUE_M = (400, 1500)
VICTIM_KG = 75.0
TAXI_KM = {"bike": (1500, 5000), "row": (1500, 5000)}
ESCAPE_KM = {"bike": (2500, 5000), "run": (1500, 3500)}
CATCH_M = 6.0                      # apanhado: a menos disto (o ladrão é uma figura, não um ponto)
ESCAPE_GAP_M = 300.0
WARN_S = 5.0
BURST = {"bike": 1.45, "run": 1.25}            # arrancada: fração do limiar
THIEF_MAX_MPS = {"bike": 15.0, "run": 6.5}     # a descer, o ladrão também trava (ruas da cidade)
ESCAPE_AFTER_S = 90.0                          # a diferença só o deixa fugir depois de 1,5 min de perseguição
ERRAND_SHOPS = ("restaurant", "fast_food", "cafe")
# recados com várias paragens (kg < 0: algo que se leva de casa e se deixa lá)
ERRAND_TEMPLATES = tuple(t for t in errands.TEMPLATES if len(t[1]) >= 2) + (
    ("Passa na padaria, no talho e na frutaria — está tudo pago.", [("Padaria", 1.0), ("Talho", 1.5), ("Frutaria", 2.5)]),
    ("Vai à farmácia pelos remédios e à drogaria buscar lâmpadas.", [("Farmácia", 0.4), ("Drogaria", 0.8)]),
    ("Devolve estes livros à biblioteca e traz-me o jornal do quiosque.", [("Biblioteca", -1.5), ("Quiosque", 0.3)]),
    ("Preciso de pão, de peixe e de uma garrafa de gás pequena.", [("Padaria", 1.0), ("Peixaria", 1.2), ("Drogaria", 3.0)]),
    ("Leva o casaco à lavandaria e passa na mercearia pela fruta.", [("Lavandaria", -1.2), ("Mercearia", 2.0)]),
)

# recados urgentes ({b}: quem os recebe)
URGENT = (
    "Corre a dizer a {b} que o jantar está na mesa!",
    "{b} saiu sem as chaves: leva-lhas antes que feche a porta!",
    "O comboio de {b} sai daqui a nada e o bilhete ficou aqui!",
    "Avisa {b} de que a reunião mudou de sala: começa já!",
    "O bolo está pronto: diz a {b} que chegue antes dos convidados!",
    "{b} deixou aqui os óculos e vai agora para o palco!",
    "Diz a {b} que a água do aquário está a transbordar!",
)


@dataclass
class Quest:
    id: str
    kind: str                       # taxi, recado, perseguicao, salvamento
    title: str
    text: str
    stops: list[Stop]               # táxi: [recolha, destino]; recado: [lojas…, casa]; perseguição: [fuga]
    kg: list[float]                 # recado: o peso de cada loja; táxi: [0, passageiros + bagagem]
    km: float
    ascent_m: float
    deadline_s: float
    expected_s: float
    intensity: float                # fração do limiar para o prazo
    state: str = "offered"          # offered, active, done, failed
    accepted_at: float | None = None
    paused_s: float = 0.0
    visited: list[int] = field(default_factory=list)
    passengers: list[tuple[str, float, float]] = field(default_factory=list)   # (nome, kg, bagagem)
    crawl_s: float = 0.0
    stars: int | None = None
    detail: dict = field(default_factory=dict)
    # perseguição
    path: list[tuple[int, bool]] = field(default_factory=list)
    path_m: float = 0.0
    thief_s: float = 0.0
    gap_m: float | None = None
    next_burst: float = 0.0
    burst_end: float = -1.0
    warned: bool = False
    seed: int = 0
    near: float = math.inf          # o mais perto que o atleta já esteve da origem
    bonus_xp: int = 0               # só nas surpresas da rua
    zone: int | None = None         # a zona de treino do serviço
    approach_s: float = 0.0         # até ao passageiro (ou a quem dá o recado), com calma
    approach_limit_s: float = 0.0
    effort_s: float = 0.0           # daí para a frente, no alvo da zona
    effort_limit_s: float = 0.0
    urgent: bool = False            # recado urgente: levar (ou dizer) uma coisa a alguém, já
    meter: Meter | None = None
    weather_pct: float = 0.0
    sample0: int = 0                # a amostra da volta quando começou (para a avaliação aeróbia)

    def elapsed(self, now: float, paused_since: float | None = None) -> float:
        if self.accepted_at is None:
            return 0.0
        end = paused_since if paused_since is not None else now
        return max(0.0, end - self.accepted_at - self.paused_s)


class Quests:
    """Os serviços de um jogador numa volta (usa o `Courier` para os sítios e as rotas)."""

    def __init__(self, courier: Courier, open_all: bool = False):
        self.c = courier
        self.sport = courier.sport
        self.level = courier.profile.level_in(self.sport)
        self.open_all = open_all
        self.offers: list[Quest] = []
        self.active: Quest | None = None
        self.done: list[dict] = []
        self.failed = 0
        self.paused_since: float | None = None
        self.no_penalty = False             # num desafio: perder não é abandonar
        self._round = 0
        self._offer_xy: tuple[float, float] | None = None

    # ------------------------------------------------------------ o que há
    def kinds(self) -> list[str]:
        out = []
        for k in SPORT_QUESTS.get(self.sport, ()):
            if k == "taxi" and not self.open_all and not taxi.can_drive(
                    VEHICLE[self.sport], self.level, self.c.profile.robustness)[0]:
                continue
            out.append(k)
        return out

    def locked(self) -> list[str]:
        """O que ainda não se pode fazer, para o telemóvel dizer porquê (a licença: nível e Robustez)."""
        if "taxi" in SPORT_QUESTS.get(self.sport, ()) and "taxi" not in self.kinds():
            veh = VEHICLE[self.sport]
            lvl, rob = taxi.LICENSES[veh.id]
            need = []
            if self.level < lvl:
                need.append(f"nível {lvl}")
            if self.c.profile.robustness < rob:
                need.append(f"Robustez {rob:.2f}".replace(".", ",") + " (ginásio)")
            return [f"{veh.name}: licença a partir de " + " e ".join(need)]
        return []

    @property
    def diff(self):
        return missions.difficulty(self.level)

    def _mover(self, vehicle=None):
        m = self.c.mover
        if vehicle is not None and isinstance(m, Bike):
            return Bike(m.weight_kg, m.ftp_w, vehicle)
        if vehicle is not None and isinstance(m, Rower):
            return Rower(m.weight_kg, m.ftp_w, vehicle)
        return m

    def needs_offers(self, x: float, y: float) -> bool:
        if self.active is not None:
            return False
        return not self.offers or self._offer_xy is None or math.dist(self._offer_xy, (x, y)) > 1200

    @staticmethod
    def origin(q: Quest) -> Stop:
        """Onde o serviço começa: o passageiro, a primeira loja, quem caiu à água, o sítio do roubo."""
        return q.detail.get("start") or q.stops[0]

    def refresh(self, x: float, y: float, here: int) -> list[Quest]:
        """Um serviço de cada tipo à volta do atleta (`here`: a interseção à frente)."""
        if self.active is not None:
            return []
        self.offers = []
        self._offer_xy = None
        return self.update(x, y, here)

    def update(self, x: float, y: float, here: int, first_m: float = 0.0, keep=()) -> list[Quest]:
        """O atleta andou: saem os serviços que ficaram para trás e entram outros da zona de agora.
        Os raros só se tiram à sorte outra vez 1200 m depois. Devolve os novos."""
        if self.active is not None:
            return []
        kept = []
        for q in self.offers:
            s = self.origin(q)
            d = math.dist((s.x, s.y), (x, y))
            q.near = min(q.near, d)
            if q.id in keep or d <= q.near + AWAY_M[self.sport] * (0.5 if q.kind in RARE else 1):
                kept.append(q)
        have = {q.kind for q in kept}
        draw = self._offer_xy is None or math.dist(self._offer_xy, (x, y)) > 1200
        todo = [k for k in self.kinds() if k not in have and (draw or k not in RARE)]
        if draw:
            self._offer_xy = (x, y)
        for q in kept:
            self.retime(q, here, first_m)
        made = self._draw(todo, x, y, here) if todo else []
        order = {k: i for i, k in enumerate(self.kinds())}
        self.offers = sorted(kept + made, key=lambda q: (not q.detail.get("npc"), order.get(q.kind, 9)))
        return made

    def _draw(self, kinds, x: float, y: float, here: int) -> list[Quest]:
        self._round += 1
        made = []
        for kind in kinds:
            if kind in RARE and not self.open_all and \
                    missions._rng("raro", kind, self.c.board.player_id, self._round).random() > RARE_P:
                continue
            rng = missions._rng("servico", kind, self.c.board.player_id, self._round, int(x // 100), int(y // 100))
            q = self.make(kind, rng, x, y, here)
            if q is not None:
                s = self.origin(q)
                q.near = math.dist((s.x, s.y), (x, y))
                made.append(q)
        return made

    # ------------------------------------------------------------ o caminho e o prazo, de onde o atleta está
    def legs(self, q: Quest, here: int) -> tuple[list[Stop], list[list[tuple[int, bool]]]]:
        """As paragens pela ordem do GPS e o caminho até cada uma, a partir da interseção `here`."""
        if q.kind == "perseguicao":
            s = q.detail.get("start")
            return ([s] if s else []) + q.stops, ([self.c._route(here, s.junction) or []] if s else []) + [q.path]
        stops = q.stops if q.kind != "recado" else self._shop_order(q.stops, here)
        out, cur = [], here
        for s in stops:
            out.append(self.c._route(cur, s.junction) or [])
            cur = s.junction
        return stops, out

    def _shop_order(self, stops: list[Stop], here: int) -> list[Stop]:
        """Recado: a loja mais perto primeiro, depois a seguinte, e casa no fim."""
        cur, todo, out = self.c.world.g.junctions[here], list(stops[:-1]), []
        while todo:
            s = min(todo, key=lambda s: math.dist((cur.x, cur.y), (s.x, s.y)))
            todo.remove(s)
            out.append(s)
            cur = self.c.world.g.junctions[s.junction]
        return out + [stops[-1]]

    def retime(self, q: Quest, here: int, first_m: float = 0.0) -> None:
        """Táxi e recado: a distância e o prazo contados de onde o atleta está agora."""
        if q.kind not in ("taxi", "recado") or q.state != "offered":
            return
        _, legs = self.legs(q, here)
        if not all(legs[1:]):
            return
        whole = [p for r in legs for p in route_profile(self.c.world.g, r)]
        self._set_effort(q, legs, first_m)
        q.km, q.ascent_m = round((first_m + sum(l for l, _ in whole)) / 1000, 2), round(ascent(whole))

    def make(self, kind: str, rng, x: float, y: float, here: int, tries: int = 3) -> Quest | None:
        """Um serviço deste tipo à volta de (x, y) (também para os desafios contra bots)."""
        make = {"taxi": self._taxi, "recado": self._any_errand, "perseguicao": self._chase,
                "salvamento": self._rescue}[kind]
        for _ in range(tries):
            q = make(rng, x, y, here)
            if q is not None:
                return q
        return None

    # ------------------------------------------------------------ geradores
    def _near_junction(self, rng, x: float, y: float, lo: float, hi: float) -> int | None:
        g = self.c.world.g
        for _ in range(10):
            d, ang = rng.uniform(lo, hi), rng.uniform(0, 2 * math.pi)
            if self.sport == "row":
                docks = [s for s in self.c._docks if self.c._open(s.junction)
                         and lo <= math.dist((s.x, s.y), (x, y)) <= hi]
                return rng.choice(sorted(docks, key=lambda s: s.junction)).junction if docks else None
            j = g.nearest(x + d * math.cos(ang), y + d * math.sin(ang), self.sport, within=250,
                          where=lambda j: self.c._open(j.id))
            if j is not None:
                return j.id
        return None

    def _landmark_stops(self, rng, x: float, y: float, lo: float, hi: float, n: int = 4,
                        bank_of: int | None = None) -> list[Stop]:
        """Sítios conhecidos (praças, miradouros, docas) a `lo`–`hi` m, por ordem aleatória.
        Em terra, só na mesma margem que `bank_of` (atravessar a ponte não é um serviço de bairro)."""
        bank = (self.c._zone(bank_of) or "?")[:1] if bank_of is not None else None
        same = (lambda jid: bank is None or (self.c._zone(jid) or "?")[:1] == bank)
        g = self.c.world.g
        if self.sport == "row":
            docks = sorted((d for d in self.c._docks if self.c._open(d.junction)
                            and lo <= math.dist((d.x, d.y), (x, y)) <= hi), key=lambda d: d.junction)
            rng.shuffle(docks)
            return [self.c._stop(d.junction) for d in docks[:n]]
        cands = sorted((nm, p) for nm, p in self.c.landmarks.items() if lo <= math.dist(p, (x, y)) <= hi)
        rng.shuffle(cands)
        out = []
        for name, (lx, ly) in cands:
            j = g.nearest(lx, ly, self.sport, within=400, where=lambda j: self.c._open(j.id) and same(j.id))
            if j is not None:
                out.append(self.c._stop(j.id, name.split(" (")[0]))
            if len(out) >= n:
                break
        jid = self._near_junction(rng, x, y, lo, hi)          # e uma rua qualquer, se os sítios conhecidos
        if jid is not None and same(jid):                     # ficarem do outro lado do rio
            out.append(self.c._stop(jid, rng=rng))
        return out

    def _taxi(self, rng, x, y, here, pj: int | None = None) -> Quest | None:
        vehicle = VEHICLE[self.sport]
        if pj is None:
            pj = self._near_junction(rng, x, y, 250, 1200 * RADIUS_X[self.c.radius])
        if pj is None:
            return None
        n = rng.randint(1, vehicle.seats)
        pax = [(nm, round(rng.uniform(45, 100)), round(rng.choice((0, 0, 5, 10, 18))))
               for nm in rng.sample(taxi.FIRST_NAMES, n)]
        pick = self.c._stop(pj, rng=rng)
        pick.name = f"{pax[0][0]}{' e mais ' + str(n - 1) if n > 1 else ''} · {pick.street or 'ali'}"
        r1 = self.c._route(here, pj)
        if r1 is None:
            return None
        for dest in self._landmark_stops(rng, pick.x, pick.y, *TAXI_KM[self.sport], n=2,
                                         bank_of=pj if self.sport != "row" else None):
            r2 = self.c._route(pj, dest.junction) if dest.junction != pj else None
            if not r2 or not self.c.inside(r1, r2, stops=(pj, dest.junction)):
                continue
            p1, p2 = route_profile(self.c.world.g, r1), route_profile(self.c.world.g, r2)
            if sum(l for l, _ in p2) <= TAXI_KM[self.sport][1] * 1.5:
                break                                         # a volta pela ponte não é um táxi de bairro
        else:
            return None
        extra = sum(k + b for _, k, b in pax)
        who = ", ".join(f"{nm} ({kg} kg{f' + {b} kg' if b else ''})" for nm, kg, b in pax)
        q = Quest(f"taxi-{self._round}-{pj}", "taxi", f"Táxi para {dest.name}",
                  f"{who} · {vehicle.name} ({vehicle.mass_kg:.0f} kg)", [pick, dest], [0.0, float(extra)],
                  round(sum(l for l, _ in p1 + p2) / 1000, 2), round(ascent(p1 + p2)), 0, 0, 0.0)
        q.passengers = pax
        # a zona sai do tamanho da viagem: as curtas são de quem tem pressa
        t = self.c.seconds(r2, EFFORTS[self.sport][3].target, extra, self._mover(vehicle))
        q.zone = 4 if t < 420 else 3 if t < 840 else 2
        self._set_effort(q, [r1, r2])
        return q

    def npc_errand(self, name: str, npc_id: int, x: float, y: float, here: int) -> Quest | None:
        """Um NPC acenou: o recado dele passa a ser o primeiro do telemóvel."""
        if self.active is not None or "recado" not in self.kinds():
            return None
        rng = missions._rng("aceno", self.c.board.player_id, npc_id, name, int(x // 50), int(y // 50))
        for _ in range(8):                                    # perto do rio, às vezes à primeira não dá
            q = (self._urgent if rng.random() < 0.5 else self._errand)(rng, x, y, here, npc=name)
            if q is not None:
                q.id = f"recado-npc-{npc_id}"
                q.title = f"👋 Recado de {name}"
                q.detail = {"npc": npc_id}
                q.near = math.dist((q.stops[0].x, q.stops[0].y), (x, y))
                self.offers = [q] + [o for o in self.offers if o.kind != "recado"]
                return q
        return None

    def _any_errand(self, rng, x, y, here) -> Quest | None:
        return (self._urgent if rng.random() < 0.55 else self._errand)(rng, x, y, here)

    def _urgent(self, rng, x, y, here, npc: str | None = None, zone: int | None = None) -> Quest | None:
        """Ir dizer (ou levar) uma coisa a alguém, já: um esforço curto em Z4, Z5 ou Z6."""
        aj = self._near_junction(rng, x, y, 60, 250 if npc else 900 * RADIUS_X[self.c.radius])
        r1 = self.c._route(here, aj) if aj is not None else None
        if r1 is None:
            return None
        zone = zone or rng.choice((4, 5, 5, 6))
        got = self.c.effort_leg(self.c._stop(aj, rng=rng), zone, rng)
        if got is None or not self.c.inside(r1, got[1], stops=(aj, got[0].junction)):
            return None
        a, b = rng.sample([n for n in errands.NPC_NAMES if n != npc], 2)
        a = npc or a
        frm, to = self.c._stop(aj, rng=rng), got[0]
        frm.name, to.name = f"{a} · {frm.street or 'ali'}", f"{b} · {to.street or 'ali'}"
        prof = route_profile(self.c.world.g, r1) + route_profile(self.c.world.g, got[1])
        q = Quest(f"recado-{self._round}-{aj}", "recado", f"Recado urgente de {a}", f"«{rng.choice(URGENT).format(b=b)}»",
                  [frm, to], [0.0, 0.0], round(sum(l for l, _ in prof) / 1000, 2), round(ascent(prof)), 0, 0, 0.0,
                  zone=zone, urgent=True)
        self._set_effort(q, [r1, got[1]])
        return q

    def _errand(self, rng, x, y, here, npc: str | None = None) -> Quest | None:
        g = self.c.world.g
        hj = self._near_junction(rng, x, y, 300, 1500 * (RADIUS_X[self.c.radius] if npc is None else 1))
        if hj is None:
            return None
        home = self.c._stop(hj, rng=rng)
        npc = npc or rng.choice(errands.NPC_NAMES)
        text, items = rng.choice(ERRAND_TEMPLATES)
        shops = [a for cell in self._cells(home.x, home.y) for a in self.c._anchors.get(cell, [])
                 if a.kind in ERRAND_SHOPS and 300 <= math.dist((a.x, a.y), (home.x, home.y)) <= 1600
                 and self.c._open(a.junction)]
        shops.sort(key=lambda a: a.junction)
        if len(shops) < len(items):
            return None
        picked = rng.sample(shops, len(items))
        stops = [self.c._stop(a.junction, f"{name} · {self.c._stop(a.junction, rng=rng).street or 'ali'}")
                 for (name, _), a in zip(items, picked)]
        if len({s.junction for s in stops} | {hj}) < len(stops) + 1:
            return None
        # o plano (para o prazo): a loja mais perto primeiro, depois a seguinte, e casa
        order, cur, todo, routes = [], here, list(range(len(stops))), []
        while todo:
            k = min(todo, key=lambda i: math.dist((g.junctions[cur].x, g.junctions[cur].y), (stops[i].x, stops[i].y)))
            r = self.c._route(cur, stops[k].junction)
            if r is None:
                return None
            routes.append(r)
            order.append(k)
            cur = stops[k].junction
            todo.remove(k)
        r = self.c._route(cur, hj)
        if r is None:
            return None
        routes.append(r)
        if not self.c.inside(*routes, stops=[s.junction for s in stops] + [hj]):
            return None
        prof = [p for r in routes for p in route_profile(g, r)]
        km = sum(l for l, _ in prof) / 1000
        if km > {"bike": 8.0, "run": 5.0}.get(self.sport, 8.0) * (1 + RADIUS_X[self.c.radius]) / 2:
            return None
        home.name = f"Casa de {npc} · {home.street or 'ali'}"
        q = Quest(f"recado-{self._round}-{hj}", "recado", f"Recado de {npc}", f"«{text}»", stops + [home],
                  [k for _, k in items] + [0.0], round(km, 2), round(ascent(prof)), 0, 0, 0.0)
        q.zone = 2 if self.c.seconds([s for r in routes for s in r], EFFORTS[self.sport][3].target) > 960 else rng.choice((2, 3))
        self._set_effort(q, routes)
        return q

    def _chase(self, rng, x, y, here) -> Quest | None:
        g = self.c.world.g
        sj = self._near_junction(rng, x, y, 60, 160)
        if sj is None or sj == here:
            return None
        start = self.c._stop(sj, rng=rng)
        r0 = self.c._route(here, sj)
        if r0 is None:
            return None
        for esc in self._landmark_stops(rng, start.x, start.y, *ESCAPE_KM[self.sport], n=2, bank_of=sj):
            path = self.c._route(sj, esc.junction) if esc.junction != sj else None
            if not path or not self.c.inside(r0, path, stops=(sj, esc.junction)):
                continue
            prof = route_profile(g, path)
            if sum(l for l, _ in prof) <= ESCAPE_KM[self.sport][1] * 1.4:
                break
        else:
            return None
        what = rng.choice(("uma mala", "um telemóvel", "uma bicicleta", "a carteira de uma turista", "um portátil"))
        q = Quest(f"perseguicao-{self._round}-{sj}", "perseguicao", f"Ladrão em fuga para {esc.name}",
                  f"Roubou {what} em {start.street or 'ali perto'}. Apanha-o antes de chegar a {esc.name}!",
                  [esc], [0.0], round(sum(l for l, _ in prof) / 1000, 2), round(ascent(prof)), 0, 0,
                  round(self._cruise(), 2), seed=rng.randint(0, 10 ** 6), zone=4)
        q.path = path
        q.path_m = sum(g.edges[e].length for e, _ in path)
        q.detail = {"start": start}
        return q

    def _rescue(self, rng, x, y, here) -> Quest | None:
        """Alguém caiu ao rio: um ponto da água a 400–1500 m e a doca mais perto dele."""
        g = self.c.world.g
        vj = None
        for _ in range(10):
            d, ang = rng.uniform(*RESCUE_M), rng.uniform(0, 2 * math.pi)
            j = g.nearest(x + d * math.cos(ang), y + d * math.sin(ang), "row", within=200,
                          where=lambda j: self.c._open(j.id) and not j.dock and j.id != here)
            if j is not None:
                vj = j.id
                break
        if vj is None:
            return None
        r1 = self.c._route(here, vj)
        if not r1:
            return None
        vx, vy = g.junctions[vj].x, g.junctions[vj].y
        best = None
        for dk in sorted((d for d in self.c._docks if self.c._open(d.junction) and d.junction != vj),
                         key=lambda d: math.dist((d.x, d.y), (vx, vy)))[:4]:
            r2 = self.c._route(vj, dk.junction)
            if not r2 or not self.c.inside(r1, r2, stops=(vj, dk.junction)):
                continue
            length = sum(l for l, _ in route_profile(g, r2))
            if best is None or length < best[0]:
                best = (length, dk, r2)
        if best is None:
            return None
        _, dk, r2 = best
        who = rng.choice(taxi.FIRST_NAMES)
        what = rng.choice(("caiu de um veleiro", "caiu do cais", "virou o caiaque", "escorregou da rampa",
                           "foi arrastado pela corrente"))
        victim = self.c._stop(vj, rng=rng)
        victim.name = f"{who} na água · {victim.street or 'no rio'}"
        dock = self.c._stop(dk.junction)
        p1, p2 = route_profile(g, r1), route_profile(g, r2)
        mover = self._mover()
        hold = time_for(mover, p1, self._rescue_intensity()) + 20
        d = self.diff
        leg2 = time_for(mover, p2, d.intensity * (1 - d.margin), VICTIM_KG)
        q = Quest(f"salvamento-{self._round}-{vj}", "salvamento", f"Salvar {who}",
                  f"{who} {what}. Chega lá antes dos bombeiros e leva-o a {dock.name}!",
                  [victim, dock], [0.0, VICTIM_KG], round(sum(l for l, _ in p1 + p2) / 1000, 2), 0,
                  round(hold + leg2), round(time_for(mover, p1, d.intensity) + time_for(mover, p2, d.intensity, VICTIM_KG)),
                  round(self._rescue_intensity(), 2), seed=rng.randint(0, 10 ** 6), zone=5)
        q.passengers = [(who, VICTIM_KG, 0)]
        q.detail = {"hold_s": round(hold), "leg2_s": round(leg2)}
        return q

    def _rescue_intensity(self) -> float:
        """O ritmo para chegar a tempo: do limiar (nível 1) a 108 % (nível 40)."""
        return 1.0 + 0.08 * min(self.level - 1, 39) / 39

    def _cells(self, x: float, y: float):
        from .deliveries import CELL_M
        ci, cj = int(x // CELL_M), int(y // CELL_M)
        return [(i, j) for i in range(ci - 1, ci + 2) for j in range(cj - 1, cj + 2)]

    def _cruise(self) -> float:
        return 0.92 + 0.10 * min(self.level - 1, 39) / 39

    # ------------------------------------------------------------ ciclo de vida
    def accept(self, qid: str, now: float, ride) -> Quest:
        if self.active is not None:
            raise ValueError("já tens um serviço em curso")
        q = next((o for o in self.offers if o.id == qid), None)
        if q is None:
            raise ValueError("esse serviço já não está disponível")
        self.retime(q, ride.nav.junction_ahead, ride.nav.remaining_on_edge)
        q.state, q.accepted_at = "active", now
        q.sample0 = len(getattr(ride, "samples", []))
        q.weather_pct = self.c.env.xp_pct if self.c.env is not None else 0.0
        if q.kind != "taxi" and not q.urgent:                          # estes são esforço do princípio ao fim
            q.meter = Meter(EFFORTS[self.sport][q.zone])
        self.active, self.offers = q, []
        if q.kind == "taxi":
            ride.vehicle = VEHICLE[self.sport]
            ride.say(f"🛺 {VEHICLE[self.sport].name} pronto. Vai buscar {q.passengers[0][0]} a {q.stops[0].street}")
        elif q.urgent:
            ride.say(f"📝 {q.title}: vai ter com {q.stops[0].name.split(' · ')[0]} com calma, que depois é a fundo")
        elif q.kind == "recado":
            ride.say(f"📝 {q.title}: passa por {', '.join(s.name.split(' · ')[0] for s in q.stops[:-1])} "
                     f"(pela ordem que quiseres) e leva tudo a casa")
        elif q.kind == "salvamento":
            # o prazo conta de onde estás agora (podes ter andado desde que o pedido chegou)
            r1 = self.c._route(ride.nav.junction_ahead, q.stops[0].junction) or []
            prof = route_profile(self.c.world.g, r1)
            first = ride.nav.remaining_on_edge
            hold = time_for(self._mover(), [(first, 0.0)] + prof, self._rescue_intensity()) + 20
            q.detail["hold_s"] = round(hold)
            q.deadline_s = round(hold + q.detail["leg2_s"])
            ride.say(f"🛟 {q.text} Tens {_mmss(hold)}")
        else:
            start = q.detail.pop("start")
            # o ladrão parte de onde roubou; a «vantagem» é o caminho até lá
            r0 = self.c._route(ride.nav.junction_ahead, start.junction) or []
            head = ride.nav.remaining_on_edge + sum(self.c.world.g.edges[e].length for e, _ in r0)
            q.detail = {"head_start_m": round(head)}
            rng = missions._rng("fuga", q.seed)
            q.next_burst = rng.uniform(20, 40)
            ride.say(f"🚨 {q.text}")
        return q

    def next_stop(self, ride) -> Stop | None:
        """Para onde o GPS leva agora."""
        q = self.active
        if q is None:
            return None
        if q.kind in ("taxi", "salvamento") or q.urgent:
            return q.stops[0] if not q.visited else q.stops[1]
        if q.kind == "perseguicao":
            return q.stops[0]
        left = [i for i in range(len(q.stops) - 1) if i not in q.visited]
        if not left:
            return q.stops[-1]
        x, y, _, _ = ride.position()
        return min((q.stops[i] for i in left), key=lambda s: math.dist((s.x, s.y), (x, y)))

    # ------------------------------------------------------------ esforço
    def _set_effort(self, q: Quest, legs, first_m: float = 0.0) -> None:
        """Os tempos do serviço na sua zona. Táxi e recado urgente: com calma até à origem, e o relógio
        do esforço começa aí. Volta às lojas: tudo na zona."""
        e, lvl, sp = EFFORTS[self.sport][q.zone], self.level, self.sport
        if q.kind == "taxi" or q.urgent:
            mover = self._mover(VEHICLE[sp]) if q.kind == "taxi" else self._mover()
            q.approach_s = self.c.seconds(legs[0], EASY[sp], 0.0, mover, first_m)
            q.approach_limit_s = q.approach_s * 1.35 + 30
            q.effort_s = self.c.seconds(legs[1], e.target, q.kg[1], mover)
            q.effort_limit_s = self.c.seconds(legs[1], e.floor_at(lvl), q.kg[1], mover) + START_S[sp]
        else:
            whole, carry = [s for leg in legs for s in leg], sum(abs(k) for k in q.kg) / 2
            q.approach_s = q.approach_limit_s = 0.0
            q.effort_s = self.c.seconds(whole, e.target, carry, first_m=first_m)
            q.effort_limit_s = self.c.seconds(whole, e.floor_at(lvl), carry, first_m=first_m) + START_S[sp] * len(q.stops)
        q.expected_s, q.deadline_s = round(q.approach_s + q.effort_s), round(q.approach_limit_s + q.effort_limit_s)
        q.intensity = round(e.target, 2)

    def load(self, q: Quest) -> tuple[float, float]:
        """(segundos, intensidade) deste serviço, para estimar o XP."""
        if q.zone and q.effort_s:
            return blend([(q.approach_s, EASY[self.sport]), (q.effort_s, EFFORTS[self.sport][q.zone].target)])
        if q.expected_s:
            return q.expected_s, q.intensity
        return time_for(self._mover(), route_profile(self.c.world.g, q.path), q.intensity), q.intensity

    def _start_clock(self, q: Quest, now: float) -> None:
        """Na origem: começa o esforço (chegar tarde lá desconta)."""
        q.deadline_s = round(min(q.elapsed(now), q.approach_limit_s) + q.effort_limit_s)
        q.meter = Meter(EFFORTS[self.sport][q.zone])

    def _go_text(self, q: Quest) -> str:
        e = EFFORTS[self.sport][q.zone]
        return f"{e.label}: {_mmss(q.effort_limit_s)} ({e.range_text(self.sport, self.c.threshold)})"

    @property
    def extra_kg(self) -> float:
        q = self.active
        if q is None:
            return 0.0
        if q.kind in ("taxi", "salvamento"):
            return q.kg[1] if q.visited else 0.0
        if q.kind == "recado":
            return _carried(q)
        return 0.0

    def tick(self, now: float, dt: float, ride, at_junction: int | None) -> list[str]:
        """Um passo do serviço em curso: chegadas, perseguição."""
        q = self.active
        if q is None or self.paused_since is not None:
            return []
        x, y, _, _ = ride.position()

        def here(stop: Stop) -> bool:
            return at_junction == stop.junction or math.dist((x, y), (stop.x, stop.y)) <= ARRIVE_M

        msgs: list[str] = []
        if q.meter is not None:
            q.meter.tick(dt, ride.intensity(), ride.nav.grade() if self.sport != "row" else 0.0)
        if q.kind == "taxi":
            if not q.visited and here(q.stops[0]):
                q.visited.append(0)
                who = _names(q.passengers)
                self._start_clock(q, now)
                msgs.append(f"🛺 {who} a bordo (+{q.kg[1]:.0f} kg). Para {q.stops[1].name}, em {self._go_text(q)}")
            elif q.visited:
                if ride.v < WALK_MPS and ride.nav.grade() > 3:
                    q.crawl_s += dt
                if here(q.stops[1]):
                    msgs += self._finish(q, now, ride, True)
        elif q.urgent:
            if not q.visited:
                if here(q.stops[0]):
                    q.visited.append(0)
                    self._start_clock(q, now)
                    msgs.append(f"📝 {q.text} Leva o recado a {q.stops[1].name}, em {self._go_text(q)}")
            elif here(q.stops[1]):
                msgs += self._finish(q, now, ride, True)
        elif q.kind == "recado":
            for i, s in enumerate(q.stops[:-1]):
                if i not in q.visited and here(s):
                    q.visited.append(i)
                    left = [t.name.split(" · ")[0] for k, t in enumerate(q.stops[:-1]) if k not in q.visited]
                    kg = f" (+{q.kg[i]:g} kg)" if q.kg[i] > 0 else f" (−{-q.kg[i]:g} kg)" if q.kg[i] < 0 else ""
                    msgs.append(f"📝 {s.name.split(' · ')[0]} feito{kg}. "
                                + (f"Falta: {', '.join(left)}" if left else f"Agora a casa: {q.stops[-1].name}"))
            if len(q.visited) == len(q.stops) - 1 and here(q.stops[-1]):
                msgs += self._finish(q, now, ride, True)
            elif here(q.stops[-1]) and len(q.visited) < len(q.stops) - 1 and not q.detail.get("early"):
                q.detail["early"] = True
                msgs.append("📝 Ainda não: falta passar pelas lojas")
            elif not here(q.stops[-1]):
                q.detail.pop("early", None)
        elif q.kind == "salvamento":
            el = q.elapsed(now)
            if not q.visited:
                if here(q.stops[0]):
                    q.visited.append(0)
                    q.detail["reach_s"] = round(el)
                    q.deadline_s = round(el + q.detail["leg2_s"])
                    who = q.passengers[0][0]
                    msgs.append(f"🛟 Chegaste a tempo ({_mmss(el)})! {who} agarrou-se ao barco "
                                f"(+{q.kg[1]:.0f} kg). Leva-o a {q.stops[1].name}")
                elif el > q.detail["hold_s"]:
                    msgs += self._finish(q, now, ride, False, "O barco dos bombeiros chegou primeiro")
            elif here(q.stops[1]):
                msgs += self._finish(q, now, ride, True)
        else:
            msgs += self._chase_step(q, now, dt, ride)
        return msgs

    def _chase_step(self, q: Quest, now: float, dt: float, ride) -> list[str]:
        msgs = []
        t = q.elapsed(now)
        rng = missions._rng("fuga", q.seed, round(q.next_burst, 3))
        if not q.warned and t >= q.next_burst - WARN_S:
            q.warned = True
            msgs.append("⚠ O ladrão vai arrancar!" + (" Sobe a velocidade da passadeira" if self.sport == "run" else ""))
        if t >= q.next_burst:
            q.burst_end = t + rng.uniform(12, 20)
            q.next_burst = q.burst_end + rng.uniform(25, 45)
            q.warned = False
            msgs.append("🚨 Arrancou!")
        x, y, z, grade = self.thief_pos(q)
        inten = BURST.get(self.sport, 1.3) if t < q.burst_end else q.intensity
        head = self.thief_head(q)
        v = min(self._mover().speed_at(inten, grade, head=head), THIEF_MAX_MPS.get(self.sport, 15.0))
        q.thief_s = min(q.path_m, q.thief_s + v * dt)
        thief_left = q.path_m - q.thief_s
        mine = ride.route_left_m() if ride.destination == q.stops[0].junction and not ride.arrived else None
        if mine is None:
            px, py, _, _ = ride.position()
            mine = thief_left + math.dist((px, py), (x, y))       # sem GPS: a direito até ao ladrão
        q.gap_m = round(mine - thief_left, 1)
        px, py, _, _ = ride.position()
        if q.gap_m <= CATCH_M or math.dist((px, py), (x, y)) <= CATCH_M:
            msgs += self._finish(q, now, ride, True)
        elif thief_left <= 1.0:
            msgs += self._finish(q, now, ride, False, f"Fugiu: chegou a {q.stops[0].name}")
        elif q.gap_m >= self.escape_gap(q) and t >= ESCAPE_AFTER_S:
            msgs += self._finish(q, now, ride, False, f"Fugiu: mais de {self.escape_gap(q):.0f} m de avanço")
        return msgs

    @staticmethod
    def escape_gap(q: Quest) -> float:
        """Foge com esta vantagem: 300 m, ou 200 m mais do que tinha ao começar."""
        return max(ESCAPE_GAP_M, q.detail.get("head_start_m", 0) + 200)

    def thief_head(self, q: Quest) -> float:
        """O vento contra o ladrão, na rua onde vai (sopra para os dois)."""
        if self.c.env is None:
            return 0.0
        s = q.thief_s
        for eid, fwd in q.path:
            e = self.c.world.g.edges[eid]
            if s <= e.length:
                return self.c.env.on(e, fwd)[0]
            s -= e.length
        return 0.0

    def thief_pos(self, q: Quest) -> tuple[float, float, float, float]:
        """(x, y, z, declive) do ladrão no caminho de fuga."""
        g, w = self.c.world.g, self.c.world
        s = q.thief_s
        for eid, fwd in q.path:
            e = g.edges[eid]
            if s <= e.length or (eid, fwd) == q.path[-1]:
                x, y, z, _ = w.at(e, fwd, min(s, e.length))
                prof = e.profile_dir(fwd)
                acc, grade = 0.0, 0.0
                for length, gr in prof:
                    acc += length
                    grade = gr
                    if acc >= s:
                        break
                return x, y, z, grade
            s -= e.length
        return q.stops[0].x, q.stops[0].y, q.stops[0].z, 0.0

    def _finish(self, q: Quest, now: float, ride, ok: bool, why: str = "") -> list[str]:
        elapsed = q.elapsed(now)
        if q.kind == "perseguicao":
            share = q.thief_s / q.path_m if q.path_m else 1.0
            stars = (5 if share < 0.5 else 4 if share < 0.75 else 3) if ok else 0
            q.detail.update(share=round(share, 2))
        elif ok and q.kind == "salvamento":
            reach, hold = q.detail["reach_s"], q.detail["hold_s"]
            reach_score = min(1.0, 0.6 + 2.0 * max(0.0, 1.0 - reach / hold))   # 20 % de folga: perfeito
            p = missions.punctuality(elapsed - reach, q.detail["leg2_s"])
            score = 0.7 * reach_score + 0.3 * p
            stars = missions.stars_from_score(score)
            q.detail.update(punctuality=round(p, 2), rating=round(1 + 4 * score, 2))
        elif ok:
            before = q.deadline_s - q.effort_limit_s                    # a pontualidade é a do esforço
            p = missions.punctuality(elapsed - before, q.effort_limit_s)
            score = p if q.kind == "recado" else 0.8 * p + 0.2 * max(0.0, 1.0 - q.crawl_s / 180.0)
            score = zone_score(score, q.meter.share if q.meter else None)
            stars = missions.stars_from_score(score)
            q.detail.update(punctuality=round(p, 2), crawl_s=round(q.crawl_s), rating=round(1 + 4 * score, 2))
        else:
            stars = 0
        q.state, q.stars = ("done" if ok else "failed"), stars
        q.detail["minutes"] = round(elapsed / 60, 1)
        if q.meter is not None and q.meter.share is not None:
            q.detail["zone_share"] = round(q.meter.share, 2)
        self.active = None
        ride.vehicle = None
        if ok:
            self.c.profile.record_job(q.kind)
        elif not self.no_penalty:
            self.failed += 1
        self.done.append(self.view(q, now))
        st = "★" * stars + "☆" * (5 - stars)
        if q.kind == "perseguicao":
            return [f"🚨 Apanhado! {st} · {elapsed / 60:.1f} min" if ok else f"🚨 {why}. O esforço conta na mesma"]
        if q.kind == "salvamento":
            return [f"🛟 {q.passengers[0][0]} está a salvo em {q.stops[1].name}! {st}" if ok
                    else f"🛟 {why}: a pessoa está bem. O esforço conta na mesma"]
        if q.kind == "taxi":
            return [f"🛺 {q.stops[1].name}: {_names(q.passengers)} {'agradece' if len(q.passengers) == 1 else 'agradecem'} {st}"]
        if q.urgent:
            return [f"📝 Recado dado a {q.stops[1].name.split(' · ')[0]}: {st} · {_mmss(elapsed - before)}"]
        return [f"📝 Entregue em casa: {st} · {elapsed / 60:.1f} min"]

    def end(self, now: float, ride, why: str) -> list[str]:
        """Acaba o serviço em curso sem ser por culpa do atleta (num desafio, um bot chegou primeiro)."""
        q = self.active
        if q is None:
            return []
        return self._finish(q, now, ride, False, why)

    def abandon(self, now: float, ride) -> None:
        q = self.active
        if q is None:
            raise ValueError("não há serviço em curso")
        q.state = "failed"
        q.stars = 0
        self.active = None
        ride.vehicle = None
        self.failed += 1
        self.c.profile.abandons += 1
        self.done.append(self.view(q, now))

    def pause(self, now: float) -> None:
        if self.paused_since is None:
            self.paused_since = now

    def resume(self, now: float) -> None:
        if self.paused_since is not None:
            if self.active is not None:
                self.active.paused_s += now - self.paused_since
            self.paused_since = None

    def stars(self) -> list[int]:
        return [d["stars"] for d in self.done if d.get("stars")]

    # ------------------------------------------------------------ ecrã
    def view(self, q: Quest, now: float) -> dict:
        v = {"id": q.id, "kind": q.kind, "icon": ICON[q.kind], "title": q.title, "text": q.text, "state": q.state,
             "km": q.km, "ascent_m": q.ascent_m, "deadline_s": q.deadline_s, "expected_s": q.expected_s,
             "intensity_pct": round(q.intensity * 100), "bonus_xp": q.bonus_xp, "npc": bool(q.detail.get("npc")),
             "stops": [{"name": s.name, "x": round(s.x, 1), "y": round(s.y, 1), "z": round(s.z, 1),
                        "done": i in q.visited} for i, s in enumerate(q.stops)]}
        if q.zone:
            e = EFFORTS[self.sport][q.zone]
            v["effort"] = {**e.view(self.sport, self.c.threshold), "secs": round(q.effort_s or self.load(q)[0]),
                           "limit_s": round(q.effort_limit_s), "approach_s": round(q.approach_limit_s),
                           **(q.meter.view() if q.meter else {})}
        if self.c.clients is not None and q.kind == "recado" and (known := self.c.clients.view_of(client_key("recado", q.title))):
            v["client"] = known
        if q.weather_pct:
            v["weather_pct"] = round(q.weather_pct * 100)
        if q.state == "offered":
            s = self.origin(q)
            v["origin"] = {"name": s.name, "x": round(s.x, 1), "y": round(s.y, 1), "z": round(s.z, 1)}
        if q.kind == "taxi":
            v["vehicle"] = VEHICLE[self.sport].name
        if q.kind in ("taxi", "salvamento"):
            v["aboard"] = bool(q.visited)
            v["extra_kg"] = q.kg[1]
        if q.kind == "salvamento":
            v["hold_s"] = q.detail.get("hold_s")
        if q.kind == "recado":
            v["carried_kg"] = round(_carried(q), 1)
            v["urgent"] = q.urgent
        if q.state == "active":
            el = q.elapsed(now, self.paused_since)
            if q.kind == "salvamento" and not q.visited:
                v["left_s"] = round(q.detail["hold_s"] - el)
            elif q.kind != "perseguicao":
                v["left_s"] = round((q.approach_limit_s if q.approach_limit_s and not q.visited else q.deadline_s) - el)
            else:
                x, y, z, _ = self.thief_pos(q)
                v.update(gap_m=q.gap_m, escape_m=round(self.escape_gap(q)), thief={"x": round(x, 1), "y": round(y, 1), "z": round(z, 1)},
                         thief_left_km=round((q.path_m - q.thief_s) / 1000, 2),
                         sprint=el < q.burst_end, warn=q.warned)
        if q.state in ("done", "failed"):
            v.update(stars=q.stars, detail={k: val for k, val in q.detail.items() if k != "start"})
        return v

    def state(self, now: float) -> dict:
        return {"kinds": self.kinds(), "locked": self.locked(),
                "offers": [self.view(q, now) for q in self.offers],
                "active": self.view(self.active, now) if self.active else None,
                "done": self.done[-5:]}


def _carried(q: Quest) -> float:
    """Recado: o que se leva agora (as compras feitas e o que ainda falta deixar)."""
    return sum(abs(k) for i, k in enumerate(q.kg)
               if (k > 0 and i in q.visited) or (k < 0 and i not in q.visited))


def _mmss(s: float) -> str:
    s = max(0, round(s))
    return f"{s // 60}:{s % 60:02d}"


def _names(passengers) -> str:
    n = [p[0] for p in passengers]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " e " + n[-1]
