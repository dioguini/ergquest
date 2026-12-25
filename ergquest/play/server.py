"""Servidor local do jogo (só em 127.0.0.1): a página 3D, o mundo e o banco de testes.

* `/` — o jogo; `/aparelhos` — o banco de testes (ligar o rolo, a banda, os pedais);
  `/treinos` — o construtor de treinos.
* `/api/jogo/...` — o jogo; o resto da API é a do banco de testes.
"""
from __future__ import annotations

import gzip
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from ..bench.server import PAGE as BENCH_PAGE
from ..bench.server import make_handler
from .game import Game
from .tempo import Weather
from .world import DATA

VIDA_FILE = DATA / "lisboa-vida.json.gz"         # os elétricos, os ascensores e os cacilheiros (tools/build_vida.py)

HERE = Path(__file__).parent
STATIC = {"three.module.min.js": "text/javascript; charset=utf-8",
          "graficos.js": "text/javascript; charset=utf-8", "transito.js": "text/javascript; charset=utf-8",
          "pedidos.js": "text/javascript; charset=utf-8",
          "pose.js": "text/javascript; charset=utf-8", "som.js": "text/javascript; charset=utf-8",
          "vida.js": "text/javascript; charset=utf-8", "veiculos.js": "text/javascript; charset=utf-8",
          "paredes.js": "text/javascript; charset=utf-8", "imagem.js": "text/javascript; charset=utf-8",
          "fachadas.js": "text/javascript; charset=utf-8", "arvores.js": "text/javascript; charset=utf-8",
          "carros.js": "text/javascript; charset=utf-8", "corpo.js": "text/javascript; charset=utf-8",
          **{f"tex/{p.name}": "image/webp" for p in (HERE / "static" / "tex").glob("*.webp")}}      # fotografias de materiais
CACHED = {"three.module.min.js"}                 # o three.js não muda; o resto relê-se sempre (atualizações)


def make_game_handler(game: Game):
    Base = make_handler(game.bench)
    weather = game.weather or Weather()       # o tempo real (Open-Meteo), com cache

    class Handler(Base):
        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path in ("/", "/index.html", "/jogo"):
                return self._send(200, (HERE / "jogo.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/aparelhos":
                return self._send(200, BENCH_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if url.path.startswith("/static/"):
                name = url.path[8:]
                if name not in STATIC:
                    return self._send(404, b"", "text/plain")
                body = (HERE / "static" / name).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", STATIC[name])
                self.send_header("Cache-Control", "max-age=86400" if name in CACHED else "no-cache")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if url.path == "/api/jogo/state":
                return self._json(game.state(q.get("sport")))
            if url.path == "/api/jogo/profile":
                return self._json({"profile": game.profile()})
            if url.path == "/api/jogo/places":
                if not game.ready:
                    return self._json({"loading": True, "places": []})
                sport = q.get("sport", "bike")
                if sport not in ("bike", "run", "row"):
                    return self._json({"error": "modalidade desconhecida"}, 400)
                return self._json({"loading": False, "places": game.places(sport)})
            if url.path == "/api/jogo/opcoes":
                return self._json(game.options_view())
            if url.path == "/api/jogo/guia":
                return self._json(game.guide_view())
            if url.path == "/api/jogo/venues":
                if not game.ready:
                    return self._json({"loading": True, "venues": []})
                return self._json({"venues": game.venues(q.get("sport", "bike"))})
            if url.path == "/api/jogo/circuit":
                try:
                    return self._json(game.circuit(q["id"]).view())
                except Exception as err:
                    return self._json({"error": str(err)}, 400)
            if url.path == "/api/jogo/segmentos":
                if not game.ready:
                    return self._json({"loading": True, "segments": [], "venues": []})
                return self._json(game.segments_view(q.get("sport")))
            if url.path == "/api/jogo/rotas":
                if not game.ready:
                    return self._json({"loading": True, "routes": []})
                return self._json(game.routes_view(q.get("sport")))
            if url.path == "/api/jogo/ranking":
                try:
                    return self._json(game.ranking_table(q.get("id", ""), q.get("cat") or None))
                except Exception as err:
                    return self._json({"error": str(err)}, 400)
            if url.path == "/api/jogo/volta":
                if not game.ready:
                    return self._json({"loading": True, "tour": None})
                return self._json(game.tour_view(q.get("sport")))
            if url.path == "/api/jogo/analise":
                return self._json(game.climbs_view(q.get("sport") or None))
            if url.path == "/api/jogo/categorias":
                return self._json(game.categories_view())
            if url.path == "/api/jogo/rota/mapa":
                try:
                    return self._json(game.route_map(q.get("id", "")))
                except Exception as err:
                    return self._json({"error": str(err)}, 400)
            if url.path == "/api/jogo/corridas":
                try:
                    return self._json(game.race_options(q.get("venue") or None))
                except Exception as err:
                    return self._json({"error": str(err)}, 400)
            if url.path == "/api/jogo/limiares":
                return self._json(game.thresholds_view())
            if url.path == "/api/jogo/plano":
                return self._json(game.coach_view())
            if url.path == "/api/jogo/ginasio":
                return self._json(game.gym_view())
            if url.path == "/api/jogo/atividades":
                return self._json(game.activities.list(game.athlete().ftp_w))
            if url.path == "/api/jogo/atividade":
                try:
                    return self._json(game.activities.detail(q.get("id", "")))
                except KeyError:
                    return self._json({"error": "atividade não encontrada"}, 404)
            if url.path == "/api/jogo/atividade.fit":
                try:
                    p = game.activities.path(q.get("id", ""))
                except KeyError:
                    return self._send(404, b"", "text/plain")
                body = p.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.ant.fit")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(p.name))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if url.path == "/api/jogo/rota.gpx":
                try:
                    name, text = game.route_gpx(q.get("id", ""))
                except ValueError as err:
                    return self._json({"error": str(err)}, 404)
                body = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/gpx+xml; charset=utf-8")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if url.path == "/api/jogo/vida":
                body = gzip.decompress(VIDA_FILE.read_bytes()) if VIDA_FILE.exists() else b'{"lines": []}'
                return self._send(200, body, "application/json; charset=utf-8")
            if url.path == "/api/jogo/pedido":
                try:
                    return self._json(game.job_summary(q.get("id", "")))
                except ValueError as err:
                    return self._json({"error": str(err)}, 404)
            if url.path == "/api/clientes":
                return self._json(game.clients_view())
            if url.path == "/api/turnos":
                return self._json(game.shift_log.view())
            if url.path == "/api/jogo/tempo":
                return self._json(weather.now())
            if url.path == "/api/jogo/workouts":
                return self._json({"workouts": game.workouts(q.get("sport", "bike"))})
            if url.path in ("/api/bots/opcoes", "/api/bots/historico", "/api/estatisticas", "/api/aerobia"):
                try:
                    if url.path == "/api/bots/opcoes":
                        return self._json(game.bots_options(q.get("sport")))
                    if url.path == "/api/bots/historico":
                        return self._json(game.bots_history())
                    if url.path == "/api/aerobia":
                        return self._json(game.aerobic_view())
                    return self._json(game.stats_view())
                except Exception as err:
                    return self._json({"error": str(err)}, 400)
            if url.path == "/api/conquistas":
                return self._json(game.achievements_view())
            if url.path == "/api/diagnostico":
                return self._json(game.diag_view())
            if url.path == "/api/diagnostico/relatorio":
                try:
                    return self._json(game.diag.report(q.get("id", "")))
                except ValueError as err:
                    return self._json({"error": str(err)}, 404)
            if url.path in ("/api/diagnostico/zip", "/api/testes/tudo.zip"):
                try:
                    if url.path == "/api/testes/tudo.zip":
                        body, name = game.tests_bundle(), "ergquest-testes.zip"
                    else:
                        body, name = game.diag.zip_bytes(q.get("id", "")), f"diagnostico-{q.get('id', '')}.zip"
                except ValueError as err:
                    return self._json({"error": str(err)}, 404)
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if url.path == "/api/online":
                return self._json(game.online_view())
            if url.path.startswith("/api/online/"):
                try:
                    if url.path == "/api/online/conversa":
                        return self._json(game.online_conversation(q.get("com", "")))
                    if url.path == "/api/online/conversas":
                        return self._json({"conversations": game.online_conversations()})
                    if url.path == "/api/online/desafios":
                        return self._json(game.online.listing())
                    if url.path == "/api/online/opcoes":
                        return self._json(game.online_new_options(q.get("sport")))
                    if url.path == "/api/online/procurar":
                        return self._json({"players": game.online.search(q.get("q", ""))})
                except Exception as err:
                    return self._json({"error": str(err)}, 400)
            if url.path == "/api/jogo/area":
                if not game.ready:
                    return self._json({"error": "o mapa ainda está a carregar"}, 503)
                return self._json(game.world.area(float(q["x"]), float(q["y"]), float(q.get("r", 1500)),
                                                  q.get("sport", game.sport), float(q.get("b", 900)),
                                                  min(float(q.get("f", 0)), 5000.0)))
            return super().do_GET()

        def do_POST(self):
            path = urlparse(self.path).path
            actions = {
                "/api/jogo/start": lambda a: game.start(a.get("place"), a.get("mode", "aparelhos"),
                                                        float(a.get("difficulty", 0.5)), a.get("sport", "bike"),
                                                        a.get("workout") or None, bool(a.get("erg", True)),
                                                        a.get("venue") or None, race=a.get("race") or None,
                                                        guide=bool(a.get("guide"))),
                "/api/jogo/guia/boas-vindas": game.guide_welcome,
                "/api/jogo/guia/seguinte": lambda a: game.guide_next(),
                "/api/jogo/guia/saltar": lambda a: game.guide_skip(),
                "/api/jogo/gps": lambda a: game.toggle_gps(),
                "/api/jogo/opcoes": lambda a: game.options.update(a.get("values") or {}),
                "/api/jogo/opcoes/repor": lambda a: game.options.reset(a.get("group") or None),
                "/api/jogo/perfil": lambda a: game.save_athlete(a.get("athlete") or {}),
                "/api/jogo/incline": lambda a: game.nudge_incline(float(a["delta"])),
                "/api/jogo/goto": lambda a: game.go_to(a.get("place")),
                "/api/jogo/turn": lambda a: game.turn(a["arrow"]),
                "/api/jogo/watts": lambda a: game.nudge_watts(float(a["delta"])),
                "/api/jogo/mais": lambda a: game.shift(int(a.get("sign", 1))),
                "/api/jogo/stop": lambda a: game.stop(),
                "/api/jogo/accept": lambda a: game.accept(a["id"]),
                "/api/jogo/abandon": lambda a: game.abandon(a["id"]),
                "/api/jogo/servico": lambda a: game.accept_quest(a["id"]),
                "/api/jogo/troca": lambda a: game.transition(),
                "/api/jogo/servico/abandonar": lambda a: game.abandon_quest(),
                "/api/jogo/turno": lambda a: game.shift_start(int(a["minutes"]), str(a["plan"])),
                "/api/jogo/turno/parar": lambda a: game.shift_stop(),
                "/api/jogo/offers": lambda a: game.new_offers(a.get("raio")),
                "/api/jogo/pause": lambda a: game.pause(bool(a.get("on", True))),
                "/api/jogo/atividade/apagar": lambda a: game.delete_activity(a["id"]),
                "/api/jogo/plano": game.coach_save,
                "/api/jogo/limiares/aplicar": game.thresholds_apply,
                "/api/jogo/limiares/ignorar": game.thresholds_dismiss,
                "/api/jogo/limiares/teste": game.thresholds_test,
                "/api/jogo/segmento/ir": lambda a: game.go_to_segment(a["id"]),
                "/api/jogo/rotas/verificar": game.routes_check,
                "/api/jogo/rotas/guardar": game.routes_save,
                "/api/jogo/rotas/apagar": game.routes_delete,
                "/api/jogo/rotas/nome": game.routes_rename,
                "/api/jogo/rotas/duplicar": game.routes_duplicate,
                "/api/jogo/rotas/area": game.routes_area,
                "/api/jogo/rotas/desenhar": game.routes_draw,
                "/api/jogo/rota/seguir": lambda a: game.follow_route(a["id"]),
                "/api/jogo/treino/terreno": game.terrain_create,
                "/api/jogo/treino/repeticoes": game.repeats_create,
                "/api/jogo/grupo": game.group_start,
                "/api/jogo/grupo/sair": lambda a: game.group_leave(),
                "/api/jogo/plano/hoje": game.coach_today,
                "/api/jogo/ginasio/registar": game.gym_log,
                "/api/jogo/ginasio/importar": game.gym_import,
                "/api/jogo/ginasio/gravar": game.gym_start,
                "/api/jogo/ginasio/parar": game.gym_stop,
                "/api/jogo/atividades/pasta": lambda a: game.activities.open_folder(),
                "/api/online/ligar": game.online_connect,
                "/api/online/desligar": lambda a: game.online_disconnect(),
                "/api/online/abertura": game.online_open,
                "/api/online/enviar": lambda a: game.online.send(a.get("to", ""), a.get("text", "")),
                "/api/online/desafio/criar": game.online_create,
                "/api/online/desafio/responder": lambda a: game.online.act("responder", a["cid"], accept=bool(a.get("accept"))),
                "/api/online/desafio/entrar": lambda a: game.online.act("entrar", a["cid"]),
                "/api/online/desafio/sair": lambda a: game.online.act("sair", a["cid"]),
                "/api/online/desafio/convidar": lambda a: game.online.act("convidar", a["cid"], who=a.get("who", "")),
                "/api/online/desafio/comecar": lambda a: game.challenge_enter(a["cid"], a.get("mode")),
                "/api/online/crit/guardar": game.crit_save,
                "/api/online/crit/apagar": lambda a: game.crits.delete(a["id"]),
                "/api/bots/comecar": game.bots_create,
                "/api/jogo/volta/criar": game.tour_create,
                "/api/jogo/volta/abandonar": game.tour_abandon,
                "/api/jogo/volta/etapa": game.tour_stage_start,
                "/api/diagnostico": game.diag_toggle,
                "/api/testes/marcar": game.tests_tick,
                "/api/testes/repor": lambda a: game.tests_reset(),
            }
            fn = actions.get(path)
            if fn is None:
                return super().do_POST()
            n = int(self.headers.get("Content-Length") or 0)
            try:
                args = json.loads(self.rfile.read(n) or b"{}")
                return self._json({"ok": True, "result": fn(args)})
            except Exception as err:
                return self._json({"error": str(err)}, 400)

    return Handler


def serve(game: Game, port: int = 8788) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_game_handler(game))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd
