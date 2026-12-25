"""Como cada desporto transforma esforço em movimento, com a carga que leva.

Um mesmo interface para bicicleta, corrida e remo, usado pelo treino (que
caminho encaixa no próximo bloco?), pelos recados (quanto tempo demora?) e
pelo táxi (que esforço exige levar um passageiro de 90 kg ao Castelo?).

`Profile` = [(comprimento_m, declive_%)].
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import physics
from .load import grade_factor

Profile = list[tuple[float, float]]


@dataclass(frozen=True)
class Vehicle:
    id: str
    name: str
    mass_kg: float
    cda: float = physics.DEFAULT_CDA        # bicicleta: área frontal × coef. de arrasto
    crr: float = physics.DEFAULT_CRR        # bicicleta: resistência ao rolamento
    hull: float = 1.0                       # remo: arrasto do casco face a um single
    seats: int = 0                          # lugares para passageiros
    min_v: float = 1.0                      # piso numérico da física (mais baixo em veículos pesados)


ROAD_BIKE = Vehicle("road_bike", "Bicicleta de estrada", 9.0)
CARGO_BIKE = Vehicle("cargo_bike", "Bicicleta de carga", 28.0, cda=0.45, crr=0.006, min_v=0.5)
PEDICAB = Vehicle("pedicab", "Riquexó", 65.0, cda=0.80, crr=0.009, seats=2, min_v=0.3)
SINGLE_SCULL = Vehicle("single", "Barco individual", 14.0)
WATER_TAXI = Vehicle("water_taxi", "Bote-táxi a remos", 110.0, hull=2.2, seats=4)

ROW_K = 2.8             # Concept2: P = 2,8 · v³ para um single com ~90 kg
ROW_REF_MASS = 90.0
RUN_CDA = 0.45          # um corredor de pé
ROW_CDA = 0.60          # o remador e o barco, ao vento


def _air(v: float, head: float) -> float:
    """Remo: a força do vento a mais (o ar parado já está na constante do Concept2)."""
    return 0.5 * physics.RHO * ROW_CDA * ((v + head) * abs(v + head) - v * v) if head else 0.0


@dataclass(frozen=True)
class Bike:
    weight_kg: float
    ftp_w: float
    vehicle: Vehicle = ROAD_BIKE

    def speed(self, watts: float, grade_pct: float, extra_kg: float = 0.0, head: float = 0.0) -> float:
        m = self.weight_kg + self.vehicle.mass_kg + extra_kg
        return physics.speed_from_power(m, self.vehicle.cda, self.vehicle.crr, watts, grade_pct / 100.0, wind=head)

    def speed_at(self, intensity: float, grade_pct: float, extra_kg: float = 0.0, head: float = 0.0,
                 flow: float = 0.0) -> float:
        """`head`: vento contra (m/s, negativo pelas costas); `flow`: corrente a favor (só no remo)."""
        return self.speed(self.ftp_w * intensity, grade_pct, extra_kg, head)


@dataclass(frozen=True)
class Runner:
    weight_kg: float
    threshold_mps: float

    def speed_at(self, intensity: float, grade_pct: float, extra_kg: float = 0.0, head: float = 0.0,
                 flow: float = 0.0) -> float:
        # carregar peso custa na proporção da massa; subir custa pelo fator de Minetti
        load = self.weight_kg / (self.weight_kg + extra_kg)
        v = self.threshold_mps * intensity * load
        return v / grade_factor(grade_pct + physics.wind_grade(v, head, self.weight_kg, RUN_CDA))


@dataclass(frozen=True)
class Rower:
    weight_kg: float
    ftp_w: float
    vehicle: Vehicle = SINGLE_SCULL

    def drag(self, extra_kg: float = 0.0) -> float:
        mass = self.weight_kg + self.vehicle.mass_kg + extra_kg
        return ROW_K * self.vehicle.hull * (mass / ROW_REF_MASS) ** (2 / 3)   # arrasto ∝ área molhada

    def speed_at(self, intensity: float, grade_pct: float = 0.0, extra_kg: float = 0.0, head: float = 0.0,
                 flow: float = 0.0) -> float:
        """A velocidade em relação ao fundo: a do barco na água mais a corrente."""
        w, k = max(0.0, self.ftp_w * intensity), self.drag(extra_kg)
        v = (w / k) ** (1 / 3)
        if head and v > 0:
            lo, hi = 0.0, 2 * v + 1
            for _ in range(24):
                v = (lo + hi) / 2
                lo, hi = (v, hi) if k * v ** 3 + _air(v, head) * v <= w else (lo, v)
        return max(v + flow, 0.3) if flow and v > 0 else v

    def step(self, v: float, watts: float, dt: float, extra_kg: float = 0.0, head: float = 0.0) -> float:
        """A nova velocidade: o barco ganha embalo com os watts e, sem remar, desliza até a água o parar
        (quanto mais pesado, mais tempo leva a embalar e a parar)."""
        mass, k = self.weight_kg + self.vehicle.mass_kg + extra_kg, self.drag(extra_kg)
        n = max(1, math.ceil(dt / 0.1 - 1e-9))
        for _ in range(n):
            drive = min(max(watts, 0.0) / max(v, 0.8), 2.5 * mass)
            v = max(0.0, v + (drive - k * v * v - _air(v, head) - (0.02 * mass if watts <= 0 else 0.0)) / mass * dt / n)
        return v


Mover = Bike | Runner | Rower


def time_for(mover: Mover, profile: Profile, intensity: float, extra_kg: float = 0.0) -> float:
    """Segundos para fazer o perfil a uma intensidade constante (fração do limiar)."""
    return sum(length / max(mover.speed_at(intensity, g, extra_kg), 0.1) for length, g in profile)


def intensity_for(mover: Mover, profile: Profile, seconds: float, extra_kg: float = 0.0) -> float:
    """Intensidade constante necessária para fazer o perfil em `seconds` (bissecção)."""
    lo, hi = 0.05, 3.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if time_for(mover, profile, mid, extra_kg) > seconds:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 3)


WALK_MPS = 1.4    # ~5 km/h: abaixo disto, os passageiros iam mais depressa a pé


def watts_to_hold(bike: Bike, grade_pct: float, speed_mps: float, extra_kg: float = 0.0) -> float:
    """Watts para manter `speed_mps` num declive, com a carga a bordo."""
    veh = bike.vehicle
    return physics.power_required(bike.weight_kg + veh.mass_kg + extra_kg, veh.cda, veh.crr,
                                  speed_mps, grade_pct / 100.0)


def steepest(profile: Profile, window_m: float = 40.0) -> float:
    """A rampa mais dura do perfil, em média móvel de `window_m` (o que se sente).

    Um pico de 10 m no modelo de terreno não é uma rampa: como no rolo, conta
    a média ao longo de alguns metros.
    """
    best, segs = 0.0, list(profile)
    for i in range(len(segs)):
        acc = rise = 0.0
        for length, g in segs[i:]:
            take = min(length, window_m - acc)
            acc += take
            rise += take * g / 100.0
            if acc >= window_m:
                break
        if acc > 0:
            best = max(best, rise / acc * 100.0)
    return best


def distance(profile: Profile) -> float:
    return sum(length for length, _ in profile)


def ascent(profile: Profile) -> float:
    return sum(length * g / 100.0 for length, g in profile if g > 0)


def estimated_load(seconds: float, intensity: float) -> float:
    """TSS aproximada de um esforço constante: h · IF² · 100."""
    return seconds / 3600.0 * intensity ** 2 * 100.0
