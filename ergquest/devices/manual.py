"""Modo sem ERG: o jogo diz ao atleta o que pôr no aparelho.

Nem todos os aparelhos aceitam ordens (ERG, declive). Nesse modo o atleta
configura o seu equipamento uma vez, e durante a sessão o jogo traduz o que
o mundo pede (o declive da rua, a carga do barco, a velocidade de um sprint)
numa indicação simples — "põe o nível 6", "inclinação 4 %, 12,5 km/h".

| Aparelho | O atleta configura | O jogo indica |
| :-- | :-- | :-- |
| Passadeira | velocidade máxima, inclinação mínima e máxima | velocidade e inclinação |
| Rolo sem controlo | n.º de níveis de resistência (e o declive a que corresponde o máximo) | nível |
| Remo (ex.: Domyos 500B) | n.º de níveis de resistência, nível de cruzeiro | nível |

Para não insistir, só se pede uma mudança quando ela é significativa e já
passou um intervalo mínimo desde o último pedido (exceto o primeiro).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ManualSetup:
    kind: str                          # treadmill | trainer | rower
    name: str = ""
    max_speed_kmh: float = 16.0        # passadeira
    min_incline_pct: float = 0.0
    max_incline_pct: float = 10.0
    levels: int = 0                    # rolo / remo: n.º de níveis de resistência
    trainer_min_grade: float = -2.0    # rolo: declive que corresponde ao nível 1
    trainer_max_grade: float = 12.0    # rolo: declive que corresponde ao nível máximo
    cruise_level: int = 0              # remo: nível habitual (0 = metade dos níveis)

    def validate(self) -> None:
        if self.kind not in ("treadmill", "trainer", "rower"):
            raise ValueError("aparelho desconhecido")
        if self.kind == "treadmill" and not (0 < self.max_speed_kmh <= 30 and self.max_incline_pct >= self.min_incline_pct):
            raise ValueError("velocidade/inclinação da passadeira inválidas")
        if self.kind in ("trainer", "rower") and not 2 <= self.levels <= 100:
            raise ValueError("indica quantos níveis de resistência tem o aparelho (2 a 100)")


@dataclass(frozen=True)
class Target:
    level: int | None = None
    speed_kmh: float | None = None
    incline_pct: float | None = None
    text: str = ""
    capped: bool = False               # o mundo pede mais do que o aparelho dá
    position: float | None = None      # nível "contínuo" (antes de arredondar), para a margem entre níveis


class ManualController:
    """Converte o que o mundo pede em indicações, com o ritmo certo de pedidos."""

    MIN_GAP_S = 15.0

    def __init__(self, setup: ManualSetup):
        setup.validate()
        self.setup = setup
        self.current: Target | None = None
        self._last_prompt_t: float | None = None

    # ---------------------------------------------------------------- cálculo
    def target(self, grade_pct: float = 0.0, speed_kmh: float | None = None, load: float = 1.0) -> Target:
        s = self.setup
        if s.kind == "treadmill":
            incline = round(min(max(grade_pct, s.min_incline_pct), s.max_incline_pct) * 2) / 2
            capped = grade_pct > s.max_incline_pct
            spd = None if speed_kmh is None else round(min(max(speed_kmh, 0.0), s.max_speed_kmh), 1)
            capped = capped or (speed_kmh is not None and speed_kmh > s.max_speed_kmh)
            text = f"inclinação {incline:.1f} %" + (f", {spd:.1f} km/h" if spd is not None else "")
            if grade_pct > s.max_incline_pct:
                text += f" (a rampa tem {grade_pct:.0f} %; a tua passadeira vai até {s.max_incline_pct:.0f} %)"
            return Target(speed_kmh=spd, incline_pct=incline, text=text, capped=capped)
        if s.kind == "trainer":
            span = s.trainer_max_grade - s.trainer_min_grade
            frac = (min(max(grade_pct, s.trainer_min_grade), s.trainer_max_grade) - s.trainer_min_grade) / span
            pos = 1 + frac * (s.levels - 1)
            level = int(pos + 0.5)                             # metades arredondam para cima
            return Target(level=level, text=f"põe o rolo no nível {level} de {s.levels}",
                          capped=grade_pct > s.trainer_max_grade, position=pos)
        cruise = s.cruise_level or max(1, s.levels // 2)
        pos = cruise * load
        level = int(pos + 0.5)
        capped = level > s.levels
        level = min(max(level, 1), s.levels)
        why = "" if abs(load - 1.0) < 0.05 else (" (barco mais pesado)" if load > 1 else " (barco mais leve)")
        return Target(level=level, text=f"põe o remo no nível {level} de {s.levels}{why}", capped=capped,
                      position=min(max(pos, 1.0), float(s.levels)))

    # ---------------------------------------------------------------- pedidos
    def _significant(self, new: Target) -> bool:
        old = self.current
        if old is None:
            return True
        if new.level is not None and old.level is not None:
            # margem: perto da fronteira entre dois níveis não se salta de um para o outro
            return new.level != old.level and abs((new.position or new.level) - old.level) >= 0.75
        di = abs((new.incline_pct or 0) - (old.incline_pct or 0))
        ds = abs((new.speed_kmh or 0) - (old.speed_kmh or 0))
        return di >= 1.0 or ds >= 0.5

    def update(self, now: float, grade_pct: float = 0.0, speed_kmh: float | None = None,
               load: float = 1.0) -> Target | None:
        """O pedido a mostrar agora, ou None se não é altura de incomodar o atleta."""
        new = self.target(grade_pct, speed_kmh, load)
        if not self._significant(new):
            return None
        if self._last_prompt_t is not None and now - self._last_prompt_t < self.MIN_GAP_S:
            return None
        self.current, self._last_prompt_t = new, now
        return new


DOMYOS_500B = ManualSetup("rower", "Domyos 500B", levels=0)      # o atleta indica os níveis do seu remo
