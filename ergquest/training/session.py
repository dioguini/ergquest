"""Executar um treino num aparelho: alvo do momento, comandos para o aparelho e indicações.

`TrainingRun.tick(now, leitura)` diz, a cada segundo:
* em que bloco se está e quanto falta (por tempo ou distância);
* o alvo (% do limiar, watts, ritmo, velocidade);
* os **comandos** a enviar ao aparelho (ERG em watts, nível de resistência,
  velocidade/inclinação de passadeira com controlo);
* a **indicação** a mostrar ao atleta quando o aparelho não aceita ordens
  ("põe o nível 3", "11,5 km/h · inclinação 1 %");
* se está no alvo (−1 abaixo, 0 dentro de ±5 %, +1 acima).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..devices.manual import ManualController, ManualSetup
from .blocks import Block, Context, Workout
from .equipment import Equipment
from .resistance_erg import ErgByResistance

TOL_PCT = 5.0


@dataclass(frozen=True)
class Command:
    kind: str          # erg_watts | level | speed_kmh | incline_pct
    value: float


@dataclass
class Tick:
    index: int
    block: Block | None
    progress: float
    remaining: float                  # s ou m
    remaining_unit: str
    target_pct: float | None
    target_w: int | None
    target_text: str
    commands: list[Command] = field(default_factory=list)
    prompt: str | None = None
    in_target: int = 0
    level: int | None = None
    finished: bool = False


class TrainingRun:
    def __init__(self, workout: Workout, ctx: Context, equipment: Equipment, mode: str | None = None,
                 tolerance_pct: float = 5.0, settle_s: float = 20.0):
        workout.validate()
        if workout.sport != equipment.sport:
            raise ValueError(f"o treino é de {workout.sport} e o aparelho de {equipment.sport}")
        self.w, self.ctx, self.eq = workout, ctx, equipment
        self.mode = mode or workout.mode
        if self.mode == "erg" and not equipment.erg_possible:
            raise ValueError(f"{equipment.name} não faz ERG: usa o modo manual")
        self.blocks = workout.flat()
        self.idx = 0
        self.t0 = self.block_t0 = None
        self.d0 = self.block_d0 = 0.0
        self.erg_res = None
        if self.mode == "erg" and equipment.control in ("ble_levels", "manual_levels"):
            self.erg_res = ErgByResistance(equipment.levels, ctx.row_ftp_w if ctx.sport == "row" else ctx.ftp_w,
                                           tolerance_pct, settle_s)
        self.treadmill = (ManualController(ManualSetup("treadmill", equipment.name, equipment.max_speed_kmh, 0.0,
                                                       equipment.max_incline_pct))
                          if equipment.control == "manual_treadmill" else None)
        self.level: int | None = 1 if equipment.control in ("ble_levels", "manual_levels") else None
        self._last_erg_w: int | None = None
        self._last_prompt: str | None = None
        self._time_in = [0, 0]                  # (segundos no alvo, segundos com alvo)

    # ---------------------------------------------------------------- alvo
    def _target_w(self, pct: float | None) -> int | None:
        return None if pct is None else self.ctx.watts(pct)

    def _manual_level(self, b: Block, pct: float | None) -> int | None:
        if b.resistance is not None:
            return max(1, min(self.eq.levels, b.resistance))
        if pct is None:
            return None
        frac = min(max((pct - 50) / 70, 0.0), 1.0)              # 50 % → 1 … 120 % → máximo
        return 1 + int(frac * (self.eq.levels - 1) + 0.5)

    def tick(self, now: float, power_w: float | None = None, distance_m: float | None = None) -> Tick:
        if self.t0 is None:
            self.t0 = self.block_t0 = now
            self.d0 = self.block_d0 = distance_m or 0.0
        commands: list[Command] = []
        prompt = None
        # avançar de bloco
        while self.idx < len(self.blocks):
            b = self.blocks[self.idx]
            done = (now - self.block_t0) if b.dur_type == "time" else ((distance_m or 0.0) - self.block_d0)
            if done < b.dur:
                break
            self.idx += 1
            self.block_t0, self.block_d0 = now, distance_m or 0.0
        if self.idx >= len(self.blocks):
            return Tick(self.idx, None, 1.0, 0, "s", None, None, "treino terminado", finished=True)
        b = self.blocks[self.idx]
        new_block = self.block_t0 == now
        done = (now - self.block_t0) if b.dur_type == "time" else ((distance_m or 0.0) - self.block_d0)
        progress = done / b.dur
        pct = b.at(progress)
        tw = self._target_w(pct)
        c = self.eq.control

        if self.mode == "erg" and c == "ftms_erg":
            if tw is not None and (self._last_erg_w is None or abs(tw - self._last_erg_w) >= 2):
                commands.append(Command("erg_watts", tw))
                self._last_erg_w = tw
        elif self.mode == "erg" and self.erg_res is not None:
            if new_block or self.erg_res.target_w is None or (tw and abs(tw - self.erg_res.target_w) > self.erg_res.band_w / 2):
                jump = self.erg_res.set_target(tw, now)
                if jump is not None:
                    self.level = jump
                    commands.append(Command("level", jump))
            new = self.erg_res.update(now, power_w)
            if new is not None:
                self.level = new
                commands.append(Command("level", new))
            if self.level == 1 and new_block and self.idx == 0:
                commands.append(Command("level", 1))                 # começa sempre no nível 1
        elif c in ("ble_levels", "manual_levels"):
            lv = self._manual_level(b, pct)
            if lv is not None and (lv != self.level or new_block and self.idx == 0):
                self.level = lv
                commands.append(Command("level", lv))
        elif c == "manual_treadmill":
            spd = self.ctx.speed_kmh(pct) if pct is not None else None
            t = self.treadmill.update(now, grade_pct=b.incline or 0.0, speed_kmh=spd)
            if t is not None:
                prompt = t.text
        # níveis em aparelhos sem Bluetooth: dizer ao atleta
        if c == "manual_levels":
            lv_cmds = [cm for cm in commands if cm.kind == "level"]
            commands = [cm for cm in commands if cm.kind != "level"]
            if lv_cmds:
                prompt = f"põe o rolo no nível {int(lv_cmds[-1].value)} de {self.eq.levels}"
        in_target = 0
        if tw is not None and power_w is not None and self.w.sport != "run":
            tol = tw * TOL_PCT / 100
            in_target = -1 if power_w < tw - tol else 1 if power_w > tw + tol else 0
            self._time_in[1] += 1
            self._time_in[0] += in_target == 0
        rem = b.dur - done
        return Tick(self.idx, b, progress, rem, "s" if b.dur_type == "time" else "m", pct, tw,
                    self.ctx.text(pct), commands, prompt, in_target, self.level)

    def compliance(self) -> float | None:
        return self._time_in[0] / self._time_in[1] * 100 if self._time_in[1] else None
