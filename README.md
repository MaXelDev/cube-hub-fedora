# Cube Hub pour Windows et Linux

Tes sessions Claude Code en cartes, avec un cube animé : bleu quand Claude bosse, orange quand il attend ta réponse,
vert quand c'est fini.

Portages non officiels de [Cube Hub](https://github.com/Harlo9/cube-hub), l'app macOS de
[Harlo9](https://github.com/Harlo9).

![Le widget](docs/widget.png)

![La fenêtre Cube Hub, en mode démo](docs/hub.png)

- **Widget** : tes sessions en cartes, toujours au-dessus des fenêtres. Clic : replier, double-clic sur une carte :
  ouvrir sa session, glisser : déplacer, clic droit : menu. `Ctrl+Alt+W` le montre ou le cache.
- **Cube Hub** : tes projets Claude Code dans une fenêtre, chacun dans son terminal, rangés par thèmes
  (glisser-déposer).
- **Sons**, **Réglages** et **Telegram** : notifications sur ton téléphone quand tu n'es pas devant l'ordi, et réponses
  à tes sessions derrière un code à 6 chiffres (TOTP).

## Quelle version ?

| | Windows | Linux (Fedora) |
|---|---|---|
| Système | Windows 10 (1809) ou 11, 64 bits | Fedora avec GNOME, sous Wayland |
| À télécharger | `CubeHub-Setup-….exe` | `cube-hub-…-linux.tar.gz` |
| Le widget | une fenêtre transparente et une icône près de l'horloge | une extension GNOME Shell |
| Code | [`windows/`](windows) | la racine de ce dépôt |
| Testé sur | Windows 11 | Fedora 44, GNOME 50 |

Les deux se téléchargent dans les **[Releases](https://github.com/MaXelDev/cube-hub/releases/latest)**. Il faut aussi
[Claude Code](https://claude.com/claude-code).

Telegram est couvert par des tests automatiques, mais n'a pas encore été essayé avec un vrai bot.

## Installer sur Windows

1. Télécharge et ouvre `CubeHub-Setup-….exe`. Rien d'autre à installer, pas de droits administrateur.
2. L'installateur n'est pas signé : si Windows affiche « Windows a protégé votre ordinateur », clique sur
   **Informations complémentaires**, puis **Exécuter quand même**.

Mettre à jour : ouvre le nouvel installateur. Désinstaller : Paramètres → Applications → Cube Hub.
Raccourcis et détails : [windows/README.md](windows/README.md).

## Installer sur Linux (Fedora, GNOME)

```sh
tar xzf cube-hub-*-linux.tar.gz
cd cube-hub-*/
./install.sh
```

Les bibliothèques manquantes sont installées avec `dnf`, qui demande avant. Puis déconnecte-toi et reconnecte-toi :
Wayland charge les extensions à l'ouverture de session.

- App : `~/.app/cube-hub` (lancée toute seule par l'extension, via D-Bus). Réglages : `~/.config/cube-hub`.
- Secrets Telegram : trousseau GNOME, jamais dans un fichier.
- Mettre à jour : même chose avec la nouvelle archive. Désinstaller : `./uninstall.sh`.

## Au premier lancement

La fenêtre Bienvenue propose de brancher Claude Code : des hooks sont ajoutés à `~/.claude/settings.json`, après une copie
du fichier. Désinstaller les retire. L'état des sessions est noté dans `~/.cube-widget`.

## Développement

- Windows : voir [windows/README.md](windows/README.md#développer).
- Linux : `./install.sh` depuis le dépôt, tests avec `python3 -m unittest discover tests`, archive avec
  `python3 tools/make_archive.py <version>`. Rendus sans fenêtre visible :
  `tools/headless.sh python3 tools/hub-snapshot.py out.png`,
  `tools/headless.sh python3 tools/settings-snapshot.py <page|welcome> out.png`, `gjs -m tools/widget-render.js`.

## Voir aussi

[iPad Screen](https://github.com/MaXelDev/ipad-screen) affiche le cube sur un vieil iPad branché au PC.

## Crédits

Design, images du cube et app d'origine : [Cube Hub](https://github.com/Harlo9/cube-hub), © 2026 Harlo9.
Licence MIT, comme l'original : voir [LICENSE](LICENSE). Logiciels fournis avec la version Windows :
[THIRD-PARTY.md](windows/THIRD-PARTY.md).
