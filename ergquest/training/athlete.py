"""Os limiares do atleta (FTP de bicicleta e de remo, ritmo de limiar, FC de limiar, peso).

Guardam-se em ~/ErgQuest/atleta.json e transformam a % de cada bloco em watts,
ritmo ou velocidade (`blocks.Context`).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .blocks import Context

DEFAULT_FILE = Path.home() / "ErgQuest" / "atleta.json"


@dataclass
class Athlete:
    ftp_w: float = 250
    row_ftp_w: float = 200
    run_pace_s_km: float = 300.0
    lthr: int | None = 165
    weight_kg: float = 75.0

    def validate(self) -> None:
        if not 50 <= self.ftp_w <= 600 or not 50 <= self.row_ftp_w <= 600:
            raise ValueError("FTP entre 50 e 600 W")
        if not 150 <= self.run_pace_s_km <= 600:
            raise ValueError("ritmo de limiar entre 2:30 e 10:00 /km")
        if self.lthr is not None and not 100 <= self.lthr <= 220:
            raise ValueError("FC de limiar entre 100 e 220 bpm")
        if not 30 <= self.weight_kg <= 200:
            raise ValueError("peso entre 30 e 200 kg")

    def context(self, sport: str) -> Context:
        return Context(sport, self.ftp_w, self.row_ftp_w, self.run_pace_s_km, self.lthr)


def load(path: Path = DEFAULT_FILE) -> Athlete:
    if not path.exists():
        return Athlete()
    d = json.loads(path.read_text(encoding="utf-8"))
    a = Athlete(**{k: v for k, v in d.items() if k in Athlete.__dataclass_fields__})
    a.validate()
    return a


def save(a: Athlete, path: Path = DEFAULT_FILE) -> Athlete:
    a.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(a), ensure_ascii=False, indent=1), encoding="utf-8")
    return a
