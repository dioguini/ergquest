"""Turnos de estafeta: 30, 60 ou 90 minutos de pedidos encadeados, com um plano de esforço.

Escolhe-se a duração e o que se quer treinar. O jogo aceita os pedidos um a seguir ao outro: o caminho
até à recolha é a recuperação, a entrega é o esforço. Começa com um pedido em Z2 (aquecer) e acaba com
outro (voltar à calma). No fim há um resumo e XP a mais, conforme as estrelas e o tempo na zona.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

MINUTES = (30, 60, 90)
# id: (nome, o que é, zonas a repetir)
PLANS = {
    "misto": ("Um pouco de tudo", "todas as zonas, de Z2 a Z6", (3, 4, 5, 6, 2)),
    "resistencia": ("Resistência", "Z2 com um toque de Z3", (2, 2, 3)),
    "limiar": ("Limiar", "Z3 e Z4, com descanso até cada recolha", (3, 4, 4)),
    "vo2": ("VO2máx", "séries em Z5", (5, 5, 5, 3)),
    "sprints": ("Sprints", "séries em Z6 com Z2 pelo meio", (6, 6, 6, 2)),
}
XP_MIN = 3.0                       # XP por minuto de um turno perfeito
END_S = 180.0                      # com menos do que isto, já não se começa outro pedido
WARM_PCT = 0.2                     # o aquecimento: até um quinto do turno (e no máximo 8 min)
COOL_PCT = 0.25                    # os últimos minutos são para voltar à calma (no máximo 10)


class Shift:
    """Um turno a decorrer (o relógio para nas pausas)."""

    def __init__(self, minutes: int, plan: str):
        if minutes not in MINUTES:
            raise ValueError("um turno é de 30, 60 ou 90 minutos")
        if plan not in PLANS:
            raise ValueError(f"plano desconhecido: {plan}")
        self.minutes, self.plan = minutes, plan
        self.t = 0.0
        self.i = 0                              # pedidos começados
        self.jobs: list[dict] = []
        self.job_id: str | None = None
        self.state = "a trabalhar"              # a trabalhar, fim
        self.retry_t = 0.0

    @property
    def left_s(self) -> float:
        return max(0.0, self.minutes * 60 - self.t)

    def next_zone(self) -> int | None:
        """A zona do pedido seguinte, ou None se o turno acabou."""
        if self.left_s < END_S:
            return None
        if self.i == 0 or self.left_s <= min(600.0, self.minutes * 60 * COOL_PCT):
            return 2
        cycle = PLANS[self.plan][2]
        return cycle[(self.i - 1) % len(cycle)]

    def cap_s(self) -> float:
        """Quanto pode durar o esforço seguinte sem passar muito da hora."""
        if self.i == 0:
            return min(480.0, self.minutes * 60 * WARM_PCT)
        return max(150.0, self.left_s * 0.75)

    def took(self, job_id: str) -> None:
        self.job_id = job_id
        self.i += 1

    def closed(self, zone: int, name: str, stars: int, share: float | None, in_s: float) -> None:
        self.jobs.append({"zone": zone, "name": name, "stars": stars, "share": share, "in_s": round(in_s)})

    def summary(self, complete: bool = True) -> dict:
        n = len(self.jobs)
        done = [j for j in self.jobs if j["stars"]]
        shares = [j["share"] for j in done if j["share"] is not None]
        stars = sum(j["stars"] for j in self.jobs) / n if n else 0.0
        share = sum(shares) / len(shares) if shares else None
        quality = stars / 5 * (0.5 + 0.5 * min(1.0, share / 0.8) if share is not None else 0.75)
        zones: dict[str, int] = {}
        for j in done:
            zones[str(j["zone"])] = zones.get(str(j["zone"]), 0) + j["in_s"]
        return {"minutes": self.minutes, "done_min": round(self.t / 60, 1), "plan": self.plan, "name": PLANS[self.plan][0],
                "n": len(done), "lost": n - len(done), "stars": round(stars, 1), "share": round(share, 2) if share is not None else None,
                "zones": zones, "complete": complete, "xp": round(XP_MIN * self.minutes * quality) if complete and done else 0,
                "jobs": list(self.jobs)}

    def view(self) -> dict:
        z = self.next_zone() if self.state != "fim" else None
        return {"minutes": self.minutes, "plan": self.plan, "name": PLANS[self.plan][0], "left_s": round(self.left_s),
                "n": len([j for j in self.jobs if j["stars"]]), "next_zone": z}


class ShiftLog:
    """Os turnos feitos (`turnos.json`)."""

    def __init__(self, path: Path):
        self.path = path
        try:
            self.items = json.loads(path.read_text(encoding="utf-8"))["items"]
        except (OSError, ValueError, KeyError, TypeError):
            self.items = []

    def add(self, sport: str, res: dict, at: float | None = None) -> None:
        self.items.append({"at": round(at if at is not None else time.time()), "sport": sport,
                           **{k: v for k, v in res.items() if k != "jobs"}})
        del self.items[:-200]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": self.items}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def done(self) -> int:
        return sum(1 for i in self.items if i.get("complete"))

    def view(self) -> dict:
        return {"plans": [{"id": k, "name": n, "text": t, "zones": list(z)} for k, (n, t, z) in PLANS.items()],
                "minutes": list(MINUTES), "done": self.done(), "items": self.items[-10:][::-1]}
