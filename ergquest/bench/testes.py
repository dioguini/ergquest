"""A lista dos testes com os aparelhos reais: o que testar, por que ordem e o que deve acontecer.

Cada passo diz como se faz e o que se espera. Os que se podem verificar pelos dados ficam
marcados sozinhos a partir do relatório do diagnóstico (`diagnostic.analyse`); os que só o
atleta sente (o rolo ficou mais duro? os watts batem com o ecrã da Domyos?) pedem que os
confirmes, com uma nota se quiseres. Fica em `~/ErgQuest/testes.json`.
"""
from __future__ import annotations

import json
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Step:
    id: str
    group: str
    title: str
    how: str
    expect: str
    auto: bool = False          # verifica-se pelos dados do diagnóstico
    confirm: bool = False       # o atleta tem de confirmar (o que se sente ou se vê no aparelho)


GROUPS = {"rolo": "Rolo (KICKR Core)", "fc": "Banda cardíaca (Polar H10)", "remo": "Remo (Domyos 500B)",
          "corrida": "Passadeira", "comando": "Comandos (Zwift Click / Play / Ride)", "geral": "Geral"}

STEPS: tuple[Step, ...] = (
    Step("rolo-ligar", "rolo", "Ligar o rolo",
         "Liga o diagnóstico nas opções (Aparelhos), escolhe Ciclismo com aparelhos e liga o rolo por Bluetooth "
         "ou ANT+. Pedala 2 minutos.", "Watts e cadência no ecrã, sem falhas de mais de 2 s.", auto=True),
    Step("rolo-declive", "rolo", "Declive: o rolo fica mais duro a subir",
         "Volta livre de 10 minutos com subidas (da Baixa ao Castelo, por exemplo), sem treino.",
         "O rolo recebe o declive (vários pedidos, pelo menos 3 % de diferença) e sentes a subida.",
         auto=True, confirm=True),
    Step("rolo-mudancas", "rolo", "Mudanças virtuais",
         "Na mesma volta carrega em + e − (ou nos botões do comando).", "Cada toque muda a dureza do rolo.",
         confirm=True),
    Step("rolo-erg", "rolo", "ERG: o rolo segura os watts",
         "Começa um treino com ERG ligado (por exemplo «Sweet spot»), 20 minutos.",
         "O rolo chega a cada alvo novo em menos de 10 s e fica perto dele.", auto=True),
    Step("rolo-entrega", "rolo", "Uma entrega com o rolo",
         "Volta livre com o telemóvel: aceita um pedido, recolhe e entrega.",
         "A entrega fica feita e a volta grava o .fit.", auto=True),
    Step("fc-ligar", "fc", "Ligar a banda",
         "Põe a banda (molhada) e liga-a com qualquer um dos desportos.", "FC no ecrã.", auto=True),
    Step("fc-rr", "fc", "Intervalos RR", "Na mesma volta.", "A banda manda os intervalos RR (para a variabilidade).",
         auto=True),
    Step("fc-estavel", "fc", "10 minutos sem falhas", "Uma volta de pelo menos 10 minutos com a banda.",
         "Nenhuma falha de mais de 2 s.", auto=True),
    Step("remo-ligar", "remo", "Ligar a Domyos",
         "Liga o diagnóstico, escolhe Remo com aparelhos e liga a Domyos por Bluetooth. Rema 2 minutos.",
         "Ritmo, remadas por minuto e watts no ecrã.", auto=True),
    Step("remo-remadas", "remo", "As remadas contam",
         "Na mesma remada.", "O número de remadas sobe e a distância avança.", auto=True),
    Step("remo-niveis", "remo", "Os níveis mudam por Bluetooth",
         "Durante a remada, muda de nível com + e − (pelo menos 3 níveis diferentes, 1 minuto em cada, "
         "sempre ao mesmo ritmo).", "A resistência muda de facto e os watts sobem com o nível.",
         auto=True, confirm=True),
    Step("remo-watts", "remo", "Os watts batem com o ecrã da Domyos",
         "Compara os watts do jogo com os do ecrã da Domyos em 2 ou 3 níveis.",
         "Diferença pequena (escreve na nota os valores dos dois).", confirm=True),
    Step("remo-erg", "remo", "Treino de remo com níveis automáticos",
         "Começa um treino de remo com ERG ligado: o jogo muda o nível para chegar aos watts.",
         "O nível muda sozinho e os watts ficam perto do alvo.", auto=True, confirm=True),
    Step("corrida-manual", "corrida", "Passadeira manual",
         "Corrida com a passadeira manual: carrega em + e − para acertar a velocidade do jogo com a da passadeira.",
         "O jogo anda à mesma velocidade que tu.", confirm=True),
    Step("corrida-incl", "corrida", "Inclinação sugerida",
         "Numa subida, o jogo sugere a inclinação; põe-na na passadeira e acerta com [ e ].",
         "A sugestão faz sentido com a rua.", confirm=True),
    Step("comando-botoes", "comando", "Os botões do comando",
         "Liga o comando e carrega em cada botão durante uma volta.",
         "Cada botão faz o que está nas opções (Comando).", confirm=True),
    Step("geral-fit", "geral", "O .fit abre noutra plataforma",
         "Importa à mão um .fit de uma volta (Atividades → .fit) no Garmin Connect, Strava ou intervals.icu.",
         "Abre com o percurso, os watts, a cadência e a FC.", confirm=True),
)
STEP = {s.id: s for s in STEPS}


def _dev(rep: dict, kind: str) -> list[tuple[str, dict]]:
    return [(n, d) for n, d in rep.get("devices", {}).items() if kind in d.get("kinds", [])]


def check(step_id: str, rep: dict) -> tuple[str, str] | None:
    """O que um relatório diz deste passo: («ok» | «falhou», o porquê) ou None (não testado)."""
    info = rep.get("info", {})
    if step_id == "rolo-ligar":
        for n, d in _dev(rep, "trainer"):
            if d["notifications"] >= 20 and "power_w" in d:
                return ("ok" if not d["gaps"] else "falhou",
                        f"{n}: {d['rate_hz']}/s, {d['gaps']} falha(s), {d['power_w']['avg']:.0f} W de média")
        return None
    if step_id == "rolo-declive":
        g = rep.get("grade") or {}
        if g.get("commands", 0) >= 10:
            spread = g["max"] - g["min"]
            return ("ok" if spread >= 3 else "falhou",
                    f"{g['commands']} pedidos de declive, de {g['min']:+.1f} % a {g['max']:+.1f} %")
        return None
    if step_id == "rolo-erg":
        e = rep.get("erg") or {}
        steps = e.get("steps") or []
        if len(steps) >= 3:
            good = e["median_settle_s"] is not None and e["median_settle_s"] <= 10 and e["not_reached"] * 3 <= len(steps)
            return ("ok" if good else "falhou",
                    f"{len(steps)} alvos · chega em {e['median_settle_s']} s (mediana) · {e['not_reached']} sem chegar")
        return None
    if step_id == "rolo-entrega":
        if info.get("sport") == "bike" and info.get("deliveries"):
            return ("ok" if info.get("fit") else "falhou",
                    f"{info['deliveries']} entrega(s) · .fit {'gravado' if info.get('fit') else 'não gravado'}")
        return None
    if step_id in ("fc-ligar", "fc-rr", "fc-estavel"):
        for n, d in _dev(rep, "heart_rate") or [(n, d) for n, d in rep.get("devices", {}).items() if "hr_bpm" in d]:
            if d.get("readings", 0) < 30:
                continue
            if step_id == "fc-ligar":
                return "ok", f"{n}: {d['hr_bpm']['avg']:.0f} bpm de média"
            if step_id == "fc-rr":
                return ("ok" if d.get("rr") else "falhou"), f"{n}: {'com' if d.get('rr') else 'sem'} intervalos RR"
            if d["seconds"] >= 600:
                return ("ok" if not d["gaps"] else "falhou"), f"{n}: {d['seconds'] / 60:.0f} min, {d['gaps']} falha(s)"
        return None
    if step_id in ("remo-ligar", "remo-remadas"):
        for n, d in _dev(rep, "rower"):
            if d["notifications"] < 20:
                continue
            if step_id == "remo-ligar":
                return ("ok" if "power_w" in d else "falhou"), f"{n}: {d['rate_hz']}/s · " + (
                    f"{d['power_w']['avg']:.0f} W de média" if "power_w" in d else "sem watts")
            if "strokes" in d:
                return ("ok" if d["strokes"] >= 20 else "falhou"), f"{n}: {d['strokes']} remadas contadas"
        return None
    if step_id in ("remo-niveis", "remo-erg"):
        lv = [l for l in rep.get("levels") or [] if l.get("avg_w") is not None]
        if step_id == "remo-erg":
            if not info.get("training_erg") or info.get("sport") != "row":
                return None
            return ("ok" if len(lv) >= 2 else "falhou"), f"o treino mudou para {len(lv)} nível(is) com remadas"
        if len(lv) >= 3:
            ws = [l["avg_w"] for l in lv]
            return ("ok" if ws == sorted(ws) else "falhou"), " · ".join(f"nível {l['level']}: {l['avg_w']} W" for l in lv)
        return None
    return None


class Checklist:
    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def update_from(self, rep: dict, session: str = "") -> list[str]:
        """Marca os passos que o relatório verifica. Devolve os títulos que passaram agora."""
        passed = []
        for s in STEPS:
            if not s.auto:
                continue
            got = check(s.id, rep)
            if got is None:
                continue
            state, why = got
            cur = self.data.setdefault(s.id, {})
            old = (cur.get("auto") or {}).get("state")
            if old == "ok" and state != "ok":
                cur.setdefault("history", []).append({"state": state, "why": why, "session": session})
                del cur["history"][:-5]
                continue
            cur["auto"] = {"state": state, "why": why, "session": session, "at": round(time.time())}
            if state == "ok" and old != "ok":
                passed.append(s.title)
        self.save()
        return passed

    def tick(self, step_id: str, done: bool, note: str | None = None) -> None:
        if step_id not in STEP:
            raise ValueError("passo desconhecido")
        cur = self.data.setdefault(step_id, {})
        cur["ticked"] = bool(done)
        if note is not None:
            cur["note"] = str(note)[:500]
        self.save()

    def reset(self) -> None:
        self.data = {}
        self.save()

    def state_of(self, s: Step) -> str:
        """feito (confirmado à mão, ou verificado pelos dados quando não é preciso confirmar), confirmar
        (os dados dizem que sim, falta o que sentiste), falhou ou por fazer."""
        cur = self.data.get(s.id, {})
        auto = (cur.get("auto") or {}).get("state")
        if cur.get("ticked"):
            return "feito"
        if auto == "ok":
            return "confirmar" if s.confirm else "feito"
        return "falhou" if auto == "falhou" else "por_fazer"

    def view(self) -> dict:
        groups = []
        done = 0
        for g, name in GROUPS.items():
            items = []
            for s in STEPS:
                if s.group != g:
                    continue
                cur = self.data.get(s.id, {})
                st = self.state_of(s)
                done += st == "feito"
                items.append({"id": s.id, "title": s.title, "how": s.how, "expect": s.expect, "auto": s.auto,
                              "confirm": s.confirm, "state": st, "ticked": bool(cur.get("ticked")),
                              "note": cur.get("note", ""), "evidence": (cur.get("auto") or {}).get("why")})
            groups.append({"id": g, "name": name, "items": items})
        return {"groups": groups, "done": done, "total": len(STEPS)}

    def text(self) -> str:
        mark = {"feito": "✔", "falhou": "✘", "confirmar": "?", "por_fazer": "·"}
        v = self.view()
        lines = [f"ErgQuest — testes com os aparelhos ({v['done']} de {v['total']} feitos)", ""]
        for g in v["groups"]:
            lines.append(g["name"])
            for i in g["items"]:
                extra = f" — {i['evidence']}" if i["evidence"] else ""
                note = f"\n      nota: {i['note']}" if i["note"] else ""
                lines.append(f"  {mark[i['state']]} {i['title']}{extra}{note}")
            lines.append("")
        return "\n".join(lines)

    def bundle(self, diag_root: Path, limit: int = 10) -> bytes:
        """Um .zip com tudo para enviar: a lista (testes.txt) e as últimas gravações do diagnóstico."""
        import io
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("testes.txt", self.text())
            zips = sorted(Path(diag_root).glob("diagnostico-*.zip"), reverse=True)[:limit] if Path(diag_root).is_dir() else []
            for p in zips:
                z.write(p, f"gravacoes/{p.name}")
        return buf.getvalue()
