"""Read the same native Qt resource format used in the Windows application."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

from PySide6.QtCore import QResource

from src.assets import Assets, DEFAULT_ROOT, _mount
from tools.pack_art import pack_art, runtime_files


class PackedAssetsTests(unittest.TestCase):
    def setUp(self):
        self.bundle = Path("tmp").resolve() / f"测试酒馆-{uuid4().hex}.rcc"
        self.bundle.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(self.bundle.unlink, missing_ok=True)
        self.enterContext(patch("src.assets.ART_BUNDLE", self.bundle))
        self.enterContext(patch.object(sys, "frozen", True, create=True))

    def test_missing_or_corrupt_archive_does_not_silently_use_local_art(self):
        with self.assertRaisesRegex(OSError, "资源包"):
            Assets()
        self.bundle.write_bytes(b"invalid")
        with self.assertRaisesRegex(OSError, "资源包"):
            Assets()

    @unittest.skipUnless(sys.platform == "win32" and DEFAULT_ROOT.is_dir(),
                         "Requires the Windows RCC compiler and local artwork")
    def test_runtime_manifest_and_all_native_gif_durations(self):
        # Emulate PyInstaller with no source files accessible from its default path.
        files = runtime_files(DEFAULT_ROOT)
        self.assertEqual(len(set(files)), 69)
        self.assertEqual(sum(path.suffix == ".gif" for path in files), 56)
        self.assertEqual(sum(path.suffix == ".png" for path in files), 13)
        pack_art(self.bundle)
        self.addCleanup(_mount.cache_clear)
        self.addCleanup(QResource.unregisterResource, str(self.bundle))
        with patch("src.assets.DEFAULT_ROOT", self.bundle.parent / "absent"):
            packed = Assets()
            packed.validate(decode=True)
            self.assertEqual(len(packed._bottles), 10)
            self.assertLessEqual(len(packed._clips), 2)
            self.assertEqual(packed.counter, Assets(DEFAULT_ROOT).counter)
            with self.assertRaises(FileNotFoundError):
                Assets(self.bundle.parent / "absent")
