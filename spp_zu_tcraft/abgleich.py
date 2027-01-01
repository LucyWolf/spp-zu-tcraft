"""Abgleich mit Painters fertigem Bild: Masken dort richten, wo der Nachbau eine andere Farbe zeigt.

Painter speichert nur die Malschritte, nicht die fertige Form jeder Maske. Manches lässt sich daraus nicht genau
nachrechnen (Filter, die nur Painter kennt, Striche, deren Wirkung Painter anders legt). Painters fertiges Bild steckt
aber in jeder Datei. An jeder Stelle mit falscher Farbe wird die oberste Ebene gesucht, deren Farbe dort Painters
Ergebnis ergibt: ihre Maske wird dort geöffnet, deckende Ebenen darüber werden dort geschlossen. Durchscheinende
Ebenen darüber (Multiplizieren, Überlagern, geringe Deckkraft) bleiben und werden mitgerechnet. Was so nicht
aufgeht, bleibt wie nachgebaut: es kommt keine Bild-Ebene dazu, alles bleibt bemalbar."""
from __future__ import annotations

import numpy as np

from . import zerlegen as zl

TOLERANZ = 8  # wie im Vergleich mit Painter (8 von 255 je Farbkanal)


def _mischen(a, c, t, modus):
    """Farbe c (linear) mit Anteil t über a legen, wie die Mischmodi rechnen. None: Modus unbekannt."""
    if modus == "Normal":
        b = np.broadcast_to(c, a.shape)
    elif modus == "Multiply":
        b = a * c
    elif modus == "Screen":
        b = 1 - (1 - a) * (1 - c)
    elif modus == "Overlay":
        b = np.where(a < 0.5, 2 * a * c, 1 - 2 * (1 - a) * (1 - c))
    elif modus == "LinearDodge":
        b = np.minimum(a + c, 1)
    elif modus == "Darken":
        b = np.minimum(a, c)
    elif modus == "Lighten":
        b = np.maximum(a, c)
    else:
        return None
    return a + (b - a) * t[:, None]


def _eintraege(nodes):
    """Sichtbare Ebenen unten -> oben mit ihren Gruppen (äußerste zuerst)."""
    out = []

    def geh(ns, vorfahren):
        for n in ns:
            if not n["sichtbar"]:
                continue
            if n["art"] == "gruppe":
                geh(n["kinder"], vorfahren + [n])
            elif n["art"] == "fuellung":
                out.append((n, vorfahren))
    geh(nodes, [])
    return out


def _standard(n):
    """Wirkung ohne eigenes Maskenbild: ohne Maske voll, mit leerer Maske oder als Malebene ohne Striche nichts."""
    return 0.0 if (n.get("hatMaske") or n.get("malt")) else 1.0


def _farbe(n):
    """Einheitliche Grundfarbe (linear) oder None (Bild, Projektion, mehrfarbig gemalt, keine Grundfarbe)."""
    q = (n.get("q") or {}).get("baseColor")
    if not q or q[0] != "u" or "baseColor" in (n.get("platziert") or {}):
        return None
    return np.asarray(q[1][:3], np.float32)


def _wirkt(n):
    q = n.get("q") or {}
    if "baseColor" not in q and "baseColor" not in (n.get("platziert") or {}):
        return False
    return n.get("mix", {}).get("baseColor", ("Normal", 1.0, None))[1] > 0.004


def abgleichen(nodes, painter, falsch):
    """painter: Painters Grundfarbe (H, W, 3) uint8 sRGB; falsch: (H, W) bool, wo der Nachbau abweicht.
    Ändert die ``maskenbild`` der Knoten. Gibt (gerichtete Pixel, Anzahl geänderter Ebenen) zurück."""
    H, W = falsch.shape
    idx = np.flatnonzero(falsch)
    if not len(idx):
        return 0, 0
    ziel = painter.reshape(-1, 3)[idx].astype(np.int16)
    eintraege = [(n, vf) for n, vf in _eintraege(nodes) if _wirkt(n)]
    eigen = {}

    def eigen_an(n):
        w = eigen.get(id(n))
        if w is None:
            m = n.get("maskenbild")
            w = (np.asarray(m).reshape(-1)[idx].astype(np.float32) if m is not None
                 else np.full(len(idx), _standard(n), np.float32))
            eigen[id(n)] = w
        return w
    info = []
    for n, vf in eintraege:
        gruppe = np.ones(len(idx), np.float32)
        gruppen_normal = True
        gruppen_deckung = 1.0
        for g in vf:
            gruppe = gruppe * eigen_an(g)
            gm, gop, _ = g.get("mix", {}).get("baseColor", ("Normal", 1.0, None))
            gruppen_normal &= gm == "Normal"
            gruppen_deckung *= gop
        modus, op, _ = n.get("mix", {}).get("baseColor", ("Normal", 1.0, None))
        info.append({
            "n": n, "gruppe": gruppe.astype(np.float16), "farbe": _farbe(n), "modus": modus,
            "op": op * gruppen_deckung, "gruppen_normal": gruppen_normal,
            # deckt ganz zu: wird dort geschlossen, wo eine Ebene darunter die Farbe liefert
            "deckt": modus == "Normal" and op * gruppen_deckung >= 0.999 and gruppen_normal,
        })
    offen = np.ones(len(idx), bool)
    auf, zu = {}, {}  # id(Knoten) -> Liste von Positionen in idx
    for i in range(len(info) - 1, -1, -1):
        L = info[i]
        if L["farbe"] is None or not L["deckt"]:
            continue
        P = np.flatnonzero(offen & (L["gruppe"] >= 0.99))
        if not len(P):
            continue
        farbe = np.repeat(L["farbe"][None], len(P), 0)
        gut = np.ones(len(P), bool)
        for J in info[i + 1:]:
            if J["deckt"]:
                continue
            t = eigen_an(J["n"])[P] * J["gruppe"][P].astype(np.float32) * J["op"]
            wirkt = t > 0.004
            if not wirkt.any():
                continue
            neu = None
            if J["farbe"] is not None and J["gruppen_normal"]:
                neu = _mischen(farbe, J["farbe"], t, J["modus"])
            if neu is None:
                gut &= ~wirkt
            else:
                farbe = neu
        vorhersage = np.rint(zl.srgb(farbe) * 255).astype(np.int16)
        gut &= np.abs(vorhersage - ziel[P]).max(1) <= TOLERANZ
        sel = P[gut]
        if not len(sel):
            continue
        if (eigen_an(L["n"])[sel] < 0.999).any():
            auf.setdefault(id(L["n"]), [L["n"]]).append(sel)
        for J in info[i + 1:]:
            if not J["deckt"]:
                continue
            s = sel[eigen_an(J["n"])[sel] * J["gruppe"][sel].astype(np.float32) > 0.001]
            if len(s):
                zu.setdefault(id(J["n"]), [J["n"]]).append(s)
        offen[sel] = False
    geaendert = set()
    for wert, liste in ((1.0, auf), (0.0, zu)):
        for n, *teile in liste.values():
            m = n.get("maskenbild")
            if m is None:
                m = np.full((H, W), _standard(n), np.float32)
            else:
                m = np.array(m, np.float32)
            m.reshape(-1)[idx[np.concatenate(teile)]] = wert
            n["maskenbild"] = m
            geaendert.add(id(n))
    return int((~offen).sum()), len(geaendert)
