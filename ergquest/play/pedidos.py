"""Os pedidos à volta do atleta: o raio de procura, o resumo e as surpresas da rua.

* **Raio** — o telemóvel procura pedidos perto; o atleta pode alargar o raio (×2 ou ×4).
  A área do nível manda sempre: um raio maior não abre zonas fechadas.
* **Resumo** — antes de aceitar: de quem é o pedido, a altimetria daqui até à origem (e, depois
  do separador, da origem até ao fim), o prazo e o XP que se pode ganhar.
* **Surpresas** — pedidos que não aparecem no telemóvel nem no mapa: só se veem na rua (ou na
  água), à frente de quem passa, e desaparecem se ficarem para trás. Dão o dobro do XP: o que
  o serviço já dá, mais um bónus do mesmo valor com 5 estrelas (menos, com menos estrelas).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from ..game import missions, strength
from ..game.esforco import EASY, ZONE_XP, blend
from ..game.missions import Kind
from ..game.progression import XP_PER_STAR, XP_PER_TSS
from ..shared.movement import ascent
from ..world.navigation import route_profile
from .deliveries import RADIUS_X, Job
from .quests import Quest, Quests

STEEP_M = 100.0                     # «a rampa mais dura»: a média de 100 m seguidos
POINTS = 220                        # pontos da altimetria que vão para o ecrã

SEE_M = {"bike": 260.0, "run": 200.0, "row": 450.0}            # a esta distância já se vê na rua
AHEAD_M = {"bike": (180, 700), "run": (110, 400), "row": (250, 1600)}
EVERY_M = {"bike": (1500, 3500), "run": (600, 1400), "row": (1000, 2200)}
LIFE_S = 300.0
BEHIND_M = 120.0                    # passou por ela e já se afastou isto: ficou para trás
SURPRISES = {
    "bike": (
        (Kind.FOOD, "Rulote da Estrela", "A rulote ficou sem estafeta e tem um jantar a arrefecer"),
        (Kind.FOOD, "Banca das Castanhas", "Um pacote de castanhas acabadas de assar para entregar já"),
        (Kind.PARCEL, "Estafeta com o pneu furado", "Furou um pneu e pede-te que acabes a entrega"),
        (Kind.PARCEL, "Músico de rua", "Esqueceram-se das partituras: o concerto começa daqui a nada"),
    ),
    "run": (
        (Kind.EXPRESS, "Florista de rua", "Um ramo que tem de chegar antes de murchar"),
        (Kind.EXPRESS, "Médica à pressa", "Uma receita urgente que não pode esperar pelo trânsito"),
        (Kind.EXPRESS, "Estafeta com o pneu furado", "Furou um pneu: a última entrega vai a pé, contigo"),
    ),
    "row": (
        (Kind.FERRY, "Pescador sem gasóleo", "O motor calou-se: leva-lhe o peixe à doca"),
        (Kind.FERRY, "Veleiro à deriva", "Sem vento não chega a horas: leva tu a encomenda"),
        (Kind.FERRY, "Boia com carga", "Uma caixa perdida presa a uma boia: devolve-a à doca"),
    ),
}
ORIGIN = {Kind.FOOD: "restaurante", Kind.PARCEL: "loja", Kind.EXPRESS: "loja", Kind.FERRY: "doca",
          "taxi": "táxi", "recado": "pessoa", "perseguicao": "roubo", "salvamento": "pessoa na água"}


# ------------------------------------------------------------------ XP
def xp_estimate(seconds: float, intensity: float, robustness: float = 0.0, event_mult: float = 1.0,
                bonus: float = 0.0, zone: bool = False, weather: float = 0.0) -> dict:
    """O XP de um serviço feito a esta intensidade e com 5 estrelas (as contas de `session_xp`), mais o
    bónus de surpresa, o do esforço feito na zona e o do mau tempo (`weather`, 0 a 0,35)."""
    k = strength.xp_multiplier(robustness) * event_mult
    effort = seconds / 3600 * intensity ** 2 * 100 * XP_PER_TSS * k
    stars = 5 * XP_PER_STAR * k
    v = {"effort": round(effort), "stars": round(stars), "bonus": round(bonus * event_mult),
         "zone": round(ZONE_XP * event_mult) if zone else 0, "weather": round((effort + stars) * weather)}
    return {**v, "total": sum(v.values())}


# ------------------------------------------------------------------ altimetria
def line(world, nav, legs) -> tuple[list[tuple[float, float]], list[float]]:
    """[(metros, altitude)] da posição do atleta até ao fim dos `legs`, e onde acaba cada um."""
    out, d, marks = [], 0.0, []

    def add(e, fwd, a, b):
        nonlocal d
        pts = world.stretch(e, fwd, a, b)
        flat = [math.dist(p[:2], q[:2]) for p, q in zip(pts, pts[1:])]
        k = (b - a) / (sum(flat) or 1.0)
        if not out:
            out.append((d, pts[0][2]))
        for ln, p in zip(flat, pts[1:]):
            d += ln * k
            out.append((d, p[2]))

    if nav.remaining_on_edge > 0.5:
        add(nav.edge, nav.forward, nav.offset_m, nav.edge.length)
    for leg in legs:
        for eid, fwd in leg:
            e = world.g.edges[eid]
            add(e, fwd, 0.0, e.length)
        marks.append(d)
    return out, marks


def height_at(pts, s: float) -> float:
    for (a, za), (b, zb) in zip(pts, pts[1:]):
        if s <= b:
            return za if b <= a else za + (zb - za) * (s - a) / (b - a)
    return pts[-1][1]


def steepest(pts, a: float, b: float) -> float:
    """A rampa mais dura (%) entre `a` e `b`: a média de 100 m seguidos."""
    if b - a < STEEP_M:
        return round(max(0.0, (height_at(pts, b) - height_at(pts, a)) / max(b - a, 20.0) * 100), 1) if b > a else 0.0
    n = min(200, max(1, int((b - a - STEEP_M) / 25)))
    zs = [(a + (b - a - STEEP_M) * i / n) for i in range(n + 1)]
    return round(max(0.0, max((height_at(pts, s + STEEP_M) - height_at(pts, s)) for s in zs) / STEEP_M * 100), 1)


def thin(pts, marks) -> list[list[float]]:
    """A linha com passo regular (as paragens ficam sempre no sítio)."""
    end = pts[-1][0]
    at = sorted({end * i / POINTS for i in range(POINTS + 1)} | {m for m in marks if m <= end})
    out, k = [], 0
    for s in at:
        while k < len(pts) - 2 and pts[k + 1][0] < s:
            k += 1
        (a, za), (b, zb) = pts[k], pts[k + 1]
        z = za if b <= a else za + (zb - za) * min(1.0, max(0.0, (s - a) / (b - a)))
        out.append([round(s, 1), round(z, 1)])
    return out


def summary(ride, courier, quests: Quests, thing: Job | Quest, now: float, event_mult: float = 1.0) -> dict:
    """O resumo de um pedido, visto de onde o atleta está agora (com o prazo já acertado)."""
    nav, world, g = ride.nav, ride.world, ride.world.g
    here, first = nav.junction_ahead, nav.remaining_on_edge
    if isinstance(thing, Job):
        o = thing.order
        courier.retime(thing, here, first)
        stops = [thing.pickup, thing.dropoff]
        legs = [courier._route(here, thing.pickup.junction) or [], thing.route]
        v = courier.job_view(thing, now)
        v.update(service="entrega", title=o.source.name, text=thing.text, origin_kind=ORIGIN[o.kind] if not thing.bonus_xp else "pessoa")
        seconds, inten = blend([(o.approach_s, EASY[courier.sport]), (o.effort_s, o.intensity)]) if o.zone \
            else (o.expected_s, o.intensity)
        lift = courier.board.max_cargo_kg
        v["blocked"] = "pesa mais do que podes levar (a Robustez aumenta o limite)" if o.cargo_kg > lift else None
        v["blocked"] = v["blocked"] or courier.crowded(thing)
    else:
        q = thing
        quests.retime(q, here, first)
        stops, legs = quests.legs(q, here)
        v = quests.view(q, now)
        v.update(service="servico", origin_kind=ORIGIN[q.kind], blocked=None)
        seconds, inten = quests.load(q)
    pts, marks = line(world, nav, legs)
    if len(pts) < 2:                                     # mesmo à porta
        x, y, z, _ = ride.position()
        pts = [(0.0, z), (1.0, z)]
        marks = [m or 1.0 for m in marks]
    a, prev = [], 0.0
    for i, (m, leg, st) in enumerate(zip(marks, legs, stops)):
        a.append({"name": st.name, "street": st.street, "at_m": round(m), "km": round((m - prev) / 1000, 2),
                  "ascent_m": round(ascent([(first, nav.grade())] if i == 0 else []) + ascent(route_profile(g, leg))),
                  "steepest": steepest(pts, prev, m)})
        prev = m
    v["legs"], v["profile"], v["split_m"] = a, thin(pts, marks), round(marks[0])
    v["total_km"], v["expected_s"] = round(marks[-1] / 1000, 2), round(seconds)
    v["xp"] = xp_estimate(seconds, inten, courier.profile.robustness, event_mult, thing.bonus_xp,
                          zone=bool(v.get("effort")), weather=courier.env.xp_pct if courier.env is not None else 0.0)
    return v


# ------------------------------------------------------------------ surpresas
@dataclass
class Surprise:
    id: str
    thing: Job | Quest
    x: float
    y: float
    born: float
    seen: bool = False
    near: float = math.inf             # o mais perto que o atleta já passou


class Surprises:
    """Os pedidos que só se veem na rua ou na água. Um de cada vez, à frente do atleta."""

    def __init__(self, courier, quests: Quests, seed=0):
        self.c, self.q = courier, quests
        self.sport = courier.sport
        self.rng = random.Random(f"surpresas:{seed}")
        self.live: Surprise | None = None
        self.n = 0
        self._last = ""
        self.next_chapter = None                    # função → o capítulo de hoje (clientes.py), ou None
        self._next_m = self.rng.uniform(*EVERY_M[self.sport]) * 0.6         # a primeira vem mais cedo

    def _place(self, ride) -> int | None:
        """Uma interseção no caminho que o atleta leva, ainda fora da vista."""
        lo, hi = AHEAD_M[self.sport]
        g, nav = self.c.world.g, ride.nav
        d, spots = -nav.offset_m, []
        for e, fwd in nav.peek(hi):
            d += e.length
            j = g.end_of(e, fwd)
            if lo <= d <= hi and self.c._open(j):
                spots.append(j)
        return self.rng.choice(spots) if spots else None

    def spawn(self, ride, now: float) -> Surprise | None:
        j = self._place(ride)
        if j is None:
            return None
        self.n += 1
        here, first = ride.nav.junction_ahead, ride.nav.remaining_on_edge
        thing: Job | Quest | None = self._chapter(j, here, first)
        busy = bool(self.c.board.active())
        if thing is None and not busy and "taxi" in self.q.kinds() and self.rng.random() < 0.4:
            x, y, _, _ = ride.position()
            thing = self.q._taxi(self.rng, x, y, here, pj=j)
            if thing is not None:
                thing.id = f"surpresa-{self.n}-{j}"
                thing.title = "✨ " + thing.title
        if thing is None:
            kind, name, text = self.rng.choice([s for s in SURPRISES[self.sport] if s[1] != self._last])
            self._last = name
            src = missions.Source(f"surpresa.{self.n}", name, kind, "lisboa", "rua")
            thing = self.c.make_job(src, self.c._stop(j, name), here, first, self.rng)
            if thing is None:
                return None
            thing.text = text
            self.c.hide(thing)
        if isinstance(thing, Job):
            o = thing.order
            oid, (sec, inten) = o.id, blend([(o.approach_s, EASY[self.sport]), (o.effort_s, o.intensity)])
            st = thing.pickup
        else:
            oid, (sec, inten) = thing.id, self.q.load(thing)
            st = thing.stops[0]
        e = xp_estimate(sec, inten, self.c.profile.robustness)
        thing.bonus_xp = e["total"]                                          # o dobro, com 5 estrelas
        self.live = Surprise(oid, thing, st.x, st.y, now)
        return self.live

    def _chapter(self, j: int, here: int, first: float) -> Job | None:
        """O capítulo de hoje de uma história, se houver: é a primeira surpresa da volta."""
        ch = self.next_chapter() if self.next_chapter is not None else None
        if ch is None:
            return None
        src = missions.Source(f"historia.{ch['story']}", ch["who"], Kind(ch["kind"]), "lisboa", "rua")
        job = self.c.make_job(src, self.c._stop(j, ch["who"]), here, first, self.rng, zone=ch["zone"])
        if job is None:
            return None
        job.text, job.story = f"«{ch['text']}»", ch
        job.dropoff.name = f"{ch['to']} · {job.dropoff.street or 'ali'}"
        self.c.hide(job)
        return job

    def tick(self, now: float, ride, free: bool) -> str | None:
        """Um passo; devolve a mensagem quando uma surpresa fica à vista."""
        x, y, _, _ = ride.position()
        s = self.live
        if s is not None:
            d = math.dist((x, y), (s.x, s.y))
            s.near = min(s.near, d)
            if not free or now - s.born > LIFE_S or d > AHEAD_M[self.sport][1] * 1.5 \
                    or (s.seen and d > s.near + BEHIND_M):
                self.drop(ride)
            elif not s.seen and d <= SEE_M[self.sport]:
                s.seen = True
                who = s.thing.order.source.name if isinstance(s.thing, Job) else s.thing.passengers[0][0]
                if getattr(s.thing, "story", None):
                    return f"📖 {who} está ali: «{s.thing.story['title']}», capítulo {s.thing.story['n']} de {s.thing.story['of']}"
                return f"✨ Surpresa {'na água' if self.sport == 'row' else 'na rua'}: {who} (XP a dobrar)"
        elif free and ride.distance_m >= self._next_m:
            if self.spawn(ride, now) is None:
                self._next_m = ride.distance_m + 100
        return None

    def drop(self, ride) -> None:
        self.live = None
        self._next_m = ride.distance_m + self.rng.uniform(*EVERY_M[self.sport])

    def find(self, oid: str) -> Job | Quest | None:
        return self.live.thing if self.live is not None and self.live.seen and self.live.id == oid else None

    def take(self, oid: str, ride) -> Job | Quest | None:
        """O atleta aceitou: passa para as entregas ou para os serviços."""
        t = self.find(oid)
        if isinstance(t, Job):
            self.c.unhide(t)
        elif t is not None:
            self.q.offers.append(t)
        if t is not None:
            self.drop(ride)
        return t

    def view(self, now: float) -> list[dict]:
        s = self.live
        if s is None or not s.seen:
            return []
        t = s.thing
        v = self.c.job_view(t, now) if isinstance(t, Job) else self.q.view(t, now)
        return [{**v, "service": "entrega" if isinstance(t, Job) else "servico"}]


__all__ = ["Surprises", "summary", "xp_estimate", "RADIUS_X"]
