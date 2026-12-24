"""The widget's window: transparent, always on top, never focused. Only its cards catch the
mouse: elsewhere (the halo's margin) clicks reach the windows below. Windows decides that for a
whole window, so the pointer is watched to switch it. The drawing and the clicks are in
web/widget.js."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QMenu

from . import constants as C
from . import web, winapi
from .prefs import prefs

HALO_MARGIN, SCREEN_INSET = 20, 24          # web/constants.js, Window
CANVAS = (360 + 2 * HALO_MARGIN, 84 + 24 * C.BackCard.max_count + 2 * HALO_MARGIN)
WATCH_MS, DRAG_MS = 33, 8


class Widget:
    def __init__(self, app):
        self.app = app
        self.area = QRect()             # the cards, in the window
        self.follows_mouse = False      # the cube's eyes look at the pointer
        self._drag = None
        self._through = None
        self._last_pos = None
        self._ticks = 0
        self.view = web.View("widget.html", self, transparent=True)
        v = self.view
        T = Qt.WindowType
        v.setWindowFlags(T.Tool | T.FramelessWindowHint | T.WindowStaysOnTopHint | T.WindowDoesNotAcceptFocus
                         | T.NoDropShadowWindowHint)
        v.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        v.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        v.setWindowTitle("Cube Hub – widget")
        self.timer = QTimer()
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._watch)
        v.page().renderProcessTerminated.connect(self._page_crashed)
        g = QGuiApplication.instance()
        for signal in (g.screenAdded, g.screenRemoved, g.primaryScreenChanged):
            signal.connect(lambda *_: QTimer.singleShot(500, self.place))

    def _page_crashed(self, *_):
        self.view.is_ready = False
        QTimer.singleShot(500, self.view.reload)

    def on_page_ready(self):
        self.app.send_state_to_widget()

    # State

    def apply(self, state):
        w = state["widget"]
        self.view.push("state", state)
        size = [round(v * w["widgetScale"]) for v in CANVAS]
        if [self.view.width(), self.view.height()] != size:
            self.view.setFixedSize(*size)
        if not self._drag:
            self.place()
        if w["widgetVisible"] != self.view.isVisible():
            if w["widgetVisible"]:
                self._through = None
                self.view.show()
                self.timer.start(WATCH_MS)
            else:
                self.view.hide()
                self.timer.stop()

    def place(self):
        scale = prefs.get("widgetScale")
        margin = round(HALO_MARGIN * scale)
        saved = prefs.get("widgetTopLeft")
        spot = QPoint(*map(round, saved)) if saved else None
        # Ignore the saved spot if its cards are no longer on any screen (display unplugged).
        if spot is None or not any(s.availableGeometry().adjusted(-40, -10, -20, -20).contains(spot + QPoint(margin, margin))
                                   for s in QGuiApplication.screens()):
            area = QGuiApplication.primaryScreen().availableGeometry()
            spot = QPoint(area.right() + 1 - (self.view.width() - margin) - SCREEN_INSET, area.top() + SCREEN_INSET - margin)
        if self.view.pos() != spot:
            self.view.move(spot)

    # The pointer

    def _watch(self):
        pos = QCursor.pos()
        if self._drag is not None:
            if winapi.is_left_button_down():
                self.view.move(pos - self._drag)
            else:
                self._end_drag()
            return
        local = pos - self.view.pos()
        self._set_through(not self.area.contains(local))
        if self.follows_mouse and pos != self._last_pos:
            self.view.push("mouse", [local.x(), local.y()])
        self._last_pos = pos
        self._ticks += 1
        if self._ticks % 60 == 0 and QGuiApplication.platformName() == "windows":
            winapi.keep_on_top(int(self.view.winId()))   # above windows that also want to be on top

    def _set_through(self, on):
        if on != self._through and QGuiApplication.platformName() == "windows":
            self._through = on
            winapi.set_click_through(int(self.view.winId()), on)

    def _end_drag(self):
        self._drag = None
        self.timer.setInterval(WATCH_MS)
        p = self.view.pos()
        prefs.set("widgetTopLeft", [p.x(), p.y()])

    # Messages of the page

    def on_area(self, x, y, w, h):
        self.area = QRect(round(x), round(y), round(w), round(h))

    def on_followMouse(self, on):
        self.follows_mouse = on
        self._last_pos = None

    def on_dragStart(self, x, y):
        self._drag = QPoint(round(x), round(y))
        self.timer.setInterval(DRAG_MS)

    def on_activate(self, sid):
        self.app.board.activate(sid)

    def on_openSession(self, sid):
        QTimer.singleShot(0, lambda: self.app.open_session(sid))

    def on_toggleCollapsed(self):
        prefs.set("widgetCollapsed", not prefs.get("widgetCollapsed"))

    def on_toggleTelegram(self, folder):
        self.app.toggle_telegram_project(folder)

    def on_toggleRemote(self, folder):
        self.app.toggle_remote_project(folder)

    def on_sound(self, name):
        from . import sound
        sound.play(name)

    def on_menu(self, session_id):
        QTimer.singleShot(0, lambda: self._menu(session_id))

    def _menu(self, session_id):
        app, tg = self.app, self.app.telegram_state()
        menu = QMenu()
        add = app.add_action
        # The card under the mouse offers its Telegram setting.
        hovered = next((s for s in app.board.sessions if s.id == session_id), None)
        if hovered and hovered.folder and tg["enabled"]:
            add(menu, f"Telegram pour {hovered.project_name}", lambda: app.toggle_telegram_project(hovered.folder),
                bool(tg["projects"].get(hovered.folder, tg["onForNew"])))
            menu.addSeparator()
        for i, s in enumerate(app.board.sessions):
            add(menu, f"{s.project_name} — {C.LONG_LABEL[s.status]}",
                lambda sid=s.id: (app.board.activate(sid), app.open_session(sid)), i == 0)
        if app.board.sessions:
            menu.addSeparator()
        add(menu, "Nouvelle session…", app.new_session)
        add(menu, "Ouvrir le Cube Hub", app.open_hub)
        menu.addSeparator()
        add(menu, "Déplier" if prefs.get("widgetCollapsed") else "Replier", self.on_toggleCollapsed)
        size = menu.addMenu("Taille du widget")
        for choice in C.Window.scale_choices:
            add(size, f"{round(choice * 100)} %", lambda c=choice: prefs.set("widgetScale", c),
                choice == prefs.get("widgetScale"))
        add(menu, "Masquer le widget (Ctrl+Alt+W)", lambda: prefs.set("widgetVisible", False))
        add(menu, "Réglages…", app.open_settings)
        menu.addSeparator()
        debug = menu.addMenu("Démo")
        for label, action in (("Fenêtre d'accueil", "welcome"), ("Hub de démo (marche / arrêt)", "hubDemo"),
                              ("Vraies sessions", "real"), (None, None), ("Aucune session", "none"),
                              ("Bosse", "working"), ("Attend ta réponse", "waiting"),
                              ("Réponse terminée", "finishAnswer"), ("Tâche terminée", "completeTask"), (None, None),
                              ("Une carte du dessous passe en attente", "backWaits"), ("0 carte dessous", "back0"),
                              ("1 carte dessous", "back1"), ("2 cartes dessous", "back2")):
            if label:
                add(debug, label, lambda a=action: app.debug(a))
            else:
                debug.addSeparator()
        menu.addSeparator()
        add(menu, "Quitter Cube Hub", app.quit_app)
        menu.exec(app.cursor())
        menu.deleteLater()
