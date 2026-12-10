"""Start: ohne Angaben das Fenster, mit Angaben die Kommandozeile.

    spp-zu-tcraft                          Fenster öffnen
    spp-zu-tcraft datei.spp [ziel.tcraft] [--aufloesung 2048] [--texturecraft PFAD]
    spp-zu-tcraft --pruefen                prüft, ob alle Teile geladen werden (für den Release-Bau)
    spp-zu-tcraft --fenster-probe          öffnet und schließt das Fenster einmal
"""
import argparse
import os
import sys


def main():
    # Ohne Konsole (Windows-Fenster-exe) gibt es kein stdout/stderr
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
    args = sys.argv[1:]
    if not args or args[0].startswith("-psn"):
        from .fenster import main as fenster
        return fenster()
    if args[0] == "--pruefen":
        import h5py  # noqa: F401
        import lz4.block
        import numpy as np
        from PIL import Image  # noqa: F401

        from . import VERSION, umwandeln, zerlegen  # noqa: F401
        from .spp import dokument_lesen  # noqa: F401
        assert lz4.block.decompress(lz4.block.compress(b"spp" * 100)) == b"spp" * 100
        assert np.allclose(zerlegen.srgb(zerlegen.lin(np.linspace(0, 1, 11))), np.linspace(0, 1, 11), atol=1e-6)
        print("spp-zu-tcraft", VERSION, "ok")
        return 0
    if args[0] == "--fenster-probe":
        from .fenster import main as fenster
        return fenster(probe=True)
    ap = argparse.ArgumentParser(prog="spp-zu-tcraft",
                                 description="Substance-Painter-Projekt (.spp) in TextureCraft-Projekt (.tcraft) umwandeln")
    ap.add_argument("spp")
    ap.add_argument("ziel", nargs="?")
    ap.add_argument("--aufloesung", "--resolution", type=int, default=2048, choices=[512, 1024, 2048, 4096])
    ap.add_argument("--texturecraft", help="TextureCraft: Programm, AppImage oder texturecraft-cli")
    a = ap.parse_args(args)
    from .umwandeln import umwandeln
    ziel = a.ziel or os.path.splitext(a.spp)[0] + ".tcraft"

    def melden(text, anteil=None):
        print(("[%3d %%] " % round(anteil * 100) if anteil is not None else "        ") + text, flush=True)
    b = umwandeln(a.spp, ziel, a.aufloesung, a.texturecraft, melden)
    print()
    print(b.text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
