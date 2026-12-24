"""Ports of TOTPTests and TelegramTextTests."""
import os
import tempfile

# First: the tests never touch the real settings, however they are started.
os.environ["CUBE_HUB_CONFIG"] = os.environ["CUBE_WIDGET_DIR"] = tempfile.mkdtemp()

import unittest

from cubehub import constants as C
from cubehub import telegram as TG


class TOTPTests(unittest.TestCase):
    secret = b"12345678901234567890"

    def test_official_examples(self):
        for t, code in [(59, "287082"), (1_111_111_109, "081804"), (1_111_111_111, "050471"),
                        (1_234_567_890, "005924"), (2_000_000_000, "279037"), (20_000_000_000, "353130")]:
            self.assertEqual(TG.totp(self.secret, TG.step_at(t)), code, t)

    def test_tolerance(self):
        now = 1_800_000_000
        step = TG.step_at(now)
        self.assertEqual(TG.matching_step(TG.totp(self.secret, step + 1), self.secret, now, 1), step + 1)
        self.assertIsNone(TG.matching_step(TG.totp(self.secret, step + 2), self.secret, now, 1))
        self.assertIsNone(TG.matching_step("abcdef", self.secret, now, 1))

    def test_base32(self):
        self.assertEqual(TG.base32(self.secret), "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ")

    def test_new_secrets_are_random(self):
        a, b = TG.new_secret(), TG.new_secret()
        self.assertEqual(len(a), 20)
        self.assertNotEqual(a, b)


class TelegramTextTests(unittest.TestCase):
    def test_notification_text(self):
        self.assertEqual(TG.notification_text("Site", "Tâche finie ✅", "Écrire les tests"),
                         "<b>Site</b> - Tâche finie ✅\nÉcrire les tests")
        self.assertEqual(TG.notification_text("Site", "Attend ta réponse ⏳", None), "<b>Site</b> - Attend ta réponse ⏳")
        self.assertEqual(TG.notification_text("Site", "Attend ta réponse ⏳", "   "), "<b>Site</b> - Attend ta réponse ⏳")

    def test_long_task_is_cut(self):
        limit = C.Telegram.task_title_max_length
        task = TG.notification_text("Site", "Tâche finie ✅", "a" * (limit + 20)).split("\n")[1]
        self.assertEqual(len(task), limit)
        self.assertTrue(task.endswith("…"))

    def test_html_is_escaped(self):
        self.assertEqual(TG.notification_text("a<b>", "Fini", "x & y"), "<b>a&lt;b&gt;</b> - Fini\nx &amp; y")

    def test_permission_text(self):
        p = {"tool": "Bash", "detail": "touch notes.txt", "description": "Créer le fichier"}
        self.assertEqual(TG.permission_text(p), "🔐 <b>Bash</b> : <code>touch notes.txt</code>\n<i>Créer le fichier</i>")

    def test_single_question(self):
        q = {"items": [{"question": "Quelle couleur ?", "header": "Couleur", "options": ["Violet", "Rose"],
                        "multiSelect": False}]}
        self.assertEqual(TG.question_text(q, 0), "❓ <b>Couleur</b> : Quelle couleur ?")
        self.assertEqual(TG.choices_text(q["items"][0]), "• Violet\n• Rose")

    def test_several_questions_are_numbered(self):
        q = {"items": [{"question": "Saison ?", "header": "Saison", "options": ["Hiver", "Été"]},
                       {"question": "Mer ou montagne ?", "header": "Lieu", "options": ["Mer", "Montagne"]}]}
        self.assertEqual(TG.question_text(q, 1), "❓ <b>Lieu</b> (2/2) : Mer ou montagne ?")

    def test_multi_select_says_to_answer_on_the_computer(self):
        q = {"items": [{"question": "Lesquels ?", "options": ["A", "B"], "multiSelect": True}]}
        self.assertIn("réponds depuis l'ordi", TG.question_text(q, 0))

    def test_typed_text_is_cleaned(self):
        self.assertEqual(TG.cleaned("  Salut\x1b[A\x03  "), "Salut[A")
        self.assertEqual(TG.cleaned("ligne 1\r\nligne 2\rligne 3"), "ligne 1\nligne 2\nligne 3")

    def test_forbidden_texts(self):
        for text in ("", "!rm -rf", "/clear", "# note", "x" * (C.Telegram.remote_max_length + 1)):
            with self.assertRaises(TG.Refusal):
                TG.check_typed_text(text)
        TG.check_typed_text("Continue stp")

    def test_question_on_screen(self):
        item = {"question": "Quelle couleur ?", "options": ["Violet", "Rose"]}
        screen = ["☐ Couleur", "Quelle couleur ?", "❯ 1. Violet", "  2. Rose", "Enter to select · Esc to cancel"]
        self.assertTrue(TG.shows_question(item, 1, screen))
        self.assertFalse(TG.shows_question(item, 1, screen[1:]))


if __name__ == "__main__":
    unittest.main()
