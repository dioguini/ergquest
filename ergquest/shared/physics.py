"""Física da bicicleta: potência ↔ velocidade num declive.

Cliente e servidor usam este mesmo código, por isso calculam exatamente a
mesma velocidade a partir dos mesmos watts. É isto que torna o e-sport justo: no mundo, só a
física decide.
"""
from __future__ import annotations

import math

G = 9.80665
RHO = 1.225           # densidade do ar ao nível do mar, 15 °C
MAX_SPEED_MPS = 30.0  # 108 km/h: travão de segurança numérica
MIN_TRAINER_GRADE = -5.0
MAX_TRAINER_GRADE = 25.0
MAX_WIND_GRADE = 4.0

# Valores por omissão de uma bicicleta de estrada com o ciclista nas manetes.
DEFAULT_CDA = 0.32
DEFAULT_CRR = 0.004
BIKE_KG = 9.0
STEP_S = 0.1                 # passo interno: o arranque sai igual com 4 ou com 1 medida por segundo
MAX_THRUST = 0.45            # a força máxima na roda, em fração do peso total (pernas, mudança e aderência)

# Transmissão de estrada (50/34 × 11–34) e roda de 700×28: metros por volta de pedal, da mais leve à mais dura.
WHEEL_M = 2.12
DEV_MIN, DEV_MAX = 34 / 34 * WHEEL_M, 50 / 11 * WHEEL_M
SPIN_FULL, SPIN_OUT = 112.0, 126.0      # na mudança mais dura, daqui para cima as pernas já não acompanham


def power_required(mass_kg: float, cda: float, crr: float, v: float, grade: float, wind: float = 0.0) -> float:
    """Potência (W) para manter `v` m/s num declive `grade` (fração), com `wind` m/s de vento contra
    (negativo: pelas costas)."""
    theta = math.atan(grade)
    f_grav = mass_kg * G * math.sin(theta)
    f_roll = mass_kg * G * crr * math.cos(theta)
    f_aero = 0.5 * RHO * cda * (v + wind) * abs(v + wind)
    return (f_grav + f_roll + f_aero) * v


def step_velocity(mass_kg: float, cda: float, crr: float, v: float, watts: float,
                  grade: float, dt: float, min_v: float = 1.0, wind: float = 0.0) -> float:
    """Integra um passo de `dt` segundos e devolve a nova velocidade.

    v_eff tem um mínimo (1 m/s por omissão) para evitar a força
    infinita no arranque. Com cargas pesadas (riquexó com passageiros) esse
    mínimo faz parar em rampas que na realidade se sobem devagar: aí usa-se
    `min_v` mais baixo.

    O passo parte-se em bocados de 0,1 s: a força é watts ÷ velocidade, e num passo
    de 1 s o arranque saía com a força do primeiro instante (de 0 a 21 km/h num segundo).
    A força nunca passa do que as pernas e o pneu conseguem dar.
    """
    n = max(1, math.ceil(dt / STEP_S - 1e-9))
    h = dt / n
    for _ in range(n):
        v_eff = max(v, min_v)
        f_drive = min(watts / v_eff, MAX_THRUST * mass_kg * G)
        f_resist = power_required(mass_kg, cda, crr, v_eff, grade, wind) / v_eff
        v = min(max(v + (f_drive - f_resist) / mass_kg * h, 0.0), MAX_SPEED_MPS)
    return v


def pedalling(v: float, watts: float, grade_pct: float = 0.0, low: float = 1.0) -> tuple[float, float]:
    """(cadência, watts que chegam à roda) de quem pedala a `watts` à velocidade `v`, sem sensor.

    O ciclista escolhe a mudança: ~88 rpm em plano, menos a subir. Na mudança mais leve,
    numa rampa forte, a cadência cai com a velocidade; na mais dura, a descer depressa,
    as pernas deixam de acompanhar (dos 65 aos 72 km/h) e vai-se a rolar, sem pedalar.
    `low`: mudanças mais leves (o riquexó: 0,6).
    """
    if watts <= 0:
        return 0.0, 0.0
    want = max(70.0, 88.0 - 1.6 * max(0.0, grade_pct))
    dev = min(DEV_MAX, max(DEV_MIN * low, v * 60.0 / want))
    cad = v * 60.0 / dev
    if cad >= SPIN_OUT:
        return 0.0, 0.0
    part = 1.0 if cad <= SPIN_FULL else (SPIN_OUT - cad) / (SPIN_OUT - SPIN_FULL)
    return max(cad, 30.0), watts * part


def load_grade(grade_pct: float, v: float, mass_kg: float, cda: float, crr: float, base_kg: float) -> float:
    """O declive (%) a somar no rolo para sentir a carga e o veículo.

    O rolo só conhece o atleta com a bicicleta de estrada (`base_kg`): o peso a mais
    na rampa, os pneus e o ar de um riquexó chegam-lhe como declive.
    """
    g = grade_pct / 100.0
    extra = (mass_kg / base_kg - 1.0) * g
    extra += (mass_kg * crr - base_kg * DEFAULT_CRR) / base_kg
    extra += 0.5 * RHO * (cda - DEFAULT_CDA) * v * v / (base_kg * G)
    return extra * 100.0


def wind_grade(v: float, wind: float, mass_kg: float, cda: float = DEFAULT_CDA) -> float:
    """O declive (%) que pesa o mesmo que o vento: é assim que o rolo (ou a passadeira) o faz sentir."""
    if not wind:
        return 0.0
    g = 0.5 * RHO * cda * ((v + wind) * abs(v + wind) - v * v) / (mass_kg * G) * 100.0
    return min(max(g, -MAX_WIND_GRADE), MAX_WIND_GRADE)


def trainer_grade(route_grade_pct: float, difficulty: float = 1.0, extra_pct: float = 0.0) -> float:
    """Declive a enviar ao rolo (a velocidade no mundo usa sempre o declive real)."""
    g = route_grade_pct * difficulty + extra_pct
    return min(max(g, MIN_TRAINER_GRADE), MAX_TRAINER_GRADE)


def speed_from_power(mass_kg: float, cda: float, crr: float, watts: float,
                     grade: float, tol: float = 0.01, wind: float = 0.0) -> float:
    """Velocidade de equilíbrio para uma potência constante (bissecção)."""
    if watts <= 0 and grade >= -crr:
        return 0.0                       # sem pedalar, só a descer é que se anda
    lo, hi = 0.0, MAX_SPEED_MPS
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if power_required(mass_kg, cda, crr, mid, grade, wind) <= watts:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return (lo + hi) / 2.0
