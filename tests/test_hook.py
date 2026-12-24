"""Port of Tests/CubeHookTests: runs the real cube-hook with fake Claude Code events in a
temporary folder (CUBE_WIDGET_DIR) and checks the session file. Run: python3 -m unittest"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hook" / "cube-hook.py"


class CubeHookTests(unittest.TestCase):
    session_id = "test-session"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, data: bytes) -> int:
        result = subprocess.run([sys.executable, "-I", "-S", str(HOOK)], input=data, capture_output=True,
                                env={**os.environ, "CUBE_WIDGET_DIR": str(self.dir), "CUBE_HUB_TERMINAL": "t-1"})
        self.assertEqual(result.stdout, b"", "cube-hook printed something")
        return result.returncode

    def send(self, event):
        event.setdefault("session_id", self.session_id)
        event.setdefault("cwd", "/tmp/projet-test")
        return self.run_hook(json.dumps(event).encode())

    @property
    def file(self):
        return self.dir / "sessions" / f"{self.session_id}.json"

    def session(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def test_status_follows_the_events(self):
        self.send({"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(self.session()["status"], "done")
        self.assertEqual(self.session()["cwd"], "/tmp/projet-test")
        self.send({"hook_event_name": "UserPromptSubmit", "prompt": "Salut"})
        self.assertEqual(self.session()["status"], "working")
        self.send({"hook_event_name": "Notification", "notification_type": "permission_prompt"})
        self.assertEqual(self.session()["status"], "waiting")
        self.send({"hook_event_name": "PostToolUse", "tool_name": "Bash"})
        self.assertEqual(self.session()["status"], "working")
        self.send({"hook_event_name": "Stop", "last_assistant_message": "  C'est fait.  "})
        done = self.session()
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["lastAnswer"]["excerpt"], "C'est fait.")

    def test_idle_prompt_changes_nothing(self):
        self.send({"hook_event_name": "Stop", "last_assistant_message": "Fini"})
        self.send({"hook_event_name": "Notification", "notification_type": "idle_prompt"})
        self.assertEqual(self.session()["status"], "done")

    def test_plan_to_approve_waits(self):
        self.send({"hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode"})
        self.assertEqual(self.session()["status"], "waiting")

    def test_message_records_its_time(self):
        self.send({"hook_event_name": "SessionStart"})
        self.assertNotIn("lastPromptAt", self.session())
        self.send({"hook_event_name": "UserPromptSubmit", "prompt": "Salut"})
        self.assertIn("lastPromptAt", self.session())

    def test_tool_use_is_not_a_message(self):
        self.send({"hook_event_name": "PreToolUse", "tool_name": "Bash"})
        self.assertNotIn("lastPromptAt", self.session())

    def test_permission_is_kept_until_the_session_moves_on(self):
        self.send({"hook_event_name": "PermissionRequest", "tool_name": "Bash",
                   "tool_input": {"command": "touch notes.txt", "description": "Créer le fichier"}})
        waiting = self.session()
        self.assertEqual(waiting["status"], "waiting")
        self.assertEqual(waiting["pendingPermission"]["tool"], "Bash")
        self.assertEqual(waiting["pendingPermission"]["detail"], "touch notes.txt")
        self.assertEqual(waiting["pendingPermission"]["description"], "Créer le fichier")
        self.send({"hook_event_name": "PostToolUse", "tool_name": "Bash"})
        self.assertNotIn("pendingPermission", self.session())

    def test_question_is_kept_as_a_question(self):
        tool_input = {"questions": [{"question": "Quelle couleur ?", "header": "Couleur", "multiSelect": False,
                                     "options": [{"label": "Violet", "description": "Doux"},
                                                 {"label": "Rose", "description": "Vif"}]}]}
        self.send({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": tool_input})
        self.send({"hook_event_name": "PermissionRequest", "tool_name": "AskUserQuestion", "tool_input": tool_input})
        waiting = self.session()
        self.assertEqual(waiting["status"], "waiting")
        self.assertNotIn("pendingPermission", waiting)
        item = waiting["pendingQuestion"]["items"][0]
        self.assertEqual(item["question"], "Quelle couleur ?")
        self.assertEqual(item["header"], "Couleur")
        self.assertEqual(item["options"], ["Violet", "Rose"])
        self.assertFalse(item["multiSelect"])
        self.send({"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion"})
        self.assertNotIn("pendingQuestion", self.session())

    def test_tasks_and_completion(self):
        self.send({"hook_event_name": "TaskCreated", "task_id": "1", "task_subject": "Écrire les tests"})
        self.send({"hook_event_name": "PostToolUse", "tool_name": "TaskUpdate",
                   "tool_input": {"taskId": "1", "status": "in_progress"},
                   "tool_response": {"statusChange": {"from": "pending", "to": "in_progress"}}})
        self.assertEqual(self.session()["tasks"][0]["status"], "in_progress")
        self.send({"hook_event_name": "TaskCompleted", "task_id": "1", "task_subject": "Écrire les tests"})
        self.assertEqual(self.session()["lastCompletedTask"]["subject"], "Écrire les tests")

    def test_session_end_removes_the_file(self):
        self.send({"hook_event_name": "SessionStart"})
        self.assertTrue(self.file.exists())
        self.send({"hook_event_name": "SessionEnd", "reason": "prompt_input_exit"})
        self.assertFalse(self.file.exists())

    def test_bad_input_is_ignored(self):
        self.assertEqual(self.run_hook(b"pas du JSON"), 0)
        self.assertEqual(self.run_hook(b""), 0)
        self.assertEqual(self.send({"hook_event_name": "SessionStart", "session_id": "../evil"}), 0)
        sessions = self.dir / "sessions"
        self.assertEqual(list(sessions.iterdir()) if sessions.exists() else [], [])
        self.assertFalse((self.dir.parent / "evil.json").exists())

    def test_the_hub_terminal_is_noted(self):
        self.send({"hook_event_name": "SessionStart"})
        self.assertEqual(self.session()["tty"], "t-1")

    def test_hooks_at_the_same_time_lose_nothing(self):
        processes = []
        env = {**os.environ, "CUBE_WIDGET_DIR": str(self.dir)}
        for i in range(12):
            event = {"session_id": self.session_id, "cwd": "C:\\x", "hook_event_name": "TaskCreated",
                     "task_id": str(i), "task_subject": f"Tâche {i}"}
            p = subprocess.Popen([sys.executable, "-I", "-S", str(HOOK)], stdin=subprocess.PIPE, env=env)
            p.stdin.write(json.dumps(event).encode())
            p.stdin.close()
            processes.append(p)
        for p in processes:
            self.assertEqual(p.wait(), 0)
        self.assertEqual({t["id"] for t in self.session()["tasks"]}, {str(i) for i in range(12)})


if __name__ == "__main__":
    unittest.main()
