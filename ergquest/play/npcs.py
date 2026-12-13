"""NPCs no mundo: ciclistas, corredores e barcos a circular à volta do atleta.

Cada NPC tem «aparelhos simulados»: um limiar (FTP, ritmo), uma potência que
varia como a de uma pessoa (sobe nas rampas, deixa correr nas descidas, oscila
devagar), uma FC que vai atrás do esforço e uma cadência. A velocidade sai da
mesma física do atleta (`shared/movement`), por isso sobem devagar as rampas da
Graça e voam na descida da Avenida.

* Andam pelas ruas que o desporto deles permite (ciclovias e sentidos únicos para
  a bicicleta, passeios e escadas para a corrida, faixas do rio para o remo) e
  **só dentro da área aberta pelo nível** do atleta.
* Aparecem a 100–700 m do atleta e desaparecem quando ficam a mais de 1,2 km: o
  número à volta mantém-se (⚙ Opções → Jogo → NPCs).
* De vez em quando, um NPC perto pára e **acena**: tem um recado para ti (aparece
  no telemóvel). Se não aceitares em 60 s, segue caminho.

São também o início do multijogador: o mesmo formato (posição, potência, FC)
serve para os outros atletas.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from ..shared.movement import Bike, Rower, Runner

NAMES = ("Rui", "Ana", "Tiago", "Marta", "João", "Inês", "Pedro", "Sara", "Miguel", "Rita", "Nuno", "Catarina",
         "Bruno", "Joana", "André", "Beatriz", "Hugo", "Leonor", "Diogo", "Mariana", "Filipe", "Carla", "Vasco",
         "Teresa", "Gonçalo", "Sofia", "Duarte", "Helena", "Amina", "Kenji", "Lucas", "Olga", "Priya", "Yusuf")
COLORS = (0x2f80ed, 0x27ae60, 0x9b51e0, 0xf2c94c, 0x56ccf2, 0xeb5757, 0x6fcf97, 0xbb6bd9, 0xf2994a, 0x219653,
          0x2d9cdb, 0xe0e0e0)
COUNT = 14                         # NPCs à volta do atleta (opção «npcs»)
SPAWN_M = (100.0, 700.0)
DESPAWN_M = 1200.0
VIEW_M = 700.0                     # o que vai para o ecrã
WAVE_M = 60.0                      # acena a quem passa a menos disto
WAVE_S = 60.0
WAVE_EVERY_S = 240.0               # um aceno no máximo a cada 4 min
MAX_BIKE_MPS = 50 / 3.6
MAX_DOWN_MPS = 38 / 3.6
MIX = {"bike": {"bike": 0.6, "run": 0.3, "row": 0.1},
       "run": {"bike": 0.4, "run": 0.5, "row": 0.1},
       "row": {"bike": 0.25, "run": 0.25, "row": 0.5}}


@dataclass
class Npc:
    id: int
    kind: str                       # bike, run, row
    name: str
    color: int
    weight_kg: float
    threshold: float                # FTP (W) ou velocidade de limiar (m/s)
    base: float                     # fração do limiar a que costuma andar
    edge: object = None
    fwd: bool = True
    s: float = 0.0
    v: float = 0.0
    power_w: float | None = None
    hr: float = 90.0
    cadence: float = 0.0
    drift: float = 0.0              # a oscilação lenta do esforço (Ornstein-Uhlenbeck)
    wave_until: float = -1.0
    km: float = 0.0
    gone: bool = False              # ficou sem caminho legal: desaparece no passo seguinte
    seen: list = field(default_factory=list)

    @property
    def waving(self) -> bool:
        return self.wave_until > 0


class Crowd:
    def __init__(self, world, access, seed: int = 0, count: int | None = None):
        """`access(sport)`: o `Access` do atleta para esse desporto (a área aberta)."""
        self.world = world
        self.g = world.g
        self.access = access
        self.rng = random.Random(f"npcs:{seed}")
        self.count = COUNT if count is None else count
        self.npcs: list[Npc] = []
        self._next_id = 1
        self._acc: dict[str, object] = {}
        self._last_wave = -1e9
        self._check = 0.0

    # ------------------------------------------------------------ nascer e desaparecer
    def _access(self, sport: str):
        if sport not in self._acc:
            self._acc[sport] = self.access(sport)
        return self._acc[sport]

    def reset(self) -> None:
        self.npcs = []
        self._acc = {}

    def _spawn(self, kind: str, px: float, py: float) -> Npc | None:
        acc = self._access(kind)
        net = self.g.main_network(kind)
        for _ in range(6):
            d, ang = self.rng.uniform(*SPAWN_M), self.rng.uniform(0, 2 * math.pi)
            j = self.g.nearest(px + d * math.cos(ang), py + d * math.sin(ang), kind, within=300,
                               where=lambda j: j.id in net)
            if j is None:
                continue
            outs = self.g.outgoing(j.id, kind, acc)
            if not outs:
                continue
            e, fwd = self.rng.choice(outs)
            r = self.rng
            if kind == "bike":
                thr, base, w = r.uniform(170, 320), r.uniform(0.5, 0.78), r.uniform(58, 90)
            elif kind == "run":
                thr, base, w = 1000 / r.uniform(225, 330), r.uniform(0.72, 0.9), r.uniform(50, 85)
            else:
                thr, base, w = r.uniform(150, 280), r.uniform(0.5, 0.75), r.uniform(60, 95)
            npc = Npc(self._next_id, kind, r.choice(NAMES), r.choice(COLORS), w, thr, base,
                      edge=e, fwd=fwd, s=r.uniform(0, e.length * 0.8), hr=r.uniform(85, 110))
            self._next_id += 1
            return npc
        return None

    def _kind(self, player_sport: str) -> str:
        mix = MIX.get(player_sport, MIX["bike"])
        x, acc = self.rng.random(), 0.0
        for k, p in mix.items():
            acc += p
            if x <= acc:
                return k
        return "bike"

    def position(self, n: Npc) -> tuple[float, float, float, float]:
        return self.world.at(n.edge, n.fwd, n.s)

    # ------------------------------------------------------------ passo
    def tick(self, now: float, dt: float, px: float, py: float, player_sport: str,
             can_wave: bool = False, heading: float | None = None) -> Npc | None:
        """Um passo de todos. Devolve o NPC que acabou de acenar (se algum)."""
        self._check -= dt
        if self._check <= 0:
            self._check = 2.0
            keep = []
            for n in self.npcs:
                x, y, _, _ = self.position(n)
                if math.dist((x, y), (px, py)) <= DESPAWN_M:
                    keep.append(n)
            self.npcs = keep
            tries = 0
            while len(self.npcs) < self.count and tries < 4:      # poucos de cada vez: não pesa no passo
                tries += 1
                n = self._spawn(self._kind(player_sport), px, py)
                if n is not None:
                    self.npcs.append(n)
        waved = None
        for n in self.npcs:
            if n.wave_until > 0:
                if now >= n.wave_until:
                    n.wave_until = -1.0
                else:
                    n.v = 0.0
                    n.power_w = 0.0 if n.kind != "run" else None
                    n.cadence = 0.0
                    n.hr += (85 - n.hr) * min(1.0, dt / 30)
                    continue
            self._sensors(n, dt)
            self._advance(n, n.v * dt)
        if any(n.gone for n in self.npcs):
            self.npcs = [n for n in self.npcs if not n.gone]
        if can_wave and now - self._last_wave >= WAVE_EVERY_S:
            near = []
            for n in self.npcs:
                if n.kind == player_sport and n.kind != "row":
                    x, y, _, _ = self.position(n)
                    d = math.dist((x, y), (px, py))
                    if heading is not None:                     # à frente (o atleta vê-o acenar)
                        bearing = math.degrees(math.atan2(y - py, x - px))
                        if abs((bearing - heading + 180) % 360 - 180) > 60:
                            continue
                    if 8 <= d <= WAVE_M:
                        near.append((d, n.id, n))
            if near:
                waved = min(near)[2]
                waved.wave_until = now + WAVE_S
                self._last_wave = now
        return waved

    def stop_waving(self, npc_id: int | None = None) -> None:
        for n in self.npcs:
            if npc_id is None or n.id == npc_id:
                n.wave_until = -1.0

    def _grade(self, n: Npc) -> float:
        acc = 0.0
        for length, gr in n.edge.profile_dir(n.fwd):
            acc += length
            if acc >= n.s:
                return gr
        return 0.0

    def _sensors(self, n: Npc, dt: float) -> None:
        """Os «aparelhos» do NPC: esforço que oscila, mais nas rampas, menos a descer."""
        r = self.rng
        n.drift += (-n.drift * dt / 40.0) + r.gauss(0, 0.012) * math.sqrt(max(dt, 1e-3))
        grade = self._grade(n) if n.kind != "row" else 0.0
        effort = n.base + n.drift
        if grade > 3:
            effort += min(0.25, (grade - 3) * 0.03)
        elif grade < -3 and n.kind == "bike":
            effort *= max(0.0, 1 + (grade + 3) * 0.2)          # deixa correr nas descidas
        effort = max(0.0, min(1.3, effort))
        if n.kind == "bike":
            n.power_w = n.threshold * effort
            target = Bike(n.weight_kg, n.threshold).speed(max(n.power_w, 1.0), grade)
            n.cadence = 0.0 if effort < 0.05 else 80 + 10 * (effort - 0.6)
        elif n.kind == "run":
            n.power_w = None
            target = Runner(n.weight_kg, n.threshold).speed_at(max(effort, 0.3), grade)
            n.cadence = 160 + 20 * effort
        else:
            n.power_w = n.threshold * effort
            target = Rower(n.weight_kg, n.threshold).speed_at(max(effort, 0.05))
            n.cadence = 18 + 10 * effort
        if n.kind == "bike":                                    # trava nas descidas, como toda a gente
            target = min(target, MAX_DOWN_MPS if grade < -4 else MAX_BIKE_MPS)
        elif n.kind == "run":
            target = min(target, 6.5)
        n.v += (target - n.v) * min(1.0, dt / 3.0)
        n.hr += ((90 + 80 * effort) - n.hr) * min(1.0, dt / 25.0)

    def _advance(self, n: Npc, moved: float) -> None:
        n.km += moved / 1000
        n.s += moved
        guard = 0
        while n.s >= n.edge.length and guard < 20:
            guard += 1
            n.s -= n.edge.length
            j = self.g.end_of(n.edge, n.fwd)
            outs = self.g.outgoing(j, n.kind, self._access(n.kind))
            fwd_outs = [(e, f) for e, f in outs if e.id != n.edge.id]
            choice = fwd_outs or outs
            if not choice:
                n.s = 0.0
                back = not n.fwd                                # rua sem saída: volta para trás…
                if n.edge.allows(n.kind, back) and self._access(n.kind).can_use(self.g, n.edge, back):
                    n.fwd = back
                    continue
                n.gone = True                                   # …ou, num sentido único, sai de cena
                return
            # prefere seguir mais ou menos em frente (as pessoas não andam aos zigue-zagues)
            _, _, _, head = self.world.at(n.edge, n.fwd, n.edge.length)
            weights = []
            for e, f in choice:
                _, _, _, h2 = self.world.at(e, f, min(5.0, e.length))
                turn = abs((h2 - head + 180) % 360 - 180)
                weights.append(3.0 if turn < 35 else 1.0)
            n.edge, n.fwd = self.rng.choices(choice, weights)[0]

    # ------------------------------------------------------------ ecrã
    def view(self, px: float, py: float) -> list[dict]:
        out = []
        for n in self.npcs:
            x, y, z, h = self.position(n)
            d = math.dist((x, y), (px, py))
            if d > VIEW_M:
                continue
            out.append({"id": n.id, "k": n.kind, "n": n.name, "c": n.color, "x": round(x, 1), "y": round(y, 1),
                        "z": round(z, 1), "h": round(h), "v": round(n.v * 3.6, 1),
                        "w": round(n.power_w) if n.power_w is not None else None, "hr": round(n.hr),
                        "cad": round(n.cadence), "d": round(d), "wave": n.waving,
                        "street": n.edge.name or ""})
        out.sort(key=lambda o: o["d"])
        return out
