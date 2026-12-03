"""O equipamento do atleta e o que cada aparelho sabe fazer num treino.

| Controlo | Aparelho típico | ERG | Manual |
| :-- | :-- | :-- | :-- |
| `ftms_erg` | rolo inteligente (KICKR Core) | o rolo impõe os watts | o atleta muda as mudanças |
| `ble_levels` | remo com níveis por Bluetooth (Domyos 500B) | ERG por resistência: o nível ajusta-se sozinho | o nível de cada bloco aplica-se sozinho |
| `manual_levels` | rolo clássico com níveis | com medidor de potência: o jogo diz o nível a pôr | o jogo diz o nível do bloco |
| `manual_treadmill` | passadeira sem ligação | — (não há como impor) | o jogo diz velocidade e inclinação |
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

CONTROLS = ("ftms_erg", "ble_levels", "manual_levels", "manual_treadmill")
DEFAULT_FILE = Path.home() / "ErgQuest" / "equipamento.json"


@dataclass
class Equipment:
    id: str
    name: str
    sport: str                       # bike | run | row
    control: str                     # ver CONTROLS
    levels: int = 0                  # níveis de resistência (ble_levels / manual_levels)
    max_speed_kmh: float = 0.0       # passadeira
    max_incline_pct: float = 0.0     # passadeira
    has_power: bool = True           # mede potência (ou estima-a, como a Domyos pelo ritmo)

    def validate(self) -> None:
        if self.control not in CONTROLS:
            raise ValueError(f"controlo desconhecido: {self.control}")
        if self.control in ("ble_levels", "manual_levels") and not 2 <= self.levels <= 100:
            raise ValueError(f"{self.name}: indica os níveis de resistência")
        if self.control == "manual_treadmill" and not (self.max_speed_kmh > 0 and self.max_incline_pct >= 0):
            raise ValueError(f"{self.name}: indica a velocidade e a inclinação máximas")

    @property
    def erg_possible(self) -> bool:
        return self.control == "ftms_erg" or (self.control in ("ble_levels", "manual_levels") and self.has_power)


# O material do atleta (como o indicou)
ATHLETE_DEFAULT = [
    Equipment("kickr-core", "Wahoo KICKR Core", "bike", "ftms_erg"),
    Equipment("rolo-classico", "Rolo clássico (5 níveis)", "bike", "manual_levels", levels=5, has_power=False),
    Equipment("passadeira", "Passadeira (18 km/h, 10 %)", "run", "manual_treadmill",
              max_speed_kmh=18.0, max_incline_pct=10.0, has_power=False),
    Equipment("domyos-500b", "Domyos 500B (15 níveis, Bluetooth)", "row", "ble_levels", levels=15),
]


def load(path: Path = DEFAULT_FILE) -> list[Equipment]:
    if not path.exists():
        save(ATHLETE_DEFAULT, path)
        return [Equipment(**asdict(e)) for e in ATHLETE_DEFAULT]
    out = [Equipment(**e) for e in json.loads(path.read_text(encoding="utf-8"))]
    for e in out:
        e.validate()
    return out


def save(items: list[Equipment], path: Path = DEFAULT_FILE) -> None:
    for e in items:
        e.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(e) for e in items], ensure_ascii=False, indent=1), encoding="utf-8")
