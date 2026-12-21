"""Treinos por blocos (estilo Zwift / TrainingPeaks), para ciclismo, corrida e remo.

Um treino é uma lista de blocos e de repetições ("5 × [3′ a 110 % + 2′ a 55 %]").
A intensidade de cada bloco guarda-se numa escala única: **% do limiar**
(100 % = a FTP no ciclismo e no remo, o ritmo de limiar na corrida). O mesmo
treino vê-se em watts, ritmo, FC ou RPE — muda a vista, não o treino.

**Modo do treino:**
* `erg` — o aparelho impõe o alvo: rolo inteligente em ERG; no remo Domyos, a
  resistência ajusta-se sozinha até a potência entrar no alvo
  (`training.resistance_erg`); na passadeira com controlo, a velocidade.
* `manual` — o atleta segue o alvo no ecrã. Se o bloco tiver um **nível de
  resistência**, os aparelhos que o aceitam por Bluetooth (como a Domyos) mudam
  sozinhos; nos outros, o jogo diz o nível a pôr.
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field

from . import rowing

SPORTS = ("bike", "run", "row")
MODES = ("erg", "manual")
KINDS = ("warmup", "active", "rest", "cooldown")
KIND_NAMES = {"warmup": "aquecimento", "active": "ativo", "rest": "recuperação", "cooldown": "arrefecimento"}

ZONE_BOUNDS = (55, 75, 90, 105, 120, 150)          # % do limiar (Coggan)
ZONE_NAMES = ("Recuperação", "Resistência", "Tempo", "Limiar", "VO2máx", "Anaeróbio", "Neuromuscular")
ZONE_COLORS = ("#4fb4ac", "#56aa5c", "#e4be2c", "#f0862c", "#e0403a", "#aa48aa", "#7a3e96")
HR_POINTS = ((40, 55), (55, 68), (75, 83), (90, 94), (105, 100), (120, 104), (150, 106), (200, 108))
RPE_POINTS = ((40, 1.0), (50, 2.0), (60, 3.0), (70, 4.0), (80, 5.0), (88, 6.0), (95, 7.0),
              (103, 8.0), (112, 9.0), (130, 10.0), (200, 10.0))


def zone(pct: float) -> int:
    return 1 + sum(1 for b in ZONE_BOUNDS if pct > b)


def _interp(points, x: float) -> float:
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


@dataclass
class Block:
    kind: str = "active"                 # warmup | active | rest | cooldown
    dur_type: str = "time"               # time (s) | distance (m)
    dur: float = 300.0
    lo: float | None = 75.0              # % do limiar; None = livre
    hi: float | None = None              # rampa quando diferente de lo
    cadence: float | None = None         # rpm (bicicleta), passos/min (corrida), remadas/min (remo)
    resistance: int | None = None        # nível de resistência (modo manual)
    incline: float | None = None         # corrida: inclinação da passadeira (%)
    cue: str = ""

    @property
    def ramp(self) -> bool:
        return self.lo is not None and self.hi is not None and abs(self.hi - self.lo) > 0.5

    @property
    def end(self) -> float | None:
        return self.hi if self.hi is not None else self.lo

    def mid(self) -> float:
        if self.lo is None:
            return 50.0
        return (self.lo + (self.end or self.lo)) / 2

    def at(self, progress: float) -> float | None:
        """% do limiar a meio do bloco (0..1); rampas interpolam."""
        if self.lo is None:
            return None
        return self.lo + ((self.end or self.lo) - self.lo) * min(max(progress, 0.0), 1.0)


@dataclass
class Repeat:
    times: int
    blocks: list[Block]


@dataclass
class Workout:
    name: str
    sport: str = "bike"
    mode: str = "erg"
    items: list = field(default_factory=list)        # Block | Repeat
    description: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    terrain: dict | None = None                      # treino no terreno: a rota e as secções (o jogo acerta o bloco)

    def flat(self) -> list[Block]:
        out: list[Block] = []
        for it in self.items:
            if isinstance(it, Repeat):
                for _ in range(max(1, int(it.times))):
                    out += [Block(**asdict(b)) for b in it.blocks]
            else:
                out.append(it)
        return out

    def validate(self) -> None:
        if self.sport not in SPORTS:
            raise ValueError(f"modalidade desconhecida: {self.sport}")
        if self.mode not in MODES:
            raise ValueError("o modo é «erg» ou «manual»")
        if not self.flat():
            raise ValueError("um treino precisa de pelo menos um bloco")
        for b in self.flat():
            if b.kind not in KINDS or b.dur_type not in ("time", "distance") or b.dur <= 0:
                raise ValueError("bloco inválido (tipo, duração ou distância)")
            if b.resistance is not None and not 1 <= b.resistance <= 100:
                raise ValueError("nível de resistência inválido")

    # ---------------------------------------------------------------- JSON
    def to_dict(self) -> dict:
        def item(it):
            if isinstance(it, Repeat):
                return {"repeat": it.times, "blocks": [asdict(b) for b in it.blocks]}
            return asdict(it)
        out = {"id": self.id, "name": self.name, "sport": self.sport, "mode": self.mode,
               "description": self.description, "items": [item(i) for i in self.items]}
        if self.terrain:
            out["terrain"] = self.terrain
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "Workout":
        def block(b):
            return Block(**{k: v for k, v in b.items() if k in Block.__dataclass_fields__})
        items = [Repeat(int(i["repeat"]), [block(b) for b in i["blocks"]]) if "repeat" in i else block(i)
                 for i in d.get("items", [])]
        w = cls(d.get("name") or "Treino", d.get("sport", "bike"), d.get("mode", "erg"), items,
                d.get("description", ""), d.get("id") or uuid.uuid4().hex[:10], d.get("terrain") or None)
        w.validate()
        return w


# ---------------------------------------------------------------- o atleta
@dataclass
class Context:
    """Os limiares que transformam % em watts, ritmo, FC e RPE."""
    sport: str = "bike"
    ftp_w: float = 250
    row_ftp_w: float = 200
    run_pace_s_km: float = 300.0          # ritmo de limiar na corrida
    lthr: int | None = 165

    def watts(self, pct: float) -> int:
        return int(round((self.row_ftp_w if self.sport == "row" else self.ftp_w) * pct / 100))

    def pace(self, pct: float) -> float | None:
        """s/km (corrida) ou s/500 m (remo, pela fórmula da Concept2)."""
        if pct <= 0:
            return None
        if self.sport == "run":
            return self.run_pace_s_km / (pct / 100)
        if self.sport == "row":
            return rowing.pace_from_watts(self.watts(pct))
        return None

    def speed_kmh(self, pct: float) -> float | None:
        p = self.pace(pct)
        if p and self.sport == "run":
            return 3600 / p
        return None

    def hr(self, pct: float) -> int | None:
        return int(round(self.lthr * _interp(HR_POINTS, pct) / 100)) if self.lthr else None

    def rpe(self, pct: float) -> float:
        return round(_interp(RPE_POINTS, pct) * 2) / 2

    def speed_mps(self, pct: float) -> float:
        """Velocidade aproximada, para estimar a duração dos blocos por distância."""
        p = self.pace(pct)
        if p:
            return (1000.0 if self.sport == "run" else 500.0) / p
        return 8.0 * (max(30.0, pct) / 100) ** 0.5

    def pct_from_watts(self, watts: float) -> float:
        return watts / max(1, self.row_ftp_w if self.sport == "row" else self.ftp_w) * 100

    def pct_from_pace(self, pace_s: float) -> float:
        if self.sport == "run":
            return self.run_pace_s_km / pace_s * 100
        if self.sport == "row":
            return self.pct_from_watts(rowing.watts_from_pace(pace_s) or 0)
        raise ValueError("ritmo só na corrida e no remo")

    def text(self, pct: float | None) -> str:
        if pct is None:
            return "livre"
        if self.sport == "bike":
            return f"{pct:.0f} % · {self.watts(pct)} W"
        if self.sport == "row":
            return f"{pct:.0f} % · {self.watts(pct)} W · {rowing.pace_text(self.pace(pct))}/500 m"
        p = self.pace(pct)
        return f"{pct:.0f} % · {int(p // 60)}:{int(p % 60):02d}/km · {self.speed_kmh(pct):.1f} km/h"


def block_seconds(b: Block, ctx: Context) -> float:
    return b.dur if b.dur_type == "time" else b.dur / max(0.3, ctx.speed_mps(b.mid()))


def estimate(w: Workout, ctx: Context) -> dict:
    """Duração, distância (dos blocos por distância), carga (TSS), IF e tempo por zona."""
    secs = dist = load = 0.0
    zones = [0.0] * 7
    for b in w.flat():
        s = block_seconds(b, ctx)
        secs += s
        if b.dur_type == "distance":
            dist += b.dur
        pct = b.mid() if b.lo is not None else 50.0
        load += s / 3600 * (pct / 100) ** 2 * 100
        zones[zone(pct) - 1] += s
    if_ = (load / (secs / 3600) / 100) ** 0.5 if secs else 0.0
    return {"seconds": round(secs), "meters": round(dist), "tss": round(load, 1), "if": round(if_, 2),
            "zones": [round(z) for z in zones]}


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "treino"


# ---------------------------------------------------------------- modelos
def starters() -> list[Workout]:
    """Treinos de exemplo, um por modalidade e modo."""
    return [
        Workout("Limiar 4×8′", "bike", "erg",
                [Block("warmup", dur=600, lo=55, hi=75), Repeat(4, [Block(dur=480, lo=97), Block("rest", dur=180, lo=55)]),
                 Block("cooldown", dur=300, lo=60, hi=45)], "Quatro blocos de 8 minutos ao limiar"),
        Workout("Remo por potência 5×4′", "row", "erg",
                [Block("warmup", dur=480, lo=60), Repeat(5, [Block(dur=240, lo=100, cadence=26),
                                                              Block("rest", dur=120, lo=55, cadence=20)]),
                 Block("cooldown", dur=300, lo=55)], "ERG por potência: a resistência da Domyos ajusta-se sozinha"),
        Workout("Remo por níveis", "row", "manual",
                [Block("warmup", dur=300, lo=60, resistance=3), Repeat(3, [Block(dur=300, lo=90, resistance=8),
                                                                       Block("rest", dur=120, lo=55, resistance=3)]),
                 Block("cooldown", dur=300, lo=55, resistance=2)], "Modo manual: cada bloco põe o seu nível"),
        Workout("Corrida progressiva", "run", "manual",
                [Block("warmup", dur=600, lo=70), Block(dur=1200, lo=85, hi=95, incline=1.0),
                 Block("cooldown", dur=300, lo=65)], "Na passadeira: o jogo diz a velocidade de cada bloco"),
    ]
