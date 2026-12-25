"""Gorjetas e a avaliação do estafeta, como numa app de entregas.

* **Avaliação** — cada entrega, táxi ou recado acabado tem uma avaliação contínua de 1 a 5
  (a pontualidade, a comida quente, não te arrastares nas subidas, a remada suave…). A tua
  avaliação de estafeta é a média das últimas 100, com duas casas («⭐ 4,86»).
* **Gorjeta** — só na comida, no táxi (riquexó e bote-táxi), nos passeios de barco e nos recados, e só com uma
  avaliação de 4,7 ou mais. Mesmo assim nem sempre: a probabilidade vai de 35 % (4,7) a 65 %
  (5,0), mais 10 pontos se a tua avaliação de estafeta for de 4,9 ou mais. A gorjeta é XP:
  de 6 a ~30, maior nas viagens longas e nas avaliações mais altas, a dobrar nas datas especiais.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

TIP_KINDS = {"food": "comida", "taxi": "táxi", "tour": "passeio de barco", "recado": "recado"}
MIN_RATING = 4.7
WINDOW = 100                    # a avaliação do estafeta: a média das últimas 100
BASE_XP = {"food": 6, "recado": 8, "taxi": 10, "tour": 10}
PER_KM_XP = 1.5
MAX_XP = 30                     # antes da multiplicação das datas especiais
THANKS = {
    "food": ("Ainda vinha a escaldar, obrigado!", "Rápido como um relâmpago 🙌", "Que serviço! Fica com o troco",
             "Chegou mesmo a tempo do jantar"),
    "taxi": ("Melhor viagem de sempre!", "Nem senti as subidas, obrigado", "Que vista! Fica com uma gorjeta",
             "Cheguei a horas graças a ti"),
    "tour": ("Que passeio tão bonito pelo Tejo!", "Remada suave, nem molhei os pés", "Fica com uma gorjeta, marinheiro",
             "Vimos tudo e chegámos a horas"),
    "recado": ("Tudo certinho, obrigado!", "Salvaste-me o dia", "Nem faltou nada, impecável",
               "Rápido e simpático, assim dá gosto"),
}


def tip_chance(rating: float, courier_avg: float | None, known: int = 0) -> float:
    if rating < MIN_RATING:
        return 0.0
    p = 0.35 + 0.30 * min(1.0, (rating - MIN_RATING) / (5.0 - MIN_RATING))
    if courier_avg is not None and courier_avg >= 4.9:
        p += 0.10
    p += 0.04 * known                            # quem já te conhece dá mais vezes (clientes.py)
    return min(0.9, p)


def tip_xp(kind: str, rating: float, km: float = 0.0, mult: int = 1) -> int:
    base = BASE_XP.get(kind, 6) + PER_KM_XP * max(0.0, km)
    base *= 1.0 + (rating - MIN_RATING)                  # 4,7 → ×1 · 5,0 → ×1,3
    return int(round(min(MAX_XP, base) * mult))


def maybe_tip(rng: random.Random, kind: str, rating: float | None, courier_avg: float | None,
              km: float = 0.0, mult: int = 1, known: int = 0) -> dict | None:
    """A gorjeta deste serviço ({"xp", "text"}) ou None."""
    if kind not in TIP_KINDS or rating is None:
        return None
    if rng.random() >= tip_chance(rating, courier_avg, known):
        return None
    return {"xp": tip_xp(kind, rating, km, mult), "text": rng.choice(THANKS[kind]), "mult": mult}


class Ratings:
    """As avaliações e as gorjetas recebidas (`avaliacoes.json`)."""

    def __init__(self, path: str | Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.items: list[dict] = list(d.get("items", []))
        self.tips_xp: float = float(d.get("tips_xp", 0))
        self.tips_n: int = int(d.get("tips_n", 0))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        del self.items[:-500]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": self.items, "tips_xp": self.tips_xp, "tips_n": self.tips_n},
                                  ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def average(self) -> float | None:
        recent = [i["rating"] for i in self.items[-WINDOW:]]
        return round(sum(recent) / len(recent), 2) if recent else None

    def add(self, kind: str, rating: float, tip: dict | None = None) -> None:
        self.items.append({"at": round(self.clock()), "kind": kind, "rating": round(float(rating), 2),
                           "tip": tip["xp"] if tip else 0})
        if tip:
            self.tips_xp += tip["xp"]
            self.tips_n += 1

    def view(self) -> dict:
        recent = self.items[-WINDOW:]
        tipped = [i for i in recent if i["kind"] in TIP_KINDS and i["rating"] >= MIN_RATING]
        return {"average": self.average(), "count": len(self.items), "window": min(WINDOW, len(self.items)),
                "five": sum(1 for i in recent if i["rating"] >= 4.6),      # 4,6 ou mais é ★★★★★
                "tips_n": self.tips_n, "tips_xp": round(self.tips_xp),
                "tip_rate": round(sum(1 for i in tipped if i["tip"]) / len(tipped), 2) if tipped else None,
                "by_kind": {k: round(sum(i["rating"] for i in recent if i["kind"] == k) /
                                     max(1, sum(1 for i in recent if i["kind"] == k)), 2)
                            for k in sorted({i["kind"] for i in recent})}}
