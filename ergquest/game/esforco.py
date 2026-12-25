"""Pedidos por tipo de esforço: cada missão treina uma zona (Z2 a Z6).

Um pedido é um intervalo: **até à recolha** vai-se com calma (é o aquecimento, ou a recuperação
do anterior) e **da recolha à entrega** faz-se o esforço da zona. O limiar do atleta dá tudo o
resto: a distância sai do tempo que se aguenta nessa zona, o prazo é o de quem anda no fundo da
zona, e a comida arrefece a esse ritmo.

=====  ============  ==============================  =====================
zona   nome          bicicleta e remo (% da FTP)     corrida (% do ritmo)
=====  ============  ==============================  =====================
Z2     Resistência   55–75, 8 a 25 min               78–88
Z3     Tempo         75–90, 6 a 16 min               88–95
Z4     Limiar        90–105, 4 a 10 min              95–103
Z5     VO2máx        105–120, 2 a 4,5 min            103–112
Z6     Anaeróbio     acima de 120, 30 a 80 s         acima de 112
=====  ============  ==============================  =====================

A corrida tem as suas zonas de ritmo: a 120 % da velocidade de limiar não se corre 3 minutos.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..training.blocks import ZONE_COLORS, ZONE_NAMES

ZONES = (2, 3, 4, 5, 6)
HARD = 5                                  # daqui para cima faz-se sozinho (sem outros pedidos na mala)
EASY = {"bike": 0.60, "row": 0.60, "run": 0.78}        # o ritmo de quem vai buscar o pedido
START_S = {"bike": 4.0, "run": 2.0, "row": 6.0}        # parar, arrumar e voltar a embalar
ZONE_XP = 60                             # o que vale um esforço feito todo na zona
FULL_SHARE = 0.6                          # 60 % do esforço na zona já é nota máxima
SLACK = 0.03                              # a potência oscila: 3 pontos fora da zona ainda contam


@dataclass(frozen=True)
class Effort:
    zone: int
    lo: float                             # fração do limiar
    hi: float
    target: float
    secs: tuple[float, float]             # quanto dura o esforço
    tau: float                            # segundos da média que se compara com a zona

    @property
    def name(self) -> str:
        return ZONE_NAMES[self.zone - 1]

    @property
    def color(self) -> str:
        return ZONE_COLORS[self.zone - 1]

    @property
    def label(self) -> str:
        return f"Z{self.zone} {self.name}"

    def floor_at(self, level: int) -> float:
        """A intensidade média que cumpre o prazo: o fundo da zona no nível 1, mais perto do alvo depois."""
        x = min(max((level - 1) / 39.0, 0.0), 1.0)
        return self.lo + 0.01 + (self.target - self.lo - 0.01) * 0.6 * x

    def has(self, intensity: float) -> bool:
        return self.lo - SLACK <= intensity and (self.zone >= 6 or intensity <= self.hi + SLACK)

    def range_text(self, sport: str, threshold: float) -> str:
        """«213–240 W» ou «3:55–4:15 /km»: a zona nos números deste atleta."""
        if sport == "run":
            def pace(i):
                s = round(1000 / max(threshold * i, 0.1))
                return f"{s // 60}:{s % 60:02d}"
            return f"abaixo de {pace(self.lo)} /km" if self.zone >= 6 else f"{pace(self.hi)}–{pace(self.lo)} /km"
        if self.zone >= 6:
            return f"acima de {self.lo * threshold:.0f} W"
        return f"{self.lo * threshold:.0f}–{self.hi * threshold:.0f} W"

    def view(self, sport: str, threshold: float) -> dict:
        return {"zone": self.zone, "name": self.name, "color": self.color, "range": self.range_text(sport, threshold),
                "lo": round(self.lo * 100), "hi": round(self.hi * 100)}


_POWER = {2: (.55, .75, .68, 20), 3: (.75, .90, .83, 15), 4: (.90, 1.05, .97, 12), 5: (1.05, 1.20, 1.12, 8),
          6: (1.20, 1.60, 1.33, 4)}
_PACE = {2: (.78, .88, .83, 20), 3: (.88, .95, .915, 15), 4: (.95, 1.03, .99, 12), 5: (1.03, 1.12, 1.07, 8),
         6: (1.12, 1.40, 1.19, 4)}
_SECS = {"bike": {2: (540, 1500), 3: (400, 960), 4: (240, 600), 5: (120, 270), 6: (35, 80)},
         "run": {2: (480, 1200), 3: (360, 840), 4: (210, 540), 5: (110, 240), 6: (30, 70)},
         "row": {2: (480, 1200), 3: (360, 840), 4: (240, 540), 5: (120, 240), 6: (35, 80)}}
EFFORTS: dict[str, dict[int, Effort]] = {
    sport: {z: Effort(z, lo, hi, tgt, _SECS[sport][z], tau)
            for z, (lo, hi, tgt, tau) in (_PACE if sport == "run" else _POWER).items()} for sport in _SECS}


def zone_of(sport: str, intensity: float) -> int:
    """A zona (2 a 6) desta fração do limiar, para dar nome ao esforço de um serviço."""
    return next((z for z in ZONES if intensity <= EFFORTS[sport][z].hi), 6)


class Meter:
    """O tempo na zona durante o esforço de um pedido."""

    def __init__(self, effort: Effort):
        self.effort = effort
        self.t = self.in_s = self.total_s = self._sum = 0.0
        self.ema: float | None = None

    def tick(self, dt: float, intensity: float | None, grade_pct: float = 0.0) -> None:
        if intensity is None or dt <= 0:
            return
        self.ema = intensity if self.ema is None else \
            self.ema + (intensity - self.ema) * (1 - math.exp(-dt / self.effort.tau))
        self.t += dt
        if self.t <= min(self.effort.tau, 6.0):              # o arranque não conta
            return
        if grade_pct < -4 and intensity < 0.3:               # numa descida forte não há como pedalar
            return
        self.total_s += dt
        self._sum += intensity * dt
        if self.effort.has(self.ema):
            self.in_s += dt

    @property
    def share(self) -> float | None:
        """A fração do esforço na zona (None: sem dados que cheguem)."""
        return self.in_s / self.total_s if self.total_s >= 5 else None

    def view(self) -> dict:
        return {"share": round(self.share, 2) if self.share is not None else None, "in_s": round(self.in_s),
                "now": round(self.ema * 100) if self.ema is not None else None,
                "ok": self.ema is not None and self.effort.has(self.ema),
                "low": self.ema is not None and self.ema < self.effort.lo - SLACK}


def zone_score(score: float, share: float | None) -> float:
    """As estrelas de um pedido de zona: um quinto vem do tempo passado na zona."""
    return score if share is None else 0.8 * score + 0.2 * min(1.0, share / FULL_SHARE)


def zone_xp(share: float | None) -> int:
    return round(ZONE_XP * min(1.0, share)) if share is not None and share >= 0.4 else 0


def blend(parts) -> tuple[float, float]:
    """[(segundos, intensidade)] → (segundos, intensidade equivalente em carga)."""
    t = sum(s for s, _ in parts)
    return t, math.sqrt(sum(s * i * i for s, i in parts) / t) if t > 0 else 0.0
