"""O vento, a chuva e a corrente do Tejo na física do jogo.

* **Vento** — em «tempo real», o de Lisboa agora (Open-Meteo); nos outros tempos, um vento típico
  desse céu, que muda de dia para dia. Entre prédios sente-se metade do que marca a estação; no
  rio e nas pontes, quase todo. Contra custa mais, pelas costas ajuda: na velocidade e no rolo.
* **Chuva** — os pneus rolam um pouco pior no chão molhado.
* **Maré** — calculada pelo dia e a hora com as três marés principais do porto de Lisboa (M2, S2 e
  N2). A encher, a corrente sobe o rio; a vazar, desce para o mar, e com mais força. É mais forte no
  meio do rio do que junto às margens. Serve para o jogo: não é uma previsão para navegar.
* **Mau tempo** — chuva ou vento forte dão mais XP em cada pedido (até +35 %).

Nos desafios, nas corridas, nos grupos e nos recintos não conta: ali é igual para todos.
"""
from __future__ import annotations

import math
import random
import time
from datetime import date

ROAD_K, OPEN_K, WATER_K = 0.5, 0.9, 0.85          # quanto do vento da estação chega ao atleta
MAX_WIND = 16.0                                   # m/s: acima disto não se anda na rua
WET_CRR = 1.08
WINDY = 6.0                                       # m/s: daqui para cima é vento forte
# céu → (vento m/s, de onde vem em graus, chuva)
PRESET = {"limpo": (3.0, 340, 0.0), "nuvens": (3.5, 320, 0.0), "nublado": (4.5, 270, 0.0),
          "chuva": (7.5, 225, 0.75), "nevoeiro": (1.0, 250, 0.0)}
ROSE = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")
FROM = {"N": "norte", "NE": "nordeste", "E": "leste", "SE": "sueste", "S": "sul", "SO": "sudoeste", "O": "oeste",
        "NO": "noroeste"}

# amplitude (m) e atraso (graus, Greenwich) da maré em Lisboa: valores aproximados
TIDES = {"M2": (0.98, 72.0), "S2": (0.35, 100.0), "N2": (0.21, 55.0)}
SPEED = {"M2": 28.9841042, "S2": 30.0, "N2": 28.4397295}          # graus por hora
MEAN_RATE = 0.98 * math.radians(SPEED["M2"])                       # m/h a meio de uma maré média
FLOW = 0.62                                                        # m/s no meio do rio, a meio de uma maré média
EBB = 1.15                                                         # a vazante leva também a água do rio
# o meio do rio, da barra para cima (latitude, longitude)
RIVER = ((38.655, -9.320), (38.680, -9.250), (38.686, -9.205), (38.693, -9.165), (38.698, -9.138), (38.707, -9.115),
         (38.728, -9.090), (38.765, -9.075), (38.800, -9.060))
WIDE_M = 1500.0


def tide(unix: float) -> tuple[float, float]:
    """(altura em relação ao nível médio em metros, subida em metros por hora) neste instante."""
    d = unix / 86400.0 - 10957.5                                    # dias desde 1-1-2000 às 12 h (UTC)
    hour = (unix % 86400.0) / 3600.0
    s, h = 218.3164477 + 13.17639648 * d, 280.4664567 + 0.98564736 * d
    p = 83.3532465 + 0.11140353 * d
    t = 15.0 * hour + 180.0
    arg = {"M2": 2 * (t + h - s), "S2": 2 * t, "N2": 2 * t + 2 * h - 3 * s + p}
    z = rate = 0.0
    for k, (amp, lag) in TIDES.items():
        a = math.radians(arg[k] - lag)
        z += amp * math.cos(a)
        rate -= amp * math.radians(SPEED[k]) * math.sin(a)
    return z, rate


def tidal_flow(unix: float) -> float:
    """A corrente no meio do rio (m/s): positiva a encher (rio acima), negativa a vazar."""
    f = FLOW * tide(unix)[1] / MEAN_RATE
    return f if f >= 0 else f * EBB


def rose(deg: float) -> str:
    return ROSE[round(deg / 45) % 8]


class Ambient:
    """O vento, a chuva e a corrente de uma volta. `on(rua, sentido)` → (vento contra, corrente a favor)."""

    def __init__(self, world, sport: str, sky: str = "nuvens", when: float | None = None, real: dict | None = None):
        self.world, self.sport, self.sky = world, sport, sky
        when = time.time() if when is None else when
        speed, deg, rain = PRESET.get(sky, PRESET["nuvens"])
        rng = random.Random(f"vento:{sky}:{date.fromtimestamp(when)}")
        self.wind, self.deg, self.rain = speed * rng.uniform(0.7, 1.4), (deg + rng.uniform(-30, 30)) % 360, rain
        self.real = False
        if real and real.get("ok") and real.get("wind") is not None:
            self.wind, self.deg, self.rain, self.real = float(real["wind"]), float(real.get("wind_from") or 0), \
                float(real.get("rain") or 0), True
        self.wind = min(MAX_WIND, max(0.0, self.wind))
        self._src = (math.sin(math.radians(self.deg)), math.cos(math.radians(self.deg)))    # aponta para de onde vem
        self.height, self.rate = tide(when)
        self.flow = tidal_flow(when) if sport == "row" else 0.0
        pr = world.g.projection
        self._river = [pr.to_xy(la, lo) for la, lo in RIVER] if sport == "row" else []
        self._memo: dict[tuple[int, bool], tuple[float, float]] = {}

    # ------------------------------------------------------------ o que o atleta sente
    def head(self, heading_deg: float, k: float) -> float:
        """O vento contra (m/s) para quem vai neste rumo (graus a partir do este); negativo: pelas costas."""
        a = math.radians(heading_deg)
        return k * self.wind * (math.cos(a) * self._src[0] + math.sin(a) * self._src[1])

    def current(self, x: float, y: float) -> tuple[float, float]:
        """O vetor da corrente (m/s, este e norte) neste ponto do rio."""
        if not self._river or not self.flow:
            return 0.0, 0.0
        best = None
        for (ax, ay), (bx, by) in zip(self._river, self._river[1:]):
            dx, dy = bx - ax, by - ay
            ln = math.hypot(dx, dy)
            t = min(1.0, max(0.0, ((x - ax) * dx + (y - ay) * dy) / (ln * ln)))
            d = math.dist((x, y), (ax + dx * t, ay + dy * t))
            if best is None or d < best[0]:
                best = (d, dx / ln, dy / ln)
        d, ux, uy = best
        f = self.flow * max(0.25, math.exp(-(d / WIDE_M) ** 2))
        return f * ux, f * uy

    def at(self, edge, x: float, y: float, heading_deg: float) -> tuple[float, float]:
        k = WATER_K if self.sport == "row" else OPEN_K if edge.lock else ROAD_K
        flow = 0.0
        if self.sport == "row":
            cx, cy = self.current(x, y)
            a = math.radians(heading_deg)
            flow = cx * math.cos(a) + cy * math.sin(a)
        return self.head(heading_deg, k), flow

    def on(self, edge, forward: bool) -> tuple[float, float]:
        key = (edge.id, forward)
        got = self._memo.get(key)
        if got is None:
            (x1, y1), (x2, y2) = edge.points[0], edge.points[-1]
            if not forward:
                x1, y1, x2, y2 = x2, y2, x1, y1
            chord = math.hypot(x2 - x1, y2 - y1)
            got = self.at(edge, (x1 + x2) / 2, (y1 + y2) / 2, math.degrees(math.atan2(y2 - y1, x2 - x1)))
            k = min(1.0, chord / max(edge.length, 1.0))              # numa rua às curvas o vento compensa-se em parte
            got = self._memo[key] = (got[0] * k, got[1] * k)
        return got

    @property
    def crr_x(self) -> float:
        return WET_CRR if self.rain >= 0.3 else 1.0

    @property
    def xp_pct(self) -> float:
        """O XP a mais de um pedido feito com este tempo (0 a 0,35)."""
        return round(0.2 * min(1.0, self.rain) + 0.15 * min(1.0, max(0.0, (self.wind - WINDY) / 6.0)), 2)

    def text(self) -> str:
        bits = [f"vento de {FROM[rose(self.deg)]} a {self.wind * 3.6:.0f} km/h"]
        if self.rain >= 0.3:
            bits.append("chuva")
        if self.sport == "row":
            bits.append(self.tide_text())
        return ", ".join(bits)

    def tide_text(self) -> str:
        if abs(self.flow) < 0.12:
            return "maré parada"
        return f"maré a {'encher' if self.flow > 0 else 'vazar'} ({abs(self.flow) * 3.6:.1f} km/h)".replace(".", ",")

    def view(self, head: float = 0.0, flow: float = 0.0, heading: float = 0.0) -> dict:
        return {"wind_kmh": round(self.wind * 3.6), "from": rose(self.deg), "deg": round(self.deg),
                "head_kmh": round(head * 3.6, 1), "rain": round(self.rain, 2), "real": self.real,
                # para a seta do ecrã: para onde sopra, em relação ao rumo do atleta (0 = pelas costas)
                "arrow": round((heading - (90 - (self.deg + 180))) % 360),
                "xp_pct": round(self.xp_pct * 100),
                **({"flow_kmh": round(flow * 3.6, 1), "tide": self.tide_text(), "tide_m": round(self.height, 1)}
                   if self.sport == "row" else {})}


__all__ = ["Ambient", "tide", "tidal_flow", "rose", "PRESET"]
