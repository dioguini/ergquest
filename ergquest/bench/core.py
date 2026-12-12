"""O estado do banco de testes e as ações que a página pode pedir."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

from ..devices import ant, ble, domyos, pedals, zwift
from ..devices.adapters import MANUAL_TREADMILL, DomyosRower, ManualTreadmill, looks_like_domyos
from ..devices.hub import KIND_NAMES, Device, Hub, Kind, check
from ..devices.stall import StallDetector
from .recorder import Recorder
from .training import TrainingDesk

PRIMARY = ("trainer", "treadmill", "rower", "power_meter", "footpod", "speed_cadence", "heart_rate")


@dataclass
class Link:
    address: str
    name: str
    services: list
    device: Device | None
    kinds: list[str]
    adapter: object | None = None
    notifications: int = 0
    last_char: str = ""
    last_hex: str = ""
    reading: dict = field(default_factory=dict)
    control: bool = False
    crank: tuple | None = None
    responses: list[str] = field(default_factory=list)
    pedal_info: dict = field(default_factory=dict)      # pedais: pedivela, última calibração
    features: dict = field(default_factory=dict)        # FTMS: o que a máquina mede e aceita
    wheel: tuple | None = None                          # sensor de velocidade: último contador da roda
    stall: StallDetector | None = None
    buttons: zwift.Buttons | None = None                # comandos (Zwift Click / Play / Ride)
    model: str | None = None

    @property
    def chars(self) -> list[dict]:
        return [c for s in self.services for c in s["chars"]]


def _reading_dict(r) -> dict:
    out = {}
    for k in ("power_w", "cadence", "speed_mps", "distance_m", "hr_bpm", "incline_pct", "stroke_count", "pace_s_500m"):
        v = getattr(r, k)
        if v is not None:
            out[k] = round(v, 2) if isinstance(v, float) else v
    for k in pedals.PEDAL_KEYS:
        if k in r.extra:
            out[k] = r.extra[k]
    if r.extra.get("distance_estimated"):
        out["distance_estimated"] = True
    if r.extra.get("rr_s"):
        out["rr_ms"] = [round(x * 1000) for x in r.extra["rr_s"]]
    return out


class Bench:
    def __init__(self, backend_factory, out_dir: str, clock=time.monotonic, home: str | None = None):
        self.lock = threading.RLock()
        self.events: deque[str] = deque(maxlen=200)
        self.recorder = Recorder(out_dir)
        self.backend = backend_factory(self.log)
        self.clock = clock
        self.found: list[dict] = []
        self.links: dict[str, Link] = {}
        self.hub = Hub([], clock=clock)
        self.treadmill = ManualTreadmill()
        self.treadmill_on = False
        self.scanning = False
        self.ant = None
        self.ant_devices: dict[str, Device] = {}
        self.ant_seen: dict[str, float] = {}
        self.ant_responses: list[str] = []
        self.ant_calibration: str | None = None
        self.desk = TrainingDesk(self, home)
        self.controller_hook = None             # o jogo recebe os botões dos comandos: hook(botão, nome)
        self.log(f"banco de testes iniciado ({self.backend.name}); pasta: {self.recorder.dir}")

    # ------------------------------------------------------------ registo
    def log(self, text: str) -> None:
        line = self.recorder.event(text)
        with self.lock:
            self.events.append(line)

    def _save_devices(self) -> None:
        self.recorder.devices({a: {"nome": l.name, "tipos": l.kinds, "servicos": l.services} for a, l in self.links.items()})

    # ------------------------------------------------------------ ações
    def scan(self, timeout: float = 6.0) -> list[dict]:
        self.scanning = True
        self.log("a procurar aparelhos Bluetooth…")
        try:
            found = self.backend.scan(timeout)
        finally:
            self.scanning = False
        for d in found:
            d["kinds"] = ble.classify(d.get("services", []), ftms_service_data=bytes.fromhex(d.get("ftms_data") or ""))
            if not d["kinds"] and looks_like_domyos(d.get("name")):
                d["kinds"] = ["domyos"]
            zw = d.get("zwift")
            if zw is not None or zwift.is_controller(d.get("services")):
                d["kinds"] = ["controller"]
                if zw:
                    d["model"] = zwift.model_from_manufacturer(bytes.fromhex(zw))
                if not d["name"]:
                    d["name"] = d.get("model") or "comando Zwift"
        found.sort(key=lambda d: (not d["kinds"], not d["name"], -(d.get("rssi") or -999)))
        with self.lock:
            self.found = found
        self.log(f"encontrados {len(found)} aparelhos ({sum(1 for d in found if d['kinds'])} reconhecidos)")
        return found

    def connect(self, address: str) -> dict:
        name = next((d["name"] for d in self.found if d["address"] == address), address)
        self.log(f"a ligar a {name}…")
        info = self.backend.connect(address, self._on_notify, self._on_disconnect)
        services = info["services"]
        chars = [c["uuid"] for s in services for c in s["chars"]]
        kinds = ble.classify([s["uuid"] for s in services], chars)
        adapter = None
        buttons = None
        if zwift.is_controller([s["uuid"] for s in services], chars):
            device, kinds, buttons = None, ["controller"], zwift.Buttons()
        elif domyos.CH_NOTIFY in chars or (not kinds and looks_like_domyos(name)):
            adapter = DomyosRower(name)
            device = adapter.device
            kinds = ["rower"]
        else:
            main = next((k for k in PRIMARY if k in kinds), None)
            device = None
            if main:
                device = Device(address, name, Kind(main), "ble", address,
                                controllable=main in ("trainer", "treadmill", "rower") and ble.CH_FTMS_CONTROL in chars)
        link = Link(address, name, services, device, kinds, adapter, stall=StallDetector(clock=self.clock),
                    buttons=buttons, model=next((d.get("model") for d in self.found if d["address"] == address), None))
        if ble.CH_FTMS_FEATURE in chars:
            try:
                link.features = ble.parse_ftms_feature(self.backend.read(address, ble.CH_FTMS_FEATURE))
                yes = [t for t, k in (("ERG", "erg"), ("simulação", "sim"), ("resistência", "resistance"),
                                      ("spindown", "spindown")) if link.features.get(k)]
                self.log(f"{name}: aceita {', '.join(yes) or 'nenhum controlo'}")
            except Exception as err:
                self.log(f"{name}: não consegui ler as capacidades FTMS: {err}")
        with self.lock:
            self.links[address] = link
            if device:
                self.hub.devices[device.id] = device
        self._save_devices()
        what = ", ".join(KIND_NAMES.get(Kind(k), k) if k in Kind._value2member_map_ else {"controller": "comando"}.get(k, k)
                         for k in kinds) or "tipo desconhecido"
        self.log(f"ligado a {name}: {what}; {len(chars)} características")
        if pedals.CH_CP_CONTROL in chars and "power_meter" in kinds:
            try:
                self.backend.write(address, pedals.CH_CP_CONTROL, pedals.cmd_request_crank_length())
            except Exception as err:
                self.log(f"{name}: não consegui pedir o comprimento da pedivela: {err}")
        if buttons is not None:
            self._start_controller(link, chars)
        elif isinstance(adapter, DomyosRower):
            self._start_domyos(link)
        elif device and device.controllable:
            self._control(link)
        return {"address": address, "kinds": kinds}

    def _start_domyos(self, link: Link) -> None:
        """Arranque e consulta periódica: a Domyos só manda o estado quando lhe perguntam."""
        try:
            for f in domyos.INIT:
                self.backend.write(link.address, domyos.CH_WRITE, f, response=False)
            link.control = True
            self.log(f"{link.name}: sequência de arranque enviada; a consultar o estado de {domyos.POLL_S} em {domyos.POLL_S} s")
        except Exception as err:
            self.log(f"{link.name}: arranque falhou: {err}")
            return

        def poll():
            while link.address in self.links:
                try:
                    self.backend.write(link.address, domyos.CH_WRITE, domyos.POLL, response=False)
                except Exception as err:
                    self.log(f"{link.name}: consulta falhou: {err}")
                    return
                time.sleep(domyos.POLL_S)
        threading.Thread(target=poll, daemon=True).start()

    def _start_controller(self, link: Link, chars: list[str]) -> None:
        """Comando da Zwift: o «RideOn» põe-no a mandar os botões."""
        if zwift.CH_SYNC_RX not in chars:
            self.log(f"{link.name}: sem a característica de escrita; os botões podem não chegar")
            return
        for response in (True, False):
            try:
                self.backend.write(link.address, zwift.CH_SYNC_RX, zwift.HANDSHAKE, response=response)
                self.log(f"{link.name}: «RideOn» enviado; carrega num botão para testar")
                return
            except Exception as err:
                last = err
        self.log(f"{link.name}: o «RideOn» falhou: {last}")

    def press(self, address: str, button: str) -> None:
        """Só no simulador: carregar num botão de um comando simulado."""
        if not hasattr(self.backend, "press"):
            raise ValueError("só os comandos simulados se carregam daqui")
        self.backend.press(address, button)

    def set_level(self, address: str, level: int) -> None:
        """Nível de resistência por Bluetooth (Domyos 1–15, ou um remo FTMS)."""
        link = self.links[address]
        if isinstance(link.adapter, DomyosRower):
            for part in link.adapter.level_command(level):
                self.backend.write(address, domyos.CH_WRITE, part, response=False)
        elif "rower" in link.kinds and link.device and link.device.controllable:
            lv = max(domyos.LEVEL_MIN, min(domyos.LEVEL_MAX, int(level)))
            self.backend.write(address, ble.CH_FTMS_CONTROL, ble.cmd_target_resistance(lv))
        else:
            raise ValueError("este aparelho não aceita níveis de resistência por aqui")
        self.log(f"{link.name}: resistência pedida para o nível {level}")

    def calibrate(self, address: str) -> None:
        """Calibração (zero) de um medidor de potência: pedivela na vertical, sem pé no pedal."""
        if address.startswith("ant-power"):
            self.ant.calibrate()
            return
        link = self.links[address]
        if pedals.CH_CP_CONTROL not in [c["uuid"] for c in link.chars]:
            raise ValueError(f"{link.name} não aceita calibração por aqui")
        self.log(f"{link.name}: calibração (zero) pedida — pedivela na vertical e sem tocar nos pedais")
        self.backend.write(address, pedals.CH_CP_CONTROL, pedals.cmd_offset_compensation())

    def _control(self, link: Link) -> None:
        try:
            self.backend.write(link.address, ble.CH_FTMS_CONTROL, ble.cmd_request_control())
            self.backend.write(link.address, ble.CH_FTMS_CONTROL, ble.cmd_start())
            link.control = True
            self.log(f"{link.name}: controlo FTMS pedido")
        except Exception as err:
            self.log(f"{link.name}: o pedido de controlo falhou: {err}")

    def disconnect(self, address: str) -> None:
        self.backend.disconnect(address)
        self._on_disconnect(address)

    # ------------------------------------------------------------ ANT+
    @property
    def simulated(self) -> bool:
        return self.backend.name == "Simulado"

    def ant_key(self, text: str) -> None:
        ant.save_network_key(text)
        self.log(f"ANT+: chave guardada em {ant.KEY_FILE}")

    def ant_start(self) -> None:
        from .antlink import AntManager, SimStickIO, UsbStickIO
        if self.ant is not None and self.ant.running:
            return
        key = ant.network_key()
        self.ant = AntManager(SimStickIO if self.simulated else UsbStickIO, key,
                              self._on_ant_reading, self._on_ant_raw, self.log)
        try:
            self.ant.start()
        except Exception:
            self.ant = None
            raise

    def ant_stop(self) -> None:
        if self.ant is not None:
            self.ant.stop()
            for dev_id in list(self.ant_devices):
                self.hub.devices.pop(dev_id, None)
            self.ant_devices.clear()
            self.ant = None

    def _on_ant_reading(self, dev: Device, r) -> None:
        cal = r.extra.get("calibration")
        if cal is not None:
            self.ant_calibration = (f"calibração (zero): feita, desvio {cal['offset']}" if cal["ok"]
                                    else "calibração (zero): falhou")
            self.log(f"{dev.name}: {self.ant_calibration}")
        with self.lock:
            if dev.id not in self.ant_devices:
                self.log(f"ANT+: {dev.name} a enviar dados")
            self.ant_devices[dev.id] = dev
            self.ant_seen[dev.id] = self.clock()
            self.hub.devices[dev.id] = dev
            self.hub.feed(dev.id, r)
        self.recorder.reading(dev.name, r)

    def _on_ant_raw(self, name: str, char: str, page: bytes) -> None:
        self.recorder.raw(name, "ANT+", char, page)

    def erg(self, address: str, watts: float) -> None:
        if address.startswith("ant-"):
            self.ant.erg(watts)
            return
        link = self.links[address]
        self.backend.write(address, ble.CH_FTMS_CONTROL, ble.cmd_target_power(watts))
        self.log(f"{link.name}: ERG {watts:.0f} W")

    def grade(self, address: str, pct: float) -> None:
        if address.startswith("ant-"):
            self.ant.grade(pct)
            return
        link = self.links[address]
        self.backend.write(address, ble.CH_FTMS_CONTROL, ble.cmd_simulation(pct))
        self.log(f"{link.name}: declive {pct:+.1f} % (simulação)")

    def write_hex(self, address: str, char: str, hex_text: str, response: bool = True) -> None:
        data = bytes.fromhex(hex_text.replace(" ", ""))
        link = self.links[address]
        self.backend.write(address, char, data, response)
        self.log(f"{link.name}: escrito {data.hex(' ')} em {char}")

    def record(self, on: bool, marker: str = "") -> None:
        if on:
            self.recorder.start(marker)
        else:
            self.recorder.stop()
        with self.lock:
            self.events.append(f"{time.strftime('%H:%M:%S')} gravação {'ligada' if on else 'desligada'}")

    def set_marker(self, marker: str) -> None:
        self.recorder.set_marker(marker)
        with self.lock:
            self.events.append(f"{time.strftime('%H:%M:%S')} marca: {marker}")

    def treadmill_action(self, action: str, value: float | None = None) -> None:
        now = self.clock()
        if action == "on":
            self.treadmill_on = True
            self.treadmill.set(now=now)
            self.hub.devices[MANUAL_TREADMILL.id] = MANUAL_TREADMILL
            self.log("passadeira manual ligada")
        elif action == "off":
            self.treadmill_on = False
            self.hub.devices.pop(MANUAL_TREADMILL.id, None)
            self.log("passadeira manual desligada")
        elif action == "speed":
            self.treadmill.set(speed_kmh=value, now=now)
        elif action == "incline":
            self.treadmill.set(incline_pct=value, now=now)
        elif action == "nudge_speed":
            self.treadmill.nudge(d_speed=value or 0.0, now=now)
        elif action == "nudge_incline":
            self.treadmill.nudge(d_incline=value or 0.0, now=now)
        elif action == "ask":
            self.log(f"o jogo pede: {self.treadmill.ask(value or 12.0)}")
        elif action == "reset":
            self.treadmill.distance_m = 0.0

    # ------------------------------------------------------------ dados
    def _on_notify(self, address: str, char: str, data: bytes) -> None:
        link = self.links.get(address)
        if link is None:
            return
        self.recorder.raw(link.name, address, char, data)
        link.notifications += 1
        link.last_char, link.last_hex = char, data.hex(" ")
        r = None
        if link.buttons is not None:
            self._on_buttons(link, char, data)
            return
        if char == ble.CH_FTMS_CONTROL:
            resp = ble.parse_control_response(data)
            if resp:
                text = ble.response_text(*resp)
                link.responses = (link.responses + [text])[-5:]
                self.log(f"{link.name}: {text}")
            return
        if char == pedals.CH_CP_CONTROL:
            resp = pedals.parse_control_response(data)
            if resp:
                text = pedals.response_text(resp)
                link.responses = (link.responses + [text])[-5:]
                if "crank_mm" in resp:
                    link.pedal_info["crank_mm"] = resp["crank_mm"]
                if resp["op"] == pedals.OP_START_OFFSET_COMPENSATION:
                    link.pedal_info["calibration"] = text
                self.log(f"{link.name}: {text}")
            return
        parse = ble.PARSERS.get(char)
        try:
            if parse is not None:
                r = parse(data)
                if char in (ble.CH_CP, ble.CH_CSC) and "crank" in r.extra:
                    if not link.stall.fresh("crank", r.extra["crank"][0]):
                        # pedais parados a repetir a última notificação: zero, como manda a norma
                        if char == ble.CH_CP:
                            r.power_w = 0
                        r.cadence = 0
                        r.extra.pop("balance_left", None)
                        r.extra.pop("balance", None)
                    else:
                        cad = ble.cadence_from_crank(link.crank, r.extra["crank"])
                        if cad is not None:
                            r.cadence = round(cad, 1)
                    link.crank = r.extra["crank"]
                if char == ble.CH_CSC and "csc_wheel" in r.extra:
                    v = ble.speed_from_wheel(link.wheel, r.extra["csc_wheel"])
                    link.wheel = r.extra["csc_wheel"]
                    if v is not None:
                        r.speed_mps = round(v, 2)
            elif link.adapter is not None:
                if char == domyos.CH_NOTIFY or not isinstance(link.adapter, DomyosRower):
                    r = link.adapter.decode(data)
        except Exception as err:
            self.log(f"{link.name}: não consegui ler {char} ({data.hex(' ')}): {err}")
            return
        if r is not None:
            with self.lock:
                link.reading = {**link.reading, **_reading_dict(r)}
                if link.device:
                    self.hub.feed(link.device.id, r)
            self.recorder.reading(link.name, r, estimated=bool(link.device and link.device.estimated))

    def _on_buttons(self, link: Link, char: str, data: bytes) -> None:
        try:
            m, new = link.buttons.feed(char, data)
        except Exception as err:
            self.log(f"{link.name}: mensagem do comando que não percebi ({data.hex(' ')}): {err}")
            return
        if m.kind == "rideon":
            self.log(f"{link.name}: respondeu ao «RideOn» — pronto")
        elif m.kind == "unknown":
            key = (char, data[:1])
            if key not in link.buttons.unknown:              # cada tipo só uma vez (o resto fica na gravação)
                link.buttons.unknown.add(key)
                self.log(f"{link.name}: mensagem desconhecida em {char[:8]}: {data.hex(' ')}")
        elif m.kind == "battery" and m.battery is not None:
            link.reading = {**link.reading, "bateria": m.battery}
        for b in new:
            label = zwift.BUTTONS.get(b, (b,))[0]
            link.reading = {**link.reading, "botão": label}
            self.log(f"{link.name}: botão {label}")
            hook = self.controller_hook
            if hook is not None:
                try:
                    hook(b, link.name)
                except Exception as err:
                    self.log(f"jogo: o botão {label} falhou: {err}")

    def _on_disconnect(self, address: str) -> None:
        with self.lock:
            link = self.links.pop(address, None)
            if link and link.device:
                self.hub.devices.pop(link.device.id, None)
                self.hub.forget(link.device.id)
        if link:
            self.log(f"desligado: {link.name}")
            self._save_devices()

    def devices(self) -> list[Device]:
        out = [l.device for l in self.links.values() if l.device]
        now = self.clock()
        out += [d for d_id, d in self.ant_devices.items() if now - self.ant_seen.get(d_id, -1e9) <= 5]
        if self.treadmill_on:
            out.append(MANUAL_TREADMILL)
        return out

    def _ant_state(self) -> dict:
        from .antlink import ant_libraries
        libs_ok, libs_msg = ant_libraries()
        return {"libs_ok": libs_ok or self.simulated, "libs_msg": "simulado" if self.simulated else libs_msg,
                "key_set": True, "key_msg": "incluída no programa",
                "running": bool(self.ant and self.ant.running),
                "stick": self.ant.io.name if self.ant and self.ant.io else None,
                "channels": self.ant.state() if self.ant else []}

    def state(self) -> dict:
        now = self.clock()
        if self.treadmill_on:
            r = self.treadmill.reading(now)
            self.hub.feed(MANUAL_TREADMILL.id, r)
            self.recorder.reading(MANUAL_TREADMILL.name, r, estimated=True)
        live = self.hub.live()
        lost, back = self.hub.lost_and_back()
        for n in lost:
            self.log(f"sem dados de {n} há mais de {self.hub.stale_s:.0f} s")
        for n in back:
            self.log(f"{n} voltou a mandar dados")
        checks = {}
        for sport in ("bike", "run", "row"):
            c = check(sport, self.devices())
            checks[sport] = {"ok": c.ok, "summary": c.using(), "missing": c.missing_text() if c.missing else "",
                             "warnings": c.warnings, "erg": c.erg_capable, "ranked": c.ranked}
        training = self.desk.state()            # fora do lock: o treino envia ordens que registam no log
        with self.lock:
            return {
                "backend": self.backend.name, "folder": str(self.recorder.dir), "scanning": self.scanning,
                "found": self.found,
                "links": [{"address": l.address, "name": l.name, "kinds": l.kinds,
                           "estimated": bool(l.device and l.device.estimated), "control": l.control,
                           "level": getattr(l.adapter, "level", None), "rower": isinstance(l.adapter, DomyosRower),
                           "controllable": bool(l.device and l.device.controllable),
                           "notifications": l.notifications, "last_char": l.last_char, "last_hex": l.last_hex,
                           "reading": l.reading, "responses": l.responses,
                           "pedals": "power_meter" in l.kinds,
                           "can_calibrate": pedals.CH_CP_CONTROL in [c["uuid"] for c in l.chars],
                           "pedal_info": l.pedal_info, "features": l.features,
                           "writable": [c["uuid"] for c in l.chars if {"write", "write-without-response"} & set(c["props"])],
                           "chars": l.chars,
                           "controller": {"model": l.model, "ready": l.buttons.ready, "battery": l.buttons.battery,
                                          "held": [zwift.BUTTONS.get(b, (b,))[0] for b in sorted(l.buttons.held)],
                                          "last": zwift.BUTTONS.get(l.buttons.last, (l.buttons.last,))[0],
                                          "presses": l.buttons.presses,
                                          "sim": [[b, zwift.BUTTONS[b][0]] for b in
                                                  (("plus", "minus") if l.address == "SIM:05" else
                                                   ("left", "up", "right", "down", "a", "b", "y", "z", "shift_up_r",
                                                    "shift_down_l", "paddle_l", "paddle_r"))] if self.simulated else []}
                           if l.buttons is not None else None}
                          for l in self.links.values()],
                "controllables": [{"address": l.address, "name": l.name, "control": l.control, "responses": l.responses}
                                  for l in self.links.values() if l.device and l.device.controllable]
                                 + [{"address": d.id, "name": d.name, "control": True, "responses": []}
                                    for d in self.ant_devices.values() if d.controllable],
                "ant": self._ant_state(),
                "power_meters": [{"address": l.address, "name": l.name, "info": l.pedal_info}
                                 for l in self.links.values() if "power_meter" in l.kinds
                                 and pedals.CH_CP_CONTROL in [c["uuid"] for c in l.chars]]
                                + [{"address": d.id, "name": d.name, "info": {"calibration": self.ant_calibration}}
                                   for d in self.ant_devices.values() if d.kind is Kind.POWER_METER],
                "live": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in vars(live).items()},
                "checks": checks,
                "treadmill": {"on": self.treadmill_on, "speed_kmh": self.treadmill.speed_kmh,
                              "incline_pct": self.treadmill.incline_pct, "distance_m": round(self.treadmill.distance_m),
                              "prompt": self.treadmill.prompt},
                "recording": {"on": self.recorder.on, "marker": self.recorder.marker, "rows": self.recorder.rows},
                "training": training,
                "events": list(self.events)[-60:],
            }
