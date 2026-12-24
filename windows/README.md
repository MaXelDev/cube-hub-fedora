# Cube Hub pour Windows

La version Windows de [Cube Hub](../README.md). Présentation et installation : README principal.

![Le Cube Hub sous Windows](docs/hub.png)

L'app va dans `%LOCALAPPDATA%\cube-hub` (environ 400 Mo, surtout Qt), ses réglages dans `%APPDATA%\cube-hub`. La
désinstallation retire les hooks de Claude Code et les secrets Telegram, et garde les réglages.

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

Dans ce dossier, avec Python 3.12 ou plus récent. L'installateur `.exe` se fabrique avec
`tools\build_installer.py` (il contient son propre Python).


- `hook/cube-hook.py` : lancé par Claude Code, note l'état de chaque session dans `~/.cube-widget/sessions`.
- `cubehub/` : l'app (Python, PySide6). `web/` : ce qui est dessiné (widget, Hub, réglages). Terminaux : ConPTY
  ([pywinpty](https://github.com/andfoy/pywinpty)) et [xterm.js](https://xtermjs.org) (MIT, dans `web/vendor`).
