# Cube Hub pour Fedora

Portage Linux non officiel (GNOME, Wayland) de [Cube Hub](https://github.com/Harlo9/cube-hub), l'app macOS
de [Harlo9](https://github.com/Harlo9) : tes sessions
Claude Code en cartes, avec un cube animé — bleu quand Claude bosse, orange quand il attend ta
réponse, vert quand c'est fini.

![Le widget](docs/widget.png)

![La fenêtre Cube Hub, en mode démo](docs/hub.png)

- **Widget** (extension GNOME Shell) : cartes toujours au-dessus, en haut à droite. Clic : replier,
  double-clic sur une carte : ouvrir sa session, glisser : déplacer, clic droit : menu.
  `Ctrl+Alt+W` le montre ou le cache. Mini cube dans la barre du haut.
- **Cube Hub** : tes projets Claude Code dans une fenêtre, chacun dans son terminal, rangés par thèmes
  (glisser-déposer).
- **Sons**, **Réglages** (7 pages) et **Telegram** : notifications sur ton téléphone quand tu n'es pas
  devant l'ordi, et réponses à tes sessions depuis Telegram derrière un code à 6 chiffres (TOTP).

## État

Développé et utilisé sur Fedora 44 avec GNOME 50, non testé ailleurs. Le widget et le lancement de
Claude Code dans le Hub fonctionnent. Telegram est écrit et couvert par des tests automatiques, mais n'a
pas encore été essayé avec un vrai bot.

## Installation

```sh
sudo dnf install python3-gobject gtk4 vte291-gtk4 libsecret gstreamer1-plugins-base python3-qrcode python3-pillow
git clone https://github.com/MaXelDev/cube-hub-fedora
cd cube-hub-fedora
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

## Voir aussi

[iPad Screen](https://github.com/MaXelDev/ipad-screen) affiche le cube sur un vieil iPad branché au PC.

## Crédits

Design, images du cube et app d'origine : [Cube Hub](https://github.com/Harlo9/cube-hub), © 2026 Harlo9.
Licence MIT, comme l'original : voir [LICENSE](LICENSE).
