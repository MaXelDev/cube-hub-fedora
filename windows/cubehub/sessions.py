"""The session files written by cube-hook, and the sessions as displayed.
Port of SessionFile.swift, Session.swift and SessionStore.swift."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from . import constants as C
from . import winapi


def parse_date(value) -> Optional[float]:
    """ISO 8601 ("2026-11-27T10:00:00Z") → epoch seconds, None if missing or odd."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def clean_folder(path: str) -> str:
    """One spelling per folder: backslashes, no slash at the end, capital drive letter."""
    if not path:
        return ""
    path = os.path.normpath(path)
    return path[0].upper() + path[1:] if path[1:2] == ":" else path


def folder_name(path: str) -> str:
    return os.path.basename(path.rstrip("/\\")) or path


@dataclass
class Snapshot:
    """One session file as read, with its context size (from the transcript)."""
    file: dict
    context_tokens: Optional[int] = None

    @property
    def id(self) -> str:
        return self.file["sessionID"]


@dataclass
class Session:
    """One Claude Code session, as displayed by the widget and the Hub."""
    id: str
    project_name: str
    status: str                     # working | waiting | done
    started_at: float
    context_tokens: int = 0
    current_task: Optional[str] = None
    status_changed_at: float = 0.0
    tty: Optional[str] = None
    folder: Optional[str] = None
    pid: Optional[int] = None

    def to_json(self) -> dict:
        return {"id": self.id, "projectName": self.project_name, "status": self.status,
                "startedAt": self.started_at, "contextTokens": self.context_tokens,
                "currentTask": self.current_task, "statusChangedAt": self.status_changed_at,
                "tty": self.tty, "folder": self.folder, "pid": self.pid}

    @staticmethod
    def from_snapshot(snapshot: Snapshot) -> "Session":
        f = snapshot.file
        tasks = f.get("tasks") or []
        # The task in progress; if none, the last one created.
        task = next((t for t in reversed(tasks) if t.get("status") == "in_progress"), tasks[-1] if tasks else None)
        subject = task.get("subject") if task else None
        cwd = clean_folder(f.get("cwd") or "")
        return Session(
            id=f["sessionID"],
            project_name=folder_name(cwd),
            status=f.get("status") if f.get("status") in ("working", "waiting", "done") else "done",
            started_at=parse_date(f.get("startedAt")) or 0.0,
            context_tokens=snapshot.context_tokens or 0,
            current_task=subject or None,
            status_changed_at=parse_date(f.get("statusChangedAt")) or 0.0,
            tty=f.get("tty"),
            folder=cwd or None,
            pid=f.get("pid"),
        )


def previews(now: float) -> list[Session]:
    """Fake sessions (demo, snapshots)."""
    return [
        Session("preview-1", "portfolio", "working", now - 34 * 60, 210_000,
                "Ajouter la page projets avec les captures d'écran"),
        Session("preview-2", "recipe-app", "waiting", now - 12 * 60, 48_000, "Corriger le bug du panier"),
        Session("preview-3", "api-server", "working", now - 95 * 60, 132_000, None),
        Session("preview-4", "notes", "working", now - 5 * 60, 9_000, "Ranger les notes"),
    ]


# Formatting

def format_duration(since: float, now: float) -> str:
    """"12 min", "1 h 05"."""
    minutes = max(0, int((now - since) / 60))
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d}"


def format_tokens(count: int) -> str:
    """"850 tokens", "210k tokens", "1,2M tokens"."""
    if count < 1_000:
        return f"{count} tokens"
    if count < 1_000_000:
        return f"{count // 1_000}k tokens"
    return f"{count / 1_000_000:.1f}M tokens".replace(".", ",")


def tilde_path(path: str) -> str:
    """The path with the home folder written "~": shorter, and the user's name stays out of
    screenshots."""
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


# Store

def is_claude_code(pid) -> bool:
    """The process is still Claude Code. Its name is checked too: Windows quickly gives the
    number of an ended process to another program."""
    return winapi.is_claude_path(winapi.process_path(pid))


def _is_alive(file: dict, now: float) -> bool:
    pid = file.get("pid")
    if not isinstance(pid, int):
        updated = parse_date(file.get("updatedAt")) or 0
        return now - updated < C.Sessions.forget_silent_session_after
    return is_claude_code(pid)


def read_json(path: Path):
    """The file's content, None if it is gone or odd. cube-hook may be replacing it right now
    (Windows then refuses to open it): tried again for a moment."""
    for _ in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            time.sleep(0.005)
        except (OSError, ValueError):
            return None
    return None


def read_context_tokens(path: str, size: int) -> Optional[int]:
    """Reads the end of the conversation file and finds Claude's last answer (not one of a
    subagent). Its `usage` gives the size of the context sent to Claude: new tokens + tokens
    written to the cache + tokens read from the cache."""
    try:
        with open(path, "rb") as f:
            start = max(0, size - C.Sessions.transcript_tail_bytes)
            f.seek(start)
            data = f.read()
    except OSError:
        return None
    for line in reversed(data.split(b"\n")):
        if len(line) <= 20 or b'"assistant"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "assistant" or entry.get("isSidechain") is True:
            continue
        usage = (entry.get("message") or {}).get("usage")
        if not isinstance(usage, dict):
            continue
        return sum(int(usage.get(k) or 0) for k in
                   ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return None


class SessionStore:
    """Reads ~/.cube-widget/sessions and reports every change.

    The folder is watched and also re-read every few seconds, to notice a
    session whose Claude Code process died without `SessionEnd` (its file is then removed).
    Reading happens on a worker thread; `on_change` is called on the main thread."""

    def __init__(self):
        self.on_change: Optional[Callable[[list[Snapshot]], None]] = None
        self._last: Optional[list] = None
        self._token_cache: dict[str, tuple[int, float, Optional[int]]] = {}
        self._lock = threading.Lock()
        self._monitor = None

    def load_now(self) -> list[Snapshot]:
        with self._lock:
            snapshots = self._read()
            self._last = [s.file | {"_t": s.context_tokens} for s in snapshots]
            return snapshots

    def start(self):
        from PySide6.QtCore import QFileSystemWatcher

        from . import loop
        folder = C.sessions_directory()
        folder.mkdir(parents=True, exist_ok=True)
        self._monitor = QFileSystemWatcher([str(folder)])
        self._monitor.directoryChanged.connect(lambda _: self.refresh_now())
        loop.timeout_add(int(C.Sessions.refresh_interval * 1000), self._tick)
        self.refresh_now()

    def _tick(self):
        self.refresh_now()
        return True

    def refresh_now(self):
        threading.Thread(target=self._reload, daemon=True).start()

    def _reload(self):
        from . import loop
        with self._lock:
            snapshots = self._read()
            key = [s.file | {"_t": s.context_tokens} for s in snapshots]
            if key == self._last:
                return
            self._last = key
        if self.on_change:
            loop.idle_add(lambda: self.on_change(snapshots))

    def _read(self) -> list[Snapshot]:
        folder = C.sessions_directory()
        now = datetime.now(timezone.utc).timestamp()
        snapshots = []
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        for name in names:
            if not name.endswith(".json"):
                continue
            path = folder / name
            file = read_json(path)
            if not isinstance(file, dict) or not isinstance(file.get("sessionID"), str):
                continue
            if not _is_alive(file, now):
                # Claude Code is gone without saying so: forget this session.
                try:
                    path.unlink()
                except OSError:
                    pass
                continue
            snapshots.append(Snapshot(file, self._context_tokens(file)))
        snapshots.sort(key=lambda s: s.id)
        return snapshots

    def _context_tokens(self, file: dict) -> Optional[int]:
        path = file.get("transcriptPath")
        if not isinstance(path, str):
            return None
        try:
            st = os.stat(path)
        except OSError:
            return None
        cached = self._token_cache.get(path)
        if cached and cached[0] == st.st_size and cached[1] == st.st_mtime:
            return cached[2]
        # If the last answer cannot be read, keep the previous count.
        tokens = read_context_tokens(path, st.st_size)
        if tokens is None and cached:
            tokens = cached[2]
        self._token_cache[path] = (st.st_size, st.st_mtime, tokens)
        return tokens
