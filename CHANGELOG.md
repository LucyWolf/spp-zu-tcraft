# Changelog

## 1.0.0

Erste Fassung / first release.

**Umwandeln mit Ebenen statt nur als Bild.** Masken stehen in Painter meist als Pinselstriche auf dem 3D-Modell und lassen sich außerhalb von Painter nicht genau nachspielen. Deshalb werden sie aus Painters fertigem Ergebnis zurückgerechnet: Je Pixel wird ermittelt, welche Farbebenen es in welchem Anteil erklären. Farbe und Rauheit werden dabei zusammen betrachtet, so stimmen auch Ebenen, deren Farbe verdeckt ist, deren Rauheit aber durchscheint.
*Masks are worked out backwards from Painter's finished result instead of replaying brush strokes, which is never exact outside Painter.*

**Rest-Ebene statt falscher Stellen.** TextureCraft rechnet das nachgebaute Projekt, das Ergebnis wird Pixel für Pixel mit Painter verglichen. Was abweicht (Substance-Prozeduren, Muster-Pinsel, projizierte Bilder), kommt maskiert in die oberste Ebene „Rest aus Substance“. Das Projekt sieht damit aus wie in Painter, ohne dass die übrigen Ebenen ihre Bearbeitbarkeit verlieren.
*Whatever still differs goes into a masked top layer, so the project looks like it did in Painter.*

**Kein FBX und kein Painter nötig.** Das Modell wird direkt aus der `.spp` gelesen (Aufbau nach SubCraft) und als OBJ an TextureCraft gegeben; Texture Sets bekommen ihre Painter-Namen.
*The mesh is read from the `.spp` itself.*

**Gebaut wird von TextureCraft selbst.** Das Tool steuert `texturecraft-cli` und schreibt die `.tcraft` nicht selbst. So passt die Datei immer zur installierten TextureCraft-Fassung. TextureCraft wird selbst gefunden, ein AppImage wird dafür einmal ausgepackt.
*The project is built through TextureCraft's own command line, so the file always matches your TextureCraft version.*

**Fenster und Kommandozeile, Deutsch und Englisch.** `.spp` hineinziehen, Umwandeln, speichern; danach ein Bericht je Texture Set.
*Drag-and-drop window with a report per texture set; German and English.*
