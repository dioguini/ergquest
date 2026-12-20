"""Datas especiais: feriados nacionais, as festas do fim do ano e dias-surpresa, com XP a dobrar
ou a triplicar e gorjetas a dobrar.

| Tipo | Quando | XP | Gorjetas |
| :-- | :-- | :-- | :-- |
| Festas | 24/12 (Consoada), 25/12 (Natal), 31/12 (Passagem de Ano), 1/1 (Ano Novo) | ×3 | ×2 |
| Feriado nacional | os do país da cidade (Portugal, Reino Unido, Estados Unidos) | ×2 | ×2 |
| Data especial | Carnaval, Dia dos Namorados, Dia Mundial da Bicicleta, Santo António, Halloween, São Martinho… | ×2 | ×2 |
| Dia-surpresa | uns 15 dias por ano, sorteados pela data (os mesmos para todos) | ×2 | ×2 |

Em cada um destes dias há também um **desafio do dia** (uma missão a mais nas 🏅 Conquistas).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta

CITY_COUNTRY = {"lisboa": "PT", "london": "GB", "nyc": "US"}
SURPRISE_P = 1 / 25             # ~15 dias-surpresa por ano


@dataclass(frozen=True)
class Event:
    id: str
    name: str
    icon: str
    kind: str                   # "festa" | "feriado" | "especial" | "surpresa"
    xp_mult: int
    tip_mult: int
    day: date

    def view(self) -> dict:
        return {"id": self.id, "name": self.name, "icon": self.icon, "kind": self.kind, "xp_mult": self.xp_mult,
                "tip_mult": self.tip_mult, "date": self.day.isoformat(),
                "label": f"{self.icon} {self.name}: XP ×{self.xp_mult} · gorjetas ×{self.tip_mult}"}


def easter(year: int) -> date:
    """Domingo de Páscoa (calendário gregoriano, algoritmo anónimo de Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    return date(year, month, (h + l - 7 * m + 114) % 31 + 1)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """O n-ésimo `weekday` (0 = segunda) do mês; n = -1: o último."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def holidays(country: str, year: int) -> dict[date, str]:
    """Os feriados nacionais de um país num ano."""
    e = easter(year)
    if country == "PT":
        return {date(year, 1, 1): "Ano Novo", e - timedelta(days=2): "Sexta-feira Santa", e: "Páscoa",
                date(year, 4, 25): "Dia da Liberdade", date(year, 5, 1): "Dia do Trabalhador",
                e + timedelta(days=60): "Corpo de Deus", date(year, 6, 10): "Dia de Portugal",
                date(year, 8, 15): "Assunção de Nossa Senhora", date(year, 10, 5): "Implantação da República",
                date(year, 11, 1): "Dia de Todos-os-Santos", date(year, 12, 1): "Restauração da Independência",
                date(year, 12, 8): "Imaculada Conceição", date(year, 12, 25): "Natal"}
    if country == "GB":                    # Inglaterra e País de Gales
        return {date(year, 1, 1): "New Year's Day", e - timedelta(days=2): "Good Friday",
                e + timedelta(days=1): "Easter Monday", _nth_weekday(year, 5, 0, 1): "Early May bank holiday",
                _nth_weekday(year, 5, 0, -1): "Spring bank holiday", _nth_weekday(year, 8, 0, -1): "Summer bank holiday",
                date(year, 12, 25): "Christmas Day", date(year, 12, 26): "Boxing Day"}
    if country == "US":
        return {date(year, 1, 1): "New Year's Day", _nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
                _nth_weekday(year, 2, 0, 3): "Presidents' Day", _nth_weekday(year, 5, 0, -1): "Memorial Day",
                date(year, 6, 19): "Juneteenth", date(year, 7, 4): "Independence Day",
                _nth_weekday(year, 9, 0, 1): "Labor Day", _nth_weekday(year, 10, 0, 2): "Columbus Day",
                date(year, 11, 11): "Veterans Day", _nth_weekday(year, 11, 3, 4): "Thanksgiving",
                date(year, 12, 25): "Christmas Day"}
    return {}


FESTAS = {(12, 24): ("consoada", "Consoada", "🎄"), (12, 25): ("natal", "Natal", "🎅"),
          (12, 31): ("passagem", "Passagem de Ano", "🎆"), (1, 1): ("ano-novo", "Ano Novo", "🥂")}
HOLIDAY_ICON = {"Páscoa": "🐣", "Sexta-feira Santa": "✝", "Dia da Liberdade": "🌹", "Dia do Trabalhador": "🛠",
                "Dia de Portugal": "🇵🇹", "Implantação da República": "🏛", "Dia de Todos-os-Santos": "🕯",
                "Thanksgiving": "🦃", "Independence Day": "🎇"}


def specials(country: str, year: int) -> dict[date, tuple[str, str, str]]:
    """Datas especiais que não são feriado: (id, nome, ícone)."""
    e = easter(year)
    out = {date(year, 2, 14): ("namorados", "Dia dos Namorados", "💘"),
           e - timedelta(days=47): ("carnaval", "Carnaval", "🎭"),
           date(year, 6, 3): ("bicicleta", "Dia Mundial da Bicicleta", "🚲"),
           date(year, 10, 31): ("halloween", "Halloween", "🎃")}
    if country == "PT":
        out[date(year, 6, 13)] = ("santo-antonio", "Santo António (Lisboa)", "🎉")
        out[date(year, 11, 11)] = ("sao-martinho", "São Martinho", "🌰")
        out[date(year, 1, 6)] = ("reis", "Dia de Reis", "👑")
    if country == "GB":
        out[date(year, 11, 5)] = ("bonfire", "Bonfire Night", "🎆")
    if country == "US":
        out[date(year, 3, 17)] = ("st-patrick", "St. Patrick's Day", "☘")
    return out


def _surprise(d: date) -> bool:
    h = hashlib.sha256(f"ergquest-surpresa:{d.isoformat()}".encode()).digest()
    return int.from_bytes(h[:4], "big") / 2 ** 32 < SURPRISE_P


def event_on(d: date, country: str = "PT") -> Event | None:
    """O evento de um dia (o mais forte, se houver mais do que um), ou None."""
    if (d.month, d.day) in FESTAS:
        eid, name, icon = FESTAS[(d.month, d.day)]
        return Event(eid, name, icon, "festa", 3, 2, d)
    hol = holidays(country, d.year).get(d)
    if hol:
        return Event("feriado-" + hol.lower().replace(" ", "-"), hol, HOLIDAY_ICON.get(hol, "🎌"), "feriado", 2, 2, d)
    sp = specials(country, d.year).get(d)
    if sp:
        return Event(sp[0], sp[1], sp[2], "especial", 2, 2, d)
    if _surprise(d):
        return Event("surpresa", "Dia-surpresa", "⚡", "surpresa", 2, 2, d)
    return None


def upcoming(d: date, country: str = "PT", n: int = 6, days: int = 120) -> list[Event]:
    """As próximas datas especiais (a de hoje incluída), as surpresas só quando chegam."""
    out = []
    for k in range(days):
        day = d + timedelta(days=k)
        e = event_on(day, country)
        if e is not None and (e.kind != "surpresa" or k == 0):
            out.append(e)
            if len(out) == n:
                break
    return out
