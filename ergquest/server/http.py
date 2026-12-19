"""O servidor online por HTTP (JSON): `python -m ergquest.server`.

Cada pedido é um POST com {"id", "token", ...}; a resposta é {"ok": true, "result": ...} ou
{"error": "..."}. Guarda o estado em `hub.json` (de 5 em 5 s, se mudou).
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .hub import Hub, HubError

MAX_BODY = 512 * 1024


def _routes(h: Hub) -> dict:
    a = lambda d: (d.get("id"), d.get("token"))
    return {
        "/hub/ola": lambda d: h.hello(d.get("id"), d.get("token"), d.get("name", "")),
        "/hub/presenca": lambda d: h.presence(*a(d), d),
        "/hub/procurar": lambda d: h.search(*a(d), d.get("q", "")),
        "/hub/enviar": lambda d: h.send(*a(d), d.get("to", ""), d.get("text", "")),
        "/hub/conversa": lambda d: h.conversation(*a(d), d.get("with", "")),
        "/hub/desafios": lambda d: h.listing(*a(d)),
        "/hub/desafio/criar": lambda d: h.create(*a(d), d.get("spec") or {}),
        "/hub/desafio/responder": lambda d: h.respond(*a(d), d.get("cid", ""), bool(d.get("accept"))),
        "/hub/desafio/entrar": lambda d: h.join(*a(d), d.get("cid", "")),
        "/hub/desafio/sair": lambda d: h.leave(*a(d), d.get("cid", "")),
        "/hub/desafio/convidar": lambda d: h.invite(*a(d), d.get("cid", ""), d.get("who", "")),
        "/hub/desafio/evento": lambda d: h.event(*a(d), d.get("cid", ""), d.get("event") or {}),
    }


def make_handler(hub: Hub):
    routes = _routes(hub)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                return self._json({"ergquest": "servidor online", "now": hub.clock(), "players": len(hub.players)})
            return self._json({"error": "não existe"}, 404)

        def do_POST(self):
            fn = routes.get(self.path)
            if fn is None:
                return self._json({"error": "não existe"}, 404)
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._json({"error": "pedido grande demais"}, 413)
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
                return self._json({"ok": True, "result": fn(d)})
            except HubError as err:
                return self._json({"error": str(err)}, 400)
            except (ValueError, TypeError, KeyError) as err:
                return self._json({"error": f"pedido inválido: {err}"}, 400)

    return Handler


def serve_hub(hub: Hub, port: int = 8790, host: str = "0.0.0.0") -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), make_handler(hub))
    stop = threading.Event()

    def saver():
        while not stop.wait(5.0):
            hub.save()

    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    threading.Thread(target=saver, daemon=True).start()
    httpd.stop_saver = stop
    return httpd
