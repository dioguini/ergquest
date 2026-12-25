"""Conquistas (medalhas de bronze, prata e ouro), missões do dia e da semana e objetivos por zona.

Tudo se conta a partir do que já fica gravado: os resumos das atividades (`activities`), o
histórico dos desafios contra bots e a capacidade aeróbia. Não há contadores à parte que se
possam desencontrar; o que se guarda (`conquistas.json`) é só *quando* cada medalha, missão
ou zona foi ganha e o XP que já se deu, para não se dar duas vezes.

* **Conquistas** — cada uma com três escalões. Ficam para sempre.
* **Missões** — 3 por dia e 3 por semana, sorteadas pela data (as mesmas o dia todo), à medida
  dos desportos que o atleta faz e do nível em cada um. Dão XP quando se cumprem (no fim da volta).
* **Zonas** — em cada zona do mapa: entregas e quilómetros lá dentro. Cumprir os dois conquista
  a zona (uma vez, com XP).
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ..world import metro

TIERS = ("bronze", "prata", "ouro")
TIER_ICON = {"bronze": "🥉", "prata": "🥈", "ouro": "🥇"}
TIER_XP = {"bronze": 25, "prata": 60, "ouro": 150}
DAY_XP = 30
WEEK_XP = 120
ZONE_XP = 100
EVENT_NEED = 5                  # o desafio das datas especiais: 5 entregas ou serviços nesse dia
EVENT_XP = 50                   # (vezes o multiplicador do dia, como todo o XP da volta)
SPORT_NAMES = {"bike": "ciclismo", "run": "corrida", "row": "remo"}
RARE = ("perseguicao", "salvamento")


@dataclass(frozen=True)
class Badge:
    id: str
    icon: str
    name: str
    what: str                  # «{n} entregas»: o que se conta
    tiers: tuple[float, float, float]
    unit: str = ""


BADGES: tuple[Badge, ...] = (
    Badge("entregas", "📦", "Estafeta", "{n} entregas feitas", (10, 50, 200)),
    Badge("turnos", "🕐", "Turno cumprido", "{n} turnos de estafeta até ao fim", (1, 10, 40)),
    Badge("clientes", "🤝", "Da casa", "{n} clientes habituais", (1, 5, 20)),
    Badge("historias", "📖", "Contador de histórias", "{n} histórias acabadas", (1, 3, 6)),
    Badge("cinco_estrelas", "⭐", "Cinco estrelas", "{n} entregas com ★★★★★", (5, 25, 100)),
    Badge("taxi", "🛺", "Taxista", "{n} corridas de táxi", (5, 25, 100)),
    Badge("recados", "🛍", "Moço de recados", "{n} recados", (5, 25, 100)),
    Badge("ladroes", "🚓", "Mão da lei", "{n} ladrões apanhados", (1, 10, 30)),
    Badge("vidas", "🛟", "Nadador-salvador", "{n} vidas salvas", (1, 5, 20)),
    Badge("km_bike", "🚴", "Rolante", "{n} km de bicicleta", (100, 1000, 5000), "km"),
    Badge("km_run", "🏃", "Fundista", "{n} km a correr", (50, 300, 1500), "km"),
    Badge("km_row", "🚣", "Remador do Tejo", "{n} km a remar", (20, 150, 750), "km"),
    Badge("subida", "⛰", "Trepador", "{n} m de subida", (1000, 10000, 50000), "m"),
    Badge("longa", "⏱", "Volta longa", "a volta mais longa: {n} min", (60, 120, 240), "min"),
    Badge("bots", "🤖", "Rei dos bots", "{n} desafios ganhos contra bots", (1, 10, 50)),
    Badge("bots_dificil", "🔥", "Sem medo", "{n} vitórias contra bots difíceis", (1, 5, 20)),
    Badge("recordes", "🏁", "Caçador de recordes", "{n} recordes pessoais em segmentos", (5, 25, 100)),
    Badge("bricks", "🔁", "Brick", "{n} bricks bicicleta ↔ corrida", (1, 10, 30)),
    Badge("ginasio", "🏋", "Ginásio", "{n} sessões de ginásio", (5, 25, 100)),
    Badge("semanas", "📅", "Regularidade", "{n} semanas seguidas com 3 ou mais sessões", (2, 6, 12)),
    Badge("madrugador", "🌅", "Madrugador", "{n} sessões antes das 7 h", (1, 10, 30)),
    Badge("zonas", "🗺", "Explorador", "{n} zonas visitadas", (3, 8, 14)),
    Badge("pulmao", "🫁", "Pulmão de aço", "VO2máx estimado de {n}", (42, 50, 58), "ml/kg/min"),
)
BADGE = {b.id: b for b in BADGES}


def _week_key(ts: float) -> tuple[int, int]:
    y, w, _ = datetime.fromtimestamp(ts).isocalendar()
    return y, w


def _streak(items: list[dict], per_week: int = 3) -> int:
    """A maior série de semanas seguidas com pelo menos `per_week` sessões."""
    counts: dict[tuple[int, int], int] = {}
    for x in items:
        k = _week_key(x["start"])
        counts[k] = counts.get(k, 0) + 1
    good = sorted(k for k, n in counts.items() if n >= per_week)
    best = run = 0
    prev = None
    for k in good:
        if prev is not None:
            nxt = (datetime.fromisocalendar(prev[0], prev[1], 1) + timedelta(weeks=1)).isocalendar()[:2]
            run = run + 1 if tuple(nxt) == k else 1
        else:
            run = 1
        best = max(best, run)
        prev = k
    return best


def _services(items: list[dict], kinds: tuple[str, ...]) -> int:
    return sum(1 for x in items for k, st, _ in (x.get("services") or []) if k in kinds and st == "done")


def _bot_wins(bots: list[dict], level: str | None = None) -> int:
    n = 0
    for b in bots:
        r = b.get("result") or {}
        if r.get("winner") == "eu" and (level is None or b.get("level") == level):
            n += 1
    return n


def tally(items: list[dict], bots: list[dict], aerobic: dict | None = None, extra: dict | None = None) -> dict[str, float]:
    """O valor de cada conquista a partir das atividades, dos bots e da capacidade aeróbia."""
    moving = [x for x in items if x.get("sport") in SPORT_NAMES]
    zones: set[str] = set()
    for x in items:
        zones |= set((x.get("zones") or {}).keys())
    best_vo2 = max((v["best"]["vo2max"] for v in (aerobic or {}).values() if v.get("best")), default=0)
    bricks = {(x.get("brick") or {}).get("group") for x in items if (x.get("brick") or {}).get("t2_s") is not None}
    return {
        "entregas": sum(x.get("deliveries") or 0 for x in items),
        "cinco_estrelas": sum(1 for x in items for s in (x.get("dstars") or []) if s == 5),
        "taxi": _services(items, ("taxi",)),
        "recados": _services(items, ("recado",)),
        "ladroes": _services(items, ("perseguicao",)),
        "vidas": _services(items, ("salvamento",)),
        "km_bike": round(sum(x["distance_km"] for x in moving if x["sport"] == "bike"), 1),
        "km_run": round(sum(x["distance_km"] for x in moving if x["sport"] == "run"), 1),
        "km_row": round(sum(x["distance_km"] for x in moving if x["sport"] == "row"), 1),
        "subida": round(sum(x.get("ascent_m") or 0 for x in moving if x["sport"] != "row")),
        "longa": round(max((x.get("duration_s") or 0 for x in moving), default=0) / 60),
        "bots": _bot_wins(bots),
        "bots_dificil": _bot_wins(bots, "dificil"),
        "recordes": sum(x.get("pbs") or 0 for x in items),
        "bricks": len(bricks - {None}),
        "ginasio": sum(1 for x in items if x.get("sport") == "gym" or x.get("kind") == "ginasio"),
        "semanas": _streak(items),
        "madrugador": sum(1 for x in moving if datetime.fromtimestamp(x["start"]).hour < 7),
        "zonas": len(zones),
        "pulmao": round(best_vo2, 1),
        **{k: (extra or {}).get(k, 0) for k in ("turnos", "clientes", "historias")},
    }


# ---------------------------------------------------------------- missões
@dataclass(frozen=True)
class Mission:
    id: str
    scope: str                 # "dia" | "semana"
    metric: str
    text: str                  # «Pedala {n} km»
    sport: str | None = None   # só conta neste desporto (None: qualquer um)
    needs: tuple[str, ...] = ()  # só aparece a quem faz estes desportos


def _amount(m: Mission, level: int) -> int:
    """O tamanho da missão à medida do nível (no desporto dela)."""
    k = 1 + min(level, 30) / 15                       # nível 1: ×1,07 · nível 30: ×3
    base = {("dia", "km", "bike"): 12, ("dia", "km", "run"): 4, ("dia", "km", "row"): 3,
            ("semana", "km", "bike"): 60, ("semana", "km", "run"): 18, ("semana", "km", "row"): 14,
            ("dia", "subida", None): 200, ("semana", "subida", None): 1200,
            ("dia", "min", None): 30, ("semana", "min", None): 180}.get((m.scope, m.metric, m.sport))
    if base is not None:
        step = 15 if m.metric == "min" else 50 if m.metric == "subida" else 5 if base >= 20 else 1
        return max(step, int(round(base * k / step) * step))
    fixed = {("dia", "entregas"): 3, ("semana", "entregas"): 12, ("dia", "estrelas5"): 1, ("semana", "estrelas5"): 5,
             ("dia", "servicos"): 1, ("semana", "servicos"): 5, ("semana", "raros"): 1, ("dia", "bots"): 1,
             ("semana", "bots"): 3, ("dia", "recordes"): 1, ("semana", "recordes"): 3, ("semana", "dias"): 4,
             ("semana", "desportos"): 2, ("semana", "zonas"): 3}
    return fixed[(m.scope, m.metric)]


MISSIONS: tuple[Mission, ...] = (
    Mission("d-km-bike", "dia", "km", "Pedala {n} km", "bike", ("bike",)),
    Mission("d-km-run", "dia", "km", "Corre {n} km", "run", ("run",)),
    Mission("d-km-row", "dia", "km", "Rema {n} km", "row", ("row",)),
    Mission("d-subida", "dia", "subida", "Sobe {n} m", None, ("bike", "run")),
    Mission("d-min", "dia", "min", "Faz {n} minutos de exercício"),
    Mission("d-entregas", "dia", "entregas", "Faz {n} entregas"),
    Mission("d-estrelas", "dia", "estrelas5", "Faz uma entrega de ★★★★★"),
    Mission("d-servico", "dia", "servicos", "Faz um táxi ou um recado"),
    Mission("d-bots", "dia", "bots", "Ganha um desafio contra bots"),
    Mission("d-recorde", "dia", "recordes", "Bate um recorde pessoal num segmento"),
    Mission("s-km-bike", "semana", "km", "Pedala {n} km esta semana", "bike", ("bike",)),
    Mission("s-km-run", "semana", "km", "Corre {n} km esta semana", "run", ("run",)),
    Mission("s-km-row", "semana", "km", "Rema {n} km esta semana", "row", ("row",)),
    Mission("s-subida", "semana", "subida", "Sobe {n} m esta semana", None, ("bike", "run")),
    Mission("s-min", "semana", "min", "Faz {n} minutos de exercício esta semana"),
    Mission("s-entregas", "semana", "entregas", "Faz {n} entregas esta semana"),
    Mission("s-estrelas", "semana", "estrelas5", "Faz {n} entregas de ★★★★★ esta semana"),
    Mission("s-servicos", "semana", "servicos", "Faz {n} táxis ou recados esta semana"),
    Mission("s-raros", "semana", "raros", "Apanha um ladrão ou salva uma vida"),
    Mission("s-bots", "semana", "bots", "Ganha {n} desafios contra bots"),
    Mission("s-recordes", "semana", "recordes", "Bate {n} recordes pessoais"),
    Mission("s-dias", "semana", "dias", "Treina em {n} dias diferentes"),
    Mission("s-desportos", "semana", "desportos", "Faz {n} desportos diferentes"),
    Mission("s-zonas", "semana", "zonas", "Passa por {n} zonas do mapa"),
)
MISSION = {m.id: m for m in MISSIONS}


def period(scope: str, now: float) -> tuple[str, float, float]:
    """A chave e os limites (início, fim) do dia ou da semana de `now` (hora local)."""
    d = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    if scope == "dia":
        return d.strftime("%Y-%m-%d"), d.timestamp(), (d + timedelta(days=1)).timestamp()
    monday = d - timedelta(days=d.weekday())
    y, w, _ = monday.isocalendar()
    return f"{y}-S{w:02d}", monday.timestamp(), (monday + timedelta(weeks=1)).timestamp()


def pick(scope: str, key: str, sports: list[str], n: int = 3, avoid: set[str] | None = None) -> list[Mission]:
    """As missões do dia (ou da semana): sorteadas pela data, só dos desportos que o atleta faz.
    `avoid`: o que as missões da semana já pedem (o dia pede outras coisas, se houver)."""
    pool = [m for m in MISSIONS if m.scope == scope and (not m.needs or any(s in sports for s in m.needs))]
    rng = random.Random(f"missoes:{key}:{','.join(sorted(sports))}")
    rng.shuffle(pool)
    if avoid:
        pool.sort(key=lambda m: m.metric in avoid)          # estável: o sorteio fica, os repetidos vão para o fim
    out, metrics = [], set()
    for m in pool:
        if m.metric in metrics:
            continue
        out.append(m)
        metrics.add(m.metric)
        if len(out) == n:
            break
    return out


def measure(m: Mission, items: list[dict], bots: list[dict]) -> float:
    """O progresso de uma missão nas atividades (e nos bots) do período."""
    sel = [x for x in items if m.sport is None or x.get("sport") == m.sport]
    if m.metric == "km":
        return round(sum(x.get("distance_km") or 0 for x in sel), 1)
    if m.metric == "subida":
        return round(sum(x.get("ascent_m") or 0 for x in sel if x.get("sport") in ("bike", "run")))
    if m.metric == "min":
        return round(sum(x.get("duration_s") or 0 for x in sel) / 60)
    if m.metric == "entregas":
        return sum(x.get("deliveries") or 0 for x in sel)
    if m.metric == "estrelas5":
        return sum(1 for x in sel for s in (x.get("dstars") or []) if s == 5)
    if m.metric == "servicos":
        return _services(sel, ("taxi", "recado"))
    if m.metric == "raros":
        return _services(sel, RARE)
    if m.metric == "bots":
        return _bot_wins(bots)
    if m.metric == "recordes":
        return sum(x.get("pbs") or 0 for x in sel)
    if m.metric == "dias":
        return len({datetime.fromtimestamp(x["start"]).date() for x in sel})
    if m.metric == "desportos":
        return len({x.get("sport") for x in sel if x.get("sport") in SPORT_NAMES or x.get("sport") == "gym"})
    if m.metric == "zonas":
        zs: set[str] = set()
        for x in sel:
            zs |= set((x.get("zones") or {}).keys())
        return len(zs)
    return 0


# ---------------------------------------------------------------- zonas
ZONE_GOALS = {"land": {"entregas": 10, "km": 25}, "row": {"entregas": 6, "km": 12}}


def zone_progress(items: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for x in items:
        for zid, z in (x.get("zones") or {}).items():
            d = out.setdefault(zid, {"entregas": 0, "km": 0.0})
            d["entregas"] += z.get("entregas", 0) + z.get("servicos", 0)
            d["km"] = round(d["km"] + (z.get("km") or 0), 2)
    return out


# ---------------------------------------------------------------- o registo
class Achievements:
    """O que já se ganhou e quando (`conquistas.json`)."""

    def __init__(self, path: str | Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.badges: dict[str, dict] = d.get("badges", {})         # id → {escalão: quando}
        self.missions: dict[str, float] = d.get("missions", {})    # "dia:2026-12-19:d-km-bike" → quando
        self.zones: dict[str, float] = d.get("zones", {})          # zona → quando foi conquistada

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for k in sorted(self.missions)[:-400]:
            del self.missions[k]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"badges": self.badges, "missions": self.missions, "zones": self.zones},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # -------------------------------------------------------- conquistas
    def badges_view(self, values: dict[str, float]) -> list[dict]:
        out = []
        for b in BADGES:
            v = values.get(b.id, 0)
            got = [t for t, need in zip(TIERS, b.tiers) if v >= need]
            nxt = next((need for need in b.tiers if v < need), None)
            prev = b.tiers[len(got) - 1] if got else 0
            out.append({"id": b.id, "icon": b.icon, "name": b.name, "what": b.what.format(n=_fmt(v)),
                        "value": v, "tier": got[-1] if got else None, "tiers": list(b.tiers), "unit": b.unit,
                        "next": nxt, "frac": 1.0 if nxt is None else round((v - prev) / (nxt - prev), 3),
                        "since": (self.badges.get(b.id) or {}).get(got[-1]) if got else None})
        return out

    def new_badges(self, values: dict[str, float]) -> list[dict]:
        """As medalhas que se ganharam agora (e regista-as)."""
        now = self.clock()
        new = []
        for b in BADGES:
            v = values.get(b.id, 0)
            have = self.badges.setdefault(b.id, {})
            for t, need in zip(TIERS, b.tiers):
                if v >= need and t not in have:
                    have[t] = now
                    new.append({"id": b.id, "icon": b.icon, "name": b.name, "tier": t, "xp": TIER_XP[t],
                                "text": f"{TIER_ICON[t]} {b.name} ({t}) · {b.what.format(n=_fmt(need))}"})
        self.badges = {k: v for k, v in self.badges.items() if v}
        return new

    # -------------------------------------------------------- missões
    def missions_view(self, items: list[dict], bots: list[dict], sports: list[str], levels: dict[str, int],
                      now: float | None = None, event=None) -> list[dict]:
        """As missões do dia e da semana e, numa data especial (`eventos.Event`), o desafio do dia."""
        now = self.clock() if now is None else now
        out = []
        picked: dict[str, tuple] = {}
        weekly: set[str] = set()
        for scope in ("semana", "dia"):                  # a semana primeiro: fica igual a semana toda
            key, t0, t1 = period(scope, now)
            chosen = pick(scope, key, sports, avoid=weekly if scope == "dia" else None)
            weekly |= {m.metric for m in chosen}
            picked[scope] = (key, t0, t1, chosen)
        for scope in ("dia", "semana"):
            key, t0, t1, chosen = picked[scope]
            sel = [x for x in items if t0 <= x["start"] < t1]
            bsel = [b for b in bots if t0 <= (b.get("start_at") or 0) < t1]
            for m in chosen:
                lvl = levels.get(m.sport) if m.sport else max([levels.get(s, 1) for s in sports] or [1])
                n = _amount(m, lvl or 1)
                v = measure(m, sel, bsel)
                mid = f"{scope}:{key}:{m.id}"
                out.append({"id": mid, "scope": scope, "text": m.text.format(n=n), "need": n, "value": v,
                            "frac": round(min(1.0, v / n), 3) if n else 1.0, "done": v >= n,
                            "claimed": mid in self.missions, "xp": DAY_XP if scope == "dia" else WEEK_XP,
                            "sport": m.sport, "ends": t1})
        if event is not None:
            key, t0, t1 = period("dia", now)
            sel = [x for x in items if t0 <= x["start"] < t1]
            v = sum(x.get("deliveries") or 0 for x in sel) + _services(sel, ("taxi", "recado") + RARE)
            mid = f"evento:{key}:{event.id}"
            out.append({"id": mid, "scope": "evento", "event": event.id, "icon": event.icon,
                        "text": f"Desafio do dia — {event.name}: faz {EVENT_NEED} entregas ou serviços hoje",
                        "need": EVENT_NEED, "value": v, "frac": round(min(1.0, v / EVENT_NEED), 3),
                        "done": v >= EVENT_NEED, "claimed": mid in self.missions, "xp": EVENT_XP,
                        "sport": None, "ends": t1})
        return out

    def claim(self, missions: list[dict]) -> list[dict]:
        """Regista as missões cumpridas que ainda não deram XP; devolve-as."""
        now = self.clock()
        got = []
        for m in missions:
            if m["done"] and not m["claimed"]:
                self.missions[m["id"]] = now
                got.append({**m, "claimed": True})
        return got

    # -------------------------------------------------------- zonas
    def zones_view(self, items: list[dict], open_zones: dict[str, set[str]]) -> list[dict]:
        prog = zone_progress(items)
        out = []
        for kind, ladder in (("land", metro.ZONES), ("row", metro.ROW_ZONES)):
            goals = ZONE_GOALS[kind]
            for z in ladder:
                p = prog.get(z.id, {"entregas": 0, "km": 0.0})
                done = all(p[k] >= need for k, need in goals.items())
                out.append({"id": z.id, "name": z.name, "kind": kind, "level": z.level,
                            "open": z.id in open_zones.get(kind, set()),
                            "goals": [{"what": k, "need": need, "value": p[k]} for k, need in goals.items()],
                            "done": done, "since": self.zones.get(z.id)})
        return out

    def new_zones(self, zones: list[dict]) -> list[dict]:
        now = self.clock()
        got = []
        for z in zones:
            if z["done"] and z["id"] not in self.zones:
                self.zones[z["id"]] = now
                got.append(z)
        return got


def _fmt(v: float) -> str:
    if isinstance(v, float) and not v.is_integer():
        return f"{v:.1f}".replace(".", ",")
    return f"{int(v):,}".replace(",", " ")
