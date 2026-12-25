"""Corridas e pelotões contra NPCs, com vácuo.

**Vácuo.** Atrás de outro ciclista o ar já vem em movimento: a resistência do
ar cai até ~35 % na roda de trás e mais no meio de um grupo. No jogo isso
entra na física (a mesma potência dá mais velocidade) e no rolo: a força que se
poupa ao ar converte-se em declive e o rolo recebe menos declive — sente-se a
pedalada a aliviar quando se entra na roda.

**Pelotão.** Os NPCs pedalam com a mesma física do atleta e um «cérebro»
simples: quem vai na frente puxa ao ritmo do grupo e, ao fim de um bocado,
encosta e deixa passar (rodar); quem vai atrás segue a roda, com a potência que
for precisa para manter a distância — até onde as pernas deixam. Cada NPC tem
FTP, peso, uma reserva anaeróbia (W′, gasta acima do limiar e recuperada
abaixo) e um sprint.

**Corridas** nos velódromos e crits: categorias por W/kg (E a A), partida
lançada depois da contagem, ataques ao longo da prova (quem tem pernas segue,
quem não tem fica), sprint final e classificação ao segundo.

**Grupos na cidade**: um pelotão que sai de onde estás para um passeio em Z2,
com o percurso no GPS. Na roda deles faz-se Z2 a sério; ficar para trás
mais de um minuto é ficar sozinho.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from ..shared import physics
from ..shared.physics import DEFAULT_CDA, DEFAULT_CRR, BIKE_KG

# ------------------------------------------------------------------ vácuo
DRAFT_FULL_M = 2.6         # distância entre centros (≈ 0,8 m entre rodas): vácuo todo
DRAFT_END_M = 9.0          # daqui para trás já não há vácuo que se sinta
DRAFT_MAX = 0.35           # na roda de um ciclista
DRAFT_PER_RIDER = 0.025    # cada ciclista a mais à frente (até 15 m) ajuda um pouco
DRAFT_GROUP_MAX = 0.50     # no meio do pelotão
GROUP_AHEAD_M = 15.0


def draft_saving(gap_m: float | None, ahead_n: int = 1) -> float:
    """Fração da resistência do ar que se poupa a `gap_m` metros (entre centros) de quem vai à frente."""
    if gap_m is None or gap_m <= 0 or gap_m >= DRAFT_END_M:
        return 0.0
    if gap_m < 1.0:                       # ao lado (meia roda): um pouco de abrigo
        base = 0.12
    elif gap_m <= DRAFT_FULL_M:
        base = DRAFT_MAX
    else:
        base = DRAFT_MAX * (DRAFT_END_M - gap_m) / (DRAFT_END_M - DRAFT_FULL_M)
    extra = DRAFT_PER_RIDER * max(0, ahead_n - 1) if base > 0.2 else 0.0
    return round(min(DRAFT_GROUP_MAX, base + extra), 3)


def grade_relief(saving: float, v_mps: float, mass_kg: float, cda: float = DEFAULT_CDA) -> float:
    """Declive (%) equivalente ao ar que se poupa: é isto que se tira ao declive enviado ao rolo."""
    if saving <= 0 or v_mps <= 0 or mass_kg <= 0:
        return 0.0
    force = saving * 0.5 * physics.RHO * cda * v_mps * v_mps
    return force / (mass_kg * physics.G) * 100.0


def draft_in_world(px: float, py: float, heading: float, others) -> tuple[float, str | None]:
    """Vácuo no mundo aberto: `others` = [(x, y, rumo, nome)] de ciclistas.

    Conta quem vai à frente, na mesma direção (±35°) e quase na mesma linha (≤ 1,6 m ao lado).
    """
    hx, hy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    best, name, n = None, None, 0
    for x, y, h, nm in others:
        dx, dy = x - px, y - py
        along = dx * hx + dy * hy
        side = abs(-dx * hy + dy * hx)
        if along <= 0 or along > GROUP_AHEAD_M or abs((h - heading + 180) % 360 - 180) > 35:
            continue
        if side > 1.6:
            continue
        n += 1
        if best is None or along < best:
            best, name = along, nm
    s = draft_saving(best, n)
    return s, (name if s > 0 else None)


# ------------------------------------------------------------------ ciclistas
NAMES = ("Rui", "Ana", "Tiago", "Marta", "João", "Inês", "Pedro", "Sara", "Miguel", "Rita", "Nuno", "Catarina",
         "Bruno", "Joana", "André", "Beatriz", "Hugo", "Leonor", "Diogo", "Mariana", "Filipe", "Carla", "Vasco",
         "Teresa", "Gonçalo", "Sofia", "Duarte", "Helena", "Amina", "Kenji", "Lucas", "Olga", "Priya", "Yusuf",
         "Tomás", "Matilde", "Afonso", "Lara", "Rafael", "Bianca", "Salvador", "Clara")
COLORS = (0x2f80ed, 0x27ae60, 0x9b51e0, 0xf2c94c, 0x56ccf2, 0xeb5757, 0x6fcf97, 0xbb6bd9, 0xf2994a, 0x219653,
          0x2d9cdb, 0xe0e0e0, 0xff7eb6, 0x00b3a4)


@dataclass
class Rider:
    id: int
    name: str
    color: int
    weight_kg: float
    ftp_w: float
    wprime_j: float                     # reserva acima do limiar
    sprint: float                       # potência de sprint (× FTP)
    lane: float                         # metros para o lado (só no desenho)
    d: float = 0.0                      # metros desde a partida
    v: float = 0.0
    power_w: float = 0.0
    wbal: float = 0.0
    draft: float = 0.0
    hr: float = 95.0
    attack_until: float = -1.0
    attack_w: float = 0.0
    rest_until: float = -1.0
    lead_since: float | None = None
    finish_t: float | None = None

    def __post_init__(self):
        self.wbal = self.wprime_j

    @property
    def mass(self) -> float:
        return self.weight_kg + BIKE_KG

    @property
    def resting(self) -> bool:
        return self.rest_until > 0


def make_riders(rng: random.Random, n: int, wkg: tuple[float, float], start_id: int = 1,
                weight: tuple[float, float] = (58.0, 85.0)) -> list[Rider]:
    names = rng.sample(NAMES, min(n, len(NAMES)))
    out = []
    for i in range(n):
        w = rng.uniform(*weight)
        lane = rng.choice((-1, 1)) * rng.uniform(0.6, 1.8)
        out.append(Rider(start_id + i, names[i % len(names)], rng.choice(COLORS), round(w, 1),
                         round(rng.uniform(*wkg) * w), rng.uniform(11000, 24000), rng.uniform(1.6, 2.4), lane))
    return out


PLAYER = 0                       # o id do atleta nas listas de posições


class Pack:
    """O cérebro e a física de um grupo de NPCs numa linha (circuito ou percurso)."""

    FOLLOW_GAP_M = 1.9            # entre centros: a roda de quem vai à frente
    CONTACT_M = 25.0              # até aqui ainda se «está no grupo»
    CHASE_M = 90.0                # quem está a menos disto de alguém à frente persegue
    PULL_S = (20.0, 45.0)         # tempo na frente antes de encostar
    REST_S = 9.0

    def __init__(self, riders: list[Rider], grade_at, rng: random.Random):
        self.riders = riders
        self.grade_at = grade_at          # grade_at(d) → %
        self.rng = rng
        self.player_d: float | None = None
        self.player_v = 0.0

    # quem vai à frente de cada um
    def _order(self) -> list[tuple[float, float, int]]:
        pts = [(r.d, r.v, r.id) for r in self.riders if r.finish_t is None and not r.resting]
        if self.player_d is not None:
            pts.append((self.player_d, self.player_v, PLAYER))
        pts.sort()
        return pts

    def ahead_of(self, d: float, me: int, order=None) -> tuple[float | None, float, int, int | None]:
        """(distância a quem vai à frente, a velocidade dele, quantos até 15 m, id)."""
        order = order if order is not None else self._order()
        gap = v = who = None
        n = 0
        for od, ov, oid in order:
            if oid == me or od <= d:
                continue
            g = od - d
            if g <= GROUP_AHEAD_M:
                n += 1
            if gap is None:
                gap, v, who = g, ov, oid
            if g > GROUP_AHEAD_M:
                break
        return gap, (v or 0.0), n, who

    def player_draft(self) -> tuple[float, int | None]:
        if self.player_d is None:
            return 0.0, None
        gap, _, n, who = self.ahead_of(self.player_d, PLAYER)
        s = draft_saving(gap, n)
        return s, (who if s > 0 else None)

    def step(self, dt: float, t: float, pace, sprint_left: float | None = None,
             course_end: float | None = None) -> None:
        """Um passo. `pace(r)` → potência de quem vai na frente (W); `sprint_left`: metros a partir
        dos quais se sprinta para a meta em `course_end`."""
        order = self._order()
        for r in self.riders:
            if r.finish_t is not None and course_end is None:
                continue
            gap, v_ahead, n, _ = self.ahead_of(r.d, r.id, order)
            r.draft = draft_saving(gap, n)
            grade = self.grade_at(r.d)
            cda = DEFAULT_CDA * (1 - r.draft)
            fresh = r.wbal > 0.15 * r.wprime_j
            cap = r.ftp_w * (1.6 if fresh else 1.02)
            to_go = (course_end - r.d) if course_end is not None else None
            if r.finish_t is not None:
                p = 0.45 * r.ftp_w                                  # já acabou: a rolar
            elif r.attack_until > t:
                p = r.attack_w
            elif sprint_left is not None and to_go is not None and to_go <= sprint_left and r.wbal > 0.05 * r.wprime_j:
                p = r.ftp_w * r.sprint
            elif r.resting:
                p = 0.62 * r.ftp_w                                  # encostou: deixa passar e volta à roda
                if t >= r.rest_until or (gap is not None and gap < 3.0):
                    r.rest_until = -1.0
            elif gap is not None and gap < self.CONTACT_M:
                r.lead_since = None
                want = v_ahead + 0.5 * (gap - self.FOLLOW_GAP_M)
                want = max(0.0, min(want, v_ahead + 3.0))
                p = physics.power_required(r.mass, cda, DEFAULT_CRR, max(want, 0.5), grade / 100) \
                    + r.mass * (want - r.v) * max(r.v, 1.0) / 1.5
                p = max(0.0, min(p, cap))
            else:                                                   # na frente (ou sozinho)
                p = pace(r)
                if gap is not None and gap < self.CHASE_M and r.wbal > 0.4 * r.wprime_j:
                    p = max(p, 1.05 * r.ftp_w)                      # alguém fugiu: persegue
                if r.lead_since is None:
                    r.lead_since = t + self.rng.uniform(*self.PULL_S)
                elif t >= r.lead_since and self._someone_behind(r, order):
                    r.rest_until, r.lead_since = t + self.REST_S, None    # encosta e deixa passar
                p = min(p, cap)
            r.power_w = p
            if p > r.ftp_w:
                r.wbal = max(0.0, r.wbal - (p - r.ftp_w) * dt)
            else:
                r.wbal = min(r.wprime_j, r.wbal + (r.ftp_w - p) * dt * 0.6 * (1.1 - r.wbal / r.wprime_j))
            steps = max(1, math.ceil(dt / 0.25))
            for _ in range(steps):
                r.v = physics.step_velocity(r.mass, cda, DEFAULT_CRR, r.v, p, grade / 100, dt / steps)
            prev = r.d
            r.d += r.v * dt
            r.hr += ((95 + 85 * min(1.3, p / r.ftp_w)) - r.hr) * min(1.0, dt / 20)
            if course_end is not None and r.finish_t is None and prev < course_end <= r.d:
                r.finish_t = t - (r.d - course_end) / max(r.v, 0.1)

    def _someone_behind(self, r: Rider, order) -> bool:
        return any(0 < r.d - od < 4.0 for od, _, oid in order if oid != r.id)

    def front_group(self) -> list[Rider]:
        """Os da frente da corrida: quem vai a menos de 25 m do seguinte (a partir do primeiro)."""
        live = sorted([r for r in self.riders if r.finish_t is None], key=lambda r: -r.d)
        out = []
        for r in live:
            if out and out[-1].d - r.d > self.CONTACT_M:
                break
            out.append(r)
        return out


def lateral(x: float, y: float, h: float, lane: float) -> tuple[float, float]:
    a = math.radians(h)
    return x - math.sin(a) * lane, y + math.cos(a) * lane


def rider_view(r: Rider, x: float, y: float, z: float, h: float, px: float, py: float, extra=None) -> dict:
    x, y = lateral(x, y, h, r.lane)
    out = {"id": 10000 + r.id, "k": "bike", "n": r.name, "c": r.color, "x": round(x, 1), "y": round(y, 1),
           "z": round(z, 1), "h": round(h), "v": round(r.v * 3.6, 1), "w": round(r.power_w),
           "hr": round(r.hr), "cad": 0 if r.power_w < 10 else round(86 + 8 * min(1.5, r.power_w / r.ftp_w)),
           "d": round(math.dist((x, y), (px, py))), "wave": False, "street": "",
           "wkg": round(r.ftp_w / r.weight_kg, 1), "draft": round(r.draft * 100)}
    if extra:
        out.update(extra)
    return out


# ------------------------------------------------------------------ corridas nos recintos
CATEGORIES = (("E", "Iniciação", 1.8, 2.4), ("D", "Categoria D", 2.4, 2.9), ("C", "Categoria C", 2.9, 3.4),
              ("B", "Categoria B", 3.4, 4.0), ("A", "Categoria A", 4.0, 4.8))
LENGTHS = {"curta": 10, "media": 20, "longa": 40}          # minutos, mais ou menos
LENGTH_NAMES = {"curta": "curta (~10 min)", "media": "média (~20 min)", "longa": "longa (~40 min)"}
COUNTDOWN_S = 5.0
LAUNCH_MPS = 8.5                                           # partida lançada: todos a ~30 km/h
PACE = (0.86, 0.90, 0.96)                                  # quem puxa: início, meio, última volta (× FTP)


def category(cid: str):
    for c in CATEGORIES:
        if c[0] == cid:
            return c
    raise ValueError(f"categoria desconhecida: {cid}")


def suggested_category(ftp_w: float, weight_kg: float) -> str:
    wkg = ftp_w / max(weight_kg, 1)
    for cid, _, lo, hi in CATEGORIES:
        if wkg < hi:
            return cid
    return CATEGORIES[-1][0]


def laps_for(lap_m: float, length: str, cat: str) -> int:
    lo, hi = category(cat)[2:]
    v = 8.6 + 1.0 * (lo + hi) / 2                          # ~11 m/s em grupo, mais nas categorias de cima
    return max(2, round(LENGTHS[length] * 60 * v / lap_m))


@dataclass
class Race:
    circuit: object
    cat: str
    laps: int
    player_name: str = "Tu"
    player_weight: float = 75.0
    seed: int = 0
    field_n: int = 15
    t: float = 0.0
    countdown: float = COUNTDOWN_S
    state: str = "partida"                    # partida, corrida, terminada
    player_finish: float | None = None
    events: list = field(default_factory=list)
    _next_attack: float = 0.0
    _player_in_front: bool = True
    _said: set = field(default_factory=set)

    def __post_init__(self):
        self.rng = random.Random(f"corrida:{self.seed}")
        c = category(self.cat)
        riders = make_riders(self.rng, self.field_n, (c[2], c[3]))
        half = self.circuit.width / 2 - 0.5
        for i, r in enumerate(riders):                    # grelha: 3 por fila, atrás da linha
            row, col = divmod(i + 1, 3)
            r.d = -2.2 * row
            r.lane = max(-half, min(half, (col - 1) * 1.4 + self.rng.uniform(-0.2, 0.2)))
            if abs(r.lane) < 0.5:
                r.lane = 0.6 if r.lane >= 0 else -0.6
        lap = self.circuit.lap_m
        self.pack = Pack(riders, lambda d: self.circuit.grade(d % lap, 20.0), self.rng)
        self.total_m = self.laps * lap
        self._next_attack = self.rng.uniform(40, 90)
        self.sprint_m = min(300.0, max(150.0, lap * 0.8)) if lap < 400 else 300.0

    @property
    def lap_m(self) -> float:
        return self.circuit.lap_m

    def say(self, text: str) -> None:
        self.events.append(text)

    def drain(self) -> list[str]:
        out, self.events = self.events, []
        return out

    def frozen(self) -> bool:
        return self.state == "partida"

    def tick(self, dt: float, player_d: float, player_v: float) -> None:
        if dt <= 0:
            return
        if self.state == "partida":
            before = math.ceil(self.countdown)
            self.countdown -= dt
            now = math.ceil(self.countdown)
            if now < before and now > 0:
                self.say(f"🏁 {now}…")
            if self.countdown <= 0:
                self.state = "corrida"
                for r in self.pack.riders:
                    r.v = LAUNCH_MPS
                self.say(f"🏁 Partida! {self.laps} voltas · {category(self.cat)[1]}")
            return
        self.t += dt
        pk = self.pack
        pk.player_d, pk.player_v = (player_d if self.player_finish is None else None), player_v
        progress = max(0.0, max((r.d for r in pk.riders), default=0.0)) / self.total_m
        last_lap = progress >= 1 - self.lap_m / self.total_m
        base = PACE[2] if last_lap else PACE[1] if progress > 0.4 else PACE[0]
        pk.step(dt, self.t, lambda r: base * r.ftp_w, sprint_left=self.sprint_m, course_end=self.total_m)
        self._attacks(progress)
        if self.player_finish is None and player_d >= self.total_m:
            self.player_finish = self.t - (player_d - self.total_m) / max(player_v, 0.1)
            self.state = "terminada"
            pos = self.player_place()
            self.say(f"🏁 Chegaste em {pos}.º de {len(pk.riders) + 1} · {fmt_s(self.player_finish)}"
                     + (" · 🥇 venceste!" if pos == 1 else " · 🏆 pódio!" if pos <= 3 else ""))
        elif self.player_finish is None:
            self._player_news(player_d)

    def _attacks(self, progress: float) -> None:
        if self.t < self._next_attack or progress > 1 - self.sprint_m / self.total_m:
            return
        front = self.pack.front_group()
        cands = [r for r in front if r.wbal > 0.7 * r.wprime_j and r.attack_until < self.t and not r.resting]
        self._next_attack = self.t + self.rng.uniform(40, 100) * (1 - 0.4 * progress)
        if len(front) < 3 or not cands:
            return
        r = self.rng.choice(cands)
        r.attack_until = self.t + self.rng.uniform(12, 30)
        r.attack_w = r.ftp_w * self.rng.uniform(1.25, 1.6)
        r.lead_since = None
        self.say(f"⚡ {r.name} ataca! ({r.ftp_w / r.weight_kg:.1f} W/kg)".replace(".", ","))

    def _player_news(self, player_d: float) -> None:
        front = self.pack.front_group()
        if not front:
            return
        lead_d = front[0].d
        in_front = player_d >= lead_d - 25 or player_d >= front[-1].d - 25
        if self._player_in_front and not in_front:
            gap_s = (lead_d - player_d) / max(front[-1].v, 1.0)
            self.say(f"Perdeste o grupo da frente (+{gap_s:.0f} s)")
        elif not self._player_in_front and in_front:
            self.say("De volta ao grupo da frente 💪")
        self._player_in_front = in_front
        lap_now = int(max(player_d, 0) // self.lap_m)
        if lap_now == self.laps - 1 and "sino" not in self._said:
            self._said.add("sino")
            self.say("🔔 Última volta!")

    # ------------------------------------------------------------ classificação
    def standings(self, player_d: float) -> list[dict]:
        rows = []
        for r in self.pack.riders:
            rows.append({"id": r.id, "name": r.name, "d": r.d, "fin": r.finish_t, "wkg": round(r.ftp_w / r.weight_kg, 1)})
        rows.append({"id": PLAYER, "name": self.player_name, "d": player_d, "fin": self.player_finish,
                     "wkg": None, "you": True})
        rows.sort(key=lambda x: (0, x["fin"]) if x["fin"] is not None else (1, -x["d"]))
        return rows

    def player_place(self, player_d: float | None = None) -> int:
        pd = player_d if player_d is not None else self.total_m
        for i, r in enumerate(self.standings(pd)):
            if r["id"] == PLAYER:
                return i + 1
        return len(self.pack.riders) + 1

    def view(self, player_d: float, player_v: float) -> dict:
        rows = self.standings(player_d)
        lead = rows[0]
        lead_v = max(player_v, 1.0)
        out = []
        for i, r in enumerate(rows):
            if r["fin"] is not None and lead["fin"] is not None:
                gap = r["fin"] - lead["fin"]
            else:
                gap = (lead["d"] - r["d"]) / lead_v if lead["fin"] is None else None
            out.append({"pos": i + 1, "name": r["name"], "you": r.get("you", False), "wkg": r["wkg"],
                        "gap_s": round(gap, 1) if gap is not None else None, "done": r["fin"] is not None,
                        "time": round(r["fin"], 1) if r["fin"] is not None else None})
        me = next(o for o in out if o["you"])
        lap = min(self.laps, int(max(player_d, 0) // self.lap_m) + 1)
        return {"state": self.state, "countdown": max(0, math.ceil(self.countdown)) if self.state == "partida" else 0,
                "cat": self.cat, "cat_name": category(self.cat)[1], "laps": self.laps, "lap": lap,
                "to_go_m": round(max(0.0, self.total_m - player_d)), "place": me["pos"], "field": len(out),
                "t": round(self.t, 1), "table": [o for o in out if o["pos"] <= 6 or abs(o["pos"] - me["pos"]) <= 2]}

    def riders_view(self, px: float, py: float) -> list[dict]:
        out = []
        for r in self.pack.riders:
            x, y, z, h = self.circuit.at(r.d % self.lap_m)
            out.append(rider_view(r, x, y, z, h, px, py))
        return out

    def result(self, player_d: float) -> dict:
        rows = self.standings(player_d)
        lead_t = rows[0]["fin"]
        table = []
        for i, r in enumerate(rows):
            fin = r["fin"]
            if fin is None and r["id"] != PLAYER:            # ainda em prova: o tempo que lhe falta, ao ritmo dele
                rr = next(x for x in self.pack.riders if x.id == r["id"])
                fin = self.t + max(0.0, self.total_m - rr.d) / max(rr.v, 3.0)
            table.append({"pos": i + 1, "name": r["name"], "you": r.get("you", False), "wkg": r["wkg"],
                          "time": round(fin, 1) if fin is not None else None,
                          "gap_s": round(fin - lead_t, 1) if fin is not None and lead_t is not None else None})
        table.sort(key=lambda x: (x["time"] is None, x["time"] or 0))
        for i, row in enumerate(table):
            row["pos"] = i + 1
        me = next(r for r in table if r["you"])
        finished = self.player_finish is not None
        return {"venue": self.circuit.name, "cat": self.cat, "cat_name": category(self.cat)[1], "laps": self.laps,
                "km": round(self.total_m / 1000, 2), "finished": finished, "place": me["pos"] if finished else None,
                "field": len(table), "time": round(self.player_finish, 1) if finished else None,
                "table": table[:20]}


def race_stars(place: int | None, field_n: int) -> list[int]:
    """Estrelas (XP) pela classificação: vitória 3 ★, pódio 2 ★, primeira metade 1 ★."""
    if place is None:
        return []
    if place == 1:
        return [5, 5, 5]
    if place <= 3:
        return [5, 5]
    if place <= field_n / 2:
        return [5]
    return []


def fmt_s(s: float) -> str:
    m, sec = divmod(max(0.0, s), 60)
    return f"{int(m)}:{sec:04.1f}".replace(".", ",")


# ------------------------------------------------------------------ grupos na cidade
GROUP_PACES = {"tranquilo": (0.62, "Z2 tranquilo"), "z2": (0.70, "Z2"), "rapido": (0.80, "Z2 rápido")}
WAIT_M = 5.0                # o grupo espera (a rolar devagar) até estares na roda
EASE_M = 12.0               # se ficas mais para trás do que isto, o grupo abranda um pouco
DROP_M = 60.0               # mais longe do que isto…
DROP_S = 60.0               # …durante isto: o grupo segue sem ti


@dataclass
class GroupRide:
    world: object
    path: list                         # [(aresta, sentido)]
    destination: str
    pace: str
    player_ftp: float
    player_weight: float
    start_d: float = 0.0
    seed: int = 0
    n: int = 8
    state: str = "espera"              # espera, contigo, sozinho, fim
    joined_s: float = 0.0
    events: list = field(default_factory=list)
    _behind_s: float = 0.0
    _wait_s: float = 0.0               # há quanto tempo o grupo está à espera na meta
    _i: int = 0                        # onde estava o atleta no percurso (para procurar perto)
    _eased: bool = False
    t: float = 0.0

    def __post_init__(self):
        g = self.world.g
        self.cum = [0.0]
        for eid, _ in self.path:
            self.cum.append(self.cum[-1] + g.edges[eid].length)
        self.length = self.cum[-1]
        self.rng = random.Random(f"grupo:{self.seed}")
        ftp_wkg = self.player_ftp / max(self.player_weight, 1)
        riders = make_riders(self.rng, self.n, (ftp_wkg * 0.95, ftp_wkg * 1.2))
        for i, r in enumerate(riders):                      # dois a dois, à frente do atleta
            row, col = divmod(i, 2)
            r.d = self.start_d + 25.0 + 2.2 * (self.n // 2 - row)
            r.lane = -0.7 if col == 0 else 0.7
            r.v = 4.0
        self.pack = Pack(riders, self._grade, self.rng)
        self.intensity, self.pace_name = GROUP_PACES[self.pace]

    def _edge_at(self, d: float) -> tuple[int, float]:
        lo, hi = 0, len(self.path) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.cum[mid] <= d:
                lo = mid
            else:
                hi = mid - 1
        return lo, d - self.cum[lo]

    def _grade(self, d: float) -> float:
        i, off = self._edge_at(max(0.0, min(d, self.length - 0.1)))
        eid, fwd = self.path[i]
        acc = 0.0
        for length, gr in self.world.g.edges[eid].profile_dir(fwd):
            acc += length
            if acc >= off:
                return gr
        return 0.0

    def point_at(self, d: float):
        i, off = self._edge_at(max(0.0, min(d, self.length)))
        eid, fwd = self.path[i]
        e = self.world.g.edges[eid]
        return self.world.at(e, fwd, min(off, e.length))

    def player_on_path(self, nav) -> float | None:
        """Onde vai o atleta no percurso do grupo (None: fora dele)."""
        key = (nav.edge.id, nav.forward)
        for i in range(max(0, self._i - 2), min(len(self.path), self._i + 6)):
            if self.path[i] == key:
                self._i = i
                return self.cum[i] + nav.offset_m
        return None

    def say(self, text: str) -> None:
        self.events.append(text)

    def drain(self) -> list[str]:
        out, self.events = self.events, []
        return out

    def tail(self) -> Rider | None:
        live = [r for r in self.pack.riders if r.d < self.length]
        return min(live, key=lambda r: r.d) if live else None

    def tick(self, dt: float, player_d: float | None, player_v: float) -> None:
        if dt <= 0 or self.state == "fim":
            return
        self.t += dt
        pk = self.pack
        with_us = self.state in ("espera", "contigo")
        pk.player_d, pk.player_v = (player_d if with_us else None), player_v
        tail = self.tail()
        if tail is None:
            if self.state == "contigo":                         # na roda até ao fim: esperam por ti na meta
                near = player_d is not None and player_d >= self.length - DROP_M
                self._wait_s += dt
                if near and self._wait_s < 60:
                    self.joined_s += dt
                    return
                if near or (player_d is None and self._i >= len(self.path) - 1):
                    self._arrived_together()
                    return
            self.state = "fim"
            self.say(f"👥 O grupo chegou a {self.destination}: obrigado pela companhia!")
            return
        gap = (tail.d - player_d) if player_d is not None else None
        if self.state == "espera":
            pace = lambda r: (0.40 if gap is None or gap < 80 else 0.2) * r.ftp_w   # a rolar devagar à tua espera
            if gap is not None and gap <= WAIT_M:
                self.state = "contigo"
                self.say(f"👥 Entraste no grupo ({self.pace_name}, para {self.destination}): fica na roda")
        else:
            ease = 0.85 if self.state == "contigo" and gap is not None and EASE_M < gap <= DROP_M else 1.0
            if ease < 1 and not self._eased:
                self.say("👥 O grupo abranda um pouco: volta à roda")
            self._eased = ease < 1
            pace = lambda r: ease * self.intensity * self.player_ftp * r.weight_kg / self.player_weight
        if self.state == "contigo":
            self.joined_s += dt
            far = gap is None or gap > DROP_M
            self._behind_s = self._behind_s + dt if far else 0.0
            if player_d is None and self._i >= len(self.path) - 1:
                self._arrived_together()                        # o percurso acabou
                return
            if player_d is None:
                self.state = "sozinho"
                self.say("👥 Saíste do percurso do grupo: seguem sem ti")
            elif self._behind_s >= DROP_S:
                self.state = "sozinho"
                self.say("👥 Ficaste para trás: o grupo seguiu sem ti")
        pk.step(dt, self.t, pace)
        for r in pk.riders:
            if r.d >= self.length:
                r.d, r.v = self.length, 0.0

    def _arrived_together(self) -> None:
        self.state = "fim"
        self.say(f"👥 Chegaste a {self.destination} com o grupo ({self.joined_s / 60:.0f} min na roda): "
                 "obrigado pela companhia!")

    def gone(self, px: float, py: float) -> bool:
        if self.state == "fim":
            return True
        if self.state != "sozinho":
            return False
        x, y, _, _ = self.point_at(self.tail().d if self.tail() else self.length)
        return math.dist((x, y), (px, py)) > 1200

    def riders_view(self, px: float, py: float) -> list[dict]:
        out = []
        for r in self.pack.riders:
            x, y, z, h = self.point_at(r.d)
            if math.dist((x, y), (px, py)) > 900:
                continue
            out.append(rider_view(r, x, y, z, h, px, py, {"group": True}))
        return out

    def view(self, player_d: float | None) -> dict:
        tail = self.tail()
        gap = (tail.d - player_d) if tail is not None and player_d is not None else None
        speeds = [r.v for r in self.pack.riders]
        return {"state": self.state, "pace": self.pace, "pace_name": self.pace_name, "destination": self.destination,
                "riders": len(self.pack.riders), "gap_m": round(gap) if gap is not None else None,
                "kmh": round(sum(speeds) / len(speeds) * 3.6, 1) if speeds else 0,
                "left_km": round(max(0.0, self.length - (player_d or 0.0)) / 1000, 1),
                "joined_min": round(self.joined_s / 60, 1)}
