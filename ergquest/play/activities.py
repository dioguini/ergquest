"""O histórico de atividades: as voltas, os treinos e as entregas gravados em
~/ErgQuest/atividades.

Cada atividade é um .fit (o que se envia para o Strava, Garmin…). Ao terminar,
o jogo junta-lhe um resumo com o mesmo nome e extensão .json, com o que o .fit
não guarda: o tipo de sessão, as entregas, as voltas no recinto, o XP. Os .fit
sem resumo (do banco de testes, ou copiados de outro lado) leem-se diretamente.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from ..shared import fitread
from ..shared import load

SPORT_TITLE = {"bike": "Volta de bicicleta", "run": "Corrida", "row": "Remada", "gym": "Treino de ginásio"}
KIND_LABEL = {"volta": "Volta livre", "entregas": "Entregas", "treino": "Treino", "recinto": "Recinto", "corrida": "Corrida (NPCs)",
              "servicos": "Serviços", "ginasio": "Ginásio", "desafio": "Desafio",
              "fit": "Atividade"}
MAX_POINTS = 600           # pontos dos gráficos
MAX_TRACK = 800            # pontos do traçado
_SAFE = re.compile(r"^[^/\\]+$")


def kind_of(result: dict) -> str:
    if result.get("training"):
        return "treino"
    if result.get("challenge"):
        return "desafio"
    if result.get("race"):
        return "corrida"
    if result.get("venue"):
        return "recinto"
    if result.get("deliveries"):
        return "entregas"
    if result.get("quests"):
        return "servicos"
    return "volta"


def title_of(result: dict) -> str:
    k = kind_of(result)
    if k == "treino":
        return f"Treino: {result['training'].get('name') or result['training'].get('workout') or 'sem nome'}"
    if k == "corrida":
        r = result["race"]
        return f"Corrida: {r['venue']} ({r['cat']})" + (f" · {r['place']}.º de {r['field']}" if r.get("place") else " · desistência")
    if k == "recinto":
        return result["venue"].get("name") or "Recinto"
    if k == "desafio":
        c = result["challenge"] or {}
        return f"Desafio: {c.get('title') or c.get('kind_name') or ''}" + (" · 🏆" if c.get("won") else "")
    q = [x for x in result.get("quests") or [] if x.get("state") == "done"]
    if k == "entregas":
        n = len(result["deliveries"])
        return f"Entregas ({n})" + (f" e serviços ({len(q)})" if q else "")
    if k == "servicos":
        qs = result["quests"]
        return qs[0]["title"] if len(qs) == 1 else f"Serviços ({len(q)} de {len(qs)})"
    return {"bike": "Volta livre", "run": "Corrida livre", "row": "Remada no rio"}.get(result.get("sport"), "Volta")


def _downsample(seq: list, n: int) -> list:
    if len(seq) <= n:
        return seq
    step = len(seq) / n
    return [seq[int(i * step)] for i in range(n)] + [seq[-1]]


def _name_from_file(stem: str) -> str:
    s = re.sub(r"^\d{4}-?\d{2}-?\d{2}[_-]\d{4,6}[_-]?", "", stem)
    s = s.replace("-", " ").replace("_", " ").strip()
    return s[:1].upper() + s[1:] if s else stem


class Activities:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self._cache: dict[str, tuple[float, dict, fitread.FitData | None]] = {}

    # ------------------------------------------------------------ escrita
    def write_summary(self, fit_path: str | Path, result: dict) -> Path:
        """Guarda o resumo do jogo ao lado do .fit."""
        p = Path(fit_path).with_suffix(".json")
        keep = {k: result.get(k) for k in ("sport", "distance_km", "ascent_m", "minutes", "tss", "xp", "level",
                                           "level_up", "deliveries", "abandoned", "training", "venue", "laps",
                                           "quests", "brick", "segments", "measured", "test", "race", "aerobic", "challenge",
                                           "zones", "rewards")}
        keep["kind"] = kind_of(result)
        keep["title"] = title_of(result)
        keep["written"] = time.time()
        p.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
        return p

    # ------------------------------------------------------------ leitura
    def _file(self, act_id: str) -> Path:
        if not act_id or not _SAFE.match(act_id) or act_id.startswith("."):
            raise KeyError(act_id)
        p = self.folder / f"{act_id}.fit"
        if not p.is_file():
            raise KeyError(act_id)
        return p

    def path(self, act_id: str) -> Path:
        return self._file(act_id)

    def _load(self, p: Path, with_data: bool = False) -> tuple[dict, fitread.FitData | None]:
        mtime = p.stat().st_mtime
        side = p.with_suffix(".json")
        smtime = side.stat().st_mtime if side.exists() else 0
        key = p.stem
        hit = self._cache.get(key)
        if hit and hit[0] == mtime + smtime and (hit[2] is not None or not with_data):
            return hit[1], hit[2]
        try:
            data = fitread.read(p)
        except (OSError, fitread.FitReadError):
            data = None
        extra = {}
        if side.exists():
            try:
                extra = json.loads(side.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                extra = {}
        summ = self._summary(p, data, extra)
        self._cache[key] = (mtime + smtime, summ, data)
        return summ, data

    def _summary(self, p: Path, data: fitread.FitData | None, extra: dict) -> dict:
        s = data.session if data else {}
        recs = data.records if data else []
        sport = extra.get("sport") or (data.sport if data else None) or "outro"
        start = data.start if data and data.start else p.stat().st_mtime
        dur = s.get("timer_ms", s.get("elapsed_ms"))
        dur = dur / 1000 if dur is not None else (recs[-1]["t"] - recs[0]["t"] if len(recs) > 1 else 0)
        dist = s["distance_cm"] / 100 if "distance_cm" in s else max((r.get("dist", 0) for r in recs), default=0)
        powers = [r["power"] for r in recs if "power" in r]
        hrs = [r["hr"] for r in recs if "hr" in r]
        avg_p = s.get("avg_power") or (round(sum(powers) / len(powers)) if powers else None)
        avg_hr = s.get("avg_hr") or (round(sum(hrs) / len(hrs)) if hrs else None)
        ascent = s.get("ascent_m")
        if ascent is None:
            alts = [r["alt"] for r in recs if "alt" in r]
            ascent = round(sum(max(0.0, b - a) for a, b in zip(alts, alts[1:]))) if alts else None
        kind = extra.get("kind") or "fit"
        return {
            "id": p.stem, "file": p.name, "title": extra.get("title") or _name_from_file(p.stem) or SPORT_TITLE.get(sport, "Atividade"),
            "kind": kind, "kind_label": KIND_LABEL.get(kind, "Atividade"), "sport": sport,
            "start": start, "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(start)),
            "duration_s": round(dur), "distance_km": round(dist / 1000, 2),
            "ascent_m": extra.get("ascent_m", ascent), "avg_power": avg_p,
            "np": _np(powers), "avg_hr": avg_hr, "max_hr": s.get("max_hr") or (max(hrs) if hrs else None),
            "tss": extra.get("tss"), "xp": extra.get("xp"),
            "deliveries": len(extra.get("deliveries") or []), "laps": len(extra.get("laps") or []),
            "quests": len(extra.get("quests") or []), "brick": extra.get("brick"),
            "services": [[q.get("kind"), q.get("state"), q.get("stars")] for q in extra.get("quests") or []],
            "dstars": [d.get("stars") for d in extra.get("deliveries") or [] if d.get("stars") is not None],
            "gym": extra.get("gym"), "segments": len(extra.get("segments") or []),
            "zones": extra.get("zones") or {},
            "measured": extra.get("measured"),
            "pbs": sum(1 for x in extra.get("segments") or [] if x.get("pb")),
            "has_track": any("lat" in r for r in recs[:50]) or any("lat" in r for r in recs[-50:]),
            "size_kb": round(p.stat().st_size / 1024, 1), "readable": data is not None,
        }

    def list(self, ftp_w: float | None = None) -> dict:
        items = []
        if self.folder.is_dir():
            for p in self.folder.glob("*.fit"):
                if p.name.startswith("."):                  # um ficheiro a meio de ser importado
                    continue
                summ, _ = self._load(p)
                if summ["tss"] is None and ftp_w and summ["np"] and summ["sport"] == "bike":
                    est = summ["duration_s"] / 3600 * (summ["np"] / ftp_w) ** 2 * 100
                    summ = {**summ, "tss_est": round(est, 1)}
                items.append(summ)
        items.sort(key=lambda a: a["start"], reverse=True)
        return {"folder": str(self.folder), "items": items, "totals": totals(items), "form": form(items)}

    def detail(self, act_id: str) -> dict:
        p = self._file(act_id)
        summ, data = self._load(p, with_data=True)
        side = p.with_suffix(".json")
        extra = {}
        if side.exists():
            try:
                extra = json.loads(side.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        recs = data.records if data else []
        t0 = recs[0]["t"] if recs else 0
        series = [{"t": round(r["t"] - t0), "p": r.get("power"), "hr": r.get("hr"), "cad": r.get("cad"),
                   "v": round(r["speed"] * 3.6, 1) if "speed" in r else None,
                   "alt": round(r["alt"], 1) if "alt" in r else None,
                   "d": round(r["dist"] / 1000, 3) if "dist" in r else None} for r in recs]
        track = [[round(r["lat"], 6), round(r["lon"], 6)] for r in recs if "lat" in r and "lon" in r]
        tr = extra.get("training")
        if tr and isinstance(tr.get("summary"), dict):
            from ..training.metrics import REGISTRY
            tr = {**tr, "summary": {(REGISTRY[k].name if k in REGISTRY else k):
                                    f"{v} {REGISTRY[k].unit}".strip() if k in REGISTRY and v != "—" else v
                                    for k, v in tr["summary"].items()}}
            extra = {**extra, "training": tr}
        return {**summ, "series": _downsample(series, MAX_POINTS), "track": _downsample(track, MAX_TRACK),
                "zones": _zones(recs), "best": _bests(recs),
                "extra": {k: extra.get(k) for k in ("deliveries", "abandoned", "training", "venue", "laps", "quests", "brick",
                                                     "level", "level_up", "gym", "segments", "test", "race")}}

    def delete(self, act_id: str) -> None:
        p = self._file(act_id)
        p.unlink()
        side = p.with_suffix(".json")
        if side.exists():
            side.unlink()
        self._cache.pop(act_id, None)

    def open_folder(self) -> bool:
        """Abre a pasta no explorador (o servidor corre no computador do atleta)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(str(self.folder))          # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.folder)])
            else:
                subprocess.Popen(["xdg-open", str(self.folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            return False


def _np(powers: list[float]) -> int | None:
    return round(load.normalized(powers)) if len(powers) >= 30 else None


def _bests(recs: list[dict]) -> dict:
    powers = [r.get("power") or 0 for r in recs]
    if not any(powers):
        return {}
    out = {}
    for label, w in (("5 s", 5), ("1 min", 60), ("5 min", 300), ("20 min", 1200)):
        if len(powers) < w:
            continue
        acc = sum(powers[:w])
        best = acc
        for i in range(w, len(powers)):
            acc += powers[i] - powers[i - w]
            best = max(best, acc)
        out[label] = round(best / w)
    return out


def _zones(recs: list[dict]) -> dict:
    """Segundos em cada faixa de FC (por % da máxima da atividade, para dar ideia)."""
    hrs = [r["hr"] for r in recs if r.get("hr")]
    if len(hrs) < 30:
        return {}
    top = max(hrs)
    bands = [("Z1", 0.0, 0.6), ("Z2", 0.6, 0.7), ("Z3", 0.7, 0.8), ("Z4", 0.8, 0.9), ("Z5", 0.9, 1.01)]
    return {n: sum(1 for h in hrs if lo <= h / top < hi) for n, lo, hi in bands}


FORM_TEXT = {"transição": "muito fresco: a perder forma", "fresco": "fresco: bom dia para dar tudo",
             "neutro": "neutro", "ótimo": "a construir forma", "sobrecarga": "sobrecarga: descansa"}


def form(items: list[dict], days: int = 90, today=None) -> dict:
    """Fitness (CTL), fadiga (ATL) e forma (TSB) à TrainingPeaks, do TSS de cada atividade."""
    from datetime import date, datetime, timedelta
    today = today or date.today()
    daily: dict = {}
    for a in items:
        tss = a.get("tss") if a.get("tss") is not None else a.get("tss_est")
        if tss:
            d = datetime.fromtimestamp(a["start"]).date()
            daily[d] = daily.get(d, 0.0) + float(tss)
    rows = load.pmc(daily, today) if daily else []
    start = today - timedelta(days=days - 1)
    by_day = {r["date"]: r for r in rows}
    out, last = [], {"ctl": 0.0, "atl": 0.0, "tsb": 0.0}
    for i in range(days):
        d = start + timedelta(days=i)
        r = by_day.get(d)
        if r is not None:
            last = r
        out.append({"date": d.isoformat(), "load": round(r["load"], 1) if r else 0.0,
                    "ctl": round(last["ctl"], 1), "atl": round(last["atl"], 1),
                    "tsb": round(r["tsb"] if r else last["tsb"], 1)})
    now = rows[-1] if rows else None
    tsb = now["tsb"] if now else 0.0                                   # a forma com que se entrou hoje
    st = load.form_state(tsb)
    return {"days": out, "ctl": round(now["ctl"], 1) if now else 0.0, "atl": round(now["atl"], 1) if now else 0.0,
            "tsb": round(tsb, 1), "state": st, "state_text": FORM_TEXT.get(st, st),
            "week_load": round(sum(x["load"] for x in out[-7:]))}


def totals(items: list[dict], now: float | None = None) -> dict:
    now = now or time.time()
    out = {}
    for label, days in (("7 dias", 7), ("30 dias", 30)):
        sel = [a for a in items if a["start"] >= now - days * 86400]
        out[label] = {"count": len(sel), "hours": round(sum(a["duration_s"] for a in sel) / 3600, 1),
                      "km": round(sum(a["distance_km"] for a in sel), 1),
                      "tss": round(sum(a.get("tss") or a.get("tss_est") or 0 for a in sel)),
                      "xp": round(sum(a.get("xp") or 0 for a in sel))}
    return out
