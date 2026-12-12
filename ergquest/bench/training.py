"""O separador «Treino» do banco de testes: biblioteca, construtor, layouts e executar um treino.

Executa um treino nos aparelhos ligados:
* KICKR Core (FTMS por Bluetooth ou FE-C por ANT+) em ERG: o rolo recebe os watts;
* Domyos 500B: nível de cada bloco (manual) ou ERG por resistência (ajusta-se sozinho);
* rolo clássico e passadeira sem ligação: o ecrã diz o nível / a velocidade a pôr.

Tudo o que o atleta configura guarda-se em ~/ErgQuest/ (treinos/, layouts.json,
equipamento.json, atleta.json) e cada treino feito dá um .fit em ~/ErgQuest/atividades/.
"""
from __future__ import annotations

import threading
import time
from dataclasses import asdict
from pathlib import Path

from ..devices.adapters import DomyosRower
from ..devices.hub import Kind
from ..devices.pedals import PowerMatch
from ..training import athlete as athlete_mod
from ..training import equipment as equipment_mod
from ..training import formats, layouts, metrics
from ..training.blocks import KIND_NAMES, ZONE_COLORS, ZONE_NAMES, Workout, estimate
from ..training.equipment import Equipment
from ..training.library import Library
from ..training.live import LiveTraining, Reading


class TrainingDesk:
    def __init__(self, bench, home: str | Path | None = None):
        self.bench = bench
        self.home = Path(home) if home else Path.home() / "ErgQuest"
        self.library = Library(self.home / "treinos")
        self.layouts_file = self.home / "layouts.json"
        self.equipment_file = self.home / "equipamento.json"
        self.athlete_file = self.home / "atleta.json"
        self.out_dir = self.home / "atividades"
        self.live: LiveTraining | None = None
        self.page = 0
        self.target: dict = {}                  # o aparelho que recebe os comandos
        self.last_fit: str | None = None
        self.last_summary: dict | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._warned: set[str] = set()
        self.match: PowerMatch | None = None
        self._match_sent = self._match_target = None
        self.lock = threading.RLock()
        self.reading_hook = None                # o jogo dá a leitura (distância do mundo, potência do teclado)

    # ------------------------------------------------------------ configuração
    def equipment(self) -> list[Equipment]:
        return equipment_mod.load(self.equipment_file)

    def athlete(self):
        return athlete_mod.load(self.athlete_file)

    def catalog(self) -> dict:
        ath = self.athlete()
        out = []
        for w in self.library.all():
            e = estimate(w, ath.context(w.sport))
            out.append({**w.to_dict(), "estimate": e})
        return {
            "workouts": out,
            "equipment": [asdict(e) | {"erg_possible": e.erg_possible} for e in self.equipment()],
            "athlete": asdict(ath),
            "layouts": layouts.load(self.layouts_file),
            "metrics": {s: [asdict(m) for m in metrics.catalog(s)] for s in ("bike", "run", "row")},
            "zones": {"names": ZONE_NAMES, "colors": ZONE_COLORS},
            "kinds": KIND_NAMES,
            "grids": sorted(layouts.GRIDS),
        }

    def save_workout(self, d: dict) -> dict:
        w = Workout.from_dict(d)
        self.library.save(w)
        self.bench.log(f"treino guardado: {w.name}")
        return w.to_dict()

    def delete_workout(self, wid: str) -> None:
        self.library.delete(wid)

    def import_workout(self, filename: str, text: str) -> dict:
        ath = self.athlete()
        w = formats.import_text(filename, text, ath.context("bike"))
        self.library.save(w)
        self.bench.log(f"treino importado de {filename}: {w.name}")
        return w.to_dict()

    def export_workout(self, wid: str, fmt: str) -> dict:
        w = self.library.get(wid)
        text = formats.export(w, fmt, self.athlete().context(w.sport))
        return {"filename": f"{w.name}.{fmt}", "text": text}

    def estimate(self, d: dict) -> dict:
        w = Workout.from_dict(d)
        return estimate(w, self.athlete().context(w.sport))

    def save_layout(self, sport: str, layout: dict) -> dict:
        return layouts.save(sport, layout, self.layouts_file)

    def reset_layout(self, sport: str) -> dict:
        return layouts.reset(sport, self.layouts_file)

    def save_equipment(self, items: list[dict]) -> None:
        equipment_mod.save([Equipment(**{k: v for k, v in e.items() if k in Equipment.__dataclass_fields__})
                            for e in items], self.equipment_file)
        self.bench.log("equipamento guardado")

    def save_athlete(self, d: dict) -> None:
        a = athlete_mod.Athlete(**{k: v for k, v in d.items() if k in athlete_mod.Athlete.__dataclass_fields__})
        athlete_mod.save(a, self.athlete_file)
        self.bench.log("limiares do atleta guardados")

    # ------------------------------------------------------------ aparelho que recebe ordens
    def _find_target(self, eq: Equipment, mode: str) -> dict:
        b = self.bench
        if eq.control == "ftms_erg" and mode == "erg":
            for l in b.links.values():
                if l.device and l.device.controllable and "trainer" in l.kinds:
                    return {"address": l.address, "name": l.name}
            for d in b.ant_devices.values():
                if d.controllable:
                    return {"address": d.id, "name": d.name}
            raise RuntimeError(f"liga primeiro o {eq.name} (Bluetooth ou ANT+) para o modo ERG")
        if eq.control == "ble_levels":
            for l in b.links.values():
                if isinstance(l.adapter, DomyosRower):
                    return {"address": l.address, "name": l.name}
            raise RuntimeError(f"liga primeiro o {eq.name}: os níveis vão por Bluetooth")
        return {}

    # ------------------------------------------------------------ executar
    def start(self, workout_id: str, equipment_id: str, mode: str | None = None,
              tolerance_pct: float = 5.0, settle_s: float = 20.0, thread: bool = True,
              power_match: bool = True) -> dict:
        with self.lock:
            if self.live is not None and not self.live.finished:
                raise RuntimeError("já há um treino a decorrer")
            w = self.library.get(workout_id)
            eq = next((e for e in self.equipment() if e.id == equipment_id), None)
            if eq is None:
                raise ValueError("aparelho desconhecido")
            ath = self.athlete()
            mode = mode or w.mode
            if not 1 <= tolerance_pct <= 20 or not 5 <= settle_s <= 120:
                raise ValueError("tolerância entre 1 e 20 % e habituação entre 5 e 120 s")
            self.target = self._find_target(eq, mode)
            self.live = LiveTraining(w, ath.context(w.sport), eq, mode, tolerance_pct, settle_s, ath.weight_kg)
            has_pedals = any(d.kind is Kind.POWER_METER for d in self.bench.devices())
            self.match = PowerMatch() if (eq.control == "ftms_erg" and mode == "erg" and has_pedals
                                          and power_match) else None
            self._match_sent = self._match_target = None
            self.page, self.last_fit, self.last_summary = 0, None, None
            self._warned.clear()
            how = {"erg": "ERG", "manual": "manual"}[mode]
            extra = f" · banda ±{tolerance_pct:g} % · habituação {settle_s:g} s" if self.live.run.erg_res else ""
            extra += " · alvo medido nos pedais" if self.match else ""
            self.bench.log(f"treino iniciado: {w.name} em {eq.name} (modo {how}{extra})")
        if thread:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return {"target": self.target}

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                done = self.step()
            except Exception as err:                         # um erro não deve matar o treino
                self.bench.log(f"treino: {err}")
                done = False
            if done:
                self.stop()
                return
            self._stop.wait(1.0)

    def _reading(self) -> Reading:
        if self.reading_hook is not None:
            return self.reading_hook()
        live = self.bench.hub.live(self.live.w.sport if self.live else None)
        level = incline = None
        addr = self.target.get("address")
        link = self.bench.links.get(addr) if addr else None
        if link is not None and isinstance(link.adapter, DomyosRower):
            level = link.adapter.level
        if self.live and self.live.eq.control == "manual_treadmill" and self.bench.treadmill_on:
            incline = self.bench.treadmill.incline_pct
        return Reading(live.power_w, live.hr_bpm, live.cadence, live.speed_mps, live.distance_m,
                       live.stroke_count, level, incline, dict(live.pedals))

    def step(self, now: float | None = None) -> bool:
        """Um segundo de treino. Devolve True quando o treino acabou."""
        with self.lock:
            lt = self.live
            if lt is None or lt.finished:
                return True
            tick = lt.step(self.bench.clock() if now is None else now, self._reading())
            commands = [(c.kind, c.value) for c in tick.commands]
            if self.match is not None and not tick.finished:
                commands = [c for c in commands if c[0] != "erg_watts"] + self._power_match(tick.target_w)
            for kind, value in commands:
                self._send(kind, value)
            return tick.finished

    def _power_match(self, target_w: int | None) -> list[tuple[str, float]]:
        """ERG com pedais: o alvo vale nos pedais; o comando ao rolo corrige a diferença."""
        hub = self.bench.hub
        pedals_w = hub.metric_of(Kind.POWER_METER, "power_w")
        self.match.feed(hub.metric_of(Kind.TRAINER, "power_w"), pedals_w)
        if target_w is None:
            return []
        cmd = self.match.command(target_w, self._match_sent, target_w != self._match_target)
        self._match_target = target_w
        if pedals_w is None:                       # sem pedais a emitir: o rolo manda
            cmd = target_w
        if cmd == self._match_sent:
            return []
        self._match_sent = cmd
        return [("erg_watts", cmd)]

    def _send(self, kind: str, value: float) -> None:
        addr = self.target.get("address")
        if not addr:
            return
        try:
            if kind == "erg_watts":
                self.bench.erg(addr, value)
            elif kind == "level":
                self.bench.set_level(addr, int(value))
        except Exception as err:
            if kind not in self._warned:
                self._warned.add(kind)
                self.bench.log(f"treino: não consegui enviar {kind} para {self.target.get('name')}: {err}")

    def stop(self, write_fit: bool = True) -> dict:
        """Termina o treino. No mundo (`write_fit=False`) o .fit é o da volta, com o percurso."""
        self._stop.set()
        with self.lock:
            lt = self.live
            if lt is None:
                return {}
            lt.finished = True
            self.last_summary = lt.summary()
            try:
                path = lt.finish(self.out_dir) if write_fit else None
            except Exception as err:
                self.bench.log(f"treino: não consegui gravar o .fit: {err}")
                path = None
            self.last_fit = str(path) if path else None
            if path:
                try:
                    from ..play.activities import Activities
                    Activities(self.out_dir).write_summary(path, {
                        "sport": lt.w.sport, "minutes": None,
                        "training": {"id": lt.w.id, "name": lt.w.name, "mode": lt.run.mode,
                                     "equipment": lt.eq.name, "summary": self.last_summary}})
                except Exception as err:
                    self.bench.log(f"treino: não consegui gravar o resumo: {err}")
            if write_fit:
                self.bench.log(f"treino terminado: {lt.w.name}" + (f"; atividade em {path}" if path else " (curto demais para gravar)"))
            else:
                self.bench.log(f"treino terminado no mundo: {lt.w.name}")
            self.reading_hook = None
            self.live = None
            return {"fit": self.last_fit, "summary": self.last_summary}

    def set_page(self, delta: int) -> None:
        with self.lock:
            self.page += delta

    def state(self) -> dict:
        with self.lock:
            lt = self.live
            out = {"running": lt is not None, "last_fit": self.last_fit, "last_summary": self.last_summary}
            if lt is None:
                return out
            lay = layouts.load(self.layouts_file)[lt.w.sport]
            v = lt.view(lay, self.page)
            self.page = v["page"]
            return {**out, **v, "workout": lt.w.name, "sport": lt.w.sport, "equipment": lt.eq.name,
                    "mode": lt.run.mode, "device": self.target.get("name"),
                    "power_match": ({"ratio": round(self.match.ratio, 3), "per_100": self.match.offset_w_per_100,
                                     "sent": self._match_sent} if self.match else None),
                    "erg_res": ({"level": lt.run.erg_res.level, "band_w": round(lt.run.erg_res.band_w),
                                 "learned": lt.run.erg_res.learned,
                                 "log": [f"{time.strftime('%H:%M:%S')} nível {lv}: {why}"
                                         for _t, lv, why in lt.run.erg_res.log[-5:]]}
                                if lt.run.erg_res else None)}
