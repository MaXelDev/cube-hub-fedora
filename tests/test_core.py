"""Ports of SessionBoardTests, ClaudeHooksTests and the formatting checks."""
import os
import tempfile

# First: the tests never touch the real settings, however they are started.
os.environ["CUBE_HUB_CONFIG"] = os.environ["CUBE_WIDGET_DIR"] = tempfile.mkdtemp()

import unittest
from datetime import datetime, timezone

from cubehub import claude_hooks as H
from cubehub.board import SessionBoard
from cubehub.sessions import Snapshot, format_duration, format_tokens

START = 1_800_000_000


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def snapshot(sid, status, minute, prompt=None):
    at = START + minute * 60
    f = {"sessionID": sid, "cwd": f"/tmp/{sid}", "status": status, "startedAt": iso(START),
         "updatedAt": iso(at), "statusChangedAt": iso(at), "tasks": []}
    if prompt is not None:
        f["lastPromptAt"] = iso(START + prompt * 60)
    return Snapshot(f, None)


class BoardTests(unittest.TestCase):
    def make(self):
        self.sounds = []
        board = SessionBoard(schedule=lambda s, f: None, now=lambda: START + 3600)
        board.cue_sound = self.sounds.append
        return board

    def ids(self, b):
        return [s.id for s in b.sessions]

    def test_launch_shows_latest_activity_in_front(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "done", 1), snapshot("b", "done", 5)])
        self.assertEqual(b.active.id, "b")
        self.assertEqual(self.sounds, [])

    def test_old_messages_change_nothing_at_launch(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "working", 1, prompt=1), snapshot("b", "done", 5)])
        self.assertEqual(b.active.id, "b")

    def test_waiting_sessions_come_first_below(self):
        b = self.make()
        b.apply_real_sessions([snapshot("front", "working", 10), snapshot("recent", "done", 8),
                               snapshot("waiting", "waiting", 2)])
        self.assertEqual(self.ids(b), ["front", "waiting", "recent"])

    def test_active_session_ending_brings_next_card(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "working", 10), snapshot("b", "done", 5), snapshot("c", "done", 1)])
        self.assertEqual(b.active.id, "a")
        b.apply_real_sessions([snapshot("b", "done", 5), snapshot("c", "done", 1)])
        self.assertEqual(b.active.id, "b")

    def test_activate(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "working", 10), snapshot("b", "done", 5)])
        b.activate("b")
        self.assertEqual(self.ids(b), ["b", "a"])

    def test_message_brings_its_session_to_front(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "done", 5)])
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "working", 11, prompt=11)])
        self.assertEqual(b.active.id, "b")
        self.assertEqual(self.sounds, ["bosse"])

    def test_same_message_followed_once(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "done", 5)])
        after = [snapshot("a", "done", 10), snapshot("b", "working", 11, prompt=11)]
        b.apply_real_sessions(after)
        b.activate("a")
        b.apply_real_sessions(after)
        self.assertEqual(b.active.id, "a")

    def test_latest_message_wins(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "done", 5), snapshot("c", "done", 1)])
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "working", 12, prompt=12),
                               snapshot("c", "working", 11, prompt=11)])
        self.assertEqual(b.active.id, "b")

    def test_work_without_message_keeps_front(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "done", 5)])
        b.apply_real_sessions([snapshot("a", "done", 10), snapshot("b", "working", 11)])
        self.assertEqual(b.active.id, "a")

    def test_cube_mood(self):
        b = self.make()
        self.assertEqual(b.cube_mood, "sleeping")
        b.apply_real_sessions([snapshot("a", "waiting", 1)])
        self.assertEqual(b.cube_mood, "waiting")
        b.apply_real_sessions([snapshot("a", "working", 2)])
        self.assertEqual(b.cube_mood, "working")

    def test_finished_answer_celebrates(self):
        b = self.make()
        b.apply_real_sessions([snapshot("a", "working", 1)])
        b.apply_real_sessions([snapshot("a", "done", 2)])
        self.assertEqual(b.cube_mood, "celebrating")
        self.assertIn("fini", self.sounds)


class HooksTests(unittest.TestCase):
    command = "C:/Python/python.exe -I -S C:/Users/me/.cube-widget/bin/cube-hook.py"

    def commands(self, settings, event):
        return [h["command"] for g in settings.get("hooks", {}).get(event, []) for h in g["hooks"]]

    def test_empty_file_gets_every_event(self):
        s = H.adding({}, self.command)
        self.assertEqual(H.state_of(s), H.CONNECTED)
        self.assertEqual(len(s["hooks"]), len(H.EVENTS))
        self.assertEqual(s["hooks"]["Notification"][0]["matcher"], "permission_prompt|idle_prompt|elicitation_dialog")

    def test_other_settings_kept(self):
        mine = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}
        s = H.adding(mine, self.command)
        self.assertEqual(s["model"], "opus")
        self.assertEqual(self.commands(s, "Stop"), ["say done", self.command])

    def test_adding_twice(self):
        twice = H.adding(H.adding({}, self.command), self.command)
        self.assertEqual(self.commands(twice, "Stop"), [self.command])

    def test_home_variable(self):
        by_hand = H.adding({}, "python $HOME/.cube-widget/bin/cube-hook.py")
        self.assertEqual(H.state_of(by_hand), H.CONNECTED)
        self.assertEqual(self.commands(H.adding(by_hand, self.command), "Stop"), ["python $HOME/.cube-widget/bin/cube-hook.py"])

    def test_partial(self):
        s = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": self.command}]}]}}
        self.assertEqual(H.state_of(s), H.PARTIAL)
        self.assertEqual(H.state_of(H.adding(s, self.command)), H.CONNECTED)

    def test_removing_keeps_others(self):
        mine = {"theme": "dark", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}
        removed = H.removing(H.adding(mine, self.command))
        self.assertEqual(H.state_of(removed), H.DISCONNECTED)
        self.assertEqual(removed["theme"], "dark")
        self.assertEqual(self.commands(removed, "Stop"), ["say done"])
        self.assertEqual(len(removed["hooks"]), 1)

    def test_removing_everything(self):
        removed = H.removing(H.adding({"theme": "dark"}, self.command))
        self.assertNotIn("hooks", removed)


class FormatTests(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(format_duration(0, 12 * 60), "12 min")
        self.assertEqual(format_duration(0, 65 * 60), "1 h 05")

    def test_tokens(self):
        self.assertEqual(format_tokens(850), "850 tokens")
        self.assertEqual(format_tokens(210_000), "210k tokens")
        self.assertEqual(format_tokens(1_200_000), "1,2M tokens")


if __name__ == "__main__":
    unittest.main()
