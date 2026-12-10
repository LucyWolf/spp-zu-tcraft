"""Zweisprachig: Deutsch im Code, Englisch für alle anderen Systemsprachen."""
import locale
import os

_EN = {
    # Fenster
    "SPP → TextureCraft": "SPP → TextureCraft",
    "Substance-Painter-Datei (.spp) hierher ziehen\noder klicken zum Auswählen":
        "Drop a Substance Painter file (.spp) here\nor click to choose one",
    "Auflösung:": "Resolution:",
    "TextureCraft:": "TextureCraft:",
    "wird gesucht …": "searching …",
    "nicht gefunden": "not found",
    "Auswählen …": "Choose …",
    "Umwandeln …": "Convert …",
    "Abbrechen": "Cancel",
    "Ordner öffnen": "Open folder",
    "SPP-Datei wählen": "Choose SPP file",
    "TextureCraft-Projekt speichern": "Save TextureCraft project",
    "TextureCraft-Programm wählen": "Choose the TextureCraft program",
    "Substance-Painter-Projekt (*.spp)": "Substance Painter project (*.spp)",
    "TextureCraft-Projekt (*.tcraft)": "TextureCraft project (*.tcraft)",
    "%d Texture Sets, %d Ebenen": "%d texture sets, %d layers",
    "Datei nicht lesbar": "File cannot be read",
    "Fehler": "Error",
    "Abgebrochen.": "Cancelled.",
    "Wird abgebrochen …": "Cancelling …",
    "Fertig. Das Projekt lässt sich jetzt in TextureCraft öffnen.":
        "Done. The project can now be opened in TextureCraft.",
    "Was nicht als eigene Ebene geht (Substance-Prozeduren, Pinselstriche mit Mustern, projizierte Bilder), "
    "liegt als „Rest aus Substance“ ganz oben, damit alles aussieht wie in Painter.":
        "Anything that cannot become its own layer (Substance procedurals, patterned brush strokes, projected "
        "images) sits on top as “Rest from Substance”, so everything looks the way it did in Painter.",
    # Ablauf
    "Lese %s": "Reading %s",
    "Modell vorbereiten": "Preparing the mesh",
    "TextureCraft starten": "Starting TextureCraft",
    "Ebenen nachbauen: %s": "Rebuilding layers: %s",
    "Mit Substance vergleichen": "Comparing with Substance",
    "Vergleichen: %s": "Comparing: %s",
    "Schlussprüfung": "Final check",
    "Speichern": "Saving",
    "Fertig": "Done",
    # Bericht
    "Gespeichert: %s (%.0f s)": "Saved: %s (%.0f s)",
    "%s: nur als fertiges Bild übernommen (%s)": "%s: taken over as a finished image only (%s)",
    "%s: %d Ebenen, Farbe %.1f %% / Rauheit %.1f %% nachgebaut%s, Ergebnis %.1f %% gleich":
        "%s: %d layers, colour %.1f %% / roughness %.1f %% rebuilt%s, result %.1f %% identical",
    ", Rest-Ebene deckt %.1f %%": ", rest layer covers %.1f %%",
    "kein passender Modellteil": "no matching mesh part",
    "Höhe/Normal als fertiges Bild in „%s“ (unterste Ebene)": "Height/normal as a finished image in “%s” (bottom layer)",
    "enthält Pinselstriche oder Effekte, die nicht übertragen werden":
        "contains brush strokes or effects that are not carried over",
    "%s (%s) gibt es in TextureCraft nicht, Aussehen kommt aus der Rest-Ebene":
        "%s (%s) does not exist in TextureCraft, its look comes from the rest layer",
    "Substance-Prozedur": "Substance procedural",
    "Mischmodus %s (%s) unbekannt, als Normal übernommen": "Blend mode %s (%s) unknown, taken over as Normal",
    "Bild fehlt in der Datei": "image missing from the file",
    "ausgeblendet: Bild liegt in Painter verschoben oder projiziert auf dem Modell, das Aussehen kommt aus der Rest-Ebene":
        "hidden: the image is offset or projected onto the mesh in Painter, its look comes from the rest layer",
    "Bild liegt in Painter verschoben oder projiziert: so übernommen, wie es auf dem Modell liegt (mit Maske)":
        "the image is offset or projected in Painter: taken over the way it lies on the mesh (with a mask)",
    "Painter hat kein fertiges Ergebnis gespeichert": "Painter saved no finished result",
    "Rest aus Substance (nicht nachbaubar)": "Rest from Substance (cannot be rebuilt)",
    "Relief aus Substance": "Relief from Substance",
    "Fertig aus Substance": "Finished from Substance",
    # Fehler
    "Diese Painter-Version wird noch nicht unterstützt (Dokument-Version %d)":
        "This Painter version is not supported yet (document version %d)",
    "TextureCraft wurde nicht gefunden. Bitte das TextureCraft-Programm (oder AppImage) einmal von Hand auswählen.":
        "TextureCraft was not found. Please choose the TextureCraft program (or AppImage) once by hand.",
    "Das ist keine lesbare .spp-Datei (%s)": "This is not a readable .spp file (%s)",
    "Die Datei enthält kein Painter-Projekt": "The file contains no Painter project",
}


def _englisch():
    if os.environ.get("SPP_ZU_TCRAFT_SPRACHE"):
        return os.environ["SPP_ZU_TCRAFT_SPRACHE"].lower().startswith("en")
    for v in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        if os.environ.get(v):
            return not os.environ[v].lower().startswith("de")
    try:
        sprache = locale.getlocale()[0] or ""
        if not sprache and os.name == "nt":
            import ctypes
            sprache = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        return not sprache.lower().startswith("de")
    except Exception:
        return True


ENGLISCH = _englisch()


def tr(text):
    return _EN.get(text, text) if ENGLISCH else text
