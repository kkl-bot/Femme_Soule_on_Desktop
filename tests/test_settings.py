"""Exercise the settings reader without touching the user's profile."""

from codecs import BOM_UTF8
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from src.settings import Settings


def read_settings(payload: bytes) -> Settings:
    path = Mock(spec=Path)
    path.read_text.side_effect = payload.decode
    return Settings.load(path)


class SettingsTests(unittest.TestCase):
    def test_manual_codex_location_can_be_offline_but_must_be_a_safe_absolute_string(self):
        location = str(Path.cwd() / "不存在　的目录" / "sessions")
        for value in (location, None, 1, {}, [], "", "relative", location + "\0", location + "\ud800"):
            with self.subTest(value=value):
                data = {"percent": 125, "codex_location": value}
                expected = location if value == location else ""
                self.assertEqual(read_settings(json.dumps(data).encode()),
                                 Settings(percent=125, codex_location=expected))

    def test_coasters_from_before_the_rename_keep_the_same_choice(self):
        for stored, expected in (("搞定了", "吞下痛苦"), ("撑过了", "畏惧痛苦"),
                                 ("吞下痛苦", "吞下痛苦"), ("畏惧痛苦", "畏惧痛苦"),
                                 ("没理由", "没理由"), ("来坐过", "来坐过")):
            with self.subTest(stored=stored):
                data = {"percent": 125, "coaster": {"stamp": stored, "date": "2026-12-13"}}
                settings = read_settings(json.dumps(data).encode())
                self.assertEqual(settings.percent, 125)
                self.assertEqual(settings.coaster, {"stamp": expected, "date": "2026-12-13"})
                self.assertEqual(settings.take_coaster(), expected)
                self.assertIsNone(settings.take_coaster())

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
