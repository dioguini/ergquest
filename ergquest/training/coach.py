"""O treinador: um plano semanal periodizado que se ajusta à carga que o jogo gerou.

O atleta diz os dias e os minutos que tem, as modalidades, quantas sessões de
ginásio quer e (se quiser) uma prova com data. O treinador faz o resto:

* **Fases** — base, construção, pico, afinação e semana da prova (contadas para
  trás a partir da prova), com uma semana leve a cada quatro. Sem prova:
  8 semanas de base e depois construção, sempre com o 3 + 1.
* **Meta da semana** — o TSS que faz subir a forma (CTL) uns pontos por semana,
  limitado ao tempo que o atleta tem.
* **Os dias** — a sessão longa no dia com mais tempo, as sessões-chave
  (sweet spot, limiar, VO2) afastadas entre si e da longa, recuperação a seguir
  ao que é duro, o resto em resistência (ou «jogo livre»: entregas em Z2).
* **O ajuste diário** — com o que foi feito de verdade: a forma (TSB) em
  sobrecarga ou um fim de semana a jogar acima do plano tornam o dia mais leve
  (e a sessão-chave passa para outro dia, se houver onde); se a semana já vai
  acima da meta, encurta-se o que falta. O que ficou por fazer não se recupera.

Os treinos vêm da biblioteca do atleta quando há um da categoria e com a
duração certa; senão, o treinador gera um (e grava-o na biblioteca só quando o
atleta o vai fazer).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from ..shared import load as load_mod
from .blocks import SPORTS, Block, Repeat, Workout, estimate

WEEKDAYS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
WEEKDAYS_SHORT = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
SPORT_NAMES = {"bike": "Ciclismo", "run": "Corrida", "row": "Remo"}
PLAN_PREFIX = "plano-"                        # os treinos gerados que se gravam na biblioteca

PHASES = {
    "base": "Base", "construcao": "Construção", "pico": "Pico", "afinacao": "Afinação",
    "prova": "Semana da prova", "leve": "Semana leve",
}
PHASE_TEXT = {
    "base": "muito tempo em Z2 e uma sessão de sweet spot: constrói o motor",
    "construcao": "limiar e VO2 duas vezes por semana, a longa ao fim de semana",
    "pico": "o mais específico e o mais duro do plano",
    "afinacao": "menos volume, a mesma intensidade: chegar fresco",
    "prova": "abrir as pernas e descansar para o dia",
    "leve": "assimilar: a forma sobe quando se descansa",
}
# CTL a ganhar por semana (pontos) ou fração do CTL para semanas leves/afinação
RAMP = {"base": 3.0, "construcao": 4.0, "pico": 2.0}
EASY_FRACTION = {"leve": 0.65, "afinacao": 0.6, "prova": 0.45}
K_WEEK = 1.0 - (1.0 - load_mod.K_CTL) ** 7    # quanto do «dia médio» passa para o CTL numa semana

KEYS = {"base": ["sweetspot"], "construcao": ["limiar", "vo2"], "pico": ["vo2", "limiar"],
        "afinacao": ["limiar"], "prova": ["abertura"], "leve": []}

CATEGORIES = {     # nome, IF aproximado (para minutos ↔ TSS), duro?
    "recuperacao": ("Recuperação", 0.55, False),
    "resistencia": ("Resistência", 0.68, False),
    "livre": ("Jogo livre em Z2", 0.68, False),
    "longa": ("Longa", 0.70, True),
    "tempo": ("Tempo", 0.80, True),
    "sweetspot": ("Sweet spot", 0.85, True),
    "limiar": ("Limiar", 0.88, True),
    "vo2": ("VO2máx", 0.84, True),
    "abertura": ("Abertura", 0.70, False),
    "prova": ("Prova", 0.90, True),
}
# % do limiar por modalidade (na corrida é % da velocidade de limiar: o fácil é mais alto)
PCT = {
    "bike": {"recuperacao": 52, "resistencia": 68, "tempo": 82, "sweetspot": 90, "limiar": 98, "vo2": 115, "abertura": 110},
    "row": {"recuperacao": 55, "resistencia": 68, "tempo": 82, "sweetspot": 90, "limiar": 98, "vo2": 112, "abertura": 108},
    "run": {"recuperacao": 70, "resistencia": 78, "tempo": 88, "sweetspot": 92, "limiar": 99, "vo2": 106, "abertura": 105},
}
ROW_SPM = {"recuperacao": 18, "resistencia": 20, "tempo": 24, "sweetspot": 25, "limiar": 26, "vo2": 30, "abertura": 30}
MIN_SESSION = 20                              # menos do que isto não vale a pena: é descanso
DEFAULT_DAYS = {0: 0, 1: 60, 2: 45, 3: 60, 4: 0, 5: 120, 6: 90}


# ================================================================ definições
@dataclass
class Settings:
    sport: str = "bike"                        # a modalidade principal (as chaves e a longa)
    sports: list = field(default_factory=lambda: ["bike"])
    days: dict = field(default_factory=lambda: dict(DEFAULT_DAYS))     # 0 = segunda → minutos
    gym_per_week: int = 2
    free_play: bool = True                     # os dias de resistência podem ser jogo livre no mundo
    goal_name: str = ""
    goal_date: str = ""                        # AAAA-MM-DD (vazio: sem prova)
    start_ctl: float = 30.0                    # a forma de partida, enquanto o histórico tem menos de 6 semanas
    started: str = ""                          # o dia em que o plano começou (conta as semanas sem prova)

    def validate(self) -> None:
        if self.sport not in SPORTS:
            raise ValueError("modalidade principal desconhecida")
        self.sports = [s for s in SPORTS if s in set(self.sports) | {self.sport}]
        try:
            days = {int(k): int(round(float(v or 0))) for k, v in self.days.items()}
        except (TypeError, ValueError):
            raise ValueError("os minutos de cada dia são números")
        if set(days) - set(range(7)):
            raise ValueError("dia da semana inválido")
        if any(not 0 <= v <= 360 for v in days.values()):
            raise ValueError("entre 0 e 360 minutos por dia")
        self.days = {d: days.get(d, 0) for d in range(7)}
        if not any(v >= MIN_SESSION for v in self.days.values()):
            raise ValueError(f"precisas de pelo menos um dia com {MIN_SESSION} minutos ou mais")
        if not 0 <= int(self.gym_per_week) <= 4:
            raise ValueError("entre 0 e 4 sessões de ginásio por semana")
        self.gym_per_week = int(self.gym_per_week)
        try:
            self.start_ctl = float(self.start_ctl)
        except (TypeError, ValueError):
            raise ValueError("a forma de partida é um número")
        if not 0 <= self.start_ctl <= 150:
            raise ValueError("forma de partida (CTL) entre 0 e 150")
        self.goal_name = str(self.goal_name or "").strip()[:60]
        if self.goal_date:
            try:
                date.fromisoformat(self.goal_date)
            except ValueError:
                raise ValueError("data da prova inválida (AAAA-MM-DD)")
        if self.started:
            date.fromisoformat(self.started)

    def goal(self) -> date | None:
        return date.fromisoformat(self.goal_date) if self.goal_date else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["days"] = {str(k): v for k, v in self.days.items()}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        s = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})
        s.validate()
        return s


def load_settings(path: Path) -> Settings | None:
    if not path.exists():
        return None
    try:
        return Settings.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def save_settings(s: Settings, path: Path, today: date | None = None) -> Settings:
    if not s.started:
        s.started = (today or date.today()).isoformat()
    s.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(s.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    return s


# ================================================================ fases e metas
def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def phase_of(s: Settings, monday: date) -> tuple[str, int | None]:
    """(fase, semanas até à prova). A semana leve conta como fase própria."""
    goal = s.goal()
    if goal is not None and goal >= monday:
        w = (monday_of(goal) - monday).days // 7
        if w == 0:
            return "prova", 0
        if w == 1:
            return "afinacao", 1
        if w <= 3:
            return "pico", w
        if (w - 4) % 4 == 0:
            return "leve", w
        return ("construcao" if w <= 11 else "base"), w
    start = monday_of(date.fromisoformat(s.started)) if s.started else monday
    i = max(0, (monday - start).days // 7)
    if i % 4 == 3:
        return "leve", None
    return ("base" if i < 8 else "construcao"), None


def week_target(phase: str, ctl: float, available_min: float) -> float:
    """O TSS da semana: o que faz o CTL subir RAMP pontos (ou descer, nas semanas leves)."""
    if phase in EASY_FRACTION:
        tgt = 7 * max(ctl, 15.0) * EASY_FRACTION[phase]
    else:
        tgt = 7 * (ctl + RAMP[phase] / K_WEEK)
    cap = available_min / 60 * 0.75 ** 2 * 100            # tudo o que há, a IF 0,75
    return float(int(max(40.0, min(tgt, cap))))


def tss_of(cat: str, minutes: float) -> float:
    return minutes / 60 * CATEGORIES[cat][1] ** 2 * 100


def minutes_for(cat: str, tss: float) -> float:
    return tss / (CATEGORIES[cat][1] ** 2 * 100) * 60


# ================================================================ a semana
@dataclass
class Day:
    date: date
    available: int
    cat: str | None = None          # None = descanso
    sport: str = "bike"
    minutes: int = 0
    gym: bool = False
    note: str = ""

    @property
    def tss(self) -> float:
        return round(tss_of(self.cat, self.minutes), 0) if self.cat else 0.0

    @property
    def hard(self) -> bool:
        return bool(self.cat) and CATEGORIES[self.cat][2]


def plan_week(s: Settings, monday: date, ctl: float) -> dict:
    """O plano de uma semana (sem ajustes): fase, meta e os sete dias."""
    phase, weeks_to_goal = phase_of(s, monday)
    days = [Day(monday + timedelta(days=i), int(s.days.get(i, 0)), sport=s.sport) for i in range(7)]
    avail = [d for d in days if d.available >= MIN_SESSION]
    goal = s.goal()
    race = next((d for d in days if goal and d.date == goal), None) if phase == "prova" else None
    target = week_target(phase, ctl, sum(d.available for d in avail))

    if race is not None:
        race.cat, race.minutes, race.note = "prova", max(race.available, 60), s.goal_name or "a prova"
    # a longa: no dia com mais tempo (ao fim de semana em caso de empate)
    long_day = None
    free = [d for d in avail if d is not race and (race is None or d.date < race.date)]
    if phase not in ("prova",) and len(free) >= 2:
        long_day = max(free, key=lambda d: (d.available, d.date.weekday()))
        long_day.cat = "longa" if phase not in ("afinacao",) else "resistencia"
    # as chaves: afastadas umas das outras e da longa
    keys = list(KEYS[phase])
    n_free = len([d for d in free if d.cat is None])
    keys = keys[:max(0, min(len(keys), n_free - 1 if n_free >= 3 else (1 if n_free >= 1 else 0)))]
    if race is not None:
        keys = keys[:1]
    for cat in keys:
        hard_dates = [d.date for d in days if d.hard]
        cands = [d for d in free if d.cat is None]
        if not cands:
            break
        if race is not None:                         # a abertura: o mais perto possível da prova
            max(cands, key=lambda d: d.date).cat = cat
            continue
        def gap(d):
            return min((abs((d.date - h).days) for h in hard_dates), default=7)
        best = max(cands, key=lambda d: (min(gap(d), 3), min(d.available, 90), -d.date.weekday()))
        best.cat = cat
    # o resto: recuperação a seguir ao que é duro, resistência (ou jogo livre) nos outros
    for d in free:
        if d.cat is not None:
            continue
        prev = days[d.date.weekday() - 1] if d.date.weekday() > 0 else None
        if prev is not None and prev.hard and len(avail) >= 4:
            d.cat = "recuperacao"
        else:
            d.cat = "livre" if s.free_play else "resistencia"
    if race is not None:                                  # depois da prova: descanso ou recuperação
        for d in avail:
            if d.date > race.date and d.cat is None:
                d.cat = "recuperacao"
    _fit_minutes(days, target, phase)
    if sum(d.tss for d in days) < 0.9 * target:          # há tempo e falta carga: a recuperação passa a Z2
        for d in days:
            if d.cat == "recuperacao" and (race is None or d.date < race.date):
                d.cat = "livre" if s.free_play else "resistencia"
        _fit_minutes(days, target, phase)
    # a modalidade: as chaves e a longa na principal; os dias fáceis passam pelas outras
    others = [x for x in s.sports if x != s.sport]
    seq = others + [s.sport] if others else [s.sport]
    k = 0
    for d in days:
        if d.cat in ("resistencia", "livre"):
            if d.minutes > 60:                    # o que é comprido fica na modalidade principal
                continue
            d.sport = seq[k % len(seq)]
            k += 1
    _place_gym(days, s.gym_per_week)
    return {"monday": monday, "phase": phase, "weeks_to_goal": weeks_to_goal, "target": target, "ctl": ctl,
            "days": days}


def _fit_minutes(days: list[Day], target: float, phase: str) -> None:
    """Põe os minutos de cada dia para o TSS somar (perto de) a meta, dentro do tempo de cada dia."""
    base = {"longa": 1.0, "prova": 1.0, "limiar": 75, "vo2": 70, "sweetspot": 75, "tempo": 70,
            "abertura": 45, "recuperacao": 40, "resistencia": 60, "livre": 60}
    for d in days:
        if not d.cat:
            continue
        if d.cat == "prova":
            continue
        want = d.available * base[d.cat] if d.cat == "longa" else base[d.cat]
        if d.cat == "longa" and phase == "leve":
            want *= 0.7
        if phase in ("afinacao", "prova") and d.cat in ("limiar", "vo2", "sweetspot", "tempo"):
            want = 50
        d.minutes = int(min(d.available, want))
    total = sum(d.tss for d in days)
    # ajusta primeiro os dias fáceis, depois a longa, por fim as chaves
    order = [("resistencia", "livre"), ("longa",), ("recuperacao",), ("sweetspot", "limiar", "vo2", "tempo")]
    floors = {"resistencia": 30, "livre": 30, "longa": 60, "recuperacao": 25, "sweetspot": 45, "limiar": 45,
              "vo2": 45, "tempo": 45}
    ceil = {"recuperacao": 50, "sweetspot": 90, "limiar": 90, "vo2": 80, "tempo": 90}
    for group in order:
        sel = [d for d in days if d.cat in group]
        if not sel:
            continue
        gap = target - total
        if abs(gap) < 5:
            break
        for _ in range(40):                      # pequenos passos para repartir pelo grupo
            gap = target - sum(d.tss for d in days)
            if abs(gap) < 5:
                break
            moved = False
            for d in sel:
                step = 5 if gap > 0 else -5
                hi = min(d.available, ceil.get(d.cat, d.available))
                lo = min(floors.get(d.cat, MIN_SESSION), d.available)
                nm = max(lo, min(hi, d.minutes + step))
                if nm != d.minutes:
                    d.minutes = int(nm)
                    moved = True
            if not moved:
                break
        total = sum(d.tss for d in days)
    for d in days:
        if d.cat and d.minutes < MIN_SESSION and d.cat != "prova":
            d.cat, d.minutes = None, 0


def _place_gym(days: list[Day], n: int) -> None:
    """O ginásio nos dias fáceis que não vêm antes de um dia duro; senão nos dias de descanso."""
    def before_hard(d):
        i = d.date.weekday()
        return i < 6 and days[i + 1].hard
    order = ([d for d in days if d.cat in ("recuperacao", "resistencia", "livre") and not before_hard(d)]
             + [d for d in days if d.cat is None and not before_hard(d)]
             + [d for d in days if d.cat is None or d.cat in ("recuperacao", "resistencia", "livre")])
    chosen: list[Day] = []
    for d in order:
        if len(chosen) >= n:
            break
        if d in chosen or d.cat == "prova":
            continue
        if any(abs((d.date - c.date).days) < 2 for c in chosen) and len(order) > n:
            continue
        chosen.append(d)
    for d in chosen:
        d.gym = True


# ================================================================ o ajuste ao que se fez
GAME_KINDS = ("volta", "entregas", "servicos", "recinto", "fit")


def daily_loads(items: list[dict]) -> tuple[dict, dict, dict]:
    """(carga por dia, carga do jogo por dia, sessões de ginásio por dia) das atividades."""
    total, game, gym = {}, {}, {}
    for a in items:
        d = datetime.fromtimestamp(a["start"]).date()
        tss = a.get("tss") if a.get("tss") is not None else a.get("tss_est")
        if a.get("sport") == "gym" or a.get("kind") == "ginasio":
            gym[d] = gym.get(d, 0) + 1
        if tss:
            total[d] = total.get(d, 0.0) + float(tss)
            if a.get("kind") in GAME_KINDS:
                game[d] = game.get(d, 0.0) + float(tss)
    return total, game, gym


class Coach:
    """Junta o plano às atividades e ao perfil do atleta (`athlete` dá os limiares)."""

    def __init__(self, path: Path, library=None):
        self.path = Path(path)
        self.library = library

    def settings(self) -> Settings | None:
        return load_settings(self.path)

    def save(self, d: dict, today: date | None = None) -> Settings:
        old = self.settings()
        d = {**(old.to_dict() if old else {}), **d}
        if old is None or d.get("restart"):
            d["started"] = ""
        d.pop("restart", None)
        return save_settings(Settings.from_dict({**d, "started": d.get("started") or ""}), self.path, today)

    # ------------------------------------------------------------ o plano com ajustes
    def week(self, items: list[dict], today: date | None = None, settings: Settings | None = None,
             monday: date | None = None) -> dict:
        today = today or date.today()
        s = settings or self.settings() or Settings(started=today.isoformat())
        total, game, gym = daily_loads(items)
        rows = {r["date"]: r for r in load_mod.pmc(total, today)} if total else {}

        first = min(total) if total else None

        def ctl_before(d: date) -> float:
            r = rows.get(d - timedelta(days=1))
            ctl = r["ctl"] if r else 0.0
            if first is None or (d - first).days < 42:          # pouco histórico: o CTL ainda não diz a forma
                ctl = max(ctl, s.start_ctl)
            return ctl

        def tsb_on(d: date) -> float:
            r = rows.get(d)
            if r:
                return r["tsb"]
            prev = [x for x in rows if x < d]
            return (rows[max(prev)]["ctl"] - rows[max(prev)]["atl"]) if prev else 0.0

        monday = monday or monday_of(today)
        wk = plan_week(s, monday, ctl_before(monday))
        prev = plan_week(s, monday - timedelta(days=7), ctl_before(monday - timedelta(days=7)))
        planned = {d.date: d.tss for d in prev["days"] + wk["days"]}
        days: list[Day] = wk["days"]
        reasons: dict[date, str] = {}
        originals = {d.date: (d.cat, d.minutes, d.sport) for d in days}
        for d in days:
            if d.date > today:
                break
            reason = self._adjust(d, days, wk, s, total, game, planned, tsb_on(d.date), today)
            if reason:
                reasons[d.date] = reason
        done = sum(total.get(d.date, 0.0) for d in days if d.date <= today)
        out_days = []
        for d in days:
            actual = round(total.get(d.date, 0.0))
            cat0, min0, _ = originals[d.date]
            status = self._status(d, actual, gym.get(d.date, 0), today)
            if s.started and d.date < date.fromisoformat(s.started) and status in ("falhou", "parcial", "descanso"):
                status = "antes"                                     # o plano ainda não existia
            out_days.append({
                "date": d.date.isoformat(), "weekday": WEEKDAYS[d.date.weekday()],
                "short": WEEKDAYS_SHORT[d.date.weekday()], "today": d.date == today,
                "cat": d.cat, "cat_name": CATEGORIES[d.cat][0] if d.cat else "Descanso",
                "sport": d.sport if d.cat else None, "minutes": d.minutes, "tss": d.tss, "gym": d.gym,
                "gym_done": gym.get(d.date, 0) > 0, "actual_tss": actual,
                "game_tss": round(game.get(d.date, 0.0)), "status": status,
                "changed": (cat0, min0) != (d.cat, d.minutes), "was": (CATEGORIES[cat0][0] if cat0 else "Descanso")
                if (cat0, min0) != (d.cat, d.minutes) else None,
                "reason": reasons.get(d.date, ""), "note": d.note, "available": d.available,
            })
        return {"monday": monday.isoformat(), "phase": wk["phase"], "phase_name": PHASES[wk["phase"]],
                "phase_text": PHASE_TEXT[wk["phase"]], "weeks_to_goal": wk["weeks_to_goal"],
                "target": wk["target"], "done": round(done), "planned": round(sum(d.tss for d in days)),
                "ctl": round(wk["ctl"], 1), "tsb": round(tsb_on(today), 1),
                "form_state": load_mod.form_state(tsb_on(today)), "days": out_days}

    @staticmethod
    def _status(d: Day, actual: float, gym_n: int, today: date) -> str:
        if d.date > today:
            return "planeado"
        if not d.cat:
            return "extra" if actual > 10 else ("hoje" if d.date == today else "descanso")
        if actual >= 0.7 * max(d.tss, 1):
            return "feito"
        if d.date == today:
            return "parcial" if actual > 0 else "hoje"
        return "parcial" if actual >= 0.3 * d.tss else "falhou"

    def _adjust(self, d: Day, days: list[Day], wk: dict, s: Settings, total: dict, game: dict,
                planned: dict, tsb: float, today: date) -> str:
        """Ajusta o dia `d` com o que se sabia nessa manhã. Devolve o porquê (ou "")."""
        if not d.cat or d.cat == "prova":
            return ""
        y1, y2 = d.date - timedelta(days=1), d.date - timedelta(days=2)
        recent = total.get(y1, 0.0) + total.get(y2, 0.0)
        expected = planned.get(y1, 0.0) + planned.get(y2, 0.0)
        recent_game = game.get(y1, 0.0) + game.get(y2, 0.0)
        where = "no jogo" if recent_game >= 0.5 * recent else "a treinar"
        two = ("o fim de semana" if d.date.weekday() == 0 else
               "ontem e anteontem")
        cat0, name0 = d.cat, CATEGORIES[d.cat][0].lower()
        wd = WEEKDAYS[d.date.weekday()]
        if recent > max(expected * 1.5, expected + 50):
            msg = f"{two[0].upper() + two[1:]} com {recent:.0f} TSS {where} (planeado {expected:.0f})"
            if d.hard and d.cat != "longa":
                easy = "recuperacao" if tsb < -30 else "resistencia"
                d.cat, d.minutes = easy, min(d.minutes, 40 if easy == "recuperacao" else 60)
                return f"{msg}: {wd} passa de {name0} a {CATEGORIES[easy][0].lower()}" + self._moved(d, days, cat0)
            if d.cat == "longa":
                d.minutes = max(MIN_SESSION, int(d.minutes * 0.7) // 5 * 5)
                return f"{msg}: a longa encurta para {d.minutes} min"
            if d.cat in ("resistencia", "livre"):
                d.cat, d.minutes = "recuperacao", min(d.minutes, 40)
                return f"{msg}: {wd} passa a recuperação"
        if tsb < -30:
            if d.cat == "recuperacao":
                d.cat, d.minutes, d.gym = None, 0, False
                return f"Forma em sobrecarga (TSB {tsb:.0f}): hoje é descanso"
            hard = d.hard
            d.cat, d.minutes = "recuperacao", min(d.minutes or 40, 40)
            return f"Forma em sobrecarga (TSB {tsb:.0f}): {wd} passa de {name0} a recuperação" + (
                self._moved(d, days, cat0) if hard else "")
        done_before = sum(total.get(x.date, 0.0) for x in days if x.date < d.date)
        rest_planned = sum(x.tss for x in days if x.date >= d.date)
        if done_before + rest_planned > wk["target"] * 1.2 and d.cat in ("resistencia", "livre", "longa"):
            room = max(0.0, wk["target"] * 1.1 - done_before - sum(x.tss for x in days if x.date > d.date))
            new = int(max(MIN_SESSION, min(d.minutes, minutes_for(d.cat, room))) // 5 * 5)
            if new < d.minutes:
                d.minutes = new
                return f"Já levas {done_before:.0f} TSS esta semana (meta {wk['target']:.0f}): hoje encurta para {new} min"
        return ""

    def _moved(self, d: Day, days: list[Day], key: str) -> str:
        if key not in ("vo2", "limiar", "sweetspot", "tempo"):
            return ""
        name = CATEGORIES[key][0].lower()
        where = self._move_key(d, days, key)
        return f"; o {name} passa para {where}" if where else f"; o {name} desta semana fica de fora (não se acumula)"

    @staticmethod
    def _move_key(d: Day, days: list[Day], key: str) -> str:
        """A sessão-chave que saiu de `d` passa para um dia fácil (pelo menos dois dias depois, para
        descansar primeiro) sem um dia duro ao lado. Se não houver, fica de fora: não se acumula."""
        if key not in ("vo2", "limiar", "sweetspot", "tempo"):
            return ""
        for x in days:
            if x.date < d.date + timedelta(days=2) or x.cat not in ("resistencia", "livre", "recuperacao"):
                continue
            i = x.date.weekday()
            if any(days[j].hard for j in (i - 1, i + 1) if 0 <= j < 7) or x.available < 45:
                continue
            x.cat, x.minutes = key, min(x.available, 75)
            x.note = f"recebe o {CATEGORIES[key][0].lower()} de {WEEKDAYS[d.date.weekday()]}"
            return WEEKDAYS[i]
        return ""

    # ------------------------------------------------------------ o treino de um dia
    def workout_for(self, day: dict, ctx_for) -> dict | None:
        """O treino de um dia: da biblioteca, se houver da categoria e da duração certa; senão gerado."""
        cat, sport, minutes = day.get("cat"), day.get("sport"), day.get("minutes") or 0
        if not cat or cat in ("livre", "prova"):
            return None
        want = "resistencia" if cat == "longa" else cat
        best, best_err = None, 0.26
        if self.library is not None:
            for w in self.library.all(sport):
                if w.id.startswith(PLAN_PREFIX):
                    continue
                est = estimate(w, ctx_for(sport))
                if classify(w) != want:
                    continue
                err = abs(est["seconds"] / 60 - minutes) / max(minutes, 1)
                if err < best_err:
                    best, best_err = (w, est), err
        if best is not None:
            w, est = best
            return {"workout": w, "source": "biblioteca", "est": est}
        w = generate(cat, sport, minutes, day.get("date") or "")
        return {"workout": w, "source": "gerado", "est": estimate(w, ctx_for(sport))}


BANDS = ("recuperacao", "resistencia", "tempo", "sweetspot", "limiar", "vo2")


def classify(w: Workout) -> str:
    """A categoria de um treino pelo tempo ativo em cada faixa da modalidade (as fronteiras ficam
    a meio das intensidades de `PCT`; o aquecimento e o arrefecimento não contam)."""
    pct = PCT[w.sport]
    edges = [(pct[a] + pct[b]) / 2 for a, b in zip(BANDS, BANDS[1:])]
    secs = dict.fromkeys(BANDS, 0.0)
    for b in w.flat():
        if b.kind in ("warmup", "cooldown") or b.lo is None:
            continue
        dur = b.dur if b.dur_type == "time" else b.dur / 4.0
        secs[BANDS[sum(1 for e in edges if b.mid() >= e)]] += dur
    if secs["vo2"] >= 8 * 60:
        return "vo2"
    if secs["limiar"] >= 15 * 60:
        return "limiar"
    if secs["sweetspot"] >= 20 * 60:
        return "sweetspot"
    if secs["tempo"] >= 20 * 60:
        return "tempo"
    if secs["vo2"] + secs["limiar"] >= 2 * 60:
        return "abertura"
    total = sum(secs.values()) or 1
    return "recuperacao" if secs["recuperacao"] / total > 0.6 else "resistencia"


# ================================================================ treinos gerados
def _fmt_min(m: float) -> str:
    m = int(round(m))
    return f"{m // 60}h{m % 60:02d}" if m >= 90 else f"{m}′"


def generate(cat: str, sport: str, minutes: float, day: str = "") -> Workout:
    """Um treino padrão da categoria com (perto de) `minutes` minutos."""
    p = PCT[sport]
    spm = (lambda c: ROW_SPM[c]) if sport == "row" else (lambda c: None)
    inc = 1.0 if sport == "run" else None
    m = max(MIN_SESSION, float(minutes))

    def blk(kind, mins, c=None, lo=None, hi=None):
        c = c or "resistencia"
        return Block(kind, dur=round(mins * 60), lo=lo if lo is not None else p[c], hi=hi, cadence=spm(c), incline=inc)

    wu, cd = (10, 5) if m >= 40 else (5, 5)
    warm = blk("warmup", wu, lo=p["recuperacao"], hi=p["resistencia"])
    cool = blk("cooldown", cd, lo=p["resistencia"], hi=p["recuperacao"])
    body = m - wu - cd
    items: list = []
    if cat in ("recuperacao",):
        name, items = f"Recuperação {_fmt_min(m)}", [blk("active", m, "recuperacao")]
        desc = "Muito leve: soltar as pernas"
    elif cat in ("resistencia", "longa", "livre"):
        label = "Longa" if cat == "longa" else "Resistência"
        name = f"{label} {_fmt_min(m)}"
        items = [warm, blk("active", body, "resistencia"), cool]
        desc = "Z2 constante: conversa possível do princípio ao fim"
    else:
        on, off, cat_name, lo_n, hi_n = {
            "tempo": (10, 3, "Tempo", 2, 4), "sweetspot": (12, 4, "Sweet spot", 2, 4),
            "limiar": ((6, 2) if sport == "run" else (8, 3)) + ("Limiar", 3, 6),
            "vo2": ((3, 2) if sport == "run" else (4, 3)) + ("VO2", 4, 7),
            "abertura": (1, 2, "Abertura", 3, 3),
        }[cat]
        n = int(max(lo_n, min(hi_n, (body + off) // (on + off))))     # a última recuperação junta-se ao arrefecimento
        set_min = n * (on + off)
        pad = max(0.0, body - set_min)
        items = [warm]
        if pad >= 2:
            items.append(blk("active", pad * 0.6 if cat != "abertura" else pad * 0.7, "resistencia"))
        items.append(Repeat(n, [blk("active", on, cat), blk("rest", off, "recuperacao")]))
        if pad >= 2:
            items.append(blk("active", pad * (0.4 if cat != "abertura" else 0.3), "resistencia"))
        items.append(cool)
        name = f"{cat_name} {n}×{on}′"
        desc = {"tempo": "Ritmo sustentado, abaixo do limiar",
                "sweetspot": "Entre o tempo e o limiar: muito treino por pouco cansaço",
                "limiar": "Blocos ao limiar (FTP)", "vo2": "Intervalos curtos e duros: o teto aeróbio",
                "abertura": "Z2 com três acelerações curtas: pernas acordadas para a prova"}[cat]
    mode = "manual" if sport == "run" else "erg"
    wid = PLAN_PREFIX + (day.replace("-", "") or "hoje") + "-" + sport
    return Workout(f"Plano · {name}", sport, mode, items, desc + " (gerado pelo treinador)", wid)
