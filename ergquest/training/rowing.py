"""Remo: conversões da Concept2 entre ritmo, watts e calorias.

* Potência a partir do ritmo (s/500 m): P = 2,80 / (ritmo/500)³ — o ritmo em
  segundos por metro, ao cubo. É a fórmula que os monitores Concept2 usam.
* Calorias: kcal/h = 4 · P + 300 (a fórmula do monitor Concept2; o termo de
  300 kcal/h é o metabolismo de base que o monitor soma).

Servem para máquinas que não medem potência (como a Domyos 500B, que dá o
ritmo) e para converter treinos entre % da FTP, watts e ritmo.
"""
from __future__ import annotations

C2_K = 2.80


def watts_from_pace(pace_s_500m: float | None) -> float | None:
    if not pace_s_500m or pace_s_500m <= 0 or pace_s_500m > 1200:
        return None
    return C2_K / (pace_s_500m / 500.0) ** 3


def pace_from_watts(watts: float | None) -> float | None:
    if not watts or watts <= 0:
        return None
    return 500.0 * (C2_K / watts) ** (1.0 / 3.0)


def speed_from_pace(pace_s_500m: float | None) -> float:
    return 500.0 / pace_s_500m if pace_s_500m and pace_s_500m > 0 else 0.0


def kcal_per_hour(watts: float) -> float:
    return 4.0 * watts + 300.0


def kcal_total(work_j: float, seconds: float) -> float:
    """Calorias de uma sessão como o monitor da Concept2 (4·W + 300 kcal por hora)."""
    return 4.0 * work_j / 3600.0 + 300.0 * seconds / 3600.0


def watts_from_kcal_per_hour(kcal_h: float) -> float | None:
    return (kcal_h - 300.0) / 4.0 if kcal_h and kcal_h > 300 else None


def pace_text(pace_s_500m: float | None) -> str:
    """112.3 → «1:52.3»; sem ritmo, «—»."""
    if not pace_s_500m or pace_s_500m <= 0 or pace_s_500m > 1200:
        return "—"
    m, s = divmod(pace_s_500m, 60)
    return f"{int(m)}:{s:04.1f}"


def parse_pace(text: str) -> float:
    """«1:52.3» ou «112.3» → segundos por 500 m."""
    t = text.strip().replace(",", ".")
    if ":" in t:
        m, s = t.split(":", 1)
        return int(m) * 60 + float(s)
    return float(t)
