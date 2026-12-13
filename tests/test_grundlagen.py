"""Grundlagen ohne echte .spp-Datei: Leser, Rückrechnung, Übersetzung."""
import ast
import glob
import os
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from spp_zu_tcraft import spp, texte, zerlegen as zl  # noqa: E402


# ------------------------------------------------ document.bin

def _text(s):
    b = s.encode()
    return struct.pack("<I", len(b)) + b


def _objekt(klasse, felder, start):
    """Objekt (Typ 0x12) mit absoluter Endposition, wie Painter es schreibt."""
    rumpf = _text(klasse) + struct.pack("<H", len(felder))
    for name, (typ, wert) in felder:
        rumpf += _text(name) + bytes([typ]) + wert
    kopf = 1 + 1 + 4  # Typbyte, 0, Ende
    ende = start + kopf + len(rumpf)
    return bytes([0x12, 0]) + struct.pack("<I", ende) + rumpf


def test_dokument():
    start = 12
    # Endpositionen hängen von der Lage ab: erst die Länge ermitteln, dann richtig bauen
    felder = [("label", (0x10, _text("Ebene 1"))), ("enabled", (0x0a, b"\x01")),
              ("color", (0x03, struct.pack("<3f", 0.25, 0.5, 1.0))), ("leer", (0x12, b"\xff"))]
    d = b"\xdd\x2f\x7c\x1b" + b"\0" * 8 + _objekt("DataLayerColor", felder, start)
    o = spp.dokument_lesen(d)
    assert o["__class"] == "DataLayerColor"
    assert o["label"] == "Ebene 1" and o["enabled"] is True
    assert o["color"] == (0.25, 0.5, 1.0)
    assert o["leer"] is None
    # falsche Endposition muss auffallen
    kaputt = bytearray(d)
    kaputt[14] ^= 1
    try:
        spp.dokument_lesen(bytes(kaputt))
    except spp.SppFehler:
        pass
    else:
        raise AssertionError("falsche Endposition nicht erkannt")


def test_dokument_v1():
    """Version 1: Klasse einmal mit Feldplan, danach nur ihre Nummer; Kennung 0 = leeres Objekt."""
    u = lambda v: struct.pack("<I", v)  # noqa: E731
    klasse_ebene = u(0xFFFFFFFF) + _text("DataLayerColor") + u(4) + \
        _text("label") + u(16) + _text("enabled") + u(10) + _text("color") + u(3) + _text("kind") + u(19)
    kind = u(7) + u(0) + _text("Kind") + b"\x00" + struct.pack("<3f", 0, 0, 0) + u(0)  # Klasse 0 wiederverwendet
    wurzel = u(5) + klasse_ebene + _text("Oben") + b"\x01" + struct.pack("<3f", 0.25, 0.5, 1.0) + \
        u(2) + kind + u(0)  # zwei Einträge, der zweite leer
    d = b"\xdd\x2f\x7c\x1b" + u(1) + u(0) * 3 + wurzel
    o = spp.dokument_lesen(d)
    assert o["__class"] == "DataLayerColor" and o["label"] == "Oben" and o["enabled"] is True
    assert o["color"] == (0.25, 0.5, 1.0)
    assert len(o["kind"]) == 1 and o["kind"][0]["label"] == "Kind" and o["kind"][0]["enabled"] is False
    try:
        spp.dokument_lesen(d + b"\0")
    except spp.SppFehler:
        pass
    else:
        raise AssertionError("überzählige Bytes nicht erkannt")


def test_kanal_aus():
    it = {"__class": "DataLayerColor", "label": "Daten", "enabled": True, "maskActions": None,
          "actions": {"items": [{"__class": "DataActionFur"}]},
          "perChannelBlending": [{"__class": "DataBlending", "blendingMode": 0, "channelTypes": 1 | 128, "opacity": 1.0}]}
    n = zl.knoten(it)
    assert not n["fremd"] and not n["hinweise"] and not n["mix"]


# ------------------------------------------------ Qt-Kopf

def _qt(m):
    out = struct.pack(">I", len(m))
    for k, (t, v) in m.items():
        kb = k.encode("utf-16-be")
        out += struct.pack(">I", len(kb)) + kb + struct.pack(">IB", t, 0)
        if t in (2, 3):
            out += struct.pack(">I", v)
        else:
            vb = v.encode("utf-16-be")
            out += struct.pack(">I", len(vb)) + vb
    return out


def test_bild():
    import lz4.block
    w, h = 3, 2
    bgra = np.arange(w * h * 4, dtype=np.uint8).reshape(h, w, 4)
    roh = bgra.tobytes()
    z = lz4.block.compress(roh, store_size=False)
    kopf = _qt({"width": (3, w), "height": (3, h), "pitch": (3, w * 4), "format": (10, "BGRA8"),
                "compression": (10, "lz4"), "dataSizeRaw": (3, len(roh)), "dataSizeLZ4": (3, len(z))})
    a = spp._bild(kopf + z)
    assert a.shape == (h, w, 4)
    assert (a[..., 0] == bgra[..., 2]).all() and (a[..., 2] == bgra[..., 0]).all() and (a[..., 3] == bgra[..., 3]).all()


# ------------------------------------------------ Rückrechnung

def _fuell(name, farbe, rauheit=None, maske=True, sichtbar=True):
    q = {"baseColor": ("u", list(farbe))}
    if rauheit is not None:
        q["roughness"] = ("u", [rauheit])
    return {"name": name, "art": "fuellung", "sichtbar": sichtbar, "hatMaske": maske, "maske": None,
            "q": q, "mix": {}, "hinweise": []}


def test_zerlegen():
    H = W = 64
    grund = np.array([0.8, 0.8, 0.8])
    rot = np.array([0.9, 0.05, 0.05])
    blau = np.array([0.02, 0.1, 0.9])
    m_rot = np.zeros((H, W), np.float32)
    m_rot[10:40, 10:40] = 1
    m_rot[10:40, 40] = 0.5  # weicher Rand
    m_blau = np.zeros((H, W), np.float32)
    m_blau[30:50, 30:60] = 1
    F = grund * (1 - m_rot[..., None]) + rot * m_rot[..., None]
    F = F * (1 - m_blau[..., None]) + blau * m_blau[..., None]
    Fr = np.full((H, W), 0.5, np.float32)
    nodes = [_fuell("Grund", grund, 0.5, maske=False), _fuell("Rot", rot), _fuell("Blau", blau)]
    masken, rest, frei = zl.zerlegen(nodes, F.astype(np.float32), Fr)
    assert not frei
    mr = next(m for z, m in masken.values() if z["name"] == "Rot")
    mb = next(m for z, m in masken.values() if z["name"] == "Blau")
    # Blau: genau
    assert np.abs(mb - m_blau).max() < 0.02, np.abs(mb - m_blau).max()
    # Rot: dort, wo es nicht von Blau verdeckt ist, genau (darunter ist es egal)
    sicht = m_blau < 1
    assert np.abs(mr - m_rot)[sicht].max() < 0.02, np.abs(mr - m_rot)[sicht].max()
    assert rest.max() < 0.01


def test_knoten():
    it = {"__class": "DataLayerColor", "label": "Fell", "enabled": True, "maskActions": {"items": []},
          "actions": {"items": [{"__class": "DataActionFill", "sources": [
              {"__class": "DataSourceUniform", "channelTypes": 1, "color": (0.1, 0.2, 0.3)},
              {"__class": "DataSourceProcedural", "channelTypes": 2 | 128},
              {"__class": "DataSourceBitmap", "channelTypes": 8192,
               "bitmap": {"__class": "DataBitmap", "urlToBitmapRes": "/x?version=abc.image"}}]}]},
          "perChannelBlending": [{"__class": "DataBlending", "blendingMode": 4, "channelTypes": 1, "opacity": 0.5}]}
    n = zl.knoten(it)
    assert n["q"]["baseColor"] == ("u", [0.1, 0.2, 0.3])
    assert n["q"]["height"][0] == "p" and n["q"]["roughness"][0] == "p"
    assert n["q"]["metallic"] == ("b", "/x?version=abc.image")
    assert n["mix"]["baseColor"][:2] == ("Multiply", 0.5)
    assert n["fremd"] and n["hatMaske"]


# ------------------------------------------------ UV-Kacheln

def test_kachel_schluessel():
    # so in echten Painter-Dateien: 1001 und 1002
    assert spp.kachel_schluessel(0, 0)[0] == 3864292196
    assert spp.kachel_schluessel(1, 0)[0] == 14313749770897085689


def test_raster():
    from spp_zu_tcraft.umwandeln import Raster, _abdeckung
    r = Raster([(0, 0), (1, 0), (0, 1)], 4)
    assert (r.nu, r.nv) == (2, 2) and r.gekachelt
    assert r.feld(0, 0) == (slice(4, 8), slice(0, 4))  # unten links
    assert r.feld(1, 0) == (slice(4, 8), slice(4, 8))
    assert r.feld(0, 1) == (slice(0, 4), slice(0, 4))  # oben links
    # ein Dreieck in Kachel 1002 landet im rechten unteren Feld
    m = spp.Mesh("T", 0, np.zeros((3, 3), np.float32), None,
                 np.array([[1.1, 0.1], [1.9, 0.1], [1.9, 0.9]], np.float32), np.array([[0, 1, 2]]))
    cov = _abdeckung([m], 0, r)
    assert cov.shape == (8, 8) and cov[r.feld(1, 0)].any() and not cov[r.feld(0, 0)].any()
    assert not Raster([(0, 0)], 4).gekachelt


# ------------------------------------------------ Modell

def test_obj():
    m = spp.Mesh("Teil", 0, np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32), None,
                 np.array([[0, 0], [1, 0], [0, 1]], np.float32), np.array([[0, 1, 2]]))
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "m.obj")
        spp.obj_schreiben([m], ["Mein Material"], p)
        t = open(p, encoding="utf-8").read()
    assert "usemtl Mein Material" in t and "f 1/1 2/2 3/3" in t
    # Reihenfolge: Material 1 zuerst
    m2 = spp.Mesh("Zwei", 1, m.P, None, m.UV, m.F)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "m.obj")
        spp.obj_schreiben([m, m2], ["A", "B"], p, [1, 0])
        t = open(p, encoding="utf-8").read()
    assert t.index("usemtl B") < t.index("usemtl A") and "f 4/4 5/5 6/6" in t


# ------------------------------------------------ Übersetzung

def test_kanalformate():
    # Farbe: 8 Bit RGBA bleibt, 16F RGB bekommt volle Deckung, Grau wird zu RGB
    f = spp._einheitlich("baseColor", np.full((2, 2, 4), 0.5, np.float32))
    assert f.dtype == np.uint8 and f.shape == (2, 2, 4) and f[0, 0, 0] == 128
    f = spp._einheitlich("baseColor", np.full((2, 2, 3), 1.5, np.float32))
    assert (f[..., :3] == 255).all() and (f[..., 3] == 255).all()
    assert spp._einheitlich("baseColor", np.zeros((2, 2, 1), np.float32)).shape == (2, 2, 4)
    # Rauheit: (Wert, Deckung) aus RG, RGBA (Deckung im Alpha) oder L (volle Deckung)
    r = spp._einheitlich("roughness", np.dstack([np.full((2, 2), 0.2), np.zeros((2, 2))]).astype(np.float32))
    assert r.shape == (2, 2, 2) and r[0, 0, 0] == 51 and r[0, 0, 1] == 0
    r = spp._einheitlich("roughness", np.dstack([np.full((2, 2, 3), 0.2), np.ones((2, 2))]).astype(np.float32))
    assert r[0, 0, 1] == 255
    assert spp._einheitlich("metallic", np.ones((2, 2, 1), np.float32))[0, 0, 1] == 255
    # Höhe und Normal bleiben Gleitkomma
    assert spp._einheitlich("height", np.full((2, 2, 2), -0.25, np.float32))[0, 0] == -0.25
    assert spp._einheitlich("normal", np.ones((2, 2, 4), np.float32)).shape == (2, 2, 3)


def test_rueckseiten():
    from spp_zu_tcraft.rueckseiten import Szene
    # geschlossener Würfel (Normalen nach außen) und davor eine Scheibe, deren Vorderseite zum Würfel zeigt
    P = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], np.float32)
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                  [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
    wuerfel = spp.Mesh("Wuerfel", 0, P, None, P[:, :2].copy(), F)
    S = np.array([[0.2, 0.2, 1.005], [0.8, 0.2, 1.005], [0.8, 0.8, 1.005], [0.2, 0.8, 1.005]], np.float32)
    scheibe = spp.Mesh("Linse", 0, S, None, S[:, :2].copy(), np.array([[0, 2, 1], [0, 3, 2]], np.int64))
    sz = Szene([wuerfel, scheibe], nah=0.01)
    assert not sz.unsichtbar(0).any()
    assert sz.unsichtbar(1).all()
    # dieselbe Scheibe andersherum (Vorderseite nach außen) ist sichtbar
    umgedreht = spp.Mesh("Deckel", 0, S, None, S[:, :2].copy(), np.array([[0, 1, 2], [0, 2, 3]], np.int64))
    assert not Szene([wuerfel, umgedreht], nah=0.01).unsichtbar(1).any()


def _kamera_gl(auge_z=2.0, f=2.0, nah=0.01, fern=10.0):
    """Kamera über der Ebene z=0 bei (0.5, 0.5), Blick nach -z; Matrizen spaltenweise wie Painter."""
    V = np.eye(4)
    V[:3, 3] = [-0.5, -0.5, -auge_z]
    P = np.array([[f, 0, 0, 0], [0, f, 0, 0],
                  [0, 0, (fern + nah) / (nah - fern), 2 * fern * nah / (nah - fern)], [0, 0, -1, 0]])
    return V, P


def _bildschirm(V, P, p):
    c = P @ V @ np.array([p[0], p[1], p[2], 1.0])
    return ((c[:2] / c[3]) + 1) / 2


def test_masken():
    from spp_zu_tcraft.masken import Atlas, Nachbau
    from spp_zu_tcraft.umwandeln import Raster

    def viereck(x0, x1, y0, y1, z, u0, u1):
        P = np.array([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], np.float32)
        UV = np.array([[u0, 0], [u1, 0], [u1, 1], [u0, 1]], np.float32)
        return P, UV
    teile = [viereck(0, 1, 0, 1, 0, 0.0, 0.5),          # Ebene A, UV links
             viereck(2, 3, 0, 1, 0, 0.5, 0.8),          # Ebene B, eigene Insel
             viereck(0.33, 0.47, 0.4, 0.6, 0.5, 0.85, 1.0)]  # kleiner Deckel über A
    meshes = [spp.Mesh("T%d" % i, 0, P, None, UV, np.array([[0, 1, 2], [0, 2, 3]], np.int64))
              for i, (P, UV) in enumerate(teile)]
    R = 128
    a = Atlas(meshes, 0, Raster([(0, 0)], R))
    nb = Nachbau(a)

    def px(u, v):
        return int((1 - v) * R), int(u * R)

    # Füllklick in der UV-Ansicht auf Insel A
    klick = {"maskInitial": 0, "maskActions": {"items": [{"__class": "DataActionDecal", "hits": [
        {"__class": "DataDecalHitPunctual", "position": [0.25, 0.5], "viewType": 0, "granularity": 3,
         "color": [1, 1, 1], "duplicateCount": 0}]}]}}
    m, h = nb.maske(klick)
    assert m[px(0.25, 0.5)] == 1 and m[px(0.1, 0.9)] == 1, "Insel A gefüllt"
    assert m[px(0.65, 0.5)] == 0 and m[px(0.9, 0.5)] == 0, "andere Inseln bleiben leer"
    # derselbe Klick auf dem Modell (Bildschirm + Kamera)
    V, P = _kamera_gl()
    x, y = _bildschirm(V, P, (0.2, 0.5, 0))
    klick3d = {"maskInitial": 0, "maskActions": {"items": [{"__class": "DataActionDecal", "hits": [
        {"__class": "DataDecalHitPunctual", "position": [x, y], "viewType": 1, "granularity": 3,
         "projViewInvMatrix": list(np.linalg.inv(P @ V).T.reshape(-1)), "color": [1, 1, 1], "duplicateCount": 0}]}]}}
    m2, _ = nb.maske(klick3d)
    assert m2[px(0.25, 0.5)] == 1 and m2[px(0.65, 0.5)] == 0
    # Pinselstrich über A von x=0.1 bis x=0.45; zwischen 0.33 und 0.47 liegt der Deckel davor
    pkt = [_bildschirm(V, P, (xx, 0.5, 0)) for xx in np.linspace(0.1, 0.45, 30)]
    strich = {"maskInitial": 0, "maskActions": {"items": [{"__class": "DataActionPaint", "opacity": 1.0,
              "brush": {"brushSize": 0.02, "brushSizeSpace": 1, "flow": 1.0},
              "sourceColor": [{"__class": "DataSourceUniform", "color": [1, 1, 1]}],
              "strokes": [{"points": [{"position": list(p_)} for p_ in pkt], "viewType": 1, "duplicateCount": 0,
                           "viewMatrix": list(V.T.reshape(-1)), "projectionMatrix": list(P.T.reshape(-1))}]}]}}
    m3, _ = nb.maske(strich)
    # vom Auge aus verdeckt der Deckel auf A den Bereich x 0.27 … 0.46
    assert m3[px(0.05, 0.5)] == 1 and m3[px(0.1, 0.5)] == 1, "Strich auf A"   # x 0.1 und 0.2
    assert m3[px(0.18, 0.5)] == 0, "hinter dem Deckel wird nicht gemalt"        # x 0.36
    assert m3[px(0.1, 0.8)] == 0, "neben dem Strich bleibt es leer"
    assert m3[px(0.92, 0.5)] == 1, "der Deckel selbst bekommt den Strich"
    # Radierer in der UV-Ansicht quer durch die gefüllte Insel A
    radieren = {"maskInitial": 0, "maskActions": {"items": [klick["maskActions"]["items"][0], {
        "__class": "DataActionEraser", "opacity": 1.0, "brush": {"brushSize": 0.03, "brushSizeSpace": 2, "flow": 1.0},
        "strokes": [{"points": [{"position": [0.25, v]} for v in np.linspace(0, 1, 20)], "viewType": 0,
                     "duplicateCount": 0}]}]}}
    m4, _ = nb.maske(radieren)
    assert m4[px(0.25, 0.5)] == 0 and m4[px(0.05, 0.5)] == 1

    # eingebettetes Bild: oben rot, unten blau
    rgba = np.zeros((64, 64, 4), np.uint8)
    rgba[:32] = [255, 0, 0, 255]
    rgba[32:] = [0, 0, 255, 255]
    # über die UVs, doppelt so groß gezogen und nicht wiederholt: liegt nur auf u 0.25 … 0.75
    uv = {"projection": 0, "uvSamplingWrap": 0, "uvTransformation": {"scaleFactors": [2, 2], "translation": [0, 0]}}
    b, _ = nb.bild(uv, rgba)
    assert b[px(0.4, 0.5)][3] == 1 and b[px(0.1, 0.5)][3] == 0
    assert b[px(0.4, 0.7)][0] == 1 and b[px(0.4, 0.3)][2] == 1, "Bild steht richtig herum"
    # Projektion aus einer Box um (0.5, 0.5) auf Ebene A; der Deckel liegt außerhalb ihrer Tiefe
    box = {"projection": 7, "dddPosition": [0.5, 0.5, 0], "dddSize": [0.2, 0.2, 0.1],
           "dddEulerAngles": [0, 0, 0], "backfaceCulling": True, "uvSamplingWrap": 0}
    b2, _ = nb.bild(box, rgba)
    assert b2[px(0.25, 0.55)][3] == 1 and b2[px(0.1, 0.5)][3] == 0, "nur in der Box"
    assert b2[px(0.25, 0.6)][0] == 1 and b2[px(0.25, 0.4)][2] == 1
    assert b2[px(0.92, 0.5)][3] == 0, "der Deckel liegt außerhalb der Box"


def test_alle_texte_uebersetzt():
    fehlt = []
    for f in glob.glob(os.path.join(os.path.dirname(__file__), "..", "spp_zu_tcraft", "*.py")):
        for k in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
            if isinstance(k, ast.Call) and getattr(k.func, "id", None) == "tr" and k.args:
                a = k.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value not in texte._EN:
                    fehlt.append("%s: %r" % (os.path.basename(f), a.value))
    assert not fehlt, "\n".join(fehlt)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
