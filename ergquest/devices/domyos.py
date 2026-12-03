"""Remos Domyos com Bluetooth (como a Rowing 500B): protocolo próprio.

Factos do protocolo (documentados publicamente por quem o estudou; aqui
reimplementados de raiz):

* Serviço tipo "UART" `49535343-fe7d-…`: escreve-se numa característica e as
  respostas chegam por notificação noutra.
* Cada trama começa por 0xF0 e termina com uma soma de controlo (a soma dos
  bytes anteriores, & 0xFF). As escritas vão em pedaços de 20 bytes, sem resposta.
* Ao ligar envia-se uma sequência de arranque; depois a máquina só manda o
  estado quando é consultada (`f0 ac 9c`, cerca de 2 vezes por segundo).
* O estado tem 26 bytes: remadas, ritmo por 500 m, voga, kcal, distância,
  nível de resistência (1–15) e FC. Não há potência: calcula-se do ritmo com a
  fórmula da Concept2.
* A resistência muda-se com uma trama `f0 ad …` com o nível no byte 10.

Ainda não testado numa máquina real: os testes do atleta confirmam (ou
afinam) os campos. O banco de testes grava as tramas para isso.
"""
from __future__ import annotations

import struct

from ..training.rowing import watts_from_pace
from .ble import Reading

SVC = "49535343-fe7d-4ae5-8fa9-9fafd205e455"
CH_WRITE = "49535343-8841-43f4-a8d4-ecbe34729bb3"
CH_NOTIFY = "49535343-1e4d-4bd9-ba61-23c647249616"
LEVEL_MIN, LEVEL_MAX = 1, 15
MTU = 20
POLL_S = 0.5


def checksum(body: bytes) -> int:
    return sum(body) & 0xFF


def frame(body: bytes) -> bytes:
    return bytes(body) + bytes([checksum(body)])


def valid(packet: bytes) -> bool:
    return len(packet) >= 3 and packet[0] == 0xF0 and packet[-1] == checksum(packet[:-1])


POLL = frame(b"\xf0\xac")                             # f0 ac 9c
INIT = [frame(bytes(b)) for b in ((0xF0, 0xC8, 0x01), (0xF0, 0xC9), (0xF0, 0xA3), (0xF0, 0xA4),
                                  (0xF0, 0xA5), (0xF0, 0xAB), (0xF0, 0xC4, 0x03))]


def cmd_resistance(level: int) -> bytes:
    lv = max(LEVEL_MIN, min(LEVEL_MAX, int(level)))
    body = bytearray([0xF0, 0xAD] + [0xFF] * 20)
    body[10] = lv
    body[17] = 0x00
    body[18] = 0x01
    return frame(bytes(body))


def chunks(payload: bytes, size: int = MTU) -> list[bytes]:
    return [payload[i:i + size] for i in range(0, len(payload), size)]


def parse_status(packet: bytes) -> Reading | None:
    """Trama de estado de 26 bytes → leitura (potência pela Concept2). Outras tramas: None."""
    p = bytes(packet)
    if len(p) != 26 or p[0] != 0xF0:
        return None
    strokes = (p[2] << 8) | p[3]
    raw_pace = (p[6] << 8) | p[7]
    spm = p[9]
    pace = float(raw_pace) if 0 < raw_pace < 65000 and spm > 0 else None
    level = p[14] if LEVEL_MIN <= p[14] <= LEVEL_MAX else None
    w = watts_from_pace(pace)
    r = Reading(power_w=round(w, 1) if w else (0.0 if spm == 0 else None), cadence=float(spm),
                speed_mps=500 / pace if pace else 0.0, distance_m=((p[12] << 8) | p[13]) / 10.0,
                hr_bpm=p[18] or None, stroke_count=strokes, pace_s_500m=pace,
                extra={"kcal": (p[10] << 8) | p[11], "resistance": level, "estimated": True})
    return r


def build_status(strokes: int = 0, pace_s: float | None = None, spm: int = 0, kcal: int = 0,
                 distance_dm: int = 0, level: int = 1, hr: int = 0) -> bytes:
    """Monta uma trama de estado (testes e simulador)."""
    p = bytearray(26)
    p[0], p[1] = 0xF0, 0xBC
    p[2:4] = struct.pack(">H", strokes & 0xFFFF)
    p[6:8] = struct.pack(">H", int(pace_s) if pace_s else 0)
    p[9] = spm & 0xFF
    p[10:12] = struct.pack(">H", kcal & 0xFFFF)
    p[12:14] = struct.pack(">H", distance_dm & 0xFFFF)
    p[14] = level & 0xFF
    p[18] = hr & 0xFF
    p[25] = checksum(bytes(p[:25]))
    return bytes(p)


def looks_like(name: str | None, services: list[str] | None = None) -> bool:
    n = (name or "").upper()
    return SVC in {s.lower() for s in services or []} or n.startswith("DOMYOS")
