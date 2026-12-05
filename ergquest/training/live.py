"""Um treino a decorrer: junta o `TrainingRun` (alvo e comandos) às leituras dos aparelhos.

`LiveTraining.step(now, leitura)` é chamado uma vez por segundo com o que os
aparelhos mediram. Devolve o `Tick` (bloco, alvo, comandos, indicação) e
mantém as estatísticas da sessão (médias, NP, carga, últimos 500 m…) num
dicionário que alimenta as métricas do ecrã (`training.metrics`). No fim,
`finish(pasta)` grava a atividade em .fit.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from ..shared import fit, load
from . import metrics, rowing
from .blocks import KIND_NAMES, Context, Workout, block_seconds, slug, zone
from .equipment import Equipment
from .session import Tick, TrainingRun

FIT_SPORT = {"bike": "bike_indoor", "run": "run", "row": "row"}


@dataclass
class Reading:
    power_w: float | None = None
    hr_bpm: int | None = None
    cadence: float | None = None          # rpm, passos/min ou remadas/min
    speed_mps: float | None = None
    distance_m: float | None = None       # acumulada pelo aparelho
    stroke_count: int | None = None
    level: int | None = None              # nível que o aparelho diz ter
    incline_pct: float | None = None
    pedals: dict = field(default_factory=dict)   # balance_left, te_left/right, ps_left/right


@dataclass
class _Acc:
    n: int = 0
    total: float = 0.0
    max: float = 0.0

    def add(self, v: float | None) -> None:
        if v is not None:
            self.n += 1
            self.total += v
            self.max = max(self.max, v)

    @property
    def avg(self) -> float | None:
        return self.total / self.n if self.n else None


class LiveTraining:
    def __init__(self, workout: Workout, ctx: Context, equipment: Equipment, mode: str | None = None,
                 tolerance_pct: float = 5.0, settle_s: float = 20.0, weight_kg: float = 75.0,
                 wall_clock=time.time):
        self.run = TrainingRun(workout, ctx, equipment, mode, tolerance_pct, settle_s)
        self.w, self.ctx, self.eq = workout, ctx, equipment
        self.weight_kg = weight_kg
        self.wall = wall_clock
        self.t0: float | None = None
        self.wall0: float | None = None
        self.samples: list[fit.Sample] = []
        self.powers: list[float] = []
        self.speeds: list[float] = []
        self.p3: deque = deque(maxlen=3)
        self.acc = {k: _Acc() for k in ("power", "hr", "cad", "speed", "balance")}
        self.dist_m = 0.0
        self._dev_d0: float | None = None
        self._last_t: float | None = None
        self.strokes0: int | None = None
        self.strokes = 0
        self.marks: deque = deque()          # (distância, tempo) para os últimos 500 m
        self.last: Tick | None = None
        self.stats: dict = {}
        self.finished = False

    # ---------------------------------------------------------------- passo
    def step(self, now: float, r: Reading) -> Tick:
        if self.t0 is None:
            self.t0, self.wall0 = now, self.wall()
        elapsed = now - self.t0
        dt = 0.0 if self._last_t is None else min(5.0, now - self._last_t)
        self._last_t = now
        # distância: a do aparelho quando a dá, senão integra-se a velocidade
        if r.distance_m is not None:
            if self._dev_d0 is None or r.distance_m < self._dev_d0:
                self._dev_d0 = r.distance_m - self.dist_m
            self.dist_m = r.distance_m - self._dev_d0
        elif r.speed_mps:
            self.dist_m += r.speed_mps * dt
        if r.stroke_count is not None:
            self.strokes0 = r.stroke_count if self.strokes0 is None or r.stroke_count < self.strokes0 else self.strokes0
            self.strokes = r.stroke_count - self.strokes0
        tick = self.run.tick(now, r.power_w, self.dist_m)
        self.last = tick
        self.finished = tick.finished
        if r.power_w is not None:
            self.powers.append(r.power_w)
            self.p3.append(r.power_w)
        if r.speed_mps is not None:
            self.speeds.append(r.speed_mps)
        self.acc["power"].add(r.power_w)
        self.acc["hr"].add(r.hr_bpm)
        self.acc["cad"].add(r.cadence)
        self.acc["speed"].add(r.speed_mps)
        self.acc["balance"].add(r.pedals.get("balance_left"))
        self.marks.append((self.dist_m, elapsed))
        while len(self.marks) > 2 and self.dist_m - self.marks[1][0] >= 500:
            self.marks.popleft()
        pd = r.pedals
        self.samples.append(fit.Sample(self.wall0 + elapsed, r.power_w, r.hr_bpm, r.cadence, r.speed_mps,
                                       round(self.dist_m, 1), balance_left=pd.get("balance_left"),
                                       te_left=pd.get("te_left"), te_right=pd.get("te_right"),
                                       ps_left=pd.get("ps_left"), ps_right=pd.get("ps_right"),
                                       ps_combined=pd.get("ps_combined")))
        self.stats = self._stats(elapsed, r, tick)
        return tick

    def _load(self, elapsed: float) -> float:
        if self.w.sport == "run":
            thr = 1000 / self.ctx.run_pace_s_km
            return load.rtss(self.speeds, thr) or 0.0 if self.speeds else 0.0
        ftp = self.ctx.row_ftp_w if self.w.sport == "row" else self.ctx.ftp_w
        return load.tss(self.powers, ftp) or 0.0 if self.powers else 0.0

    def _stats(self, elapsed: float, r: Reading, t: Tick) -> dict:
        sport = self.w.sport
        ftp = self.ctx.row_ftp_w if sport == "row" else self.ctx.ftp_w
        a = self.acc
        s: dict = {"sport": sport, "elapsed": elapsed, "ftp": ftp, "weight_kg": self.weight_kg,
                   "distance": self.dist_m / 1000, "load": self._load(elapsed)}
        if r.power_w is not None:
            s["power"] = r.power_w
            s["power_3s"] = sum(self.p3) / len(self.p3)
            s["power_zone"] = zone(r.power_w / ftp * 100)
        if a["power"].n:
            s["avg_power"] = a["power"].avg
            s["max_power"] = a["power"].max
            s["np"] = load.normalized(self.powers)
            s["work_kj"] = a["power"].total / 1000          # 1 amostra por segundo
        if r.hr_bpm:
            s["hr"] = r.hr_bpm
            if self.ctx.lthr:
                s["hr_zone"] = 1 + sum(1 for p in (81, 90, 94, 100, 103, 106) if r.hr_bpm / self.ctx.lthr * 100 > p)
        if a["hr"].n:
            s["avg_hr"], s["max_hr"] = a["hr"].avg, a["hr"].max
        if r.cadence is not None:
            s[{"bike": "cadence", "row": "spm", "run": "steps_min"}[sport]] = r.cadence
        if a["cad"].n and sport != "run":
            s["avg_cadence" if sport == "bike" else "avg_spm"] = a["cad"].avg
        if r.speed_mps is not None:
            s["speed_mps"] = r.speed_mps
        if elapsed > 0 and self.dist_m > 0:
            s["avg_speed"] = self.dist_m / elapsed * 3.6
            if sport == "row":
                s["avg_pace_500"] = elapsed / self.dist_m * 500
            if sport == "run":
                s["avg_pace_km"] = elapsed / self.dist_m * 1000
        if sport == "row":
            if r.power_w and not r.speed_mps:
                s["pace_500"] = rowing.pace_from_watts(r.power_w)
            d0, t0 = self.marks[0]
            if self.dist_m - d0 >= 100:
                s["split_500"] = (elapsed - t0) / (self.dist_m - d0) * 500
            s["strokes"] = self.strokes
            if self.strokes:
                s["dps"] = self.dist_m / self.strokes
            if "work_kj" in s:
                s["kcal"] = rowing.kcal_total(s["work_kj"] * 1000, elapsed)            # monitor Concept2: 4·W + 300 kcal/h
        elif "work_kj" in s:
            s["kcal"] = s["work_kj"] / 4.184 / 0.24                            # eficiência humana ~24 %
        if r.incline_pct is not None:
            s["incline"] = r.incline_pct
        pd = r.pedals
        if pd.get("balance_left") is not None:
            s["balance"] = pd["balance_left"]
        if a["balance"].n:
            s["avg_balance"] = a["balance"].avg
        if pd.get("te_left") is not None or pd.get("te_right") is not None:
            s["torque_eff"] = (pd.get("te_left"), pd.get("te_right"))
        if pd.get("ps_left") is not None or pd.get("ps_right") is not None:
            s["pedal_smooth"] = (pd.get("ps_left"), pd.get("ps_right"))
        elif pd.get("ps_combined") is not None:
            s["pedal_smooth"] = (pd["ps_combined"], pd["ps_combined"])
        lv = r.level if r.level is not None else t.level
        if lv is not None:
            s["resistance"] = lv
        # o treino
        if t.block is not None:
            s["target"] = t.target_text
            if t.target_w is not None:
                s["target_w"] = t.target_w
            s["block_left"] = t.remaining if t.remaining_unit == "s" else None
            if t.remaining_unit == "m":
                s["block"] = f"{KIND_NAMES[t.block.kind]} · faltam {t.remaining:.0f} m"
            else:
                s["block"] = f"{KIND_NAMES[t.block.kind]} {t.index + 1}/{len(self.run.blocks)}"
            if t.index + 1 < len(self.run.blocks):
                nb = self.run.blocks[t.index + 1]
                s["next_block"] = f"{KIND_NAMES[nb.kind]} · {self.ctx.text(nb.lo)}"
        else:
            s["target"] = "treino terminado"
        c = self.run.compliance()
        if c is not None:
            s["compliance"] = c
        return {k: v for k, v in s.items() if v is not None}

    # ---------------------------------------------------------------- ecrã
    def view(self, layout: dict, page: int = 0) -> dict:
        """O que o ecrã mostra: a página do layout com valores formatados, o alvo e o perfil."""
        pages = layout["pages"]
        p = pages[page % len(pages)]
        tiles = []
        for mid in p["slots"]:
            if mid is None:
                tiles.append(None)
                continue
            m = metrics.REGISTRY[mid]
            tiles.append({"id": mid, "name": m.name, "unit": m.unit, "value": metrics.formatted(mid, self.stats)})
        t = self.last
        prof, x = [], 0.0
        for b in self.run.blocks:
            secs = block_seconds(b, self.ctx)
            prof.append({"x": round(x), "w": round(secs), "lo": b.lo, "hi": b.end, "kind": b.kind})
            x += secs
        done = 0.0
        if t is not None:
            done = sum(p_["w"] for p_ in prof[: t.index]) + (t.progress * prof[t.index]["w"] if t.block else 0)
        return {"page": page % len(pages), "pages": len(pages), "cols": p["cols"], "rows": p["rows"], "tiles": tiles,
                "target": t.target_text if t else "", "prompt": t.prompt if t else None,
                "in_target": t.in_target if t else 0, "level": t.level if t else None,
                "profile": prof, "total_s": round(x), "done_s": round(done),
                "finished": self.finished, "compliance": self.run.compliance()}

    # ---------------------------------------------------------------- fim
    def summary(self) -> dict:
        s = self.stats
        return {k: metrics.formatted(k, s) for k in ("elapsed", "distance", "avg_power", "np", "load", "avg_hr",
                                                      "kcal", "compliance") if metrics.value(k, s) is not None}

    def finish(self, folder: str | Path) -> Path | None:
        if len(self.samples) < 2:
            return None
        name = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.wall0)) + f"-{slug(self.w.name)}.fit"
        return fit.write_activity(Path(folder) / name, FIT_SPORT[self.w.sport], self.samples, self.w.name)
