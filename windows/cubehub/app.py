"""The app (port of AppDelegate + MenuBarController): owns the sessions and the settings, the
icon near the clock, the shortcut and the windows. A second launch only talks to the first."""
from __future__ import annotations

import ctypes
import getpass
import hashlib
import json
import math
import os
import sys
import time
import winreg
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QLockFile, Qt, QTimer
from PySide6.QtGui import QAction, QCursor, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import claude_hooks, loop, sound, web, winapi
from . import constants as C
from .board import SessionBoard
from .prefs import prefs
from .sessions import SessionStore, folder_name

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Cube Hub"
APP_USER_MODEL_ID = "MaXelDev.CubeHub"      # also in tools/installer.iss

MENU_STYLE = """
QMenu { background: #1C1C1E; color: #FFF; border: 1px solid #3A3A3C; padding: 5px; }
QMenu::item { padding: 6px 28px 6px 26px; border-radius: 5px; }
QMenu::item:selected { background: #2F7FD0; }
QMenu::item:disabled { color: #8E8E93; background: transparent; }
QMenu::separator { height: 1px; background: #3A3A3C; margin: 5px 8px; }
QMenu::indicator { width: 12px; height: 12px; left: 7px; }
"""


def launch_command(*arguments) -> str:
    """pythonw.exe: no console window."""
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return " ".join([f'"{python}"', f'"{C.ROOT_DIR / "CubeHub.pyw"}"', *arguments])


def launch_at_login() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, RUN_NAME)[0])
    except OSError:
        return False


def set_launch_at_login(on: bool):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, launch_command("--background"))
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


class HotKey(QAbstractNativeEventFilter):
    """Ctrl+Alt+W, from any app."""
    MODIFIERS = 0x0001 | 0x0002 | 0x4000    # Alt, Ctrl, no repeat

    def __init__(self, action):
        super().__init__()
        self.action = action
        self.is_registered = bool(winapi.user32.RegisterHotKey(None, 1, self.MODIFIERS, ord("W")))

    def nativeEventFilter(self, kind, message):
        if bytes(kind) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == 1 and not msg.hWnd:
                self.action()
                return True, 0
        return False, 0


class Tray:
    """The mini cube near the clock, showing what the widget's cube shows."""
    SIZE = 64

    def __init__(self, app):
        self.app = app
        self.mood = None
        self._pixmaps = {}
        self._pose = None
        self._since = 0.0
        self.icon = QSystemTrayIcon()
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._fill)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._clicked)
        self.timer = QTimer()
        self.timer.timeout.connect(self._update)

    def _clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.app.open_hub()

    def show(self, mood):
        if mood == self.mood:
            return
        self.mood, self._since = mood, time.monotonic()
        self._update()
        self.icon.show()
        if mood in ("working", "waiting"):
            self.timer.start(100 if mood == "waiting" else 250)
        else:
            self.timer.stop()
        a = self.app.board.active
        self.icon.setToolTip(f"Cube Hub – {a.project_name} : {C.LONG_LABEL[a.status]}" if a else "Cube Hub – aucune session")

    def _update(self):
        """(folder, frame, tint, lift). A look to the left, to the right, a blink: a few images
        are enough at this size."""
        t = time.monotonic() - self._since
        if self.mood == "working":
            frame = 4 if 1 <= t % 5 < 1.75 else 14 if 2.75 <= t % 5 < 3.5 else 9 if 4.5 <= t % 5 < 4.75 else 1
            pose = ("Travail", frame, "blue", 0)
        elif self.mood == "waiting":
            u = t % C.Cube.reminder_jump_interval
            pose = ("Travail", 1, "orange", round(3 * math.sin(math.pi * u / 0.4)) if u < 0.4 else 0)
        elif self.mood in ("done", "celebrating"):
            pose = ("Travail", 1, "green", 0)
        else:
            pose = ("Sommeil", 10, "blue", 0)
        if pose != self._pose:
            self._pose = pose
            self.icon.setIcon(self._icon(*pose))

    def _icon(self, folder, number, tint, lift):
        key = (folder, number, tint, lift)
        if key not in self._pixmaps:
            source = QPixmap(str(next((C.FRAMES_DIR / "card" / tint / folder).glob(f"{number:02}_*.png"))))
            size = self.SIZE
            cube = source.scaled(size - 4, size - 4, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.drawPixmap((size - cube.width()) // 2, size - cube.height() - lift * 2, cube)
            painter.end()
            self._pixmaps[key] = QIcon(pixmap)
        return self._pixmaps[key]

    def _fill(self):
        app, menu, add = self.app, self.menu, self.app.add_action
        menu.clear()
        for i, s in enumerate(app.board.sessions):
            add(menu, f"{s.project_name} — {C.LONG_LABEL[s.status]}",
                lambda sid=s.id: (app.board.activate(sid), app.open_session(sid)), i == 0)
        if not app.board.sessions:
            add(menu, "Aucune session", lambda: None, enabled=False)
        menu.addSeparator()
        add(menu, "Ouvrir le Cube Hub", app.open_hub)
        add(menu, "Nouvelle session…", app.new_session)
        add(menu, "Afficher le widget", app.toggle_widget, bool(prefs.get("widgetVisible")))
        on = launch_at_login()
        add(menu, "Lancer au démarrage", lambda: (set_launch_at_login(not on), app.state_changed()), on)
        add(menu, "Réglages…", app.open_settings)
        menu.addSeparator()
        self._telegram(menu)
        menu.addSeparator()
        add(menu, "Quitter Cube Hub", app.quit_app)

    def _telegram(self, menu):
        """"Telegram ▸": the general switch, the setup page, the projects, the last sending error."""
        app, add, tg = self.app, self.app.add_action, self.app.telegram_state()
        if not tg["configured"]:
            return add(menu, "Configurer Telegram…", lambda: app.open_settings("telegramConnection"))
        sub = menu.addMenu("Telegram ⚠" if tg["lastError"] else "Telegram")
        for label, key, on in (("Notifications Telegram", "telegramEnabled", prefs.get("telegramEnabled")),
                               ("Toujours envoyer (même si je suis devant l'ordi)", "telegramAlwaysSend", tg["alwaysSend"]),
                               ("Activer par défaut pour les nouveaux projets", "telegramOnForNewProjects", tg["onForNew"]),
                               ("Commandes depuis Telegram", "telegramRemoteEnabled", tg["remoteEnabled"])):
            add(sub, label, lambda k=key, v=on: app.set_setting(k, not v), bool(on))
        if tg["remoteEnabled"]:
            if tg["unlockedUntil"] and tg["unlockedUntil"] > time.time():
                until = time.strftime("%H:%M", time.localtime(tg["unlockedUntil"]))
                add(sub, f"Verrouiller maintenant (déverrouillé jusqu'à {until})", app.telegram.lock.lock)
            else:
                add(sub, "Verrouillé (envoie /unlock et le code)", lambda: None, enabled=False)
        sub.addSeparator()
        for folder in sorted(tg["projects"], key=lambda f: folder_name(f).lower()):
            add(sub, folder_name(folder), lambda f=folder: app.toggle_telegram_project(f), bool(tg["projects"][folder]))
        sub.addSeparator()
        add(sub, "Configurer Telegram…", lambda: app.open_settings("telegramConnection"))
        if tg["lastError"]:
            add(sub, f"Dernier envoi échoué : {tg['lastError']}", lambda: None, enabled=False)


class App:
    def __init__(self, qt):
        self.qt = qt
        self.board = SessionBoard()
        self.store = SessionStore()
        self.hub = self.widget = self.settings_window = self.welcome = self.telegram = None
        self._pending_state = False
        self._quitting = False

        try:
            claude_hooks.install_hook_program()
        except OSError as error:
            print(f"cube-hook: {error}")
        # Real sessions first, so the cube does not fall asleep and wake up at launch.
        self.board.apply_real_sessions(self.store.load_now())
        self.board.on_change = self.state_changed
        self.board.play_sound = sound.play
        self.board.cue_sound = self._cue_sound
        self.store.on_change = self._sessions_changed
        self.store.start()
        prefs.connect(lambda key: self.state_changed())
        self.tray = Tray(self)
        self.hotkey = HotKey(self.toggle_widget)
        qt.installNativeEventFilter(self.hotkey)
        from .telegram import Telegram
        self.telegram = Telegram(self)
        from .widget import Widget
        self.widget = Widget(self)
        self._send_state()
        qt.aboutToQuit.connect(self._stop)
        if not prefs.get("welcomeShown") and claude_hooks.ClaudeHooks().state != claude_hooks.CONNECTED:
            QTimer.singleShot(0, self.open_welcome)

    def _stop(self):
        if self.hub:
            self.hub.stop_all()
        self.tray.icon.hide()

    # State

    def _sessions_changed(self, snapshots):
        self.board.apply_real_sessions(snapshots)
        if self.telegram:
            self.telegram.update([s.file for s in snapshots])
            self.telegram.note_projects([s.folder for s in self.board.sessions if s.folder])

    def state_changed(self):
        # Several changes in the same turn of the loop send one state.
        if not self._pending_state:
            self._pending_state = True
            loop.idle_add(self._send_state)

    def _send_state(self):
        self._pending_state = False
        if self._quitting:
            return
        if self.hub:
            self.hub.refresh()
        self.tray.show(self.board.cube_mood)
        self.send_state_to_widget()
        if self.settings_window:
            self.settings_window.state_changed()

    def send_state_to_widget(self):
        state = self.board.state()
        state["widget"] = {k: prefs.get(k) for k in ("widgetScale", "widgetCollapsed", "widgetVisible")}
        state["telegram"] = self.telegram_state()
        self.widget.apply(state)

    def _cue_sound(self, name):
        """The active project's sound, played by the widget's cube when its animation starts."""
        if prefs.get("widgetVisible") and self.widget and self.widget.view.is_ready:
            self.widget.view.push("cue", name)
        else:
            sound.play(name)

    def telegram_state(self):
        return {
            "enabled": bool(prefs.get("telegramEnabled")) and bool(prefs.get("telegramChatID")),
            "configured": bool(prefs.get("telegramChatID")),
            "alwaysSend": prefs.get("telegramAlwaysSend"),
            "onForNew": prefs.get("telegramOnForNewProjects"),
            "projects": prefs.get("telegramProjects"),
            "remoteEnabled": prefs.get("telegramRemoteEnabled"),
            "remoteProjects": prefs.get("telegramRemoteProjects"),
            "lastError": getattr(self.telegram, "last_error", None),
            "unlockedUntil": getattr(self.telegram, "unlocked_until", None),
        }

    # Small helpers for the windows

    @staticmethod
    def cursor():
        return QCursor.pos()

    @staticmethod
    def add_action(menu, text, action, checked=None, enabled=True):
        a = QAction(text.replace("&", "&&"), menu)
        if checked is not None:
            a.setCheckable(True)
            a.setChecked(checked)
        a.setEnabled(enabled)
        a.triggered.connect(lambda *_: action())
        menu.addAction(a)
        return a

    @staticmethod
    def present(window):
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    def notify(self, title, body):
        self.tray.icon.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information)

    # Actions

    def open_session(self, session_id):
        self._hub().open(next((s for s in self.board.sessions if s.id == session_id), None))

    def open_hub(self):
        self._hub().show()

    def new_session(self):
        self._hub().new_project()

    def toggle_widget(self):
        prefs.set("widgetVisible", not prefs.get("widgetVisible"))

    def open_settings(self, page=None):
        if self.settings_window is None:
            from .settings import SettingsWindow
            self.settings_window = SettingsWindow(self)
        self.settings_window.show_page(page)

    def open_welcome(self):
        if self.welcome is None:
            from .welcome import WelcomeWindow
            self.welcome = WelcomeWindow(self)
        self.welcome.show()

    def set_setting(self, key, value):
        if key == "telegramRemoteEnabled" and value and not self.telegram.lock.is_set_up:
            # Without an unlock code, the commands cannot be turned on: its page opens instead.
            self.open_settings("telegramCommands")
        else:
            prefs.set(key, value)

    def toggle_telegram_project(self, folder):
        projects = prefs.get("telegramProjects")
        projects[folder] = not projects.get(folder, prefs.get("telegramOnForNewProjects"))
        prefs.set("telegramProjects", projects)

    def toggle_remote_project(self, folder):
        allowed = prefs.get("telegramRemoteProjects")
        prefs.set("telegramRemoteProjects", [f for f in allowed if f != folder] if folder in allowed else allowed + [folder])

    def debug(self, action):
        b = self.board
        if action.startswith("back") and action[4:].isdigit():
            return b.debug_set_back_count(int(action[4:]))
        {
            "real": b.show_real_sessions,
            "none": lambda: b.debug_set_active_status(None),
            "working": lambda: b.debug_set_active_status("working"),
            "waiting": lambda: b.debug_set_active_status("waiting"),
            "finishAnswer": b.debug_finish_answer,
            "completeTask": b.debug_complete_task,
            "backWaits": b.debug_back_card_starts_waiting,
            "hubDemo": lambda: self._hub().toggle_demo(),
            "welcome": self.open_welcome,
        }[action]()

    def quit_app(self, ask=True):
        if ask and self.hub and self.hub.has_running_projects() and not self.hub.confirm_quit():
            return
        self._quitting = True
        self.qt.exit()      # quit() would give up if a window hides instead of closing

    def _hub(self):
        if self.hub is None:
            from .hub import Hub
            self.hub = Hub(self)
        return self.hub

    def run_arguments(self, arguments, first_launch=False):
        if "--quit" in arguments:
            self.quit_app(ask=False)
        elif "--settings" in arguments:
            self.open_settings()
        elif "--background" not in arguments and not (first_launch and self.welcome_pending()):
            self.open_hub()

    @staticmethod
    def welcome_pending():
        return not prefs.get("welcomeShown") and claude_hooks.ClaudeHooks().state != claude_hooks.CONNECTED


# One app at a time

def server_name() -> str:
    """One per user and settings folder (so a test copy does not disturb the real one)."""
    who = f"{getpass.getuser()}|{C.config_directory()}".lower()
    return "cube-hub-" + hashlib.sha256(who.encode()).hexdigest()[:16]


def send_to_running_app(arguments) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(server_name())
    if not socket.waitForConnected(2000):
        return False
    winapi.user32.AllowSetForegroundWindow(-1)   # the running app may bring its window forward
    socket.write(json.dumps(arguments).encode() + b"\n")
    socket.waitForBytesWritten(1000)
    socket.waitForDisconnected(2000)
    return True


def listen(app):
    server = QLocalServer(app.qt)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(server_name())

    def connected():
        socket = server.nextPendingConnection()

        def read():
            if socket.canReadLine():
                try:
                    arguments = json.loads(bytes(socket.readLine()).decode())
                except ValueError:
                    arguments = ["--background"]
                socket.disconnectFromServer()
                QTimer.singleShot(0, lambda: app.run_arguments(arguments))
        socket.readyRead.connect(read)
        socket.disconnected.connect(socket.deleteLater)
        read()
    server.newConnection.connect(connected)
    return server


def make_qt():
    # The pages keep working while their window is hidden: the terminals go on behind.
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-background-timer-throttling "
                          "--disable-renderer-backgrounding --disable-backgrounding-occluded-windows")
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    web.register_scheme()
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("Cube Hub")
    qt.setQuitOnLastWindowClosed(False)
    qt.setStyle("Fusion")
    qt.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    qt.setStyleSheet(MENU_STYLE)
    qt.setWindowIcon(QIcon(str(C.RESOURCES_DIR / "icon.png")))
    loop.init()
    return qt


def main():
    arguments = sys.argv[1:]
    C.config_directory().mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(C.config_directory() / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        qt = QApplication(sys.argv[:1])
        send_to_running_app(arguments)
        return 0
    if "--quit" in arguments:
        return 0
    if sys.stdout is None:   # pythonw: messages go to a file, started again at each launch
        sys.stdout = sys.stderr = open(C.config_directory() / "cube-hub.log", "w", encoding="utf-8", buffering=1)
    qt = make_qt()
    app = App(qt)
    server = listen(app)
    app.run_arguments(arguments, first_launch=True)
    code = qt.exec()
    server.close()
    lock.unlock()
    # Everything is saved and the terminals are stopped: no need to take Qt apart piece by piece.
    sys.stdout.flush()
    os._exit(code)
