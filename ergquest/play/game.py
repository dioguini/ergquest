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
from ..devices.adapters import MANUAL_TREADMILL
from .deliveries import Courier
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
ROW_PLACES = {                               # docas e cais no rio (lat, lon)
    "Cais do Sodré (doca)": (38.7052, -9.1455), "Terreiro do Paço (cais)": (38.7087, -9.1284),
    "Santa Apolónia (doca)": (38.7108, -9.1252), "Alcântara (doca)": (38.6999, -9.1655),
    "Belém (doca)": (38.6934, -9.2227), "Algés (doca)": (38.6941, -9.2345),
    "Paço de Arcos (cais)": (38.6913, -9.2965), "Cacilhas (cais)": (38.6847, -9.1468),
    "Parque das Nações (doca)": (38.7582, -9.0910), "Montijo (cais)": (38.7447, -8.9826),
}
SPORTS = ("bike", "run", "row")
SPORT_NAMES = {"bike": "Ciclismo", "run": "Corrida", "row": "Remo"}
RUN_START_KMH = 9.0


class Player:
    """O perfil do jogador guardado em ~/ErgQuest/jogador.json (XP por modalidade)."""

    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.xp: dict[str, float] = {k: float(v) for k, v in data.get("xp", {}).items()}
        self.jobs_done: dict[str, int] = {k: int(v) for k, v in data.get("jobs_done", {}).items()}
        self.ratings: list[int] = [int(s) for s in data.get("ratings", [])][-200:]
        self.abandons = int(data.get("abandons", 0))

    def profile(self, athlete) -> Profile:
        return Profile("eu", athlete.weight_kg, athlete.ftp_w, run_threshold_mps=1000.0 / athlete.run_pace_s_km,
                       row_ftp_w=athlete.row_ftp_w, xp=dict(self.xp), ratings=list(self.ratings),
                       abandons=self.abandons, jobs_done=dict(self.jobs_done))

    def keep(self, prof: Profile) -> None:
        self.xp, self.jobs_done = dict(prof.xp), dict(prof.jobs_done)
        self.ratings, self.abandons = list(prof.ratings)[-200:], prof.abandons

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"xp": self.xp, "jobs_done": self.jobs_done, "ratings": self.ratings,
                                         "abandons": self.abandons}, ensure_ascii=False, indent=1),
                             encoding="utf-8")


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
        self._places: dict[tuple[str, str], int] = {}
        self.sport = "bike"
        self.manual_treadmill = False
        self.courier: Courier | None = None
        self.paused = False
        self._now: float | None = None
        self._offers_t = -1e9
        self._gps_job = False                    # o destino do GPS é o da missão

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

    def access(self, sport: str | None = None):
        return self.player.profile(self.athlete()).access(sport or self.sport)

    def level(self, sport: str | None = None) -> int:
        return self.player.profile(self.athlete()).level_in(sport or self.sport)

    @staticmethod
    def place_names(sport: str) -> dict:
        return ROW_PLACES if sport == "row" else PLACES

    def _junction(self, name: str, sport: str | None = None) -> int:
        sport = sport or self.sport
        key = (sport, name)
        if key not in self._places:
            g = self.world.g
            lat, lon = self.place_names(sport)[name]
            if sport == "row":                       # a doca (cais) mais próxima na rede do rio
                net = g.main_network("row")
                j = g.nearest(*g.projection.to_xy(lat, lon), where=lambda j: j.dock and j.id in net)
            else:
                j = g.nearest(*g.projection.to_xy(lat, lon), sport=sport)
            self._places[key] = j.id
        return self._places[key]

    def _landmarks(self) -> dict[str, tuple[float, float]]:
        proj = self.world.g.projection
        return {n: proj.to_xy(*ll) for n, ll in {**PLACES, **ROW_PLACES}.items()}

    def _zone(self, jid: int, sport: str) -> str:
        """A zona que conta para abrir este sítio: no remo, a do rio junto à doca."""
        g = self.world.g
        z = g.junctions[jid].zone
        if sport == "row" and not z.startswith("r-"):
            zs = sorted(g.junctions[g.end_of(e, f)].zone for e, f in g.outgoing(jid, "row"))
            z = next((x for x in zs if x.startswith("r-")), z)
        return z

    def places(self, sport: str | None = None) -> list[dict]:
        sport = sport or self.sport
        acc = self.access(sport)
        out = []
        for name in self.place_names(sport):
            zid = self._zone(self._junction(name, sport), sport)
            zone = metro.any_zone(zid) if zid else None
            out.append({"name": name, "zone": zone.name if zone else "", "open": not zid or zid in acc.zones,
                        "opens_at": zone.level if zone else 1})
        return out

    # ------------------------------------------------------------ volta
    def start(self, place: str, mode: str = "aparelhos", difficulty: float = 0.5, sport: str = "bike") -> dict:
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        if place not in self.place_names(sport):
            raise ValueError(f"sítio desconhecido: {place}")
        acc = self.access(sport)
        j = self._junction(place, sport)
        zone = self._zone(j, sport)
        if zone and zone not in acc.zones:
            raise ValueError(f"{place} fica numa zona ainda fechada (nível {metro.any_zone(zone).level})")
        a = self.athlete()
        with self.lock:
            if self.ride is not None:
                raise ValueError("já há uma volta a decorrer: termina-a primeiro")
            self.sport = sport
            self.ride = Ride.start(self.world, j, a.weight_kg, a.ftp_w, access=acc, difficulty=difficulty, sport=sport,
                                   run_threshold_mps=1000.0 / a.run_pace_s_km, row_ftp_w=a.row_ftp_w)
            self.mode = mode if mode in ("aparelhos", "teclado") else "aparelhos"
            self.last_result = None
            self._last_t = None
            self.paused = False
            self._gps_job = False
            self.courier = Courier(self.world, self.player.profile(a), access=acc, sport=sport,
                                   landmarks=self._landmarks())
            self._offers_t = -1e9
            self.manual_treadmill = False
            if sport == "run" and (self.mode == "teclado" or not self._run_device()):
                # sem passadeira ligada (ou modo teclado): passadeira manual, com a velocidade indicada aqui
                self.manual_treadmill = True
                if not self.bench.treadmill_on:
                    self.bench.treadmill_action("on")
                self.bench.treadmill_action("speed", RUN_START_KMH)
                self.bench.treadmill_action("incline", 0.0)
        what = {"bike": "volta de bicicleta", "run": "corrida", "row": "remada"}[sport]
        self.bench.log(f"jogo: {what} a partir de {place} ({'aparelhos' if self.mode == 'aparelhos' else 'teclado'})")
        self._ensure_loop()
        return self.state()

    def go_to(self, place: str | None) -> None:
        with self.lock:
            if self.ride is None:
                raise ValueError("ainda não começaste")
            if place is None:
                self.ride.go_to(None)
                return
            if place not in self.place_names(self.sport):
                raise ValueError(f"sítio desconhecido: {place}")
            self._gps_job = False
            self.ride.go_to(self._junction(place), place)

    def turn(self, arrow: str) -> None:
        with self.lock:
            if self.ride is not None:
                self.ride.turn(arrow)

    def profile(self) -> list:
        with self.lock:
            return self.ride.ahead_profile() if self.ride else []

    # ------------------------------------------------------------ entregas
    def now(self) -> float:
        return self._now if self._now is not None else self.clock()

    def _need_ride(self):
        if self.ride is None or self.courier is None:
            raise ValueError("ainda não começaste")

    def accept(self, oid: str) -> dict:
        with self.lock:
            self._need_ride()
            job = self.courier.accept(oid, self.now())
            self.ride.say(f"Aceite: {job.order.source.name} → {job.dropoff.name}")
            self._follow_job()
            return self.courier.job_view(job, self.now())

    def abandon(self, oid: str) -> dict:
        with self.lock:
            self._need_ride()
            res = self.courier.abandon(oid, self.now())
            self.ride.say("Missão abandonada (a reputação desce)")
            self._follow_job()
            return res

    def new_offers(self) -> None:
        with self.lock:
            self._need_ride()
            x, y, _, _ = self.ride.position()
            self.courier.refresh(x, y, self.ride.nav.junction_ahead)
            self._offers_t = self.now()

    def pause(self, on: bool) -> None:
        with self.lock:
            self._need_ride()
            if on and not self.paused:
                self.courier.pause(self.now())
                self.ride.say("Pausa: o prazo para, a comida quase não arrefece")
            elif not on and self.paused:
                self.courier.resume(self.now())
                self.ride.say("De volta à estrada")
            self.paused = on
            self._last_t = None

    def _follow_job(self) -> None:
        """O GPS segue a próxima paragem da missão em curso."""
        job = self.courier.current() if self.courier else None
        stop = job.next_stop if job else None
        if stop is not None:
            if self.ride.destination != stop.junction or not self._gps_job:
                self._gps_job = True
                self.ride.go_to(stop.junction, stop.name)
        elif self._gps_job:
            self._gps_job = False
            self.ride.go_to(None)

    def nudge_watts(self, delta: float) -> None:
        """Teclado: ±watts (bicicleta e remo) ou ±velocidade da passadeira (corrida: ±0,5 km/h)."""
        with self.lock:
            if self.sport == "run" and self.ride is not None:
                if self.manual_treadmill:
                    self.bench.treadmill_action("nudge_speed", 0.5 if delta > 0 else -0.5)
                return
            self.virtual_w = max(0.0, min(1500.0, self.virtual_w + delta))

    def nudge_incline(self, delta: float) -> None:
        """Corrida com passadeira manual: a inclinação que puseste na passadeira."""
        with self.lock:
            if self.sport == "run" and self.manual_treadmill:
                self.bench.treadmill_action("nudge_incline", 0.5 if delta > 0 else -0.5)

    def _run_device(self) -> bool:
        from ..devices.hub import Kind
        return any(d.kind in (Kind.TREADMILL, Kind.FOOTPOD) for d in self.bench.devices()
                   if d.id != MANUAL_TREADMILL.id)

    def stop(self) -> dict | None:
        with self.lock:
            ride, self.ride = self.ride, None
        if ride is None:
            return None
        courier, self.courier = self.courier, None
        if self.manual_treadmill:
            self.bench.treadmill_action("off")
            self.manual_treadmill = False
        now = self.now()
        if courier is not None:
            for o in list(courier.board.active()):          # o que fica por entregar conta como abandono
                courier.abandon(o.id, now)
        path = ride.finish(self.home / "atividades", {"bike": "volta no mundo", "run": "corrida no mundo",
                                                      "row": "remada no rio"}[ride.sport])
        prof = courier.profile if courier is not None else self.player.profile(self.athlete())
        stars = courier.stars() if courier is not None else []
        sport = ride.sport
        before = prof.level_in(sport)
        gained = prof.add_session(ride.tss(), stars, sport) if ride.samples else 0
        self.player.keep(prof)
        self.player.save()
        self.paused = False
        after = prof.level_in(sport)
        self.last_result = {"fit": str(path) if path else None, "distance_km": round(ride.distance_m / 1000, 2),
                            "ascent_m": round(ride.ascent_m), "minutes": round(ride.t / 60, 1),
                            "tss": round(ride.tss(), 1), "xp": gained, "level": after,
                            "level_up": after > before, "sport": sport, "deliveries": courier.done if courier else [],
                            "abandoned": courier.abandons if courier else 0}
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
            self._now = now
            if self.paused:
                return
            dt = 0.0 if self._last_t is None else min(1.0, now - self._last_t)
            self._last_t = now
            ride.extra_kg = self.courier.carried_kg if self.courier else 0.0
            if ride.sport == "run":
                if self.manual_treadmill and self.bench.treadmill_on:
                    self.bench.hub.feed(MANUAL_TREADMILL.id, self.bench.treadmill.reading(self.bench.clock()))
                live = self.bench.hub.live("run")
                incline = self.bench.treadmill.incline_pct if self.manual_treadmill else None
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, speed_mps=live.speed_mps, incline_pct=incline)
            elif self.mode == "teclado":
                live = self.bench.hub.live(ride.sport)
                ride.step(dt, self.virtual_w, 85.0 if ride.sport == "bike" else 26.0, live.hr_bpm)
            elif ride.sport == "row":
                live = self.bench.hub.live("row")
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, speed_mps=live.speed_mps,
                          stroke_count=live.stroke_count)
            else:
                live = self.bench.hub.live("bike")
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, live.pedals)
            grade = ride.trainer_command()
            if self.courier is not None:
                self._tick_jobs(now)
        if grade is not None and self.mode == "aparelhos":
            trainer = self._trainer()
            if trainer:
                try:
                    self.bench.grade(trainer, grade)
                except Exception as err:
                    self.bench.log(f"jogo: o declive não chegou ao rolo: {err}")

    def _tick_jobs(self, now: float) -> None:
        ride, c = self.ride, self.courier
        x, y, _, _ = ride.position()
        at = ride.destination if ride.arrived and self._gps_job else None
        for msg in c.arrive(x, y, now, at, smoothness=ride.smoothness()):
            ride.say(msg)
        self._follow_job()
        if not c.board.active() and c.needs_offers(x, y) and now - self._offers_t > 20:
            self._offers_t = now
            if c.refresh(x, y, ride.nav.junction_ahead):
                ride.say("📱 Novos pedidos no telemóvel")

    def close(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------ estado para o ecrã
    def state(self, sport: str | None = None) -> dict:
        sport = sport if sport in SPORTS else self.sport
        if self.ride is not None:
            sport = self.ride.sport
        prof = self.player.profile(self.athlete())
        lvl = prof.level_in(sport)
        acc_next = prof.access(sport).next_unlock() if self.ready else None
        with self.lock:
            ride = self.ride.state() if self.ride else None
            jobs = self.courier.state(self.now()) if self.courier else None
        live = self.bench.hub.live(sport)
        return {
            "sport": sport, "levels": {s: prof.level_in(s) for s in SPORTS},
            "treadmill": {"manual": self.manual_treadmill, "speed_kmh": self.bench.treadmill.speed_kmh,
                          "incline_pct": self.bench.treadmill.incline_pct} if sport == "run" else None,
            "ready": self.ready, "mode": self.mode, "virtual_w": self.virtual_w,
            "level": lvl, "xp": round(self.player.xp.get(sport, 0)), "xp_next": xp_for_level(lvl + 1),
            "next_unlock": acc_next, "ride": ride, "result": self.last_result,
            "jobs": jobs, "paused": self.paused,
            "devices": {"power": live.sources.get("power_w"), "hr": live.sources.get("hr_bpm"),
                        "speed": live.sources.get("speed_mps"),
                        "trainer": self._trainer() if sport == "bike" else None},
        }
