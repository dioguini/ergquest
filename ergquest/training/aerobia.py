"""Avaliação da capacidade aeróbia: o VO2máx estimado a partir de um esforço máximo de ~5 min.

As perseguições (bicicleta e corrida) e os salvamentos (remo) pedem tudo durante alguns
minutos: o melhor esforço de 5 min desse bocado (ou de 2,5–5 min, corrigido para 5) dá uma
estimativa do consumo máximo de oxigénio, em ml/kg/min.

* **Bicicleta**: VO2máx ≈ 16,6 + 8,87 × P5/kg (a potência máxima de 5 min por kg).
* **Remo**: o custo de oxigénio da potência no ergómetro, com 20 % de eficiência
  (20,9 J por ml de O2) mais o repouso: VO2 ≈ 14,4 × P5/kg + 3,5.
* **Corrida**: a equação do ACSM, segundo a segundo, com o declive:
  VO2 = 3,5 + 0,2 × v + 0,9 × v × declive (v em m/min; a descer não se desconta).

Só vale como avaliação se o esforço foi máximo: nos 5 min tem de se ir acima do limiar
(potência ou velocidade ≥ 103 % do limiar). Abaixo disso fica como «pelo menos». No modo
teclado e com aparelhos simulados o valor não é medido: fica marcado (⌨) e não entra na
tendência.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

WINDOW_S = 300
MIN_S = 150
MAXIMAL = 1.03
SOURCES = {"perseguicao": "Apanhar o ladrão", "salvamento": "Salvar uma vida", "ladrao": "Desafio: apanhar o ladrão",
           "desafio": "Desafio"}
BANDS = ((58, "excelente"), (50, "muito boa"), (42, "boa"), (35, "razoável"), (0, "a melhorar"))


def best_mean(values: list[float], window: int) -> float | None:
    """A melhor média de `window` amostras seguidas (1 Hz)."""
    n = len(values)
    if n < window or window <= 0:
        return None
    acc = sum(values[:window])
    best = acc
    for i in range(window, n):
        acc += values[i] - values[i - window]
        best = max(best, acc)
    return best / window


def band(vo2: float) -> str:
    return next(name for lim, name in BANDS if vo2 >= lim)


def _run_cost(v: float, grade_pct: float) -> float:
    vm = max(0.0, v) * 60.0
    return 3.5 + 0.2 * vm + 0.9 * vm * max(0.0, grade_pct) / 100.0


def estimate(sport: str, samples: list, weight_kg: float, threshold: float | None = None) -> dict | None:
    """O VO2máx estimado das amostras (1 Hz) de um esforço. `threshold`: o FTP (W) na
    bicicleta e no remo, a velocidade de limiar (m/s) na corrida."""
    n = len(samples)
    if n < MIN_S or not weight_kg:
        return None
    w = min(WINDOW_S, n)
    corr = (w / WINDOW_S) ** 0.1            # 2,5–5 min aguentam mais do que 5 min: corrige-se para 5
    if sport in ("bike", "row"):
        p = best_mean([float(s.power_w or 0.0) for s in samples], w)
        if not p:
            return None
        p5 = p * corr
        vo2 = 16.6 + 8.87 * p5 / weight_kg if sport == "bike" else 14.4 * p5 / weight_kg + 3.5
        value, unit = round(p5), "W"
        effort = p5 / threshold if threshold else None
    elif sport == "run":
        cost = best_mean([_run_cost(s.speed_mps or 0.0, s.grade_pct or 0.0) for s in samples], w)
        v = best_mean([float(s.speed_mps or 0.0) for s in samples], w)
        if not cost or not v:
            return None
        vo2 = 3.5 + (cost - 3.5) * corr
        value, unit = round(v * 3.6 * corr, 1), "km/h"
        effort = v * corr / threshold if threshold else None
    else:
        return None
    vo2 = round(vo2, 1)
    return {"sport": sport, "vo2max": vo2, "band": band(vo2), "window_s": w, "value": value, "unit": unit,
            "wkg": round(value / weight_kg, 2) if unit == "W" else None,
            "effort": round(effort, 2) if effort else None,
            "maximal": effort is None or effort >= MAXIMAL}


class AerobicStore:
    """As avaliações guardadas (aerobia.json)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.items: list[dict] = []
        try:
            self.items = list(json.loads(self.path.read_text(encoding="utf-8")).get("items", []))
        except (OSError, ValueError, AttributeError):
            self.items = []

    def add(self, est: dict, source: str, measured: bool, at: float | None = None) -> dict:
        e = {**est, "source": source, "measured": bool(measured), "at": round(at if at is not None else time.time())}
        self.items.append(e)
        del self.items[:-200]
        self.save()
        return e

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"items": self.items}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def view(self) -> dict:
        """Por desporto: a última, a melhor e a tendência (só as medidas de verdade e máximas)."""
        out = {}
        for sport in ("bike", "run", "row"):
            mine = [e for e in self.items if e.get("sport") == sport]
            if not mine:
                continue
            good = [e for e in mine if e.get("measured") and e.get("maximal")]
            best = max(good, key=lambda e: e["vo2max"]) if good else None
            out[sport] = {"last": mine[-1], "best": best, "count": len(mine),
                          "trend": [{"at": e["at"], "vo2max": e["vo2max"]} for e in good[-12:]]}
        return out
