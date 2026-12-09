"""ANT+: antena USB, FE-C (rolo, passadeira, remo), frequência cardíaca, potência e passada.

Mensagens da antena: `A4 | comprimento | id | dados | soma XOR`. Cada sensor é
ouvido num canal configurado com o tipo de dispositivo, o período e a
frequência de rádio do ANT+. As páginas de dados têm 8 bytes; o primeiro diz
a página.

Chave da rede ANT+: todos os aparelhos ANT+ falam numa rede comum, identificada
por uma chave de 8 bytes que a antena recebe ao arrancar. Vem incluída, como nas
outras apps ANT+: o atleta só liga a antena. Para testes pode substituir-se por
`ERGQUEST_ANTPLUS_KEY` (16 hex) ou pelo ficheiro `~/ErgQuest/antplus.key`.
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path

from .ble import Reading

SYNC = 0xA4
# Mensagens
MSG_RESET, MSG_NETWORK_KEY, MSG_ASSIGN, MSG_CHANNEL_ID = 0x4A, 0x46, 0x42, 0x51
MSG_PERIOD, MSG_FREQUENCY, MSG_OPEN, MSG_BROADCAST, MSG_ACK = 0x43, 0x45, 0x4B, 0x4E, 0x4F
MSG_CLOSE, MSG_REQUEST, MSG_EVENT, MSG_STARTUP = 0x4C, 0x4D, 0x40, 0x6F
MSG_UNASSIGN, MSG_SEARCH_TIMEOUT, MSG_ADD_TO_LIST, MSG_CONFIG_LIST = 0x41, 0x44, 0x59, 0x5A
RF_ANTPLUS = 57                                   # 2457 MHz
# Eventos de canal (mensagem 0x40 com id 0x01, terceiro byte)
EVENT_RX_SEARCH_TIMEOUT, EVENT_RX_FAIL, EVENT_CHANNEL_CLOSED, EVENT_RX_FAIL_GO_TO_SEARCH = 0x01, 0x02, 0x07, 0x08
SEARCH_FOREVER = 0xFF                             # procura sem limite de tempo
SEARCH_DEFAULT = 30                               # × 2,5 s = 75 s


@dataclass(frozen=True)
class Profile:
    name: str
    device_type: int
    period: int
    kind: str                                     # hub.Kind


PROFILES = {
    "fe-c": Profile("FE-C", 17, 8192, "trainer"),     # o tipo real (rolo/passadeira/remo) vem da página 0x10
    "hr": Profile("Frequência cardíaca", 120, 8070, "heart_rate"),
    "power": Profile("Potência", 11, 8182, "power_meter"),
    "sdm": Profile("Passada (SDM)", 124, 8134, "footpod"),
    "sc": Profile("Velocidade/cadência", 121, 8086, "speed_cadence"),
}
FE_TYPES = {19: "treadmill", 22: "rower", 25: "trainer"}


# ---------------------------------------------------------------- mensagens
def checksum(frame: bytes) -> int:
    c = 0
    for b in frame:
        c ^= b
    return c


def message(msg_id: int, payload: bytes) -> bytes:
    body = bytes([SYNC, len(payload), msg_id]) + payload
    return body + bytes([checksum(body)])


def parse_messages(buffer: bytes) -> tuple[list[tuple[int, bytes]], bytes]:
    """Separa mensagens completas e válidas; devolve (mensagens, resto por ler)."""
    out, i = [], 0
    while i < len(buffer):
        if buffer[i] != SYNC:
            i += 1
            continue
        if i + 2 >= len(buffer):
            break
        n = buffer[i + 1]
        end = i + 4 + n
        if end > len(buffer):
            break
        frame = buffer[i:end]
        if checksum(frame[:-1]) == frame[-1]:
            out.append((frame[2], frame[3:3 + n]))
            i = end
        else:
            i += 1
    return out, buffer[i:]


KEY_FILE = Path.home() / "ErgQuest" / "antplus.key"
ANT_PLUS_NETWORK_KEY = bytes((0xB9, 0xA5, 0x21, 0xFB, 0xBD, 0x72, 0xC3, 0x45))   # rede ANT+


def _parse_key(raw: str) -> bytes | None:
    raw = raw.replace(" ", "").replace(",", "").replace("0x", "").strip()
    try:
        return bytes.fromhex(raw) if len(raw) == 16 else None
    except ValueError:
        return None


def network_key(key_file: Path | None = None) -> bytes:
    """A chave da rede ANT+: a incluída, salvo se a variável de ambiente ou o ficheiro local a substituírem."""
    k = _parse_key(os.environ.get("ERGQUEST_ANTPLUS_KEY", ""))
    if k is None:
        f = key_file or KEY_FILE
        if f.exists():
            k = _parse_key(f.read_text(encoding="utf-8"))
    return k or ANT_PLUS_NETWORK_KEY


def save_network_key(text: str, key_file: Path | None = None) -> bytes:
    """Valida e guarda a chave (8 bytes em hexadecimal) só neste computador."""
    k = _parse_key(text)
    if k is None:
        raise ValueError("a chave ANT+ tem 8 bytes: 16 dígitos hexadecimais")
    f = key_file or KEY_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(k.hex(), encoding="utf-8")
    return k


def request_channel_id(channel: int) -> bytes:
    """Pede à antena o número e o tipo do aparelho que o canal apanhou."""
    return message(MSG_REQUEST, bytes([channel, MSG_CHANNEL_ID]))


def parse_channel_id(payload: bytes) -> tuple[int, int, int] | None:
    """Resposta 0x51: (canal, número do aparelho, tipo). O bit 7 do tipo é o de
    emparelhamento. Número 0 = o canal ainda não encontrou ninguém."""
    if len(payload) < 4:
        return None
    return payload[0], struct.unpack_from("<H", payload, 1)[0], payload[3] & 0x7F


def open_channel(channel: int, profile: Profile, device_number: int = 0, network: int = 0,
                 exclude: tuple[int, ...] = (), search_timeout: int | None = None) -> list[bytes]:
    """Sequência para abrir um canal escravo para um perfil (device_number 0 = o primeiro que aparecer).

    `exclude`: números de aparelho a ignorar na procura (lista de exclusão, até 4).
    Serve para o canal de potência não se agarrar ao rolo, que também emite como
    medidor de potência com o mesmo número, e encontrar os pedais."""
    out = [
        message(MSG_ASSIGN, bytes([channel, 0x00, network])),
        message(MSG_CHANNEL_ID, struct.pack("<BHBB", channel, device_number, profile.device_type, 0)),
    ]
    if exclude:
        for i, number in enumerate(exclude[:4]):
            out.append(message(MSG_ADD_TO_LIST, struct.pack("<BHBBB", channel, number, profile.device_type, 0, i)))
        out.append(message(MSG_CONFIG_LIST, bytes([channel, min(len(exclude), 4), 1])))
    out += [
        message(MSG_PERIOD, struct.pack("<BH", channel, profile.period)),
        message(MSG_FREQUENCY, bytes([channel, RF_ANTPLUS])),
    ]
    if search_timeout is not None:
        out.append(message(MSG_SEARCH_TIMEOUT, bytes([channel, search_timeout])))
    out.append(message(MSG_OPEN, bytes([channel])))
    return out


def reopen_channel(channel: int, profile: Profile, device_number: int = 0) -> list[bytes]:
    """Volta a abrir um canal que fechou por ninguém responder (os pedais adormecem
    parados): procura só aquele aparelho e sem limite de tempo."""
    return [message(MSG_UNASSIGN, bytes([channel]))] + open_channel(
        channel, profile, device_number, search_timeout=SEARCH_FOREVER)


def setup(profiles: list[str], key: bytes | None = None) -> list[bytes]:
    """Tudo o que se envia à antena para ouvir estes perfis."""
    key = key or network_key()
    msgs = [message(MSG_RESET, b"\x00"), message(MSG_NETWORK_KEY, bytes([0]) + key)]
    for ch, name in enumerate(profiles):
        msgs += open_channel(ch, PROFILES[name])
    return msgs


# ---------------------------------------------------------------- páginas
TRAINER_STATUS = {0: "ok", 1: "a aguardar potência", 2: "calibração necessária", 3: "calibração em curso"}


def decode_fec(page: bytes, state: dict | None = None) -> Reading:
    """FE-C: 0x10 dados gerais, 0x19 rolo, 0x16 remo, 0x13 passadeira, 0x01/0x02 calibração.

    Valores "inválidos" da norma (0xFF, 0xFFFF, potência 0x0FFF) ficam None."""
    state = state if state is not None else {}
    p = page[0]
    r = Reading()
    if p == 0x10:
        fe = page[1] & 0x1F
        state["kind"] = FE_TYPES.get(fe, "trainer")
        r.elapsed_s = page[2] // 4
        speed = struct.unpack_from("<H", page, 4)[0]
        r.speed_mps = speed / 1000 if speed != 0xFFFF else None
        r.hr_bpm = page[6] if page[6] not in (0, 0xFF) else None
        r.extra["fe_type"] = state["kind"]
        r.extra["fe_state"] = (page[7] >> 4) & 0x07
    elif p == 0x19:
        r.extra["event_count"] = page[1]
        r.cadence = page[2] if page[2] != 0xFF else None
        power = page[5] | (page[6] & 0x0F) << 8
        r.power_w = power if power != 0x0FFF else None
        status = (page[6] >> 4) & 0x0F
        r.extra["trainer_status"] = status
        r.extra["calibration_needed"] = bool(status & 0x01)
    elif p == 0x16:
        r.stroke_count = page[3]
        r.cadence = page[4] if page[4] != 0xFF else None
        power = struct.unpack_from("<H", page, 5)[0]
        r.power_w = power if power != 0xFFFF else None
    elif p == 0x13:
        r.cadence = page[4] if page[4] != 0xFF else None
    elif p == 0x02:
        r.extra["calibration_progress"] = decode_calibration_progress(page)
    elif p == 0x01:
        r.extra["calibration_result"] = decode_calibration_response(page)
    return r


def decode_calibration_progress(page: bytes) -> dict:
    """FE-C página 2: estado do spindown em curso."""
    temp, target = page[3], struct.unpack_from("<H", page, 6)[0]
    out = {"spindown_pending": bool(page[1] & 0x80), "zero_offset_pending": bool(page[1] & 0x40)}
    if temp != 0xFF:
        out["temperature_c"] = temp * 0.5 - 25
    if target != 0xFFFF:
        out["target_speed_mps"] = target / 1000
    return out


def decode_calibration_response(page: bytes) -> dict:
    """FE-C página 1 enviada pelo rolo: resultado da calibração."""
    t = struct.unpack_from("<H", page, 6)[0]
    return {"success": bool(page[1] & 0x80), "spindown_time_ms": t if t != 0xFFFF else None}


def decode_hr(page: bytes) -> Reading:
    """Frequência cardíaca no último byte (o bit 7 do 1.º byte é o «toggle» da página).
    0 e 0xFF são «ainda não mediu»."""
    hr = page[7]
    return Reading(hr_bpm=hr if hr not in (0, 0xFF) else None)


def decode_power(page: bytes) -> Reading:
    """Perfil de potência: 0x10 potência e equilíbrio, 0x12 binário do pedaleiro,
    0x13 eficácia/suavidade, 0x01 calibração. O contador de eventos vai em
    `extra["event_count"]` para se detetar pedais parados."""
    from . import pedals
    p = page[0]
    if p == 0x10:
        power = struct.unpack_from("<H", page, 6)[0]
        r = Reading(power_w=power if power != 0xFFFF else None, cadence=page[3] if page[3] != 0xFF else None)
        r.extra["event_count"] = page[1]
        bal = pedals.ant_balance(page[2])
        if bal is not None:
            r.extra["balance_left"] = bal
        return r
    if p == 0x12:
        r = Reading(cadence=page[3] if page[3] != 0xFF else None)
        r.extra["event_count"] = page[1]
        r.extra["crank_torque"] = (page[1], struct.unpack_from("<H", page, 6)[0])
        return r
    if p == 0x13:
        r = Reading()
        r.extra["event_count"] = page[1]
        keys = (("te_left", 2), ("te_right", 3), ("ps_combined", 4)) if page[5] == 0xFE else \
            (("te_left", 2), ("te_right", 3), ("ps_left", 4), ("ps_right", 5))
        for key, i in keys:
            v = pedals.ant_half_pct(page[i])
            if v is not None:
                r.extra[key] = v
        return r
    if p == 0x01:
        cal = pedals.ant_calibration(page)
        r = Reading()
        if cal is not None:
            r.extra["calibration"] = cal
        return r
    return Reading()


def torque_from_crank(prev: tuple[int, int] | None, now: tuple[int, int]) -> float | None:
    """Binário médio (N·m) entre duas páginas 0x12: (contador de eventos, binário acumulado em 1/32 N·m)."""
    if prev is None or now is None:
        return None
    events = (now[0] - prev[0]) % 256
    if events == 0:
        return None
    return ((now[1] - prev[1]) % 65536) / (32 * events)


def decode_sdm(page: bytes) -> Reading:
    if page[0] != 0x01:
        return Reading()
    return Reading(speed_mps=(page[4] & 0x0F) + page[5] / 256)


def decode_sc(page: bytes) -> Reading:
    """Sensor de velocidade e cadência combinado: tempos (1/1024 s) e contadores de pedal e roda."""
    crank_t, crank_n, wheel_t, wheel_n = struct.unpack_from("<HHHH", page, 0)
    return Reading(extra={"crank": (crank_n, crank_t), "csc_wheel": (wheel_n, wheel_t)})


DECODERS = {"hr": decode_hr, "power": decode_power, "sdm": decode_sdm, "sc": decode_sc}


# ---------------------------------------------------------------- controlo FE-C
def page_target_power(watts: float) -> bytes:
    """Página 0x31: ERG (0,25 W)."""
    raw = max(0, min(0xFFFF, int(round(watts * 4))))
    return bytes([0x31, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]) + struct.pack("<H", raw)


def page_track_resistance(grade_pct: float, crr: float = 0.004) -> bytes:
    """Página 0x33: simulação de declive (0,01 %, desfasado de −200 %)."""
    raw = max(0, min(0xFFFF, int(round((max(-200.0, min(200.0, grade_pct)) + 200.0) * 100))))
    return bytes([0x33, 0xFF, 0xFF, 0xFF, 0xFF]) + struct.pack("<H", raw) + bytes([max(0, min(254, int(round(crr / 5e-5))))])


def page_basic_resistance(pct: float) -> bytes:
    """Página 0x30: resistência em % (passos de 0,5 %)."""
    return bytes([0x30, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, max(0, min(200, int(round(pct / 0.5))))])


def page_user_config(rider_kg: float, bike_kg: float, wheel_diameter_m: float = 0.7) -> bytes:
    """Página 0x37: peso do atleta e da bicicleta, para o rolo calcular a inércia."""
    user = max(0, min(0xFFFF, int(round(rider_kg / 0.01))))
    bike = max(0, min(0xFFF, int(round(bike_kg / 0.05))))
    diameter = max(0, min(254, int(round(wheel_diameter_m / 0.01))))
    return struct.pack("<BHBBBBB", 0x37, user, 0xFF, ((bike & 0x0F) << 4) | 0x0F, (bike >> 4) & 0xFF, diameter, 0xFF)


def page_calibration_request(spindown: bool = True, zero_offset: bool = False) -> bytes:
    """FE-C página 1: pede calibração ao rolo (spindown e/ou zero)."""
    flags = (0x40 if zero_offset else 0) | (0x80 if spindown else 0)
    return bytes([0x01, flags, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF])


def acknowledged(channel: int, page: bytes) -> bytes:
    return message(MSG_ACK, bytes([channel]) + page[:8].ljust(8, b"\xff"))


# ---------------------------------------------------------------- antena USB (pyusb, opcional)
ANT_VID = 0x0FCF
STICKS = tuple((ANT_VID, pid) for pid in (0x1008, 0x1009, 0x100B, 0x1004))   # ANTUSB2, ANTUSB-m e outras


def usb_backend():
    """O backend libusb: no Windows vem no pacote `libusb-package`."""
    try:
        import libusb_package
        return libusb_package.get_libusb1_backend()
    except ImportError:
        return None


def find_stick():
    """A antena USB ANT+ ligada, ou None. Precisa de `pyusb` (e libusb)."""
    try:
        import usb.core
    except ImportError:
        return None
    backend = usb_backend()
    for vid, pid in STICKS:
        try:
            dev = usb.core.find(idVendor=vid, idProduct=pid, backend=backend)
        except Exception:
            dev = None
        if dev is not None:
            return dev
    try:
        return usb.core.find(idVendor=ANT_VID, backend=backend)          # outra antena da mesma marca
    except Exception:
        return None


class AntStick:
    """Lê e escreve na antena. `poll()` devolve (canal, página) das mensagens recebidas."""

    def __init__(self, dev=None):
        self.dev = dev or find_stick()
        if self.dev is None:
            raise RuntimeError("antena ANT+ não encontrada")
        self.dev.set_configuration()
        cfg = self.dev.get_active_configuration()
        intf = cfg[(0, 0)]
        self.ep_out = next(e for e in intf if not e.bEndpointAddress & 0x80)
        self.ep_in = next(e for e in intf if e.bEndpointAddress & 0x80)
        self.buffer = b""

    def send(self, frames: list[bytes]) -> None:
        for f in frames:
            self.ep_out.write(f)

    def poll(self, timeout_ms: int = 100) -> list[tuple[int, bytes]]:
        try:
            self.buffer += bytes(self.ep_in.read(64, timeout=timeout_ms))
        except Exception:                            # sem dados neste intervalo
            return []
        msgs, self.buffer = parse_messages(self.buffer)
        return [(p[0], p[1:9]) for mid, p in msgs if mid in (MSG_BROADCAST, MSG_ACK) and len(p) >= 9]
