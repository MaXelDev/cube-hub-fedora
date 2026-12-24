"""Installs Cube Hub for the current user (no administrator rights):

    python tools/install.py               install or update, then start it
    python tools/install.py --uninstall   stop it and remove everything but your settings

The app goes to %LOCALAPPDATA%\\cube-hub with its own Python packages, a Start menu entry and an
entry in Windows' list of installed apps. Python 3.12 or later is needed, and nothing else."""
import ctypes
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
TARGET = Path(os.environ["LOCALAPPDATA"]) / "cube-hub"
PYTHON = TARGET / ".venv" / "Scripts" / "python.exe"
SHORTCUT = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Cube Hub.lnk"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CubeHub"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PARTS = ("cubehub", "hook", "web", "resources", "tools")
FILES = ("CubeHub.pyw", "LICENSE", "README.md", "requirements.txt")


def app(*arguments, wait=True):
    command = [str(PYTHON.with_name("pythonw.exe")), str(TARGET / "CubeHub.pyw"), *arguments]
    # Started from a Claude Code session, the app must not look like a part of it.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("CLAUDE")}
    if wait:
        subprocess.run(command, env=env, timeout=30)
    else:
        subprocess.Popen(command, env=env, cwd=Path.home(), creationflags=subprocess.DETACHED_PROCESS, close_fds=True)


def is_running() -> bool:
    """The app keeps this file open while it runs."""
    lock = Path(os.environ["APPDATA"]) / "cube-hub" / "app.lock"
    try:
        lock.unlink(missing_ok=True)
        return False
    except PermissionError:
        return True


def stop_app():
    import time
    if is_running() and PYTHON.exists():
        app("--quit")
        for _ in range(50):
            if not is_running():
                return
            time.sleep(0.2)
        sys.exit("Cube Hub ne se ferme pas : quitte-le (clic droit sur le cube près de l'horloge), puis recommence.")


def run(*command):
    subprocess.run([str(c) for c in command], check=True)


def install():
    if sys.version_info < (3, 12):
        sys.exit("Il faut Python 3.12 ou plus récent.")
    stop_app()
    TARGET.mkdir(parents=True, exist_ok=True)
    for part in PARTS:
        shutil.rmtree(TARGET / part, ignore_errors=True)
        shutil.copytree(SOURCE / part, TARGET / part, ignore=shutil.ignore_patterns("__pycache__"))
    for file in FILES:
        shutil.copy2(SOURCE / file, TARGET / file)
    print("Installation des bibliothèques (quelques minutes la première fois)…", flush=True)
    base = Path(getattr(sys, "_base_executable", sys.executable)).with_name("python.exe")
    if not PYTHON.exists():
        run(base, "-m", "venv", TARGET / ".venv")
    run(PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", TARGET / "requirements.txt")
    run("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", TARGET / "tools" / "shortcut.ps1",
        SHORTCUT, PYTHON.with_name("pythonw.exe"), f'"{TARGET / "CubeHub.pyw"}"', TARGET / "resources" / "icon.ico")
    size = sum(f.stat().st_size for f in TARGET.rglob("*") if f.is_file())
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, value in (("DisplayName", "Cube Hub"), ("DisplayVersion", "1.0.0"), ("Publisher", "MaXelDev"),
                            ("DisplayIcon", str(TARGET / "resources" / "icon.ico")), ("InstallLocation", str(TARGET)),
                            ("UninstallString", f'"{base}" "{TARGET / "tools" / "install.py"}" --uninstall')):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name, value in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", size // 1024)):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    print(f"✓ Cube Hub installé dans {TARGET} ({size // 1_000_000} Mo)")


def uninstall():
    question = ("Désinstaller Cube Hub ?\n\nLes hooks de Claude Code et les secrets Telegram sont retirés. Tes réglages "
                "(%APPDATA%\\cube-hub) et tes conversations Claude sont gardés.")
    if "--yes" not in sys.argv and ctypes.windll.user32.MessageBoxW(None, question, "Cube Hub", 0x24) != 6:
        return
    stop_app()
    if PYTHON.exists():
        # With the app's own code: hooks (settings.json is copied first), then the secrets.
        subprocess.run([str(PYTHON), "-c", "from cubehub import claude_hooks as h, telegram as t\n"
                        "c = h.ClaudeHooks()\nif c.state in (h.CONNECTED, h.PARTIAL): c.disconnect()\n"
                        "t.keyring_delete('bot-token'); t.keyring_delete('unlock-secret')"], cwd=TARGET)
    SHORTCUT.unlink(missing_ok=True)
    for key, value in ((RUN_KEY, "Cube Hub"), (UNINSTALL_KEY, None)):
        try:
            if value:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, value)
            else:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass
    os.chdir(Path.home())
    shutil.rmtree(TARGET, ignore_errors=True)
    print("✓ Cube Hub désinstallé" if not TARGET.exists() else f"À supprimer à la main : {TARGET}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--uninstall" in sys.argv:
        uninstall()
    else:
        install()
        if "--no-start" not in sys.argv:
            app(wait=False)
