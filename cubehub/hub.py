"""The Cube Hub window (port of HubView, HubWindowController, HubProject, HubModel):
on the left every Claude session as a small card with its cube, grouped by theme and
sorted by dragging; on the right the selected session above its terminal (VTE).

The projects of the Hub run Claude in their own terminal, which stays alive when another
project is shown, so Claude keeps working in the background. Their folders are remembered:
at the next launch they come back and resume their last conversation (`claude --continue`)."""
from __future__ import annotations

import math
import os
import re
import signal
import time
import uuid
import zlib

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Vte", "3.91")
from gi.repository import Gdk, Gio, GLib, Graphene, Gsk, Gtk, Pango, Vte  # noqa: E402

from . import constants as C  # noqa: E402
from . import cube_view as V  # noqa: E402
from . import hub_model as M  # noqa: E402
from . import sound, terminal  # noqa: E402
from .prefs import prefs  # noqa: E402
from .sessions import format_duration, format_tokens, is_claude_code  # noqa: E402

H = C.Hub
LIST_SPACING = H.row_spacing
CARD_LEADING = H.position_width + H.position_to_card_spacing

CSS = f"""
window.cubehub, window.cubehub .detail {{ background: #000000; color: #FFFFFF; }}
window.cubehub headerbar {{ background: #000000; box-shadow: none; border-bottom: 1px solid rgba(58,58,60,0.6);
  min-height: 46px; }}
window.cubehub .title {{ font-size: 15px; font-weight: 600; color: rgba(255,255,255,0.45); }}
window.cubehub .sidebar {{ background: {H.sidebar_background}; }}
window.cubehub paned > separator {{ background: rgba(58,58,60,0.6); min-width: 1px; }}
.row-name {{ font-size: {H.row_name_font_size}px; font-weight: 600; color: #FFFFFF; }}
.row-detail {{ font-size: {H.row_detail_font_size}px; color: {C.Colors.secondary_text}; }}
.section-title {{ font-size: {H.section_title_font_size}px; font-weight: 600; letter-spacing: 0.8px; }}
.section-count {{ font-size: {H.section_title_font_size}px; font-weight: 500; color: rgba(142,142,147,0.55);
  font-feature-settings: "tnum"; }}
.position {{ font-size: {H.position_font_size}px; font-weight: 500; color: rgba(142,142,147,{H.position_opacity});
  font-feature-settings: "tnum"; }}
.terminal-tag {{ font-size: {H.terminal_tag_font_size}px; font-weight: 500; color: {C.Colors.secondary_text};
  border: 1px solid {C.Colors.card_border}; border-radius: 999px; padding: 0 4px; }}
.empty-line {{ font-size: {H.row_detail_font_size}px; color: rgba(142,142,147,0.6); }}
.header-name {{ font-size: {H.header_name_font_size}px; font-weight: 700; color: #FFFFFF; }}
.header-detail {{ font-size: {H.header_detail_font_size}px; color: {C.Colors.secondary_text}; }}
.big-name {{ font-size: 22px; font-weight: 700; }}
.body13 {{ font-size: 13px; color: {C.Colors.secondary_text}; }}
.caption {{ font-size: 11px; color: {C.Colors.secondary_text}; }}
.add-theme-bar {{ background: {H.sidebar_background}; border-top: 1px solid rgba(58,58,60,0.5); padding: 8px {H.sidebar_padding}px; }}
.add-theme {{ font-size: {H.add_theme_font_size}px; font-weight: 500; color: {C.Colors.secondary_text};
  border-radius: 999px; padding: 5px 10px; background: none; box-shadow: none; border: none; min-height: 0; }}
.add-theme:hover {{ color: #FFFFFF; background: {H.row_hover_background}; }}
.toolbar-button {{ background: none; border: none; box-shadow: none; padding: 4px 8px; min-height: 0; }}
.toolbar-button:hover {{ background: rgba(255,255,255,0.08); }}
menubutton.toolbar-button > button {{ background: none; border: none; box-shadow: none; padding: 4px 8px; }}
menubutton.toolbar-button > button:hover, menubutton.toolbar-button > button:checked {{ background: rgba(255,255,255,0.08); }}
.widget-button label {{ font-size: 13px; font-weight: 600; }}
.theme-field {{ font-size: {H.theme_field_font_size}px; font-weight: 600; background: none; border: none;
  box-shadow: none; outline: none; min-height: 0; padding: 0; color: #FFFFFF; }}
.closed-box {{ background: rgba(0,0,0,0.8); border-radius: 16px; padding: 24px; }}
.volume-title {{ font-weight: 700; }}
"""


def _detach(widget):
    """Takes a kept-alive terminal out of its parent (an Overlay has no remove())."""
    parent = widget.get_parent()
    if isinstance(parent, Gtk.Overlay) and parent.get_child() is widget:
        parent.set_child(None)
    elif parent is not None:
        parent.remove(widget)


def _rgba(hex_color, alpha=1.0):
    c = Gdk.RGBA()
    c.parse(hex_color)
    c.alpha = alpha
    return c


def _rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


def _rounded(x, y, w, h, r):
    rr = Gsk.RoundedRect()
    rr.init_from_rect(_rect(x, y, w, h), r)   # its return value is unusable from Python
    return rr


def esc(text):
    return GLib.markup_escape_text(text or "")


def status_markup(session, fallback="", tokens=False, short=False):
    """"bosse  ·  42 min  ·  118k tokens", the status in its color."""
    if session is None:
        return f'<span foreground="{C.Colors.secondary_text}">{esc(fallback)}</span>'
    label = (C.SHORT_LABEL if short else C.LONG_LABEL)[session.status]
    details = f"  ·  {format_duration(session.started_at, time.time())}"
    if tokens:
        details += f"  ·  {format_tokens(session.context_tokens)}"
    return (f'<span foreground="{C.STATUS_COLOR[session.status]}">{label}</span>'
            f'<span foreground="{C.Colors.secondary_text}">{esc(details)}</span>')


def label(text="", css=None, markup=False, xalign=0.0, ellipsize=True):
    lab = Gtk.Label(xalign=xalign)
    if markup:
        lab.set_markup(text)
    else:
        lab.set_text(text)
    if css:
        for c in css.split():
            lab.add_css_class(c)
    if ellipsize:
        lab.set_ellipsize(Pango.EllipsizeMode.END)
        lab.set_single_line_mode(True)
    return lab


def pts_name(fd: int):
    """/dev/pts/N of a pty master (what the session's cube-hook reports as its tty)."""
    try:
        return os.ptsname(fd)
    except OSError:
        return None


# Project: a folder and its terminal

class HubProject:
    def __init__(self, folder: str, start_command: str, on_change):
        self.id = str(uuid.uuid4())
        self.folder = folder
        self.start_command = start_command
        self.on_change = on_change
        self.tty = None
        self.pid = None
        self.is_running = False
        self.has_been_started = False
        t = Vte.Terminal()
        font = Pango.FontDescription.from_string("Monospace")
        font.set_absolute_size(H.font_size * Pango.SCALE)
        t.set_font(font)
        t.set_colors(_rgba("#E6E6E6"), _rgba(C.Colors.card_background), None)
        t.set_scrollback_lines(10000)
        t.set_mouse_autohide(True)
        t.set_hexpand(True)
        t.set_vexpand(True)
        t.set_margin_start(H.terminal_padding)
        t.set_margin_end(H.terminal_padding)
        t.set_margin_top(H.terminal_padding // 2)
        t.set_margin_bottom(H.terminal_padding // 2)
        t.connect("child-exited", self._exited)
        # Starts once the terminal has its real size, so Claude draws itself at the right width.
        t.connect("map", lambda *a: GLib.idle_add(lambda: (self.start_if_needed(), False)[1]))
        self.terminal = t

    @property
    def name(self):
        return os.path.basename(self.folder.rstrip("/")) or self.folder

    def start_if_needed(self):
        if not self.has_been_started:
            self.has_been_started = True
            self._start(self.start_command)

    def restart(self, command="claude --continue"):
        """Starts again after the shell was closed (`exit`), resuming the last conversation."""
        if self.is_running:
            return
        if self.has_been_started:
            self.terminal.reset(True, True)
        self.has_been_started = True
        self._start(command)

    def stop(self):
        if self.is_running and self.pid:
            try:
                os.kill(self.pid, signal.SIGHUP)
            except OSError:
                pass

    def _start(self, command):
        # Your usual shell, as a login shell: it reads your settings, so `claude` and your
        # PATH are found like in your terminal.
        shell = os.environ.get("SHELL") or "/bin/bash"
        env = [f"{k}={v}" for k, v in os.environ.items() if k not in ("TERM", "COLORTERM", "TERM_PROGRAM")]
        env += ["TERM=xterm-256color", "COLORTERM=truecolor", "TERM_PROGRAM=CubeHub"]
        self.is_running = True

        def spawned(term, pid, error, *data):
            if error is not None or pid < 0:
                self.is_running = False
                self.on_change()
                return
            self.pid = pid
            pty = term.get_pty()
            self.tty = pts_name(pty.get_fd()) if pty else None
            term.feed_child((command + "\r").encode())
            self.on_change()

        self.terminal.spawn_async(Vte.PtyFlags.DEFAULT, self.folder, [shell, "-" + os.path.basename(shell)], env,
                                  GLib.SpawnFlags.FILE_AND_ARGV_ZERO, None, None, -1, None, spawned, None)

    def _exited(self, term, status):
        self.is_running = False
        self.tty = None
        self.pid = None
        self.on_change()


# Drawn boxes (card, tab, dashed card)

class CardBox(Gtk.Box):
    """A row card: black, rounded, 1 px outline; lit in its state's color when selected."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.selected = False
        self.hovered = False
        self.accent = None

    def do_snapshot(self, s):
        w, h = self.get_width(), self.get_height()
        r = H.row_corner_radius
        rr = _rounded(0, 0, w, h, r)
        accent = self.accent or "#FFFFFF"
        alpha = 1.0 if self.accent else 0.35
        if self.selected:
            s.append_outset_shadow(rr, _rgba(accent, H.selected_glow_opacity * alpha), 0, 0, 0, H.selected_glow_radius)
        bg = H.row_selected_background if self.selected else H.row_hover_background if self.hovered else C.Colors.card_background
        s.push_rounded_clip(rr)
        s.append_color(_rgba(bg), _rect(0, 0, w, h))
        s.pop()
        border = _rgba(accent, 0.85 * alpha) if self.selected else _rgba(C.Colors.card_border)
        s.append_border(rr, [1, 1, 1, 1], [border] * 4)
        Gtk.Box.do_snapshot(self, s)


class TabBox(Gtk.Box):
    """A theme's tab: tinted with its color, rounded on top (all around when folded)."""

    def __init__(self, color, is_open, lit, **kw):
        super().__init__(**kw)
        self.color, self.is_open, self.lit = color, is_open, lit

    def do_snapshot(self, s):
        w, h = self.get_width(), self.get_height()
        cr = s.append_cairo(_rect(0, 0, w, h))
        r = H.theme_tab_corner_radius
        b = 0 if self.is_open else r
        _uneven(cr, 0.5, 0.5, w - 1, h - (0 if self.is_open else 1), r, r, b, b)
        cr.set_source_rgba(*V.rgba(self.color, H.theme_tab_opacity + (H.drop_target_opacity if self.lit else 0)))
        cr.fill_preserve()
        cr.set_source_rgba(*V.rgba(self.color, H.theme_outline_opacity))
        cr.set_line_width(1)
        if self.is_open:   # no line at the bottom: it opens onto the panel
            cr.new_path()
            cr.move_to(0.5, h)
            cr.line_to(0.5, r)
            cr.arc(r, r, r - 0.5, math.pi, 1.5 * math.pi)
            cr.line_to(w - r, 0.5)
            cr.arc(w - r, r, r - 0.5, 1.5 * math.pi, 2 * math.pi)
            cr.line_to(w - 0.5, h)
        cr.stroke()
        Gtk.Box.do_snapshot(self, s)


def _uneven(cr, x, y, w, h, tl, tr, br, bl):
    cr.new_path()
    cr.move_to(x + tl, y)
    cr.line_to(x + w - tr, y)
    if tr:
        cr.arc(x + w - tr, y + tr, tr, -math.pi / 2, 0)
    cr.line_to(x + w, y + h - br)
    if br:
        cr.arc(x + w - br, y + h - br, br, 0, math.pi / 2)
    cr.line_to(x + bl, y + h)
    if bl:
        cr.arc(x + bl, y + h - bl, bl, math.pi / 2, math.pi)
    cr.line_to(x, y + tl)
    if tl:
        cr.arc(x + tl, y + tl, tl, math.pi, 1.5 * math.pi)
    cr.close_path()


class FieldBox(Gtk.Box):
    """The box where a theme's name is typed: dark, outlined in the theme's color."""

    def __init__(self, color):
        super().__init__()
        self.color = color

    def do_snapshot(self, s):
        w, h = self.get_width(), self.get_height()
        rr = _rounded(0, 0, w, h, H.theme_field_corner_radius)
        s.push_rounded_clip(rr)
        s.append_color(_rgba(H.row_hover_background), _rect(0, 0, w, h))
        s.pop()
        s.append_border(rr, [1] * 4, [_rgba(self.color, 0.6)] * 4)
        Gtk.Box.do_snapshot(self, s)


class DashedBox(Gtk.Box):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.hovered = False

    def do_snapshot(self, s):
        w, h = self.get_width(), self.get_height()
        cr = s.append_cairo(_rect(0, 0, w, h))
        color = "#FFFFFF" if self.hovered else C.Colors.secondary_text
        if self.hovered:
            V.rounded_rect(cr, 0, 0, w, h, H.row_corner_radius)
            cr.set_source_rgba(*V.rgba(H.row_hover_background))
            cr.fill()
        cr.set_dash(list(H.new_session_card_dash))
        cr.set_line_width(H.new_session_card_dash_width)
        cr.set_source_rgba(*V.rgba(color, 0.7 if self.hovered else H.new_session_card_opacity))
        V.rounded_rect(cr, 0.6, 0.6, w - 1.2, h - 1.2, H.row_corner_radius)
        cr.stroke()
        Gtk.Box.do_snapshot(self, s)


def hover(widget, on_change):
    m = Gtk.EventControllerMotion()
    m.connect("enter", lambda *a: on_change(True))
    m.connect("leave", lambda *a: on_change(False))
    widget.add_controller(m)


def clickable(widget, callback, button=1):
    g = Gtk.GestureClick(button=button)
    g.connect("released", lambda g, n, x, y: callback(x, y))
    widget.add_controller(g)
    return g


# The sortable list

class Element:
    """One thing of the list: a section title, "Vide", a card, or the new theme's field."""

    def __init__(self, eid, kind, section, widget):
        self.id, self.kind, self.section, self.widget = eid, kind, section, widget
        self.y = None          # shown position (animated)
        self.base = 0.0        # position in the layout, without the drag's shifts
        self.height = 0


class SortableList(Gtk.Widget):
    """Lays its elements top to bottom, slides them to their place (themes changing,
    another card dragged over), draws the themes' panels behind the cards, and lets
    the cards be dragged up or down (port of HubSidebar's reorderable/drop logic)."""

    def __init__(self, hub):
        super().__init__()
        self.hub = hub
        self.elements: list[Element] = []
        self.sections: list = []
        self.drag = None        # {"id", "places", "translation", "from"}
        self.lifted = None
        self._last_tick = None
        self._tick_id = 0
        self.set_overflow(Gtk.Overflow.VISIBLE)

    def set_elements(self, elements, sections):
        old = {e.id: e for e in self.elements}
        for e in self.elements:
            if e.id not in {n.id for n in elements} and e.widget.get_parent() is self:
                e.widget.unparent()
        for e in elements:
            prev = old.get(e.id)
            if prev is not None:
                e.y = prev.y
                if prev.widget is not e.widget and prev.widget.get_parent() is self:
                    prev.widget.unparent()
            if e.widget.get_parent() is None:
                e.widget.set_parent(self)
        self.elements = elements
        self.sections = sections
        self.queue_resize()

    def do_dispose(self):
        for e in self.elements:
            if e.widget.get_parent() is self:
                e.widget.unparent()
        self.elements = []

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            sizes = [e.widget.measure(orientation, -1) for e in self.elements]
            return max([s[0] for s in sizes] + [0]), max([s[1] for s in sizes] + [0]), -1, -1
        total = 0
        for e in self.elements:
            total += e.widget.measure(orientation, for_size)[1] + LIST_SPACING
        return total, total, -1, -1

    def do_size_allocate(self, width, height, baseline):
        y = 0.0
        for e in self.elements:
            e.height = e.widget.measure(Gtk.Orientation.VERTICAL, width)[1]
            e.base = y
            y += e.height + LIST_SPACING
        moving = False
        for e in self.elements:
            target = e.base + self.shift(e.id)
            if self.drag and e.id == self.drag["id"]:
                e.y = e.base + self.drag["translation"]
            elif e.y is None:
                e.y = target
            elif abs(e.y - target) > 0.3:
                moving = True
            else:
                e.y = target
            t = Gsk.Transform.new().translate(Graphene.Point().init(0, e.y))
            if self.drag and e.id == self.drag["id"] or e.id == self.lifted:
                cx, cy = width / 2, e.height / 2
                t = t.translate(Graphene.Point().init(cx, cy)).scale(H.drag_scale, H.drag_scale) \
                     .translate(Graphene.Point().init(-cx, -cy))
            e.widget.allocate(width, e.height, -1, t)
        if moving:
            self._animate()

    def _animate(self):
        if self._tick_id:
            return
        self._last_tick = None

        def tick(widget, clock):
            now = clock.get_frame_time() / 1e6
            dt = 1 / 60 if self._last_tick is None else min(0.05, now - self._last_tick)
            self._last_tick = now
            duration = H.reorder_animation_duration if self.drag else H.theme_animation_duration
            k = 1 - math.exp(-dt / (duration / 4))
            moving = False
            for e in self.elements:
                target = e.base + self.shift(e.id)
                if self.drag and e.id == self.drag["id"]:
                    continue
                if e.y is not None and abs(e.y - target) > 0.3:
                    e.y += (target - e.y) * k
                    moving = True
            self.queue_allocate()
            self.queue_draw()
            if not moving:
                self._tick_id = 0
                if self.lifted:
                    self.lifted = None
                    self.queue_allocate()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        self._tick_id = self.add_tick_callback(tick)

    def do_snapshot(self, s):
        # Each open theme's cards sit on a panel tinted with its color, under its tab.
        width = self.get_width()
        target = self.drop_target()
        for panel in self.panels():
            top, bottom, color, sid = panel
            x0 = CARD_LEADING
            w = width - x0
            cr = s.append_cairo(_rect(x0 - 1, top - 1, w + 2, bottom - top + 2))
            r = H.theme_panel_corner_radius
            _uneven(cr, x0 + 0.5, top + 0.5, w - 1, bottom - top - 1, 0, r, r, r)
            lit = H.drop_target_opacity / 2 if target == sid else 0
            cr.set_source_rgba(*V.rgba(color, H.theme_panel_opacity + lit))
            cr.fill_preserve()
            cr.set_source_rgba(*V.rgba(color, H.theme_outline_opacity))
            cr.set_line_width(1)
            cr.stroke()
        top_ids = {self.drag["id"]} if self.drag else set()
        if self.lifted:
            top_ids.add(self.lifted)
        for e in self.elements:
            if e.id not in top_ids:
                self.snapshot_child(e.widget, s)
        for e in self.elements:
            if e.id in top_ids:
                # Lifted card: a shadow under it while it is dragged or settles.
                if e.y is not None:
                    card = e.widget.card if hasattr(e.widget, "card") else e.widget
                    ok, bounds = card.compute_bounds(self)
                    if ok:
                        rr = _rounded(bounds.get_x(), bounds.get_y() + 4, bounds.get_width(), bounds.get_height(),
                                      H.row_corner_radius)
                        s.append_outset_shadow(rr, _rgba("#000000", H.drag_shadow_opacity), 0, 0, 0,
                                               H.drag_shadow_radius)
                self.snapshot_child(e.widget, s)

    def panels(self):
        """(top, bottom, color, section id) of every open theme's panel."""
        result = []
        for number, sec in enumerate(self.sections):
            if sec.collapsed or not sec.theme:
                continue
            header = self._el(f"header-{sec.id}")
            if not header or header.y is None:
                continue
            top = header.y + header.height
            bottom = top
            for e in self.elements:
                if e.section == number and e.kind in ("card", "empty") and not (self.drag and e.id == self.drag["id"]):
                    if e.y is not None:
                        bottom = max(bottom, e.y + e.height)
            if self.drag:
                dest = self.destination()
                count = self.insertion()
                gap = self.top_after(count) if count is not None else None
                dragged = self._el(self.drag["id"])
                if dest and dest[0] == number and gap is not None and dragged:
                    bottom = max(bottom, gap + dragged.height)
            result.append((top, bottom + H.theme_panel_bottom_padding, M.theme_color(sec.theme), sec.id))
        return result

    def _el(self, eid):
        return next((e for e in self.elements if e.id == eid), None)

    # Dragging (positions measured at the drag's start; the list does not change meanwhile)

    def begin_drag(self, eid):
        places = [(e.id, e.kind, e.section) for e in self.elements if e.kind in ("header", "empty", "card")]
        index = next((i for i, p in enumerate(places) if p[0] == eid), None)
        if index is None:
            return
        self.drag = {"id": eid, "places": places, "translation": 0.0, "from": index,
                     "frames": {e.id: (e.base, e.base + e.height) for e in self.elements}}
        self.queue_allocate()

    def update_drag(self, translation):
        if not self.drag:
            return
        frame = self.drag["frames"][self.drag["id"]]
        n = len(self.drag["places"])
        high, low = self.top_after(1), self.top_after(n - 1)
        if high is not None and low is not None:
            translation = min(max(translation, high - frame[0]), low - frame[0])
        self.drag["translation"] = translation
        self.queue_allocate()
        self.queue_draw()
        self._animate()

    def end_drag(self):
        drag = self.drag
        if not drag:
            return
        dest = self.destination()
        dragged = self._el(drag["id"])
        if dragged:
            dragged.y = dragged.base + drag["translation"]
        self.lifted = drag["id"]
        self.drag = None
        if dest:
            plan = M.plan_drop(self.sections, drag["id"].removeprefix("row-"), dest[0], dest[1])
            if plan:
                self.hub.apply_drop(plan, dest[0] != self._section_of(drag["id"]))
        self.queue_allocate()
        self._animate()

    def _section_of(self, eid):
        e = self._el(eid)
        return e.section if e else None

    def top_after(self, count):
        d = self.drag
        if not d:
            return None
        places, frm, frames = d["places"], d["from"], d["frames"]
        if not 1 <= count < len(places):
            return None
        previous = count - 1 if count - 1 < frm else count
        dragged = frames[d["id"]]
        frame = frames.get(places[previous][0])
        if frame is None:
            return None
        slot = dragged[1] - dragged[0] + LIST_SPACING
        return frame[1] - (slot if previous > frm else 0) + LIST_SPACING

    def insertion(self):
        d = self.drag
        if not d or len(d["places"]) < 2:
            return None
        top = d["frames"][d["id"]][0] + d["translation"]
        return min(range(1, len(d["places"])), key=lambda c: abs((self.top_after(c) or 1e9) - top))

    def destination(self):
        """(section, index among its other cards) where the dragged card lands."""
        d = self.drag
        count = self.insertion()
        if count is None:
            return None
        frm = d["from"]
        pid, kind, section = d["places"][count - 1 if count - 1 < frm else count]
        sec = self.sections[section]
        cards = [f"row-{it.id}" for it in sec.items if f"row-{it.id}" != d["id"]]
        if kind == "header":
            return section, (len(cards) if sec.collapsed else 0)
        if kind == "empty":
            return section, 0
        return section, (cards.index(pid) if pid in cards else len(cards) - 1) + 1

    def drop_target(self):
        if not self.drag:
            return None
        dest = self.destination()
        frm = self._section_of(self.drag["id"])
        if not dest or dest[0] == frm:
            return None
        return self.sections[dest[0]].id

    def shift(self, eid):
        """How far a card moves to make room for the dragged one."""
        d = self.drag
        if not d or eid == d["id"]:
            return 0
        count = self.insertion()
        index = next((i for i, p in enumerate(d["places"]) if p[0] == eid), None)
        if count is None or index is None:
            return 0
        frm = d["from"]
        f = d["frames"][d["id"]]
        slot = f[1] - f[0] + LIST_SPACING
        other = index - 1 if index > frm else index
        if index > frm and other < count:
            return -slot
        if index < frm and other >= count:
            return slot
        return 0


# The Hub

class Hub:
    def __init__(self, app):
        self.app = app
        self.board = app.board
        self.themes = M.Themes()
        self.order = M.Order()
        self.projects: list[HubProject] = []
        self.selection = None          # ("project", id) | ("session", id)
        self.is_demo = False
        self.demo = []
        self._before_demo = None
        self.theme_edit = None         # ("new", assign_key) | ("rename", theme id)
        self.window = None
        self._rows = {}
        for folder in prefs.get("hubProjectFolders"):
            if os.path.isdir(folder):
                self.projects.append(HubProject(folder, "claude --continue", self.refresh))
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
        real = os.path.realpath(folder)
        return next((p for p in self.projects if os.path.realpath(p.folder) == real), None)

    def project_for_pid(self, pid):
        """The project whose terminal runs this process (Telegram remote typing)."""
        chain = set(terminal.ancestors(pid)) if pid else set()
        return next((p for p in self.projects if p.pid in chain), None)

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
            self._make_window()
        self.refresh()
        self.window.present()

    def open(self, session):
        """Opens a session from the widget or the menu: its project, or its page."""
        p = self.project_for_tty(session.tty) if session else None
        if p:
            self.show(p)
        else:
            if session:
                self._select(("session", session.id))
            self.show()

    def open_folder(self, folder, command="claude"):
        existing = self.project_for_folder(folder)
        if existing:
            self._select(("project", existing.id))
            return existing
        p = HubProject(folder, command, self.refresh)
        self.projects.append(p)
        self._select(("project", p.id))
        self._save()
        return p

    def resume(self, session_id, folder):
        command = f"claude --resume {session_id}"
        existing = self.project_for_folder(folder)
        if existing and not existing.is_running:
            existing.restart(command)
            self._select(("project", existing.id))
            return existing
        p = HubProject(folder, command, self.refresh)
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
        dialog = Gtk.FileDialog(title="Choisis le dossier du projet", accept_label="Lancer Claude ici")

        def done(d, res):
            try:
                folder = d.select_folder_finish(res)
            except GLib.Error:
                return
            if folder and folder.get_path():
                self.open_folder(folder.get_path())
                self.refresh()
        dialog.select_folder(self.window, None, done)

    def bring_into_hub(self, session):
        """Moves a session running in a terminal into the Hub: Claude is closed there, then
        the same conversation resumes here. Only once Claude has finished its answer."""
        if not self.can_bring(session) or not re.fullmatch(r"[A-Za-z0-9-]+", session.id) or not is_claude_code(session.pid):
            return
        try:
            os.kill(session.pid, signal.SIGTERM)
        except OSError:
            return
        tries = [0]

        def wait():
            # Wait for Claude to quit (at most 3 s), so both never write the same conversation.
            try:
                os.kill(session.pid, 0)
                alive = True
            except OSError:
                alive = False
            tries[0] += 1
            if alive and tries[0] < 30:
                return True
            self.resume(session.id, session.folder)
            self.show()
            return False
        GLib.timeout_add(100, wait)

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

    def confirm_quit(self, quit_now):
        """Quitting stops the Claude sessions running in the Hub: ask first."""
        dialog = Gtk.AlertDialog(message="Quitter Cube Hub ?",
                                 detail="Les sessions Claude ouvertes dans le Cube Hub vont s'arrêter. Tu pourras "
                                        "reprendre leurs conversations en rouvrant l'app.",
                                 buttons=["Annuler", "Quitter"], cancel_button=0, default_button=1)

        def done(d, res):
            try:
                if d.choose_finish(res) == 1:
                    for p in self.projects:
                        p.stop()
                    quit_now()
            except GLib.Error:
                pass
        dialog.choose(self.window if self.window and self.window.get_visible() else None, None, done)

    # Selection

    def _select(self, selection):
        self.selection = selection
        # The session shown comes to the front of the widget.
        sid = None
        if selection and selection[0] == "session":
            sid = selection[1]
        elif selection:
            p = next((p for p in self.projects if p.id == selection[1]), None)
            s = self.board.session_on_tty(p.tty) if p else None
            sid = s.id if s else None
        if sid and not self.is_demo:
            GLib.idle_add(lambda: (self.board.activate(sid), False)[1])
        self.refresh()

    def _outside(self):
        return [s for s in self.board.sessions if self.project_for_tty(s.tty) is None]

    def _sections(self):
        if self.is_demo:
            items = [M.Item("session", s) for s in self.demo]
        else:
            items = [M.Item("project", p) for p in self.projects] + [M.Item("session", s) for s in self._outside()]
        return M.sections(items, self.themes, self.order)

    def _reveal_selection(self):
        for sec in self._sections():
            for it in sec.items:
                if it.selection == self.selection:
                    self.themes.reveal(it.key)
                    return

    def _move_selection(self, step):
        items = [it.selection for sec in self._sections() if not sec.collapsed for it in sec.items]
        if not items:
            return
        index = items.index(self.selection) if self.selection in items else 0
        self._select(items[(index + step) % len(items)])

    def _save(self):
        folders = []
        for p in self.projects:
            if p.folder not in folders:
                folders.append(p.folder)
        prefs.set("hubProjectFolders", folders)

    def apply_drop(self, plan, changes_theme):
        if changes_theme:
            moved = [k for k in plan.keys if self.themes.theme_id(k) != plan.theme_id]
            for k in moved:
                self.themes.set_theme(plan.theme_id, k)
        self.order.set(plan.keys)
        GLib.idle_add(lambda: (self.refresh(), False)[1])

    # Window

    def _make_window(self):
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        win = Gtk.ApplicationWindow(application=self.app, title="Cube Hub")
        win.add_css_class("cubehub")
        w, h = prefs.get("hubWindowSize")
        win.set_default_size(w, h)
        win.set_hide_on_close(True)   # projects keep running when the window is closed
        win.connect("close-request", self._remember_size)
        self.window = win
        self._actions(win)

        header = Gtk.HeaderBar()
        new = Gtk.Button(child=V.Icon(V.plus_icon, 16, "#FFFFFF"), tooltip_text="Nouvelle session Claude (Ctrl+Maj+N)")
        new.add_css_class("toolbar-button")
        new.connect("clicked", lambda *a: self.new_project())
        header.pack_start(new)
        header.set_title_widget(label("Cube Hub", "title"))
        settings = Gtk.Button(child=V.Icon(V.gear_icon, 18, "#FFFFFF"), tooltip_text="Réglages (Ctrl+,)")
        settings.add_css_class("toolbar-button")
        settings.connect("clicked", lambda *a: self.app.dbus_OpenSettings(""))
        header.pack_end(settings)
        self.volume_button = self._volume_button()
        header.pack_end(self.volume_button)
        self.widget_button = self._widget_button()
        header.pack_end(self.widget_button)
        win.set_titlebar(header)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, shrink_start_child=False, resize_start_child=False)
        paned.set_position(H.sidebar_width)
        # Sidebar: the list, and "+ Thème" always visible at the bottom.
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        side.add_css_class("sidebar")
        side.set_size_request(220, -1)
        self.list = SortableList(self)
        self.list.set_margin_start(H.sidebar_padding)
        self.list.set_margin_end(H.sidebar_padding)
        self.list.set_margin_top(H.sidebar_padding)
        self.list.set_margin_bottom(H.sidebar_padding)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.list)
        scroll.set_overlay_scrolling(True)
        clickable(scroll, lambda x, y: self._popup(scroll, x, y, self._list_menu()), button=3)
        side.append(scroll)
        bar = Gtk.Box()
        bar.add_css_class("add-theme-bar")
        add = Gtk.Button(tooltip_text="Créer un nouveau thème pour ranger les sessions")
        add.add_css_class("add-theme")
        box = Gtk.Box(spacing=6)
        box.append(V.Icon(V.plus_icon, 11, C.Colors.secondary_text))
        box.append(Gtk.Label(label="Thème"))
        add.set_child(box)
        add.connect("clicked", lambda *a: self._start_theme_edit(("new", None)))
        bar.append(add)
        side.append(bar)
        paned.set_start_child(side)
        self.detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.detail.add_css_class("detail")
        paned.set_end_child(self.detail)
        win.set_child(paned)

    def _remember_size(self, win):
        prefs.set("hubWindowSize", [win.get_width(), win.get_height()])
        return False

    def _actions(self, win):
        def act(name, cb, param=True):
            a = Gio.SimpleAction.new(name, GLib.VariantType.new("s") if param else None)
            a.connect("activate", lambda a, v: cb(v.unpack() if v is not None else None))
            win.add_action(a)

        act("new", lambda v: self.new_project(), False)
        act("new-theme", lambda key: self._start_theme_edit(("new", key or None)))
        act("open-terminal", lambda folder: terminal.open_in(folder))
        act("close", lambda pid: self._with_project(pid, self.close_project))
        act("close-selected", lambda v: self.selection and self.selection[0] == "project"
            and self._with_project(self.selection[1], self.close_project), False)
        act("bring", lambda sid: self._with_session(sid, self.bring_into_hub))
        act("show-terminal", lambda sid: self._with_session(sid, lambda s: terminal.focus(s.pid)))
        act("set-theme", lambda arg: self._set_theme(*arg.split("\x1f")))
        act("tg", lambda folder: self.app.dbus_ToggleTelegramProject(folder))
        act("remote", lambda folder: self.app.dbus_ToggleRemoteProject(folder))
        act("rename-theme", lambda tid: self._start_theme_edit(("rename", tid)))
        act("color-theme", lambda arg: (self.themes.set_color(arg.split("\x1f")[0], int(arg.split("\x1f")[1])),
                                         self.refresh()))
        act("move-theme", lambda arg: (self.themes.move(arg.split("\x1f")[0], int(arg.split("\x1f")[1])),
                                        self.refresh()))
        act("delete-theme", lambda tid: (self.themes.delete(tid), self.refresh()))
        act("next", lambda v: self._move_selection(1), False)
        act("previous", lambda v: self._move_selection(-1), False)
        act("settings", lambda v: self.app.dbus_OpenSettings(""), False)
        act("quit", lambda v: self.app.dbus_Quit(), False)
        act("copy", lambda v: self._terminal_do("copy"), False)
        act("paste", lambda v: self._terminal_do("paste"), False)
        accels = {"win.new": ["<Control><Shift>n"], "win.close-selected": ["<Control><Shift>w"],
                  "win.next": ["<Control><Shift>Page_Down"], "win.previous": ["<Control><Shift>Page_Up"],
                  "win.settings": ["<Control>comma"], "win.quit": ["<Control><Shift>q"],
                  "win.copy": ["<Control><Shift>c"], "win.paste": ["<Control><Shift>v"]}
        for name, keys in accels.items():
            self.app.set_accels_for_action(name, keys)

    def _terminal_do(self, what):
        p = self._selected_project()
        if p:
            if what == "copy":
                p.terminal.copy_clipboard_format(Vte.Format.TEXT)
            else:
                p.terminal.paste_clipboard()

    def _with_project(self, pid, fn):
        p = next((p for p in self.projects if p.id == pid), None)
        if p:
            fn(p)
        return True

    def _with_session(self, sid, fn):
        s = next((s for s in self.board.sessions if s.id == sid), None)
        if s:
            fn(s)

    def _set_theme(self, key, tid):
        self.themes.set_theme(tid or None, key)
        self.refresh()

    def _selected_project(self):
        if self.selection and self.selection[0] == "project":
            return next((p for p in self.projects if p.id == self.selection[1]), None)
        return None

    # Toolbar

    def _widget_button(self):
        b = Gtk.Button()
        b.add_css_class("toolbar-button")
        b.add_css_class("widget-button")
        box = Gtk.Box(spacing=7)
        b._icon = V.Icon(V.stack_icon(True), 18)
        b._label = Gtk.Label(label="Widget")
        box.append(b._icon)
        box.append(b._label)
        b.set_child(box)
        # Same setting as "Afficher le widget": white = shown, grey = hidden.
        b.connect("clicked", lambda *a: prefs.set("widgetVisible", not prefs.get("widgetVisible")))
        return b

    def _update_widget_button(self):
        on = bool(prefs.get("widgetVisible"))
        b = self.widget_button
        color = H.widget_button_on_color if on else H.widget_button_off_color
        b._icon.paint = V.stack_icon(on)
        b._icon.set_color(color)
        b._label.set_markup(f'<span foreground="{color}">Widget</span>')
        b.set_tooltip_text(("Le widget est affiché : clic pour le masquer" if on
                            else "Le widget est masqué : clic pour l'afficher") + f" ({C.Window.toggle_hotkey_label})")

    def _volume_button(self):
        b = Gtk.MenuButton(tooltip_text="Volume des sons du cube")
        b.add_css_class("toolbar-button")
        b._icon = V.Icon(V.speaker_icon(3), 18, "#FFFFFF")
        b.set_child(b._icon)
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=14, margin_end=14,
                      margin_top=14, margin_bottom=14)
        box.set_size_request(H.volume_popover_width - 28, -1)
        top = Gtk.Box()
        top.append(label("Volume des sons", "volume-title"))
        top.append(Gtk.Box(hexpand=True))
        b._percent = label("", "caption")
        top.append(b._percent)
        box.append(top)
        row = Gtk.Box(spacing=6)
        row.append(V.Icon(V.speaker_icon(0 + 1), 14, C.Colors.secondary_text))
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        scale.set_draw_value(False)
        scale.set_hexpand(True)
        scale.set_value(sound.master())
        scale.connect("value-changed", lambda s: (prefs.set("soundMasterVolume", round(s.get_value(), 2)),
                                                  self._update_volume_button()))
        # Once released, a sound at the new volume (even if the sounds are off).
        release = Gtk.GestureClick()
        release.connect("released", lambda *a: sound.preview("fini", sound.volume("fini") * sound.master()))
        scale.add_controller(release)
        row.append(scale)
        row.append(V.Icon(V.speaker_icon(3), 14, C.Colors.secondary_text))
        box.append(row)
        box.append(Gtk.Separator())
        sw_row = Gtk.Box()
        sw_row.append(label("Sons de l'app"))
        sw_row.append(Gtk.Box(hexpand=True))
        sw = Gtk.Switch(active=sound.is_on())
        sw.connect("notify::active", lambda s, p: prefs.set("soundsEnabled", s.get_active()))
        sw_row.append(sw)
        box.append(sw_row)
        b._scale, b._switch = scale, sw
        pop.set_child(box)
        b.set_popover(pop)
        return b

    def _update_volume_button(self):
        b = self.volume_button
        v = sound.master()
        waves = 0 if not sound.is_on() or v <= 0 else 1 + sum(1 for t in H.volume_icon_thresholds if v >= t)
        b._icon.paint = V.speaker_icon(waves)
        b._icon.queue_draw()
        b._percent.set_text(f"{round(v * 100)} %")
        if abs(b._scale.get_value() - v) > 0.005:
            b._scale.set_value(v)
        if b._switch.get_active() != sound.is_on():
            b._switch.set_active(sound.is_on())

    # Refresh (called on every change of the sessions, projects or settings)

    def refresh(self):
        if self.window is None:
            return
        self._update_widget_button()
        self._update_volume_button()
        self._refresh_list()
        self._refresh_detail()

    def _refresh_list(self):
        if self.list.drag:
            return   # the list does not change under the mouse
        secs = self._sections()
        themed = bool(self.themes.themes)
        elements = []
        position = 0
        new_theme = self.theme_edit and self.theme_edit[0] == "new"
        lit = self.list.drop_target()
        if not self.themes.themes and all(not s.items for s in secs):
            if new_theme:
                elements.append(Element("field", "field", -1, self._theme_field(self._new_theme_color())))
        else:
            for number, sec in enumerate(secs):
                if sec.theme is None and new_theme:
                    elements.append(Element("field", "field", -1, self._theme_field(self._new_theme_color())))
                if sec.theme and self.theme_edit == ("rename", sec.theme["id"]):
                    elements.append(Element(f"header-{sec.id}", "header", number,
                                            self._theme_field(M.theme_color(sec.theme))))
                else:
                    elements.append(Element(f"header-{sec.id}", "header", number,
                                            self._section_header(sec, lit == sec.id)))
                if sec.collapsed:
                    continue
                if not sec.items:
                    elements.append(Element(f"empty-{sec.id}", "empty", number, self._empty_line(bool(sec.theme))))
                for it in sec.items:
                    position += 1
                    elements.append(Element(f"row-{it.id}", "card", number, self._row(it, position, themed)))
            if not any(s.theme is None for s in secs) and new_theme:
                elements.append(Element("field", "field", -1, self._theme_field(self._new_theme_color())))
        card = self._new_session_card()
        elements.append(Element("new-session", "new", -1, card))
        self.list.set_elements(elements, secs)

    def _new_theme_color(self):
        return H.theme_colors[len(self.themes.themes) % len(H.theme_colors)]

    def _section_header(self, sec, lit):
        title = sec.theme["name"] if sec.theme else ("Sessions" if not self.themes.themes else "Sans thème")
        color = M.theme_color(sec.theme) if sec.theme else ("#FFFFFF" if lit else C.Colors.secondary_text)
        inner = Gtk.Box(spacing=6)
        if sec.theme:
            inner.append(_dot(color, H.theme_dot_size))
        inner.append(label(f'<span foreground="{color}">{esc(title.upper())}</span>', "section-title", markup=True,
                           ellipsize=False))
        inner.append(label(str(len(sec.items)), "section-count", ellipsize=False))
        chevron = V.Icon(V.chevron_icon, H.section_title_font_size - 1, "#7D7D82")
        if sec.collapsed:   # pointing right when folded
            chevron.paint = lambda cr, s: (cr.translate(s, 0), cr.rotate(math.pi / 2), V.chevron_icon(cr, s))
        inner.append(chevron)
        if sec.theme:
            tab = TabBox(M.theme_color(sec.theme), not sec.collapsed, lit)
            inner.set_margin_start(H.theme_tab_horizontal_padding)
            inner.set_margin_end(H.theme_tab_horizontal_padding)
            inner.set_margin_top(H.theme_tab_vertical_padding)
            inner.set_margin_bottom(H.theme_tab_vertical_padding)
            tab.append(inner)
            wrap = Gtk.Box()
            wrap.append(tab)
        else:
            wrap = Gtk.Box()
            inner.set_margin_start(4)
            wrap.append(inner)
        wrap.set_margin_top(H.theme_header_top_padding)
        wrap.set_margin_start(CARD_LEADING)
        clickable(wrap, lambda x, y: (self.themes.toggle_collapsed(sec.theme["id"] if sec.theme else None),
                                      self.refresh()))
        clickable(wrap, lambda x, y: self._popup(wrap, x, y, self._section_menu(sec)), button=3)
        return wrap

    def _empty_line(self, themed):
        lab = label("Vide · glisse une session ici", "empty-line")
        lab.set_margin_start(CARD_LEADING + 4 + (H.theme_panel_inset if themed else 0))
        return lab

    def _theme_field(self, color):
        box = FieldBox(color)
        box.set_margin_top(H.theme_header_top_padding)
        box.set_margin_start(CARD_LEADING)
        entry = Gtk.Entry(placeholder_text="Nom du thème (Freelance, Projet perso…)", hexpand=True)
        entry.add_css_class("theme-field")
        if self.theme_edit and self.theme_edit[0] == "rename":
            entry.set_text(self.themes.get(self.theme_edit[1])["name"])
        inner = Gtk.Box(spacing=6, margin_start=8, margin_end=8, margin_top=5, margin_bottom=5, hexpand=True)
        inner.append(_dot(color, H.theme_dot_size))
        inner.append(entry)
        box.append(inner)
        edit = self.theme_edit
        entry.connect("activate", lambda e: self._commit_theme_edit(e.get_text()))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda c, k, code, st: self._cancel_theme_edit() if k == Gdk.KEY_Escape else False)
        entry.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *a: self.theme_edit == edit and self._commit_theme_edit(entry.get_text()))
        entry.add_controller(focus)
        GLib.idle_add(lambda: (entry.grab_focus(), False)[1])
        return box

    def _start_theme_edit(self, edit):
        self.theme_edit = edit
        self.refresh()

    def _commit_theme_edit(self, text):
        edit, self.theme_edit = self.theme_edit, None
        name = text.strip()
        if edit and name:
            if edit[0] == "new":
                tid = self.themes.add(name)
                if edit[1]:
                    self.themes.set_theme(tid, edit[1])
            else:
                self.themes.rename(edit[1], name)
        GLib.idle_add(lambda: (self.refresh(), False)[1])

    def _cancel_theme_edit(self):
        self.theme_edit = None
        GLib.idle_add(lambda: (self.refresh(), False)[1])
        return True

    def _new_session_card(self):
        card = DashedBox(spacing=10)
        card.set_margin_start(CARD_LEADING)
        card.set_margin_top(H.new_session_card_top_padding)
        inner_cube = Gtk.DrawingArea(content_width=H.row_cube_size, content_height=H.row_cube_size)

        def draw(a, cr, w, h):
            color = "#FFFFFF" if card.hovered else C.Colors.secondary_text
            s = H.new_session_cube_size
            x, y = (w - s) / 2, (h - s) / 2
            cr.set_source_rgba(*V.rgba(color, 1 if card.hovered else H.new_session_card_opacity))
            cr.set_dash(list(H.new_session_card_dash))
            cr.set_line_width(H.new_session_card_dash_width)
            V.rounded_rect(cr, x + .6, y + .6, s - 1.2, s - 1.2, H.new_session_cube_corner_radius)
            cr.stroke()
            cr.set_dash([])
            cr.translate(w / 2 - 7, h / 2 - 7)
            V.plus_icon(cr, 14)
        inner_cube.set_draw_func(draw)
        card.append(inner_cube)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        name = label("Nouveau cube", "row-name")
        detail = label("Choisir un dossier pour y lancer Claude", "row-detail")
        texts.append(name)
        texts.append(detail)
        card.append(texts)
        card.set_tooltip_text("Nouvelle session Claude (Ctrl+Maj+N)")

        def on_hover(h):
            card.hovered = h
            op = 1 if h else H.new_session_card_opacity
            color = "#FFFFFF" if h else C.Colors.secondary_text
            name.set_markup(f'<span foreground="{color}">Nouveau cube</span>')
            detail.set_markup(f'<span foreground="{color}">Choisir un dossier pour y lancer Claude</span>')
            texts.set_opacity(op)
            card.queue_draw()
            inner_cube.queue_draw()
        on_hover(False)
        hover(card, on_hover)
        clickable(card, lambda x, y: self.new_project())
        wrap = Gtk.Box()
        card.set_hexpand(True)
        inner_cube.set_margin_start(10)
        inner_cube.set_margin_top(8)
        inner_cube.set_margin_bottom(8)
        wrap.append(card)
        return wrap

    def _row(self, item, position, themed):
        """A card of the list, with its place number on the left."""
        if item.kind == "project":
            p = item.obj
            session = self.board.session_on_tty(p.tty)
            name, folder = p.name, p.folder
            fallback = "terminal ouvert" if p.is_running else "fermé"
            in_terminal = False
        else:
            session = item.obj
            name, folder, fallback = session.project_name, session.folder, ""
            in_terminal = not self.is_demo
        selected = self.selection == item.selection
        outer = Gtk.Box(spacing=H.position_to_card_spacing)
        num = label(str(position), "position", xalign=1.0, ellipsize=False)
        num.set_size_request(H.position_width, -1)
        outer.append(num)
        card = CardBox(spacing=10, hexpand=True)
        card.selected = selected
        card.accent = C.STATUS_COLOR.get(session.status) if session else None
        card.set_margin_start(H.theme_panel_inset if themed else 0)
        card.set_margin_end(H.theme_panel_inset if themed else 0)
        phase = (zlib.crc32(name.encode()) % 1000) / 100
        cube = V.HubCube(H.row_cube_size, phase)
        cube.set_mood(session.status if session else None)
        cube.set_margin_start(10)
        cube.set_margin_top(8)
        cube.set_margin_bottom(8)
        cube.set_valign(Gtk.Align.CENTER)
        card.append(cube)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        texts.set_margin_top(8)
        texts.set_margin_bottom(8)
        top = Gtk.Box(spacing=5)
        top.append(label(name, "row-name"))
        if in_terminal:
            tag = label("Terminal", "terminal-tag", ellipsize=False)
            tag.set_valign(Gtk.Align.CENTER)
            top.append(tag)
        texts.append(top)
        texts.append(label(status_markup(session, fallback, short=True), "row-detail", markup=True))
        if session and session.current_task:
            texts.append(label(session.current_task, "row-detail"))
        card.append(texts)
        icons = self._telegram_icons(folder, selected) if folder else None
        if icons:
            icons.set_valign(Gtk.Align.START)
            icons.set_margin_top(8)
            icons.set_margin_end(10)
            card.append(icons)
        else:
            texts.set_margin_end(10)
        outer.append(card)
        outer.card = card

        def on_hover(h):
            card.hovered = h
            card.queue_draw()
            if icons:
                icons.revealed = h or selected
                icons.update()
        hover(card, on_hover)
        clickable(card, lambda x, y: self._select(item.selection))
        clickable(card, lambda x, y: self._popup(card, x, y, self._row_menu(item)), button=3)
        drag = Gtk.GestureDrag()
        eid = f"row-{item.id}"
        state = {"started": False}

        def update(g, dx, dy):
            if not state["started"] and math.hypot(dx, dy) >= H.drag_start_distance:
                state["started"] = True
                g.set_state(Gtk.EventSequenceState.CLAIMED)
                self.list.begin_drag(eid)
            if state["started"]:
                self.list.update_drag(dy)

        def end(g, dx, dy):
            if state["started"]:
                state["started"] = False
                self.list.end_drag()
        drag.connect("drag-update", update)
        drag.connect("drag-end", end)
        card.add_controller(drag)
        tooltip = [name]
        if session:
            tooltip += [C.LONG_LABEL[session.status], format_duration(session.started_at, time.time())]
            if session.current_task:
                tooltip.append(session.current_task)
        elif fallback:
            tooltip.append(fallback)
        if in_terminal:
            tooltip.append("dans un terminal")
        card.set_tooltip_text(" · ".join(tooltip))
        return outer

    def _telegram_icons(self, folder, selected):
        """The reply arrow and the bell (shown only when on, until the card is hovered)."""
        tg = self.app.telegram_state()
        if not tg["enabled"]:
            return None
        box = Gtk.Box(spacing=2)
        box.revealed = selected
        size = C.Telegram.bell_size
        bell_on = tg["projects"].get(folder, tg["onForNew"])
        reply_on = folder in tg["remoteProjects"]
        icons = []
        if tg["remoteEnabled"]:
            icons.append(("reply", reply_on, "win.remote"))
        icons.append(("bell", bell_on, "win.tg"))
        widgets = []
        for kind, on, action in icons:
            paint = (lambda cr, s, on=on: V.draw_bell(cr, 0, 0, s, on)) if kind == "bell" else \
                (lambda cr, s, on=on: V.draw_reply(cr, s * .05, s * .05, s * .9, on))
            icon = V.Icon(paint, size)
            hit = Gtk.Box()
            hit.set_size_request(int(size * C.Telegram.bell_hit_scale), int(size * C.Telegram.bell_hit_scale))
            icon.set_halign(Gtk.Align.CENTER)
            icon.set_valign(Gtk.Align.CENTER)
            icon.set_hexpand(True)
            hit.append(icon)
            hit.on = on
            hit.hovered = False
            g = Gtk.GestureClick()
            g.connect("pressed", lambda g, *a: g.set_state(Gtk.EventSequenceState.CLAIMED))
            g.connect("released", lambda g, n, x, y, a=action: self.window.activate_action(a, GLib.Variant("s", folder)))
            hit.add_controller(g)
            hover(hit, lambda h, hit=hit: (setattr(hit, "hovered", h), box.update()))
            if kind == "bell":
                hit.set_tooltip_text("Notifications Telegram pour ce projet")
            else:
                hit.set_tooltip_text("Répondre depuis Telegram à ce projet")
            widgets.append((hit, icon))
            box.append(hit)

        def update():
            for hit, icon in widgets:
                hit.set_opacity(1 if (hit.on or box.revealed) else 0)
                icon.set_color(C.Telegram.bell_on_color if hit.on else
                               C.Telegram.bell_hover_color if hit.hovered else C.Telegram.bell_color)
        box.update = update
        update()
        return box

    # Context menus

    def _popup(self, widget, x, y, menu):
        # Parented to the window's content, not the card: a menu action rebuilds the list,
        # and a popover whose parent is destroyed crashes GTK.
        anchor = self.window.get_child()
        ok, pt = widget.compute_point(anchor, Graphene.Point().init(x, y))
        if ok:
            x, y = pt.x, pt.y
        pop = Gtk.PopoverMenu.new_from_model(menu)
        pop.set_parent(anchor)
        pop.set_has_arrow(False)
        pop.set_halign(Gtk.Align.START)
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
        pop.set_pointing_to(r)
        pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.unparent(), False)[1]))
        pop.popup()

    def _list_menu(self):
        m = Gio.Menu()
        m.append("Nouvelle session…", "win.new")
        m.append("Nouveau thème…", "win.new-theme('')")
        return m

    def _theme_menu(self, key):
        """"Thème ▸": the themes (the card's own checked), "Sans thème", "Nouveau thème…"."""
        current = self.themes.theme_id(key)
        m = Gio.Menu()
        themes = Gio.Menu()
        for t in self.themes.themes:
            item = Gio.MenuItem.new(("✓ " if current == t["id"] else "") + t["name"], None)
            item.set_action_and_target_value("win.set-theme", GLib.Variant("s", f"{key}\x1f{t['id']}"))
            themes.append_item(item)
        item = Gio.MenuItem.new(("✓ " if current is None else "") + "Sans thème", None)
        item.set_action_and_target_value("win.set-theme", GLib.Variant("s", f"{key}\x1f"))
        themes.append_item(item)
        m.append_section(None, themes)
        new = Gio.MenuItem.new("Nouveau thème…", None)
        new.set_action_and_target_value("win.new-theme", GLib.Variant("s", key))
        m.append_item(new)
        return m

    def _item(self, text, action, value):
        item = Gio.MenuItem.new(text, None)
        item.set_action_and_target_value(action, GLib.Variant("s", value) if value is not None else None)
        return item

    def _row_menu(self, item):
        m = Gio.Menu()
        first = Gio.Menu()
        first.append("Nouvelle session…", "win.new")
        m.append_section(None, first)
        tg = self.app.telegram_state()
        if item.kind == "project":
            p = item.obj
            first.append_item(self._item("Ouvrir un terminal ici", "win.open-terminal", p.folder))
            sec = Gio.Menu()
            sec.append_submenu("Thème", self._theme_menu(item.key))
            on = tg["projects"].get(p.folder, tg["onForNew"])
            sec.append_item(self._item(("✓ " if on else "") + "Notifications Telegram", "win.tg", p.folder))
            if tg["remoteEnabled"]:
                remote = p.folder in tg["remoteProjects"]
                sec.append_item(self._item(("✓ " if remote else "") + "Répondre depuis Telegram", "win.remote", p.folder))
            m.append_section(None, sec)
            last = Gio.Menu()
            last.append_item(self._item(f"Fermer « {p.name} »", "win.close", p.id))
            m.append_section(None, last)
        else:
            s = item.obj
            sec = Gio.Menu()
            if self.can_bring(s):
                sec.append_item(self._item("Ramener dans le Hub", "win.bring", s.id))
            else:
                sec.append("Ramener dans le Hub", "win.disabled")
            sec.append_item(self._item("Afficher le terminal", "win.show-terminal", s.id))
            if s.folder:
                sec.append_item(self._item("Ouvrir un terminal ici", "win.open-terminal", s.folder))
            m.append_section(None, sec)
            third = Gio.Menu()
            third.append_submenu("Thème", self._theme_menu(item.key))
            if s.folder:
                on = tg["projects"].get(s.folder, tg["onForNew"])
                third.append_item(self._item(("✓ " if on else "") + "Notifications Telegram", "win.tg", s.folder))
            m.append_section(None, third)
        return m

    def _section_menu(self, sec):
        m = Gio.Menu()
        if not sec.theme:
            m.append("Nouveau thème…", "win.new-theme('')")
            return m
        t = sec.theme
        m.append_item(self._item("Renommer…", "win.rename-theme", t["id"]))
        colors = Gio.Menu()
        for i, name in enumerate(H.theme_color_names):
            colors.append_item(self._item(("✓ " if t.get("colorIndex") == i else "") + name, "win.color-theme",
                                          f"{t['id']}\x1f{i}"))
        m.append_submenu("Couleur", colors)
        if self.themes.themes[0]["id"] != t["id"]:
            m.append_item(self._item("Monter", "win.move-theme", f"{t['id']}\x1f-1"))
        if self.themes.themes[-1]["id"] != t["id"]:
            m.append_item(self._item("Descendre", "win.move-theme", f"{t['id']}\x1f1"))
        last = Gio.Menu()
        last.append_item(self._item("Supprimer le thème", "win.delete-theme", t["id"]))
        m.append_section(None, last)
        return m

    # Right side

    def _refresh_detail(self):
        sel = self.selection
        key = None
        if sel and sel[0] == "project":
            p = self._selected_project()
            if p:
                session = self.board.session_on_tty(p.tty)
                key = ("project", p.id, p.is_running, p.has_been_started, p.tty,
                       session.to_json().__repr__() if session else None, self._minute())
                if key != getattr(self, "_detail_key", None):
                    self._show_detail(self._project_view(p, session))
                self._detail_key = key
                return
        if sel and sel[0] == "session":
            if self.is_demo:
                s = next((s for s in self.demo if s.id == sel[1]), None)
                if s:
                    key = ("demo", s.id)
                    if key != getattr(self, "_detail_key", None):
                        self._show_detail(self._demo_view(s))
                    self._detail_key = key
                    return
            s = next((s for s in self.board.sessions if s.id == sel[1]), None)
            key = ("session", sel[1], s.to_json().__repr__() if s else None, self._minute())
            if key != getattr(self, "_detail_key", None):
                self._show_detail(self._outside_view(s) if s else
                                  self._empty_page("Cette session est fermée."))
            self._detail_key = key
            return
        key = ("empty",)
        if key != getattr(self, "_detail_key", None):
            self._show_detail(self._empty_page(
                "Choisis une session dans la liste, ou ouvre un dossier pour y lancer Claude."))
        self._detail_key = key

    def _minute(self):
        return int(time.time() // 60)

    def _show_detail(self, view):
        child = self.detail.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            # Terminals are kept alive: only taken out of the view.
            for p in self.projects:
                if p.terminal.get_parent() is not None and p.terminal.get_ancestor(Gtk.Box) is child:
                    _detach(p.terminal)
            self.detail.remove(child)
            child = nxt
        self.detail.append(view)

    def _session_header(self, name, session, fallback, on_open_terminal=None):
        header = HeaderLine(session)
        header.set_margin_start(16)
        header.set_margin_end(16)
        cube = V.HubCube(H.header_cube_size)
        cube.set_mood(session.status if session else None)
        cube.set_margin_top(10)
        cube.set_margin_bottom(10)
        header.append(cube)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(label(name, "header-name"))
        texts.append(label(status_markup(session, fallback, tokens=True), "header-detail", markup=True))
        if session and session.current_task:
            texts.append(label(session.current_task, "header-detail"))
        header.append(texts)
        if on_open_terminal:
            b = Gtk.Button(tooltip_text="Ouvrir un terminal dans ce dossier")
            b.add_css_class("toolbar-button")
            icon = V.Icon(V.terminal_icon, H.open_terminal_icon_size, H.open_terminal_icon_color)
            b.set_child(icon)
            b.set_valign(Gtk.Align.CENTER)
            hover(b, lambda h: icon.set_color("#FFFFFF" if h else H.open_terminal_icon_color))
            b.connect("clicked", lambda *a: on_open_terminal())
            header.append(b)
        return header

    def _project_view(self, p, session):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        box.append(self._session_header(p.name, session, "terminal ouvert" if p.is_running else "terminal fermé",
                                        lambda: terminal.open_in(p.folder)))
        overlay = Gtk.Overlay(vexpand=True)
        _detach(p.terminal)
        overlay.set_child(p.terminal)
        if not p.is_running and p.tty is None and p.has_been_started:
            closed = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER,
                             valign=Gtk.Align.CENTER)
            closed.add_css_class("closed-box")
            cube = V.HubCube(70)
            closed.append(cube)
            closed.append(label("Le terminal de ce projet est fermé.", xalign=0.5))
            again = Gtk.Button(label="Relancer Claude (reprend la conversation)")
            again.connect("clicked", lambda *a: p.restart())
            closed.append(again)
            overlay.add_overlay(closed)
        box.append(overlay)
        GLib.idle_add(lambda: (p.terminal.grab_focus(), False)[1])
        return box

    def _outside_view(self, s):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER,
                      halign=Gtk.Align.CENTER, vexpand=True)
        cube = V.HubCube(H.big_cube_size)
        cube.set_mood(s.status)
        cube.set_margin_bottom(8)
        cube.set_halign(Gtk.Align.CENTER)
        box.append(cube)
        box.append(label(s.project_name, "big-name", xalign=0.5))
        line = label(status_markup(s, tokens=True), "body13", markup=True, xalign=0.5)
        box.append(line)
        if s.current_task:
            box.append(label(s.current_task, "body13", xalign=0.5))
        info = label("Cette session tourne dans un terminal.", "body13", xalign=0.5)
        info.set_margin_top(14)
        box.append(info)
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=4)
        show = Gtk.Button(label="Afficher le terminal", sensitive=s.pid is not None)
        show.connect("clicked", lambda *a: terminal.focus(s.pid))
        bring = Gtk.Button(label="Ramener dans le Hub", sensitive=self.can_bring(s))
        bring.add_css_class("suggested-action")
        bring.connect("clicked", lambda *a: self.bring_into_hub(s))
        buttons.append(show)
        buttons.append(bring)
        box.append(buttons)
        box.append(label("Claude sera fermé dans le terminal, puis la conversation reprendra ici."
                         if self.can_bring(s) else
                         "Possible quand Claude a fini de répondre (statut « terminé »).", "caption", xalign=0.5))
        return box

    def _empty_page(self, text):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, valign=Gtk.Align.CENTER,
                      halign=Gtk.Align.CENTER, vexpand=True)
        cube = V.HubCube(H.big_cube_size)
        cube.set_halign(Gtk.Align.CENTER)
        box.append(cube)
        lab = label(text, "body13", xalign=0.5, ellipsize=False)
        lab.set_justify(Gtk.Justification.CENTER)
        lab.set_wrap(True)
        box.append(lab)
        b = Gtk.Button(label="Nouvelle session…", halign=Gtk.Align.CENTER)
        b.connect("clicked", lambda *a: self.new_project())
        box.append(b)
        return box

    def _demo_view(self, s):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        box.append(self._session_header(s.project_name, s, ""))
        text = Gtk.Label(xalign=0, yalign=0, selectable=True)
        text.set_markup(f'<span font_family="monospace" size="{H.font_size * Pango.SCALE}" '
                        f'foreground="#FFFFFF">{esc(M.demo_transcript(s))}</span>')
        text.set_margin_start(H.terminal_padding + 6)
        text.set_margin_top(H.terminal_padding + 6)
        box.append(Gtk.ScrolledWindow(child=text, vexpand=True))
        return box


class HeaderLine(Gtk.Box):
    """The session header, with its bottom line in a gradient from the state's color."""

    def __init__(self, session):
        super().__init__(spacing=14)
        self.session = session

    def do_snapshot(self, s):
        w, h = self.get_width(), self.get_height()
        Gtk.Box.do_snapshot(self, s)
        # The line spans the whole detail pane (the header has side margins).
        cr = s.append_cairo(_rect(-16, h - 1, w + 32, 1))
        accent = C.STATUS_COLOR.get(self.session.status) if self.session else C.Colors.card_border
        g = cairo.LinearGradient(-16, 0, w + 16, 0)
        g.add_color_stop_rgba(0, *V.rgba(accent, 0.7))
        g.add_color_stop_rgba(1, *V.rgba(C.Colors.card_border, 0.6))
        cr.set_source(g)
        cr.rectangle(-16, h - 1, w + 32, 1)
        cr.fill()


def _dot(color, size):
    area = Gtk.DrawingArea(content_width=size, content_height=size, valign=Gtk.Align.CENTER)
    area.set_draw_func(lambda a, cr, w, h: (cr.set_source_rgba(*V.rgba(color)), cr.arc(w / 2, h / 2, size / 2, 0, 2 * math.pi),
                                            cr.fill()))
    return area
