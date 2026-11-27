"""Telegram (port of the Telegram/ folder): messages to your phone when a session finishes
a task, waits for you or finishes its answer, and — if you allow it — your replies typed
into the sessions running in the Cube Hub, behind a 6-digit code (TOTP).

Secrets (the bot's token, the unlock code's secret) live in the GNOME keyring (libsecret,
attributes service=cube-hub key=bot-token|unlock-secret), never in a file nor on screen.
Network calls run on worker threads; their results come back on the GLib main loop."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets as random
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from typing import Optional

from . import constants as C
from .prefs import prefs
from .sessions import parse_date

T = C.Telegram


# Keyring

def _secret():
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    schema = Secret.Schema.new("io.github.CubeHub", Secret.SchemaFlags.NONE,
                               {"service": Secret.SchemaAttributeType.STRING, "key": Secret.SchemaAttributeType.STRING})
    return Secret, schema


def keyring_get(key: str) -> Optional[str]:
    try:
        Secret, schema = _secret()
        return Secret.password_lookup_sync(schema, {"service": "cube-hub", "key": key}, None)
    except Exception:
        return None


def keyring_set(key: str, value: str) -> bool:
    try:
        Secret, schema = _secret()
        return Secret.password_store_sync(schema, {"service": "cube-hub", "key": key}, Secret.COLLECTION_DEFAULT,
                                          f"Cube Hub – {key}", value, None)
    except Exception:
        return False


def keyring_delete(key: str):
    try:
        Secret, schema = _secret()
        Secret.password_clear_sync(schema, {"service": "cube-hub", "key": key}, None)
    except Exception:
        pass


# TOTP (RFC 6238: SHA-1, 6 digits, 30 s)

PERIOD = 30
DIGITS = 6


def new_secret() -> bytes:
    return random.token_bytes(20)


def step_at(t: float) -> int:
    return int(t // PERIOD)


def totp(secret: bytes, step: int) -> str:
    digest = hmac.new(secret, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
    return str(number % 10 ** DIGITS).zfill(DIGITS)


def matching_step(code: str, secret: bytes, t: float, tolerance: int) -> Optional[int]:
    now = step_at(t)
    found = None
    for s in range(now - tolerance, now + tolerance + 1):
        if hmac.compare_digest(totp(secret, s), code):
            found = s
    return found


def base32(data: bytes) -> str:
    return base64.b32encode(data).decode().rstrip("=")


def setup_url(secret: bytes) -> str:
    return (f"otpauth://totp/Cube%20Hub:Telegram?secret={base32(secret)}&issuer=Cube%20Hub"
            f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}")


# Texts

def escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def notification_text(project: str, event: str, task: Optional[str], limit: int = T.task_title_max_length) -> str:
    first = f"<b>{escape_html(project)}</b> - {event}"
    task = (task or "").strip()
    if not task:
        return first
    short = task[:limit - 1].strip() + "…" if len(task) > limit else task
    return first + "\n" + escape_html(short)


def first_words(answer: str) -> str:
    lines = [l.strip() for l in answer.splitlines()]
    lines = [l for l in lines if any(c.isalnum() for c in l)]
    line = next((l for l in lines if not l.startswith("#")), lines[0] if lines else "")
    return line.replace("**", "").replace("`", "").lstrip("#->*•+ ")


def needs_summary(answer: str) -> bool:
    lines = [l for l in answer.splitlines() if l.strip()]
    return len(lines) > 1 or len(answer) > T.answer_excerpt_max_length


def permission_text(permission: dict) -> str:
    def short(text):
        flat = " ".join((text or "").splitlines())
        return flat[:T.permission_detail_max_length - 1] + "…" if len(flat) > T.permission_detail_max_length else flat
    text = f"🔐 <b>{escape_html(permission.get('tool') or '')}</b> : <code>{escape_html(short(permission.get('detail')))}</code>"
    if permission.get("description"):
        text += f"\n<i>{escape_html(short(permission['description']))}</i>"
    return text


def question_text(question: dict, index: int) -> str:
    items = question["items"]
    item = items[index]
    text = "❓ "
    if item.get("header"):
        text += f"<b>{escape_html(item['header'])}</b> "
    if len(items) > 1:
        text += f"({index + 1}/{len(items)}) "
    text += ": " + escape_html(item.get("question") or "")
    if any(i.get("multiSelect") for i in items):
        text += "\n<i>Plusieurs réponses possibles : réponds depuis l'ordi.</i>"
    return text


def choices_text(item: dict) -> str:
    return "\n".join("• " + escape_html(o) for o in item.get("options") or [])


def cleaned(text: str) -> str:
    """Text typed into a terminal: no control characters (escape sequences, Ctrl+C…)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c == "\n" or unicodedata.category(c) != "Cc")
    return text.strip()


def duration(seconds: float) -> str:
    if seconds < 120:
        return f"{int(seconds)} s"
    if seconds < 3600:
        return f"{int(seconds // 60)} min"
    return f"{int(seconds // 3600)} h {int(seconds % 3600 // 60):02d}"


def folder_name(path: str) -> str:
    return os.path.basename(path.rstrip("/")) or path


def project_key(folder: str) -> str:
    return os.path.normpath(folder)


# Client

class TelegramError(Exception):
    pass


ERRORS = {"offline": "pas de connexion à Telegram", "badToken": "token du bot refusé",
          "chatUnreachable": "conversation introuvable (envoie un message au bot)",
          "unexpected": "réponse inattendue de Telegram"}


def call(method: str, token: str, params: dict, timeout: float = T.request_timeout):
    """One call to the Bot API (blocking: run it on a worker thread)."""
    if not token or not re.fullmatch(r"[A-Za-z0-9:_-]+", token):
        raise TelegramError(ERRORS["badToken"])
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                     data=json.dumps(params).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            answer = json.loads(r.read())
    except urllib.error.HTTPError as error:
        try:
            answer = json.loads(error.read())
        except ValueError:
            raise TelegramError(ERRORS["unexpected"]) from None
    except (urllib.error.URLError, OSError, TimeoutError):
        raise TelegramError(ERRORS["offline"]) from None
    except ValueError:
        raise TelegramError(ERRORS["unexpected"]) from None
    if answer.get("ok") and "result" in answer:
        return answer["result"]
    code = answer.get("error_code")
    if code in (401, 404):
        raise TelegramError(ERRORS["badToken"])
    if code in (400, 403):
        raise TelegramError(ERRORS["chatUnreachable"])
    raise TelegramError(f"Telegram : {answer.get('description') or 'erreur inconnue'}")


def in_background(work, done=None):
    """Runs `work()` on a thread, then `done(result, error)` on the main loop."""
    from gi.repository import GLib

    def run():
        try:
            result, error = work(), None
        except Exception as e:   # reported to `done`, never raised in the thread
            result, error = None, e
        if done:
            GLib.idle_add(lambda: (done(result, error), False)[1])
    threading.Thread(target=run, daemon=True).start()


# Log (~/.cube-widget/remote.log, mode 600)

def log_path():
    return C.base_directory() / "remote.log"


def excerpt(text: str) -> str:
    flat = " ⏎ ".join(l for l in text.replace("\r\n", "\n").splitlines() if l)
    return flat[:T.remote_log_excerpt_length] + "…" if len(flat) > T.remote_log_excerpt_length else flat


def log(event: str, project: Optional[str] = None, text: Optional[str] = None):
    line = datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "  " + event
    if project:
        line += "  " + project
    if text is not None:
        line += f"  « {excerpt(text)} »"
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > T.remote_log_max_size:
            os.replace(path, path.with_suffix(".log.1"))
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# Idle time (no mouse nor keyboard), from Mutter

def seconds_since_last_input() -> float:
    try:
        from gi.repository import Gio
        result = Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                                            "org.gnome.Mutter.IdleMonitor", "GetIdletime", None, None,
                                            Gio.DBusCallFlags.NONE, 500, None)
        return result.unpack()[0] / 1000
    except Exception:
        return 0.0


# Summary of a long answer (claude -p, haiku)

def claude_executable():
    home = os.path.expanduser("~")
    for path in (f"{home}/.local/bin/claude", "/usr/local/bin/claude", "/usr/bin/claude"):
        if os.access(path, os.X_OK):
            return path
    return shutil.which("claude")


def summary_bullets(answer: str) -> Optional[str]:
    """Blocking (worker thread). None when Claude is missing, slow or answers oddly."""
    claude = claude_executable()
    if not claude:
        return None
    folder = os.path.join(tempfile.gettempdir(), "cube-hub-summary")
    os.makedirs(folder, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k in ("HOME", "USER", "LOGNAME", "PATH", "LANG", "TMPDIR", "SHELL")}
    try:
        out = subprocess.run([claude, "-p", "--model", T.summary_model, "--no-session-persistence", "--tools", "",
                              "--settings", '{"disableAllHooks": true}'],
                             input=T.summary_prompt + "\n\nRéponse :\n" + answer, capture_output=True, text=True,
                             cwd=folder, env=env, timeout=T.summary_timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    bullets = []
    for line in out.stdout.splitlines():
        line = line.strip()
        if line.startswith(("•", "- ", "* ")):
            bullets.append("• " + line.lstrip("•-* ").replace("**", ""))
    return "\n".join(bullets[:T.summary_max_bullets]) or None


# The whole Telegram side of the app

class Telegram:
    def __init__(self, app):
        self.app = app
        self.last_error = None
        self.unlocked_until: Optional[float] = None
        self.lock = Lock(self)
        self.notifier = Notifier(self)
        self.remote = Remote(self)
        if not keyring_get("bot-token"):
            prefs.remove("telegramBotName")
        if not self.lock.is_set_up:
            prefs.set("telegramRemoteEnabled", False)
        prefs.connect(self._setting_changed)
        self._listening = None
        self._setting_changed("")

    # Settings

    @property
    def is_configured(self):
        return bool(prefs.get("telegramBotName")) and prefs.get("telegramChatID") is not None

    def is_on(self, folder):
        return prefs.get("telegramProjects").get(project_key(folder), prefs.get("telegramOnForNewProjects"))

    def is_remote_allowed(self, folder):
        return project_key(folder) in prefs.get("telegramRemoteProjects")

    def note_projects(self, folders):
        """Every project seen joins the list "Telegram par projet", on or off by default."""
        projects = prefs.get("telegramProjects")
        new = [project_key(f) for f in folders if project_key(f) not in projects]
        if new:
            for key in new:
                projects[key] = prefs.get("telegramOnForNewProjects")
            prefs.set("telegramProjects", projects)

    def _setting_changed(self, key):
        listening = bool(prefs.get("telegramRemoteEnabled")) and self.is_configured
        if listening != self._listening:
            self._listening = listening
            self.remote.set_listening(listening)

    def save_token(self, token: str, done):
        """Checks the token with Telegram, then keeps it in the keyring. done(error or None)."""
        token = token.strip()

        def work():
            return call("getMe", token, {})

        def finish(bot, error):
            if error:
                return done(str(error))
            if not keyring_set("bot-token", token):
                return done("trousseau inaccessible")
            prefs.set("telegramBotName", bot.get("username"))
            self.forget_chat()   # a new bot means a new conversation
            self.last_error = None
            done(None)
        in_background(work, finish)

    def delete_token(self):
        keyring_delete("bot-token")
        prefs.remove("telegramBotName")
        self.forget_chat()
        self.last_error = None

    def detect_chat(self, done):
        """Finds the private conversation of the last message sent to the bot."""
        token = keyring_get("bot-token")
        if not token:
            return done(ERRORS["badToken"])

        def work():
            for update in reversed(call("getUpdates", token, {})):
                chat = (update.get("message") or {}).get("chat") or {}
                if chat.get("type") == "private" and "id" in chat:
                    return chat
            return None

        def finish(chat, error):
            if error:
                return done(str(error))
            if chat:
                prefs.set("telegramChatID", chat["id"])
                prefs.set("telegramChatName", chat.get("first_name") or chat.get("username") or "toi")
            done(None)
        in_background(work, finish)

    def forget_chat(self):
        prefs.remove("telegramChatID")
        prefs.remove("telegramChatName")

    def send(self, text, html=False, reply_to=None, ask_reply=None, buttons=None, done=None):
        """Sends a message to your conversation; done(message_id or None)."""
        chat, token = prefs.get("telegramChatID"), keyring_get("bot-token")
        if chat is None or not token:
            self.last_error = "Telegram n'est pas configuré"
            self.app.state_changed()
            return done and done(None)
        params = {"chat_id": chat, "text": text}
        if html:
            params["parse_mode"] = "HTML"
        if ask_reply:
            params["reply_markup"] = {"force_reply": True, "input_field_placeholder": ask_reply}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[{"text": b[0], "callback_data": b[1]} for b in row]
                                                          for row in buttons]}
        if reply_to:
            params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}

        def finish(result, error):
            self.last_error = str(error) if error else None
            self.app.state_changed()
            if done:
                done(None if error else (result or {}).get("message_id", 0))
        in_background(lambda: call("sendMessage", token, params), finish)

    def notify(self, title, body):
        """A notification on the computer (GNOME)."""
        from gi.repository import Gio
        n = Gio.Notification.new(title)
        n.set_body(excerpt(body))
        self.app.send_notification(None, n)

    # From the app

    def update(self, files):
        self.notifier.process(files)
        self.remote.update(files)


class Lock:
    """The 6-digit code that unlocks the commands for 30 minutes."""

    def __init__(self, tg):
        self.tg = tg
        self.failed = 0

    @property
    def is_set_up(self):
        return keyring_get("unlock-secret") is not None

    @property
    def is_unlocked(self):
        return bool(self.tg.unlocked_until and self.tg.unlocked_until > time.time())

    def _secret(self):
        value = keyring_get("unlock-secret")
        try:
            return base64.b32decode(value + "=" * (-len(value) % 8)) if value else None
        except ValueError:
            return None

    def unlock(self, code):
        """→ ("unlocked", until) | ("wrong", tries left) | ("reused",) | ("blocked",) | ("notSetUp",)"""
        secret = self._secret()
        if not secret:
            return ("notSetUp",)
        code = "".join(c for c in code if c.isdigit())
        step = matching_step(code, secret, time.time(), T.code_tolerance)
        if step is None:
            self.failed += 1
            if self.failed >= T.max_failed_codes:
                self.failed = 0
                self.lock()
                prefs.set("telegramRemoteEnabled", False)
                return ("blocked",)
            return ("wrong", T.max_failed_codes - self.failed)
        if step <= int(prefs.get("telegramUnlockLastStep") or 0):
            return ("reused",)
        prefs.set("telegramUnlockLastStep", step)
        self.failed = 0
        self.tg.unlocked_until = time.time() + T.unlock_duration
        self.tg.app.state_changed()
        return ("unlocked", self.tg.unlocked_until)

    def lock(self):
        if self.tg.unlocked_until is not None:
            self.tg.unlocked_until = None
            self.tg.app.state_changed()

    def set_up(self, secret: bytes, code: str) -> bool:
        step = matching_step("".join(c for c in code if c.isdigit()), secret, time.time(), T.code_tolerance)
        if step is None or not keyring_set("unlock-secret", base32(secret)):
            return False
        prefs.set("telegramUnlockLastStep", step)   # this code is used up
        self.failed = 0
        self.lock()
        return True


class Notifier:
    """Watches the session files and sends a message when a session starts waiting, a task
    completes or Claude finishes its answer — only when you are away (or "Toujours envoyer")."""

    def __init__(self, tg):
        self.tg = tg
        self.known = {}
        self.loaded = False
        self.pending = []
        self.last_sent = {}
        self.last_request_sent = {}
        self.timer = 0

    def process(self, files):
        by_id = {}
        for f in files:
            by_id.setdefault(f["sessionID"], f)
        if self.loaded:
            for f in files:
                old = self.known.get(f["sessionID"])
                if not old:
                    continue
                name = folder_name(f.get("cwd") or "")
                if f.get("status") == "waiting" and old.get("status") != "waiting":
                    tasks = f.get("tasks") or []
                    task = next((t for t in reversed(tasks) if t.get("status") == "in_progress"), tasks[-1] if tasks else None)
                    text = notification_text(name, "Attend ta réponse ⏳", task and task.get("subject"))
                    if f.get("pendingPermission"):
                        text += "\n" + permission_text(f["pendingPermission"])
                    elif f.get("pendingQuestion"):
                        text += "\n" + question_text(f["pendingQuestion"], 0)
                    self._add("waiting", f, text, parse_date(f.get("statusChangedAt")), "waiting",
                              request_at=request_date(f))
                done, old_done = f.get("lastCompletedTask"), old.get("lastCompletedTask") or {}
                if isinstance(done, dict) and done.get("at") != old_done.get("at"):
                    self._add("taskCompleted", f, notification_text(name, "Tâche finie ✅", done.get("subject")),
                              parse_date(done.get("at")), None)
                answer, old_answer = f.get("lastAnswer"), old.get("lastAnswer") or {}
                if isinstance(answer, dict) and answer.get("at") != old_answer.get("at"):
                    event = "Réponse terminée 💬"
                    ex = answer.get("excerpt") or ""
                    self._add("answered", f, notification_text(name, event, first_words(ex), T.answer_excerpt_max_length),
                              parse_date(answer.get("at")), "done",
                              summary=(notification_text(name, event, None), ex) if needs_summary(ex) else None)
        self.loaded = True
        self.known = by_id
        # Events of a closed session, or whose state changed meanwhile, are dropped.
        self.pending = [e for e in self.pending if e["id"] in by_id
                        and (e["status"] is None or by_id[e["id"]].get("status") == e["status"])]
        self.flush()

    def _add(self, event, f, text, at, status, summary=None, request_at=None):
        self.pending = [e for e in self.pending if not (e["id"] == f["sessionID"] and e["event"] == event)]
        self.pending.append({"id": f["sessionID"], "event": event, "folder": f.get("cwd") or "", "text": text,
                             "summary": summary, "at": at or time.time(), "status": status, "request_at": request_at})

    def flush(self):
        from gi.repository import GLib
        tg = self.tg
        idle = seconds_since_last_input()
        last_input = time.time() - idle
        keep = []
        for e in self.pending:
            if not (prefs.get("telegramEnabled") and tg.is_configured and tg.is_on(e["folder"])):
                continue
            if prefs.get("telegramAlwaysSend") or idle >= T.away_delay:
                self._send(e)
                continue
            # You were at the computer after it happened: you saw it, nothing is sent.
            if last_input > e["at"] + T.presence_grace:
                continue
            keep.append(e)
        self.pending = keep
        if not keep and self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        elif keep and not self.timer:
            self.timer = GLib.timeout_add_seconds(int(T.check_interval), lambda: (self.flush(), True)[1])

    def _send(self, e):
        key = f"{e['id']}/{e['event']}"
        new_request = e["request_at"] is not None and e["request_at"] != self.last_request_sent.get(e["id"])
        last = self.last_sent.get(key)
        if not new_request and last and time.time() - last < T.minimum_interval:
            return
        self.last_sent[key] = time.time()
        if e["request_at"] is not None:
            self.last_request_sent[e["id"]] = e["request_at"]
        text = e["text"]
        buttons = None
        f = self.known.get(e["id"])
        if e["request_at"] is not None and f and request_date(f) == e["request_at"]:
            buttons = self.tg.remote.buttons(f)
            q = f.get("pendingQuestion")
            if buttons is None and q and q.get("items"):
                text += "\n" + choices_text(q["items"][0])
        sid = e["id"]

        def send(message):
            self.tg.send(message, html=True, buttons=buttons,
                         done=lambda mid: mid is not None and self.tg.remote.remember(mid, sid))
        if e["summary"]:
            first, answer = e["summary"]
            in_background(lambda: summary_bullets(answer),
                          lambda bullets, err: send(first + "\n" + escape_html(bullets) if bullets else text))
        else:
            send(text)


def request_date(f):
    for k in ("pendingPermission", "pendingQuestion"):
        if isinstance(f.get(k), dict):
            return f[k].get("at")
    return None


class Refusal(Exception):
    def __init__(self, reason, final=False):
        super().__init__(reason)
        self.reason, self.final = reason, final


HELP = (f"<b>Commandes</b>\n/unlock : déverrouille {T.unlock_duration // 60} min, le bot te demande le code de ton app "
        "de codes (ou /unlock 123456 d'un coup)\n/lock : reverrouille\n/sessions : tes sessions et leur état\n"
        "/clear : efface la conversation (Telegram ne laisse effacer que les messages de moins de 48 h)\n"
        "/aide : ce message\nPour écrire à une session : réponds à une de ses notifications (glisse-la vers la "
        "gauche), ou à son message dans /sessions.")
COMMANDS = [("unlock", "Déverrouiller (le bot te demande ton code à 6 chiffres)"), ("lock", "Reverrouiller tout de suite"),
            ("sessions", "Tes sessions et leur état (réponds à l'une pour lui écrire)"),
            ("clear", "Effacer la conversation (messages de moins de 48 h)"), ("aide", "Comment ça marche")]


class Remote:
    """Commands from Telegram: your replies to a session's notifications are typed into its
    terminal in the Cube Hub (never elsewhere), once unlocked with the code."""

    def __init__(self, tg):
        self.tg = tg
        self.files = {}
        self.session_of_message = {}
        self.message_order = []
        self.typed_times = []
        self.last_typed = None
        self.permission_buttons = {}
        self.question_buttons = {}
        self.question_progress = {}
        self.code_asked_until = None
        self.refusal_times = []
        self._generation = 0
        self._relock = 0

    def update(self, files):
        self.files = {}
        for f in files:
            self.files.setdefault(f["sessionID"], f)

    def remember(self, message_id, session_id):
        self.session_of_message[message_id] = session_id
        self.message_order.append(message_id)
        while len(self.message_order) > T.remote_remembered_messages:
            self.session_of_message.pop(self.message_order.pop(0), None)

    # Listening

    def set_listening(self, on):
        self._generation += 1
        self.tg.lock.lock()
        token = keyring_get("bot-token")
        if token:
            in_background(lambda: call("setMyCommands", token, {"commands": [{"command": c, "description": d}
                                                                            for c, d in COMMANDS]})
                          if on else call("deleteMyCommands", token, {}))
        if not on or not token:
            return
        log("ÉCOUTE  commandes depuis Telegram allumées")
        generation, start = self._generation, time.time()
        threading.Thread(target=self._listen, args=(token, generation, start), daemon=True).start()

    def _listen(self, token, generation, start):
        from gi.repository import GLib
        offset = None
        try:
            old = call("getUpdates", token, {"offset": -1, "timeout": 0})
            if old:
                offset = old[-1]["update_id"] + 1
        except TelegramError:
            pass
        while generation == self._generation:
            try:
                params = {"timeout": T.remote_wait, "allowed_updates": ["message", "callback_query"]}
                if offset is not None:
                    params["offset"] = offset
                updates = call("getUpdates", token, params, timeout=T.remote_wait + T.request_timeout)
            except TelegramError:
                time.sleep(T.remote_retry_delay)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                if generation == self._generation:
                    GLib.idle_add(lambda u=u: (self._handle(u, start), False)[1])

    # Messages

    def _handle(self, update, start):
        if "callback_query" in update:
            return self._handle_button(update["callback_query"])
        m = update.get("message") or {}
        chat = m.get("chat") or {}
        text = m.get("text")
        if not prefs.get("telegramRemoteEnabled") or (m.get("date") or 0) < int(start):
            return
        if chat.get("type") != "private" or chat.get("id") != prefs.get("telegramChatID"):
            log(f"IGNORÉ  message d'une autre conversation ({chat.get('id')})", text=text)
            self.tg.notify("Telegram : message d'un inconnu", "Quelqu'un d'autre a écrit à ton bot. Il a été ignoré.")
            return
        mid = m.get("message_id") or 0
        last = prefs.get("telegramRemoteLastMessage").get(str(chat["id"]), 0)
        if mid <= last:
            return
        record = prefs.get("telegramRemoteLastMessage")
        record[str(chat["id"])] = mid
        prefs.set("telegramRemoteLastMessage", record)
        age = time.time() - (m.get("date") or 0)
        if age > T.remote_max_age:
            log(f"REFUSÉ  arrivé en retard ({duration(age)})", text=text)
            return self._answer(f"✗ Refusé : message arrivé en retard (écrit il y a {duration(age)}). "
                                "Renvoie-le si c'est toujours d'actualité.", mid)
        if text is None:
            log("REFUSÉ  pas un message texte")
            return self._answer("✗ Seuls les messages texte sont acceptés.", mid)
        digits = "".join(c for c in text if c.isdigit())
        lone_code = len(digits) == DIGITS and all(c.isdigit() or c.isspace() for c in text)
        if self.code_asked_until is not None:
            until, self.code_asked_until = self.code_asked_until, None
            if lone_code and time.time() < until:
                return self._unlock(digits, mid)
        if lone_code:
            self._delete(mid)
            log("IGNORÉ  code sans /unlock")
            return self._send("Envoie d'abord /unlock, puis le code (dans la minute).")
        words = text.split()
        command = words[0].split("@")[0] if words else ""
        reply_to = (m.get("reply_to_message") or {}).get("message_id")
        lock = self.tg.lock
        if command == "/unlock":
            code = "".join(words[1:])
            if not code:
                log("CODE DEMANDÉ  /unlock")
                self.code_asked_until = time.time() + T.remote_code_wait
                return self.tg.send("🔑 Envoie le code à 6 chiffres de ton app de codes (dans la minute).", html=True,
                                    ask_reply="123456")
            return self._unlock(code, mid)
        if command == "/lock":
            lock.lock()
            log("VERROUILLÉ  /lock")
            return self._answer("🔒 Verrouillé.", mid)
        if command == "/clear":
            return self._clear(mid)
        if command in ("/aide", "/help", "/start"):
            log("AIDE")
            return self._answer(HELP, mid)
        if command == "/sessions":
            if not lock.is_unlocked:
                log("REFUSÉ  /sessions verrouillé")
                return self._answer("🔒 Verrouillé : envoie /unlock suivi du code pour voir tes sessions.", mid)
            log("SESSIONS")
            return self._list_sessions()
        if command.startswith("/") and reply_to is None:
            log("IGNORÉ  commande inconnue", text=text)
            return self._answer("Commande inconnue. " + HELP, mid)
        if not lock.is_unlocked:
            log("REFUSÉ  verrouillé", text=text)
            return self._answer("🔒 Verrouillé : envoie /unlock suivi du code à 6 chiffres de ton app de codes.", mid)
        sid = self.session_of_message.get(reply_to) if reply_to else None
        if not sid:
            log("IGNORÉ  pas une réponse à une notification", text=text)
            return self._answer("Réponds à une notification d'une session (glisse-la vers la gauche) pour lui écrire.", mid)
        try:
            name = self._type(text, sid)
            log("ENVOYÉ", name, text)
            self.tg.notify(f"Telegram → {name}", text)
            self._answer(f"✓ Envoyé à <b>{escape_html(name)}</b>", mid, sid)
        except Refusal as r:
            log(f"REFUSÉ  {r.reason}", self._name(sid), text)
            self._answer(f"✗ Refusé : {escape_html(r.reason)}", mid, sid)
            self._note_refusal()

    def _note_refusal(self):
        now = time.time()
        self.refusal_times = [t for t in self.refusal_times if now - t < T.remote_refusal_window] + [now]
        if len(self.refusal_times) >= T.remote_max_refusals and self.tg.lock.is_unlocked:
            self.refusal_times = []
            self.tg.lock.lock()
            log("VERROUILLÉ  trop de messages refusés")
            self.tg.notify("Telegram : reverrouillé", "Trop de messages refusés en peu de temps.")
            self._send("🔒 Trop de messages refusés : reverrouillé. Envoie /unlock suivi du code pour continuer.")

    def _unlock(self, code, mid):
        from gi.repository import GLib
        self._delete(mid)   # the message with the code is erased
        result = self.tg.lock.unlock(code)
        if result[0] == "unlocked":
            until = result[1]
            hour = datetime.fromtimestamp(until).strftime("%H:%M")
            log(f"DÉVERROUILLÉ  jusqu'à {hour}")
            self.tg.notify("Telegram : commandes déverrouillées",
                           f"Jusqu'à {hour}. Si ce n'est pas toi, verrouille depuis le menu du cube.")
            self._send(f"🔓 Déverrouillé jusqu'à {hour}. Réponds à une notification pour écrire à sa session. "
                       "/lock pour reverrouiller.")
            if self._relock:
                GLib.source_remove(self._relock)

            def relock():
                self._relock = 0
                if self.tg.unlocked_until == until:
                    self.tg.lock.lock()
                    log("VERROUILLÉ  fin du temps")
                    self._send(f"🔒 Reverrouillé : les {T.unlock_duration // 60} minutes sont écoulées.")
                return False
            self._relock = GLib.timeout_add_seconds(int(T.unlock_duration), relock)
        elif result[0] == "wrong":
            left = result[1]
            log(f"CODE FAUX  encore {left} essai(s)")
            self.tg.notify("Telegram : code faux", "Quelqu'un a essayé un code de déverrouillage faux.")
            self._send(f"✗ Code faux (encore {left} essai{'s' if left > 1 else ''}).")
        elif result[0] == "reused":
            log("CODE DÉJÀ UTILISÉ")
            self._send("✗ Ce code a déjà servi : attends le suivant (30 s).")
        elif result[0] == "blocked":
            log("BLOQUÉ  trop de codes faux, commandes désactivées")
            self.tg.notify("Telegram : commandes désactivées",
                           "Trop de codes faux. Réactive-les dans Réglages → Telegram – Commandes.")
            self._send("⛔ Trop de codes faux : commandes depuis Telegram désactivées. Réactive-les depuis l'ordi.")
        else:
            self._send("✗ Le code de déverrouillage n'est pas configuré sur l'ordi.")

    def _list_sessions(self):
        files = sorted(self.files.values(), key=lambda f: (0 if f.get("status") == "waiting" else 1,
                                                          -(parse_date(f.get("statusChangedAt")) or 0)))
        if not files:
            return self.tg.send("Aucune session Claude ouverte.", html=True)
        shown = files[:T.remote_sessions_list_max]
        header = f"📋 <b>{len(files)} session{'s' if len(files) > 1 else ''}</b>"
        if len(files) > len(shown):
            header += f" (les {len(shown)} premières)"

        def next_one(i):
            if i >= len(shown):
                return
            f = shown[i]
            buttons = self.buttons(f)
            self.tg.send(self._describe(f, buttons is None), html=True, buttons=buttons,
                         done=lambda mid: mid is not None and (self.remember(mid, f["sessionID"]), next_one(i + 1)))
        self.tg.send(header + " : réponds à l'une d'elles pour lui écrire.", html=True, done=lambda mid: next_one(0))

    def _describe(self, f, with_choices):
        folder = f.get("cwd") or ""
        status = {"working": "bosse 🔵", "waiting": "attend ta réponse ⏳"}.get(f.get("status"), "terminé ✅")
        age = time.time() - (parse_date(f.get("startedAt")) or time.time())
        lines = [f"<b>{escape_html(folder_name(folder))}</b> - {status} · {duration(age)}"]
        tasks = f.get("tasks") or []
        task = next((t for t in reversed(tasks) if t.get("status") == "in_progress"), tasks[-1] if tasks else None)
        if task and task.get("subject"):
            s = task["subject"]
            lines.append(escape_html(s[:T.task_title_max_length - 1] + "…" if len(s) > T.task_title_max_length else s))
        if f.get("status") == "waiting" and f.get("pendingPermission"):
            lines.append(permission_text(f["pendingPermission"]))
        elif f.get("status") == "waiting" and f.get("pendingQuestion"):
            q = f["pendingQuestion"]
            i = self._question_index(f)
            lines.append(question_text(q, i))
            if with_choices:
                lines.append(choices_text(q["items"][i]))
        hub = self.tg.app.hub
        if not hub or hub.project_for_tty(f.get("tty")) is None:
            lines.append("<i>Dans un terminal hors du Hub : réponses impossibles</i>")
        elif not self.tg.is_remote_allowed(folder):
            lines.append("<i>Réponses non autorisées (à autoriser sur l'ordi)</i>")
        return "\n".join(lines)

    # Buttons (permission Oui / Non, question choices)

    def buttons(self, f):
        if not (prefs.get("telegramRemoteEnabled") and f.get("status") == "waiting"
                and self.tg.is_remote_allowed(f.get("cwd") or "")):
            return None
        now = time.time()
        if f.get("pendingPermission"):
            self.permission_buttons = {k: v for k, v in self.permission_buttons.items()
                                       if now - v[2] < T.permission_buttons_max_age}
            code = uuid.uuid4().hex[:8]
            self.permission_buttons[code] = (f["sessionID"], f["pendingPermission"].get("at"), now)
            return [[("✅ Oui", f"perm:y:{code}"), ("❌ Non", f"perm:n:{code}")]]
        if f.get("pendingQuestion"):
            return self._question_buttons(f["pendingQuestion"], self._question_index(f), f["sessionID"])
        return None

    def _question_buttons(self, q, index, sid):
        items = q.get("items") or []
        if any(i.get("multiSelect") for i in items) or index >= len(items) or not items[index].get("options"):
            return None
        now = time.time()
        self.question_buttons = {k: v for k, v in self.question_buttons.items()
                                 if now - v[3] < T.permission_buttons_max_age}
        code = uuid.uuid4().hex[:8]
        self.question_buttons[code] = (sid, q.get("at"), index, now)
        rows = []
        for n, label in enumerate(items[index]["options"]):
            short = label[:T.question_button_max_length - 1] + "…" if len(label) > T.question_button_max_length else label
            rows.append([(f"{n + 1}. {short}", f"q:{code}:{n}")])
        return rows

    def _question_index(self, f):
        q = f.get("pendingQuestion")
        p = self.question_progress.get(f["sessionID"])
        if not q or not p or p[0] != q.get("at"):
            return 0
        return min(p[1], len(q["items"]) - 1)

    def _handle_button(self, query):
        message = query.get("message") or {}
        chat = (message.get("chat") or {})
        mid = message.get("message_id") or 0
        chat_id = prefs.get("telegramChatID")
        if chat_id is None:
            return
        if chat.get("type") != "private" or chat.get("id") != chat_id or (query.get("from") or {}).get("id") != chat_id:
            log(f"IGNORÉ  bouton touché depuis une autre conversation ({(query.get('from') or {}).get('id')})")
            self.tg.notify("Telegram : bouton d'un inconnu", "Quelqu'un d'autre a touché un bouton de ton bot. Ignoré.")
            return self._toast(query, "✗ Refusé")
        parts = (query.get("data") or "").split(":")
        if len(parts) != 3 or parts[0] not in ("perm", "q"):
            return self._toast(query, "Bouton inconnu")
        if not prefs.get("telegramRemoteEnabled"):
            return self._toast(query, "✗ Commandes depuis Telegram éteintes sur l'ordi")
        if parts[0] == "perm":
            self._permission_button(query, parts[1], parts[2], mid)
        else:
            self._question_button(query, parts[1], parts[2], mid)

    def _permission_button(self, query, key, code, mid):
        if key not in ("y", "n"):
            return self._toast(query, "Bouton inconnu")
        yes = key == "y"
        choice = "Oui" if yes else "Non"
        sent = self.permission_buttons.get(code)
        if not sent or time.time() - sent[2] >= T.permission_buttons_max_age:
            self.permission_buttons.pop(code, None)
            log(f"REFUSÉ  bouton {choice} expiré ou déjà utilisé")
            self._toast(query, "✗ Bouton expiré ou déjà utilisé")
            return self._remove_buttons(mid)
        if not self.tg.lock.is_unlocked:
            log(f"REFUSÉ  bouton {choice} verrouillé", self._name(sent[0]))
            return self._toast(query, "🔒 Verrouillé : envoie /unlock, puis touche à nouveau le bouton")
        try:
            name = self._press_key(yes, sent[0], sent[1])
            self.permission_buttons.pop(code, None)
            self._remove_buttons(mid)
            log(f"PERMISSION  {choice}", name)
            self.tg.notify(f"Telegram → {name}", "Permission accordée (Oui)" if yes else "Permission refusée (Non)")
            self._toast(query, "✅ Oui envoyé" if yes else "❌ Non envoyé")
            self._answer(f"{'✅ Oui' if yes else '❌ Non'} envoyé à <b>{escape_html(name)}</b>", mid, sent[0])
        except Refusal as r:
            if r.final:
                self.permission_buttons.pop(code, None)
                self._remove_buttons(mid)
            log(f"REFUSÉ  bouton {choice} : {r.reason}", self._name(sent[0]))
            self._toast(query, "✗ Refusé")
            self._answer(f"✗ Refusé : {escape_html(r.reason)}", mid, sent[0])
            self._note_refusal()

    def _press_key(self, yes, sid, asked_at):
        f = self.files.get(sid)
        if not f:
            raise Refusal("cette session est fermée.", True)
        name = folder_name(f.get("cwd") or "")
        if f.get("status") != "waiting" or (f.get("pendingPermission") or {}).get("at") != asked_at:
            raise Refusal(f"cette demande de « {name} » est terminée (déjà répondue ?).", True)
        project = self._answerable_project(f)
        screen = screen_of(project)
        if not all(any(marker in line for line in screen) for marker in T.permission_prompt_markers):
            raise Refusal(f"le menu de permission n'est pas à l'écran dans le terminal de « {name} » (fais défiler "
                          "le terminal tout en bas sur l'ordi, ou réponds depuis l'ordi).")
        self._count_key_press()
        project.terminal.feed_child(b"1" if yes else b"\x1b")
        return name

    def _question_button(self, query, code, choice, mid):
        try:
            choice = int(choice)
        except ValueError:
            return self._toast(query, "Bouton inconnu")
        sent = self.question_buttons.get(code)
        if not sent or time.time() - sent[3] >= T.permission_buttons_max_age:
            self.question_buttons.pop(code, None)
            log("REFUSÉ  choix expiré ou déjà utilisé")
            self._toast(query, "✗ Bouton expiré ou déjà utilisé")
            return self._remove_buttons(mid)
        if not self.tg.lock.is_unlocked:
            log("REFUSÉ  choix verrouillé", self._name(sent[0]))
            return self._toast(query, "🔒 Verrouillé : envoie /unlock, puis touche à nouveau le bouton")
        sid, asked_at, index = sent[0], sent[1], sent[2]
        try:
            name, q = self._choose(choice, sid, asked_at, index)
            self.question_buttons.pop(code, None)
            self._remove_buttons(mid)
            item = q["items"][index]
            label = item["options"][choice]
            log(f"CHOIX  {label}", name, item.get("question"))
            self.tg.notify(f"Telegram → {name}", f"{item.get('question')} → {label}")
            self._toast(query, f"✅ {label}")
            reply = f"✅ <b>{escape_html(label)}</b> envoyé à <b>{escape_html(name)}</b>"
            nxt = index + 1
            if nxt < len(q["items"]):
                self.question_progress[sid] = (q.get("at"), nxt)
                buttons = self._question_buttons(q, nxt, sid)
                self.tg.send(reply + "\n\n" + question_text(q, nxt), html=True, reply_to=mid, buttons=buttons,
                             done=lambda m: m is not None and self.remember(m, sid))
            else:
                self.question_progress.pop(sid, None)
                if len(q["items"]) > 1:
                    self._submit(q, sid, name, reply, mid)
                else:
                    self._answer(reply, mid, sid)
        except Refusal as r:
            if r.final:
                self.question_buttons.pop(code, None)
                self._remove_buttons(mid)
            log(f"REFUSÉ  choix : {r.reason}", self._name(sid))
            self._toast(query, "✗ Refusé")
            self._answer(f"✗ Refusé : {escape_html(r.reason)}", mid, sid)
            self._note_refusal()

    def _choose(self, choice, sid, asked_at, index):
        f = self.files.get(sid)
        if not f:
            raise Refusal("cette session est fermée.", True)
        name = folder_name(f.get("cwd") or "")
        q = f.get("pendingQuestion")
        if f.get("status") != "waiting" or not q or q.get("at") != asked_at:
            raise Refusal(f"cette question de « {name} » est terminée (déjà répondue ?).", True)
        if index >= len(q["items"]) or choice >= len(q["items"][index].get("options") or []):
            raise Refusal("choix inconnu.", True)
        project = self._answerable_project(f)
        if not shows_question(q["items"][index], choice, screen_of(project)):
            raise Refusal(f"cette question n'est pas à l'écran dans le terminal de « {name} » (déjà répondue sur "
                          "l'ordi ? Sinon fais défiler le terminal tout en bas, ou réponds depuis l'ordi).")
        self._count_key_press()
        project.terminal.feed_child(str(choice + 1).encode())
        return name, q

    def _submit(self, q, sid, name, reply, mid):
        """Several questions: once all are answered, Claude shows "Submit answers": validate it."""
        from gi.repository import GLib
        tries = [0]

        def attempt():
            tries[0] += 1
            f = self.files.get(sid)
            try:
                project = self._answerable_project(f) if f and f.get("status") == "waiting" and \
                    (f.get("pendingQuestion") or {}).get("at") == q.get("at") else None
            except Refusal:
                project = None
            if project and any(T.question_submit_marker in line for line in screen_of(project)):
                project.terminal.feed_child(b"1")
                log("RÉPONSES VALIDÉES", name)
                self._answer(reply + "\n📨 Réponses validées.", mid, sid)
                return False
            if project is None or tries[0] >= T.question_submit_tries:
                log("REFUSÉ  validation des réponses pas à l'écran", name)
                self._answer(reply + "\n✗ L'écran de validation n'est pas apparu : valide tes réponses depuis l'ordi.",
                             mid, sid)
                return False
            return True
        GLib.timeout_add(int(T.question_submit_delay * 1000), attempt)

    # Typing

    def _answerable_project(self, f):
        folder = f.get("cwd") or ""
        name = folder_name(folder)
        if not self.tg.is_remote_allowed(folder):
            raise Refusal(f"« {name} » n'accepte pas les commandes (à autoriser sur l'ordi : Réglages → "
                          "Telegram – Commandes).")
        hub = self.tg.app.hub
        project = hub.project_for_tty(f.get("tty")) if hub else None
        if not project or not project.is_running:
            raise Refusal(f"« {name} » ne tourne pas dans le Cube Hub.", True)
        if not is_in_foreground(f.get("pid"), project):
            raise Refusal(f"Claude n'est pas au premier plan dans le terminal de « {name} ».")
        return project

    def _count_key_press(self):
        now = time.time()
        self.typed_times = [t for t in self.typed_times if now - t < 60]
        if len(self.typed_times) >= T.remote_max_per_minute:
            raise Refusal(f"trop de messages ({T.remote_max_per_minute} par minute au plus) : réessaie dans un moment.")
        self.typed_times.append(now)

    def _type(self, text, sid):
        from gi.repository import GLib
        f = self.files.get(sid)
        if not f:
            raise Refusal("cette session est fermée.")
        folder = f.get("cwd") or ""
        name = folder_name(folder)
        if not self.tg.is_remote_allowed(folder):
            raise Refusal(f"« {name} » n'accepte pas les commandes (à autoriser sur l'ordi : Réglages → "
                          "Telegram – Commandes).")
        hub = self.tg.app.hub
        project = hub.project_for_tty(f.get("tty")) if hub else None
        if not project or not project.is_running:
            raise Refusal(f"« {name} » ne tourne pas dans le Cube Hub.")
        if f.get("status") == "waiting":
            raise Refusal(
                f"« {name} » attend ta permission : utilise les boutons Oui / Non sous sa notification (ou /sessions)."
                if f.get("pendingPermission") else
                f"« {name} » attend ta réponse à une question : touche un choix sous sa notification (ou /sessions), "
                "ou réponds depuis l'ordi." if f.get("pendingQuestion") else
                f"« {name} » attend ta réponse : réponds depuis l'ordi.")
        if not is_in_foreground(f.get("pid"), project):
            raise Refusal(f"Claude n'est pas au premier plan dans le terminal de « {name} ».")
        text = cleaned(text)
        check_typed_text(text)
        now = time.time()
        if self.last_typed and self.last_typed[0] == sid and self.last_typed[1] == text \
                and now - self.last_typed[2] < T.remote_duplicate_window:
            raise Refusal(f"ce message vient déjà d'être envoyé à « {name} ».")
        self.typed_times = [t for t in self.typed_times if now - t < 60]
        if len(self.typed_times) >= T.remote_max_per_minute:
            wait = int(60 - (now - self.typed_times[0]) + 0.999)
            raise Refusal(f"trop de messages ({T.remote_max_per_minute} par minute au plus) : réessaie dans {wait} s.")
        self.typed_times.append(now)
        self.last_typed = (sid, text, now)
        # Pasted (bracketed paste when the program asked for it), then Enter a moment later.
        project.terminal.paste_text(text)
        GLib.timeout_add(int(T.remote_submit_delay * 1000),
                         lambda: (project.terminal.feed_child(b"\r"), False)[1])
        return name

    # Small helpers

    def _name(self, sid):
        f = self.files.get(sid)
        return folder_name(f.get("cwd") or "") if f else None

    def _send(self, text):
        self.tg.send(text, html=True)

    def _answer(self, text, mid, sid=None):
        self.tg.send(text, html=True, reply_to=mid,
                     done=lambda answer_id: answer_id is not None and sid and self.remember(answer_id, sid))

    def _toast(self, query, text):
        token = keyring_get("bot-token")
        if token:
            in_background(lambda: call("answerCallbackQuery", token, {"callback_query_id": query.get("id"), "text": text}))

    def _remove_buttons(self, mid):
        token, chat = keyring_get("bot-token"), prefs.get("telegramChatID")
        if token and chat is not None:
            in_background(lambda: call("editMessageReplyMarkup", token, {
                "chat_id": chat, "message_id": mid, "reply_markup": {"inline_keyboard": []}}))

    def _delete(self, mid):
        token, chat = keyring_get("bot-token"), prefs.get("telegramChatID")
        if token and chat is not None:
            in_background(lambda: call("deleteMessage", token, {"chat_id": chat, "message_id": mid}))

    def _clear(self, last):
        token, chat = keyring_get("bot-token"), prefs.get("telegramChatID")
        if not token or chat is None:
            return
        first = max(1, last - T.clear_max_messages + 1)

        def work():
            top, reached = last, last
            while top >= first:
                batch = list(range(max(first, top - 99), top + 1))
                reached = batch[0]
                try:
                    call("deleteMessages", token, {"chat_id": chat, "message_ids": batch})
                except TelegramError as error:
                    if str(error) == ERRORS["chatUnreachable"]:
                        for i in reversed(batch):
                            try:
                                call("deleteMessage", token, {"chat_id": chat, "message_id": i})
                            except TelegramError:
                                pass
                        break
                    log(f"EFFACEMENT INTERROMPU  {error}")
                    return
                top = batch[0] - 1
            log(f"EFFACÉ  /clear (messages n° {reached} à {last})")
        in_background(work)


def check_typed_text(text):
    """What may never be typed from Telegram (raises Refusal)."""
    if not text:
        raise Refusal("message vide.")
    if text.startswith("!"):
        raise Refusal("les commandes du terminal (« ! ») sont interdites.")
    if text.startswith("/"):
        raise Refusal("les commandes de Claude (« / ») sont interdites depuis Telegram.")
    if text.startswith("#"):
        raise Refusal("les notes de mémoire (« # ») sont interdites depuis Telegram.")
    if len(text) > T.remote_max_length:
        raise Refusal(f"message trop long ({T.remote_max_length} caractères max).")


def screen_of(project) -> list[str]:
    """The lines shown in a Hub project's terminal."""
    try:
        from gi.repository import Vte
        text = project.terminal.get_text_format(Vte.Format.TEXT) or ""
    except Exception:
        return []
    return text.replace("\0", " ").splitlines()


def shows_question(item, choice, screen) -> bool:
    end = next((i for i in range(len(screen) - 1, -1, -1) if T.question_prompt_marker in screen[i]), None)
    if end is None:
        return False
    start = next((i for i in range(end - 1, -1, -1) if "☐" in screen[i] or "☒" in screen[i]), None)
    if start is None:
        return False
    lines = screen[start:end + 1]
    question = (item.get("question") or "").strip()[:T.question_match_length]
    option = f"{choice + 1}. " + item["options"][choice].strip()[:T.question_match_length]
    return any(question in l for l in lines) and any(option in l for l in lines)


def is_in_foreground(pid, project) -> bool:
    """Claude (this pid) is the program at the front of the project's terminal."""
    from .sessions import is_claude_code
    if not isinstance(pid, int):
        return False
    pty = project.terminal.get_pty()
    if pty is None:
        return False
    try:
        return os.tcgetpgrp(pty.get_fd()) == pid and is_claude_code(pid)
    except OSError:
        return False
