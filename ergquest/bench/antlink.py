"""ANT+ no banco de testes: antena USB real (pyusb + libusb) ou simulada.

A antena ouve três canais em modo "qualquer aparelho": rolo (FE-C),
frequência cardíaca e potência. Quando um canal apanha um aparelho, pede-se
à antena o número dele, para o identificar ("ANT+ FE-C 12345"). O rolo
recebe ERG e declive por mensagens confirmadas (páginas 0x31 e 0x33).
"""
from __future__ import annotations

import struct
import threading
import time

from ..devices import ant, pedals, sim
from ..devices.hub import Device, Kind

CHANNELS = ("fe-c", "hr", "power")                 # canal 0, 1, 2
KIND_OF = {"fe-c": Kind.TRAINER, "hr": Kind.HEART_RATE, "power": Kind.POWER_METER}
EVENT_NAMES = {0x01: "canal sem aparelho (a procurar)", 0x02: "aparelho perdido", 0x07: "canal fechado",
               0x08: "procura terminada", 0x03: "transmissão OK", 0x05: "transmissão confirmada",
               0x06: "transmissão falhou"}


def ant_libraries() -> tuple[bool, str]:
    try:
        import usb.core  # noqa: F401
    except ImportError:
        return False, "falta o pyusb: pip install -r requirements-bench.txt"
    if ant.usb_backend() is None:
        return True, "sem libusb-package (no Windows é preciso)"
    return True, "ok"


class UsbStickIO:
    """Entrada/saída da antena USB (ANTUSB2 / ANTUSB-m)."""

    def __init__(self):
        import usb.core
        import usb.util
        self.usb = usb
        self.dev = ant.find_stick()
        if self.dev is None:
            raise RuntimeError("antena ANT+ não encontrada (ligada? controlador WinUSB instalado com o Zadig?)")
        try:
            self.dev.set_configuration()
        except usb.core.USBError as err:
            raise RuntimeError(f"a antena existe mas não abre ({err}); confirma o controlador WinUSB no Zadig e "
                               "fecha outras apps que a estejam a usar") from err
        intf = self.dev.get_active_configuration()[(0, 0)]
        self.ep_out = usb.util.find_descriptor(intf, custom_match=lambda e: not e.bEndpointAddress & 0x80)
        self.ep_in = usb.util.find_descriptor(intf, custom_match=lambda e: e.bEndpointAddress & 0x80)
        self.name = f"antena USB {self.dev.idVendor:04x}:{self.dev.idProduct:04x}"

    def write(self, frame: bytes) -> None:
        self.ep_out.write(frame, timeout=1000)

    def read(self, timeout_ms: int = 200) -> bytes:
        try:
            return bytes(self.ep_in.read(64, timeout=timeout_ms))
        except self.usb.core.USBTimeoutError:
            return b""
        except self.usb.core.USBError as err:
            if "timed out" in str(err).lower() or getattr(err, "errno", None) in (110, 10060):
                return b""
            raise

    def close(self) -> None:
        try:
            self.usb.util.dispose_resources(self.dev)
        except Exception:
            pass


class SimStickIO:
    """Antena simulada: um rolo FE-C (n.º 23456), uma banda (n.º 34567) e pedais de potência (n.º 45678) a 4 Hz."""

    name = "antena simulada"

    def __init__(self):
        self.out: list[bytes] = []
        self.open_channels: set[int] = set()
        self.target_w: float | None = None
        self.grade = 0.0
        self.n = 0
        self.acc = 0
        self.cal_pending = False
        self.lock = threading.Lock()

    def write(self, frame: bytes) -> None:
        msgs, _ = ant.parse_messages(frame)
        for mid, p in msgs:
            with self.lock:
                if mid == ant.MSG_RESET:
                    self.out.append(ant.message(ant.MSG_STARTUP, b"\x00"))
                elif mid == ant.MSG_OPEN:
                    self.open_channels.add(p[0])
                    self.out.append(ant.message(ant.MSG_EVENT, bytes([p[0], mid, 0])))
                elif mid == ant.MSG_REQUEST and p[1] == ant.MSG_CHANNEL_ID:
                    num, typ = {0: (23456, 17), 1: (34567, 120), 2: (45678, 11)}[p[0]]
                    self.out.append(ant.message(ant.MSG_CHANNEL_ID, struct.pack("<BHBB", p[0], num, typ, 5)))
                elif mid == ant.MSG_ACK:
                    page = p[1:9]
                    if page[0] == 0x31:
                        self.target_w = struct.unpack_from("<H", page, 6)[0] / 4
                    elif page[0] == 0x01 and page[1] == pedals.ANT_CAL_REQUEST:
                        self.cal_pending = True
                    elif page[0] == 0x33:
                        self.target_w = None
                        self.grade = struct.unpack_from("<H", page, 5)[0] / 100 - 200
                    self.out.append(ant.message(ant.MSG_EVENT, bytes([p[0], 0x01, 0x05])))
                else:
                    ch = p[0] if p else 0
                    self.out.append(ant.message(ant.MSG_EVENT, bytes([ch, mid, 0])))

    def read(self, timeout_ms: int = 200) -> bytes:
        time.sleep(min(timeout_ms, 250) / 1000)
        with self.lock:
            self.n += 1
            if 0 in self.open_channels:
                w = int(self.target_w if self.target_w is not None else 170 + 10 * self.grade)
                page = sim.ant_fec_general(25, 9.5) if self.n % 4 == 0 else sim.ant_fec_trainer(w, 90)
                self.out.append(ant.message(ant.MSG_BROADCAST, bytes([0]) + page))
            if 1 in self.open_channels:
                self.out.append(ant.message(ant.MSG_BROADCAST, bytes([1]) + sim.ant_hr(126 + self.n % 5)))
            if 2 in self.open_channels:                  # pedais Assioma Duo simulados (n.º 45678)
                if self.cal_pending:
                    self.cal_pending = False
                    page = bytes([0x01, pedals.ANT_CAL_OK, 0, 0xFF, 0xFF, 0xFF]) + struct.pack("<h", -9)
                elif self.n % 5 == 0:
                    page = pedals.sim_ant_te_ps(78, 80, 22, 24)
                else:
                    w = int((self.target_w if self.target_w is not None else 170 + 10 * self.grade) / 1.04)
                    self.acc += w
                    page = pedals.sim_ant_power(w, 88, 49, self.n, self.acc)
                self.out.append(ant.message(ant.MSG_BROADCAST, bytes([2]) + page))
            data, self.out = b"".join(self.out), []
        return data

    def close(self) -> None:
        pass


class AntManager:
    """Abre os canais, lê em segundo plano e entrega leituras ao banco de testes."""

    def __init__(self, io_factory, key: bytes, on_reading, on_raw, log):
        self.io_factory, self.key = io_factory, key
        self.on_reading, self.on_raw, self.log = on_reading, on_raw, log
        self.io = None
        self.running = False
        self.channels = {i: {"profile": p, "device_number": None, "pages": 0, "last_hex": "", "kind": KIND_OF[p].value,
                             "status": "a procurar", "fe_state": {}, "asked": False} for i, p in enumerate(CHANNELS)}
        self._buffer = b""
        self._thread = None

    # ---------------------------------------------------------------- ciclo
    def start(self) -> None:
        self.io = self.io_factory()
        self.log(f"ANT+: {self.io.name} aberta")
        msgs = ant.setup(list(CHANNELS), key=self.key)
        self.io.write(msgs[0])                          # reset: a antena precisa de meio segundo
        time.sleep(0.6)
        for m in msgs[1:]:
            self.io.write(m)
            time.sleep(0.05)
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self.log("ANT+: canais abertos (rolo FE-C, frequência cardíaca, potência)")

    def stop(self) -> None:
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)
        if self.io:
            try:
                for ch in self.channels:
                    self.io.write(ant.message(ant.MSG_CLOSE, bytes([ch])))
            except Exception:
                pass
            self.io.close()
        self.log("ANT+: antena fechada")

    def _loop(self) -> None:
        while self.running:
            try:
                data = self.io.read(200)
            except Exception as err:
                self.log(f"ANT+: erro de leitura, a parar ({err})")
                self.running = False
                break
            if data:
                msgs, self._buffer = ant.parse_messages(self._buffer + data)
                for mid, p in msgs:
                    self._handle(mid, p)

    # ---------------------------------------------------------------- mensagens
    def device(self, ch: int) -> Device | None:
        c = self.channels[ch]
        if c["device_number"] is None:
            return None
        kind = Kind(c["kind"])
        label = {"fe-c": "FE-C", "hr": "FC", "power": "potência"}[c["profile"]]
        return Device(f"ant-{c['profile']}-{c['device_number']}", f"ANT+ {label} {c['device_number']}", kind, "ant",
                      str(c["device_number"]), controllable=c["profile"] == "fe-c" and kind is Kind.TRAINER)

    def _handle(self, mid: int, p: bytes) -> None:
        if mid in (ant.MSG_BROADCAST, ant.MSG_ACK) and len(p) >= 9:
            ch, page = p[0], p[1:9]
            c = self.channels.get(ch)
            if c is None:
                return
            c["pages"] += 1
            c["last_hex"] = page.hex(" ")
            c["status"] = "a receber"
            if not c["asked"]:
                c["asked"] = True
                self.io.write(ant.request_channel_id(ch))
            if c["profile"] == "fe-c":
                r = ant.decode_fec(page, c["fe_state"])
                if "kind" in c["fe_state"]:
                    c["kind"] = c["fe_state"]["kind"]
            else:
                r = ant.DECODERS[c["profile"]](page)
            dev = self.device(ch)
            self.on_raw(dev.name if dev else f"ANT+ canal {ch}", f"ant:{c['profile']}", page)
            if dev is not None:
                self.on_reading(dev, r)
        elif mid == ant.MSG_CHANNEL_ID and len(p) >= 5:
            ch, num, typ, _trans = struct.unpack_from("<BHBB", p)
            c = self.channels.get(ch)
            if c is not None and num:
                c["device_number"] = num
                self.log(f"ANT+: canal {ch} apanhou o aparelho {num} (tipo {typ})")
        elif mid == ant.MSG_EVENT and len(p) >= 3:
            ch, what, code = p[0], p[1], p[2]
            if what == 0x01 and ch in self.channels:           # evento de rádio
                text = EVENT_NAMES.get(code, f"evento 0x{code:02x}")
                if code in (0x01, 0x02, 0x08):
                    self.channels[ch]["status"] = text
                if code in (0x02, 0x06, 0x08):
                    self.log(f"ANT+: canal {ch}: {text}")
            elif code != 0:
                self.log(f"ANT+: a antena recusou a mensagem 0x{what:02x} no canal {ch} (código {code})")
        elif mid == ant.MSG_STARTUP:
            self.log("ANT+: antena reiniciada")

    # ---------------------------------------------------------------- controlo do rolo
    def erg(self, watts: float) -> None:
        self.io.write(ant.acknowledged(0, ant.page_target_power(watts)))
        self.log(f"ANT+: ERG {watts:.0f} W enviado ao rolo")

    def calibrate(self) -> None:
        ch = CHANNELS.index("power")
        self.io.write(ant.acknowledged(ch, pedals.ant_page_calibration()))
        self.log("ANT+: calibração (zero) pedida aos pedais")

    def grade(self, pct: float) -> None:
        self.io.write(ant.acknowledged(0, ant.page_track_resistance(pct)))
        self.log(f"ANT+: declive {pct:+.1f} % enviado ao rolo")

    def state(self) -> list[dict]:
        out = []
        for ch, c in self.channels.items():
            dev = self.device(ch)
            out.append({"channel": ch, "profile": c["profile"], "device": dev.name if dev else None,
                        "device_number": c["device_number"], "kind": c["kind"], "pages": c["pages"],
                        "last_hex": c["last_hex"], "status": c["status"]})
        return out
