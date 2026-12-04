"""Métricas disponíveis para o ecrã do treino, por modalidade.

Cada métrica tem um id, um nome, uma unidade e as modalidades onde faz
sentido. O atleta liga/desliga as que quer ver (`enabled`) e arruma-as em
layouts (`training.layouts`). Os valores vêm do estado da sessão
(`value(id, estado)`), um dicionário com o que os aparelhos e o treino dão.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import rowing


@dataclass(frozen=True)
class Metric:
    id: str
    name: str
    unit: str
    sports: tuple[str, ...]


ALL = ("bike", "run", "row")
_M = [
    # potência
    Metric("power", "Potência", "W", ("bike", "row")),
    Metric("power_3s", "Potência 3 s", "W", ("bike", "row")),
    Metric("avg_power", "Potência média", "W", ("bike", "row")),
    Metric("np", "Potência normalizada", "W", ("bike", "row")),
    Metric("max_power", "Potência máxima", "W", ("bike", "row")),
    Metric("wkg", "W/kg", "W/kg", ("bike", "row")),
    Metric("pct_ftp", "% da FTP", "%", ("bike", "row")),
    Metric("power_zone", "Zona de potência", "zona", ("bike", "row")),
    Metric("work_kj", "Trabalho", "kJ", ("bike", "row")),
    # pedais de potência (Assioma Duo e outros de dois lados)
    Metric("balance", "Equilíbrio E/D", "%", ("bike",)),
    Metric("avg_balance", "Equilíbrio médio E/D", "%", ("bike",)),
    Metric("torque_eff", "Eficácia de binário E/D", "%", ("bike",)),
    Metric("pedal_smooth", "Suavidade da pedalada E/D", "%", ("bike",)),
    # cardio
    Metric("hr", "FC", "bpm", ALL),
    Metric("avg_hr", "FC média", "bpm", ALL),
    Metric("max_hr", "FC máxima", "bpm", ALL),
    Metric("hr_zone", "Zona de FC", "zona", ALL),
    # cadência / voga
    Metric("cadence", "Cadência", "rpm", ("bike",)),
    Metric("avg_cadence", "Cadência média", "rpm", ("bike",)),
    Metric("spm", "Voga", "rem/min", ("row",)),
    Metric("avg_spm", "Voga média", "rem/min", ("row",)),
    Metric("steps_min", "Passos por minuto", "passos/min", ("run",)),
    # velocidade / ritmo
    Metric("speed", "Velocidade", "km/h", ALL),
    Metric("avg_speed", "Velocidade média", "km/h", ALL),
    Metric("pace_km", "Ritmo", "/km", ("run",)),
    Metric("avg_pace_km", "Ritmo médio", "/km", ("run",)),
    Metric("pace_500", "Ritmo /500 m", "/500 m", ("row",)),
    Metric("avg_pace_500", "Ritmo médio /500 m", "/500 m", ("row",)),
    Metric("split_500", "Últimos 500 m", "/500 m", ("row",)),
    Metric("incline", "Inclinação", "%", ("run",)),
    Metric("resistance", "Nível de resistência", "nível", ("bike", "row")),
    Metric("dps", "Metros por remada", "m", ("row",)),
    Metric("strokes", "Remadas", "", ("row",)),
    # tempo e distância
    Metric("elapsed", "Tempo total", "", ALL),
    Metric("distance", "Distância", "km", ALL),
    Metric("kcal", "Calorias", "kcal", ALL),
    Metric("load", "Carga (TSS)", "TSS", ALL),
    # treino
    Metric("target", "Alvo do bloco", "", ALL),
    Metric("target_delta", "Diferença para o alvo", "W", ("bike", "row")),
    Metric("block_left", "Falta no bloco", "", ALL),
    Metric("block", "Bloco", "", ALL),
    Metric("compliance", "No alvo", "%", ALL),
    Metric("next_block", "Próximo bloco", "", ALL),
    # mundo
    Metric("grade", "Declive", "%", ("bike", "run")),
    Metric("ascent", "Subida", "m", ("bike", "run")),
    Metric("zone_map", "Zona do mapa", "", ALL),
]
REGISTRY = {m.id: m for m in _M}


def catalog(sport: str) -> list[Metric]:
    return [m for m in _M if sport in m.sports]


def value(mid: str, s: dict):
    """O valor de uma métrica a partir do estado da sessão (None se não há dados)."""
    if mid in s:
        return s[mid]
    if mid == "pace_500" and s.get("speed_mps"):
        return 500 / s["speed_mps"]
    if mid == "pace_km" and s.get("speed_mps"):
        return 1000 / s["speed_mps"]
    if mid == "speed" and s.get("speed_mps") is not None:
        return s["speed_mps"] * 3.6
    if mid == "wkg" and s.get("power") and s.get("weight_kg"):
        return s["power"] / s["weight_kg"]
    if mid == "pct_ftp" and s.get("power") and s.get("ftp"):
        return s["power"] / s["ftp"] * 100
    if mid == "target_delta" and s.get("power") is not None and s.get("target_w"):
        return s["power"] - s["target_w"]
    if mid == "kcal" and s.get("work_kj") and s.get("sport") == "row":
        return rowing.kcal_total(s["work_kj"] * 1000, s.get("elapsed", 0))     # como o monitor Concept2
    return None


def formatted(mid: str, s: dict) -> str:
    v = value(mid, s)
    if v is None:
        return "—"
    if mid in ("balance", "avg_balance"):
        return f"{v:.0f}/{100 - v:.0f}"
    if mid in ("torque_eff", "pedal_smooth"):
        lv, rv = v
        return "/".join("—" if x is None else f"{x:.0f}" for x in (lv, rv))
    if mid in ("pace_500", "avg_pace_500", "split_500"):
        return rowing.pace_text(v)
    if mid in ("pace_km", "avg_pace_km"):
        return f"{int(v // 60)}:{int(v % 60):02d}"
    if mid in ("elapsed", "block_left"):
        v = int(v)
        return f"{v // 3600}:{v % 3600 // 60:02d}:{v % 60:02d}" if v >= 3600 else f"{v // 60}:{v % 60:02d}"
    if isinstance(v, float):
        return f"{v:.1f}" if mid in ("speed", "avg_speed", "wkg", "distance", "incline", "grade", "dps") else f"{v:.0f}"
    return str(v)
