"""What the Cube Hub's list holds, without Qt (port of HubModel's order and sections,
HubThemes and HubDemo). The projects themselves (with their terminal) live in hub.py and
only need `folder` and `id` here."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional

from . import constants as C
from .prefs import prefs
from .sessions import Session


def order_key(item) -> str:
    """Key of a card in the chosen order and for its theme: its folder."""
    if isinstance(item, Session):
        return item.folder or item.id
    return item.folder


@dataclass
class Item:
    """One card: a project of the Hub, or a session running outside (a terminal)."""
    kind: str               # "project" | "session"
    obj: object

    @property
    def id(self) -> str:
        return f"{self.kind}-{self.obj.id}"

    @property
    def key(self) -> str:
        return order_key(self.obj)

    @property
    def selection(self) -> tuple:
        return (self.kind, self.obj.id)


@dataclass
class Section:
    theme: Optional[dict]   # None: "Sans thème"
    items: list
    collapsed: bool

    @property
    def id(self) -> str:
        return self.theme["id"] if self.theme else "unthemed"


def theme_color(theme: dict) -> str:
    colors = C.Hub.theme_colors
    return colors[theme.get("colorIndex", 0) % len(colors)]


class Themes:
    """The themes, in their order, and the theme of each project (by its folder)."""

    def __init__(self):
        self.themes: list[dict] = prefs.get("hubThemes")
        self.assignment: dict[str, str] = prefs.get("hubThemeOfProject")
        self.unthemed_collapsed: bool = prefs.get("hubUnthemedCollapsed")
        self._before_demo = None

    def theme_id(self, key: str) -> Optional[str]:
        """Nil for "Sans thème" (also when its theme was deleted)."""
        tid = self.assignment.get(key)
        return tid if any(t["id"] == tid for t in self.themes) else None

    def get(self, tid):
        return next((t for t in self.themes if t["id"] == tid), None)

    def set_theme(self, tid, key):
        if tid is None:
            self.assignment.pop(key, None)
        else:
            self.assignment[key] = tid
        self._save()

    def add(self, name: str) -> str:
        """A new theme, at the bottom, with the next color of the palette."""
        theme = {"id": str(uuid.uuid4()), "name": name,
                 "colorIndex": len(self.themes) % len(C.Hub.theme_colors), "isCollapsed": False}
        self.themes.append(theme)
        self._save()
        return theme["id"]

    def rename(self, tid, name):
        self._update(tid, name=name)

    def set_color(self, tid, index):
        self._update(tid, colorIndex=index)

    def move(self, tid, step):
        i = next((i for i, t in enumerate(self.themes) if t["id"] == tid), None)
        if i is None or not 0 <= i + step < len(self.themes):
            return
        self.themes[i], self.themes[i + step] = self.themes[i + step], self.themes[i]
        self._save()

    def delete(self, tid):
        """Its sessions go to "Sans thème" (nothing is closed)."""
        self.themes = [t for t in self.themes if t["id"] != tid]
        self.assignment = {k: v for k, v in self.assignment.items() if v != tid}
        self._save()

    def toggle_collapsed(self, tid):
        if tid is None:
            self.unthemed_collapsed = not self.unthemed_collapsed
            self._save()
        else:
            theme = self.get(tid)
            if theme:
                self._update(tid, isCollapsed=not theme.get("isCollapsed", False))

    def reveal(self, key):
        """Unfolds the section of a card, so it can be seen."""
        tid = self.theme_id(key)
        if tid:
            if self.get(tid).get("isCollapsed"):
                self._update(tid, isCollapsed=False)
        elif self.unthemed_collapsed:
            self.unthemed_collapsed = False
            self._save()

    def _update(self, tid, **changes):
        theme = self.get(tid)
        if theme:
            theme.update(changes)
            self._save()

    def start_demo(self, themes, assignment):
        if self._before_demo is None:
            self._before_demo = (self.themes, self.assignment, self.unthemed_collapsed)
        self.themes, self.assignment, self.unthemed_collapsed = themes, assignment, False

    def end_demo(self):
        if self._before_demo:
            self.themes, self.assignment, self.unthemed_collapsed = self._before_demo
            self._before_demo = None

    def _save(self):
        if self._before_demo is not None:
            return   # nothing saved during the demo
        prefs.set("hubThemes", self.themes)
        prefs.set("hubThemeOfProject", self.assignment)
        prefs.set("hubUnthemedCollapsed", self.unthemed_collapsed)


class Order:
    """The order chosen by dragging the cards (folder paths), remembered."""

    def __init__(self):
        self.keys: list[str] = prefs.get("hubOrder")
        self.demo = False

    def ordered(self, items, key=lambda i: i.key):
        """Items in the chosen order; those never moved keep their own order, at the end."""
        rank = {}
        for i, k in enumerate(self.keys):
            rank.setdefault(k, i)
        big = len(self.keys) + 1
        return [x for _, x in sorted(enumerate(items), key=lambda p: (rank.get(key(p[1]), big), p[0]))]

    def set(self, keys):
        """Saves the order of a section (its cards, in their new order)."""
        self.keys = list(keys) + [k for k in self.keys if k not in keys]
        if not self.demo:
            prefs.set("hubOrder", self.keys)


def sections(items: list[Item], themes: Themes, order: Order) -> list[Section]:
    """Each theme in its order (even empty), then "Sans thème" (only if it has cards, or if
    there is no theme at all). Cards in the chosen order."""
    items = order.ordered(items)
    result = [Section(t, [i for i in items if themes.theme_id(i.key) == t["id"]], t.get("isCollapsed", False))
              for t in themes.themes]
    unthemed = [i for i in items if themes.theme_id(i.key) is None]
    if unthemed or not themes.themes:
        result.append(Section(None, unthemed, themes.unthemed_collapsed))
    return result


# Demo (widget's Debug menu → "Hub de démo")

DEMO_THEMES = [
    {"id": "demo-freelance", "name": "Freelance", "colorIndex": 0, "isCollapsed": False},
    {"id": "demo-personal", "name": "Projet perso", "colorIndex": 1, "isCollapsed": False},
    {"id": "demo-content", "name": "Création de contenu", "colorIndex": 2, "isCollapsed": False},
]
_DEMO = [
    ("client-dashboard", "demo-freelance", "working", 42, 118_000, "Ajouter les filtres par date"),
    ("api-server", "demo-freelance", "waiting", 95, 132_000, "Migrer la base de données"),
    ("portfolio", "demo-personal", "done", 34, 210_000, "Ajouter la page projets avec les captures"),
    ("recipe-app", "demo-personal", "working", 12, 48_000, "Écrire les tests du panier"),
    ("newsletter", "demo-content", "done", 21, 26_000, "Rédiger le brouillon du mois"),
    ("notes", None, "done", 5, 9_000, None),
]
DEMO_SELECTED = "hub-demo-client-dashboard"


def demo_sessions(now: float) -> list[Session]:
    return [Session(f"hub-demo-{n}", n, st, now - m * 60, tok, task, folder=f"C:\\demo\\{n}")
            for n, _, st, m, tok, task in _DEMO]


def demo_assignment() -> dict:
    return {f"C:\\demo\\{n}": t for n, t, *_ in _DEMO if t}


def demo_transcript(session: Session) -> str:
    """What the fake terminal shows, like a Claude Code conversation."""
    task = session.current_task or "Mettre de l'ordre dans le projet"
    lines = [f"> {task}", "", "⏺ Je regarde d'abord comment le projet est organisé.", "",
             "⏺ Read(README.md)", "  ⎿  Read 64 lines", "",
             "⏺ Search(pattern: \"TODO\", path: \"src\")", "  ⎿  Found 3 files", "",
             "⏺ Update(src/app.ts)", "  ⎿  Updated src/app.ts with 18 additions and 4 removals", ""]
    if session.status == "working":
        lines += ["⏺ Bash(npm test)", "  ⎿  Running…", "", "✻ Working… (esc to interrupt)"]
    elif session.status == "waiting":
        lines += ["⏺ Bash(npm run migrate)", "", "  Bash command", "    npm run migrate",
                  "    Apply the database migrations", "", "  Do you want to proceed?", "  ❯ 1. Yes", "    2. No"]
    else:
        lines += [f"⏺ C'est fait : {task[:1].lower() + task[1:]}.",
                  "  Les tests passent. Tu peux vérifier le résultat dans le navigateur."]
    return "\n".join(lines)


@dataclass
class DropPlan:
    """Where a dragged card lands: its new section and its keys order there."""
    section: int
    keys: list = field(default_factory=list)
    theme_id: Optional[str] = None


def plan_drop(secs: list[Section], dragged_id: str, section_index: int, index: int) -> Optional[DropPlan]:
    """The dragged card goes to `index` among the other cards of section `section_index`."""
    src = next(((s, i) for s, sec in enumerate(secs) for i, it in enumerate(sec.items) if it.id == dragged_id), None)
    if src is None:
        return None
    key = secs[src[0]].items[src[1]].key
    target = secs[section_index]
    keys = [it.key for it in target.items if it.key != key]
    keys.insert(min(index, len(keys)), key)
    return DropPlan(section_index, keys, target.theme["id"] if target.theme else None)
