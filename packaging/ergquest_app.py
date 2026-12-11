"""O ponto de entrada do ErgQuest.exe (o mesmo que `py -m ergquest.play`).

Os atalhos do instalador passam as opções: `--sim` (aparelhos simulados) e
`--tudo-aberto` (modo de teste). A janela de consola mostra o que se passa;
fechá-la termina o jogo.
"""
import multiprocessing
import sys

from ergquest import __version__
from ergquest.play.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--versao" in sys.argv:
        print(__version__)
        sys.exit(0)
    if "--diagnostico" in sys.argv:                  # o que veio no pacote (usado pela compilação)
        ok = True
        for what, probe in (("Bluetooth (bleak)", lambda: __import__("bleak").BleakScanner),
                            ("Bluetooth do Windows (WinRT)", lambda: __import__("bleak.backends.winrt.scanner")),
                            ("ANT+ (libusb)", lambda: __import__("libusb_package").get_libusb1_backend()),
                            ("mapa e terreno", lambda: __import__("ergquest.play.world", fromlist=["World"]).Terrain())):
            try:
                if probe() is None:
                    raise RuntimeError("não encontrado")
                print(f"ok    {what}")
            except Exception as err:
                ok = False
                print(f"FALTA {what}: {err}")
        sys.exit(0 if ok else 1)
    print(f"ErgQuest {__version__}")
    main()
