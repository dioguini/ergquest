"""Arranque do jogo: `py -m ergquest.play [--sim] [--port 8788]`."""
from __future__ import annotations

import argparse
import sys
import time
import webbrowser
from pathlib import Path

from ..bench.core import Bench
from .game import Game
from .server import serve
from .tempo import Weather


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="ergquest.play", description="ErgQuest — o jogo")
    ap.add_argument("--sim", action="store_true", help="aparelhos simulados (sem Bluetooth)")
    ap.add_argument("--port", type=int, default=8788)
    ap.add_argument("--casa", default=str(Path.home() / "ErgQuest"),
                    help="onde ficam o jogador, os treinos e as atividades")
    ap.add_argument("--sem-browser", action="store_true", help="não abrir o browser")
    ap.add_argument("--tudo-aberto", action="store_true",
                    help="modo de teste: todas as zonas e recintos abertos, seja qual for o nível")
    a = ap.parse_args(argv)
    if a.sim:
        from ..bench.backend import SimBackend as factory
    else:
        try:
            from ..bench.backend import BleBackend as factory
            import bleak  # noqa: F401
        except ImportError:
            print("Falta a biblioteca Bluetooth. Instala-a com:  py -m pip install -r requirements-bench.txt")
            print("(ou corre com --sim para experimentar sem aparelhos)")
            sys.exit(1)
    home = Path(a.casa)
    bench = Bench(factory, str(home / "bancada"), home=str(home))
    game = Game(bench, home, open_all=a.tudo_aberto)
    game.weather = Weather()                       # o céu e o vento são os de Lisboa agora
    game.load_in_background()
    game.start_online()
    serve(game, a.port)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"ErgQuest em {url}  (aparelhos em {url}aparelhos)")
    print("Fecha esta janela (ou Ctrl+C) para terminar.")
    if not a.sem_browser:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            game.stop()
        except Exception:
            pass
        game.online.stop()
        try:
            game.online_step()                     # a última pergunta leva a desistência, se houver
        except Exception:
            pass
        game.close()
        try:
            bench.ant_stop()
        except Exception:
            pass
        for address in list(bench.links):
            try:
                bench.disconnect(address)
            except Exception:
                pass
        bench.recorder.close()


if __name__ == "__main__":
    main()
