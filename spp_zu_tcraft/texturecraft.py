"""TextureCraft finden und über seine Kommandozeile (``texturecraft-cli serve``) steuern."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys

from .texte import tr

WINDOWS = sys.platform.startswith("win")
CLI_NAME = "texturecraft-cli.exe" if WINDOWS else "texturecraft-cli"


class TcFehler(Exception):
    pass


def _cache_dir():
    if WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "spp-zu-tcraft")


def _aus_appimage(appimage: str) -> str:
    """Die Kommandozeile aus einem TextureCraft-AppImage auspacken (einmal je AppImage)."""
    h = hashlib.sha1(("%s|%d" % (appimage, os.path.getsize(appimage))).encode()).hexdigest()[:12]
    ziel = os.path.join(_cache_dir(), "texturecraft-" + h)
    cli = os.path.join(ziel, "squashfs-root", "usr", "bin", CLI_NAME)
    if os.path.isfile(cli):
        return cli
    os.makedirs(ziel, exist_ok=True)
    r = subprocess.run([appimage, "--appimage-extract"], cwd=ziel, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, text=True)
    if r.returncode != 0 or not os.path.isfile(cli):
        shutil.rmtree(ziel, ignore_errors=True)
        raise TcFehler(tr("Das TextureCraft-AppImage ließ sich nicht auspacken: %s") % (r.stderr or "").strip()[-300:])
    return cli


def _kandidaten():
    home = os.path.expanduser("~")
    if WINDOWS:
        wurzeln = [os.environ.get(v) for v in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432")]
        for w in filter(None, wurzeln):
            yield from glob.glob(os.path.join(w, "*exture*raft*", "**", CLI_NAME), recursive=True)
            yield from glob.glob(os.path.join(w, "Programs", "*exture*raft*", "**", CLI_NAME), recursive=True)
        return
    p = shutil.which(CLI_NAME)
    if p:
        yield p
    for f in ("/usr/bin", "/usr/local/bin", "/opt/texturecraft", "/opt/TextureCraft",
              os.path.join(home, ".local/bin"), "/var/lib/flatpak/app", os.path.join(home, ".local/share/flatpak/app")):
        yield from glob.glob(os.path.join(f, "**", CLI_NAME), recursive=True)
    for ordner in ("Applications", "Anwendungen", "Apps", "AppImages", "Programme", "Downloads", "Schreibtisch",
                   "Desktop", ".local/bin", "bin", "Dokumente", "Documents"):
        bilder = glob.glob(os.path.join(home, ordner, "*[Tt]exture[Cc]raft*.AppImage"))
        bilder.sort(key=os.path.getmtime, reverse=True)
        yield from bilder


def finden(vorgabe: str | None = None) -> str:
    """Pfad zu einer lauffähigen texturecraft-cli. ``vorgabe`` darf auch ein AppImage oder ein Programmordner sein."""
    liste = []
    if vorgabe:
        liste.append(vorgabe)
    if os.environ.get("TEXTURECRAFT_CLI"):
        liste.append(os.environ["TEXTURECRAFT_CLI"])
    liste.extend(_kandidaten())
    fehler = []
    for k in liste:
        try:
            if os.path.isdir(k):
                treffer = glob.glob(os.path.join(k, "**", CLI_NAME), recursive=True)
                if not treffer:
                    continue
                k = treffer[0]
            if k.lower().endswith(".appimage"):
                k = _aus_appimage(k)
            elif os.path.basename(k).lower().startswith("texturecraft") and os.path.basename(k).lower() != CLI_NAME:
                # das Hauptprogramm wurde gewählt: die Kommandozeile liegt daneben
                k = os.path.join(os.path.dirname(k), CLI_NAME)
            if os.path.isfile(k):
                return k
        except Exception as e:  # nächsten Kandidaten versuchen
            fehler.append(str(e))
    raise TcFehler(tr("TextureCraft wurde nicht gefunden. Bitte das TextureCraft-Programm (oder AppImage) "
                      "einmal von Hand auswählen.") + ("\n" + fehler[0] if fehler else ""))


class TextureCraft:
    """Eine laufende ``texturecraft-cli serve``-Sitzung. Alle Pfade sind relativ zu ``arbeitsordner``."""

    def __init__(self, cli: str, arbeitsordner: str):
        self.ordner = arbeitsordner
        kw = {}
        if WINDOWS:
            kw["creationflags"] = 0x08000000  # kein Konsolenfenster
        try:
            self.p = subprocess.Popen(
                [cli, "--no-prefs", "serve", "--read-root", arbeitsordner, "--write-root", arbeitsordner],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", bufsize=1, cwd=arbeitsordner, **kw)
        except OSError as e:
            raise TcFehler(tr("TextureCraft ließ sich nicht starten: %s") % e)
        self.n = 0
        self.raw("ping")

    def __call__(self, befehl: str, **params):
        return self.raw("command.run", id=befehl, params=params)

    def raw(self, methode: str, **params):
        self.n += 1
        try:
            self.p.stdin.write(json.dumps({"id": self.n, "method": methode, "params": params}) + "\n")
            self.p.stdin.flush()
        except OSError:
            raise TcFehler(tr("TextureCraft wurde unerwartet beendet"))
        while True:
            zeile = self.p.stdout.readline()
            if not zeile:
                raise TcFehler(tr("TextureCraft wurde unerwartet beendet (bei %s)") % methode)
            try:
                r = json.loads(zeile)
            except ValueError:
                continue
            if r.get("id") == self.n:
                if "error" in r:
                    e = r["error"]
                    raise TcFehler("%s %s: %s" % (methode, params.get("id", ""), e.get("message", e) if isinstance(e, dict) else e))
                return r.get("result")

    def beenden(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()
