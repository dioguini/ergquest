"""A ligação do jogo ao servidor online (`python -m ergquest.server`).

Guarda em ~/ErgQuest:

* `online.json` — o servidor, a identidade (id + segredo), o nome, se estás aberto a desafios e a
  conversas, os desafios cujo XP já foi dado e o XP de desafios ganho por dia;
* `conversas.json` — a tua cópia das conversas (o servidor guarda-as para os dois);
* `desafios.json` — o teu histórico de desafios: a classificação, os tempos e os teus dados.

O jogo pergunta ao servidor a cada segundo (`sync`): manda onde estás e recebe quem está perto,
as mensagens novas e os desafios. Os eventos de um desafio (chegada, voltas, recolha, entrega)
vão numa fila (`queue`) que se esvazia no `sync` seguinte, para não parar o jogo à espera da rede.

**XP dos desafios**: o vencedor recebe 100 (mais 20 por cada adversário além do primeiro, até
200) e quem acaba recebe 20 — mas, por dia, só contam até `DAILY_XP` de desafios. Os mapas
abrem-se sobretudo a jogar (entregas, serviços, treinos): só com desafios, levaria muito tempo.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

DAILY_XP = 200
DEFAULT_PORT = 8790
SYNC_S = 1.0
TIMEOUT_S = 4.0


class OnlineError(ValueError):
    pass


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def server_url(text: str) -> str:
    """«192.168.1.20» → «http://192.168.1.20:8790»."""
    u = (text or "").strip().rstrip("/")
    if not u:
        raise OnlineError("indica o endereço do servidor")
    if "://" not in u:
        u = "http://" + u
    host = u.split("://", 1)[1]
    if ":" not in host.split("/")[0]:
        u = u + f":{DEFAULT_PORT}"
    return u


def http_post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            return json.loads(err.read() or b"{}")
        except ValueError:
            return {"error": f"o servidor respondeu {err.code}"}
    except (urllib.error.URLError, OSError, ValueError) as err:
        raise OnlineError(f"sem ligação ao servidor ({getattr(err, 'reason', err)})") from None


class OnlineClient:
    def __init__(self, home: str | Path, clock=time.time, post=http_post):
        self.home = Path(home)
        self.clock = clock
        self.post = post
        self.lock = threading.RLock()
        self.cfg_path = self.home / "online.json"
        self.chat_path = self.home / "conversas.json"
        self.hist_path = self.home / "desafios.json"
        self.cfg: dict = {"server": "", "id": None, "token": None, "name": "", "open_challenges": True,
                          "open_chat": True, "on": False, "applied": [], "xp_days": {}, "read": {}}
        self.cfg.update(_load(self.cfg_path, {}))
        self.chats: dict[str, list[dict]] = _load(self.chat_path, {})
        self.history: dict = _load(self.hist_path, {"challenges": {}, "mine": {}})
        self.history.setdefault("challenges", {})
        self.history.setdefault("mine", {})
        self.nearby: list[dict] = []
        self.challenges: dict[str, dict] = {}       # agendados e a decorrer em que estou (do servidor)
        self.live: dict | None = None
        self.offset = 0.0                           # relógio do servidor − o meu
        self.error: str | None = None
        self.last_ok: float | None = None
        self.outbox: list[dict] = []
        self.replies: dict[str, dict] = {}          # cid → resposta ao último evento (a recolha diz se é tua)
        self.notes: list[str] = []                  # avisos para o ecrã («Fulano desafiou-te»)
        self._seen_invites: set[str] = set()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------ identidade
    @property
    def connected(self) -> bool:
        return bool(self.cfg.get("on") and self.cfg.get("server") and self.cfg.get("id") and self.cfg.get("token"))

    @property
    def me(self) -> str | None:
        return self.cfg.get("id")

    def server_now(self) -> float:
        return self.clock() + self.offset

    def save(self) -> None:
        with self.lock:
            _save(self.cfg_path, self.cfg)

    def _call(self, path: str, body: dict | None = None, auth: bool = True):
        url = self.cfg.get("server")
        if not url:
            raise OnlineError("ainda não escolheste o servidor online")
        d = dict(body or {})
        if auth:
            if not self.cfg.get("id"):
                raise OnlineError("ainda não te ligaste ao servidor online")
            d.update(id=self.cfg["id"], token=self.cfg["token"])
        t0 = self.clock()
        res = self.post(url + path, d)
        if "error" in res:
            raise OnlineError(res["error"])
        out = res.get("result")
        if isinstance(out, dict) and "now" in out:
            self.offset = float(out["now"]) - (t0 + self.clock()) / 2
        return out

    def connect(self, server: str, name: str) -> dict:
        """Liga-te (na primeira vez, regista-te com este nome)."""
        url = server_url(server)
        with self.lock:
            same = url == self.cfg.get("server") and self.cfg.get("id")
            self.cfg["server"] = url
            body = {"name": name}
            if same:
                body.update(id=self.cfg["id"], token=self.cfg["token"])
            res = self._call("/hub/ola", body, auth=False)
            self.cfg.update(id=res["id"], name=res["name"], on=True)
            if res.get("token"):
                self.cfg["token"] = res["token"]
            self.error = None
            self.save()
            return self.view()

    def disconnect(self) -> None:
        with self.lock:
            self.cfg["on"] = False
            self.nearby, self.challenges, self.live = [], {}, None
            self.save()

    def set_open(self, open_challenges: bool | None = None, open_chat: bool | None = None) -> dict:
        with self.lock:
            if open_challenges is not None:
                self.cfg["open_challenges"] = bool(open_challenges)
            if open_chat is not None:
                self.cfg["open_chat"] = bool(open_chat)
            self.save()
            return self.view()

    # ------------------------------------------------------------ cada segundo
    def queue(self, cid: str, event: dict) -> None:
        with self.lock:
            self.outbox.append({"cid": cid, "event": dict(event)})

    def sync(self, presence: dict) -> dict | None:
        """Esvazia a fila de eventos e pergunta ao servidor (onde estou → o que há de novo)."""
        if not self.connected:
            return None
        try:
            with self.lock:
                pending = list(self.outbox)
            for item in pending:
                try:
                    res = self._call("/hub/desafio/evento", {"cid": item["cid"], "event": item["event"]})
                    self._keep(res.get("challenge"))
                    self.replies[item["cid"]] = {**res, "type": item["event"].get("type")}
                except OnlineError as err:
                    if str(err).startswith("sem ligação"):
                        raise
                    self.replies[item["cid"]] = {"error": str(err), "type": item["event"].get("type")}
                with self.lock:
                    self.outbox.remove(item)
            after = max((m["at"] for conv in self.chats.values() for m in conv), default=0)
            body = {**presence, "after": after, "open_challenges": self.cfg["open_challenges"],
                    "open_chat": self.cfg["open_chat"]}
            res = self._call("/hub/presenca", body)
        except OnlineError as err:
            self.error = str(err)
            return None
        with self.lock:
            self.error, self.last_ok = None, self.clock()
            self.nearby = res.get("nearby", [])
            self.live = res.get("live")
            self.challenges = {c["id"]: c for c in res.get("challenges", [])}
            for c in self.challenges.values():
                if c.get("me") == "convidado" and c["id"] not in self._seen_invites:
                    self._seen_invites.add(c["id"])
                    self.notes.append(f"⚔ {c['creator_name']} desafiou-te: {c['kind_name']} "
                                      f"({'ao momento' if c['when'] == 'agora' else 'agendado'})")
            if res.get("messages"):
                self._merge(res["messages"])
            missing = [cid for cid in res.get("finished", []) if cid not in self.history["challenges"]]
        if missing:
            try:
                self.listing()
            except OnlineError:
                pass
        return res

    def _merge(self, msgs: list[dict]) -> None:
        me, changed = self.me, False
        for m in msgs:
            other = m["to"] if m["from"] == me else m["from"]
            conv = self.chats.setdefault(other, [])
            if not any(abs(x["at"] - m["at"]) < 1e-9 and x["from"] == m["from"] for x in conv):
                conv.append(m)
                changed = True
                if m["from"] != me:
                    self.notes.append(f"💬 {m['from_name']}: {m['text'][:60]}")
        if changed:
            for conv in self.chats.values():
                conv.sort(key=lambda m: m["at"])
                del conv[:-1000]
            _save(self.chat_path, self.chats)

    def _keep(self, c: dict | None) -> None:
        """Um desafio acabado vai para o histórico local (com a classificação e os eventos)."""
        if not c:
            return
        with self.lock:
            if c["status"] in ("terminado", "cancelado"):
                self.history["challenges"][c["id"]] = c
                self.challenges.pop(c["id"], None)
                _save(self.hist_path, self.history)
            elif c.get("me") in ("aceite", "convidado"):
                self.challenges[c["id"]] = c

    def keep_mine(self, cid: str, data: dict) -> None:
        """Os meus dados de um desafio (distância, tempo, potência, a atividade gravada)."""
        with self.lock:
            self.history["mine"][cid] = data
            _save(self.hist_path, self.history)

    def drain_notes(self) -> list[str]:
        with self.lock:
            out, self.notes = self.notes, []
            return out

    # ------------------------------------------------------------ XP
    def xp_to_apply(self) -> list[tuple[dict, int]]:
        """Os desafios acabados com XP para mim ainda por dar (com o limite do dia)."""
        out = []
        with self.lock:
            day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
            used = int(self.cfg["xp_days"].get(day, 0))
            for c in sorted(self.history["challenges"].values(), key=lambda c: c["start_at"]):
                if c["id"] in self.cfg["applied"] or c["status"] != "terminado":
                    continue
                xp = int((c.get("result") or {}).get("xp", {}).get(self.me, 0))
                give = max(0, min(xp, DAILY_XP - used))
                used += give
                self.cfg["applied"].append(c["id"])
                out.append((c, give))
            if out:
                self.cfg["xp_days"] = {d: v for d, v in self.cfg["xp_days"].items() if d >= day} | {day: used}
                del self.cfg["applied"][:-500]
                self.save()
        return out

    # ------------------------------------------------------------ conversas
    def send(self, to: str, text: str) -> dict:
        m = self._call("/hub/enviar", {"to": to, "text": text})
        with self.lock:
            self._merge([m])
        return m

    def conversation(self, other: str) -> list[dict]:
        try:
            msgs = self._call("/hub/conversa", {"with": other})
            with self.lock:
                self._merge(msgs)
        except OnlineError as err:
            self.error = str(err)
        with self.lock:
            conv = list(self.chats.get(other, []))
            if conv:
                self.cfg["read"][other] = conv[-1]["at"]
                self.save()
            return conv

    def unread(self) -> dict[str, int]:
        me, read = self.me, self.cfg.get("read", {})
        return {o: n for o, conv in self.chats.items()
                if (n := sum(1 for m in conv if m["from"] != me and m["at"] > read.get(o, 0)))}

    def conversations(self) -> list[dict]:
        un = self.unread()
        out = []
        for other, conv in self.chats.items():
            if conv:
                last = conv[-1]
                name = last["to_name"] if last["from"] == self.me else last["from_name"]
                out.append({"id": other, "name": name, "last": last["text"][:80], "at": last["at"],
                            "unread": un.get(other, 0)})
        out.sort(key=lambda c: -c["at"])
        return out

    # ------------------------------------------------------------ desafios
    def search(self, q: str) -> list[dict]:
        return self._call("/hub/procurar", {"q": q})

    def listing(self) -> dict:
        res = self._call("/hub/desafios")
        for c in res.get("history", []):
            self._keep(c)
        with self.lock:
            for c in res.get("mine", []) + res.get("invites", []):
                self.challenges[c["id"]] = c
            hist = sorted(self.history["challenges"].values(), key=lambda c: -c["start_at"])[:100]
            for c in hist:
                c["mine_data"] = self.history["mine"].get(c["id"])
        return {**res, "history": hist}

    def create(self, spec: dict) -> dict:
        c = self._call("/hub/desafio/criar", {"spec": spec})
        self._keep(c)
        return c

    def act(self, what: str, cid: str, **extra) -> dict:
        path = {"responder": "/hub/desafio/responder", "entrar": "/hub/desafio/entrar",
                "sair": "/hub/desafio/sair", "convidar": "/hub/desafio/convidar"}[what]
        c = self._call(path, {"cid": cid, **extra})
        self._keep(c)
        return c

    # ------------------------------------------------------------ ecrã
    def view(self) -> dict:
        with self.lock:
            return {"server": self.cfg.get("server"), "name": self.cfg.get("name"), "id": self.me,
                    "on": self.connected, "error": self.error, "registered": bool(self.cfg.get("id")),
                    "open_challenges": self.cfg["open_challenges"], "open_chat": self.cfg["open_chat"],
                    "daily_xp": DAILY_XP, "offset_ms": round(self.offset * 1000),
                    "xp_today": int(self.cfg["xp_days"].get(time.strftime("%Y-%m-%d", time.localtime(self.clock())), 0))}

    # ------------------------------------------------------------ o fio de fundo
    def start(self, step) -> None:
        """Chama `step()` a cada segundo (o jogo faz a presença e trata das respostas)."""
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def loop():
            while not self._stop.wait(SYNC_S):
                try:
                    step()
                except Exception as err:                          # a rede nunca deita o jogo abaixo
                    self.error = f"erro: {err}"

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
