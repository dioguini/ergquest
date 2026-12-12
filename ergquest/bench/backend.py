"""Transportes do banco de testes: Bluetooth real (bleak) e simulado.

Os dois têm a mesma interface síncrona (a página chama-a a partir de pedidos
HTTP); o Bluetooth corre num ciclo asyncio numa linha própria.
"""
from __future__ import annotations

import asyncio
import math
import random
import struct
import threading
import time

from ..devices import ble, domyos, pedals, sim, zwift


class BleBackend:
    name = "Bluetooth"

    def __init__(self, log=print):
        import bleak  # noqa: F401  (falha cedo, com mensagem clara, se não estiver instalado)
        self.log = log
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.clients: dict = {}

    def _run(self, coro, timeout: float):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def scan(self, timeout: float = 6.0) -> list[dict]:
        async def go():
            from bleak import BleakScanner
            found = await BleakScanner.discover(timeout=timeout, return_adv=True)
            out = []
            for address, (dev, adv) in found.items():
                sd = (adv.service_data or {}).get(ble.SVC_FTMS)
                zw = (adv.manufacturer_data or {}).get(zwift.COMPANY_ID)
                out.append({"address": address, "name": dev.name or adv.local_name or "", "rssi": adv.rssi,
                            "services": [s.lower() for s in adv.service_uuids or []],
                            "ftms_data": bytes(sd).hex() if sd else "",
                            "zwift": bytes(zw).hex() if zw is not None else None})
            return out
        return self._run(go(), timeout + 15)

    def connect(self, address: str, on_notify, on_disconnect) -> dict:
        async def go():
            from bleak import BleakClient
            client = BleakClient(address, disconnected_callback=lambda _c: on_disconnect(address))
            await client.connect(timeout=20.0)
            self.clients[address] = client
            services = [{"uuid": s.uuid.lower(),
                         "chars": [{"uuid": c.uuid.lower(), "props": sorted(c.properties)} for c in s.characteristics]}
                        for s in client.services]
            for s in client.services:
                for c in s.characteristics:
                    # só as características conhecidas (as do fabricante podem falhar ou encher a fila)
                    known = c.uuid.lower() in ble.KNOWN_NOTIFY or c.uuid.lower() in zwift.NOTIFY_CHARS
                    if known and ("notify" in c.properties or "indicate" in c.properties):
                        try:
                            await client.start_notify(c, lambda _ch, data, u=c.uuid.lower(): on_notify(address, u, bytes(data)))
                        except Exception as err:                       # alguns aparelhos recusam certas subscrições
                            self.log(f"{address}: não subscreveu {c.uuid}: {err}")
            return {"services": services}
        return self._run(go(), 45)

    def read(self, address: str, char: str) -> bytes:
        return bytes(self._run(self.clients[address].read_gatt_char(char), 15))

    def disconnect(self, address: str) -> None:
        client = self.clients.pop(address, None)
        if client is not None:
            self._run(client.disconnect(), 15)

    def write(self, address: str, char: str, data: bytes, response: bool = True) -> None:
        client = self.clients[address]
        self._run(client.write_gatt_char(char, data, response=response), 15)


# ---------------------------------------------------------------- simulado
SIM_CUSTOM_SVC = "0000fff0-0000-1000-8000-00805f9b34fb"     # serviço próprio genérico (só no simulador)
SIM_CUSTOM_NOTIFY = "0000fff1-0000-1000-8000-00805f9b34fb"
SIM_CUSTOM_WRITE = "0000fff2-0000-1000-8000-00805f9b34fb"

SIM_DEVICES = [
    {"address": "SIM:01", "name": "KICKR CORE 5A2B (simulado)", "rssi": -48,
     "services": [ble.SVC_FTMS, ble.SVC_CP], "ftms_data": "012000",
     "gatt": [{"uuid": ble.SVC_FTMS, "chars": [{"uuid": ble.CH_FTMS_FEATURE, "props": ["read"]},
                                               {"uuid": ble.CH_INDOOR_BIKE, "props": ["notify"]},
                                               {"uuid": ble.CH_FTMS_CONTROL, "props": ["indicate", "write"]}]},
              {"uuid": ble.SVC_CP, "chars": [{"uuid": ble.CH_CP, "props": ["notify"]}]}]},
    {"address": "SIM:02", "name": "Polar H10 8C3D (simulado)", "rssi": -60, "services": [ble.SVC_HR], "ftms_data": "",
     "gatt": [{"uuid": ble.SVC_HR, "chars": [{"uuid": ble.CH_HR, "props": ["notify"]}]}]},
    {"address": "SIM:03", "name": "DOMYOS-ROW-500 (simulado)", "rssi": -66, "services": [domyos.SVC], "ftms_data": "",
     "gatt": [{"uuid": domyos.SVC, "chars": [{"uuid": domyos.CH_NOTIFY, "props": ["notify"]},
                                             {"uuid": domyos.CH_WRITE, "props": ["write", "write-without-response"]}]}]},
    {"address": "SIM:04", "name": "ASSIOMA51234 (simulado)", "rssi": -55, "services": [ble.SVC_CP], "ftms_data": "",
     "gatt": [{"uuid": ble.SVC_CP, "chars": [{"uuid": ble.CH_CP, "props": ["notify"]},
                                             {"uuid": pedals.CH_CP_FEATURE, "props": ["read"]},
                                             {"uuid": pedals.CH_CP_CONTROL, "props": ["indicate", "write"]}]}]},
]
ZWIFT_GATT = [{"uuid": zwift.SVC, "chars": [{"uuid": zwift.CH_ASYNC, "props": ["notify"]},
                                            {"uuid": zwift.CH_SYNC_RX, "props": ["write", "write-without-response"]},
                                            {"uuid": zwift.CH_SYNC_TX, "props": ["indicate"]}]}]
SIM_DEVICES += [
    {"address": "SIM:05", "name": "Zwift Click (simulado)", "rssi": -58, "services": [zwift.SVC], "ftms_data": "",
     "zwift": "09", "gatt": ZWIFT_GATT},
    {"address": "SIM:06", "name": "Zwift Ride (simulado)", "rssi": -52, "services": [zwift.SVC], "ftms_data": "",
     "zwift": "07", "gatt": ZWIFT_GATT},
]
SIM_TRAINER_OVERREAD = 1.04          # no simulador, o rolo lê 4 % a mais do que os pedais


class SimBackend:
    """Aparelhos simulados que respondem como os reais (ERG, declive, pedidos de controlo)."""
    name = "Simulado"

    def __init__(self, log=print, period: float = 1.0):
        self.log, self.period = log, period
        self.links: dict[str, tuple] = {}
        self.erg_w: float | None = None
        self.grade = 0.0
        self.t0 = time.monotonic()
        self.strokes = 0
        self.row_level = 1
        self.row_effort = 1.0                    # o "remador" simulado: força relativa
        self._row_buf = b""
        self._row_dist = 0.0
        self.crank = (0, 0)
        self.pedaling = True                     # False: os pedais repetem a última notificação
        self._stop = threading.Event()
        threading.Thread(target=self._pump, daemon=True).start()

    def scan(self, timeout: float = 1.0) -> list[dict]:
        return [{k: v for k, v in d.items() if k != "gatt"} for d in SIM_DEVICES]

    def connect(self, address: str, on_notify, on_disconnect) -> dict:
        d = next(d for d in SIM_DEVICES if d["address"] == address)
        self.links[address] = (on_notify, on_disconnect)
        return {"services": d["gatt"]}

    def read(self, address: str, char: str) -> bytes:
        if char == ble.CH_FTMS_FEATURE:              # KICKR: cadência, potência; resistência, ERG, simulação, spindown
            return struct.pack("<II", (1 << 1) | (1 << 14), (1 << 2) | (1 << 3) | (1 << 13) | (1 << 15))
        return b""

    def disconnect(self, address: str) -> None:
        link = self.links.pop(address, None)
        if link:
            link[1](address)

    def _row_watts(self) -> float:
        return (60 + 12 * self.row_level) * self.row_effort

    def press(self, address: str, button: str) -> None:
        """Comandos simulados: carrega e larga um botão, com as mensagens dos verdadeiros."""
        on_notify = self.links[address][0]
        if address == "SIM:05":
            if button not in ("plus", "minus"):
                raise ValueError("o Click só tem + e −")
            on_notify(address, zwift.CH_ASYNC, zwift.build_click(plus=button == "plus", minus=button == "minus"))
            on_notify(address, zwift.CH_ASYNC, zwift.build_click())
        elif address == "SIM:06":
            if button not in zwift.BUTTONS or button in ("plus", "minus"):
                raise ValueError(f"o Ride não tem o botão {button}")
            if button.startswith("paddle_"):
                on_notify(address, zwift.CH_ASYNC, zwift.build_ride(paddles={button: 100}))
            else:
                on_notify(address, zwift.CH_ASYNC, zwift.build_ride({button}))
            on_notify(address, zwift.CH_ASYNC, zwift.build_ride())
        else:
            raise ValueError("isto não é um comando simulado")

    def write(self, address: str, char: str, data: bytes, response: bool = True) -> None:
        if char == zwift.CH_SYNC_RX:
            if data.startswith(zwift.HANDSHAKE):
                on_notify = self.links[address][0]
                on_notify(address, zwift.CH_SYNC_TX, zwift.HANDSHAKE + b"\x01\x03")
                on_notify(address, zwift.CH_ASYNC, zwift.build_battery(87 if address == "SIM:05" else 64))
            return
        if char == domyos.CH_WRITE:
            self._row_buf += data
            if self._row_buf.endswith(domyos.POLL) and len(self._row_buf) >= 3:
                self._row_buf = b""
                w = self._row_watts() * random.uniform(0.97, 1.03)
                pace = 500 * (2.80 / w) ** (1 / 3)
                self._row_dist += 500 / pace * 0.5
                pkt = domyos.build_status(self.strokes, pace, 24, int(self._row_dist / 20), int(self._row_dist * 10),
                                          self.row_level, 0)
                on_notify = self.links[address][0]
                on_notify(address, domyos.CH_NOTIFY, pkt[:20])
                on_notify(address, domyos.CH_NOTIFY, pkt[20:])
            elif len(self._row_buf) >= 23 and self._row_buf[:2] == b"\xf0\xad":
                if domyos.valid(self._row_buf[:23]):
                    self.row_level = self._row_buf[10]
                self._row_buf = self._row_buf[23:]
            elif self._row_buf[:1] == b"\xf0" and len(self._row_buf) <= 4 and domyos.valid(self._row_buf):
                self._row_buf = b""                       # tramas de arranque
            return
        if char == pedals.CH_CP_CONTROL and data:
            on_notify = self.links[address][0]
            if data[0] == pedals.OP_START_OFFSET_COMPENSATION:
                on_notify(address, char, bytes([pedals.OP_RESPONSE, data[0], 0x01]) + struct.pack("<h", -12))
            elif data[0] == pedals.OP_REQUEST_CRANK_LENGTH:
                on_notify(address, char, bytes([pedals.OP_RESPONSE, data[0], 0x01]) + struct.pack("<H", 345))
            else:
                on_notify(address, char, bytes([pedals.OP_RESPONSE, data[0], 0x02]))
            return
        if char == ble.CH_FTMS_CONTROL and data:
            op = data[0]
            if op == ble.OP_TARGET_POWER:
                self.erg_w = struct.unpack_from("<h", data, 1)[0]
            elif op == ble.OP_SIMULATION:
                self.erg_w = None
                self.grade = struct.unpack_from("<h", data, 3)[0] / 100
            on_notify = self.links[address][0]
            on_notify(address, ble.CH_FTMS_CONTROL, bytes([ble.OP_RESPONSE, op, 0x01]))

    def emit_once(self) -> None:
        t = time.monotonic() - self.t0
        for address, (on_notify, _) in list(self.links.items()):
            if address == "SIM:01":
                w = self.erg_w if self.erg_w is not None else 180 + 12 * self.grade + 15 * math.sin(t / 5)
                w *= random.uniform(0.97, 1.03)
                v = max(2.0, 11.0 - 0.6 * self.grade)
                on_notify(address, ble.CH_INDOOR_BIKE, sim.ftms_indoor_bike(v, 88 + random.uniform(-3, 3), w))
                on_notify(address, ble.CH_CP, struct.pack("<Hh", 0, int(w)))
            elif address == "SIM:02":
                hr = int(128 + 10 * math.sin(t / 20) + random.uniform(-1, 1))
                on_notify(address, ble.CH_HR, sim.hr_measurement(hr, [60 / hr]))
            elif address == "SIM:03":
                self.strokes += 1                         # a Domyos só responde às consultas
            elif address == "SIM:04":
                w = self.erg_w if self.erg_w is not None else 180 + 12 * self.grade + 15 * math.sin(t / 5)
                w = w / SIM_TRAINER_OVERREAD * random.uniform(0.98, 1.02)
                if self.pedaling:
                    self.crank = ((self.crank[0] + 1) & 0xFFFF, (self.crank[1] + int(1024 * 60 / 88)) & 0xFFFF)
                on_notify(address, ble.CH_CP, pedals.sim_cps(w, self.crank, 48.5 + random.uniform(-1, 1)))

    def _pump(self) -> None:
        while not self._stop.wait(self.period):
            self.emit_once()

    def close(self) -> None:
        self._stop.set()
