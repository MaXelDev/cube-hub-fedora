"""The app (port of AppDelegate + WidgetWindowController, minus the drawing, done by the
GNOME Shell extension). Runs without a window, owns the sessions and the settings, and
talks to the extension on D-Bus: it sends the state (StateChanged) and sound cues
(CueSound); the extension calls the methods below (clicks, menus)."""
import json
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import claude_hooks, sound, terminal  # noqa: E402
from . import constants as C  # noqa: E402
from .board import SessionBoard  # noqa: E402
from .prefs import prefs  # noqa: E402
from .sessions import SessionStore  # noqa: E402

INTERFACE = """
<node>
  <interface name="io.github.CubeHub">
    <method name="GetState"><arg type="s" direction="out"/></method>
    <method name="Activate"><arg type="s" name="id"/></method>
    <method name="OpenSession"><arg type="s" name="id"/></method>
    <method name="OpenHub"/>
    <method name="NewSession"/>
    <method name="OpenSettings"><arg type="s" name="page"/></method>
    <method name="OpenWelcome"/>
    <method name="PlaySound"><arg type="s" name="name"/></method>
    <method name="SetSetting"><arg type="s" name="key"/><arg type="s" name="json"/></method>
    <method name="ToggleTelegramProject"><arg type="s" name="folder"/></method>
    <method name="ToggleRemoteProject"><arg type="s" name="folder"/></method>
    <method name="Debug"><arg type="s" name="action"/></method>
    <method name="Quit"/>
    <signal name="StateChanged"><arg type="s"/></signal>
    <signal name="CueSound"><arg type="s"/></signal>
  </interface>
</node>"""

# Settings the extension may change (anything else is refused).
EXTENSION_SETTINGS = {"widgetScale", "widgetCollapsed", "widgetVisible", "widgetTopLeft", "telegramEnabled",
                      "telegramAlwaysSend", "telegramOnForNewProjects", "telegramRemoteEnabled", "launchAtLogin"}

AUTOSTART = GLib.get_user_config_dir() + "/autostart/io.github.CubeHub.desktop"


def launch_at_login() -> bool:
    return GLib.file_test(AUTOSTART, GLib.FileTest.EXISTS)


def set_launch_at_login(on: bool):
    if on:
        GLib.mkdir_with_parents(GLib.path_get_dirname(AUTOSTART), 0o755)
        GLib.file_set_contents(AUTOSTART, (
            "[Desktop Entry]\nType=Application\nName=Cube Hub\n"
            f"Exec={sys.executable} -m cubehub --background\nPath={C.ROOT_DIR}\n"
            "X-GNOME-Autostart-enabled=true\nNoDisplay=true\n").encode())
    elif launch_at_login():
        Gio.File.new_for_path(AUTOSTART).delete(None)


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=C.APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.board = SessionBoard()
        self.store = SessionStore()
        self.connection = None
        self._registration = 0
        self._pending_state = False
        self.hub = self.settings_window = self.welcome = self.telegram = None

    # D-Bus (called by GApplication before startup, on its own connection)

    def do_dbus_register(self, connection, path):
        Gtk.Application.do_dbus_register(self, connection, path)
        node = Gio.DBusNodeInfo.new_for_xml(INTERFACE)
        self.connection = connection
        self._registration = connection.register_object(C.DBUS_PATH, node.interfaces[0], self._on_call, None, None)
        return True

    def do_dbus_unregister(self, connection, path):
        if self._registration:
            connection.unregister_object(self._registration)
            self._registration = 0
        Gtk.Application.do_dbus_unregister(self, connection, path)

    def _on_call(self, connection, sender, path, interface, method, params, invocation):
        args = params.unpack()
        try:
            result = getattr(self, "dbus_" + method)(*args)
        except Exception as error:   # a bad call must never stop the app
            invocation.return_dbus_error("io.github.CubeHub.Error", str(error))
            return
        invocation.return_value(GLib.Variant("(s)", (result,)) if method == "GetState" else None)

    def _emit(self, signal, value):
        if self.connection:
            self.connection.emit_signal(None, C.DBUS_PATH, C.DBUS_NAME, signal, GLib.Variant("(s)", (value,)))

    # Life cycle

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()   # no window most of the time: stay alive
        claude_hooks.install_hook_program()
        # Real sessions first, so the cube does not fall asleep and wake up at launch.
        self.board.apply_real_sessions(self.store.load_now())
        self.board.on_change = self.state_changed
        self.board.play_sound = sound.play
        self.board.cue_sound = lambda name: self._emit("CueSound", name)
        self.store.on_change = self._sessions_changed
        self.store.start()
        prefs.connect(lambda key: self.state_changed())
        self._telegram()   # notifier + remote, if the Telegram module is there
        if not prefs.get("welcomeShown") or claude_hooks.ClaudeHooks().state != claude_hooks.CONNECTED:
            GLib.idle_add(lambda: (self.dbus_OpenWelcome(only_if_needed=True), False)[1])

    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        if "--quit" in args:
            self.quit()
        elif "--settings" in args:
            self.dbus_OpenSettings("")
        elif "--background" not in args and command_line.get_is_remote():
            # Opened again (menu of apps): show the Cube Hub, like the original's "reopen".
            self.dbus_OpenHub()
        return 0

    def _sessions_changed(self, snapshots):
        self.board.apply_real_sessions(snapshots)
        prefs_projects = [s.folder for s in self.board.sessions if s.folder]
        if self.telegram:
            self.telegram.update([s.file for s in snapshots])
            self.telegram.note_projects(prefs_projects)

    def state_changed(self):
        # Several changes in the same turn of the loop make one signal.
        if not self._pending_state:
            self._pending_state = True
            GLib.idle_add(self._send_state)

    def telegram_state(self):
        return json.loads(self.dbus_GetState())["telegram"]

    def _send_state(self):
        self._pending_state = False
        if self.hub:
            self.hub.refresh()
        self._emit("StateChanged", self.dbus_GetState())
        return False

    # Methods

    def dbus_GetState(self):
        state = self.board.state()
        state["widget"] = {k: prefs.get(k) for k in ("widgetScale", "widgetCollapsed", "widgetVisible", "widgetTopLeft")}
        state["telegram"] = {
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
        state["launchAtLogin"] = launch_at_login()
        state["hubOpenTTYs"] = self.hub.ttys() if self.hub else []
        return json.dumps(state)

    def dbus_Activate(self, session_id):
        self.board.activate(session_id)

    def dbus_OpenSession(self, session_id):
        session = next((s for s in self.board.sessions if s.id == session_id), None)
        self._hub().open(session)

    def dbus_OpenHub(self):
        self._hub().show()

    def dbus_NewSession(self):
        self._hub().new_project()

    def dbus_OpenSettings(self, page):
        if self.settings_window is None:
            from .settings import SettingsWindow
            self.settings_window = SettingsWindow(self)
        self.settings_window.show_page(page or None)

    def dbus_OpenWelcome(self, only_if_needed=False):
        if self.welcome is None:
            from .welcome import WelcomeWindow
            self.welcome = WelcomeWindow(self)
        if only_if_needed:
            self.welcome.show_if_needed()
        else:
            self.welcome.present()

    def dbus_PlaySound(self, name):
        sound.play(name)

    def dbus_SetSetting(self, key, value):
        if key not in EXTENSION_SETTINGS:
            raise ValueError(f"unknown setting {key}")
        value = json.loads(value)
        if key == "launchAtLogin":
            set_launch_at_login(bool(value))
            self.state_changed()
        elif key == "telegramRemoteEnabled" and value and not (self.telegram and self.telegram.lock.is_set_up):
            # Without an unlock code, the commands cannot be turned on: its page opens instead.
            self.dbus_OpenSettings("telegramCommands")
        else:
            prefs.set(key, value)

    def dbus_ToggleTelegramProject(self, folder):
        projects = prefs.get("telegramProjects")
        projects[folder] = not projects.get(folder, prefs.get("telegramOnForNewProjects"))
        prefs.set("telegramProjects", projects)

    def dbus_ToggleRemoteProject(self, folder):
        allowed = prefs.get("telegramRemoteProjects")
        prefs.set("telegramRemoteProjects", [f for f in allowed if f != folder] if folder in allowed else allowed + [folder])

    def dbus_Debug(self, action):
        b = self.board
        actions = {
            "real": b.show_real_sessions,
            "none": lambda: b.debug_set_active_status(None),
            "working": lambda: b.debug_set_active_status("working"),
            "waiting": lambda: b.debug_set_active_status("waiting"),
            "finishAnswer": b.debug_finish_answer,
            "completeTask": b.debug_complete_task,
            "backWaits": b.debug_back_card_starts_waiting,
            "hubDemo": lambda: self._hub().toggle_demo(),
            "welcome": self.dbus_OpenWelcome,
        }
        if action.startswith("back"):
            actions.setdefault(action, lambda: b.debug_set_back_count(int(action[4:])))
        actions[action]()

    def dbus_Quit(self):
        # Quitting stops the Claude sessions running in the Hub: ask first.
        if self.hub and self.hub.has_running_projects():
            self.hub.confirm_quit(self.quit)
        else:
            self.quit()

    # Parts written in their own modules

    def _hub(self):
        if self.hub is None:
            from .hub import Hub
            self.hub = Hub(self)
        return self.hub

    def _telegram(self):
        try:
            from .telegram import Telegram
        except ImportError:
            return
        self.telegram = Telegram(self)


def main():
    GLib.set_prgname("cube-hub")
    GLib.set_application_name("Cube Hub")
    return App().run(sys.argv)
