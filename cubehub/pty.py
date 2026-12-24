"""A project's terminal: a Windows pseudo-console (ConPTY) running PowerShell, whose text goes
to the Hub's page (xterm.js) and which receives what you type there."""
from __future__ import annotations

import os
import shutil
import threading
import uuid
from pathlib import Path

import winpty

from . import loop, winapi

HISTORY = 2_000_000   # characters kept to draw the terminal again if the page reloads


def shell() -> str:
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"


class Terminal:
    def __init__(self, on_output, on_exit):
        self.on_output, self.on_exit = on_output, on_exit
        self.name = f"hub-{uuid.uuid4()}"   # given to cube-hook, which writes it in the session file
        self.pty = None
        self.pid = None
        self.history = ""
        self._pending = []
        self._lock = threading.Lock()
        self._generation = 0
        self._size = (100, 30)

    def start(self, folder: str, command: str, cols: int, rows: int):
        """PowerShell in the folder, running `command`, and staying open when it ends."""
        self._size = (max(20, cols), max(5, rows))
        env = winapi.clean_environment()
        env.update(CUBE_HUB_TERMINAL=self.name, TERM_PROGRAM="CubeHub", COLORTERM="truecolor", TERM="xterm-256color")
        block = "\0".join(f"{k}={v}" for k, v in env.items()) + "\0"
        pty = winpty.PTY(*self._size, backend=winpty.Backend.ConPTY)
        pty.spawn(shell(), cmdline=f' -NoLogo -NoExit -Command "{command}"', cwd=folder, env=block)
        self.pty, self.pid, self.history = pty, pty.pid, ""
        self._generation += 1
        threading.Thread(target=self._read, args=(pty, self._generation), daemon=True).start()
        threading.Thread(target=self._wait, args=(pty, self._generation, pty.pid), daemon=True).start()

    def _read(self, pty, generation):
        while generation == self._generation:
            try:
                text = pty.read(blocking=True)
            except Exception:   # closed
                break
            if not text:
                if not pty.isalive():
                    break
                continue
            with self._lock:
                first = not self._pending
                self._pending.append(text)
            if first:   # what comes meanwhile is sent in the same message
                loop.idle_add(lambda: self._flush(generation))

    def _wait(self, pty, generation, pid):
        """The reader may stay blocked after the shell ends: its process is watched too."""
        handle = winapi.kernel32.OpenProcess(winapi.SYNCHRONIZE, False, pid)
        if handle:
            winapi.kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
            winapi.kernel32.CloseHandle(handle)
        loop.idle_add(lambda: self._ended(generation))

    def _flush(self, generation):
        with self._lock:
            text, self._pending = "".join(self._pending), []
        if generation != self._generation or not text:
            return
        self.history = (self.history + text)[-HISTORY:]
        self.on_output(text)

    def _ended(self, generation):
        if generation == self._generation and self.pty is not None:
            self._flush(generation)
            self.close()
            self.on_exit()

    def write(self, text: str):
        if self.pty is not None:
            try:
                self.pty.write(text)
            except Exception:
                pass

    def feed_child(self, data: bytes):
        self.write(data.decode())

    def resize(self, cols: int, rows: int):
        size = (max(20, cols), max(5, rows))
        if self.pty is not None and size != self._size:
            self._size = size
            try:
                self.pty.set_size(*size)
            except Exception:
                pass

    def close(self):
        """Stops the shell and everything it runs."""
        pty, pid, self.pty, self.pid = self.pty, self.pid, None, None
        self._generation += 1
        if pty is None:
            return
        table = winapi.processes()
        children = [p for p in table if pid in winapi.ancestors(p, table)]
        for p in sorted(children, key=lambda p: len(winapi.ancestors(p, table))):
            winapi.terminate(p)
        try:
            pty.cancel_io()
        except Exception:
            pass


def claude_command(arguments="") -> str:
    """How PowerShell starts Claude; its full path when it is not on the PATH."""
    path = Path.home() / ".local/bin/claude.exe"
    program = "claude" if shutil.which("claude") or not path.exists() else f"& '{path}'"
    return f"{program} {arguments}".strip()


def has_conversation(folder: str) -> bool:
    """Claude Code keeps a folder's conversations in ~/.claude/projects/<its path with dashes>."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    name = "".join(c if c.isascii() and c.isalnum() else "-" for c in folder)
    try:
        return any((base / name).glob("*.jsonl"))
    except OSError:
        return False


def start_command(folder: str) -> str:
    """Resumes the folder's last conversation if there is one (`claude --continue` fails otherwise)."""
    return claude_command("--continue" if has_conversation(folder) else "")
