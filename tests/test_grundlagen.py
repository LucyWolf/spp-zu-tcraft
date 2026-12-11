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
