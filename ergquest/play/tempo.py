"""O tempo real em Lisboa, para o céu do jogo (opção «tempo real» em Gráficos → Tempo).

Pede o tempo atual ao Open-Meteo (dados CC BY 4.0, sem chave). O pedido só leva as
coordenadas fixas da Baixa — nada sobre o jogador. Guarda a resposta 10 minutos; se não
houver rede, devolve `ok: False` e o jogo fica com «algumas nuvens».

A resposta para o cliente já vem nos parâmetros do céu do jogo (os mesmos de `WEATHER` em
graficos.js): cobertura de nuvens, céu cinzento, multiplicador da neblina, chuva e chão molhado.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request

LAT, LON = 38.711, -9.137                       # a Baixa (o centro do mapa)
URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
       "&current=temperature_2m,precipitation,weather_code,cloud_cover,visibility,is_day,wind_speed_10m,wind_direction_10m"
       "&wind_speed_unit=ms"
       "&daily=sunrise,sunset&forecast_days=1&timezone=Europe%2FLisbon")
CACHE_S = 600.0                                 # o tempo muda devagar (e o Open-Meteo pede poucos pedidos)
RETRY_S = 120.0                                 # sem rede: tenta outra vez daqui a 2 minutos
TIMEOUT_S = 6.0
ATTRIBUTION = "Tempo: Open-Meteo.com (CC BY 4.0)"

# códigos WMO → (nome em português, chuva 0–1)
CODES = {
    0: ("céu limpo", 0), 1: ("pouco nublado", 0), 2: ("parcialmente nublado", 0), 3: ("nublado", 0),
    45: ("nevoeiro", 0), 48: ("nevoeiro com geada", 0),
    51: ("chuvisco fraco", 0.3), 53: ("chuvisco", 0.4), 55: ("chuvisco forte", 0.5),
    56: ("chuvisco gelado", 0.4), 57: ("chuvisco gelado forte", 0.5),
    61: ("chuva fraca", 0.5), 63: ("chuva", 0.75), 65: ("chuva forte", 1), 66: ("chuva gelada", 0.6), 67: ("chuva gelada forte", 1),
    71: ("neve fraca", 0.5), 73: ("neve", 0.6), 75: ("neve forte", 0.7), 77: ("grãos de neve", 0.5),
    80: ("aguaceiros fracos", 0.55), 81: ("aguaceiros", 0.8), 82: ("aguaceiros fortes", 1),
    85: ("aguaceiros de neve", 0.6), 86: ("aguaceiros de neve fortes", 0.7),
    95: ("trovoada", 1), 96: ("trovoada com granizo", 1), 99: ("trovoada com granizo forte", 1),
}


def sky(current: dict) -> dict:
    """Os parâmetros do céu do jogo a partir do bloco `current` do Open-Meteo."""
    code = int(current.get("weather_code") or 0)
    name, rain = CODES.get(code, ("", 0))
    cc = max(0.0, min(100.0, float(current.get("cloud_cover") or 0))) / 100
    precip = float(current.get("precipitation") or 0)
    if precip > 0:
        rain = max(rain, min(1.0, 0.3 + precip / 3))
    vis = current.get("visibility")
    fog = 1.0
    if code in (45, 48):
        fog = 10.0
    elif vis is not None and float(vis) < 10000:
        fog = max(1.0, min(12.0, 8000.0 / max(float(vis), 300.0)))
    grey = max(0.0, min(1.0, (cc - 0.6) / 0.4)) * 0.6
    if rain:
        grey, fog, cc = max(grey, 0.75), max(fog, 2.5), max(cc, 0.9)
    elif fog >= 6:
        grey = max(grey, 0.65)
    return {"cover": round(0.05 + 0.9 * cc, 3), "grey": round(grey, 3), "fog": round(fog, 2),
            "rain": round(rain, 2), "wet": round(min(1.0, rain * 1.5), 2),
            "code": code, "name": name or "tempo", "temp": current.get("temperature_2m"),
            "is_day": current.get("is_day"),
            "wind": current.get("wind_speed_10m"), "wind_from": current.get("wind_direction_10m")}


class Weather:
    """Cache do tempo real. `fetch` é trocável nos testes."""

    def __init__(self, fetch=None):
        self._fetch = fetch or self._http
        self._lock = threading.Lock()
        self._data: dict | None = None
        self._at = -1e9
        self._ok = False

    @staticmethod
    def _http() -> dict:
        req = urllib.request.Request(URL.format(lat=LAT, lon=LON), headers={"User-Agent": "ErgQuest"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))

    def last(self) -> dict | None:
        """A última resposta guardada, sem ir à rede (para o passo do jogo, que não pode esperar)."""
        return self._data

    def now(self, clock=time.monotonic) -> dict:
        with self._lock:
            age = clock() - self._at
            if age < (CACHE_S if self._ok else RETRY_S) and self._data is not None:
                return self._data
            try:
                raw = self._fetch()
                daily = raw.get("daily") or {}
                self._data = {"ok": True, **sky(raw["current"]), "time": raw["current"].get("time"),
                              "sunrise": (daily.get("sunrise") or [None])[0], "sunset": (daily.get("sunset") or [None])[0],
                              "attribution": ATTRIBUTION}
                self._ok = True
            except Exception as e:                        # sem rede, serviço em baixo, resposta estranha
                self._data = {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
                self._ok = False
            self._at = clock()
            return self._data
