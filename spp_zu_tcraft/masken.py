"""Painters Maskenschritte nachspielen: Füllklicks (Polygon-Füllung), Pinselstriche und Radierer.

Painter speichert eine Maske nicht als Bild, sondern als Liste der Schritte, mit denen sie gemalt wurde:
- Füllklicks mit der Stelle, die angeklickt wurde (auf dem Modell oder in der UV-Ansicht), und ob ein Dreieck,
  ein Vieleck, ein ganzes Teil oder eine UV-Insel gefüllt wurde,
- Pinselstriche mit allen Punkten, der Kamera beim Malen und der Pinselgröße.
Hier wird jede Maske aus diesen Schritten neu auf die UVs gezeichnet. Farbe und Material spielen keine Rolle.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from .texte import tr

SPIEGEL = np.diag([-1.0, 1.0, 1.0, 1.0])


def _gl(m):
    """OpenGL-Matrix (spaltenweise gespeichert) als 4×4."""
    return np.asarray(m, np.float64).reshape(4, 4).T


def _treffer(o, d, A, B, C):
    """Ein Strahl gegen viele Dreiecke (Möller-Trumbore): Abstand t oder inf."""
    e1, e2 = B - A, C - A
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-15
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - A
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 0)
    return np.where(hit, t, np.inf)


class _Bund:
    """Zusammenhang (Union-Find) über Flächen."""

    def __init__(self, n):
        self.p = np.arange(n)

    def wurzeln(self, paare):
        p = self.p
        for a, b in paare:
            while p[a] != a:
                p[a] = p[p[a]]
                a = p[a]
            while p[b] != b:
                p[b] = p[p[b]]
                b = p[b]
            if a != b:
                p[max(a, b)] = min(a, b)
        for i in range(len(p)):
            p[i] = p[p[i]]
        return p


class Atlas:
    """Die Flächen eines Texture Sets im UV-Raster: zu jedem Pixel die Fläche und der Punkt auf dem Modell."""

    def __init__(self, meshes, mat_index, raster):
        R = raster.R
        self.R, self.nv = R, raster.nv
        self.H, self.W = raster.nv * R, raster.nu * R
        A, B, C, UA, UB, UC, wer, nrm = [], [], [], [], [], [], [], []
        for mi, m in enumerate(meshes):
            if m.material != mat_index:
                continue
            P = m.P.astype(np.float64)
            A.append(P[m.F[:, 0]])
            B.append(P[m.F[:, 1]])
            C.append(P[m.F[:, 2]])
            U = m.UV.astype(np.float64)
            UA.append(U[m.F[:, 0]])
            UB.append(U[m.F[:, 1]])
            UC.append(U[m.F[:, 2]])
            wer.append(np.full(len(m.F), mi))
            if m.N is not None and len(m.N) == len(m.P):
                nrm.append(m.N[m.F].astype(np.float64).sum(1))
            else:
                nrm.append(None)
        if not A:
            raise ValueError(tr("kein Modellteil für dieses Texture Set"))
        self.A, self.B, self.C = np.concatenate(A), np.concatenate(B), np.concatenate(C)
        self.UA, self.UB, self.UC = np.concatenate(UA), np.concatenate(UB), np.concatenate(UC)
        self.mesh = np.concatenate(wer)
        n = np.cross(self.B - self.A, self.C - self.A)
        self.flaeche3d = np.linalg.norm(n, axis=1) / 2
        n /= np.maximum(self.flaeche3d * 2, 1e-30)[:, None]
        # Flächen nach den Punkt-Normalen ausrichten (falls das Modell andersherum gewickelt ist)
        k = 0
        for x, m_ in zip(nrm, A):
            if x is not None:
                seite = np.einsum("ij,ij->i", n[k:k + len(m_)], x)
                n[k:k + len(m_)] *= np.where(seite < 0, -1.0, 1.0)[:, None]
            k += len(m_)
        self.n = n
        alle = np.concatenate([self.A, self.B, self.C])
        self.diag = float(np.linalg.norm(alle.max(0) - alle.min(0))) or 1.0
        # Flächennummer je Pixel. Liegen Flächen im UV-Raum übereinander (z. B. gespiegelte Hälften), malt
        # Painter auf beide dasselbe Pixel: darum mehrere Lagen, jede Fläche bekommt ihre eigenen Abtastpunkte.
        pa, pb, pc = self._px(self.UA), self._px(self.UB), self._px(self.UC)
        nf = len(pa)
        offen = np.arange(nf)
        s_pix, s_f = [], []
        self.ids_bild = None
        for lage in range(8):
            if not len(offen):
                break
            img = Image.new("I", (self.W, self.H), 0)
            d = ImageDraw.Draw(img)
            for k in offen:
                d.polygon([tuple(pa[k]), tuple(pb[k]), tuple(pc[k])], fill=int(k) + 1)
            ids = np.asarray(img, np.int32).reshape(-1)
            if self.ids_bild is None:
                self.ids_bild = ids.reshape(self.H, self.W)
            px = np.nonzero(ids)[0]
            fl = ids[px] - 1
            s_pix.append(px)
            s_f.append(fl)
            hat = np.zeros(nf, bool)
            hat[fl] = True
            # wer hier ganz verdeckt wurde, kommt in die nächste Lage (ganz winzige Flächen bleiben ohne Pixel)
            naechste = offen[~hat[offen]]
            if lage > 0 and len(naechste) == len(offen):
                break
            offen = naechste
        # Flächen ohne eigenes Pixel (kleiner als ein Pixel): ein Abtastpunkt an ihrer Mitte
        hat = np.zeros(nf, bool)
        hat[np.concatenate(s_f)] = True
        klein = np.nonzero(~hat)[0]
        if len(klein):
            m = (pa[klein] + pb[klein] + pc[klein]) / 3
            x = np.clip(m[:, 0].astype(np.int64), 0, self.W - 1)
            y = np.clip(m[:, 1].astype(np.int64), 0, self.H - 1)
            s_pix.append(y * self.W + x)
            s_f.append(klein)
        self.sidx = np.concatenate(s_pix).astype(np.int64)    # Pixel je Abtastpunkt (flach)
        self.f = np.concatenate(s_f).astype(np.int32)          # Fläche je Abtastpunkt
        self.idx, self.spix = np.unique(self.sidx, return_inverse=True)  # Pixel mit Fläche, Abtastpunkt -> Pixel
        self.spix = self.spix.astype(np.int64)
        y, x = np.divmod(self.sidx, self.W)
        q = np.c_[x + 0.5, y + 0.5]
        a, b, c = pa[self.f], pb[self.f], pc[self.f]
        v0, v1, v2 = b - a, c - a, q - a
        d00 = (v0 * v0).sum(1)
        d01 = (v0 * v1).sum(1)
        d11 = (v1 * v1).sum(1)
        d20 = (v2 * v0).sum(1)
        d21 = (v2 * v1).sum(1)
        den = d00 * d11 - d01 * d01
        den = np.where(np.abs(den) < 1e-20, 1.0, den)
        l1 = np.clip((d11 * d20 - d01 * d21) / den, 0, 1)
        l2 = np.clip((d00 * d21 - d01 * d20) / den, 0, 1)
        s = l1 + l2
        zu = s > 1
        l1[zu] /= s[zu]
        l2[zu] /= s[zu]
        l0 = 1 - l1 - l2
        self.p = (l0[:, None] * self.A[self.f] + l1[:, None] * self.B[self.f] + l2[:, None] * self.C[self.f]).astype(np.float32)
        # Größe eines Pixels auf dem Modell (je Fläche)
        e1, e2 = pb - pa, pc - pa
        uvfl = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2
        self.pixelgroesse = np.sqrt(self.flaeche3d / np.maximum(uvfl, 1.0))
        self._gruppen = {}
        self._ordnung = np.argsort(self.f, kind="stable").astype(np.int64)
        self._anfang = np.searchsorted(self.f[self._ordnung], np.arange(nf + 1))

    @property
    def uv(self):
        """UV je Abtastpunkt."""
        y, x = np.divmod(self.sidx, self.W)
        return np.c_[(x + 0.5) / self.R, self.nv - (y + 0.5) / self.R]

    def _px(self, U):
        return np.c_[U[:, 0] * self.R, (self.nv - U[:, 1]) * self.R]

    def pixel_von(self, flaechen):
        """Abtastpunkte der angegebenen Flächen."""
        flaechen = np.asarray(flaechen, np.int64)
        von = self._anfang[flaechen]
        n = self._anfang[flaechen + 1] - von
        if not len(n) or n.sum() == 0:
            return np.zeros(0, np.int64)
        lauf = np.repeat(von - np.cumsum(n) + n, n) + np.arange(int(n.sum()))
        return self._ordnung[lauf]

    # ------------------------------------------------ Füllgruppen

    def gruppe(self, art):
        """Gruppennummer je Fläche: 0 Dreieck, 1 Vieleck, 2 zusammenhängendes Teil, 3 UV-Insel."""
        if art in self._gruppen:
            return self._gruppen[art]
        nf = len(self.A)
        if art == 0:
            g = np.arange(nf)
        else:
            eps = 1e-6 * self.diag
            pk = [np.round(X / eps).astype(np.int64) for X in (self.A, self.B, self.C)]
            if art == 3:
                ue = 1e-5
                uk = [np.round(U / ue).astype(np.int64) for U in (self.UA, self.UB, self.UC)]
                schl = [np.c_[pk[i], uk[i]] for i in range(3)]
            else:
                schl = pk
            alle = np.concatenate(schl)
            _, punkt = np.unique(alle, axis=0, return_inverse=True)
            punkt = punkt.reshape(3, nf).T
            if art == 1:
                g = self._vielecke(punkt)
            else:
                g = self._zusammenhang(punkt, nf, getrennt_nach_mesh=False)
        self._gruppen[art] = g
        return g

    def _zusammenhang(self, punkt, nf, getrennt_nach_mesh):
        # jede Fläche hängt am ersten Eintrag ihrer Punkte
        erster = {}
        paare = []
        for fi in range(nf):
            for v in punkt[fi]:
                v = int(v)
                if v in erster:
                    paare.append((erster[v], fi))
                else:
                    erster[v] = fi
        return _Bund(nf).wurzeln(paare)

    def _vielecke(self, punkt):
        """Dreiecke, die zusammen ein ebenes Viereck bilden (über die längste Kante verbunden)."""
        nf = len(punkt)
        P = [self.A, self.B, self.C]
        laenge = np.stack([np.linalg.norm(P[(i + 1) % 3] - P[i], axis=1) for i in range(3)], 1)
        lang = np.argmax(laenge, 1)
        kanten = {}
        for fi in range(nf):
            i = lang[fi]
            k = tuple(sorted((int(punkt[fi, i]), int(punkt[fi, (i + 1) % 3]))))
            kanten.setdefault(k, []).append(fi)
        paare = []
        for fs in kanten.values():
            if len(fs) == 2 and float(self.n[fs[0]] @ self.n[fs[1]]) > 0.999:
                paare.append((fs[0], fs[1]))
        return _Bund(nf).wurzeln(paare)

    # ------------------------------------------------ Suchen

    def flaeche_bei_uv(self, u, v):
        x, y = int(u * self.R), int((self.nv - v) * self.R)
        for r in (0, 1, 2, 4, 8):
            ys, xs = slice(max(y - r, 0), y + r + 1), slice(max(x - r, 0), x + r + 1)
            feld = self.ids_bild[ys, xs]
            if feld.size and feld.max() > 0:
                return int(feld[feld > 0].flat[0]) - 1
        return None

    def flaeche_im_strahl(self, o, d, n=None):
        """Die erste Fläche, deren Vorderseite der Strahl trifft (Painter zeigt Rückseiten nicht)."""
        n = self.n if n is None else n
        t = _treffer(o, d, self.A, self.B, self.C)
        t[(n @ d) >= 0] = np.inf
        k = int(np.argmin(t))
        return k if np.isfinite(t[k]) else None


class Nachbau:
    """Spielt die Maskenschritte einer Ebene auf einem Atlas nach."""

    def __init__(self, atlas: Atlas, groesse_faktor=0.5):
        self.a = atlas
        self.faktor = groesse_faktor

    def maske(self, item):
        """Maske (H, W) float32 0..1 und Hinweise, oder (None, Hinweise) ohne Maskenschritte."""
        ma = item.get("maskActions")
        hinweise = []
        if ma is None:
            return None, hinweise
        a = self.a
        wert = np.full(len(a.idx), 1.0 if item.get("maskInitial") else 0.0, np.float32)
        self._schritte(ma, wert, hinweise)
        bild = np.zeros(a.H * a.W, np.float32)
        bild[a.idx] = wert
        bild = bild.reshape(a.H, a.W)
        belegt = np.zeros(a.H * a.W, bool)
        belegt[a.idx] = True
        return _auffuellen(bild, belegt.reshape(a.H, a.W), 4), sorted(set(hinweise))

    def bild(self, fuellung, rgba):
        """Ein Bild einer Füllung so auf die UVs legen, wie Painter es zeigt.
        rgba: (h, w, 4) uint8. Gibt ((H, W, 4) float32 0..1, Hinweise); Alpha 0 heißt: dort liegt das Bild nicht."""
        a = self.a
        hinweise = []
        art = fuellung.get("projection") or 0
        if art == 7:  # Ebene: Box mit Lage, Drehung (x, y, z) und halber Größe, Bild auf ihrer x/y-Seite
            pos = np.asarray(fuellung.get("dddPosition") or (0, 0, 0), np.float64)
            groesse = np.maximum(np.abs(np.asarray(fuellung.get("dddSize") or (1, 1, 1), np.float64)), 1e-9)
            rx, ry, rz = np.asarray(fuellung.get("dddEulerAngles") or (0, 0, 0), np.float64)
            dreh = _dreh(0, rx) @ _dreh(1, ry) @ _dreh(2, rz)
            lok = (a.p.astype(np.float64) - pos) @ dreh
            t = lok[:, :2] / groesse[:2] * 0.5 + 0.5
            drin = np.abs(lok[:, 2]) <= groesse[2]
            if fuellung.get("backfaceCulling", True):
                drin &= (a.n[a.f] @ dreh)[:, 2] > 0  # nur Flächen, die zur Box zeigen
        else:
            if art != 0:
                hinweise.append(tr("Bildprojektion %s nicht übernommen, über die UVs gelegt") % art)
            t = a.uv.copy()
            drin = np.ones(len(t), bool)
        tf = fuellung.get("uvTransformation") or {}
        if float(tf.get("rotation") or 0.0) != 0.0:
            hinweise.append(tr("Drehung des Bildes nicht übernommen"))
        mass = np.asarray(tf.get("scaleFactors") or (1, 1), np.float64)
        schub = np.asarray(tf.get("translation") or (0, 0), np.float64)
        t = (t - 0.5 - schub) * mass + 0.5
        if fuellung.get("uvSamplingWrap"):
            t = t % 1.0
        else:
            drin &= np.all((t >= 0) & (t < 1), 1)  # nicht wiederholt: außerhalb liegt nichts
        h, w = rgba.shape[:2]
        x = np.clip((t[:, 0] * w).astype(np.int64), 0, w - 1)
        y = np.clip(((1 - t[:, 1]) * h).astype(np.int64), 0, h - 1)  # Bildzeile 0 ist oben
        probe = rgba[y, x].astype(np.float32) / 255.0
        probe[~drin, 3] = 0.0
        # je Pixel: Alpha der stärksten Probe (bei überlappenden UVs zeigt Painter das Bild auf beiden Seiten),
        # Farbe nach Alpha gemittelt
        n = len(a.idx)
        alpha = np.zeros(n, np.float32)
        np.maximum.at(alpha, a.spix, probe[:, 3])
        gew = np.bincount(a.spix, probe[:, 3], minlength=n)
        aus = np.zeros((a.H * a.W, 4), np.float32)
        for k in range(3):
            aus[a.idx, k] = np.bincount(a.spix, probe[:, k] * probe[:, 3], minlength=n) / np.maximum(gew, 1e-9)
        aus[a.idx, 3] = alpha
        aus = aus.reshape(a.H, a.W, 4)
        belegt = np.zeros(a.H * a.W, bool)
        belegt[a.idx] = True
        belegt = belegt.reshape(a.H, a.W)
        for k in range(4):
            aus[..., k] = _auffuellen(aus[..., k], belegt, 4)
        return aus, sorted(set(hinweise))

    def _schritte(self, stapel, wert, hinweise):
        for s in (stapel or {}).get("items", []) or []:
            if not s or not s.get("enabled", True):
                continue
            k = s.get("__class", "")
            try:
                if k == "DataActionGroup":
                    self._schritte(s.get("subStack"), wert, hinweise)
                elif k == "DataActionDecal":
                    self._fuellklicks(s, wert)
                elif k in ("DataActionPaint", "DataActionEraser"):
                    self._striche(s, wert, k == "DataActionEraser", hinweise)
                elif k == "DataActionFill":
                    self._fuellen(s, wert, hinweise)
                elif k == "DataActionFilterLevels":
                    self._stufen(s, wert)
                elif k == "DataActionAnchor":
                    pass
                elif k == "DataActionSmudge":
                    hinweise.append(tr("Verwischen nicht übernommen"))
                elif k == "DataActionFilterProcedural":
                    url = ((s.get("procedural") or {}).get("urlToSbsRes") or "")
                    name = url.split("?")[0].rstrip("/").split("/")[-1] or "?"
                    if name in ("blur", "blur_slope", "blur_hq"):
                        self._weichzeichnen(s, wert)
                    else:
                        hinweise.append(tr("Maskenfilter „%s“ nicht übernommen") % name)
                else:
                    hinweise.append(tr("Maskenschritt %s nicht übernommen") % k.replace("DataAction", ""))
            except Exception as e:  # ein kaputter Schritt soll nicht die ganze Maske kosten
                hinweise.append(tr("Maskenschritt %s fehlgeschlagen: %s") % (k.replace("DataAction", ""), e))

    # ------------------------------------------------ Füllklicks

    def _fuellklicks(self, s, wert):
        a = self.a
        for h in s.get("hits") or []:
            if not h:
                continue
            farbe = float((h.get("color") or [1.0])[0])
            g = a.gruppe(int(h.get("granularity", 3)))
            gespiegelt = [False, True] if int(h.get("duplicateCount", 0) or 0) >= 1 else [False]
            flaechen = set()
            if h["__class"] == "DataDecalHitPunctual":
                for sp in gespiegelt:
                    f = self._klick(h, sp)
                    if f is not None:
                        flaechen.add(f)
            elif h["__class"] == "DataDecalHitRect":
                for sp in gespiegelt:
                    flaechen.update(self._rechteck(h, sp))
            if not flaechen:
                continue
            gruppen = np.unique(g[list(flaechen)])
            wahl = np.isin(g, gruppen)
            wert[np.unique(a.spix[wahl[a.f]])] = farbe

    def _klick(self, h, spiegel):
        a = self.a
        x, y = (float(v) for v in h["position"][:2])
        if h.get("viewType", 1) == 0:
            if spiegel:
                x = np.floor(x) + (1 - (x - np.floor(x)))
            return a.flaeche_bei_uv(x, y)
        inv = _gl(h["projViewInvMatrix"])
        p0 = inv @ np.array([2 * x - 1, 2 * y - 1, -1.0, 1.0])
        p1 = inv @ np.array([2 * x - 1, 2 * y - 1, 1.0, 1.0])
        p0, p1 = p0[:3] / p0[3], p1[:3] / p1[3]
        if spiegel:
            p0, p1 = p0 * [-1, 1, 1], p1 * [-1, 1, 1]
        d = p1 - p0
        return a.flaeche_im_strahl(p0, d / np.linalg.norm(d))

    def _rechteck(self, h, spiegel):
        a = self.a
        p0 = np.array(h.get("position0") or h.get("positionStart") or [0, 0], np.float64)[:2]
        p1 = np.array(h.get("position1") or h.get("positionEnd") or [0, 0], np.float64)[:2]
        lo, hi = np.minimum(p0, p1), np.maximum(p0, p1)
        mitte = (a.A + a.B + a.C) / 3
        if spiegel:
            mitte = mitte * [-1, 1, 1]
        if h.get("viewType", 1) == 0:
            uv = (a.UA + a.UB + a.UC) / 3
            if spiegel:
                uv = np.c_[np.floor(uv[:, 0]) + 1 - (uv[:, 0] - np.floor(uv[:, 0])), uv[:, 1]]
            drin = np.all((uv >= lo) & (uv <= hi), 1)
            return set(np.nonzero(drin)[0].tolist())
        # Bildschirm-Rechteck: die Flächen, die darin zu sehen sind
        M = np.linalg.inv(_gl(h["projViewInvMatrix"]))
        z = self._sicht(M, lo * 2 - 1, hi * 2 - 1, 0.0, spiegel)
        if z is None:
            return set()
        ndc = z["ndc"]
        drin = z["sichtbar"] & np.all((ndc >= lo * 2 - 1) & (ndc <= hi * 2 - 1), 1)
        return set(np.unique(a.f[z["pix"][drin]]).tolist())

    # ------------------------------------------------ Pinsel und Radierer

    def _striche(self, s, wert, radierer, hinweise):
        a = self.a
        b = s.get("brush") or {}
        deck = float(s.get("opacity", 1.0)) * float(b.get("flow", 1.0))
        if radierer:
            farbe = 0.0
        else:
            farbe = 1.0
            quellen = [q for q in (s.get("sourceColor") or []) if q]
            if quellen and quellen[0].get("__class") == "DataSourceUniform" and quellen[0].get("color") is not None:
                farbe = float(quellen[0]["color"][0])
            elif quellen and quellen[0].get("__class") == "DataSourceProcedural":
                # das Muster rechnet eine Substance-Prozedur aus (z. B. Fell); als volle Fläche würde es alles
                # zudecken, was Painter durchscheinen lässt
                hinweise.append(tr("Pinsel malt mit einer Substance-Prozedur, diese Striche fehlen"))
                return
            elif quellen:
                hinweise.append(tr("Pinsel malt mit einem Muster, als volle Fläche übernommen"))
        raum = b.get("brushSizeSpace", 1)
        groesse = float(b.get("brushSize", 0.01))
        # Striche mit derselben Kamera zusammen vorbereiten: ein Ausschnitt für alle
        gemeinsam = {}
        for st in s.get("strokes") or []:
            if st and st.get("points") and st.get("viewType", 1) != 0:
                M = _gl(st["projectionMatrix"]) @ _gl(st["viewMatrix"])
                p_ = np.array([p["position"][:2] for p in st["points"] if p], np.float64) * 2 - 1
                k = np.round(M, 7).tobytes()
                lo_, hi_ = p_.min(0), p_.max(0)
                if k in gemeinsam:
                    lo_, hi_ = np.minimum(lo_, gemeinsam[k][1]), np.maximum(hi_, gemeinsam[k][2])
                gemeinsam[k] = (M, lo_, hi_, int(st.get("duplicateCount", 0) or 0) >= 1)
        self.__dict__["_kameras"] = {}
        for M, lo_, hi_, sp in gemeinsam.values():
            if len(gemeinsam) <= 4:  # sonst würde der Zwischenspeicher sie gleich wieder verdrängen
                for spg in ([False, True] if sp else [False]):
                    self._sicht_kamera(M, spg, lo_ - 0.05, hi_ + 0.05)
        for st in s.get("strokes") or []:
            if not st or not st.get("points"):
                continue
            pkt = np.array([p["position"][:2] for p in st["points"] if p], np.float64)
            spiegeln = [False, True] if int(st.get("duplicateCount", 0) or 0) >= 1 else [False]
            for sp in spiegeln:
                if st.get("viewType", 1) == 0:
                    sel = self._strich_2d(st, pkt, groesse, raum, sp)
                else:
                    sel = self._strich_3d(st, pkt, groesse, raum, sp, b.get("cullingEnabled", True))
                if sel is None or not len(sel):
                    continue
                sel = np.unique(a.spix[sel])  # Abtastpunkte -> Pixel
                if radierer:
                    wert[sel] *= (1 - deck)
                else:
                    wert[sel] = wert[sel] * (1 - deck) + farbe * deck

    def _radius_welt(self, groesse, raum):
        return groesse * self.a.diag * self.faktor

    def _sicht_kamera(self, M, spiegel, lo_s, hi_s):
        """Sichtbarkeit für einen Bildausschnitt einer Kamera. Striche mit derselben Kamera teilen sie sich;
        reicht der gespeicherte Ausschnitt nicht, wird er vergrößert."""
        schluessel = (np.round(M, 7).tobytes(), bool(spiegel))
        lager = self.__dict__.setdefault("_kameras", {})
        lo_s = np.maximum(lo_s, -1.3)
        hi_s = np.minimum(hi_s, 1.3)
        alt = lager.get(schluessel)
        if alt is not None and np.all(alt[0] <= lo_s) and np.all(alt[1] >= hi_s):
            return alt[2]
        if alt is not None:
            # großzügig wachsen, damit nicht jeder weitere Strich neu rechnen muss
            lo_s, hi_s = np.minimum(lo_s, alt[0]), np.maximum(hi_s, alt[1])
            mitte, halb = (lo_s + hi_s) / 2, (hi_s - lo_s) / 2 * 1.5 + 0.05
            lo_s, hi_s = np.maximum(mitte - halb, -1.3), np.minimum(mitte + halb, 1.3)
        if alt is None and len(lager) >= 4:
            lager.pop(next(iter(lager)))
        z = self._sicht(M, lo_s, hi_s, 0.0, spiegel)
        lager[schluessel] = (lo_s, hi_s, z)
        return z

    def _sicht(self, M, lo_s, hi_s, rand, spiegel):
        """Abtastpunkte der Flächen im Bildausschnitt [lo_s, hi_s] (+ rand, in Bildschirmeinheiten -1..1),
        mit ihrer Lage auf dem Bildschirm und ob sie von dieser Kamera aus zu sehen sind.
        Gibt None oder ein dict mit pix, ndc, sichtbar, puffer (Tiefe) und Rasterdaten zurück."""
        a = self.a
        senk, f, auge, blick = _kamera(M)
        ecken = self.__dict__.get("_ecken")
        if ecken is None:
            ecken = self._ecken = np.stack([a.A, a.B, a.C], 1)
        if spiegel:
            ecken = ecken * [-1, 1, 1]
        pk = (np.round(M, 7).tobytes(), bool(spiegel))
        proj = self.__dict__.get("_proj")
        if proj is None or proj[0] != pk:
            e4 = np.concatenate([ecken, np.ones(ecken.shape[:2] + (1,))], -1) @ M.T
            w = e4[..., 3]
            vorn = (w > 1e-9).all(1)
            endc = e4[..., :2] / np.where(w > 1e-9, w, 1.0)[..., None]
            proj = self._proj = (pk, e4, vorn, endc.min(1), endc.max(1))
        _, e4, vorn, lo_f, hi_f = proj
        kf = np.nonzero(vorn & np.all(hi_f >= lo_s - rand, 1) & np.all(lo_f <= hi_s + rand, 1))[0]
        if not len(kf):
            return None
        pix = a.pixel_von(kf)
        if not len(pix):
            return None
        pos = a.p[pix].astype(np.float64)
        n = a.n[a.f[pix]]
        if spiegel:
            pos = pos * [-1, 1, 1]
            n = n * [-1, 1, 1]
        c = np.c_[pos, np.ones(len(pos))] @ M.T
        tz = c[:, 3]
        gut = tz > 1e-9
        ndc = c[:, :2] / np.where(gut, tz, 1.0)[:, None]
        if senk:
            zu = (n @ -blick) > 0
        else:
            zu = np.einsum("ij,ij->i", n, auge - pos) > 0
        vorne = gut & zu  # Rückseiten zeigt Painter nicht: sie verdecken nichts und werden nicht bemalt
        if not vorne.any():
            return None
        # Tiefenpuffer so fein wie die Texturpixel auf dem Bildschirm, aus den Dreiecken gerastert
        welt_px = a.pixelgroesse[a.f[pix]]
        sp_ndc = welt_px * f / (1.0 if senk else np.maximum(tz, 1e-6))
        lo = np.maximum(ndc[vorne].min(0), lo_s - rand)
        hi = np.minimum(ndc[vorne].max(0), hi_s + rand)
        if np.any(hi <= lo):
            return None
        ps = max(float(np.median(sp_ndc[vorne])), 1e-5, float((hi - lo).max()) / 1280)
        # Dreiecke: nur Vorderseiten verdecken
        fe = e4[kf]
        fw = fe[..., 3]
        fn = a.n[kf] * ([-1, 1, 1] if spiegel else 1)
        fm = ecken[kf].mean(1)
        if senk:
            fzu = (fn @ -blick) > 0
        else:
            fzu = np.einsum("ij,ij->i", fn, auge - fm) > 0
        fe, fw = fe[fzu], fw[fzu]
        fxy = (fe[..., :2] / fw[..., None] - lo) / ps
        fiz = 1.0 / fw if not senk else -fe[..., 2]  # perspektivisch 1/w (linear auf dem Bildschirm); größer = näher
        gw = np.maximum(((hi - lo) / ps).astype(int) + 2, 1)
        while True:
            x0 = np.clip(np.floor(fxy[..., 0].min(1)).astype(np.int64), 0, gw[0] - 1)
            x1 = np.clip(np.ceil(fxy[..., 0].max(1)).astype(np.int64), 0, gw[0] - 1)
            y0 = np.clip(np.floor(fxy[..., 1].min(1)).astype(np.int64), 0, gw[1] - 1)
            y1 = np.clip(np.ceil(fxy[..., 1].max(1)).astype(np.int64), 0, gw[1] - 1)
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            anzahl = bw * bh
            if anzahl.sum() < 40_000_000 or ps > 1:
                break
            ps *= 2
            fxy = fxy / 2
            gw = np.maximum(((hi - lo) / ps).astype(int) + 2, 1)
        nah = np.full(gw[1] * gw[0], -np.inf)    # größtes 1/w (= nächste Fläche) je Bildpunkt
        a0, a1, a2 = fxy[:, 0], fxy[:, 1], fxy[:, 2]
        den = (a1[:, 0] - a0[:, 0]) * (a2[:, 1] - a0[:, 1]) - (a2[:, 0] - a0[:, 0]) * (a1[:, 1] - a0[:, 1])
        ok = np.abs(den) > 1e-12
        idx = np.nonzero(ok)[0]
        # in Blöcken von etwa 4 Millionen Bildpunkten, damit der Speicher klein bleibt
        kum = np.cumsum(anzahl[idx])
        grenzen = np.searchsorted(kum, np.arange(4_000_000, int(kum[-1]) + 4_000_000, 4_000_000)) if len(idx) else []
        start = 0
        for ende in list(grenzen) + [len(idx)]:
            ende = max(int(ende), start + 1)
            if start >= len(idx):
                break
            t = idx[start:ende]
            start = ende
            n_ = anzahl[t]
            tri = np.repeat(t, n_)
            off = np.arange(int(n_.sum())) - np.repeat(np.cumsum(n_) - n_, n_)
            px_ = x0[tri] + off % bw[tri] + 0.5
            py_ = y0[tri] + off // bw[tri] + 0.5
            p0, p1, p2 = a0[tri], a1[tri], a2[tri]
            d_ = den[tri]
            l1 = ((px_ - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p2[:, 0] - p0[:, 0]) * (py_ - p0[:, 1])) / d_
            l2 = ((p1[:, 0] - p0[:, 0]) * (py_ - p0[:, 1]) - (px_ - p0[:, 0]) * (p1[:, 1] - p0[:, 1])) / d_
            l0 = 1 - l1 - l2
            drin = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
            iz = l0 * fiz[tri, 0] + l1 * fiz[tri, 1] + l2 * fiz[tri, 2]
            lin_ = (py_.astype(np.int64)) * gw[0] + px_.astype(np.int64)
            np.maximum.at(nah, lin_[drin], iz[drin])
        # Abtastpunkte prüfen: nicht weiter hinten als die nächste Fläche an ihrem Bildpunkt (mit etwas
        # Spielraum: so viel, wie sich die Tiefe ihrer eigenen Fläche über einen Bildpunkt ändert)
        ix = np.clip(((ndc - lo) / ps).astype(int), 0, gw - 1)
        lin = ix[:, 1] * gw[0] + ix[:, 0]
        iz_s = 1.0 / np.where(gut, tz, 1.0) if not senk else -c[:, 2]
        # Steigung je Fläche (1/w je Bildpunkt)
        steig = np.zeros(len(a.A))
        g0 = np.c_[a1[:, 0] - a0[:, 0], a1[:, 1] - a0[:, 1]]
        g1 = np.c_[a2[:, 0] - a0[:, 0], a2[:, 1] - a0[:, 1]]
        dz1 = fiz[:, 1] - fiz[:, 0]
        dz2 = fiz[:, 2] - fiz[:, 0]
        dd = np.where(ok, den, 1.0)
        gx = (dz1 * g1[:, 1] - dz2 * g0[:, 1]) / dd
        gy = (dz2 * g0[:, 0] - dz1 * g1[:, 0]) / dd
        steig[kf[fzu]] = np.where(ok, np.hypot(gx, gy), 0.0)
        tol = 1.5 * steig[a.f[pix]] + 1e-4 * np.abs(iz_s)
        frei = ~np.isfinite(nah[lin])
        im_bild = np.all((ndc >= lo) & (ndc <= hi), 1)
        sichtbar = vorne & im_bild & (frei | (iz_s >= nah[lin] - tol))
        puffer = np.where(np.isfinite(nah), 1.0 / np.where(np.isfinite(nah) & (nah != 0), nah, 1.0), np.inf)
        if senk:
            puffer = np.where(np.isfinite(nah), 1.0, np.inf)  # orthografisch: Größe hängt nicht von der Tiefe ab
        puffer = puffer.reshape(gw[1], gw[0])
        # sichtbare Abtastpunkte nach Bildpunkt sortiert: ein Strich holt sich nur die aus seinem Ausschnitt
        sv = np.nonzero(sichtbar)[0]
        reihe = np.argsort(ix[sv, 1].astype(np.int16), kind="stable")  # nach Bildzeile (schnelle Radix-Sortierung)
        sv = sv[reihe]
        return {"pix": pix, "ndc": ndc, "sichtbar": sichtbar, "puffer": puffer, "lo": lo, "ps": ps, "gw": gw,
                "senk": senk, "sv": sv, "svzeile": ix[sv, 1]}

    def _strich_3d(self, st, pkt, groesse, raum, spiegel, rueckseiten_weg):
        M = _gl(st["projectionMatrix"]) @ _gl(st["viewMatrix"])
        senk, f, _, _ = _kamera(M)
        ndc_p = pkt * 2 - 1
        lo_s, hi_s = ndc_p.min(0), ndc_p.max(0)
        rw = self._radius_welt(groesse, raum)
        # erst der Ausschnitt des Strichs (plus Rand), dann mit dem echten Pinselradius nachfassen
        rand = 0.05
        for _ in range(4):
            z = self._sicht_kamera(M, spiegel, lo_s - rand, hi_s + rand)
            if z is None:
                return None
            lo, ps, gw, puffer = z["lo"], z["ps"], z["gw"], z["puffer"]
            innen = np.all((ndc_p >= lo) & (ndc_p <= lo + gw * ps), 1)
            pp = np.clip(((ndc_p - lo) / ps).astype(int), 0, gw - 1)
            unter = np.where(innen, puffer[pp[:, 1], pp[:, 0]], np.inf)
            drauf = np.isfinite(unter)
            if not drauf.any():
                return None
            noetig = float((rw * f / (1.0 if senk else unter[drauf])).max()) * 1.05
            if noetig <= rand or rand >= 1.3:
                break
            rand = min(noetig, 1.3)
        rad = np.where(drauf, rw * f / (1.0 if senk else np.where(drauf, unter, 1.0)), 0.0)
        r_px = rad / ps
        rmax = float(rad.max())
        # nur der Ausschnitt um den Strich
        o0 = np.maximum(np.floor((lo_s - rmax - lo) / ps).astype(int) - 2, 0)
        o1 = np.minimum(np.ceil((hi_s + rmax - lo) / ps).astype(int) + 2, gw)
        if np.any(o1 <= o0):
            return None
        bild = Image.new("L", (int(o1[0] - o0[0]), int(o1[1] - o0[1])), 0)
        d = ImageDraw.Draw(bild)
        xy = (ndc_p - lo) / ps - o0
        for i in range(len(xy)):
            if not drauf[i]:
                continue
            r = max(r_px[i], 0.5)
            x, y = xy[i]
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
            if i + 1 < len(xy) and drauf[i + 1]:
                bw = int(round(2 * min(r_px[i], r_px[i + 1])))
                if bw >= 1:
                    d.line([tuple(xy[i]), tuple(xy[i + 1])], fill=255, width=bw)
        maske = np.asarray(bild) > 127
        # sichtbare Abtastpunkte im Ausschnitt, Zeile für Zeile aus der sortierten Liste
        von = np.searchsorted(z["svzeile"], o0[1])
        bis = np.searchsorted(z["svzeile"], o1[1])
        if bis <= von:
            return None
        k = z["sv"][von:bis]
        jx = ((z["ndc"][k] - lo) / ps).astype(int) - o0
        k = k[(jx[:, 0] >= 0) & (jx[:, 0] < o1[0] - o0[0])]
        jx = np.clip(((z["ndc"][k] - lo) / ps).astype(int) - o0, 0, o1 - o0 - 1)
        return z["pix"][k[maske[jx[:, 1], jx[:, 0]]]]

    def _strich_2d(self, st, pkt, groesse, raum, spiegel):
        """Strich in der UV-Ansicht: die Punkte sind UV-Koordinaten (über alle Kacheln)."""
        a = self.a
        uvp = pkt.copy()
        if spiegel:
            uvp[:, 0] = np.floor(uvp[:, 0]) + 1 - (uvp[:, 0] - np.floor(uvp[:, 0]))
        if raum == 1:
            # Größe auf dem Modell: über die Pixelgröße der Fläche unter dem Strich in UV umrechnen
            f = None
            for u, v in uvp[:: max(1, len(uvp) // 8)]:
                f = a.flaeche_bei_uv(u, v)
                if f is not None:
                    break
            if f is None:
                return None
            r = self._radius_welt(groesse, raum) / max(a.pixelgroesse[f] * a.R, 1e-12)
        else:
            r = groesse * self.faktor
        R = a.R
        px = np.c_[uvp[:, 0] * R, (a.nv - uvp[:, 1]) * R]
        rp = max(r * R, 0.5)
        lo = np.floor(px.min(0) - rp - 1).astype(int)
        hi = np.ceil(px.max(0) + rp + 1).astype(int)
        lo = np.maximum(lo, 0)
        hi = np.minimum(hi, [a.W, a.H])
        if np.any(hi <= lo):
            return None
        bild = Image.new("L", (int(hi[0] - lo[0]), int(hi[1] - lo[1])), 0)
        d = ImageDraw.Draw(bild)
        xy = px - lo
        for i in range(len(xy)):
            x, y = xy[i]
            d.ellipse([x - rp, y - rp, x + rp, y + rp], fill=255)
            if i + 1 < len(xy):
                d.line([tuple(xy[i]), tuple(xy[i + 1])], fill=255, width=max(int(round(2 * rp)), 1))
        maske = np.asarray(bild) > 127
        y, x = np.divmod(a.sidx, a.W)
        im = (x >= lo[0]) & (x < hi[0]) & (y >= lo[1]) & (y < hi[1])
        sel = np.nonzero(im)[0]
        return sel[maske[y[sel] - lo[1], x[sel] - lo[0]]]

    # ------------------------------------------------ Füllung und Filter

    def _weichzeichnen(self, s, wert):
        """Painters Weichzeichner auf der Maske, im UV-Raum. Substance-Filter rechnen ihre Stärke in Pixeln
        bezogen auf 256 Pixel Bildbreite; über die Inselränder hinaus wird die Maske vorher fortgesetzt."""
        a = self.a
        staerke = 1.0
        for t in ((s.get("procedural") or {}).get("tweaks") or []):
            if t and t.get("identifier") == "intensity":
                staerke = float(t.get("value", 1.0))
        sigma = staerke * a.R / 256.0
        if sigma < 0.3:
            return
        bild = np.zeros(a.H * a.W, np.float32)
        bild[a.idx] = wert
        belegt = np.zeros(a.H * a.W, bool)
        belegt[a.idx] = True
        bild = _auffuellen(bild.reshape(a.H, a.W), belegt.reshape(a.H, a.W), min(int(2 * sigma) + 2, 16))
        bild = _gauss(bild, sigma)
        wert[:] = bild.reshape(-1)[a.idx]

    def _fuellen(self, s, wert, hinweise):
        for q in s.get("sources") or []:
            if not q:
                continue
            if q.get("__class") == "DataSourceUniform" and q.get("color") is not None:
                op = float(q.get("opacity", 1.0))
                wert[:] = wert * (1 - op) + float(q["color"][0]) * op
            else:
                url = ((q.get("procedural") or {}).get("urlToSbsRes") or "")
                name = url.split("?")[0].rstrip("/").split("/")[-1] or q.get("__class", "?").replace("DataSource", "")
                if name == "mg_uv_border_distance":
                    op = float(q.get("opacity", 1.0))
                    wert[:] = wert * (1 - op) + self._uv_rand(q) * op
                else:
                    hinweise.append(tr("Maskenfüllung „%s“ nicht übernommen") % name)

    def _uv_rand(self, q):
        """Painters Generator „UV Border Distance“: hell am Rand der UV-Inseln, nach innen abnehmend
        (Abstand in UV-Einheiten, "distance")."""
        a = self.a
        tw = {t.get("identifier"): t.get("value") for t in ((q.get("procedural") or {}).get("tweaks") or []) if t}
        weite = max(float(tw.get("distance", 0.01) or 0.01) * a.R, 1.0)
        belegt = np.zeros(a.H * a.W, bool)
        belegt[a.idx] = True
        innen = belegt.reshape(a.H, a.W)
        abstand = np.full(innen.shape, weite, np.float32)
        for i in range(int(np.ceil(weite))):
            weiter = innen.copy()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                weiter &= np.roll(np.roll(innen, dy, 0), dx, 1)
            abstand[innen & ~weiter] = i
            innen = weiter
            if not innen.any():
                break
        v = 1.0 - np.clip(abstand / weite, 0, 1)
        lage = float(tw.get("position", 0.5) if tw.get("position") is not None else 0.5)
        kontrast = float(tw.get("contrast", 1.0) if tw.get("contrast") is not None else 1.0)
        if kontrast != 1.0 or lage != 0.5:
            v = np.clip((v - (1 - lage)) * max(kontrast, 1e-3) + 0.5, 0, 1)
        if tw.get("invert"):
            v = 1 - v
        return v.reshape(-1)[a.idx].astype(np.float32)

    def _stufen(self, s, wert):
        lv = s.get("levels") or {}
        i0 = float((lv.get("inputMinimum") or [0])[0])
        i1 = float((lv.get("inputMaximum") or [1])[0])
        o0 = float((lv.get("outputMinimum") or [0])[0])
        o1 = float((lv.get("outputMaximum") or [1])[0])
        g = float((lv.get("gamma") or [1])[0]) or 1.0
        x = np.clip((wert - i0) / max(i1 - i0, 1e-6), 0, 1) ** (1 / g)
        wert[:] = o0 + (o1 - o0) * x


def _dreh(achse, w):
    """Drehung um eine Achse (0 = x, 1 = y, 2 = z) um w (Bogenmaß)."""
    c, s = np.cos(w), np.sin(w)
    if achse == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if achse == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def _kamera(M):
    """Aus Projektion·Ansicht: (orthografisch?, Maßstab Welt->Bildschirm, Augpunkt, Blickrichtung)."""
    f = float(np.linalg.norm(M[0, :3])) or 1.0
    senk = float(np.linalg.norm(M[3, :3])) < 1e-9
    blick = -M[3, :3] / (np.linalg.norm(M[3, :3]) or 1.0)  # w = -z_Ansicht: Blick zeigt zu wachsendem w
    if senk:
        blick = np.cross(M[0, :3], M[1, :3])
        blick = blick / (np.linalg.norm(blick) or 1.0)
        # in Blickrichtung wächst die Tiefe (Zeile 2), sonst umdrehen
        if blick @ M[2, :3] < 0:
            blick = -blick
        return True, f, None, blick
    # Augpunkt: x = y = w = 0
    A = M[[0, 1, 3], :3]
    b = -M[[0, 1, 3], 3]
    auge = np.linalg.solve(A, b)
    return False, f, auge, -blick


def _gauss(bild, sigma):
    """Gaußscher Weichzeichner (getrennt in Zeilen und Spalten)."""
    r = max(int(3 * sigma), 1)
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    p = np.pad(bild, r, mode="edge")
    zeilen = sum(k[i] * p[:, i:i + bild.shape[1]] for i in range(len(k)))[r:-r]
    p = zeilen
    p = np.pad(p, ((r, r), (0, 0)), mode="edge")
    return sum(k[i] * p[i:i + bild.shape[0]] for i in range(len(k))).astype(np.float32)


def _loecher_fuellen(p, n):
    """Leere Stellen des Tiefenpuffers mit dem kleinsten Nachbarwert füllen."""
    for _ in range(n):
        leer = ~np.isfinite(p)
        if not leer.any():
            break
        q = p.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            r = np.roll(np.roll(p, dy, 0), dx, 1)
            q = np.where(leer, np.minimum(q, r), q)
        p = q
    return p


def _auffuellen(bild, belegt, n):
    """Werte n Pixel über den Rand der UV-Inseln hinaus fortsetzen (gegen Säume beim Filtern)."""
    for _ in range(n):
        frei = ~belegt
        if not frei.any():
            break
        summe = np.zeros_like(bild)
        anz = np.zeros(bild.shape, np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            b = np.roll(np.roll(belegt, dy, 0), dx, 1)
            v = np.roll(np.roll(bild, dy, 0), dx, 1)
            summe += np.where(b, v, 0)
            anz += b
        neu = frei & (anz > 0)
        bild = np.where(neu, summe / np.maximum(anz, 1), bild)
        belegt = belegt | neu
    return bild
