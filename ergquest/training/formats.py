"""Importar e exportar treinos de ciclismo: .zwo (Zwift e afins), .mrc (% da FTP), .erg (watts).

O XML que vem de fora é lido com cuidado: ficheiros com DTD/entidades são
recusados (evita a "bomba" de entidades).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .blocks import Block, Context, Workout

MAX_BYTES = 5 * 1024 * 1024
FREERIDE_PCT = 50.0


class FormatError(ValueError):
    pass


def _safe_xml(text: str) -> ET.Element:
    raw = text.encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise FormatError("ficheiro grande de mais")
    flat = raw.lower().replace(b"\x00", b"")
    if b"<!doctype" in flat or b"<!entity" in flat:
        raise FormatError("ficheiro XML com DTD/entidades: recusado por segurança")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise FormatError(f".zwo inválido: {e}") from e


def _num(el: ET.Element, *names: str) -> float | None:
    for n in names:
        if n in el.attrib:
            try:
                return float(el.attrib[n])
            except ValueError:
                return None
    return None


def parse_zwo(text: str, fallback_name: str = "Treino importado") -> Workout:
    """As potências do .zwo vêm em fração da FTP (0,85 = 85 %)."""
    root = _safe_xml(text)
    name = (root.findtext("name") or fallback_name).strip()
    desc = (root.findtext("description") or "").strip()
    body = root.find("workout")
    if body is None:
        raise FormatError("o .zwo não tem secção <workout>")
    items: list = []
    els = list(body)
    for i, el in enumerate(els):
        dur = _num(el, "Duration") or 0.0
        cad = _num(el, "Cadence")
        cue = next((t.attrib.get("message", "") for t in el.findall("textevent")), "")
        if el.tag == "IntervalsT":
            from .blocks import Repeat
            on_p = (_num(el, "OnPower", "PowerOnHigh") or 1.0) * 100
            off_p = (_num(el, "OffPower", "PowerOffHigh") or 0.5) * 100
            items.append(Repeat(int(_num(el, "Repeat") or 1), [
                Block("active", dur=_num(el, "OnDuration") or 60, lo=on_p, cadence=cad),
                Block("rest", dur=_num(el, "OffDuration") or 60, lo=off_p, cadence=_num(el, "CadenceResting"))]))
            continue
        if el.tag in ("FreeRide", "MaxEffort"):
            items.append(Block("active", dur=dur or 60, lo=None, cadence=cad, cue=cue))
            continue
        lo = _num(el, "PowerLow", "Power")
        hi = _num(el, "PowerHigh", "Power")
        if lo is None and hi is None:
            continue
        lo = (lo if lo is not None else hi) * 100
        hi = (hi if hi is not None else lo / 100) * 100
        kind = "warmup" if el.tag == "Warmup" else "cooldown" if el.tag == "Cooldown" else (
            "rest" if (lo + hi) / 2 < 56 else "active")
        items.append(Block(kind, dur=dur or 60, lo=lo, hi=hi if abs(hi - lo) > 0.5 else None, cadence=cad, cue=cue))
    if not items:
        raise FormatError("o .zwo não tem blocos utilizáveis")
    w = Workout(name, "bike", "erg", items, desc)
    w.validate()
    return w


_HEADER = re.compile(r"^\s*([A-Z ]+)\s*=\s*(.*?)\s*$")


def parse_course(text: str, watts_file: bool, ctx: Context, fallback_name: str = "Treino importado") -> Workout:
    """.mrc (% da FTP) e .erg (watts): pares (minutos, valor); cada par seguido é um bloco."""
    name, desc, in_data, rows = fallback_name, "", False, []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        up = s.upper()
        if up.startswith("[COURSE DATA]"):
            in_data = True
            continue
        if up.startswith("[END COURSE DATA]"):
            in_data = False
            continue
        if not in_data:
            m = _HEADER.match(s)
            if m:
                key, value = m.group(1).strip(), m.group(2)
                if key == "DESCRIPTION":
                    desc = value
                elif key == "FILE NAME" and value:
                    name = value
                elif key == "MINUTES WATTS" or (key == "UNITS" and "WATT" in value.upper()):
                    watts_file = True
            elif "MINUTES WATTS" in up:
                watts_file = True
            continue
        parts = re.split(r"[\s,]+", s)
        try:
            rows.append((float(parts[0]), float(parts[1])))
        except (ValueError, IndexError):
            continue
    if len(rows) < 2:
        raise FormatError("o ficheiro não tem dados de curso utilizáveis")
    to_pct = (lambda v: ctx.pct_from_watts(v)) if watts_file else (lambda v: v)
    items = []
    for (t0, v0), (t1, v1) in zip(rows, rows[1:]):
        dur = round((t1 - t0) * 60)
        if dur <= 0:
            continue
        lo, hi = to_pct(v0), to_pct(v1)
        items.append(Block("rest" if (lo + hi) / 2 < 56 else "active", dur=dur, lo=round(lo, 1),
                           hi=round(hi, 1) if abs(hi - lo) > 0.5 else None))
    if not items:
        raise FormatError("o ficheiro não produziu blocos")
    w = Workout(name, "bike", "erg", items, desc)
    w.validate()
    return w


def import_text(filename: str, text: str, ctx: Context) -> Workout:
    ext = filename.lower().rsplit(".", 1)[-1]
    stem = filename.rsplit(".", 1)[0]
    if ext == "zwo":
        return parse_zwo(text, stem)
    if ext in ("mrc", "erg"):
        return parse_course(text, ext == "erg", ctx, stem)
    raise FormatError(f"formato não suportado: .{ext} (usa .zwo, .mrc ou .erg)")


# ---------------------------------------------------------------- exportar
def to_zwo(w: Workout) -> str:
    root = ET.Element("workout_file")
    ET.SubElement(root, "author").text = "ErgQuest"
    ET.SubElement(root, "name").text = w.name
    ET.SubElement(root, "description").text = w.description
    ET.SubElement(root, "sportType").text = "bike"
    body = ET.SubElement(root, "workout")
    blocks = w.flat()
    for i, b in enumerate(blocks):
        dur = str(int(round(b.dur)))
        if b.lo is None:
            el = ET.SubElement(body, "FreeRide", Duration=dur)
        elif b.ramp:
            tag = "Warmup" if b.kind == "warmup" else "Cooldown" if b.kind == "cooldown" else "Ramp"
            el = ET.SubElement(body, tag, Duration=dur, PowerLow=f"{b.lo / 100:.3f}", PowerHigh=f"{b.end / 100:.3f}")
        else:
            el = ET.SubElement(body, "SteadyState", Duration=dur, Power=f"{b.lo / 100:.3f}")
        if b.cadence:
            el.set("Cadence", str(int(b.cadence)))
        if b.cue:
            ET.SubElement(el, "textevent", timeoffset="0", message=b.cue)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def to_course(w: Workout, ctx: Context, watts: bool) -> str:
    unit = "WATTS" if watts else "PERCENT"
    lines = ["[COURSE HEADER]", "VERSION = 2", "UNITS = ENGLISH", f"DESCRIPTION = {w.description or w.name}",
             f"FILE NAME = {w.name}"]
    if watts:
        lines.append(f"FTP = {int(ctx.ftp_w)}")
    lines += [f"MINUTES {unit}", "[END COURSE HEADER]", "[COURSE DATA]"]
    t = 0.0
    for b in w.flat():
        lo = b.lo if b.lo is not None else FREERIDE_PCT
        hi = b.end if b.lo is not None else FREERIDE_PCT
        a, z = (ctx.watts(lo), ctx.watts(hi)) if watts else (lo, hi)
        end = t + b.dur / 60
        lines.append(f"{t:.2f}\t{a:.0f}" if watts else f"{t:.2f}\t{a:.1f}")
        lines.append(f"{end:.2f}\t{z:.0f}" if watts else f"{end:.2f}\t{z:.1f}")
        t = end
    lines.append("[END COURSE DATA]")
    return "\r\n".join(lines) + "\r\n"


def export(w: Workout, fmt: str, ctx: Context) -> str:
    if w.sport != "bike":
        raise FormatError(".zwo/.mrc/.erg são formatos de ciclismo; os outros treinos exportam-se em JSON")
    if any(b.dur_type == "distance" for b in w.flat()):
        raise FormatError("estes formatos só têm blocos por tempo")
    if fmt == "zwo":
        return to_zwo(w)
    if fmt in ("mrc", "erg"):
        return to_course(w, ctx, fmt == "erg")
    raise FormatError(f"formato desconhecido: {fmt}")
