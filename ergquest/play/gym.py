"""Ginásio: o registo das sessões de força e a Robustez que elas dão.

O ginásio não existe no mundo e nunca dá watts nem nível: dá **Robustez**
(`game/strength.py`), que multiplica o XP, deixa levar mais pedidos e mais
carga, abre a licença do táxi e os escalões altos de nível. Três maneiras de
registar uma sessão, todas com o seu `.fit` (desporto «training», subdesporto
«strength training») em `~/ErgQuest/atividades/`:

* **Gravar agora** com a cinta de FC (Polar H10 ou outra) ligada em «Ligar
  aparelhos»: a sessão fica com a FC de segundo a segundo e vale por inteiro.
* **À mão**: dia, hora, duração, tipo e esforço sentido (RPE 1–10). Como não se
  pode verificar, vale 70 % para a Robustez.
* **Importar** o `.fit` do relógio (ex.: treino de força no Garmin): com FC vale
  por inteiro.

A carga para a forma (CTL/ATL/TSB): com FC, pela FC de limiar (uma hora no
limiar = 100); à mão, pelo esforço sentido (uma hora a RPE 8 = 100).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from ..devices.hub import Kind
from ..game import strength, taxi
from ..game.progression import TIER_GATES
from ..shared import fit, fitread, load
from ..shared.movement import PEDICAB, WATER_TAXI
from .activities import Activities

TYPES = {"forca": "Força (pesos)", "funcional": "Funcional / circuito", "core": "Core e mobilidade",
         "pliometria": "Pliometria e saltos", "outro": "Outro"}
RPE_TEXT = {1: "muito leve", 2: "leve", 3: "moderado", 4: "algo duro", 5: "duro", 6: "duro",
            7: "muito duro", 8: "muito duro", 9: "máximo", 10: "máximo"}
RPE_LTHR = 8.0                       # RPE que equivale ao limiar (para a carga)
MAX_IMPORT_BYTES = 30 * 1024 * 1024
LIVE_MAX_S = 4 * 3600


def rpe_load(minutes: float, rpe: float) -> float:
    """Carga pelo esforço sentido: uma hora a RPE 8 (≈ limiar) = 100."""
    return minutes / 60.0 * (max(1.0, min(10.0, rpe)) / RPE_LTHR) ** 2 * 100.0


def _safe_stem(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "-", Path(name).stem, flags=re.UNICODE).strip("-")
    return s[:60] or "importado"


class Gym:
    def __init__(self, activities: Activities, hub=None, athlete=None, clock=time.time):
        self.activities = activities
        self.hub = hub                    # para a FC da cinta, ao gravar
        self.athlete = athlete or (lambda: None)
        self.clock = clock                # tempo de parede (a hora vai para o .fit)
        self.live: dict | None = None
        self.lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------ sessões e Robustez
    def items(self) -> list[dict]:
        return [a for a in self.activities.list()["items"] if a["sport"] == "gym"]

    def sessions(self) -> list[strength.GymSession]:
        out = []
        for a in self.items():
            out.append(strength.GymSession(datetime.fromtimestamp(a["start"]).date(), a["duration_s"] / 60,
                                           with_hr=a.get("avg_hr") is not None))
        return out

    def robustness(self, today: date | None = None) -> float:
        return strength.robustness(self.sessions(), today or date.today())

    def view(self, today: date | None = None) -> dict:
        today = today or date.today()
        start = today - timedelta(days=strength.WINDOW_DAYS - 1)
        rob = self.robustness(today)
        recent = []
        for a in self.items():
            d = datetime.fromtimestamp(a["start"]).date()
            if d < start:
                continue
            counts = a["duration_s"] / 60 >= strength.MIN_MINUTES
            recent.append({"id": a["id"], "date": a["date"], "title": a["title"], "minutes": round(a["duration_s"] / 60),
                           "with_hr": a.get("avg_hr") is not None, "avg_hr": a.get("avg_hr"), "tss": a.get("tss"),
                           "weight": (1.0 if a.get("avg_hr") is not None else strength.MANUAL_WEIGHT) if counts else 0.0,
                           "week": (d - start).days // 7 + 1})
        weighted = sum(r["weight"] for r in recent)
        weeks = sorted({r["week"] for r in recent if r["weight"]})
        last = max((datetime.fromtimestamp(a["start"]).date() for a in self.items()), default=None)
        return {
            "robustness": rob, "xp_mult": round(strength.xp_multiplier(rob), 2),
            "extra_slots": strength.extra_order_slots(rob), "max_cargo_kg": strength.max_cargo_kg(rob),
            "volume": round(min(1.0, weighted / strength.TARGET_SESSIONS), 2), "weighted": round(weighted, 1),
            "target": strength.TARGET_SESSIONS, "weeks": weeks, "window_days": strength.WINDOW_DAYS,
            "min_minutes": strength.MIN_MINUTES, "manual_weight": strength.MANUAL_WEIGHT,
            "days_since": (today - last).days if last else None,
            "next": _next_steps(rob), "recent": recent,
            "types": TYPES, "rpe_text": RPE_TEXT, "live": self.live_view(),
        }

    # ------------------------------------------------------------ registo à mão
    def log_manual(self, day: str, at: str, minutes: float, kind: str, rpe: float, note: str = "") -> dict:
        try:
            d = date.fromisoformat(str(day))
            hh, mm = (int(x) for x in str(at or "18:00").split(":"))
            t0 = datetime(d.year, d.month, d.day, hh, mm).timestamp()
        except (ValueError, TypeError):
            raise ValueError("data ou hora inválida (AAAA-MM-DD e HH:MM)")
        minutes = float(str(minutes).replace(",", "."))
        rpe = float(rpe)
        if not 5 <= minutes <= 300:
            raise ValueError("duração entre 5 e 300 minutos")
        if not 1 <= rpe <= 10:
            raise ValueError("esforço (RPE) entre 1 e 10")
        if kind not in TYPES:
            raise ValueError("tipo de sessão desconhecido")
        if t0 > self.clock() + 3600:
            raise ValueError("essa sessão ainda não aconteceu")
        if t0 < self.clock() - 366 * 86400:
            raise ValueError("só se regista até um ano para trás")
        samples = [fit.Sample(t0 + k * 60) for k in range(int(minutes) + 1)]
        if samples[-1].t < t0 + minutes * 60:
            samples.append(fit.Sample(t0 + minutes * 60))
        path = self._fit_path(t0, kind)
        fit.write_activity(path, "gym", samples)
        info = {"type": kind, "rpe": rpe, "source": "manual", "note": str(note or "")[:200]}
        self._summary(path, minutes, round(rpe_load(minutes, rpe), 1), info)
        return {"id": path.stem}

    # ------------------------------------------------------------ importar
    def import_fit(self, name: str, data: bytes) -> dict:
        if len(data) > MAX_IMPORT_BYTES:
            raise ValueError("ficheiro grande demais")
        if data[8:12] != b".FIT":
            raise ValueError("isto não é um ficheiro .fit")
        folder = self.activities.folder
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f".importar-{int(time.time() * 1000)}.fit"
        tmp.write_bytes(data)
        try:
            fd = fitread.read(tmp)
        except (OSError, fitread.FitReadError) as err:
            tmp.unlink(missing_ok=True)
            raise ValueError(f"não consegui ler o .fit: {err}")
        start = fd.start or self.clock()
        for a in self.activities.list()["items"]:
            if abs(a["start"] - start) < 60 and (a["sport"] == fd.sport or not fd.sport):
                tmp.unlink(missing_ok=True)
                raise ValueError(f"já está nas atividades: {a['title']} ({a['date']})")
        path = folder / f"{time.strftime('%Y-%m-%d_%H%M%S', time.localtime(start))}_{_safe_stem(name)}.fit"
        n = 2
        while path.exists():
            path = path.with_name(f"{path.stem}-{n}.fit")
            n += 1
        tmp.replace(path)
        if fd.sport == "gym":
            s = fd.session
            ms = s.get("timer_ms", s.get("elapsed_ms"))
            minutes = ms / 60000 if ms else ((fd.records[-1]["t"] - fd.records[0]["t"]) / 60 if len(fd.records) > 1 else 0)
            hrs = [r["hr"] for r in fd.records if r.get("hr")]
            avg_hr = s.get("avg_hr") or (sum(hrs) / len(hrs) if hrs else None)
            ath = self.athlete()
            lthr = getattr(ath, "lthr", None) if ath else None
            tss = round(load.hr_load(minutes, avg_hr, lthr), 1) if avg_hr and lthr else None
            self._summary(path, minutes, tss, {"type": "forca", "rpe": None, "source": "importado",
                                               "note": Path(name).name[:120]})
        return {"id": path.stem, "sport": fd.sport or "outro"}

    # ------------------------------------------------------------ gravar com a cinta de FC
    def hr_now(self) -> int | None:
        if self.hub is None:
            return None
        v = self.hub.metric_of(Kind.HEART_RATE, "hr_bpm")
        return int(v) if v else None

    def start_live(self, kind: str, busy: bool = False) -> dict:
        with self.lock:
            if busy:
                raise ValueError("termina primeiro a volta (o ginásio grava-se fora do mundo)")
            if self.live is not None:
                raise ValueError("já estás a gravar uma sessão")
            if kind not in TYPES:
                raise ValueError("tipo de sessão desconhecido")
            self.live = {"type": kind, "t0": self.clock(), "samples": [], "paused": False}
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self.live_view()

    def _loop(self) -> None:
        while not self._stop.wait(1.0):
            self.sample(self.clock())

    def sample(self, t: float) -> None:
        with self.lock:
            lv = self.live
            if lv is None:
                return
            if t - lv["t0"] > LIVE_MAX_S:                 # esquecida ligada: para sozinha
                self._stop.set()
                return
            lv["samples"].append(fit.Sample(t, hr_bpm=self.hr_now()))

    def live_view(self) -> dict | None:
        lv = self.live
        if lv is None:
            return None
        hrs = [s.hr_bpm for s in lv["samples"] if s.hr_bpm]
        return {"type": lv["type"], "label": TYPES[lv["type"]], "elapsed_s": round(self.clock() - lv["t0"]),
                "hr": self.hr_now(), "avg_hr": round(sum(hrs) / len(hrs)) if hrs else None,
                "max_hr": max(hrs) if hrs else None, "hr_share": round(len(hrs) / max(1, len(lv["samples"])), 2)}

    def stop_live(self, rpe: float | None = None, note: str = "") -> dict:
        self._stop.set()
        with self.lock:
            lv, self.live = self.live, None
        if lv is None:
            raise ValueError("não há sessão a gravar")
        samples = lv["samples"]
        if not samples or samples[0].t > lv["t0"]:
            samples.insert(0, fit.Sample(lv["t0"], hr_bpm=samples[0].hr_bpm if samples else None))
        minutes = (samples[-1].t - samples[0].t) / 60
        if minutes < 1:
            raise ValueError("sessão curta demais para gravar (menos de 1 minuto)")
        hrs = [s.hr_bpm for s in samples if s.hr_bpm]
        path = self._fit_path(lv["t0"], lv["type"])
        fit.write_activity(path, "gym", samples)
        ath = self.athlete()
        lthr = getattr(ath, "lthr", None) if ath else None
        if hrs and lthr:
            tss = round(load.hr_load(minutes, sum(hrs) / len(hrs), lthr), 1)
        elif rpe:
            tss = round(rpe_load(minutes, float(rpe)), 1)
        else:
            tss = None
        info = {"type": lv["type"], "rpe": float(rpe) if rpe else None, "source": "fc" if hrs else "gravado",
                "note": str(note or "")[:200]}
        self._summary(path, minutes, tss, info)
        return {"id": path.stem, "minutes": round(minutes, 1), "with_hr": bool(hrs)}

    def cancel_live(self) -> None:
        self._stop.set()
        with self.lock:
            self.live = None

    # ------------------------------------------------------------ ficheiros
    def _fit_path(self, t0: float, kind: str) -> Path:
        folder = self.activities.folder
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / f"{time.strftime('%Y-%m-%d_%H%M%S', time.localtime(t0))}_ginasio-{kind}.fit"
        n = 2
        while p.exists():
            p = p.with_name(f"{time.strftime('%Y-%m-%d_%H%M%S', time.localtime(t0))}_ginasio-{kind}-{n}.fit")
            n += 1
        return p

    def _summary(self, path: Path, minutes: float, tss: float | None, info: dict) -> None:
        side = {"sport": "gym", "kind": "ginasio", "title": f"Ginásio · {TYPES.get(info['type'], 'Sessão')}",
                "minutes": round(minutes, 1), "tss": tss, "gym": info, "written": time.time()}
        path.with_suffix(".json").write_text(json.dumps(side, ensure_ascii=False, indent=1), encoding="utf-8")


def _next_steps(rob: float) -> list[dict]:
    """O que a Robustez abre (e o que ainda falta), para o ecrã."""
    out = []
    for veh in (PEDICAB, WATER_TAXI):
        lvl, need = taxi.LICENSES[veh.id]
        out.append({"what": f"Licença de {veh.name.lower()} (também nível {lvl})", "need": need, "ok": rob >= need})
    out.append({"what": "+1 pedido ao mesmo tempo", "need": 0.5, "ok": rob >= 0.5})
    out.append({"what": "+2 pedidos ao mesmo tempo", "need": 0.85, "ok": rob >= 0.85})
    for lvl, need in TIER_GATES:
        out.append({"what": f"Subir acima do nível {lvl - 1}", "need": need, "ok": rob >= need})
    return sorted(out, key=lambda x: x["need"])
