# PyInstaller: `pyinstaller packaging/ergquest.spec` (a partir da raiz do repositório).
# Gera dist/ErgQuest/ErgQuest.exe com o Python, o jogo, os mapas e o Bluetooth/ANT+ lá dentro.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))                    # o pacote ergquest vem do repositório
datas = collect_data_files("ergquest", excludes=["**/__pycache__/**"])        # páginas .html e o three.js
datas += [(str(ROOT / "data" / f), "data") for f in ("lisboa-metro.json.gz", "lisboa-terreno.bin.gz",
                                                     "lisboa-agua.bin.gz", "lisboa-cidade.bin.gz", "lisboa-vida.json.gz", "LICENCA.md")]
binaries, hidden = [], collect_submodules("ergquest")

# Bluetooth (bleak + WinRT no Windows) e ANT+ (pyusb + libusb): opcionais, entram se estiverem instalados
WINRT = ["winrt", "winrt.runtime", "winrt.system", "winrt.windows.foundation", "winrt.windows.foundation.collections",
         "winrt.windows.devices.bluetooth", "winrt.windows.devices.bluetooth.advertisement",
         "winrt.windows.devices.bluetooth.genericattributeprofile", "winrt.windows.devices.enumeration",
         "winrt.windows.devices.radios", "winrt.windows.storage.streams"]
for pkg in ["bleak", "usb", "libusb_package"] + (WINRT if sys.platform == "win32" else []):
    try:
        d, b, h = collect_all(pkg)
        datas, binaries, hidden = datas + d, binaries + b, hidden + h
    except Exception:
        pass

a = Analysis([str(ROOT / "packaging" / "ergquest_app.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "PIL", "numpy", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
icon = str(ROOT / "packaging" / "ergquest.ico") if sys.platform == "win32" else None
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ErgQuest", console=True, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="ErgQuest")
