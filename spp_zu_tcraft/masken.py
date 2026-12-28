"""Painters Maskenschritte nachspielen: Füllklicks (Polygon-Füllung), Pinselstriche und Radierer.

Painter speichert eine Maske nicht als Bild, sondern als Liste der Schritte, mit denen sie gemalt wurde:
- Füllklicks mit der Stelle, die angeklickt wurde (auf dem Modell oder in der UV-Ansicht), und ob ein Dreieck,
  ein Vieleck, ein ganzes Teil oder eine UV-Insel gefüllt wurde,
- Pinselstriche mit allen Punkten, der Kamera beim Malen und der Pinselgröße.
Hier wird jede Maske aus diesen Schritten neu auf die UVs gezeichnet. Farbe und Material spielen keine Rolle.
"""
from __future__ import annotations

import os
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

from .texte import tr

SPIEGEL = np.diag([-1.0, 1.0, 1.0, 1.0])


def _gl(m):
    """OpenGL-Matrix (spaltenweise gespeichert) als 4×4."""
    return np.asarray(m, np.float64).reshape(4, 4).T


def _kreuz(a, b):
    """Kreuzprodukt wie np.cross (gleiche Rechnung, gleiche Rundung), ohne dessen Aufwand bei kleinen Feldern."""
    a0, a1, a2 = a[..., 0], a[..., 1], a[..., 2]
    b0, b1, b2 = b[..., 0], b[..., 1], b[..., 2]
    return np.stack([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0], -1)


def _treffer(o, d, A, B, C):
    """Ein Strahl gegen viele Dreiecke (Möller-Trumbore): Abstand t oder inf."""
    e1, e2 = B - A, C - A
    p = _kreuz(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-15
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - A
    u = np.einsum("ij,ij->i", s, p) * inv
    q = _kreuz(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 0)
    return np.where(hit, t, np.inf)


class _Flaechen:
    """Dreiecke (ohne UV) mit ausgerichteten Normalen: für die Treffersuche unter dem Stift."""

    def __init__(self, A, B, C, n, ecken_n, set_nr=None):
        self.A, self.B, self.C, self.n, self.ecken_n, self.set_nr = A, B, C, n, ecken_n, set_nr


def _flaechen(As, Bs, Cs, Ns, sets):
    A, B, C = np.concatenate(As), np.concatenate(Bs), np.concatenate(Cs)
    n = np.cross(B - A, C - A)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    en, k = [], 0
    for x, a_ in zip(Ns, As):
        if x is not None:
            seite = np.einsum("ij,ij->i", n[k:k + len(a_)], x.sum(1))
            n[k:k + len(a_)] *= np.where(seite < 0, -1.0, 1.0)[:, None]
            en.append(x)
        else:
            en.append(np.repeat(n[k:k + len(a_), None], 3, 1))
        k += len(a_)
    en = np.concatenate(en)
    en /= np.maximum(np.linalg.norm(en, axis=2, keepdims=True), 1e-12)
    return _Flaechen(A, B, C, n, en, np.concatenate(sets))


def _baryzentrisch(q, A, B, C):
    """Gewichte des Punkts q in einem Dreieck."""
    v0, v1, v2 = B - A, C - A, q - A
    d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
    d20, d21 = v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-30:
        return np.array([1 / 3, 1 / 3, 1 / 3])
    l1 = (d11 * d20 - d01 * d21) / den
    l2 = (d00 * d21 - d01 * d20) / den
    return np.array([1 - l1 - l2, l1, l2])


def _kopiert(mitte, nm, K):
    """Tupfer (Mitten, Normalen) durch eine Symmetrie-Matrix gespiegelt."""
    m2 = np.c_[mitte, np.ones(len(mitte))] @ K.T[:, :3]
    n2 = nm @ K[:3, :3].T
    return m2, n2 / np.maximum(np.linalg.norm(n2, axis=1), 1e-12)[:, None]


def _schnur(punkte, laenge):
    """Lazy Mouse: der Pinsel bleibt stehen, bis die Schnur der Länge `laenge` zum Stift gespannt ist, und wird dann
    hinterhergezogen."""
    punkte = np.asarray(punkte, np.float64)
    if not laenge > 0 or len(punkte) < 2:
        return punkte.copy()
    aus = np.empty_like(punkte)
    pinsel = punkte[0].copy()
    aus[0] = pinsel
    for i in range(1, len(punkte)):
        d = punkte[i] - pinsel
        lang = float(np.hypot(*d))
        if lang > laenge:
            pinsel = pinsel + d * ((lang - laenge) / lang)
        aus[i] = pinsel
    return aus


def _bary(q, a, b, c):
    """Baryzentrische Anteile von Punkten q in Dreiecken (a, b, c), auf das Dreieck begrenzt (beliebige Dimension)."""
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
    s_ = l1 + l2
    zu = s_ > 1
    l1[zu] /= s_[zu]
    l2[zu] /= s_[zu]
    return 1 - l1 - l2, l1, l2


def _bary3(p, a, b, c):
    """Wie _bary für einen Punkt p gegen viele Dreiecke im Raum (auf ihre Ebene gelegt)."""
    return _bary(np.broadcast_to(p, a.shape), a, b, c)


def _glatt(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _spitze(quellen):
    """Deckkraft der runden Pinselspitze über dem Abstand zur Mitte (0 Mitte … 1 Rand), aus Painters Spitzen-Generator
    „shape“. Ohne eigene Form: weich ab 0,2 des Radius, geteilt durch (1 − Härte) und bei 1 gekappt. Mit eigener Form
    (Wert laut dem eingebetteten Generator: 2 Scheibe, 3 Paraboloid, 5 Gauß, 6 Dorn, 15 Kegel; die Muster der
    Substance-Engine eins weiter gezählt) deren Verlauf, mit der Härte genauso angehoben. Die neuere Form „shape_v2“:
    voll bis zur Härte, dann weich zum Rand."""
    haerte, art, form = 0.0, "neu", None
    for q in quellen or []:
        p = (q or {}).get("procedural") or {}
        url = p.get("urlToSbsRes") or ""
        name = url.split("?")[0].rstrip("/").split("/")[-1]
        if name.startswith("shape"):
            art = "alt" if name == "shape" else "neu"
            for t in p.get("tweaks") or []:
                if t.get("identifier") == "hardness":
                    haerte = float(np.clip(t.get("value", 0.0), 0, 1))
                elif t.get("identifier") == "shape" and isinstance(t.get("value"), (int, float)):
                    form = int(t["value"])
            break
    anheben = max(1 - haerte, 1e-4)
    verlauf = {
        2: lambda r: (r <= 1).astype(float),
        3: lambda r: np.clip(1 - r * r, 0, 1),
        5: lambda r: np.where(r <= 1, np.maximum(np.exp(-11.1 * r * r) - np.exp(-11.1), 0), 0.0),
        6: lambda r: np.clip(1 - r, 0, 1) ** 4,
        15: lambda r: np.clip(1 - r, 0, 1),
    }
    if art == "alt" and form in verlauf:
        f = verlauf[form]
        return lambda r: np.minimum(1.0, f(np.asarray(r, np.float64)) / anheben)
    if art == "alt":
        return lambda r: np.minimum(1.0, (1 - _glatt((r - 0.2) / 0.8)) / anheben)
    return lambda r: np.where(r <= haerte, 1.0, 1 - _glatt((r - haerte) / max(1 - haerte, 1e-6)))


def _ziehen_plan(W, H, lin, versatz):
    """Was _ziehen liest, ohne das Bild: je Ecke der bilinearen Abtastung (welche Pixel, Quelle, Gewicht)."""
    y, x = np.divmod(lin, W)
    px, py = x + versatz[0], y + versatz[1]
    x0, y0 = np.floor(px).astype(np.int64), np.floor(py).astype(np.int64)
    fx, fy = (px - x0).astype(np.float32), (py - y0).astype(np.float32)
    plan = []
    for dx, dy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xx, yy = x0 + dx, y0 + dy
        gut = (xx >= 0) & (xx < W) & (yy >= 0) & (yy < H)
        plan.append((gut, yy[gut] * W + xx[gut], w[gut]))
    return plan


def _ziehen(bild, W, H, lin, al, versatz, plan=None):
    """Verwischt einen Tupfer im Bild (flach, W×H): die Pixel `lin` holen mit Deckkraft `al` den Wert, der um
    `versatz` (Pixel) verschoben liegt (bilinear, außerhalb leer)."""
    if plan is None:
        plan = _ziehen_plan(W, H, lin, versatz)
    quelle = np.zeros(len(lin), np.float32)
    for gut, q, w in plan:
        quelle[gut] += w * bild[q]
    bild[lin] = bild[lin] * (1 - al) + quelle * al


class _Pixel:
    """Auswahl, die schon aus Pixeln (Index in Atlas.idx) besteht statt aus Abtastpunkten."""

    def __init__(self, px):
        self.px = px

    def __len__(self):
        return len(self.px)


def _pixel_von_punkten(a, sel):
    """Pixel (Index in a.idx) der Abtastpunkte sel (Indizes oder Wahrheitswerte), ohne Sortieren."""
    if sel.dtype == bool:
        sel = np.flatnonzero(sel)
    if len(sel) < 200_000:
        return np.unique(a.spix[sel])
    drin = np.zeros(len(a.idx), bool)
    drin[a.spix[sel]] = True
    return np.flatnonzero(drin)


def _alle_pixel(pa, pb, pc, W, H, zeilen=None, stueck=4_000_000):
    """Je Fläche die Pixel, deren Mitte im Dreieck liegt, in Stücken: (Pixel flach, Fläche)."""
    lo = np.minimum(np.minimum(pa, pb), pc)
    hi = np.maximum(np.maximum(pa, pb), pc)
    x0 = np.clip(np.floor(lo[:, 0] - 0.5).astype(np.int64), 0, W - 1)
    x1 = np.clip(np.ceil(hi[:, 0] - 0.5).astype(np.int64), 0, W - 1)
    y_lo, y_hi = (0, H - 1) if zeilen is None else (max(zeilen[0], 0), min(zeilen[1], H) - 1)
    y0 = np.clip(np.floor(lo[:, 1] - 0.5).astype(np.int64), y_lo, None)
    y1 = np.clip(np.ceil(hi[:, 1] - 0.5).astype(np.int64), None, y_hi)
    bw, bh = x1 - x0 + 1, np.maximum(y1 - y0 + 1, 0)
    e1, e2 = pb - pa, pc - pa
    den = e1[:, 0] * e2[:, 1] - e2[:, 0] * e1[:, 1]
    anzahl = np.where(np.abs(den) > 1e-12, bw * bh, 0)
    idx = np.nonzero(anzahl)[0]
    if not len(idx):
        return
    kum = np.cumsum(anzahl[idx])
    start = 0
    for ende in list(np.searchsorted(kum, np.arange(stueck, int(kum[-1]) + stueck, stueck))) + [len(idx)]:
        ende = max(int(ende), start + 1)
        if start >= len(idx):
            break
        t = idx[start:ende]
        start = ende
        n_ = anzahl[t]
        f = np.repeat(t, n_)
        off = np.arange(int(n_.sum())) - np.repeat(np.cumsum(n_) - n_, n_)
        x = x0[f] + off % bw[f]
        y = y0[f] + off // bw[f]
        qx, qy = x + 0.5 - pa[f, 0], y + 0.5 - pa[f, 1]
        d_ = den[f]
        l1 = (qx * e2[f, 1] - e2[f, 0] * qy) / d_
        l2 = (e1[f, 0] * qy - qx * e1[f, 1]) / d_
        drin = (l1 >= -1e-6) & (l2 >= -1e-6) & (l1 + l2 <= 1 + 1e-6)
        yield (y * W + x)[drin], f[drin].astype(np.int64)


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

    def __init__(self, meshes, mat_index, raster, zeilen=None):
        """zeilen=(y0, y1): nur Abtastpunkte für diese Pixelzeilen anlegen (Streifen, wenn der Speicher knapp ist).
        Alle Flächen bleiben bekannt, nur ihre Punkte außerhalb fehlen."""
        R = raster.R
        self.R, self.nv = R, raster.nv
        self.H, self.W = raster.nv * R, raster.nu * R
        A, B, C, UA, UB, UC, wer, nrm = [], [], [], [], [], [], [], []
        fA, fB, fC, fN, fset = [], [], [], [], []
        for mi, m in enumerate(meshes):
            if m.material != mat_index:
                # andere Texture Sets: können beim Malen vor dem Stift liegen
                P = m.P.astype(np.float64)
                fA.append(P[m.F[:, 0]])
                fB.append(P[m.F[:, 1]])
                fC.append(P[m.F[:, 2]])
                fN.append(m.N[m.F].astype(np.float64) if m.N is not None and len(m.N) == len(m.P) else None)
                fset.append(np.full(len(m.F), m.material))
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
                nrm.append(m.N[m.F].astype(np.float64))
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
                seite = np.einsum("ij,ij->i", n[k:k + len(m_)], x.sum(1))
                n[k:k + len(m_)] *= np.where(seite < 0, -1.0, 1.0)[:, None]
            k += len(m_)
        self.n = n
        # geglättete Normalen an den Ecken (ohne Punkt-Normalen: die der Fläche)
        self.ecken_n = np.concatenate([x if x is not None else np.repeat(n_[:, None], 3, 1)
                                       for x, n_ in zip(nrm, np.split(n, np.cumsum([len(m_) for m_ in A])[:-1]))])
        self.ecken_n /= np.maximum(np.linalg.norm(self.ecken_n, axis=2, keepdims=True), 1e-12)
        self.fremd = _flaechen(fA, fB, fC, fN, fset) if fA else None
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
            hat = np.zeros(nf, bool)
            hat[fl] = True
            if zeilen is not None:
                drin = (px >= zeilen[0] * self.W) & (px < zeilen[1] * self.W)
                px, fl = px[drin], fl[drin]
            s_pix.append(px)
            s_f.append(fl)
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
            drin = np.ones(len(y), bool) if zeilen is None else (y >= zeilen[0]) & (y < zeilen[1])
            s_pix.append((y * self.W + x)[drin])
            s_f.append(klein[drin])
        # Eine Fläche, die in ihrer Lage nur teilweise von einer anderen überdeckt wurde, verlor dort ihre Pixel
        # (übereinanderliegende UVs, etwa mehrere Kopien eines Teils an verschiedenen Stellen): dort blieb ein
        # dreieckiges Loch. Painter malt jede Fläche auf alle ihre Pixel, darum fehlende nachtragen.
        # Nur Flächen an einer anderen Stelle im Raum (Würfel von 1/64 der Modellgröße) zählen: gefaltetes Fell
        # liegt sonst zu Dutzenden übereinander, malt aber wie eine Fläche. Höchstens 8 Punkte je Pixel.
        alle = np.concatenate([self.A, self.B, self.C])
        lo3, gr3 = alle.min(0), max(float(np.linalg.norm(alle.max(0) - alle.min(0))), 1e-9) / 64
        q = np.clip(((self.A + self.B + self.C) / 3 - lo3) // gr3, 0, 127).astype(np.int64)
        ort = (q[:, 0] << 14) | (q[:, 1] << 7) | q[:, 2]
        b_px = np.concatenate(s_pix).astype(np.int64)
        da = np.unique((b_px << 21) | ort[np.concatenate(s_f)])
        je_px = np.bincount(b_px, minlength=self.W * self.H).astype(np.int16)
        del b_px
        for px, fl in _alle_pixel(pa, pb, pc, self.W, self.H, zeilen):
            k = (px << 21) | ort[fl]
            i = np.minimum(np.searchsorted(da, k), len(da) - 1)
            neu = np.nonzero(da[i] != k)[0]
            if not len(neu):
                continue
            _, erst = np.unique(k[neu], return_index=True)
            neu = neu[erst]
            # Rang innerhalb des Pixels, damit kein Pixel über 8 kommt
            ordn = np.argsort(px[neu], kind="stable")
            neu = neu[ordn]
            pn = px[neu]
            anf = np.r_[True, pn[1:] != pn[:-1]]
            rang = np.arange(len(pn)) - np.maximum.accumulate(np.where(anf, np.arange(len(pn)), 0))
            ok = je_px[pn] + rang < 8
            neu, pn = neu[ok], pn[ok]
            if len(neu):
                np.add.at(je_px, pn, 1)
                s_pix.append(px[neu])
                s_f.append(fl[neu])
        del da, je_px
        self.sidx = np.concatenate(s_pix).astype(np.int64)    # Pixel je Abtastpunkt (flach)
        self.f = np.concatenate(s_f).astype(np.int32)          # Fläche je Abtastpunkt
        self.idx, self.spix = np.unique(self.sidx, return_inverse=True)  # Pixel mit Fläche, Abtastpunkt -> Pixel
        self.spix = self.spix.astype(np.int64)
        # Punkt und geglättete Normale je Abtastpunkt, in Stücken: auf einmal bräuchte das bei 4096 und mehr
        # ein Vielfaches des Speichers, den der fertige Atlas belegt
        n_s = len(self.f)
        self.p = np.empty((n_s, 3), np.float32)
        self.sn = np.empty((n_s, 3), np.float32)
        for i in range(0, n_s, 1 << 21):
            j = slice(i, i + (1 << 21))
            f = self.f[j]
            y, x = np.divmod(self.sidx[j], self.W)
            q = np.c_[x + 0.5, y + 0.5]
            a, b, c = pa[f], pb[f], pc[f]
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
            s_ = l1 + l2
            zu = s_ > 1
            l1[zu] /= s_[zu]
            l2[zu] /= s_[zu]
            l0 = 1 - l1 - l2
            self.p[j] = l0[:, None] * self.A[f] + l1[:, None] * self.B[f] + l2[:, None] * self.C[f]
            en = self.ecken_n[f]
            x = l0[:, None] * en[:, 0] + l1[:, None] * en[:, 1] + l2[:, None] * en[:, 2]
            self.sn[j] = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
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

    def punkt_bei_uv(self, uv, normalen=False):
        """Punkte auf dem Modell zu UV-Koordinaten (n, 2); ohne Fläche dort NaN. Mit `normalen` auch die geglätteten
        Normalen dort: (Punkte, Normalen)."""
        uv = np.asarray(uv, np.float64)
        P = np.full((len(uv), 3), np.nan)
        N = np.full((len(uv), 3), np.nan)
        x = np.clip((uv[:, 0] * self.R).astype(np.int64), 0, self.W - 1)
        y = np.clip(((self.nv - uv[:, 1]) * self.R).astype(np.int64), 0, self.H - 1)
        f = self.ids_bild[y, x].astype(np.int64) - 1
        for i in np.nonzero(f < 0)[0]:
            g = self.flaeche_bei_uv(uv[i, 0], uv[i, 1])
            f[i] = -1 if g is None else g
        ok = f >= 0
        if not ok.any():
            return (P, N) if normalen else P
        f = f[ok]
        l0, l1, l2 = _bary(uv[ok], self.UA[f], self.UB[f], self.UC[f])
        P[ok] = l0[:, None] * self.A[f] + l1[:, None] * self.B[f] + l2[:, None] * self.C[f]
        if not normalen:
            return P
        en = self.ecken_n[f]
        x = l0[:, None] * en[:, 0] + l1[:, None] * en[:, 1] + l2[:, None] * en[:, 2]
        N[ok] = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
        return P, N

    def uv_bei_punkt(self, P):
        """UV der nächsten Stelle auf dem Modell zu Punkten (n, 3) (NaN bleibt NaN). Gesucht wird unter den Flächen,
        deren Mitte in der Nähe liegt; der Punkt wird auf ihre Ebene gelegt."""
        if getattr(self, "_flaechen_gitter", None) is None:
            mitte = (self.A + self.B + self.C) / 3
            kante = np.maximum(np.linalg.norm(self.B - self.A, axis=1), np.linalg.norm(self.C - self.A, axis=1))
            zelle = max(float(np.percentile(kante, 98)), self.diag * 1e-4)
            lo = mitte.min(0) - zelle
            q = ((mitte - lo) // zelle).astype(np.int64)
            schl = (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
            ordn = np.argsort(schl, kind="stable")
            self._flaechen_gitter = (lo, zelle, schl[ordn], ordn, mitte)
        lo, zelle, schl, ordn, mitte = self._flaechen_gitter
        P = np.asarray(P, np.float64)
        out = np.full((len(P), 2), np.nan)
        for i in np.nonzero(np.isfinite(P[:, 0]))[0]:
            q = ((P[i] - lo) // zelle).astype(np.int64)
            kand = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        k = ((q[0] + dx) << 42) | ((q[1] + dy) << 21) | (q[2] + dz)
                        a_, b_ = np.searchsorted(schl, [k, k + 1])
                        if b_ > a_:
                            kand.append(ordn[a_:b_])
            if not kand:
                continue
            f = np.concatenate(kand)
            l0, l1, l2 = _bary3(P[i], self.A[f], self.B[f], self.C[f])
            nah = l0[:, None] * self.A[f] + l1[:, None] * self.B[f] + l2[:, None] * self.C[f]
            j = int(np.argmin(((nah - P[i]) ** 2).sum(1)))
            out[i] = l0[j] * self.UA[f[j]] + l1[j] * self.UB[f[j]] + l2[j] * self.UC[f[j]]
        return out

    def flaeche_im_strahl(self, o, d, n=None):
        """Die erste Fläche, deren Vorderseite der Strahl trifft (Painter zeigt Rückseiten nicht)."""
        n = self.n if n is None else n
        t = _treffer(o, d, self.A, self.B, self.C)
        t[(n @ d) >= 0] = np.inf
        k = int(np.argmin(t))
        return k if np.isfinite(t[k]) else None


# Ob ein anderes Texture Set beim Malen sichtbar war, steht nicht in der Datei; die Striche verraten es. Sichtbar
# gilt es, wenn es über alle Striche des Sets selten vor dem Stift lag (das Auge vor dem Körper: unter 0,5 %;
# ein Schwanz, der in einem anderen steckt: 10-30 %) und im einzelnen Strich nur ein kurzes Stück verdeckt.
SICHTBAR_GESAMT = 0.01
SICHTBAR_ANTEIL = 0.1

KERNE = 0  # eingestellte Zahl der Rechenkerne; 0: automatisch


def kerne_setzen(n):
    """Zahl der Kerne fürs Rechnen festlegen (0: alle bis auf zwei)."""
    global KERNE
    KERNE = max(0, int(n or 0))


def _kerne():
    """Wie viele Threads rechnen: eingestellt, sonst alle Kerne bis auf zwei, damit der Rechner bedienbar bleibt."""
    if KERNE > 0:
        return KERNE
    return max(1, (os.cpu_count() or 2) - 2)


_POOL = None
_POOL_N = 0
_SPERRE = threading.Lock()


def _geordnet(fn, dinge, vorlauf=None):
    """fn auf alle dinge anwenden, auf mehreren Kernen, Ergebnisse in der Reihenfolge der dinge. Höchstens `vorlauf`
    Ergebnisse liegen gleichzeitig bereit, damit der Speicher klein bleibt. numpy gibt bei großen Feldern die
    Python-Sperre frei, so rechnen die Threads wirklich nebeneinander."""
    global _POOL
    n = _kerne()
    if n == 1:
        for d in dinge:
            yield fn(d)
        return
    global _POOL_N
    if _POOL is None or _POOL_N != n:
        with _SPERRE:
            if _POOL is None or _POOL_N != n:
                if _POOL is not None:
                    _POOL.shutdown(wait=False)
                _POOL, _POOL_N = ThreadPoolExecutor(n), n
    vorlauf = vorlauf or 2 * n
    offen = deque()
    for d in dinge:
        offen.append(_POOL.submit(fn, d))
        if len(offen) >= vorlauf:
            yield offen.popleft().result()
    while offen:
        yield offen.popleft().result()


class Nachbau:
    """Spielt die Maskenschritte einer Ebene auf einem Atlas nach."""

    def __init__(self, atlas: Atlas, groesse_faktor=0.5):
        self.a = atlas
        self.faktor = groesse_faktor
        self.fremd_erlaubt = None  # Sets, die beim Malen sichtbar waren (None: nicht geprüft, jedes)

    def fremde_pruefen(self, items):
        """Welche anderen Texture Sets beim Malen dieses Sets sichtbar waren (siehe SICHTBAR_GESAMT), aus allen
        3D-Strichen der Masken `items`. Setzt und liefert fremd_erlaubt."""
        fl = self.a.fremd
        if fl is None:
            self.fremd_erlaubt = set()
            return self.fremd_erlaubt
        gesamt, je = 0, {}

        def striche(liste):
            for s in liste or []:
                if not s:
                    continue
                if s.get("__class") == "DataActionGroup":
                    yield from striche((s.get("subStack") or {}).get("items"))
                else:
                    for st in s.get("strokes") or []:
                        if st and st.get("points") and st.get("viewType", 1) != 0:
                            yield st
        for item in items:
            for st in striche((item.get("maskActions") or {}).get("items")):
                M = _gl(st["projectionMatrix"]) @ _gl(st["viewMatrix"])
                ndc = (np.array([p["position"][:2] for p in st["points"] if p], np.float64) * 2 - 1)[::8]
                orte, _, _ = self._unter_stift(M, ndc)
                eigen = [i for i, o in enumerate(orte) if o is not None]
                if not eigen:
                    continue
                gesamt += len(eigen)
                Mi = np.linalg.inv(M)
                for i, tr_ in zip(eigen, self._strahlen(M, ndc[eigen], fl, "fremd")):
                    if tr_ is None:
                        continue
                    f, q, _w = tr_
                    a4 = Mi @ [ndc[i][0], ndc[i][1], -1, 1]
                    o = a4[:3] / a4[3]
                    if np.linalg.norm(q - o) < np.linalg.norm(orte[i] - o) - 1e-6 * self.a.diag:
                        sn = int(fl.set_nr[f])
                        je[sn] = je.get(sn, 0) + 1
        alle = set(int(x) for x in np.unique(fl.set_nr))
        self.fremd_erlaubt = {sn for sn in alle if je.get(sn, 0) <= SICHTBAR_GESAMT * max(gesamt, 1)}
        return self.fremd_erlaubt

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

    def inhalt(self, item):
        """Was eine Malebene selbst gemalt hat (Pinsel, Radierer, Verwischen, einheitliche Füllung): Deckung (H, W) 0..1,
        je Kanal die Farbe {Kanal: Liste von Werten} (eine Farbe) oder ein Bild (H, W, k) (mehrere Farben), Hinweise.
        Ohne gemalten Inhalt (None, {}, Hinweise). Farben wie in Painter gespeichert (linear)."""
        from .spp import KANAL
        hinweise = []

        def flach(items):
            for s in items or []:
                if not s or not s.get("enabled", True):
                    continue
                if s.get("__class") == "DataActionGroup":
                    yield from flach((s.get("subStack") or {}).get("items"))
                else:
                    yield s
        schritte = list(flach((item.get("actions") or {}).get("items")))
        if not any(s.get("__class") in ("DataActionPaint", "DataActionEraser", "DataActionSmudge") for s in schritte):
            return None, {}, hinweise

        def farben_von(quellen):
            out = {}
            for q in quellen or []:
                if not q:
                    continue
                for bit, ch in KANAL.items():
                    if (q.get("channelTypes") or 0) & bit:
                        if q.get("__class") == "DataSourceUniform" and q.get("color") is not None:
                            out[ch] = tuple(float(x) for x in q["color"])
                        else:
                            out[ch] = None
            return out
        # welche Farben je Kanal vorkommen: eine Farbe braucht kein Bild
        je_kanal = {}
        for s in schritte:
            k = s.get("__class")
            f = farben_von(s.get("sourceColor") if k == "DataActionPaint" else s.get("sources") if k == "DataActionFill" else None)
            for ch, c in f.items():
                je_kanal.setdefault(ch, set()).add(c)
        for ch, cs in je_kanal.items():
            if None in cs:
                hinweise.append(tr("Malebene: Kanal %s malt mit einem Muster, als einheitliche Farbe übernommen") % ch)
        if not je_kanal:
            # malt nur in Kanälen, die nicht übernommen werden (etwa AO oder eigene Kanäle): für TextureCraft leer
            return None, {}, hinweise
        einfach = {ch: next(c for c in cs if c is not None) for ch, cs in je_kanal.items()
                   if len([c for c in cs if c is not None]) == 1}
        bunt = [ch for ch, cs in je_kanal.items() if len([c for c in cs if c is not None]) > 1]
        a = self.a
        n = len(a.idx)
        A = np.zeros(n, np.float32)
        P = {ch: np.zeros((n, 3), np.float32) for ch in bunt}  # vormultipliziert mit der Deckung
        voll = [{"__class": "DataSourceUniform", "color": [1.0, 1.0, 1.0]}]
        for s in schritte:
            k = s.get("__class")
            # Pinsel und Füllungen, die keinen übernommenen Kanal treffen, ändern hier nichts
            if k in ("DataActionPaint", "DataActionFill") and not farben_von(
                    s.get("sourceColor") if k == "DataActionPaint" else s.get("sources")):
                continue
            try:
                if k in ("DataActionPaint", "DataActionEraser"):
                    c = np.zeros(n, np.float32)
                    self._striche(dict(s, sourceColor=voll), c, False, hinweise)
                    if k == "DataActionEraser":
                        A *= 1 - c
                        for p in P.values():
                            p *= (1 - c)[:, None]
                    else:
                        A[:] = A * (1 - c) + c
                        f = farben_von(s.get("sourceColor"))
                        for ch, p in P.items():
                            if f.get(ch) is not None:
                                p[:] = p * (1 - c)[:, None] + np.asarray(f[ch][:3], np.float32) * c[:, None]
                            else:
                                p *= (1 - c)[:, None]
                elif k == "DataActionFill":
                    f = farben_von(s.get("sources"))
                    A[:] = 1.0
                    for ch, p in P.items():
                        p[:] = np.asarray(f[ch][:3], np.float32) if f.get(ch) is not None else 0.0
                elif k == "DataActionSmudge":
                    self._verwischen(s, A)
                    for p in P.values():
                        for j in range(3):
                            spalte = np.ascontiguousarray(p[:, j])
                            self._verwischen(s, spalte)
                            p[:, j] = spalte
                elif k != "DataActionAnchor":
                    hinweise.append(tr("Malebene: Schritt %s nicht übernommen") % k.replace("DataAction", ""))
            except Exception as e:
                hinweise.append(tr("Malebene: Schritt %s fehlgeschlagen: %s") % (k.replace("DataAction", ""), e))
        belegt = np.zeros(a.H * a.W, bool)
        belegt[a.idx] = True
        belegt = belegt.reshape(a.H, a.W)

        def bild(werte):
            b = np.zeros(a.H * a.W, np.float32)
            b[a.idx] = werte
            return _auffuellen(b.reshape(a.H, a.W), belegt, 4)
        farben = dict(einfach)
        for ch, p in P.items():
            v = p / np.maximum(A, 1e-6)[:, None]
            farben[ch] = np.stack([bild(v[:, j]) for j in range(3)], -1)
        return bild(A), farben, sorted(set(hinweise))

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
        # bilinear zwischen den vier nächsten Bildpixeln, wie Painter das Bild ausliest
        fx = t[:, 0] * w - 0.5
        fy = (1 - t[:, 1]) * h - 0.5  # Bildzeile 0 ist oben
        x0, y0 = np.floor(fx), np.floor(fy)
        ax, ay = (fx - x0).astype(np.float32)[:, None], (fy - y0).astype(np.float32)[:, None]
        wrap = bool(fuellung.get("uvSamplingWrap"))

        def px(xx, yy):
            xx = (xx % w) if wrap else np.clip(xx, 0, w - 1)
            yy = (yy % h) if wrap else np.clip(yy, 0, h - 1)
            return rgba[yy.astype(np.int64), xx.astype(np.int64)].astype(np.float32)

        probe = np.empty((len(t), rgba.shape[2]), np.float32)
        for i in range(0, len(t), 1 << 21):  # in Stücken, sonst vier große Zwischenbilder auf einmal
            j = slice(i, i + (1 << 21))
            xa, ya, bx, by = x0[j], y0[j], ax[j], ay[j]
            probe[j] = ((px(xa, ya) * (1 - bx) + px(xa + 1, ya) * bx) * (1 - by)
                        + (px(xa, ya + 1) * (1 - bx) + px(xa + 1, ya + 1) * bx) * by) / 255.0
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
                    self._verwischen(s, wert)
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
        vorige = None
        for h in s.get("hits") or []:
            if not h:
                continue
            farbe = float((h.get("color") or [1.0])[0])
            art = int(h.get("granularity", 3))
            g = a.gruppe(art)
            gespiegelt = [False, True] if int(h.get("duplicateCount", 0) or 0) >= 1 else [False]
            flaechen = set()
            if h["__class"] == "DataDecalHitPunctual":
                # Gezogen statt geklickt: Painter speichert nur die Mausereignisse, füllt aber alles, worüber der
                # Zeiger dazwischen gefahren ist. Ohne die Zwischenpunkte blieben Lücken zwischen den Dreiecken
                # (schwarz-weiße Dreiecksmuster an Lippen und Nase).
                for hh in self._zwischenklicks(vorige, h) if art in (0, 1) else [h]:
                    for sp in gespiegelt:
                        f = self._klick(hh, sp)
                        if f is not None:
                            flaechen.add(f)
                vorige = h
            elif h["__class"] == "DataDecalHitRect":
                for sp in gespiegelt:
                    flaechen.update(self._rechteck(h, sp))
            if not flaechen:
                continue
            gruppen = np.unique(g[list(flaechen)])
            wahl = np.isin(g, gruppen)
            wert[_pixel_von_punkten(a, wahl[a.f])] = farbe

    @staticmethod
    def _zwischenklicks(vorige, h, schritt=0.004, sprung=0.15):
        """Der Klick h und, wenn er dieselbe Fahrt wie der vorige fortsetzt (gleiche Ansicht, gleiche Farbe und Art,
        nahe beieinander), Zwischenpunkte auf der Strecke dazwischen."""
        if (vorige is None or vorige.get("viewType", 1) != h.get("viewType", 1)
                or vorige.get("projViewInvMatrix") != h.get("projViewInvMatrix")
                or vorige.get("color") != h.get("color") or vorige.get("granularity") != h.get("granularity")):
            return [h]
        p0 = np.array(vorige["position"][:2], np.float64)
        p1 = np.array(h["position"][:2], np.float64)
        weit = float(np.linalg.norm(p1 - p0))
        if not np.isfinite(weit) or weit > sprung or weit <= schritt:
            return [h]
        n = min(int(np.ceil(weit / schritt)), 64)
        aus = []
        for t in np.linspace(0, 1, n + 1)[1:]:
            hh = dict(h)
            hh["position"] = list(p0 + (p1 - p0) * t)
            aus.append(hh)
        return aus

    def _klick(self, h, spiegel):
        a = self.a
        x, y = (float(v) for v in h["position"][:2])
        if h.get("viewType", 1) == 0:
            f = a.flaeche_bei_uv(x, y)
            if not spiegel or f is None:
                return f
            # in der UV-Ansicht geklickt: Painter spiegelt am Modell, nicht in der Textur
            K = _gl(h["duplicateMatrix"]) if h.get("duplicateMatrix") else np.diag([-1.0, 1, 1, 1])
            P = a.punkt_bei_uv(np.array([[x, y]]))
            if not np.isfinite(P).all():
                return None
            uv = a.uv_bei_punkt((np.c_[P, np.ones(1)] @ K.T)[:, :3])
            if not np.isfinite(uv).all():
                return None
            return a.flaeche_bei_uv(float(uv[0, 0]), float(uv[0, 1]))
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
        if np.all(hi - lo < 0.004):
            # aufgezogen, aber kaum bewegt: Painter füllt dann wie bei einem Klick die Fläche unter dem Zeiger
            f = self._klick(dict(h, position=list((lo + hi) / 2)), spiegel)
            return set() if f is None else {f}
        mitte = (a.A + a.B + a.C) / 3
        if spiegel:
            mitte = mitte * [-1, 1, 1]
        if h.get("viewType", 1) == 0:
            uv = (a.UA + a.UB + a.UC) / 3
            drin = np.nonzero(np.all((uv >= lo) & (uv <= hi), 1))[0]
            if not spiegel or not len(drin):
                return set(drin.tolist())
            # Painter spiegelt am Modell: die Flächen im Rechteck dort spiegeln und die nächste Fläche nehmen
            K = _gl(h["duplicateMatrix"]) if h.get("duplicateMatrix") else np.diag([-1.0, 1, 1, 1])
            m = ((a.A + a.B + a.C) / 3)[drin]
            uv2 = a.uv_bei_punkt((np.c_[m, np.ones(len(m))] @ K.T)[:, :3])
            return {f for f in (a.flaeche_bei_uv(float(u), float(v)) for u, v in uv2 if np.isfinite(u)) if f is not None}
        # Bildschirm-Rechteck: alle Flächen darin, auch verdeckte und abgewandte (Painter wählt sie durch das Modell
        # hindurch; nur die sichtbaren zu nehmen ließ an Fell und Falten dreieckige Löcher)
        M = np.linalg.inv(_gl(h["projViewInvMatrix"]))
        z = self._sicht(M, lo * 2 - 1, hi * 2 - 1, 0.0, spiegel)
        if z is None:
            return set()
        ndc = z["ndc"]
        drin = z["vor_kamera"] & np.all((ndc >= lo * 2 - 1) & (ndc <= hi * 2 - 1), 1)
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
        culling = float(b.get("cullingAngle", 0.5)) if b.get("cullingEnabled", True) else None
        # weiche Pinselspitze: Painter blendet zum Rand hin aus; ein harter Pinsel behält nur die Kantenglättung
        # (ohne Spitzen-Generator in der Datei: hart wie bisher)
        quellen_t = s.get("sourceTransparent") or []
        spitze = _spitze(quellen_t) if any("shape" in str(((q or {}).get("procedural") or {}).get("urlToSbsRes") or "")
                                           for q in quellen_t) else None
        if spitze is not None and float(spitze(np.array([0.97]))[0]) > 0.99:
            spitze = None
        # Tupferabstand wie in Painter (Anteil des Durchmessers): bei weicher Spitze summiert sich die Deckung
        # der dicht liegenden Tupfer, die Mitte eines Strichs wird voll
        abstand_t = max(float(((b.get("stampsEmitter") or {}).get("spacing", 0.2)) or 0.2), 0.02) * 2
        def strich(st):
            # hängt nur vom Strich ab, nicht von der Maske: darf vorausgerechnet werden
            pkt = np.array([p["position"][:2] for p in st["points"] if p], np.float64)
            anzahl = int(st.get("duplicateCount", 0) or 0)
            # Symmetrie: die gespeicherte Matrix einmal, zweimal, … angewandt
            kopien = []
            if anzahl >= 1:
                K = _gl(st["duplicateMatrix"]) if st.get("duplicateMatrix") else np.diag([-1.0, 1, 1, 1])
                P = np.eye(4)
                for _ in range(min(anzahl, 64)):
                    P = K @ P
                    kopien.append(P.copy())
            if st.get("viewType", 1) == 0:
                # in der UV-Ansicht gemalt: Painter spiegelt am Modell, nicht in der Textur
                return [self._strich_2d(st, pkt, groesse, raum, K) for K in [None] + kopien]
            return [self._strich_3d(st, pkt, groesse, raum, kopien, culling, spitze, abstand_t)]
        if any(st and st.get("points") and st.get("viewType", 1) != 0 for st in s.get("strokes") or []):
            self._gitter_fuer(self._radius_welt(groesse, raum), weich=True)
        alle = [st for st in s.get("strokes") or [] if st and st.get("points")]
        for teile in _geordnet(strich, alle, vorlauf=_kerne() + 2):
            for sel in teile:
                if sel is None:
                    continue
                if isinstance(sel, tuple):  # (Abtastpunkte, Deckung 0..1 am geglätteten Rand)
                    sel, dk = sel
                else:
                    dk = None
                if not len(sel):
                    continue
                if isinstance(sel, _Pixel):
                    sel = sel.px
                    d_ = deck
                elif dk is None:
                    sel = _pixel_von_punkten(a, sel)  # Abtastpunkte -> Pixel
                    d_ = deck
                else:
                    # je Pixel die größte Deckung seiner Abtastpunkte
                    je_px = np.zeros(len(a.idx), np.float32)
                    np.maximum.at(je_px, a.spix[sel], dk.astype(np.float32))
                    sel = np.nonzero(je_px > 0)[0]
                    d_ = deck * je_px[sel]
                if radierer:
                    wert[sel] *= (1 - d_)
                else:
                    wert[sel] = wert[sel] * (1 - d_) + farbe * d_

    def _radius_welt(self, groesse, raum):
        # Painter speichert das Modell auf etwa Radius 1 gebracht; die Pinselgröße ist dort ein Durchmesser
        return groesse * self.faktor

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
        return {"pix": pix, "ndc": ndc, "sichtbar": sichtbar, "vor_kamera": gut, "puffer": puffer, "lo": lo, "ps": ps, "gw": gw,
                "senk": senk, "sv": sv, "svzeile": ix[sv, 1]}

    def _strich_3d(self, st, pkt, groesse, raum, kopien, culling, spitze=None, abstand_t=0.4):
        """Strich in der 3D-Ansicht, wie Painter ihn legt: Tupfer auf der Stelle des Modells unter dem Stift, jeder
        färbt alles in seiner Reichweite entlang der Oberfläche. Was die Kamera sieht, spielt keine Rolle."""
        rw = self._radius_welt(groesse, raum)
        if not rw > 0:
            return None
        # ein Tupfer je halbem Radius reicht für die Form
        mitte, nm, _ = self._tupfer_folge(st, pkt, rw * 0.5, daneben=True, radius=rw)
        if not len(mitte):
            return None
        alle_m, alle_n = [mitte], [nm]
        # Symmetrie spiegelt alle Tupfer, auch die neben dem Modell: nur die Treffer zu spiegeln wurde an
        # Sockenkanten in beiden Testprojekten unterm Strich schlechter
        for K in kopien:
            m2, n2 = _kopiert(mitte, nm, K)
            alle_m.append(m2)
            alle_n.append(n2)
        # jeder Tupfer steht für so viele von Painters dichter liegenden (gleicher Speicher, fast gleiche Deckung)
        return self._tupfer(np.concatenate(alle_m), np.concatenate(alle_n), rw, culling, weich=True, spitze=spitze,
                            je_kopie=len(mitte), dichte=0.5 / max(abstand_t, 0.02) if len(mitte) > 1 else 1.0)

    def _tupfer_folge(self, st, pkt, schritt, daneben=False, radius=0.0):
        """Die Tupfer eines 3D-Strichs in ihrer Reihenfolge, `schritt` weit auseinander: Orte, Normalen, UV.
        Mit `daneben` auch dort, wo der Stift neben dem Modell war (siehe _neben_modell)."""
        P = _gl(st["projectionMatrix"])
        M = P @ _gl(st["viewMatrix"])
        ndc = pkt * 2 - 1
        # Lazy Mouse: der Pinsel hängt an einer Schnur hinter dem Stift (Länge als Anteil der Bildhöhe)
        seiten = abs(P[1, 1] / P[0, 0]) if abs(P[0, 0]) > 1e-12 else 1.0
        flach = _schnur(ndc * [0.5 * seiten, 0.5], float(st.get("lazyDistance", 0) or 0))
        ndc = flach / [0.5 * seiten, 0.5]
        orte, normalen, uvs = self._unter_stift(M, ndc)
        echt = [o is not None for o in orte]
        self._fremd_davor(M, ndc, orte, normalen, uvs, echt, radius)
        if daneben:
            self._neben_modell(M, ndc, orte, normalen, uvs)
        # zwischen weit auseinanderliegenden Treffern nachfassen, damit die Tupfer lückenlos liegen
        folge = []
        for i in range(len(ndc)):
            folge.append((orte[i], normalen[i], uvs[i]))
            if i + 1 < len(ndc) and orte[i] is not None and orte[i + 1] is not None:
                n = int(np.ceil(np.linalg.norm(orte[i + 1] - orte[i]) / schritt))
                if n > 1:
                    t = np.linspace(0, 1, min(n, 256) + 1)[1:-1, None]
                    if echt[i] and echt[i + 1]:
                        folge += list(zip(*self._unter_stift(M, ndc[i] * (1 - t) + ndc[i + 1] * t)))
                    else:
                        # neben dem Modell: gerade im Raum weiter (UV leer: liegt nicht auf diesem Set)
                        for tt in t[:, 0]:
                            folge.append((orte[i] * (1 - tt) + orte[i + 1] * tt, normalen[i], np.array([np.nan, np.nan])))
        folge = [f for f in folge if f[0] is not None]
        if not folge:
            return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2))
        # eng liegende ausdünnen, das Strichende nicht abschneiden
        behalten, letzt = [], None
        for i, (o, _, _) in enumerate(folge):
            if letzt is None or np.linalg.norm(o - letzt) >= schritt:
                behalten.append(i)
                letzt = o
        if behalten[-1] != len(folge) - 1:
            behalten.append(len(folge) - 1)
        behalten = behalten[:50_000]
        return (np.array([folge[i][0] for i in behalten]), np.array([folge[i][1] for i in behalten]),
                np.array([folge[i][2] for i in behalten]))

    def _neben_modell(self, M, ndc, orte, normalen, uvs):
        """Stiftpunkte neben dem Modell (orte[i] None) ergänzen. Painter malt mit einem großen Pinsel auch dann, wenn
        die Mitte am Rand vorbei geht: der Tupfer hängt dann in der Luft, so tief und so ausgerichtet wie der letzte
        Treffer, und färbt, was in seiner Reichweite liegt. Painter malt live und kennt nur, was schon war: vor dem ersten Treffer
        eines Strichs gibt es keine Tiefe, dort bleibt es leer."""
        treffer = [i for i, o in enumerate(orte) if o is not None]
        if not treffer or len(treffer) == len(orte):
            return
        Mi = np.linalg.inv(M)

        def strahl(x, y):
            a4, b4 = Mi @ [x, y, -1, 1], Mi @ [x, y, 1, 1]
            o, e = a4[:3] / a4[3], b4[:3] / b4[3]
            d = e - o
            return o, d / max(np.linalg.norm(d), 1e-30)

        # Tiefe als Strecke entlang des Strahls (gilt auch für orthografische Kameras)
        tiefe = []
        for i in treffer:
            o, d = strahl(*ndc[i])
            tiefe.append(float((orte[i] - o) @ d))
        treffer_nr = {i: k for k, i in enumerate(treffer)}
        letzte = None
        for i, ort in enumerate(orte):
            if ort is not None:
                letzte = tiefe[treffer_nr[i]]
                letzte_n = normalen[i]
            elif letzte is not None:
                o, d = strahl(*ndc[i])
                orte[i] = o + letzte * d
                normalen[i] = letzte_n  # ausgerichtet wie beim letzten Treffer (gemessen besser als zur Kamera)
                uvs[i] = np.array([np.nan, np.nan])

    def _unter_stift(self, M, ndc):
        """Die Stellen des Modells unter Bildschirmpunkten (vorderste Vorderseite): Orte, Normalen und UV,
        None daneben."""
        a = self.a
        orte, normalen, uvs = [], [], []
        for tr_ in self._strahlen(M, ndc, a, "eigen"):
            if tr_ is None:
                orte.append(None)
                normalen.append(None)
                uvs.append(None)
                continue
            f, q, w = tr_
            nq = w @ a.ecken_n[f]
            orte.append(q)
            normalen.append(nq / max(np.linalg.norm(nq), 1e-12))
            uvs.append(w @ np.stack([a.UA[f], a.UB[f], a.UC[f]]))
        return orte, normalen, uvs

    def _strahlen(self, M, ndc, fl, art):
        """Je Bildschirmpunkt die vorderste Vorderseite unter den Flächen `fl`: (Fläche, Ort, Gewichte) oder None."""
        lager = self.__dict__.setdefault("_stift_lager", {})
        pk = (np.round(M, 7).tobytes(), art)
        cache = lager.get(pk)
        if cache is None:
            e4 = np.concatenate([np.stack([fl.A, fl.B, fl.C], 1), np.ones((len(fl.A), 3, 1))], -1) @ M.T
            w = e4[..., 3]
            k = np.nonzero((w > 1e-9).all(1))[0]
            endc = e4[k, :, :2] / w[k, :, None]
            lo, hi = endc.min(1), endc.max(1)
            cache = (pk, k, lo, hi, np.linalg.inv(M))
            with _SPERRE:
                # mehrere Ansichten merken: parallel laufende Striche haben verschiedene Kameras
                while len(lager) >= 32:
                    lager.pop(next(iter(lager)))
                lager[pk] = cache
        _, k, lo, hi, Mi = cache
        aus = []
        if len(ndc):
            # einmal je Strich: nur Dreiecke, die den Bereich des ganzen Strichs berühren (Reihenfolge bleibt)
            n0, n1 = np.min(ndc, 0), np.max(ndc, 0)
            im = (lo[:, 0] <= n1[0]) & (hi[:, 0] >= n0[0]) & (lo[:, 1] <= n1[1]) & (hi[:, 1] >= n0[1])
            k, lo, hi = k[im], lo[im], hi[im]
        for x, y in ndc:
            kk = k[(lo[:, 0] <= x) & (hi[:, 0] >= x) & (lo[:, 1] <= y) & (hi[:, 1] >= y)]
            j = None
            if len(kk):
                a4, b4 = Mi @ [x, y, -1, 1], Mi @ [x, y, 1, 1]
                o, e = a4[:3] / a4[3], b4[:3] / b4[3]
                d = (e - o) / max(np.linalg.norm(e - o), 1e-30)
                t = _treffer(o, d, fl.A[kk], fl.B[kk], fl.C[kk])
                t[(fl.n[kk] @ d) >= 0] = np.inf
                j = int(np.argmin(t))
                if not np.isfinite(t[j]):
                    j = None
            if j is None:
                aus.append(None)
            else:
                f = kk[j]
                q = o + t[j] * d
                aus.append((f, q, _baryzentrisch(q, fl.A[f], fl.B[f], fl.C[f])))
        return aus

    def _fremd_davor(self, M, ndc, orte, normalen, uvs, echt, radius=0.0):
        """Andere Texture Sets, die beim Malen sichtbar vor dem Stift lagen: dort landet Painters Tupfer auf ihnen,
        nicht auf diesem Set dahinter. Die Datei sagt nicht, welche Sets beim Malen ausgeblendet waren. Der Strich
        verrät es: ein Set, das nur ein kurzes Stück des Strichs verdeckt, war zu sehen (der Stift ist darüber
        gefahren); eines, das einen guten Teil verdeckt, war ausgeblendet (sonst hätte hier niemand gemalt).
        Solche Punkte bekommen Ort und Normale der fremden Fläche und gelten nicht als Treffer auf diesem Set.
        Nur was mehr als vier Pinselradien davor liegt, zählt: austauschbare Teile, die einander umhüllen (ein
        Schwanz im anderen), liegen 1-3 Radien auseinander und waren beim Malen ausgeblendet; das Auge vor dem
        Körper liegt Hunderte Radien davor."""
        fl = self.a.fremd
        if fl is None or not len(ndc):
            return
        eigen = [i for i, o in enumerate(orte) if o is not None]
        if not eigen:
            return
        Mi = np.linalg.inv(M)
        vorne = {}
        for i, tr_ in zip(eigen, self._strahlen(M, ndc[eigen], fl, "fremd")):
            if tr_ is None:
                continue
            f, q, w = tr_
            a4 = Mi @ [ndc[i][0], ndc[i][1], -1, 1]
            o = a4[:3] / a4[3]
            if np.linalg.norm(q - o) < np.linalg.norm(orte[i] - o) - max(4 * radius, 1e-6 * self.a.diag):
                vorne[i] = (int(fl.set_nr[f]), f, q, w)
        if not vorne:
            return
        je_set = {}
        for i, (sn, *_r) in vorne.items():
            je_set[sn] = je_set.get(sn, 0) + 1
        sichtbar = {sn for sn, z in je_set.items() if z <= SICHTBAR_ANTEIL * len(eigen)
                    and (self.fremd_erlaubt is None or sn in self.fremd_erlaubt)}
        for i, (sn, f, q, w) in vorne.items():
            if sn in sichtbar:
                nq = w @ fl.ecken_n[f]
                orte[i] = q
                normalen[i] = nq / max(np.linalg.norm(nq), 1e-12)
                uvs[i] = np.array([np.nan, np.nan])
                echt[i] = False

    def _gitter(self, zelle):
        """Abtastpunkte nach Würfeln der Kantenlänge `zelle` sortiert (für die Suche in der Nähe eines Tupfers)."""
        with _SPERRE:
            return self._gitter_bauen(zelle)

    def _gitter_bauen(self, zelle):
        lager = self.__dict__.setdefault("_gitter_lager", {})
        if zelle in lager:
            return lager[zelle]
        if len(lager) >= 8:
            lager.pop(next(iter(lager)))
        p = self.a.p
        # Ursprung am ganzen Modell, nicht an den Punkten: so liegt das Gitter in jedem Streifen gleich
        lo = (np.minimum(np.minimum(self.a.A.min(0), self.a.B.min(0)), self.a.C.min(0)) - zelle).astype(np.float64)
        ij = np.floor((p - lo.astype(np.float32)) / np.float32(zelle)).astype(np.int64) + 1
        dim = ij.max(0) + 2
        schl = (ij[:, 0] * dim[1] + ij[:, 1]) * dim[2] + ij[:, 2]
        del ij
        ordnung = np.argsort(schl, kind="stable")
        if len(ordnung) < 2**31:
            ordnung = ordnung.astype(np.int32)  # halb so viel Speicher, so passen mehr Pinselgrößen ins Lager
        g = lager[zelle] = (zelle, lo, dim, schl[ordnung], ordnung)
        return g

    def _weicher_rand(self):
        """Ein halbes (großes) Pixel: so weit reicht der geglättete Rand über den Tupfer hinaus. Einmal gerechnet,
        das Perzentil sortiert sonst bei jedem Strich alle Pixel."""
        w = self.__dict__.get("_rand_weich")
        if w is None:
            w = self._rand_weich = 0.5 * float(np.percentile(self.a.pixelgroesse, 99))
        return w

    def _gitter_fuer(self, r, weich=False):
        """Das Suchgitter für Tupfer mit Radius r vorab anlegen (bevor mehrere Threads es brauchen)."""
        rand = self._weicher_rand() if weich else 0.0
        self._gitter(float(2.0 ** np.ceil(np.log2((r + rand) * 1.42))))

    def _tupfer(self, mitte, nm, r, culling, weich=False, spitze=None, je_kopie=None, dichte=1.0):
        """Abtastpunkte, die runde Tupfer (Mitten, Normalen, Radius r) erreichen (siehe _reichweite). Mit `weich`
        (Punkte, Deckung): am Rand über ein Pixel geglättet, wie Painter seine Tupfer zeichnet, statt treppig."""
        if not weich:
            treffer = [pt for _, pt, _ in self._reichweite(mitte, nm, r, culling)]
            return np.unique(np.concatenate(treffer)) if treffer else None
        # Treffer laufend zusammenfassen statt alle zu sammeln: ein großer Pinsel mit vielen Tupfern trifft bei 4K
        # sonst Hunderte Millionen Mal dieselben Punkte (so liefen über 60 GB Speicher voll)
        stapel, menge = [], 0
        schl_alt = wert_alt = None

        def verdichten():
            nonlocal schl_alt, wert_alt, stapel, menge
            sch = np.concatenate([x[0] for x in stapel] + ([schl_alt] if schl_alt is not None else []))
            wt = np.concatenate([x[1] for x in stapel] + ([wert_alt] if wert_alt is not None else []))
            stapel, menge = [], 0
            if spitze is not None:
                u, wo = np.unique(sch, return_inverse=True)
                summe = np.zeros(len(u))
                np.add.at(summe, wo, wt)
            else:
                ordnung = np.lexsort((-wt, sch))
                sch, wt = sch[ordnung], wt[ordnung]
                erst = np.r_[True, sch[1:] != sch[:-1]]
                u, summe = sch[erst], wt[erst]
            schl_alt, wert_alt = u, summe

        for welcher, pt, weit in self._reichweite(mitte, nm, r, culling, weich=True):
            if not len(pt):
                continue
            px = self.a.pixelgroesse[self.a.f[pt]]
            dk = np.clip((1 - weit) * r / np.maximum(px, 1e-12) + 0.5, 0, 1)
            if spitze is not None:
                dk = dk * spitze(np.minimum(weit, 1.0))
                # weiche Spitze: Deckung der Tupfer eines Strichs aufaddiert (1 - Produkt der Reste), wie Painter mit
                # Fluss; Symmetrie-Kopien zählen einzeln (auf der Spiegelachse sonst doppelt)
                k = (welcher // max(je_kopie or len(mitte), 1)).astype(np.int64)
                stapel.append((pt.astype(np.int64) * 65 + np.minimum(k, 64),
                               np.log(np.maximum(1 - dk, 1e-6)) * max(dichte, 1.0)))
            else:
                stapel.append((pt.astype(np.int64), dk))
            menge += len(pt)
            if menge > 8_000_000:
                verdichten()
        if stapel:
            verdichten()
        if schl_alt is None or not len(schl_alt):
            return None
        if spitze is not None:
            pt, dk = schl_alt // 65, 1 - np.exp(wert_alt)
        else:
            return schl_alt, wert_alt
        # je Abtastpunkt die größte Deckung
        ordnung = np.lexsort((-dk, pt))
        pt, dk = pt[ordnung], dk[ordnung]
        erst = np.r_[True, pt[1:] != pt[:-1]]
        return pt[erst], dk[erst]

    def _reichweite(self, mitte, nm, r, culling, weich=False):
        """Liefert stückweise (Tupfer, Abtastpunkt, Abstand/r) für alles, was runde Tupfer erreichen. Der Abstand zählt
        entlang der Oberfläche; eine Fläche neben der Oberfläche des Tupfers (ein Blatt hinter einem anderen) wird mit
        jedem Stück Abstand schwerer erreicht. Mit Culling (Anteil einer halben Drehung) nur Flächen, deren Normale
        weniger als diesen Winkel von der des Tupfers abweicht."""
        a = self.a
        # Würfel auf Zweierpotenzen gerundet: wenige Gitter für alle Pinselgrößen
        # weich: ein halbes Pixel über den Rand hinaus (für die Glättung)
        rand = self._weicher_rand() if weich else 0.0
        zelle = float(2.0 ** np.ceil(np.log2((r + rand) * 1.42)))
        _, lo, dim, schl, ordnung = self._gitter(zelle)
        grenze = None if culling is None else np.cos(np.clip(culling, 0, 1) * np.pi)
        ij = np.floor((mitte - lo) / zelle).astype(np.int64) + 1
        nachbarn = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)])
        # erst zählen, wie viele Punkte jeder Tupfer prüfen muss, dann in Häppchen begrenzter Größe rechnen
        q = np.clip((ij[:, None, :] + nachbarn[None]).reshape(-1, 3), 0, dim - 1)
        k_alle = (q[:, 0] * dim[1] + q[:, 1]) * dim[2] + q[:, 2]
        von_alle, bis_alle = np.searchsorted(schl, k_alle), np.searchsorted(schl, k_alle, "right")
        je_tupfer = (bis_alle - von_alle).reshape(-1, 27).sum(1)
        grenzen, summe, anf = [], 0, 0
        for i, z in enumerate(je_tupfer):
            if summe and summe + z > 2_000_000:
                grenzen.append((anf, i))
                anf, summe = i, 0
            summe += z
        grenzen.append((anf, len(je_tupfer)))
        for t0, t1 in grenzen:
            von, bis = von_alle[t0 * 27:t1 * 27], bis_alle[t0 * 27:t1 * 27]
            anz = bis - von
            if not anz.sum():
                continue
            welcher = np.repeat(np.arange(len(von)) // 27 + t0, anz)
            off = np.arange(int(anz.sum())) - np.repeat(np.cumsum(anz) - anz, anz)
            pt = ordnung[np.repeat(von, anz) + off]
            d = a.p[pt] - mitte[welcher].astype(np.float32)
            # mit Culling liegt alles Erreichbare höchstens √5·r weit weg; ohne reicht es nur über rückwärtige
            # Blätter weiter, und die erfasste das Gitter (±1 Zelle) ohnehin nur zufällig je nach Lage der Mitte
            nah = np.einsum("ij,ij->i", d, d) <= np.float32(5 * (r + rand) ** 2)
            pt, d, welcher = pt[nah], d[nah], welcher[nah]
            d = d.astype(np.float64)
            n = nm[welcher]
            entlang = np.einsum("ij,ij->i", d, n)
            quer = d - n * entlang[:, None]
            flach = np.sqrt(np.einsum("ij,ij->i", quer, quer))
            dreh = np.einsum("ij,ij->i", n, a.sn[pt])
            halb = np.sqrt(np.clip(0.5 * (1 + dreh), 0, 1))
            kurve = np.where(halb > 1e-3, flach * np.sqrt(np.maximum(1 - halb * halb, 0)) / np.maximum(halb, 1e-3), 0)
            neben = np.minimum(np.maximum(np.abs(entlang) - kurve, 0) / r, 1)
            weit = flach / np.maximum(halb, 0.05) / r * (1 - np.minimum(neben, 0.999999) ** 2) ** -0.85
            if weich:
                ok = (neben < 1) & (weit <= 1 + 0.5 * a.pixelgroesse[a.f[pt]] / r)
            else:
                ok = (neben < 1) & (weit <= 1)
            if grenze is not None:
                ok &= dreh >= grenze
            yield welcher[ok], pt[ok], weit[ok]

    # ------------------------------------------------ Verwischen

    def _verwischen(self, s, wert):
        """Painters Verwischen auf der Maske: Tupfer für Tupfer, in der Reihenfolge des Strichs, zieht jeder Tupfer das
        herüber, was unter dem vorigen lag (im Texturraum um den Versatz der beiden Mitten verschoben), mit der
        Deckkraft seiner Spitze. Springt der Stift (weiter als 4 Radien) oder liegt der vorige Tupfer jenseits
        einer Naht (weiter als 16 Radien in der Textur), bewegt der Tupfer nichts."""
        a = self.a
        b = s.get("brush") or {}
        e = b.get("stampsEmitter") or {}
        deck = float(s.get("opacity", 1.0)) * float(b.get("flow", 1.0))
        rw = self._radius_welt(float(b.get("brushSize", 0.01)), b.get("brushSizeSpace", 1))
        if not (deck > 0 and rw > 0):
            return
        abstand = max(float(e.get("spacing", 0.2) or 0.2), 0.01) * 2 * rw
        spitze = _spitze(s.get("sourceTransparent"))
        culling = float(b.get("cullingAngle", 0.5)) if b.get("cullingEnabled", True) else None
        bild = np.zeros(a.H * a.W, np.float32)
        bild[a.idx] = wert
        auf = np.zeros(a.H * a.W, bool)
        auf[a.idx] = True
        welt_je_px = float(np.median(a.pixelgroesse))
        for st in s.get("strokes") or []:
            if not st or not st.get("points"):
                continue
            pkt = np.array([p["position"][:2] for p in st["points"] if p], np.float64)
            anzahl = int(st.get("duplicateCount", 0) or 0)
            if st.get("viewType", 1) == 0:
                for sp in ([False, True] if anzahl >= 1 else [False]):
                    self._verwischen_uv(bild, auf, pkt, sp, rw, abstand, spitze, deck, float(st.get("lazyDistance", 0) or 0))
                continue
            mitte, nm, _ = self._tupfer_folge(st, pkt, abstand, radius=rw)
            if not len(mitte):
                continue
            folgen = [(mitte, nm)]
            if anzahl >= 1:
                K = _gl(st["duplicateMatrix"]) if st.get("duplicateMatrix") else np.diag([-1.0, 1, 1, 1])
                folgen.append(_kopiert(mitte, nm, K))
            for m_, n_ in folgen:
                def tupfer(i, m_=m_, n_=n_):
                    # hängt nur von der Lage des Tupfers ab, nicht vom Bild: darf vorausgerechnet werden
                    teile = list(self._reichweite(m_[i:i + 1], n_[i:i + 1], rw, culling))
                    if not teile:
                        return None
                    pt = np.concatenate([t[1] for t in teile])
                    if not len(pt):
                        return None  # erreicht nichts (beim Rechnen in Streifen: alles liegt in einem anderen)
                    weit = np.concatenate([t[2] for t in teile])
                    # Mitte im Texturraum: das Pixel des nächsten Abtastpunkts
                    k = int(np.argmin(np.linalg.norm(a.p[pt] - m_[i].astype(np.float32), axis=1)))
                    y0, x0 = divmod(int(a.sidx[pt[k]]), a.W)
                    px, wo = np.unique(a.sidx[pt], return_inverse=True)
                    al = np.zeros(len(px), np.float32)
                    np.maximum.at(al, wo, spitze(weit).astype(np.float32))
                    return np.array([x0 + 0.5, y0 + 0.5]), px, al
                if len(m_):
                    self._gitter_fuer(rw)
                def paare(m_=m_):
                    # je Tupfer, der etwas zieht: Pixel, Deckkraft, Versatz zum vorigen
                    vorher = None
                    for i, erg in enumerate(_geordnet(tupfer, range(len(m_)))):
                        if erg is None:
                            vorher = None
                            continue
                        mitte_px, px, al = erg
                        jetzt = (mitte_px, m_[i])
                        if vorher is not None:
                            versatz = vorher[0] - jetzt[0]
                            if (np.linalg.norm(vorher[1] - jetzt[1]) <= 4 * rw
                                    and np.linalg.norm(versatz) * welt_je_px <= 16 * rw):
                                yield px, al, versatz
                        vorher = jetzt

                def planen(z):
                    px, al, versatz = z
                    return px, al * deck, versatz, _ziehen_plan(a.W, a.H, px, versatz)
                # nur das Anwenden braucht das Bild und läuft der Reihe nach
                for px, al, versatz, plan in _geordnet(planen, paare()):
                    _ziehen(bild, a.W, a.H, px, al, versatz, plan)
        wert[:] = bild[a.idx]

    def _verwischen_uv(self, bild, auf, pkt, spiegel, rw, abstand, spitze, deck, lazy):
        """Verwischen mit einem Strich in der UV-Ansicht (Punkte in UV, Tupfer im Texturraum)."""
        a = self.a
        uvp = _schnur(pkt, lazy)
        if spiegel:
            uvp[:, 0] = np.floor(uvp[:, 0]) + 1 - (uvp[:, 0] - np.floor(uvp[:, 0]))
        f = None
        for u, v in uvp[:: max(1, len(uvp) // 8)]:
            f = a.flaeche_bei_uv(u, v)
            if f is not None:
                break
        if f is None:
            return
        welt_je_px = max(float(a.pixelgroesse[f]), 1e-12)
        rp = max(rw / welt_je_px, 0.5)
        schritt = max(abstand / welt_je_px, 0.25)
        px = np.c_[uvp[:, 0] * a.R, (a.nv - uvp[:, 1]) * a.R]
        # Tupfer entlang des Pfads, `schritt` Pixel auseinander
        mitten = [px[0]]
        rest = 0.0
        for i in range(len(px) - 1):
            seg = px[i + 1] - px[i]
            lang = float(np.linalg.norm(seg))
            t = schritt - rest
            while t <= lang:
                mitten.append(px[i] + seg * (t / lang))
                t += schritt
            rest = lang - (t - schritt)
            if len(mitten) > 50_000:
                break
        ri = int(np.ceil(rp))
        oy, ox = np.mgrid[-ri:ri + 1, -ri:ri + 1]
        for i in range(1, len(mitten)):
            c = mitten[i]
            cx, cy = int(np.floor(c[0])), int(np.floor(c[1]))
            x, y = (cx + ox).ravel(), (cy + oy).ravel()
            gut = (x >= 0) & (x < a.W) & (y >= 0) & (y < a.H)
            x, y = x[gut], y[gut]
            weit = np.hypot(x + 0.5 - c[0], y + 0.5 - c[1]) / rp
            lin = y * a.W + x
            gut = (weit <= 1) & auf[lin]
            if gut.any():
                _ziehen(bild, a.W, a.H, lin[gut], spitze(weit[gut]).astype(np.float32) * deck, mitten[i - 1] - c)

    def _strich_2d(self, st, pkt, groesse, raum, kopie=None):
        """Strich in der UV-Ansicht: die Punkte sind UV-Koordinaten (über alle Kacheln). `kopie`: Symmetrie-Matrix;
        die Punkte werden aufs Modell gelegt, dort gespiegelt und wieder in UV zurückgerechnet (die Gegenseite
        liegt in der Textur meist ganz woanders als gegenüber der Mitte)."""
        a = self.a
        uvp = _schnur(pkt, float(st.get("lazyDistance", 0) or 0))
        if kopie is not None:
            P = a.punkt_bei_uv(uvp)
            ok = np.isfinite(P[:, 0])
            P[ok] = (np.c_[P[ok], np.ones(int(ok.sum()))] @ kopie.T)[:, :3]
            uvp = a.uv_bei_punkt(P)
        gueltig = np.isfinite(uvp[:, 0])
        if not gueltig.any():
            return None
        if raum == 1:
            # Größe auf dem Modell: über die Pixelgröße der Fläche unter dem Strich in UV umrechnen
            # an mehreren Stellen entlang des Strichs, auch zwischen den Punkten (eine gerade Linie hat nur zwei):
            # eine einzelne winzige oder verzerrte Fläche unter dem ersten Punkt machte sonst ganze Linien haarfein
            g = uvp[gueltig]
            if len(g) > 1:
                weg = np.r_[0, np.cumsum(np.hypot(*np.diff(g, axis=0).T))]
                t = np.linspace(0, weg[-1], 17)
                g = np.c_[np.interp(t, weg, g[:, 0]), np.interp(t, weg, g[:, 1])]
            groessen = [a.pixelgroesse[f] for f in (a.flaeche_bei_uv(u, v) for u, v in g) if f is not None]
            if not groessen:
                return None
            r = self._radius_welt(groesse, raum) / max(float(np.median(groessen)) * a.R, 1e-12)
        else:
            r = groesse * self.faktor
        R = a.R
        px = np.c_[uvp[:, 0] * R, (a.nv - uvp[:, 1]) * R]
        rp = max(r * R, 0.5)
        lo = np.floor(px[gueltig].min(0) - rp - 1).astype(int)
        hi = np.ceil(px[gueltig].max(0) + rp + 1).astype(int)
        lo = np.maximum(lo, 0)
        hi = np.minimum(hi, [a.W, a.H])
        if np.any(hi <= lo):
            return None
        bild = Image.new("L", (int(hi[0] - lo[0]), int(hi[1] - lo[1])), 0)
        d = ImageDraw.Draw(bild)
        xy = px - lo
        # gespiegelte Punkte können über eine Naht springen: dort keine Linie quer durch die Textur ziehen
        sprung = max(8 * rp, 0.02 * R) if kopie is not None else np.inf
        for i in range(len(xy)):
            if not gueltig[i]:
                continue
            x, y = xy[i]
            d.ellipse([x - rp, y - rp, x + rp, y + rp], fill=255)
            if i + 1 < len(xy) and gueltig[i + 1] and np.hypot(*(xy[i + 1] - xy[i])) <= sprung:
                d.line([tuple(xy[i]), tuple(xy[i + 1])], fill=255, width=max(int(round(2 * rp)), 1))
        maske = np.asarray(bild) > 127
        # gleich als Pixel: nur der Ausschnitt, nicht alle Abtastpunkte des Sets
        yy, xx = np.nonzero(maske)
        flach = (yy + lo[1]).astype(np.int64) * a.W + (xx + lo[0])
        i = np.minimum(np.searchsorted(a.idx, flach), len(a.idx) - 1)
        return _Pixel(i[a.idx[i] == flach])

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
        # Nachbarn oben, unten, links, rechts, ohne über den Bildrand herumzugreifen
        for z, q in (((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
                     ((slice(None, -1), slice(None)), (slice(1, None), slice(None))),
                     ((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
                     ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))):
            b = belegt[q]
            summe[z] += np.where(b, bild[q], 0)
            anz[z] += b
        neu = frei & (anz > 0)
        bild = np.where(neu, summe / np.maximum(anz, 1), bild)
        belegt = belegt | neu
    return bild
