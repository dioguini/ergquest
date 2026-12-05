"""ANT+ no banco de testes: antena USB real (pyusb + libusb) ou simulada.

A antena ouve três canais em modo "qualquer aparelho": rolo (FE-C),
frequência cardíaca e potência. Quando um canal apanha um aparelho, pede-se
à antena o número dele, para o identificar ("ANT+ FE-C 12345"). O rolo
recebe ERG e declive por mensagens confirmadas (páginas 0x31 e 0x33).

**Rolo + pedais:** um rolo FE-C (como o KICKR) também emite como medidor de
potência, com o mesmo número. Se o canal de potência apanhar o rolo, abre-se
um 4.º canal de potência que o exclui: é esse que encontra os pedais.

**Pedais parados:** se o contador de eventos não mudar em 3 s, a potência e a
cadência passam a zero (a norma ANT+). **Canal fechado** (os pedais adormecem
e a procura esgota o tempo): reabre-se a procurar o mesmo aparelho, sem limite.
"""
from __future__ import annotations

import struct
import threading
import time

from ..devices import ant, pedals, sim
from ..devices.hub import Device, Kind
from ..devices.stall import StallDetector

CHANNELS = ("fe-c", "hr", "power")                 # canal 0, 1, 2 (o 3 abre-se se o 2 apanhar o rolo)
TWIN_CHANNEL = 3
KIND_OF = {"fe-c": Kind.TRAINER, "hr": Kind.HEART_RATE, "power": Kind.POWER_METER}
MAX_READ_ERRORS = 200                              # leituras falhadas seguidas até desistir (≈ 10 s)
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
    """Antena simulada, como em casa: um KICKR (FE-C n.º 23456, que também emite como medidor
    de potência com o mesmo número), uma banda (n.º 34567) e pedais Assioma (n.º 45678), a 4 Hz.

    O canal de potência sem exclusões apanha o rolo (como acontece com o KICKR real);
    só o canal que exclui o 23456 encontra os pedais."""

    name = "antena simulada"
    TRAINER, HR, PEDALS = 23456, 34567, 45678

    def __init__(self):
        self.out: list[bytes] = []
        self.open_channels: dict[int, int] = {}      # canal → tipo de aparelho
        self.excluded: dict[int, set[int]] = {}
        self.wanted: dict[int, int] = {}             # canal → número pedido (0 = qualquer)
        self._pending_list: dict[int, set[int]] = {}
        self.target_w: float | None = None
        self.grade = 0.0
        self.n = 0
        self.acc = 0
        self.pedals_count = 0
        self.pedaling = True                         # False: pedais parados a repetir a última página
        self.cal_pending = False
        self.lock = threading.Lock()

    def found(self, ch: int) -> int:
        typ = self.open_channels.get(ch)
        want = self.wanted.get(ch, 0)
        if typ == 17:
            return self.TRAINER
        if typ == 120:
            return self.HR
        if typ == 11:
            if want:
                return want
            return self.PEDALS if self.TRAINER in self.excluded.get(ch, set()) else self.TRAINER
        return 0

    def write(self, frame: bytes) -> None:
        msgs, _ = ant.parse_messages(frame)
        for mid, p in msgs:
            with self.lock:
                if mid == ant.MSG_RESET:
                    self.out.append(ant.message(ant.MSG_STARTUP, b"\x00"))
                    self.open_channels.clear()
                    continue
                ch = p[0] if p else 0
                if mid == ant.MSG_CHANNEL_ID:
                    _ch, num, typ, _t = struct.unpack_from("<BHBB", p)
                    self.open_channels[ch] = -typ                     # configurado, ainda fechado
                    self.wanted[ch] = num
                    self._pending_list[ch] = set()
                elif mid == ant.MSG_ADD_TO_LIST:
                    self._pending_list.setdefault(ch, set()).add(struct.unpack_from("<H", p, 1)[0])
                elif mid == ant.MSG_CONFIG_LIST:
                    self.excluded[ch] = set(self._pending_list.get(ch, set())) if p[2] else set()
                elif mid == ant.MSG_OPEN:
                    self.open_channels[ch] = abs(self.open_channels.get(ch, 0))
                elif mid in (ant.MSG_CLOSE, ant.MSG_UNASSIGN):
                    self.open_channels.pop(ch, None)
                    if mid == ant.MSG_UNASSIGN:
                        self.excluded.pop(ch, None)
                if mid == ant.MSG_REQUEST and p[1] == ant.MSG_CHANNEL_ID:
                    num = self.found(ch)
                    typ = abs(self.open_channels.get(ch, 0))
                    self.out.append(ant.message(ant.MSG_CHANNEL_ID, struct.pack("<BHBB", ch, num, typ, 5)))
                elif mid == ant.MSG_ACK:
                    page = p[1:9]
                    if page[0] == 0x31:
                        self.target_w = struct.unpack_from("<H", page, 6)[0] / 4
                    elif page[0] == 0x01 and page[1] == pedals.ANT_CAL_REQUEST:
                        self.cal_pending = True
                    elif page[0] == 0x33:
                        self.target_w = None
                        self.grade = struct.unpack_from("<H", page, 5)[0] / 100 - 200
                    self.out.append(ant.message(ant.MSG_EVENT, bytes([ch, 0x01, 0x05])))
                elif mid != ant.MSG_REQUEST:
                    self.out.append(ant.message(ant.MSG_EVENT, bytes([ch, mid, 0])))

    def close_channel_remotely(self, ch: int) -> None:
        """Simula a antena a fechar um canal (procura esgotada: pedais a dormir)."""
        with self.lock:
            self.open_channels.pop(ch, None)
            self.out.append(ant.message(ant.MSG_EVENT, bytes([ch, 0x01, ant.EVENT_CHANNEL_CLOSED])))

    def _trainer_w(self) -> float:
        return self.target_w if self.target_w is not None else 170 + 10 * self.grade

    def read(self, timeout_ms: int = 200) -> bytes:
        time.sleep(min(timeout_ms, 250) / 1000)
        with self.lock:
            self.n += 1
            for ch, typ in list(self.open_channels.items()):
                if typ <= 0:
                    continue
                num = self.found(ch)
                if typ == 17:
                    page = sim.ant_fec_general(25, 9.5) if self.n % 4 == 0 else \
                        sim.ant_fec_trainer(int(self._trainer_w()), 90, self.n)
                elif typ == 120:
                    page = sim.ant_hr(126 + self.n % 5)
                elif num == self.TRAINER:                 # o perfil de potência do próprio rolo
                    w = int(self._trainer_w())
                    self.acc += w
                    page = pedals.sim_ant_power(w, 90, None, self.n, self.acc)
                else:                                     # pedais Assioma Duo
                    if self.cal_pending:
                        self.cal_pending = False
                        page = bytes([0x01, pedals.ANT_CAL_OK, 0, 0xFF, 0xFF, 0xFF]) + struct.pack("<h", -9)
                    elif self.n % 5 == 0:
                        page = pedals.sim_ant_te_ps(78, 80, 22, 24, self.pedals_count)
                    else:
                        if self.pedaling:
                            self.pedals_count += 1
                        w = int(self._trainer_w() / 1.04)
                        page = pedals.sim_ant_power(w, 88, 49, self.pedals_count, self.acc)
                self.out.append(ant.message(ant.MSG_BROADCAST, bytes([ch]) + page))
            data, self.out = b"".join(self.out), []
        return data

    def close(self) -> None:
        pass


class AntManager:
    """Abre os canais, lê em segundo plano e entrega leituras ao banco de testes."""

    def __init__(self, io_factory, key: bytes, on_reading, on_raw, log, clock=time.monotonic):
        self.io_factory, self.key = io_factory, key
        self.on_reading, self.on_raw, self.log = on_reading, on_raw, log
        self.io = None
        self.running = False
        self.channels = {i: self._channel(p) for i, p in enumerate(CHANNELS)}
        self.stall = StallDetector(clock=clock)
        self._buffer = b""
        self._thread = None
        self._write_lock = threading.Lock()
        self._reopening: set[int] = set()

    @staticmethod
    def _channel(profile: str) -> dict:
        return {"profile": profile, "device_number": None, "pages": 0, "last_hex": "", "kind": KIND_OF[profile].value,
                "status": "a procurar", "fe_state": {}, "asked": False, "twin": False, "torque": None,
                "exclude": ()}

    def _write(self, frame: bytes) -> None:
        with self._write_lock:
            self.io.write(frame)

    # ---------------------------------------------------------------- ciclo
    def start(self) -> None:
        self.io = self.io_factory()
        self.log(f"ANT+: {self.io.name} aberta")
        msgs = ant.setup(list(CHANNELS), key=self.key)
        self._write(msgs[0])                            # reset: a antena precisa de meio segundo
        time.sleep(0.6)
        for m in msgs[1:]:
            self._write(m)
            time.sleep(0.02)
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
                    self._write(ant.message(ant.MSG_CLOSE, bytes([ch])))
                self._write(ant.message(ant.MSG_RESET, b"\x00"))
            except Exception:
                pass
            self.io.close()
        self.log("ANT+: antena fechada")

    def _loop(self) -> None:
        errors = 0
        while self.running:
            try:
                data = self.io.read(200)
            except Exception as err:
                # um erro solto não para tudo; muitos seguidos é a antena que falhou de vez
                errors += 1
                if errors >= MAX_READ_ERRORS:
                    self.log(f"ANT+: a antena deixou de responder (ligada ao USB? a ser usada por outro programa?): {err}")
                    self.running = False
                    break
                time.sleep(0.05)
                continue
            errors = 0
            if data:
                msgs, self._buffer = ant.parse_messages(self._buffer + data)
                if len(self._buffer) > 8192:
                    self._buffer = b""
                for mid, p in msgs:
                    self._handle(mid, p)

    # ---------------------------------------------------------------- mensagens
    def device(self, ch: int) -> Device | None:
        c = self.channels[ch]
        if c["device_number"] is None or c["twin"]:
            return None
        kind = Kind(c["kind"])
        label = {"fe-c": "FE-C", "hr": "FC", "power": "potência"}[c["profile"]]
        return Device(f"ant-{c['profile']}-{c['device_number']}", f"ANT+ {label} {c['device_number']}", kind, "ant",
                      str(c["device_number"]), controllable=c["profile"] == "fe-c" and kind is Kind.TRAINER)

    def _decode(self, ch: int, c: dict, page: bytes):
        """Descodifica e trata dos pedais (ou rolo) parados: 3 s com o mesmo contador → 0 W e 0 rpm."""
        if c["profile"] == "fe-c":
            r = ant.decode_fec(page, c["fe_state"])
            if "kind" in c["fe_state"]:
                c["kind"] = c["fe_state"]["kind"]
        else:
            r = ant.DECODERS[c["profile"]](page)
        p = page[0] & 0x7F
        if "event_count" in r.extra and not self.stall.fresh((ch, p), r.extra["event_count"]):
            if p == 0x13:
                return None                              # TE/PS parados: os antigos caducam sozinhos
            r.power_w = 0 if p in (0x10, 0x19) else r.power_w
            r.cadence = 0
            for k in ("balance_left",):
                r.extra.pop(k, None)
            r.extra["stopped"] = True
            return r
        if p == 0x12 and c["profile"] == "power":
            nm = ant.torque_from_crank(c["torque"], r.extra["crank_torque"])
            c["torque"] = r.extra["crank_torque"]
            if nm is not None:
                r.extra["torque_nm"] = round(nm, 2)
        if r.extra.get("calibration_needed") and not c.get("cal_warned"):
            c["cal_warned"] = True
            self.log(f"ANT+: o rolo do canal {ch} pede calibração (spindown)")
        return r

    def _handle(self, mid: int, p: bytes) -> None:
        if mid in (ant.MSG_BROADCAST, ant.MSG_ACK) and len(p) >= 9:
            ch, page = p[0], p[1:9]
            c = self.channels.get(ch)
            if c is None:
                return
            c["pages"] += 1
            c["last_hex"] = page.hex(" ")
            c["status"] = "a receber" if not c["twin"] else "é o rolo (ignorado)"
            if not c["asked"]:                           # a antena só diz quem é se lho pedirem
                c["asked"] = True
                self._write(ant.request_channel_id(ch))
            r = self._decode(ch, c, page)
            dev = self.device(ch)
            self.on_raw(dev.name if dev else f"ANT+ canal {ch}", f"ant:{c['profile']}", page)
            if dev is not None and r is not None:
                self.on_reading(dev, r)
        elif mid == ant.MSG_CHANNEL_ID:
            parsed = ant.parse_channel_id(p)
            if parsed is None:
                return
            ch, num, typ = parsed
            c = self.channels.get(ch)
            if c is None:
                return
            if not num:
                c["asked"] = False                       # ainda à procura: volta a perguntar
                return
            if c["device_number"] != num:
                c["device_number"] = num
                self.log(f"ANT+: canal {ch} apanhou o aparelho {num} (tipo {typ})")
            self._check_twin()
        elif mid == ant.MSG_EVENT and len(p) >= 3:
            ch, what, code = p[0], p[1], p[2]
            if what == 0x01 and ch in self.channels:           # evento de rádio
                text = EVENT_NAMES.get(code, f"evento 0x{code:02x}")
                if code in (0x01, 0x02, 0x08):
                    self.channels[ch]["status"] = text
                if code in (0x02, 0x06, 0x08):
                    self.log(f"ANT+: canal {ch}: {text}")
                if code == ant.EVENT_CHANNEL_CLOSED and self.running and ch not in self._reopening:
                    self._reopening.add(ch)
                    threading.Thread(target=self._reopen, args=(ch,), daemon=True).start()
            elif code != 0:
                self.log(f"ANT+: a antena recusou a mensagem 0x{what:02x} no canal {ch} (código {code})")
        elif mid == ant.MSG_STARTUP:
            self.log("ANT+: antena reiniciada")

    def _check_twin(self) -> None:
        """Se o canal de potência apanhou o próprio rolo, abre outro que o exclui para achar os pedais."""
        fec, power = self.channels[0], self.channels[CHANNELS.index("power")]
        if (fec["device_number"] and power["device_number"] == fec["device_number"] and not power["twin"]
                and TWIN_CHANNEL not in self.channels):
            power["twin"] = True
            power["status"] = "é o rolo (ignorado)"
            self.log(f"ANT+: o canal de potência apanhou o próprio rolo ({fec['device_number']}); "
                     f"a abrir o canal {TWIN_CHANNEL} à procura dos pedais, sem o rolo")
            c = self._channel("power")
            c["exclude"] = (fec["device_number"],)
            self.channels[TWIN_CHANNEL] = c
            threading.Thread(target=self._open_extra, args=(TWIN_CHANNEL, c["exclude"]), daemon=True).start()

    def _open_extra(self, ch: int, exclude: tuple[int, ...]) -> None:
        for m in ant.open_channel(ch, ant.PROFILES["power"], exclude=exclude):
            self._write(m)
            time.sleep(0.02)

    def _reopen(self, ch: int) -> None:
        """O canal fechou (procura esgotada, pedais a dormir): volta a procurar o mesmo aparelho, sem limite."""
        try:
            c = self.channels[ch]
            c["status"] = "a procurar (sem limite)"
            c["asked"] = False
            self.log(f"ANT+: canal {ch} fechou; a procurar outra vez o aparelho {c['device_number'] or 'qualquer'}")
            frames = ant.reopen_channel(ch, ant.PROFILES[c["profile"]], c["device_number"] or 0)
            if c["exclude"] and not c["device_number"]:
                frames = [frames[0]] + ant.open_channel(ch, ant.PROFILES[c["profile"]], exclude=c["exclude"],
                                                        search_timeout=ant.SEARCH_FOREVER)
            for m in frames:
                self._write(m)
                time.sleep(0.02)
        finally:
            self._reopening.discard(ch)

    # ---------------------------------------------------------------- controlo do rolo
    def erg(self, watts: float) -> None:
        self._write(ant.acknowledged(0, ant.page_target_power(watts)))
        self.log(f"ANT+: ERG {watts:.0f} W enviado ao rolo")

    def pedals_channel(self) -> int:
        """O canal onde estão os pedais (o 3.º se o 2.º for o próprio rolo)."""
        return TWIN_CHANNEL if self.channels[CHANNELS.index("power")]["twin"] else CHANNELS.index("power")

    def calibrate(self) -> None:
        self._write(ant.acknowledged(self.pedals_channel(), pedals.ant_page_calibration()))
        self.log("ANT+: calibração (zero) pedida aos pedais")

    def grade(self, pct: float) -> None:
        self._write(ant.acknowledged(0, ant.page_track_resistance(pct)))
        self.log(f"ANT+: declive {pct:+.1f} % enviado ao rolo")

    def state(self) -> list[dict]:
        out = []
        for ch, c in sorted(self.channels.items()):
            dev = self.device(ch)
            name = dev.name if dev else (f"ANT+ potência {c['device_number']} (do rolo)" if c["twin"] else None)
            out.append({"channel": ch, "profile": c["profile"], "device": name,
                        "device_number": c["device_number"], "kind": c["kind"], "pages": c["pages"],
                        "last_hex": c["last_hex"], "status": c["status"]})
        return out
