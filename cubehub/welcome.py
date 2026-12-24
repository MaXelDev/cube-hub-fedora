"""The welcome window (port of WelcomeWindow.swift): shown at first launch while Claude Code is
not connected; explains the cube and connects the hooks in one click."""
from . import claude_hooks
from . import constants as C
from .panel import PanelWindow, button, group, row
from .prefs import prefs


class WelcomeWindow(PanelWindow):
    def __init__(self, app):
        self.app = app
        self.hooks = claude_hooks.ClaudeHooks()
        self.error = None
        super().__init__((580, 480), self._content)

    def show(self):
        prefs.set("welcomeShown", True)
        self.hooks.refresh()
        self.rebuild()
        super().show()
        self.raise_()
        self.activateWindow()

    def _connect(self):
        try:
            self.hooks.connect()
            self.error = None
        except Exception as error:
            self.error = f"Échec : {error}"

    def _start(self):
        self.close()
        self.app.open_hub()

    def _content(self):
        h = self.hooks
        if h.state == claude_hooks.CONNECTED:
            rows = [row("Claude Code est branché", "Les sessions déjà ouvertes apparaissent à leur prochain message, les "
                        "nouvelles tout de suite.", kind="ok"),
                    row(None, f"Le cube vit en haut à droite de ton écran ({C.Window.toggle_hotkey_label} pour le montrer ou "
                        "le cacher) et près de l'horloge. Double-clic sur une carte pour ouvrir le Cube Hub."),
                    h.last_backup and row(None, f"Copie de ton ancien fichier : {h.last_backup}")]
            buttons = [button("C'est parti", self._start, "main")]
        elif h.state == claude_hooks.UNREADABLE:
            rows = [row("Ton fichier de réglages de Claude Code est illisible", f"~/.claude/settings.json : {h.reason}. Cube "
                        "Hub n'y touche pas. Corrige-le, puis rouvre cette fenêtre.", kind="bad")]
            buttons = [button("Fermer", self.close, "main")]
        else:
            rows = [row("Brancher Claude Code", "Pour suivre tes sessions, Cube Hub ajoute des « hooks » à Claude Code : à "
                        "chaque étape (message, outil, fin de réponse…), Claude Code lance un petit programme qui note "
                        "l'état de la session sur ton ordi. Rien ne quitte ton ordi.", bold=True),
                    row(None, "Ce qui change : des lignes ajoutées à ~/.claude/settings.json. Une copie du fichier est faite "
                        "avant, et tes autres réglages et hooks restent tels quels."),
                    {"title": "Voir les lignes ajoutées", "preview": h.preview},
                    self.error and row(self.error, kind="bad")]
            if not claude_hooks.is_claude_code_installed():
                rows.append(row("Claude Code n'a pas l'air installé sur cet ordi.", None, {
                    "type": "link", "text": "Installer Claude Code", "url": C.Welcome.claude_code_url}, kind="bad"))
            buttons = [button("Plus tard", self._start), button("Brancher Claude Code", self._connect, "main")]
        return {"title": "Bienvenue", "page": "welcome", "buttons": buttons, "groups": [group(None, rows)],
                "intro": {"title": "Bienvenue dans Cube Hub", "text": "Le cube te montre ce que font tes sessions Claude "
                          "Code : bleu quand Claude bosse, orange quand il attend ta réponse, vert quand c'est fini."}}
