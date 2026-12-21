**Language / Sprache:** [🇬🇧 English](#spp-to-texturecraft) | [🇩🇪 Deutsch](#spp-zu-texturecraft)

---

# SPP to TextureCraft

Moving from Substance 3D Painter to [TextureCraft](https://github.com/storytold/texturecraft)? This tool turns a Painter project (`.spp`) into a TextureCraft project (`.tcraft`), **with its layers**: names, groups, order, hidden layers, colours, roughness, metallic, masks, blend modes and opacity.

Drop in the `.spp`, press **Convert**, save the `.tcraft`, done. No Substance Painter needed, and no FBX: the mesh comes out of the `.spp` itself.

## Download

| System | File |
|---|---|
| Windows | [spp-zu-tcraft-setup.exe](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-setup.exe) |
| Arch / CachyOS / Manjaro | [spp-zu-tcraft-arch-installer.desktop](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-arch-installer.desktop) |
| Debian / Ubuntu / Mint | [spp-zu-tcraft-deb-installer.desktop](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-deb-installer.desktop) |
| other Linux | [spp-zu-tcraft-installer.desktop](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-installer.desktop) |

Linux: download the `.desktop` file and double-click it (the file manager asks once whether it may run it).
Windows: SmartScreen warns about unsigned programs – “More info → Run anyway”.

**Updates and language:** the ⚙ gear button checks for updates and installs them (the program downloads the new version, checks its checksum and restarts). The language is English; German can be chosen there too.

**TextureCraft must be installed.** The tool uses TextureCraft's own command line to build the project, so the result is always a file your TextureCraft version can open. It finds TextureCraft by itself (AppImage in `~/Applications`, `~/Downloads` and similar, system packages, Windows install folders); otherwise choose it once with **Choose …**.

## How it works

Painter does not store a mask as an image. It stores the **steps** you made it with: where you clicked with the polygon fill (triangle, polygon, mesh or UV island), each brush stroke with its points, brush size and camera, and each eraser stroke. The tool replays those steps itself, onto the UVs, the same way Painter does when it opens the file:

1. The layer stack is read and rebuilt in TextureCraft as fill layers with the same names, order, groups, colours, roughness and metallic values.
2. Every mask is worked out from your steps: the shape you painted, in its own layer, as an editable bitmap mask. Brush strokes are laid as Painter lays them: each dab sits on the model and reaches what lies within its size along the surface, with symmetry and the brush's culling angle (surfaces turned away from the stroke stay unpainted). Strokes in the 3D and in the UV view are both taken into account.
3. TextureCraft renders the project, and the report says per texture set how close it is to Painter's result.

There is no rest layer: what you get are your layers with their shapes.

## What is carried over

| Painter | TextureCraft |
|---|---|
| fill layers, groups, order, names, visibility | ✓ the same |
| uniform colour, roughness, metallic | ✓ as values in the layer |
| masks: polygon fills, brush and eraser strokes, uniform mask fills, levels, blur, UV border distance | ✓ as bitmap masks, replayed from your steps |
| blend modes Normal / Multiply / Overlay, opacity | ✓ |
| embedded images (over the UVs or projected from a box) | ✓ as image fill, placed as in Painter; transparent parts stay free |
| smudge inside masks | ✓ replayed dab by dab, as Painter smudges |
| generators inside masks | not carried over (named in the report); the shape is there without that effect |
| Substance procedurals / smart materials as layer content | the layer and its mask are there, the channel stays empty (named in the report) |
| height, normal | as a finished image in a relief layer at the bottom |

Resolution: “as in Painter” (default: each set and UV tile gets the size it has there, up to 8192), or 1024, 2048, 4096 or 8192 for all texture sets. Masks are always computed at Painter's own resolution: scaled down smoothly if you pick a smaller size, scaled up smoothly if you pick a larger one (8192 from a 4096 project takes about a quarter of the time a full 8192 computation would). TextureCraft keeps every layer of a set in GPU memory: a set with many layers at 4096 can need more than 12 GB and then fails with “Not enough GPU memory”.

Memory: under ⚙ you set how much RAM computing the masks may use (default 10 GB). If a set needs more, it is computed in parts: same result, takes longer.

CPU cores: masks are computed on all cores but two by default. Under ⚙ you can set fewer, so the computer stays responsive: slower, same result.

## Command line

```
spp-zu-tcraft project.spp [target.tcraft] [--resolution 0] [--memory 10] [--cores 0] [--texturecraft PATH]
```

From source: `pip install -r requirements.txt`, then `python -m spp_zu_tcraft`.

## Thanks

The layout of the mesh stored inside a `.spp` (`paint/scene.assbin`) follows the notes of [SubCraft](https://github.com/Aalzard/subcraft) (MIT). See [THIRD_PARTY.md](THIRD_PARTY.md).

Substance 3D Painter is a trademark of Adobe. This project is not affiliated with Adobe or with TextureCraft.

License: MIT

---

# SPP zu TextureCraft

Du wechselst von Substance 3D Painter zu [TextureCraft](https://github.com/storytold/texturecraft)? Dieses Tool macht aus einem Painter-Projekt (`.spp`) ein TextureCraft-Projekt (`.tcraft`), **mit den Ebenen**: Namen, Gruppen, Reihenfolge, ausgeblendete Ebenen, Farben, Rauheit, Metall, Masken, Mischmodi und Deckkraft.

`.spp` hineinziehen, **Umwandeln** drücken, `.tcraft` speichern, fertig. Substance Painter wird nicht gebraucht, und auch kein FBX: Das Modell kommt direkt aus der `.spp`.

## Herunterladen

| System | Datei |
|---|---|
| Windows | [spp-zu-tcraft-setup.exe](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-setup.exe) |
| Arch / CachyOS / Manjaro | [spp-zu-tcraft-arch-installer.desktop](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-arch-installer.desktop) |
| Debian / Ubuntu / Mint | [spp-zu-tcraft-deb-installer.desktop](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-deb-installer.desktop) |
| anderes Linux | [spp-zu-tcraft-installer.desktop](https://github.com/LucyWolf/spp-zu-tcraft/releases/latest/download/spp-zu-tcraft-installer.desktop) |

Linux: `.desktop`-Datei herunterladen und doppelklicken (der Dateimanager fragt einmal, ob er sie ausführen darf).
Windows: SmartScreen warnt bei unsignierten Programmen – „Weitere Informationen → Trotzdem ausführen“.

**Updates und Sprache:** Das Zahnrad ⚙ sucht nach Updates und spielt sie ein (das Programm lädt die neue Version, prüft ihre Prüfsumme und startet neu). Die Sprache ist Englisch; Deutsch lässt sich dort umstellen.

**TextureCraft muss installiert sein.** Das Tool baut das Projekt über TextureCraft's eigene Kommandozeile, deshalb kann deine TextureCraft-Version das Ergebnis immer öffnen. TextureCraft wird selbst gefunden (AppImage in `~/Applications`, `~/Downloads` und ähnlichen Ordnern, Systempakete, Windows-Programmordner); sonst einmal über **Auswählen …** angeben.

## So funktioniert es

Painter speichert eine Maske nicht als Bild, sondern die **Schritte**, mit denen du sie gemalt hast: wo du mit der Polygon-Füllung geklickt hast (Dreieck, Vieleck, Teil oder UV-Insel), jeden Pinselstrich mit seinen Punkten, Pinselgröße und Kamera, und jeden Radierstrich. Das Tool spielt diese Schritte selbst auf die UVs ab, genauso wie Painter beim Öffnen der Datei:

1. Der Ebenenaufbau wird gelesen und in TextureCraft als Füllebenen nachgebaut, mit denselben Namen, derselben Reihenfolge, denselben Gruppen, Farben, Rauheits- und Metallwerten.
2. Jede Maske wird aus deinen Schritten ausgerechnet: die Form, die du gemalt hast, in ihrer eigenen Ebene, als bearbeitbare Bitmap-Maske. Pinselstriche werden gelegt wie in Painter: Jeder Tupfer sitzt auf dem Modell und erreicht, was entlang der Oberfläche in seiner Größe liegt, mit Symmetrie und dem Culling-Winkel des Pinsels (vom Strich abgewandte Flächen bleiben frei). Striche in der 3D- wie in der UV-Ansicht werden berücksichtigt.
3. TextureCraft rechnet das Projekt, und der Bericht zeigt je Texture Set, wie nah es an Painters Ergebnis ist.

Es gibt keine Rest-Ebene: Du bekommst deine Ebenen mit ihren Formen.

## Was übernommen wird

| Painter | TextureCraft |
|---|---|
| Füllebenen, Gruppen, Reihenfolge, Namen, Sichtbarkeit | ✓ genauso |
| einheitliche Farbe, Rauheit, Metall | ✓ als Werte in der Ebene |
| Masken: Polygon-Füllung, Pinsel- und Radierstriche, einfarbige Maskenfüllung, Tonwerte, Weichzeichnen, Abstand zum UV-Rand | ✓ als Bitmap-Masken, aus deinen Schritten nachgespielt |
| Mischmodi Normal / Multiplizieren / Überlagern, Deckkraft | ✓ |
| eingebettete Bilder (über die UVs oder aus einer Box projiziert) | ✓ als Bildfüllung, platziert wie in Painter; durchsichtige Stellen bleiben frei |
| Verwischen in Masken | ✓ Tupfer für Tupfer nachgespielt, wie Painter verwischt |
| Generatoren in Masken | nicht übernommen (steht im Bericht); die Form ist da, ohne diesen Effekt |
| Substance-Prozeduren / Smart Materials als Ebeneninhalt | Ebene und Maske sind da, der Kanal bleibt leer (steht im Bericht) |
| Höhe, Normal | als fertiges Bild in einer Relief-Ebene ganz unten |

Auflösung: „wie in Painter“ (Standard: jedes Set und jede UV-Kachel bekommt die Größe, die es dort hat, bis 8192) oder 1024, 2048, 4096 oder 8192 für alle Texture Sets. Masken werden immer in Painters eigener Auflösung gerechnet: bei kleinerer Wahl weich verkleinert, bei größerer weich vergrößert (8192 aus einem 4096-Projekt braucht so etwa ein Viertel der Zeit). TextureCraft hält alle Ebenen eines Sets im Grafikspeicher: Ein Set mit vielen Ebenen in 4096 kann mehr als 12 GB brauchen und scheitert dann mit „Not enough GPU memory“.

Arbeitsspeicher: Unter ⚙ stellst du ein, wie viel RAM das Rechnen der Masken brauchen darf (Standard 10 GB). Braucht ein Set mehr, wird es in Teilen gerechnet: gleiches Ergebnis, dauert länger.

Prozessorkerne: Die Masken rechnen standardmäßig auf allen Kernen bis auf zwei. Unter ⚙ kannst du weniger einstellen, damit der Rechner flüssig bleibt: langsamer, gleiches Ergebnis.

## Kommandozeile

```
spp-zu-tcraft projekt.spp [ziel.tcraft] [--aufloesung 0] [--speicher 10] [--kerne 0] [--texturecraft PFAD]
```

Aus dem Quellcode: `pip install -r requirements.txt`, dann `python -m spp_zu_tcraft`.

## Danke

Der Aufbau des Modells in einer `.spp` (`paint/scene.assbin`) folgt den Notizen von [SubCraft](https://github.com/Aalzard/subcraft) (MIT). Siehe [THIRD_PARTY.md](THIRD_PARTY.md).

Substance 3D Painter ist eine Marke von Adobe. Dieses Projekt gehört weder zu Adobe noch zu TextureCraft.

Lizenz: MIT
