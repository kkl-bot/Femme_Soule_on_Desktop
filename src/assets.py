"""Runtime art, independent of the working directory and design documents."""

from bisect import bisect_right
from collections import OrderedDict
from functools import cache
from pathlib import Path
import sys

from PySide6.QtCore import QFileInfo, QResource, Qt
from PySide6.QtGui import QImage, QImageReader

from .animations import CLIP_MS, gif_filename
from .drinks import DRINKS


# PyInstaller preserves the src/ package location relative to its bundled data.
DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "assets"
ART_BUNDLE = DEFAULT_ROOT.with_name("art.rcc")


@cache
def _mount(bundle: Path) -> None:
    # Register once per process. Qt reads directly from the resource archive.
    if not bundle.is_file() or not QResource.registerResource(str(bundle)):
        raise OSError(f"无法加载美术资源包 {bundle}")


def _exists(path: Path | str) -> bool:
    return path.is_file() if isinstance(path, Path) else QFileInfo(path).isFile()


def _png(path: Path | str, size: tuple[int, int] | None = None) -> QImage:
    if not _exists(path):
        raise FileNotFoundError(f"找不到图片 {path}")
    image = QImage(str(path))
    if image.isNull():
        raise ValueError(f"无法解码图片 {path}")
    if size and (image.width(), image.height()) != size:
        raise ValueError(f"图片尺寸应为 {size[0]} × {size[1]}，请检查 {path}")
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


class _Clip:
    """Decode on demand, keeping native GIF disposal and per-frame delays."""

    def __init__(self, path: Path | str):
        if not _exists(path):
            raise FileNotFoundError(f"找不到动画 {path}")
        self.reader = QImageReader(str(path))
        if not self.reader.canRead():
            raise ValueError(f"无法解码动画 {path}，{self.reader.errorString()}")
        self.frames: list[QImage] = []
        self.ends_ms: list[int] = []

    def at(self, elapsed: float, loop: bool) -> QImage:
        # Tolerate cancellation error when subtracting two monotonic timestamps.
        ms = max(0, elapsed) * 1000 + 1e-6
        while self.reader is not None and (not self.ends_ms or ms >= self.ends_ms[-1]):
            raw = self.reader.read()
            if raw.isNull():
                raise ValueError(f"无法读取动画帧 {self.reader.fileName()}，{self.reader.errorString()}")
            image = raw.scaled(640, 360, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            delay = max(1, self.reader.nextImageDelay())
            # Many poses repeat identically across a run of 40/50 ms frames.
            if self.frames and self.frames[-1] == image:
                self.ends_ms[-1] += delay
            else:
                self.frames.append(image)
                self.ends_ms.append((self.ends_ms[-1] if self.ends_ms else 0) + delay)
            if not self.reader.canRead():
                self.reader = None  # Release the full-size compositor and file handle.

        if loop and self.reader is None:
            ms %= self.ends_ms[-1]
        return self.frames[min(bisect_right(self.ends_ms, ms), len(self.frames) - 1)]


class Assets:
    """Share read-only QImages between the counter and roaming windows.

    An optional root points at the assets directory itself. Only the two most
    recently used animations are retained, including any prefetched clip.
    """

    def __init__(self, root: Path | None = None):
        self.root = Path(root).resolve() if root is not None else DEFAULT_ROOT
        self._packed = root is None and getattr(sys, "frozen", False)
        if self._packed:
            _mount(ART_BUNDLE)
        self.counter = _png(self._path("table/counter.png"), (352, 80))
        self.cup = _png(self._path("cup&liquor/cup.png"), (128, 160))
        sheet = _png(self._path("fx/poof.png"), (1152, 96))
        self._smoke = [sheet.copy(i * 96, 0, 96, 96) for i in range(12)]
        self._bottles: dict[int, QImage] = {}
        self._clips: OrderedDict[str, _Clip] = OrderedDict()

    def _path(self, name: str) -> Path | str:
        return f":/art/{name}" if self._packed else self.root / name

    def _gif(self, clip: str) -> Path | str:
        return self._path(f"Femme·Soule_GIF/{gif_filename(clip)}")

    def validate(self, *, decode: bool = False) -> None:
        """Check the manifest on launch and decode every frame in --check mode."""
        for item in DRINKS.values():
            self.bottle(item.bottle)
        for clip, duration in CLIP_MS.items():
            path = self._gif(clip)
            if not _exists(path):
                raise FileNotFoundError(f"找不到动画 {path}")
            if decode:
                self.frame(clip, duration / 1000)
                stream = self._clips[clip]
                if stream.reader is not None or stream.ends_ms[-1] != duration:
                    raise ValueError(f"动画时长应为 {duration} 毫秒，请检查 {path}")

    def bottle(self, number: int) -> QImage:
        if number not in self._bottles:
            name = f"Achievement_{number:02d}.png"
            path = self._path(f"liquor/{name}")
            if not _exists(path):
                path = self._path(f"cup&liquor/{name}")
            self._bottles[number] = _png(path)
        return self._bottles[number]

    def smoke(self, index: int) -> QImage:
        if not 0 <= index < len(self._smoke):
            raise IndexError(index)
        return self._smoke[index]

    def frame(self, clip: str, elapsed: float, loop: bool = False) -> QImage:
        """Sample a 640 × 360 character canvas at elapsed seconds since start."""
        if clip not in self._clips:
            self._clips[clip] = _Clip(self._gif(clip))
            if len(self._clips) > 2:
                self._clips.popitem(last=False)
        self._clips.move_to_end(clip)
        return self._clips[clip].at(elapsed, loop)

    def preload(self, clip: str) -> None:
        """Warm the first frame of a known upcoming action without decoding it all."""
        self.frame(clip, 0)
