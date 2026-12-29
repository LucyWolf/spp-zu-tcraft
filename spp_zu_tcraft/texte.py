"""Zweisprachig: Deutsch im Code, Englisch als Standard (im Zahnrad umschaltbar)."""
import os

_EN = {
    # Fenster
    "SPP → TextureCraft": "SPP → TextureCraft",
    "Substance-Painter-Datei (.spp) hierher ziehen\noder klicken zum Auswählen":
        "Drop a Substance Painter file (.spp) here\nor click to choose one",
    "Auflösung:": "Resolution:",
    "wie in Painter (viel Grafikspeicher)": "as in Painter (much GPU memory)",
    "TextureCraft hält alle Ebenen eines Sets im Grafikspeicher. Große Sets mit vielen Ebenen in 4096 brauchen mehr als 12 GB und lassen sich dann nicht anzeigen.":
        "TextureCraft keeps all layers of a set in GPU memory. Large sets with many layers at 4096 need more than 12 GB and then cannot be shown.",
    "Name nicht übernommen: %s": "Name not taken over: %s",
    "Auflösung %d auf %d begrenzt": "Resolution %d limited to %d",
    "Masken in %d Teilen gerechnet (Speichergrenze %g GB)": "Masks computed in %d parts (memory limit %g GB)",
    "Arbeitsspeicher zum Rechnen:": "Memory for computing:",
    "So viel Arbeitsspeicher darf das Rechnen der Masken höchstens brauchen. Reicht er nicht, wird in Teilen gerechnet: gleiches Ergebnis, dauert länger.":
        "The most memory computing the masks may use. If it is not enough, the work is done in parts: same result, takes longer.",
    "8192 frisst extrem viel Leistung: die Umwandlung dauert ein Vielfaches, TextureCraft braucht viermal so viel Grafikspeicher wie bei 4096 und lädt entsprechend lange. Mit schwächerer Grafikkarte (unter 24 GB) kann TextureCraft große Sets mit vielen Ebenen in 8192 gar nicht laden. Mehr Feinheit als in Painter bringt es nicht.":
        "8192 is extremely demanding: converting takes many times longer, TextureCraft needs four times the GPU memory of 4096 and loads accordingly slowly. With a weaker graphics card (under 24 GB), TextureCraft cannot load large sets with many layers at 8192 at all. It adds no detail beyond Painter's resolution.",
    "sichtbare Teile": "visible parts",
    "Malebene: Kanal %s malt mit einem Muster, als einheitliche Farbe übernommen":
        "Paint layer: channel %s paints with a pattern, taken over as a uniform colour",
    "Malebene: Schritt %s nicht übernommen": "Paint layer: step %s not taken over",
    "Malebene: Schritt %s fehlgeschlagen: %s": "Paint layer: step %s failed: %s",
    "Prozessorkerne zum Rechnen:": "CPU cores for computing:",
    "Mit Painters fertigem Bild abgleichen": "Match with Painter's final image",
    "Wo der Nachbau anders aussieht als in Painter, werden die Masken nach Painters fertigem Bild gerichtet; was dann noch abweicht, kommt als fertiges Bild in die oberste Ebene „Ausgleich aus Substance“. Aus: nur das, was sich aus den Malschritten nachrechnen lässt.":
        "Where the rebuild looks different from Painter, the masks are corrected using Painter's final image; whatever still differs goes as a finished image into the top layer “Compensation from Substance”. Off: only what can be recomputed from the painting steps.",
    "Abgleich mit Substance: %s": "Matching with Substance: %s",
    "Abgleich mit Substance fehlgeschlagen: %s": "Matching with Substance failed: %s",
    "Abgleich mit Substance: %d Masken an Painters Ergebnis gerichtet (%.1f %% der Fläche)":
        "Matching with Substance: %d masks corrected to Painter's result (%.1f %% of the area)",
    "Ausgleich aus Substance": "Compensation from Substance",
    "Was danach noch abwich (%.1f %% der Fläche), liegt als fertiges Bild in „%s“ (oberste Ebene)":
        "What still differed afterwards (%.1f %% of the area) is a finished image in “%s” (top layer)",
    "Ohne Abgleich %.1f %% wie in Painter": "Without matching %.1f %% as in Painter",
    "automatisch": "automatic",
    "So viele Kerne rechnen die Masken gleichzeitig. Automatisch: alle bis auf zwei, damit der Rechner bedienbar bleibt. Weniger Kerne: langsamer, gleiches Ergebnis.":
        "This many cores compute the masks at once. Automatic: all but two, so the computer stays usable. Fewer cores: slower, same result.",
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
    "Jede Ebene bekommt ihre gemalte Form als Maske, so wie du sie in Painter angelegt hast.":
        "Every layer gets its painted shape as a mask, the way you made it in Painter.",
    # Ablauf
    "Lese %s": "Reading %s",
    "Modell vorbereiten": "Preparing the mesh",
    "TextureCraft starten": "Starting TextureCraft",
    "Ebenen nachbauen: %s": "Rebuilding layers: %s",
    "Mit Substance vergleichen": "Comparing with Substance",
    "Masken: %s – %s": "Masks: %s – %s",
    "Speichern": "Saving",
    "Fertig": "Done",
    # Bericht
    "Gespeichert: %s (%.0f s)": "Saved: %s (%.0f s)",
    "%s: nur als fertiges Bild übernommen (%s)": "%s: taken over as a finished image only (%s)",
    "%s: %d Ebenen, %.1f %% wie in Painter": "%s: %d layers, %.1f %% as in Painter",
    "kein passender Modellteil": "no matching mesh part",
    "Höhe/Normal als fertiges Bild in „%s“ (unterste Ebene)": "Height/normal as a finished image in “%s” (bottom layer)",
    "enthält Pinselstriche oder Effekte, die nicht übertragen werden":
        "contains brush strokes or effects that are not carried over",
    "%s (%s) gibt es in TextureCraft nicht, dieser Kanal bleibt leer":
        "%s (%s) does not exist in TextureCraft, this channel stays empty",
    "Maskenfilter „%s“ nicht übernommen": "mask filter “%s” not taken over",
    "Maskenfüllung „%s“ nicht übernommen": "mask fill “%s” not taken over",
    "Maskenschritt %s nicht übernommen": "mask step %s not taken over",
    "Maskenschritt %s fehlgeschlagen: %s": "mask step %s failed: %s",
    "Pinsel malt mit einem Muster, als volle Fläche übernommen": "brush paints with a pattern, taken over as a solid area",
    "Pinsel malt mit einer Substance-Prozedur, diese Striche fehlen": "brush paints with a Substance procedural, these strokes are missing",
    "kein Modellteil für dieses Texture Set": "no mesh part for this texture set",
    "Bildprojektion %s nicht übernommen, über die UVs gelegt": "image projection %s not taken over, laid over the UVs",
    "Drehung des Bildes nicht übernommen": "image rotation not taken over",
    "Substance-Prozedur": "Substance procedural",
    "Mischmodus %s (%s) unbekannt, als Normal übernommen": "Blend mode %s (%s) unknown, taken over as Normal",
    "Bild fehlt in der Datei": "image missing from the file",
    "Painter hat kein fertiges Ergebnis gespeichert": "Painter saved no finished result",
    "UV-Kacheln: %s": "UV tiles: %s",
    "Deckkraft aus Substance": "Opacity from Substance",
    "Rückseiten ausblenden (wie Painter)": "Hide back faces (as in Painter)",
    "Flächen, die man nur von hinten sieht, sind in „%s“ durchsichtig: Painter zeigt sie nicht, TextureCraft schon":
        "Faces that can only be seen from behind are transparent in “%s”: Painter does not show them, TextureCraft does",
    "Deckkraft aus dem Painter-Kanal „Alpha“/„Opacity“ in „%s“ (oberste Ebene)":
        "Opacity from the Painter channel “Alpha”/“Opacity” in “%s” (top layer)",
    "Für Kachel %s hat Painter kein fertiges Ergebnis gespeichert": "Painter saved no finished result for tile %s",
    "Relief aus Substance": "Relief from Substance",
    "Grundwerte aus Substance": "Defaults from Substance",
    "Fertig aus Substance": "Finished from Substance",
    # Fehler
    "Bildformat %s wird noch nicht unterstützt": "Image format %s is not supported yet",
    "Das TextureCraft-AppImage ließ sich nicht auspacken: %s": "The TextureCraft AppImage could not be unpacked: %s",
    "TextureCraft ließ sich nicht starten: %s": "TextureCraft could not be started: %s",
    "TextureCraft wurde unerwartet beendet": "TextureCraft quit unexpectedly",
    "TextureCraft wurde unerwartet beendet (bei %s)": "TextureCraft quit unexpectedly (during %s)",
    "Die Projektdatei ist beschädigt oder unvollständig (%s)": "The project file is damaged or incomplete (%s)",
    "Kein Modell in der Datei": "No mesh in the file",
    "Mischmodus %s: %s": "Blend mode %s: %s",
    "auch das fertige Bild ging nicht: %s": "the finished image failed too: %s",
    # Zahnrad
    "Einstellungen": "Settings",
    "Sprache:": "Language:",
    "Die Sprache gilt ab sofort.": "The language applies right away.",
    "Nach Updates suchen": "Check for updates",
    "Suche …": "Checking …",
    "Version %s ist die neueste.": "Version %s is the latest.",
    "Version %s ist da (du hast %s).": "Version %s is available (you have %s).",
    "Update installieren": "Install update",
    "Herunterladen …": "Downloading …",
    "Update prüfen …": "Verifying update …",
    "Fertig – das Programm startet neu.": "Done – the program restarts.",
    "Keine Verbindung zu GitHub: %s": "Cannot reach GitHub: %s",
    "Update fehlgeschlagen: %s": "Update failed: %s",
    "Prüfsumme stimmt nicht – das Update wurde verworfen.": "Checksum does not match – the update was discarded.",
    "Für diese Version gibt es keine Prüfsumme, deshalb wird nicht automatisch aktualisiert.":
        "There is no checksum for this version, so it is not updated automatically.",
    "Download-Seite öffnen": "Open download page",
    "Während des Umwandelns geht das nicht.": "Not possible while converting.",
    "Schließen": "Close",
    "Installierte Version: %s": "Installed version: %s",
    "Diese Painter-Version wird noch nicht unterstützt (Dokument-Version %d)":
        "This Painter version is not supported yet (document version %d)",
    "TextureCraft wurde nicht gefunden. Bitte das TextureCraft-Programm (oder AppImage) einmal von Hand auswählen.":
        "TextureCraft was not found. Please choose the TextureCraft program (or AppImage) once by hand.",
    "Das ist keine lesbare .spp-Datei (%s)": "This is not a readable .spp file (%s)",
    "Die Datei enthält kein Painter-Projekt": "The file contains no Painter project",
}


ENGLISCH = os.environ.get("SPP_ZU_TCRAFT_SPRACHE", "en").lower() != "de"


def setzen(sprache):
    """Sprache wählen: "en" (Standard) oder "de"."""
    global ENGLISCH
    ENGLISCH = (sprache or "en").lower() != "de"


def tr(text):
    return _EN.get(text, text) if ENGLISCH else text
