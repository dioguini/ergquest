"""O servidor online do ErgQuest: `python -m ergquest.server [--port 8790] [--pasta PASTA]`."""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from .http import serve_hub
from .hub import Hub


def main() -> None:
    ap = argparse.ArgumentParser(description="Servidor online do ErgQuest (atletas, conversas e desafios)")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0: aceita ligações da rede; 127.0.0.1: só deste computador")
    ap.add_argument("--pasta", default=str(Path.home() / "ErgQuest-servidor"), help="onde guardar os atletas, as conversas e os desafios")
    a = ap.parse_args()
    hub = Hub(a.pasta)
    httpd = serve_hub(hub, a.port, a.host)
    print(f"Servidor online do ErgQuest em http://{a.host}:{a.port}/ (dados em {a.pasta})")
    print("No jogo: Desafios > Ligacao > o endereco deste computador. Ctrl+C para terminar.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        hub._dirty = True
        hub.save()


if __name__ == "__main__":
    main()
