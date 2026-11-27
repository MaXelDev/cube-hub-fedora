"""The app's settings (the macOS UserDefaults): ~/.config/cube-hub/settings.json.
Only the app writes it; the extension changes settings through D-Bus. Secrets never go
here (they live in the GNOME keyring, see secrets.py)."""
from __future__ import annotations

import json
import os
from typing import Any, Callable

from . import constants as C

DEFAULTS: dict[str, Any] = {
    # Widget
    "widgetScale": 1.0,
    "widgetCollapsed": False,
    "widgetVisible": True,
    "widgetTopLeft": None,          # [x, y] in the Shell's stage coordinates
    # Welcome / settings window
    "welcomeShown": False,
    "settingsPage": "general",
    # Sounds
    "soundsEnabled": True,
    "soundMasterVolume": C.Sound.master_volume,
    "soundVolumes": {},
    # Hub
    "hubProjectFolders": [],
    "hubOrder": [],
    "hubThemes": [],
    "hubThemeOfProject": {},
    "hubUnthemedCollapsed": False,
    "hubWindowSize": list(C.Hub.window_size),
    # Telegram
    "telegramEnabled": False,
    "telegramAlwaysSend": False,
    "telegramBotName": None,
    "telegramChatID": None,
    "telegramChatName": None,
    "telegramProjects": {},
    "telegramOnForNewProjects": False,
    "telegramRemoteEnabled": False,
    "telegramRemoteProjects": [],
    "telegramUnlockLastStep": 0,
    "telegramRemoteLastMessage": {},
}


class Prefs:
    def __init__(self):
        self.path = C.config_directory() / "settings.json"
        self._values: dict[str, Any] = {}
        self._listeners: list[Callable[[str], None]] = []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._values = data
        except (OSError, ValueError):
            pass

    def get(self, key: str):
        if key in self._values:
            return self._values[key]
        default = DEFAULTS.get(key)
        return json.loads(json.dumps(default))   # a copy: mutating it never changes the default

    def set(self, key: str, value):
        if self._values.get(key, DEFAULTS.get(key)) == value and key in self._values:
            return
        self._values[key] = value
        self._save()
        for listener in list(self._listeners):
            listener(key)

    def remove(self, key: str):
        if self._values.pop(key, None) is not None:
            self._save()
            for listener in list(self._listeners):
                listener(key)

    def connect(self, listener: Callable[[str], None]):
        self._listeners.append(listener)

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._values, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


prefs = Prefs()
