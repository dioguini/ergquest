"""Leitura de ficheiros .fit — o contrário de `fit.py`.

Lê o que o ecrã de atividades precisa: a sessão (desporto, tempos, distância,
médias) e os registos de 1 Hz (potência, FC, cadência, velocidade, altitude,
posição). Aguenta ficheiros de outros aparelhos: cabeçalhos de tempo
comprimido, arquitetura big-endian e campos de programador (saltados).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

from .fit import FIT_EPOCH

# tipo base (sem o bit de "multi-byte") → (formato, tamanho, inválido)
_BASE = {0x00: ("B", 0xFF), 0x01: ("b", 0x7F), 0x02: ("B", 0xFF), 0x03: ("h", 0x7FFF), 0x04: ("H", 0xFFFF),
         0x05: ("i", 0x7FFFFFFF), 0x06: ("I", 0xFFFFFFFF), 0x08: ("f", None), 0x09: ("d", None),
         0x0A: ("B", 0x00), 0x0B: ("H", 0x0000), 0x0C: ("I", 0x00000000), 0x0D: ("B", 0xFF),
         0x0E: ("q", 0x7FFFFFFFFFFFFFFF), 0x0F: ("Q", 0xFFFFFFFFFFFFFFFF), 0x10: ("Q", 0)}

FILE_ID, SESSION, RECORD = 0, 18, 20
SESSION_FIELDS = {253: "timestamp", 2: "start_time", 5: "sport", 6: "sub_sport", 7: "elapsed_ms",
                  8: "timer_ms", 9: "distance_cm", 20: "avg_power", 21: "max_power", 16: "avg_hr",
                  17: "max_hr", 18: "avg_cadence", 22: "ascent_m", 11: "kcal", 34: "np",
                  35: "tss_x10"}
RECORD_FIELDS = {253: "t", 0: "lat", 1: "lon", 2: "alt", 3: "hr", 4: "cad", 5: "dist", 6: "speed",
                 7: "power", 73: "espeed", 78: "ealt"}
SPORT_NAMES = {1: "run", 2: "bike", 15: "row", 10: "gym", 4: "gym"}


class FitReadError(ValueError):
    pass


@dataclass
class FitData:
    start: float | None = None                 # unix (s)
    sport: str | None = None                   # bike, run, row, gym
    session: dict = field(default_factory=dict)
    records: list[dict] = field(default_factory=list)


def read(path: str | Path) -> FitData:
    data = Path(path).read_bytes()
    if len(data) < 12 or data[8:12] != b".FIT":
        raise FitReadError("não é um ficheiro .fit")
    hsize = data[0]
    body = struct.unpack_from("<I", data, 4)[0]
    end = min(len(data), hsize + body)
    pos, defs, last_t = hsize, {}, 0
    out = FitData()
    try:
        while pos < end:
            head = data[pos]
            pos += 1
            if head & 0x80:                                     # tempo comprimido
                local, offset = (head >> 5) & 0x3, head & 0x1F
                t = (last_t & ~0x1F) + offset
                if offset < (last_t & 0x1F):
                    t += 0x20
                last_t = t
                d = defs[local]
                vals, pos = _values(data, pos, d)
                vals.setdefault(253, t)
                _keep(out, d[0], vals)
                continue
            local = head & 0x0F
            if head & 0x40:                                     # definição
                endian = ">" if data[pos + 1] == 1 else "<"
                glob, n = struct.unpack_from(endian + "H", data, pos + 2)[0], data[pos + 4]
                pos += 5
                fields = [tuple(data[pos + 3 * i: pos + 3 * i + 3]) for i in range(n)]
                pos += 3 * n
                dev = 0
                if head & 0x20:
                    nd = data[pos]
                    dev = sum(data[pos + 2 + 3 * i] for i in range(nd))
                    pos += 1 + 3 * nd
                defs[local] = (glob, endian, fields, dev)
                continue
            d = defs[local]
            vals, pos = _values(data, pos, d)
            if 253 in vals:
                last_t = vals[253]
            _keep(out, d[0], vals)
    except (KeyError, IndexError, struct.error) as err:
        if not out.records and not out.session:
            raise FitReadError(f".fit ilegível: {err}") from None
    if out.start is None and out.records:
        out.start = out.records[0]["t"]
    return out


def _values(data: bytes, pos: int, d) -> tuple[dict, int]:
    glob, endian, fields, dev = d
    vals = {}
    for num, size, base in fields:
        raw = data[pos:pos + size]
        pos += size
        spec = _BASE.get(base & 0x1F)
        if spec is None or len(raw) < struct.calcsize(spec[0]):
            continue
        v = struct.unpack_from(endian + spec[0], raw)[0]
        if v == spec[1] or (isinstance(v, float) and v != v):
            continue
        vals[num] = v
    return vals, pos + dev


def _keep(out: FitData, glob: int, vals: dict) -> None:
    if glob == RECORD:
        r = {RECORD_FIELDS[k]: v for k, v in vals.items() if k in RECORD_FIELDS}
        if "t" not in r:
            return
        r["t"] += FIT_EPOCH
        for k in ("lat", "lon"):
            if k in r:
                r[k] = r[k] * 180.0 / 2 ** 31
        if "espeed" in r:
            r["speed"] = r.pop("espeed")
        if "ealt" in r:
            r["alt"] = r.pop("ealt")
        if "alt" in r:
            r["alt"] = r["alt"] / 5.0 - 500
        if "speed" in r:
            r["speed"] /= 1000.0
        if "dist" in r:
            r["dist"] /= 100.0
        out.records.append(r)
    elif glob == SESSION and not out.session:
        s = {SESSION_FIELDS[k]: v for k, v in vals.items() if k in SESSION_FIELDS}
        out.session = s
        if "start_time" in s:
            out.start = s["start_time"] + FIT_EPOCH
        if "sport" in s:
            out.sport = SPORT_NAMES.get(s["sport"], "outro")
    elif glob == FILE_ID and out.start is None and 4 in vals:
        out.start = vals[4] + FIT_EPOCH
