"""O servidor online: jogadores, quem está perto, conversas e desafios.

Os jogos de cada atleta ligam-se aqui (o jogo continua a correr no computador de cada um;
isto só junta as pessoas). Tudo é JSON sobre HTTP, e o jogo pergunta a cada segundo
(`presence`): manda onde está e recebe quem está perto, as mensagens novas, os desafios e,
num desafio a decorrer, onde estão os outros.

**Identidade**: cada jogo gera um id e um segredo (`token`) na primeira ligação; o servidor
guarda só o hash do segredo. O nome é o que o atleta escolher.

**Perto**: na mesma cidade, a menos de 1 km, visto há menos de 20 s.

**Conversas**: só com quem está aberto a conversas; ficam guardadas aqui (para os dois) e
cada jogo guarda a sua cópia.

**Desafios** (sempre agendados, pelo menos 2 min antes):

* 1 contra 1 ou em grupo (com convites e, se for aberto, qualquer um pode entrar);
* **ao momento**: só com quem está perto (mesma cidade, 1 km), no mesmo desporto e aberto a
  desafios, a começar daqui a 2–15 min; **agendado**: qualquer atleta do jogo, de qualquer
  cidade e nível (o mapa abre-se para quem não o tem, só durante o desafio);
* tipos: **crit** (um recinto da cidade ou um crit criado pelo atleta, N voltas: ganha o
  primeiro a acabar), **sprint** (da partida a um ponto: ganha o primeiro a chegar e o
  desafio acaba aí; quem vem atrás pode acabar e o tempo fica guardado) e **entrega** (o jogo
  escolhe uma loja: o primeiro a chegar fica com o pedido e tem de o entregar com 4,6 ou mais
  de avaliação; se falhar, ganha o seguinte a ter chegado à loja);
* há sempre um vencedor (se só um aparece, ganha esse); o resultado e os dados ficam no
  histórico de cada um.

O XP do desafio é dado pelo jogo de cada atleta, a partir do resultado (`xp`), com um limite
por dia (ver `ergquest.play.online`): ganhar desafios ajuda, mas os mapas abrem-se a jogar.
"""
from __future__ import annotations

import hashlib
import json
import math
import secrets
import threading
import time
from pathlib import Path

NEAR_M = 1000.0
ONLINE_S = 20.0
MIN_WAIT_S = 120.0
NOW_MAX_S = 15 * 60.0              # «ao momento»: no máximo daqui a 15 min
MAX_AHEAD_S = 30 * 24 * 3600.0     # agendados: até 30 dias
NO_SHOW_S = 180.0                  # quem não aparece até 3 min depois da partida fica de fora
CRIT_GRACE_S = 600.0               # depois do vencedor acabar, os outros têm 10 min
SPRINT_MAX_S = 3600.0
DELIVERY_MAX_S = 3600.0
RATING_MIN = 4.6
KINDS = {"crit": "Crit", "sprint": "Sprint", "entrega": "Entrega mais rápida"}
SPORTS = ("bike", "run", "row")
MAX_GROUP = 12
TEXT_MAX = 500
WIN_XP, PLACE_XP, MAX_WIN_XP = 100, 20, 200


class HubError(ValueError):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _pair(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


class Hub:
    def __init__(self, folder: str | Path | None = None, clock=time.time):
        self.folder = Path(folder) if folder else None
        self.clock = clock
        self.lock = threading.RLock()
        self.players: dict[str, dict] = {}
        self.chats: dict[str, list[dict]] = {}
        self.challenges: dict[str, dict] = {}
        self._seq = 0
        self._dirty = False
        if self.folder and (self.folder / "hub.json").exists():
            d = json.loads((self.folder / "hub.json").read_text(encoding="utf-8"))
            self.players = d.get("players", {})
            self.chats = d.get("chats", {})
            self.challenges = d.get("challenges", {})
            self._seq = d.get("seq", 0)

    # ------------------------------------------------------------ guardar
    def save(self) -> None:
        if not self.folder or not self._dirty:
            return
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self.folder / "hub.json.tmp"
            keep = {pid: {k: v for k, v in p.items() if k not in ("x", "y", "z", "heading", "v", "progress")}
                    for pid, p in self.players.items()}
            tmp.write_text(json.dumps({"players": keep, "chats": self.chats, "challenges": self.challenges,
                                       "seq": self._seq}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.folder / "hub.json")
            self._dirty = False

    def _touch(self) -> None:
        self._dirty = True

    # ------------------------------------------------------------ jogadores
    def hello(self, pid: str | None, token: str | None, name: str) -> dict:
        """Entra (ou regista-se, sem id). Devolve o id e, num registo, o segredo a guardar."""
        name = " ".join(str(name or "").split())[:24]
        if len(name) < 2:
            raise HubError("o nome precisa de pelo menos 2 letras")
        with self.lock:
            new_token = None
            if not pid:
                pid, new_token = "a" + secrets.token_hex(6), secrets.token_urlsafe(18)
                self.players[pid] = {"id": pid, "name": name, "token": _hash(new_token), "created": self.clock(),
                                     "open_challenges": True, "open_chat": True}
            else:
                self._auth(pid, token)
            taken = any(p["name"].lower() == name.lower() and q != pid for q, p in self.players.items())
            if taken:
                if new_token:
                    del self.players[pid]
                raise HubError(f"já há um atleta chamado «{name}»: escolhe outro nome")
            self.players[pid]["name"] = name
            self._touch()
            return {"id": pid, "token": new_token, "now": self.clock(), "name": name}

    def _auth(self, pid: str, token: str | None) -> dict:
        p = self.players.get(pid or "")
        if p is None or not token or p.get("token") != _hash(token):
            raise HubError("não te conheço: liga-te outra vez")
        return p

    def _online(self, p: dict) -> bool:
        return self.clock() - p.get("seen", -1e9) <= ONLINE_S

    def _brief(self, p: dict, me: dict | None = None) -> dict:
        d = None
        if me is not None and p.get("city") == me.get("city") and p.get("x") is not None and me.get("x") is not None:
            d = math.hypot(p["x"] - me["x"], p["y"] - me["y"])
        return {"id": p["id"], "name": p["name"], "sport": p.get("sport"), "city": p.get("city"),
                "level": p.get("level"), "online": self._online(p), "d_m": round(d) if d is not None else None,
                "open_challenges": bool(p.get("open_challenges")), "open_chat": bool(p.get("open_chat")),
                "busy": p.get("busy"), "same_sport": me is not None and p.get("sport") == me.get("sport")}

    def nearby(self, pid: str) -> list[dict]:
        me = self.players[pid]
        out = []
        if me.get("x") is None:
            return out
        for p in self.players.values():
            if p["id"] == pid or not self._online(p) or p.get("x") is None or p.get("city") != me.get("city"):
                continue
            if math.hypot(p["x"] - me["x"], p["y"] - me["y"]) <= NEAR_M:
                b = self._brief(p, me)
                b.update({k: p.get(k) for k in ("x", "y", "z", "heading", "v")})     # para o desenhar no mundo
                out.append(b)
        out.sort(key=lambda b: b["d_m"])
        return out

    def search(self, pid: str, token: str, q: str) -> list[dict]:
        me = self._auth(pid, token)
        q = (q or "").strip().lower()
        with self.lock:
            hits = [self._brief(p, me) for p in self.players.values()
                    if p["id"] != pid and (not q or q in p["name"].lower())]
        hits.sort(key=lambda b: (not b["online"], b["name"].lower()))
        return hits[:30]

    def presence(self, pid: str, token: str, d: dict) -> dict:
        """A pergunta de cada segundo: onde estou → quem está perto, mensagens e desafios."""
        with self.lock:
            me = self._auth(pid, token)
            me["seen"] = self.clock()
            for k in ("sport", "city", "level", "busy"):
                if k in d:
                    me[k] = d[k]
            for k in ("x", "y", "z", "heading", "v"):
                me[k] = float(d[k]) if d.get(k) is not None else None
            for k in ("open_challenges", "open_chat"):
                if k in d and bool(d[k]) != me.get(k):
                    me[k] = bool(d[k])
                    self._touch()
            if d.get("progress") is not None:
                me["progress"] = d["progress"]
            self._tick()
            after = float(d.get("after", 0) or 0)
            msgs = [m for key, conv in self.chats.items() if pid in key.split("|") for m in conv
                    if m["at"] > after]
            msgs.sort(key=lambda m: m["at"])
            mine = [self._view(c, pid) for c in self.challenges.values() if self._involved(c, pid)
                    and c["status"] in ("agendado", "a_decorrer")]
            live = None
            for c in self.challenges.values():
                if c["status"] == "a_decorrer" and c["people"].get(pid, {}).get("status") == "aceite":
                    live = {"id": c["id"], "riders": [self._rider(q, c) for q in c["people"]
                                                      if q != pid and q in self.players]}
            week = self.clock() - 7 * 86400
            finished = [c["id"] for c in self.challenges.values() if c["status"] in ("terminado", "cancelado")
                        and c["start_at"] > week and self._in_history(c, pid)]
            return {"now": self.clock(), "nearby": self.nearby(pid), "messages": msgs[-200:],
                    "challenges": mine, "live": live, "finished": finished}

    def _rider(self, q: str, c: dict) -> dict:
        p = self.players[q]
        return {"id": q, "name": p["name"], "sport": p.get("sport"), "x": p.get("x"), "y": p.get("y"), "z": p.get("z"),
                "heading": p.get("heading"),
                "v": p.get("v"), "online": self._online(p), "progress": p.get("progress"),
                "status": c["people"][q]["status"]}

    # ------------------------------------------------------------ conversas
    def send(self, pid: str, token: str, to: str, text: str) -> dict:
        with self.lock:
            me = self._auth(pid, token)
            other = self.players.get(to)
            if other is None:
                raise HubError("esse atleta não existe")
            text = str(text or "").strip()[:TEXT_MAX]
            if not text:
                raise HubError("mensagem vazia")
            if not other.get("open_chat"):
                raise HubError(f"{other['name']} não está aberto a conversas")
            if not me.get("open_chat"):
                raise HubError("tens as conversas fechadas: abre-as para escrever")
            m = {"from": pid, "to": to, "from_name": me["name"], "to_name": other["name"], "text": text,
                 "at": self._stamp()}
            self.chats.setdefault(_pair(pid, to), []).append(m)
            del self.chats[_pair(pid, to)][:-1000]
            self._touch()
            return m

    def _stamp(self) -> float:
        """Um instante único (as mensagens e os eventos ordenam-se por ele)."""
        self._seq += 1
        return round(self.clock(), 3) + self._seq * 1e-6

    def conversation(self, pid: str, token: str, other: str) -> list[dict]:
        with self.lock:
            self._auth(pid, token)
            return list(self.chats.get(_pair(pid, other), []))

    # ------------------------------------------------------------ desafios
    def _in_history(self, c: dict, pid: str) -> bool:
        return c["people"].get(pid, {}).get("status") in ("aceite", "recusou", "sem_resposta", "saiu") or c["creator"] == pid

    def _involved(self, c: dict, pid: str) -> bool:
        return pid in c["people"] and c["people"][pid]["status"] in ("convidado", "aceite") or c["creator"] == pid

    def create(self, pid: str, token: str, spec: dict) -> dict:
        with self.lock:
            me = self._auth(pid, token)
            now = self.clock()
            kind, mode, sport = spec.get("kind"), spec.get("mode", "1v1"), spec.get("sport") or me.get("sport")
            if kind not in KINDS:
                raise HubError("tipo de desafio desconhecido")
            if mode not in ("1v1", "grupo"):
                raise HubError("o desafio é 1 contra 1 ou em grupo")
            if sport not in SPORTS:
                raise HubError("desporto desconhecido")
            when = spec.get("when", "agora")
            start_at = float(spec.get("start_at") or now + MIN_WAIT_S)
            if start_at < now + MIN_WAIT_S - 1:
                raise HubError("os desafios começam pelo menos 2 minutos depois de marcados")
            if when == "agora" and start_at > now + NOW_MAX_S:
                raise HubError("um desafio ao momento começa nos próximos 15 minutos (marca-o como agendado)")
            if start_at > now + MAX_AHEAD_S:
                raise HubError("no máximo com 30 dias de antecedência")
            invited = [q for q in dict.fromkeys(spec.get("invite") or []) if q != pid]
            if mode == "1v1" and len(invited) != 1:
                raise HubError("um 1 contra 1 tem um adversário")
            if len(invited) + 1 > MAX_GROUP:
                raise HubError(f"no máximo {MAX_GROUP} atletas")
            near = {b["id"] for b in self.nearby(pid)}
            for q in invited:
                p = self.players.get(q)
                if p is None:
                    raise HubError("um dos convidados não existe")
                if not p.get("open_challenges"):
                    raise HubError(f"{p['name']} não está aberto a desafios")
                if when == "agora":
                    if q not in near:
                        raise HubError(f"{p['name']} não está perto de ti (ao momento: mesma cidade, até 1 km)")
                    if p.get("sport") != sport:
                        raise HubError(f"{p['name']} não está no mesmo desporto")
            if when == "agora" and me.get("sport") != sport:
                raise HubError("ao momento, o desafio é no desporto em que estás")
            cfg = dict(spec.get("config") or {})
            if kind == "crit":
                laps = int(cfg.get("laps") or 0)
                if not 1 <= laps <= 50:
                    raise HubError("um crit tem entre 1 e 50 voltas")
                if not cfg.get("venue") and not cfg.get("circuit"):
                    raise HubError("escolhe o recinto ou o teu crit")
            elif kind == "sprint":
                if not cfg.get("start") or not cfg.get("finish"):
                    raise HubError("o sprint precisa da partida e da meta")
            elif not cfg.get("start") or not cfg.get("shop"):
                raise HubError("a entrega precisa da partida e da loja")
            self._seq += 1
            cid = f"d{int(now) % 100000:05d}{self._seq}"
            people = {pid: {"name": me["name"], "status": "aceite", "at": now}}
            for q in invited:
                people[q] = {"name": self.players[q]["name"], "status": "convidado", "at": now}
            c = {"id": cid, "kind": kind, "mode": mode, "sport": sport, "city": spec.get("city") or me.get("city") or "lisboa",
                 "when": when, "creator": pid, "creator_name": me["name"], "created": now, "start_at": start_at,
                 "title": str(spec.get("title") or "")[:60], "config": cfg, "open": mode == "grupo" and bool(spec.get("open")),
                 "people": people, "status": "agendado", "events": [], "holder": None, "result": None}
            self.challenges[cid] = c
            self._touch()
            return self._view(c, pid)

    def _get(self, cid: str) -> dict:
        c = self.challenges.get(cid)
        if c is None:
            raise HubError("desafio desconhecido")
        return c

    def respond(self, pid: str, token: str, cid: str, accept: bool) -> dict:
        with self.lock:
            self._auth(pid, token)
            c = self._get(cid)
            person = c["people"].get(pid)
            if person is None or person["status"] not in ("convidado", "aceite", "recusou"):
                raise HubError("não estás convidado para este desafio")
            if c["status"] != "agendado":
                raise HubError("este desafio já começou ou acabou")
            person["status"], person["at"] = ("aceite" if accept else "recusou"), self.clock()
            if not accept and c["mode"] == "1v1":
                c["status"], c["result"] = "cancelado", {"reason": f"{person['name']} recusou"}
            self._touch()
            return self._view(c, pid)

    def join(self, pid: str, token: str, cid: str) -> dict:
        with self.lock:
            me = self._auth(pid, token)
            c = self._get(cid)
            if c["status"] != "agendado":
                raise HubError("este desafio já começou ou acabou")
            if pid not in c["people"] and not c["open"]:
                raise HubError("este desafio é só por convite")
            if sum(1 for p in c["people"].values() if p["status"] == "aceite") >= MAX_GROUP:
                raise HubError("o desafio está cheio")
            c["people"][pid] = {"name": me["name"], "status": "aceite", "at": self.clock()}
            self._touch()
            return self._view(c, pid)

    def leave(self, pid: str, token: str, cid: str) -> dict:
        with self.lock:
            self._auth(pid, token)
            c = self._get(cid)
            person = c["people"].get(pid)
            if person is None:
                raise HubError("não estás neste desafio")
            if c["status"] == "agendado":
                if pid == c["creator"]:
                    c["status"], c["result"] = "cancelado", {"reason": "quem marcou cancelou"}
                else:
                    person["status"] = "saiu"
                    if c["mode"] == "1v1":
                        c["status"], c["result"] = "cancelado", {"reason": f"{person['name']} saiu"}
            elif c["status"] == "a_decorrer":
                self._event(c, pid, {"type": "desistiu"})
            self._touch()
            return self._view(c, pid)

    def invite(self, pid: str, token: str, cid: str, who: str) -> dict:
        with self.lock:
            self._auth(pid, token)
            c = self._get(cid)
            if c["status"] != "agendado" or c["mode"] != "grupo" or c["people"].get(pid, {}).get("status") != "aceite":
                raise HubError("só se convida para um desafio de grupo marcado em que estás")
            p = self.players.get(who)
            if p is None or not p.get("open_challenges"):
                raise HubError("esse atleta não está aberto a desafios")
            c["people"].setdefault(who, {"name": p["name"], "status": "convidado", "at": self.clock()})
            self._touch()
            return self._view(c, pid)

    def event(self, pid: str, token: str, cid: str, ev: dict) -> dict:
        """O que acontece no desafio: chegou (sprint), volta/fim (crit), recolha/entregue (entrega), desistiu."""
        with self.lock:
            self._auth(pid, token)
            c = self._get(cid)
            self._tick()
            if c["people"].get(pid, {}).get("status") != "aceite":
                raise HubError("não estás neste desafio")
            if c["status"] == "agendado":
                raise HubError("o desafio ainda não começou")
            if c["status"] == "cancelado":
                raise HubError("o desafio foi cancelado")
            out = self._late(c, pid, ev) if c["status"] == "terminado" else self._event(c, pid, ev)
            self._touch()
            return {"challenge": self._view(c, pid), **out}

    def _event(self, c: dict, pid: str, ev: dict) -> dict:
        typ = ev.get("type")
        t = float(ev["t"]) if ev.get("t") is not None else self.clock() - c["start_at"]
        e = {"pid": pid, "name": c["people"][pid]["name"], "type": typ, "t": round(t, 2), "at": self._stamp()}
        for k in ("lap", "rating", "stars", "distance_m", "laps", "detail"):
            if k in ev:
                e[k] = ev[k]
        if any(x["pid"] == pid and x["type"] in ("chegou", "fim", "entregue", "desistiu", "falhou") for x in c["events"]) \
                and typ in ("chegou", "fim", "entregue", "desistiu", "falhou", "recolha"):
            return {"ignored": True}
        out: dict = {}
        if typ == "recolha":
            if c["kind"] != "entrega":
                raise HubError("só há recolhas nas entregas")
            if any(x["pid"] == pid and x["type"] == "recolha" for x in c["events"]):
                return {"granted": c["holder"] == pid}
            c["events"].append(e)
            if c["holder"] is None and c["status"] == "a_decorrer":
                c["holder"] = pid
                out["granted"] = True
            else:
                out["granted"] = False
            return out
        if typ not in ("chegou", "volta", "fim", "entregue", "desistiu", "falhou"):
            raise HubError("evento desconhecido")
        if typ == "entregue" and c["holder"] != pid:
            raise HubError("o pedido não é teu")
        c["events"].append(e)
        self._resolve(c)
        return out

    # ------------------------------------------------------------ o relógio do desafio
    def _tick(self) -> None:
        now = self.clock()
        for c in self.challenges.values():
            if c["status"] == "agendado" and now >= c["start_at"]:
                going = [q for q, p in c["people"].items() if p["status"] == "aceite"]
                if len(going) < 2:
                    c["status"], c["result"] = "cancelado", {"reason": "não houve adversários a tempo"}
                else:
                    c["status"] = "a_decorrer"
                    for q, p in c["people"].items():
                        if p["status"] == "convidado":
                            p["status"] = "sem_resposta"
                self._touch()
            elif c["status"] == "a_decorrer":
                self._resolve(c)

    def _seen_since_start(self, c: dict, q: str) -> bool:
        p = self.players.get(q, {})
        return p.get("seen", -1e9) >= c["start_at"] - 60

    def _resolve(self, c: dict) -> None:
        if c["status"] != "a_decorrer":
            return
        now, t = self.clock(), self.clock() - c["start_at"]
        going = [q for q, p in c["people"].items() if p["status"] == "aceite"]
        ev = c["events"]
        out = {x["pid"] for x in ev if x["type"] in ("desistiu", "falhou")}
        if t > NO_SHOW_S:
            out |= {q for q in going if not self._seen_since_start(c, q)}
        alive = [q for q in going if q not in out]
        done_by = {}
        if c["kind"] == "sprint":
            arrivals = sorted((x for x in ev if x["type"] == "chegou"), key=lambda x: (x["t"], x["at"]))
            if arrivals:
                return self._finish(c, arrivals[0]["pid"], "chegou primeiro")
            if len(alive) == 1 and t > 0:
                return self._finish(c, alive[0], "os outros desistiram")
            if t > SPRINT_MAX_S:
                return self._finish(c, self._leader(c, alive or going), "o tempo acabou")
        elif c["kind"] == "crit":
            fins = sorted((x for x in ev if x["type"] == "fim"), key=lambda x: (x["t"], x["at"]))
            for x in fins:
                done_by.setdefault(x["pid"], x)
            if fins and (all(q in done_by for q in alive) or now - fins[0]["at"] > CRIT_GRACE_S):
                return self._finish(c, fins[0]["pid"], "acabou as voltas primeiro")
            if not fins and len(alive) == 1 and t > 0:
                return self._finish(c, alive[0], "os outros desistiram")
            if not fins and t > 3 * SPRINT_MAX_S:
                return self._finish(c, self._leader(c, alive or going), "o tempo acabou")
        else:
            claims = [x["pid"] for x in sorted((x for x in ev if x["type"] == "recolha"), key=lambda x: x["at"])]
            delivered = next((x for x in ev if x["type"] == "entregue"), None)
            holder = c["holder"]
            failed = holder is not None and (holder in out or (delivered is not None and (delivered.get("rating") or 0) < RATING_MIN)
                                             or t > DELIVERY_MAX_S)
            if delivered is not None and (delivered.get("rating") or 0) >= RATING_MIN:
                return self._finish(c, holder, f"entregou com {delivered['rating']:.1f}".replace(".", ","))
            if failed:
                nxt = [q for q in claims if q != holder] + [q for q in going if q != holder and q not in claims]
                why = "a entrega ficou abaixo de 4,6" if delivered is not None else "não entregou"
                return self._finish(c, nxt[0] if nxt else holder, f"{c['people'][holder]['name']} {why}")
            if holder is None and len(alive) == 1 and t > 0:
                return self._finish(c, alive[0], "os outros desistiram")
            if holder is None and t > DELIVERY_MAX_S:
                return self._finish(c, self._leader(c, alive or going), "o tempo acabou")

    def _leader(self, c: dict, who: list[str]) -> str:
        """Sem ninguém a acabar: quem foi mais longe (o progresso que cada jogo manda)."""
        def prog(q):
            p = self.players.get(q, {}).get("progress") or {}
            return float(p.get("d", 0) or 0) if p.get("cid") == c["id"] else 0.0
        return max(who, key=lambda q: (prog(q), -c["people"][q]["at"]))

    def _finish(self, c: dict, winner: str, why: str) -> None:
        going = [q for q, p in c["people"].items() if p["status"] == "aceite"]
        ev = c["events"]
        key = {"sprint": "chegou", "crit": "fim", "entrega": "entregue"}[c["kind"]]
        times = {}
        for x in sorted((x for x in ev if x["type"] == key), key=lambda x: (x["t"], x["at"])):
            times.setdefault(x["pid"], x)
        gone = {x["pid"] for x in ev if x["type"] in ("desistiu", "falhou")}
        gone |= {q for q in going if not self._seen_since_start(c, q)}           # não apareceu
        if c["kind"] == "entrega" and c.get("holder") and c["holder"] != winner:
            gone.add(c["holder"])                                                # ficou com o pedido e falhou
        times = {q: x for q, x in times.items() if q not in gone or q == winner}
        rest = [q for q in going if q != winner and q not in times]
        order = [winner] + [q for q in times if q != winner] + [q for q in rest if q not in gone] + [q for q in rest if q in gone]
        ranking = []
        for i, q in enumerate(order):
            x = times.get(q)
            ranking.append({"pid": q, "name": c["people"][q]["name"], "place": i + 1,
                            "t": x["t"] if x else None, "rating": x.get("rating") if x else None,
                            "out": q in gone and q != winner, "finished": x is not None})
        n = len(going)
        xp = {q: 0 for q in going}
        xp[winner] = min(MAX_WIN_XP, WIN_XP + PLACE_XP * max(0, n - 2))
        for r in ranking[1:]:
            if not r["out"]:
                xp[r["pid"]] = PLACE_XP                                          # esteve lá e não desistiu
        c["status"] = "terminado"
        c["result"] = {"winner": winner, "winner_name": c["people"][winner]["name"], "reason": why,
                       "ranking": ranking, "xp": xp, "ended_at": self.clock()}
        self._touch()

    def _late(self, c: dict, pid: str, ev: dict) -> dict:
        """Um tempo depois do fim oficial (o sprint acaba no primeiro, mas os outros podem acabar a rota):
        fica guardado na classificação, para análise."""
        if ev.get("type") in ("chegou", "fim"):
            row = next((r for r in c["result"]["ranking"] if r["pid"] == pid), None)
            if row is not None and row["t"] is None and ev.get("t") is not None:
                row["t"], row["finished"], row["late"] = round(float(ev["t"]), 2), True, True
                c["events"].append({"pid": pid, "name": row["name"], "type": ev.get("type", "chegou"),
                                    "t": row["t"], "at": self._stamp(), "late": True})
                rest = sorted((r for r in c["result"]["ranking"][1:]), key=lambda r: (r["t"] is None, r["t"] or 0))
                c["result"]["ranking"] = [c["result"]["ranking"][0]] + rest
                for i, r in enumerate(c["result"]["ranking"]):
                    r["place"] = i + 1
                self._touch()
        return {"late": True}

    # ------------------------------------------------------------ listas
    def _view(self, c: dict, pid: str) -> dict:
        v = {k: c[k] for k in ("id", "kind", "mode", "sport", "city", "when", "creator", "creator_name", "created",
                               "start_at", "title", "config", "open", "status", "holder", "result")}
        v["kind_name"] = KINDS[c["kind"]]
        v["people"] = [{"id": q, **p} for q, p in c["people"].items()]
        v["me"] = c["people"].get(pid, {}).get("status")
        v["events"] = c["events"][-100:]
        v["holder_name"] = c["people"][c["holder"]]["name"] if c.get("holder") else None
        return v

    def listing(self, pid: str, token: str) -> dict:
        with self.lock:
            me = self._auth(pid, token)
            self._tick()
            mine, invites, open_, history = [], [], [], []
            for c in sorted(self.challenges.values(), key=lambda c: c["start_at"]):
                st = c["people"].get(pid, {}).get("status")
                if c["status"] in ("terminado", "cancelado"):
                    if self._in_history(c, pid):
                        history.append(self._view(c, pid))
                elif st == "convidado":
                    invites.append(self._view(c, pid))
                elif st == "aceite":
                    mine.append(self._view(c, pid))
                elif c["open"] and c["status"] == "agendado" and c["city"] == me.get("city") and st is None:
                    open_.append(self._view(c, pid))
            history.sort(key=lambda c: -c["start_at"])
            return {"now": self.clock(), "mine": mine, "invites": invites, "open": open_, "history": history[:100]}
