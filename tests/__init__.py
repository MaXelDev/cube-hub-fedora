# Settings of the tests stay out of the real ones (~/.config/cube-hub, ~/.cube-widget).
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = _tmp
os.environ["CUBE_WIDGET_DIR"] = _tmp
