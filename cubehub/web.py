"""The app's pages (web/*.html) shown in Qt windows. They are only read from the app's folder,
through the "cube:" scheme, and can never go anywhere else. Python and a page talk with
messages: view.push(name, value) → cube.on(name) in the page, cube.send(name, …) → handlers."""
from __future__ import annotations

import json
import mimetypes

from PySide6.QtCore import QBuffer, QByteArray, QFile, QIODevice, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestJob,
                                     QWebEngineUrlScheme, QWebEngineUrlSchemeHandler)
from PySide6.QtWebEngineWidgets import QWebEngineView

from . import constants as C

SCHEME = b"cube"
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json",
         ".png": "image/png", ".svg": "image/svg+xml"}
_profile = None


def register_scheme():
    """Before the QApplication is created."""
    scheme = QWebEngineUrlScheme(SCHEME)
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    F = QWebEngineUrlScheme.Flag
    scheme.setFlags(F.SecureScheme | F.LocalAccessAllowed | F.CorsEnabled | F.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(scheme)


class Handler(QWebEngineUrlSchemeHandler):
    """cube://app/x → web/x, cube://app/frames/x → resources/frames/x."""

    def requestStarted(self, job):
        path = job.requestUrl().path().lstrip("/")
        if path == "qwebchannel.js":
            file = QFile(":/qtwebchannel/qwebchannel.js")
            file.open(QIODevice.OpenModeFlag.ReadOnly)
            data = bytes(file.readAll())
        elif path == "frames.json":
            data = json.dumps(sorted(p.relative_to(C.FRAMES_DIR).as_posix() for p in C.FRAMES_DIR.rglob("*.png"))).encode()
        else:
            root = (C.RESOURCES_DIR if path.startswith("frames/") or path == "icon.png" else C.WEB_DIR).resolve()
            target = (root / path).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                return job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            data = target.read_bytes()
        suffix = "." + path.rsplit(".", 1)[-1]
        kind = TYPES.get(suffix) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        buffer = QBuffer(job)
        buffer.setData(QByteArray(data))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(kind.encode(), buffer)


def profile():
    global _profile
    if _profile is None:
        _profile = QWebEngineProfile()   # off the record: nothing written to disk
        _profile._handler = Handler(_profile)
        _profile.installUrlSchemeHandler(SCHEME, _profile._handler)
    return _profile


def close_profile():
    global _profile
    _profile = None


class Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, is_main_frame):
        return url.scheme() == "cube"

    def createWindow(self, kind):
        return None

    def javaScriptConsoleMessage(self, level, message, line, source):
        print(f"[page] {source.rsplit('/', 1)[-1]}:{line} {message}", flush=True)


class Bridge(QObject):
    message = Signal(str, str)

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    @Slot(str, str)
    def send(self, name, args):
        if name == "ready":
            self.view.page_ready()
            return
        handler = getattr(self.view.handlers, "on_" + name, None)
        if handler:
            handler(*json.loads(args))


class View(QWebEngineView):
    """`handlers` has one method on_<name> per message of the page."""

    def __init__(self, file: str, handlers, transparent=False, parent=None):
        super().__init__(parent)
        self.handlers = handlers
        self.is_ready = False
        self._waiting = []
        page = Page(profile(), self)
        page.setBackgroundColor(QColor(Qt.GlobalColor.transparent if transparent else Qt.GlobalColor.black))
        self.setPage(page)
        s = page.settings()
        A = QWebEngineSettings.WebAttribute
        s.setAttribute(A.ShowScrollBars, True)
        s.setAttribute(A.JavascriptCanOpenWindows, False)
        s.setAttribute(A.LocalContentCanAccessRemoteUrls, False)
        self.bridge = Bridge(self)
        self.channel = QWebChannel(page)
        self.channel.registerObject("bridge", self.bridge)
        page.setWebChannel(self.channel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.setAcceptDrops(False)
        self.load(QUrl("cube://app/" + file))

    def page_ready(self):
        self.is_ready = True
        waiting, self._waiting = self._waiting, []
        ready = getattr(self.handlers, "on_page_ready", None)
        if ready:
            ready()
        for name, value in waiting:
            self.bridge.message.emit(name, value)

    def push(self, name, value=None):
        text = json.dumps(value, ensure_ascii=False)
        if self.is_ready:
            self.bridge.message.emit(name, text)
        else:
            self._waiting.append((name, text))


def open_url(url: str):
    """In your browser; only web addresses."""
    u = QUrl(url)
    if u.scheme() in ("http", "https"):
        QDesktopServices.openUrl(u)
