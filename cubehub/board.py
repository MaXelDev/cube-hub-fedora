"""The sessions shown by the widget, in display order (port of SessionBoard.swift): the first
one is the active project (front card), the next ones are the cards below.

No GTK here (tested on its own): timers go through `schedule`, sounds through `cue_sound`
(the active project's sounds, played by the cube when its animation starts) and
`play_sound` (the others, played right away)."""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field, replace
from typing import Callable, Optional

from . import constants as C
from .sessions import Session, Snapshot, parse_date, previews

_ids = itertools.count(1)


@dataclass
class Celebration:
    session_id: str
    task_title: str   # empty when Claude simply finished its answer ("✓ Terminé")
    id: int = field(default_factory=lambda: next(_ids))


def _default_schedule(seconds: float, fn: Callable[[], None]):
    from gi.repository import GLib
    GLib.timeout_add(int(seconds * 1000), lambda: (fn(), False)[1])


def _is_before_key(s: Session):
    """Order of the cards below: waiting sessions first, then the most recent status change."""
    return (0 if s.status == "waiting" else 1, -s.status_changed_at)


class SessionBoard:
    def __init__(self, demo: bool = False, schedule=_default_schedule, now=time.time):
        self.schedule = schedule
        self.now = now
        self.sessions: list[Session] = previews(now())[:3] if demo else []
        self.celebration: Optional[Celebration] = None
        self.card_jumps: dict[str, int] = {}
        self.cue_sound: Optional[Callable[[str], None]] = None
        self.play_sound: Callable[[str], None] = lambda name: None
        self.on_change: Callable[[], None] = lambda: None
        self.is_demo = demo
        self._real: list[Snapshot] = []
        self._seen_completions: dict[str, float] = {}
        self._seen_prompts: dict[str, float] = {}
        self._prompted_id: Optional[str] = None
        self._has_loaded = False
        self._muted = False
        self._debug_back_count = 2

    # Derived state

    @property
    def active(self) -> Optional[Session]:
        return self.sessions[0] if self.sessions else None

    def session_on_tty(self, tty: Optional[str]) -> Optional[Session]:
        if not tty:
            return None
        return next((s for s in self.sessions if s.tty == tty), None)

    @property
    def visible_others(self) -> list[Session]:
        return self.sessions[1:1 + C.BackCard.max_count]

    @property
    def active_celebration(self) -> Optional[Celebration]:
        """Waiting for your answer has priority: while the active session waits, no celebration."""
        a, c = self.active, self.celebration
        if not a or a.status == "waiting" or not c or c.session_id != a.id:
            return None
        return c

    @property
    def cube_mood(self) -> str:
        a = self.active
        if not a:
            return "sleeping"
        if a.status == "waiting":
            return "waiting"
        if self.active_celebration:
            return "celebrating"
        return "done" if a.status == "done" else "working"

    def task_completed(self, session_id: str, title: str):
        """Starts the "task completed" state; it ends by itself after `celebration_duration`."""
        celebration = Celebration(session_id, title)
        self.celebration = celebration
        if self.active_celebration is celebration:
            self._play_active("fini")

        def end():
            if self.celebration is celebration:
                self.celebration = None
                self.on_change()
        self.schedule(C.Cube.celebration_duration, end)
        self.on_change()

    # Setting the list (the Swift didSet)

    def _set_sessions(self, new: list[Session]):
        old = self.sessions
        self.sessions = new
        if not self._muted:
            self._celebrate_finished_answer(old)
            self._play_waiting_sound(old)
            self._play_working_sound(old)
        self.on_change()

    # Real sessions

    def apply_real_sessions(self, snapshots: list[Snapshot]):
        """The active session stays the same until you send a message to another session,
        click another card, or it ends; then the next card comes to the front."""
        self._real = snapshots
        if self.is_demo:
            return
        first_load = not self._has_loaded
        self._has_loaded = True

        all_sessions = [Session.from_snapshot(s) for s in snapshots]
        ids = {s.id for s in all_sessions}
        active_id = self.sessions[0].id if self.sessions else None
        if active_id is not None and active_id not in ids:
            active_id = next((s.id for s in self.sessions[1:] if s.id in ids), None)
        # You just sent a message to a session: it comes to the front (the latest if several).
        prompted = None
        for snap in snapshots:
            at = parse_date(snap.file.get("lastPromptAt"))
            if at is None:
                continue
            is_new = self._seen_prompts.get(snap.id) != at
            self._seen_prompts[snap.id] = at
            if is_new and not first_load and (prompted is None or at > prompted[1]):
                prompted = (snap.id, at)
        if prompted:
            active_id = prompted[0]
        if active_id is None and snapshots:
            active_id = max(snapshots, key=lambda s: parse_date(s.file.get("updatedAt")) or 0).id
        others = sorted((s for s in all_sessions if s.id != active_id), key=_is_before_key)
        ordered = [s for s in all_sessions if s.id == active_id] + others

        if ordered != self.sessions:
            self._muted = first_load
            self._prompted_id = prompted[0] if prompted else None
            self._set_sessions(ordered)
            self._muted = False
            self._prompted_id = None

        # A task just completed in the active session: green state.
        for snap in snapshots:
            done = snap.file.get("lastCompletedTask")
            if not isinstance(done, dict):
                continue
            at = parse_date(done.get("at"))
            is_new = self._seen_completions.get(snap.id) != at
            self._seen_completions[snap.id] = at
            if (is_new and not first_load and self.active and snap.id == self.active.id and at is not None
                    and self.now() - at < C.Cube.celebration_duration):
                self.task_completed(snap.id, done.get("subject") or "")

    def activate(self, session_id: str):
        """Brings a session to the front; the cards below take their final order right away."""
        index = next((i for i, s in enumerate(self.sessions) if s.id == session_id), None)
        if not index:
            return
        chosen = self.sessions[index]
        others = [s for s in self.sessions if s.id != session_id]
        self._set_sessions([chosen] + (others if self.is_demo else sorted(others, key=_is_before_key)))

    # Sounds

    def _play_waiting_sound(self, previous: list[Session]):
        was_waiting = {}
        for s in previous:
            was_waiting.setdefault(s.id, s.status == "waiting")
        started = [s for s in self.sessions if s.status == "waiting" and was_waiting.get(s.id) is False]
        if not started:
            return
        active = self.active
        for s in started:
            if not active or s.id != active.id:
                self.card_jumps[s.id] = self.card_jumps.get(s.id, 0) + 1
        if active and started[0].id == active.id:
            self._play_active("attente")
        else:
            self.play_sound("attente")

    def _celebrate_finished_answer(self, previous: list[Session]):
        a = self.active
        if not a or a.status != "done" or not previous:
            return
        before = previous[0]
        if before.id == a.id and before.status == "working" and self.active_celebration is None:
            self.task_completed(a.id, "")

    def _play_working_sound(self, previous: list[Session]):
        a = self.active
        if not a or a.status != "working":
            return
        before = previous[0] if previous else None
        if (before is None or (before.id == a.id and before.status != "working")
                or (before.id != a.id and a.id == self._prompted_id)):
            self._play_active("bosse")

    def _play_active(self, name: str):
        if self.cue_sound:
            self.cue_sound(name)
        else:
            self.play_sound(name)

    # Debug (demo sessions)

    def show_real_sessions(self):
        if not self.is_demo:
            return
        self.is_demo = False
        self.celebration = None
        self.apply_real_sessions(self._real)
        self.on_change()

    def _enter_demo(self):
        if self.is_demo:
            return
        self.is_demo = True
        self.celebration = None
        self._set_sessions(previews(self.now())[:1 + self._debug_back_count])

    def debug_set_active_status(self, status: Optional[str]):
        self._enter_demo()
        if status is None:
            self._set_sessions([])
            return
        sessions = list(self.sessions) or previews(self.now())[:1 + self._debug_back_count]
        sessions[0] = replace(sessions[0], status=status)
        self._set_sessions(sessions)

    def debug_complete_task(self):
        self.debug_set_active_status("working")
        a = self.active
        if not a:
            return
        self.task_completed(a.id, a.current_task or "Tâche de démo")
        self.sessions[0] = replace(self.sessions[0], current_task="Tâche suivante (démo)")
        self.on_change()

    def debug_back_card_starts_waiting(self):
        self._enter_demo()
        if len(self.sessions) < 2:
            self.debug_set_back_count(max(1, self._debug_back_count))
        if len(self.sessions) < 2:
            return
        index = next((i for i in range(1, len(self.sessions)) if self.sessions[i].status != "waiting"),
                     len(self.sessions) - 1)
        sessions = list(self.sessions)
        sessions[index] = replace(sessions[index], status="working")
        self._set_sessions(sessions)
        sessions = list(self.sessions)
        moved = replace(sessions.pop(index), status="waiting")
        sessions.insert(1, moved)
        self._set_sessions(sessions)

    def debug_finish_answer(self):
        self.debug_set_active_status("working")
        self.debug_set_active_status("done")

    def debug_set_back_count(self, count: int):
        self._enter_demo()
        self._debug_back_count = count
        a = self.active
        if not a:
            return
        self._set_sessions([a] + [s for s in previews(self.now()) if s.id != a.id][:count])

    # State for the extension

    def state(self) -> dict:
        c = self.active_celebration
        return {
            "sessions": [s.to_json() for s in self.sessions],
            "mood": self.cube_mood,
            "celebration": {"id": c.id, "taskTitle": c.task_title} if c else None,
            "cardJumps": dict(self.card_jumps),
            "isDemo": self.is_demo,
        }
