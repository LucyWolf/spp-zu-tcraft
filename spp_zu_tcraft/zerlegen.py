"""Ebenenaufbau aus Painter lesen und die Masken aus dem fertigen Ergebnis zurückrechnen.

Painter speichert Masken meist als Pinselstriche auf dem 3D-Modell. Die lassen sich außerhalb von Painter
nicht genau nachspielen. Deshalb rechnen wir rückwärts: Für jedes Pixel des fertigen Ergebnisses wird
gesucht, welche Farbebenen (einheitliche Farbe) es in welchem Anteil erklären. Daraus entstehen die Masken.
"""
from __future__ import annotations

import numpy as np

from .spp import KANAL
from .texte import tr

# Painter-Mischmodi: 0 = Kanal aus, 1 = Ersetzen (bei voller Deckkraft wie Normal), 2 = Normal, ...
AUS = 0
# Painters Mischmodi nach Nummer, wie TextureCraft sie nennt (Nummern aus zayphir/spp-to-pawpaint, MIT, dort an
# Painter nachgemessen). 1 Ersetzen wirkt bei Ebenen wie Normal; 25 Durchreichen gilt für Ordner, bei einer
# einzelnen Ebene ist es Normal. 26-28 (Normal-Map-Kombinationen) kennt TextureCraft nicht.
MISCHMODUS = {
    1: "Normal", 2: "Normal", 3: "Darken", 4: "Multiply", 5: "ColorBurn", 6: "LinearBurn", 7: "Lighten",
    8: "Screen", 9: "ColorDodge", 10: "LinearDodge", 11: "Overlay", 12: "SoftLight", 13: "HardLight",
    14: "VividLight", 15: "LinearLight", 16: "PinLight", 17: "Difference", 18: "Exclusion", 19: "Tint",
    20: "Saturation", 21: "Color", 22: "Value", 23: "Divide", 24: "InverseDivide", 25: "Normal",
    29: "Subtract", 30: "InverseSubtract", 31: "SignedAddition",
}
TOLERANZ = 0.02


def lin(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)


# ---------------------------------------------------------------- Painter-Ebenen -> Knoten

def anker_sammeln(materialien):
    """{uid: Ebene} aller Anker. Ein Anker merkt sich den Inhalt seiner Ebene; andere Ebenen holen sich über
    eine Referenz von dort ihre Farbe (z. B. Farbpaletten-Ebenen wie "Color Rose red")."""
    anker = {}

    def geh(items):
        for it in items or []:
            if not it:
                continue
            for a in (it.get("actions") or {}).get("items", []) or []:
                if a and a.get("__class") == "DataActionAnchor" and a.get("uid") is not None:
                    anker[a["uid"]] = it
            if it.get("__class") == "DataLayerGroup":
                geh((it.get("subStack") or {}).get("items"))
    for m in materialien:
        geh(m.stapel)
    return anker


def _stufen(wert, lv):
    """Painters Tonwertkorrektur einer Referenz auf einen einheitlichen Wert anwenden."""
    if not lv:
        return wert
    out = []
    for i, x in enumerate(wert):
        k = min(i, 2)
        i0 = float((lv.get("inputMinimum") or [0, 0, 0])[k])
        i1 = float((lv.get("inputMaximum") or [1, 1, 1])[k])
        o0 = float((lv.get("outputMinimum") or [0, 0, 0])[k])
        o1 = float((lv.get("outputMaximum") or [1, 1, 1])[k])
        g = float((lv.get("gamma") or [1, 1, 1])[k]) or 1.0
        t = min(max((x - i0) / max(i1 - i0, 1e-6), 0.0), 1.0) ** (1 / g)
        out.append(o0 + (o1 - o0) * t)
    return out


def _quellen(it, anker=None, tiefe=0):
    """Je Kanal: ("u", Wert) einheitlich, ("b", Bildadresse) Bild, ("p", Klasse) nicht übertragbar."""
    q = {}
    for a in (it.get("actions") or {}).get("items", []) or []:
        if not a or a.get("__class") != "DataActionFill":
            continue
        for s in a.get("sources") or []:
            if not s:
                continue
            bits = s.get("channelTypes") or 0
            c = s.get("__class")
            for bit, ch in KANAL.items():
                if not bits & bit:
                    continue
                if c == "DataSourceUniform" and s.get("color") is not None:
                    q[ch] = ("u", list(s["color"]))
                elif c == "DataSourceBitmap":
                    adr = _bild_adresse(s)
                    q[ch] = ("b", adr) if adr else ("p", c)
                elif c == "DataSourceReference" and anker and tiefe < 8:
                    quelle = (s.get("reference") or {}).get("source")
                    if isinstance(quelle, (list, tuple)) and quelle:  # neuere Painter: (Anker-Nummer, Ausgang)
                        quelle = quelle[0]
                    ziel = anker.get(quelle)
                    zq = _quellen(ziel, anker, tiefe + 1).get(ch) if ziel is not None else None
                    if zq and zq[0] == "u":
                        q[ch] = ("u", _stufen(zq[1], s.get("levels")))
                    elif zq:
                        q[ch] = zq
                    else:
                        q[ch] = ("p", c)
                else:
                    q[ch] = ("p", c)
    return q


def _bild_adresse(s):
    """Die Ressourcen-Adresse irgendwo in einer Bitmap-Quelle finden (Feldname schwankt je Painter-Version)."""
    if isinstance(s, str):
        return s if "version=" in s or s.startswith("resource://") else None
    if isinstance(s, dict):
        for k, v in s.items():
            if k == "__class":
                continue
            r = _bild_adresse(v)
            if r:
                return r
    if isinstance(s, list):
        for v in s:
            r = _bild_adresse(v)
            if r:
                return r
    return None


def _mischung(it):
    out = {}
    for b in it.get("perChannelBlending") or []:
        if not b:
            continue
        for bit, ch in KANAL.items():
            if b.get("channelTypes", 0) & bit:
                out[ch] = (MISCHMODUS.get(b.get("blendingMode"), "Normal"), float(b.get("opacity", 1.0)),
                           b.get("blendingMode"))
    return out


MALSCHRITTE = ("DataActionPaint", "DataActionEraser", "DataActionSmudge")


def _schritt_klassen(items):
    """Klassen aller Schritte, Gruppen aufgelöst, ohne Anker."""
    out = []
    for a in items or []:
        if not a:
            continue
        if a.get("__class") == "DataActionGroup":
            out += _schritt_klassen((a.get("subStack") or {}).get("items"))
        elif a.get("__class") != "DataActionAnchor":
            out.append(a.get("__class"))
    return out


def knoten(it, anker=None):
    n = {"name": it.get("label") or "Ebene", "sichtbar": bool(it.get("enabled", True)),
         "hatMaske": it.get("maskActions") is not None, "maske": None,
         "klasse": it.get("__class"), "hinweise": [], "roh": it}
    if it.get("__class") == "DataLayerGroup":
        n["art"] = "gruppe"
        n["kinder"] = [knoten(c, anker) for c in ((it.get("subStack") or {}).get("items") or [])]
    else:
        n["art"] = "fuellung"
        n["q"] = _quellen(it, anker)
        n["mix"] = _mischung(it)
        hatte = bool(n["mix"])
        for ch, (mode, op, roh) in list(n["mix"].items()):
            if roh == AUS:  # Kanal in Painter ausgeschaltet
                n["q"].pop(ch, None)
                del n["mix"][ch]
        alles_aus = hatte and not n["mix"]  # wirkt auf keinen Kanal (z. B. reine Datenebene eines Smart Materials)
        # Anker sind nur Merkpunkte für Referenzen, kein Inhalt
        acts = [a.get("__class") for a in ((it.get("actions") or {}).get("items") or [])
                if a and a.get("__class") != "DataActionAnchor"]
        n["fremd"] = not alles_aus and (any(a != "DataActionFill" for a in acts) or any(v[0] == "p" for v in n["q"].values()))
        # gemalter Inhalt (Pinsel, Radierer, Verwischen) wird wie eine Maske nachgespielt, siehe Nachbau.inhalt
        flach = _schritt_klassen((it.get("actions") or {}).get("items"))
        n["malt"] = not alles_aus and any(k in MALSCHRITTE for k in flach)
        if n["fremd"] and any(k not in MALSCHRITTE + ("DataActionFill",) for k in flach):
            n["hinweise"].append(tr("enthält Pinselstriche oder Effekte, die nicht übertragen werden"))
        fremd = {}
        for ch, (k, v) in n["q"].items():
            if k == "p":
                fremd.setdefault(v.replace("DataSource", ""), []).append(ch)
        for art, chs in fremd.items():
            n["hinweise"].append(tr("%s (%s) gibt es in TextureCraft nicht, dieser Kanal bleibt leer")
                                 % ({"Procedural": tr("Substance-Prozedur")}.get(art, art), ", ".join(chs)))
        for ch, (mode, op, roh) in n["mix"].items():
            if roh not in MISCHMODUS:
                n["hinweise"].append(tr("Mischmodus %s (%s) unbekannt, als Normal übernommen") % (roh, ch))
    return n


def alle(nodes):
    for n in nodes:
        yield n
        if n["art"] == "gruppe":
            yield from alle(n["kinder"])


# ---------------------------------------------------------------- Rückrechnung

def _einheiten(nodes, maskziel=None, an=True, out=None):
    """Sichtbare Füllungen mit Grundfarbe, unten -> oben, mit dem Knoten, dessen Maske sie steuert."""
    if out is None:
        out = []
    for n in nodes:
        sicht = an and n["sichtbar"]
        ziel = n if n["hatMaske"] else maskziel
        if n["art"] == "gruppe":
            _einheiten(n["kinder"], ziel, sicht, out)
        elif sicht and "baseColor" in n["q"] and not n.get("platzbild"):
            out.append((n, ziel))
    return out


def _uwert(q, ch):
    return q[ch][1][0] if ch in q and q[ch][0] == "u" else None


def zerlegen(nodes, F, Fr=None, melden=lambda s: None):
    """F: fertige Grundfarbe linear (H,W,3), Fr: fertige Rauheit (H,W) 0..1.

    Gibt (masken, rest, frei) zurück: masken = {id(knoten): (knoten, maske)}, rest = Restfehler je Pixel
    (unendlich, wo nichts erklärt werden konnte), frei = die unterste Schicht ist keine einheitliche Farbe."""
    H, W = F.shape[:2]
    E = _einheiten(nodes)
    basis = -1
    for i, (n, z) in enumerate(E):
        if z is None:
            basis = i
    kand = []  # (farbe, ziel, deckkraft, rauheit)
    if basis >= 0 and E[basis][0]["q"]["baseColor"][0] == "u" and \
            E[basis][0]["mix"].get("baseColor", ("Normal", 1, 2))[0] == "Normal":
        bq = E[basis][0]["q"]
        kand.append((np.array(bq["baseColor"][1][:3]), None, 1.0, _uwert(bq, "roughness")))
        frei = False
    elif basis >= 0:
        frei = True  # Grundlage ist Bild oder Prozedur: nur eindeutige Treffer zählen
    else:
        kand.append((np.zeros(3), None, 1.0, 0.0))
        frei = False
    for n, z in E[basis + 1:]:
        q = n["q"]["baseColor"]
        if q[0] != "u" or z is None:
            continue
        mode, op, _ = n["mix"].get("baseColor", ("Normal", 1.0, 2))
        if mode != "Normal" or op <= 0.01:
            continue
        kand.append((np.array(q[1][:3]), z, op, _uwert(n["q"], "roughness")))
    masken = {}
    for c, z, op, _ in kand:
        if z is not None and id(z) not in masken:
            masken[id(z)] = (z, np.zeros((H, W), np.float32))
    Fp = F.reshape(-1, 3).astype(np.float32)
    if not kand or (len(kand) <= 1 and not frei):
        rest = np.full(len(Fp), np.inf, np.float32)
        if kand:
            rest = np.sqrt(np.sum((Fp - kand[0][0]) ** 2, 1))
        return masken, rest.reshape(H, W), frei
    best_err = np.full(len(Fp), np.inf, np.float32)
    best = np.zeros((len(Fp), 3), np.float32)  # j, k, t
    RO = [x[3] for x in kand]
    if frei:
        for k, (c, z, op, _) in enumerate(kand):
            d = np.linalg.norm(Fp - c, axis=1) if op >= 1 else np.linalg.norm(op * (Fp - c), axis=1)
            hit = d < TOLERANZ
            best[hit] = (-1, k, 1.0)
            best_err[hit] = d[hit] ** 2
    else:
        C = [x[0].astype(np.float32) for x in kand]
        rbase = next((x for x in RO if x is not None), 0.5)
        Frp = Fr.reshape(-1) if Fr is not None else None
        Wr = 0.3

        def rgeh(j):
            for i in range(j, -1, -1):
                if RO[i] is not None:
                    return RO[i]
            return rbase
        cerr = np.full(len(Fp), np.inf, np.float32)
        for k in range(len(C)):
            e = np.sum((Fp - C[k]) ** 2, 1)
            er = e + (Wr * (rgeh(k) - Frp) ** 2 if Frp is not None else 0)
            m = er <= best_err + 1e-9
            best_err[m] = er[m]
            cerr[m] = e[m]
            best[m] = (k, k, 1.0)
        for j in range(len(C)):
            for k in range(j + 1, len(C)):
                dv = C[k] - C[j]
                L = float(dv @ dv)
                rj = rgeh(j)
                rk = RO[k] if RO[k] is not None else rj
                t = np.ones(len(Fp), np.float32) if L < 1e-8 else np.clip(((Fp - C[j]) @ dv) / L, 0, 1)
                e = np.sum((C[j] + t[:, None] * dv - Fp) ** 2, 1)
                er = e + (Wr * (rj + t * (rk - rj) - Frp) ** 2 if Frp is not None else 0)
                m = er < best_err - 1e-7
                best_err[m] = er[m]
                cerr[m] = e[m]
                best[m] = np.c_[np.full(m.sum(), j), np.full(m.sum(), k), t[m]]
        best_err = cerr
    J = best[:, 0].astype(int)
    K = best[:, 1].astype(int)
    T = best[:, 2]
    ok = np.isfinite(best_err)
    for idx, (c, z, op, _) in enumerate(kand):
        if z is None:
            continue
        mk = masken[id(z)][1].reshape(-1)
        selk = (K == idx) & ok
        mk[selk] = np.maximum(mk[selk], np.clip(T[selk] / op, 0, 1))
        selj = (J == idx) & (K != idx) & ok
        mk[selj] = 1.0
    if not frei and Fr is not None:
        # Rauheit: Ebenen, deren Farbe verdeckt ist, deren Rauheit aber durchscheint
        Frp = Fr.reshape(-1)
        grenze = np.where(T > 0.98, K, J)
        braucht = np.zeros(len(Fp), bool)
        for kk in range(len(kand)):
            if RO[kk] is None:
                braucht |= (grenze == kk)
        offen = braucht & ok
        rb = RO[0] if RO[0] is not None else 0.0
        for s in range(1, len(kand)):
            if RO[s] is None or kand[s][1] is None:
                continue
            sel = offen & (s < grenze) & (np.abs(Frp - RO[s]) < TOLERANZ)
            if sel.any():
                masken[id(kand[s][1])][1].reshape(-1)[sel] = 1.0
                offen &= ~sel
        for s in range(1, len(kand)):
            if RO[s] is None or kand[s][1] is None or abs(RO[s] - rb) < 1e-6:
                continue
            sel = offen & (s < grenze)
            if sel.any():
                mk = masken[id(kand[s][1])][1].reshape(-1)
                mk[sel] = np.maximum(mk[sel], np.clip((Frp[sel] - rb) / (RO[s] - rb), 0, 1))
                offen &= ~sel
    rest = np.where(ok, np.sqrt(np.where(ok, best_err, 0)), np.inf).astype(np.float32)
    melden("%d Farbebenen, mittlerer Restfehler %.4f" % (len(kand), float(rest[ok].mean()) if ok.any() else -1))
    return masken, rest.reshape(H, W), frei
