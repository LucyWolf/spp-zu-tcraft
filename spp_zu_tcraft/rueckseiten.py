"""Flächen finden, die Painter nie zeigt.

Painter zeichnet nur die Vorderseite einer Fläche (Rückseiten werden weggelassen), TextureCraft beide.
Schaut die Vorderseite einer Fläche direkt auf eine andere Fläche und zeigt ihre Rückseite frei nach außen,
sieht man sie von außen nur von hinten: in Painter ist sie unsichtbar, in TextureCraft verdeckt sie, was
dahinter liegt (z. B. eine Augenlinse, deren Innenseite zur Iris zeigt).
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np


def _treffer(o, d, A, B, C, tmax):
    """Möller-Trumbore für Paare (Strahl i, Dreieck i): Abstand t oder inf."""
    e1, e2 = B - A, C - A
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - A
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = np.einsum("ij,ij->i", d, q) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0) & (t <= tmax)
    return np.where(hit, t, np.inf)


class Szene:
    """Alle Dreiecke des Modells, mit einem Raster für kurze Strahlen."""

    def __init__(self, meshes, nah=0.005):
        A, B, C, wem = [], [], [], []
        for mi, m in enumerate(meshes):
            P = m.P.astype(np.float64)
            A.append(P[m.F[:, 0]])
            B.append(P[m.F[:, 1]])
            C.append(P[m.F[:, 2]])
            wem.append(np.c_[np.full(len(m.F), mi), np.arange(len(m.F))])
        self.A, self.B, self.C = np.concatenate(A), np.concatenate(B), np.concatenate(C)
        self.wem = np.concatenate(wem)
        self.start = {mi: int(np.searchsorted(self.wem[:, 0], mi)) for mi in range(len(meshes))}
        lo = np.minimum(np.minimum(self.A, self.B), self.C).min(0)
        hi = np.maximum(np.maximum(self.A, self.B), self.C).max(0)
        self.diag = float(np.linalg.norm(hi - lo)) or 1.0
        self.r = nah * self.diag          # so weit muss die Vorderseite auf eine Fläche treffen
        self.eps = 1e-6 * self.diag
        self.lo = lo
        z = self.r
        tlo = np.floor((np.minimum(np.minimum(self.A, self.B), self.C) - lo) / z).astype(np.int64)
        thi = np.floor((np.maximum(np.maximum(self.A, self.B), self.C) - lo) / z).astype(np.int64)
        self.zellen = defaultdict(list)
        self.gross = []
        for i in range(len(self.A)):
            a, b = tlo[i], thi[i]
            if np.prod(b - a + 1) > 64:
                self.gross.append(i)
                continue
            for x in range(a[0], b[0] + 1):
                for y in range(a[1], b[1] + 1):
                    for w in range(a[2], b[2] + 1):
                        self.zellen[(x, y, w)].append(i)
        self.gross = np.array(self.gross, np.int64)

    def _kasten(self):
        if not hasattr(self, "klo"):
            self.klo = np.minimum(np.minimum(self.A, self.B), self.C)
            self.khi = np.maximum(np.maximum(self.A, self.B), self.C)
        return self.klo, self.khi

    def unsichtbar(self, mi):
        """Bool je Dreieck von Mesh mi: Vorderseite trifft nah eine Fläche, Rückseite ist frei."""
        klo, khi = self._kasten()
        s0 = self.start[mi]
        n_f = int((self.wem[:, 0] == mi).sum())
        A, B, C = self.A[s0:s0 + n_f], self.B[s0:s0 + n_f], self.C[s0:s0 + n_f]
        n = np.cross(B - A, C - A)
        laenge = np.linalg.norm(n, axis=1)
        gut = laenge > 1e-18
        n = n / np.where(gut, laenge, 1.0)[:, None]
        c = (A + B + C) / 3.0
        vorn = np.zeros(n_f, bool)
        # 1) Vorderseite: kurzer Strahl gegen Dreiecke der Nachbarzellen, deren Kasten die Strecke berührt
        o = c + n * self.eps
        ende = c + n * self.r
        slo, shi = np.minimum(o, ende), np.maximum(o, ende)
        zelle = np.floor((c - self.lo) / self.r).astype(np.int64)
        gruppen = defaultdict(list)
        for i in np.where(gut)[0]:
            gruppen[tuple(zelle[i])].append(i)
        for (x, y, w), alle_fs in gruppen.items():
            kand = set()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dw in (-1, 0, 1):
                        kand.update(self.zellen.get((x + dx, y + dy, w + dw), ()))
            kand = np.fromiter(kand, np.int64, len(kand))
            if len(self.gross):
                kand = np.concatenate([kand, self.gross])
            if not len(kand):
                continue
            alle_fs = np.array(alle_fs, np.int64)
            for k in range(0, len(alle_fs), max(1, 2_000_000 // len(kand))):
                fs = alle_fs[k:k + max(1, 2_000_000 // len(kand))]
                ber = np.all((slo[fs, None, :] <= khi[None, kand, :]) & (shi[fs, None, :] >= klo[None, kand, :]), axis=2)
                a, b = np.nonzero(ber)
                fi, ki = fs[a], kand[b]
                weg_selbst = ki != fi + s0
                fi, ki = fi[weg_selbst], ki[weg_selbst]
                if not len(fi):
                    continue
                t = _treffer(o[fi], n[fi], self.A[ki], self.B[ki], self.C[ki], self.r)
                vorn[np.unique(fi[np.isfinite(t)])] = True
        # 2) Rückseite: Strahl nach hinten Zelle für Zelle durch das Raster, beim ersten Treffer aufhören
        weg = np.zeros(n_f, bool)
        for f in np.where(vorn)[0]:
            weg[f] = not self._trifft(c[f] - n[f] * self.eps, -n[f], f + s0)
        return weg

    def _trifft(self, o, d, selbst):
        """Trifft der Strahl o + t·d (t > 0) irgendein Dreieck außer selbst? 3D-DDA durch das Raster."""
        if not hasattr(self, "anzahl"):
            self.anzahl = np.floor((self._kasten()[1].max(0) - self.lo) / self.r).astype(np.int64) + 1
        def teste(ids):
            ids = ids[ids != selbst]
            if not len(ids):
                return False
            t = _treffer(np.repeat(o[None], len(ids), 0), np.repeat(d[None], len(ids), 0),
                         self.A[ids], self.B[ids], self.C[ids], np.inf)
            return bool(np.isfinite(t).any())
        if len(self.gross) and teste(self.gross):
            return True
        r = self.r
        zelle = np.floor((o - self.lo) / r).astype(np.int64)
        schritt = np.where(d > 0, 1, -1)
        with np.errstate(divide="ignore"):
            grenze = self.lo + (zelle + (schritt > 0)) * r
            tmax = np.where(d != 0, (grenze - o) / d, np.inf)
            tdelta = np.where(d != 0, r / np.abs(d), np.inf)
        gesehen = set()
        while np.all(zelle >= 0) and np.all(zelle < self.anzahl):
            ids = self.zellen.get(tuple(int(v) for v in zelle))
            if ids:
                neu = [i for i in ids if i not in gesehen]
                gesehen.update(neu)
                if neu and teste(np.array(neu, np.int64)):
                    return True
            a = int(np.argmin(tmax))
            zelle[a] += schritt[a]
            tmax[a] += tdelta[a]
        return False
