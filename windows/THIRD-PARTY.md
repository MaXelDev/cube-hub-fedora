# Logiciels tiers fournis avec Cube Hub pour Windows

| Logiciel | Licence |
|---|---|
| [Cube Hub](https://github.com/Harlo9/cube-hub), de Harlo9 : design, images du cube, app d'origine | MIT |
| [Python](https://www.python.org) | PSF (`runtime/LICENSE.txt`) |
| [Qt et PySide6](https://doc.qt.io/qtforpython-6/), dont Qt WebEngine | LGPL v3 ; sources : [code.qt.io](https://code.qt.io) |
| [Chromium](https://www.chromium.org), dans Qt WebEngine | BSD et autres |
| [FFmpeg](https://ffmpeg.org), dans Qt Multimedia | LGPL v2.1 |
| [pywinpty](https://github.com/andfoy/pywinpty), [xterm.js](https://xtermjs.org), [keyring](https://github.com/jaraco/keyring) | MIT |
| [Segno](https://github.com/heuer/segno), [pywin32-ctypes](https://github.com/enthought/pywin32-ctypes) | BSD |

Les bibliothèques Qt sont des fichiers `.dll` séparés, dans `runtime/Lib/site-packages/PySide6` : tu peux les remplacer
par ta propre version.
