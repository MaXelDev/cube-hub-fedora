import os

# GTK's Wayland input method crashes the app (notify_im_change on a gone widget) when the
# Hub rebuilds a focused terminal or field. shortcut: built-in IM only (accents, dead keys and
# Compose work; no IBus), drop it once GTK fixes gtk_im_context_wayland_get_global.
os.environ["GTK_IM_MODULE"] = "gtk-im-context-simple"

from .app import main  # noqa: E402

raise SystemExit(main())
