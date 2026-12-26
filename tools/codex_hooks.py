"""Explicitly install or remove only the two 万魔殿 compact notifications."""

import argparse
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import shot_compact


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("hooks.json 有重复字段，已保留原文件。")
    return obj


def _encode(raw, data):
    """Preserve even the formatting of unrelated groups in existing files."""
    text = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in text else "\n"
    for name in shot_compact.EVENTS:
        match = re.search(r'(?m)^([ \t]*)"' + name + r'"[ \t]*:[ \t]*(?=\[)', text)
        if not match or name not in data["hooks"]:
            continue
        _, end = json.JSONDecoder().raw_decode(text, match.end())
        fragment = json.dumps(data["hooks"][name], indent=2, ensure_ascii=False)
        text = text[:match.end()] + fragment.replace("\n", nl + match[1]) + text[end:]
    if not text or json.loads(text) != data:
        text = json.dumps(data, indent=2, ensure_ascii=False).replace("\n", nl) + nl
    return text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")


def _write(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def configure(home, directory, *, install):
    config = home / "hooks.json"
    script = directory / "shot_compact.py"
    if config.is_symlink() or script.is_symlink():
        raise ValueError("请检查 hooks.json 或通知脚本的链接目标。")
    raw = config.read_bytes() if config.exists() else b""
    old = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique) if config.exists() else {}
    if not isinstance(old, dict) or not isinstance(old.get("hooks", {}), dict):
        raise ValueError("hooks.json 格式异常，已保留原文件。")
    if not install and not old.get("hooks"):
        return None
    new = deepcopy(old)
    hooks = new.setdefault("hooks", {})
    # Absolute paths and isolated Python prevent the caller's working directory,
    # user site modules or PYTHONPATH from affecting the hook.
    args = ["-I", "-S", "-B", str(script)]
    command = subprocess.list2cmdline([sys.executable, *args])
    suffix = " " + subprocess.list2cmdline(args)

    def ours(handler):
        # A different Python installation can still unregister this exact
        # helper. Never delete its file while leaving a dangling command.
        return (isinstance(handler, dict) and handler.get("type") == "command"
                and str(handler.get("command", "")).endswith(suffix))

    for event, label in zip(shot_compact.EVENTS, ("开始翻书", "合上书")):
        groups = hooks.get(event, [])
        if not isinstance(groups, list) or not all(
                isinstance(g, dict) and isinstance(g.get("hooks"), list) for g in groups):
            raise ValueError(f"{event} 配置无法识别，已保留原文件。")
        found = [g for g in groups if any(ours(h) for h in g["hooks"])]
        if install and not found:
            # Codex 0.142 skips async handlers entirely. Keep these local and
            # short, with no dependency on the desk running or acknowledging.
            handler = {"type": "command", "command": command, "timeout": 3,
                       "statusMessage": "万魔殿 · " + label}
            hooks.setdefault(event, []).append({"hooks": [handler]})
        elif not install and found:
            for group in found:
                group["hooks"] = [h for h in group["hooks"] if not ours(h)]
                if not group["hooks"]:
                    groups.remove(group)
            if not groups:
                del hooks[event]
    source = Path(shot_compact.__file__).read_bytes()
    if install:
        (directory / "signals").mkdir(parents=True, exist_ok=True)
        if not script.exists() or script.read_bytes() != source:
            _write(script, source)
    backup = None
    if old != new and (install or raw):
        encoded = _encode(raw, new)
        if (config.read_bytes() if config.exists() else b"") != raw:
            raise RuntimeError("配置已被其他程序改动，请重试。")
        if raw:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup = home / ("hooks.json.bak-shot-" + stamp)
            with backup.open("xb") as f:
                f.write(raw)
        home.mkdir(parents=True, exist_ok=True)
        _write(config, encoded)
    if not install and old != new and script.is_file() and script.read_bytes() == source:
        script.unlink()
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "remove"])
    args = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    directory = shot_compact.bridge_dir()
    if not directory or not home.is_absolute() or os.name != "nt":
        parser.error("请在 Windows 下检查 LOCALAPPDATA 和 CODEX_HOME。")
    backup = configure(home, directory, install=args.action == "install")
    if backup:
        print("备份", backup)
    print("配置", home / "hooks.json")
    if args.action == "install":
        print("通知脚本", directory / "shot_compact.py")
        print("请在 Codex 设置的 Hooks 页面审核万魔殿的 PreCompact 和 PostCompact。")
    else:
        print("已移除万魔殿的压缩通知。")


if __name__ == "__main__":
    main()
