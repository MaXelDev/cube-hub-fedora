"""Runs the real app without showing anything (Qt's offscreen platform), with fake sessions and
its own settings folder, and saves pictures of its windows in tests/out/.
Usage: python tests/ui_check.py [scene…]"""
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1.5")
if os.environ["QT_QPA_PLATFORM"] == "offscreen":   # no graphics card there
    os.environ["QT_QUICK_BACKEND"] = "software"
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu --disable-background-timer-throttling"
TMP = Path(tempfile.mkdtemp(prefix="cubehub-"))
os.environ["CUBE_HUB_CONFIG"] = str(TMP / "config")
os.environ["CUBE_WIDGET_DIR"] = str(TMP / "widget")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402

from cubehub import app as A  # noqa: E402
from cubehub.prefs import prefs  # noqa: E402

OUT = ROOT / "tests" / "out"
OUT.mkdir(exist_ok=True)
prefs.set("welcomeShown", True)
prefs.set("soundsEnabled", False)


def iso(ago=0):
    return datetime.fromtimestamp(time.time() - ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def session(name, status, minutes=10, task=None, **more):
    folder = TMP / "widget" / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    file = {"version": 1, "sessionID": f"s-{name}", "cwd": f"C:\\Projets\\{name}", "transcriptPath": None,
            "status": status, "startedAt": iso(minutes * 60), "updatedAt": iso(), "statusChangedAt": iso(),
            "tasks": [{"id": "1", "subject": task, "status": "in_progress"}] if task else [], "pid": None, "tty": None}
    tmp = folder / f"{name}.tmp"
    tmp.write_text(json.dumps(file | more), encoding="utf-8")
    os.replace(tmp, folder / f"s-{name}.json")


def wait(seconds):
    e = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), e.quit)
    e.exec()


def shot(view, name):
    view.grab().save(str(OUT / f"{name}.png"))
    print("saved", name, flush=True)


def js(view, code):
    result, e = [], QEventLoop()
    view.page().runJavaScript(f"JSON.stringify({code})", 0, lambda r: (result.append(json.loads(r) if r else None), e.quit()))
    QTimer.singleShot(5000, e.quit)
    e.exec()
    return result[0] if result else "TIMEOUT"


def start():
    qt = A.make_qt()
    return A.App(qt)


if __name__ == "__main__":
    session("portfolio", "waiting", 34, "Ajouter la page projets avec les captures d'écran")
    session("recipe-app", "waiting", 12)
    session("api-server", "working", 95)
    app = start()
    wait(4)
    shot(app.widget.view, "widget")
    app.debug("hubDemo")
    wait(3)
    shot(app.hub.view, "hub-demo")
    app.debug("working")
    wait(2.5)
    shot(app.widget.view, "widget-working")
    app.debug("completeTask")
    wait(1)
    shot(app.widget.view, "widget-done")
    prefs.set("widgetCollapsed", True)
    wait(1)
    shot(app.widget.view, "widget-collapsed")
    for page in ("general", "widget", "sounds", "hub", "telegramConnection", "telegramNotifications", "telegramCommands"):
        app.open_settings(page)
        wait(1.2)
        shot(app.settings_window.view, f"settings-{page}")
    app.open_welcome()
    wait(1.5)
    shot(app.welcome.view, "welcome")
    os._exit(0)
