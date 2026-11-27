"""Opens the Hub's demo, saves it as PNG and quits (checks the drawing; isolated settings).
python3 tools/hub-snapshot.py out.png [width height]"""
import os
import sys
import tempfile

tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tmp
os.environ["CUBE_WIDGET_DIR"] = tmp
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Graphene, Gtk  # noqa: E402

from cubehub.app import App  # noqa: E402
from cubehub.prefs import prefs  # noqa: E402

out = sys.argv[1]
size = [int(v) for v in sys.argv[2:4]] or [1100, 700]
prefs.set("hubWindowSize", size)
App.dbus_OpenWelcome = lambda self, *a, **k: None
App.application_id = None


def black():
    c = Gdk.RGBA()
    c.parse("#000000")
    return c


class Snap(App):
    def do_command_line(self, line):
        self.dbus_Debug("hubDemo")
        if os.environ.get("DRAG_TEST"):
            GLib.timeout_add(800, self.drag_test)
        GLib.timeout_add(1500, self.shot)
        return 0

    def drag_test(self):
        # Drags "notes" (unthemed, last) up into the first theme, then checks where it went.
        lst = self.hub.list
        lst.begin_drag("row-session-hub-demo-notes")
        lst.update_drag(-1000)
        print("drop target", lst.drop_target(), "destination", lst.destination())
        lst.end_drag()
        GLib.idle_add(lambda: print("freelance:", [i.obj.project_name for i in self.hub._sections()[0].items]) and False)
        return False

    def shot(self):
        win = self.hub.window
        w, h = win.get_width(), win.get_height()
        print("size", w, h, win.get_mapped())
        # The display may never paint (broadway without a browser): draw the window's parts here.
        snap = Gtk.Snapshot()
        snap.append_color(black(), Graphene.Rect().init(0, 0, w, h))
        for part in (win.get_titlebar(), win.get_child()):
            win.snapshot_child(part, snap)
        node = snap.to_node()
        texture = win.get_native().get_renderer().render_texture(node, None)
        texture.save_to_png(out)
        for e in self.hub.list.elements:
            print(e.id[:28], e.kind, round(e.base), e.height, e.y and round(e.y), e.widget.get_mapped(), e.widget.get_child_visible())
        print("wrote", out, w, h)
        self.quit()
        return False


app = Snap()
app.set_application_id("io.github.CubeHub.Snapshot")
sys.exit(app.run([sys.argv[0]]))
