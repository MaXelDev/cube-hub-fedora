#!/bin/sh
# Removes Cube Hub: its Claude Code hooks (a copy of settings.json is made first), the
# extension, the menu entry and ~/.app/cube-hub. Your settings stay in ~/.config/cube-hub.
set -u
DEST="${CUBE_HUB_DIR:-$HOME/.app/cube-hub}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
UUID=cubehub@maxel
gdbus call --session -d io.github.CubeHub -o /io/github/CubeHub -m io.github.CubeHub.Quit >/dev/null 2>&1
[ -d "$DEST/cubehub" ] && (cd "$DEST" && python3 -c 'from cubehub.claude_hooks import ClaudeHooks as H; h = H(); h.state != "disconnected" and h.disconnect()') \
    && echo "→ hooks Claude Code retirés"
gnome-extensions disable "$UUID" 2>/dev/null
gsettings set org.gnome.shell enabled-extensions "$(gsettings get org.gnome.shell enabled-extensions | sed "s/, '$UUID'//; s/'$UUID', //; s/'$UUID'//")"
rm -rf "$DATA/gnome-shell/extensions/$UUID" "$DATA/applications/io.github.CubeHub.desktop" \
    "$DATA/dbus-1/services/io.github.CubeHub.service" "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/io.github.CubeHub.desktop" "$DEST"
echo "Cube Hub désinstallé (réglages gardés dans ~/.config/cube-hub, sessions dans ~/.cube-widget)."
