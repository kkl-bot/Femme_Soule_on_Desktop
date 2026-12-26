"""Standalone Codex hook. The installed copy uses only the Python standard library."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from time import time


EVENTS = ("PreCompact", "PostCompact")


def bridge_dir():
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "LiuYiBei" / "CodexHooks" if local and Path(local).is_absolute() else None


def marker(directory, session, turn):
    """Only the selected session AND turn can address its signal. No raw IDs on disk."""
    key = sha256(json.dumps([session, turn], separators=(",", ":")).encode()).hexdigest()
    return directory / (key + ".pulse")


def notify(directory, payload, now):
    if not isinstance(payload, dict):
        return
    event = payload.get("hook_event_name")
    if event not in EVENTS or payload.get("trigger") not in ("auto", "manual"):
        return
    session, turn = payload.get("session_id"), payload.get("turn_id")
    if not all(isinstance(s, str) and 0 < len(s) <= 96 for s in (session, turn)):
        return
    path = marker(directory, session, turn)
    # Rename, so an already-running desk receives a directory notification and
    # a desk starting mid-compaction can read the same complete signal.
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        with tmp.open("xb") as f:
            f.write(f"{event} {now:.6f}".encode("ascii"))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    for old in directory.glob("*.pulse"):
        if re.fullmatch(r"[a-f0-9]{64}\.pulse", old.name) and old.stat().st_mtime < now - 86400:
            old.unlink(missing_ok=True)


def signal_at(directory, session, turn):
    if not directory or not session or not turn:
        return None
    try:
        with marker(directory, session, turn).open("rb") as f:
            event, stamp = f.read(64).decode("ascii").split()
        if event in EVENTS:
            return event, float(stamp)
    except (OSError, ValueError):
        pass
    return None


if __name__ == "__main__":
    # No stdout, model context, permissions or decisions. A notification
    # failure must never change the outcome of the actual compaction.
    try:
        notify(Path(__file__).parent / "signals", json.loads(sys.stdin.buffer.read(65536)), time())
    except (OSError, ValueError, RecursionError):
        pass
