"""Eine .spp in ein TextureCraft-Projekt (.tcraft) umwandeln."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from . import zerlegen as zl
from .texte import tr
from .spp import SppDatei, obj_schreiben
from .texturecraft import TextureCraft, finden

MAX_AUFLOESUNG = 4096  # größer wird für die Rückrechnung im Speicher zu schwer
KANAELE = ("baseColor", "roughness", "metallic", "height", "normal")


@dataclass
class SetBericht:
    name: str
    ebenen: int = 0
    farbe: float = 0.0        # Anteil der Pixel, deren Farbe stimmt (vor der Rest-Ebene)
    rauheit: float = 0.0
    rest: float = 0.0         # Anteil der Fläche, die die Rest-Ebene übernimmt
    ende: float = 0.0         # Übereinstimmung am Schluss
    hinweise: list = field(default_factory=list)
    fehler: str | None = None


@dataclass
class Bericht:
    ziel: str = ""
    sets: list = field(default_factory=list)
    dauer: float = 0.0

    def text(self):
        z = [tr("Gespeichert: %s (%.0f s)") % (self.ziel, self.dauer), ""]
        for s in sorted(self.sets, key=lambda s: (s.fehler is None, s.name.casefold())):  # wie Painters Liste
            if s.fehler:
                z.append("✗ " + tr("%s: nur als fertiges Bild übernommen (%s)") % (s.name, s.fehler))
                continue
            z.append(("✓ " if s.rest < 0.02 else "• ") + tr("%s: %d Ebenen, Farbe %.1f %% / Rauheit %.1f %% nachgebaut%s, Ergebnis %.1f %% gleich") % (
                s.name, s.ebenen, s.farbe * 100, s.rauheit * 100,
                tr(", Rest-Ebene deckt %.1f %%") % (s.rest * 100) if s.rest > 0 else "", s.ende * 100))
            for h in s.hinweise:
                z.append("    – " + h)
        return "\n".join(z)


def _dehnen(m, n=1):
    """Maske um n Pixel wachsen lassen (Kreuz-Nachbarschaft)."""
    m = m.copy()
    for _ in range(n):
        g = m.copy()
        g[1:] |= m[:-1]
        g[:-1] |= m[1:]
        g[:, 1:] |= m[:, :-1]
        g[:, :-1] |= m[:, 1:]
        m = g
    return m


def _oeffnen(m):
    """Einzelne Pixel und dünne Ränder entfernen (erst schrumpfen, dann wachsen)."""
    return _dehnen(~_dehnen(~m))


def _dateiname(s):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")
    return s or "bild"


def _groesse(a, R, resample=Image.BOX):
    """uint8-Bild (H,W[,C]) auf R×R bringen."""
    if a.shape[0] == R and a.shape[1] == R:
        return a
    if a.ndim == 3 and a.shape[2] == 2:
        return np.stack([_groesse(a[..., i], R, resample) for i in range(2)], -1)
    modus = {1: "L", 3: "RGB", 4: "RGBA"}[1 if a.ndim == 2 else a.shape[2]]
    rs = resample if a.shape[0] > R else Image.BILINEAR
    return np.asarray(Image.fromarray(np.ascontiguousarray(a), modus).resize((R, R), rs))


@dataclass
class Raster:
    """Die UV-Kacheln eines Texture Sets. Mehrere Kacheln (UDIM) liegen nebeneinander in einem großen Bild:
    Kachel (u, v) in Spalte u, Reihe nv-1-v (oben die höchste Reihe), jede R×R groß."""
    kacheln: list
    R: int

    @property
    def nu(self):
        return max(u for u, _ in self.kacheln) + 1

    @property
    def nv(self):
        return max(v for _, v in self.kacheln) + 1

    @property
    def gekachelt(self):
        return self.nu * self.nv > 1

    def feld(self, u, v):
        R = self.R
        y = (self.nv - 1 - v) * R
        return slice(y, y + R), slice(u * R, u * R + R)


def _abdeckung(meshes, mat_index, raster):
    """Wo das Modell im UV-Raum liegt (nur dort wird verglichen)."""
    R = raster.R
    img = Image.new("L", (raster.nu * R, raster.nv * R), 0)
    d = ImageDraw.Draw(img)
    for m in meshes:
        if m.material != mat_index:
            continue
        uv = np.c_[m.UV[:, 0] * R, (raster.nv - m.UV[:, 1]) * R]
        for a, b, c in m.F:
            d.polygon([tuple(uv[a]), tuple(uv[b]), tuple(uv[c])], fill=255)
    return np.asarray(img) > 0


class Umwandler:
    def __init__(self, spp_pfad, ziel_pfad, aufloesung=2048, cli=None, melden=None, abbrechen=None):
        self.spp_pfad = spp_pfad
        self.ziel = ziel_pfad
        self.wahl = int(aufloesung or 0)  # 0: je Texture Set wie in Painter
        self.R = self.wahl or 2048
        self.cli = cli
        self.melden_fn = melden or (lambda text, anteil=None: print(text, flush=True))
        self.abbrechen = abbrechen or (lambda: False)
        self.bericht = Bericht(ziel=ziel_pfad)

    def melden(self, text, anteil=None):
        self.melden_fn(text, anteil)
        if self.abbrechen():
            raise InterruptedError("abgebrochen")

    # ------------------------------------------------------------ Hilfen für Bilder

    def _png(self, name, a, modus=None):
        pfad = os.path.join("bilder", name)
        voll = os.path.join(self.ordner, pfad)
        if modus == "I;16":
            Image.fromarray(a.astype(np.uint16)).save(voll)
        else:
            Image.fromarray(np.ascontiguousarray(a), modus).save(voll)
        return self.tc.raw("resource.import", path=pfad.replace(os.sep, "/"))["name"]

    def _painter_bild(self, adresse, kanal):
        """Ein eingebettetes Painter-Bild als TextureCraft-Ressource (je Adresse und Kanalart einmal)."""
        schluessel = (adresse, kanal == "baseColor")
        if schluessel in self.bilder:
            return self.bilder[schluessel]
        a = self.spp.bild(adresse)
        name = None
        if a is not None:
            stamm = _dateiname(adresse.split("?")[0].strip("/").split("/")[-1])[:60]
            if kanal == "baseColor":
                name = self._png("%s_%d.png" % (stamm, len(self.bilder)), a, "RGBA")
            else:
                grau = np.asarray(Image.fromarray(a, "RGBA").convert("L"))
                name = self._png("%s_%d_grau.png" % (stamm, len(self.bilder)), grau, "L")
        self.bilder[schluessel] = name
        return name

    def _ueber_kacheln(self, **wo):
        """Eine Füllung oder Maske, deren Bild alle Kacheln nebeneinander enthält, über die Kacheln spannen."""
        r = self.ras
        if r.gekachelt:
            self.tc("layer.fill.projection", projection="uv", tiling=[1.0 / r.nu, 1.0 / r.nv], wrap="none", **wo)

    # ------------------------------------------------------------ Ablauf

    def los(self):
        t0 = time.time()
        self.melden(tr("Lese %s") % os.path.basename(self.spp_pfad), 0.0)
        self.spp = SppDatei(self.spp_pfad)
        self.ordner = tempfile.mkdtemp(prefix="spp-zu-tcraft-")
        try:
            os.makedirs(os.path.join(self.ordner, "bilder"))
            os.makedirs(os.path.join(self.ordner, "pruefung"))
            self.melden(tr("Modell vorbereiten"), 0.02)
            # Painter listet die Texture Sets nach Namen sortiert, TextureCraft in Modellreihenfolge
            namen = self.spp.mesh_materialnamen
            reihe = [namen.index(m.mesh_name) for m in sorted(self.spp.materialien, key=lambda m: m.name.casefold())
                     if m.mesh_name in namen]
            # In der OBJ neutrale Namen: "#" leitet dort einen Kommentar ein, Leerzeichen am Rand gehen verloren.
            # Die Sets bekommen am Ende ihre Painter-Namen.
            platzhalter = ["spp_material_%d" % i for i in range(len(namen))]
            obj_schreiben(self.spp.meshes, platzhalter, os.path.join(self.ordner, "modell.obj"), reihe)
            self.melden(tr("TextureCraft starten"), 0.04)
            self.tc = TextureCraft(finden(self.cli), self.ordner)
            projekt = os.path.splitext(os.path.basename(self.ziel))[0]
            self.tc.raw("mesh.import", path="modell.obj", resolution=self.R, name=projekt)
            sets = {s["name"]: s["index"] for s in self.tc("textureSet.list")}
            self.bilder = {}
            mats = self.spp.materialien
            arbeit = []
            for i, mat in enumerate(mats):
                ts = sets.get(platzhalter[namen.index(mat.mesh_name)]) if mat.mesh_name in namen else None
                if ts is None:
                    self.bericht.sets.append(SetBericht(mat.name, fehler=tr("kein passender Modellteil")))
                    continue
                arbeit.append((mat, ts))
            for i, (mat, ts) in enumerate(arbeit):
                self.melden(tr("Ebenen nachbauen: %s") % mat.name, 0.06 + 0.6 * i / len(arbeit))
                sb = SetBericht(mat.name)
                self.bericht.sets.append(sb)
                if not self.wahl:
                    self._painter_aufloesung(mat, ts, sb)
                self._set_bauen(mat, ts, sb)
            self.melden(tr("Mit Substance vergleichen"), 0.68)
            for i, (mat, ts) in enumerate(arbeit):
                sb = next(s for s in self.bericht.sets if s.name == mat.name)
                if sb.fehler:
                    continue
                self.melden(tr("Vergleichen: %s") % mat.name, 0.68 + 0.2 * i / len(arbeit))
                self._rest_ebene(mat, ts, sb)
            self.melden(tr("Schlussprüfung"), 0.9)
            for mat, ts in arbeit:
                sb = next(s for s in self.bericht.sets if s.name == mat.name)
                if not sb.fehler:
                    sb.ende = self._vergleich(mat, ts)[2]
            for mat, ts in arbeit:
                try:
                    self.tc("textureSet.rename", ts=ts, name=mat.name)
                except Exception as e:
                    sb = next(s for s in self.bericht.sets if s.name == mat.name)
                    sb.hinweise.append(tr("Name nicht übernommen: %s") % e)
            self.melden(tr("Speichern"), 0.97)
            self.tc.raw("project.save", path="ergebnis.tcraft")
            self.tc.beenden()
            ziel_ordner = os.path.dirname(os.path.abspath(self.ziel))
            os.makedirs(ziel_ordner, exist_ok=True)
            shutil.move(os.path.join(self.ordner, "ergebnis.tcraft"), self.ziel)
            self.bericht.dauer = time.time() - t0
            self.melden(tr("Fertig"), 1.0)
            return self.bericht
        finally:
            try:
                self.tc.beenden()
            except Exception:
                pass
            shutil.rmtree(self.ordner, ignore_errors=True)

    # ------------------------------------------------------------ ein Texture Set

    def _ergebnis(self, mat, raster):
        """Painters fertige Kanäle über alle Kacheln: Farbe sRGB (H,W,3) uint8, Rauheit/Metall (H,W) uint8,
        Höhe float, Normal (H,W,3) 0..1. Ohne UDIM ist H = W = R."""
        je = {k: self._ergebnis_kachel(e) for k, e in self.spp.ergebnis(mat).items() if k in raster.kacheln}
        self.fehlende_kacheln = [1001 + u + 10 * v for u, v in raster.kacheln if (u, v) not in je]
        R = raster.R
        H, W = raster.nv * R, raster.nu * R
        leer = {"baseColor": ((3,), np.uint8, 0), "roughness": ((), np.uint8, 0), "metallic": ((), np.uint8, 0),
                "height": ((), np.float32, 0.0), "normal": ((3,), np.float32, 0.0), "deckung": ((), np.uint8, 0)}
        out = {}
        for ch, (zusatz, typ, null) in leer.items():
            if not any(ch in e for e in je.values()):
                continue
            a = np.full((H, W) + zusatz, null, typ)
            if ch == "normal":
                a[...] = (0.5, 0.5, 1.0)
            for (u, v), e in je.items():
                if ch in e:
                    a[raster.feld(u, v)] = e[ch]
            out[ch] = a
        return out

    def _ergebnis_kachel(self, e):
        R = self.R
        out = {}
        if "baseColor" in e:
            out["baseColor"] = _groesse(e["baseColor"][..., :3], R)
            # Alpha 0: dort hat keine Ebene eine Farbe gesetzt, Painter zeigt sein Standardmaterial
            out["deckung"] = _groesse(e["baseColor"][..., 3], R)
        # Wo keine Ebene Rauheit/Metall setzt (oder der Kanal fehlt), rechnet Painters Shader mit
        # seinen Standardwerten (lib-sampler: Rauheit 0,3, Metall 0): wert + standard * (1 - deckung)
        for ch, standard in (("roughness", 0.3), ("metallic", 0.0)):
            if ch in e:
                a = e[ch]  # Wert, Deckung
                w = a[..., 0].astype(np.float32) + standard * (255 - a[..., 1].astype(np.float32))
                out[ch] = _groesse(np.clip(np.rint(w), 0, 255).astype(np.uint8), R)
            elif "baseColor" in e:
                out[ch] = np.full((R, R), round(standard * 255), np.uint8)
        if "height" in e:
            h = np.ascontiguousarray(e["height"], np.float32)
            out["height"] = np.asarray(Image.fromarray(h, "F").resize((R, R), Image.BILINEAR)) if h.shape[:2] != (R, R) else h
        if "normal" in e:
            n = np.ascontiguousarray(e["normal"], np.float32)
            out["normal"] = np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(n[..., i]), "F").resize((R, R), Image.BILINEAR))
                                      for i in range(3)], -1) if n.shape[:2] != (R, R) else n
        return out

    def _painter_aufloesung(self, mat, ts, sb):
        """Auflösung des Texture Sets (und abweichender UV-Kacheln) wie in Painter einstellen."""
        R = mat.aufloesung
        if R > MAX_AUFLOESUNG:
            sb.hinweise.append(tr("Auflösung %d auf %d begrenzt") % (R, MAX_AUFLOESUNG))
        R = self.R = min(max(R, 512), MAX_AUFLOESUNG)
        self.tc("textureSet.resolution", ts=ts, resolution=R)
        r = mat.roh
        if not r.get("useUVTiles"):
            return
        aktiv = set(self.spp.kacheln(mat))
        for t in r.get("uvTiles") or []:
            try:
                u, v = (int(x) for x in t["indices"])
                if (u, v) not in aktiv or not t.get("resolutionOverridden"):
                    continue
                k = min(max(2 ** int(t["resolutionLog2"][0]), 512), MAX_AUFLOESUNG)
                if k != R:
                    self.tc("textureSet.tile.resolution", ts=ts, tile=1001 + u + 10 * v, resolution=k)
            except Exception:
                continue

    def _set_bauen(self, mat, ts, sb):
        tc = self.tc
        R = self.R
        tc("textureSet.select", ts=ts)
        vorher = [l["id"] for l in tc.raw("session.inspect")["layers"]]
        self.aktuell = mat
        self.raster = getattr(self, "raster", {})
        self.raster[ts] = raster = Raster(self.spp.kacheln(mat), R)
        self.ras = raster
        E = self._ergebnis(mat, raster)
        mat_index = self.spp.mesh_materialnamen.index(mat.mesh_name)
        self.abdeckung = getattr(self, "abdeckung_cache", {})
        self.abdeckung[ts] = _abdeckung(self.spp.meshes, mat_index, raster)
        self.abdeckung_cache = self.abdeckung
        self.ergebnisse = getattr(self, "ergebnisse", {})
        self.ergebnisse[ts] = E
        self.leer = getattr(self, "leer", {})
        d = E.pop("deckung", None)
        self.leer[ts] = (d < 128) if d is not None and (d < 128).any() else None
        if raster.gekachelt:
            sb.hinweise.append(tr("UV-Kacheln: %s") % ", ".join(str(1001 + u + 10 * v) for u, v in raster.kacheln))
        if self.fehlende_kacheln:
            sb.hinweise.append(tr("Für Kachel %s hat Painter kein fertiges Ergebnis gespeichert")
                               % ", ".join(map(str, self.fehlende_kacheln)))
        nodes = [zl.knoten(it) for it in mat.stapel]
        angelegt = []
        try:
            if "baseColor" not in E:
                raise ValueError(tr("Painter hat kein fertiges Ergebnis gespeichert"))
            F = zl.lin(E["baseColor"].astype(np.float32) / 255.0)
            Fr = E["roughness"].astype(np.float32) / 255.0 if "roughness" in E else None
            self.knoten_aktuell = nodes
            bilder = self._bilder_pruefen(nodes, F, self.abdeckung[ts])
            masken, rest, frei = zl.zerlegen(nodes, F, Fr)
            leer = self.leer.get(ts)
            if leer is not None:
                # wo Painter keine Farbe hat, trägt auch keine Farbebene etwas bei
                rest[leer] = 0
                for z, m in masken.values():
                    if "baseColor" in z.get("q", {}):
                        m[leer] = 0
            for z, m in masken.values():
                z["maskenbild"] = m
            self._bildebenen(bilder, E, F, rest, frei, self.abdeckung[ts])
            # Relief (Höhe/Normal) aus dem Ergebnis ganz unten, falls vorhanden
            relief = None
            h = E.get("height")
            n = E.get("normal")
            hat_h = h is not None and np.abs(h).max() > 1e-3
            hat_n = n is not None and (np.abs(n - [0.5, 0.5, 1.0]).max(-1) > 0.02).mean() > 0.001
            if hat_h or hat_n:
                relief = {"name": tr("Relief aus Substance"), "art": "relief", "sichtbar": True, "hatMaske": False,
                          "hoehe": h if hat_h else None, "normal": n if hat_n else None, "hinweise": []}
                sb.hinweise.append(tr("Höhe/Normal als fertiges Bild in „%s“ (unterste Ebene)") % tr("Relief aus Substance"))
            # ganz unten Painters Standardwerte, die überall gelten, wo keine Ebene Rauheit/Metall setzt
            vor = self._anlegen({"name": tr("Grundwerte aus Substance"), "art": "grund", "sichtbar": True,
                                 "hatMaske": False, "hinweise": []}, None, None, vorher)
            angelegt.append(vor)
            if relief:
                vor = self._anlegen(relief, vor, None, vorher)
                angelegt.append(vor)
            for nd in nodes:
                vor = self._anlegen(nd, vor, None, vorher)
                angelegt.append(vor)
            for a in vorher:
                tc("layer.remove", layer=a)
            for nd in zl.alle(nodes):
                for h_ in nd["hinweise"]:
                    sb.hinweise.append("%s: %s" % (nd["name"], h_))
            sb.ebenen = sum(1 for _ in zl.alle(nodes)) + (2 if relief else 1)
            if self._deckkraft(mat, ts, raster):
                sb.ebenen += 1
                sb.hinweise.append(tr("Deckkraft aus dem Painter-Kanal „Alpha“/„Opacity“ in „%s“ (oberste Ebene)")
                                   % tr("Deckkraft aus Substance"))
        except InterruptedError:
            raise
        except Exception as e:
            sb.fehler = str(e)[:200]
            for a in angelegt:
                try:
                    tc("layer.remove", layer=a)
                except Exception:
                    pass
            try:
                self._fertigbild(ts, E, vorher)
            except Exception as e2:
                sb.fehler += "; " + tr("auch das fertige Bild ging nicht: %s") % e2

    def _deckkraft(self, mat, ts, raster):
        """Ein eigener Painter-Kanal "Alpha"/"Opacity" (z. B. durchsichtige Linsen, die erst der Shader im Spiel
        auswertet) wird in TextureCraft zum Deckkraft-Kanal, als oberste Ebene mit Painters fertigem Ergebnis."""
        je = self.spp.nutzerkanal(mat, ("alpha", "opacity", "transparency", "deckkraft"))
        if not je:
            return False
        R = raster.R
        a = np.ones((raster.nv * R, raster.nu * R), np.float32)
        for (u, v), w in je.items():
            if (u, v) in raster.kacheln:
                w = np.ascontiguousarray(w, np.float32)
                if w.shape != (R, R):
                    w = np.asarray(Image.fromarray(w, "F").resize((R, R), Image.BILINEAR))
                a[raster.feld(u, v)] = w
        tc = self.tc
        try:
            tc("textureSet.channel.add", ts=ts, channel="opacity")
        except Exception:
            pass  # schon da
        oben = tc.raw("session.inspect")["layers"]
        if oben:
            tc("layer.select", layer=oben[0]["id"])
        lid = tc("layer.add.fill", name=tr("Deckkraft aus Substance"))["layer"]
        for ch in KANAELE:
            tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
        bild = self._png("deckkraft_%d.png" % lid, (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), "L")
        tc("layer.fill.set", layer=lid, channel="opacity", image=bild)
        self._ueber_kacheln(layer=lid)
        if oben and oben[0]["id"] != lid:
            tc("layer.move", layer=lid, above=oben[0]["id"])
        return True

    def _bilder_pruefen(self, nodes, F, cov):
        """Sichtbare Bild-Ebenen suchen. Eine ohne Maske, deren Bild nicht 1:1 auf den UVs liegt (in Painter
        verschoben, skaliert oder projiziert), bekommt ``platzbild`` und zählt bei der Rückrechnung nicht mit."""
        R = self.R
        bilder = []

        def gehen(ns, an):
            for n in ns:
                s = an and n["sichtbar"]
                if n["art"] == "gruppe":
                    gehen(n["kinder"], s)
                elif s and n["q"].get("baseColor", ("",))[0] == "b":
                    bilder.append(n)
        gehen(nodes, True)
        for n in bilder:
            a = self.spp.bild(n["q"]["baseColor"][1])
            if a is None:
                n["hinweise"].append(tr("Bild fehlt in der Datei"))
                n["platzbild"] = True
                continue
            a = _groesse(a, R, Image.BILINEAR)
            a = np.tile(a, (self.ras.nv, self.ras.nu, 1))
            n["_alpha"] = (a[..., 3] > 127) & cov
            n["_gleich"] = (np.linalg.norm(F - zl.lin(a[..., :3].astype(np.float32) / 255.0), axis=-1) < 0.03) & n["_alpha"]
            if not n["hatMaske"] and n["_gleich"].sum() < 0.5 * max(n["_alpha"].sum(), 1):
                n["platzbild"] = True
        return bilder

    def _bildebenen(self, bilder, E, F, rest, frei, cov):
        """Masken für Bild-Ebenen. Liegt ein Bild nicht 1:1 auf den UVs, bekommt die oberste solche Ebene
        das, was keine Farbebene erklärt, als platziertes Bild mit Maske."""
        unerklaert = ~(rest < zl.TOLERANZ) & cov
        # Liegt eine sichtbare Prozedur im Set, ist "unerklärt" nicht nur das Bild: dann nicht platzieren
        prozedur = False

        def gehen(ns, an):
            nonlocal prozedur
            for n in ns:
                s = an and n["sichtbar"]
                if n["art"] == "gruppe":
                    gehen(n["kinder"], s)
                elif s and n.get("fremd"):
                    prozedur = True
        gehen(self.knoten_aktuell, True)
        platzieren = []
        for n in bilder:
            if n.get("platzbild"):
                platzieren.append(n)
            elif n["hatMaske"] and n.get("maskenbild") is None:
                treffer = n["_gleich"] & unerklaert
                if treffer.sum() > 0.0005 * max(cov.sum(), 1):
                    n["maskenbild"] = treffer.astype(np.float32)
                else:
                    platzieren.append(n)
            n.pop("_gleich", None)
            n.pop("_alpha", None)
        for i, n in enumerate(reversed(platzieren)):  # oberste zuerst
            m = _dehnen(_oeffnen(unerklaert), 1) & cov
            if frei or prozedur or i > 0 or not m.any() or self.spp.bild(n["q"]["baseColor"][1]) is None:
                n["sichtbar"] = False
                n["hinweise"].append(tr("ausgeblendet: Bild liegt in Painter verschoben oder projiziert auf dem Modell, "
                                        "das Aussehen kommt aus der Rest-Ebene"))
                continue
            n["platziert"] = E["baseColor"]
            n["maskenbild"] = m.astype(np.float32)
            n["hinweise"].append(tr("Bild liegt in Painter verschoben oder projiziert: so übernommen, wie es auf dem Modell liegt (mit Maske)"))

    def _anlegen(self, n, unter, eltern, vorher):
        """Knoten n anlegen; unter = Geschwister darunter, eltern = Gruppe. Gibt die neue Ebenen-ID zurück."""
        tc = self.tc
        if unter is not None:
            tc("layer.select", layer=unter)
        elif eltern is not None:
            tc("layer.select", layer=eltern)
        else:
            tc("layer.select", layer=vorher[0])
        if n["art"] == "gruppe":
            lid = tc("layer.add.group", name=n["name"])["layer"]
        elif n["art"] == "grund":
            lid = tc("layer.add.fill", name=n["name"], roughness=0.3, metallic=0.0)["layer"]
            for ch in ("baseColor", "height", "normal"):
                tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
        elif n["art"] == "relief":
            lid = tc("layer.add.fill", name=n["name"])["layer"]
            for ch in ("baseColor", "roughness", "metallic"):
                tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
            if n["hoehe"] is not None:
                h16 = np.clip((n["hoehe"] + 0.5) * 65535 + 0.5, 0, 65535)
                tc("layer.fill.set", layer=lid, channel="height", image=self._png("relief_hoehe_%d.png" % lid, h16, "I;16"))
                self._ueber_kacheln(layer=lid)
            else:
                tc("layer.fill.set", layer=lid, channel="height", enabled=False)
            if n["normal"] is not None:
                nb = (np.clip(n["normal"], 0, 1) * 255 + 0.5).astype(np.uint8)
                tc("layer.fill.set", layer=lid, channel="normal", image=self._png("relief_normal_%d.png" % lid, nb, "RGB"),
                   normalFormat="openGl")
                self._ueber_kacheln(layer=lid)
            else:
                tc("layer.fill.set", layer=lid, channel="normal", enabled=False)
        else:
            q = n["q"]
            kw = {"name": n["name"]}
            bc = q.get("baseColor")
            if bc and bc[0] == "u":
                kw["color"] = [float(x) for x in bc[1][:3]]
            for ch in ("roughness", "metallic"):
                v = zl._uwert(q, ch)
                if v is not None:
                    kw[ch] = float(v)
            lid = tc("layer.add.fill", **kw)["layer"]
            for ch in KANAELE:
                src = q.get(ch)
                try:
                    if ch == "baseColor" and n.get("platziert") is not None:
                        tc("layer.fill.set", layer=lid, channel=ch,
                           image=self._png("platziert_%d.png" % lid, n["platziert"], "RGB"))
                        self._ueber_kacheln(layer=lid)
                        continue
                    if src and src[0] == "b":
                        name = self._painter_bild(src[1], ch)
                        if name:
                            extra = {"normalFormat": "openGl"} if ch == "normal" else {}
                            tc("layer.fill.set", layer=lid, channel=ch, image=name, **extra)
                            continue
                    elif src and src[0] == "u" and ch in ("baseColor", "roughness", "metallic"):
                        continue
                    elif src and src[0] == "u" and ch == "height":
                        tc("layer.fill.set", layer=lid, channel="height", value=float(src[1][0]) + 0.5)
                        continue
                    tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
                except Exception as e:
                    n["hinweise"].append("%s: %s" % (ch, e))
            for ch, (mode, op, _) in n["mix"].items():
                if mode == "Normal" and op >= 0.999:
                    continue
                try:
                    tc("layer.blend", layer=lid, channel=ch, mode=mode, opacity=op)
                except Exception as e:
                    n["hinweise"].append(tr("Mischmodus %s: %s") % (ch, e))
        if unter is not None:
            tc("layer.move", layer=lid, above=unter)
        m = n.get("maskenbild")
        if m is not None and m.max() > 0:
            nm = self._png("maske_%d.png" % lid, (np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8), "L")
            e = tc("mask.add.bitmap", layer=lid, image=nm)["effect"]
            self._ueber_kacheln(effect=e)
        elif n["hatMaske"]:
            tc("mask.add.black", layer=lid)
        if not n["sichtbar"]:
            tc("layer.visible", layer=lid, visible=False)
        if n["art"] == "gruppe":
            vor = None
            for c in n["kinder"]:
                vor = self._anlegen(c, vor, lid, vorher)
        return lid

    def _fertigbild(self, ts, E, vorher, name=tr("Fertig aus Substance"), maske=None):
        """Painters Ergebnis als eine Bild-Ebene (Notlösung für ein ganzes Set, oder als Rest-Ebene mit Maske)."""
        tc = self.tc
        tc("textureSet.select", ts=ts)
        oben = tc.raw("session.inspect")["layers"]  # oberste zuerst
        top = oben[0]["id"] if oben else None
        if top is not None:
            tc("layer.select", layer=top)
        lid = tc("layer.add.fill", name=name)["layer"]
        # Als Rest-Ebene nur das ins Bild, was sie übernimmt (mit etwas Rand gegen Farbsäume beim Filtern);
        # sonst steckt im Bild die ganze Textur, auch alles längst Nachgebaute.
        drin = _dehnen(maske, 2) if maske is not None else None
        leer = self.leer.get(ts)
        for ch in KANAELE:
            if ch == "baseColor" and "baseColor" in E:
                if leer is not None or drin is not None:  # leere und nicht übernommene Stellen durchsichtig
                    sichtbar = np.ones(E[ch].shape[:2], bool)
                    if leer is not None:
                        sichtbar &= ~leer
                    if drin is not None:
                        sichtbar &= drin
                    rgba = np.dstack([np.where(sichtbar[..., None], E[ch], 0).astype(np.uint8),
                                      np.where(sichtbar, 255, 0).astype(np.uint8)])
                    tc("layer.fill.set", layer=lid, channel=ch, image=self._png("%s_%d_farbe.png" % (_dateiname(name), lid), rgba, "RGBA"))
                else:
                    tc("layer.fill.set", layer=lid, channel=ch, image=self._png("%s_%d_farbe.png" % (_dateiname(name), lid), E[ch], "RGB"))
            elif ch in ("roughness", "metallic") and ch in E:
                w = E[ch] if drin is None else np.where(drin, E[ch], 0).astype(np.uint8)
                tc("layer.fill.set", layer=lid, channel=ch, image=self._png("%s_%d_%s.png" % (_dateiname(name), lid, ch), w, "L"))
            else:
                tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
        self._ueber_kacheln(layer=lid)
        if top is not None and top != lid:
            tc("layer.move", layer=lid, above=top)
        if maske is not None:
            e = tc("mask.add.bitmap", layer=lid, image=self._png("rest_maske_%d.png" % lid, maske.astype(np.uint8) * 255, "L"))["effect"]
            self._ueber_kacheln(effect=e)
        for a in vorher:
            try:
                tc("layer.remove", layer=a)
            except Exception:
                pass
        return lid

    # ------------------------------------------------------------ Vergleich und Rest

    def _vergleich(self, mat, ts):
        """TextureCraft rechnen lassen und mit Painter vergleichen. Gibt (abweichung, farbanteil, gesamtanteil, rauheitsanteil)."""
        tc = self.tc
        ordner = "pruefung/%d_%d" % (ts, int(time.time() * 1000) % 100000)
        dateien = tc.raw("textures.export", dir=ordner, ts=ts, format="png")["files"]
        E = self.ergebnisse[ts]
        cov = self.abdeckung[ts]
        r = self.raster[ts]
        R = r.R

        def lade(teil, modus):
            out = None
            for u, v in r.kacheln:
                endung = ("_%s.%d.png" % (teil, 1001 + u + 10 * v)) if r.gekachelt else ("_%s.png" % teil)
                f = next((d for d in dateien if d.endswith(endung)), None)
                if f is None:
                    continue
                a = _groesse(np.asarray(Image.open(os.path.join(self.ordner, f)).convert(modus)), R)
                if out is None:
                    out = np.zeros((r.nv * R, r.nu * R) + a.shape[2:], a.dtype)
                out[r.feld(u, v)] = a
            return out
        abw = np.zeros(cov.shape, bool)
        farbe = lade("baseColor", "RGB")
        fa = 1.0
        if farbe is not None and "baseColor" in E:
            d = np.abs(farbe.astype(int) - E["baseColor"].astype(int)).max(-1) > 8
            if self.leer.get(ts) is not None:
                d &= ~self.leer[ts]
            abw |= d
            fa = 1 - d[cov].mean() if cov.any() else 1.0
        ra = 1.0
        for ch in ("roughness", "metallic"):
            b = lade(ch, "L")
            if b is not None and ch in E:
                d = np.abs(b.astype(int) - E[ch].astype(int)) > 10
                abw |= d
                if ch == "roughness":
                    ra = 1 - d[cov].mean() if cov.any() else 1.0
        abw &= cov
        shutil.rmtree(os.path.join(self.ordner, ordner), ignore_errors=True)
        gesamt = 1 - abw[cov].mean() if cov.any() else 1.0
        return abw, fa, gesamt, ra

    def _rest_ebene(self, mat, ts, sb):
        self.ras = self.raster[ts]
        self.R = self.ras.R
        abw, fa, gesamt, ra = self._vergleich(mat, ts)
        sb.farbe, sb.rauheit = fa, ra
        if not abw.any():
            return
        maske = _dehnen(abw, 2) & _dehnen(self.abdeckung[ts], 2)
        cov = self.abdeckung[ts]
        sb.rest = float((maske & cov).sum() / max(cov.sum(), 1))
        self._fertigbild(ts, self.ergebnisse[ts], [], name=tr("Rest aus Substance (nicht nachbaubar)"), maske=maske)
        sb.ebenen += 1


def umwandeln(spp_pfad, ziel_pfad, aufloesung=2048, cli=None, melden=None, abbrechen=None) -> Bericht:
    return Umwandler(spp_pfad, ziel_pfad, aufloesung, cli, melden, abbrechen).los()
