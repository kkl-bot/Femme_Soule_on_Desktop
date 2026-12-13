"""Compile only the runtime manifest into a single binary Qt resource."""

from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree as ET

import PySide6
from PySide6.QtCore import QFile, QIODevice, QResource

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.animations import CLIP_MS, gif_filename
from src.assets import DEFAULT_ROOT
from src.drinks import DRINKS


def runtime_files(root: Path) -> list[Path]:
    files = [root / "cup&liquor/cup.png", root / "table/counter.png", root / "fx/poof.png"]
    files.extend(root / "Femme·Soule_GIF" / gif_filename(clip) for clip in CLIP_MS)
    for drink in DRINKS.values():
        filename = f"Achievement_{drink.bottle:02d}.png"
        preferred = root / "liquor" / filename
        files.append(preferred if preferred.is_file() else root / "cup&liquor" / filename)
    return files


def pack_art(output: Path, root: Path = DEFAULT_ROOT) -> None:
    root = root.resolve()
    files = runtime_files(root)
    manifest = ET.Element("RCC")
    group = ET.SubElement(manifest, "qresource", prefix="/art")
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(f"找不到打包所需的本地素材 {path}")
        relative = path.relative_to(root).as_posix()
        ET.SubElement(group, "file", alias=relative).text = path.as_posix()

    # Use the compiler from this Python environment, even if PATH points elsewhere.
    rcc = Path(PySide6.__file__).with_name("rcc.exe")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Pipe the manifest to rcc so its absolute build paths never land on disk.
    qrc = ET.tostring(manifest, encoding="utf-8", xml_declaration=True)
    subprocess.run([rcc, "--binary", "--no-compress", "-o", output, "-"], input=qrc, check=True)

    if not QResource.registerResource(str(output)):
        raise RuntimeError(f"Cannot mount {output}")
    try:
        for path in files:
            resource = QFile(":/art/" + path.relative_to(root).as_posix())
            if not resource.open(QIODevice.ReadOnly):
                raise RuntimeError(f"Missing resource: {resource.fileName()}")
            try:
                if bytes(resource.readAll()) != path.read_bytes():
                    raise RuntimeError(f"Resource does not match: {path}")
            finally:
                resource.close()
    finally:
        QResource.unregisterResource(str(output))
    print(f"Verified {len(CLIP_MS)} GIF and {len(files) - len(CLIP_MS)} PNG in {output}")


if __name__ == "__main__":
    pack_art(Path(sys.argv[1]))
