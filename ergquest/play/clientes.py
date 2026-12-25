"""Clientes habituais e histórias.

* **Clientes** — cada loja, doca ou pessoa para quem trabalhas lembra-se de ti. Os trabalhos com 4 ★ ou
  mais fazem subir a relação (conhecido, habitual, amigo da casa, da família): dá até +20 % do XP das
  estrelas, mais gorjetas, e os seus pedidos aparecem-te mais vezes. Abandonar um pedido faz descer.
* **Histórias** — há gente na rua (ou no rio) com um problema maior do que uma entrega. Cada capítulo é um
  pedido, que aparece como surpresa; o seguinte só chega noutro dia. Quem acaba uma história ganha XP.
"""
from __future__ import annotations

import json
from pathlib import Path

GOOD = 4                                        # estrelas para contar
LEVELS = ((0, "novo", 0), (2, "conhecido", 5), (5, "habitual", 10), (12, "amigo da casa", 15), (25, "da família", 20))
HELLO = ("", "Olá outra vez!", "Olha quem é! O costume.", "O nosso estafeta preferido!", "Entra, que esta casa é tua!")
STORY_XP = 300
STORY_STARS = 3                                 # com menos, o capítulo repete-se
MAX_CLIENTS = 600

# id: desporto, título, quem é, tipo, capítulos (zona, o que pede, a quem, o que acontece quando chega)
STORIES = {
    "receita": ("bike", "A receita da avó Celeste", "Avó Celeste", "food", (
        (2, "Perdi o caderno das receitas e só me lembro de metade. Leva esta prova à minha irmã, que ela diz o que falta.",
         "Irmã Alda", "«Falta canela!», diz a Alda. «E um segredo que só o Tomé sabe.»"),
        (4, "O Tomé fecha a padaria cedo. Leva-lhe o bolo a tempo de ele provar.",
         "Padaria do Tomé", "O Tomé ri-se: «Isto leva raspa de limão. E foi o avô dela que me ensinou.»"),
        (3, "O avô escrevia tudo atrás das fotografias. A minha prima tem o álbum: leva-lhe este bolo e pede-lho.",
         "Prima Lurdes", "Atrás de uma fotografia de 1962, a receita inteira, com nódoas de manteiga."),
        (5, "Está no forno! A família já está à mesa. Corre, que isto come-se quente!",
         "Mesa da família", "Doze pessoas à mesa e uma cadeira a mais: é a tua."),
    )),
    "cartas": ("bike", "As cartas do senhor Anselmo", "Senhor Anselmo", "parcel", (
        (3, "Fui carteiro 40 anos. Ontem encontrei no fundo do saco uma carta que nunca entreguei. Ajudas-me?",
         "Dona Emília", "A Dona Emília lê a carta duas vezes. «Trinta anos», diz. «Mais vale tarde.»"),
        (2, "Há outra, para um marinheiro. A morada já não existe, mas a filha mora ali para cima.",
         "Filha do marinheiro", "«Ele falava sempre desta carta. Dizia que se tinha perdido no mar.»"),
        (6, "Esta diz «urgente»! Com trinta anos de atraso, mas diz. Depressa!",
         "Relojoaria", "Era a conta de um relógio. O relojoeiro perdoa a dívida e fica com o selo."),
        (4, "A última é para mim. Fui eu que a pus no saco e nunca tive coragem. Leva-a a quem a escreveu.",
         "Dona Emília", "Ela sorri: «Diz-lhe que sim. E que venha ele, desta vez.»"),
    )),
    "banco": ("run", "O bilhete no banco do jardim", "Marta", "express", (
        (2, "Encontrei um bilhete num banco: «Amanhã, à mesma hora». Leva-o ao quiosque, a ver se conhecem a letra.",
         "Quiosque do jardim", "«Conheço, sim: é de quem compra o jornal de xadrez.»"),
        (4, "Então é o xadrezista! Joga na praça e vai-se embora ao meio-dia. Apanha-o!",
         "Mesa de xadrez", "«Não é meu, é da minha adversária. Está a ganhar-me há seis anos.»"),
        (5, "Ela parte hoje de comboio! Leva-lhe o bilhete antes que feche a porta.",
         "Cais da estação", "Ela lê e volta a sair do comboio. «Amanhã, à mesma hora. Está bem.»"),
        (3, "Fazem um torneio e querem que sejas tu a levar o tabuleiro. Sem o deixar cair!",
         "Praça do torneio", "Empate. Ao fim de seis anos. Ninguém parece aborrecido."),
    )),
    "relogio": ("run", "O relógio parado", "Mestre Baltazar", "express", (
        (3, "O relógio da torre parou e falta-me uma mola. A serralharia tem uma igual a esta: leva-lhes o molde.",
         "Serralharia", "«Desta medida só no antiquário», dizem. Mas dão-te a morada."),
        (5, "O antiquário fecha daqui a nada e só abre para a semana!",
         "Antiquário", "Lá está ela, dentro de uma caixa de música que ninguém ouvia há décadas."),
        (2, "Agora com calma, que a mola é frágil. Leva-a ao aprendiz, na torre.",
         "Aprendiz da torre", "O aprendiz monta a mola. O ponteiro treme, mas ainda não anda."),
        (6, "Tem de se dar o balanço à hora certa! Leva a chave lá acima, já!",
         "Torre do relógio", "Bate a hora. Na rua, toda a gente acerta o relógio."),
    )),
    "farol": ("row", "A luz do farol", "Graça, a faroleira", "ferry", (
        (2, "A luz do farol anda fraca. Leva esta lente ao vidreiro da outra doca, que ele sabe polir.",
         "Vidreiro", "«Esta lente já guiou o meu avô», diz ele, e não aceita dinheiro."),
        (4, "Vem nevoeiro. Preciso do gerador antes da noite: leva a encomenda ao mecânico.",
         "Mecânico das docas", "O gerador pega à terceira. Cheira a gasóleo e a sorte."),
        (5, "Há um barco lá fora sem luzes! Leva esta lanterna a quem está de guarda!",
         "Vigia do cais", "O barco vê a lanterna e vira a tempo. Ninguém fala durante um bocado."),
        (3, "O farol acende hoje. Leva o convite a quem ajudou.",
         "Festa do farol", "A luz dá a volta ao rio. Há quem jure que piscou para ti."),
    )),
    "semnome": ("row", "O barco sem nome", "Mestre Quim", "ferry", (
        (3, "Acabei um barco e não lhe sei dar nome. Leva esta tábua ao pintor, que ele tem ideias.",
         "Pintor de barcos", "«Um nome não se inventa, ouve-se», diz o pintor. Não ajuda muito."),
        (2, "Pergunta à mulher do leme mais antiga do rio. Vai com calma, que ela gosta de conversa.",
         "Dona Rosário", "«O pai do Quim tinha um barco igual. Nunca lhe disse o nome?»"),
        (6, "Ela lembrou-se! Está na placa do barco velho, que vão desmanchar agora mesmo! Rema!",
         "Estaleiro velho", "Debaixo de quatro camadas de tinta, uma palavra: «Volta»."),
        (4, "O barco vai à água e falta a garrafa! Os convidados estão à espera!",
         "Rampa do estaleiro", "O «Volta» desce a rampa e fica a flutuar, direito, como se conhecesse o rio."),
    )),
}


def client_key(source_id: str, name: str) -> str | None:
    """Quem é o cliente: a loja, ou a pessoa («Casa de Rui» e «Recado de Rui» são o mesmo Rui)."""
    if source_id.startswith(("surpresa", "historia", "desafio")):
        return None
    for pre in ("Casa de ", "Barco de ", "Recado urgente de ", "Recado de ", "👋 Recado de "):
        if name.startswith(pre):
            return "pessoa:" + name[len(pre):]
    return source_id


def level_of(good: int) -> int:
    return max(i for i, (n, _, _) in enumerate(LEVELS) if good >= n)


class Clients:
    """`clientes.json`: a relação com cada cliente e onde vai cada história."""

    def __init__(self, path: Path):
        self.path = path
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        self.people: dict[str, dict] = d.get("people") or {}
        self.stories: dict[str, dict] = d.get("stories") or {}

    def save(self) -> None:
        if len(self.people) > MAX_CLIENTS:                       # os menos frequentes e mais antigos saem
            keep = sorted(self.people, key=lambda k: (self.people[k]["good"], self.people[k]["last"]))[-MAX_CLIENTS:]
            self.people = {k: self.people[k] for k in keep}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"people": self.people, "stories": self.stories}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    # ------------------------------------------------------------ clientes
    def level(self, key: str | None) -> int:
        p = self.people.get(key) if key else None
        return level_of(p["good"]) if p else 0

    def view_of(self, key: str | None) -> dict | None:
        """Para o cartão do pedido: só quando já te conhecem."""
        k = self.level(key)
        return {"level": k, "title": LEVELS[k][1], "pct": LEVELS[k][2], "n": self.people[key]["n"]} if k else None

    def hello(self, key: str | None) -> str:
        return HELLO[self.level(key)]

    def served(self, key: str, name: str, sport: str, stars: int, day: str) -> int | None:
        """Mais um trabalho para este cliente; devolve o nível novo se subiu."""
        p = self.people.setdefault(key, {"name": name, "sport": sport, "n": 0, "good": 0, "stars": 0, "last": day})
        before = level_of(p["good"])
        p["n"] += 1
        p["stars"] += stars
        p["good"] += stars >= GOOD
        p["last"], p["name"] = day, name
        after = level_of(p["good"])
        return after if after > before else None

    def let_down(self, key: str | None) -> None:
        if key in self.people:
            self.people[key]["good"] = max(0, self.people[key]["good"] - 1)

    # ------------------------------------------------------------ histórias
    def chapter(self, sport: str, day: str) -> dict | None:
        """O capítulo que pode aparecer hoje: o de uma história começada primeiro, senão uma nova."""
        open_ = [s for s, st in STORIES.items() if st[0] == sport and not self.stories.get(s, {}).get("done")]
        open_.sort(key=lambda s: -self.stories.get(s, {}).get("ch", 0))
        if not open_ or any(self.stories.get(s, {}).get("last") == day for s, st in STORIES.items() if st[0] == sport):
            return None                                           # um capítulo por dia
        sid = open_[0]
        k = self.stories.get(sid, {}).get("ch", 0)
        _, title, who, kind, chapters = STORIES[sid]
        zone, ask, to, end = chapters[k]
        return {"story": sid, "title": title, "who": who, "kind": kind, "n": k + 1, "of": len(chapters),
                "zone": zone, "text": ask, "to": to, "end": end}

    def told(self, ch: dict, stars: int, day: str) -> dict:
        """O capítulo foi entregue: {"next", "done", "xp"}. Com menos de 3 ★ repete-se noutro dia."""
        st = self.stories.setdefault(ch["story"], {"ch": 0})
        st["last"] = day
        if stars < STORY_STARS:
            return {"ok": False, "done": False, "xp": 0}
        st["ch"] = ch["n"]
        done = ch["n"] >= ch["of"]
        if done:
            st["done"] = True
        return {"ok": True, "done": done, "xp": STORY_XP if done else 0}

    def counts(self) -> dict:
        """Para as conquistas: clientes habituais e histórias acabadas."""
        return {"clientes": sum(1 for p in self.people.values() if level_of(p["good"]) >= 2),
                "historias": sum(1 for s in self.stories.values() if s.get("done"))}

    def view(self, day: str = "") -> dict:
        best = sorted(self.people.items(), key=lambda kv: (-kv[1]["good"], -kv[1]["n"]))
        stories = []
        for sid, (sp, title, who, _, chapters) in STORIES.items():
            st = self.stories.get(sid, {})
            k = st.get("ch", 0)
            stories.append({"id": sid, "sport": sp, "title": title, "who": who, "ch": k, "of": len(chapters),
                            "done": bool(st.get("done")), "today": st.get("last") == day,
                            "told": [{"ask": c[1], "to": c[2], "end": c[3]} for c in chapters[:k]]})
        return {"people": [{"name": p["name"], "sport": p["sport"], "n": p["n"], "level": level_of(p["good"]),
                            "title": LEVELS[level_of(p["good"])][1], "pct": LEVELS[level_of(p["good"])][2],
                            "average": round(p["stars"] / p["n"], 1) if p["n"] else None,
                            "next": next((n - p["good"] for n, _, _ in LEVELS if n > p["good"]), None)}
                           for _, p in best[:40]], "stories": stories}
