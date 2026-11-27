"""The cube's short sounds (port of SoundPlayer.swift + SoundSettings.swift). Each one is
looked for in ~/.cube-widget/Sons (your own sounds), then in the app's resources/Sons, then
among the freedesktop theme's sounds. A missing file simply plays nothing."""
from pathlib import Path

from . import constants as C
from .prefs import prefs

EXTENSIONS = ("oga", "ogg", "wav", "mp3", "flac", "m4a", "aiff")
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
    system = C.Sound.system_sounds.get(name)
    if system:
        for ext in ("oga", "ogg"):
            path = Path("/usr/share/sounds/freedesktop/stereo") / f"{system}.{ext}"
            if path.exists():
                return path
    return None


def play(name: str):
    """Once, at its volume times the general one (nothing if the sounds are off). Restarts it
    if already playing."""
    if is_on() and name in C.Sound.volumes:
        preview(name, volume(name) * master())


def preview(name: str, vol: float):
    """Plays even if the sounds are off (the ▶ buttons). GStreamer plays on its own threads."""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    if not Gst.is_initialized():
        Gst.init(None)
    player = _players.get(name)
    if player is None:
        path = find(name)
        if not path:
            return
        player = Gst.ElementFactory.make("playbin", None)
        if player is None:
            return
        player.set_property("uri", path.as_uri())
        bus = player.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", lambda *a: player.set_state(Gst.State.READY))
        bus.connect("message::error", lambda *a: player.set_state(Gst.State.NULL))
        _players[name] = player
    player.set_state(Gst.State.READY)
    player.set_property("volume", max(0.0, min(1.0, vol)))
    player.set_state(Gst.State.PLAYING)
