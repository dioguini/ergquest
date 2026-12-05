"""Escrita de ficheiros .fit de atividade (Garmin FIT), para Strava, Garmin Connect e TrainingPeaks.

Uma atividade = um desporto = um ficheiro. Mensagens escritas, por ordem:
file_id, event (início), record (uma por amostra, 1 Hz), event (fim), lap,
session e activity. Valores em falta ficam com o "inválido" do tipo base, como
manda a especificação. Coordenadas em semicírculos; tempos FIT contam a partir
de 1989-12-31 00:00 UTC.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

FIT_EPOCH = 631065600

# tipos base: (código, formato struct, valor inválido)
ENUM, UINT8, UINT16, SINT16, UINT32, SINT32, UINT32Z = (
    (0x00, "B", 0xFF), (0x02, "B", 0xFF), (0x84, "H", 0xFFFF), (0x83, "h", 0x7FFF),
    (0x86, "I", 0xFFFFFFFF), (0x85, "i", 0x7FFFFFFF), (0x8C, "I", 0))

SPORTS = {  # modalidade → (sport, sub_sport) do perfil FIT
    "bike": (2, 58),       # cycling / virtual_activity
    "bike_indoor": (2, 6),  # cycling / indoor_cycling (sem mundo)
    "run": (1, 1),          # running / treadmill
    "row": (15, 14),        # rowing / indoor_rowing
    "gym": (10, 20),        # training / strength_training
}

_CRC = (0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
        0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400)


def crc16(data: bytes, crc: int = 0) -> int:
    for byte in data:
        tmp = _CRC[crc & 0xF]
        crc = (crc >> 4) & 0x0FFF
        crc = crc ^ tmp ^ _CRC[byte & 0xF]
        tmp = _CRC[crc & 0xF]
        crc = (crc >> 4) & 0x0FFF
        crc = crc ^ tmp ^ _CRC[(byte >> 4) & 0xF]
    return crc


def fit_time(unix_s: float) -> int:
    return int(unix_s) - FIT_EPOCH


def semicircles(deg: float) -> int:
    return int(round(deg * (2 ** 31) / 180.0))


@dataclass
class Sample:
    """Uma amostra de 1 Hz. Tudo opcional menos o tempo (unix, segundos)."""
    t: float
    power_w: float | None = None
    hr_bpm: int | None = None
    cadence: float | None = None
    speed_mps: float | None = None
    distance_m: float | None = None
    altitude_m: float | None = None
    grade_pct: float | None = None
    lat: float | None = None
    lon: float | None = None
    balance_left: float | None = None      # % da perna esquerda (pedais de dois lados)
    te_left: float | None = None           # eficácia de binário (%)
    te_right: float | None = None
    ps_left: float | None = None           # suavidade da pedalada (%)
    ps_right: float | None = None
    ps_combined: float | None = None       # suavidade das duas pernas juntas (medidores que não as separam)


RECORD_FIELDS = [  # (n.º do campo, tipo, função que dá o valor bruto)
    (253, UINT32, lambda s: fit_time(s.t)),
    (0, SINT32, lambda s: semicircles(s.lat) if s.lat is not None else None),
    (1, SINT32, lambda s: semicircles(s.lon) if s.lon is not None else None),
    (2, UINT16, lambda s: int(round((s.altitude_m + 500) * 5)) if s.altitude_m is not None else None),
    (3, UINT8, lambda s: int(s.hr_bpm) if s.hr_bpm else None),
    (4, UINT8, lambda s: int(round(s.cadence)) if s.cadence is not None else None),
    (5, UINT32, lambda s: int(round(s.distance_m * 100)) if s.distance_m is not None else None),
    (6, UINT16, lambda s: int(round(s.speed_mps * 1000)) if s.speed_mps is not None else None),
    (7, UINT16, lambda s: int(round(s.power_w)) if s.power_w is not None else None),
    (9, SINT16, lambda s: int(round(s.grade_pct * 100)) if s.grade_pct is not None else None),
    # equilíbrio: 7 bits de percentagem; o bit 0x80 diz que é a contribuição da perna direita
    (30, UINT8, lambda s: (int(round(100 - s.balance_left)) | 0x80) if s.balance_left is not None else None),
    (43, UINT8, lambda s: int(round(s.te_left * 2)) if s.te_left is not None else None),
    (44, UINT8, lambda s: int(round(s.te_right * 2)) if s.te_right is not None else None),
    (45, UINT8, lambda s: int(round(s.ps_left * 2)) if s.ps_left is not None else None),
    (46, UINT8, lambda s: int(round(s.ps_right * 2)) if s.ps_right is not None else None),
    (47, UINT8, lambda s: int(round(s.ps_combined * 2)) if s.ps_combined is not None else None),
]


class _Writer:
    def __init__(self):
        self.body = bytearray()
        self.defs: dict[int, tuple] = {}

    def define(self, local: int, global_num: int, fields: list[tuple[int, tuple]]) -> None:
        self.body += bytes([0x40 | local, 0, 0]) + struct.pack("<HB", global_num, len(fields))
        for num, (base, fmt, _inv) in fields:
            self.body += bytes([num, struct.calcsize(fmt), base])
        self.defs[local] = tuple(fields)

    def data(self, local: int, values: list) -> None:
        self.body += bytes([local])
        for (_num, (_base, fmt, inv)), v in zip(self.defs[local], values):
            if v is None:
                v = inv
            lo, hi = {"B": (0, 0xFF), "H": (0, 0xFFFF), "h": (-0x8000, 0x7FFF), "I": (0, 0xFFFFFFFF),
                      "i": (-0x80000000, 0x7FFFFFFF)}[fmt]
            self.body += struct.pack("<" + fmt, min(max(int(v), lo), hi))

    def file(self) -> bytes:
        header = struct.pack("<BBHI4s", 14, 0x20, 2132, len(self.body), b".FIT")
        header += struct.pack("<H", crc16(header))
        out = header + bytes(self.body)
        return out + struct.pack("<H", crc16(out))


def write_activity(path: str | Path, sport: str, samples: list[Sample], name_hint: str = "") -> Path:
    """Escreve a atividade. `sport`: bike, bike_indoor, run, row, gym."""
    if not samples:
        raise ValueError("uma atividade precisa de pelo menos uma amostra")
    sport_id, sub_id = SPORTS[sport]
    t0, t1 = samples[0].t, samples[-1].t
    elapsed_ms = int(round((t1 - t0) * 1000))
    dist = max((s.distance_m for s in samples if s.distance_m is not None), default=None)
    powers = [s.power_w for s in samples if s.power_w is not None]
    hrs = [s.hr_bpm for s in samples if s.hr_bpm]
    ascent = sum(max(0.0, b.altitude_m - a.altitude_m) for a, b in zip(samples, samples[1:])
                 if a.altitude_m is not None and b.altitude_m is not None)
    w = _Writer()
    # file_id: activity, fabricante "development" (255)
    w.define(0, 0, [(0, ENUM), (1, UINT16), (2, UINT16), (3, UINT32Z), (4, UINT32)])
    w.data(0, [4, 255, 1, 1, fit_time(t0)])
    # event: início e fim do cronómetro
    w.define(1, 21, [(253, UINT32), (0, ENUM), (1, ENUM)])
    w.data(1, [fit_time(t0), 0, 0])                      # timer / start
    w.define(2, 20, [(n, typ) for n, typ, _ in RECORD_FIELDS])
    for s in samples:
        w.data(2, [fn(s) for _n, _t, fn in RECORD_FIELDS])
    w.data(1, [fit_time(t1), 0, 4])                      # timer / stop_all
    # lap
    w.define(3, 19, [(253, UINT32), (2, UINT32), (7, UINT32), (8, UINT32), (9, UINT32), (25, ENUM), (0, ENUM), (1, ENUM)])
    w.data(3, [fit_time(t1), fit_time(t0), elapsed_ms, elapsed_ms,
               int(round(dist * 100)) if dist is not None else None, sport_id, 9, 1])
    # session
    w.define(4, 18, [(253, UINT32), (2, UINT32), (7, UINT32), (8, UINT32), (9, UINT32), (5, ENUM), (6, ENUM),
                     (0, ENUM), (1, ENUM), (25, UINT16), (26, UINT16), (20, UINT16), (16, UINT8), (22, UINT16)])
    w.data(4, [fit_time(t1), fit_time(t0), elapsed_ms, elapsed_ms, int(round(dist * 100)) if dist is not None else None,
               sport_id, sub_id, 8, 1, 0, 1, int(round(sum(powers) / len(powers))) if powers else None,
               int(round(sum(hrs) / len(hrs))) if hrs else None, int(round(ascent)) if ascent else None])
    # activity
    w.define(5, 34, [(253, UINT32), (0, UINT32), (1, UINT16), (2, ENUM), (3, ENUM), (4, ENUM)])
    w.data(5, [fit_time(t1), elapsed_ms, 1, 0, 26, 1])
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(w.file())
    return p
