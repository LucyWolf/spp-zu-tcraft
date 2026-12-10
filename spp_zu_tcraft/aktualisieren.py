"""Nach Updates suchen und sie einspielen.

Linux (installiertes Einzelprogramm): neue Datei laden, Prüfsumme kontrollieren, sich selbst ersetzen, neu starten.
Windows: setup.exe laden, Prüfsumme kontrollieren, still installieren lassen, danach neu starten.
Aus dem Quellcode gestartet: nur die Download-Seite öffnen.
"""
from __future__ import annotations

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import urllib.request

from . import VERSION
from .texte import tr

REPO = "LucyWolf/spp-zu-tcraft"
SEITE = "https://github.com/%s/releases/latest" % REPO
WINDOWS = sys.platform.startswith("win")
GEBUENDELT = getattr(sys, "frozen", False)
DATEI = "spp-zu-tcraft-setup.exe" if WINDOWS else "spp-zu-tcraft-linux"


class UpdateFehler(Exception):
    pass


def _kontext():
    # Ein gebündeltes Programm findet die Zertifikate des Systems nicht überall (z. B. auf Arch)
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _holen(url, ziel=None, fortschritt=None):
    anfrage = urllib.request.Request(url, headers={"User-Agent": "spp-zu-tcraft/" + VERSION,
                                                   "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(anfrage, timeout=30, context=_kontext()) as r:
        if ziel is None:
            return r.read()
        gesamt = int(r.headers.get("Content-Length") or 0)
        geladen = 0
        while True:
            stueck = r.read(1 << 16)
            if not stueck:
                break
            ziel.write(stueck)
            geladen += len(stueck)
            if fortschritt and gesamt:
                fortschritt(geladen / gesamt)


def _zahlen(v):
    return tuple(int(x) if x.isdigit() else 0 for x in v.lstrip("v").split("."))


def neueste():
    """{"version", "dateien": {name: url}} der neuesten Veröffentlichung."""
    try:
        d = json.loads(_holen("https://api.github.com/repos/%s/releases/latest" % REPO))
    except Exception as e:
        raise UpdateFehler(tr("Keine Verbindung zu GitHub: %s") % e)
    return {"version": d["tag_name"].lstrip("v"),
            "dateien": {a["name"]: a["browser_download_url"] for a in d.get("assets", [])}}


def ist_neuer(info):
    return _zahlen(info["version"]) > _zahlen(VERSION)


def kann_selbst():
    """Kann das Programm sich selbst aktualisieren (sonst nur Download-Seite)?"""
    return GEBUENDELT and (WINDOWS or sys.platform.startswith("linux"))


def _neutrale_umgebung():
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # neuer Start soll nicht die alten Bündel-Pfade erben
    return env


def installieren(info, fortschritt=None, stand=None):
    """Lädt und prüft das Update und spielt es ein. Danach muss das Programm sich beenden;
    der Neustart ist dann schon angestoßen."""
    url = info["dateien"].get(DATEI)
    summe_url = info["dateien"].get(DATEI + ".sha256")
    if not url:
        raise UpdateFehler(tr("Update fehlgeschlagen: %s") % DATEI)
    if not summe_url:
        raise UpdateFehler(tr("Für diese Version gibt es keine Prüfsumme, deshalb wird nicht automatisch aktualisiert."))
    soll = _holen(summe_url).decode("ascii", "replace").split()[0].lower()
    if stand:
        stand(tr("Herunterladen …"))
    if WINDOWS:
        ordner = tempfile.mkdtemp(prefix="spp-zu-tcraft-update-")
        pfad = os.path.join(ordner, DATEI)
    else:
        # neben das laufende Programm, damit das Ersetzen ein einfaches Umbenennen ist
        pfad = sys.executable + ".neu"
    try:
        with open(pfad, "wb") as f:
            _holen(url, f, fortschritt)
        if stand:
            stand(tr("Update prüfen …"))
        h = hashlib.sha256()
        with open(pfad, "rb") as f:
            for stueck in iter(lambda: f.read(1 << 20), b""):
                h.update(stueck)
        if h.hexdigest().lower() != soll:
            raise UpdateFehler(tr("Prüfsumme stimmt nicht – das Update wurde verworfen."))
    except Exception:
        try:
            os.remove(pfad)
        except OSError:
            pass
        raise
    if WINDOWS:
        # Das Setup beendet laufende Fassungen selbst; danach das Programm wieder öffnen
        skript = os.path.join(os.path.dirname(pfad), "update.cmd")
        with open(skript, "w", encoding="utf-8") as f:
            f.write("@echo off\r\nchcp 65001 >nul\r\n")
            f.write('"%s" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART\r\n' % pfad)
            f.write('start "" "%s"\r\n' % sys.executable)
        subprocess.Popen(["cmd", "/c", skript], env=_neutrale_umgebung(), close_fds=True,
                         creationflags=0x00000008 | 0x00000200 | 0x08000000)  # abgelöst, eigene Gruppe, kein Fenster
    else:
        os.chmod(pfad, 0o755)
        os.replace(pfad, sys.executable)
        subprocess.Popen([sys.executable], env=_neutrale_umgebung(), start_new_session=True, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
