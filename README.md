# Cube Hub pour Fedora

Portage Linux (GNOME, Wayland) de [Cube Hub](https://github.com/Harlo9/cube-hub) : tes sessions
Claude Code en cartes, avec un cube animé — bleu quand Claude bosse, orange quand il attend ta
réponse, vert quand c'est fini.

- **Widget** (extension GNOME Shell) : cartes toujours au-dessus, en haut à droite. Clic : replier,
  double-clic sur une carte : ouvrir sa session, glisser : déplacer, clic droit : menu.
  `Ctrl+Alt+W` le montre ou le cache. Mini cube dans la barre du haut.
- **Cube Hub** : tes projets Claude Code dans une fenêtre, chacun dans son terminal, rangés par thèmes
  (glisser-déposer).
- **Sons**, **Réglages** (7 pages) et **Telegram** : notifications sur ton téléphone quand tu n'es pas
  devant l'ordi, et réponses à tes sessions depuis Telegram derrière un code à 6 chiffres (TOTP).

## Installation

```sh
sudo dnf install python3-gobject gtk4 vte291-gtk4 libsecret gstreamer1-plugins-base python3-qrcode python3-pillow
./install.sh
```

Puis déconnecte-toi et reconnecte-toi (Wayland charge les extensions à l'ouverture de session).
Au premier lancement, la fenêtre Bienvenue propose de brancher Claude Code (des hooks ajoutés à
`~/.claude/settings.json`, copie du fichier faite avant).

- App : `~/.app/cube-hub` (lancée toute seule par l'extension, via D-Bus).
- Réglages : `~/.config/cube-hub/settings.json` ; sessions : `~/.cube-widget/`.
- Secrets Telegram (token du bot, secret du code) : trousseau GNOME, jamais dans un fichier.
- Désinstaller : `./uninstall.sh` (retire aussi les hooks de Claude Code).

## Développement

- Tests : `python3 -m unittest discover tests`
- Rendus sans fenêtre visible : `tools/headless.sh python3 tools/hub-snapshot.py out.png`,
  `tools/headless.sh python3 tools/settings-snapshot.py <page|welcome> out.png`,
  `gjs -m tools/widget-render.js`.

Licence MIT (comme l'original).
