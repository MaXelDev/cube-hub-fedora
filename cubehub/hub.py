"""The Cube Hub window (port of HubView, HubWindowController, HubProject, HubModel): on the left
every Claude session as a small card with its cube, grouped by theme and sorted by dragging; on
the right the selected session above its terminal. The drawing is in web/hub.js.

The projects of the Hub run Claude in their own terminal, which stays alive when another project
is shown or the window is closed. Their folders are remembered: at the next launch they come back
and resume their last conversation (`claude --continue`)."""
from __future__ import annotations

import os
import re
import time
import uuid

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox, QVBoxLayout, QWidget

from . import constants as C
from . import hub_model as M
from . import loop, pty, sound, terminal, web, winapi
from .prefs import prefs
from .sessions import clean_folder, folder_name, is_claude_code

H = C.Hub


class HubProject:
    """A folder and its terminal."""

    def __init__(self, hub, folder: str, command: str | None = None):
        self.id = str(uuid.uuid4())
        self.hub = hub
        self.folder = folder
        self.command = command          # None: resumes the last conversation, or starts one
        self.terminal = pty.Terminal(lambda text: hub.view.push("output", [self.id, text]), self._exited)
        self.terminal.paste_text = lambda text: hub.view.push("paste", [self.id, text])
        self.screen = []                # the lines shown (only while Telegram may answer for you)
        self.is_running = False
        self.has_been_started = False
        self.error = None

    @property
    def name(self):
        return folder_name(self.folder)

    @property
    def pid(self):
        return self.terminal.pid

    @property
    def tty(self):
        return self.terminal.name if self.is_running else None

    def start(self, cols, rows):
        if self.is_running:
            return
        self.has_been_started = True
        command, self.command = self.command or pty.start_command(self.folder), None
        try:
            self.terminal.start(self.folder, command, cols, rows)
            self.is_running, self.error = True, None
        except Exception as error:   # folder gone, no PowerShell…
            self.error = str(error)
        self.hub.refresh()

    def restart(self, command=None):
        """Starts again after the shell was closed (`exit`)."""
        if not self.is_running:
            self.command = command
            self.hub.view.push("reset", self.id)   # the page answers with the size: on_termStart

    def stop(self):
        self.is_running = False
        self.terminal.close()

    def _exited(self):
        self.is_running = False
        self.hub.refresh()


class HubWindow(QWidget):
    def __init__(self, hub):
        super().__init__()
        self.hub = hub
        self.setWindowTitle("Cube Hub")
        self.resize(*prefs.get("hubWindowSize"))
        self.setMinimumSize(640, 400)
        self.setStyleSheet("background: #000")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(hub.view)
        if QGuiApplication.platformName() == "windows":
            winapi.dark_title_bar(int(self.winId()))

    def closeEvent(self, event):
        """Projects keep running when the window is closed."""
        if not self.isMaximized():
            prefs.set("hubWindowSize", [self.width(), self.height()])
        event.ignore()
        self.hide()


class Hub:
    def __init__(self, app):
        self.app = app
        self.board = app.board
        self.themes = M.Themes()
        self.order = M.Order()
        self.selection = None          # ("project", id) | ("session", id)
        self.is_demo = False
        self.demo = []
        self._before_demo = None
        self._last_state = None
        self.window = None
        self.view = web.View("hub.html", self)
        self.view.page().renderProcessTerminated.connect(self._page_crashed)
        self.projects = [HubProject(self, clean_folder(f)) for f in prefs.get("hubProjectFolders") if os.path.isdir(f)]
        if self.projects:
            self.selection = ("project", self.projects[0].id)

    # Queries used by the app

    def ttys(self):
        return [p.tty for p in self.projects if p.tty]

    def has_running_projects(self):
        return any(p.is_running for p in self.projects)

    def project_for_tty(self, tty):
        return next((p for p in self.projects if tty and p.tty == tty), None)

    def project_for_folder(self, folder):
        real = os.path.normcase(os.path.realpath(folder))
        return next((p for p in self.projects if os.path.normcase(os.path.realpath(p.folder)) == real), None)

    # Opening

    def show(self, project=None):
        if project:
            self.selection = ("project", project.id)
        elif self.selection is None and self.board.active:
            a = self.board.active
            p = self.project_for_tty(a.tty)
            self.selection = ("project", p.id) if p else ("session", a.id)
        self._reveal_selection()
        if self.window is None:
            self.window = HubWindow(self)
        self.refresh()
        self.app.present(self.window)
        self.view.setFocus()
        self.view.push("focus")

    def open(self, session):
        """Opens a session from the widget or the menu: its project, or its page."""
        p = self.project_for_tty(session.tty) if session else None
        if p:
            self.show(p)
        else:
            if session:
                self._select(("session", session.id))
            self.show()

    def open_folder(self, folder, command=None):
        folder = clean_folder(folder)
        existing = self.project_for_folder(folder)
        if existing:
            self._select(("project", existing.id))
            return existing
        p = HubProject(self, folder, command)
        self.projects.append(p)
        self._select(("project", p.id))
        self._save()
        return p

    def resume(self, session_id, folder):
        command = pty.claude_command(f"--resume {session_id}")
        existing = self.project_for_folder(folder)
        if existing and not existing.is_running:
            self._select(("project", existing.id))
            if existing.has_been_started:
                existing.restart(command)
            else:
                existing.command = command
            return existing
        p = HubProject(self, folder, command)
        self.projects.append(p)
        self._select(("project", p.id))
        self._save()
        return p

    def close_project(self, project):
        project.stop()
        index = self.projects.index(project)
        self.projects.remove(project)
        if self.selection == ("project", project.id):
            self.selection = ("project", self.projects[min(index, len(self.projects) - 1)].id) if self.projects else None
        self._save()
        self.refresh()

    def new_project(self):
        self.show()
        last = self.projects[-1].folder if self.projects else None
        start = os.path.dirname(last) if last else os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self.window, "Choisis le dossier du projet", start)
        if folder:
            self.open_folder(folder, None)

    def bring_into_hub(self, session):
        """Moves a session running in a terminal into the Hub: Claude is closed there, then the
        same conversation resumes here. Only once Claude has finished its answer."""
        if (not self.can_bring(session) or not re.fullmatch(r"[A-Za-z0-9-]+", session.id)
                or not is_claude_code(session.pid) or not winapi.terminate(session.pid)):
            return
        tries = [0]

        def wait():
            # Wait for Claude to quit (at most 3 s), so both never write the same conversation.
            tries[0] += 1
            if is_claude_code(session.pid) and tries[0] < 30:
                return True
            self.resume(session.id, session.folder)
            self.show()
            return False
        loop.timeout_add(100, wait)

    @staticmethod
    def can_bring(session):
        return session.status == "done" and session.pid is not None and session.folder is not None

    def toggle_demo(self):
        if self.is_demo:
            self.order.keys, self.selection = self._before_demo
            self._before_demo = None
            self.is_demo = self.order.demo = False
            self.demo = []
            self.themes.end_demo()
        else:
            self._before_demo = (self.order.keys, self.selection)
            self.demo = M.demo_sessions(time.time())
            self.order.demo = True
            self.order.keys = [s.folder for s in self.demo]
            self.themes.start_demo([dict(t) for t in M.DEMO_THEMES], M.demo_assignment())
            self.is_demo = True
            self.selection = ("session", M.DEMO_SELECTED)
        self.show()

    def confirm_quit(self) -> bool:
        """Quitting stops the Claude sessions running in the Hub: ask first."""
        box = QMessageBox(self.window if self.window and self.window.isVisible() else None)
        box.setWindowTitle("Cube Hub")
        box.setText("Quitter Cube Hub ?")
        box.setInformativeText("Les sessions Claude ouvertes dans le Cube Hub vont s'arrêter. Tu pourras reprendre "
                               "leurs conversations en rouvrant l'app.")
        box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        yes = box.addButton("Quitter", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(yes)
        box.exec()
        return box.clickedButton() is yes

    def stop_all(self):
        for p in self.projects:
            p.stop()

    # Selection

    def _select(self, selection):
        self.selection = selection
        # The session shown comes to the front of the widget.
        sid = None
        if selection and selection[0] == "session":
            sid = selection[1]
        elif selection:
            p = self._project(selection[1])
            s = self.board.session_on_tty(p.tty) if p else None
            sid = s.id if s else None
        if sid and not self.is_demo:
            loop.idle_add(lambda: self.board.activate(sid))
        self.refresh()

    def _project(self, pid):
        return next((p for p in self.projects if p.id == pid), None)

    def _session(self, sid):
        return next((s for s in (self.demo if self.is_demo else self.board.sessions) if s.id == sid), None)

    def _sections(self):
        if self.is_demo:
            items = [M.Item("session", s) for s in self.demo]
        else:
            outside = [s for s in self.board.sessions if self.project_for_tty(s.tty) is None]
            items = [M.Item("project", p) for p in self.projects] + [M.Item("session", s) for s in outside]
        return M.sections(items, self.themes, self.order)

    def _reveal_selection(self):
        for sec in self._sections():
            for it in sec.items:
                if it.selection == self.selection:
                    self.themes.reveal(it.key)
                    return

    def _save(self):
        prefs.set("hubProjectFolders", list(dict.fromkeys(p.folder for p in self.projects)))

    # What the page shows (sent on every change of the sessions, projects or settings)

    def refresh(self):
        state = self.state()
        if state != self._last_state:
            self._last_state = state
            self.view.push("state", state)

    def state(self):
        tg = self.app.telegram_state()
        sections = self._sections()
        known = {it.selection for sec in sections for it in sec.items}
        if self.selection and self.selection[0] == "project" and self.selection not in known:
            self.selection = None
        return {
            "sections": [self._section_state(sec, i, tg) for i, sec in enumerate(sections)],
            "hasThemes": bool(self.themes.themes),
            "nextColor": H.theme_colors[len(self.themes.themes) % len(H.theme_colors)],
            "selection": list(self.selection) if self.selection else None,
            "projects": [p.id for p in self.projects],
            "transcript": M.demo_transcript(self._session(self.selection[1]))
            if self.is_demo and self.selection and self._session(self.selection[1]) else None,
            "telegram": {"enabled": tg["enabled"], "remoteEnabled": tg["remoteEnabled"]},
            "widgetVisible": bool(prefs.get("widgetVisible")),
            "soundsOn": sound.is_on(),
            "volume": sound.master(),
        }

    def _section_state(self, sec, index, tg):
        return {"id": sec.id, "index": index, "theme": bool(sec.theme), "collapsed": sec.collapsed,
                "name": sec.theme["name"] if sec.theme else ("Sans thème" if self.themes.themes else "Sessions"),
                "color": M.theme_color(sec.theme) if sec.theme else None,
                "items": [self._item_state(it, tg) for it in sec.items]}

    def _item_state(self, it, tg):
        if it.kind == "project":
            p = it.obj
            session, name, folder = self.board.session_on_tty(p.tty), p.name, p.folder
            fallback = "terminal ouvert" if p.is_running else "fermé"
        else:
            session, name, folder, fallback = it.obj, it.obj.project_name, it.obj.folder, ""
        return {"id": it.id, "kind": it.kind, "objId": it.obj.id, "name": name, "folder": folder, "fallback": fallback,
                "session": session.to_json() if session else None,
                "inTerminal": it.kind == "session" and not self.is_demo,
                "canBring": it.kind == "session" and not self.is_demo and self.can_bring(it.obj),
                "running": it.kind == "project" and it.obj.is_running,
                "started": it.kind == "project" and it.obj.has_been_started,
                "error": it.obj.error if it.kind == "project" else None,
                "bell": bool(tg["projects"].get(folder, tg["onForNew"])),
                "reply": folder in tg["remoteProjects"]}

    # Messages of the page

    def on_page_ready(self):
        """Also after a reload: every terminal gets back what it was showing."""
        self._last_state = None
        self.refresh()
        for p in self.projects:
            if p.terminal.history:
                self.view.push("output", [p.id, p.terminal.history])

    def _page_crashed(self, *_):
        self.view.is_ready = False
        QTimer.singleShot(500, self.view.reload)

    def on_select(self, kind, oid):
        self._select((kind, oid))

    def on_step(self, step):
        items = [it.selection for sec in self._sections() if not sec.collapsed for it in sec.items]
        if items:
            index = items.index(self.selection) if self.selection in items else 0
            self._select(items[(index + step) % len(items)])

    def on_termStart(self, pid, cols, rows):
        """The project's terminal is on screen with its real size: Claude draws itself right."""
        p = self._project(pid)
        if p and not self.is_demo:
            p.start(cols, rows)

    def on_restart(self, pid):
        p = self._project(pid)
        if p:
            p.restart()

    def on_input(self, pid, text):
        p = self._project(pid)
        if p:
            p.terminal.write(text)

    def on_size(self, pid, cols, rows):
        p = self._project(pid)
        if p:
            p.terminal.resize(cols, rows)

    def on_screen(self, pid, lines):
        p = self._project(pid)
        if p:
            p.screen = lines

    def on_copy(self, text):
        QGuiApplication.clipboard().setText(text)

    def on_paste(self, pid):
        text = QGuiApplication.clipboard().text()
        if text:
            self.view.push("paste", [pid, text])

    def on_openUrl(self, url):
        web.open_url(url)

    def on_newProject(self):
        QTimer.singleShot(0, self.new_project)   # not inside the page's message: it opens a dialog

    def on_openTerminal(self, folder):
        terminal.open_in(folder)

    def on_showTerminal(self, sid):
        s = self._session(sid)
        if s:
            terminal.focus(s.pid)

    def on_bring(self, sid):
        s = self._session(sid)
        if s:
            self.bring_into_hub(s)

    def on_closeSelected(self):
        p = self._project(self.selection[1]) if self.selection and self.selection[0] == "project" else None
        if p:
            self.close_project(p)

    def on_toggleSection(self, sid):
        self.themes.toggle_collapsed(None if sid == "unthemed" else sid)
        self.refresh()

    def on_addTheme(self, name, key):
        tid = self.themes.add(name)
        if key:
            self.themes.set_theme(tid, key)
        self.refresh()

    def on_renameTheme(self, tid, name):
        self.themes.rename(tid, name)
        self.refresh()

    def on_drop(self, item_id, section, index):
        plan = M.plan_drop(self._sections(), item_id, section, index)
        if plan:
            for key in plan.keys:
                if self.themes.theme_id(key) != plan.theme_id:
                    self.themes.set_theme(plan.theme_id, key)
            self.order.set(plan.keys)
        self._last_state = None   # the page waits for the state to put the card down
        self.refresh()

    def on_toggleWidget(self):
        prefs.set("widgetVisible", not prefs.get("widgetVisible"))

    def on_volume(self, value, released):
        prefs.set("soundMasterVolume", round(value, 2))
        if released:   # a sound at the new volume (even if the sounds are off)
            sound.preview("fini", sound.volume("fini") * sound.master())

    def on_sounds(self, on):
        prefs.set("soundsEnabled", on)

    def on_settings(self):
        self.app.open_settings()

    def on_quit(self):
        QTimer.singleShot(0, self.app.quit_app)

    def on_toggleTelegram(self, folder):
        self.app.toggle_telegram_project(folder)

    def on_toggleRemote(self, folder):
        self.app.toggle_remote_project(folder)

    # Context menus

    def _popup(self, fill):
        def show():
            menu = QMenu(self.window)
            fill(menu)
            menu.exec(self.app.cursor())
            menu.deleteLater()
        QTimer.singleShot(0, show)

    def on_listMenu(self):
        def fill(m):
            self.app.add_action(m, "Nouvelle session…", self.new_project)
            self.app.add_action(m, "Nouveau thème…", lambda: self.view.push("editTheme", ["new", None]))
        self._popup(fill)

    def on_sectionMenu(self, sid):
        theme = self.themes.get(sid)
        if not theme:
            return self.on_listMenu()

        def change(fn, *args):
            return lambda: (fn(sid, *args), self.refresh())

        def fill(m):
            self.app.add_action(m, "Renommer…", lambda: self.view.push("editTheme", ["rename", sid]))
            colors = m.addMenu("Couleur")
            for i, name in enumerate(H.theme_color_names):
                self.app.add_action(colors, name, change(self.themes.set_color, i), theme.get("colorIndex") == i)
            if self.themes.themes[0]["id"] != sid:
                self.app.add_action(m, "Monter", change(self.themes.move, -1))
            if self.themes.themes[-1]["id"] != sid:
                self.app.add_action(m, "Descendre", change(self.themes.move, 1))
            m.addSeparator()
            self.app.add_action(m, "Supprimer le thème", change(self.themes.delete))
        self._popup(fill)

    def on_rowMenu(self, item_id):
        item = next((it for sec in self._sections() for it in sec.items if it.id == item_id), None)
        if not item:
            return
        tg = self.app.telegram_state()
        o = item.obj

        def telegram(m, folder):
            self.app.add_action(m, "Notifications Telegram", lambda: self.app.toggle_telegram_project(folder),
                      bool(tg["projects"].get(folder, tg["onForNew"])))

        def themes(m):
            sub = m.addMenu("Thème")
            current = self.themes.theme_id(item.key)
            for t in self.themes.themes + [None]:
                tid = t["id"] if t else None
                self.app.add_action(sub, t["name"] if t else "Sans thème",
                          lambda tid=tid: (self.themes.set_theme(tid, item.key), self.refresh()), current == tid)
            sub.addSeparator()
            self.app.add_action(sub, "Nouveau thème…", lambda: self.view.push("editTheme", ["new", item.key]))

        def fill(m):
            self.app.add_action(m, "Nouvelle session…", self.new_project)
            if item.kind == "project":
                self.app.add_action(m, "Ouvrir un terminal ici", lambda: terminal.open_in(o.folder))
                m.addSeparator()
                themes(m)
                telegram(m, o.folder)
                if tg["remoteEnabled"]:
                    self.app.add_action(m, "Répondre depuis Telegram", lambda: self.app.toggle_remote_project(o.folder),
                              o.folder in tg["remoteProjects"])
                m.addSeparator()
                self.app.add_action(m, f"Fermer « {o.name} »", lambda: self.close_project(o))
            else:
                m.addSeparator()
                self.app.add_action(m, "Ramener dans le Hub", lambda: self.bring_into_hub(o),
                          enabled=not self.is_demo and self.can_bring(o))
                self.app.add_action(m, "Afficher le terminal", lambda: terminal.focus(o.pid), enabled=not self.is_demo)
                if o.folder:
                    self.app.add_action(m, "Ouvrir un terminal ici", lambda: terminal.open_in(o.folder), enabled=not self.is_demo)
                m.addSeparator()
                themes(m)
                if o.folder:
                    telegram(m, o.folder)
        self._popup(fill)
