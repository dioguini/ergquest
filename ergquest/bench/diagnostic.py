"""Modo de diagnóstico: grava tudo o que os aparelhos mandam e o que o jogo lhes pede.

Ligado nas opções (Aparelhos → Diagnóstico), cada volta com aparelhos fica numa pasta:

    ~/ErgQuest/diagnostico/AAAAMMDD-HHMMSS/
        eventos.log       tudo o que aconteceu (ligações, respostas, erros de leitura)
        aparelhos.json    serviços e características de cada aparelho ligado
        notificacoes.csv  bytes de cada notificação (Bluetooth e ANT+)
        leituras.csv      leituras descodificadas
        comandos.csv      o que o jogo pediu a cada aparelho (ERG, declive, nível) e os bytes enviados
        jogo.csv          um segundo de cada vez: o que o jogo fez com as leituras
        relatorio.txt     o resumo para ler (e relatorio.json, o mesmo para o programa)

e no fim um `diagnostico-AAAAMMDD-HHMMSS.zip` ao lado, pronto a enviar. No .zip os endereços
Bluetooth e os números ANT+ são trocados por «aparelho-1», «aparelho-2»…, e as páginas ANT+
de identificação (fabricante, modelo, número de série) não vão.

O relatório responde às perguntas dos testes com os aparelhos reais: quantas notificações
por segundo e as maiores falhas de cada aparelho, se o controlo FTMS foi aceite, quanto o
rolo leva a chegar a um alvo novo em ERG (e o erro depois), os watts e as remadas em cada
nível da Domyos, se a banda manda os intervalos RR.
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .recorder import Recorder

GAP_S = 2.0                 # uma falha: mais do que isto sem notificações
ERG_STEP_W = 20             # só os saltos de alvo deste tamanho contam para o tempo de resposta
ERG_BAND = (0.05, 8.0)      # «chegou»: dentro de 5 % ou 8 W do alvo…
ERG_HOLD = 3                # …em 3 leituras seguidas
ERG_WAIT_S = 30.0           # não chegou em 30 s: conta como não chegou
ANT_ID_PAGES = ("50", "51")
OPS = {"00": "pedir o controlo", "07": "começar", "05": "ERG (watts)", "11": "simulação (declive)",
       "04": "resistência", "02": "velocidade", "03": "inclinação", "01": "repor"}  # páginas comuns 80 e 81: fabricante, modelo e número de série


class DiagRecorder(Recorder):
    """O gravador do banco de testes, a guardar também o que é preciso para o relatório."""

    def __init__(self, root, clock=None):
        root = Path(root).expanduser()
        name = datetime.now().strftime("%Y%m%d-%H%M%S")
        n = 1
        while (root / (name if n == 1 else f"{name}-{n}")).exists():
            n += 1
        super().__init__(root, name if n == 1 else f"{name}-{n}")
        self._clock = clock or time.monotonic
        self.t0 = self._clock()
        self.notes: dict[str, list[float]] = {}         # aparelho → instantes das notificações
        self.reads: dict[str, list[tuple]] = {}         # aparelho → (t, W, cad, km/h, FC, remadas, rr?)
        self.commands: list[tuple] = []                 # (t, aparelho, tipo, valor)
        self.lines: list[str] = []
        self.addresses: set[str] = set()
        self._cmd_f = open(self.dir / "comandos.csv", "a", newline="", encoding="utf-8")
        self._cmd = csv.writer(self._cmd_f)
        self._cmd.writerow(["t_s", "aparelho", "tipo", "valor", "caracteristica", "bytes_hex"])
        self._game_f = open(self.dir / "jogo.csv", "a", newline="", encoding="utf-8")
        self._game = None
        self._game_n = 0
        self._lock = threading.Lock()

    def now(self) -> float:
        return round(self._clock() - self.t0, 3)

    def event(self, text: str) -> str:
        self.lines.append(text)
        return super().event(text)

    def raw(self, name: str, address: str, char: str, data: bytes) -> None:
        if self.on:
            self.notes.setdefault(name, []).append(self.now())
            if address and address != "ANT+":
                self.addresses.add(address)
        super().raw(name, address, char, data)

    def reading(self, name: str, r, estimated: bool = False) -> None:
        if self.on and r is not None:
            self.reads.setdefault(name, []).append(
                (self.now(), r.power_w, r.cadence, None if r.speed_mps is None else r.speed_mps * 3.6,
                 r.hr_bpm, r.stroke_count, bool(r.extra.get("rr_s"))))
        super().reading(name, r, estimated)

    def command(self, name: str, kind: str, value, char: str = "", data: bytes | None = None) -> None:
        if not self.on:
            return
        with self._lock:
            t = self.now()
            if kind != "bytes":
                self.commands.append((t, name, kind, value))
            self._cmd.writerow([t, name, kind, "" if value is None else value, char, data.hex(" ") if data else ""])
            self._cmd_f.flush()

    def game(self, row: dict) -> None:
        if not self.on:
            return
        if self._game is None:
            self._game = csv.DictWriter(self._game_f, fieldnames=["t_s", *row])
            self._game.writeheader()
        self._game.writerow({"t_s": self.now(), **{k: row.get(k) for k in self._game.fieldnames if k != "t_s"}})
        self._game_n += 1
        if self._game_n % 10 == 0:
            self._game_f.flush()

    def close(self) -> None:
        super().close()
        with self._lock:
            for f in (self._cmd_f, self._game_f):
                f.close()


# ---------------------------------------------------------------- análise
def _gaps(ts: list[float]) -> list[float]:
    return [b - a for a, b in zip(ts, ts[1:])]


def device_stats(ts: list[float]) -> dict:
    gaps = _gaps(ts)
    span = ts[-1] - ts[0] if len(ts) > 1 else 0.0
    return {"notifications": len(ts), "seconds": round(span, 1),
            "rate_hz": round((len(ts) - 1) / span, 2) if span > 0 else None,
            "max_gap_s": round(max(gaps), 2) if gaps else None,
            "gaps": sum(1 for g in gaps if g > GAP_S)}


def erg_response(commands: list[tuple], power: list[tuple[float, float]]) -> dict:
    """Quanto tempo o rolo leva a chegar a cada alvo novo e o erro depois de lá chegar."""
    steps = []
    ergs = [(t, float(v)) for t, _, k, v in commands if k == "erg"]
    for i, (t0, target) in enumerate(ergs):
        before = ergs[i - 1][1] if i else None
        if before is not None and abs(target - before) < ERG_STEP_W:
            continue
        t_next = ergs[i + 1][0] if i + 1 < len(ergs) else float("inf")
        band = max(ERG_BAND[0] * target, ERG_BAND[1])
        run, reached, errs = 0, None, []
        for t, w in power:
            if t < t0 or w is None:
                continue
            if t >= min(t_next, t0 + ERG_WAIT_S + 10):
                break
            if reached is None:
                run = run + 1 if abs(w - target) <= band else 0
                if run >= ERG_HOLD and t - t0 <= ERG_WAIT_S:
                    reached = t - t0
            elif t - t0 <= reached + 20:
                errs.append(abs(w - target))
        if before is None and reached is None and t_next - t0 < 5:
            continue
        steps.append({"t": round(t0, 1), "from": before, "to": target,
                      "settle_s": None if reached is None else round(reached, 1),
                      "error_w": round(statistics.mean(errs), 1) if errs else None})
    got = [s["settle_s"] for s in steps if s["settle_s"] is not None]
    errs = [s["error_w"] for s in steps if s["error_w"] is not None]
    return {"steps": steps, "median_settle_s": round(statistics.median(got), 1) if got else None,
            "max_settle_s": max(got) if got else None, "not_reached": sum(1 for s in steps if s["settle_s"] is None),
            "mean_error_w": round(statistics.mean(errs), 1) if errs else None}


def level_table(commands: list[tuple], reads: list[tuple], end: float) -> list[dict]:
    """Os watts e as remadas por minuto em cada nível pedido (a Domyos, ou um remo FTMS)."""
    lv = [(t, int(v)) for t, _, k, v in commands if k == "nivel"]
    out: dict[int, dict] = {}
    for i, (t0, level) in enumerate(lv):
        t1 = lv[i + 1][0] if i + 1 < len(lv) else end
        rows = [r for r in reads if t0 + 5 <= r[0] < t1 and (r[2] or 0) > 0]     # 5 s para a resistência mudar
        d = out.setdefault(level, {"level": level, "seconds": 0.0, "w": [], "spm": []})
        d["seconds"] += max(0.0, t1 - t0)
        d["w"] += [r[1] for r in rows if r[1] is not None]
        d["spm"] += [r[2] for r in rows if r[2] is not None]
    table = []
    for level in sorted(out):
        d = out[level]
        table.append({"level": level, "seconds": round(d["seconds"]), "samples": len(d["w"]),
                      "avg_w": round(statistics.mean(d["w"])) if d["w"] else None,
                      "avg_spm": round(statistics.mean(d["spm"]), 1) if d["spm"] else None,
                      "w_per_spm": round(statistics.mean(d["w"]) / statistics.mean(d["spm"]), 2)
                      if d["w"] and d["spm"] and statistics.mean(d["spm"]) > 0 else None})
    return table


def analyse(rec: DiagRecorder, kinds: dict[str, list[str]], info: dict | None = None) -> dict:
    """O relatório de uma sessão: por aparelho, ERG, declive, níveis, FC e os problemas."""
    end = rec.now()
    devices = {}
    for name in sorted(set(rec.notes) | set(rec.reads)):
        ts = rec.notes.get(name) or [r[0] for r in rec.reads.get(name, [])]
        d = device_stats(ts)
        rows = rec.reads.get(name, [])
        d["kinds"] = kinds.get(name, [])
        d["readings"] = len(rows)
        for i, key in ((1, "power_w"), (2, "cadence"), (3, "speed_kmh"), (4, "hr_bpm")):
            vals = [r[i] for r in rows if r[i] is not None]
            if vals:
                d[key] = {"avg": round(statistics.mean(vals), 1), "max": round(max(vals), 1),
                          "zeros_pct": round(100 * sum(1 for v in vals if v == 0) / len(vals))}
        strokes = [r[5] for r in rows if r[5]]
        if strokes:
            d["strokes"] = max(strokes) - min(strokes)
        if d.get("hr_bpm"):
            d["rr"] = any(r[6] for r in rows)
        devices[name] = d
    erg = {}
    erg_dev = next((n for _, n, k, _ in rec.commands if k == "erg"), None)
    if erg_dev:
        power = [(r[0], r[1]) for r in rec.reads.get(erg_dev, [])]
        erg = {"device": erg_dev, **erg_response(rec.commands, power)}
    grades = [float(v) for _, _, k, v in rec.commands if k == "declive"]
    grade = {"commands": len(grades), "min": min(grades), "max": max(grades),
             "per_min": round(len(grades) / (end / 60), 1) if end > 0 else None} if grades else {}
    lv_dev = next((n for _, n, k, _ in rec.commands if k == "nivel"), None)
    levels = level_table(rec.commands, rec.reads.get(lv_dev, []), end) if lv_dev else []
    lines = rec.lines
    control = {"ok": 0, "refused": 0, "by_op": {}}
    for l in lines:
        m = re.search(r"resposta ao comando 0x([0-9a-f]{2}): (.+)$", l)
        if m:
            good = m.group(2).strip() == "OK"
            control["ok" if good else "refused"] += 1
            op = control["by_op"].setdefault(OPS.get(m.group(1), "0x" + m.group(1)), {"ok": 0, "refused": 0})
            op["ok" if good else "refused"] += 1
    parse_errors = [l for l in lines if "não consegui ler" in l or "não percebi" in l]
    report = {"seconds": round(end, 1), "devices": devices, "erg": erg, "grade": grade, "levels": levels,
              "control": control, "parse_errors": len(parse_errors), "parse_examples": parse_errors[:5],
              "info": info or {}}
    report["findings"] = findings(report)
    return report


def findings(rep: dict) -> list[list[str]]:
    """As conclusões, cada uma com o seu estado: «ok», «aviso» ou «problema»."""
    out = []
    if not rep["devices"]:
        out.append(["problema", "nenhum aparelho mandou dados durante a gravação"])
    for name, d in rep["devices"].items():
        if d["notifications"] < 5:
            out.append(["problema", f"{name}: quase não mandou dados ({d['notifications']} notificações)"])
            continue
        rate = d.get("rate_hz")
        txt = f"{name}: {rate} notificações/s" if rate else f"{name}: {d['notifications']} notificações"
        if d["gaps"]:
            out.append(["aviso", f"{txt}, {d['gaps']} falha(s) de mais de {GAP_S:g} s (a maior: {d['max_gap_s']} s)"])
        else:
            out.append(["ok", f"{txt}, sem falhas"])
        p = d.get("power_w")
        if p and p["zeros_pct"] > 60 and d.get("cadence", {}).get("avg", 0) > 20:
            out.append(["aviso", f"{name}: potência a zero em {p['zeros_pct']} % das leituras com cadência — "
                                 "confirma se a potência vem deste aparelho"])
        if "hr_bpm" in d:
            out.append(["ok" if d.get("rr") else "aviso",
                        f"{name}: FC média {d['hr_bpm']['avg']:.0f} bpm · "
                        + ("intervalos RR a chegar" if d.get("rr") else "sem intervalos RR")])
    e = rep["erg"]
    if e and e["steps"]:
        if e["median_settle_s"] is None:
            out.append(["problema", f"ERG em {e['device']}: o rolo nunca chegou aos alvos pedidos"])
        else:
            state = "ok" if e["median_settle_s"] <= 8 and not e["not_reached"] else "aviso"
            out.append([state, f"ERG em {e['device']}: chega ao alvo em {e['median_settle_s']} s (mediana; "
                               f"o pior {e['max_settle_s']} s) · erro depois {e['mean_error_w']} W · "
                               f"{e['not_reached']} de {len(e['steps'])} alvos sem chegar"])
    if rep["grade"]:
        g = rep["grade"]
        out.append(["ok", f"declive: {g['commands']} pedidos ao rolo, de {g['min']:+.1f} % a {g['max']:+.1f} %"])
    if rep["levels"]:
        seen = [l for l in rep["levels"] if l["avg_w"] is not None]
        txt = " · ".join(f"nível {l['level']}: {l['avg_w']} W a {l['avg_spm']}/min" for l in seen) or "sem remadas"
        rising = [l["w_per_spm"] for l in seen if l["w_per_spm"] is not None]
        state = "ok" if len(rising) >= 2 and rising == sorted(rising) else "aviso"
        out.append([state, f"níveis: {txt}"])
    c = rep["control"]
    if c["refused"]:
        bad = ", ".join(f"{k} ({v['refused']})" for k, v in c["by_op"].items() if v["refused"])
        out.append(["problema" if not c["ok"] else "aviso", f"o aparelho recusou comandos: {bad} — vê o eventos.log"])
    elif c["ok"]:
        out.append(["ok", f"controlo FTMS: {c['ok']} comandos aceites ({', '.join(c['by_op'])})"])
    if rep["parse_errors"]:
        out.append(["problema", f"{rep['parse_errors']} mensagem(ns) que não consegui ler (exemplos no relatório)"])
    return out


def report_text(rep: dict, title: str = "") -> str:
    mark = {"ok": "✔", "aviso": "!", "problema": "✘"}
    lines = [f"ErgQuest — diagnóstico{f' · {title}' if title else ''}", f"duração gravada: {rep['seconds'] / 60:.1f} min", ""]
    lines += [f"{mark[s]} {t}" for s, t in rep["findings"]]
    if rep["erg"].get("steps"):
        lines += ["", "ERG — alvo a alvo (s desde o pedido até chegar; erro depois, em W):"]
        for s in rep["erg"]["steps"]:
            settle = "não chegou" if s["settle_s"] is None else f"{s['settle_s']} s"
            err = "" if s["error_w"] is None else f"   ±{s['error_w']} W"
            lines.append(f"  {s['t']:>7.1f} s  {s['from'] or '—'} → {s['to']:.0f} W   {settle}{err}")
    if rep["levels"]:
        lines += ["", "Níveis — watts e remadas/min:"]
        for l in rep["levels"]:
            lines.append(f"  nível {l['level']:>2}: {l['seconds']:>4} s · {l['avg_w'] or '—'} W · "
                         f"{l['avg_spm'] or '—'}/min · {l['w_per_spm'] or '—'} W por remada/min")
    if rep["parse_examples"]:
        lines += ["", "Mensagens que não consegui ler:"] + [f"  {l}" for l in rep["parse_examples"]]
    lines += ["", "Aparelhos:"]
    for name, d in rep["devices"].items():
        parts = [f"{d['notifications']} notificações", f"{d['rate_hz'] or '—'}/s", f"falha máx. {d['max_gap_s'] or '—'} s"]
        for k, label in (("power_w", "W"), ("cadence", "cad."), ("speed_kmh", "km/h"), ("hr_bpm", "bpm")):
            if k in d:
                parts.append(f"{d[k]['avg']} {label} (máx. {d[k]['max']})")
        lines.append(f"  {name} [{', '.join(d['kinds']) or '?'}]: " + " · ".join(parts))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- exportar
def _aliases(names: list[str], addresses: set[str]) -> dict[str, str]:
    """Endereços Bluetooth e números ANT+ → «aparelho-N» (o .zip não leva identificações)."""
    out, n = {}, 0
    for a in sorted(addresses):
        n += 1
        out[a] = f"aparelho-{n}"
    for name in names:
        for num in re.findall(r"\bANT\+ [^\d]*?(\d{3,})\b", name):
            if num not in out:
                n += 1
                out[num] = f"aparelho-{n}"
        tail = re.search(r"\s([0-9A-Fa-f]{4,})(\s*\(simulado\))?$", name)
        if tail and tail.group(1) not in out and not tail.group(1).isalpha():
            out[tail.group(1)] = "····"
    return out


def _scrub(text: str, aliases: dict[str, str]) -> str:
    for k in sorted(aliases, key=len, reverse=True):
        edge = r"[\w:]" if ":" in k else r"\w"           # um endereço AA:BB:… não se corta a meio
        text = re.sub(rf"(?<!{edge}){re.escape(k)}(?!{edge})", aliases[k], text)
    return text


def export_zip(folder: Path, aliases: dict[str, str]) -> Path:
    path = folder.parent / f"diagnostico-{folder.name}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.iterdir()):
            if not f.is_file():
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            if f.name == "notificacoes.csv":
                rows = []
                for line in text.splitlines():
                    cells = line.split(",")
                    if len(cells) > 4 and cells[2] == "ANT+" and cells[4][:2] in ANT_ID_PAGES:
                        cells[4] = "(página de identificação omitida)"
                    rows.append(",".join(cells))
                text = "\n".join(rows) + "\n"
            z.writestr(f.name, _scrub(text, aliases))
    return path


# ---------------------------------------------------------------- a sessão
class Diagnostic:
    """Uma gravação de diagnóstico ligada ao banco de testes do jogo."""

    def __init__(self, bench, root: str | Path, clock=None):
        self.bench = bench
        self.clock = clock
        self.root = Path(root)
        self.rec: DiagRecorder | None = None
        self._old = None
        self.title = ""
        self.last: dict | None = None

    @property
    def active(self) -> bool:
        return self.rec is not None

    def _name(self, address: str) -> str:
        b = self.bench
        if address in b.links:
            return b.links[address].name
        d = b.ant_devices.get(address)
        return d.name if d else address

    def start(self, title: str, info: dict | None = None) -> Path:
        if self.rec is not None:
            return self.rec.dir
        b = self.bench
        rec = self.rec = DiagRecorder(self.root, self.clock)
        self.title, self.info = title, info or {}
        with b.lock:
            self._old, b.recorder = b.recorder, rec
        rec.start(title)
        b._save_devices()
        backend = b.backend
        orig_write = backend.write

        def write(address, char, data, response=True):
            rec.command(self._name(address), "bytes", None, char, data)
            return orig_write(address, char, data, response)
        backend.write = write
        for meth, kind in (("erg", "erg"), ("grade", "declive"), ("set_level", "nivel")):
            orig = getattr(b, meth)

            def wrapped(address, value, _orig=orig, _kind=kind):
                rec.command(self._name(address), _kind, round(float(value), 2))
                return _orig(address, value)
            setattr(b, meth, wrapped)
        b.log(f"diagnóstico: a gravar em {rec.dir}")
        return rec.dir

    def sample(self, row: dict) -> None:
        if self.rec is not None:
            self.rec.game(row)

    def kinds(self) -> dict[str, list[str]]:
        b = self.bench
        out = {l.name: list(l.kinds) for l in b.links.values()}
        for d in b.ant_devices.values():
            out[d.name] = [d.kind.value]
        return out

    def stop(self, info: dict | None = None) -> dict | None:
        """Pára, analisa e exporta. `info`: o que só se sabe no fim (entregas, .fit, treino)."""
        rec = self.rec
        if rec is None:
            return None
        self.info = {**self.info, **(info or {})}
        b = self.bench
        kinds = self.kinds()
        for meth in ("erg", "grade", "set_level"):
            b.__dict__.pop(meth, None)
        b.backend.__dict__.pop("write", None)
        rec.stop()
        rep = analyse(rec, kinds, self.info)
        (rec.dir / "relatorio.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        (rec.dir / "relatorio.txt").write_text(report_text(rep, self.title), encoding="utf-8")
        with b.lock:
            b.recorder = self._old
        rec.close()
        self.rec = None
        names = list(rec.notes) + list(rec.reads) + [c[1] for c in rec.commands]
        addresses = rec.addresses | {a for a in b.links} | {d.get("address", "") for d in b.found if d.get("address")}
        aliases = _aliases(names, {a for a in addresses if a})
        home = str(Path.home())
        if len(home) > 3:
            aliases[home] = "~"
        z = export_zip(rec.dir, aliases)
        rep = {**rep, "folder": str(rec.dir), "zip": str(z), "title": self.title}
        self.last = rep
        b.log(f"diagnóstico: relatório em {z}")
        return rep

    def sessions(self, limit: int = 20) -> list[dict]:
        """As gravações já feitas (as mais recentes primeiro), com as conclusões de cada uma."""
        out = []
        if not self.root.is_dir():
            return out
        for d in sorted((p for p in self.root.iterdir() if p.is_dir()), reverse=True)[:limit]:
            f = d / "relatorio.json"
            try:
                rep = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            z = d.parent / f"diagnostico-{d.name}.zip"
            out.append({"id": d.name, "title": rep.get("info", {}).get("title") or d.name,
                        "seconds": rep.get("seconds"), "findings": rep.get("findings", []),
                        "zip": str(z) if z.exists() else None, "info": rep.get("info", {})})
        return out

    def report(self, sid: str) -> dict:
        if not re.fullmatch(r"\d{8}-\d{6}(-\d+)?", sid or ""):
            raise ValueError("gravação desconhecida")
        d = self.root / sid
        try:
            rep = json.loads((d / "relatorio.json").read_text(encoding="utf-8"))
            text = (d / "relatorio.txt").read_text(encoding="utf-8")
        except OSError:
            raise ValueError("gravação desconhecida") from None
        return {**rep, "id": sid, "text": text}

    def zip_bytes(self, sid: str) -> bytes:
        if not re.fullmatch(r"\d{8}-\d{6}(-\d+)?", sid or ""):
            raise ValueError("gravação desconhecida")
        p = self.root / f"diagnostico-{sid}.zip"
        if not p.exists():
            raise ValueError("gravação desconhecida")
        return p.read_bytes()
