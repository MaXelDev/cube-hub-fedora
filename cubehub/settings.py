"""The settings window (port of Settings/*.swift): a sidebar with seven pages — Général,
Widget, Sons, Cube Hub, and Telegram's Connexion, Notifications, Commandes — each made of
grouped rows like the original's grouped forms. Pages are rebuilt when they are shown and
after an action; switches and sliders write the settings directly."""
import os

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import claude_hooks, sound  # noqa: E402
from . import constants as C  # noqa: E402
from . import hub_model as M  # noqa: E402
from .cube_view import rgba  # noqa: E402
from .prefs import prefs  # noqa: E402
from .sessions import tilde_path  # noqa: E402

S = C.Settings
T = C.Telegram

PAGES = [  # id, title, icon, color
    ("general", "Général", "emblem-system-symbolic", S.general_color),
    ("widget", "Widget", "view-paged-symbolic", S.widget_color),
    ("sounds", "Sons", "audio-volume-medium-symbolic", S.sounds_color),
    ("hub", "Cube Hub", "view-dual-symbolic", S.hub_color),
    ("telegramConnection", "Connexion", "mail-send-symbolic", S.telegram_connection_color),
    ("telegramNotifications", "Notifications", "preferences-system-notifications-symbolic",
     S.telegram_notifications_color),
    ("telegramCommands", "Commandes", "system-lock-screen-symbolic", S.telegram_commands_color),
]
TELEGRAM_PAGES = {"telegramConnection", "telegramNotifications", "telegramCommands"}

CSS = f"""
.cube-settings .sidebar-icon {{ border-radius: {S.icon_corner_radius}px; color: white;
  min-width: {S.icon_size}px; min-height: {S.icon_size}px; }}
{"".join(f".cube-settings .icon-{p[0]} {{ background: {p[3]}; }}" for p in PAGES)}
.cube-settings .group-title {{ font-weight: bold; margin: 14px 4px 6px 4px; }}
.cube-settings .group {{ background: alpha(currentColor, 0.05); border: 1px solid alpha(currentColor, 0.1);
  border-radius: 10px; }}
.cube-settings .row {{ padding: 8px 12px; }}
.cube-settings .row + .row {{ border-top: 1px solid alpha(currentColor, 0.08); }}
.cube-settings .detail, .cube-settings .footer {{ font-size: smaller; opacity: 0.6; }}
.cube-settings .footer {{ margin: 6px 4px 0 4px; }}
.cube-settings .tertiary {{ opacity: 0.4; }}
.cube-settings .ok {{ color: {C.Colors.completed}; }}
.cube-settings .bad {{ color: {C.Colors.waiting}; }}
.cube-settings .mono {{ font-family: monospace; }}
.cube-settings .dot {{ border-radius: 99px; min-width: {S.theme_dot_size}px; min-height: {S.theme_dot_size}px; }}
.cube-settings button.destructive {{ color: #FF3B30; }}
.cube-settings button.compact {{ min-width: 18px; padding: 2px 3px; }}
.cube-settings .qr {{ background: white; border-radius: 8px; padding: 10px; }}
"""


# Small building blocks

def label(text, *classes, wrap=True, xalign=0.0, markup=False, selectable=False):
    lb = Gtk.Label(xalign=xalign, wrap=wrap, selectable=selectable)
    lb.set_markup(text) if markup else lb.set_text(text)
    if wrap:
        lb.set_wrap_mode(2)   # Pango.WrapMode.WORD_CHAR
        lb.set_max_width_chars(1)   # wraps to the width given, instead of growing the window
    for c in classes:
        lb.add_css_class(c)
    return lb


def setting_label(title, detail=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    box.append(label(title))
    if detail:
        box.append(label(detail, "detail"))
    return box


def status(ok, title, detail=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    box.append(label(("✓ " if ok else "⚠ ") + title, "ok" if ok else "bad"))
    if detail:
        box.append(label(detail, "detail"))
    return box


def row(content, *controls):
    box = Gtk.Box(spacing=10)
    box.add_css_class("row")
    box.append(content)
    for c in controls:
        c.set_valign(Gtk.Align.CENTER)
        box.append(c)
    return box


def button(text, action, destructive=False, sensitive=True, tooltip=None, icon=None):
    b = Gtk.Button.new_from_icon_name(icon) if icon else Gtk.Button(label=text)
    if destructive:
        b.add_css_class("destructive")
    b.set_sensitive(sensitive)
    if tooltip:
        b.set_tooltip_text(tooltip)
    b.connect("clicked", lambda *a: action())
    return b


def switch(active, on_change, sensitive=True):
    sw = Gtk.Switch(active=bool(active), sensitive=sensitive)
    sw.connect("notify::active", lambda s, _: on_change(s.get_active()))
    return sw


def toggle_row(title, detail, key=None, active=None, on_change=None, sensitive=True):
    """A switch row bound to a setting (key), or to its own getter/setter."""
    value = prefs.get(key) if key else active
    return row(setting_label(title, detail),
               switch(value, on_change or (lambda v: prefs.set(key, v)), sensitive))


def group(title, rows, footer=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    if title:
        box.append(label(title, "group-title"))
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    inner.add_css_class("group")
    for r in rows:
        if isinstance(r, Gtk.Label):   # plain text inside a group gets the row's padding
            r = row(r)
        inner.append(r)
    box.append(inner)
    if footer is not None:
        box.append(footer if isinstance(footer, Gtk.Widget) else label(footer, "footer"))
    return box


def projects_of(key):
    """Projects of the "per project" lists, by folder name."""
    return sorted(prefs.get(key) if isinstance(prefs.get(key), list) else prefs.get(key).keys(),
                  key=lambda f: os.path.basename(f.rstrip("/")).lower())


class QRCode(Gtk.DrawingArea):
    def __init__(self, text, size):
        super().__init__()
        import qrcode
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
        qr.add_data(text)
        self.matrix = qr.get_matrix()
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def _draw(self, area, cr, w, h):
        n = len(self.matrix)
        cell = min(w, h) / n
        cr.set_source_rgb(0, 0, 0)
        for y, line in enumerate(self.matrix):
            for x, on in enumerate(line):
                if on:
                    cr.rectangle(x * cell, y * cell, cell + 0.2, cell + 0.2)
        cr.fill()


# The window

class SettingsWindow(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, hide_on_close=True)
        self.app = app
        self.set_default_size(*S.window_size)
        self.set_size_request(*S.minimum_window_size)
        self.add_css_class("cube-settings")
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.page = prefs.get("settingsPage") if prefs.get("settingsPage") in dict((p[0], p) for p in PAGES) \
            else "general"
        # Page state (like the original's @State): kept while the window lives.
        self.hooks_error = None
        self.token_error = self.chat_error = None
        self.changing_token = self.checking_token = self.sending_test = False
        self.test_result = None
        self.unlock_secret = None
        self.code_error = None
        self._chat_poll = 0
        self._chat_busy = False
        self._themes = None

        paned = Gtk.Box()
        self.sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.sidebar.add_css_class("navigation-sidebar")
        self.sidebar.set_size_request(S.sidebar_width, -1)
        self.sidebar.set_header_func(self._header)
        for pid, title, icon, color in PAGES:
            box = Gtk.Box(spacing=8)
            image = Gtk.Image.new_from_icon_name(icon)
            image.set_pixel_size(S.icon_symbol_size)
            image.set_valign(Gtk.Align.CENTER)
            image.add_css_class("sidebar-icon")
            image.add_css_class(f"icon-{pid}")
            box.append(image)
            box.append(Gtk.Label(label=title, xalign=0))
            r = Gtk.ListBoxRow(child=box)
            r.page = pid
            self.sidebar.append(r)
        self.sidebar.connect("row-selected", self._selected)
        side = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.sidebar)
        paned.append(side)
        paned.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        self.content = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        paned.append(self.content)
        self.set_child(paned)
        self.connect("hide", lambda *a: self._stop_chat_poll())

    def _header(self, r, before):
        if r.page == "telegramConnection":
            h = label("Telegram", "detail")
            h.set_margin_start(10)
            h.set_margin_top(10)
            r.set_header(h)
        else:
            r.set_header(None)

    def _selected(self, box, r):
        if r and r.page != self.page:
            self.page = r.page
            prefs.set("settingsPage", r.page)
            self.rebuild()

    def show_page(self, page=None):
        if page in dict((p[0], p) for p in PAGES):
            self.page = page
            prefs.set("settingsPage", page)
        index = [p[0] for p in PAGES].index(self.page)
        self.sidebar.select_row(self.sidebar.get_row_at_index(index))
        self.rebuild()
        self.present()

    def rebuild(self):
        title = dict((p[0], p[1]) for p in PAGES)[self.page]
        self.set_title(f"Telegram – {title}" if self.page in TELEGRAM_PAGES else title)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for side in ("start", "end", "bottom"):
            getattr(box, f"set_margin_{side}")(20)
        box.set_margin_top(6)
        for part in getattr(self, "page_" + self.page)():
            box.append(part)
        self.content.set_child(box)
        if self.page == "telegramConnection":
            self._start_chat_poll()
        else:
            self._stop_chat_poll()

    @property
    def tg(self):
        return self.app.telegram

    # Général

    def page_general(self):
        hooks = claude_hooks.ClaudeHooks()
        st = hooks.state
        titles = {claude_hooks.CONNECTED: "Hooks Claude Code : branchés ✓",
                  claude_hooks.PARTIAL: "Hooks Claude Code : en partie",
                  claude_hooks.DISCONNECTED: "Hooks Claude Code : pas branchés",
                  claude_hooks.UNREADABLE: "Hooks Claude Code : fichier illisible"}
        details = {
            claude_hooks.CONNECTED: "Claude Code prévient Cube Hub à chaque étape de tes sessions. Débrancher retire "
                                    "seulement ces hooks de ~/.claude/settings.json (copie du fichier faite avant).",
            claude_hooks.PARTIAL: "Certains hooks manquent : le cube peut rater des étapes. Brancher ajoute ceux qui "
                                  "manquent, sans toucher aux autres.",
            claude_hooks.DISCONNECTED: "Sans eux, le cube ne voit pas tes sessions. Brancher les ajoute à "
                                       "~/.claude/settings.json (copie du fichier faite avant, tes autres réglages "
                                       "restent tels quels).",
            claude_hooks.UNREADABLE: f"~/.claude/settings.json : {hooks.reason}. Cube Hub n'y touche pas : corrige-le, "
                                     "ou ajoute les hooks à la main (voir le README).",
        }

        def run(change):
            try:
                change()
                self.hooks_error = None
            except Exception as error:
                self.hooks_error = f"Échec : {error}"
            self.rebuild()
        controls = []
        if st == claude_hooks.CONNECTED:
            controls.append(button("Débrancher", lambda: run(hooks.disconnect)))
        elif st != claude_hooks.UNREADABLE:
            controls.append(button("Brancher", lambda: run(hooks.connect)))
        claude_rows = [row(setting_label(titles[st], details[st]), *controls)]
        if self.hooks_error:
            claude_rows.append(label(self.hooks_error, "bad"))

        def set_launch(on):
            from .app import set_launch_at_login
            set_launch_at_login(on)
            self.app.state_changed()
        from .app import launch_at_login
        return [
            group("À l'écran", [toggle_row(
                "Afficher le widget",
                "Les cartes de tes sessions, toujours au-dessus des autres fenêtres. Raccourci "
                f"{C.Window.toggle_hotkey_label}, depuis n'importe quelle app. Le mini cube reste dans la barre du haut.",
                "widgetVisible")]),
            group("Claude Code", claude_rows),
            group("Démarrage", [toggle_row(
                "Lancer au démarrage de la session",
                "Ajouté dans ~/.config/autostart (Ajustements → Applications au démarrage). Si l'app change de place, "
                "recoche cette option.", active=launch_at_login(), on_change=set_launch)]),
        ]

    # Widget

    def page_widget(self):
        choices = C.Window.scale_choices
        dropdown = Gtk.DropDown.new_from_strings([f"{round(c * 100)} %" for c in choices])
        current = prefs.get("widgetScale")
        dropdown.set_selected(min(range(len(choices)), key=lambda i: abs(choices[i] - current)))
        dropdown.connect("notify::selected", lambda d, _: prefs.set("widgetScale", choices[d.get_selected()]))
        return [
            group("Apparence", [
                row(setting_label("Taille", "Aussi dans le clic droit sur le widget."), dropdown),
                toggle_row("Replié", "Seulement le cube, sans les cartes. Un clic sur le widget le replie ou le "
                           "déplie aussi.", "widgetCollapsed"),
            ]),
            group("Position", [row(
                setting_label("Place à l'écran", "Glisse le widget pour le déplacer : l'app retient sa place. Ce "
                              "bouton le remet en haut à droite de l'écran principal."),
                button("Remettre en haut à droite", lambda: prefs.remove("widgetTopLeft")))]),
        ]

    # Sons

    def _volume(self, value, on_change, preview=None):
        box = Gtk.Box(spacing=8)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        scale.set_draw_value(False)
        scale.set_value(value)
        scale.set_size_request(S.volume_slider_width, -1)
        percent = label(f"{round(value * 100)} %", wrap=False, xalign=1.0)
        percent.set_width_chars(5)

        def changed(s):
            percent.set_text(f"{round(s.get_value() * 100)} %")
            on_change(s.get_value())
        scale.connect("value-changed", changed)
        box.append(scale)
        box.append(percent)
        play = button("", lambda: preview(scale.get_value()), icon="media-playback-start-symbolic",
                      tooltip="Écouter")
        play.add_css_class("flat")
        if preview is None:   # keeps the sliders aligned with the ones below
            play.set_opacity(0)
            play.set_sensitive(False)
        box.append(play)
        return box

    def page_sounds(self):
        rows = []
        for name in C.Sound.order:
            rows.append(row(setting_label(C.Sound.titles[name], C.Sound.details[name]),
                            self._volume(sound.volume(name), lambda v, n=name: sound.set_volume(n, v),
                                         lambda v, n=name: sound.preview(n, v * sound.master()))))
        footer = Gtk.Box(spacing=8)
        footer.set_margin_top(6)
        footer.append(label("Multiplié par le volume général, par rapport au volume du système.", "footer"))
        footer.get_first_child().set_hexpand(True)

        def reset():
            sound.reset_volumes()
            self.rebuild()
        footer.append(button("Remettre les volumes d'origine", reset))
        return [
            group("Tous les sons", [
                toggle_row("Sons de l'app", "Désactivé, le cube ne fait plus aucun bruit. Les boutons ▶ marchent "
                           "quand même.", "soundsEnabled"),
                row(setting_label("Volume général", "Tous les sons d'un coup, par-dessus le volume de chacun. Aussi "
                                  "dans la barre d'outils du Cube Hub (🔊)."),
                    self._volume(sound.master(), lambda v: prefs.set("soundMasterVolume", v))),
            ]),
            group("Volume de chaque son", rows, footer),
        ]

    # Cube Hub (themes)

    @property
    def themes(self):
        if self.app.hub:
            return self.app.hub.themes
        if self._themes is None:
            self._themes = M.Themes()
        return self._themes

    def _themes_changed(self):
        if self.app.hub:
            self.app.hub.refresh()
        self.rebuild()

    def page_hub(self):
        themes = self.themes
        if not self.app.hub:
            self._themes = M.Themes()   # fresh from the settings file
            themes = self._themes
        H = C.Hub
        rows = []
        if not themes.themes:
            rows.append(label("Aucun thème pour l'instant : toutes les sessions sont dans « Sessions ».", "tertiary"))
        for i, theme in enumerate(themes.themes):
            tid = theme["id"]
            dot = Gtk.Box(valign=Gtk.Align.CENTER)
            dot.add_css_class("dot")
            color = M.theme_color(theme)
            css = Gtk.CssProvider()
            css.load_from_string(f"box {{ background: {color}; }}")
            dot.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            name = Gtk.Entry(text=theme.get("name", ""), hexpand=True, placeholder_text="Nom")
            name.connect("changed", lambda e, t=tid: (themes.rename(t, e.get_text()),
                                                      self.app.hub and self.app.hub.refresh()))
            count = sum(1 for v in themes.assignment.values() if v == tid)
            colors = Gtk.DropDown.new_from_strings(H.theme_color_names)
            colors.set_selected(theme.get("colorIndex", 0) % len(H.theme_colors))
            colors.set_size_request(S.color_picker_width, -1)
            colors.connect("notify::selected", lambda d, _, t=tid: (themes.set_color(t, d.get_selected()),
                                                                     self._themes_changed()))
            up = button("", lambda t=tid: (themes.move(t, -1), self._themes_changed()), icon="go-up-symbolic",
                        tooltip="Monter", sensitive=i > 0)
            down = button("", lambda t=tid: (themes.move(t, 1), self._themes_changed()), icon="go-down-symbolic",
                          tooltip="Descendre", sensitive=i < len(themes.themes) - 1)
            delete = button("", lambda t=tid: (themes.delete(t), self._themes_changed()), icon="user-trash-symbolic",
                            tooltip="Supprimer le thème (ses sessions vont dans « Sans thème »)")
            for b in (up, down, delete):
                b.add_css_class("flat")
                b.add_css_class("compact")
            line = Gtk.Box(spacing=4)
            line.add_css_class("row")
            for w in (dot, name, label("vide" if count == 0 else f"{count} projet{'s' if count > 1 else ''}",
                                       "detail", wrap=False), colors, up, down, delete):
                w.set_valign(Gtk.Align.CENTER)
                line.append(w)
            rows.append(line)
        new = Gtk.Entry(hexpand=True, placeholder_text="Nom du nouveau thème")
        add = button("Ajouter", lambda: None, sensitive=False)

        def add_theme(*a):
            text = new.get_text().strip()
            if text:
                themes.add(text)
                self._themes_changed()
        new.connect("changed", lambda e: add.set_sensitive(bool(e.get_text().strip())))
        new.connect("activate", add_theme)
        add.connect("clicked", add_theme)
        rows.append(row(new, add))
        return [group("Thèmes", rows,
                      "Pour ranger une session dans un thème : glisse sa carte dans le Cube Hub, ou clic droit sur sa "
                      "carte → Thème ▸. Supprimer un thème ne ferme aucune session : elles vont dans « Sans thème ».")]

    # Telegram – Connexion

    def page_telegramConnection(self):
        if not self.tg:
            return [label("Module Telegram indisponible.", "bad")]
        bot = prefs.get("telegramBotName")
        bot_rows = []
        if bot and not self.changing_token:
            def delete():
                self.tg.delete_token()
                self.rebuild()
            bot_rows.append(row(status(True, f"@{bot}", "Le token est rangé dans le trousseau GNOME."),
                                button("Changer", lambda: (setattr(self, "changing_token", True), self.rebuild())),
                                button("Supprimer", delete, destructive=True)))
        else:
            bot_rows.append(label("Dans Telegram, écris à @BotFather, envoie /newbot et suis ses questions. Il te "
                                  "donne un token : colle-le ici.", "detail"))
            entry = Gtk.PasswordEntry(hexpand=True, placeholder_text="123456:ABC…", show_peek_icon=False)
            save = button("Enregistrer", lambda: None, sensitive=False)

            def save_token(*a):
                token = entry.get_text()
                if not token or self.checking_token:
                    return
                self.checking_token = True
                self.token_error = None
                entry.set_text("")   # not kept on screen nor in memory longer than needed

                def done(error):
                    self.checking_token = False
                    self.token_error = error
                    if not error:
                        self.changing_token = False
                    self.rebuild()
                self.tg.save_token(token, done)
                self.rebuild()
            entry.connect("changed", lambda e: save.set_sensitive(bool(e.get_text()) and not self.checking_token))
            entry.connect("activate", save_token)
            save.connect("clicked", save_token)
            controls = [save]
            if self.checking_token:
                controls.insert(0, Gtk.Spinner(spinning=True))
            if self.changing_token:
                controls.append(button("Annuler", lambda: (setattr(self, "changing_token", False), self.rebuild())))
            bot_rows.append(row(entry, *controls))
            if self.token_error:
                bot_rows.append(row(status(False, self.token_error)))

        chat_rows = []
        if not bot:
            chat_rows.append(label("D'abord le token du bot.", "tertiary"))
        elif prefs.get("telegramChatID") is not None:
            def forget():
                self.tg.forget_chat()
                self.rebuild()
            chat_rows.append(row(status(True, f"Conversation avec {prefs.get('telegramChatName')}",
                                        "Les messages arrivent dans cette conversation."),
                                 button("Changer", forget)))
        else:
            chat_rows.append(label("Envoie un message à ton bot dans Telegram (par exemple « bonjour ») : l'app trouve "
                                   "ta conversation toute seule.", "detail"))
            waiting = Gtk.Box(spacing=8, hexpand=True)
            waiting.append(Gtk.Spinner(spinning=True))
            waiting.append(label("En attente de ton message…"))
            chat_rows.append(row(waiting, Gtk.LinkButton(uri=f"https://t.me/{bot}", label=f"Ouvrir @{bot}")))
            if self.chat_error:
                chat_rows.append(row(status(False, self.chat_error)))

        def send_test():
            self.sending_test = True
            self.test_result = None

            def done(mid):
                self.sending_test = False
                self.test_result = (True, "Message envoyé") if mid is not None else \
                    (False, self.tg.last_error or "échec")
                self.rebuild()
            self.tg.send("🧊 Cube Hub : les notifications Telegram fonctionnent !", done=done)
            self.rebuild()
        test_controls = [button("Envoyer un test", send_test, sensitive=self.tg.is_configured and not self.sending_test)]
        if self.sending_test:
            test_controls.insert(0, Gtk.Spinner(spinning=True))
        test_label = status(*self.test_result) if self.test_result else \
            setting_label("Message de test", "Vérifie que les messages arrivent bien sur ton téléphone.")
        test_rows = [row(test_label, *test_controls)]
        if self.tg.last_error and not self.test_result:
            test_rows.append(row(status(False, f"Dernier envoi échoué : {self.tg.last_error}")))
        return [group("1. Ton bot", bot_rows), group("2. Ta conversation avec le bot", chat_rows),
                group("3. Essai", test_rows)]

    def _start_chat_poll(self):
        if self._chat_poll or not self.tg:
            return

        def poll():
            if self.page != "telegramConnection" or not prefs.get("telegramBotName") \
                    or prefs.get("telegramChatID") is not None:
                self._chat_poll = 0
                return False
            if not self._chat_busy:
                self._chat_busy = True

                def done(error):
                    self._chat_busy = False
                    changed = error != self.chat_error or prefs.get("telegramChatID") is not None
                    self.chat_error = error
                    if changed and self.page == "telegramConnection" and self.get_visible():
                        self.rebuild()
                self.tg.detect_chat(done)
            return True
        if prefs.get("telegramBotName") and prefs.get("telegramChatID") is None:
            poll()
            self._chat_poll = GLib.timeout_add(int(T.chat_poll_interval * 1000), poll)

    def _stop_chat_poll(self):
        if self._chat_poll:
            GLib.source_remove(self._chat_poll)
            self._chat_poll = 0

    def _not_configured(self):
        if self.tg and self.tg.is_configured:
            return []
        return [group(None, [row(status(False, "Telegram n'est pas encore configuré",
                                        "Il faut d'abord ton bot et ta conversation (page Connexion)."),
                                 button("Configurer", lambda: self.show_page("telegramConnection")))])]

    # Telegram – Notifications

    def page_telegramNotifications(self):
        envoi = [
            toggle_row("Notifications Telegram", "Coupe tous les messages d'un coup, quels que soient les réglages "
                       "des projets.", "telegramEnabled"),
            toggle_row("Toujours envoyer", "Même si tu es devant l'ordi. Sinon, seulement après "
                       f"{int(T.away_delay // 60)} minutes sans souris ni clavier.", "telegramAlwaysSend"),
        ]
        if self.tg and self.tg.last_error:
            envoi.append(row(status(False, f"Dernier envoi échoué : {self.tg.last_error}")))
        messages = []
        for emoji, title, detail in (("✅", "Tâche finie", "Une tâche de la liste de Claude est terminée."),
                                     ("⏳", "Attend ta réponse", "Claude te pose une question ou demande une permission."),
                                     ("💬", "Réponse terminée", "Claude a fini de répondre, résumé en quelques puces.")):
            b = Gtk.Box(spacing=10)
            b.add_css_class("row")
            e = label(emoji, wrap=False)
            e.set_valign(Gtk.Align.START)
            b.append(e)
            b.append(setting_label(title, detail))
            messages.append(b)
        per_project = [toggle_row("Activer pour les nouveaux projets", "Un projet vu pour la première fois est "
                                  "activé ou non selon cette case.", "telegramOnForNewProjects")]
        projects = projects_of("telegramProjects")
        if not projects:
            per_project.append(label("Aucun projet pour l'instant.", "tertiary"))

        def set_on(folder, on):
            p = prefs.get("telegramProjects")
            p[folder] = on
            prefs.set("telegramProjects", p)
        for folder in projects:
            per_project.append(toggle_row(os.path.basename(folder.rstrip("/")), tilde_path(folder),
                                          active=self.tg.is_on(folder) if self.tg else False,
                                          on_change=lambda v, f=folder: set_on(f, v)))
        return self._not_configured() + [
            group("Envoi", envoi), group("Messages envoyés", messages),
            group("Par projet", per_project, "Même réglage que la cloche sur les cartes du widget et du Cube Hub."),
        ]

    # Telegram – Commandes

    def page_telegramCommands(self):
        tg = self.tg
        if not tg:
            return [label("Module Telegram indisponible.", "bad")]
        lock = tg.lock
        set_up = lock.is_set_up
        if not set_up and self.unlock_secret is None:
            from .telegram import new_secret
            self.unlock_secret = new_secret()
        remote_on = bool(prefs.get("telegramRemoteEnabled"))

        def set_remote(on):
            prefs.set("telegramRemoteEnabled", on)
            self.rebuild()
        commands = [toggle_row(
            "Commandes depuis Telegram",
            "Tes réponses aux notifications sont tapées dans la session. Désactivé, l'app ne lit aucun message de "
            "Telegram." if set_up else "Configure d'abord le code de déverrouillage, plus bas.",
            active=remote_on, on_change=set_remote, sensitive=set_up or remote_on)]
        if remote_on:
            if lock.is_unlocked:
                until = GLib.DateTime.new_from_unix_local(int(tg.unlocked_until)).format("%H:%M")
                commands.append(row(setting_label(f"🔓 Déverrouillé jusqu'à {until}",
                                                  "Se reverrouille tout seul à la fin, ou avec /lock."),
                                    button("Verrouiller maintenant", lambda: (lock.lock(), self.rebuild()))))
            else:
                commands.append(row(setting_label("🔒 Verrouillé", "Envoie /unlock suivi du code pour écrire à tes "
                                                  "sessions.")))

        allowed = []
        projects = projects_of("telegramProjects")
        if not projects:
            allowed.append(label("Aucun projet pour l'instant.", "tertiary"))

        def set_allowed(folder, on):
            current = [f for f in prefs.get("telegramRemoteProjects") if f != folder]
            prefs.set("telegramRemoteProjects", current + [folder] if on else current)
        for folder in projects:
            allowed.append(toggle_row(os.path.basename(folder.rstrip("/")), tilde_path(folder),
                                      active=tg.is_remote_allowed(folder),
                                      on_change=lambda v, f=folder: set_allowed(f, v)))

        from .telegram import log_path
        path = log_path()
        journal = [row(setting_label(
            "Journal des commandes",
            "Chaque message reçu est noté dans ~/.cube-widget/remote.log (jamais le code). Les messages envoyés à une "
            "session, les déverrouillages et les codes faux s'affichent aussi en notification sur l'ordi."),
            button("Ouvrir le journal", lambda: Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(
                str(path)).get_uri(), None), sensitive=path.exists()))]

        usage = []
        for n, command, detail in (
                ("1", "/unlock", f"puis le code de ton app (ou /unlock 123456 d'un coup) : déverrouillé "
                                 f"{T.unlock_duration // 60} minutes. Ton message avec le code est effacé."),
                ("2", "Réponds à une notification", "(glisse-la vers la gauche) : ton texte est envoyé à sa session."),
                ("3", "/sessions", "tes sessions et leur état : réponds à l'une d'elles pour lui écrire."),
                ("4", "/lock", "reverrouille tout de suite. /aide rappelle tout ça."),
                ("5", "/clear", "efface la conversation (Telegram ne laisse effacer que les messages de moins de "
                                "48 h).")):
            b = Gtk.Box(spacing=10)
            b.add_css_class("row")
            number = label(n, "detail", wrap=False)
            number.set_valign(Gtk.Align.START)
            b.append(number)
            b.append(label(f"<b>{GLib.markup_escape_text(command)}</b> "
                           f"<span alpha='60%'>{GLib.markup_escape_text(detail)}</span>", markup=True))
            usage.append(b)

        return self._not_configured() + [
            group("Commandes", commands),
            group("Projets autorisés", allowed,
                  "Seuls ces projets acceptent tes réponses depuis Telegram. Tous sont refusés au départ, nouveaux "
                  "projets compris. Aussi dans le Cube Hub : clic droit sur un projet → Commandes Telegram."),
            group("Journal", journal),
        ] + self._code_section(lock) + [group("Mode d'emploi", usage)]

    def _code_section(self, lock):
        from .telegram import DIGITS, base32, new_secret, setup_url
        if self.unlock_secret is None:
            if not lock.is_set_up:
                return []
            return [group("Code de déverrouillage", [row(
                status(True, "Code configuré", "Le secret est rangé dans le trousseau GNOME. Réinitialiser en crée "
                       "un nouveau."),
                button("Réinitialiser…", lambda: (setattr(self, "unlock_secret", new_secret()), self.rebuild())))])]
        secret = self.unlock_secret
        rows = [label("1. Scanne ce QR code avec une app de codes (Google Authenticator, Aegis, le gestionnaire de "
                      "mots de passe de ton téléphone…).", "detail")]
        qr = Gtk.Box(halign=Gtk.Align.CENTER)
        qr.add_css_class("qr")
        qr.append(QRCode(setup_url(secret), T.code_qr_size))
        rows.append(row(qr))
        key = base32(secret)
        rows.append(label("Ou tape cette clé à la main : " + " ".join(key[i:i + 4] for i in range(0, len(key), 4)),
                          "detail", "mono", selectable=True))
        code = Gtk.Entry(placeholder_text="123456", width_chars=8, max_length=8)
        code.add_css_class("mono")
        validate = button("Valider", lambda: None, sensitive=False)

        def confirm(*a):
            if sum(c.isdigit() for c in code.get_text()) != DIGITS:
                return
            if not lock.set_up(secret, code.get_text()):
                self.code_error = "Code faux : vérifie que c'est bien celui de « Cube Hub », puis réessaie."
            else:
                self.unlock_secret = None   # no longer shown
                self.code_error = None
            self.rebuild()
        code.connect("changed", lambda e: validate.set_sensitive(sum(c.isdigit() for c in e.get_text()) == DIGITS))
        code.connect("activate", confirm)
        validate.connect("clicked", confirm)
        controls = [code, validate]
        if lock.is_set_up:
            controls.append(button("Annuler", lambda: (setattr(self, "unlock_secret", None),
                                                       setattr(self, "code_error", None), self.rebuild())))
        rows.append(row(setting_label("2. Le code à 6 chiffres affiché",
                                      "Valider remplace l'ancien code : supprime l'ancien « Cube Hub » (ou "
                                      "« CubeWidget ») de ton app." if lock.is_set_up else None), *controls))
        if self.code_error:
            rows.append(row(status(False, self.code_error)))
        return [group("Code de déverrouillage", rows)]
