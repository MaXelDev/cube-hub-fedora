"""Cube Hub, without a console window (Start menu, launch with Windows)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cubehub.app import main  # noqa: E402

sys.exit(main())
