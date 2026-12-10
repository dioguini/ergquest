"""Uma volta de bicicleta no mundo: física, navegação, GPS, rolo e `.fit`.

É o coração do jogo, sem gráficos: o cliente 3D só desenha o que isto diz.

* **Física:** os watts (dos pedais ou do rolo, pelo hub) dão a velocidade com
  o declive REAL da estrada (`shared.physics`, a mesma conta do servidor).
* **Rolo:** recebe o declive em modo simulação (ERG desligado), suavizado e
  multiplicado pela dificuldade (como no Zwift: 50 % por omissão), entre −5 % e 25 %.
* **Navegação:** em cada interseção segue a sugestão do GPS, ou a seta que o
  atleta escolheu antes (←, ↑, →). Zonas fechadas são limites: meia-volta.
* **GPS:** com destino, calcula o caminho mais rápido e recalcula se o atleta
  sair dele.
* **Registo:** uma amostra por segundo com posição real (lat/lon), altitude,
  potência, FC, cadência e velocidade. No fim, um `.fit` com o percurso em Lisboa.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..shared import fit, load, physics
from ..shared.movement import ROAD_BIKE, Bike
from ..world.navigation import Navigator, fastest_route
from .world import World

GRADE_SEND_S = 2.0              # no máximo um declive novo ao rolo a cada 2 s
GRADE_SEND_MIN = 0.3            # … e só se mudar pelo menos 0,3 %
OPTIONS_AHEAD_M = 120.0         # mostra as escolhas da próxima interseção a esta distância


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
    difficulty: float = 0.5               # parte do declive que o rolo sente
    extra_kg: float = 0.0                 # carga (encomendas)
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
    _acc_s: float = 0.0
    _last_z: float | None = None
    _street: str = ""
    _limits: dict = field(default_factory=dict)

    @classmethod
    def start(cls, world: World, junction: int, weight_kg: float, ftp_w: float, access=None,
              difficulty: float = 0.5, wall: float | None = None) -> "Ride":
        nav = Navigator.at(world.g, junction, "bike", access=access)
        r = cls(world, nav, weight_kg, ftp_w, difficulty, start_wall=wall if wall is not None else time.time())
        r._street = nav.edge.name or nav.edge.highway
        r.say(f"Partida: {r._street}")
        return r

    # ------------------------------------------------------------ comandos do atleta
    def say(self, text: str) -> None:
        self.events.append(Event(self.t, text))
        del self.events[:-30]

    def turn(self, arrow: str) -> None:
        """«esquerda», «direita» ou «em frente» na próxima interseção; «trás» dá meia-volta já."""
        if arrow == "trás":
            try:
                self.nav.turn_around()
                self.say("Meia-volta")
                self._reroute()
            except ValueError as err:
                self.say(str(err))
            return
        self.nav.press(arrow)
        self.say(f"Na próxima: {arrow}")

    def go_to(self, junction: int | None, name: str = "") -> None:
        """Destino do GPS (None tira o destino)."""
        self.destination, self.destination_name, self.arrived = junction, name, False
        if junction is None:
            self.nav.route = []
            self.say("Sem destino: volta livre")
            return
        self._reroute()
        self.say(f"Destino: {name or 'marcado'} · {self.route_left_m() / 1000:.1f} km")

    def _reroute(self) -> None:
        if self.destination is None:
            return
        bike = Bike(self.weight_kg, self.ftp_w)
        start = self.nav.junction_ahead
        route = [] if start == self.destination else fastest_route(
            self.world.g, start, self.destination, bike, 0.75, access=self.nav.access)
        if route is None:
            self.say("O destino não tem caminho aberto (zona fechada?)")
            self.destination = None
            self.nav.route = []
        else:
            self.nav.route = list(route)

    def route_left_m(self) -> float:
        g = self.world.g
        return self.nav.remaining_on_edge + sum(g.edges[e].length for e, _ in self.nav.route)

    # ------------------------------------------------------------ passo
    def step(self, dt: float, power_w: float | None, cadence: float | None = None,
             hr_bpm: int | None = None, pedals: dict | None = None) -> None:
        if dt <= 0:
            return
        self.power_w, self.cadence, self.hr_bpm = power_w, cadence, hr_bpm
        grade = self.nav.grade()
        bike = ROAD_BIKE
        mass = self.weight_kg + bike.mass_kg + self.extra_kg
        self.v = physics.step_velocity(mass, bike.cda, bike.crr, self.v, power_w or 0.0, grade / 100, dt)
        moved = self.v * dt
        if self.destination is not None and not self.arrived and self.route_left_m() <= max(moved, 3.0):
            moved = min(moved, self.route_left_m())
            self.arrived = True
            self.say(f"Chegaste: {self.destination_name or 'destino'}")
        before = self.nav.travelled_m
        log_n = len(self.nav.log)
        entered = self.nav.advance(moved)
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
            elif msg == "meia-volta":
                self.say("Meia-volta")
                self._reroute()
        if entered:
            self._street = entered[-1]
        x, y, z, _ = self.position()
        if self._last_z is not None and z > self._last_z:
            self.ascent_m += z - self._last_z
        self._last_z = z
        self.t += dt
        self._acc_s += dt
        while self._acc_s >= 1.0:
            self._acc_s -= 1.0
            lat, lon = self.world.g.projection.to_latlon(x, y)
            self.samples.append(fit.Sample(self.start_wall + self.t, power_w, hr_bpm, cadence, self.v,
                                           round(self.distance_m, 1), round(z, 1), round(grade, 1), lat, lon,
                                           **{k: v for k, v in (pedals or {}).items()
                                              if k in ("balance_left", "te_left", "te_right",
                                                       "ps_left", "ps_right", "ps_combined")}))

    def trainer_command(self) -> float | None:
        """O declive a enviar agora ao rolo, ou None se não for preciso (pouco mudou / muito cedo)."""
        g = physics.trainer_grade(self.nav.grade(), self.difficulty)
        if self.t - self._last_send_t < GRADE_SEND_S:
            return None
        if self.trainer_grade is not None and abs(g - self.trainer_grade) < GRADE_SEND_MIN:
            return None
        self._last_send_t, self.trainer_grade = self.t, round(g, 1)
        return self.trainer_grade

    # ------------------------------------------------------------ o que o ecrã mostra
    def position(self) -> tuple[float, float, float, float]:
        return self.world.at(self.nav.edge, self.nav.forward, self.nav.offset_m)

    def options(self) -> list[dict]:
        if self.nav.remaining_on_edge > OPTIONS_AHEAD_M:
            return []
        pending = self.nav.pending
        out = []
        for o in self.nav.options():
            out.append({"label": o.label, "name": o.name, "suggested": o.suggested, "locked": o.locked,
                        "chosen": bool(pending and pending in o.label)})
        return out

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
                nxt = [o for o in g.outgoing(g.end_of(e, fwd), "bike", self.nav.access)
                       if not (o[0].id == e.id and o[1] != fwd)]
                if not nxt:
                    break
                e, fwd = nxt[0]
                off = 0.0
        return out

    def state(self) -> dict:
        x, y, z, head = self.position()
        lat, lon = self.world.g.projection.to_latlon(x, y)
        junction = self.world.g.junctions[self.nav.junction_ahead]
        return {
            "t": round(self.t, 1), "x": round(x, 1), "y": round(y, 1), "z": round(z, 1), "heading": round(head, 1),
            "lat": round(lat, 6), "lon": round(lon, 6),
            "speed_kmh": round(self.v * 3.6, 1), "power_w": self.power_w, "cadence": self.cadence,
            "hr_bpm": self.hr_bpm, "grade": round(self.nav.grade(), 1), "trainer_grade": self.trainer_grade,
            "distance_km": round(self.distance_m / 1000, 2), "ascent_m": round(self.ascent_m),
            "street": self._street, "zone": junction.zone,
            "to_junction_m": round(self.nav.remaining_on_edge), "options": self.options(),
            "destination": self.destination_name if self.destination is not None else None,
            "route_left_km": round(self.route_left_m() / 1000, 2) if self.destination is not None else None,
            "route": self.route_points(), "arrived": self.arrived,
            "tss": round(self.tss(), 1),
            "events": [{"t": round(e.t), "text": e.text} for e in self.events[-6:]],
        }

    def route_points(self, limit_m: float = 3000.0) -> list[list[float]]:
        """A linha do GPS a desenhar (até `limit_m` à frente)."""
        if self.destination is None:
            return []
        g = self.world.g
        pts, d = [], 0.0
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
        powers = [s.power_w or 0.0 for s in self.samples]
        return (load.tss(powers, self.ftp_w) or 0.0) if len(powers) >= 30 else 0.0

    # ------------------------------------------------------------ fim
    def finish(self, out_dir: str | Path, name: str = "volta") -> Path | None:
        if len(self.samples) < 5:
            return None
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H%M", time.localtime(self.start_wall))
        return fit.write_activity(out / f"{stamp}_{name}.fit", "bike", self.samples, name_hint=name)


def heading_text(deg: float) -> str:
    ang = deg % 360
    return ("este", "nordeste", "norte", "noroeste", "oeste", "sudoeste", "sul", "sudeste")[int((ang + 22.5) // 45) % 8]


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
