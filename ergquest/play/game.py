"""O jogo a correr: liga a volta (`Ride`) aos aparelhos (o hub do banco de testes),
ao rolo (declive) e ao perfil do jogador (nível, zonas abertas, XP).

Sem aparelhos, há o modo **teclado**: a potência sobe e desce com as teclas
(para experimentar o mundo, ou testar sem o rolo).
"""
from __future__ import annotations

import json
import math
import random
import re
import threading
import time
from pathlib import Path

from ..game import strength
from ..game.progression import TIER_GATES, XP_PER_STAR, Profile, xp_for_level
from ..training import athlete as athlete_mod
from ..training import coach as coach_mod
from ..training import thresholds as thr_mod
from ..training.aerobia import SOURCES as AEROBIC_SOURCES, AerobicStore, estimate as aerobic_estimate
from ..world import metro
from ..world.metromap import LABELS
from ..world.navigation import fastest_route
from ..shared import physics
from ..shared.movement import Bike, Rower, Runner, time_for
from ..devices.adapters import MANUAL_TREADMILL, DomyosRower as _Domyos
from ..bench.diagnostic import Diagnostic
from ..bench.testes import Checklist
from .activities import Activities
from . import analise
from . import bots as bt
from . import ranking as rank_mod
from . import terreno as terrain_mod
from . import volta as tour_mod
from . import desafios as dz
from . import conquistas as cq
from . import eventos as ev
from . import gorjetas as tips_mod
from .ambiente import Ambient
from .tempo import Weather
from .clientes import GOOD, LEVELS, STORY_STARS, Clients, client_key, level_of
from .turnos import Shift, ShiftLog
from .deliveries import Courier
from .gym import Gym
from .npcs import Crowd
from .online import OnlineClient, OnlineError
from .options import Options, apply as apply_options
from .pedidos import RADIUS_X, Surprises, summary as job_summary, xp_estimate
from ..game.esforco import HARD, zone_xp
from .quests import Quests
from . import racing
from . import segments as seg_mod
from . import rotas as routes_mod
from .guia import ROUTE as GUIDE_ROUTE, TRIP as GUIDE_TRIP, GuidedRide, GuideStore, estimate as guide_estimate
from .ride import Ride
from .venues import Circuit, VenueRide, circuit_for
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
OFFERS_MOVE_M = 200.0            # a cada tanto andado, os pedidos acertam-se pela zona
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
        self.robustness = 0.0                    # vem das sessões de ginásio nas atividades (não se guarda aqui)

    def profile(self, athlete) -> Profile:
        return Profile("eu", athlete.weight_kg, athlete.ftp_w, run_threshold_mps=1000.0 / athlete.run_pace_s_km,
                       row_ftp_w=athlete.row_ftp_w, xp=dict(self.xp), ratings=list(self.ratings),
                       abandons=self.abandons, jobs_done=dict(self.jobs_done), robustness=self.robustness)

    def keep(self, prof: Profile) -> None:
        self.xp, self.jobs_done = dict(prof.xp), dict(prof.jobs_done)
        self.ratings, self.abandons = list(prof.ratings)[-200:], prof.abandons

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"xp": self.xp, "jobs_done": self.jobs_done, "ratings": self.ratings,
                                         "abandons": self.abandons}, ensure_ascii=False, indent=1),
                             encoding="utf-8")


class Game:
    def __init__(self, bench, home: str | Path, world: World | None = None, clock=time.monotonic,
                 open_all: bool = False):
        self.bench = bench
        self.open_all = open_all                 # modo de teste: tudo aberto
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
        self._closed = False
        self._last_t: float | None = None
        self._places: dict[tuple[str, str], int] = {}
        self.sport = "bike"
        self.manual_treadmill = False
        self.courier: Courier | None = None
        self.quests: Quests | None = None        # táxi, recados, perseguições
        self.crowd: Crowd | None = None          # NPCs à volta do atleta (só no mundo aberto)
        self.race: racing.Race | None = None     # corrida contra NPCs num recinto
        self.group: racing.GroupRide | None = None   # pelotão na cidade
        self._group_d: float | None = None
        self.training: dict | None = None
        self._train_acc = 0.0
        self.paused = False
        self._now: float | None = None
        self._offers_t = -1e9
        self._offers_xy, self._said_t = None, -1e9
        self._looking = (None, -1e9)             # o pedido aberto no ecrã: não desaparece enquanto o vê
        self.surprises: Surprises | None = None
        self.clients = Clients(self.home / "clientes.json")      # clientes habituais e histórias
        self.shift_log = ShiftLog(self.home / "turnos.json")
        self.turno: Shift | None = None
        self._shifts: list[dict] = []            # os turnos acabados nesta volta
        self._client_xp = 0
        self._stories: list[dict] = []
        self.weather: Weather | None = None      # o tempo real (Open-Meteo), ligado no arranque; sem ele, o vento de base
        self._env: Ambient | None = None
        self._env_t = -1e9
        self._efforts: list[dict] = []           # os esforços feitos nesta volta, por zona
        self._weather_xp = 0
        self._surprise_xp: list[dict] = []
        self._gps_job = False                    # o destino do GPS é o da missão
        self.gps_free = False                    # o atleta desligou o GPS: volta livre mesmo com missão
        self.options = Options(self.home / "opcoes.json")
        apply_options(self.options)
        self._circuits: dict[str, Circuit] = {}
        self.activities = Activities(self.home / "atividades")
        self.gym = Gym(self.activities, getattr(bench, "hub", None), self.athlete)
        self.refresh_robustness()
        self.coach = coach_mod.Coach(self.home / "plano.json", library=bench.desk.library)
        self.records = seg_mod.Records(self.home / "segmentos.json")
        self.thresholds = thr_mod.Thresholds(self.activities, self.home / "limiares.json")
        self._segments: dict | None = None
        self.seg_tracker: seg_mod.SegmentTracker | None = None
        self.lap_tracker: seg_mod.LapTracker | None = None
        self.offer_pick = 0                      # o pedido escolhido com o comando
        self.brick: dict | None = None           # bicicleta ↔ corrida: as partes da mesma sessão
        self._transition = False
        self.guide_store = GuideStore(self.home / "guia.json")
        self.guide: GuidedRide | None = None     # a volta guiada da primeira vez
        self.online = OnlineClient(self.home)    # o servidor online: quem está perto, conversas, desafios
        self.crits = dz.CritStore(self.home / "crits.json")
        self.aerobic = AerobicStore(self.home / "aerobia.json")
        self.bot_history = bt.BotHistory(self.home / "desafios-bots.json")
        self.categories = rank_mod.CategoryLog(self.home / "categorias.json")   # a categoria (W/kg) de cada desporto
        self.tours = tour_mod.Tours(self.home / "volta.json", clock=lambda: self.wall())   # a Volta a Lisboa
        self.stage_podium: dict | None = None
        self.climb_log = analise.ClimbLog(self.home / "analise.json")   # as subidas dos treinos no terreno
        self._climbs: tuple | None = None
        self._aerobic_ride: list[dict] = []      # as avaliações desta volta (para o resultado)
        self.challenge: dz.ChallengeRun | None = None
        self._online_auto = False
        self.achievements = cq.Achievements(self.home / "conquistas.json")
        self.ratings = tips_mod.Ratings(self.home / "avaliacoes.json")   # a avaliação do estafeta e as gorjetas
        self.routes = routes_mod.Routes(self.home / "rotas.json")       # as rotas do atleta (.gpx)
        self._route_segs: dict | None = None
        self._points_cache: dict = {}            # os prémios de montanha e as metas volantes de cada rota
        self._pts_live: dict | None = None       # os que estão a decorrer nesta volta
        self.wall = time.time                    # a hora do relógio (as datas especiais)
        self._event: ev.Event | None = None      # a data especial do dia em que a volta começou
        self._tips: list[dict] = []
        self._rated = (0, 0)
        self._rating_before: float | None = None
        self._tip_rng = random.Random()
        self._zones: dict[str, dict] = {}        # por zona, nesta volta: km, entregas e serviços
        self._zone_d = 0.0
        self._zone_n = (0, 0)
        self._reward_base: list[dict] | None = None
        self._mission_told: set[str] = set()
        self._mission_acc = 0.0
        self._ride_wall = 0.0
        self.diag = Diagnostic(bench, self.home / "diagnostico")     # testes com os aparelhos reais
        self.checklist = Checklist(self.home / "testes.json")
        self._diag_auto = False                  # começou com a volta (a opção ligada): pára com ela
        self._diag_acc = 0.0
        self._diag_grade: float | None = None
        bench.controller_hook = self.controller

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

    # ------------------------------------------------------------ ginásio e Robustez
    def refresh_robustness(self) -> float:
        """A Robustez das sessões de ginásio dos últimos 28 dias (decai sozinha com o tempo)."""
        try:
            self.player.robustness = self.gym.robustness()
        except OSError:
            pass
        return self.player.robustness

    def gym_view(self) -> dict:
        self.refresh_robustness()
        return self.gym.view()

    def gym_log(self, a: dict) -> dict:
        out = self.gym.log_manual(a.get("date"), a.get("time"), a.get("minutes"), a.get("type", "forca"),
                                  a.get("rpe", 6), a.get("note", ""))
        return {**out, "robustness": self.refresh_robustness()}

    def gym_import(self, a: dict) -> dict:
        import base64
        try:
            data = base64.b64decode(a.get("data") or "", validate=True)
        except ValueError:
            raise ValueError("ficheiro mal enviado")
        out = self.gym.import_fit(a.get("name") or "importado.fit", data)
        return {**out, "robustness": self.refresh_robustness()}

    def gym_start(self, a: dict) -> dict:
        return self.gym.start_live(a.get("type", "forca"), busy=self.ride is not None)

    def gym_stop(self, a: dict) -> dict:
        if a.get("cancel"):
            self.gym.cancel_live()
            return {"cancelled": True}
        out = self.gym.stop_live(a.get("rpe"), a.get("note", ""))
        return {**out, "robustness": self.refresh_robustness()}

    def delete_activity(self, act_id: str) -> None:
        self.activities.delete(act_id)
        self.refresh_robustness()

    def athlete(self):
        return athlete_mod.load(self.home / "atleta.json")

    # ------------------------------------------------------------ limiares automáticos e testes
    def _measured(self) -> bool:
        """Esforço medido de verdade: com aparelhos e sem o simulador (conta para os limiares)."""
        from ..bench.backend import SimBackend
        return self.mode == "aparelhos" and not isinstance(getattr(self.bench, "backend", None), SimBackend)

    def thresholds_view(self) -> dict:
        a = self.athlete()
        items = self.activities.list(a.ftp_w)["items"]
        got = self.thresholds.estimate(items, a)
        est = got["estimates"]
        curve = {}
        for sp in ("bike", "row"):
            curve[sp] = [{"d": d, "label": thr_mod.DUR_LABEL[d], "w": round(c["v"]),
                          "wkg": round(c["v"] / a.weight_kg, 2), "date": c["date"], "id": c["id"]}
                         for d, c in sorted(got["curve"][sp].items())]
        curve["run"] = [{"d": d, "label": thr_mod.DUR_LABEL[d], "pace": thr_mod.pace_text(1000 / c["v"]),
                         "date": c["date"], "id": c["id"]} for d, c in sorted(got["curve"]["run"].items())]
        current = {"ftp_w": a.ftp_w, "row_ftp_w": a.row_ftp_w, "run_pace_s_km": a.run_pace_s_km, "lthr": a.lthr}
        return {"current": {k: {"value": v, "text": thr_mod.fmt(k, v), "label": thr_mod.LABELS[k]} for k, v in current.items()},
                "estimates": {k: {**e, "text": thr_mod.fmt(k, e["value"]), "label": thr_mod.LABELS[k]} for k, e in est.items()},
                "suggestions": self.thresholds.suggestions(est, a), "curve": curve, "weight_kg": a.weight_kg,
                "window_days": thr_mod.WINDOW_DAYS,
                "tests": [{"id": k, "sport": v[0], "name": v[1], "how": v[2]} for k, v in thr_mod.TESTS.items()],
                "recent_tests": [{**t, "name": thr_mod.TESTS[t["test"]][1]} for t in self.thresholds.state()["tests"][-5:]][::-1]}

    def thresholds_apply(self, d: dict) -> dict:
        key, value = d["key"], d["value"]
        if key not in thr_mod.LABELS:
            raise ValueError("limiar desconhecido")
        v = float(value)
        if key == "run_pace_s_km":
            saved = self.save_athlete({"run_pace": thr_mod.pace_text(v)})
        else:
            saved = self.save_athlete({key: round(v)})
        self.thresholds.applied(key)
        self.bench.log(f"limiares: {thr_mod.LABELS[key]} atualizado para {thr_mod.fmt(key, v)}")
        return {**self.thresholds_view(), "category_msgs": saved.get("category_msgs", [])}

    def thresholds_dismiss(self, d: dict) -> dict:
        if d.get("key") not in thr_mod.LABELS:
            raise ValueError("limiar desconhecido")
        self.thresholds.dismiss(d["key"], float(d["value"]))
        return self.thresholds_view()

    def thresholds_test(self, d: dict) -> dict:
        tid = d.get("id")
        if tid not in thr_mod.TESTS:
            raise ValueError("teste desconhecido")
        w = thr_mod.test_workout(tid)
        self.desk.library.save(w)
        return {"workout": w.id, "sport": w.sport, "erg": w.mode == "erg", "title": w.name}

    # ------------------------------------------------------------ o treinador
    def _coach_items(self) -> list[dict]:
        return self.activities.list(self.athlete().ftp_w)["items"]

    def _day_detail(self, day: dict, a) -> dict:
        """O treino de um dia do plano: nome, duração, TSS e alvos (ou o jogo livre em Z2)."""
        if not day.get("cat"):
            return day
        if day["cat"] == "livre":
            ctx = a.context(day["sport"])
            if day["sport"] == "run":
                pace = lambda pct: "{}:{:02d}".format(*divmod(round(ctx.pace(pct)), 60))
                target = f"{pace(82)}–{pace(75)} /km"
            else:
                target = f"{ctx.watts(56)}–{ctx.watts(75)} W"
            out = {**day, "title": f"{coach_mod.SPORT_NAMES[day['sport']]} em Z2, no mundo",
                   "target": target,
                   "what": "entregas, recados ou volta livre no mundo, sempre em resistência (Z2)"}
            route = self.suggest_route(day["sport"], day.get("minutes") or 0,
                                       coach_mod.PCT.get(day["sport"], {}).get("resistencia", 68) / 100, laps=False)
            if route:
                out["route"] = route
            return out
        if day["cat"] == "prova":
            return {**day, "title": f"🏁 {day.get('note') or 'Prova'}",
                    "what": "etapa da Volta: abre-a no ecrã inicial (🏆 Volta a Lisboa)" if day.get("tour")
                    else "o dia da prova: dá tudo"}
        got = self.coach.workout_for(day, a.context)
        if got is None:
            return day
        w, est = got["workout"], got["est"]
        out = {**day, "title": w.name, "source": got["source"], "workout_id": w.id, "mode": w.mode,
               "description": w.description, "minutes": round(est["seconds"] / 60), "tss": round(est["tss"])}
        route = self.suggest_route(day["sport"], est["seconds"] / 60, est.get("if") or 0.7, laps=True)
        if route:
            out["route"] = route
        rep = self.suggest_repeats(day["cat"], day["sport"], est["seconds"] / 60)
        if rep:
            out["repeats"] = rep
        return out

    def coach_view(self, today=None) -> dict:
        from datetime import date, timedelta
        today = today or date.today()
        s = self.coach.settings()
        a = self.athlete()
        items = self._coach_items()
        wk = self.coach.week(items, today, settings=s)
        self._tour_overlay(wk["days"], today)
        wk["days"] = [self._day_detail(d, a) for d in wk["days"]]
        nxt_mon = coach_mod.monday_of(today) + timedelta(days=7)
        nxt = coach_mod.plan_week(s or coach_mod.Settings(started=today.isoformat()), nxt_mon,
                                  max(wk["ctl"], wk["target"] / 7 * 0.9))
        settings = (s or coach_mod.Settings()).to_dict()
        rob = self.refresh_robustness()
        return {"configured": s is not None, "settings": settings, "week": wk,
                "today": next((d for d in wk["days"] if d["today"]), None),
                "next": {"phase_name": coach_mod.PHASES[nxt["phase"]], "target": nxt["target"],
                         "days": [{"short": coach_mod.WEEKDAYS_SHORT[d.date.weekday()], "date": d.date.isoformat(),
                                   "cat_name": coach_mod.CATEGORIES[d.cat][0] if d.cat else "Descanso",
                                   "cat": d.cat, "sport": d.sport if d.cat else None, "minutes": d.minutes,
                                   "tss": d.tss, "gym": d.gym} for d in nxt["days"]]},
                "goal": {"name": settings["goal_name"], "date": settings["goal_date"],
                         "weeks": wk["weeks_to_goal"]} if settings["goal_date"] else None,
                "robustness": rob, "weekdays": list(coach_mod.WEEKDAYS),
                "categories": {k: v[0] for k, v in coach_mod.CATEGORIES.items()}}

    def _tour_overlay(self, days: list[dict], today) -> None:
        """As etapas da Volta entram no plano como provas; antes, uma abertura; entre elas, recuperar."""
        from datetime import date, timedelta
        mark = lambda d, why: d.update(changed=True, was=d.get("was") or d["cat_name"], reason=why)
        for sport, t in self.tours.current.items():
            when = {v: k for k, v in tour_mod.Tours.dates(t, today).items()}
            if not when:
                continue
            first, last = min(when), max(when)
            eve = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
            for d in days:
                if d["date"] < today.isoformat():
                    continue
                if d["date"] in when:
                    st = t["stages"][when[d["date"]]]
                    minutes = round(st["minutes"]) + 15           # com o aquecimento
                    if d.get("tour"):
                        continue
                    mark(d, f"{t['name']}: etapa {st['n']}")
                    d.update(cat="prova", cat_name=coach_mod.CATEGORIES["prova"][0], sport=sport, minutes=minutes,
                             tss=round(minutes / 60 * 0.9 ** 2 * 100), gym=False,
                             note=f"Etapa {st['n']} da {t['name']} · {st['kind_name']}",
                             tour={"sport": sport, "n": st["n"], "kind": st["kind"]})
                elif d.get("tour"):
                    continue
                elif d["date"] == eve and d.get("cat") and coach_mod.CATEGORIES[d["cat"]][2]:
                    mark(d, f"amanhã começa a {t['name']}: só abrir as pernas")
                    d.update(cat="abertura", cat_name=coach_mod.CATEGORIES["abertura"][0], sport=sport, minutes=40,
                             tss=round(40 / 60 * 0.7 ** 2 * 100))
                elif first < d["date"] < last and d.get("cat") and coach_mod.CATEGORIES[d["cat"]][2]:
                    mark(d, f"no meio da {t['name']}: recuperar para a próxima etapa")
                    d.update(cat="recuperacao", cat_name=coach_mod.CATEGORIES["recuperacao"][0],
                             minutes=min(d.get("minutes") or 45, 45), tss=round(min(d.get("minutes") or 45, 45) / 60 * 0.55 ** 2 * 100))

    def coach_save(self, d: dict) -> dict:
        self.coach.save(d.get("settings") or d)
        self.bench.log("treinador: plano guardado")
        return self.coach_view()

    def coach_today(self, a: dict | None = None) -> dict:
        """Prepara o treino de hoje para começar: grava o gerado na biblioteca (e tira os antigos)."""
        view = self.coach_view()
        day = view["today"]
        if day is None or not day.get("cat"):
            raise ValueError("hoje é dia de descanso no plano")
        route = (day.get("route") or {}).get("id")
        if day.get("tour"):
            return {"workout": None, "sport": day["sport"], "free": True, "title": day.get("title"), "route": None,
                    "tour": day["tour"]["sport"]}
        if day["cat"] in ("livre", "prova"):
            return {"workout": None, "sport": day["sport"], "free": True, "title": day.get("title"), "route": route}
        if (a or {}).get("repeats") and day.get("repeats"):       # a sessão-chave na rua: N× uma subida
            rp = day["repeats"]
            made = self.repeats_create({"segment": rp["segment"], "n": rp["n"], "pct": rp["pct"], "sport": day["sport"]})
            return {"workout": made["workout"], "sport": made["sport"], "erg": made["erg"], "free": False,
                    "title": made["title"], "route": made["route"]}
        got = self.coach.workout_for(day, self.athlete().context)
        w = got["workout"]
        if got["source"] == "gerado":
            lib = self.desk.library
            for old in lib.all():
                if old.id.startswith(coach_mod.PLAN_PREFIX) and old.id != w.id:
                    lib.delete(old.id)
            lib.save(w)
        return {"workout": w.id, "sport": w.sport, "erg": w.mode == "erg", "free": False, "title": w.name,
                "route": route}

    # ------------------------------------------------------------ opções e perfil
    def athlete_view(self) -> dict:
        a = self.athlete()
        m, s = divmod(round(a.run_pace_s_km), 60)
        return {"weight_kg": a.weight_kg, "ftp_w": a.ftp_w, "row_ftp_w": a.row_ftp_w,
                "run_pace": f"{m}:{s:02d}", "lthr": a.lthr}

    def save_athlete(self, d: dict) -> dict:
        """O perfil do atleta (o mesmo dos treinos). O ritmo escreve-se «4:45» (min/km)."""
        a = self.athlete()
        try:
            for k in ("weight_kg", "ftp_w", "row_ftp_w"):
                if k in d:
                    setattr(a, k, float(str(d[k]).replace(",", ".")))
            if d.get("lthr") not in (None, ""):
                a.lthr = int(float(d["lthr"]))
            elif "lthr" in d:
                a.lthr = None
            if "run_pace" in d:
                mm, _, ss = str(d["run_pace"]).strip().partition(":")
                a.run_pace_s_km = int(mm) * 60 + int(ss or 0)
        except ValueError:
            raise ValueError("valor inválido no perfil (números; o ritmo como 4:45)")
        athlete_mod.save(a, self.home / "atleta.json")
        self.bench.log("perfil do atleta guardado")
        msgs = self.categories.check(a, self.wall())
        if msgs and self.ride is not None:
            for m in msgs:
                self.ride.say(m)
        return {**self.athlete_view(), "category_msgs": msgs}

    # ------------------------------------------------------------ a primeira vez
    def _veteran(self) -> bool:
        """Já jogava antes do guia existir (tem XP ou atividades): não vê as boas-vindas."""
        return any(v > 0 for v in self.player.xp.values()) or any(self.activities.folder.glob("*.fit"))

    def guide_view(self) -> dict:
        return {**self.guide_store.view(self._veteran()), "athlete": self.athlete_view(),
                "routes": {s: {"from": a, "to": b, "trip": GUIDE_TRIP[s]} for s, (a, b) in GUIDE_ROUTE.items()}}

    def guide_welcome(self, d: dict) -> dict:
        """As boas-vindas: o peso e o limiar do desporto escolhido (ou uma estimativa, para quem não sabe)."""
        sport = d.get("sport", "bike")
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        prof = {k: d[k] for k in ("weight_kg", "ftp_w", "row_ftp_w", "run_pace", "lthr") if d.get(k) not in (None, "")}
        if d.get("unknown"):
            w = float(str(prof.get("weight_kg", self.athlete().weight_kg)).replace(",", "."))
            est = guide_estimate(sport, w)
            key = {"bike": "ftp_w", "run": "run_pace", "row": "row_ftp_w"}[sport]
            prof[key] = est[key]
        if prof:
            self.save_athlete(prof)
        self.guide_store.welcome = True
        self.guide_store.save()
        return self.guide_view()

    def guide_next(self) -> dict | None:
        with self.lock:
            if self.guide is None:
                return None
            self.guide.next(self.ride.distance_m if self.ride else 0.0)
            if self.guide.finished:
                self.guide = None
                self.guide_store.ride = "done"
                self.guide_store.save()
                return None
            return self.guide.view()

    def guide_skip(self) -> None:
        """Saltar o guia (agora ou nas boas-vindas): a volta continua, sem os passos."""
        with self.lock:
            self.guide = None
            self.guide_store.welcome = True
            if self.guide_store.ride is None:
                self.guide_store.ride = "skipped"
            self.guide_store.save()

    def options_view(self) -> dict:
        return {**self.options.view(), "athlete": self.athlete_view()}

    def access(self, sport: str | None = None):
        if self.open_all:
            from ..world.access import Access
            return Access.everything(sport or self.sport)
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

    def venues(self, sport: str | None = None) -> list[dict]:
        """Os recintos desta modalidade (velódromos, crits, pistas), abertos ou não pelo nível."""
        sport = sport or self.sport
        acc = self.access(sport)
        out = []
        for v in metro.VENUES:
            if v.sport != sport:
                continue
            zone = metro.any_zone(v.zone)
            out.append({"id": v.id, "name": v.name, "kind": v.kind, "kind_name": metro.VENUE_KINDS[v.kind],
                        "lap_m": v.lap_m, "indoor": v.indoor, "zone": zone.name, "open": v.zone in acc.zones,
                        "opens_at": zone.level})
        return out

    def circuit(self, venue_id: str) -> Circuit:
        if venue_id in self._circuits:                        # também os crits dos atletas (desafios)
            return self._circuits[venue_id]
        if venue_id not in metro.VENUE:
            raise ValueError(f"recinto desconhecido: {venue_id}")
        with self.lock:
            c = self._circuits.get(venue_id)
            if c is None:
                c = self._circuits[venue_id] = circuit_for(self.world, metro.VENUE[venue_id])
            return c

    # ------------------------------------------------------------ segmentos e recordes
    @property
    def segments(self) -> dict:
        if self._segments is None:
            with self.lock:
                if self._segments is None:
                    self._segments = seg_mod.build(self.world)
        return self._segments

    def segments_view(self, sport: str | None = None) -> dict:
        """Os segmentos desta modalidade (com o recorde e as melhores passagens) e as voltas recorde dos recintos."""
        sport = sport if sport in SPORTS else self.sport
        acc = self.access(sport)
        out = []
        for s in self.segments.values():
            if s.sport != sport:
                continue
            v = s.view(self.world, acc)
            best = self.records.best("segments", s.id)
            v["best"] = {k: best.get(k) for k in ("t", "at", "avg_w", "wkg", "avg_hr", "kmh")} if best else None
            v["efforts"] = self.records.efforts("segments", s.id)[:5]
            v["count"] = len(self.records.efforts("segments", s.id))
            v["ranking"] = self._rank_summary(s, best)
            rv = (self.records.data.get("rivals") or {}).get(s.id)
            v["rival"] = {"name": rv["name"], "t": rv["t"], "level": rv["level"], "title": seg_mod.rival_title(rv),
                          "beaten": len(rv.get("beaten") or [])} if rv else None
            out.append(v)
        out.sort(key=lambda v: (not v["open"], v["name"]))
        laps = []
        for v in metro.VENUES:
            if v.sport != sport:
                continue
            best = self.records.best("venues", v.id)
            if best:
                laps.append({"id": v.id, "name": v.name, "lap_m": v.lap_m, "best_s": best["t"], "at": best["at"],
                             "wkg": best.get("wkg"), "count": len(self.records.efforts("venues", v.id))})
        return {"sport": sport, "segments": out, "venues": laps}

    # ------------------------------------------------------------ rankings por categoria (offline)
    def _rank_summary(self, seg, best: dict | None) -> dict:
        """A tua categoria neste segmento: onde ficarias com o teu melhor tempo (ou o tempo do meio da tabela)."""
        cid = rank_mod.category(seg.sport, self.athlete())
        pop = rank_mod.population(self.world.g, seg.id, seg.path, seg.sport, cid)
        out = {"cat": cid, "n": len(pop) + (best is not None), "median_t": pop[len(pop) // 2]["t"],
               "top_t": pop[0]["t"], "place": None}
        if best:
            out["place"] = rank_mod.place(pop, best["t"])
        return out

    def _rank_text(self, seg, t: float) -> str:
        return rank_mod.place_text(self.world.g, seg.id, seg.path, seg.sport, rank_mod.category(seg.sport, self.athlete()), t)

    def categories_view(self) -> dict:
        a = self.athlete()
        return {"sports": {sp: rank_mod.describe(sp, a) for sp in SPORTS},
                "history": {sp: (self.categories.data.get(sp) or {}).get("history", []) for sp in SPORTS},
                "order": list(rank_mod.ORDER)}

    def ranking_table(self, sid: str, cat: str | None = None) -> dict:
        """A tabela de um segmento (ou de uma rota tua) numa categoria (por omissão, a tua)."""
        seg = self.segments.get(sid) or self.route_segments().get(sid)
        if seg is None:
            raise ValueError("segmento desconhecido")
        mine = rank_mod.category(seg.sport, self.athlete())
        cid = cat if cat in rank_mod.ORDER else mine
        best = self.records.best("segments", seg.id)
        tb = rank_mod.table(self.world.g, seg.id, seg.path, seg.sport, cid, best["t"] if best else None)
        pop = rank_mod.population(self.world.g, seg.id, seg.path, seg.sport, cid)
        mine_times = sorted(self.records.efforts("segments", seg.id), key=lambda e: e.get("at", 0))[-10:]
        history = [{"at": e.get("at"), "t": e["t"], "pos": rank_mod.place(pop, e["t"])} for e in mine_times]
        return {**tb, "history": history, "cat_name": tb["name"], "id": seg.id, "name": seg.name, "sport": seg.sport,
                "length_m": round(seg.length), "mine": mine,
                "cats": [{"cat": c, "band": rank_mod.band_text(seg.sport, c)} for c in rank_mod.ORDER]}

    def go_to_segment(self, seg_id: str) -> None:
        s = self.segments.get(seg_id)
        if s is None:
            raise ValueError("segmento desconhecido")
        with self.lock:
            if self.ride is None or isinstance(self.ride, VenueRide):
                raise ValueError("o GPS para os segmentos é na volta pela cidade")
            if s.sport != self.ride.sport:
                raise ValueError(f"«{s.name}» é de {SPORT_NAMES[s.sport].lower()}")
            why = s.locked(self.world, self.access(s.sport))
            if why:
                raise ValueError(f"{s.name}: {why}")
            self._gps_job = False
            self.gps_free = False
            self.ride.go_to(s.start, f"início de {s.name}")

    # ------------------------------------------------------------ rotas próprias (.gpx)
    def route_segments(self) -> dict:
        """As rotas do atleta como segmentos (tempo, recorde e fantasma). Se o mapa mudou desde que uma
        rota se guardou, volta-se a encaixar o traçado original."""
        if self._route_segs is None:
            out, changed = {}, False
            for r in self.routes.items:
                g = self.world.g
                if not routes_mod.valid_path(g, r["path"], r["sport"]):
                    res = routes_mod.match(self.world, r["sport"], [tuple(p) for p in r.get("latlon") or []],
                                           self.access(r["sport"]))
                    if not res["ok"]:
                        r["broken"] = True
                        continue
                    r.update(path=res["path"], length_m=res["length_m"], ascent_m=res["ascent_m"])
                    r.pop("broken", None)
                    changed = True
                out[r["id"]] = routes_mod.as_segment(self.world, r["id"], r["name"], r["sport"], r["path"])
            if changed:
                self.routes.save()
            self._route_segs = out
        return self._route_segs

    def routes_view(self, sport: str | None = None) -> dict:
        sport = sport if sport in SPORTS else self.sport
        acc = self.access(sport)
        segs = self.route_segments()
        out = []
        for r in self.routes.items:
            if r["sport"] != sport:
                continue
            s = segs.get(r["id"])
            v = {"id": r["id"], "name": r["name"], "sport": r["sport"], "created": r["created"],
                 "length_m": r["length_m"], "ascent_m": r["ascent_m"], "loop": r.get("loop", False),
                 "broken": s is None, "open": False, "locked": "o mapa mudou e a rota já não encaixa" if s is None else None}
            if s is not None:
                sv = s.view(self.world, acc)
                v.update(pts=sv["pts"], start=sv["start"], end=sv["end"], open=sv["open"], locked=sv["locked"],
                         grade=sv["grade"], drawn=bool(r.get("drawn")),
                         minutes={str(i): round(self.route_minutes(s.path, sport, i / 100), 1)
                                  for i in self.ROUTE_INTENSITIES})
                best = self.records.best("segments", r["id"])
                v["best"] = {k: best.get(k) for k in ("t", "at", "avg_w", "wkg", "kmh")} if best else None
                v["count"] = len(self.records.efforts("segments", r["id"]))
                v["ranking"] = self._rank_summary(s, best)
                v["points"] = self._points_view(s)
                v["auto"] = r.get("auto")
            out.append(v)
        out.sort(key=lambda v: -v["created"])
        return {"sport": sport, "routes": out, "level": self.level(sport)}

    def routes_check(self, d: dict) -> dict:
        """Lê o .gpx e sobrepõe-no ao mapa do nível, sem guardar: o que fica dentro, o que fica fora."""
        sport = d.get("sport") or self.sport
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        name, latlon = routes_mod.parse_gpx(d.get("gpx") or "")
        acc = self.access(sport)
        res = routes_mod.match(self.world, sport, latlon, acc)
        res["name"] = (d.get("name") or "").strip()[:60] or name or "A minha rota"
        res["sport"] = sport
        res["level"] = self.level(sport)
        res["map"] = routes_mod.map_view(self.world, sport, acc, res["trace"] or
                                         [[*self.world.g.projection.to_xy(*p)] for p in latlon[::50]])
        if res["path"]:
            seg = routes_mod.as_segment(self.world, "nova", res["name"], sport, res["path"])
            res["pts"] = seg.view(self.world)["pts"]
        res.pop("path", None)
        return res

    def routes_save(self, d: dict) -> dict:
        """Guarda uma rota: de um .gpx (`gpx`) ou desenhada no mapa (`points`, `mode`). Volta-se sempre a
        verificar aqui, com o nível de agora."""
        sport = d.get("sport") or self.sport
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        extra = None
        if d.get("points") is not None:
            res = self.routes_draw(d, view=False)
            if not res["ok"]:
                raise ValueError("a rota não se pode guardar: " + "; ".join(res["problems"]))
            g = self.world.g
            latlon = [g.projection.to_latlon(x, y) for x, y, _ in routes_mod.path_points(g, res["path"], step_m=20.0)]
            name = "Rota desenhada"
            extra = {"drawn": {"mode": res["mode"],
                               "points": [[round(v, 6) for v in g.projection.to_latlon(*map(float, p))]
                                          for p in d["points"]][:routes_mod.MAX_WAYPOINTS]}}
        else:
            name, latlon = routes_mod.parse_gpx(d.get("gpx") or "")
            res = routes_mod.match(self.world, sport, latlon, self.access(sport))
            if not res["ok"]:
                raise ValueError("a rota não cabe no teu mapa: " + "; ".join(res["problems"]))
        name = (d.get("name") or "").strip()[:60] or name or "A minha rota"
        if d.get("id"):                                    # editar: o mesmo id; se o caminho mudou, os tempos recomeçam
            old = self.routes.get(d["id"])
            if old is None:
                raise ValueError("rota desconhecida")
            if old["sport"] != sport:
                raise ValueError("uma rota editada fica na mesma modalidade")
            r, changed = self.routes.replace(d["id"], name, sport, res, latlon, extra)
            if changed:
                for box in ("segments", "rivals"):
                    self.records.data.get(box, {}).pop(r["id"], None)
                self.records.save()
        else:
            r = self.routes.add(name, sport, res, latlon, extra)
        self._route_segs = None
        return {"id": r["id"], "name": r["name"], "length_m": r["length_m"]}

    def routes_duplicate(self, d: dict) -> dict:
        r = self.routes.duplicate(d.get("id", ""), d.get("name"))
        self._route_segs = None
        return {"id": r["id"], "name": r["name"]}

    def routes_area(self, d: dict) -> dict:
        """O mapa do nível num retângulo (`box`: x0, y0, x1, y1), para desenhar uma rota. Sem `box`, à volta
        de onde estás (ou da primeira partida aberta desta modalidade)."""
        sport = d.get("sport") or self.sport
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        acc = self.access(sport)
        box = d.get("box")
        if not box:
            g = self.world.g
            if self.ride is not None and not isinstance(self.ride, VenueRide) and self.ride.sport == sport:
                cx, cy = self.ride.position()[:2]
            else:
                open_places = [p["name"] for p in self.places(sport) if p["open"]] or list(self.place_names(sport))
                j = g.junctions[self._junction(open_places[0], sport)]
                cx, cy = j.x, j.y
            half = 2500.0 if sport == "row" else 1500.0
            box = [cx - half, cy - half, cx + half, cy + half]
        x0, y0, x1, y1 = (float(v) for v in box)
        v = routes_mod.map_box(self.world, sport, acc, x0, y0, x1, y1)
        v.update(sport=sport, level=self.level(sport))
        return v

    def routes_draw(self, d: dict, view: bool = True) -> dict:
        """Liga os pontos marcados no mapa pelas ruas abertas (sem guardar)."""
        sport = d.get("sport") or self.sport
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        pts = d.get("points") or []
        if not isinstance(pts, list) or any(not isinstance(p, (list, tuple)) or len(p) < 2 for p in pts):
            raise ValueError("pontos inválidos")
        res = routes_mod.plan(self.world, sport, pts, self.access(sport), d.get("mode") or "ida")
        if not view:
            return res
        res["sport"] = sport
        res["level"] = self.level(sport)
        if res["path"]:
            seg = routes_mod.as_segment(self.world, "nova", "nova", sport, res["path"])
            res["pts"] = seg.view(self.world)["pts"]
        res.pop("path", None)
        return res

    def route_gpx(self, rid: str) -> tuple[str, str]:
        """(nome do ficheiro, .gpx) de uma rota guardada, pelas ruas do jogo."""
        r = self.routes.get(rid)
        s = self.route_segments().get(rid)
        if r is None or s is None:
            raise ValueError("rota desconhecida")
        fname = re.sub(r'[\\/:*?"<>|]+', "-", r["name"]).strip() or "rota"
        return fname + ".gpx", routes_mod.route_gpx(self.world, r["name"], s.path)

    def routes_delete(self, d: dict) -> None:
        if self.routes.get(d.get("id", "")) is None:
            raise ValueError("rota desconhecida")
        self.routes.remove(d["id"])
        self._route_segs = None

    def routes_rename(self, d: dict) -> dict:
        r = self.routes.rename(d.get("id", ""), d.get("name") or "")
        self._route_segs = None
        return {"id": r["id"], "name": r["name"]}

    def route_map(self, rid: str) -> dict:
        """Uma rota guardada em cima do mapa do nível (para a ver antes de a fazer)."""
        r = self.routes.get(rid)
        s = self.route_segments().get(rid)
        if r is None or s is None:
            raise ValueError("rota desconhecida")
        acc = self.access(r["sport"])
        v = s.view(self.world, acc)
        out = {"id": rid, "name": r["name"], "sport": r["sport"], "pts": v["pts"], "trace": [],
               "map": routes_mod.map_view(self.world, r["sport"], acc, [[x, y] for x, y in v["pts"]]),
               "open": v["open"], "locked": v["locked"]}
        if r.get("drawn"):                                 # os pontos marcados (para editar a rota)
            to_xy = self.world.g.projection.to_xy
            out["drawn"] = {"mode": r["drawn"].get("mode", "ida"),
                            "points": [[round(c) for c in to_xy(la, lo)] for la, lo in r["drawn"]["points"]]}
        return out

    def _route_for(self, rid: str, sport: str):
        r = self.routes.get(rid)
        s = self.route_segments().get(rid)
        if r is None or s is None:
            raise ValueError("rota desconhecida" if r is None else f"{r['name']}: o mapa mudou e a rota já não encaixa")
        if r["sport"] != sport:
            raise ValueError(f"«{r['name']}» é de {SPORT_NAMES[r['sport']].lower()}")
        why = s.locked(self.world, self.access(sport))
        if why:
            raise ValueError(f"{r['name']}: {why}")
        return s

    ROUTE_INTENSITIES = (50, 60, 70, 80, 90, 100)

    def route_minutes(self, path: list, sport: str, intensity: float) -> float:
        """Minutos para fazer a rota a uma intensidade constante (fração do limiar: potência na bicicleta e no
        remo, velocidade na corrida), pelo declive de cada rua."""
        a = self.athlete()
        mover = {"bike": lambda: Bike(a.weight_kg, a.ftp_w), "run": lambda: Runner(a.weight_kg, 1000.0 / a.run_pace_s_km),
                 "row": lambda: Rower(a.weight_kg, a.row_ftp_w)}[sport]()
        g = self.world.g
        prof = [p for eid, fwd in path for p in g.edges[int(eid)].profile_dir(bool(fwd))]
        return time_for(mover, prof, max(0.3, intensity)) / 60.0

    def suggest_route(self, sport: str, minutes: float, intensity: float, laps: bool = True) -> dict | None:
        """A rota do atleta que melhor enche uma sessão de `minutes` a esta intensidade. Com `laps` (há um
        treino a decorrer), pode dar várias voltas; sem treino, uma volta só."""
        if not minutes or sport not in SPORTS or not self.routes.items:
            return None
        acc = self.access(sport)
        segs = self.route_segments()
        best = None
        for r in self.routes.items:
            s = segs.get(r["id"])
            if r["sport"] != sport or s is None or s.locked(self.world, acc):
                continue
            t = self.route_minutes(s.path, sport, intensity)
            if t <= 0 or t > minutes * 1.15 or (not laps and t < minutes * 0.6):
                continue
            n = max(1, round(minutes / t)) if laps else 1
            score = abs(minutes - n * t) / minutes + 0.005 * (n - 1)     # menos voltas, melhor
            if score <= 0.3 and (best is None or score < best[0]):
                best = (score, {"id": r["id"], "name": r["name"], "minutes": round(t), "laps": n,
                                "length_m": r["length_m"]})
        return best[1] if best else None

    def follow_route(self, rid: str) -> None:
        """Durante a volta: o GPS leva ao início da rota e segue-a."""
        with self.lock:     # (um RLock: também se chega aqui pelo go_to)
            if self.ride is None or isinstance(self.ride, VenueRide):
                raise ValueError("as rotas fazem-se na volta pela cidade")
            s = self._route_for(rid, self.ride.sport)
            self._gps_job = False
            self.gps_free = False
            self.ride.course_repeat = self._training_live()
            self.ride.follow(s.path, s.name, cid=s.id)

    # ------------------------------------------------------------ o terreno: prémios, metas volantes e treinos
    def route_points(self, seg) -> list[dict]:
        key = (seg.id, tuple(seg.path))
        if key not in self._points_cache:
            self._points_cache[key] = terrain_mod.points(self.world.g, seg.path, seg.sport)
        return self._points_cache[key]

    def _points_view(self, seg) -> list[dict]:
        out = []
        for p in self.route_points(seg):
            best = self.records.best("segments", f"{seg.id}#{p['key']}")
            out.append({k: p[k] for k in ("key", "kind", "cat", "cat_name", "name", "start", "end", "length", "gain",
                                          "grade")} | {"best_t": best["t"] if best else None})
        return out

    def _tick_points(self, ride) -> list[str]:
        """Os prémios de montanha e as metas volantes da rota que o GPS segue: cada um com o seu tempo."""
        rid = ride.course_id
        seg = self.route_segments().get(rid) if rid and ride.course is not None else None
        if seg is None or [tuple(c) for c in ride.course] != list(seg.path) or ride.arrived and not ride.course_repeat:
            self._pts_live = None
            return []
        cv = ride.course_view()
        if not cv["started"]:
            return []
        st = self._pts_live
        if st is None or st["rid"] != rid or st["lap"] != ride.course_lap:
            st = self._pts_live = {"rid": rid, "lap": ride.course_lap, "open": {}, "done": set()}
        done, t, msgs = cv["done_m"], ride.t, []
        for p in self.route_points(seg):
            k = p["key"]
            if k in st["done"]:
                continue
            if k not in st["open"] and p["start"] <= done < p["start"] + 40:
                st["open"][k] = t
                if p["kind"] == "pm":
                    msgs.append(f"{p['name']}: {p['length']:.0f} m a {p['grade']:.1f} %".replace(".", ",") + " — a fundo!")
            elif k in st["open"] and done >= p["end"]:
                st["done"].add(k)
                el = t - st["open"].pop(k)
                key = f"{rid}#{k}"
                best = self.records.best("segments", key)
                label = p["name"].split(" (")[0]
                if self.mode == "teclado":
                    msgs.append(f"{label}: {seg_mod.fmt_time(el)} · ⌨ modo teclado: não conta para o recorde")
                    continue
                r = self.records.add("segments", key, {"t": round(el, 2), "at": round(self.wall()),
                                                       "kmh": round(p["length"] / max(el, 0.1) * 3.6, 1)}, [])
                msgs.append(f"{label}: {seg_mod.fmt_time(el)}" + (" · 🏆 recorde!" if r["pb"] and best else
                            "" if not best else f" ({seg_mod.fmt_gap(el - best['t'])} do recorde)"))
        return msgs

    def _terrain_of(self) -> dict | None:
        if not self._training_live():
            return None
        try:
            return getattr(self.desk.library.get(self.training["id"]), "terrain", None)
        except Exception:
            return None

    def _terrain_sync(self, ride) -> None:
        """Treino no terreno: o bloco certo pelo sítio da rota (um desvio não desalinha o treino)."""
        tr = self._terrain_of()
        lt = self.desk.live
        if not tr or lt is None or ride.course is None or ride.course_id != tr.get("route"):
            return
        cv = ride.course_view()
        if not cv["started"]:
            return
        run = lt.run
        exp = terrain_mod.expected_block(tr, ride.course_lap, cv["done_m"])
        if exp is None:
            cool = (1 if tr.get("warm") else 0) + tr["laps"] * tr["per_lap"]
            if run.idx < cool:
                run.idx, run.block_d0, run.block_t0 = cool, lt.dist_m, (run.block_t0 or 0) - 1e-3
            return
        idx, into = exp
        if idx >= len(run.blocks):
            return
        cur_into = lt.dist_m - run.block_d0
        if run.idx != idx or abs(cur_into - into) > 25:
            run.idx, run.block_d0 = idx, lt.dist_m - into

    def _climb_place(self, sport: str, route: str | None):
        """`place(climb, t)` para a análise: o lugar na tabela da tua categoria e quantos lá estão."""
        cid = rank_mod.category(sport, self.athlete())

        def place(climb: dict, t: float):
            seg = self.segments.get(climb["key"])
            if seg is not None:                                  # um segmento de Lisboa: a mesma tabela do ranking
                pop = rank_mod.population(self.world.g, seg.id, seg.path, sport, cid)
            else:
                course = self.route_segments().get(route)
                if course is None:
                    return None, None
                prof = analise.slice_profile(terrain_mod.profile(self.world.g, course.path), climb["start"], climb["end"])
                pop = rank_mod.population(self.world.g, climb["key"], course.path, sport, cid, prof=prof)
            return rank_mod.place(pop, t), len(pop) + 1
        return place

    def _climb_tick(self, ride) -> list[str]:
        """Treino no terreno: mede cada subida à passagem."""
        if self.training is not None and self._training_live():
            tid = self.training["id"]
            if self._climbs is None or self._climbs[0] != tid:
                tr = self._terrain_of()
                self._climbs = (tid, analise.ClimbTracker(tr) if tr and tr.get("climbs") else None)
        trk = self._climbs[1] if self._climbs else None
        if trk is None or ride.course is None or ride.course_id != trk.route:
            return []
        cv = ride.course_view()
        if not cv["started"]:
            return []
        msgs = []
        for i, e in trk.update(ride.course_lap, cv["done_m"], ride.t, ride.power_w, ride.hr_bpm):
            climb = trk.climbs[i]
            a = self.athlete()
            m = analise.measure(e, climb, ride.sport, a)
            text = f"⛰ {climb['name']} ({e['lap']}/{trk.laps}): {seg_mod.fmt_time(e['t'])}".replace(".", ",")
            if m["wkg"] is not None:
                text += f" · {m['w']} W ({m['wkg']:.1f} W/kg)".replace(".", ",")
            if m["pct"] is not None:
                text += f" · {m['pct']} % do limiar (alvo {climb['target']} %)"
            prev = self.climb_log.previous(climb["key"], self.mode == "teclado")
            if prev is not None:
                text += f" · {seg_mod.fmt_gap(e['t'] - prev['t'])} da vez anterior"
            msgs.append(text)
        return msgs

    def _climbs_close(self, ride) -> list[dict]:
        held, self._climbs = self._climbs, None
        trk = held[1] if held else None
        if trk is None or not trk.efforts:
            return []
        return self.climb_log.close(trk, ride.sport, self.athlete(), self.wall(), self.mode == "teclado",
                                    self._climb_place(ride.sport, trk.route))

    def climbs_view(self, sport: str | None = None) -> dict:
        sport = sport if sport in SPORTS else self.sport
        return {"sport": sport, "cat": rank_mod.category(sport, self.athlete()), "climbs": self.climb_log.view(sport)}

    def _route_course(self, sid: str, sport: str):
        """Um segmento de Lisboa ou uma rota tua (aberto nesta modalidade)."""
        seg = self.segments.get(sid)
        if seg is None:
            return self._route_for(sid, sport)
        if seg.sport != sport:
            raise ValueError(f"«{seg.name}» é de {SPORT_NAMES[seg.sport].lower()}")
        why = seg.locked(self.world, self.access(sport))
        if why:
            raise ValueError(f"{seg.name}: {why}")
        return seg

    def terrain_create(self, d: dict) -> dict:
        """Um treino no terreno de uma rota tua: alvo por subida, plano e descida, volta a volta."""
        rid = d.get("route") or ""
        r = self.routes.get(rid)
        if r is None:
            raise ValueError("rota desconhecida")
        sport = r["sport"]
        seg = self._route_for(rid, sport)
        dflt = {"bike": (105, 75, 50), "run": (100, 82, 72), "row": (95, 80, 60)}[sport]
        climb, flat, down = (max(40, min(150, int(d.get(k) or v))) for k, v in zip(("climb", "flat", "down"), dflt))
        laps = max(1, min(30, int(d.get("laps") or 3)))
        secs = terrain_mod.sections(self.world.g, seg.path, sport)
        climbs = [{"key": f"{rid}#{round(x['start'])}", "name": f"{seg.name} · subida {i}", "start": x["start"],
                   "end": x["end"], "grade": x["grade"], "target": climb}
                  for i, x in enumerate((x for x in secs if x["kind"] == "subida"), 1)]
        if sport != "row" and not any(x["kind"] == "subida" for x in secs):
            raise ValueError(f"{seg.name} não tem subidas: escolhe uma rota com subidas (ou faz um treino normal)")
        layout = terrain_mod.terrain_layout(secs, climb, flat, down)
        name = f"Terreno · {seg.name} · subidas a {climb} %"
        w = terrain_mod.terrain_workout(name, sport, rid, seg.name, seg.length, layout, laps,
                                        warm=bool(d.get("warm", True)), wid=f"terreno-{rid}"[:40],
                                        label=f"{laps} volta{'s' if laps != 1 else ''} à rota {seg.name}: "
                                              f"subidas a {climb} %, plano a {flat} %, descidas a {down} % (a volta de aquecimento primeiro)")
        w.terrain["climbs"] = climbs
        self.desk.library.save(w)
        return {"workout": w.id, "sport": sport, "place": "rota:" + rid, "erg": w.mode == "erg", "title": w.name}

    def repeats_create(self, d: dict) -> dict:
        """N× uma subida: sobe a fundo, desce a recuperar (a rota «sobe e desce» guarda-se nas tuas rotas)."""
        sport = d.get("sport") if d.get("sport") in SPORTS else self.sport
        seg = self._route_course(d.get("segment") or "", sport)
        n = max(1, min(20, int(d.get("n") or 4)))
        pct = max(60, min(150, int(d.get("pct") or 105)))
        rest = {"bike": 50, "run": 70, "row": 60}[sport]
        g = self.world.g
        back = routes_mod._shortest(g, seg.end, seg.start, sport, self.access(sport))
        if back is None:
            raise ValueError(f"não há caminho de volta ao início de {seg.name} pelas ruas abertas")
        path = [list(p) for p in list(seg.path) + list(back)]
        name = f"{seg.name} (sobe e volta)"
        r = next((x for x in self.routes.items if x.get("auto") == "repeticoes" and x.get("segment") == seg.id
                  and [list(p) for p in x["path"]] == path), None)
        if r is None:
            length = sum(g.edges[int(e)].length for e, _ in path)
            ascent = sum(g.edges[int(e)].ascent(bool(f)) for e, f in path)
            latlon = [g.projection.to_latlon(x, y) for x, y, _ in routes_mod.path_points(g, path, step_m=20.0)]
            r = self.routes.add(name, sport, {"path": path, "length_m": round(length), "ascent_m": round(ascent),
                                              "loop": True}, latlon, extra={"auto": "repeticoes", "segment": seg.id})
            self._route_segs = None
        course = self._route_for(r["id"], sport)
        layout = [(seg.length, pct, "active"), (course.length - seg.length, rest, "rest")]
        title = f"{n}× {seg.name} a {pct} %"
        w = terrain_mod.terrain_workout(title, sport, r["id"], course.name, course.length, layout, n, warm=True,
                                        wid=f"repete-{seg.id}"[:40],
                                        label=f"Uma volta fácil, depois {n}× {seg.name} a {pct} % e a volta ao início a recuperar")
        rise = sum(ln * gr / 100 for ln, gr in terrain_mod.profile(g, seg.path))
        w.terrain["climbs"] = [{"key": seg.id, "name": seg.name, "start": 0.0, "end": round(seg.length, 1),
                                "grade": round(rise / seg.length * 100, 1) if seg.length else 0.0, "target": pct}]
        self.desk.library.save(w)
        return {"workout": w.id, "sport": sport, "place": "rota:" + r["id"], "erg": w.mode == "erg", "title": title,
                "route": r["id"]}

    REPEAT_ON = {"vo2": (2.5, 6.0, 3, 8), "limiar": (5.0, 12.0, 2, 6), "sweetspot": (6.0, 15.0, 2, 5),
                 "tempo": (8.0, 20.0, 2, 4)}

    def suggest_repeats(self, cat: str, sport: str, minutes: float) -> dict | None:
        """Para uma sessão-chave: uma subida de Lisboa (aberta) que dê os intervalos certos, N vezes."""
        if cat not in self.REPEAT_ON or sport not in ("bike", "run") or not minutes or not self.ready:
            return None
        lo, hi, n_lo, n_hi = self.REPEAT_ON[cat]
        pct = coach_mod.PCT[sport][cat]
        acc = self.access(sport)
        best = None
        for seg in self.segments.values():
            if seg.sport != sport or seg.kind != "subida" or seg.locked(self.world, acc):
                continue
            on = self.route_minutes(seg.path, sport, pct / 100)
            if not lo <= on <= hi:
                continue
            back = on * 1.2 + 1.0                              # a descer e a voltar ao início, mais ou menos
            n = int(max(n_lo, min(n_hi, round((minutes - (on + back) - 5) / (on + back)))))
            score = abs(on - (lo + hi) / 2) / hi
            if best is None or score < best[0]:
                best = (score, {"segment": seg.id, "name": seg.name, "n": n, "pct": pct, "on_min": round(on, 1),
                                "title": f"{n}× {seg.name} a {pct} %"})
        return best[1] if best else None

    # ------------------------------------------------------------ volta
    # ------------------------------------------------------------ treinos
    @property
    def desk(self):
        return self.bench.desk

    def workouts(self, sport: str) -> list[dict]:
        from ..training.blocks import estimate
        ctx = self.athlete().context(sport)
        return [{"id": w.id, "name": w.name, "mode": w.mode, "description": w.description,
                 **{k: v for k, v in estimate(w, ctx).items() if k in ("seconds", "tss", "minutes", "distance_m")}}
                for w in self.desk.library.all(sport)]

    def _equipment_for(self, sport: str, want_erg: bool):
        """O aparelho do atleta para este treino, pelo que está ligado."""
        from ..devices.adapters import DomyosRower
        eqs = [e for e in self.desk.equipment() if e.sport == sport]
        if not eqs:
            raise ValueError("não há aparelho desta modalidade no teu equipamento (Treinos → Equipamento)")
        if sport == "bike":
            has_trainer = self._trainer() is not None
            prefer = "ftms_erg" if (has_trainer or self.mode == "teclado") else "manual_levels"
            return next((e for e in eqs if e.control == prefer), eqs[0])
        if sport == "row":
            linked = any(isinstance(l.adapter, DomyosRower) for l in self.bench.links.values())
            return next((e for e in eqs if e.control == "ble_levels"), eqs[0]) if linked else \
                next((e for e in eqs if e.control != "ble_levels"), eqs[0])
        return eqs[0]

    def _start_training(self, workout_id: str, sport: str, erg: bool) -> None:
        w = self.desk.library.get(workout_id)
        if w.sport != sport:
            raise ValueError(f"«{w.name}» é um treino de {SPORT_NAMES[w.sport].lower()}")
        eq = self._equipment_for(sport, erg)
        mode = "erg" if erg and eq.erg_possible and self.mode == "aparelhos" else "manual"
        self.desk.reading_hook = self._training_reading
        try:
            self.desk.start(w.id, eq.id, mode, thread=False)
        except Exception:
            self.desk.reading_hook = None
            raise
        self.training = {"id": w.id, "name": w.name, "mode": mode, "equipment": eq.name, "finished": False,
                         "summary": None}
        self._train_acc = 1.0
        self.ride.say(f"Treino: {w.name} · {'ERG ligado' if mode == 'erg' else 'ERG desligado: tu mandas nas mudanças'}")

    def _training_reading(self):
        from ..devices.adapters import DomyosRower
        from ..training.live import Reading
        ride = self.ride
        live = self.bench.hub.live(ride.sport)
        level = None
        tgt = self.desk.target.get("address")
        link = self.bench.links.get(tgt) if tgt else None
        if link is not None and isinstance(link.adapter, DomyosRower):
            level = link.adapter.level
        power = ride.power_w if self.mode == "teclado" else live.power_w
        return Reading(power, live.hr_bpm, ride.cadence, ride.v, ride.distance_m, live.stroke_count, level,
                       ride.incline_pct, dict(live.pedals) if ride.sport == "bike" else {})

    def _training_live(self) -> bool:
        return self.training is not None and not self.training["finished"] and self.desk.live is not None

    def _erg_on(self) -> bool:
        return self._training_live() and self.training["mode"] == "erg"

    def _upcoming(self) -> list[tuple[float, float | None]] | None:
        """Os próximos blocos (segundos, fração da FTP), para sugerir o caminho."""
        lt = self.desk.live
        if lt is None or lt.last is None or lt.last.block is None:
            return None
        from ..training.blocks import block_seconds
        run, t = lt.run, lt.last
        out = []
        for i in range(t.index, min(t.index + 3, len(run.blocks))):
            b = run.blocks[i]
            secs = t.remaining if i == t.index and t.remaining_unit == "s" else block_seconds(b, lt.ctx)
            out.append((max(30.0, float(secs)), (b.lo / 100) if b.lo is not None else None))
        return out

    def _finish_training(self) -> dict | None:
        if self.training is None:
            return None
        tr = self.training
        if self.desk.live is not None:
            comp = self.desk.live.run.compliance()
            res = self.desk.stop(write_fit=False)
            tr["summary"] = res.get("summary")
            tr["compliance"] = round(comp) if comp is not None else None
        tr["finished"] = True
        return tr

    def start(self, place: str | None = None, mode: str = "aparelhos", difficulty: float = 0.5, sport: str = "bike",
              workout_id: str | None = None, erg: bool = True, venue: str | None = None,
              at: int | None = None, race: dict | None = None, guide: bool = False,
              challenge: dz.ChallengeRun | None = None, course=None) -> dict:
        """Começa no mundo aberto (`place`) ou num recinto (`venue`: velódromo, crit, pista).
        `at`: uma interseção (a troca do brick começa onde acabou a parte anterior).
        `guide`: a volta guiada da primeira vez (o sítio, o destino e os passos são os do guia)."""
        if sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {sport}")
        if guide:
            place, venue, at, race, workout_id = GUIDE_ROUTE[sport][0], None, None, None, None
        if self.gym.live is not None:
            raise ValueError("estás a gravar uma sessão de ginásio: termina-a primeiro")
        self.refresh_robustness()
        if challenge is not None:                             # desafio: o mapa todo aberto, sem treino nem corrida
            from ..world.access import Access
            acc = Access.everything(sport)
            workout_id, race, guide = None, None, False
        else:
            acc = self.access(sport)
        circuit = None
        route = None
        if venue and venue in self._circuits and challenge is not None:
            circuit = self._circuits[venue]
            place = circuit.name
        elif venue:
            v = metro.VENUE.get(venue)
            if v is None:
                raise ValueError(f"recinto desconhecido: {venue}")
            if v.sport != sport:
                raise ValueError(f"{v.name} não é para {SPORT_NAMES[sport].lower()}")
            if v.zone not in acc.zones and challenge is None:
                raise ValueError(f"{v.name} fica numa zona ainda fechada (nível {metro.any_zone(v.zone).level})")
            circuit = self.circuit(venue)
            place = v.name
            if race and sport != "bike":
                raise ValueError("as corridas contra NPCs são de bicicleta (velódromos e crits)")
        elif course is not None:                              # uma etapa da Volta: o percurso da etapa
            if challenge is None or challenge.kind != "etapa":
                raise ValueError("os percursos das etapas são só na Volta")
            route = course
            j, place = course.start, course.name
        elif at is not None:
            j = at
            place = place or "a troca"
        elif place and place.startswith("rota:"):
            if challenge is not None and challenge.kind != "rota":
                raise ValueError("os desafios têm o seu próprio percurso")
            route = self._route_for(place[5:], sport)
            j, place = route.start, route.name
        else:
            if place not in self.place_names(sport):
                raise ValueError(f"sítio desconhecido: {place}")
            j = self._junction(place, sport)
            zone = self._zone(j, sport)
            if zone and zone not in acc.zones:
                raise ValueError(f"{place} fica numa zona ainda fechada (nível {metro.any_zone(zone).level})")
        a = self.athlete()
        with self.lock:
            if self.ride is not None:
                raise ValueError("já há uma volta a decorrer: termina-a primeiro")
            self.sport = sport
            kw = dict(difficulty=difficulty, sport=sport, run_threshold_mps=1000.0 / a.run_pace_s_km, row_ftp_w=a.row_ftp_w)
            if circuit is not None:
                self.ride = VenueRide.at_venue(self.world, circuit, a.weight_kg, a.ftp_w, **kw)
            else:
                self.ride = Ride.start(self.world, j, a.weight_kg, a.ftp_w, access=acc,
                                       course=route.path if route is not None else None, **kw)
                if route is not None:
                    self.ride.follow(route.path, route.name, cid=route.id)
            self.gps_free = False
            self.mode = mode if mode in ("aparelhos", "teclado") else "aparelhos"
            self.last_result = None
            self._last_t = None
            self.paused = False
            self._gps_job = False
            self.courier = None if circuit is not None else Courier(
                self.world, self.player.profile(a), access=acc, sport=sport, landmarks=self._landmarks())
            self.quests = Quests(self.courier, open_all=self.open_all) if self.courier is not None else None
            n_npcs = int(self.options.get("npcs"))
            self.crowd = Crowd(self.world, self.access, seed=int(self.clock() * 1000) % 100000, count=n_npcs) \
                if self.courier is not None and n_npcs > 0 else None
            self._offers_t = -1e9
            self._offers_xy, self._said_t, self._looking = None, -1e9, (None, -1e9)
            self._offers_wait = 1.0
            if self.courier is not None:
                self.courier.radius = self.options.get("pedidos_raio")
            self.surprises = Surprises(self.courier, self.quests, seed=int(self.clock() * 1000)) \
                if self.courier is not None else None
            self._surprise_xp = []
            self._efforts, self._weather_xp, self._env, self._env_t = [], 0, None, -1e9
            self.turno, self._shifts, self._client_xp, self._stories = None, [], 0, []
            if self.courier is not None:
                self.courier.clients = self.clients
                self.surprises.next_chapter = lambda: self.clients.chapter(self.sport, self._day())
            self._aerobic_ride, self._climbs = [], None
            self._zones, self._zone_d, self._zone_n = {}, 0.0, (0, 0)
            self._reward_base, self._mission_told, self._mission_acc = None, set(), 0.0
            self._ride_wall = self.wall()
            self._event = self.event_today()
            self._tips, self._rated = [], (0, 0)
            self._rating_before = self.ratings.average()
            self._tip_rng = random.Random(f"gorjetas:{self.wall()}")
            kb = self.mode == "teclado"
            self.seg_tracker = seg_mod.SegmentTracker({**self.segments, **self.route_segments()}, self.records,
                                                      sport, a.weight_kg, kb, ranker=self._rank_text) \
                if circuit is None and challenge is None else None
            self.lap_tracker = seg_mod.LapTracker(self.records, venue, a.weight_kg, kb) if circuit is not None else None
            self.group, self._group_d = None, None
            self.race = None
            if race and circuit is not None:
                cat = race.get("cat") or racing.suggested_category(a.ftp_w, a.weight_kg)
                length = race.get("length") or "curta"
                if length not in racing.LENGTHS:
                    raise ValueError(f"duração desconhecida: {length}")
                laps = int(race.get("laps") or racing.laps_for(circuit.lap_m, length, cat))
                self.race = racing.Race(circuit, cat, laps, player_weight=a.weight_kg,
                                        seed=int(self.clock() * 1000) % 100000, field_n=int(race.get("field") or 15))
                self.ride.say(f"🏁 Corrida · {racing.category(cat)[1]} · {laps} voltas "
                              f"({laps * circuit.lap_m / 1000:.1f} km)".replace(".", ",") + ": partida lançada daqui a 5 s")
            self.manual_treadmill = False
            if sport == "run" and (self.mode == "teclado" or not self._run_device()):
                # sem passadeira ligada (ou modo teclado): passadeira manual, com a velocidade indicada aqui
                self.manual_treadmill = True
                if not self.bench.treadmill_on:
                    self.bench.treadmill_action("on")
                self.bench.treadmill_action("speed", RUN_START_KMH)
                self.bench.treadmill_action("incline", 0.0)
            self.training = None
            if workout_id:
                try:
                    self._start_training(workout_id, sport, erg)
                except Exception:
                    self.ride, self.courier, self.quests, self.crowd = None, None, None, None
                    self.seg_tracker = self.lap_tracker = None
                    self.race = None
                    if self.manual_treadmill:
                        self.bench.treadmill_action("off")
                        self.manual_treadmill = False
                    raise
        for m in self.categories.check(a, self.wall()):
            self.ride.say(m)
        if route is not None and self.training is not None:
            self.ride.course_repeat = True
            self.ride.say("🔁 A rota repete-se até o treino acabar")
        self.guide = None
        self.challenge = challenge
        if challenge is not None:
            with self.lock:
                self._challenge_begin(challenge)
        if guide:
            dest = GUIDE_ROUTE[sport][1]
            with self.lock:
                dj = self._reachable(self._junction(dest, sport))
                self.ride.go_to(dj, dest)
                self.guide = GuidedRide(sport, self.mode, dest, dj)
        what = {"bike": "volta de bicicleta", "run": "corrida", "row": "remada"}[sport]
        self.bench.log(f"jogo: {what}{' guiada' if guide else ''} {'em' if venue else 'a partir de'} {place} ({'aparelhos' if self.mode == 'aparelhos' else 'teclado'})")
        with self.lock:
            self._set_env(first=True)
        if self._event is not None and self.ride is not None:
            e = self._event
            self.ride.say(f"{e.icon} Hoje é {e.name}: XP ×{e.xp_mult} e gorjetas ×{e.tip_mult}!")
        if self.options.get("diagnostico") and self.mode == "aparelhos" and not self.diag.active:
            self._diag_start(f"{what} {'em' if venue else 'a partir de'} {place}", auto=True)
        self._ensure_loop()
        self._warm_routes()
        return self.state()

    def _warm_routes(self) -> None:
        """As contas das ruas à volta, em segundo plano (só com o relógio do jogo a andar)."""
        c, ride = self.courier, self.ride
        if c is None or ride is None or not (self._thread and self._thread.is_alive()):
            return
        x, y, _, _ = ride.position()
        threading.Thread(target=c.warm, args=(x, y, lambda: self.courier is not c or self._stop.is_set()), daemon=True).start()

    # ------------------------------------------------------------ turnos
    def shift_start(self, minutes: int, plan: str) -> dict:
        with self.lock:
            self._need_ride()
            self._no_challenge()
            if self.guide is not None:
                raise ValueError("acaba primeiro a volta guiada")
            if self.turno is not None:
                raise ValueError("já estás num turno")
            if self.courier.board.active() or self.quests.active is not None:
                raise ValueError("primeiro acaba (ou abandona) o que tens em curso")
            self.turno = Shift(minutes, plan)
            self._clear_offers()
            self.ride.say(f"🕐 Turno de {minutes} min · {self.turno.view()['name']}: os pedidos vêm ter contigo")
            return self.turno.view()

    def shift_stop(self) -> dict:
        """Acaba o turno antes da hora (sem o XP do turno; o que já fizeste conta)."""
        with self.lock:
            if self.turno is None:
                raise ValueError("não estás em nenhum turno")
            return self._shift_end(False)

    def _clear_offers(self) -> None:
        for o in list(self.courier.board.offers()):
            self.courier._drop(o.id)
        self.quests.offers = []
        if self.surprises is not None:
            self.surprises.live = None

    def _shift_end(self, complete: bool) -> dict:
        s, self.turno = self.turno, None
        res = s.summary(complete)
        res["xp"] = round(res["xp"] * (self._event.xp_mult if self._event else 1))
        self._shifts.append(res)
        self.shift_log.add(self.sport, res, self.wall())
        self._offers_xy = None
        if self.ride is not None:
            self.ride.say(f"🕐 Turno {'cumprido' if complete else 'interrompido'}: {res['n']} {'pedido' if res['n'] == 1 else 'pedidos'}"
                          + (f" · {res['stars']:g} ★ em média".replace(".", ",") if res["n"] else "")
                          + (f" · +{res['xp']} XP" if res["xp"] else ""))
        return res

    def _shift_tick(self, now: float, dt: float) -> None:
        s, c, ride = self.turno, self.courier, self.ride
        s.t += dt
        if s.job_id is not None:
            job = c.jobs.get(s.job_id)
            st = job.order.state.value if job is not None else "abandoned"
            if st not in ("done", "abandoned"):
                return
            if job is not None:
                m = job.meter
                s.closed(job.order.zone, job.order.source.name, job.order.stars or 0 if st == "done" else 0,
                         m.share if m else None, m.in_s if m else 0.0)
            s.job_id = None
        zone = s.next_zone()
        if zone is None:
            self._shift_end(True)
            return
        if s.t < s.retry_t:
            return
        x, y, _, _ = ride.position()
        rng = random.Random(f"turno:{self._ride_wall}:{s.i}:{s.t:.0f}")
        nav = ride.nav
        job = c.shift_job(zone, x, y, nav.junction_ahead, nav.remaining_on_edge, s.cap_s(), rng)
        if job is None:                                  # daqui não dá para esta zona: tenta mais à frente
            s.retry_t = s.t + 4.0
            return
        s.took(job.order.id)
        self.accept(job.order.id)
        e = job.order.effort
        ride.say(f"🕐 Pedido {s.i}: {e.label}. Até à recolha vai com calma ({job.to_pickup_m} m)")

    # ------------------------------------------------------------ clientes e histórias
    def _day(self) -> str:
        from datetime import date
        return date.fromtimestamp(self.wall()).isoformat()

    def clients_view(self) -> dict:
        return self.clients.view(day=self._day())

    def _credit_client(self, ride, src: str, d: dict) -> int:
        """A relação com o cliente e o capítulo da história; devolve a relação que havia (0 a 4)."""
        stars, mult, day = d.get("stars") or 0, self._event.xp_mult if self._event else 1, self._day()
        job = self.courier.jobs.get(d.get("id")) if src == "d" else None
        key = job.client if job is not None else client_key("servico", d.get("title") or "") if d.get("kind") == "recado" else None
        if job is None and key == "servico":
            key = None
        level = self.clients.level(key)
        if key:
            name = d["source"] if job is not None else key.split(":", 1)[1]
            xp = round(stars * XP_PER_STAR * LEVELS[level][2] / 100 * mult)
            self._client_xp += xp
            if xp:
                ride.say(f"🤝 {name} ({LEVELS[level][1]}): +{xp} XP")
            up = self.clients.served(key, name.removeprefix("Casa de ").removeprefix("Barco de "), self.sport, stars, day)
            if up:
                ride.say(f"🤝 {name} já te conhece: agora és «{LEVELS[up][1]}» (+{LEVELS[up][2]} % nas estrelas)")
        if job is not None and job.story:
            ch = job.story
            r = self.clients.told(ch, stars, day)
            if r["ok"]:
                xp = r["xp"] * mult
                self._client_xp += xp
                self._stories.append({"title": ch["title"], "n": ch["n"], "of": ch["of"], "end": ch["end"], "done": r["done"], "xp": xp})
                ride.say(f"📖 {ch['end']}")
                ride.say(f"📖 Fim de «{ch['title']}»: +{xp} XP" if r["done"] else f"📖 «{ch['title']}» continua noutro dia")
            else:
                ride.say(f"📖 Com menos de {STORY_STARS} ★ a história não avança: tenta outra vez noutro dia")
        return level

    # ------------------------------------------------------------ vento, chuva e corrente
    def _set_env(self, first: bool = False) -> None:
        """O tempo desta volta. Refaz-se de 5 em 5 minutos (a maré anda) e não conta onde se compete."""
        ride, c = self.ride, self.courier
        if ride is None or c is None:
            return
        fair = self.challenge is not None or self.race is not None or self.group is not None or self.guide is not None
        if fair or not self.options.get("tempo_fisica"):
            ride.env = c.env = None
            return
        now = self.now()
        if self._env is None or now - self._env_t > 300:
            real = None
            self._env_t = now
            sky = self.options.get("graficos_tempo")
            if sky == "real" and self.weather is not None:                                    # à rede só noutra linha: o jogo não espera
                threading.Thread(target=self.weather.now, daemon=True).start()
                real = self.weather.last()
                if real is None:
                    self._env_t = now - 290                      # ainda não chegou: volta a ver daqui a 10 s
            self._env = Ambient(self.world, ride.sport, sky, self.wall(), real)
        if first:
            text = self._env.text()
            ride.say(f"🌬 {text[0].upper()}{text[1:]}")
        ride.env = c.env = self._env

    # ------------------------------------------------------------ avaliações, gorjetas e datas especiais
    def event_today(self, when: float | None = None) -> ev.Event | None:
        from datetime import date
        country = ev.CITY_COUNTRY.get(getattr(self.player, "home_city", "lisboa"), "PT")
        return ev.event_on(date.fromtimestamp(self.wall() if when is None else when), country)

    def events_view(self) -> dict:
        from datetime import date
        country = ev.CITY_COUNTRY.get(getattr(self.player, "home_city", "lisboa"), "PT")
        today = self.event_today()
        return {"today": today.view() if today else None, "country": country,
                "next": [e.view() for e in ev.upcoming(date.fromtimestamp(self.wall()), country)]}

    def _rate_jobs(self, ride) -> None:
        """As entregas e os serviços acabados agora: a avaliação e, às vezes, a gorjeta."""
        c, qs = self.courier, self.quests
        n0, n1 = self._rated
        new = [("d", d) for d in c.done[n0:]] + [("q", d) for d in qs.done[n1:]]
        self._rated = (len(c.done), len(qs.done))
        if self.challenge is not None:                  # nos desafios não há clientes a avaliar
            return
        mult = self._event.tip_mult if self._event else 1
        for src, d in new:
            if d.get("state") != "done":
                continue
            if d.get("bonus_xp"):                       # uma surpresa da rua: o bónus, conforme as estrelas
                xp = round(d["bonus_xp"] * (d.get("stars") or 0) / 5 * (self._event.xp_mult if self._event else 1))
                name = d["source"] if src == "d" else d["title"].removeprefix("✨ ")
                self._surprise_xp.append({"name": name, "xp": xp, "kind": d["kind"]})
                ride.say(f"✨ Surpresa cumprida: +{xp} XP extra")
            self._credit_effort(ride, src, d)
            known = self._credit_client(ride, src, d)
            rating = (d.get("detail") or {}).get("rating")
            if rating is None:
                continue
            kind = d.get("kind")
            km = d.get("leg_km") if src == "d" else d.get("km")
            tip = tips_mod.maybe_tip(self._tip_rng, kind, rating, self.ratings.average(), km or 0.0, mult, known)
            self.ratings.add(kind, rating, tip)
            if tip:
                self._tips.append({**tip, "kind": kind, "rating": rating})
                extra = f" (×{mult} {self._event.name})" if mult > 1 else ""
                ride.say(f"💶 Gorjeta! +{tip['xp']} XP{extra} · «{tip['text']}»")
        if new:
            self.ratings.save()
            self.clients.save()

    def _credit_effort(self, ride, src: str, d: dict) -> None:
        """O XP do tempo na zona e do mau tempo de um pedido acabado."""
        mult = self._event.xp_mult if self._event else 1
        e = d.get("effort")
        if e:
            share = (d.get("detail") or {}).get("zone_share")
            xp = zone_xp(share) * mult
            self._efforts.append({"zone": e["zone"], "name": e["name"], "color": e["color"], "share": share, "xp": xp,
                                  "in_s": e.get("in_s", 0), "secs": e.get("secs"), "stars": d.get("stars"),
                                  "title": d["source"] if src == "d" else d["title"]})
            if xp:
                ride.say(f"🎯 Z{e['zone']} {e['name']}: {share * 100:.0f} % do esforço na zona · +{xp} XP")
        if d.get("weather_pct"):
            base = xp_estimate(d.get("expected_s") or 0, d["intensity_pct"] / 100, self.courier.profile.robustness, mult)
            xp = round((base["effort"] + base["stars"] * (d.get("stars") or 0) / 5) * d["weather_pct"] / 100)
            self._weather_xp += xp
            ride.say(f"🌧 Mau tempo: +{xp} XP")

    # ------------------------------------------------------------ conquistas, missões e zonas
    def _ride_item(self, res: dict, ride_id: str = "") -> dict:
        """A volta em curso (ou acabada de gravar) com a forma de um resumo das atividades."""
        segs = res.get("segments") or []
        return {"id": ride_id, "sport": res.get("sport"), "start": self._ride_wall or self.wall(),
                "duration_s": round((res.get("minutes") or 0) * 60), "distance_km": res.get("distance_km") or 0.0,
                "ascent_m": res.get("ascent_m") or 0, "deliveries": len(res.get("deliveries") or []),
                "dstars": [d.get("stars") for d in res.get("deliveries") or [] if d.get("stars") is not None],
                "services": [[q.get("kind"), q.get("state"), q.get("stars")] for q in res.get("quests") or []],
                "pbs": sum(1 for x in segs if x.get("pb")), "zones": res.get("zones") or {},
                "brick": res.get("brick"), "kind": "jogo"}

    def _live_result(self, ride) -> dict:
        tracker = self.seg_tracker
        return {"sport": ride.sport, "minutes": ride.t / 60, "distance_km": round(ride.distance_m / 1000, 2),
                "ascent_m": round(ride.ascent_m), "deliveries": list(self.courier.done) if self.courier else [],
                "quests": list(self.quests.done) if self.quests else [],
                "segments": tracker.done if tracker else [], "zones": self._zones}

    def _reward_inputs(self, exclude: str | None = None) -> tuple[list[dict], list[dict], list[str], dict]:
        a = self.athlete()
        items = [x for x in self.activities.list(a.ftp_w)["items"] if x["id"] != exclude]
        cut = self.wall() - 28 * 86400
        sports = sorted({x["sport"] for x in items if x["sport"] in cq.SPORT_NAMES and x["start"] >= cut})
        if self.ride is not None and self.ride.sport not in sports:
            sports.append(self.ride.sport)
        prof = self.player.profile(a)
        return items, list(self.bot_history.items), sports or [self.sport if self.sport in cq.SPORT_NAMES else "bike"], \
            {sp: prof.level_in(sp) for sp in cq.SPORT_NAMES}

    def _missions_live(self, ride) -> None:
        """Avisa quando uma missão fica cumprida a meio da volta (o XP vem no fim)."""
        try:
            if self._reward_base is None:
                self._reward_base = list(self._reward_inputs())
            items, bots, sports, levels = self._reward_base
            ms = self.achievements.missions_view(items + [self._ride_item(self._live_result(ride))],
                                                 bots, sports, levels, self.wall(), event=self._event)
        except Exception as err:
            self.bench.log(f"jogo: missões: {err}")
            return
        for m in ms:
            if m["done"] and not m["claimed"] and m["id"] not in self._mission_told:
                self._mission_told.add(m["id"])
                ride.say(f"✅ Missão {'do dia' if m['scope'] == 'dia' else 'da semana'} cumprida: {m['text']} "
                         f"(+{m['xp']} XP no fim da volta)")

    def _rewards(self, res: dict, ride_id: str, prof, sport: str) -> dict:
        """No fim da volta: medalhas novas, missões cumpridas e zonas conquistadas, com o XP de cada."""
        items, bots, sports, levels = self._reward_inputs(exclude=ride_id)
        items = items + [self._ride_item(res, ride_id)]
        ach = self.achievements
        badges = ach.new_badges(cq.tally(items, bots, self.aerobic.view(), self._tally_extra()))
        missions = ach.claim(ach.missions_view(items, bots, sports, levels, self.wall(), event=self._event))
        zones = ach.new_zones(ach.zones_view(items, self._open_zones()))
        mult = self._event.xp_mult if self._event else 1           # datas especiais: XP a dobrar ou a triplicar
        xp = (sum(b["xp"] for b in badges) + sum(m["xp"] for m in missions) + cq.ZONE_XP * len(zones)) * mult
        if badges or missions or zones:
            ach.save()
        if xp and sport in cq.SPORT_NAMES:
            prof.xp[sport] = prof.xp.get(sport, 0.0) + xp
            self.player.keep(prof)
            self.player.save()
        return {"badges": badges, "missions": missions,
                "zones": [{"id": z["id"], "name": z["name"], "xp": cq.ZONE_XP} for z in zones], "xp": xp, "mult": mult}

    def _tally_extra(self) -> dict:
        return {"turnos": self.shift_log.done(), **self.clients.counts()}

    def _open_zones(self) -> dict[str, set[str]]:
        try:
            return {"land": set(self.access("bike").zones) | set(self.access("run").zones),
                    "row": set(self.access("row").zones)}
        except Exception:
            return {"land": set(), "row": set()}

    def achievements_view(self) -> dict:
        items, bots, sports, levels = self._reward_inputs()
        if self.ride is not None:
            items = items + [self._ride_item(self._live_result(self.ride))]
        ach = self.achievements
        badges = ach.badges_view(cq.tally(items, bots, self.aerobic.view(), self._tally_extra()))
        zones = ach.zones_view(items, self._open_zones())
        today, now = self.event_today(), self.wall()
        return {"badges": badges, "missions": ach.missions_view(items, bots, sports, levels, now, event=today), "now": now,
                "events": self.events_view(), "ratings": self.ratings.view(),
                "zones": zones, "sports": sports,
                "medals": {t: sum(1 for b in badges if b["tier"] and cq.TIERS.index(b["tier"]) >= i)
                           for i, t in enumerate(cq.TIERS)},
                "zones_done": sum(1 for z in zones if z["done"]), "tier_xp": cq.TIER_XP,
                "day_xp": cq.DAY_XP, "week_xp": cq.WEEK_XP, "zone_xp": cq.ZONE_XP}

    # ------------------------------------------------------------ diagnóstico e testes com os aparelhos
    def _diag_start(self, title: str, auto: bool = False) -> None:
        ride = self.ride
        info = {"title": title, "mode": self.mode, "sport": ride.sport if ride else None,
                "using": [d.name for d in self.bench.devices()]}
        self.diag.start(title, info)
        self._diag_auto, self._diag_acc, self._diag_grade = auto, 0.0, None
        if ride is not None:
            ride.say("🧪 Diagnóstico a gravar: tudo o que os aparelhos mandam fica no relatório")

    def _diag_stop(self, info: dict | None = None) -> dict | None:
        rep = self.diag.stop(info)
        self._diag_auto = False
        if rep is None:
            return None
        passed = self.checklist.update_from(rep, Path(rep["folder"]).name)
        out = {"zip": rep["zip"], "id": Path(rep["folder"]).name, "findings": rep["findings"], "passed": passed}
        self.bench.log(f"diagnóstico: {len(rep['findings'])} conclusões; testes que passaram agora: "
                       f"{', '.join(passed) or 'nenhum'}")
        return out

    def _diag_row(self, ride, live) -> dict:
        """Um segundo da volta, para o jogo.csv: o que o aparelho mediu e o que o jogo fez com isso."""
        level = target = None
        for l in list(self.bench.links.values()):
            if isinstance(l.adapter, _Domyos):
                level = l.adapter.level
        lt = self.desk.live if self._training_live() else None
        if lt is not None and lt.last is not None:
            target = lt.last.target_w
        nav = getattr(ride, "nav", None)
        street = None
        try:
            street = round(nav.grade() * 100, 1) if nav is not None and ride.sport != "row" else None
        except Exception:
            pass
        q = self.quests.active if self.quests is not None else None
        return {"desporto": ride.sport, "w": live.power_w, "cad": live.cadence,
                "kmh_aparelho": None if live.speed_mps is None else round(live.speed_mps * 3.6, 2),
                "kmh_jogo": round(ride.v * 3.6, 2), "fc": live.hr_bpm, "declive_rua": street,
                "declive_rolo": self._diag_grade, "alvo_w": target, "nivel": level,
                "km": round(ride.distance_m / 1000, 3),
                "missao": q.kind if q is not None else (len(self.courier.board.active()) if self.courier else None)}

    def diag_view(self) -> dict:
        return {"active": self.diag.active, "option": bool(self.options.get("diagnostico")),
                "folder": str(self.diag.root), "recording": str(self.diag.rec.dir) if self.diag.rec else None,
                "sessions": self.diag.sessions(), "checklist": self.checklist.view()}

    def diag_toggle(self, d: dict) -> dict:
        """Ligar ou parar o diagnóstico à mão (com ou sem volta: também serve para o banco de testes)."""
        with self.lock:
            if d.get("on"):
                if not self.diag.active:
                    what = {"bike": "volta de bicicleta", "run": "corrida", "row": "remada"}.get(
                        self.ride.sport if self.ride else "", "aparelhos ligados")
                    self._diag_start(what, auto=False)
                return self.diag_view()
            res = self._diag_stop({"minutes": round(self.ride.t / 60, 1)} if self.ride else None)
            return {**self.diag_view(), "result": res}

    def tests_tick(self, d: dict) -> dict:
        self.checklist.tick(d.get("id", ""), bool(d.get("done")), d.get("note"))
        return self.checklist.view()

    def tests_reset(self) -> dict:
        self.checklist.reset()
        return self.checklist.view()

    def tests_bundle(self) -> bytes:
        return self.checklist.bundle(self.diag.root)

    def go_to(self, place: str | None) -> None:
        with self.lock:
            if self.ride is None:
                raise ValueError("ainda não começaste")
            if place is None:
                self.ride.go_to(None)
                self.ride._course_saved = None             # «sem destino»: a rota também acaba
                return
            if place.startswith("rota:"):
                self.follow_route(place[5:])
                return
            if place not in self.place_names(self.sport):
                raise ValueError(f"sítio desconhecido: {place}")
            if isinstance(self.ride, VenueRide):
                raise ValueError("no recinto não há GPS")
            j = self._junction(place)
            zone = self._zone(j, self.sport)
            acc = self.access(self.sport)
            if zone and zone not in acc.zones:
                raise ValueError(f"{place} fica numa zona ainda fechada (nível {metro.any_zone(zone).level})")
            self._gps_job = False
            self.gps_free = False
            self.ride.go_to(self._reachable(j), place)

    def _reachable(self, j: int) -> int:
        """`j`, se há caminho até lá pelas zonas abertas; senão, o ponto alcançável mais perto dele (os sentidos
        únicos podem obrigar a sair da zona para chegar a um sítio que fica dentro dela)."""
        r, W = self.ride, self.world.g
        start = r.nav.junction_ahead
        if start == j or fastest_route(W, start, j, r.mover, 0.75, access=r.nav.access) is not None:
            return j
        tx, ty = W.junctions[j].x, W.junctions[j].y
        seen, todo = {start}, [start]
        while todo:
            a = todo.pop()
            for e, fwd in W.outgoing(a, r.sport, r.nav.access):
                b = W.end_of(e, fwd)
                if b not in seen:
                    seen.add(b)
                    todo.append(b)
        return min(seen, key=lambda k: math.hypot(W.junctions[k].x - tx, W.junctions[k].y - ty))

    def toggle_gps(self) -> bool:
        """Liga/desliga o GPS. Desligado: volta livre, escolhes nas setas (a missão continua no mapa).
        Ligado: segue a missão em curso, ou o destino escolhido."""
        with self.lock:
            if self.ride is None:
                raise ValueError("ainda não começaste")
            if isinstance(self.ride, VenueRide):
                self.ride.say("No recinto não há GPS")
                return False
            if self.ride.gps_on:
                self.gps_free = True
                self._gps_job = False
                self.ride.go_to(None)
                self.ride.say("GPS desligado: volta livre — escolhes com as setas")
                return False
            self.gps_free = False
            self._follow_job()
            if not self.ride.gps_on:
                self.ride.resume_course()
            if not self.ride.gps_on:
                self.ride.say("Sem destino: escolhe um sítio no painel GPS (ou aceita uma missão)")
            return self.ride.gps_on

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
        if self.ride is None:
            raise ValueError("ainda não começaste")
        if self.courier is None:
            raise ValueError("no recinto não há pedidos: as entregas são na cidade")

    def _no_challenge(self) -> None:
        if self.challenge is not None and self.challenge.phase != "acabou":
            raise ValueError("num desafio não há outros pedidos: acaba-o primeiro")

    def accept(self, oid: str) -> dict:
        with self.lock:
            self._need_ride()
            self._no_challenge()
            if self.quests is not None and self.quests.active is not None:
                raise ValueError("primeiro acaba (ou abandona) o serviço em curso")
            nav = self.ride.nav
            if self.surprises is not None and self.surprises.find(oid) is not None:
                self._free_slot(oid)
                self.surprises.take(oid, self.ride)
            if oid in self.courier.jobs:                     # o prazo conta de onde estás agora
                self.courier.retime(self.courier.jobs[oid], nav.junction_ahead, nav.remaining_on_edge)
            job = self.courier.accept(oid, self.now())
            self.ride.say(f"Aceite: {job.order.source.name} → {job.dropoff.name}")
            self.gps_free = False
            self._follow_job()
            return self.courier.job_view(job, self.now())

    def abandon(self, oid: str) -> dict:
        with self.lock:
            self._need_ride()
            res = self.courier.abandon(oid, self.now())
            if oid in self.courier.jobs:
                self.clients.let_down(self.courier.jobs[oid].client)
            self.ride.say("Missão abandonada (a reputação desce)")
            self._follow_job()
            return res

    def accept_quest(self, qid: str) -> dict:
        with self.lock:
            self._need_ride()
            self._no_challenge()
            if self.courier.board.active():
                raise ValueError("primeiro acaba (ou abandona) as entregas em curso")
            if self.surprises is not None and self.quests.active is None:
                self.surprises.take(qid, self.ride)
            q = self.quests.accept(qid, self.now(), self.ride)
            if self.crowd is not None and q.detail.get("npc"):
                self.crowd.stop_waving(q.detail["npc"])          # quem acenou segue caminho (o recado é teu)
            self.gps_free = False
            self._follow_job()
            return self.quests.view(q, self.now())

    def abandon_quest(self) -> None:
        with self.lock:
            self._need_ride()
            self.quests.abandon(self.now(), self.ride)
            self.ride.say("Serviço abandonado (a reputação desce)")
            self._follow_job()

    def _free_slot(self, oid: str) -> None:
        """Uma surpresa só sai da rua se couber mesmo no telemóvel."""
        b, o = self.courier.board, self.surprises.find(oid).order
        if (why := self.courier.crowded(self.surprises.find(oid))) is not None:
            raise ValueError(why)
        if len(b.active()) >= b.slots:
            raise ValueError("sem espaço para mais pedidos neste nível")
        if o.cargo_kg + sum(a.cargo_kg for a in b.active()) > b.max_cargo_kg:
            raise ValueError("carga acima do que a tua Robustez permite")

    def job_summary(self, oid: str) -> dict:
        """O resumo de um pedido (da lista, do mapa ou da rua) antes de o aceitar."""
        with self.lock:
            self._need_ride()
            c, qs = self.courier, self.quests
            thing = c.jobs.get(oid) or next((q for q in qs.offers + [qs.active] if q is not None and q.id == oid), None) \
                or (self.surprises.find(oid) if self.surprises is not None else None)
            if thing is None:
                raise ValueError("esse pedido já não está disponível")
            self._looking = (oid, self.now())
            v = job_summary(self.ride, c, qs, thing, self.now(), self._event.xp_mult if self._event else 1.0)
            busy = None
            if qs.active is not None:
                busy = "primeiro acaba (ou abandona) o serviço em curso"
            elif v["service"] == "servico" and c.board.active():
                busy = "primeiro acaba (ou abandona) as entregas em curso"
            elif len(c.board.active()) >= c.board.slots:
                busy = f"sem espaço ({c.board.slots} de cada vez neste nível)"
            v["blocked"] = busy or v["blocked"]
            return v

    def new_offers(self, radius: str | None = None) -> None:
        """Procurar pedidos agora (e, com `radius`, passar a procurar nesse raio)."""
        if radius is not None:
            if radius not in RADIUS_X:
                raise ValueError(f"raio desconhecido: {radius}")
            self.options.update({"pedidos_raio": radius})
        with self.lock:
            self._need_ride()
            self.courier.radius = self.options.get("pedidos_raio")
            if (self.guide is not None and self.guide.holds_offers) or self.challenge is not None or self.turno is not None:
                return
            x, y, _, _ = self.ride.position()
            made = self.courier.refresh(x, y, self.ride.nav.junction_ahead, self.ride.nav.remaining_on_edge)
            if self.guide is None:
                made += self.quests.refresh(x, y, self.ride.nav.junction_ahead)
            self._offers_t, self._offers_xy = self.now(), (x, y)
            if not made and radius is not None:
                self.ride.say(f"📱 Sem pedidos num raio de {self.courier.radius_m / 1000:g} km".replace(".", ","))

    def pause(self, on: bool) -> None:
        with self.lock:
            if self.ride is None:
                raise ValueError("ainda não começaste")
            if on and self.challenge is not None and self.challenge.phase not in ("acabou", "fora") \
                    and self.challenge.status not in ("cancelado", "terminado"):
                raise ValueError("num desafio não há pausa (os outros não param)")
            if on and not self.paused:
                if self.seg_tracker is not None:
                    for msg in self.seg_tracker.cancel("pausa"):
                        self.ride.say(msg)
                if self.courier is not None:
                    self.courier.pause(self.now())
                    self.quests.pause(self.now())
                self.ride.say("Pausa" + (": o prazo para, a comida quase não arrefece" if self.courier else ""))
            elif not on and self.paused:
                if self.courier is not None:
                    self.courier.resume(self.now())
                    self.quests.resume(self.now())
                self.ride.say("De volta à estrada" if self.courier else "De volta à pista")
            self.paused = on
            self._last_t = None

    def _follow_job(self) -> None:
        """O GPS segue a próxima paragem da missão em curso (a não ser que o atleta o tenha desligado)."""
        if self.gps_free:
            return
        job = self.courier.current() if self.courier else None
        stop = job.next_stop if job else None
        if stop is None and self.quests is not None and self.quests.active is not None:
            stop = self.quests.next_stop(self.ride)
        if stop is None and self.challenge is not None and self.challenge.phase not in ("acabou",):
            if self.challenge.kind in ("rota", "etapa"):   # corrida na rota: o GPS segue a rota, não a meta
                if self.ride.course is None:
                    self.ride.resume_course()
                return
            stop = self.challenge.target
        if stop is not None:
            if self.ride.destination != stop.junction or not self._gps_job:
                self._gps_job = True
                self.ride.go_to(stop.junction, stop.name)
        elif self._gps_job:
            self._gps_job = False
            self.ride.go_to(None)
            self.ride.resume_course()                 # acabada a missão, a rota do atleta continua

    def shift(self, sign: int) -> str | None:
        """O «+» e o «−» (teclado ou comando): mudança virtual no rolo, potência no modo teclado,
        velocidade na passadeira manual, nível de resistência na Domyos."""
        sign = 1 if sign > 0 else -1
        with self.lock:
            ride = self.ride
            if ride is None:
                return None
            if self.mode == "teclado" and ride.sport != "run":
                self.virtual_w = max(0.0, min(1500.0, self.virtual_w + sign * self.options.get("teclado_passo_w")))
                return f"{self.virtual_w:.0f} W"
            if ride.sport == "run":
                if self.manual_treadmill:
                    self.bench.treadmill_action("nudge_speed", 0.5 * sign)
                    return f"{self.bench.treadmill.speed_kmh:.1f} km/h"
                ride.say("A velocidade muda-se na passadeira")
                return None
            if ride.sport == "row":
                rower = next((l for l in list(self.bench.links.values())
                              if "rower" in l.kinds and getattr(l.adapter, "level", None) is not None), None)
                if rower is None:
                    ride.say("A resistência muda-se no remo")
                    return None
                level = rower.adapter.level + sign
                self.bench.set_level(rower.address, level)
                ride.say(f"Resistência {level}")
                return f"nível {level}"
            if self._erg_on():
                ride.say("ERG ligado: o rolo segura os watts do bloco (as mudanças voltam sem ERG)")
                return None
            g = ride.shift_gear(sign)
            ride.say(f"Mudança {g} · {ride.gear_pct:+.1f} %".replace(".", ","))
            return f"mudança {g}"

    def controller(self, button: str, source: str = "comando") -> str | None:
        """Um botão de um comando (Zwift Click / Play / Ride) → a ação escolhida nas opções."""
        try:
            action = self.options.get("cmd_" + button)
        except KeyError:
            return None
        if action == "nada" or self.ride is None:
            return None
        arrows = {"esquerda": "esquerda", "frente": "em frente", "direita": "direita", "meia_volta": "trás"}
        if action in arrows:
            self.turn(arrows[action])
        elif action == "gps":
            self.toggle_gps()
        elif action == "pausa":
            self.pause(not self.paused)
        elif action in ("mais", "menos"):
            self.shift(1 if action == "mais" else -1)
        elif action in ("pedido_seguinte", "aceitar"):
            with self.lock:
                offers = self._all_offers()
                seen = self.surprises.view(self.now()) if self.surprises is not None else []
                if seen and action == "aceitar" and self.offer_pick == 0:     # sem outro escolhido, a surpresa à vista
                    offers = [(seen[0]["service"], seen[0]["id"], "")]
                if not offers:
                    self.ride.say("📱 Sem pedidos agora")
                    return action
                if action == "pedido_seguinte":
                    self.offer_pick = (self.offer_pick + 1) % len(offers)
                    self.ride.say(f"📱 Pedido {self.offer_pick + 1}: {offers[self.offer_pick][2]}")
                    return action
                kind, oid, _ = offers[min(self.offer_pick, len(offers) - 1)]
            (self.accept if kind == "entrega" else self.accept_quest)(oid)
            self.offer_pick = 0
        elif action == "troca":
            try:
                self.transition()
            except ValueError as err:
                self.ride.say(f"🔁 {err}")
        return action

    def transition(self) -> dict:
        """Brick: grava a parte desta modalidade e começa a outra (bicicleta ↔ corrida) no mesmo sítio.
        O tempo até começares a mexer-te na parte nova é a transição (T2 / T1)."""
        with self.lock:
            ride = self.ride
            if ride is None:
                raise ValueError("ainda não começaste")
            if isinstance(ride, VenueRide) or ride.sport not in ("bike", "run"):
                raise ValueError("a troca é na cidade, entre a bicicleta e a corrida")
            if self.challenge is not None:
                raise ValueError("num desafio não há troca")
            if (self.courier and self.courier.board.active()) or (self.quests and self.quests.active):
                raise ValueError("acaba (ou abandona) o que tens em curso antes de trocar")
            new = "run" if ride.sport == "bike" else "bike"
            acc = self.access(new)
            x, y, _, _ = ride.position()
            g = self.world.g
            net = g.main_network(new)
            jn = g.nearest(x, y, new, within=400, where=lambda j: j.id in net and (
                not self._zone(j.id, new) or self._zone(j.id, new) in acc.zones))
            if jn is None:
                raise ValueError("aqui não há onde " + ("correr" if new == "run" else "pedalar"))
            if self.brick is None:
                self.brick = {"group": time.strftime("%Y%m%d-%H%M%S"), "part": 1, "t2_s": None}
            difficulty, mode, old = ride.difficulty, self.mode, ride.sport
            self._transition = True
        try:
            res = self.stop()
        finally:
            self._transition = False
        self.start(None, mode, difficulty, new, at=jn.id)
        with self.lock:
            if self.manual_treadmill:
                self.bench.treadmill_action("speed", 0.0)     # começa parado: a transição conta até carregares no «+»
            self.brick.update(part=self.brick["part"] + 1, t2_s=None, t2_start=self.now())
            dist = res["distance_km"] if res else 0
            self.ride.say(f"🔁 {'Bicicleta' if old == 'bike' else 'Corrida'} gravada ({dist:.1f} km). "
                          f"Agora {'a correr' if new == 'run' else 'de bicicleta'}: a transição conta até começares".replace(".", ",", 1))
        return self.state()

    def _all_offers(self) -> list[tuple[str, str, str]]:
        """Os pedidos no telemóvel, pela ordem do ecrã: entregas e depois serviços."""
        if self.courier is None:
            return []
        now = self.now()
        out = []
        for o in self.courier.board.offers():
            v = self.courier.job_view(self.courier.jobs[o.id], now)
            out.append(("entrega", o.id, f"{v['source']} → {v['dropoff']['name']}"))
        for q in self.quests.offers:
            out.append(("servico", q.id, q.title))
        return out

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
        training = self._finish_training()
        climbs = self._climbs_close(ride)
        self.training = None
        challenge, self.challenge = self.challenge, None
        if challenge is not None and challenge.running():
            challenge.link.queue(challenge.cid, {"type": "desistiu", "t": challenge.t(challenge.link.server_now())})
        if isinstance(challenge, bt.BotRun):
            self._bots_close(challenge, ride)
        guide, self.guide = self.guide, None
        if guide is not None and (guide.finished or guide.step == "fim"):
            self.guide_store.ride = "done"
            self.guide_store.save()
        if self.turno is not None:
            self._shift_end(self.turno.next_zone() is None)
        courier, self.courier = self.courier, None
        quests, self.quests = self.quests, None
        self.crowd, self.surprises = None, None
        race, self.race = self.race, None
        self.group, self._group_d = None, None
        tracker, self.seg_tracker = self.seg_tracker, None
        self.lap_tracker = None
        if self.manual_treadmill:
            self.bench.treadmill_action("off")
            self.manual_treadmill = False
        now = self.now()
        if courier is not None:
            for o in list(courier.board.active()):          # o que fica por entregar conta como abandono
                courier.abandon(o.id, now)
            if quests.active is not None:
                quests.abandon(now, ride)
        name = ride.circuit.name if isinstance(ride, VenueRide) else {
            "bike": "volta no mundo", "run": "corrida no mundo", "row": "remada no rio"}[ride.sport]
        if challenge is not None:
            name = f"Desafio {challenge.title}"
        path = ride.finish(self.home / "atividades", name)
        test = test_failed = None
        if training and training.get("id") in thr_mod.TESTS:
            test = thr_mod.evaluate_test(training["id"], ride.samples) if ride.samples else None
            if test is None:
                test_failed = "o esforço principal ficou curto ou sem dados de potência/velocidade: repete o teste"
            else:
                if self._measured() or self.open_all:
                    self.thresholds.add_test(test)
                else:
                    test = {**test, "not_counted": "modo teclado ou aparelhos simulados: o resultado não muda os limiares"}
        prof = courier.profile if courier is not None else self.player.profile(self.athlete())
        stars = (courier.stars() + quests.stars()) if courier is not None else []
        race_res = None
        if race is not None and not race.frozen():
            race_res = race.result(ride.distance_m)
            race_res["keyboard"] = self.mode == "teclado"
            stars = stars + racing.race_stars(race_res["place"], race_res["field"])
            self.records.data.setdefault("races", []).append(
                {"at": round(self.clock()), "venue": race_res["venue"], "cat": race_res["cat"], "laps": race_res["laps"],
                 "place": race_res["place"], "field": race_res["field"], "time": race_res["time"],
                 "keyboard": race_res["keyboard"]})
            del self.records.data["races"][:-50]
            self.records.save()
        sport = ride.sport
        before = prof.level_in(sport)
        gained = prof.add_session(ride.tss(), stars, sport) if ride.samples else 0
        event = self._event
        xp_event = gained * (event.xp_mult - 1) if event and gained else 0
        tips_xp = sum(t["xp"] for t in self._tips)
        extra_xp = sum(t["xp"] for t in self._surprise_xp)
        zones_xp = sum(e["xp"] for e in self._efforts)
        more_xp = tips_xp + extra_xp + zones_xp + self._weather_xp + self._client_xp + sum(s["xp"] for s in self._shifts)
        if sport in SPORTS and (xp_event or more_xp):
            prof.xp[sport] = prof.xp.get(sport, 0.0) + xp_event + more_xp
        gained += xp_event
        self.player.keep(prof)
        self.player.save()
        self.paused = False
        self.offer_pick = 0
        after = prof.level_in(sport)
        self.last_result = {"fit": str(path) if path else None, "distance_km": round(ride.distance_m / 1000, 2),
                            "ascent_m": round(ride.ascent_m), "minutes": round(ride.t / 60, 1),
                            "tss": round(ride.tss(), 1), "xp": gained, "level": after,
                            "xp_mult": round(strength.xp_multiplier(prof.robustness), 2),
                            "level_up": after > before, "sport": sport, "deliveries": courier.done if courier else [],
                            "abandoned": (courier.abandons + quests.failed) if courier else 0,
                            "quests": quests.done if quests else [],
                            "training": training, "climbs": climbs,
                            "venue": ride.venue_state() if isinstance(ride, VenueRide) else None,
                            "brick": {k: self.brick[k] for k in ("group", "part", "t2_s")} if self.brick else None,
                            "laps": [round(x, 1) for x in getattr(ride, "lap_times", [])],
                            "segments": tracker.done if tracker else [],
                            "measured": self._measured(), "test": test, "test_failed": test_failed,
                            "race": race_res, "aerobic": list(self._aerobic_ride),
                            "event": event.view() if event else None, "xp_event": xp_event,
                            "surprises": {"n": len(self._surprise_xp), "xp": extra_xp, "items": list(self._surprise_xp)},
                            "efforts": {"xp": zones_xp, "items": list(self._efforts)}, "weather_xp": self._weather_xp,
                            "shifts": list(self._shifts), "stories": list(self._stories), "client_xp": self._client_xp,
                            "tips": {"n": len(self._tips), "xp": tips_xp, "items": list(self._tips)},
                            "rating": {"average": self.ratings.average(), "before": self._rating_before,
                                       "count": len(self.ratings.items)},
                            "lap_best": (self.records.best("venues", ride.circuit.id) or {}).get("t")
                            if isinstance(ride, VenueRide) else None}
        if challenge is not None:
            self.last_result["challenge"] = challenge.view(challenge.link.server_now())
            avg_w = [s_.power_w for s_ in ride.samples if getattr(s_, "power_w", None) is not None]
            challenge.link.keep_mine(challenge.cid, {
                "distance_km": self.last_result["distance_km"], "minutes": self.last_result["minutes"],
                "ascent_m": self.last_result["ascent_m"], "tss": self.last_result["tss"],
                "avg_w": round(sum(avg_w) / len(avg_w)) if avg_w else None, "laps": self.last_result["laps"],
                "finish_t": challenge.finish_t, "rating": challenge.rating, "keyboard": challenge.keyboard,
                "fit": path.name if path else None})
            if isinstance(challenge, bt.BotRun):
                self.bot_history.add(challenge.duel.c, challenge.link.mine, challenge.xp_got)
        self.last_result["zones"] = {k: v for k, v in self._zones.items() if v["km"] > 0 or v["entregas"] or v["servicos"]}
        if ride.samples:
            try:
                rw = self._rewards(self.last_result, path.stem if path else "", prof, sport)
                self.last_result["rewards"] = rw
                if rw["xp"]:
                    self.last_result["level"] = prof.level_in(sport)
                    self.last_result["level_up"] = self.last_result["level"] > before
            except Exception as err:
                self.bench.log(f"jogo: conquistas: {err}")
        if path:
            try:
                self.activities.write_summary(path, self.last_result)
            except OSError as err:
                self.bench.log(f"jogo: não consegui gravar o resumo da atividade: {err}")
        if self.diag.active and self._diag_auto:
            self.last_result["diagnostic"] = self._diag_stop({
                "sport": sport, "deliveries": len(self.last_result["deliveries"]), "fit": path.name if path else None,
                "minutes": self.last_result["minutes"],
                "training": training.get("name") if training else None,
                "training_erg": bool(training and training.get("mode") == "erg")})
        if not self._transition:
            self.brick = None
        self.bench.log(f"jogo: volta terminada · {self.last_result['distance_km']} km · "
                       f"+{gained} XP · .fit {path.name if path else 'não gravado (curta demais)'}")
        return self.last_result


    # ------------------------------------------------------------ online: desafios a decorrer
    def challenge_enter(self, cid: str, mode: str | None = None) -> dict:
        """Entra num desafio: termina a volta em curso e vai para a partida (parado até à hora)."""
        cl = self.online
        c = cl.challenges.get(cid)
        if c is None:
            raise ValueError("desafio desconhecido (ou já acabou)")
        if c.get("me") != "aceite":
            raise ValueError("primeiro aceita o desafio")
        if c["status"] not in ("agendado", "a_decorrer"):
            raise ValueError("este desafio já acabou")
        left = c["start_at"] - cl.server_now()
        if left > dz.ENTER_BEFORE_S:
            raise ValueError(f"o desafio começa daqui a {dz.fmt_t(left)}: entra nos 10 minutos antes")
        if not self.ready:
            raise ValueError("o mapa ainda está a carregar")
        if self.challenge is not None and self.challenge.cid == cid and self.ride is not None:
            return self.state()
        ch = dz.ChallengeRun(c, cl.me, keyboard=False)
        ch.link = cl
        sport, cfg, kind = c["sport"], c.get("config") or {}, c["kind"]
        venue = at = None
        place = None
        if kind == "crit":
            if cfg.get("circuit"):
                spec = cfg["circuit"]
                if spec["id"] not in self._circuits:
                    self._circuits[spec["id"]] = dz.build_crit(self.world, {**spec, "sport": sport})
                venue = spec["id"]
            else:
                venue = cfg.get("venue")
        else:
            at = dz.junction_at(self.world, cfg["start"], sport)
            place = cfg["start"]["name"]
        mode = self.mode if self.ride is not None or mode not in ("aparelhos", "teclado") else mode
        if self.ride is not None:
            self.stop()
        self.start(place, mode, 0.5, sport, venue=venue, at=at, challenge=ch)
        return self.state()

    def _challenge_begin(self, ch: dz.ChallengeRun) -> None:
        ride, cfg = self.ride, ch.config
        ch.keyboard = self.mode == "teclado"
        if isinstance(ch, bt.BotRun):
            self._bots_prepare(ch)
        if ch.kind in ("rota", "etapa"):                   # o GPS já segue a rota (desde a partida)
            ch.target = dz.Target(ride.destination, f"fim de {cfg['route_name']}" if ch.kind == "rota" else "meta")
        elif ch.kind == "sprint":
            ch.target = dz.Target(dz.junction_at(self.world, cfg["finish"], ch.sport), cfg["finish"]["name"])
        elif ch.kind == "entrega":
            ch.shop = dz.Target(dz.junction_at(self.world, cfg["shop"], ch.sport), cfg["shop"]["name"])
            ch.target = ch.shop
        ride.say(f"⚔ {ch.title} · " + (f"contra {len(ch.bots)} bot{'s' if len(ch.bots) != 1 else ''} "
                                       f"({ch.c['level_name'].lower()}) · partida daqui a {bt.COUNTDOWN_S:.0f} s"
                                       if isinstance(ch, bt.BotRun) else
                                       f"partida às {time.strftime('%H:%M:%S', time.localtime(ch.start_at - ch.link.offset))}")
                 + (" · ⌨ modo teclado (fica marcado na classificação)" if ch.keyboard else ""))
        self.gps_free = False
        if ch.target is not None and ch.kind not in ("rota", "etapa"):
            self._gps_job = True
            ride.go_to(ch.target.junction, ch.target.name)

    def _challenge_tick(self, ride) -> None:
        ch = self.challenge
        cl = ch.link
        now_s = cl.server_now()
        t = ch.t(now_s)
        ev = lambda typ, **kw: cl.queue(ch.cid, {"type": typ, "t": t, **kw,
                                                 **({"detail": {"teclado": True}} if ch.keyboard else {})})
        if ch.phase == "espera":
            if ch.status == "cancelado":
                return
            ch.phase = "corrida" if ch.kind != "entrega" else "loja"
            n = int(ch.config.get("laps") or 1)
            ride.say("⚔ Partida! " + {"crit": f"{n} volta{'s' if n != 1 else ''}: ganha quem acabar primeiro",
                                      "sprint": f"ganha quem chegar primeiro a {ch.target.name if ch.target else 'meta'}",
                                      "rota": "ganha quem acabar a rota primeiro (o GPS segue-a)",
                                      "etapa": "o GPS segue a etapa até à meta; o tempo conta para a geral",
                                      "entrega": f"o primeiro a chegar a {ch.shop.name if ch.shop else 'loja'} fica com o pedido"
                                      if not isinstance(ch, bt.BotRun) else
                                      "ganha quem entregar primeiro com 4,6 ou mais de avaliação",
                                      "taxi": "ganha quem deixar os passageiros primeiro com 4,6 ou mais",
                                      "recado": "ganha quem acabar o recado primeiro com 4,6 ou mais",
                                      "ladrao": "ganha quem apanhar o ladrão",
                                      "salvamento": "ganha quem chegar primeiro à pessoa na água",
                                      }[ch.kind])
            if isinstance(ch, bt.BotRun) and ch.quest is not None:
                qs = self.quests
                qs.offers, qs.no_penalty = [ch.quest], True
                qs.accept(ch.quest.id, self.now(), ride)
                self.gps_free = False
                self._follow_job()
        if ch.kind == "crit" and ch.phase == "corrida":
            laps = len(getattr(ride, "lap_times", []))
            while ch.laps_sent < laps:
                ch.laps_sent += 1
                if ch.laps_sent >= int(ch.config.get("laps") or 1):
                    ch.finish_t, ch.phase = t, "acabou"
                    ev("fim", laps=ch.laps_sent)
                    ride.say(f"🏁 Acabaste {'a volta' if ch.laps_sent == 1 else f'as {ch.laps_sent} voltas'} em {dz.fmt_t(t)}")
                    break
                ev("volta", lap=ch.laps_sent)
        elif ch.kind in ("sprint", "rota", "etapa") and ch.phase == "corrida":
            if ride.arrived and ride.destination == ch.target.junction:
                ch.finish_t, ch.phase = t, "acabou"
                ev("chegou", distance_m=round(ride.distance_m))
                ride.say(f"🏁 Acabaste a rota em {dz.fmt_t(t)}" if ch.kind == "rota" else
                         f"🏁 Meta! Acabaste a etapa em {dz.fmt_t(t)}" if ch.kind == "etapa" else
                         f"🏁 Chegaste a {ch.target.name} em {dz.fmt_t(t)}")
                if ch.kind == "sprint":
                    self._follow_job()
        elif ch.kind == "entrega":
            self._challenge_delivery(ch, ride, t, ev)
        if isinstance(ch, bt.BotRun):
            self._bots_tick(ch, ride, t, ev)

    def _challenge_delivery(self, ch, ride, t, ev) -> None:
        cl, cfg = ch.link, ch.config
        if ch.phase == "loja" and ride.arrived and ride.destination == ch.shop.junction:
            ch.phase = "recolha"
            cl.replies.pop(ch.cid, None)
            ev("recolha")
            ride.say(f"📦 Em {ch.shop.name}: a ver se o pedido é teu…")
        elif ch.phase == "recolha":
            rep = cl.replies.get(ch.cid)
            if rep is None or rep.get("type") != "recolha":
                return
            if rep.get("granted"):
                from ..game.missions import Kind, Source
                shop = cfg["shop"]
                src = Source(shop["id"], shop["name"], Kind(shop["kind"]), "lisboa", shop.get("zone", ""))
                pick = self.courier._stop(ch.shop.junction, shop["name"])
                drop = self.courier._stop(dz.junction_at(self.world, cfg["drop"], ch.sport), cfg["drop"]["name"])
                job = self.courier.force_job(src, pick, drop, float(cfg.get("cargo_kg") or 0), self.now())
                ch.job_id, ch.phase, ch.target = job.order.id, "pedido", dz.Target(drop.junction, drop.name)
                self._gps_job = False
                self._follow_job()
                ride.say(f"📦 O pedido é teu! Leva-o a {drop.name}: precisas de 4,6 ou mais de avaliação")
            else:
                ch.phase = "fora"
                holder = (rep.get("challenge") or {}).get("holder_name") or "outro atleta"
                ride.say(f"📦 {holder} chegou primeiro e ficou com o pedido. Se a entrega ficar abaixo de 4,6, ganhas tu")
                ch.target = None
                self._follow_job()
        elif ch.phase == "pedido":
            done = next((d for d in self.courier.done if d["id"] == ch.job_id), None)
            if done is not None:
                ch.rating = float(done.get("detail", {}).get("rating") or 1.0)
                ch.finish_t, ch.phase, ch.target = t, "acabou", None
                ev("entregue", rating=ch.rating, stars=done.get("stars"))
                ride.say(f"📦 Entregue: avaliação {ch.rating:.1f}".replace(".", ",")
                         + (" ✔" if ch.rating >= 4.6 else " — abaixo de 4,6"))
            elif self.courier.jobs[ch.job_id].order.state.value == "abandoned":
                ch.phase = "fora"
                ev("falhou")

    # ------------------------------------------------------------ estatísticas
    def stats_view(self, now: float | None = None) -> dict:
        """Tudo numa página: totais por desporto, semanas, níveis, entregas e serviços, desafios
        contra bots, capacidade aeróbia, recordes e Robustez."""
        from datetime import datetime, timedelta
        now = now or time.time()
        a = self.athlete()
        self.refresh_robustness()
        items = self.activities.list(a.ftp_w)["items"]
        prof = self.player.profile(a)

        def tot(sel):
            return {"count": len(sel), "km": round(sum(x["distance_km"] for x in sel), 1),
                    "hours": round(sum(x["duration_s"] for x in sel) / 3600, 1),
                    "ascent_m": round(sum(x.get("ascent_m") or 0 for x in sel)),
                    "tss": round(sum(x.get("tss") or x.get("tss_est") or 0 for x in sel))}

        monday = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
        monday -= timedelta(days=monday.weekday())
        weeks = [(monday - timedelta(weeks=k)).timestamp() for k in range(11, -1, -1)]
        sports = {}
        for sp in SPORTS:
            mine = [x for x in items if x["sport"] == sp]
            lvl = prof.level_in(sp)
            per_week = []
            for k, w0 in enumerate(weeks):
                w1 = weeks[k + 1] if k + 1 < len(weeks) else w0 + 7 * 86400
                sel = [x for x in mine if w0 <= x["start"] < w1]
                per_week.append({"week": datetime.fromtimestamp(w0).strftime("%d/%m"), "km": round(sum(x["distance_km"] for x in sel), 1),
                                 "hours": round(sum(x["duration_s"] for x in sel) / 3600, 1)})
            sports[sp] = {"name": SPORT_NAMES[sp], "all": tot(mine),
                          "d7": tot([x for x in mine if x["start"] >= now - 7 * 86400]),
                          "d28": tot([x for x in mine if x["start"] >= now - 28 * 86400]),
                          "weeks": per_week, "level": lvl, "xp": round(prof.xp.get(sp, 0.0)),
                          "xp_level": round(xp_for_level(lvl)), "xp_next": round(xp_for_level(lvl + 1)),
                          "longest_km": max((x["distance_km"] for x in mine), default=0.0)}
        services: dict[str, dict] = {}
        dstars: list[int] = []
        for x in items:
            dstars += [int(st) for st in x.get("dstars") or []]
            for kind, state, stars in x.get("services") or []:
                row = services.setdefault(kind, {"done": 0, "failed": 0, "stars": []})
                row["done" if state == "done" else "failed"] += 1
                if stars:
                    row["stars"].append(stars)
        for row in services.values():
            st = row.pop("stars")
            row["avg_stars"] = round(sum(st) / len(st), 1) if st else None
        ratings = list(self.player.ratings)
        races = self.records.data.get("races") or []
        segs = [(k, v) for k, v in (self.records.data.get("segments") or {}).items() if v.get("best")]
        seg_names = {s.id: s.name for s in [*self.segments.values(), *self.route_segments().values()]}
        venue_names = {v.id: v.name for v in metro.VENUES}
        bstats = self.bot_history.stats()
        return {
            "sports": sports,
            "categories": {sp: rank_mod.describe(sp, a) for sp in SPORTS},
            "climbs": {sp: self.climb_log.view(sp) for sp in SPORTS},
            "gym": {"count": sum(1 for x in items if x["sport"] == "gym" or x.get("kind") == "ginasio"),
                    "robustness": round(self.player.robustness, 2),
                    "xp_mult": round(strength.xp_multiplier(self.player.robustness), 2)},
            "ratings": self.ratings.view(),
            "jobs": {"by_kind": dict(sorted(self.player.jobs_done.items(), key=lambda kv: -kv[1])),
                     "total": sum(self.player.jobs_done.values()), "abandons": self.player.abandons,
                     "avg_stars": round(sum(ratings) / len(ratings), 2) if ratings else None,
                     "deliveries_stars": round(sum(dstars) / len(dstars), 2) if dstars else None,
                     "deliveries": len(dstars)},
            "services": services,
            "bots": {"by_kind": bstats, "total": sum(r["n"] for r in bstats.values()),
                     "wins": sum(r["wins"] for r in bstats.values()),
                     "podiums": sum(r["podiums"] for r in bstats.values())},
            "aerobic": self.aerobic.view(),
            "records": {"segments": len(segs),
                        "best": sorted(({"name": seg_names.get(k, k), "t": v["best"]["t"], "at": v["best"].get("at")}
                                        for k, v in segs), key=lambda r: -(r["at"] or 0))[:8],
                        "laps": [{"name": venue_names.get(k, k), "t": v["best"]["t"]}
                                 for k, v in (self.records.data.get("venues") or {}).items() if v.get("best")][:8],
                        "races": len(races), "race_wins": sum(1 for r in races if r.get("place") == 1),
                        "race_podiums": sum(1 for r in races if (r.get("place") or 99) <= 3)},
        }

    # ------------------------------------------------------------ desafios contra bots
    def bots_options(self, sport: str | None = None) -> dict:
        """O que se pode escolher num desafio contra bots nesta modalidade."""
        sport = sport if sport in SPORTS else (self.ride.sport if self.ride else self.sport)
        venues = [{"id": v.id, "name": v.name, "kind_name": metro.VENUE_KINDS[v.kind], "lap_m": v.lap_m}
                  for v in metro.VENUES if v.sport == sport]
        crits = [c for c in self.crits.items if c.get("sport", "bike") == sport]
        routes = [{"id": r["id"], "name": r["name"], "length_m": r["length_m"]}
                  for r in self.routes_view(sport)["routes"] if r["open"]] if self.ready else []
        kinds = [k for k in bt.SPORT_KINDS[sport] if (k != "crit" or venues or crits) and (k != "rota" or routes)]
        return {"sport": sport, "kinds": [{"id": k, "name": bt.KINDS[k]} for k in kinds],
                "levels": [{"id": k, "name": v[0]} for k, v in bt.LEVELS.items()], "max_bots": bt.MAX_BOTS,
                "venues": venues, "crits": crits, "places": list(self.place_names(sport)), "routes": routes}

    def bots_create(self, d: dict) -> dict:
        """Começa um desafio contra bots: a volta começa parada, com 10 s de contagem."""
        sport = d.get("sport") if d.get("sport") in SPORTS else self.sport
        kind = d.get("kind")
        if kind not in bt.SPORT_KINDS[sport]:
            raise ValueError(f"esse desafio não há em {SPORT_NAMES[sport].lower()}")
        if not self.ready:
            raise ValueError("o mapa ainda está a carregar")
        n = max(1, min(bt.MAX_BOTS, int(d.get("bots") or 1)))
        level = d.get("level") if d.get("level") in bt.LEVELS else "igual"
        mode = self.mode if self.ride is not None or d.get("mode") not in ("aparelhos", "teclado") else d["mode"]
        cfg: dict = {}
        venue = place = None
        if kind == "crit":
            laps = int(d.get("laps") or 3)
            if not 1 <= laps <= 50:
                raise ValueError("um crit tem entre 1 e 50 voltas")
            cfg["laps"] = laps
            if d.get("crit"):
                spec = self.crits.get(d["crit"])
                if spec is None:
                    raise ValueError("crit desconhecido")
                if spec["id"] not in self._circuits:
                    self._circuits[spec["id"]] = dz.build_crit(self.world, {**spec, "sport": sport})
                venue, cfg["venue_name"] = spec["id"], spec["name"]
            else:
                v = metro.VENUE.get(d.get("venue") or "")
                if v is None or v.sport != sport:
                    raise ValueError("escolhe o recinto ou o teu crit")
                venue, cfg["venue_name"] = v.id, v.name
            cfg["venue"] = venue
        elif kind == "rota":                                 # uma rota do atleta (cabe no mapa do nível)
            seg = self._route_for(d.get("route") or "", sport)
            place = "rota:" + seg.id
            g = self.world.g
            sj = g.junctions[seg.start]
            cfg["route"], cfg["route_name"] = seg.id, seg.name
            cfg["start"] = dz.point(self.world, seg.name, *g.projection.to_latlon(sj.x, sj.y))
            minutes = self.route_minutes(seg.path, sport, 1.0)
            cfg["minutes"] = round(minutes, 1)
            cfg["max_s"] = max(bt.MAX_S, 3.0 * minutes * 60.0)
        else:
            place = d.get("place") or next(iter(self.place_names(sport)), None)
            if place not in self.place_names(sport):
                raise ValueError(f"sítio desconhecido: {place}")
            cfg["start"] = self._point(place, sport)
            if kind == "sprint":
                fin = d.get("finish") or "auto"
                cfg["finish_place"] = fin
        seed = int(d.get("seed") or int(self.clock() * 1000) % 10 ** 9)
        bots_ = bt.make_bots(n, level, sport, self.athlete(), seed)
        cid = f"b{seed}"
        start_at = self.now() + 1e9                         # a hora certa só depois de a volta começar
        duel = bt.Duel(cid, kind, sport, cfg, start_at, bt.LocalLink.me, "Tu", bots_, level)
        link = bt.LocalLink(self.now, duel)
        ch = bt.BotRun(duel, link, bots_, keyboard=mode == "teclado")
        ch.link = link
        ch.seed = seed
        if self.ride is not None:
            self.stop()
        try:
            self.start(place, mode, 0.5, sport, venue=venue, challenge=ch)
        except Exception:
            self._discard_ride()
            raise
        return self.state()

    def _discard_ride(self) -> None:
        """Desfaz uma volta que não chegou a começar (o desafio não se conseguiu montar)."""
        with self.lock:
            self.ride = self.courier = self.quests = self.crowd = None
            self.challenge = None
            self.seg_tracker = self.lap_tracker = None
            if self.manual_treadmill:
                self.bench.treadmill_action("off")
                self.manual_treadmill = False

    def _bots_prepare(self, ch: bt.BotRun) -> None:
        """O que cada um vai fazer: o circuito, a meta, a loja ou o serviço, e os caminhos dos bots."""
        ride, world, cfg, kind = self.ride, self.world, ch.config, ch.kind
        ch.quest = None
        rng = __import__("random").Random(ch.seed)
        if kind == "crit":
            circ = ride.circuit
            laps = int(cfg.get("laps") or 1)
            cfg["title"] = f"Crit · {circ.name} · {laps} volta{'s' if laps != 1 else ''}"
            for b in ch.bots:
                b.intensity, b.lap_m = bt.INTENSITY[kind], circ.lap_m
                b.legs = [bt.Leg(circ, laps * circ.lap_m)]
                b.pos = circ.at(0.0)
            return
        x, y, z, _ = ride.position()
        here = ride.nav.junction_ahead
        start = (x, y, z)
        route = self.courier._route
        g = world.g

        def track(a, b, first=None):
            r = route(a, b) if a != b else []
            if r is None:
                raise ValueError("não encontrei caminho para os bots: escolhe outro sítio")
            return bt.Track.route(world, r, first)

        def leg(tr, **kw):
            return bt.Leg(tr, max(1.0, tr.length), **kw)

        plans: list[list[bt.Leg]] = []
        if kind == "etapa":
            plans = [[leg(bt.Track.route(world, ch.course_seg.path, start))]]
        elif kind == "rota":
            seg = self.route_segments()[cfg["route"]]
            cfg["title"] = f"Na tua rota · {seg.name} · {seg.length / 1000:.1f} km".replace(".", ",")
            plans = [[leg(bt.Track.route(world, seg.path, start))]]
        elif kind == "sprint":
            fin = cfg.get("finish_place")
            if not fin or fin == "auto" or fin not in self.place_names(ch.sport):
                cands = [nm for nm in self.place_names(ch.sport) if nm != cfg["start"]["name"]
                         and 1200 <= math.dist(self._xy(nm, ch.sport), (x, y)) <= 4500]
                if not cands:
                    cands = [nm for nm in self.place_names(ch.sport) if nm != cfg["start"]["name"]]
                fin = rng.choice(sorted(cands))
            cfg["finish"] = self._point(fin, ch.sport)
            fj = dz.junction_at(world, cfg["finish"], ch.sport)
            cfg["title"] = f"Sprint · {cfg['start']['name']} → {fin}"
            plans = [[leg(track(here, fj, start))]]
        elif kind == "entrega":
            cfg.update(dz.pick_shop(world, self.courier, cfg["start"], f"bots:{ch.seed}"))
            sj = dz.junction_at(world, cfg["shop"], ch.sport)
            dj = dz.junction_at(world, cfg["drop"], ch.sport)
            cfg["title"] = f"Entrega · {cfg['shop']['name']}"
            plans = [[leg(track(here, sj, start), dwell_s=bt.DWELL["entrega"]),
                      leg(track(sj, dj), extra_kg=float(cfg.get("cargo_kg") or 0))]]
        else:
            q = self.quests.make(bt.QUEST_OF[kind], rng, x, y, here, tries=8)
            if q is None:
                raise ValueError(f"não encontrei um serviço de {bt.KINDS[kind].lower()} aqui: escolhe outro sítio")
            ch.quest = q
            cfg["title"] = f"{bt.KINDS[kind]} · {q.title}"
            if kind == "taxi":
                p, d_ = q.stops
                plans = [[leg(track(here, p.junction, start), dwell_s=bt.DWELL["taxi"]),
                          leg(track(p.junction, d_.junction), extra_kg=q.kg[1], mover="veiculo")]]
            elif kind == "recado":
                todo, cur, legs, first, got = list(range(len(q.stops) - 1)), here, [], start, set()
                while todo:
                    k = min(todo, key=lambda i: math.dist((g.junctions[cur].x, g.junctions[cur].y),
                                                          (q.stops[i].x, q.stops[i].y)))
                    carried = sum(abs(kg) for i, kg in enumerate(q.kg) if (kg > 0 and i in got) or (kg < 0 and i not in got))
                    legs.append(leg(track(cur, q.stops[k].junction, first), dwell_s=bt.DWELL["recado"], extra_kg=carried))
                    first, cur = None, q.stops[k].junction
                    got.add(k)
                    todo.remove(k)
                carried = sum(abs(kg) for i, kg in enumerate(q.kg) if kg > 0)
                legs.append(leg(track(cur, q.stops[-1].junction), extra_kg=carried))
                plans = [legs]
            elif kind == "ladrao":
                st = q.detail["start"]
                r0 = route(here, st.junction) or []
                ch.head_m = bt.Track.route(world, r0, start).length
                plans = [[leg(bt.Track.route(world, list(r0) + list(q.path), start))]]
            else:                                            # salvamento: até à pessoa na água
                plans = [[leg(track(here, q.stops[0].junction, start))]]
        for b in ch.bots:
            if kind != "etapa":                              # na Volta, o ritmo de cada um já vem do pelotão
                b.intensity = bt.race_intensity(cfg.get("minutes") or 30) if kind == "rota" else bt.INTENSITY[kind]
            b.legs = [bt.Leg(l.track, l.length, l.extra_kg, l.dwell_s, l.end,
                             bt.vehicle_mover(b, ch.sport) if l.mover == "veiculo" else None) for l in plans[0]]
            b.pos = b.legs[0].track.at(0.0)

    def _xy(self, place: str, sport: str) -> tuple[float, float]:
        j = self.world.g.junctions[self._junction(place, sport)]
        return j.x, j.y

    def _bots_tick(self, ch: bt.BotRun, ride, t: float, ev) -> None:
        duel, kind, qs = ch.duel, ch.kind, self.quests
        now_s = ch.link.server_now()
        duel.tick(now_s)
        ch.status = duel.status
        if duel.status not in ("a_decorrer", "terminado") or t < 0:
            return
        dt = min(1.0, t - ch.last_t) if ch.last_t is not None else 0.0
        ch.last_t = t
        q = ch.quest
        # o jogador, nos serviços
        if q is not None and not ch.quest_closed:
            if kind == "salvamento" and q.visited and not ch.saved:
                ch.saved = True
                ev("salvou")
            if q.state in ("done", "failed"):
                ch.quest_closed = True
                if ch.beaten:
                    pass
                elif q.state == "done" and kind in ("taxi", "recado"):
                    ch.rating = float(q.detail.get("rating") or 1.0)
                    ch.finish_t, ch.phase = t, "acabou"
                    ev("entregue", rating=ch.rating, stars=q.stars)
                elif q.state == "done" and kind == "ladrao":
                    ch.finish_t, ch.phase = t, "acabou"
                    ev("apanhou")
                elif q.state == "done":
                    ch.finish_t, ch.phase = t, "acabou"
                elif kind == "ladrao":
                    ch.gaps = {ch.me: float(q.gap_m or 0.0)}
                    ch.gaps.update({b.pid: ch.head_m + q.thief_s - b.progress for b in ch.bots})
                    ch.phase = "acabou"
                    ev("fugiu", gap_m=q.gap_m)
                elif kind == "salvamento" and not q.visited:
                    left = ride.route_left_m() if ride.destination == q.stops[0].junction else None
                    ch.gaps = {ch.me: float(left if left is not None else 1e4)}
                    ch.gaps.update({b.pid: (b.legs[0].length - b.s) if b.leg_i == 0 else 0.0 for b in ch.bots})
                    ch.phase = "acabou"
                    ev("bombeiros")
                else:
                    ch.phase = "fora"
                    ev("falhou")
        # os bots
        thief_at = ch.head_m + q.thief_s if (kind == "ladrao" and q is not None and q.state == "active") else None
        for b in ch.bots:
            if kind == "ladrao" and (thief_at is None or duel.status != "a_decorrer"):
                b.v = 0.0
                if b.done_t is None and duel.status == "terminado":
                    b.out = True
                continue
            if kind == "salvamento" and (ch.saved or duel.status != "a_decorrer"):
                b.v, b.out = 0.0, b.done_t is None
                continue
            for e in b.step(dt, t):
                if e == "volta" and kind == "crit":
                    laps = int(ch.config.get("laps") or 1)
                    if b.laps < laps:
                        duel.event(b.pid, {"type": "volta", "lap": b.laps, "t": t}, now_s)
                elif e == "fim_bot":
                    typ = {"crit": "fim", "sprint": "chegou", "rota": "chegou", "etapa": "chegou", "entrega": "entregue", "taxi": "entregue",
                           "recado": "entregue", "salvamento": "salvou"}.get(kind)
                    if typ is None:
                        continue
                    extra = {}
                    if typ == "entregue":
                        lo = {"facil": 3.9, "igual": 4.3, "dificil": 4.6}.get(duel.c["level"], 4.3)
                        b.rating = round(min(5.0, __import__("random").Random(f"{ch.seed}{b.pid}").uniform(lo, 5.15)), 2)
                        extra = {"rating": b.rating}
                    duel.event(b.pid, {"type": typ, "t": round(t, 2), **extra}, now_s)
            if thief_at is not None and b.progress >= thief_at - bt.CATCH_M and duel.status == "a_decorrer":
                b.done_t = t
                duel.event(b.pid, {"type": "apanhou", "t": round(t, 2)}, now_s)
        # quem vai à frente (só conta se ninguém acabar)
        prog = {b.pid: (b.progress / b.total if b.total else 0.0) for b in ch.bots}
        if kind == "crit":
            total = int(ch.config.get("laps") or 1) * ride.circuit.lap_m
            prog[ch.me] = ride.distance_m / total if total else 0.0
        else:
            ref = ch.bots[0].total if ch.bots else 1.0
            left = ride.route_left_m() if ride.destination is not None and not ride.arrived else 0.0
            prog[ch.me] = max(0.0, 1.0 - (left or 0.0) / ref) if ref else 0.0
        ch.prog = prog
        was = duel.status
        duel.resolve(now_s, prog, ch.gaps)
        ch.status = duel.status
        if was == "a_decorrer" and duel.status == "terminado":
            r = duel.c["result"]
            ch.result = r
            if r["winner"] != ch.me and q is not None and qs.active is q and kind in ("ladrao", "salvamento"):
                ch.beaten = True
                for m in qs.end(self.now(), ride, f"{r['winner_name']} chegou primeiro" if kind == "salvamento"
                                else f"{r['winner_name']} apanhou-o primeiro"):
                    ride.say(m)
                ch.phase = "acabou"
            text = bt.say_result(r, ch.me)
            if kind == "etapa":
                text = "" if r["winner"] == ch.me else \
                    f"🏁 {r['winner_name']} ganhou a etapa" + (": acaba-a, o teu tempo conta para a geral"
                                                               if ch.phase == "corrida" else "")
            elif kind in ("sprint", "rota") and r["winner"] != ch.me and ch.phase == "corrida":
                text += ": podes acabar a rota, o teu tempo fica guardado"
            if text:
                ride.say(text)
            self._bots_xp(ch, ride)
        if kind == "etapa":
            self._stage_tick(ch, ride, t)

    def _bots_xp(self, ch: bt.BotRun, ride) -> None:
        if ch.xp_done or not ch.result:
            return
        ch.xp_done = True
        xp = ch.result["xp"].get(ch.me, 0)
        got = self.bot_history.grant(xp, time.strftime("%Y-%m-%d", time.localtime(self.clock())))
        ch.xp_got = got
        if got > 0:
            sport = ch.sport
            before = self.level(sport)
            self.player.xp[sport] = self.player.xp.get(sport, 0.0) + got
            if self.courier is not None:
                self.courier.profile.xp[sport] = self.courier.profile.xp.get(sport, 0.0) + got
            self.player.save()
            ride.say(f"⚔ +{got:.0f} XP do desafio" + (" · subiste de nível!" if self.level(sport) > before else ""))
        elif xp > 0:
            ride.say("⚔ Já chegaste ao limite de XP de desafios de hoje (os mapas abrem-se a jogar)")
        self.bot_history.save()

    def _bots_close(self, ch: bt.BotRun, ride) -> None:
        """No fim da volta: se o desafio ainda decorria, decide-se já (desististe)."""
        duel = ch.duel
        if ch.kind == "etapa" and not getattr(ch, "stage_closed", False):
            ride.say("A etapa não contou (não chegaste à meta): podes repeti-la")
        if duel.status == "a_decorrer":
            duel.resolve(ch.link.server_now(), ch.prog or {}, ch.gaps)
            ch.status = duel.status
            ch.result = duel.c["result"]
            self._bots_xp(ch, ride)
        elif duel.status == "agendado":
            duel.c["status"], ch.status = "cancelado", "cancelado"
            duel.c["result"] = {"reason": "saíste antes da partida"}

    def _bot_npcs(self, px: float, py: float) -> list[dict]:
        ch = self.challenge
        if not isinstance(ch, bt.BotRun):
            return []
        out = []
        for b in ch.bots:
            x, y, z, h = b.pos
            d = math.dist((x, y), (px, py))
            if d > 800:
                continue
            k = ch.sport
            out.append({"id": b.pid, "k": k, "n": b.name, "c": b.color, "x": round(x, 1), "y": round(y, 1),
                        "z": round(z, 2), "h": round(h), "v": round(b.v * 3.6, 1),
                        "w": None, "hr": None, "cad": dz.CAD[k] if b.v > 0.5 else 0, "d": round(d), "wave": False,
                        "street": "", "bot": True,
                        **({"j": j, "c": tour_mod.JERSEY_COLORS[j]} if (j := getattr(ch, "jerseys", {}).get(b.pid)) else {}),
                        "wkg": round(b.mover.ftp_w * b.factor / b.mover.weight_kg, 1) if hasattr(b.mover, "ftp_w") else None})
        return out

    def bots_history(self) -> dict:
        return {"items": self.bot_history.items[::-1][:100], "stats": self.bot_history.stats()}

    # ------------------------------------------------------------ a Volta a Lisboa (prova por etapas contra bots)
    def _today(self):
        from datetime import date
        return date.fromtimestamp(self.wall())

    def _tour_stages(self, sport: str, kinds: tuple, seed: int) -> list[dict]:
        """Os percursos das etapas: entre os sítios de partida de Lisboa (o mapa todo, como nos desafios)."""
        from ..world.access import Access
        g = self.world.g
        acc = Access.everything(sport)
        rng = random.Random(f"volta-etapas:{seed}")
        js: dict[int, str] = {}
        for nm in self.place_names(sport):
            js.setdefault(self._junction(nm, sport), nm)
        places = list(js.items())
        rng.shuffle(places)
        v = {"bike": 8.5, "run": 3.6, "row": 3.4}[sport]
        cache: dict = {}

        def path(a, b):
            if (a, b) not in cache:
                cache[(a, b)] = routes_mod._shortest(g, a, b, sport, acc)
            return cache[(a, b)]

        def crow(a, b):
            ja, jb = g.junctions[a], g.junctions[b]
            return math.hypot(ja.x - jb.x, ja.y - jb.y)

        def info(p_):
            length = sum(g.edges[e].length for e, _ in p_)
            ascent = sum(g.edges[e].ascent(f) for e, f in p_)
            return length, ascent, self.route_minutes(p_, sport, 0.9)

        climbs = [c for c in self.segments.values() if c.sport == sport and c.kind == "subida"]
        used: set = set()
        out = []
        for i, kind in enumerate(kinds):
            target = tour_mod.TARGET_MIN[kind]
            L = v * target * 60
            cands = []
            if kind == "montanha" and climbs:
                for c in climbs:
                    for ja, na in places:
                        if ja == c.start or ("m", na, c.id) in used:
                            continue
                        d = crow(ja, c.start)
                        cands.append((abs(d - 0.6 * max(L - c.length, 500)), ja, na, c))
            else:
                for ja, na in places:
                    for jb, nb in places:
                        if ja == jb or (na, nb) in used or (nb, na) in used:
                            continue
                        cands.append((abs(crow(ja, jb) - 0.65 * L), ja, na, (jb, nb)))
            cands.sort(key=lambda c: c[0])
            best = None
            for _, ja, na, what in cands[:14]:
                if kind == "montanha" and not isinstance(what, tuple):
                    head = path(ja, what.start)
                    if head is None:
                        continue
                    p_ = list(head) + list(what.path)
                    fin, key = f"{what.name} (chegada em alto)", ("m", na, what.id)
                else:
                    jb, nb = what
                    p_ = path(ja, jb)
                    if not p_:
                        continue
                    fin, key = nb, (na, nb)
                length, ascent, minutes = info(p_)
                hill = ascent / max(length, 1) * 100
                score = abs(minutes - target) / target + (0.6 * hill if kind in ("cri", "plana", "fundo") else
                                                           -0.4 * min(1.0, ascent / 150))
                if best is None or score < best[0]:
                    best = (score, p_, na, fin, key, length, ascent, minutes)
            if best is None:
                raise ValueError("não consegui traçar as etapas da Volta neste mapa")
            _, p_, na, fin, key, length, ascent, minutes = best
            used.add(key)
            kn, icon = tour_mod.KINDS[kind]
            pts = [] if kind == "cri" else terrain_mod.points(g, p_, sport)
            out.append({"n": i + 1, "kind": kind, "kind_name": kn, "icon": icon, "name": f"{na} → {fin}",
                        "start_name": na, "finish_name": fin, "path": [[int(e), bool(f)] for e, f in p_],
                        "length_m": round(length), "ascent_m": round(ascent), "minutes": round(minutes, 1),
                        "points": pts})
        return out

    def tour_create(self, d: dict) -> dict:
        sport = d.get("sport") if d.get("sport") in SPORTS else self.sport
        if not self.ready:
            raise ValueError("o mapa ainda está a carregar")
        n = int(d.get("stages") or 4)
        if n not in (3, 4, 5):
            raise ValueError("uma Volta tem 3, 4 ou 5 etapas")
        level = d.get("level") if d.get("level") in bt.LEVELS else "igual"
        rhythm = d.get("rhythm") if d.get("rhythm") in tour_mod.RHYTHMS else "diaria"
        if self.tours.get(sport):
            raise ValueError("já há uma Volta a decorrer neste desporto: acaba-a ou abandona-a primeiro")
        seed = int(d.get("seed") or int(self.wall() * 1000) % 10 ** 9)
        stages = self._tour_stages(sport, tour_mod.STAGE_PLAN[sport][n], seed)
        riders = tour_mod.make_riders(sport, self.athlete(), level, seed)
        self.tours.create(sport, stages, riders, level, rhythm, self._today(), seed)
        self.bench.log(f"jogo: Volta a Lisboa de {SPORT_NAMES[sport].lower()} criada ({n} etapas)")
        return self.tour_view(sport)

    def tour_abandon(self, d: dict) -> dict:
        sport = d.get("sport") if d.get("sport") in SPORTS else self.sport
        if isinstance(self.challenge, bt.BotRun) and self.challenge.kind == "etapa" and self.challenge.sport == sport:
            raise ValueError("estás a meio de uma etapa: termina a volta primeiro")
        self.tours.abandon(sport)
        return self.tour_view(sport)

    def tour_view(self, sport: str | None = None, today=None) -> dict:
        sport = sport if sport in SPORTS else self.sport
        today = today or self._today()
        t = self.tours.get(sport)
        out = {"sport": sport, "tour": None, "history": [h for h in self.tours.history if h["sport"] == sport][::-1][:10],
               "options": {"stages": [3, 4, 5], "levels": [{"id": k, "name": v[0]} for k, v in bt.LEVELS.items()],
                           "rhythms": [{"id": k, "name": v[0]} for k, v in tour_mod.RHYTHMS.items()],
                           "plan": {n: [tour_mod.KINDS[k][0] for k in ks] for n, ks in tour_mod.STAGE_PLAN[sport].items()}},
               "jerseys": {k: {"icon": v[0], "name": v[1]} for k, v in tour_mod.JERSEYS.items()}}
        if t is None:
            return out
        nxt, why, when = tour_mod.Tours.next_stage(t, today)
        dates = tour_mod.Tours.dates(t, today)
        st = tour_mod.Tours.standings(t)
        names = {r["pid"]: r["name"] for r in t["riders"]}
        stages = []
        for i, sg in enumerate(t["stages"]):
            res = sg.get("result")
            me = next((r for r in res["rows"] if r["pid"] == tour_mod.ME), None) if res else None
            stages.append({k: sg[k] for k in ("n", "kind", "kind_name", "icon", "name", "length_m", "ascent_m", "minutes")}
                          | {"points": [{k: p[k] for k in ("key", "kind", "name", "cat", "end", "length", "grade", "gain")}
                                        for p in sg["points"]],
                             "date": sg.get("done_date") or dates.get(i), "done": bool(res),
                             "winner": res["winner"] if res else None, "you": me,
                             "rows": res["rows"] if res else None, "next": i == nxt})
        riders = [{"pid": r["pid"], "name": r["name"], "color": r["color"], "profile": tour_mod.PROFILES[r["profile"]]["name"]}
                  for r in t["riders"]]
        out["tour"] = {"id": t["id"], "name": t["name"], "level": t["level"],
                       "level_name": bt.LEVELS[t["level"]][0], "rhythm": tour_mod.RHYTHMS[t["rhythm"]][0],
                       "stages": stages, "standings": st, "riders": riders, "status": t["status"],
                       "next": None if nxt is None else {"i": nxt, "n": nxt + 1, "available": why is None, "why": why,
                                                         "date": when.isoformat() if when else None},
                       "leaders": {k: names.get(v, "Tu" if v == tour_mod.ME else None)
                                   for k, v in tour_mod.Tours.leaders(t).items()}}
        return out

    def tour_stage_start(self, d: dict) -> dict:
        """Começa a próxima etapa: os 7 do pelotão na linha de partida, 10 s de contagem."""
        sport = d.get("sport") if d.get("sport") in SPORTS else self.sport
        t = self.tours.get(sport)
        if t is None:
            raise ValueError("não há Volta a decorrer neste desporto: cria uma primeiro")
        if not self.ready:
            raise ValueError("o mapa ainda está a carregar")
        i, why, _ = tour_mod.Tours.next_stage(t, self._today())
        if i is None:
            raise ValueError("a Volta já acabou")
        if why:
            raise ValueError(f"a etapa {i + 1} é {why}: uma etapa por dia ({tour_mod.RHYTHMS[t['rhythm']][0].lower()})")
        sg = t["stages"][i]
        path = [(int(e), bool(f)) for e, f in sg["path"]]
        if not routes_mod.valid_path(self.world.g, path, sport):
            raise ValueError("o mapa mudou e esta etapa já não encaixa: abandona a Volta e cria outra")
        seg = routes_mod.as_segment(self.world, f"etapa-{t['id']}-{i + 1}", sg["name"], sport, path)
        mode = self.mode if self.ride is not None or d.get("mode") not in ("aparelhos", "teclado") else d["mode"]
        minutes = float(sg.get("minutes") or self.route_minutes(path, sport, 0.9))
        g = self.world.g
        sj = g.junctions[seg.start]
        cfg = {"title": f"{sg['icon']} Etapa {i + 1} · {sg['kind_name']} · {sg['name']} · {seg.length / 1000:.1f} km".replace(".", ","),
               "route_name": sg["name"], "start": dz.point(self.world, sg["start_name"], *g.projection.to_latlon(sj.x, sj.y)),
               "minutes": round(minutes, 1), "max_s": max(bt.MAX_S, 3.0 * minutes * 60.0), "tour": sport, "stage": i}
        bots_ = tour_mod.stage_bots(t, i + 1, sg["kind"], minutes, sg["points"], seg.length)
        seed = int(d.get("seed") or int(self.clock() * 1000) % 10 ** 9)
        cid = f"v{seed}"
        duel = bt.Duel(cid, "etapa", sport, cfg, self.now() + 1e9, bt.LocalLink.me, "Tu", bots_, t["level"])
        link = bt.LocalLink(self.now, duel)
        ch = bt.BotRun(duel, link, bots_, keyboard=mode == "teclado")
        ch.link, ch.seed = link, seed
        ch.course_seg = seg
        ch.stage_live = tour_mod.StageLive(sg["points"], seg.length)
        ch.stage_closed = False
        ch.jerseys = tour_mod.wearing(t)
        ch.gc_before = {r["pid"]: r["t"] for r in tour_mod.Tours.standings(t)["geral"]}
        ch.names = {r["pid"]: r["name"] for r in t["riders"]} | {tour_mod.ME: "Tu"}
        if self.ride is not None:
            self.stop()
        self.stage_podium = None
        try:
            self.start(None, mode, 0.5, sport, challenge=ch, course=seg)
        except Exception:
            self._discard_ride()
            raise
        bad = [b.name for b in bots_ if tour_mod.day_form(t["id"], i + 1, b.pid)[1] == "dia mau"]
        good = [b.name for b in bots_ if tour_mod.day_form(t["id"], i + 1, b.pid)[1] == "dia bom"]
        lead = tour_mod.Tours.leaders(t)
        names = {r["pid"]: r["name"] for r in t["riders"]}
        bits = []
        if lead["geral"]:
            bits.append(f"🟡 {'vestes tu a amarela' if lead['geral'] == tour_mod.ME else names[lead['geral']] + ' de amarela'}")
        if sg["points"]:
            pm = sum(1 for p in sg["points"] if p["kind"] == "pm")
            mv = sum(1 for p in sg["points"] if p["kind"] == "mv")
            bits.append(" e ".join(x for x in (f"{pm} prémio{'s' if pm != 1 else ''} de montanha" if pm else "",
                                               f"{mv} meta{'s' if mv != 1 else ''} volante{'s' if mv != 1 else ''}" if mv else "") if x))
        if good:
            bits.append(f"{', '.join(good)} {'parece' if len(good) == 1 else 'parecem'} num dia bom")
        if bad:
            bits.append(f"{', '.join(bad)} não {'está' if len(bad) == 1 else 'estão'} nos melhores dias")
        if bits:
            self.ride.say("🏆 " + t["name"] + ": " + " · ".join(bits))
        return self.state()

    def _stage_tick(self, ch: bt.BotRun, ride, t: float) -> None:
        live = ch.stage_live
        for b in ch.bots:
            for p, k in live.update(b.pid, b.progress, b.done_t if b.done_t is not None else t):
                if k == 1 and ch.phase == "corrida":
                    ride.say(f"{p['name'].split(' (')[0]}: 🤖 {b.name} passou em 1.º")
        news = (ch.bots[0].shared or {}).get("news") if ch.bots else None
        while news:
            pid, what = news.pop(0)
            if ch.phase == "corrida":
                ride.say(f"🤖 {ch.names.get(pid, pid)} {what}")
        if ride.course is not None and ride.course_id == ch.course_seg.id and ch.phase == "corrida":
            cv = ride.course_view()
            if ch.bots and ch.bots[0].shared is not None:
                ch.bots[0].shared["player"] = cv["done_m"] if cv["started"] else None
            if cv["started"]:
                for p, k in live.update(ch.me, cv["done_m"], t):
                    got = p["points"][k - 1] if k <= len(p["points"]) else 0
                    ride.say(f"{p['name'].split(' (')[0]}: passaste em {k}.º" + (f" (+{got} pts)" if got else ""))
        if ch.finish_t is not None and not ch.stage_closed:
            self._stage_close(ch, ride)

    def _stage_close(self, ch: bt.BotRun, ride) -> None:
        """Chegaste à meta: os bots que faltam acabam (depressa), conta-se a etapa e as classificações."""
        ch.stage_closed = True
        sport, i = ch.config["tour"], ch.config["stage"]
        t = self.tours.get(sport)
        if t is None:
            return
        live, duel = ch.stage_live, ch.duel
        limit = float(ch.config.get("max_s") or bt.MAX_S)
        now_s = ch.link.server_now()
        for b in ch.bots:
            tt = ch.last_t or 0.0
            while b.done_t is None and not b.out and tt < limit:
                tt += 1.0
                b.step(1.0, tt)
                live.update(b.pid, b.progress, tt)
            if b.done_t is not None and not any(x["pid"] == b.pid and x["type"] == "chegou" for x in duel.c["events"]):
                duel.event(b.pid, {"type": "chegou", "t": round(b.done_t, 2)}, now_s)
        times = {tour_mod.ME: ch.finish_t, **{b.pid: b.done_t for b in ch.bots}}
        before = tour_mod.Tours.leaders(t)
        res = self.tours.finish_stage(sport, i, times, live.awards(), self._today())
        me = next(r for r in res["rows"] if r["pid"] == tour_mod.ME)
        st = tour_mod.Tours.standings(t)
        gme = next((r for r in st["geral"] if r["you"]), None)
        msg = (f"🏁 Etapa {i + 1}: " + ("ganhaste!" if me["place"] == 1 else f"{me['place']}.º a {tour_mod.fmt_gap(me['gap'])}")
               + (f" · geral: {'lideras' if gme['place'] == 1 else str(gme['place']) + '.º a ' + tour_mod.fmt_gap(gme['gap'])}"
                  if gme else ""))
        ride.say(msg)
        after = tour_mod.Tours.leaders(t)
        for k, (icon, name) in tour_mod.JERSEYS.items():
            if after[k] == tour_mod.ME and before[k] != tour_mod.ME:
                ride.say(f"{icon} Vestes a {name}!")
            elif before[k] == tour_mod.ME and after[k] != tour_mod.ME:
                nm = next((r["name"] for r in t["riders"] if r["pid"] == after[k]), "outro")
                ride.say(f"{icon} Perdeste a {name} para 🤖 {nm}")
        self.stage_podium = self._podium(t, i, res, st)
        done = self.tours.close_if_done(sport)
        if done is not None:
            win = st["geral"][0]["you"] if st["geral"] else False
            xp = tour_mod.TOUR_XP + (tour_mod.GC_WIN_XP if win else 0)
            self.player.xp[sport] = self.player.xp.get(sport, 0.0) + xp
            if self.courier is not None:
                self.courier.profile.xp[sport] = self.courier.profile.xp.get(sport, 0.0) + xp
            self.player.save()
            jerseys = [tour_mod.JERSEYS[k][0] for k in ("geral", "montanha", "pontos") if st[k] and st[k][0]["you"]]
            ride.say(f"🏆 Fim da {t['name']}: " + ("ganhaste a geral!" if win else
                     f"acabaste em {gme['place']}.º da geral (ganhou 🤖 {st['geral'][0]['name']})" if gme else "acabaste")
                     + (" " + "".join(jerseys) if jerseys else "") + f" · +{xp} XP")
        else:
            nxt, why, _ = tour_mod.Tours.next_stage(t, self._today())
            if nxt is not None:
                ride.say(f"A etapa {nxt + 1} ({t['stages'][nxt]['kind_name'].lower()}) é {why or 'hoje'}")

    @staticmethod
    def _podium(t: dict, i: int, res: dict, st: dict) -> dict:
        """O pódio do fim da etapa: os 3 primeiros (e tu), a geral e quem veste cada camisola."""
        def top(rows):
            return rows[:3] + [r for r in rows[3:] if r["pid"] == tour_mod.ME]
        worn = tour_mod.wearing(t)
        names = {r["pid"]: r["name"] for r in t["riders"]} | {tour_mod.ME: "Tu"}
        sg = t["stages"][i]
        return {"id": f"{t['id']}-{i + 1}", "tour": t["name"], "sport": t["sport"], "stage": i + 1,
                "title": f"{sg['icon']} Etapa {i + 1} · {sg['kind_name']} · {sg['name']}",
                "final": all(s.get("result") for s in t["stages"]),
                "rows": [{k: r[k] for k in ("pid", "name", "place", "t", "gap")} for r in top(res["rows"])],
                "gc": [{k: r[k] for k in ("pid", "name", "place", "t", "gap")} for r in top(st["geral"])],
                "jerseys": [{"key": k, "icon": tour_mod.JERSEYS[k][0], "what": tour_mod.JERSEYS[k][1],
                             "name": names.get(pid, pid), "you": pid == tour_mod.ME}
                            for k in ("geral", "montanha", "pontos") for pid, key in worn.items() if key == k]}

    def _tour_live(self) -> dict | None:
        """A etapa em direto (painel) e a camisola que levas vestida."""
        ch = self.challenge
        if not isinstance(ch, bt.BotRun) or ch.kind != "etapa" or self.ride is None:
            return None
        live = None
        if ch.phase == "corrida" and not ch.stage_closed:
            live = ch.stage_live.situation(tour_mod.ME, ch.names, ch.gc_before)
        for r in (live or {}).get("order", []):
            r["j"] = ch.jerseys.get(r["pid"])
        worn = ch.jerseys.get(tour_mod.ME)
        return {"jersey": worn, "color": tour_mod.JERSEY_COLORS.get(worn), "live": live}

    # ------------------------------------------------------------ online: a ligação
    def start_online(self) -> None:
        """No arranque do jogo: o fio que fala com o servidor a cada segundo (se já te ligaste)."""
        self._online_auto = True
        if self.online.connected:
            self.online.start(self.online_step)

    def _presence(self) -> dict:
        with self.lock:
            ride, ch = self.ride, self.challenge
            d = {"sport": ride.sport if ride else self.sport, "city": "lisboa", "x": None, "y": None, "z": None,
                 "heading": None, "v": None, "progress": None, "busy": None}
            try:
                d["level"] = self.level(d["sport"])
            except Exception:
                d["level"] = None
            if ride is not None and (not isinstance(ride, VenueRide) or ch is not None):
                x, y, z, h = ride.position()
                d.update(x=round(x, 1), y=round(y, 1), z=round(z, 1), heading=round(h, 1), v=round(ride.v, 2))
                if ch is not None:
                    d["progress"] = ch.progress(ride, x, y)
            if ch is not None and ch.phase != "acabou":
                d["busy"] = "desafio"
            elif self.courier is not None and (self.courier.board.active() or (self.quests and self.quests.active)):
                d["busy"] = "missão"
            elif self.training is not None and not self.training.get("finished"):
                d["busy"] = "treino"
            elif isinstance(ride, VenueRide):
                d["busy"] = "recinto"
            elif ride is None:
                d["busy"] = "fora do mundo"
            return d

    def online_step(self) -> None:
        """Uma pergunta ao servidor (o fio de fundo chama isto a cada segundo)."""
        cl = self.online
        if not cl.connected:
            return
        cl.sync(self._presence())
        with self.lock:
            ride, ch = self.ride, self.challenge
            for c, xp in cl.xp_to_apply():
                if xp > 0:
                    sport = c["sport"]
                    before = self.level(sport)
                    self.player.xp[sport] = self.player.xp.get(sport, 0.0) + xp
                    if self.courier is not None:                      # a volta guarda o perfil no fim: soma lá também
                        self.courier.profile.xp[sport] = self.courier.profile.xp.get(sport, 0.0) + xp
                    self.player.save()
                    if ride is not None:
                        ride.say(f"⚔ +{xp} XP do desafio" + (" · subiste de nível!" if self.level(sport) > before else ""))
            if ch is not None and ch.link is cl:
                c = cl.challenges.get(ch.cid) or cl.history["challenges"].get(ch.cid)
                if c is not None:
                    ch.c, ch.status = c, c["status"]
                    if c["status"] == "cancelado" and ride is not None:
                        for m in ch.say_once("cancelado", f"⚔ O desafio foi cancelado: {(c.get('result') or {}).get('reason', '')}. "
                                                          "Continuas numa volta livre"):
                            ride.say(m)
                        if ch.phase == "espera":
                            ch.phase = "fora"
                    elif c["status"] == "terminado" and ride is not None:
                        ch.result = c["result"]
                        r = c["result"]
                        place = next((x["place"] for x in r["ranking"] if x["pid"] == cl.me), None)
                        if r["winner"] == cl.me:
                            text = f"🏆 Ganhaste o desafio! ({r['reason']})"
                        else:
                            text = f"⚔ {r['winner_name']} ganhou ({r['reason']})" + (f" · ficaste em {place}.º" if place else "")
                            if ch.kind == "sprint" and ch.phase == "corrida":
                                text += ": podes acabar a rota, o teu tempo fica guardado"
                        for m in ch.say_once("fim", text):
                            ride.say(m)
                    elif ch.kind == "entrega" and c.get("holder") and c["holder"] != cl.me and ride is not None \
                            and ch.phase == "loja":
                        for m in ch.say_once("holder", f"📦 {c['holder_name']} chegou primeiro à loja e ficou com o pedido"):
                            ride.say(m)
            notes = cl.drain_notes()
            if ride is not None:
                for n in notes[-3:]:
                    ride.say(n)

    def _online_npcs(self, px: float, py: float) -> list[dict]:
        """Os outros atletas (reais) à volta, para desenhar no mundo: no desafio, os adversários."""
        cl, ch = self.online, self.challenge
        if not cl.connected:
            return []
        if ch is not None and cl.live and cl.live.get("id") == ch.cid:
            riders = cl.live["riders"]
        elif isinstance(self.ride, VenueRide):
            return []
        else:
            riders = cl.nearby
        out = []
        for r in riders:
            if r.get("x") is None or not r.get("online", True):
                continue
            d = math.dist((r["x"], r["y"]), (px, py))
            if d > 600:
                continue
            k = r.get("sport") if r.get("sport") in SPORTS else self.sport
            v = float(r.get("v") or 0.0)
            out.append({"id": "on-" + r["id"], "k": k, "n": r["name"], "c": "#ffcc33", "x": r["x"], "y": r["y"],
                        "z": r.get("z") or 0.0, "h": round(r.get("heading") or 0.0), "v": round(v * 3.6, 1),
                        "w": None, "hr": None, "cad": dz.CAD[k] if v > 0.5 else 0, "d": round(d), "wave": False,
                        "street": "", "online": True})
        return out

    def online_view(self) -> dict:
        cl = self.online
        v = cl.view()
        now_s = cl.server_now()
        with cl.lock:
            nearby = [{k: b.get(k) for k in ("id", "name", "sport", "level", "d_m", "open_challenges", "open_chat",
                                             "busy", "same_sport")} for b in cl.nearby]
            chs = list(cl.challenges.values())
        upcoming = sorted((c for c in chs if c.get("me") == "aceite" and c["status"] in ("agendado", "a_decorrer")),
                          key=lambda c: c["start_at"])
        nxt = next((c for c in upcoming if c["start_at"] - now_s <= dz.ENTER_BEFORE_S), None)
        in_it = self.challenge is not None and nxt is not None and self.challenge.cid == nxt["id"] and self.ride is not None
        v.update(nearby=nearby, unread=sum(cl.unread().values()),
                 invites=sum(1 for c in chs if c.get("me") == "convidado" and c["status"] == "agendado"),
                 sport=self.ride.sport if self.ride else self.sport,
                 next={"id": nxt["id"], "kind_name": nxt["kind_name"], "starts_in": round(nxt["start_at"] - now_s),
                       "status": nxt["status"], "with": [p["name"] for p in nxt["people"] if p["id"] != cl.me
                                                         and p["status"] == "aceite"][:4]}
                 if nxt is not None and not in_it else None,
                 challenge=self.challenge.view(self.challenge.link.server_now()) if self.challenge is not None else None)
        return v

    def online_connect(self, d: dict) -> dict:
        res = self.online.connect(d.get("server", ""), d.get("name", ""))
        if self._online_auto:
            self.online.start(self.online_step)
        return res

    def online_disconnect(self) -> None:
        self.online.disconnect()

    def online_open(self, d: dict) -> dict:
        return self.online.set_open(d.get("open_challenges"), d.get("open_chat"))

    def online_conversation(self, other: str) -> dict:
        return {"messages": self.online.conversation(other), "me": self.online.me}

    def online_conversations(self) -> list[dict]:
        return self.online.conversations()

    # ------------------------------------------------------------ online: marcar desafios
    def online_new_options(self, sport: str | None = None) -> dict:
        """O que se pode escolher num desafio novo desta modalidade (o mapa todo: abre-se no desafio)."""
        sport = sport if sport in SPORTS else (self.ride.sport if self.ride else self.sport)
        venues = [{"id": v.id, "name": v.name, "kind_name": metro.VENUE_KINDS[v.kind], "lap_m": v.lap_m}
                  for v in metro.VENUES if v.sport == sport]
        crits = [c for c in self.crits.items if c.get("sport", "bike") == sport]
        here = self.ride is not None and not isinstance(self.ride, VenueRide) and self.ride.sport == sport
        return {"sport": sport, "venues": venues, "crits": crits, "places": list(self.place_names(sport)),
                "here": here, "custom_crits": sport in ("bike", "run"), "kinds": dz.KIND_NAMES,
                "min_wait_s": 120, "server_offset": self.online.offset}

    def _point(self, name: str, sport: str) -> dict:
        g = self.world.g
        if name == "aqui":
            if self.ride is None or isinstance(self.ride, VenueRide):
                raise ValueError("«aqui» só quando estás no mundo")
            x, y, _, _ = self.ride.position()
            lat, lon = g.projection.to_latlon(x, y)
            label = self.ride._street or "aqui"
            return dz.point(self.world, f"{label}", lat, lon)
        if name not in self.place_names(sport):
            raise ValueError(f"sítio desconhecido: {name}")
        lat, lon = self.place_names(sport)[name]
        return dz.point(self.world, name, lat, lon)

    def online_create(self, d: dict) -> dict:
        """Marca um desafio: completa a configuração (pontos, recinto, loja) e manda-o ao servidor."""
        if not self.ready:
            raise ValueError("o mapa ainda está a carregar")
        kind, sport = d.get("kind"), d.get("sport") or (self.ride.sport if self.ride else self.sport)
        if sport not in SPORTS:
            raise ValueError("modalidade desconhecida")
        cfg: dict = {}
        if kind == "crit":
            cfg["laps"] = int(d.get("laps") or 0)
            if d.get("crit"):
                crit = self.crits.get(d["crit"])
                if crit is None:
                    raise ValueError("crit desconhecido")
                cfg["circuit"] = {k: crit[k] for k in ("id", "name", "lat", "lon", "lap_m")}
                cfg["venue_name"] = crit["name"]
            else:
                v = metro.VENUE.get(d.get("venue") or "")
                if v is None or v.sport != sport:
                    raise ValueError("escolhe o recinto (ou um crit teu)")
                cfg["venue"], cfg["venue_name"] = v.id, v.name
        elif kind == "sprint":
            cfg["start"], cfg["finish"] = self._point(d.get("start", ""), sport), self._point(d.get("finish", ""), sport)
            if cfg["start"]["name"] == cfg["finish"]["name"]:
                raise ValueError("a partida e a meta são o mesmo sítio")
        elif kind == "entrega":
            from ..world.access import Access
            cfg["start"] = self._point(d.get("start", ""), sport)
            courier = Courier(self.world, self.player.profile(self.athlete()), access=Access.everything(sport),
                              sport=sport, landmarks=self._landmarks())
            cfg.update(dz.pick_shop(self.world, courier, cfg["start"], f"{self.online.me}:{time.time()}"))
        else:
            raise ValueError("tipo de desafio desconhecido")
        start_at = d.get("start_at")
        if start_at is None:
            start_at = self.online.server_now() + 60.0 * float(d.get("in_min") or 2)
        else:
            start_at = float(start_at) + self.online.offset          # a hora do computador → a do servidor
        spec = {"kind": kind, "mode": d.get("mode", "1v1"), "sport": sport, "when": d.get("when", "agora"),
                "start_at": start_at, "invite": list(d.get("invite") or []), "open": bool(d.get("open")),
                "title": d.get("title", ""), "city": "lisboa", "config": cfg}
        return self.online.create(spec)

    def crit_save(self, d: dict) -> dict:
        """Guarda um crit teu (um sítio + o comprimento da volta): o circuito faz-se em ruas reais."""
        if not self.ready:
            raise ValueError("o mapa ainda está a carregar")
        sport = d.get("sport") or self.sport
        if sport not in ("bike", "run"):
            raise ValueError("os crits são de bicicleta ou a correr")
        lap = float(d.get("lap_m") or 0)
        if not dz.LAP_M[0] <= lap <= dz.LAP_M[1]:
            raise ValueError("a volta tem entre 500 m e 6 km")
        p = self._point(d.get("place", ""), sport)
        name = " ".join(str(d.get("name") or "").split())[:40] or f"Crit de {p['name']}"
        spec = {"id": dz.crit_id(p["lat"], p["lon"], lap), "name": name, "lat": p["lat"], "lon": p["lon"],
                "lap_m": lap, "sport": sport, "place": p["name"]}
        circ = dz.build_crit(self.world, spec)
        self._circuits[spec["id"]] = circ
        spec["real_m"] = round(circ.lap_m)
        spec["streets"] = circ.streets[:6]
        return self.crits.add(spec)

    # ------------------------------------------------------------ ciclo
    def _ensure_loop(self) -> None:
        if self._closed or (self._thread and self._thread.is_alive()):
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
        """O primeiro rolo controlável ligado (Bluetooth ou ANT+)."""
        for l in list(self.bench.links.values()):
            if l.device and l.device.controllable and "trainer" in l.kinds:
                return l.address
        for d in list(self.bench.ant_devices.values()):
            if d.controllable:
                return d.id
        return None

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
            ride.extra_kg = (self.courier.carried_kg + self.quests.extra_kg) if self.courier else 0.0
            ch = self.challenge
            if isinstance(ch, bt.BotRun) and not ch.armed:          # contra bots: a contagem começa agora
                ch.arm(now)
            if ch is not None and ch.frozen(ch.link.server_now()):       # à espera da partida do desafio
                ride.v = 0.0
                for msg in ch.countdown(ch.link.server_now()):
                    ride.say(msg)
                return
            if self.race is not None and self.race.frozen():           # contagem da partida: ninguém anda
                self.race.tick(dt, 0.0, 0.0)
                if not self.race.frozen():
                    ride.v = racing.LAUNCH_MPS
                for msg in self.race.drain():
                    ride.say(msg)
                return
            self._set_draft(ride)
            if ride.sport == "run":
                if self.manual_treadmill and self.bench.treadmill_on:
                    self.bench.hub.feed(MANUAL_TREADMILL.id, self.bench.treadmill.reading(self.bench.clock()))
                live = self.bench.hub.live("run")
                incline = self.bench.treadmill.incline_pct if self.manual_treadmill else None
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, speed_mps=live.speed_mps, incline_pct=incline)
            elif self.mode == "teclado":
                live = self.bench.hub.live(ride.sport)
                # sem sensores: a cadência sai da velocidade e da mudança (ou do esforço, no remo)
                if ride.sport == "bike":
                    cad, watts = physics.pedalling(ride.v, self.virtual_w, ride.nav.grade(), 0.6 if ride.vehicle else 1.0)
                else:
                    watts = self.virtual_w
                    cad = min(36.0, 17.0 + 10.0 * watts / ride.row_ftp_w) if watts > 0 else 0.0
                ride.step(dt, watts, cad and round(cad), live.hr_bpm)
            elif ride.sport == "row":
                live = self.bench.hub.live("row")
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, speed_mps=live.speed_mps,
                          stroke_count=live.stroke_count)
            else:
                live = self.bench.hub.live("bike")
                ride.step(dt, live.power_w, live.cadence, live.hr_bpm, live.pedals)
            if self.race is not None:
                self.race.tick(dt, ride.distance_m, ride.v)
                for msg in self.race.drain():
                    ride.say(msg)
            if self.group is not None:
                self._tick_group(dt, ride)
            if self.seg_tracker is not None:
                for msg in self.seg_tracker.tick(ride):
                    ride.say(msg)
                for msg in self._tick_points(ride):
                    ride.say(msg)
                for msg in self._climb_tick(ride):
                    ride.say(msg)
            elif self.lap_tracker is not None:
                for msg in self.lap_tracker.tick(ride):
                    ride.say(msg)
            if self.brick and self.brick.get("t2_start") is not None and self.brick.get("t2_s") is None and ride.v > 0.5:
                self.brick["t2_s"] = round(now - self.brick["t2_start"], 1)
                ride.say(f"Transição: {int(self.brick['t2_s'] // 60)}:{int(self.brick['t2_s'] % 60):02d}")
            grade = ride.trainer_command()
            if self._erg_on() and ride.sport == "bike":
                grade = None                                 # ERG ligado: o rolo segura os watts, não o declive
            if self.diag.active:
                if grade is not None and self.mode == "aparelhos":
                    self._diag_grade = grade
                self._diag_acc += dt
                if self._diag_acc >= 1.0:
                    self._diag_acc = 0.0
                    self.diag.sample(self._diag_row(ride, live))
            if self._training_live():
                self._train_acc += dt
                if self._train_acc >= 1.0:
                    self._train_acc = 0.0
                    self._terrain_sync(ride)
                    if self.desk.step(now):
                        self._finish_training()
                        ride.course_repeat = False
                        ride.say(f"Treino terminado: {self.training['name']} · "
                                 f"{self.training.get('compliance') if self.training.get('compliance') is not None else '—'} % no alvo. Continua a volta livre")
                ride.training_upcoming = None if self._erg_on() or not self._training_live() else self._upcoming()
            else:
                ride.training_upcoming = None
            if self.guide is not None:
                for msg in self.guide.tick(dt, ride, self.courier):
                    ride.say(msg)
            if self.challenge is not None:
                self._challenge_tick(ride)
            if self.courier is not None:
                self._tick_jobs(now, dt)
            if self.crowd is not None:
                self._tick_crowd(now, dt)
        if grade is not None and self.mode == "aparelhos":
            trainer = self._trainer()
            if trainer:
                try:
                    self.bench.grade(trainer, grade)
                except Exception as err:
                    self.bench.log(f"jogo: o declive não chegou ao rolo: {err}")

    # ------------------------------------------------------------ vácuo, corridas e grupos
    def _set_draft(self, ride) -> None:
        """O vácuo deste passo: a roda de um corredor, do grupo ou de um NPC que vá na mesma direção."""
        saving, who = 0.0, None
        if ride.sport == "bike":
            if self.race is not None and self.race.player_finish is None:
                pk = self.race.pack
                pk.player_d, pk.player_v = ride.distance_m, ride.v
                saving, rid = pk.player_draft()
                who = next((r.name for r in pk.riders if r.id == rid), None)
            elif not isinstance(ride, VenueRide):
                if self.group is not None and self.group.state in ("espera", "contigo"):
                    d = self.group.player_on_path(ride.nav)
                    if d is not None:
                        pk = self.group.pack
                        pk.player_d, pk.player_v = d, ride.v
                        saving, rid = pk.player_draft()
                        who = next((r.name for r in pk.riders if r.id == rid), None)
                ch = self.challenge
                if saving == 0.0 and isinstance(ch, bt.BotRun) and ch.kind == "etapa" and ch.phase == "corrida":
                    x, y, _, head = ride.position()                 # na Volta: a roda de um bot do pelotão
                    near = [(b.pos[0], b.pos[1], b.pos[3], f"🤖 {b.name}") for b in ch.bots
                            if b.done_t is None and abs(b.pos[0] - x) < 20 and abs(b.pos[1] - y) < 20]
                    saving, who = racing.draft_in_world(x, y, head, near)
                if saving == 0.0 and self.crowd is not None:
                    x, y, _, head = ride.position()
                    near = []
                    for n in self.crowd.npcs:
                        if n.kind == "bike" and not n.waving:
                            nx, ny, _, nh = self.crowd.position(n)
                            if abs(nx - x) < 20 and abs(ny - y) < 20:
                                near.append((nx, ny, nh, n.name))
                    saving, who = racing.draft_in_world(x, y, head, near)
        ride.draft, ride.draft_from = saving, who

    def _tick_group(self, dt: float, ride) -> None:
        g = self.group
        d = g.player_on_path(ride.nav) if g.state in ("espera", "contigo") else None
        g.tick(dt, d, ride.v)
        self._group_d = d
        for msg in g.drain():
            ride.say(msg)
        x, y, _, _ = ride.position()
        if g.gone(x, y):
            self.group = None
            self._group_d = None

    def group_start(self, d: dict) -> dict:
        """Junta-te a um grupo que sai daqui para um passeio em Z2 (o percurso vai para o GPS)."""
        from ..world.navigation import fastest_route
        pace = d.get("pace") or "z2"
        if pace not in racing.GROUP_PACES:
            raise ValueError(f"ritmo desconhecido: {pace}")
        with self.lock:
            ride = self.ride
            if ride is None or isinstance(ride, VenueRide) or ride.sport != "bike":
                raise ValueError("os grupos são de bicicleta, no mundo aberto")
            if self.group is not None and self.group.state in ("espera", "contigo"):
                raise ValueError("já vais num grupo")
            a = self.athlete()
            x, y, _, _ = ride.position()
            nav = ride.nav
            if d.get("route"):                       # numa rota tua: o grupo vai ao início e faz a rota toda
                seg = self._route_for(d["route"], "bike")
                self._gps_job = False
                self.gps_free = False
                ride.follow(seg.path, seg.name, cid=seg.id)
                if ride.course is None:
                    raise ValueError(f"{seg.name}: não há caminho aberto daqui até ao início")
                path = [(nav.edge.id, nav.forward)] + list(nav.route)
                self.group = racing.GroupRide(self.world, path, f"fim de {seg.name}", pace, a.ftp_w, a.weight_kg,
                                              start_d=nav.offset_m, seed=int(self.clock() * 1000) % 100000)
                g = self.group
                lead = ride.route_left_m() - seg.length
                ride.say(f"👥 Um grupo de {len(g.pack.riders)} vai fazer a tua rota {seg.name} ({seg.length / 1000:.1f} km, "
                         f"{g.pace_name})".replace(".", ",") + (f", a partir daqui ({lead / 1000:.1f} km até ao início)".replace(".", ",")
                                                              if lead > 50 else "") + ": apanha-os ali à frente e fica na roda")
                return g.view(nav.offset_m)
            start = nav.junction_ahead
            want = float(d.get("km") or 10.0) * 1000
            cands = []
            for name in self.place_names("bike"):
                try:
                    j = self._junction(name, "bike")
                except Exception:
                    continue
                jj = self.world.g.junctions[j]
                crow = math.hypot(jj.x - x, jj.y - y)
                if 0.25 * want <= crow <= 0.75 * want:
                    cands.append((abs(crow - want / 2), name, j))
            cands.sort()
            pick = None
            for _, name, j in cands[:4]:
                route = fastest_route(self.world.g, start, j, ride.mover, 0.7, access=nav.access)
                if not route:
                    continue
                length = sum(self.world.g.edges[e].length for e, _ in route)
                if 0.5 * want <= length <= 1.6 * want:
                    pick = (name, j, route, length)
                    break
            if pick is None:
                raise ValueError("não há um grupo a sair daqui agora: tenta noutro sítio (mais perto do centro)")
            name, j, route, length = pick
            ride.destination, ride.destination_name, ride.arrived = j, name, False
            nav.route = list(route)
            self.gps_free = False
            self._gps_job = False
            path = [(nav.edge.id, nav.forward)] + list(route)
            self.group = racing.GroupRide(self.world, path, name, pace, a.ftp_w, a.weight_kg,
                                          start_d=nav.offset_m, seed=int(self.clock() * 1000) % 100000)
            g = self.group
            ride.say(f"👥 Um grupo de {len(g.pack.riders)} sai para {name} ({length / 1000:.1f} km, {g.pace_name}): "
                     .replace(".", ",") + "apanha-os ali à frente e fica na roda")
            return g.view(nav.offset_m)

    def group_leave(self) -> None:
        with self.lock:
            if self.group is None:
                raise ValueError("não vais em nenhum grupo")
            self.group = None
            self._group_d = None
            if self.ride is not None:
                self.ride.say("👥 Deixaste o grupo")

    def race_options(self, venue: str | None = None) -> dict:
        a = self.athlete()
        sug = racing.suggested_category(a.ftp_w, a.weight_kg)
        circ = self.circuit(venue) if venue else None
        return {"suggested": sug, "wkg": round(a.ftp_w / a.weight_kg, 2),
                "categories": [{"id": c, "name": n, "lo": lo, "hi": hi} for c, n, lo, hi in racing.CATEGORIES],
                "lengths": [{"id": k, "name": racing.LENGTH_NAMES[k],
                             "laps": {c[0]: racing.laps_for(circ.lap_m, k, c[0]) for c in racing.CATEGORIES} if circ else None}
                            for k in racing.LENGTHS],
                "paces": [{"id": k, "name": v[1], "pct": round(v[0] * 100)} for k, v in racing.GROUP_PACES.items()],
                "recent": list(reversed(self.records.data.get("races", [])[-8:]))}

    def _ride_zone(self, ride) -> str | None:
        try:
            z = self.world.g.junctions[ride.nav.junction_ahead].zone
        except (AttributeError, KeyError, IndexError):
            return None
        if ride.sport == "row" and z and not z.startswith("r-"):
            z = metro.LAND_TO_ROW.get(z, z)
        return z

    def _track_zones(self, ride) -> None:
        """Quilómetros, entregas e serviços desta volta em cada zona (para os objetivos por zona)."""
        zid = self._ride_zone(ride)
        d = ride.distance_m - self._zone_d
        self._zone_d = ride.distance_m
        n = (len(self.courier.done), sum(1 for q in self.quests.done if q.get("state") == "done"))
        if zid is None:
            self._zone_n = n
            return
        z = self._zones.setdefault(zid, {"km": 0.0, "entregas": 0, "servicos": 0})
        if 0 < d < 500:
            z["km"] = round(z["km"] + d / 1000, 3)
        z["entregas"] += n[0] - self._zone_n[0]
        z["servicos"] += n[1] - self._zone_n[1]
        self._zone_n = n

    def _tick_jobs(self, now: float, dt: float = 0.0) -> None:
        ride, c, qs = self.ride, self.courier, self.quests
        try:
            self._track_zones(ride)
        except Exception as err:                 # as contas das zonas nunca param a volta
            self.bench.log(f"jogo: zonas: {err}")
        self._mission_acc += dt
        if self._mission_acc >= 5.0:
            self._mission_acc = 0.0
            self._missions_live(ride)
        x, y, _, _ = ride.position()
        at = ride.destination if ride.arrived and self._gps_job else None
        self._set_env()
        c.measure(dt, ride.intensity(), ride.nav.grade() if ride.sport != "row" else 0.0)
        for msg in c.arrive(x, y, now, at, smoothness=ride.smoothness()):
            ride.say(msg)
        q = qs.active
        for msg in qs.tick(now, dt, ride, at):
            ride.say(msg)
        self._rate_jobs(ride)
        if q is not None and qs.active is None and q.kind in ("perseguicao", "salvamento"):
            self._aerobic(q.kind, ride.samples[q.sample0:], qs.done[-1] if qs.done else None)
        self._follow_job()
        active = c.board.active()
        if (self.guide is not None and self.guide.holds_offers) or self.challenge is not None:
            return                                         # volta guiada (o telemóvel só depois de chegar) ou desafio
        if self.turno is not None:
            self._shift_tick(now, dt)
            return
        live = self.guide is None and self.surprises is not None       # as surpresas não interrompem um treino
        if live and (msg := self.surprises.tick(now, ride, qs.active is None and len(active) < c.board.slots
                                                and not self._training_live())):
            ride.say(msg)
        if qs.active is not None or len(active) >= c.board.slots or any((o.zone or 0) >= HARD for o in active):
            return
        # os pedidos seguem o atleta: ao andar saem os que ficaram para trás e entram os da zona nova
        moved = self._offers_xy is None or math.dist(self._offers_xy, (x, y)) > OFFERS_MOVE_M
        empty = not c.board.offers() and now - self._offers_t > 20
        # há sempre um pedido de cada zona: os que faltam entram um a um, sem esperar que ele ande
        short = bool(c.missing_zones()) and now - self._offers_t > self._offers_wait
        if (moved and now - self._offers_t > 5) or empty or short:
            first = self._offers_xy is None
            self._offers_t, self._offers_xy = now, (x, y)
            keep = {self._looking[0]} if now - self._looking[1] < 20 else set()
            here, left = ride.nav.junction_ahead, ride.nav.remaining_on_edge
            made = c.update(x, y, here, left, keep, most=9 if first else 1)      # um de cada vez: as contas são pesadas
            self._offers_wait = 1.0 if made else 15.0
            if self.guide is None and not active:                                  # no guia: só entregas
                made += qs.update(x, y, here, left, keep)
            if made and now - self._said_t > 120:
                self._said_t = now
                ride.say("📱 Novos pedidos no telemóvel")

    def _aerobic(self, source: str, samples: list, into: dict | None = None) -> dict | None:
        """Avaliação da capacidade aeróbia depois de um esforço máximo (perseguição, salvamento)."""
        ride, a = self.ride, self.athlete()
        thr = {"bike": a.ftp_w, "row": a.row_ftp_w, "run": 1000.0 / a.run_pace_s_km}.get(ride.sport)
        est = aerobic_estimate(ride.sport, samples, a.weight_kg, thr)
        if est is None:
            ride.say("🫁 Foi curto demais para avaliar a capacidade aeróbia (são precisos 2,5 a 5 min)")
            return None
        e = self.aerobic.add(est, source, self._measured() or self.open_all, at=self.clock())
        self._aerobic_ride.append(e)
        if into is not None:
            into["aerobic"] = e
        txt = f"{e['vo2max']:.1f}".replace(".", ",")
        ride.say(f"🫁 Capacidade aeróbia: VO2máx ≈ {txt} ml/kg/min ({e['band']})"
                 + ("" if e["maximal"] else " · não foi máximo: é um mínimo")
                 + ("" if e["measured"] else " · ⌨ simulado, não conta"))
        return e

    def aerobic_view(self) -> dict:
        return {"sports": self.aerobic.view(), "items": self.aerobic.items[-30:][::-1], "sources": AEROBIC_SOURCES}

    def _tick_crowd(self, now: float, dt: float) -> None:
        ride, qs = self.ride, self.quests
        x, y, _, head = ride.position()
        free = (self.guide is None and self.challenge is None and self.turno is None and qs is not None and qs.active is None and not self.courier.board.active()
                and ride.sport in ("bike", "run") and not self._training_live())
        npc = self.crowd.tick(now, dt, x, y, ride.sport, can_wave=free, heading=head)
        if npc is None:
            return
        q = qs.npc_errand(npc.name, npc.id, x, y, ride.nav.junction_ahead)
        if q is None:
            self.crowd.stop_waving(npc.id)
            return
        ride.say(f"👋 {npc.name} acenou-te: tem um recado para ti (no telemóvel)")

    def _training_state(self) -> dict | None:
        if self.training is None:
            return None
        tr = self.training
        out = {"name": tr["name"], "mode": tr["mode"], "equipment": tr["equipment"], "finished": tr["finished"],
               "compliance": tr.get("compliance")}
        if not tr["finished"] and self.desk.live is not None:
            lt = self.desk.live
            st = self.desk.state()
            s = lt.stats
            out.update({"target": st.get("target"), "prompt": st.get("prompt"), "in_target": st.get("in_target"),
                        "profile": st.get("profile"), "total_s": st.get("total_s"), "done_s": st.get("done_s"),
                        "compliance": st.get("compliance"), "block": s.get("block"), "block_left": s.get("block_left"),
                        "next_block": s.get("next_block"), "target_w": s.get("target_w"), "level": st.get("level")})
        return out

    def close(self) -> None:
        """Para o relógio de vez (depois disto, só avança com `tick` à mão)."""
        self._closed = True
        self._stop.set()
        if self.diag.active:                    # o diagnóstico ligado à mão fica com o relatório
            try:
                self._diag_stop()
            except Exception as err:
                self.bench.log(f"diagnóstico: não consegui fechar a gravação: {err}")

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
            if jobs is not None:
                jobs["quests"] = self.quests.state(self.now())
                jobs["surprises"] = self.surprises.view(self.now()) if self.surprises is not None else []
                jobs["picked"] = min(self.offer_pick, max(0, len(self._all_offers()) - 1))
                jobs["held"] = self.guide.to if self.guide is not None and self.guide.holds_offers else None
                if self.challenge is not None and self.challenge.phase not in ("acabou", "fora"):
                    jobs["held"] = "desafio"
                if self.turno is not None:
                    jobs["held"], jobs["shift"] = "turno", self.turno.view()
                elif self._shifts:
                    jobs["shift_last"] = self._shifts[-1]
            training = self._training_state()
            erg = self._erg_on()
            env = self.ride.env.view(self.ride.head, self.ride.flow, self.ride.position()[3]) \
                if self.ride is not None and getattr(self.ride, "env", None) is not None else None
            npcs = segs = lap_ghost = None
            race = group = None
            if self.ride is not None:
                px, py, _, _ = self.ride.position()
                if self.crowd is not None:
                    npcs = self.crowd.view(px, py)
                if self.race is not None:
                    npcs = self.race.riders_view(px, py)
                    race = self.race.view(self.ride.distance_m, self.ride.v)
                if self.group is not None:
                    npcs = (npcs or []) + self.group.riders_view(px, py)
                    group = self.group.view(self._group_d)
                others = self._online_npcs(px, py) + self._bot_npcs(px, py)
                if others:
                    npcs = (npcs or []) + others
            if self.seg_tracker is not None and self.ride is not None:
                px, py, _, _ = self.ride.position()
                segs = self.seg_tracker.view(self.world, px, py)
            if self.lap_tracker is not None and isinstance(self.ride, VenueRide):
                lap_ghost = self.lap_tracker.view(self.ride)
        live = self.bench.hub.live(sport)
        return {
            "sport": sport, "levels": {s: prof.level_in(s) for s in SPORTS}, "env": env,
            "treadmill": {"manual": self.manual_treadmill, "speed_kmh": self.bench.treadmill.speed_kmh,
                          "incline_pct": self.bench.treadmill.incline_pct} if sport == "run" else None,
            "ready": self.ready, "mode": self.mode, "virtual_w": self.virtual_w,
            "level": lvl, "xp": round(self.player.xp.get(sport, 0)), "xp_next": xp_for_level(lvl + 1),
            "next_unlock": acc_next, "ride": ride, "result": self.last_result,
            "jobs": jobs, "paused": self.paused, "training": training, "erg": erg,
            "brick": {k: v for k, v in self.brick.items() if k != "t2_start"} if self.brick else None,
            "robustness": {"value": prof.robustness, "xp_mult": round(strength.xp_multiplier(prof.robustness), 2),
                           "extra_slots": strength.extra_order_slots(prof.robustness),
                           "max_cargo_kg": strength.max_cargo_kg(prof.robustness),
                           "gate": next(({"level": l, "need": r} for l, r in TIER_GATES
                                         if r > prof.robustness and lvl >= l - 3), None)},
            "gym_live": self.gym.live_view(),
            "event": (self._event if self.ride is not None else self.event_today()).view()
            if (self._event if self.ride is not None else self.event_today()) else None,
            "courier_rating": {"average": self.ratings.average(), "count": len(self.ratings.items)},
            "guide": self.guide.view() if self.guide is not None else None,
            "online": self.online_view(),
            "tour_live": self._tour_live(), "podium": self.stage_podium,
            "npcs": npcs, "segments": segs, "lap_ghost": lap_ghost, "race": race, "group": group,
            "controllers": [{"name": l.name, "model": l.model, "battery": l.buttons.battery, "ready": l.buttons.ready}
                            for l in list(self.bench.links.values()) if l.buttons is not None],
            "client": {k: v for k, v in self.options.all().items()
                       if k.startswith(("tecla_", "graficos_", "som_")) or k in ("camara", "transito", "avisos_s", "mapa_m", "teclado_passo_w", "dificuldade")},
            "devices": {"power": live.sources.get("power_w"), "hr": live.sources.get("hr_bpm"),
                        "speed": live.sources.get("speed_mps"),
                        "trainer": self._trainer() if sport == "bike" else None},
        }
