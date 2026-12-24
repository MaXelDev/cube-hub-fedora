# Cube Hub pour Windows

Tes sessions Claude Code en un coup d'œil : un petit cube animé toujours visible (bleu quand Claude bosse, orange quand
il attend ta réponse, vert quand c'est fini) et une fenêtre, le **Cube Hub**, où chaque projet a son propre terminal
Claude.

Portage Windows de [Cube Hub](https://github.com/Harlo9/cube-hub) (macOS, par Harlo9), à partir de
[la version Fedora](https://github.com/MaXelDev/cube-hub-fedora). Licence MIT.

## Installer

Il faut Windows 10 (1809) ou 11, [Claude Code](https://claude.com/claude-code) et Python 3.12 ou plus récent.

```
python tools/install.py
```

L'app va dans `%LOCALAPPDATA%\cube-hub` (environ 700 Mo, surtout Qt), sans droits administrateur. Même commande pour
mettre à jour. Pour l'enlever : Paramètres → Applications → Cube Hub, ou `python tools/install.py --uninstall`.

Au premier lancement, « Brancher Claude Code » ajoute des hooks à `~/.claude/settings.json` (une copie est faite avant,
le reste du fichier est gardé).

## Raccourcis

| Où | Raccourci | Effet |
|---|---|---|
| Partout | Ctrl+Alt+W | montrer ou cacher le widget |
| Hub | Ctrl+Maj+N / W | nouveau projet / fermer le projet |
| Hub | Ctrl+Maj+Page suivante / précédente | changer de projet |
| Hub | Ctrl+, | réglages |
| Terminal | Ctrl+C | copier la sélection (sinon interrompre) |
| Terminal | Ctrl+V, clic droit | coller |
| Terminal | Maj+Entrée | nouvelle ligne dans le message |

Widget : un clic replie, un double clic ouvre la session dans le Hub, un clic droit ouvre le menu, glisser le déplace.

## Bon à savoir

- Fermer la fenêtre du Hub laisse les projets tourner. **Quitter** l'app les arrête (après confirmation) ; ils
  reprennent leur conversation à l'ouverture suivante.
- Sons : ceux de Windows, ou les tiens dans `~/.cube-widget/Sons` (`bosse`, `fini`, `attente`, `dodo`, en .wav ou .mp3).
- Telegram est éteint tant qu'il n'est pas configuré. Le token et le secret vont dans le Gestionnaire d'identification
  de Windows, jamais dans un fichier.

## Développer

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m cubehub
.venv\Scripts\python -m unittest discover tests
.venv\Scripts\python tests\ui_check.py    # captures dans tests\out, sans rien afficher
```

- `hook/cube-hook.py` : lancé par Claude Code, note l'état de chaque session dans `~/.cube-widget/sessions`.
- `cubehub/` : l'app (Python, PySide6). `web/` : ce qui est dessiné (widget, Hub, réglages). Terminaux : ConPTY
  ([pywinpty](https://github.com/andfoy/pywinpty)) et [xterm.js](https://xtermjs.org) (MIT, dans `web/vendor`).
