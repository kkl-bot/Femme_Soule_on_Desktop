"""Exercise the settings reader without touching the user's profile."""

from codecs import BOM_UTF8
from pathlib import Path
import unittest
from unittest.mock import Mock

from src.settings import Settings


def read_settings(payload: bytes) -> Settings:
    path = Mock(spec=Path)
    path.read_text.side_effect = payload.decode
    return Settings.load(path)


class SettingsTests(unittest.TestCase):
    def test_bom_preserves_preferences_including_disabled_memory(self):
        data = ('{"percent":150,"remember":false,"edge":"left",'
                '"coaster":{"stamp":"搞定了","date":"2026-12-13"}}').encode("utf-8")
        for prefix in (b"", BOM_UTF8):
            with self.subTest(prefix=prefix):
                self.assertEqual(read_settings(prefix + data),
                                 Settings(percent=150, remember=False, edge="left"))

    def test_invalid_or_excessively_nested_json_reverts_to_defaults(self):
        for payload in (b'{"percent":', b"\xff", b"[" * 10000 + b"]" * 10000):
            with self.subTest(size=len(payload)):
                self.assertEqual(read_settings(payload), Settings())


if __name__ == "__main__":
    unittest.main()
