"""O jogo a correr: liga a volta (`Ride`) aos aparelhos (o hub do banco de testes),
ao rolo (declive) e ao perfil do jogador (nível, zonas abertas, XP).

Sem aparelhos, há o modo **teclado**: a potência sobe e desce com as teclas
(para experimentar o mundo, ou testar sem o rolo).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from ..game.progression import Profile, xp_for_level
from ..training import athlete as athlete_mod
from ..world import metro
from ..world.metromap import LABELS
from .ride import Ride
from .world import World

TICK_S = 0.25
PLACES = {                                   # pontos de partida e destinos (lat, lon)
    "Cais do Sodré": (38.7062, -9.1444), "Praça do Comércio": (38.7075, -9.1365),
    "Miradouro de Santa Luzia": (38.7117, -9.1301), "Castelo de São Jorge": (38.7126, -9.1335),
    "Campo das Cebolas": (38.7090, -9.1310), "Largo do Chafariz de Dentro": (38.7118, -9.1263),
    "Rossio": (38.7139, -9.1394), "Marquês de Pombal": (38.7253, -9.1500),
    "Graça": (38.7166, -9.1310), "Estrela": (38.7139, -9.1600),
    **{n: p for n, p in LABELS.items() if n != "Baixa"},
}


class Player:
    """O perfil do jogador guardado em ~/ErgQuest/jogador.json (XP por modalidade)."""

    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.xp: dict[str, float] = {k: float(v) for k, v in data.get("xp", {}).items()}

    def profile(self, athlete) -> Profile:
        return Profile("eu", athlete.weight_kg, athlete.ftp_w, xp=dict(self.xp))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"xp": self.xp}, ensure_ascii=False, indent=1), encoding="utf-8")


class Game:
    def __init__(self, bench, home: str | Path, world: World | None = None, clock=time.monotonic):
        self.bench = bench
        self.home = Path(home)
        self.clock = clock
        self.player = Player(self.home / "jogador.json")
        self._world = world
        self._loading = threading.Event()
        self.ride: Ride | None = None
        self.mode = "aparelhos"                  # ou "teclado"
        self.virtual_w = 150.0
        self.last_result: dict | None = None
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_t: float | None = None
        self._places: dict[str, int] = {}

    # ------------------------------------------------------------ mundo
    @property
    def world(self) -> World:
        if self._world is None:
            with self.lock:
                if self._world is None:
                    self._world = World()
        return self._world

    def load_in_background(self) -> None:
        threading.Thread(target=lambda: self.world, daemon=True).start()

    @property
    def ready(self) -> bool:
        return self._world is not None

    def athlete(self):
        return athlete_mod.load(self.home / "atleta.json")

    def access(self):
        return self.player.profile(self.athlete()).access("bike")

    def level(self) -> int:
        return self.player.profile(self.athlete()).level_in("bike")

    def _junction(self, name: str) -> int:
        if name not in self._places:
            g = self.world.g
            lat, lon = PLACES[name]
            self._places[name] = g.nearest(*g.projection.to_xy(lat, lon), sport="bike").id
        return self._places[name]

    def places(self) -> list[dict]:
        acc = self.access()
        out = []
        for name in PLACES:
            j = self.world.g.junctions[self._junction(name)]
            zone = metro.any_zone(j.zone) if j.zone else None
            out.append({"name": name, "zone": zone.name if zone else "", "open": not j.zone or j.zone in acc.zones,
                        "opens_at": zone.level if zone else 1})
        return out

    # ------------------------------------------------------------ volta
    def start(self, place: str, mode: str = "aparelhos", difficulty: float = 0.5) -> dict:
        if place not in PLACES:
            raise ValueError(f"sítio desconhecido: {place}")
        acc = self.access()
        j = self._junction(place)
        zone = self.world.g.junctions[j].zone
        if zone and zone not in acc.zones:
            raise ValueError(f"{place} fica numa zona ainda fechada (nível {metro.any_zone(zone).level})")
        a = self.athlete()
        with self.lock:
            self.ride = Ride.start(self.world, j, a.weight_kg, a.ftp_w, access=acc, difficulty=difficulty)
            self.mode = mode if mode in ("aparelhos", "teclado") else "aparelhos"
            self.last_result = None
            self._last_t = None
        self.bench.log(f"jogo: volta a partir de {place} ({'potência dos aparelhos' if self.mode == 'aparelhos' else 'potência pelo teclado'})")
        self._ensure_loop()
        return self.state()

    def go_to(self, place: str | None) -> None:
        with self.lock:
            if self.ride is None:
                raise ValueError("ainda não começaste")
            if place is None:
                self.ride.go_to(None)
                return
            if place not in PLACES:
                raise ValueError(f"sítio desconhecido: {place}")
            self.ride.go_to(self._junction(place), place)

    def turn(self, arrow: str) -> None:
        with self.lock:
            if self.ride is not None:
                self.ride.turn(arrow)

    def profile(self) -> list:
        with self.lock:
            return self.ride.ahead_profile() if self.ride else []

    def nudge_watts(self, delta: float) -> None:
        with self.lock:
            self.virtual_w = max(0.0, min(1500.0, self.virtual_w + delta))

    def stop(self) -> dict | None:
        with self.lock:
            ride, self.ride = self.ride, None
        if ride is None:
            return None
        path = ride.finish(self.home / "atividades", "volta no mundo")
        prof = self.player.profile(self.athlete())
        before = prof.level_in("bike")
        gained = prof.add_session(ride.tss(), [], "bike") if ride.samples else 0
        self.player.xp = dict(prof.xp)
        self.player.save()
        after = prof.level_in("bike")
        self.last_result = {"fit": str(path) if path else None, "distance_km": round(ride.distance_m / 1000, 2),
                            "ascent_m": round(ride.ascent_m), "minutes": round(ride.t / 60, 1),
                            "tss": round(ride.tss(), 1), "xp": gained, "level": after,
                            "level_up": after > before}
        self.bench.log(f"jogo: volta terminada · {self.last_result['distance_km']} km · "
                       f"+{gained} XP · .fit {path.name if path else 'não gravado (curta demais)'}")
        return self.last_result

    # ------------------------------------------------------------ ciclo
    def _ensure_loop(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(TICK_S):
            try:
                self.tick(self.clock())
            except Exception as err:                    # um erro num passo não deita o jogo abaixo
                self.bench.log(f"jogo: erro no passo: {err}")

    def _trainer(self) -> str | None:
        st = self.bench.state()
        ctl = [c["address"] for c in st["controllables"]]
        return ctl[0] if ctl else None

    def tick(self, now: float) -> None:
        with self.lock:
            ride = self.ride
            if ride is None:
                self._last_t = None
                return
            dt = 0.0 if self._last_t is None else min(1.0, now - self._last_t)
            self._last_t = now
            if self.mode == "teclado":
                live = self.bench.hub.live("bike")
                ride.step(dt, self.virtual_w, 85.0, live.hr_bpm)
            else:
                live = self.bench.hub.live("bike")
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, live.pedals)
            grade = ride.trainer_command()
        if grade is not None and self.mode == "aparelhos":
            trainer = self._trainer()
            if trainer:
                try:
                    self.bench.grade(trainer, grade)
                except Exception as err:
                    self.bench.log(f"jogo: o declive não chegou ao rolo: {err}")

    def close(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------ estado para o ecrã
    def state(self) -> dict:
        lvl = self.level()
        acc_next = self.access().next_unlock() if self.ready else None
        with self.lock:
            ride = self.ride.state() if self.ride else None
        live = self.bench.hub.live("bike")
        return {
            "ready": self.ready, "mode": self.mode, "virtual_w": self.virtual_w,
            "level": lvl, "xp": round(self.player.xp.get("bike", 0)), "xp_next": xp_for_level(lvl + 1),
            "next_unlock": acc_next, "ride": ride, "result": self.last_result,
            "devices": {"power": live.sources.get("power_w"), "hr": live.sources.get("hr_bpm"),
                        "trainer": self._trainer()},
        }
