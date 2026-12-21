"""A análise do treino no terreno: cada subida, repetição a repetição.

Num treino no terreno (ou num N× subida) o jogo mede em cada subida o **tempo**, os **watts**, os
**W/kg** e os **batimentos**, compara-os com o **alvo** e com a **vez anterior** e diz em que
lugar ficarias na tabela da tua categoria. Fica tudo em `analise.json`, para se ver se estás a
ficar mais forte. As sessões em modo teclado só se comparam com outras em modo teclado.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import ranking
from .segments import fmt_time

OPEN_M = 40.0                   # uma subida só se mede se se entrar nela pelo princípio
SAME_PCT = 1.0                  # menos de 1 % de diferença no tempo: igual
KEEP = 60                       # sessões guardadas por subida


def slice_profile(prof: list[tuple[float, float]], a: float, b: float) -> list[tuple[float, float]]:
    """O bocado do perfil (comprimento, declive) entre `a` e `b` metros."""
    out, d = [], 0.0
    for length, gr in prof:
        lo, hi = max(a, d), min(b, d + length)
        if hi - lo > 1e-6:
            out.append((hi - lo, gr))
        d += length
    return out


class ClimbTracker:
    """Segue as subidas de um treino no terreno e devolve cada passagem acabada."""

    def __init__(self, terrain: dict):
        self.climbs: list[dict] = list(terrain.get("climbs") or [])
        self.warm = 1 if terrain.get("warm") else 0
        self.laps = int(terrain.get("laps") or 1)
        self.route = terrain.get("route")
        self.lap = None
        self.open: dict[int, dict] = {}
        self.done: set[int] = set()
        self.efforts: dict[int, list[dict]] = {}

    def update(self, lap: int, done_m: float, t: float, power: float | None, hr: int | None) -> list[tuple[int, dict]]:
        if not self.warm < lap <= self.warm + self.laps:              # o aquecimento e o regresso não contam
            self.open.clear()
            return []
        if lap != self.lap:
            self.lap, self.open, self.done = lap, {}, set()
        out = []
        for i, c in enumerate(self.climbs):
            if i in self.done:
                continue
            o = self.open.get(i)
            if o is None:
                if c["start"] <= done_m < c["start"] + OPEN_M:
                    self.open[i] = {"t0": t, "last": t, "d0": done_m, "pw": 0.0, "pt": 0.0, "hr": 0.0, "ht": 0.0}
                continue
            dt, o["last"] = max(0.0, t - o["last"]), t
            if power is not None:
                o["pw"] += power * dt
                o["pt"] += dt
            if hr:
                o["hr"] += hr * dt
                o["ht"] += dt
            if done_m >= c["end"] - 5.0:
                self.done.add(i)
                del self.open[i]
                gone = done_m - o["d0"]
                if gone <= 0 or t <= o["t0"]:
                    continue
                el = (t - o["t0"]) * (c["end"] - c["start"]) / gone          # pelos metros exatos da subida
                e = {"lap": lap - self.warm, "t": round(el, 1),
                     "w": round(o["pw"] / o["pt"]) if o["pt"] else None,
                     "hr": round(o["hr"] / o["ht"]) if o["ht"] else None}
                self.efforts.setdefault(i, []).append(e)
                out.append((i, e))
        return out


def measure(e: dict, climb: dict, sport: str, athlete) -> dict:
    """Junta à passagem os W/kg, os km/h e a percentagem do limiar que se fez."""
    length = climb["end"] - climb["start"]
    out = dict(e, kmh=round(length / max(e["t"], 0.1) * 3.6, 1), wkg=None, pct=None, pace=None)
    if sport == "run":
        out["pace"] = round(e["t"] / length * 1000)
        out["pct"] = round(athlete.run_pace_s_km / out["pace"] * 100) if out["pace"] else None
    elif e["w"] is not None:
        out["wkg"] = round(e["w"] / athlete.weight_kg, 2)
        ftp = athlete.row_ftp_w if sport == "row" else athlete.ftp_w
        out["pct"] = round(e["w"] / ftp * 100) if ftp else None
    return out


def average(reps: list[dict]) -> dict:
    out = {}
    for k, digits in (("t", 1), ("w", 0), ("wkg", 2), ("hr", 0), ("pct", 0), ("kmh", 1), ("pace", 0)):
        vals = [r[k] for r in reps if r.get(k) is not None]
        v = sum(vals) / len(vals) if vals else None
        out[k] = None if v is None else round(v, digits) if digits else round(v)
    return out


def verdict(now: dict, prev: dict | None) -> str:
    """Em palavras: estás mais forte que da última vez?"""
    if prev is None:
        return "primeira vez: fica a referência para a próxima"
    diff = now["t"] - prev["t"]
    gap = fmt_time(abs(diff)).replace(".", ",")
    hr = None if now.get("hr") is None or prev.get("hr") is None else now["hr"] - prev["hr"]
    if diff < -prev["t"] * SAME_PCT / 100:
        text = f"📈 mais forte: {gap} mais rápido por subida"
    elif diff > prev["t"] * SAME_PCT / 100:
        text = f"📉 mais lento: +{gap} por subida"
    else:
        text = "≈ igual à vez anterior"
        if hr is not None and hr <= -3:
            return f"📈 mais forte: o mesmo tempo com {-hr} bpm a menos"
    if hr is not None and abs(hr) >= 3:
        text += f" ({'+' if hr > 0 else '−'}{abs(hr)} bpm)"
    return text


class ClimbLog:
    """~/ErgQuest/analise.json: as sessões de cada subida."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.climbs: dict[str, dict] = dict(d.get("climbs") or {})

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"climbs": self.climbs}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def previous(self, key: str, keyboard: bool) -> dict | None:
        ss = [s for s in (self.climbs.get(key) or {}).get("sessions", []) if bool(s.get("kb")) == keyboard]
        return ss[-1] if ss else None

    def close(self, tracker: ClimbTracker, sport: str, athlete, at: float, keyboard: bool, place) -> list[dict]:
        """No fim: a análise de cada subida (e guarda a sessão). `place(climb, t)`: o lugar na categoria."""
        out = []
        cat = ranking.category(sport, athlete)
        for i, climb in enumerate(tracker.climbs):
            raw = tracker.efforts.get(i)
            if not raw:
                continue
            reps = [measure(e, climb, sport, athlete) for e in raw]
            avg = average(reps)
            key = climb["key"]
            prev = self.previous(key, keyboard)
            earlier = [s for s in (self.climbs.get(key) or {}).get("sessions", []) if bool(s.get("kb")) == keyboard]
            best_t = min(r["t"] for r in reps)
            pos, field = place(climb, best_t)
            session = {"at": round(at), "kb": keyboard, "reps": reps, "cat": cat, "pos": pos, "of": field,
                       "best": best_t, "target": climb.get("target"), **avg}
            row = {"key": key, "name": climb["name"], "length": round(climb["end"] - climb["start"]),
                   "grade": climb.get("grade"), "target": climb.get("target"), "reps": reps, "avg": avg,
                   "best": best_t, "best_before": min((s["best"] for s in earlier), default=None),
                   "prev": None if prev is None else {k: prev.get(k) for k in ("at", "t", "wkg", "hr", "pos", "cat")},
                   "verdict": verdict(avg, prev), "cat": cat, "pos": pos, "of": field, "keyboard": keyboard}
            out.append(row)
            box = self.climbs.setdefault(key, {"name": climb["name"], "sport": sport, "sessions": []})
            box.update(name=climb["name"], length=row["length"], grade=row["grade"])
            box["sessions"] = (box["sessions"] + [session])[-KEEP:]
        if out:
            self.save()
        return out

    def view(self, sport: str) -> list[dict]:
        """Cada subida já treinada: da primeira à última vez (as mais recentes primeiro)."""
        out = []
        for key, c in self.climbs.items():
            if c.get("sport") != sport or not c.get("sessions"):
                continue
            ss = c["sessions"]
            same = [s for s in ss if bool(s.get("kb")) == bool(ss[-1].get("kb"))]
            pick = lambda s: {k: s.get(k) for k in ("at", "t", "best", "wkg", "hr", "pct", "pace", "pos", "of", "cat")}
            out.append({"key": key, "name": c["name"], "length": c.get("length"), "grade": c.get("grade"),
                        "n": len(same), "keyboard": bool(ss[-1].get("kb")), "first": pick(same[0]), "last": pick(same[-1]),
                        "history": [pick(s) for s in same[-10:]]})
        return sorted(out, key=lambda r: -r["last"]["at"])
