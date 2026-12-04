"""Layouts do ecrã do treino: que métricas aparecem, em que páginas e grelha.

Por modalidade, o atleta escolhe:
* as **métricas disponíveis** (liga/desliga do catálogo de `training.metrics`);
* as **páginas**: cada página é uma grelha (colunas × linhas) com uma métrica
  por quadrado; muda-se de página durante a sessão.

Guarda-se em ~/ErgQuest/layouts.json. Há um layout por omissão para cada
modalidade.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import metrics

DEFAULT_FILE = Path.home() / "ErgQuest" / "layouts.json"
GRIDS = {(2, 2), (3, 2), (4, 2), (3, 3), (4, 3)}

DEFAULTS = {
    "bike": {"pages": [
        {"cols": 4, "rows": 2, "slots": ["power", "power_3s", "target", "block_left",
                                         "hr", "cadence", "speed", "elapsed"]},
        {"cols": 3, "rows": 2, "slots": ["avg_power", "np", "load", "distance", "ascent", "kcal"]},
        {"cols": 2, "rows": 2, "slots": ["balance", "avg_balance", "torque_eff", "pedal_smooth"]},
    ]},
    "run": {"pages": [
        {"cols": 4, "rows": 2, "slots": ["pace_km", "speed", "target", "block_left",
                                         "hr", "incline", "distance", "elapsed"]},
    ]},
    "row": {"pages": [
        {"cols": 4, "rows": 3, "slots": ["pace_500", "spm", "power", "target",
                                         "resistance", "block_left", "hr", "distance",
                                         "elapsed", "avg_pace_500", "split_500", "dps"]},
        {"cols": 4, "rows": 2, "slots": ["avg_power", "max_power", "pct_ftp", "load",
                                         "strokes", "kcal", "avg_spm", "compliance"]},
    ]},
}


def validate(sport: str, layout: dict) -> dict:
    if sport not in DEFAULTS:
        raise ValueError(f"modalidade desconhecida: {sport}")
    known = {m.id for m in metrics.catalog(sport)}
    pages = layout.get("pages") or []
    if not 1 <= len(pages) <= 5:
        raise ValueError("entre 1 e 5 páginas")
    clean = []
    for p in pages:
        cols, rows = int(p.get("cols", 4)), int(p.get("rows", 2))
        if (cols, rows) not in GRIDS:
            raise ValueError(f"grelha {cols}×{rows} não suportada")
        slots = [s if s in known else None for s in (p.get("slots") or [])][: cols * rows]
        slots += [None] * (cols * rows - len(slots))
        clean.append({"cols": cols, "rows": rows, "slots": slots})
    enabled = [m for m in layout.get("enabled", sorted(known)) if m in known]
    return {"pages": clean, "enabled": enabled}


def defaults(sport: str) -> dict:
    return validate(sport, {**DEFAULTS[sport], "enabled": [m.id for m in metrics.catalog(sport)]})


def load(path: Path = DEFAULT_FILE) -> dict[str, dict]:
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    out = {}
    for sport in DEFAULTS:
        try:
            out[sport] = validate(sport, stored[sport]) if sport in stored else defaults(sport)
        except (ValueError, TypeError):
            out[sport] = defaults(sport)
    return out


def save(sport: str, layout: dict, path: Path = DEFAULT_FILE) -> dict:
    data = load(path)
    data[sport] = validate(sport, layout)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data[sport]


def reset(sport: str, path: Path = DEFAULT_FILE) -> dict:
    return save(sport, defaults(sport), path)
