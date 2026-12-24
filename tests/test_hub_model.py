"""Order, themes and drops of the Hub's list."""
import os
import tempfile

# First: the tests never touch the real settings, however they are started.
os.environ["CUBE_HUB_CONFIG"] = os.environ["CUBE_WIDGET_DIR"] = tempfile.mkdtemp()

import unittest

from cubehub import hub_model as M
from cubehub.sessions import Session


class P:
    def __init__(self, folder):
        self.id, self.folder = folder, folder


def items(*folders):
    return [M.Item("project", P(f)) for f in folders]


class HubModelTests(unittest.TestCase):
    def setUp(self):
        self.themes, self.order = M.Themes(), M.Order()
        self.themes.themes, self.themes.assignment, self.order.keys = [], {}, []

    def test_order_keeps_unmoved_at_end(self):
        self.order.set(["/c", "/a"])
        self.assertEqual([i.key for i in self.order.ordered(items("/a", "/b", "/c"))], ["/c", "/a", "/b"])

    def test_sections_by_theme(self):
        tid = self.themes.add("Freelance")
        self.themes.set_theme(tid, "/b")
        secs = M.sections(items("/a", "/b"), self.themes, self.order)
        self.assertEqual([(s.theme and s.theme["name"], [i.key for i in s.items]) for s in secs],
                         [("Freelance", ["/b"]), (None, ["/a"])])

    def test_empty_theme_and_no_unthemed(self):
        self.themes.add("Vide")
        secs = M.sections([], self.themes, self.order)
        self.assertEqual(len(secs), 1)
        self.assertEqual(secs[0].items, [])

    def test_deleted_theme_goes_back_to_unthemed(self):
        tid = self.themes.add("X")
        self.themes.set_theme(tid, "/a")
        self.themes.delete(tid)
        self.assertIsNone(self.themes.theme_id("/a"))

    def test_plan_drop_into_other_section(self):
        tid = self.themes.add("T")
        self.themes.set_theme(tid, "/a")
        secs = M.sections(items("/a", "/b", "/c"), self.themes, self.order)
        plan = M.plan_drop(secs, "project-/c", 0, 0)
        self.assertEqual((plan.keys, plan.theme_id), (["/c", "/a"], tid))

    def test_outside_session_key_is_its_folder(self):
        s = Session("id1", "p", "done", 0, folder="/x")
        self.assertEqual(M.Item("session", s).key, "/x")


if __name__ == "__main__":
    unittest.main()
