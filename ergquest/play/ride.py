"""Uma volta no mundo (bicicleta, corrida ou remo): física, navegação, GPS, aparelho e `.fit`.

É o coração do jogo, sem gráficos: o cliente 3D só desenha o que isto diz.

* **Física:** os watts (dos pedais ou do rolo, pelo hub) dão a velocidade com
  o declive REAL da estrada (`shared.physics`, a mesma conta do servidor).
* **Rolo:** recebe o declive em modo simulação (ERG desligado), suavizado e
  multiplicado pela dificuldade (como no Zwift: 50 % por omissão), entre −5 % e 25 %.
  A carga e o riquexó também se sentem: o peso a mais vai como declive.
* **Navegação:** em cada interseção segue a sugestão do GPS, ou a seta que o
  atleta escolheu antes (←, ↑, →). Zonas fechadas são limites: meia-volta.
* **GPS:** com destino, calcula o caminho mais rápido e recalcula se o atleta
  sair dele.
* **Corrida:** a velocidade é a da passadeira (ou do footpod). Se a rua sobe mais
  do que a inclinação da passadeira, no mundo vai-se mais devagar (e mais depressa
  a descer), pelo custo de correr em rampa (Minetti): o mesmo esforço, a mesma
  velocidade-equivalente. O jogo sugere a inclinação a pôr na passadeira.
* **Remo:** os watts do remo dão a velocidade do barco (P = 2,8·v³, como no
  Concept2), com a massa do barco (embala e desliza); no rio não há declive. A suavidade das
  remadas (consistência da potência) conta nas missões com carga.
* **Registo:** uma amostra por segundo com posição real (lat/lon), altitude,
  potência, FC, cadência e velocidade. No fim, um `.fit` com o percurso em Lisboa.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..shared import fit, load, physics
from ..game import rowing
from ..shared.movement import ROAD_BIKE, RUN_CDA, SINGLE_SCULL, Bike, Rower, Runner, Vehicle
from ..training.setup import Branch, rank_branches
from ..world.navigation import Navigator, fastest_route, lookahead_profile
from .racing import grade_relief
from .world import World

GRADE_SEND_S = 2.0              # no máximo um declive novo ao rolo a cada 2 s
GRADE_SEND_MIN = 0.3            # … e só se mudar pelo menos 0,3 %
GEARS, GEAR_NEUTRAL = 24, 12    # mudanças virtuais: a 12 é o declive da estrada
GEAR_STEP_PCT = 0.5             # cada mudança acima (abaixo) soma (tira) 0,5 % ao declive do rolo
OPTIONS_AHEAD_M = 120.0         # mostra as escolhas da próxima interseção a esta distância
RUN_LAG_S = 1.5                 # a velocidade no mundo segue a da passadeira com este atraso
ROW_LAG_S = 3.0                 # remos que só dão a velocidade: segue-a com este atraso
U_TURN_MPS = 1.5
INCLINE_MAX = 15.0              # o que uma passadeira costuma dar
FIT_SPORT = {"bike": "bike", "run": "run", "row": "row"}
HIGHWAY_PT = {"footway": "caminho pedonal", "path": "caminho", "steps": "escadas", "pedestrian": "zona pedonal",
              "service": "acesso", "track": "estradão", "cycleway": "ciclovia", "living_street": "rua de coexistência",
              "residential": "rua", "unclassified": "estrada", "tertiary": "estrada", "secondary": "estrada",
              "primary": "avenida", "trunk": "via rápida", "motorway": "autoestrada", "rio": "rio", "cais": "cais",
              "ligação": "ligação", "serra": "estrada de serra", "corridor": "passagem", "bridleway": "caminho"}


def street_label(name: str) -> str:
    """O nome da rua; sem nome, o tipo de via em português."""
    return HIGHWAY_PT.get(name, name) if name else "rua sem nome"


@dataclass
class Event:
    t: float
    text: str


@dataclass
class Ride:
    world: World
    nav: Navigator
    weight_kg: float
    ftp_w: float
    difficulty: float = 0.5               # parte do declive que o rolo (ou a passadeira) sente
    sport: str = "bike"
    run_threshold_mps: float = 3.33
    row_ftp_w: float = 200.0
    extra_kg: float = 0.0                 # carga (encomendas, passageiros, compras)
    vehicle: Vehicle | None = None        # riquexó ou bote-táxi (None: a bicicleta ou o barco de sempre)
    start_wall: float = field(default_factory=time.time)
    t: float = 0.0
    v: float = 0.0
    distance_m: float = 0.0
    ascent_m: float = 0.0
    power_w: float | None = None
    cadence: float | None = None
    hr_bpm: int | None = None
    destination: int | None = None
    destination_name: str = ""
    arrived: bool = False
    samples: list = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    trainer_grade: float | None = None   # o último declive enviado ao rolo
    _last_send_t: float = -1e9
    gear: int = GEAR_NEUTRAL              # mudança virtual (bicicleta com rolo, sem ERG)
    _acc_s: float = 0.0
    _boat_v: float = 0.0                  # remo: a velocidade do barco na água (sem a corrente)
    _last_z: float | None = None
    _street: str = ""
    _limits: dict = field(default_factory=dict)
    training_upcoming: list | None = None   # [(segundos, fração da FTP)] dos próximos blocos (ERG desligado)
    _fit_cache: tuple | None = None
    speed_in_mps: float | None = None     # corrida: a velocidade da passadeira
    incline_pct: float | None = None      # corrida: a inclinação da passadeira
    strokes: list = field(default_factory=list)      # remo: potência das últimas remadas (suavidade)
    draft: float = 0.0                    # bicicleta: fração do ar que se poupa na roda de alguém
    draft_from: str | None = None         # de quem é a roda
    course: list | None = None            # uma rota do atleta (as ruas por ordem): o GPS segue-a toda
    course_i: int = 0                     # quantas ruas da rota já se fizeram
    course_name: str = ""
    _course_saved: tuple | None = None    # a rota posta de lado (uma entrega, o GPS desligado): retoma-se
    course_repeat: bool = False           # com um treino a decorrer, a rota repete-se até o treino acabar
    course_lap: int = 1
    env: object | None = None             # o vento, a chuva e a corrente (ambiente.py); None: não contam
    head: float = 0.0                     # o vento contra que o atleta sente agora (m/s; negativo: pelas costas)
    flow: float = 0.0                     # remo: a corrente a favor (m/s)
    course_id: str | None = None          # a rota (o id) que o GPS segue: os prémios e o treino no terreno

    @classmethod
    def start(cls, world: World, junction: int, weight_kg: float, ftp_w: float, access=None,
              difficulty: float = 0.5, wall: float | None = None, sport: str = "bike",
              run_threshold_mps: float = 3.33, row_ftp_w: float = 200.0, course: list | None = None) -> "Ride":
        nav = Navigator.at(world.g, junction, sport, route=course, access=access)
        nav._enter()                              # a primeira rua também conta (um segmento pode começar aqui)
        r = cls(world, nav, weight_kg, ftp_w, difficulty, sport=sport, run_threshold_mps=run_threshold_mps,
                row_ftp_w=row_ftp_w, start_wall=wall if wall is not None else time.time())
        r._street = street_label(nav.edge.name or nav.edge.highway)
        r.say(f"Partida: {r._street}")
        return r

    @property
    def mover(self):
        if self.sport == "run":
            return Runner(self.weight_kg, self.run_threshold_mps)
        if self.sport == "row":
            return Rower(self.weight_kg, self.row_ftp_w)
        return Bike(self.weight_kg, self.ftp_w)

    # ------------------------------------------------------------ comandos do atleta
    def say(self, text: str) -> None:
        self.events.append(Event(self.t, text))
        del self.events[:-30]

    @property
    def gps_on(self) -> bool:
        """Com destino (um sítio ou a paragem de uma missão), o GPS manda: segue-se a rota."""
        return self.destination is not None and not self.arrived

    def turn(self, arrow: str) -> None:
        """«esquerda», «direita» ou «em frente» na próxima interseção; «trás» dá meia-volta já.

        Volta livre: o atleta escolhe quando quiser (fica marcado para o próximo cruzamento).
        Com o GPS ligado, segue-se a rota: as setas não desviam (desliga-se o GPS para escolher).
        """
        if self.gps_on:
            self.say("GPS ligado: segues a rota. Para escolheres tu, desliga o GPS (tecla G)")
            return
        if arrow == "trás":
            try:
                self.nav.turn_around()
                self._slow_to_turn()
                self.say("Meia-volta")
                self._reroute()
            except ValueError as err:
                self.say(str(err))
            return
        self.nav.press(arrow)
        self.say(f"Na próxima: {arrow}")

    def _slow_to_turn(self) -> None:
        """Ninguém dá meia-volta a 40 km/h: fica-se a passo e volta-se a embalar."""
        self.v = min(self.v, U_TURN_MPS)
        self._boat_v = min(self._boat_v, U_TURN_MPS)

    def follow(self, course: list, name: str, lap: int = 1, cid: str | None = None) -> None:
        """Segue uma rota (as ruas por ordem): o GPS leva ao início, se for preciso, e depois rua a rua.
        Quem sair dela volta pelo caminho mais rápido à rua da rota onde ia."""
        g = self.world.g
        course = [(int(e), bool(f)) for e, f in course]
        if cid is not None or course != self.course:
            self.course_id = cid
        self.course, self.course_name, self.arrived, self._course_saved = course, name, False, None
        self.course_lap = lap
        self.course_i = 1 if (self.nav.edge.id, self.nav.forward) == course[0] else 0
        last = g.edges[course[-1][0]]
        self.destination, self.destination_name = g.end_of(last, course[-1][1]), f"fim de {name}"
        self.nav.pending = None
        self._reroute()
        if self.course is not None:
            total = sum(g.edges[e].length for e, _ in course)
            head = f"🗺 Rota: {name} · {total / 1000:.1f} km" if lap == 1 else f"🔁 Volta {lap} à rota {name}"
            lead = self.route_left_m() - total
            self.say(head.replace(".", ",") + ("" if self.course_i or lead < 30 else
                     f" · o GPS leva-te ao início ({lead / 1000:.1f} km)".replace(".", ",") if lap == 1 or lead >= 400 else ""))

    def resume_course(self) -> bool:
        """Retoma a rota que ficou de lado, a partir da rua onde se ia."""
        if self._course_saved is None:
            return False
        course, i, name = self._course_saved
        self._course_saved = None
        if i >= len(course):
            return False
        g = self.world.g
        self.course, self.course_i, self.course_name, self.arrived = course, i, name, False
        last = g.edges[course[-1][0]]
        self.destination, self.destination_name = g.end_of(last, course[-1][1]), f"fim de {name}"
        self.nav.pending = None
        self._reroute()
        if self.course is not None:
            self.say(f"🗺 De volta à rota {name}")
        return self.course is not None

    def course_view(self) -> dict | None:
        if self.course is None:
            return None
        g = self.world.g
        done = sum(g.edges[e].length for e, _ in self.course[:max(0, self.course_i - 1)])
        if self.course_i:
            done += self.nav.offset_m if (self.nav.edge.id, self.nav.forward) == self.course[self.course_i - 1] else 0.0
        total = sum(g.edges[e].length for e, _ in self.course)
        if self.arrived and self.course_i >= len(self.course):
            done = total
        return {"name": self.course_name, "done_m": round(done), "length_m": round(total), "started": self.course_i > 0,
                "lap": self.course_lap, "repeat": self.course_repeat}

    def go_to(self, junction: int | None, name: str = "") -> None:
        """Destino do GPS (None tira o destino). Uma rota em curso fica guardada para se retomar."""
        if self.course is not None and not self.arrived:
            self._course_saved = (self.course, self.course_i, self.course_name)
        self.course = None
        self.destination, self.destination_name, self.arrived = junction, name, False
        self.nav.pending = None
        if junction is None:
            self.nav.route = []
            self.say("Sem destino: volta livre")
            return
        self._reroute()
        if self.destination is not None:
            self.say(f"Destino: {name or 'marcado'} · {self.route_left_m() / 1000:.1f} km")

    def _reroute(self) -> None:
        if self.destination is None:
            return
        if self.course is not None:
            self._reroute_course()
            return
        start = self.nav.junction_ahead
        route = [] if start == self.destination else fastest_route(
            self.world.g, start, self.destination, self.mover, 0.75, access=self.nav.access)
        if route is None:
            self.say("O destino não tem caminho aberto (zona fechada?)")
            self.destination = None
            self.nav.route = []
        else:
            self.nav.route = list(route)

    def _reroute_course(self) -> None:
        g, rest = self.world.g, self.course[self.course_i:]
        if not rest:
            self.nav.route = []
            return
        if self.course_i and (self.nav.edge.id, self.nav.forward) == self.course[self.course_i - 1]:
            self.nav.route = list(rest)
            return
        start = self.nav.junction_ahead
        target = g.end_of(g.edges[rest[0][0]], not rest[0][1])
        lead = [] if start == target else fastest_route(g, start, target, self.mover, 0.75, access=self.nav.access)
        if lead is None:
            self.say("A rota não tem caminho aberto daqui: volta livre")
            self.course, self.destination, self.nav.route = None, None, []
            return
        self.nav.route = list(lead) + list(rest)

    def _course_progress(self, entries: list) -> None:
        """Conta as ruas da rota por onde se passou (pela ordem; pode saltar-se uma ou duas)."""
        if self.course is None:
            return
        for eid, fwd, _, junction in entries:
            for k in range(self.course_i, min(self.course_i + 3, len(self.course))):
                if (eid, fwd) == self.course[k] and (junction or k == 0):
                    self.course_i = k + 1
                    break

    def route_left_m(self) -> float:
        g = self.world.g
        return self.nav.remaining_on_edge + sum(g.edges[e].length for e, _ in self.nav.route)

    # ------------------------------------------------------------ passo
    def step(self, dt: float, power_w: float | None, cadence: float | None = None,
             hr_bpm: int | None = None, pedals: dict | None = None, speed_mps: float | None = None,
             incline_pct: float | None = None, stroke_count: int | None = None) -> None:
        """Um passo. Bicicleta e remo: `power_w`. Corrida: `speed_mps` e `incline_pct` da passadeira."""
        if dt <= 0:
            return
        self.power_w, self.cadence, self.hr_bpm = power_w, cadence, hr_bpm
        grade = self.nav.grade() if self.sport != "row" else 0.0
        self.head, self.flow = 0.0, 0.0
        if self.env is not None:
            px, py, _, bearing = self.position()
            self.head, self.flow = self.env.at(self.nav.edge, px, py, bearing)
        if self.sport == "run":
            self.speed_in_mps, self.incline_pct = speed_mps, incline_pct
            target = run_speed(speed_mps or 0.0, incline_pct or 0.0, grade + self.wind_pct(), self.weight_kg, self.extra_kg)
            self.v += (target - self.v) * min(1.0, dt / RUN_LAG_S)
        elif self.sport == "row":
            if power_w is not None:
                self._boat_v = Rower(self.weight_kg, self.row_ftp_w, self.vehicle or SINGLE_SCULL).step(
                    self._boat_v, power_w, dt, self.extra_kg, self.head)
            else:                                              # só a velocidade do aparelho
                self._boat_v += ((speed_mps or 0.0) - self._boat_v) * min(1.0, dt / ROW_LAG_S)
            # a corrente leva o barco; parado, o atleta segura-se aos remos (não anda à deriva)
            self.v = max(0.0, self._boat_v + self.flow * min(1.0, self._boat_v / 0.5))
        else:
            bike = self.vehicle or ROAD_BIKE
            mass = self.weight_kg + bike.mass_kg + self.extra_kg
            cda = bike.cda * (1 - self.draft)                  # na roda de alguém o ar custa menos
            crr = bike.crr * (self.env.crr_x if self.env is not None else 1.0)
            # piso de 0,5 m/s: numa rampa muito forte sobe-se devagar em vez de parar
            self.v = physics.step_velocity(mass, cda, crr, self.v, power_w or 0.0, grade / 100, dt, min(bike.min_v, 0.5),
                                           self.head)
        if self.v < 0.05 and (speed_mps or power_w or 0) <= 0:
            self.v = 0.0
        moved = self.v * dt
        if self.destination is not None and not self.arrived and self.route_left_m() <= max(moved, 3.0):
            moved = min(moved, self.route_left_m())
            self.arrived = True
            if self.course is not None:
                self.say(f"🏁 Fim da rota {self.course_name}")
                self.course_i = len(self.course)
            else:
                self.say(f"Chegaste: {self.destination_name or 'destino'}")
        before = self.nav.travelled_m
        log_n = len(self.nav.log)
        trail = getattr(self.nav, "trail", None)          # os recintos não têm ruas
        trail_n = len(trail) if trail is not None else 0
        entered = self.nav.advance(moved)
        if trail is not None and len(trail) > trail_n:
            self._course_progress(trail[trail_n:])
        if self.arrived and self.course_repeat and self.course is not None and self.course_i >= len(self.course):
            self.follow(self.course, self.course_name, self.course_lap + 1)     # treino a decorrer: outra volta
        self.distance_m += self.nav.travelled_m - before
        for msg in self.nav.log[log_n:]:
            if msg == "fora da rota":
                self._reroute()
                self.say("Fora da rota: o GPS recalculou")
            elif msg.startswith("limite:"):
                text = "Limite — " + msg[7:].strip()
                if self._limits.get(text, -1e9) < self.t - 120:      # o mesmo aviso no máximo a cada 2 min
                    self._limits[text] = self.t
                    self.say(text)
            elif msg.startswith("meia-volta"):
                self._slow_to_turn()
                self.say("Meia-volta")
                self._reroute()
        if entered:
            self._street = street_label(entered[-1])
        x, y, z, _ = self.position()
        if self._last_z is not None and z > self._last_z:
            self.ascent_m += z - self._last_z
        self._last_z = z
        self.t += dt
        self._acc_s += dt
        while self._acc_s >= 1.0:
            self._acc_s -= 1.0
            if self.sport == "row" and power_w:
                # o remo manda a potência da última remada: uma amostra por segundo chega para a suavidade
                self.strokes.append(float(power_w))
                del self.strokes[:-60]
            lat, lon = self.world.g.projection.to_latlon(x, y)
            self.samples.append(fit.Sample(self.start_wall + self.t, power_w, hr_bpm, cadence, self.v,
                                           round(self.distance_m, 1), round(z, 1), round(grade, 1), lat, lon,
                                           **{k: v for k, v in (pedals or {}).items()
                                              if k in ("balance_left", "te_left", "te_right",
                                                       "ps_left", "ps_right", "ps_combined")}))

    def suggested_incline(self) -> float | None:
        """Corrida: a inclinação a pôr na passadeira para sentir a rua (vezes a dificuldade)."""
        if self.sport != "run":
            return None
        g = (self.nav.grade() + self.wind_pct()) * self.difficulty
        return round(min(INCLINE_MAX, max(0.0, g)) * 2) / 2

    def smoothness(self) -> float | None:
        if self.sport != "row" or len(self.strokes) < 3:
            return None
        return rowing.smoothness(self.strokes[-20:])

    def trainer_command(self) -> float | None:
        """O declive a enviar agora ao rolo, ou None se não for preciso (pouco mudou / muito cedo)."""
        if self.sport != "bike":
            return None
        g = physics.trainer_grade(self.nav.grade(), self.difficulty, self.gear_pct - self.draft_relief() + self.load_pct() + self.wind_pct())
        if self.t - self._last_send_t < GRADE_SEND_S:
            return None
        if self.trainer_grade is not None and abs(g - self.trainer_grade) < GRADE_SEND_MIN:
            return None
        self._last_send_t, self.trainer_grade = self.t, round(g, 1)
        return self.trainer_grade

    def draft_relief(self) -> float:
        """O declive (%) que o vácuo tira ao rolo: o ar que se poupa, convertido em rampa."""
        if self.sport != "bike" or self.draft <= 0:
            return 0.0
        bike = self.vehicle or ROAD_BIKE
        return grade_relief(self.draft, self.v, self.weight_kg + bike.mass_kg + self.extra_kg, bike.cda)

    def wind_pct(self) -> float:
        """O declive (%) que pesa o mesmo que o vento contra (negativo: pelas costas)."""
        if not self.head or self.sport == "row":
            return 0.0
        if self.sport == "run":
            return physics.wind_grade(self.v, self.head, self.weight_kg, RUN_CDA)
        return physics.wind_grade(self.v, self.head * (1 - self.draft), self.weight_kg + ROAD_BIKE.mass_kg,
                                  (self.vehicle or ROAD_BIKE).cda)

    def intensity(self) -> float | None:
        """O esforço de agora, em fração do limiar (na corrida, o ritmo equivalente em plano)."""
        if self.sport == "run":
            if self.speed_in_mps is None:
                return None
            return self.speed_in_mps * load.grade_factor(self.incline_pct or 0.0) / self.run_threshold_mps
        if self.power_w is None:
            return None
        return self.power_w / (self.row_ftp_w if self.sport == "row" else self.ftp_w)

    def load_pct(self) -> float:
        """O declive (%) a mais que o rolo dá pela carga e pelo riquexó (na medida da dificuldade)."""
        bike = self.vehicle or ROAD_BIKE
        if self.sport != "bike" or (self.vehicle is None and self.extra_kg <= 0):
            return 0.0
        return self.difficulty * physics.load_grade(self.nav.grade(), self.v, self.weight_kg + bike.mass_kg + self.extra_kg,
                                                    bike.cda, bike.crr, self.weight_kg + ROAD_BIKE.mass_kg)

    @property
    def gear_pct(self) -> float:
        return (self.gear - GEAR_NEUTRAL) * GEAR_STEP_PCT

    def shift_gear(self, sign: int) -> int:
        """Mudança virtual (+ mais dura, − mais leve); o rolo recebe-a já."""
        g = max(1, min(GEARS, self.gear + (1 if sign > 0 else -1)))
        if g != self.gear:
            self.gear = g
            self._last_send_t, self.trainer_grade = -1e9, None
        return self.gear

    # ------------------------------------------------------------ o que o ecrã mostra
    def position(self) -> tuple[float, float, float, float]:
        return self.world.at(self.nav.edge, self.nav.forward, self.nav.offset_m)

    def options(self) -> list[dict]:
        if self.nav.remaining_on_edge > OPTIONS_AHEAD_M:
            return []
        pending = self.nav.pending
        opts = self.nav.options()
        fits = self._training_fits(opts)
        out = []
        for o in opts:
            d = {"label": o.label, "name": street_label(o.name), "suggested": o.suggested, "locked": o.locked,
                 "chosen": bool(pending and pending in o.label)}
            if fits:
                d["fit"] = fits.get(o.label)
                d["training_pick"] = d["fit"] is not None and d["fit"] == max(fits.values()) and not o.locked
            out.append(d)
        return out

    def _training_fits(self, opts) -> dict[str, float] | None:
        """Com treino e ERG desligado: quanto cada ramo deixa cumprir os próximos blocos (0–1).

        O GPS manda quando há destino; sem destino, sugere-se o ramo onde o alvo se cumpre
        com conforto (nem uma rampa de 10 % na recuperação, nem uma descida no limiar)."""
        if not self.training_upcoming or self.sport != "bike" or self.nav.route:
            return None
        key = (self.nav.junction_ahead, self.nav.edge.id, tuple((round(s / 30), f) for s, f in self.training_upcoming[:3]))
        if self._fit_cache and self._fit_cache[0] == key:
            return self._fit_cache[1]
        g = self.world.g
        branches = [Branch(o.label, lookahead_profile(g, o.edge, o.forward, "bike", 1500.0))
                    for o in opts if not o.locked]
        scores = dict(rank_branches(self.mover, [b for b in branches if b.profile], self.training_upcoming[:3]))
        self._fit_cache = (key, scores)
        return scores

    def ahead_profile(self, metres: float = 2000.0) -> list[list[float]]:
        """Altitude daqui para a frente (pela rota do GPS, senão em frente): [[distância, cota]]."""
        g = self.world.g
        out = []
        e, fwd, off = self.nav.edge, self.nav.forward, self.nav.offset_m
        route = list(self.nav.route)
        d = 0.0
        while d < metres:
            step = 25.0
            while off <= e.length and d < metres:
                out.append([round(d), round(self.world.at(e, fwd, off)[2], 1)])
                off += step
                d += step
            if route:
                eid, fwd = route.pop(0)
                e, off = g.edges[eid], off - e.length
            else:
                nxt = [o for o in g.outgoing(g.end_of(e, fwd), self.sport, self.nav.access)
                       if not (o[0].id == e.id and o[1] != fwd)]
                if not nxt:
                    break
                e, fwd = nxt[0]
                off = 0.0
        return out

    def path_around(self, back: float = 25.0, ahead: float = 45.0) -> tuple[list, float]:
        """A rua junto ao atleta, um pouco para trás e para a frente (pela interseção que vai escolher): o ecrã
        anda por cima dela entre duas mensagens, sem cortar as esquinas por dentro das casas.
        Devolve ([[x, y, z]], metros do primeiro ponto ao atleta)."""
        nav, w = self.nav, self.world
        pts, at, off, left = [], 0.0, nav.offset_m, ahead

        def add(more):
            for p in more:
                q = [round(v, 1) for v in p]
                if not pts or q[:2] != pts[-1][:2]:
                    pts.append(q)

        def length():
            return sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts, pts[1:]))

        if off < back and nav.came_from:
            e, fwd = nav.came_from
            add(w.stretch(e, fwd, max(0.0, e.length - (back - off)), e.length))
        add(w.stretch(nav.edge, nav.forward, max(0.0, off - back), off))
        at = length()
        for i, (e, fwd) in enumerate(nav.peek(ahead)):
            a = off if i == 0 else 0.0
            b = min(e.length, a + left)
            add(w.stretch(e, fwd, a, b))
            left -= b - a
            if left <= 0:
                break
        return pts, round(at, 1)

    def state(self) -> dict:
        x, y, z, head = self.position()
        path, path_at = self.path_around()
        lat, lon = self.world.g.projection.to_latlon(x, y)
        return {
            "t": round(self.t, 1), "x": round(x, 1), "y": round(y, 1), "z": round(z, 1), "heading": round(head, 1),
            "path": path, "path_at": path_at, "lat": round(lat, 6), "lon": round(lon, 6),
            "speed_kmh": round(self.v * 3.6, 1), "power_w": self.power_w, "cadence": self.cadence,
            "hr_bpm": self.hr_bpm, "grade": round(self.nav.grade(), 1), "trainer_grade": self.trainer_grade,
            "gear": self.gear, "gear_pct": round(self.gear_pct, 1),
            "draft": round(self.draft * 100), "draft_from": self.draft_from if self.draft > 0 else None,
            "draft_relief": round(self.draft_relief(), 1),
            "vehicle": self.vehicle.id if self.vehicle else None, "extra_kg": round(self.extra_kg, 1),
            "distance_km": round(self.distance_m / 1000, 2), "ascent_m": round(self.ascent_m),
            "street": self._street, "zone": self.zone_name(),
            "to_junction_m": round(self.nav.remaining_on_edge), "options": self.options(),
            "destination": self.destination_name if self.destination is not None else None,
            "route_left_km": round(self.route_left_m() / 1000, 2) if self.destination is not None else None,
            "route": self.route_points(), "arrived": self.arrived, "course": self.course_view(),
            "tss": round(self.tss(), 1), "sport": self.sport,
            "pace_s_km": round(1000 / self.v) if self.v > 0.5 else None,
            "pace_s_500": round(500 / self.v) if self.v > 0.3 else None,
            "treadmill_kmh": round(self.speed_in_mps * 3.6, 1) if self.speed_in_mps is not None else None,
            "incline_pct": self.incline_pct, "suggested_incline": self.suggested_incline(),
            "smoothness": self.smoothness(), "gps": self.gps_on, "pending": self.nav.pending,
            "venue": None,
            "events": [{"t": round(e.t), "text": e.text} for e in self.events[-6:]],
        }

    def zone_name(self) -> str:
        return self.world.g.junctions[self.nav.junction_ahead].zone

    def _rest_of_edge(self) -> list[list[float]]:
        """Daqui até ao fim da rua onde se está (para a linha do GPS começar no atleta)."""
        e, fwd = self.nav.edge, self.nav.forward
        seq = list(zip(e.points, self.world.heights(e)))
        if not fwd:
            seq.reverse()
        x, y, z, _ = self.position()
        out = [[round(x, 1), round(y, 1), round(z, 1)]]
        total = sum(math.dist(a[0], b[0]) for a, b in zip(seq, seq[1:])) or 1.0
        scale = (e.length or total) / total
        d = 0.0
        for (p0, _), (p1, z1) in zip(seq, seq[1:]):
            d += math.dist(p0, p1) * scale
            if d > self.nav.offset_m:
                out.append([round(p1[0], 1), round(p1[1], 1), round(z1, 1)])
        return out

    def route_points(self, limit_m: float = 3000.0) -> list[list[float]]:
        """A linha do GPS a desenhar (até `limit_m` à frente)."""
        if self.destination is None:
            return []
        g = self.world.g
        pts, d = self._rest_of_edge(), self.nav.remaining_on_edge
        for eid, fwd in self.nav.route:
            e = g.edges[eid]
            zs = self.world.heights(e)
            seq = list(zip(e.points, zs))
            if not fwd:
                seq.reverse()
            pts += [[round(px, 1), round(py, 1), round(pz, 1)] for (px, py), pz in seq]
            d += e.length
            if d > limit_m:
                break
        return pts

    def tss(self) -> float:
        if len(self.samples) < 30:
            return 0.0
        if self.sport == "run":
            return load.rtss([s.speed_mps or 0.0 for s in self.samples], self.run_threshold_mps,
                             [s.grade_pct or 0.0 for s in self.samples]) or 0.0
        powers = [s.power_w or 0.0 for s in self.samples]
        return load.tss(powers, self.row_ftp_w if self.sport == "row" else self.ftp_w) or 0.0

    # ------------------------------------------------------------ fim
    def finish(self, out_dir: str | Path, name: str = "volta") -> Path | None:
        if len(self.samples) < 5:
            return None
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(self.start_wall))
        return fit.write_activity(out / f"{stamp}_{name}.fit", FIT_SPORT[self.sport], self.samples, name_hint=name)


def run_speed(treadmill_mps: float, incline_pct: float, grade_pct: float, weight_kg: float = 75.0,
              extra_kg: float = 0.0) -> float:
    """Velocidade no mundo para o esforço da passadeira: igual custo energético (Minetti).

    A passadeira a 12 km/h e 1 % numa rua a 8 %: no mundo vai-se mais devagar; numa
    descida, mais depressa. Com carga, na proporção da massa.
    """
    if treadmill_mps <= 0:
        return 0.0
    v = treadmill_mps * load.grade_factor(incline_pct) / load.grade_factor(grade_pct)
    return v * weight_kg / (weight_kg + extra_kg)


def heading_text(deg: float) -> str:
    ang = deg % 360
    return ("este", "nordeste", "norte", "noroeste", "oeste", "sudoeste", "sul", "sudeste")[int((ang + 22.5) // 45) % 8]


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
