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

Painter stores masks mostly as brush strokes on the 3D model, plus procedurals that only Substance can compute. Replaying those outside Painter is never exact. Instead, the tool works backwards from Painter's **finished result**, which every `.spp` contains:

1. The layer stack is read and rebuilt in TextureCraft as fill layers with the same colours, roughness and metallic values.
2. For every pixel it works out which layers produce the finished colour and roughness, and to what degree. That becomes the **masks**, as editable bitmap masks.
3. TextureCraft renders the rebuilt project, and the tool compares it with Painter's result pixel by pixel.
4. Anything that still differs (Substance procedurals, patterned strokes, images that are projected or offset in Painter) is taken over as a finished image in a top layer, **“Rest from Substance”**, masked to exactly those spots. So the project looks the way it did in Painter, and everything else stays editable. Hide or delete that layer once you have rebuilt those parts yourself.

After converting, a report shows per texture set how much was rebuilt as real layers and what the rest layer covers.

## What is carried over

| Painter | TextureCraft |
|---|---|
| fill layers, groups, order, names, visibility | ✓ the same |
| uniform colour, roughness, metallic | ✓ as values in the layer |
| masks (brush strokes, fill masks, generators) | ✓ as bitmap masks, worked out from the result |
| blend modes Normal / Multiply / Overlay, opacity | ✓ |
| embedded images (UV-mapped) | ✓ as image fill |
| images that are projected or offset | as the image the way it lies on the mesh, or in the rest layer |
| Substance procedurals / smart materials, height, normal | as a finished image (rest layer, relief layer at the bottom) |
| paint layers, effects, filters | in the rest layer |

Resolution: 1024, 2048 (default) or 4096 for all texture sets, or “as in Painter” (each set and UV tile gets the size it has there, up to 4096). TextureCraft keeps every layer of a set in GPU memory: a set with many layers at 4096 can need more than 12 GB and then fails with “Not enough GPU memory”.

## Command line

```
spp-zu-tcraft project.spp [target.tcraft] [--resolution 2048] [--texturecraft PATH]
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

Painter speichert Masken meist als Pinselstriche auf dem 3D-Modell, dazu Prozeduren, die nur Substance berechnen kann. Das außerhalb von Painter nachzuspielen, wird nie genau. Stattdessen rechnet das Tool vom **fertigen Ergebnis** rückwärts, das in jeder `.spp` steckt:

1. Der Ebenenaufbau wird gelesen und in TextureCraft als Füllebenen mit denselben Farben, Rauheits- und Metallwerten nachgebaut.
2. Für jedes Pixel wird ausgerechnet, welche Ebenen die fertige Farbe und Rauheit ergeben, und zu welchem Anteil. Daraus werden die **Masken**, als bearbeitbare Bitmap-Masken.
3. TextureCraft rechnet das nachgebaute Projekt, und das Tool vergleicht es Pixel für Pixel mit Painters Ergebnis.
4. Was dann noch abweicht (Substance-Prozeduren, Pinselstriche mit Mustern, in Painter projizierte oder verschobene Bilder), kommt als fertiges Bild in eine oberste Ebene **„Rest aus Substance“**, maskiert auf genau diese Stellen. So sieht das Projekt aus wie in Painter, und alles andere bleibt bearbeitbar. Die Ebene ausblenden oder löschen, sobald du diese Stellen selbst nachgebaut hast.

Nach dem Umwandeln zeigt ein Bericht je Texture Set, wie viel als echte Ebenen nachgebaut ist und was die Rest-Ebene übernimmt.

## Was übernommen wird

| Painter | TextureCraft |
|---|---|
| Füllebenen, Gruppen, Reihenfolge, Namen, Sichtbarkeit | ✓ genauso |
| einheitliche Farbe, Rauheit, Metall | ✓ als Werte in der Ebene |
| Masken (Pinselstriche, Füllmasken, Generatoren) | ✓ als Bitmap-Masken, aus dem Ergebnis berechnet |
| Mischmodi Normal / Multiplizieren / Überlagern, Deckkraft | ✓ |
| eingebettete Bilder (über UVs) | ✓ als Bildfüllung |
| projizierte oder verschobene Bilder | so, wie das Bild auf dem Modell liegt, oder in der Rest-Ebene |
| Substance-Prozeduren / Smart Materials, Höhe, Normal | als fertiges Bild (Rest-Ebene, Relief-Ebene ganz unten) |
| Malebenen, Effekte, Filter | in der Rest-Ebene |

Auflösung: 1024, 2048 (Standard) oder 4096 für alle Texture Sets, oder „wie in Painter“ (jedes Set und jede UV-Kachel bekommt die Größe, die es dort hat, bis 4096). TextureCraft hält alle Ebenen eines Sets im Grafikspeicher: Ein Set mit vielen Ebenen in 4096 kann mehr als 12 GB brauchen und scheitert dann mit „Not enough GPU memory“.

## Kommandozeile

```
spp-zu-tcraft projekt.spp [ziel.tcraft] [--aufloesung 2048] [--texturecraft PFAD]
```

Aus dem Quellcode: `pip install -r requirements.txt`, dann `python -m spp_zu_tcraft`.

## Danke

Der Aufbau des Modells in einer `.spp` (`paint/scene.assbin`) folgt den Notizen von [SubCraft](https://github.com/Aalzard/subcraft) (MIT). Siehe [THIRD_PARTY.md](THIRD_PARTY.md).

Substance 3D Painter ist eine Marke von Adobe. Dieses Projekt gehört weder zu Adobe noch zu TextureCraft.

Lizenz: MIT
