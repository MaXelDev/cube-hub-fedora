"""The cube's short sounds (port of SoundPlayer.swift + SoundSettings.swift). Each one is looked
for in ~/.cube-widget/Sons (your own sounds: bosse, fini, attente, dodo), then in the app's
resources/Sons, then among Windows' own sounds. A missing file simply plays nothing."""
import os
from pathlib import Path

from . import constants as C
from .prefs import prefs

EXTENSIONS = ("wav", "mp3", "m4a", "ogg", "oga", "flac", "aiff")
WINDOWS_SOUNDS = {"bosse": "Speech On", "fini": "Windows Notify Calendar", "attente": "Windows Notify Messaging",
                  "dodo": "Speech Sleep"}
_players: dict = {}


def is_on() -> bool:
    return bool(prefs.get("soundsEnabled"))


def master() -> float:
    return float(prefs.get("soundMasterVolume"))


def volume(name: str) -> float:
    return float(prefs.get("soundVolumes").get(name, C.Sound.volumes[name]))


def set_volume(name: str, value: float):
    volumes = prefs.get("soundVolumes")
    volumes[name] = value
    prefs.set("soundVolumes", volumes)


def reset_volumes():
    prefs.remove("soundMasterVolume")
    prefs.remove("soundVolumes")


def find(name: str):
    for folder in (C.base_directory() / "Sons", C.RESOURCES_DIR / "Sons"):
        for ext in EXTENSIONS:
            path = folder / f"{name}.{ext}"
            if path.exists():
                return path
    path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Media" / f"{WINDOWS_SOUNDS.get(name)}.wav"
    return path if path.exists() else None


def play(name: str):
    """Once, at its volume times the general one (nothing if the sounds are off). Restarts it
    if already playing."""
    if is_on() and name in C.Sound.volumes:
        preview(name, volume(name) * master())


def preview(name: str, vol: float):
    """Plays even if the sounds are off (the ▶ buttons)."""
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
    path = find(name)
    if not path:
        return
    if name not in _players:
        player = QMediaPlayer()
        player.setAudioOutput(QAudioOutput(player))
        _players[name] = player
    player = _players[name]
    if player.source() != QUrl.fromLocalFile(str(path)):
        player.setSource(QUrl.fromLocalFile(str(path)))
    output = player.audioOutput()
    output.setDevice(QMediaDevices.defaultAudioOutput())   # headphones plugged in since last time
    output.setVolume(max(0.0, min(1.0, vol)))
    player.stop()
    player.play()
