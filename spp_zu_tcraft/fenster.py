"""Das Fenster: SPP hineinziehen, Umwandeln drücken, .tcraft speichern."""
from __future__ import annotations

import os
import sys
import traceback

from PySide6.QtCore import QObject, QSettings, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from . import VERSION
from . import texte
from .texte import tr


class _Arbeiter(QObject):
    stand = Signal(str, float)
    fertig = Signal(object)
    fehler = Signal(str)

    def __init__(self, aufgabe):
        super().__init__()
        self.aufgabe = aufgabe
        self.stopp = False

    def los(self):
        try:
            self.fertig.emit(self.aufgabe(self))
        except InterruptedError:
            self.fehler.emit(tr("Abgebrochen."))
        except Exception as e:
            traceback.print_exc()
            self.fehler.emit(str(e) or e.__class__.__name__)


class _Ablage(QFrame):
    """Fläche zum Hineinziehen oder Anklicken."""
    gewaehlt = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(130)
        self.setObjectName("ablage")
        self._stil(False)
        lay = QVBoxLayout(self)
        self.text = QLabel(tr("Substance-Painter-Datei (.spp) hierher ziehen\noder klicken zum Auswählen"))
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setWordWrap(True)
        f = self.text.font()
        f.setPointSizeF(f.pointSizeF() * 1.15)
        self.text.setFont(f)
        lay.addWidget(self.text)

    def _stil(self, aktiv):
        farbe = "palette(highlight)" if aktiv else "palette(mid)"
        self.setStyleSheet("#ablage { border: 2px dashed %s; border-radius: 10px; }" % farbe)

    def mousePressEvent(self, e):
        start = QSettings().value("ordner", os.path.expanduser("~"))
        pfad, _ = QFileDialog.getOpenFileName(self, tr("SPP-Datei wählen"), start, tr("Substance-Painter-Projekt (*.spp)"))
        if pfad:
            self.gewaehlt.emit(pfad)

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".spp") for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._stil(True)

    def dragLeaveEvent(self, e):
        self._stil(False)

    def dropEvent(self, e):
        self._stil(False)
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".spp"):
                self.gewaehlt.emit(u.toLocalFile())
                return


class Fenster(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("%s %s" % (tr("SPP → TextureCraft"), VERSION))
        self.resize(640, 560)
        self.einst = QSettings()
        self.spp = None
        self.cli = None
        self.faden = None
        self.arbeiter = None

        w = QWidget()
        self.setCentralWidget(w)
        lay = QVBoxLayout(w)

        self.ablage = _Ablage()
        self.ablage.gewaehlt.connect(self.datei_gewaehlt)
        lay.addWidget(self.ablage)

        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(tr("Auflösung:")))
        self.aufl = QComboBox()
        for r in (1024, 2048, 4096, 8192):
            self.aufl.addItem("%d × %d" % (r, r), r)
        self.aufl.addItem(tr("wie in Painter (viel Grafikspeicher)"), 0)
        self.aufl.setToolTip(tr("TextureCraft hält alle Ebenen eines Sets im Grafikspeicher. Große Sets mit vielen "
                                "Ebenen in 4096 brauchen mehr als 12 GB und lassen sich dann nicht anzeigen."))
        gemerkt = int(self.einst.value("aufloesung_stufe", 0))
        self.aufl.setCurrentIndex(max(0, self.aufl.findData(gemerkt)))
        zeile.addWidget(self.aufl)
        zeile.addStretch(1)
        self.zahnrad = QToolButton()
        self.zahnrad.setText("⚙")
        self.zahnrad.setIcon(QIcon.fromTheme("configure", QIcon.fromTheme("preferences-system")))
        self.zahnrad.setToolButtonStyle(Qt.ToolButtonTextOnly if self.zahnrad.icon().isNull() else Qt.ToolButtonIconOnly)
        f = self.zahnrad.font()
        f.setPointSizeF(f.pointSizeF() * 1.4)
        self.zahnrad.setFont(f)
        self.zahnrad.setToolTip(tr("Einstellungen"))
        self.zahnrad.setAutoRaise(True)
        self.zahnrad.clicked.connect(self.einstellungen)
        zeile.addWidget(self.zahnrad)
        lay.addLayout(zeile)

        self.warnung_8k = QLabel("⚠ " + tr("8192 frisst extrem viel Leistung: die Umwandlung dauert ein Vielfaches, "
                                          "TextureCraft braucht viermal so viel Grafikspeicher wie bei 4096 und lädt "
                                          "entsprechend lange. Mit schwächerer Grafikkarte (unter 24 GB) kann "
                                          "TextureCraft große Sets mit vielen Ebenen in 8192 gar nicht laden. Mehr "
                                          "Feinheit als in Painter bringt es nicht."))
        self.warnung_8k.setWordWrap(True)
        self.warnung_8k.setStyleSheet("color: #d08000;")
        lay.addWidget(self.warnung_8k)
        self.aufl.currentIndexChanged.connect(lambda _: self.warnung_8k.setVisible(self.aufl.currentData() == 8192))
        self.warnung_8k.setVisible(self.aufl.currentData() == 8192)

        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(tr("TextureCraft:")))
        self.tc_text = QLabel(tr("wird gesucht …"))
        self.tc_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.tc_text.setWordWrap(True)
        zeile.addWidget(self.tc_text, 1)
        knopf = QPushButton(tr("Auswählen …"))
        knopf.clicked.connect(self.tc_waehlen)
        zeile.addWidget(knopf)
        lay.addLayout(zeile)

        zeile = QHBoxLayout()
        self.los_knopf = QPushButton(tr("Umwandeln …"))
        self.los_knopf.setEnabled(False)
        self.los_knopf.setMinimumHeight(40)
        f = self.los_knopf.font()
        f.setBold(True)
        self.los_knopf.setFont(f)
        self.los_knopf.clicked.connect(self.umwandeln)
        zeile.addWidget(self.los_knopf, 1)
        self.stopp_knopf = QPushButton(tr("Abbrechen"))
        self.stopp_knopf.setVisible(False)
        self.stopp_knopf.clicked.connect(self.abbrechen)
        zeile.addWidget(self.stopp_knopf)
        lay.addLayout(zeile)

        self.balken = QProgressBar()
        self.balken.setRange(0, 1000)
        self.balken.setTextVisible(False)
        self.balken.setVisible(False)
        lay.addWidget(self.balken)
        self.stand = QLabel("")
        lay.addWidget(self.stand)

        self.bericht = QPlainTextEdit()
        self.bericht.setReadOnly(True)
        self.bericht.setFont(QFont("monospace"))
        self.bericht.setPlaceholderText(tr(
            "Jede Ebene bekommt ihre gemalte Form als Maske, so wie du sie in Painter angelegt hast."))
        lay.addWidget(self.bericht, 1)

        zeile = QHBoxLayout()
        zeile.addStretch(1)
        self.ordner_knopf = QPushButton(tr("Ordner öffnen"))
        self.ordner_knopf.setVisible(False)
        self.ordner_knopf.clicked.connect(self.ordner_oeffnen)
        zeile.addWidget(self.ordner_knopf)
        lay.addLayout(zeile)

        self.ziel = None
        self.tc_suchen(self.einst.value("texturecraft") or None)

    # ------------------------------------------------------------ Hintergrund

    def _starten(self, aufgabe, fertig, fehler, stand=None):
        self.faden = QThread()
        self.arbeiter = _Arbeiter(aufgabe)
        self.arbeiter.moveToThread(self.faden)
        self.faden.started.connect(self.arbeiter.los)
        self.arbeiter.fertig.connect(fertig)
        self.arbeiter.fehler.connect(fehler)
        if stand:
            self.arbeiter.stand.connect(stand)
        for s in (self.arbeiter.fertig, self.arbeiter.fehler):
            s.connect(self.faden.quit)
        self.faden.start()

    # ------------------------------------------------------------ TextureCraft

    def tc_suchen(self, vorgabe):
        from .texturecraft import finden
        if getattr(self, "_tc_faden", None) is not None and self._tc_faden.isRunning():
            return
        self.tc_text.setText(tr("wird gesucht …"))
        self._tc_faden = QThread()
        self._tc_arb = _Arbeiter(lambda a: finden(vorgabe))
        self._tc_arb.moveToThread(self._tc_faden)
        self._tc_faden.started.connect(self._tc_arb.los)
        self._tc_arb.fertig.connect(self._tc_gefunden)
        self._tc_arb.fehler.connect(self._tc_fehlt)
        self._tc_arb.fertig.connect(self._tc_faden.quit)
        self._tc_arb.fehler.connect(self._tc_faden.quit)
        self._tc_faden.start()

    def _tc_ende(self):
        self._tc_faden.quit()
        self._tc_faden.wait()

    def _tc_gefunden(self, pfad):
        self._tc_ende()
        self.cli = pfad
        anzeige = pfad
        if os.sep + "spp-zu-tcraft" + os.sep in pfad:
            anzeige = "AppImage ✓"
        self.tc_text.setText(anzeige)
        self.tc_text.setToolTip(pfad)
        self._knopf_pruefen()

    def _tc_fehlt(self, text):
        self._tc_ende()
        self.cli = None
        self.tc_text.setText("<b>%s</b>" % tr("nicht gefunden"))
        self.tc_text.setToolTip(text)
        self._knopf_pruefen()

    def tc_waehlen(self):
        pfad, _ = QFileDialog.getOpenFileName(self, tr("TextureCraft-Programm wählen"), os.path.expanduser("~"))
        if pfad:
            self.einst.setValue("texturecraft", pfad)
            self.tc_suchen(pfad)

    # ------------------------------------------------------------ Datei

    def datei_gewaehlt(self, pfad):
        self.einst.setValue("ordner", os.path.dirname(pfad))
        self.bericht.clear()
        self.ordner_knopf.setVisible(False)
        try:
            from . import zerlegen as zl
            from .spp import SppDatei
            d = SppDatei(pfad)
            ebenen = sum(sum(1 for _ in zl.alle([zl.knoten(i) for i in m.stapel])) for m in d.materialien)
            info = tr("%d Texture Sets, %d Ebenen") % (len(d.materialien), ebenen)
            d.h.close()
        except Exception as e:
            QMessageBox.warning(self, tr("Datei nicht lesbar"), str(e))
            return
        self.spp = pfad
        self.ablage.text.setText("<b>%s</b><br>%s" % (os.path.basename(pfad), info))
        self._knopf_pruefen()

    def _knopf_pruefen(self):
        self.los_knopf.setEnabled(bool(self.spp and self.cli) and self.faden is None)

    # ------------------------------------------------------------ Umwandeln

    def umwandeln(self):
        vorschlag = os.path.splitext(self.spp)[0] + ".tcraft"
        ziel, _ = QFileDialog.getSaveFileName(self, tr("TextureCraft-Projekt speichern"), vorschlag,
                                              tr("TextureCraft-Projekt (*.tcraft)"))
        if not ziel:
            return
        if not ziel.lower().endswith(".tcraft"):
            ziel += ".tcraft"
        self.ziel = ziel
        R = self.aufl.currentData()
        self.einst.setValue("aufloesung_stufe", R)
        spp, cli = self.spp, self.cli
        speicher = float(self.einst.value("speicher_gb", 10))
        kerne = int(self.einst.value("kerne", 0) or 0)
        abgl = str(self.einst.value("abgleich", "true")).lower() not in ("false", "0")
        self.bericht.clear()
        self.ordner_knopf.setVisible(False)
        self.los_knopf.setEnabled(False)
        self.ablage.setEnabled(False)
        self.stopp_knopf.setVisible(True)
        self.stopp_knopf.setEnabled(True)
        self.balken.setVisible(True)
        self.balken.setValue(0)

        def aufgabe(arb):
            from .umwandeln import umwandeln
            return umwandeln(spp, ziel, R, cli,
                             melden=lambda text, anteil=None: arb.stand.emit(text, -1.0 if anteil is None else anteil),
                             abbrechen=lambda: arb.stopp, speicher_gb=speicher, kerne=kerne,
                             abgleich=abgl)
        self._starten(aufgabe, self._fertig, self._fehler, self._stand)

    def _stand(self, text, anteil):
        self.stand.setText(text)
        if anteil >= 0:
            self.balken.setValue(int(anteil * 1000))

    def abbrechen(self):
        if self.arbeiter:
            self.arbeiter.stopp = True
            self.stopp_knopf.setEnabled(False)
            self.stand.setText(tr("Wird abgebrochen …"))

    def _ende(self):
        if self.faden is not None:
            self.faden.quit()
            self.faden.wait()
        self.faden = None
        self.stopp_knopf.setVisible(False)
        self.balken.setVisible(False)
        self.ablage.setEnabled(True)
        self._knopf_pruefen()

    def _fertig(self, bericht):
        self._ende()
        self.stand.setText(tr("Fertig. Das Projekt lässt sich jetzt in TextureCraft öffnen."))
        self.bericht.setPlainText(bericht.text())
        self.ordner_knopf.setVisible(True)

    def _fehler(self, text):
        self._ende()
        self.stand.setText("")
        if text == tr("Abgebrochen."):
            self.stand.setText(text)
            return
        self.bericht.setPlainText(text)
        QMessageBox.warning(self, tr("Fehler"), text)

    def ordner_oeffnen(self):
        if self.ziel:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.ziel)))

    def einstellungen(self):
        Einstellungen(self).exec()

    def closeEvent(self, e):
        if self.arbeiter and self.faden:
            self.arbeiter.stopp = True
            self.faden.quit()
            self.faden.wait(30000)
        if getattr(self, "_tc_faden", None) is not None:
            self._tc_faden.quit()
            self._tc_faden.wait(120000)
        super().closeEvent(e)


class Einstellungen(QDialog):
    """Das Zahnrad: Sprache und Updates."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster
        self.setWindowTitle(tr("Einstellungen"))
        self.setMinimumWidth(420)
        self.info = None
        self.faden = None
        lay = QVBoxLayout(self)

        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(tr("Sprache:")))
        self.sprache = QComboBox()
        self.sprache.addItem("English", "en")
        self.sprache.addItem("Deutsch", "de")
        self.sprache.setCurrentIndex(0 if texte.ENGLISCH else 1)
        self.sprache.currentIndexChanged.connect(self.sprache_gewaehlt)
        zeile.addWidget(self.sprache)
        zeile.addStretch(1)
        lay.addLayout(zeile)

        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(tr("Arbeitsspeicher zum Rechnen:")))
        self.speicher = QSpinBox()
        self.speicher.setRange(2, 512)
        self.speicher.setSuffix(" GB")
        self.speicher.setValue(int(float(QSettings().value("speicher_gb", 10))))
        self.speicher.setToolTip(tr("So viel Arbeitsspeicher darf das Rechnen der Masken höchstens brauchen. Reicht "
                                    "er nicht, wird in Teilen gerechnet: gleiches Ergebnis, dauert länger."))
        self.speicher.valueChanged.connect(lambda v: QSettings().setValue("speicher_gb", int(v)))
        zeile.addWidget(self.speicher)
        zeile.addStretch(1)
        lay.addLayout(zeile)

        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(tr("Prozessorkerne zum Rechnen:")))
        self.kerne = QSpinBox()
        self.kerne.setRange(0, max(os.cpu_count() or 1, 1))
        self.kerne.setSpecialValueText(tr("automatisch"))
        self.kerne.setValue(int(QSettings().value("kerne", 0) or 0))
        self.kerne.setToolTip(tr("So viele Kerne rechnen die Masken gleichzeitig. Automatisch: alle bis auf zwei, "
                                 "damit der Rechner bedienbar bleibt. Weniger Kerne: langsamer, gleiches Ergebnis."))
        self.kerne.valueChanged.connect(lambda v: QSettings().setValue("kerne", int(v)))
        zeile.addWidget(self.kerne)
        zeile.addStretch(1)
        lay.addLayout(zeile)

        self.abgleich = QCheckBox(tr("Mit Painters fertigem Bild abgleichen"))
        self.abgleich.setChecked(str(QSettings().value("abgleich", "true")).lower() not in ("false", "0"))
        self.abgleich.setToolTip(tr("Wo der Nachbau anders aussieht als in Painter, werden die Masken nach Painters "
                                    "fertigem Bild gerichtet; was dann noch abweicht, kommt als fertiges Bild in die "
                                    "oberste Ebene „Ausgleich aus Substance“. Aus: nur das, was sich aus den "
                                    "Malschritten nachrechnen lässt."))
        self.abgleich.toggled.connect(lambda v: QSettings().setValue("abgleich", bool(v)))
        lay.addWidget(self.abgleich)

        lay.addSpacing(12)
        lay.addWidget(QLabel(tr("Installierte Version: %s") % VERSION))
        zeile = QHBoxLayout()
        self.suchen = QPushButton(tr("Nach Updates suchen"))
        self.suchen.clicked.connect(self.update_suchen)
        zeile.addWidget(self.suchen)
        self.installieren = QPushButton(tr("Update installieren"))
        self.installieren.setVisible(False)
        self.installieren.clicked.connect(self.update_installieren)
        zeile.addWidget(self.installieren)
        zeile.addStretch(1)
        lay.addLayout(zeile)
        self.stand = QLabel("")
        self.stand.setWordWrap(True)
        self.stand.setOpenExternalLinks(True)
        lay.addWidget(self.stand)
        self.balken = QProgressBar()
        self.balken.setRange(0, 1000)
        self.balken.setTextVisible(False)
        self.balken.setVisible(False)
        lay.addWidget(self.balken)

        lay.addStretch(1)
        zeile = QHBoxLayout()
        zeile.addStretch(1)
        zu = QPushButton(tr("Schließen"))
        zu.clicked.connect(self.close)
        zeile.addWidget(zu)
        lay.addLayout(zeile)

    def sprache_gewaehlt(self):
        sprache = self.sprache.currentData()
        QSettings().setValue("sprache", sprache)
        texte.setzen(sprache)
        if self.fenster.faden is None:
            # Fenster in der neuen Sprache neu aufbauen
            neu = Fenster()
            neu.setGeometry(self.fenster.geometry())
            if self.fenster.spp:
                neu.datei_gewaehlt(self.fenster.spp)
            QApplication.instance()._fenster = neu
            neu.show()
            self.fenster.close()
            self.close()
            neu.einstellungen()

    def _hintergrund(self, aufgabe, fertig, fehler):
        self.faden = QThread()
        self.arb = _Arbeiter(aufgabe)
        self.arb.moveToThread(self.faden)
        self.faden.started.connect(self.arb.los)
        self.arb.fertig.connect(fertig)
        self.arb.fehler.connect(fehler)
        self.arb.stand.connect(self._stand)
        self.faden.start()

    def _ende(self):
        if self.faden is not None:
            self.faden.quit()
            self.faden.wait()
        self.faden = None

    def _stand(self, text, anteil):
        if text:
            self.stand.setText(text)
        if anteil >= 0:
            self.balken.setVisible(True)
            self.balken.setValue(int(anteil * 1000))

    def update_suchen(self):
        from . import aktualisieren as akt
        self.suchen.setEnabled(False)
        self.installieren.setVisible(False)
        self.stand.setText(tr("Suche …"))
        self._hintergrund(lambda arb: akt.neueste(), self._gefunden, self._fehler)

    def _gefunden(self, info):
        from . import aktualisieren as akt
        self._ende()
        self.suchen.setEnabled(True)
        self.info = info
        if not akt.ist_neuer(info):
            self.stand.setText(tr("Version %s ist die neueste.") % VERSION)
            return
        text = tr("Version %s ist da (du hast %s).") % (info["version"], VERSION)
        if akt.kann_selbst():
            self.installieren.setVisible(True)
        else:
            text += ' <a href="%s">%s</a>' % (akt.SEITE, tr("Download-Seite öffnen"))
        self.stand.setText(text)

    def update_installieren(self):
        from . import aktualisieren as akt
        if self.fenster.faden is not None:
            self.stand.setText(tr("Während des Umwandelns geht das nicht."))
            return
        self.installieren.setEnabled(False)
        self.suchen.setEnabled(False)
        info = self.info

        def aufgabe(arb):
            akt.installieren(info, fortschritt=lambda a: arb.stand.emit("", a),
                             stand=lambda t: arb.stand.emit(t, -1.0))
            return True
        self._hintergrund(aufgabe, self._installiert, self._fehler)

    def _installiert(self, _):
        self._ende()
        self.stand.setText(tr("Fertig – das Programm startet neu."))
        QApplication.instance().processEvents()
        QApplication.instance().quit()

    def _fehler(self, text):
        from . import aktualisieren as akt
        self._ende()
        self.suchen.setEnabled(True)
        self.installieren.setEnabled(True)
        self.balken.setVisible(False)
        self.stand.setText('%s <a href="%s">%s</a>' % (text, akt.SEITE, tr("Download-Seite öffnen")))

    def closeEvent(self, e):
        if self.faden is not None:
            self.faden.wait(60000)
        super().closeEvent(e)


def _symbol():
    basis = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    p = os.path.join(basis, "icon.png")
    return QIcon(p) if os.path.isfile(p) else QIcon()


def main(probe=False):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setOrganizationName("spp-zu-tcraft")
    app.setApplicationName("spp-zu-tcraft")
    app.setDesktopFileName("spp-zu-tcraft")
    app.setWindowIcon(_symbol())
    texte.setzen(QSettings().value("sprache", "en"))
    f = Fenster()
    app._fenster = f
    f.show()
    if probe:
        app.processEvents()
        f.close()
        return 0
    return app.exec()
