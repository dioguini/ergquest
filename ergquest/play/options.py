"""As opções do jogo (menu ⚙ Opções): um registo único, com os valores por omissão.

Cada `Opt` tem a chave, o grupo (o separador do menu), o tipo, o valor por omissão, os
limites e o passo, a unidade e a explicação que o menu mostra. **É a única fonte** dos
valores por omissão: o menu é gerado daqui (uma opção nova aparece sem mais código) e,
ao guardar, `apply` põe os valores nas constantes dos módulos que os usam (`binds`).

Ficam em `~/ErgQuest/opcoes.json` (só o que difere do valor por omissão). O perfil do
atleta (peso, FTP, ritmo de limiar…) é à parte: `atleta.json`, o mesmo dos treinos.

As ligações às plataformas (intervals.icu, Strava, TrainingPeaks, Garmin Connect) já têm
o seu interruptor, mas ficam desligadas e bloqueadas até o envio existir (`available`).
"""
from __future__ import annotations

import importlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..devices import zwift

INT, FLOAT, BOOL, CHOICE, KEY = "int", "float", "bool", "choice", "key"

GROUPS: dict[str, str] = {
    "jogo": "Jogo",
    "graficos": "Gráficos",
    "som": "Som",
    "aparelhos": "Aparelhos",
    "teclas": "Teclas",
    "comando": "Comando",
    "ligacoes": "Ligações",
}


@dataclass(frozen=True)
class Opt:
    key: str
    group: str
    label: str
    kind: str
    default: Any
    lo: float | None = None
    hi: float | None = None
    step: float = 1
    unit: str = ""
    hint: str = ""
    choices: tuple = ()                  # ((valor, texto), …) nas escolhas
    binds: tuple = ()                    # ((módulo, constante), …) onde `apply` põe o valor
    available: bool = True               # False: aparece, mas fica no valor por omissão

    def view(self, value) -> dict:
        d = {"key": self.key, "group": self.group, "label": self.label, "kind": self.kind,
             "default": self.default, "value": value, "unit": self.unit, "hint": self.hint,
             "available": self.available}
        if self.kind in (INT, FLOAT):
            d.update(lo=self.lo, hi=self.hi, step=self.step)
        if self.kind == CHOICE:
            d["choices"] = [list(c) for c in self.choices]
        return d


def _o(key, group, label, kind, default, **kw) -> Opt:
    return Opt(key, group, label, kind, default, **kw)


CMD_ACTIONS = (("nada", "— nada —"), ("esquerda", "virar à esquerda"), ("frente", "seguir em frente"),
               ("direita", "virar à direita"), ("meia_volta", "meia-volta"),
               ("gps", "GPS: desligar / seguir a missão"), ("pausa", "pausa / continuar"),
               ("mais", "mais: mudança mais dura · potência · velocidade"),
               ("menos", "menos: mudança mais leve · potência · velocidade"),
               ("pedido_seguinte", "telemóvel: escolher o pedido seguinte"),
               ("aceitar", "telemóvel: aceitar o pedido escolhido (ou a surpresa à vista)"),
               ("troca", "brick: trocar bicicleta ↔ corrida"))
CMD_DEFAULTS = {"plus": "mais", "minus": "menos", "left": "esquerda", "up": "frente", "right": "direita",
                "down": "meia_volta", "a": "aceitar", "b": "gps", "y": "pedido_seguinte", "z": "pausa",
                "shift_up_l": "mais", "shift_down_l": "menos", "shift_up_r": "mais", "shift_down_r": "menos",
                "paddle_l": "menos", "paddle_r": "mais"}

GPU_HINT = ("Num portátil com duas placas gráficas (Intel + NVIDIA), põe o browser a usar a NVIDIA: Definições do "
            "Windows → Sistema → Ecrã → Gráficos → o teu browser → Alto desempenho (e volta a abrir o jogo)")
SOON = "ainda não disponível: o envio automático chega numa próxima versão (fica desligado até lá)"

OPTIONS: tuple[Opt, ...] = (
    # ------------------------------------------------------------ jogo
    _o("dificuldade", "jogo", "Dificuldade ao começar", INT, 50, lo=0, hi=100, step=10, unit="%",
       hint="a parte do declive real que o rolo (ou a passadeira) sente; o valor que o ecrã inicial propõe"),
    _o("camara", "jogo", "Câmara", CHOICE, "normal",
       choices=(("perto", "perto"), ("normal", "normal"), ("longe", "longe"))),
    _o("transito", "jogo", "Trânsito", CHOICE, "normal",
       choices=(("normal", "normal"), ("pouco", "pouco"), ("sem", "sem carros")),
       hint="carros a circular à tua volta, num mundo onde quem manda são os ciclistas, os corredores e os "
            "remadores: andam pela direita, dão 1,5 m quando te ultrapassam (se não houver espaço, esperam atrás) "
            "e param nos cruzamentos para passares. Quantos são depende também da qualidade dos gráficos. "
            "Só muda o que vês"),
    _o("avisos_s", "jogo", "Duração dos avisos", FLOAT, 6.0, lo=2.0, hi=20.0, step=0.5, unit="s",
       hint="quanto tempo fica no ecrã cada aviso («Na próxima: esquerda», «Volta 3»…)"),
    _o("mapa_m", "jogo", "Mapa: largura mostrada", INT, 1400, lo=500, hi=4000, step=100, unit="m",
       hint="quanto do mundo cabe no mapa pequeno (nos recintos mostra-se sempre o circuito todo)"),
    _o("cartoes_m", "jogo", "Cruzamentos: mostrar as opções a", INT, 120, lo=40, hi=400, step=10, unit="m",
       hint="a que distância do próximo cruzamento aparecem os cartões ← ↑ →",
       binds=(("ergquest.play.ride", "OPTIONS_AHEAD_M"),)),
    _o("pedidos_raio", "jogo", "Pedidos: raio de procura", CHOICE, "perto",
       choices=(("perto", "perto"), ("medio", "o dobro"), ("longe", "o quádruplo")),
       hint="até onde o telemóvel procura pedidos à tua volta: perto são 2,5 km de bicicleta, 1,5 km a correr e "
            "4 km a remar. Também se muda no próprio telemóvel. Só há pedidos nas zonas abertas do teu nível"),
    _o("npcs", "jogo", "NPCs à volta", INT, 14, lo=0, hi=40, step=1,
       hint="ciclistas, corredores e barcos simulados a circular perto de ti (0: nenhum)"),
    _o("teclado_passo_w", "jogo", "Modo teclado: passo da potência", INT, 25, lo=5, hi=100, step=5, unit="W",
       hint="quanto sobe ou desce a potência virtual em cada toque"),
    # ------------------------------------------------------------ gráficos (o cliente lê-os)
    _o("graficos_estilo", "graficos", "Estilo", CHOICE, "realista",
       choices=(("realista", "Realista"), ("ilustrado", "Ilustrado"), ("retro", "Retro (pixel)")),
       hint="Realista: luz do sol, sombras, céu, reflexos e as cores de Lisboa (fachadas, azulejos, telhados, "
            "calçada). Ilustrado: cores lisas e mais leve, o estilo das primeiras versões. Retro: píxeis grandes "
            "e poucas cores, como os jogos antigos, com o céu e a hora do dia (e o mais leve dos três)"),
    _o("graficos_qualidade", "graficos", "Qualidade", CHOICE, "auto",
       choices=(("auto", "automática"), ("muito_baixa", "muito baixa"), ("baixa", "baixa"), ("media", "média"),
                ("alta", "alta")),
       hint="muito baixa: para computadores antigos — resolução baixa, edifícios só até 400 m, sem árvores nos "
            "jardins nem carros · baixa: sem sombras e resolução reduzida · média: sombras à tua volta · alta: "
            "sombras nítidas e mais longe, resolução total, a cidade vê-se até 4 km. A automática começa na média e "
            "baixa sozinha (até à muito baixa) se o jogo ficar lento. " + GPU_HINT),
    _o("graficos_hora", "graficos", "Hora do dia", CHOICE, "tarde",
       choices=(("real", "a do relógio"), ("manha", "manhã"), ("meio_dia", "meio-dia"), ("tarde", "tarde"),
                ("por_do_sol", "pôr do sol"), ("noite", "noite")),
       hint="no Realista e no Retro (com o tempo real, segue sempre o relógio): a posição do sol, a cor do céu "
            "e, à noite, as janelas e os candeeiros acesos. "
            "«A do relógio» segue o sol de Lisboa a esta hora (nascer e pôr do sol conforme a época do ano)"),
    _o("graficos_tempo", "graficos", "Tempo", CHOICE, "nuvens",
       choices=(("real", "tempo real em Lisboa"), ("limpo", "céu limpo"), ("nuvens", "algumas nuvens"),
                ("nublado", "nublado"), ("chuva", "chuva"), ("nevoeiro", "nevoeiro")),
       hint="«Tempo real»: o céu de Lisboa agora — nuvens, chuva a começar e a parar, nevoeiro — e o sol à hora do "
            "relógio (nascer e pôr do sol verdadeiros); precisa de Internet (Open-Meteo, atualiza a cada 10 min). "
            "Ou escolhe um tempo fixo. O vento de cada tempo sente-se se «Vento e corrente» estiver ligado"),
    _o("tempo_fisica", "jogo", "Vento e corrente", BOOL, True,
       hint="o vento conta na velocidade e no rolo, a corrente do Tejo leva o barco, e com chuva ou vento forte "
            "os pedidos dão mais XP. Os prazos já contam com isso. Nos desafios, corridas e grupos nunca conta"),
    _o("graficos_fps", "graficos", "Mostrar as imagens por segundo", BOOL, False,
       hint="um contador no canto do ecrã, para escolheres a qualidade"),
    # ------------------------------------------------------------ som (o cliente lê-os; tudo sintetizado no jogo)
    _o("som_geral", "som", "Volume geral", INT, 70, lo=0, hi=100, step=5, unit="%",
       hint="0 desliga o som todo. O som começa com o primeiro clique ou a primeira tecla (regra dos browsers)"),
    _o("som_ambiente", "som", "Ambiente", INT, 70, lo=0, hi=100, step=5, unit="%",
       hint="a cidade ao fundo, o rio, a chuva, os pássaros nos jardins, as gaivotas perto da água, os grilos à "
            "noite e os sinos das igrejas a dar as horas (pelo relógio)"),
    _o("som_atleta", "som", "Atleta", INT, 80, lo=0, hi=100, step=5, unit="%",
       hint="o vento (cresce com a velocidade), os pneus no asfalto, na calçada ou na terra, a corrente e a roda "
            "livre, as mudanças, os passos ao ritmo da passada, a pá na água e o banco a deslizar ao ritmo da remada"),
    _o("som_transito", "som", "Trânsito", INT, 60, lo=0, hi=100, step=5, unit="%",
       hint="os carros à tua volta: mais alto perto, do lado onde estão, mais agudo quando se aproximam"),
    _o("som_avisos", "som", "Avisos", INT, 70, lo=0, hi=100, step=5, unit="%",
       hint="sinais curtos com as mensagens: curva a seguir, pedidos no telemóvel, recolhas e entregas, segmentos, "
            "recordes, voltas e a partida das corridas"),
    # ------------------------------------------------------------ aparelhos
    _o("rolo_intervalo_s", "aparelhos", "Rolo: declive novo no máximo a cada", FLOAT, 2.0, lo=0.5, hi=10.0,
       step=0.5, unit="s", hint="os rolos não gostam de ordens a toda a hora",
       binds=(("ergquest.play.ride", "GRADE_SEND_S"),)),
    _o("rolo_minimo_pct", "aparelhos", "Rolo: só muda o declive se mudar pelo menos", FLOAT, 0.3, lo=0.1,
       hi=2.0, step=0.1, unit="%", binds=(("ergquest.play.ride", "GRADE_SEND_MIN"),)),
    _o("passadeira_inicio_kmh", "aparelhos", "Passadeira manual: velocidade ao começar", FLOAT, 9.0, lo=3.0,
       hi=20.0, step=0.5, unit="km/h", binds=(("ergquest.play.game", "RUN_START_KMH"),)),
    _o("passadeira_incl_max", "aparelhos", "Passadeira: inclinação máxima", FLOAT, 15.0, lo=3.0, hi=40.0,
       step=0.5, unit="%", hint="o máximo da tua passadeira: o jogo nunca sugere mais do que isto",
       binds=(("ergquest.play.ride", "INCLINE_MAX"),)),
    _o("diagnostico", "aparelhos", "Diagnóstico: gravar tudo o que os aparelhos mandam", BOOL, False,
       hint="para os testes com os aparelhos reais: cada volta com aparelhos grava as mensagens de cada aparelho, "
            "o que o jogo lhes pede (ERG, declive, nível) e um relatório, num .zip pronto a enviar "
            "(sem os endereços nem os números de série). A lista dos testes está no ecrã inicial, em 🧪 Testes"),
    _o("mudanca_pct", "aparelhos", "Mudanças virtuais: declive por mudança", FLOAT, 0.5, lo=0.1, hi=2.0,
       step=0.1, unit="%", hint="com + e − (teclado ou comando) o rolo fica mais duro ou mais leve; "
       "há 24 mudanças e a 12 é o declive da estrada",
       binds=(("ergquest.play.ride", "GEAR_STEP_PCT"),)),
    # ------------------------------------------------------------ teclas (o cliente lê-as)
    _o("tecla_esquerda", "teclas", "Virar à esquerda (próximo cruzamento)", KEY, "ArrowLeft"),
    _o("tecla_frente", "teclas", "Seguir em frente (próximo cruzamento)", KEY, "ArrowUp"),
    _o("tecla_direita", "teclas", "Virar à direita (próximo cruzamento)", KEY, "ArrowRight"),
    _o("tecla_meia_volta", "teclas", "Meia-volta", KEY, "ArrowDown"),
    _o("tecla_gps", "teclas", "GPS: desligar / seguir a missão", KEY, "g"),
    _o("tecla_pausa", "teclas", "Pausa / continuar", KEY, "p"),
    _o("tecla_mais", "teclas", "Mais: mudança mais dura (rolo) · potência (modo teclado) · velocidade (passadeira manual)",
       KEY, "+"),
    _o("tecla_menos", "teclas", "Menos: mudança mais leve (rolo) · potência (modo teclado) · velocidade (passadeira manual)",
       KEY, "-"),
    _o("tecla_incl_mais", "teclas", "Passadeira manual: mais inclinação", KEY, "]"),
    _o("tecla_incl_menos", "teclas", "Passadeira manual: menos inclinação", KEY, "["),
    _o("tecla_troca", "teclas", "Brick: trocar bicicleta ↔ corrida", KEY, "t"),
    _o("tecla_opcoes", "teclas", "Abrir as opções", KEY, "o"),
    # ------------------------------------------------------------ comando (Zwift Click / Play / Ride)
    *(_o("cmd_" + b, "comando", f"{label} · {where}", CHOICE, CMD_DEFAULTS.get(b, "nada"), choices=CMD_ACTIONS)
      for b, (label, where) in zwift.BUTTONS.items()),
    # ------------------------------------------------------------ ligações (envio das atividades)
    _o("envio_intervals", "ligacoes", "Enviar as atividades para o intervals.icu", BOOL, False,
       hint=SOON, available=False),
    _o("envio_strava", "ligacoes", "Enviar as atividades para o Strava", BOOL, False, hint=SOON, available=False),
    _o("envio_trainingpeaks", "ligacoes", "Enviar as atividades para o TrainingPeaks", BOOL, False,
       hint=SOON, available=False),
    _o("envio_garmin", "ligacoes", "Enviar as atividades para o Garmin Connect", BOOL, False,
       hint=SOON, available=False),
)
BY_KEY = {o.key: o for o in OPTIONS}


def coerce(opt: Opt, value):
    """O valor dentro das regras da opção (ou o valor por omissão, se não servir)."""
    if not opt.available:
        return opt.default
    try:
        if opt.kind == INT:
            v = int(round(float(value)))
        elif opt.kind == FLOAT:
            v = round(float(value), 3)
        elif opt.kind == BOOL:
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "sim", "ligado", "on")
            return bool(value)
        elif opt.kind == CHOICE:
            return value if value in [c[0] for c in opt.choices] else opt.default
        else:                                                         # tecla
            v = str(value)
            return v if 0 < len(v) <= 20 else opt.default
    except (TypeError, ValueError):
        return opt.default
    if opt.lo is not None:
        v = min(max(v, opt.lo), opt.hi)
    return v


class Options:
    """As opções de um jogador (`opcoes.json`)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.values: dict[str, Any] = {}
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                raw = {}
            self.values = {k: coerce(BY_KEY[k], v) for k, v in raw.items() if k in BY_KEY}

    def get(self, key: str):
        opt = BY_KEY[key]
        return coerce(opt, self.values.get(key, opt.default))

    def all(self) -> dict[str, Any]:
        return {o.key: self.get(o.key) for o in OPTIONS}

    def update(self, changes: dict) -> dict[str, Any]:
        """Muda várias de uma vez (o «Guardar» do menu). Teclas repetidas são recusadas."""
        new = dict(self.values)
        for k, v in changes.items():
            if k not in BY_KEY:
                raise ValueError(f"opção desconhecida: {k}")
            new[k] = coerce(BY_KEY[k], v)
        keys = {}
        for o in OPTIONS:
            if o.kind == KEY:
                v = new.get(o.key, o.default).lower()
                if v in keys:
                    raise ValueError(f"a tecla «{v}» já está em «{keys[v]}»")
                keys[v] = o.label
        self.values = {k: v for k, v in new.items() if v != BY_KEY[k].default}
        self.save()
        apply(self)
        return self.all()

    def reset(self, group: str | None = None) -> dict[str, Any]:
        """Volta aos valores por omissão (de um separador, ou todos)."""
        self.values = {k: v for k, v in self.values.items() if group and BY_KEY[k].group != group}
        self.save()
        apply(self)
        return self.all()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.values, ensure_ascii=False, indent=1), encoding="utf-8")

    def view(self) -> dict:
        """O que o menu desenha: os separadores e, em cada um, as opções com o valor atual."""
        return {"groups": [{"id": g, "name": n, "options": [o.view(self.get(o.key)) for o in OPTIONS if o.group == g]}
                           for g, n in GROUPS.items()]}


def apply(options: Options) -> None:
    """Põe cada valor nas constantes dos módulos que o usam (o código lê-as no momento de usar)."""
    for o in OPTIONS:
        for mod, const in o.binds:
            setattr(importlib.import_module(mod), const, options.get(o.key))
