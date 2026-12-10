"""Substance-3D-Painter-Projekte (.spp) lesen, ohne Painter.

Eine .spp ist ein HDF5-Container. Gelesen werden:
- ``paint/document.bin``: der Ebenenaufbau (eigenes Binärformat, siehe ``_Dok``),
- ``paint/scene.assbin``: das Modell (Assimp-ähnlicher Binärdump, siehe ``szene``),
- ``texture-cache``: das fertige Ergebnis jedes Materials, so wie Painter es zuletzt gespeichert hat,
- ``resources``: eingebettete Bilder.

Der Aufbau des Modell-Dumps folgt den Notizen von SubCraft (MIT-Lizenz, siehe THIRD_PARTY.md).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

import h5py
import lz4.block
import numpy as np

from .texte import tr

# Painters Kanal-Bits
KANAL = {1: "baseColor", 2: "height", 128: "roughness", 8192: "metallic", 4194304: "normal"}


def _kombinieren(h, k):
    """boost::hash_combine (64 Bit, Murmur-Variante)."""
    m, w = 0xc6a4a7935bd1e995, (1 << 64) - 1
    k = (k * m) & w
    k ^= k >> 47
    k = (k * m) & w
    h ^= k
    h = (h * m) & w
    return (h + 0xe6546b64) & w


def kachel_schluessel(u, v):
    """Unter welchem Namen Painter die fertigen Texturen einer UV-Kachel im texture-cache ablegt.
    Belegt für Kacheln mit v = 0: hash_combine(u, v) (1001 = 3864292196, 1002 = 14313749770897085689).
    Ob höhere Reihen genauso oder über die Kachelnummer laufen, ist nicht belegt: beides wird versucht."""
    return [_kombinieren(u, v), _kombinieren(u + 10 * v, 0)]


class SppFehler(Exception):
    pass


class SppKlarerFehler(SppFehler):
    """Fehler mit einer Meldung, die für Menschen gedacht ist (nicht weiter einpacken)."""


# ---------------------------------------------------------------- document.bin

_FEST = {0x01: ("<f", 4), 0x02: ("<2f", 8), 0x03: ("<3f", 12), 0x04: ("<4f", 16), 0x05: ("<i", 4),
         0x06: ("<2i", 8), 0x09: ("<q", 8), 0x0a: ("<?", 1), 0x0b: ("<i", 4), 0x0c: ("<Q", 8),
         0x0d: ("<9f", 36), 0x0e: ("<16f", 64), 0x0f: ("<Q", 8), 0x15: ("<Q", 8)}


class _Dok:
    """Leser für document.bin: Objekte (Klasse + benannte Felder), Listen und feste Werte."""

    def __init__(self, d: bytes):
        self.d = d
        self.o = 0

    def u8(self):
        v = self.d[self.o]
        self.o += 1
        return v

    def u16(self):
        v = struct.unpack_from("<H", self.d, self.o)[0]
        self.o += 2
        return v

    def u32(self):
        v = struct.unpack_from("<I", self.d, self.o)[0]
        self.o += 4
        return v

    def text(self):
        n = self.u32()
        v = self.d[self.o:self.o + n]
        self.o += n
        return v.decode("utf-8", "replace")

    def wert(self, t):
        if t in _FEST:
            f, n = _FEST[t]
            v = struct.unpack_from(f, self.d, self.o)
            self.o += n
            return v[0] if len(v) == 1 else v
        if t == 0x10:
            return self.text()
        if t in (0x12, 0x14):
            if self.u8() == 0xFF:
                return None
            ende = self.u32()
            obj = {"__class": self.text()}
            for _ in range(self.u16()):
                k = self.text()
                obj[k] = self.wert(self.u8())
            if self.o != ende:
                raise SppFehler("document.bin: object %s ends at %d instead of %d" % (obj["__class"], self.o, ende))
            return obj
        if t in (0x11, 0x13):
            self.u32()
            n = self.u32()
            return [self.wert(self.u8()) for _ in range(n)]
        raise SppFehler("document.bin: unknown type %#x at %d" % (t, self.o))


class _DokV1(_Dok):
    """Version 1 (neuere Painter-Fassungen): Klassen werden einmal mit ihrem Feldplan beschrieben
    (Name, Anzahl, je Feld Name und Typ) und danach nur über ihre Nummer angesprochen. Jedes Objekt
    beginnt mit einer Kennung (0 = leer). Typen und Längen sind durchgehend 4 Byte groß.
    Aufbau nach den Notizen von SubCraft (MIT)."""

    _V1 = {1: ("<f", 4), 2: ("<2f", 8), 3: ("<3f", 12), 4: ("<4f", 16), 5: ("<i", 4), 6: ("<2i", 8),
           9: ("<i", 4), 10: ("<?", 1), 11: ("<I", 4), 12: ("<Q", 8), 13: ("<9f", 36), 14: ("<16f", 64),
           15: ("<2I", 8), 21: ("<Q", 8)}

    def __init__(self, d):
        super().__init__(d)
        self.klassen = []

    def klasse(self):
        w = self.u32()
        if w != 0xFFFFFFFF:
            if w >= len(self.klassen):
                raise SppFehler("document.bin: unknown class %d at %d" % (w, self.o))
            return self.klassen[w]
        name = self.text()
        n = self.u32()
        if n > 512:
            raise SppFehler("document.bin: class %s with %d fields at %d" % (name, n, self.o))
        felder = [(self.text(), self.u32()) for _ in range(n)]
        self.klassen.append((name, felder))
        return self.klassen[-1]

    def felder(self, k):
        name, felder = k
        obj = {"__class": name}
        for fn, ft in felder:
            obj[fn] = self.wert(ft)
        return obj

    def objekt(self):
        kennung = self.u32()
        if kennung == 0:
            return None
        return self.felder(self.klasse())

    def wert(self, t):
        if t in self._V1:
            f, n = self._V1[t]
            v = struct.unpack_from(f, self.d, self.o)
            self.o += n
            return v[0] if len(v) == 1 else v
        if t == 16:
            return self.text()
        if t in (18, 20):
            return self.objekt()
        if t == 19:
            n = self.u32()
            if n > len(self.d):
                raise SppFehler("document.bin: list with %d entries at %d" % (n, self.o))
            return [o for o in (self.objekt() for _ in range(n)) if o is not None]
        if t == 17:
            n = self.u32()
            if n == 0:
                return []
            if n > len(self.d):
                raise SppFehler("document.bin: list with %d entries at %d" % (n, self.o))
            k = self.klasse()
            return [self.felder(k) for _ in range(n)]
        raise SppFehler("document.bin: unknown type %d at %d" % (t, self.o))


def dokument_lesen(d: bytes) -> dict:
    if len(d) < 20 or d[:4] != b"\xdd\x2f\x7c\x1b":
        raise SppFehler("document.bin: unknown format")
    version = struct.unpack_from("<I", d, 4)[0]
    if version == 0:
        p = _Dok(d)
        p.o = 12
        return p.wert(p.u8())
    if version == 1:
        p = _DokV1(d)
        p.o = 20
        wurzel = p.objekt()
        if p.o != len(d):
            raise SppFehler("document.bin: ends at %d instead of %d" % (p.o, len(d)))
        return wurzel
    raise SppKlarerFehler(tr("Diese Painter-Version wird noch nicht unterstützt (Dokument-Version %d)") % version)


# ---------------------------------------------------------------- Qt-Kopf (Cache, Bilder)

def _qt_kopf(d: bytes):
    o = 0
    n = struct.unpack_from(">I", d, o)[0]
    o += 4
    m = {}
    for _ in range(n):
        ln = struct.unpack_from(">I", d, o)[0]
        o += 4
        k = d[o:o + ln].decode("utf-16-be")
        o += ln
        t = struct.unpack_from(">I", d, o)[0]
        o += 5
        if t in (2, 3):
            v = struct.unpack_from(">I", d, o)[0]
            o += 4
        elif t in (4, 5):
            v = struct.unpack_from(">Q", d, o)[0]
            o += 8
        elif t == 1:
            v = d[o]
            o += 1
        elif t == 6:
            v = struct.unpack_from(">d", d, o)[0]
            o += 8
        elif t == 10:
            ln = struct.unpack_from(">I", d, o)[0]
            o += 4
            v = d[o:o + ln].decode("utf-16-be") if ln != 0xFFFFFFFF else ""
            o += 0 if ln == 0xFFFFFFFF else ln
        elif t == 12:
            ln = struct.unpack_from(">I", d, o)[0]
            o += 4
            v = d[o:o + ln] if ln != 0xFFFFFFFF else b""
            o += len(v)
        else:
            raise SppFehler("unknown Qt type %d" % t)
        m[k] = v
    return m, o


def _cache_textur(d: bytes) -> np.ndarray:
    """Ein Bild aus dem texture-cache: Zeilen von oben nach unten, uint8 (Kanäle wie gespeichert)."""
    m, o = _qt_kopf(d)
    groesse = m["bufferSize"]
    roh = None
    for sprung in (0, 4):
        try:
            roh = lz4.block.decompress(d[o + sprung:], uncompressed_size=groesse)
            break
        except Exception:
            continue
    if roh is None:
        raise SppFehler("texture cache not readable")
    w, h = m["width"], m["height"]
    ch = len(roh) // (w * h)
    return np.frombuffer(roh, np.uint8).reshape(h, w, ch)[::-1]


def _bild(d: bytes) -> np.ndarray:
    """Eine eingebettete Bild-Ressource als RGBA uint8."""
    m, o = _qt_kopf(d)
    if m.get("compression") == "lz4":
        roh = lz4.block.decompress(d[o:o + m["dataSizeLZ4"]], uncompressed_size=m["dataSizeRaw"])
    else:
        roh = d[o:o + m["dataSizeRaw"]]
    fmt = m.get("format", "BGRA8")
    if fmt != "BGRA8":
        raise SppFehler(tr("Bildformat %s wird noch nicht unterstützt") % fmt)
    a = np.frombuffer(roh, np.uint8).reshape(m["height"], m["pitch"] // 4, 4)[:, :m["width"]]
    return a[..., [2, 1, 0, 3]].copy()


# ---------------------------------------------------------------- Modell

@dataclass
class Mesh:
    name: str
    material: int
    P: np.ndarray       # (n,3)
    N: np.ndarray | None
    UV: np.ndarray      # (n,2), v nach oben
    F: np.ndarray       # (m,3)


def szene(b: bytes):
    """Meshes und Materialnamen aus paint/scene.assbin."""
    if not b.startswith(b"ASSIMP.binary-dump") or len(b) < 540:
        raise SppKlarerFehler(tr("Kein Modell in der Datei"))
    w = lambda at: struct.unpack_from("<I", b, at)[0]  # noqa: E731
    pos = 524 + w(524)
    anzahl = w(pos)
    if not 0 < anzahl < 100000:
        raise SppFehler("mesh: unexpected mesh count %d" % anzahl)
    meshes = []
    for _ in range(anzahl):
        laenge = w(pos + 4)
        n = w(pos + 12)
        name = b[pos + 16:pos + 16 + n].decode("utf-8", "replace")
        q = pos + 16 + n
        prim, mat, bits = w(q), w(q + 4), w(q + 8)
        q += 12
        if prim != 4:
            raise SppFehler("mesh: %s is not made of triangles" % name)

        def vec(k):
            nonlocal q
            c = w(q)
            a = np.frombuffer(b, np.float32, c * k, q + 4).reshape(c, k).copy()
            q += 4 + c * k * 4
            return a

        P = vec(3)
        N = vec(3) if bits & 2 else None
        if bits & 4:
            vec(3)
            vec(3)
        for c in range(8):
            if bits & (0x10000 << c):
                vec(4)
        UV = None
        for c in range(8):
            if bits & (0x100 << c):
                q += 4
                s = vec(3)[:, :2]
                if UV is None:
                    UV = s
        nf = w(q)
        F = np.frombuffer(b, np.uint32, nf * 5, q + 4).reshape(nf, 5)
        q += 4 + nf * 20
        if not (F[:, 1] == 3).all():
            raise SppFehler("mesh: %s has faces that are not triangles" % name)
        if UV is None:
            raise SppFehler("mesh: %s has no UVs" % name)
        meshes.append(Mesh(name, mat, P, N, UV, F[:, 2:].astype(np.int64)))
        pos += laenge
    namen = []
    rest = b[pos:]
    at = 0
    while True:
        k = rest.find(b"?mat.name", at)
        if k < 0:
            break
        q = k + 9 + 16
        n = struct.unpack_from("<I", rest, q)[0]
        namen.append(rest[q + 4:q + 4 + n].decode("utf-8", "replace").rstrip("\0"))
        at = q + 4 + n
    uids = []
    at = 0
    while True:
        k = rest.find(b"$mat.uid", at)
        if k < 0:
            break
        uids.append(struct.unpack_from("<Q", rest, k + 8 + 16)[0])
        at = k + 8
    return meshes, namen, uids


# ---------------------------------------------------------------- Datei

@dataclass
class Material:
    name: str            # Name in Painter (Texture Set)
    mesh_name: str       # Materialname im Modell
    uid: int
    aufloesung: int
    stapel: list         # oberste Ebenenliste (Painter: unten -> oben)
    roh: dict = field(repr=False, default_factory=dict)


class SppDatei:
    def __init__(self, pfad: str):
        try:
            self.h = h5py.File(pfad, "r")
        except OSError as e:
            raise SppFehler(tr("Das ist keine lesbare .spp-Datei (%s)") % e)
        if "paint" not in self.h:
            raise SppFehler(tr("Die Datei enthält kein Painter-Projekt"))
        try:
            self.dok = dokument_lesen(bytes(self.h["paint/document.bin"][()]))
            self.meshes, namen, uids = szene(bytes(self.h["paint/scene.assbin"][()]))
        except SppKlarerFehler:
            raise
        except SppFehler as e:
            raise SppFehler(tr("Die Projektdatei ist beschädigt oder unvollständig (%s)") % e)
        except (struct.error, IndexError, KeyError, ValueError) as e:
            raise SppFehler(tr("Die Projektdatei ist beschädigt oder unvollständig (%s)") % e)
        self.mesh_materialnamen = namen
        uid2name = dict(zip(uids, namen))
        self.materialien = []
        for m in self.dok["materials"]:
            uid = m["sceneMaterialUID"]
            res = m.get("resolutionLog2") or (11, 11)
            self.materialien.append(Material(
                name=m.get("sceneMaterialName") or uid2name.get(uid, "?"),
                mesh_name=uid2name.get(uid, m.get("sceneMaterialName", "?")),
                uid=uid, aufloesung=2 ** int(res[0]),
                stapel=m["stacks"][0]["stack"]["items"], roh=m))

    def kacheln(self, mat: Material) -> list:
        """Die UV-Kacheln (u, v) des Materials: mehrere nur bei UDIM-Projekten, sonst [(0, 0)]."""
        r = mat.roh
        if r.get("useUVTiles") and r.get("uvTiles"):
            k = sorted({tuple(int(x) for x in t["indices"]) for t in r["uvTiles"]
                        if t.get("active", True) and t.get("indices") is not None}, key=lambda k: (k[1], k[0]))
            k = [x for x in k if 0 <= x[0] < 10 and x[1] >= 0]  # nur was als UDIM (1001 …) geht
            if k:
                return k
        return [(0, 0)]

    def ergebnis(self, mat: Material) -> dict:
        """Painters fertige Texturen dieses Materials: {(u, v): {Kanal: Bild}} (uint8, Zeilen oben->unten)."""
        g = self.h.get("texture-cache/%d" % mat.uid)
        if g is None:
            return {}
        vorhanden = {int(k): k for k in g}
        kacheln = self.kacheln(mat)
        if len(kacheln) == 1 and len(vorhanden) == 1:
            zuordnung = {kacheln[0]: next(iter(vorhanden.values()))}
        else:
            zuordnung = {}
            for k in kacheln:
                for schluessel in kachel_schluessel(*k):
                    if schluessel in vorhanden and vorhanden[schluessel] not in zuordnung.values():
                        zuordnung[k] = vorhanden[schluessel]
                        break
        out = {}
        for k, name in zuordnung.items():
            kg = g[name]
            out[k] = {ch: _cache_textur(bytes(kg[str(bit)][()])) for bit, ch in KANAL.items() if str(bit) in kg}
        return out

    def bild(self, url: str) -> np.ndarray | None:
        """Ein eingebettetes Bild über seine Painter-Adresse (…?version=<hash>.image)."""
        if "version=" not in url:
            return None
        h = url.split("version=")[1]
        if h in self.h["resources"]:
            return _bild(bytes(self.h["resources"][h][()]))
        return None


def obj_schreiben(meshes, materialnamen, pfad, reihenfolge=None):
    """Das Modell als OBJ, je Material eine Gruppe (TextureCraft macht daraus die Texture Sets).
    TextureCraft legt die Texture Sets in der Reihenfolge an, in der ihre Materialien zuerst vorkommen;
    reihenfolge (Materialnummern) bestimmt sie, die übrigen folgen in ihrer alten Reihenfolge."""
    if reihenfolge is not None:
        rang = {m: i for i, m in enumerate(reihenfolge)}
        meshes = sorted(meshes, key=lambda m: rang.get(m.material, len(rang)))  # stabil
    with open(pfad, "w", encoding="utf-8") as f:
        f.write("# aus einer .spp umgewandelt (spp-zu-tcraft)\n")
        basis = 1
        for i, m in enumerate(meshes):
            n = len(m.P)
            f.write("o %s_%d\n" % (m.name.replace(" ", "_"), i))
            f.write("".join("v %.6f %.6f %.6f\n" % tuple(p) for p in m.P))
            f.write("".join("vt %.6f %.6f\n" % tuple(t) for t in m.UV))
            hat_n = m.N is not None and len(m.N) == n
            if hat_n:
                f.write("".join("vn %.6f %.6f %.6f\n" % tuple(v) for v in m.N))
            f.write("usemtl %s\n" % materialnamen[m.material])
            F = m.F + basis
            if hat_n:
                f.write("".join("f %d/%d/%d %d/%d/%d %d/%d/%d\n" % (a, a, a, b, b, b, c, c, c) for a, b, c in F))
            else:
                f.write("".join("f %d/%d %d/%d %d/%d\n" % (a, a, b, b, c, c) for a, b, c in F))
            basis += n
