"""The Hub's small cubes (port of HubCube.swift + WorkingLoop.swift + FrameLibrary) and the
little vector icons drawn like the original's SF Symbols (bell, reply arrow, plus…)."""
import math
import os
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import constants as C  # noqa: E402

_cache = {}
_names = {}


def frame(folder: str, number: int, tint: str = "blue", size: str = "card"):
    """A cube image (pre-tinted by tools/make_frames.py), as a cairo surface."""
    key = f"{size}/{tint}/{folder}"
    if key not in _names:
        names = {}
        try:
            for name in os.listdir(C.FRAMES_DIR / key):
                names[int(name.split("_")[0])] = name
        except (OSError, ValueError):
            pass
        _names[key] = names
    name = _names[key].get(number)
    if not name:
        return None
    path = f"{key}/{name}"
    if path not in _cache:
        try:
            _cache[path] = cairo.ImageSurface.create_from_png(str(C.FRAMES_DIR / path))
        except (OSError, cairo.Error):
            _cache[path] = None
    return _cache[path]


def aspect() -> float:
    f = frame("Travail", 1)
    return f.get_width() / f.get_height() if f else 186 / 180


# The working loop, cycled on the clock (all the Hub's cubes share it, offset by a phase).
_LOOP = [(n, C.Cube.blink_frame_ms if n in C.Cube.working_blink_frames
          else C.Cube.working_long_frames_ms.get(n, C.Cube.working_frame_ms)) for n in range(1, 22)]
_LOOP_MS = sum(d for _, d in _LOOP)


def working_frame(t: float) -> int:
    ms = (t * 1000) % _LOOP_MS
    for n, d in _LOOP:
        if ms < d:
            return n
        ms -= d
    return 1


def rgba(hex_color: str, alpha: float = 1.0):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (alpha,)


MOOD_COLOR = {"working": C.Colors.working, "waiting": C.Colors.waiting, "done": C.Colors.completed}


class HubCube(Gtk.DrawingArea):
    """A cube: blue looking around (working), orange jumping (waiting), green (done),
    asleep and breathing (no session). Only moves while its window can be seen."""

    def __init__(self, size: float, phase: float = 0.0):
        super().__init__()
        self.size = size
        self.phase = phase
        self.mood = "asleep"
        self.set_content_width(int(size * 1.15))
        self.set_content_height(int(size))
        self.set_draw_func(self._draw)
        self._timer = 0
        self.connect("map", lambda *a: self._schedule())
        self.connect("unmap", lambda *a: self._stop())

    def set_mood(self, status):
        mood = status if status in MOOD_COLOR else "asleep"
        if mood != self.mood:
            self.mood = mood
            self._schedule()
        self.queue_draw()

    def _schedule(self):
        self._stop()
        if self.get_mapped():
            fps = C.Hub.cube_frames_per_second
            self._timer = GLib.timeout_add(int(1000 / fps), self._tick)

    def _tick(self):
        root = self.get_root()
        surface = root.get_surface() if root else None
        state = surface.get_state() if surface and hasattr(surface, "get_state") else 0
        from gi.repository import Gdk
        if not (state & Gdk.ToplevelState.MINIMIZED):
            self.queue_draw()
        return True

    def _stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _draw(self, area, cr, width, height):
        t = time.time() + self.phase
        size = self.size
        color = MOOD_COLOR.get(self.mood)
        cx, cy = width / 2, height / 2
        if color:   # the glow does not move
            g = cairo.RadialGradient(cx, cy, 0, cx, cy, size * 0.62)
            g.add_color_stop_rgba(0, *rgba(color, C.Hub.cube_glow_opacity))
            g.add_color_stop_rgba(1, *rgba(color, 0))
            cr.set_source(g)
            cr.paint()
        if self.mood == "working":
            img = frame("Travail", working_frame(t))
        elif self.mood == "waiting":
            img = frame("Travail", 1, "orange")
        elif self.mood == "done":
            img = frame("Travail", 1, "green")
        else:
            img = frame("Sommeil", 10)
        if not img:
            return
        lift = 0.0
        if self.mood == "waiting":
            u = t % C.Cube.reminder_jump_interval
            if u < C.Cube.jump_duration:
                lift = size * C.Hub.cube_jump_fraction * math.sin(math.pi * u / C.Cube.jump_duration)
        scale = size / img.get_height()
        w = img.get_width() * scale
        cr.save()
        cr.translate(cx - w / 2, height - size - lift)
        if self.mood == "asleep":   # breathing, anchored at the bottom
            b = 1 + C.Cube.breath_amplitude * (1 - math.cos(t / C.Cube.breath_period * 2 * math.pi)) / 2
            cr.translate(w / 2, size)
            cr.scale(b, b)
            cr.translate(-w / 2, -size)
        cr.scale(scale, scale)
        cr.set_source_surface(img, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_GOOD)
        cr.paint_with_alpha(C.Hub.asleep_opacity if self.mood == "asleep" else 1)
        cr.restore()


# Icons (drawn in a size × size box at x, y with the current source color)

def draw_bell(cr, x, y, s, on):
    cr.save()
    cr.translate(x, y)
    cr.new_path()
    cr.move_to(s * .5, s * .08)
    cr.curve_to(s * .27, s * .08, s * .2, s * .3, s * .2, s * .5)
    cr.line_to(s * .2, s * .66)
    cr.line_to(s * .1, s * .78)
    cr.line_to(s * .9, s * .78)
    cr.line_to(s * .8, s * .66)
    cr.line_to(s * .8, s * .5)
    cr.curve_to(s * .8, s * .3, s * .73, s * .08, s * .5, s * .08)
    cr.close_path()
    cr.set_line_width(max(1, s * .09))
    cr.fill() if on else cr.stroke()
    cr.arc(s * .5, s * .87, s * .1, 0, math.pi)
    cr.fill()
    if not on:
        cr.move_to(s * .1, s * .05)
        cr.line_to(s * .92, s * .95)
        cr.stroke()
    cr.restore()


def draw_reply(cr, x, y, s, on):
    cr.save()
    cr.translate(x, y)
    cr.new_path()
    cr.move_to(s * .42, s * .18)
    cr.line_to(s * .06, s * .48)
    cr.line_to(s * .42, s * .78)
    cr.line_to(s * .42, s * .6)
    cr.curve_to(s * .7, s * .6, s * .86, s * .7, s * .95, s * .88)
    cr.curve_to(s * .92, s * .55, s * .72, s * .37, s * .42, s * .36)
    cr.close_path()
    cr.set_line_width(max(1, s * .08))
    cr.fill() if on else cr.stroke()
    cr.restore()


class Icon(Gtk.DrawingArea):
    """A small drawn icon: `paint(cr, size)` with the color already set."""

    def __init__(self, paint, size, color="#8E8E93"):
        super().__init__()
        self.paint, self.size, self.color = paint, size, color
        self.set_content_width(int(math.ceil(size)))
        self.set_content_height(int(math.ceil(size)))
        self.set_draw_func(self._draw)

    def set_color(self, color):
        self.color = color
        self.queue_draw()

    def _draw(self, area, cr, w, h):
        cr.set_source_rgba(*rgba(self.color))
        size = min(self.size, w, h)
        cr.translate((w - size) / 2, (h - size) / 2)   # rows and buttons may stretch the area
        self.paint(cr, size)


def stack_icon(filled):
    """The widget's stacked cards (rectangle.stack)."""
    def paint(cr, s):
        cr.set_line_width(max(1, s * .08))
        for i, inset in enumerate((.28, .16)):
            cr.move_to(s * inset, s * (.12 + .1 * i))
            cr.line_to(s * (1 - inset), s * (.12 + .1 * i))
            cr.stroke()
        _round(cr, s * .08, s * .36, s * .84, s * .56, s * .12)
        cr.fill() if filled else cr.stroke()
    return paint


def speaker_icon(waves):
    """speaker.wave.N.fill (0 = speaker.slash.fill)."""
    def paint(cr, s):
        cr.move_to(s * .06, s * .36)
        cr.line_to(s * .26, s * .36)
        cr.line_to(s * .5, s * .14)
        cr.line_to(s * .5, s * .86)
        cr.line_to(s * .26, s * .64)
        cr.line_to(s * .06, s * .64)
        cr.close_path()
        cr.fill()
        cr.set_line_width(max(1, s * .07))
        if waves == 0:
            cr.move_to(s * .62, s * .32)
            cr.line_to(s * .94, s * .68)
            cr.move_to(s * .94, s * .32)
            cr.line_to(s * .62, s * .68)
            cr.stroke()
        for i in range(waves):
            cr.arc(s * .5, s * .5, s * (.17 + .13 * i), -math.pi / 4, math.pi / 4)
            cr.stroke()
    return paint


def gear_icon(cr, s):
    cr.set_line_width(max(1, s * .08))
    cx = cy = s / 2
    teeth = 8
    cr.new_path()
    for i in range(teeth * 2):
        a = i * math.pi / teeth
        r = s * (.46 if i % 2 == 0 else .36)
        cr.line_to(cx + r * math.cos(a), cy + r * math.sin(a))
    cr.close_path()
    cr.stroke()
    cr.arc(cx, cy, s * .14, 0, 2 * math.pi)
    cr.stroke()


def plus_icon(cr, s):
    cr.set_line_width(max(1, s * .1))
    cr.move_to(s / 2, s * .15)
    cr.line_to(s / 2, s * .85)
    cr.move_to(s * .15, s / 2)
    cr.line_to(s * .85, s / 2)
    cr.stroke()


def terminal_icon(cr, s):
    cr.set_line_width(max(1, s * .07))
    _round(cr, s * .06, s * .14, s * .88, s * .72, s * .12)
    cr.stroke()
    cr.move_to(s * .24, s * .36)
    cr.line_to(s * .4, s * .5)
    cr.line_to(s * .24, s * .64)
    cr.move_to(s * .48, s * .66)
    cr.line_to(s * .72, s * .66)
    cr.stroke()


def chevron_icon(cr, s):
    cr.set_line_width(max(1, s * .14))
    cr.move_to(s * .2, s * .38)
    cr.line_to(s * .5, s * .66)
    cr.line_to(s * .8, s * .38)
    cr.stroke()


def _round(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


rounded_rect = _round
