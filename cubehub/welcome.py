"""The welcome window (port of WelcomeWindow.swift): shown at first launch while Claude Code is
not connected; explains the cube and connects the hooks in one click."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import claude_hooks  # noqa: E402
from . import constants as C  # noqa: E402
from .prefs import prefs  # noqa: E402
from .settings import label, status  # noqa: E402

W = C.Welcome
CSS = f"""
.cube-welcome .title {{ font-size: 1.4em; font-weight: bold; }}
.cube-welcome .detail {{ opacity: 0.6; }}
.cube-welcome .small {{ font-size: smaller; opacity: 0.6; }}
.cube-welcome .heading {{ font-weight: bold; }}
.cube-welcome .ok {{ color: {C.Colors.completed}; font-weight: bold; }}
.cube-welcome .bad {{ color: {C.Colors.waiting}; }}
.cube-welcome .box {{ background: alpha(currentColor, 0.05); border: 1px solid alpha(currentColor, 0.1);
  border-radius: 8px; padding: 12px; }}
.cube-welcome .mono {{ font-family: monospace; font-size: 11px; }}
"""


class WelcomeWindow(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Bienvenue", hide_on_close=True, resizable=False)
        self.app = app
        self.hooks = claude_hooks.ClaudeHooks()
        self.error = None
        self.add_css_class("cube-welcome")
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)   # dark, like the Hub
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.set_default_size(W.width, -1)

    def show_if_needed(self):
        if prefs.get("welcomeShown"):
            return
        self.hooks.refresh()
        if self.hooks.state != claude_hooks.CONNECTED:
            self.present()

    def present(self):
        prefs.set("welcomeShown", True)
        self.hooks.refresh()
        self.rebuild()
        super().present()

    def rebuild(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(24)
        root.set_size_request(W.width - 48, -1)

        top = Gtk.Box(spacing=14)
        icon = Gtk.Image.new_from_file(str(C.RESOURCES_DIR / "icon.png"))
        icon.set_pixel_size(W.icon_size)
        icon.set_valign(Gtk.Align.START)
        top.append(icon)
        intro = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        intro.append(label("Bienvenue dans Cube Hub", "title"))
        intro.append(label("Le cube te montre ce que font tes sessions Claude Code : bleu quand Claude bosse, orange "
                           "quand il attend ta réponse, vert quand c'est fini.", "detail"))
        top.append(intro)
        root.append(top)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.add_css_class("box")
        for w in self._content():
            box.append(w)
        root.append(box)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        st = self.hooks.state
        if st == claude_hooks.CONNECTED:
            buttons.append(self._button("C'est parti", self.close, default=True))
        elif st == claude_hooks.UNREADABLE:
            buttons.append(self._button("Fermer", self.close, default=True))
        else:
            buttons.append(self._button("Plus tard", self.close))
            buttons.append(self._button("Brancher Claude Code", self._connect, default=True))
        root.append(buttons)
        self.set_child(root)

    def _button(self, text, action, default=False):
        b = Gtk.Button(label=text)
        if default:
            b.add_css_class("suggested-action")
            self.set_default_widget(b)
        b.connect("clicked", lambda *a: action())
        return b

    def _connect(self):
        try:
            self.hooks.connect()
            self.error = None
        except Exception as error:
            self.error = f"Échec : {error}"
        self.rebuild()

    def _content(self):
        h = self.hooks
        if h.state == claude_hooks.CONNECTED:
            parts = [label("✓ Claude Code est branché", "ok"),
                     label("Les sessions déjà ouvertes apparaissent à leur prochain message. Les nouvelles, tout de "
                           "suite.", "detail"),
                     label(f"Le cube vit en haut à droite de ton écran ({C.Window.toggle_hotkey_label} pour le "
                           "montrer ou le cacher) et dans la barre du haut. Double-clic sur une carte pour ouvrir le "
                           "Cube Hub.", "detail")]
            if h.last_backup:
                parts.append(label(f"Copie de ton ancien fichier : {h.last_backup}", "small", selectable=True))
            return parts
        if h.state == claude_hooks.UNREADABLE:
            return [label("⚠ Ton fichier de réglages de Claude Code est illisible", "bad", "heading"),
                    label(f"~/.claude/settings.json : {h.reason}. Cube Hub n'y touche pas. Corrige-le, ou ajoute les "
                          "hooks à la main (voir le README), puis rouvre cette fenêtre.", "detail")]
        parts = [label("Brancher Claude Code", "heading"),
                 label("Pour suivre tes sessions, Cube Hub ajoute des « hooks » à Claude Code : à chaque étape "
                       "(message, outil, fin de réponse…), Claude Code lance un petit programme qui note l'état de la "
                       "session sur ton ordi. Rien ne quitte ton ordi.", "detail"),
                 label("Ce qui change : des lignes ajoutées à ~/.claude/settings.json. Une copie du fichier est faite "
                       "avant, et tes autres réglages et hooks restent tels quels.", "detail")]
        if not claude_hooks.is_claude_code_installed():
            parts.append(label("⚠ Claude Code n'a pas l'air installé sur cet ordi.", "bad"))
            link = Gtk.LinkButton(uri=W.claude_code_url, label="Installer Claude Code", halign=Gtk.Align.START)
            parts.append(link)
        preview = label(h.preview, "mono", wrap=False, selectable=True)
        preview.set_valign(Gtk.Align.START)
        scroll = Gtk.ScrolledWindow(child=preview, min_content_height=W.preview_height)
        parts.append(Gtk.Expander(label="Voir les lignes ajoutées", child=scroll))
        if self.error:
            parts.append(status(False, self.error))
        return parts
