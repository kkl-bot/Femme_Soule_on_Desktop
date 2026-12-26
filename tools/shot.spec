"""PyInstaller onedir build, limited to the art actually used by the desktop pet."""

from filecmp import cmp
from pathlib import Path
import subprocess
import sys


root = Path(SPECPATH).resolve().parent
app = "万魔殿-Codex" if "--codex" in sys.argv else "万魔殿"
cup = root / "assets/cup&liquor/cup.png"
art = Path(workpath) / "art.rcc"
subprocess.run([sys.executable, "-B", root / "tools/pack_art.py", art], check=True)

analysis = Analysis(
    [str(root / f"{app}.pyw")],
    pathex=[str(root)],
    datas=[(str(art), ".")],
    excludes=["PyQt6", "PyQt5", "PySide2", "tkinter", "PIL", "numpy"],
)


def keep_binary(destination):
    # PNG decoding is built into QtGui. Keep the native tray/menus, GIF, ICO
    # and the offscreen platform used to smoke-test the packaged executable.
    path = Path(destination)
    if "PySide6" in path.parts and "plugins" in path.parts:
        return path.name.lower() in {
            "qwindows.dll", "qoffscreen.dll", "qmodernwindowsstyle.dll", "qgif.dll", "qico.dll",
        }
    return path.name.lower() not in {"qt6pdf.dll", "qt6svg.dll"}


analysis.binaries = [item for item in analysis.binaries if keep_binary(item[0])]
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    [],
    name=app,
    icon=str(cup),
    exclude_binaries=True,
    console=False,
    upx=False,
)
COLLECT(exe, analysis.binaries, analysis.datas, name=app, upx=False)

bundled = Path(DISTPATH) / app / "_internal/art.rcc"
if not cmp(art, bundled, shallow=False):
    raise RuntimeError(f"Bundled art does not match {art}")
