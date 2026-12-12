"""Comandos da Zwift por Bluetooth: Click, Play e Ride.

Não são aparelhos de medida: só botões. Entram no jogo como mais uma maneira de
escolher o caminho, mudar de mudança, aceitar pedidos… (além do teclado).

Protocolo (o que se sabe dos aparelhos; a confirmar com capturas no banco de testes):

* anunciam o fabricante Zwift (0x094A) nos dados de fabricante; o 1.º byte diz
  o modelo (tabela `MODELS`); e/ou o serviço próprio `SVC`;
* três características: `CH_ASYNC` (notificações com os botões), `CH_SYNC_RX`
  (escrita) e `CH_SYNC_TX` (indicações com as respostas);
* ao ligar escreve-se «RideOn» em `CH_SYNC_RX`; o comando responde «RideOn» e
  começa a mandar mensagens sem cifra;
* cada mensagem: 1 byte com o tipo e depois uma mensagem protobuf:
  - 0x37 Click: campo 1 = botão «+», campo 2 = botão «−» (0 = carregado, 1 = solto);
  - 0x07 Play: campo 1 = que comando (0 = direito, 1 = esquerdo); 2–5 = Y/Z/A/B no
    direito, ↑/←/→/↓ no esquerdo; 6 = ligar; 7 = mudança; 8 e 9 = alavanca
    analógica (−100…100);
  - 0x23 Ride: campo 1 = mapa de bits dos botões (bit a 0 = carregado); campo 3
    (repetido) = alavancas analógicas {1: posição, 2: valor};
  - 0x19 bateria (campo 2 = %), 0x15 sem nada (mantém a ligação).

Os botões têm nomes fixos (`BUTTONS`); o que cada um faz escolhe-se nas opções.
Mensagens que não se percebem ficam no registo do banco de testes, em hexadecimal.
"""
from __future__ import annotations

from dataclasses import dataclass, field

COMPANY_ID = 0x094A
SVC = "00000001-19ca-4651-86e5-fa29dcdd09d1"
SVC_FC82 = "0000fc82-0000-1000-8000-00805f9b34fb"      # o serviço curto dos modelos mais recentes
CH_ASYNC = "00000002-19ca-4651-86e5-fa29dcdd09d1"
CH_SYNC_RX = "00000003-19ca-4651-86e5-fa29dcdd09d1"
CH_SYNC_TX = "00000004-19ca-4651-86e5-fa29dcdd09d1"
NOTIFY_CHARS = (CH_ASYNC, CH_SYNC_TX)
HANDSHAKE = b"RideOn"

MODELS = {0x02: "Zwift Play (direito)", 0x03: "Zwift Play (esquerdo)", 0x07: "Zwift Ride (direito)",
          0x08: "Zwift Ride (esquerdo)", 0x09: "Zwift Click", 0x0A: "Zwift Click v2"}

MSG_PLAY, MSG_KEEPALIVE, MSG_BATTERY, MSG_RIDE, MSG_CLICK = 0x07, 0x15, 0x19, 0x23, 0x37

# nome → (rótulo no ecrã, onde existe)
BUTTONS = {
    "plus": ("+", "Click"), "minus": ("−", "Click"),
    "left": ("←", "Play esq. / Ride"), "up": ("↑", "Play esq. / Ride"),
    "right": ("→", "Play esq. / Ride"), "down": ("↓", "Play esq. / Ride"),
    "a": ("A", "Play dir. / Ride"), "b": ("B", "Play dir. / Ride"),
    "y": ("Y", "Play dir. / Ride"), "z": ("Z", "Play dir. / Ride"),
    "shift_up_l": ("mudança + (esq.)", "Ride"), "shift_down_l": ("mudança − (esq.)", "Play esq. / Ride"),
    "shift_up_r": ("mudança + (dir.)", "Play dir. / Ride"), "shift_down_r": ("mudança − (dir.)", "Ride"),
    "paddle_l": ("alavanca esquerda", "Play / Ride"), "paddle_r": ("alavanca direita", "Play / Ride"),
    "power_l": ("power-up esquerdo", "Ride"), "power_r": ("power-up direito", "Ride"),
    "on_l": ("ligar (esq.)", "Play / Ride"), "on_r": ("ligar (dir.)", "Play / Ride"),
}

# Ride: bit do mapa → botão (bit a 0 = carregado)
RIDE_BITS = {0x1: "left", 0x2: "up", 0x4: "right", 0x8: "down", 0x10: "a", 0x20: "b", 0x40: "y",
             0x100: "z", 0x200: "shift_up_l", 0x400: "shift_down_l", 0x800: "power_l", 0x1000: "on_l",
             0x2000: "shift_up_r", 0x4000: "shift_down_r", 0x10000: "power_r", 0x20000: "on_r"}
RIDE_ALL = sum(RIDE_BITS)
PLAY_RIGHT = {2: "y", 3: "z", 4: "a", 5: "b", 6: "on_r", 7: "shift_up_r"}
PLAY_LEFT = {2: "up", 3: "left", 4: "right", 5: "down", 6: "on_l", 7: "shift_down_l"}
PADDLE_ON, PADDLE_OFF = 60, 30          # alavanca: carregada acima de 60 %, solta abaixo de 30 %


def model_from_manufacturer(data: bytes | None) -> str | None:
    """O modelo pelo 1.º byte dos dados de fabricante da Zwift (sem o identificador)."""
    if not data:
        return None
    return MODELS.get(data[0], f"comando Zwift (tipo 0x{data[0]:02x})")


def is_controller(services: list[str] | None = None, chars: list[str] | None = None,
                  manufacturer: dict | None = None) -> bool:
    s = {x.lower() for x in services or []}
    c = {x.lower() for x in chars or []}
    return SVC in s or SVC_FC82 in s or CH_ASYNC in c or bool(manufacturer and COMPANY_ID in manufacturer)


# ---------------------------------------------------------------- protobuf mínimo
def _varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = out = 0
    while True:
        b = buf[i]
        i += 1
        out |= (b & 0x7F) << shift
        if not b & 0x80:
            return out, i
        shift += 7
        if shift > 63:
            raise ValueError("varint comprido demais")


def fields(buf: bytes) -> list[tuple[int, object]]:
    """[(n.º do campo, valor)]: inteiros (varint) ou bytes (comprimento); o resto salta-se."""
    out, i = [], 0
    while i < len(buf):
        key, i = _varint(buf, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(buf, i)
        elif wire == 2:
            n, i = _varint(buf, i)
            v, i = bytes(buf[i:i + n]), i + n
        elif wire == 5:
            v, i = int.from_bytes(buf[i:i + 4], "little"), i + 4
        elif wire == 1:
            v, i = int.from_bytes(buf[i:i + 8], "little"), i + 8
        else:
            raise ValueError(f"tipo protobuf {wire} desconhecido")
        if i > len(buf):
            raise ValueError("mensagem cortada")
        out.append((num, v))
    return out


def zigzag(v: int) -> int:
    return (v >> 1) ^ -(v & 1)


def _enc_varint(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _enc(num: int, v: int | bytes) -> bytes:
    if isinstance(v, bytes):
        return _enc_varint(num << 3 | 2) + _enc_varint(len(v)) + v
    return _enc_varint(num << 3) + _enc_varint(v)


def _zz(v: int) -> int:
    return (v << 1) ^ (v >> 63) if v >= 0 else ((-v) << 1) - 1


# ---------------------------------------------------------------- mensagens
@dataclass
class Message:
    kind: str                                   # click, play, ride, battery, keepalive, rideon, unknown
    pressed: set[str] = field(default_factory=set)
    analog: dict[str, int] = field(default_factory=dict)    # alavancas: paddle_l / paddle_r → −100…100
    battery: int | None = None
    side: str | None = None                     # Play: "l" ou "r" (os dois comandos são aparelhos separados)


def decode(char: str, data: bytes) -> Message:
    """Uma notificação de `CH_ASYNC` ou `CH_SYNC_TX` → que botões estão carregados agora."""
    if char == CH_SYNC_TX or data.startswith(HANDSHAKE):
        return Message("rideon" if data.startswith(HANDSHAKE) else "unknown")
    if not data:
        return Message("unknown")
    t, body = data[0], data[1:]
    if t == MSG_KEEPALIVE:
        return Message("keepalive")
    f = fields(body)
    if t == MSG_CLICK:
        m = Message("click")
        for num, v in f:
            if num in (1, 2) and v == 0:
                m.pressed.add("plus" if num == 1 else "minus")
        return m
    if t == MSG_PLAY:
        side = "r"
        for num, v in f:
            if num == 1:
                side = "r" if v == 0 else "l"
        names = PLAY_RIGHT if side == "r" else PLAY_LEFT
        m = Message("play", side=side)
        for num, v in f:
            if num in names and v == 0:
                m.pressed.add(names[num])
            elif num == 8:
                m.analog["paddle_" + side] = zigzag(v)
        return m
    if t == MSG_RIDE:
        m = Message("ride")
        for num, v in f:
            if num == 1:
                for bit, name in RIDE_BITS.items():
                    if not v & bit:
                        m.pressed.add(name)
            elif num == 3 and isinstance(v, bytes):
                loc, val = 0, 0
                for n2, v2 in fields(v):
                    if n2 == 1:
                        loc = v2
                    elif n2 == 2:
                        val = zigzag(v2)
                if loc in (0, 1):
                    m.analog["paddle_l" if loc == 0 else "paddle_r"] = val
        return m
    if t == MSG_BATTERY:
        vals = dict(f)
        level = vals.get(2, vals.get(1))
        return Message("battery", battery=level if isinstance(level, int) and 0 <= level <= 100 else None)
    return Message("unknown")


# para o simulador e os testes: as mensagens tal como os comandos as mandam
def build_click(plus: bool = False, minus: bool = False) -> bytes:
    return bytes([MSG_CLICK]) + _enc(1, 0 if plus else 1) + _enc(2, 0 if minus else 1)


def build_play(side: str, pressed: set[str] = frozenset(), paddle: int = 0) -> bytes:
    names = PLAY_RIGHT if side == "r" else PLAY_LEFT
    out = bytes([MSG_PLAY]) + _enc(1, 0 if side == "r" else 1)
    for num in sorted(names):
        out += _enc(num, 0 if names[num] in pressed else 1)
    return out + _enc(8, _zz(paddle)) + _enc(9, 0)


def build_ride(pressed: set[str] = frozenset(), paddles: dict[str, int] | None = None) -> bytes:
    bits = RIDE_ALL
    for bit, name in RIDE_BITS.items():
        if name in pressed:
            bits &= ~bit
    out = bytes([MSG_RIDE]) + _enc(1, bits)
    for name, loc in (("paddle_l", 0), ("paddle_r", 1)):
        out += _enc(3, _enc(1, loc) + _enc(2, _zz((paddles or {}).get(name, 0))))
    return out


def build_battery(level: int) -> bytes:
    return bytes([MSG_BATTERY]) + _enc(1, 0) + _enc(2, level)


class Buttons:
    """Estado de um comando: transforma «o que está carregado agora» em carregadelas novas."""

    def __init__(self):
        self.held: set[str] = set()
        self.by_side: dict[str | None, set[str]] = {}
        self.paddles: set[str] = set()
        self.battery: int | None = None
        self.kind: str | None = None
        self.ready = False                      # já respondeu ao «RideOn»
        self.last: str | None = None
        self.presses = 0
        self.unknown: set = set()               # tipos de mensagem que não se perceberam (já registados)

    def feed(self, char: str, data: bytes) -> tuple[Message, list[str]]:
        """A mensagem e os botões carregados de novo (cada botão conta uma vez por carregadela)."""
        m = decode(char, data)
        if m.kind == "rideon":
            self.ready = True
            return m, []
        if m.kind == "battery":
            self.battery = m.battery
            return m, []
        if m.kind not in ("click", "play", "ride"):
            return m, []
        self.kind = m.kind
        now = set(m.pressed)
        for name, val in m.analog.items():
            if abs(val) >= PADDLE_ON or (name in self.paddles and abs(val) > PADDLE_OFF):
                now.add(name)
        self.paddles = {n for n in now if n.startswith("paddle_")}
        # o Play esquerdo e o direito são aparelhos diferentes, mas no Play cada mensagem só fala de um lado
        key = m.side
        before = self.by_side.get(key, set())
        self.by_side[key] = now
        self.held = set().union(*self.by_side.values())
        new = sorted(now - before)
        if new:
            self.last = new[-1]
            self.presses += len(new)
        return m, new
