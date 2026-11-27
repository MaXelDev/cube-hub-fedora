"""Opens one settings page (or the welcome window) with demo values, saves it as PNG and quits.
Isolated settings, no network. tools/headless.sh python3 tools/settings-snapshot.py <page|welcome> out.png"""
import os
import sys
import tempfile

tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tmp
os.environ["CUBE_WIDGET_DIR"] = tmp
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gtk  # noqa: E402

from cubehub.app import App  # noqa: E402
from cubehub.prefs import prefs  # noqa: E402

page, out = sys.argv[1], sys.argv[2]
App.dbus_OpenWelcome = lambda self, *a, **k: None


class Snap(App):
    def do_command_line(self, line):
        prefs.set("telegramBotName", "cube_demo_bot")
        prefs.set("telegramChatID", 1)
        prefs.set("telegramChatName", "Alex")
        prefs.set("telegramRemoteEnabled", True)
        prefs.set("telegramProjects", {"/home/demo/Site": True, "/home/demo/Notes": False})
        prefs.set("hubThemes", [{"id": "a", "name": "Freelance", "colorIndex": 0}, {"id": "b", "name": "Perso",
                                                                                   "colorIndex": 1}])
        prefs.set("hubThemeOfProject", {"/home/demo/Site": "a"})
        if page == "welcome":
            from cubehub.welcome import WelcomeWindow
            self.win = WelcomeWindow(self)
            self.win.present()
        else:
            self.dbus_OpenSettings(page)
            self.win = self.settings_window
        GLib.timeout_add(1200, self.shot)
        return 0

    def shot(self):
        win = self.win
        w, h = win.get_width(), win.get_height()
        snap = Gtk.Snapshot()
        bg = Gdk.RGBA()
        bg.parse(os.environ.get("BG", "#fafafa"))
        snap.append_color(bg, Graphene.Rect().init(0, 0, w, h))
        for part in (win.get_titlebar(), win.get_child()):
            if part:
                win.snapshot_child(part, snap)
        win.get_native().get_renderer().render_texture(snap.to_node(), None).save_to_png(out)
        print("wrote", out, w, h)
        self.quit()
        return False


app = Snap()
app.set_application_id("io.github.CubeHub.Snapshot")
sys.exit(app.run([sys.argv[0]]))
