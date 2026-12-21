"""Rankings por categoria, offline: onde ficarias na tabela de cada segmento.

Sem servidor não há outros atletas, mas há física: para cada segmento (e para cada rota do
atleta) o jogo gera uma **população de 200 atletas da tua categoria** — peso, limiar e forma do
dia sorteados dentro da categoria, sempre os mesmos para o mesmo segmento — e calcula o tempo
de cada um a fazer o segmento a fundo (o esforço doseado pela duração, como os bots). O teu
melhor tempo entra nessa tabela: «na categoria C ficarias em 37.º de 201».

**Categorias** (como nas corridas dos recintos):

* ciclismo — W/kg do FTP: E 1,8–2,4 · D 2,4–2,9 · C 2,9–3,4 · B 3,4–4,0 · A 4,0–4,8;
* remo — W/kg do FTP de remo: E 1,2–1,6 · D 1,6–2,0 · C 2,0–2,4 · B 2,4–2,9 · A 2,9–3,5;
* corrida — ritmo de limiar: E 6:30–5:30 · D 5:30–4:50 · C 4:50–4:20 · B 4:20–3:50 · A 3:50–3:20 /km.

A categoria sai dos teus limiares; quando o FTP (ou o ritmo) sobe e passas a fronteira, o jogo
diz que **subiste de categoria** (e guarda quando, em `categorias.json`).
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

from ..shared.movement import Bike, Rower, Runner, time_for
from .bots import race_intensity

ORDER = ("E", "D", "C", "B", "A")
# (id, lo, hi): W/kg na bicicleta e no remo; s/km de limiar na corrida (mais rápido = menos)
BANDS = {
    "bike": (("E", 1.8, 2.4), ("D", 2.4, 2.9), ("C", 2.9, 3.4), ("B", 3.4, 4.0), ("A", 4.0, 4.8)),
    "row": (("E", 1.2, 1.6), ("D", 1.6, 2.0), ("C", 2.0, 2.4), ("B", 2.4, 2.9), ("A", 2.9, 3.5)),
    "run": (("E", 390, 330), ("D", 330, 290), ("C", 290, 260), ("B", 260, 230), ("A", 230, 200)),
}
NAMES = {"E": "Iniciação", "D": "Categoria D", "C": "Categoria C", "B": "Categoria B", "A": "Categoria A"}
WEIGHT = {"bike": (72.0, 9.0), "run": (66.0, 8.0), "row": (78.0, 8.0)}
FIELD_N = 200
FIRST = ("Rui", "Ana", "João", "Sofia", "Pedro", "Marta", "Nuno", "Rita", "Tiago", "Inês", "Miguel", "Joana",
         "Bruno", "Carla", "André", "Sara", "Hugo", "Filipa", "Luís", "Catarina", "Diogo", "Mariana", "Paulo",
         "Teresa", "Ricardo", "Beatriz", "Vítor", "Helena", "Fábio", "Cláudia")
LAST = "ABCDEFGHIJLMNOPRSTV"


def value(sport: str, athlete) -> float:
    """O número que dá a categoria: W/kg (bicicleta, remo) ou s/km de limiar (corrida)."""
    if sport == "run":
        return float(athlete.run_pace_s_km)
    ftp = athlete.row_ftp_w if sport == "row" else athlete.ftp_w
    return ftp / max(athlete.weight_kg, 1.0)


def category(sport: str, athlete) -> str:
    v = value(sport, athlete)
    for cid, lo, hi in BANDS[sport]:
        if (v > hi) if sport == "run" else (v < hi):
            return cid
    return ORDER[-1]


def band(sport: str, cid: str) -> tuple[float, float]:
    for c, lo, hi in BANDS[sport]:
        if c == cid:
            return lo, hi
    raise ValueError(f"categoria desconhecida: {cid}")


def band_text(sport: str, cid: str) -> str:
    lo, hi = band(sport, cid)
    if sport == "run":
        f = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
        return f"{f(lo)}–{f(hi)} /km"
    return f"{lo:.1f}–{hi:.1f} W/kg".replace(".", ",")


def describe(sport: str, athlete) -> dict:
    cid = category(sport, athlete)
    v = value(sport, athlete)
    i = ORDER.index(cid)
    nxt = ORDER[i + 1] if i + 1 < len(ORDER) else None
    out = {"sport": sport, "cat": cid, "name": NAMES[cid], "band": band_text(sport, cid), "value": round(v, 2),
           "next": None}
    if nxt:
        lo = band(sport, nxt)[0]
        if sport == "run":
            out["next"] = {"cat": nxt, "need": f"ritmo de limiar abaixo de {int(lo // 60)}:{int(lo % 60):02d} /km",
                           "gap": round(v - lo)}
        else:
            a_w = athlete.row_ftp_w if sport == "row" else athlete.ftp_w
            more = max(0.0, lo * athlete.weight_kg - a_w)
            out["next"] = {"cat": nxt, "need": f"{lo:.1f} W/kg".replace(".", ",") + f" (+{more:.0f} W)", "gap": round(more)}
    return out


# ------------------------------------------------------------------ a população de cada segmento
_CACHE: dict[tuple, list[dict]] = {}


def _profile(g, path) -> list[tuple[float, float]]:
    return [p for eid, fwd in path for p in g.edges[int(eid)].profile_dir(bool(fwd))]


def population(g, seg_id: str, path, sport: str, cid: str, n: int = FIELD_N,
               prof: list | None = None) -> list[dict]:
    """Os `n` atletas da categoria neste segmento, com o tempo de cada um (do mais rápido ao mais lento)."""
    key = (seg_id, tuple(tuple(p) for p in path), sport, cid, n, tuple(prof) if prof else None)
    if key in _CACHE:
        return _CACHE[key]
    prof = prof or _profile(g, path)
    rng = random.Random(f"ranking:{seg_id}:{sport}:{cid}")
    lo, hi = band(sport, cid)
    mu, sd = WEIGHT[sport]
    out = []
    for i in range(n):
        w = max(48.0, min(105.0, rng.gauss(mu, sd)))
        v = rng.uniform(min(lo, hi), max(lo, hi))
        if sport == "bike":
            mover = Bike(w, v * w)
        elif sport == "row":
            mover = Rower(w, v * w)
        else:
            mover = Runner(w, 1000.0 / v)
        form = max(0.9, min(1.06, rng.gauss(1.0, 0.025)))               # o dia de cada um
        t1 = time_for(mover, prof, 1.0)
        inten = race_intensity(t1 / 60.0) * form
        t = time_for(mover, prof, inten)
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}."
        out.append({"name": name, "t": round(t, 1), "wkg": round(v, 2) if sport != "run" else None,
                    "pace": round(v) if sport == "run" else None, "kg": round(w)})
    out.sort(key=lambda r: r["t"])
    if len(_CACHE) > 400:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def place(pop: list[dict], t: float) -> int:
    return 1 + sum(1 for r in pop if r["t"] < t)


def table(g, seg_id: str, path, sport: str, cid: str, mine: float | None, top: int = 10) -> dict:
    """A tabela da categoria: os primeiros, e à tua volta (com o teu melhor tempo lá dentro)."""
    pop = population(g, seg_id, path, sport, cid)
    rows = [dict(r, pos=i + 1) for i, r in enumerate(pop)]
    out = {"cat": cid, "name": NAMES[cid], "band": band_text(sport, cid), "n": len(pop) + (mine is not None),
           "you": None, "top": rows[:top], "around": [], "median_t": pop[len(pop) // 2]["t"]}
    if mine is not None:
        k = place(pop, mine)
        you = {"pos": k, "name": "Tu", "t": round(mine, 1), "you": True}
        out["you"] = {"pos": k, "t": round(mine, 1), "pct": round(100.0 * (k - 1) / len(pop))}
        out["top"] = [r if r["pos"] < k else dict(r, pos=r["pos"] + 1) for r in rows[:top]]
        if k <= top:
            out["top"] = (out["top"][:k - 1] + [you] + out["top"][k - 1:])[:top]
        else:
            lo = max(top, k - 3)
            out["around"] = [dict(r, pos=r["pos"] if r["pos"] < k else r["pos"] + 1) for r in rows[lo:k - 1]] + [you] \
                + [dict(r, pos=r["pos"] + 1) for r in rows[k - 1:k + 2]]
    return out


def place_text(g, seg_id: str, path, sport: str, cid: str, t: float) -> str:
    pop = population(g, seg_id, path, sport, cid)
    return f"na categoria {cid} ficarias em {place(pop, t)}.º de {len(pop) + 1}"


# ------------------------------------------------------------------ subir de categoria
class CategoryLog:
    """~/ErgQuest/categorias.json: a categoria de cada desporto e quando mudou."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def check(self, athlete, when: float | None = None) -> list[str]:
        """Compara com a última categoria guardada; devolve os avisos («subiste à categoria B»)."""
        msgs = []
        when = time.time() if when is None else when
        for sport in ("bike", "run", "row"):
            cid = category(sport, athlete)
            box = self.data.setdefault(sport, {"cat": None, "history": []})
            old = box.get("cat")
            if old == cid:
                continue
            box["cat"] = cid
            box["history"] = (box.get("history") or []) + [{"cat": cid, "at": round(when)}]
            del box["history"][:-20]
            if old is None:
                continue                                    # a primeira vez só se guarda
            what = {"bike": "ciclismo", "run": "corrida", "row": "remo"}[sport]
            if ORDER.index(cid) > ORDER.index(old):
                msgs.append(f"⬆ Subiste à categoria {cid} de {what} ({band_text(sport, cid)})! "
                            f"Os rankings passam a ser contra a {cid}.")
            else:
                msgs.append(f"Agora estás na categoria {cid} de {what} ({band_text(sport, cid)}).")
        self.save()
        return msgs
