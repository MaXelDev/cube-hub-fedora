"""Terminal windows outside the Hub (port of TerminalFocus.swift + TerminalOpen.swift).
Focusing goes through the Shell extension (only the Shell may raise a window under Wayland):
it finds the window of the terminal that runs the session's Claude process."""
import os
import shutil
import subprocess

# Tried in this order; each opens a new window in the current directory (cwd=).
TERMINALS = (["ptyxis", "--new-window"], ["gnome-terminal", "--window"], ["kgx"], ["wezterm", "start"],
             ["kitty"], ["alacritty"], ["konsole"], ["xdg-terminal-exec"], ["xterm"])


def open_in(folder: str):
    """New terminal window in a project's folder (for git, npm…: Claude is not started there)."""
    for command in TERMINALS:
        if shutil.which(command[0]):
            subprocess.Popen(command, cwd=folder, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    return False


def focus(pid):
    """Asks the extension to bring the terminal window of this process to the front."""
    if not isinstance(pid, int):
        return
    from gi.repository import Gio, GLib
    Gio.bus_get_sync(Gio.BusType.SESSION, None).call("org.gnome.Shell", "/io/github/CubeHub/Shell", "io.github.CubeHub.Shell", "FocusPid",
                          GLib.Variant("(u)", (pid,)), None, Gio.DBusCallFlags.NONE, 2000, None, None)


def ancestors(pid: int) -> list[int]:
    chain = []
    while pid > 1 and len(chain) < 32:
        chain.append(pid)
        try:
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


def stop_process(pid: int):
    try:
        os.kill(pid, 15)
    except OSError:
        pass
