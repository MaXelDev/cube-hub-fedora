"""Windows made of grouped rows (Settings, Welcome): Python describes the page, web/panel.js
draws it and sends back the actions. Descriptions are plain dicts; a control's `action` is a
function, called with the control's new value."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import web, winapi


def group(title, rows, footer=None, footer_controls=()):
    return {"title": title, "rows": [r for r in rows if r], "footer": footer, "footerControls": list(footer_controls)}


def row(title=None, detail=None, *controls, **more):
    """more: kind ("ok" | "bad" | "muted"), lead (emoji or number), mono, bold."""
    return {"title": title, "detail": detail, "controls": [c for c in controls if c]} | more


def switch(value, action, enabled=True):
    return {"type": "switch", "value": bool(value), "action": action, "enabled": enabled}


def button(text, action, style="", enabled=True, tooltip=None):
    """style: "", "main", "danger", "icon"."""
    return {"type": "button", "text": text, "action": lambda _=None: action(), "style": style, "enabled": enabled,
            "tooltip": tooltip}


def select(options, index, action):
    return {"type": "select", "options": list(options), "value": index, "action": lambda v: action(int(v))}


def slider(value, action, preview=None):
    return {"type": "slider", "value": value, "action": action, "preview": preview}


def entry(key, placeholder, action, submit=None, value="", password=False, live=False, digits=0):
    """A text field, with its button (`submit`). `live`: saved when you leave it, no button."""
    return {"type": "entry", "key": key, "placeholder": placeholder, "action": action, "submit": submit, "value": value,
            "password": password, "live": live, "digits": digits}


def spinner():
    return {"type": "spinner"}


class PanelWindow(QWidget):
    """`build()` returns {"title", "pages" (sidebar), "page", "groups", "buttons"…}."""

    def __init__(self, size, build, minimum=(420, 300)):
        super().__init__()
        self.build = build
        self._actions = []
        self._last = None
        self.view = web.View("panel.html", self)
        self.resize(*size)
        self.setMinimumSize(*minimum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        if QGuiApplication.platformName() == "windows":
            winapi.dark_title_bar(int(self.winId()))

    def rebuild(self):
        """Sends the page again if something changed. Functions become numbers for the page."""
        actions = []

        def plain(value):
            if callable(value):
                actions.append(value)
                return len(actions) - 1
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items()}
            if isinstance(value, (list, tuple)):
                return [plain(v) for v in value]
            return value
        content = plain(self.build())
        self._actions = actions
        self.setWindowTitle(content["title"])
        if content != self._last:
            self._last = content
            self.view.push("content", content)

    def on_page_ready(self):
        self._last = None
        self.rebuild()

    def on_act(self, number, value=None):
        if 0 <= number < len(self._actions):
            action = self._actions[number]
            QTimer.singleShot(0, lambda: (action(value), self.rebuild()))

    def on_openUrl(self, url):
        web.open_url(url)

    def closeEvent(self, event):
        event.ignore()
        self.hide()
