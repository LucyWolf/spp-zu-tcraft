"""Eine .spp in ein TextureCraft-Projekt (.tcraft) umwandeln."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from . import abgleich, zerlegen as zl
from .texte import tr
from .spp import SppDatei, obj_schreiben
from .masken import Atlas, Nachbau, kerne_setzen as masken_kerne_setzen
from .rueckseiten import Szene
from .texturecraft import TextureCraft, finden

MAX_AUFLOESUNG = 8192
SPEICHER_GB = 10  # Standard-Grenze für den Arbeitsspeicher beim Rechnen der Masken
BYTE_JE_PUNKT = 300  # Spitze je Abtastpunkt beim Rechnen der Masken (gemessen ~215, mit Luft)
KANAELE = ("baseColor", "roughness", "metallic", "height", "normal")
FARBKANAELE = ("baseColor", "emissive")  # Farbbilder in sRGB
ALLE_KANAELE = KANAELE + ("emissive",)  # Leuchten nur in Sets, die es benutzen (sonst unnötig Grafikspeicher)


@dataclass
class SetBericht:
    name: str
    ebenen: int = 0
    ende: float = 0.0         # Anteil der Fläche, die am Schluss aussieht wie in Painter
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
            z.append(("✓ " if s.ende >= 0.98 else "• ") + tr("%s: %d Ebenen, %.1f %% wie in Painter") % (
                s.name, s.ebenen, s.ende * 100))
            for h in s.hinweise:
                z.append("    – " + h)
        return "\n".join(z)


def _bildquellen(n):
    """Kanäle einer Ebene, die ein eingebettetes Bild füllt: {Kanal: (Füllschritt, Bildadresse)}."""
    if n.get("art") != "fuellung":
        return {}
    out = {}
    for ch, src in (n.get("q") or {}).items():
        if not src or src[0] != "b":
            continue
        for a in ((n.get("roh") or {}).get("actions") or {}).get("items", []) or []:
            if a and a.get("__class") == "DataActionFill" and src[1] in str(a.get("sources")):
                out[ch] = (a, src[1])
                break
    return out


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
    def __init__(self, spp_pfad, ziel_pfad, aufloesung=2048, cli=None, melden=None, abbrechen=None,
                 speicher_gb=SPEICHER_GB, kerne=0, abgleich=True):
        self.spp_pfad = spp_pfad
        self.abgleich = bool(abgleich)
        masken_kerne_setzen(kerne)
        self.ziel = ziel_pfad
        self.wahl = int(aufloesung or 0)  # 0: je Texture Set wie in Painter
        self.R = self.wahl or 2048
        self.cli = cli
        self.speicher_gb = max(float(speicher_gb or SPEICHER_GB), 1.0)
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
        name = self.tc.raw("resource.import", path=pfad.replace(os.sep, "/"))["name"]
        if getattr(self, "_res_log", None) is not None:
            self._res_log.append(name)
        return name

    def _res_entfernen(self, namen, ts):
        """Eingespielte Bilder wieder freigeben: TextureCraft hält jedes (4K: ~300 MB), auch wenn die Ebene weg ist.
        Nur was kein anderes Set und kein geteiltes Painter-Bild mehr braucht."""
        geteilt = set(self.bilder.values())
        for t, namen_t in self.res_je_set.items():
            if t != ts:
                geteilt.update(namen_t)
        weg = {n for n in namen if n not in geteilt}
        for n in weg:
            try:
                self.tc("resource.remove", name=n)
            except Exception:
                pass
        mb = getattr(self, "maskenbilder", {})
        for k in [k for k, v in mb.items() if v in weg]:
            del mb[k]

    def _painter_bild(self, adresse, kanal):
        """Ein eingebettetes Painter-Bild als TextureCraft-Ressource (je Adresse und Kanalart einmal)."""
        schluessel = (adresse, kanal in FARBKANAELE)
        if schluessel in self.bilder:
            return self.bilder[schluessel]
        a = self.spp.bild(adresse)
        name = None
        if a is not None:
            stamm = _dateiname(adresse.split("?")[0].strip("/").split("/")[-1])[:60]
            if kanal in FARBKANAELE:
                name = self._png("%s_%d.png" % (stamm, len(self.bilder)), a, "RGBA")
            else:
                grau = np.asarray(Image.fromarray(a, "RGBA").convert("L"))
                name = self._png("%s_%d_grau.png" % (stamm, len(self.bilder)), grau, "L")
        self.bilder[schluessel] = name
        return name

    def _maske_legen(self, lid, m8):
        """Eine Maske (H, W) uint8 als Bild in die Ebene legen, zugeschnitten auf den Bereich, in dem etwas ist.
        TextureCraft hält jedes Bild als Fließkomma-RGBA im Speicher (4096² sind 270 MB), auch wenn nur ein Fleck
        darin gemalt ist; bei Hunderten Masken lief der Speicher voll. Das Stück wird über die UV-Projektion wieder
        genau an seine Stelle gelegt, außerhalb ist nichts. Gleiche Masken teilen sich ein Bild."""
        H, W = m8.shape
        y0, y1, x0, x1 = kasten = self._kasten(m8)
        stueck = np.ascontiguousarray(m8[y0:y1, x0:x1])
        schluessel = (hashlib.sha1(stueck.tobytes()).hexdigest(), stueck.shape, y0, x0, H, W)
        gemerkt = getattr(self, "maskenbilder", None)
        if gemerkt is None:
            gemerkt = self.maskenbilder = {}
        nm = gemerkt.get(schluessel)
        if nm is None:
            nm = gemerkt[schluessel] = self._png("maske_%d.png" % lid, stueck, "L")
        elif getattr(self, "_res_log", None) is not None:
            self._res_log.append(nm)  # geteiltes Bild: auch dieses Set braucht es
        e = self.tc("mask.add.bitmap", layer=lid, image=nm)["effect"]
        self._ausschnitt_legen(kasten, m8.shape, effect=e)
        return e

    @staticmethod
    def _kasten(m8):
        """(y0, y1, x0, x1) des Bereichs, in dem die Maske etwas hat, mit zwei leeren Pixeln Rand, damit das weiche
        Lesen am Rand des Stücks nichts hineinzieht."""
        H, W = m8.shape
        zeilen = np.flatnonzero(m8.any(1))
        spalten = np.flatnonzero(m8.any(0))
        return (max(int(zeilen[0]) - 2, 0), min(int(zeilen[-1]) + 3, H),
                max(int(spalten[0]) - 2, 0), min(int(spalten[-1]) + 3, W))

    def _ausschnitt_legen(self, kasten, form, **wo):
        """Ein Bild, das nur den Ausschnitt ``kasten`` eines Bildes der Größe ``form`` (H, W) enthält, über die
        UV-Projektion an seine Stelle legen; außerhalb liegt nichts."""
        y0, y1, x0, x1 = kasten
        H, W = form
        h, w = y1 - y0, x1 - x0
        if (h, w) == (H, W):
            self._ueber_kacheln(**wo)
            return
        r = self.ras
        # Bildkoordinate = UV × tiling + offset (UV einer Kachel 0..1, Bildzeilen von oben)
        self.tc("layer.fill.projection", projection="uv", wrap="none",
                tiling=[W / (r.nu * float(w)), H / (r.nv * float(h))], offset=[-x0 / float(w), -y0 / float(h)], **wo)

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
                self.melden(tr("Ebenen nachbauen: %s") % mat.name, 0.06 + 0.84 * i / len(arbeit))
                sb = SetBericht(mat.name)
                self.bericht.sets.append(sb)
                if not self.wahl:
                    self._painter_aufloesung(mat, ts, sb)
                self._set_bauen(mat, ts, sb)
                # gleich vergleichen und Painters Ergebnis freigeben: am Ende für alle Sets auf einmal lagen bei
                # 4096 je Set rund 400 MB im Speicher, bei vielen Sets mehr als die Masken selbst brauchen
                if not sb.fehler:
                    self.melden(tr("Mit Substance vergleichen") + ": " + mat.name)
                    abw, _, sb.ende, _ = self._vergleich(mat, ts)
                    if self.abgleich and sb.ende < 1.0:
                        try:
                            self._abgleichen(mat, ts, sb, abw)
                        except InterruptedError:
                            raise
                        except Exception as e:
                            sb.hinweise.append(tr("Abgleich mit Substance fehlgeschlagen: %s") % e)
                getattr(self, "bau", {}).pop(ts, None)
                for lager in (getattr(self, "ergebnisse", {}), getattr(self, "abdeckung", {}), getattr(self, "leer", {})):
                    lager.pop(ts, None)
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
        if not hasattr(self, "anker"):
            self.anker = zl.anker_sammeln(self.spp.materialien)
        nodes = [zl.knoten(it, self.anker) for it in mat.stapel]
        angelegt = []
        try:
            if "baseColor" not in E:
                raise ValueError(tr("Painter hat kein fertiges Ergebnis gespeichert"))
            # Masken: Painter speichert sie als Malschritte (Füllklicks, Pinselstriche, Radierer); daraus wird
            # je Ebene die gemalte Form ausgerechnet.
            self._masken(nodes, mat_index, raster, sb, mat.aufloesung)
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
            # Leuchten nur, wenn eine Ebene es setzt
            self.kanaele = KANAELE
            if any("emissive" in (nd.get("q") or {}) or "emissive" in (nd.get("inhalt_farben") or {})
                   or "emissive" in (nd.get("platziert") or {}) for nd in zl.alle(nodes)):
                try:
                    tc("textureSet.channel.add", ts=ts, channel="emissive")
                except Exception:
                    pass  # schon da
                self.kanaele = ALLE_KANAELE
            # ganz unten Painters Standardwerte, die überall gelten, wo keine Ebene Rauheit/Metall setzt
            vor = self._anlegen({"name": tr("Grundwerte aus Substance"), "art": "grund", "sichtbar": True,
                                 "hatMaske": False, "hinweise": []}, None, None, vorher)
            angelegt.append(vor)
            if relief:
                vor = self._anlegen(relief, vor, None, vorher)
                angelegt.append(vor)
            unten = vor
            self._res_log = []
            for nd in nodes:
                vor = self._anlegen(nd, vor, None, vorher)
                angelegt.append(vor)
            self.bau = getattr(self, "bau", {})
            self.bau[ts] = (nodes, unten, angelegt[len(angelegt) - len(nodes):])
            self.res_je_set = getattr(self, "res_je_set", {})
            self.res_je_set[ts] = set(self._res_log)
            self._res_log = None
            for a in vorher:
                tc("layer.remove", layer=a)
            for nd in zl.alle(nodes):
                eigene = list(dict.fromkeys(nd["hinweise"]))  # ohne Wiederholungen
                if eigene:
                    zeile = "%s: %s" % (nd["name"], "; ".join(eigene))
                    if zeile not in sb.hinweise:
                        sb.hinweise.append(zeile)
            sb.ebenen = sum(1 for _ in zl.alle(nodes)) + (2 if relief else 1)
            if self._deckkraft(mat, ts, raster, mat_index, sb):
                sb.ebenen += 1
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

    def _streifen(self, mat_index, raster, Rm):
        """In wie viele Streifen die Masken geteilt werden, damit die Rechnung in die Speichergrenze passt.
        Mehr Streifen heißt: weniger Speicher, aber länger, weil jeder Streifen alle Malschritte abspielt."""
        probe = Atlas(self.spp.meshes, mat_index, Raster(raster.kacheln, 256))
        punkte = len(probe.f) * (Rm / 256.0) ** 2
        return max(1, int(np.ceil(punkte * BYTE_JE_PUNKT / (self.speicher_gb * 1e9))))

    def _masken(self, nodes, mat_index, raster, sb, painter_R=0):
        """Jeder Ebene mit Maske ihre Form aus Painters Malschritten geben (``maskenbild``). Gerechnet wird so fein,
        wie Painter das Set hat, und dann auf die gewählte Auflösung gebracht (verkleinert oder weich vergrößert)."""
        mit = [n for n in zl.alle(nodes) if n["hatMaske"] or _bildquellen(n) or n.get("malt")]
        if not mit:
            return
        # in Painters Auflösung: feiner steckt in der Datei nicht, gröber gäbe Treppen. Bei größerer Wahl wird weich
        # vergrößert (8192 aus einem 4096-Projekt: viermal schneller, kaum ein Unterschied)
        Rm = min(int(painter_R) if painter_R else raster.R, MAX_AUFLOESUNG)
        H = raster.nv * Rm
        groesse = (raster.nu * raster.R, raster.nv * raster.R)
        streifen = min(self._streifen(mat_index, raster, Rm), max(H // 64, 1))
        if streifen > 1:
            sb.hinweise.append(tr("Masken in %d Teilen gerechnet (Speichergrenze %g GB)") % (streifen, self.speicher_gb))
        rand = max(32, Rm // 16)  # Überlappung, damit Weichzeichnen und Verwischen an den Streifenrändern stimmen
        grenzen = np.linspace(0, H, streifen + 1).astype(int)
        masken, bilder, inhalte, inhalt_bilder = {}, {}, {}, {}
        for k in range(streifen):
            y0, y1 = int(grenzen[k]), int(grenzen[k + 1])
            zeilen = None if streifen == 1 else (max(0, y0 - rand), min(H, y1 + rand))
            atlas = Atlas(self.spp.meshes, mat_index, Raster(raster.kacheln, Rm), zeilen)
            nb = Nachbau(atlas)
            if k == 0:
                self.melden(tr("Masken: %s – %s") % (sb.name, tr("sichtbare Teile")))
                erlaubt = nb.fremde_pruefen([n["roh"] for n in mit if n["hatMaske"]]
                                            + [{"maskActions": n["roh"].get("actions")} for n in mit if n.get("malt")])
            nb.fremd_erlaubt = erlaubt
            gelegt = {}
            for n in mit:
                teil = "" if streifen == 1 else " (%d/%d)" % (k + 1, streifen)
                self.melden(tr("Masken: %s – %s") % (sb.name, n["name"]) + teil)
                if n["hatMaske"]:
                    m, hinweise = nb.maske(n["roh"])
                    n["hinweise"].extend(hinweise)
                    if m is not None:
                        # halbe Genauigkeit reicht für Masken und spart bei vielen Ebenen viel Speicher
                        ziel = masken.setdefault(id(n), np.zeros(m.shape, np.float16))
                        ziel[y0:y1] = m[y0:y1]
                # gemalter Inhalt einer Malebene: Deckung, Farben je Kanal
                if n.get("malt"):
                    dk, farben, hinweise = nb.inhalt(n["roh"])
                    n["hinweise"].extend(hinweise)
                    if dk is not None:
                        ziel = inhalte.setdefault(id(n), np.zeros(dk.shape, np.float16))
                        ziel[y0:y1] = dk[y0:y1]
                        for ch, f in farben.items():
                            if isinstance(f, np.ndarray):
                                ziel = inhalt_bilder.setdefault((id(n), ch), np.zeros(f.shape, np.float16))
                                ziel[y0:y1] = f[y0:y1]
                            else:
                                n.setdefault("inhalt_farben", {})[ch] = f
                # eingebettete Bilder dorthin legen, wo Painter sie zeigt
                for ch, (fuellung, adr) in _bildquellen(n).items():
                    schluessel = (id(fuellung), adr)
                    if schluessel in gelegt:
                        continue
                    rgba = self.spp.bild(adr)
                    if rgba is None:
                        continue
                    b, hinweise = nb.bild(fuellung, rgba)
                    n["hinweise"].extend(hinweise)
                    gelegt[schluessel] = True
                    ziel = bilder.setdefault(schluessel, np.zeros(b.shape, np.float16))
                    ziel[y0:y1] = b[y0:y1]
            del atlas, nb

        def auf_groesse(b):
            if b.shape[1] == groesse[0] and b.shape[0] == groesse[1]:
                return b
            # feiner gerechnet: gemittelt verkleinern, das glättet die Kanten
            art = Image.BOX if b.shape[0] > groesse[1] else Image.BILINEAR
            return np.asarray(Image.fromarray(np.ascontiguousarray(b, np.float32), "F").resize(groesse, art))

        fertig = {}
        for n in mit:
            alpha = None
            for ch, (fuellung, adr) in _bildquellen(n).items():
                schluessel = (id(fuellung), adr)
                if schluessel not in bilder:
                    continue
                if schluessel not in fertig:
                    fertig[schluessel] = np.stack([auf_groesse(bilder[schluessel][..., c]) for c in range(4)], -1)
                b = fertig[schluessel]
                farbe = (np.clip(b[..., :3], 0, 1) * 255 + 0.5).astype(np.uint8)
                if ch not in FARBKANAELE:
                    farbe = np.asarray(Image.fromarray(farbe, "RGB").convert("L"))
                n.setdefault("platziert", {})[ch] = farbe
                if alpha is None or ch == "baseColor":
                    alpha = b[..., 3]
            m = masken.pop(id(n), None)
            if m is not None:
                m = auf_groesse(m)
            dk = inhalte.pop(id(n), None)
            if dk is not None:
                # Malebene: was sie gemalt hat, ist ihre Form; die Farbe kommt aus den Malschritten
                dk = auf_groesse(dk)
                m = dk if m is None else m * dk
                for ch, f in (n.get("inhalt_farben") or {}).items():
                    n["q"][ch] = ("u", list(f))
                for ch in ALLE_KANAELE:
                    b = inhalt_bilder.pop((id(n), ch), None)
                    if b is None:
                        continue
                    b = np.stack([auf_groesse(b[..., c]) for c in range(3)], -1)
                    if ch in FARBKANAELE:
                        b = zl.srgb(b)
                    elif ch == "height":
                        b = b + 0.5
                    b = (np.clip(b, 0, 1) * 255 + 0.5).astype(np.uint8)
                    n.setdefault("platziert", {})[ch] = b if ch in FARBKANAELE + ("normal",) else b[..., 0]
            if alpha is not None:
                m = alpha if m is None else m * alpha
            if m is not None:
                n["maskenbild"] = np.clip(m, 0, 1)

    def _rueckseiten(self, mat_index, raster):
        """Atlas 0/1: 0 auf den UVs der Flächen, die man nur von hinten sieht (Painter zeigt sie nicht).
        None, wenn es keine gibt."""
        if getattr(self, "szene", None) is None:
            self.szene = Szene(self.spp.meshes)
        R = raster.R
        weg = []
        for mi, m in enumerate(self.spp.meshes):
            if m.material != mat_index:
                continue
            w = self.szene.unsichtbar(mi)
            if w.any():
                weg.append((m, w))
        if not weg:
            return None
        img = Image.new("L", (raster.nu * R, raster.nv * R), 255)
        d = ImageDraw.Draw(img)
        lo, hi = np.array([np.inf, np.inf]), np.array([-np.inf, -np.inf])
        for m, w in weg:
            uv = np.c_[m.UV[:, 0] * R, (raster.nv - m.UV[:, 1]) * R]
            for f in m.F[w]:
                d.polygon([tuple(uv[i]) for i in f], fill=0)
            lo = np.minimum(lo, uv[np.unique(m.F[w])].min(0))
            hi = np.maximum(hi, uv[np.unique(m.F[w])].max(0))
        # Teilen sich sichtbare Flächen dieselben UVs (gespiegelt), bleiben sie sichtbar
        for mi, m in enumerate(self.spp.meshes):
            if m.material != mat_index:
                continue
            w = next((w for mm, w in weg if mm is m), np.zeros(len(m.F), bool))
            uv = np.c_[m.UV[:, 0] * R, (raster.nv - m.UV[:, 1]) * R]
            t = uv[m.F]
            im = (~w) & (t.max(1) >= lo).all(1) & (t.min(1) <= hi).all(1)
            for f in m.F[im]:
                d.polygon([tuple(uv[i]) for i in f], fill=255)
        a = np.asarray(img).astype(np.float32) / 255.0
        return a if (a < 0.5).any() else None

    def _deckkraft(self, mat, ts, raster, mat_index, sb):
        """Deckkraft-Kanal in TextureCraft, als oberste Ebene, aus zwei Quellen:
        - ein eigener Painter-Kanal "Alpha"/"Opacity" (z. B. durchsichtige Linsen, die erst der Shader im Spiel
          auswertet), mit Painters fertigem Ergebnis;
        - Flächen, die man nur von hinten sieht: Painter zeichnet keine Rückseiten, TextureCraft schon."""
        je = self.spp.nutzerkanal(mat, ("alpha", "opacity", "transparency", "deckkraft"))
        R = raster.R
        a = np.ones((raster.nv * R, raster.nu * R), np.float32)
        for (u, v), w in je.items():
            if (u, v) in raster.kacheln:
                w = np.ascontiguousarray(w, np.float32)
                if w.shape != (R, R):
                    w = np.asarray(Image.fromarray(w, "F").resize((R, R), Image.BILINEAR))
                a[raster.feld(u, v)] = w
        try:
            rs = self._rueckseiten(mat_index, raster)
        except Exception:
            rs = None  # die Ansicht ist nur Kosmetik, daran soll keine Umwandlung scheitern
        if not je and rs is None:
            return False
        if rs is not None:
            a = a * rs
        name = tr("Deckkraft aus Substance") if je else tr("Rückseiten ausblenden (wie Painter)")
        if je:
            sb.hinweise.append(tr("Deckkraft aus dem Painter-Kanal „Alpha“/„Opacity“ in „%s“ (oberste Ebene)") % name)
        if rs is not None:
            sb.hinweise.append(tr("Flächen, die man nur von hinten sieht, sind in „%s“ durchsichtig: Painter zeigt "
                                  "sie nicht, TextureCraft schon") % name)
        tc = self.tc
        try:
            tc("textureSet.channel.add", ts=ts, channel="opacity")
        except Exception:
            pass  # schon da
        oben = tc.raw("session.inspect")["layers"]
        if oben:
            tc("layer.select", layer=oben[0]["id"])
        lid = tc("layer.add.fill", name=name)["layer"]
        for ch in getattr(self, "kanaele", KANAELE):
            tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
        bild = self._png("deckkraft_%d.png" % lid, (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), "L")
        tc("layer.fill.set", layer=lid, channel="opacity", image=bild)
        self._ueber_kacheln(layer=lid)
        if oben and oben[0]["id"] != lid:
            tc("layer.move", layer=lid, above=oben[0]["id"])
        return True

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
            for ch in ("baseColor", "height", "normal") + tuple(c for c in getattr(self, "kanaele", ()) if c == "emissive"):
                tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
        elif n["art"] == "relief":
            lid = tc("layer.add.fill", name=n["name"])["layer"]
            for ch in ("baseColor", "roughness", "metallic") + tuple(c for c in getattr(self, "kanaele", ()) if c == "emissive"):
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
            # gelegte Bilder nur so groß wie die Maske: außerhalb zeigt die Ebene nichts, und TextureCraft hält jedes
            # Bild in voller Größe als Fließkomma im Speicher. Geht nur, wenn kein anderes Bild der Ebene dieselbe
            # Projektion braucht.
            platziert = n.get("platziert") or {}
            m = n.get("maskenbild")
            kasten = None
            if platziert and m is not None and m.max() >= 0.5 / 255 and not any(
                    (q.get(ch) or ("",))[0] == "b" and ch not in platziert for ch in getattr(self, "kanaele", KANAELE)):
                kasten = self._kasten((np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8))
            for ch in getattr(self, "kanaele", KANAELE):
                src = q.get(ch)
                try:
                    gelegt = platziert.get(ch)
                    if gelegt is not None:
                        extra = {"normalFormat": "openGl"} if ch == "normal" else {}
                        if kasten is not None:
                            form = gelegt.shape[:2]
                            gelegt = np.ascontiguousarray(gelegt[kasten[0]:kasten[1], kasten[2]:kasten[3]])
                        tc("layer.fill.set", layer=lid, channel=ch, image=self._png(
                            "bild_%d_%s.png" % (lid, ch), gelegt, "RGB" if gelegt.ndim == 3 else "L"), **extra)
                        if kasten is not None:
                            self._ausschnitt_legen(kasten, form, layer=lid)
                        else:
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
                    elif src and src[0] == "u" and ch == "emissive":
                        tc("layer.fill.set", layer=lid, channel="emissive", color=[float(x) for x in src[1][:3]])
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
        m8 = None if m is None else (np.clip(m, 0, 1) * 255 + 0.5).astype(np.uint8)
        if m8 is not None and m8.min() == 255:
            tc("mask.add.white", layer=lid)
        elif m8 is not None and m8.max() > 0:
            self._maske_legen(lid, m8)
        elif n["hatMaske"] or n.get("malt"):
            tc("mask.add.black", layer=lid)
        if not n["sichtbar"]:
            tc("layer.visible", layer=lid, visible=False)
        if n["art"] == "gruppe":
            vor = None
            for c in n["kinder"]:
                vor = self._anlegen(c, vor, lid, vorher)
        return lid

    def _fertigbild(self, ts, E, vorher, name=tr("Fertig aus Substance"), maske=None, kanaele=None):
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
        # Als Rest-Ebene nur den Bereich ins Bild, in dem sie wirkt: TextureCraft hält jedes Bild in voller Größe
        # als Fließkomma (4096²: ~270 MB), auch wenn nur ein Fleck darin ist.
        kasten = self._kasten(maske) if maske is not None else None

        def zu(a):
            return a if kasten is None else np.ascontiguousarray(a[kasten[0]:kasten[1], kasten[2]:kasten[3]])
        leer = self.leer.get(ts)
        for ch in getattr(self, "kanaele", KANAELE):
            if kanaele is not None and ch not in kanaele:  # Kanal weicht nicht ab: kein Bild (4K: ~300 MB je Bild)
                tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
            elif ch == "baseColor" and "baseColor" in E:
                if leer is not None or drin is not None:  # leere und nicht übernommene Stellen durchsichtig
                    sichtbar = np.ones(E[ch].shape[:2], bool)
                    if leer is not None:
                        sichtbar &= ~leer
                    if drin is not None:
                        sichtbar &= drin
                    rgba = np.dstack([np.where(sichtbar[..., None], E[ch], 0).astype(np.uint8),
                                      np.where(sichtbar, 255, 0).astype(np.uint8)])
                    tc("layer.fill.set", layer=lid, channel=ch, image=self._png("%s_%d_farbe.png" % (_dateiname(name), lid), zu(rgba), "RGBA"))
                else:
                    tc("layer.fill.set", layer=lid, channel=ch, image=self._png("%s_%d_farbe.png" % (_dateiname(name), lid), zu(E[ch]), "RGB"))
            elif ch in ("roughness", "metallic") and ch in E:
                w = E[ch] if drin is None else np.where(drin, E[ch], 0).astype(np.uint8)
                tc("layer.fill.set", layer=lid, channel=ch, image=self._png("%s_%d_%s.png" % (_dateiname(name), lid, ch), zu(w), "L"))
            else:
                tc("layer.fill.set", layer=lid, channel=ch, enabled=False)
        if kasten is not None:
            self._ausschnitt_legen(kasten, maske.shape, layer=lid)
        else:
            self._ueber_kacheln(layer=lid)
        if top is not None and top != lid:
            tc("layer.move", layer=lid, above=top)
        if maske is not None:  # nötig: TextureCraft beachtet die Durchsichtigkeit im Füllbild nicht
            self._maske_legen(lid, maske.astype(np.uint8) * 255)
        for a in vorher:
            try:
                tc("layer.remove", layer=a)
            except Exception:
                pass
        return lid

    # ------------------------------------------------------------ Vergleich und Rest

    def _abgleichen(self, mat, ts, sb, abw):
        """Abgleich mit Painters fertigem Bild (siehe abgleich.py), danach eine Ausgleichsebene für den Rest."""
        tc = self.tc
        E = self.ergebnisse[ts]
        cov = self.abdeckung[ts]
        flaeche = max(int(cov.sum()), 1)
        vorher_ende = sb.ende
        bau = getattr(self, "bau", {}).get(ts)
        if bau is not None and self.farb_abw is not None and self.farb_abw.any():
            nodes, unten, lids = bau
            self.melden(tr("Abgleich mit Substance: %s") % mat.name)
            gerichtet, ebenen = abgleich.abgleichen(nodes, E["baseColor"], self.farb_abw)
            if ebenen:
                tc("textureSet.select", ts=ts)
                for a in lids:
                    tc("layer.remove", layer=a)
                vor, neu = unten, []
                self._res_log = []
                for nd in nodes:
                    vor = self._anlegen(nd, vor, None, [unten])
                    neu.append(vor)
                self.bau[ts] = (nodes, unten, neu)
                alt, self.res_je_set[ts] = self.res_je_set.get(ts, set()), set(self._res_log)
                self._res_log = None
                self._res_entfernen(alt - self.res_je_set[ts], ts)
                abw, _, sb.ende, _ = self._vergleich(mat, ts)
                sb.hinweise.append(tr("Abgleich mit Substance: %d Masken an Painters Ergebnis gerichtet (%.1f %% der "
                                      "Fläche)") % (ebenen, 100.0 * gerichtet / flaeche))
        abw = abw & cov
        # Nur zusammenhängende Flächen: bis 2 Pixel breite Linien (Kanten, die TextureCraft und Painter verschieden
        # filtern) sind am Modell nicht zu sehen, würden den Ausschnitt aber über die ganze Textur ziehen.
        kern = _dehnen(~_dehnen(~abw, 1), 1)
        abw = abw & _dehnen(kern, 2)
        if abw.any():
            name = tr("Ausgleich aus Substance")
            kan = {ch for ch, d in (self.kanal_abw or {}).items() if (d & abw).any()} or None
            self._fertigbild(ts, E, [], name=name, maske=_dehnen(abw, 1), kanaele=kan)
            sb.ebenen += 1
            sb.hinweise.append(tr("Was danach noch abwich (%.1f %% der Fläche), liegt als fertiges Bild in „%s“ "
                                  "(oberste Ebene)") % (100.0 * abw.sum() / flaeche, name))
            sb.ende = self._vergleich(mat, ts)[2]
        sb.hinweise.append(tr("Ohne Abgleich %.1f %% wie in Painter") % (vorher_ende * 100))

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
        self.farb_abw = None
        self.kanal_abw = {}
        farbe = lade("baseColor", "RGB")
        fa = 1.0
        if farbe is not None and "baseColor" in E:
            d = np.abs(farbe.astype(int) - E["baseColor"].astype(int)).max(-1) > 8
            if self.leer.get(ts) is not None:
                d &= ~self.leer[ts]
            abw |= d
            self.farb_abw = d & cov
            self.kanal_abw["baseColor"] = self.farb_abw
            fa = 1 - d[cov].mean() if cov.any() else 1.0
        ra = 1.0
        for ch in ("roughness", "metallic"):
            b = lade(ch, "L")
            if b is not None and ch in E:
                d = np.abs(b.astype(int) - E[ch].astype(int)) > 10
                abw |= d
                self.kanal_abw[ch] = d & cov
                if ch == "roughness":
                    ra = 1 - d[cov].mean() if cov.any() else 1.0
        abw &= cov
        prob = os.environ.get("SPP_ZU_TCRAFT_PRUEFBILDER")  # nur zur Entwicklung: Vergleichsbilder ablegen
        if prob and farbe is not None and "baseColor" in E:
            os.makedirs(prob, exist_ok=True)
            n = _dateiname(mat.name)
            Image.fromarray(np.concatenate([E["baseColor"], farbe], 1)).save(os.path.join(prob, n + "_painter_tc.png"))
            Image.fromarray((abw * 255).astype(np.uint8)).save(os.path.join(prob, n + "_abweichung.png"))
        shutil.rmtree(os.path.join(self.ordner, ordner), ignore_errors=True)
        gesamt = 1 - abw[cov].mean() if cov.any() else 1.0
        return abw, fa, gesamt, ra


def umwandeln(spp_pfad, ziel_pfad, aufloesung=2048, cli=None, melden=None, abbrechen=None,
              speicher_gb=SPEICHER_GB, kerne=0, abgleich=True) -> Bericht:
    return Umwandler(spp_pfad, ziel_pfad, aufloesung, cli, melden, abbrechen, speicher_gb, kerne, abgleich).los()
