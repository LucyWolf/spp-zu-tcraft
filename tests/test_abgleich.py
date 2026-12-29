"""Abgleich: Masken nach Painters fertigem Bild richten."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from spp_zu_tcraft import abgleich, zerlegen as zl


def knoten(name, farbe, maske=None, mix=None, hat_maske=True, sichtbar=True):
    return {"name": name, "art": "fuellung", "sichtbar": sichtbar, "hatMaske": hat_maske,
            "q": {"baseColor": ("u", list(farbe))}, "mix": mix or {}, "maskenbild": maske}


def painter(lin):
    return np.rint(zl.srgb(np.asarray(lin, np.float32)) * 255).astype(np.uint8)


def test_deckende_ebene_wird_geschlossen_untere_geoeffnet():
    H = W = 4
    rot = (0.5, 0.0, 0.0)
    weiss = (1.0, 1.0, 1.0)
    unten = knoten("Grund", rot, hat_maske=False)
    oben = knoten("Weiß", weiss, np.zeros((H, W), np.float32))
    oben["maskenbild"][1, 1] = 1.0  # ein weißer Fleck, den Painter nicht zeigt
    ziel = np.tile(painter(rot), (H, W, 1))
    falsch = np.zeros((H, W), bool)
    falsch[1, 1] = True
    n, ebenen = abgleich.abgleichen([unten, oben], ziel, falsch)
    assert n == 1 and ebenen == 1
    assert oben["maskenbild"][1, 1] == 0.0 and oben["maskenbild"].sum() == 0


def test_multiplizieren_darueber_wird_mitgerechnet():
    H = W = 2
    schwarz = (0.02, 0.02, 0.02)
    grau = (0.3, 0.3, 0.3)
    mal = (0.5, 0.5, 0.5)
    a = knoten("Grau", grau, hat_maske=False)
    b = knoten("Schwarz", schwarz, np.zeros((H, W), np.float32))
    c = knoten("Multipliziert", mal, np.ones((H, W), np.float32), mix={"baseColor": ("Multiply", 1.0, 4)})
    ziel = np.tile(painter(np.asarray(schwarz) * np.asarray(mal)), (H, W, 1))
    falsch = np.ones((H, W), bool)
    n, _ = abgleich.abgleichen([a, b, c], ziel, falsch)
    assert n == H * W
    assert (b["maskenbild"] == 1).all() and (c["maskenbild"] == 1).all()


def test_ohne_passende_farbe_bleibt_alles():
    H = W = 2
    a = knoten("Grau", (0.3, 0.3, 0.3), hat_maske=False)
    ziel = np.zeros((H, W, 3), np.uint8) + 200
    n, ebenen = abgleich.abgleichen([a], ziel, np.ones((H, W), bool))
    assert n == 0 and ebenen == 0


def test_bild_darueber_verhindert_abgleich():
    H = W = 2
    rot = (0.5, 0.0, 0.0)
    a = knoten("Grund", rot, hat_maske=False)
    b = knoten("Bild", (0, 0, 0), np.ones((H, W), np.float32), mix={"baseColor": ("Overlay", 0.5, 11)})
    b["q"] = {"baseColor": ("b", "x")}
    n, _ = abgleich.abgleichen([a, b], np.tile(painter(rot), (H, W, 1)), np.ones((H, W), bool))
    assert n == 0


def test_gruppe_ohne_mischung():
    """Gruppen (und manche Ebenen) haben gar keinen Eintrag "mix" — das darf nicht abbrechen."""
    H = W = 2
    rot = (0.5, 0.0, 0.0)
    a = knoten("Grund", rot, hat_maske=False)
    b = knoten("Weiß", (1, 1, 1), np.ones((H, W), np.float32))
    del b["mix"]
    g = {"name": "Gruppe", "art": "gruppe", "sichtbar": True, "hatMaske": False, "kinder": [b]}
    n, _ = abgleich.abgleichen([a, g], np.tile(painter(rot), (H, W, 1)), np.ones((H, W), bool))
    assert n == H * W and (b["maskenbild"] == 0).all()


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
