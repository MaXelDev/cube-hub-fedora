"""The Claude Code hooks that run cube-hook, in ~/.claude/settings.json (port of
ClaudeHooks.swift + HookProgram.swift). "Brancher" adds them, "Débrancher" removes them.
Every change first copies the file next to it (settings.json.cubehub-backup-<date>) and only
touches the hooks that run cube-hook: the other settings and hooks are kept."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

from . import constants as C

EVENTS = [
    ("SessionStart", None), ("UserPromptSubmit", None), ("PreToolUse", None), ("PostToolUse", None),
    ("PostToolUseFailure", None), ("PermissionRequest", None),
    ("Notification", "permission_prompt|idle_prompt|elicitation_dialog"),
    ("Stop", None), ("StopFailure", None), ("TaskCreated", None), ("TaskCompleted", None), ("SessionEnd", None),
]

CONNECTED, PARTIAL, DISCONNECTED, UNREADABLE = "connected", "partial", "disconnected", "unreadable"


# The program

def installed_hook() -> Path:
    return C.base_directory() / "bin" / "cube-hook.py"


def install_hook_program():
    """Copies the app's cube-hook to ~/.cube-widget/bin if missing or different. Written next
    to it then renamed, so a hook running right now never sees a half-written program."""
    source = C.ROOT_DIR / "hook" / "cube-hook.py"
    target = installed_hook()
    try:
        program = source.read_bytes()
        if target.exists() and target.read_bytes() == program:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".new")
        tmp.write_bytes(program)
        os.replace(tmp, target)
    except OSError as error:
        print(f"Cube Hub: could not install cube-hook ({error})")


def is_claude_code_installed() -> bool:
    return shutil.which("claude") is not None or (Path.home() / ".local/bin/claude.exe").exists()


def hook_command() -> str:
    """The base Python, not the one of the app's virtual environment: that one starts a second
    process each time. Slashes and (only if needed) quotes: right for Git Bash and PowerShell."""
    python = Path(getattr(sys, "_base_executable", sys.executable)).with_name("python.exe").as_posix()
    script = installed_hook().as_posix()
    return " ".join([f'"{python}"' if " " in python else python, "-I", "-S", f'"{script}"' if " " in script else script])


# Pure functions (tested)

def is_cube_hook(hook) -> bool:
    return isinstance(hook, dict) and isinstance(hook.get("command"), str) and \
        "/bin/cube-hook.py" in hook["command"].replace("\\", "/")


def _groups(hooks: dict, name: str) -> list:
    value = hooks.get(name)
    return value if isinstance(value, list) else []


def state_of(settings: dict) -> str:
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    connected = sum(1 for name, _ in EVENTS if any(
        isinstance(g, dict) and any(is_cube_hook(h) for h in (g.get("hooks") or []))
        for g in _groups(hooks, name)))
    return CONNECTED if connected == len(EVENTS) else DISCONNECTED if connected == 0 else PARTIAL


def adding(settings: dict, command: str) -> dict:
    """Adds a cube-hook hook to every event that has none, after the hooks already there."""
    settings = json.loads(json.dumps(settings))
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    for name, matcher in EVENTS:
        groups = _groups(hooks, name)
        if any(isinstance(g, dict) and any(is_cube_hook(h) for h in (g.get("hooks") or [])) for g in groups):
            continue
        group = {"hooks": [{"type": "command", "command": command}]}
        if matcher:
            group["matcher"] = matcher
        hooks[name] = groups + [group]
    settings["hooks"] = hooks
    return settings


def removing(settings: dict) -> dict:
    """Removes every hook that runs cube-hook, and the groups and events left empty."""
    settings = json.loads(json.dumps(settings))
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings
    for name in list(hooks):
        groups = hooks[name]
        if not isinstance(groups, list):
            continue
        kept = []
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks"), list):
                kept.append(g)
                continue
            others = [h for h in g["hooks"] if not is_cube_hook(h)]
            if others:
                kept.append(g | {"hooks": others})
        if kept:
            hooks[name] = kept
        else:
            del hooks[name]
    if hooks:
        settings["hooks"] = hooks
    else:
        settings.pop("hooks", None)
    return settings


# The file

class ClaudeHooks:
    def __init__(self):
        self.state = DISCONNECTED
        self.reason: Optional[str] = None
        self.last_backup: Optional[Path] = None
        self.refresh()

    @property
    def settings_path(self) -> Path:
        return (Path.home() / ".claude" / "settings.json").resolve()

    @property
    def command(self) -> str:
        return hook_command()

    def _read(self) -> dict:
        path = self.settings_path
        if not path.exists():
            return {}
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise ValueError(str(error))
        if not text.strip():
            return {}
        try:
            settings = json.loads(text)
        except ValueError:
            raise ValueError("JSON illisible")
        if not isinstance(settings, dict):
            raise ValueError("ce n'est pas un objet JSON")
        return settings

    def refresh(self):
        try:
            self.state, self.reason = state_of(self._read()), None
        except ValueError as error:
            self.state, self.reason = UNREADABLE, str(error)

    @property
    def preview(self) -> str:
        return json.dumps(adding({}, self.command), indent=2, ensure_ascii=False)

    def connect(self):
        self._change(lambda s: adding(s, self.command))

    def disconnect(self):
        self._change(removing)

    def _change(self, transform):
        settings = self._read()
        path = self.settings_path
        if path.exists():
            backup = path.with_name("settings.json.cubehub-backup-" + time.strftime("%Y%m%d-%H%M%S"))
            shutil.copy2(path, backup)
            self.last_backup = backup
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(".settings.json.cubehub-tmp")
        tmp.write_text(json.dumps(transform(settings), indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        os.replace(tmp, path)
        self.refresh()
