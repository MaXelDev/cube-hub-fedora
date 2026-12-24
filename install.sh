#!/bin/sh
# Installs Cube Hub for the current user (no root): the app in ~/.app/cube-hub, its menu
# entry, its D-Bus activation and the GNOME Shell extension. Run it again to update.
# What is missing on Fedora is installed with dnf, which asks first (the only step with sudo).
set -eu
SRC=$(cd "$(dirname "$0")" && pwd)
DEST="${CUBE_HUB_DIR:-$HOME/.app/cube-hub}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
UUID=cubehub@maxel
EXT="$DATA/gnome-shell/extensions/$UUID"

PACKAGES="python3-gobject gtk4 vte291-gtk4 libsecret gstreamer1-plugins-base python3-qrcode"
READY='import gi, qrcode
for name, version in (("Gtk", "4.0"), ("Vte", "3.91"), ("Secret", "1"), ("Gst", "1.0")):
    gi.require_version(name, version)'
# The cube's images are ready in the release's archive; from the git repository they are made here.
if [ ! -d "$SRC/resources/frames/card" ]; then
    PACKAGES="$PACKAGES python3-pillow"
    READY="import PIL
$READY"
fi

[ "$(id -u)" != 0 ] || { echo "Lance install.sh sans sudo : l'app s'installe pour ton compte."; exit 1; }
command -v gnome-shell >/dev/null || { echo "Il faut le bureau GNOME (le widget est une extension GNOME Shell)."; exit 1; }
if ! python3 -c "$READY" 2>/dev/null; then
    if ! command -v dnf >/dev/null; then
        echo "Installe d'abord l'équivalent de ces paquets Fedora : $PACKAGES"
        exit 1
    fi
    echo "→ bibliothèques manquantes"
    sudo dnf install $PACKAGES
    python3 -c "$READY"
fi
[ -d "$SRC/resources/frames/card" ] || python3 "$SRC/tools/make_frames.py"

echo "→ app dans $DEST"
mkdir -p "$DEST"
rm -rf "$DEST/cubehub" "$DEST/hook" "$DEST/resources"
cp -r "$SRC/cubehub" "$SRC/hook" "$SRC/resources" "$SRC/LICENSE" "$DEST/"
find "$DEST" -name __pycache__ -prune -exec rm -rf {} +
cat > "$DEST/cube-hub" <<EOF
#!/bin/sh
cd "$DEST" && exec python3 -m cubehub "\$@"
EOF
chmod +x "$DEST/cube-hub" "$DEST/hook/cube-hook"

echo "→ menu des applications et activation D-Bus"
mkdir -p "$DATA/applications" "$DATA/dbus-1/services"
cat > "$DATA/applications/io.github.CubeHub.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Cube Hub
Comment=Tes sessions Claude Code en un coup d'œil
Exec=$DEST/cube-hub
Icon=$DEST/resources/icon.png
Categories=Development;Utility;
DBusActivatable=false
StartupNotify=false
EOF
cat > "$DATA/dbus-1/services/io.github.CubeHub.service" <<EOF
[D-BUS Service]
Name=io.github.CubeHub
Exec=$DEST/cube-hub --background
EOF

echo "→ extension GNOME Shell ($UUID)"
rm -rf "$EXT"   # also a development symlink
mkdir -p "$EXT"
cp -r "$SRC/extension/$UUID/"*.js "$SRC/extension/$UUID/metadata.json" "$SRC/extension/$UUID/schemas" "$EXT/"
cp -r "$SRC/resources/frames" "$EXT/frames"
glib-compile-schemas "$EXT/schemas"
enabled=$(gsettings get org.gnome.shell enabled-extensions)
case "$enabled" in
    *"'$UUID'"*) ;;
    "@as []") gsettings set org.gnome.shell enabled-extensions "['$UUID']" ;;
    *) gsettings set org.gnome.shell enabled-extensions "$(echo "$enabled" | sed "s/]\$/, '$UUID']/")" ;;
esac
# A running app (older copy) is stopped, so the next start uses this one.
gdbus call --session -d io.github.CubeHub -o /io/github/CubeHub -m io.github.CubeHub.Quit >/dev/null 2>&1 || true

echo "Installé. Sous Wayland, déconnecte-toi puis reconnecte-toi pour charger l'extension :"
echo "le cube apparaît alors en haut à droite (Ctrl+Alt+W pour le montrer ou le cacher)."
