"""The settings window (port of Settings/*.swift): Général, Widget, Sons, Cube Hub, and
Telegram's Connexion, Notifications, Commandes. Each page_* method describes its groups."""
import os
import time

import segno

from . import claude_hooks, loop, sound
from . import constants as C
from . import hub_model as M
from .panel import PanelWindow, button, entry, group, row, select, slider, spinner, switch
from .prefs import prefs
from .sessions import folder_name, tilde_path
from .telegram import DIGITS, base32, log_path, new_secret, setup_url

S = C.Settings
T = C.Telegram

PAGES = [("general", "Général", S.general_color), ("widget", "Widget", S.widget_color), ("sounds", "Sons", S.sounds_color),
         ("hub", "Cube Hub", S.hub_color), ("telegramConnection", "Connexion", S.telegram_connection_color),
         ("telegramNotifications", "Notifications", S.telegram_notifications_color),
         ("telegramCommands", "Commandes", S.telegram_commands_color)]
TITLES = {p[0]: p[1] for p in PAGES}


def setting(title, detail, key, enabled=True):
    """A switch bound to a setting."""
    return row(title, detail, switch(prefs.get(key), lambda v: prefs.set(key, v), enabled))


def by_name(folders):
    return sorted(folders, key=lambda f: folder_name(f).lower())


class SettingsWindow(PanelWindow):
    def __init__(self, app):
        self.app = app
        self.page = prefs.get("settingsPage") if prefs.get("settingsPage") in TITLES else "general"
        # Page state, kept while the app runs.
        self.hooks_error = self.token_error = self.chat_error = self.code_error = None
        self.changing_token = self.checking_token = self.sending_test = False
        self.test_result = None
        self.unlock_secret = None
        self._chat_poll = 0
        self._chat_busy = False
        super().__init__((720, 560), self._content, (560, 380))

    def show_page(self, page=None):
        if page in TITLES:
            self._go(page)
        self.rebuild()
        self.app.present(self)
        self._poll_chat()

    def state_changed(self):
        if self.isVisible():
            self.rebuild()

    def _go(self, page):
        self.page = page
        prefs.set("settingsPage", page)
        self._poll_chat()

    def _content(self):
        telegram = self.page.startswith("telegram")
        return {
            "title": f"Réglages – {'Telegram : ' if telegram else ''}{TITLES[self.page]}",
            "page": self.page,
            "pages": [{"id": p, "title": t, "color": c, "header": "Telegram" if p == "telegramConnection" else None,
                       "action": lambda _, p=p: self._go(p)} for p, t, c in PAGES],
            "groups": getattr(self, "page_" + self.page)(),
        }

    @property
    def tg(self):
        return self.app.telegram

    # Général

    def page_general(self):
        from .app import launch_at_login, set_launch_at_login
        hooks = claude_hooks.ClaudeHooks()
        title, detail = {
            claude_hooks.CONNECTED: ("Hooks Claude Code : branchés ✓", "Claude Code prévient Cube Hub à chaque étape de "
                                     "tes sessions. Débrancher retire seulement ces hooks de ~/.claude/settings.json "
                                     "(copie du fichier faite avant)."),
            claude_hooks.PARTIAL: ("Hooks Claude Code : en partie", "Certains hooks manquent : le cube peut rater des "
                                   "étapes. Brancher ajoute ceux qui manquent, sans toucher aux autres."),
            claude_hooks.DISCONNECTED: ("Hooks Claude Code : pas branchés", "Sans eux, le cube ne voit pas tes sessions. "
                                        "Brancher les ajoute à ~/.claude/settings.json (copie du fichier faite avant, "
                                        "tes autres réglages restent tels quels)."),
            claude_hooks.UNREADABLE: ("Hooks Claude Code : fichier illisible", f"~/.claude/settings.json : {hooks.reason}. "
                                      "Cube Hub n'y touche pas : corrige-le, puis rouvre cette fenêtre."),
        }[hooks.state]

        def run(change):
            try:
                change()
                self.hooks_error = None
            except Exception as error:
                self.hooks_error = f"Échec : {error}"
        control = None
        if hooks.state == claude_hooks.CONNECTED:
            control = button("Débrancher", lambda: run(hooks.disconnect))
        elif hooks.state != claude_hooks.UNREADABLE:
            control = button("Brancher", lambda: run(hooks.connect), "main")
        shortcut = f"Raccourci {C.Window.toggle_hotkey_label}, depuis n'importe quelle app."
        if not self.app.hotkey.is_registered:
            shortcut = f"Le raccourci {C.Window.toggle_hotkey_label} est déjà pris par une autre app."
        return [
            group("À l'écran", [setting("Afficher le widget", "Les cartes de tes sessions, toujours au-dessus des autres "
                                        f"fenêtres. {shortcut} Le mini cube reste près de l'horloge.", "widgetVisible")]),
            group("Claude Code", [row(title, detail, control), self.hooks_error and row(self.hooks_error, kind="bad")]),
            group("Démarrage", [row("Lancer au démarrage de Windows", "Le cube arrive tout seul, sans ouvrir de fenêtre.",
                                    switch(launch_at_login(), lambda v: (set_launch_at_login(v), self.app.state_changed())))]),
        ]

    # Widget

    def page_widget(self):
        choices = C.Window.scale_choices
        current = min(range(len(choices)), key=lambda i: abs(choices[i] - prefs.get("widgetScale")))
        return [
            group("Apparence", [
                row("Taille", "Aussi dans le clic droit sur le widget.",
                    select([f"{round(c * 100)} %" for c in choices], current, lambda i: prefs.set("widgetScale", choices[i]))),
                setting("Replié", "Seulement le cube, sans les cartes. Un clic sur le widget le replie ou le déplie aussi.",
                        "widgetCollapsed")]),
            group("Position", [row("Place à l'écran", "Glisse le widget pour le déplacer : l'app retient sa place. Ce "
                                   "bouton le remet en haut à droite de l'écran principal.",
                                   button("Remettre en haut à droite", lambda: prefs.remove("widgetTopLeft")))]),
        ]

    # Sons

    def page_sounds(self):
        return [
            group("Tous les sons", [
                setting("Sons de l'app", "Désactivé, le cube ne fait plus aucun bruit. Les boutons ▶ marchent quand même.",
                        "soundsEnabled"),
                row("Volume général", "Tous les sons d'un coup, par-dessus le volume de chacun. Aussi dans la barre "
                    "d'outils du Cube Hub.", slider(sound.master(), lambda v: prefs.set("soundMasterVolume", v)))]),
            group("Volume de chaque son", [
                row(C.Sound.titles[n], C.Sound.details[n],
                    slider(sound.volume(n), lambda v, n=n: sound.set_volume(n, v),
                           lambda v, n=n: sound.preview(n, v * sound.master()))) for n in C.Sound.order],
                  "Pour tes propres sons : bosse, fini, attente ou dodo (.wav ou .mp3) dans le dossier Sons.",
                  [button("Ouvrir le dossier", self._open_sounds), button("Volumes d'origine", sound.reset_volumes)]),
        ]

    @staticmethod
    def _open_sounds():
        folder = C.base_directory() / "Sons"
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    # Cube Hub (themes)

    def page_hub(self):
        hub = self.app.hub
        themes = hub.themes if hub else M.Themes()
        H = C.Hub

        def change(fn, *args):
            return lambda *_: (fn(*args), hub and hub.refresh())
        rows = []
        if not themes.themes:
            rows.append(row("Aucun thème pour l'instant : toutes les sessions sont dans « Sessions ».", kind="muted"))
        for i, theme in enumerate(themes.themes):
            tid = theme["id"]
            count = sum(1 for v in themes.assignment.values() if v == tid)
            rows.append(row(
                None, None,
                entry(f"theme-{tid}", "Nom", lambda v, t=tid: change(themes.rename, t, v.strip())(), value=theme["name"],
                      live=True),
                select(H.theme_color_names, theme.get("colorIndex", 0) % len(H.theme_colors),
                       lambda c, t=tid: change(themes.set_color, t, c)()),
                button("↑", change(themes.move, tid, -1), "icon", i > 0, "Monter"),
                button("↓", change(themes.move, tid, 1), "icon", i < len(themes.themes) - 1, "Descendre"),
                button("🗑", change(themes.delete, tid), "icon",
                       tooltip=f"Supprimer le thème (ses {count} projets vont dans « Sans thème »)"),
                color=M.theme_color(theme)))
        rows.append(row(None, None, entry("new-theme", "Nom du nouveau thème", lambda v: change(themes.add, v.strip())(),
                                          "Ajouter")))
        return [group("Thèmes", rows, "Pour ranger une session dans un thème : glisse sa carte dans le Cube Hub, ou clic "
                      "droit sur sa carte → Thème. Supprimer un thème ne ferme aucune session.")]

    # Telegram – Connexion

    def page_telegramConnection(self):
        bot = prefs.get("telegramBotName")
        if bot and not self.changing_token:
            bot_rows = [row(f"@{bot}", "Le token est rangé dans le Gestionnaire d'identification de Windows.",
                            button("Changer", lambda: setattr(self, "changing_token", True)),
                            button("Supprimer", self.tg.delete_token, "danger"), kind="ok")]
        else:
            bot_rows = [
                row(None, "Dans Telegram, écris à @BotFather, envoie /newbot et suis ses questions. Il te donne un token : "
                    "colle-le ici."),
                row(None, None, spinner() if self.checking_token else
                    entry("token", "123456:ABC…", self._save_token, "Enregistrer", password=True),
                    self.changing_token and button("Annuler", lambda: setattr(self, "changing_token", False))),
                self.token_error and row(self.token_error, kind="bad")]
        if not bot:
            chat_rows = [row("D'abord le token du bot.", kind="muted")]
        elif prefs.get("telegramChatID") is not None:
            chat_rows = [row(f"Conversation avec {prefs.get('telegramChatName')}",
                             "Les messages arrivent dans cette conversation.",
                             button("Changer", lambda: (self.tg.forget_chat(), self._poll_chat())), kind="ok")]
        else:
            chat_rows = [
                row(None, "Envoie un message à ton bot dans Telegram (par exemple « bonjour ») : l'app trouve ta "
                    "conversation toute seule."),
                row("En attente de ton message…", None, spinner(),
                    {"type": "link", "text": f"Ouvrir @{bot}", "url": f"https://t.me/{bot}"}),
                self.chat_error and row(self.chat_error, kind="bad")]
        send = button("Envoyer un test", self._send_test, enabled=self.tg.is_configured and not self.sending_test)
        if self.test_result:
            test = row(self.test_result[1], None, send, kind="ok" if self.test_result[0] else "bad")
        else:
            test = row("Message de test", "Vérifie que les messages arrivent bien sur ton téléphone.",
                       self.sending_test and spinner(), send)
        return [group("1. Ton bot", bot_rows), group("2. Ta conversation avec le bot", chat_rows), group("3. Essai", [test])]

    def _save_token(self, token):
        if self.checking_token:
            return
        self.checking_token, self.token_error = True, None

        def done(error):
            self.checking_token, self.token_error = False, error
            if not error:
                self.changing_token = False
            self.rebuild()
            self._poll_chat()
        self.tg.save_token(token, done)

    def _send_test(self):
        self.sending_test, self.test_result = True, None

        def done(mid):
            self.sending_test = False
            self.test_result = (True, "Message envoyé") if mid is not None else (False, self.tg.last_error or "échec")
            self.rebuild()
        self.tg.send("🧊 Cube Hub : les notifications Telegram fonctionnent !", done=done)

    def _poll_chat(self):
        """Looks for your first message to the bot, while this page is shown."""
        def needed():
            return (self.isVisible() and self.page == "telegramConnection" and prefs.get("telegramBotName")
                    and prefs.get("telegramChatID") is None)

        def done(error):
            self._chat_busy, self.chat_error = False, error
            self.rebuild()

        def poll():
            if not needed():
                self._chat_poll = 0
                return False
            if not self._chat_busy:
                self._chat_busy = True
                self.tg.detect_chat(done)
            return True
        if not self._chat_poll and needed():
            self._chat_poll = loop.timeout_add(int(T.chat_poll_interval * 1000), poll)
            poll()

    def _not_configured(self):
        if self.tg.is_configured:
            return []
        return [group(None, [row("Telegram n'est pas encore configuré", "Il faut d'abord ton bot et ta conversation (page "
                                 "Connexion).", button("Configurer", lambda: self._go("telegramConnection")), kind="bad")])]

    # Telegram – Notifications

    def page_telegramNotifications(self):
        def set_on(folder, on):
            prefs.set("telegramProjects", prefs.get("telegramProjects") | {folder: on})
        projects = [row(folder_name(f), tilde_path(f), switch(self.tg.is_on(f), lambda v, f=f: set_on(f, v)))
                    for f in by_name(prefs.get("telegramProjects"))]
        return self._not_configured() + [
            group("Envoi", [
                setting("Notifications Telegram", "Coupe tous les messages d'un coup, quels que soient les réglages des "
                        "projets.", "telegramEnabled"),
                setting("Toujours envoyer", "Même si tu es devant l'ordi. Sinon, seulement après "
                        f"{int(T.away_delay // 60)} minutes sans souris ni clavier.", "telegramAlwaysSend"),
                self.tg.last_error and row(f"Dernier envoi échoué : {self.tg.last_error}", kind="bad")]),
            group("Messages envoyés", [
                row("Tâche finie", "Une tâche de la liste de Claude est terminée.", lead="✅"),
                row("Attend ta réponse", "Claude te pose une question ou demande une permission.", lead="⏳"),
                row("Réponse terminée", "Claude a fini de répondre, résumé en quelques puces.", lead="💬")]),
            group("Par projet", [setting("Activer pour les nouveaux projets", "Un projet vu pour la première fois est "
                                         "activé ou non selon cette case.", "telegramOnForNewProjects")]
                  + (projects or [row("Aucun projet pour l'instant.", kind="muted")]),
                  "Même réglage que la cloche sur les cartes du widget et du Cube Hub."),
        ]

    # Telegram – Commandes

    def page_telegramCommands(self):
        tg, lock = self.tg, self.tg.lock
        if not lock.is_set_up and self.unlock_secret is None:
            self.unlock_secret = new_secret()
        remote_on = bool(prefs.get("telegramRemoteEnabled"))
        commands = [row("Commandes depuis Telegram", "Tes réponses aux notifications sont tapées dans la session. Désactivé, "
                        "l'app ne lit aucun message de Telegram." if lock.is_set_up else
                        "Configure d'abord le code de déverrouillage, plus bas.",
                        switch(remote_on, lambda v: prefs.set("telegramRemoteEnabled", v), lock.is_set_up or remote_on))]
        if remote_on and lock.is_unlocked:
            until = time.strftime("%H:%M", time.localtime(tg.unlocked_until))
            commands.append(row(f"🔓 Déverrouillé jusqu'à {until}", "Se reverrouille tout seul à la fin, ou avec /lock.",
                                button("Verrouiller maintenant", lock.lock)))
        elif remote_on:
            commands.append(row("🔒 Verrouillé", "Envoie /unlock suivi du code pour écrire à tes sessions."))

        def allow(folder, on):
            others = [f for f in prefs.get("telegramRemoteProjects") if f != folder]
            prefs.set("telegramRemoteProjects", others + [folder] if on else others)
        allowed = [row(folder_name(f), tilde_path(f), switch(tg.is_remote_allowed(f), lambda v, f=f: allow(f, v)))
                   for f in by_name(prefs.get("telegramProjects"))]
        path = log_path()
        usage = [("1", "/unlock", f"puis le code de ton app (ou /unlock 123456 d'un coup) : déverrouillé "
                  f"{T.unlock_duration // 60} minutes. Ton message avec le code est effacé."),
                 ("2", "Réponds à une notification", "(glisse-la vers la gauche) : ton texte est envoyé à sa session."),
                 ("3", "/sessions", "tes sessions et leur état : réponds à l'une d'elles pour lui écrire."),
                 ("4", "/lock", "reverrouille tout de suite. /aide rappelle tout ça."),
                 ("5", "/clear", "efface la conversation (messages de moins de 48 h seulement).")]
        return self._not_configured() + [
            group("Commandes", commands),
            group("Projets autorisés", allowed or [row("Aucun projet pour l'instant.", kind="muted")],
                  "Seuls ces projets acceptent tes réponses depuis Telegram. Tous sont refusés au départ, nouveaux projets "
                  "compris."),
            group("Journal", [row("Journal des commandes", "Chaque message reçu est noté dans ~/.cube-widget/remote.log "
                                  "(jamais le code). Les messages envoyés à une session, les déverrouillages et les codes "
                                  "faux s'affichent aussi en notification sur l'ordi.",
                                  button("Ouvrir le journal", lambda: os.startfile(path), enabled=path.exists()))]),
        ] + self._code_section(lock) + [group("Mode d'emploi", [row(c, d, lead=n, bold=True) for n, c, d in usage])]

    def _code_section(self, lock):
        secret = self.unlock_secret
        if secret is None:
            return [group("Code de déverrouillage", [row(
                "Code configuré", "Le secret est rangé dans le Gestionnaire d'identification de Windows. Réinitialiser en "
                "crée un nouveau.", button("Réinitialiser…", lambda: setattr(self, "unlock_secret", new_secret())),
                kind="ok")])]
        key = base32(secret)

        def confirm(code):
            if lock.set_up(secret, code):
                self.unlock_secret = self.code_error = None   # no longer shown
            else:
                self.code_error = "Code faux : vérifie que c'est bien celui de « Cube Hub », puis réessaie."

        def cancel():
            self.unlock_secret = self.code_error = None
        qr = ["".join("1" if on else "0" for on in line) for line in segno.make(setup_url(secret), error="m", micro=False).matrix]
        return [group("Code de déverrouillage", [
            row(None, "1. Scanne ce QR code avec une app de codes (Google Authenticator, Aegis, Bitwarden…)."),
            {"qr": qr},
            row(None, "Ou tape cette clé à la main : " + " ".join(key[i:i + 4] for i in range(0, len(key), 4)), mono=True),
            row("2. Le code à 6 chiffres affiché", "Valider remplace l'ancien code : supprime l'ancien « Cube Hub » de ton "
                "app." if lock.is_set_up else None, entry("code", "123456", confirm, "Valider", digits=DIGITS),
                lock.is_set_up and button("Annuler", cancel)),
            self.code_error and row(self.code_error, kind="bad")])]
