"""Substance-3D-Painter-Projekte (.spp) in TextureCraft-Projekte (.tcraft) umwandeln."""
import os
import sys

_basis = getattr(sys, "_MEIPASS", None)
_datei = os.path.join(_basis, "spp_zu_tcraft", "VERSION") if _basis else os.path.join(os.path.dirname(__file__), "VERSION")
try:
    with open(_datei, encoding="utf-8") as _f:
        VERSION = _f.read().strip()
except OSError:
    VERSION = "?"
