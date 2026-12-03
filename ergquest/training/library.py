"""A biblioteca de treinos do atleta: um JSON por treino em ~/ErgQuest/treinos/.

Na primeira utilização ganha os treinos de exemplo (um por modalidade).
"""
from __future__ import annotations

import json
from pathlib import Path

from .blocks import Workout, starters

DEFAULT_DIR = Path.home() / "ErgQuest" / "treinos"


class Library:
    def __init__(self, folder: str | Path = DEFAULT_DIR, seed: bool = True):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        if seed and not any(self.folder.glob("*.json")):
            for w in starters():
                self.save(w)

    def _path(self, wid: str) -> Path:
        if not wid.replace("-", "").isalnum():
            raise ValueError("identificador inválido")
        return self.folder / f"{wid}.json"

    def all(self, sport: str | None = None) -> list[Workout]:
        out = []
        for p in sorted(self.folder.glob("*.json")):
            try:
                w = Workout.from_dict(json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, KeyError, TypeError):
                continue                               # ficheiro estragado: ignora-se
            if sport is None or w.sport == sport:
                out.append(w)
        return sorted(out, key=lambda w: (w.sport, w.name.lower()))

    def get(self, wid: str) -> Workout:
        return Workout.from_dict(json.loads(self._path(wid).read_text(encoding="utf-8")))

    def save(self, w: Workout) -> Workout:
        w.validate()
        self._path(w.id).write_text(json.dumps(w.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        return w

    def delete(self, wid: str) -> None:
        self._path(wid).unlink(missing_ok=True)
