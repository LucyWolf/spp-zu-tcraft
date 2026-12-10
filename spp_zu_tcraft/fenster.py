"""Das Fenster: SPP hineinziehen, Umwandeln drücken, .tcraft speichern."""
from __future__ import annotations

import os
import sys
import traceback

from PySide6.QtCore import QObject, QSettings, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget)

from . import VERSION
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
        for r in (1024, 2048, 4096):
            self.aufl.addItem("%d × %d" % (r, r), r)
        self.aufl.setCurrentIndex([1024, 2048, 4096].index(int(self.einst.value("aufloesung", 2048))))
        zeile.addWidget(self.aufl)
        zeile.addStretch(1)
        lay.addLayout(zeile)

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
            "Was nicht als eigene Ebene geht (Substance-Prozeduren, Pinselstriche mit Mustern, projizierte Bilder), "
            "liegt als „Rest aus Substance“ ganz oben, damit alles aussieht wie in Painter."))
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
        self.einst.setValue("aufloesung", R)
        spp, cli = self.spp, self.cli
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
                             abbrechen=lambda: arb.stopp)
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

    def closeEvent(self, e):
        if self.arbeiter and self.faden:
            self.arbeiter.stopp = True
            self.faden.quit()
            self.faden.wait(30000)
        if getattr(self, "_tc_faden", None) is not None:
            self._tc_faden.quit()
            self._tc_faden.wait(120000)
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
    f = Fenster()
    f.show()
    if probe:
        app.processEvents()
        f.close()
        return 0
    return app.exec()
