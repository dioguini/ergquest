"""Pedais de potência (Favero Assioma Duo e outros medidores de dois lados).

O que os pedais dão para além da potência e da cadência:

* **equilíbrio esquerda/direita** (% da potência de cada perna);
* **eficácia de binário** (TE) e **suavidade da pedalada** (PS), por perna;
* **calibração (zero)**: com o pedal parado e a pedivela na vertical, mede o
  desvio sem carga. A Favero aconselha fazê-la antes de cada treino;
* **comprimento da pedivela**, que os pedais guardam (é configurado na app da Favero).

Por Bluetooth tudo vem do serviço de potência (Cycling Power, 0x1818): a medição
(0x2A63) e o ponto de controlo (0x2A66). Por ANT+ vem do perfil de potência:
páginas 0x10 (potência e equilíbrio), 0x13 (TE e PS) e 0x01 (calibração).

**Equalização com o rolo (power match):** com os pedais e o KICKR em ERG, o rolo
mede a potência no eixo e os pedais nos pés. Os valores diferem uns watts
(perdas na transmissão e calibrações diferentes). `PowerMatch` corrige o alvo
enviado ao rolo para que sejam os **pedais** a marcar o alvo — o mesmo número
que vai para o .fit e para a carga.
"""
from __future__ import annotations

import struct
from collections import deque
from dataclasses import dataclass, field

from .ble import uuid16

CH_CP_FEATURE = uuid16(0x2A65)
CH_CP_CONTROL = uuid16(0x2A66)

# ponto de controlo do serviço de potência (CPS 1.1)
OP_SET_CRANK_LENGTH, OP_REQUEST_CRANK_LENGTH = 0x04, 0x05
OP_START_OFFSET_COMPENSATION = 0x0C
OP_RESPONSE = 0x20
RESULTS = {0x01: "OK", 0x02: "comando não suportado", 0x03: "parâmetro inválido", 0x04: "falhou"}

PEDAL_KEYS = ("balance_left", "te_left", "te_right", "ps_left", "ps_right", "ps_combined", "torque_nm")


def looks_like(name: str | None) -> bool:
    n = (name or "").upper()
    return n.startswith("ASSIOMA") or "FAVERO" in n


# ---------------------------------------------------------------- Bluetooth
def cmd_offset_compensation() -> bytes:
    return bytes([OP_START_OFFSET_COMPENSATION])


def cmd_request_crank_length() -> bytes:
    return bytes([OP_REQUEST_CRANK_LENGTH])


def parse_control_response(data: bytes) -> dict | None:
    """Resposta do ponto de controlo: {op, ok, texto, offset ou comprimento da pedivela}."""
    if len(data) < 3 or data[0] != OP_RESPONSE:
        return None
    op, res = data[1], data[2]
    out = {"op": op, "ok": res == 0x01, "result": RESULTS.get(res, f"código {res}")}
    if res == 0x01 and op == OP_START_OFFSET_COMPENSATION and len(data) >= 5:
        out["offset"] = struct.unpack_from("<h", data, 3)[0]
    if res == 0x01 and op == OP_REQUEST_CRANK_LENGTH and len(data) >= 5:
        out["crank_mm"] = struct.unpack_from("<H", data, 3)[0] / 2
    return out


def response_text(r: dict) -> str:
    if r["op"] == OP_START_OFFSET_COMPENSATION:
        return f"calibração (zero): {'feita, desvio ' + str(r['offset']) if r['ok'] and 'offset' in r else r['result']}"
    if r["op"] == OP_REQUEST_CRANK_LENGTH:
        return f"pedivela: {str(r['crank_mm']) + ' mm' if r['ok'] and 'crank_mm' in r else r['result']}"
    return f"resposta ao comando 0x{r['op']:02x}: {r['result']}"


# ---------------------------------------------------------------- ANT+
ANT_CAL_REQUEST, ANT_CAL_OK, ANT_CAL_FAIL = 0xAA, 0xAC, 0xAF


def ant_page_calibration() -> bytes:
    """Página 0x01, pedido de calibração geral (zero)."""
    return bytes([0x01, ANT_CAL_REQUEST, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])


def ant_balance(byte: int) -> float | None:
    """Byte 2 da página 0x10: 0xFF = sem dados; bit 7 = o valor é da perna direita."""
    if byte == 0xFF:
        return None
    pct = byte & 0x7F
    return 100 - pct if byte & 0x80 else pct


def ant_half_pct(byte: int) -> float | None:
    return None if byte == 0xFF else byte / 2


def ant_calibration(page: bytes) -> dict | None:
    if page[0] != 0x01 or page[1] not in (ANT_CAL_OK, ANT_CAL_FAIL):
        return None
    ok = page[1] == ANT_CAL_OK
    return {"ok": ok, "offset": struct.unpack_from("<h", page, 6)[0] if ok else None}


# ---------------------------------------------------------------- simulação (testes e banco)
def sim_cps(watts: float, crank: tuple[int, int], left_pct: float = 49.0) -> bytes:
    """Medição CPS como os Assioma Duo: equilíbrio (com referência esquerda) e pedaleiro."""
    flags = 0x0001 | 0x0002 | 0x0020
    return struct.pack("<HhBHH", flags, int(watts), int(round(left_pct * 2)), crank[0] & 0xFFFF, crank[1] & 0xFFFF)


def sim_ant_power(watts: float, cadence: int, left_pct: float | None, count: int, acc: int) -> bytes:
    """Página 0x10; `left_pct` None = sem equilíbrio (0xFF), como no perfil de potência de um rolo."""
    bal = 0xFF if left_pct is None else int(round(left_pct)) & 0x7F
    return struct.pack("<BBBBHH", 0x10, count & 0xFF, bal, cadence, acc & 0xFFFF, int(watts) & 0xFFFF)


def sim_ant_te_ps(te_l: float, te_r: float, ps_l: float, ps_r: float, count: int = 0) -> bytes:
    return bytes([0x13, count & 0xFF, int(te_l * 2), int(te_r * 2), int(ps_l * 2), int(ps_r * 2), 0xFF, 0xFF])


# ---------------------------------------------------------------- equalização com o rolo
@dataclass
class PowerMatch:
    """Corrige o alvo do ERG para que a potência dos pedais (e não a do rolo) bata no alvo.

    Compara as médias dos últimos `window_s` segundos das duas potências e aplica a
    razão rolo/pedais ao alvo, limitada a ±`max_pct` %. Só corrige com o atleta a
    pedalar e com dados suficientes; muda o comando aos poucos (`max_step_w` por vez).
    """
    window_s: int = 30
    max_pct: float = 15.0
    min_w: float = 60.0
    max_step_w: float = 5.0
    _pairs: deque = field(default_factory=lambda: deque(maxlen=120))
    ratio: float = 1.0

    def feed(self, trainer_w: float | None, pedals_w: float | None) -> None:
        if trainer_w is None or pedals_w is None or min(trainer_w, pedals_w) < self.min_w:
            return
        self._pairs.append((trainer_w, pedals_w))
        recent = list(self._pairs)[-self.window_s:]
        if len(recent) >= self.window_s // 2:
            t = sum(a for a, _ in recent) / len(recent)
            p = sum(b for _, b in recent) / len(recent)
            lim = self.max_pct / 100
            self.ratio = min(1 + lim, max(1 - lim, t / p))

    def command(self, target_w: float, last_sent: float | None, target_changed: bool) -> float:
        """Watts a pedir ao rolo. Num alvo novo salta logo; depois corrige aos poucos."""
        want = target_w * self.ratio
        if last_sent is None or target_changed:
            return round(want)
        step = max(-self.max_step_w, min(self.max_step_w, want - last_sent))
        return round(last_sent + step)

    @property
    def offset_w_per_100(self) -> float:
        """Quanto o rolo lê a mais do que os pedais, por cada 100 W."""
        return round((self.ratio - 1) * 100, 1)
