"""Terminal windows outside the Hub: open one in a folder, bring a session's one to the front."""
import os
import shutil
import subprocess

from . import winapi


def open_in(folder: str) -> bool:
    """New terminal window in a project's folder (for git, npm…: Claude is not started there)."""
    if not os.path.isdir(folder):
        return False
    env = winapi.clean_environment()
    wt = shutil.which("wt")
    try:
        if wt:
            subprocess.Popen([wt, "-d", folder], env=env)
        else:
            subprocess.Popen(["powershell.exe", "-NoLogo"], cwd=folder, env=env,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        return True
    except OSError:
        return False


def focus(pid) -> bool:
    """Brings to the front the window of the terminal that runs this process: the window of its
    closest parent that has one (Windows Terminal, VS Code, a console…)."""
    if not isinstance(pid, int):
        return False
    table = winapi.processes()
    chain = [p for p in winapi.ancestors(pid, table) if table[p][1].lower() != "explorer.exe"]
    # A classic console's window belongs to conhost.exe, a child of the program it shows.
    hosts = {p: next((parent for parent in chain if parent == table[p][0]), None)
             for p in table if table[p][1].lower() in ("conhost.exe", "openconsole.exe") and table[p][0] in chain}
    windows = winapi.windows_of(set(chain) | set(hosts))
    if not windows:
        return False
    windows.sort(key=lambda w: chain.index(hosts.get(w[1]) or w[1]))
    winapi.raise_window(windows[0][0])
    return True
