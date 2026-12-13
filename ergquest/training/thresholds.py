"""Limiares automáticos: o FTP (bicicleta e remo), o ritmo de limiar (corrida) e a FC
de limiar, estimados a partir das atividades e dos testes.

* **Das atividades** (últimos 90 dias): a curva de potência (melhor média em 5 s,
  1, 5, 8, 20, 30 e 60 min) e as estimativas clássicas — FTP = 95 % dos melhores
  20 min, 100 % da melhor hora, 90 % dos melhores 8 min; na corrida, o ritmo
  ajustado ao declive dos melhores 30 min (ou 97 % do dos 20 min); a FC de
  limiar pela FC dessas janelas duras. Só contam esforços medidos de verdade:
  as voltas no modo teclado e com aparelhos simulados ficam de fora.
* **Dos testes** (no jogo): rampa de 1 min por degrau na bicicleta com ERG
  (FTP = 75 % do melhor minuto), 20 min no máximo (bicicleta e remo:
  FTP = 95 %, FC de limiar = 95 % da FC média) e 30 min a correr (ritmo médio =
  ritmo de limiar, FC de limiar = média dos últimos 20 min).
* **Sugestões**: das atividades só se sugere subir (não ter feito esforços
  máximos não quer dizer que se perdeu forma); um teste pode sugerir subir ou
  descer. «Ignorar» guarda o valor e só se volta a sugerir se a estimativa
  passar além dele.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from ..shared import load as load_mod
from .blocks import Block, Repeat, Workout

POWER_DURS = (5, 60, 300, 480, 1200, 1800, 3600)
DUR_LABEL = {5: "5 s", 60: "1 min", 300: "5 min", 480: "8 min", 1200: "20 min", 1800: "30 min", 3600: "60 min"}
WINDOW_DAYS = 90
MAX_GAP_S = 5                   # buracos maiores partem as janelas (pausas)
UP_MIN = 0.03                   # 3 % acima do atual para sugerir
LABELS = {"ftp_w": "FTP de bicicleta", "row_ftp_w": "FTP de remo", "run_pace_s_km": "Ritmo de limiar (corrida)",
          "lthr": "FC de limiar"}


# ------------------------------------------------------------------ séries a 1 Hz e melhores médias
def per_second(records: list[dict], key: str, fill_zero: bool = False) -> list[float | None]:
    """Uma amostra por segundo (os buracos curtos repetem o último valor; os longos partem a série)."""
    pts = [(r["t"], r.get(key)) for r in records if "t" in r]
    if not pts:
        return []
    t0 = pts[0][0]
    out: list[float | None] = []
    last_t, last_v = t0 - 1, None
    for t, v in pts:
        i = int(round(t - t0))
        if i < len(out):
            if v is not None:
                out[i] = float(v)
            continue
        gap = i - len(out)
        fill = (last_v if gap <= MAX_GAP_S else None)
        out.extend([fill] * gap)
        val = float(v) if v is not None else (0.0 if fill_zero else None)
        out.append(val)
        last_t, last_v = t, val
    return out


def best_mean(series: list[float | None], w: int) -> tuple[float, int] | None:
    """(melhor média em `w` segundos, índice de início), sem atravessar buracos (None)."""
    if len(series) < w:
        return None
    best, at = None, 0
    acc, n, start = 0.0, 0, 0
    for i, v in enumerate(series):
        if v is None:
            acc, n, start = 0.0, 0, i + 1
            continue
        acc += v
        n += 1
        if n > w:
            acc -= series[i - w]
            n = w
        if n == w and (best is None or acc > best):
            best, at = acc, i - w + 1
    return (best / w, at) if best is not None else None


def mean(series: list[float | None], a: int, b: int) -> float | None:
    vals = [v for v in series[a:b] if v]
    return sum(vals) / len(vals) if vals else None


def gap_speed(records: list[dict]) -> list[float | None]:
    """Velocidade ajustada ao declive (custo de Minetti), do .fit (declive pela altitude e distância)."""
    sp = per_second(records, "speed")
    alt = per_second(records, "alt")
    dist = per_second(records, "dist")
    out: list[float | None] = []
    for i, v in enumerate(sp):
        if v is None:
            out.append(None)
            continue
        g = 0.0
        j = max(0, i - 10)
        if i < len(alt) and i < len(dist) and alt[i] is not None and alt[j] is not None \
                and dist[i] is not None and dist[j] is not None and dist[i] - dist[j] > 5:
            g = (alt[i] - alt[j]) / (dist[i] - dist[j]) * 100
        out.append(v * load_mod.grade_factor(g))
    return out


def bests(records: list[dict], sport: str) -> dict:
    """As melhores médias de uma atividade (potência ou velocidade ajustada) e a FC nessas janelas."""
    hr = per_second(records, "hr")
    out: dict = {"power": {}, "speed": {}, "hr20": None, "hr_run": None}
    if sport in ("bike", "row"):
        pw = per_second(records, "power", fill_zero=True)
        if not any(pw):
            return out
        for d in POWER_DURS:
            b = best_mean(pw, d)
            if b:
                out["power"][d] = round(b[0], 1)
                if d == 1200 and hr:
                    out["hr20"] = mean(hr, b[1], b[1] + d)
    elif sport == "run":
        sp = gap_speed(records)
        for d in (1200, 1800, 3600):
            b = best_mean(sp, d)
            if b:
                out["speed"][d] = round(b[0], 3)
                if d == 1800 and hr:
                    out["hr_run"] = mean(hr, b[1] + 600, b[1] + d)          # os últimos 20 min
    return out


# ------------------------------------------------------------------ testes no jogo
TESTS = {
    "teste-rampa-bike": ("bike", "Teste de rampa (bicicleta)",
                         "Com ERG: degraus de 1 minuto, cada um mais forte, até não aguentares. Quando a cadência cair "
                         "de vez, para e carrega em «Terminar e gravar». FTP = 75 % do melhor minuto."),
    "teste-20-bike": ("bike", "Teste de 20 minutos (bicicleta)",
                      "Sem ERG: aquecimento com três acelerações, depois 20 minutos no máximo que aguentares, "
                      "sempre igual. FTP = 95 % da média; FC de limiar = 95 % da FC média."),
    "teste-20-row": ("row", "Teste de 20 minutos (remo)",
                     "Sem ERG: aquecimento, depois 20 minutos no máximo, sempre igual. FTP de remo = 95 % da média."),
    "teste-30-run": ("run", "Teste de 30 minutos (corrida)",
                     "Na passadeira: aquecimento, depois 30 minutos o mais rápido que aguentares, sempre igual. "
                     "Ritmo de limiar = ritmo médio; FC de limiar = média dos últimos 20 minutos."),
}


def test_workout(test_id: str) -> Workout:
    sport, name, desc = TESTS[test_id]
    if test_id == "teste-rampa-bike":
        steps = [Block("active", dur=60, lo=50 + 6 * k, cue=f"degrau {k + 1}") for k in range(21)]
        items = [Block("warmup", dur=300, lo=45, cue="aquecimento")] + steps + [Block("cooldown", dur=300, lo=40)]
        return Workout(name, sport, "erg", items, desc, test_id)
    if test_id == "teste-30-run":
        items = [Block("warmup", dur=600, lo=72, hi=80, incline=1.0),
                 Block("active", dur=1800, lo=None, incline=1.0, cue="30 minutos no máximo, sempre igual"),
                 Block("cooldown", dur=600, lo=70, incline=1.0)]
        return Workout(name, sport, "manual", items, desc, test_id)
    spm = 26 if sport == "row" else None
    items = [Block("warmup", dur=600, lo=55, hi=75, cadence=20 if spm else None),
             Repeat(3, [Block("active", dur=60, lo=105, cadence=spm), Block("rest", dur=60, lo=55, cadence=20 if spm else None)]),
             Block("rest", dur=300, lo=55, cadence=20 if spm else None),
             Block("active", dur=1200, lo=None, cadence=spm, cue="20 minutos no máximo, sempre igual"),
             Block("cooldown", dur=600, lo=50, cadence=20 if spm else None)]
    return Workout(name, sport, "manual", items, desc, test_id)


def evaluate_test(test_id: str, samples: list) -> dict | None:
    """O resultado de um teste, das amostras da volta (`fit.Sample`). None se não chegou ao fim."""
    sport = TESTS[test_id][0]
    recs = [{"t": s.t, "power": s.power_w, "hr": s.hr_bpm, "speed": s.speed_mps,
             "grade": s.grade_pct} for s in samples]
    hr = per_second(recs, "hr")
    if test_id == "teste-rampa-bike":
        pw = per_second(recs, "power", fill_zero=True)
        b = best_mean(pw, 60)
        if not b or len(pw) < 8 * 60:
            return None
        return {"test": test_id, "sport": sport, "values": {"ftp_w": round(0.75 * b[0])},
                "text": f"melhor minuto {b[0]:.0f} W × 0,75"}
    if test_id in ("teste-20-bike", "teste-20-row"):
        pw = per_second(recs, "power", fill_zero=True)
        b = best_mean(pw, 1200)
        if not b:
            return None
        key = "ftp_w" if sport == "bike" else "row_ftp_w"
        vals = {key: round(0.95 * b[0])}
        h = mean(hr, b[1], b[1] + 1200)
        if h and sport == "bike":
            vals["lthr"] = round(0.95 * h)
        return {"test": test_id, "sport": sport, "values": vals,
                "text": f"20 min a {b[0]:.0f} W × 0,95" + (f" · FC média {h:.0f} bpm" if h else "")}
    if test_id == "teste-30-run":
        sp = per_second(recs, "speed")
        gr = per_second(recs, "grade")
        adj = [None if v is None else v * load_mod.grade_factor(gr[i] if i < len(gr) and gr[i] is not None else 0.0)
               for i, v in enumerate(sp)]
        b = best_mean(adj, 1800)
        if not b or b[0] <= 0.5:
            return None
        vals = {"run_pace_s_km": round(1000 / b[0])}
        h = mean(hr, b[1] + 600, b[1] + 1800)
        if h:
            vals["lthr"] = round(h)
        return {"test": test_id, "sport": sport, "values": vals,
                "text": f"30 min a {pace_text(1000 / b[0])}/km (ajustado ao declive)" + (f" · FC dos últimos 20 min {h:.0f} bpm" if h else "")}
    return None


def pace_text(s_km: float) -> str:
    m, s = divmod(round(s_km), 60)
    return f"{m}:{s:02d}"


def fmt(key: str, v) -> str:
    if v is None:
        return "—"
    if key == "run_pace_s_km":
        return pace_text(v) + " /km"
    if key == "lthr":
        return f"{v:.0f} bpm"
    return f"{v:.0f} W"


# ------------------------------------------------------------------ estimativas e sugestões
class Thresholds:
    """As estimativas a partir das atividades (com cache por ficheiro) e o estado em limiares.json."""

    def __init__(self, activities, path: Path, clock=time.time):
        self.activities = activities
        self.path = Path(path)
        self.clock = clock
        self._cache: dict[str, tuple[float, dict]] = {}

    # ------------------------------------------------------------ estado
    def state(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        return {"dismissed": dict(d.get("dismissed") or {}), "tests": list(d.get("tests") or [])}

    def _save(self, st: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")

    def add_test(self, result: dict) -> None:
        st = self.state()
        st["tests"] = (st["tests"] + [{**result, "at": round(self.clock()), "open": True}])[-20:]
        self._save(st)

    def dismiss(self, key: str, value: float) -> None:
        st = self.state()
        st["dismissed"][key] = value
        for t in st["tests"]:
            if key in t.get("values", {}):
                t["open"] = False
        self._save(st)

    def applied(self, key: str) -> None:
        st = self.state()
        st["dismissed"].pop(key, None)
        for t in st["tests"]:
            if key in t.get("values", {}):
                t["open"] = False
        self._save(st)

    # ------------------------------------------------------------ das atividades
    @staticmethod
    def counts(a: dict) -> bool:
        """Só esforços medidos: fora o modo teclado, os aparelhos simulados e as voltas antigas sem esta marca."""
        if a.get("sport") not in ("bike", "row", "run"):
            return False
        if a.get("kind") == "fit":                     # .fit de fora (relógio, Zwift…) ou do banco de testes
            return True
        return a.get("measured") is True

    def _bests(self, a: dict) -> dict | None:
        p = self.activities.folder / a["file"]
        try:
            m = p.stat().st_mtime
        except OSError:
            return None
        hit = self._cache.get(a["id"])
        if hit and hit[0] == m:
            return hit[1]
        try:
            _, data = self.activities._load(p, with_data=True)
        except OSError:
            return None
        if data is None:
            return None
        b = bests(data.records, a["sport"])
        self._cache[a["id"]] = (m, b)
        return b

    def estimate(self, items: list[dict], athlete) -> dict:
        now = self.clock()
        since = now - WINDOW_DAYS * 86400
        curve: dict = {"bike": {}, "row": {}, "run": {}}
        est: dict = {}

        def better(key, value, source, a):
            if value and (key not in est or value > est[key]["value"]):
                est[key] = {"value": round(value, 1), "source": source, "date": a["date"][:10], "id": a["id"]}
        lthr_cands = []
        for a in items:
            if a["start"] < since or not self.counts(a):
                continue
            b = self._bests(a)
            if not b:
                continue
            sp = a["sport"]
            for d, w in b["power"].items():
                if d not in curve[sp] or w > curve[sp][d]["v"]:
                    curve[sp][d] = {"v": w, "date": a["date"][:10], "id": a["id"]}
            if sp in ("bike", "row"):
                key = "ftp_w" if sp == "bike" else "row_ftp_w"
                p = b["power"]
                if 1200 in p:
                    better(key, 0.95 * p[1200], f"melhores 20 min: {p[1200]:.0f} W × 0,95", a)
                if 3600 in p:
                    better(key, p[3600], f"melhor hora: {p[3600]:.0f} W", a)
                if 480 in p:
                    better(key, 0.90 * p[480], f"melhores 8 min: {p[480]:.0f} W × 0,90", a)
                ftp_now = athlete.ftp_w if sp == "bike" else athlete.row_ftp_w
                if sp == "bike" and b["hr20"] and 1200 in p and p[1200] >= 0.95 * ftp_now:
                    lthr_cands.append((0.95 * b["hr20"], f"FC nos 20 min mais fortes: {b['hr20']:.0f} bpm × 0,95", a))
            else:
                s = b["speed"]
                for d, v in s.items():
                    if d not in curve["run"] or v > curve["run"][d]["v"]:
                        curve["run"][d] = {"v": v, "date": a["date"][:10], "id": a["id"]}
                cands = []
                if 1800 in s:
                    cands.append((s[1800], f"melhores 30 min a {pace_text(1000 / s[1800])}/km"))
                if 1200 in s:
                    cands.append((0.97 * s[1200], f"melhores 20 min a {pace_text(1000 / s[1200])}/km × 0,97"))
                for v, src in cands:
                    if v > 0.5 and ("run_pace_s_km" not in est or 1000 / v < est["run_pace_s_km"]["value"]):
                        est["run_pace_s_km"] = {"value": round(1000 / v), "source": src + " (ajustado ao declive)",
                                                "date": a["date"][:10], "id": a["id"]}
                if b["hr_run"] and 1800 in s and s[1800] >= 0.95 * 1000 / athlete.run_pace_s_km:
                    lthr_cands.append((b["hr_run"], f"FC dos últimos 20 dos 30 min mais rápidos: {b['hr_run']:.0f} bpm", a))
        for v, src, a in lthr_cands:
            better("lthr", v, src, a)
        for k in ("ftp_w", "row_ftp_w", "lthr"):
            if k in est:
                est[k]["value"] = round(est[k]["value"])
        return {"estimates": est, "curve": curve}

    def suggestions(self, est: dict, athlete) -> list[dict]:
        st = self.state()
        current = {"ftp_w": athlete.ftp_w, "row_ftp_w": athlete.row_ftp_w, "run_pace_s_km": athlete.run_pace_s_km,
                   "lthr": athlete.lthr}
        out: dict[str, dict] = {}
        for k, e in est.items():                       # das atividades: só para cima
            cur, v, dis = current[k], e["value"], st["dismissed"].get(k)
            if k == "run_pace_s_km":
                up = v <= cur * (1 - UP_MIN / 1.5) and (dis is None or v < dis)
            elif cur is None:
                up = dis is None or v != dis
            else:
                up = v >= cur * (1 + UP_MIN) and v >= cur + 3 and (dis is None or v > dis)
            if up:
                out[k] = {"key": k, "label": LABELS[k], "current": cur, "value": v, "from": "atividades",
                          "why": e["source"] + f" ({_d(e['date'])})"}
        for t in reversed(st["tests"]):                # o teste mais recente manda (para cima ou para baixo)
            if not t.get("open"):
                continue
            for k, v in t["values"].items():
                cur = current[k]
                if k in out and out[k]["from"] == "teste":
                    continue
                if cur is not None and abs(v - cur) / cur < 0.01:
                    continue
                out[k] = {"key": k, "label": LABELS[k], "current": cur, "value": v, "from": "teste",
                          "why": f"{TESTS[t['test']][1]} de {_d(datetime.fromtimestamp(t['at']).date().isoformat())}: {t['text']}"}
        for s in out.values():
            s["text"] = (f"{s['label']}: {fmt(s['key'], s['current'])} → {fmt(s['key'], s['value'])}")
        return list(out.values())


def _d(iso: str) -> str:
    y, m, d = iso[:10].split("-")
    return f"{d}/{m}/{y}"
