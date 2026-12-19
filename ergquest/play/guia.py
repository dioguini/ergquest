"""A primeira vez a jogar: as boas-vindas e a volta guiada.

Quem abre o jogo pela primeira vez (sem atividades nem XP) vê as boas-vindas: o desporto,
o perfil (peso e limiar, ou uma estimativa), os aparelhos (ou o modo teclado) e a volta
guiada. Fica em ~/ErgQuest/guia.json o que já foi feito.

A volta guiada é curta — da Praça do Comércio ao Rossio (no remo, do cais do Terreiro do
Paço à doca do Cais do Sodré) — e depois a primeira entrega. Cada passo explica uma parte
do ecrã (`target`: o elemento que a página realça) e avança sozinho quando o atleta já fez
o que ele pede (ou com «Seguinte», nos que só explicam). Os textos levam as teclas como
{esquerda}, {mais}…: a página troca-as pelas que o atleta escolheu nas opções.
"""
from __future__ import annotations

import json
from pathlib import Path

ROUTE = {"bike": ("Praça do Comércio", "Rossio"), "run": ("Praça do Comércio", "Rossio"),
         "row": ("Terreiro do Paço (cais)", "Cais do Sodré (doca)")}
TO = {"Rossio": "ao Rossio", "Cais do Sodré (doca)": "à doca do Cais do Sodré"}     # «até ao Rossio»
TRIP = {"bike": "da Praça do Comércio ao Rossio", "run": "da Praça do Comércio ao Rossio",
        "row": "do cais do Terreiro do Paço à doca do Cais do Sodré"}
STEPS = ("painel", "esforco", "gps", "cruzamentos", "telemovel", "recolha", "entrega", "fim")
MIN_S = 6.0                     # cada passo fica pelo menos isto no ecrã antes de avançar sozinho
LOST_M = 2500.0                 # se se perder pelo caminho, passa aos pedidos na mesma


class GuideStore:
    """O que já foi visto: {"welcome": bool, "ride": None | "done" | "skipped"}."""

    def __init__(self, path: Path):
        self.path = path
        try:
            d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            d = {}
        self.welcome = bool(d.get("welcome", False))
        self.ride = d.get("ride") if d.get("ride") in ("done", "skipped") else None

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"welcome": self.welcome, "ride": self.ride}, ensure_ascii=False),
                             encoding="utf-8")

    def view(self, veteran: bool) -> dict:
        """`veteran`: já tem atividades ou XP (quem já jogava não vê as boas-vindas)."""
        return {"welcome": self.welcome or veteran, "ride": self.ride, "first": not (self.welcome or veteran)}


def estimate(sport: str, weight_kg: float) -> dict:
    """Limiares de partida para quem não os sabe (o jogo afina-os depois com as voltas medidas)."""
    w = max(30.0, min(200.0, weight_kg))
    return {"ftp_w": float(max(100, min(400, round(w * 2.5 / 5) * 5))),
            "row_ftp_w": float(max(80, min(350, round(w * 2.0 / 5) * 5))),
            "run_pace": "6:00"}


class GuidedRide:
    """Os passos da volta guiada, a avançar com o que acontece na volta."""

    def __init__(self, sport: str, mode: str, destination: str, dest_junction: int):
        self.sport, self.mode = sport, mode
        self.destination, self.dest_junction = destination, dest_junction
        self.to = TO.get(destination, "ao destino")
        self.i = 0
        self.t = 0.0                 # tempo neste passo
        self.d0 = 0.0                # a distância quando o passo começou
        self.finished = False
        self.job: dict | None = None  # a entrega escolhida (para os textos)

    @property
    def step(self) -> str:
        return STEPS[self.i]

    @property
    def holds_offers(self) -> bool:
        """Até chegar ao destino o telemóvel fica calado (uma coisa de cada vez)."""
        return self.step in ("painel", "esforco", "gps", "cruzamentos")

    def _go(self, step: str, distance_m: float) -> None:
        self.i, self.t, self.d0 = STEPS.index(step), 0.0, distance_m

    def next(self, distance_m: float = 0.0) -> None:
        """«Seguinte» (só nos passos que explicam; nos outros é preciso fazer)."""
        if self.step in ("painel", "esforco", "gps"):
            self._go(STEPS[self.i + 1], distance_m)
        elif self.step == "fim":
            self.finished = True

    def tick(self, dt: float, ride, courier) -> list[str]:
        """Avança com a volta. Devolve as mensagens para o ecrã (as do guia, uma vez)."""
        if self.finished:
            return []
        self.t += dt
        d = ride.distance_m
        active = courier.board.active() if courier is not None else []
        done = courier.done if courier is not None else []
        msgs = []
        if self.step in ("painel", "esforco", "gps", "cruzamentos"):
            arrived = ride.arrived and ride.destination == self.dest_junction
            if active:                                       # aceitou um pedido mais cedo: passa à frente
                self._go("recolha", d)
            elif arrived or d > LOST_M:
                self._go("telemovel", d)
            elif self.step != "cruzamentos" and self.t >= MIN_S and d - self.d0 >= (60 if self.sport == "run" else 150):
                self._go(STEPS[self.i + 1], d)
        elif self.step == "telemovel":
            if active:
                self._go("recolha", d)
        elif self.step == "recolha":
            if done:
                self._go("fim", d)
            elif not active:
                self._go("telemovel", d)                     # abandonou: escolhe outro
            elif all(o.state.value != "accepted" for o in active):
                self._go("entrega", d)
        elif self.step == "entrega":
            if done:
                self._go("fim", d)
            elif not active:
                self._go("telemovel", d)
        if active and courier is not None:
            job = courier.jobs.get(active[0].id)
            if job is not None:
                self.job = {"pickup": job.pickup.name, "dropoff": job.dropoff.name, "kind": active[0].kind.value}
        return msgs

    # ------------------------------------------------------------ o que a página mostra
    def view(self) -> dict | None:
        if self.finished:
            return None
        s, sp, kb = self.step, self.sport, self.mode == "teclado"
        job = self.job or {}
        dest = self.to
        if s == "painel":
            nums = {"bike": "a potência (W), a velocidade, o declive da rua, a FC e a cadência",
                    "run": "o ritmo por km, a velocidade, o declive da rua, a FC e os passos por minuto",
                    "row": "a potência (W), o ritmo aos 500 m, as remadas por minuto e a FC"}[sp]
            title, target = "Os teus números", "hud"
            text = (f"Em cima, à esquerda: {nums}. Por baixo do nome da rua vês quanto falta até ao próximo "
                    f"cruzamento. Vamos até {dest}: segue a linha azul.")
        elif s == "esforco":
            title, target = "O teu esforço", "bar"
            if kb and sp != "run":
                text = ("Sem aparelhos, a potência escolhes tu: {mais} e {menos} (ou os botões em baixo). "
                        "Experimenta subir para 200 W e vê a velocidade a crescer.")
            elif sp == "bike":
                text = ("Pedala: os teus watts movem a bicicleta. O declive da rua chega ao rolo — nas subidas "
                        "fica mais duro. {mais} e {menos} mudam a mudança.")
            elif sp == "run":
                text = ("A velocidade vem da passadeira. Quando a rua sobe, o jogo sugere a inclinação. Na "
                        "passadeira manual, {mais} e {menos} mudam a velocidade e {incl_menos} {incl_mais} a "
                        "inclinação.")
            else:
                text = ("Rema: os watts movem o barco, como no Concept2. Nas entregas conta também a "
                        "suavidade das remadas.")
        elif s == "gps":
            title, target = "O GPS e o mapa", "side"
            text = (f"À direita: o mapa, com a linha do GPS até {dest}, e a altitude dos próximos 2 km "
                    "(para veres as subidas a chegar). A mesma linha azul vai no chão à tua frente.")
            if sp == "row":
                text = (f"À direita: o mapa do rio com a linha do GPS até {dest}. A mesma linha azul vai na "
                        "água à tua frente; anda-se sempre pelo lado direito do rio.")
        elif s == "cruzamentos":
            title, target = "Os cruzamentos", "opts"
            text = ("Antes de cada cruzamento aparecem cartões com as ruas. Com o GPS ligado segues a rota "
                    "sozinho; para ires por outro lado: {esquerda} {frente} {direita}, e {meia_volta} dá "
                    "meia-volta. {gps} desliga o GPS (volta livre). {pausa} faz pausa.")
        elif s == "telemovel":
            title, target = "O telemóvel", "phone"
            what = {"bike": "restaurantes e lojas", "run": "farmácias e floristas", "row": "docas"}[sp]
            text = (f"Aqui chegam pedidos de {what} perto de ti: quanto paga em XP depende da distância, da "
                    "subida e do prazo. Escolhe um com o número (1, 2, 3…) ou com «Aceitar» — para a primeira, "
                    "um curto (os km até lá e da entrega estão em cada pedido).")
        elif s == "recolha":
            title, target = "Recolher", "phone"
            text = (f"O GPS leva-te a {job.get('pickup', 'recolha')}. Ao chegares, recolhes sozinho. O prazo "
                    "está no telemóvel (e para quando fazes pausa).")
        elif s == "entrega":
            title, target = "Entregar", "phone"
            extra = {"food": " A comida arrefece: quanto mais depressa, mais quente chega e mais estrelas.",
                     "parcel": " A encomenda pesa: sentes o peso nas subidas.",
                     "ferry": " Rema certinho: a suavidade conta para as estrelas.",
                     "express": " É expresso: o prazo é curto."}.get(job.get("kind"), "")
            text = f"Agora leva-a a {job.get('dropoff', 'entrega')} antes do fim do prazo.{extra}"
        else:
            title, target = "Primeira entrega feita! 🎉", "b-stop"
            text = ("Daqui para a frente o telemóvel traz pedidos sozinho; há também táxi, recados e "
                    "perseguições quando subires de nível. Quando quiseres acabar: «Terminar e gravar» grava o "
                    ".fit e soma o XP. No ecrã inicial tens as ⚙ Opções, as 📋 Atividades e o 🗓 Treinador.")
        return {"step": s, "n": self.i + 1, "of": len(STEPS), "title": title, "text": text, "target": target,
                "can_next": s in ("painel", "esforco", "gps", "fim")}
