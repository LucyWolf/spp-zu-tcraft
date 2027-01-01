# Changelog

## 1.0.31

**Keine Bild-Ebene „Ausgleich aus Substance“ mehr.** 1.0.30 legte alles, was nach dem Abgleich noch von Painter abwich, als fertiges Bild in eine oberste Ebene. Die ließ sich nicht bemalen und passte nicht zum Ziel, die Ebenen so zu übernehmen, wie sie in Painter angelegt sind. Der Abgleich richtet jetzt nur noch die Masken der vorhandenen Ebenen. Was sich so nicht richten lässt, bleibt wie nachgebaut.
*The "Compensation from Substance" image layer is gone: it could not be painted on. Matching now only corrects the masks of the existing layers.*

## 1.0.30

**Abgleich mit Painters fertigem Bild.** Nicht alles in einer .spp lässt sich nachbauen: Painter zeigte zum Beispiel weiße Pinselflecken auf einer Stirn nicht, obwohl sie in den gespeicherten Strichen stehen, und Farbauswahl-Masken, Prozedurale oder Muster fehlen in TextureCraft ganz. Jede .spp enthält aber Painters fertiges Bild. Nach dem Nachbau vergleicht das Tool jetzt jede Stelle damit. Wo eine Farbe falsch ist, sucht es die einfarbige Ebene, deren Farbe dort in Painter zu sehen ist, öffnet deren Maske an dieser Stelle und schließt die deckenden Ebenen darüber. Die Ebenen bleiben dadurch bearbeitbar. Was danach noch abweicht, kommt als fertiges Bild in eine oberste Ebene „Ausgleich aus Substance“, nur an diesen Stellen. In einem Testprojekt stieg der Körper von 87 % auf fast 100 % wie in Painter, die Haare von 55 % auf 100 %. Der Bericht nennt beide Werte. Abschaltbar in den Einstellungen oder mit `--kein-abgleich`.
*New: after rebuilding, masks are matched against Painter's embedded final image; uniform-colour layers are opened or closed where needed, and whatever still differs goes into a top layer "Compensation from Substance". Can be turned off in the settings or with `--no-match`.*

Damit das auch bei 4096 in den Speicher passt: TextureCraft hält jedes eingespielte Bild in voller Größe, auch nachdem seine Ebene entfernt wurde. Bilder von Masken, die der Abgleich ersetzt, werden deshalb wieder freigegeben. Die Ausgleichsebene enthält nur den Ausschnitt, in dem sie wirkt, und nur die Kanäle, die dort abweichen. Abweichungen von höchstens 2 Pixeln Breite (Kanten, die beide Programme verschieden filtern) bekommen kein Bild.
*To fit at 4096: images of replaced masks are released in TextureCraft, and the compensation layer only holds the cropped area and the channels that differ. Lines up to 2 pixels wide (edge filtering) are left out.*

## 1.0.29

**Dreiecksmuster an Lippen, Nase und Augen.** Mit Painters Polygon-Füllwerkzeug kann man über das Modell ziehen statt einzeln zu klicken; gefüllt wird alles, worüber der Zeiger fährt. In der Datei stehen aber nur die einzelnen Mausereignisse, ein Punkt alle paar Millimeter. Das Tool füllte nur die Dreiecke unter diesen Punkten, dazwischen blieben Lücken, durch die die Ebene darunter schaute: schwarz-weiße oder rote Dreiecke. Jetzt wird die Strecke zwischen zwei Punkten derselben Ziehbewegung mitgefüllt. Im Testprojekt sank die Abweichung beim Körper um 2 %, rund um Nase und Ohren um 38 %.
*Polygon fill drags now fill the faces between the stored mouse positions; this removes triangle patterns.*

**Kurz aufgezogene Rechtecke füllten nichts.** Ein mit dem Rechteck-Modus kaum bewegter Klick ergab ein Rechteck ohne Fläche und damit keine Auswahl. Painter füllt dann die Fläche unter dem Zeiger, das Tool jetzt auch.
*Near-zero rectangle selections act like a click.*

**Füllen mit Symmetrie in der UV-Ansicht** spiegelte noch in der Textur statt am Modell, derselbe Fehler wie bei den Pinselstrichen vor 1.0.27.
*Polygon fill with symmetry in the UV view is mirrored on the model.*

## 1.0.28

**Ebenen mit anderem Mischmodus kamen als „Normal“ an.** Das Tool kannte nur einen Teil von Painters Mischmodi, alle anderen wurden zu „Normal“ und meldeten einen unbekannten Modus. Dazu fehlten Sättigung, Farbe, Wert, Tönung, Teilen und Abziehen in allen Varianten. Jetzt wird die vollständige Tabelle übernommen, gemessen vom Projekt spp-to-pawpaint. Nur Painters drei Normal-Map-Kombinationen haben in TextureCraft kein Gegenstück und melden sich weiter.
*All Painter blend modes are now mapped (table measured by spp-to-pawpaint); only the three normal-map combine modes have no TextureCraft counterpart.*

**Leuchtende Stellen gingen verloren.** Painters Emissive-Kanal wurde nicht gelesen. Jetzt bekommt ein Set den Kanal, sobald eine Ebene darauf malt, und Farben, Bilder und Masken werden wie bei der Grundfarbe übernommen.
*The emissive channel is now transferred; sets get it when a layer uses it.*

**Kurze gerade Linien in der UV-Ansicht waren haarfein.** Eine mit Shift gezogene Linie aus zwei Punkten nahm ihre Breite von der einen Fläche unter dem ersten Punkt. War die winzig, wurde die ganze Linie fast unsichtbar. Jetzt zählt der Mittelwert entlang des Strichs. In einem Testprojekt sank die Abweichung beim Körper um 3 %.
*Straight UV-view lines take their width from the median along the stroke instead of the first face.*

**Malebenen ohne übernommenen Kanal kosteten Zeit.** Schritte, die nur auf Kanäle malen, die TextureCraft nicht bekommt, etwa nur Umgebungsverdeckung, wurden trotzdem nachgerechnet. Jetzt werden sie übersprungen.
*Paint steps that only touch channels which are not converted are skipped.*

**Große weiche Pinsel konnten den Speicher sprengen.** Ein großer Pinsel mit vielen Tupfern sammelte bei 4096 jeden Treffer einzeln, bevor er zusammengefasst wurde. Im schlimmsten Fall waren das über 60 GB. Jetzt wird laufend zusammengefasst, das Ergebnis ist pixelgleich. Die Suche, welche Punkte ein Tupfer trifft, prüft außerdem nur noch eine Kugel statt eines Würfels um den Tupfer und ist dadurch etwa doppelt so schnell.
*Brush hits are merged while they are collected (large soft brushes no longer exhaust memory at 4096); the dab reach search is about twice as fast.*

## 1.0.27

**Symmetrie beim Malen in der UV-Ansicht landete an falschen Stellen.** Wer in Painters UV-Ansicht mit Symmetrie malt, bekommt die Kopie auf der Gegenseite des Modells. Das Tool spiegelte stattdessen in der Textur links gegen rechts. Die Gegenseite liegt in der Textur aber meist ganz woanders, die Kopie landete so mitten auf fremden Flächen: schwarze Linien quer über den Bauch, Flecken, wo keine hingehören. Jetzt wird jeder Punkt eines solchen Strichs aufs Modell gelegt, dort gespiegelt und wieder in die Textur zurückgerechnet. In einem Testprojekt sank die Abweichung zu Painter beim Körper um 43 %, bei den Haaren um 23 %, in einem anderen bei einem Ohren-Set um 84 %.
*Symmetry for strokes painted in the UV view is now mirrored on the model, as Painter does, instead of left to right in the texture.*

## 1.0.26

**Malebenen kamen leer an.** Projekte, in denen direkt auf Malebenen gemalt wurde statt mit Füllebenen und Masken, verloren alles Gemalte: Das Tool übernahm nur Masken, nicht den Inhalt einer Malebene. Sets mit Tausenden Strichen wichen dadurch um ein Drittel von Painter ab. Jetzt spielt das Tool die Malschritte einer Malebene nach (Pinsel, Radierer, Verwischen, Füllen) und legt Deckung und Farben in eine Ebene. Malt eine Ebene mit einer Farbe, bleibt es eine einfarbige Füllung; mit mehreren Farben wird daraus ein Bild.
*Content painted directly on paint layers is now transferred (brush, eraser, smudge, fill); before, only masks were.*

**Sets brachen mit „Bildformat nicht unterstützt“ ab.** Ältere Painter-Dateien speichern Bilder auch als Graustufen (8, 16 und 32 Bit), als 16- und 32-Bit-Farbbilder und als JPEG 2000. Das Tool kannte nur zwei Formate, ein ganzes Set fiel dann weg. Jetzt liest es alle diese Formate.
*Grayscale, 16/32-bit and JPEG 2000 images in .spp files are now read; sets using them no longer fail.*

**Speicher lief bei großen Projekten voll.** TextureCraft hält jedes hochgeladene Bild als Fließkomma-Bild im Speicher, eine 4096er-Maske braucht dort rund 250 MB, auch wenn nur ein Fleck darin gemalt ist. Bei Hunderten Masken stürzte die Umwandlung ab. Jetzt werden Masken und gelegte Bilder auf den Bereich zugeschnitten, in dem etwas ist, und genau an ihre Stelle gelegt. Gleiche Masken teilen sich ein Bild, ganz weiße brauchen keins. Painters Vergleichsbilder werden nach jedem Set freigegeben statt bis zum Schluss aufgehoben. Ein Testprojekt mit 15 Sets in 4096, das vorher abstürzte, läuft damit durch, das Ergebnis ist unverändert. Sets, deren Masken fast die ganze Textur bedecken, brauchen in TextureCraft weiter viel Speicher.
*Masks and placed images are cropped to their content before upload, identical masks are shared and comparison images are freed per set; this keeps large 4096 projects from running out of memory.*

**Gerade Pinselstriche rechneten lange.** Ein Strich suchte seine Pixel in der ganzen Textur statt nur in seinem Umfeld. Eine Malebene mit 2.500 Strichen brauchte dadurch drei Minuten, jetzt sind es neun Sekunden.
*Brush strokes only look at pixels near them; paint layers with many strokes compute about 20× faster.*

**Verweis auf eine Ebene wurde nicht gefunden.** Manche Dateien verweisen auf eine andere Ebene mit einer zusätzlichen Nummer. Das Tool fand die Ebene dann nicht und meldete fehlende Quellen.
*Layer references stored with an extra index are now resolved.*

## 1.0.25

**Dreieckige Löcher bei übereinanderliegenden UVs.** Liegen mehrere Teile an derselben Stelle der Textur, etwa zwei Kopien eines Teils an verschiedenen Stellen des Modells, malt Painter auf jede Kopie. Das Tool ordnete jedem Pixel aber nur wenige Flächen zu: Wurde eine Fläche von einer anderen teilweise überdeckt, verlor sie dort ihre Pixel. Die Maske bekam dadurch ein Schachbrett aus schwarzen und weißen Dreiecken. Jetzt bekommt jede Fläche ihre fehlenden Pixel zurück, sofern sie im Raum woanders liegt als die schon vorhandenen. Gefaltete Flächen, die fast an derselben Stelle liegen, zählen nur einmal, sonst würde der Speicher knapp. Im Testprojekt sank die Abweichung der Maske beim betroffenen Set von 65 % auf 9 %.
*Faces sharing UV space with other faces (e.g. copies of a part) no longer lose their pixels; this removes checkerboard triangle holes.*

**Weiche Pinsel malten mit harter Kante.** Malen und Radieren ignorierten die Pinselspitze, jeder Tupfer deckte bis zum Rand voll. Painter blendet bei einer weichen Spitze zum Rand hin aus, und die dicht liegenden Tupfer eines Strichs addieren sich: Ein weicher Strich ist in der Mitte voll und nur am Rand weich. Jetzt rechnet das Tool beides so. Symmetrie-Kopien zählen dabei getrennt, damit ein Tupfer auf der Spiegelachse nicht doppelt deckt. Harte Pinsel bleiben wie bisher. Im Testprojekt sank die Abweichung beim Körper um 23 %, insgesamt um gut 1,5 %.
*Soft brush tips are now honoured for painting and erasing, with dab coverage building up along a stroke as in Painter.*

## 1.0.24

**Rechteck-Füllung ließ dreieckige Löcher.** Painters Polygon-Füllung mit Rechteck wählt alle Dreiecke im Rechteck, auch die verdeckten und die von der Kamera abgewandten. Das Tool nahm nur die sichtbaren. Hinter Fell und in Falten blieben dadurch einzelne Dreiecke ungefüllt, sie stachen als helle Splitter heraus. Im Testprojekt sank die Abweichung zu Painter bei einem Schwanz-Set um 84 %.
*Rectangle polygon fills now select every triangle inside the rectangle, including hidden and back-facing ones, as Painter does; this removes triangular holes.*

**Pinsel malte durch andere Teile hindurch.** Ging ein Strich in Painter über ein anderes Texture Set, etwa über das Auge, landete der Tupfer dort. Das Tool kannte nur die Flächen des eigenen Sets und malte auf das, was dahinter lag: ein Strich mitten auf dem Bein, den es in Painter nicht gibt. Jetzt zählt ein anderes Set, wenn es beim Malen sichtbar war. Die Datei sagt das nicht, die Striche verraten es: Ein Set, das über alle Striche selten und weit vor dem Stift liegt, war zu sehen. Teile, die einander umhüllen, etwa austauschbare Schwänze, waren dagegen ausgeblendet.
*Strokes that crossed another texture set in Painter (e.g. an eye in front of the body) no longer paint through it. Which sets were visible is inferred from the strokes themselves.*

## 1.0.23

**8192-Warnung sagt jetzt, wann TextureCraft gar nicht lädt.** Mit einer Grafikkarte unter 24 GB kann TextureCraft große Sets mit vielen Ebenen in 8192 nicht laden: jede Ebene braucht dort je Kanal rund 256 MB Grafikspeicher, ein Set mit 16 Ebenen schnell über 20 GB. Das steht jetzt mit in der Warnung unter der Auswahl.
*The 8192 warning now says that TextureCraft cannot load large sets at 8192 on graphics cards with less than 24 GB.*

## 1.0.22

**Warnung bei 8192.** Wer 8192 wählt, sieht jetzt direkt unter der Auswahl, was das kostet: Die Umwandlung dauert ein Vielfaches, TextureCraft braucht viermal so viel Grafikspeicher wie bei 4096 und lädt entsprechend lange. Mehr Feinheit als in Painter bringt es nicht.
*Choosing 8192 now shows a warning about conversion time, GPU memory and loading time.*

## 1.0.21

**8192 aus einem 4096-Projekt etwa viermal schneller.** Die Masken wurden in der gewählten Auflösung gerechnet, wenn sie größer war als in Painter. Bei 8192 sind das viermal so viele Pixel wie bei 4096, eine Umwandlung dauerte dadurch über zwei Stunden. Feiner als in Painter steckt in der Datei aber nichts. Jetzt rechnet das Tool die Masken immer in Painters Auflösung und vergrößert sie danach weich auf die gewählte. Die Kanten werden dabei einen Hauch weicher als bei voll gerechneten 8192.
*Masks are always computed at Painter's resolution and scaled up smoothly when a larger output is chosen: 8192 from a 4096 project takes about a quarter of the time.*

## 1.0.20

**Zahl der Prozessorkerne einstellbar.** Seit 1.0.17 rechnen die Masken auf allen Kernen bis auf zwei. Wer nebenher arbeiten will oder einen schwächeren Rechner hat, stellt unter ⚙ „Prozessorkerne zum Rechnen“ weniger ein (Kommandozeile: `--kerne`). „Automatisch“ bleibt der Standard. Weniger Kerne rechnen langsamer, das Ergebnis ist dasselbe.
*CPU cores for computing are adjustable under ⚙ (`--cores`); automatic (all but two) stays the default.*

## 1.0.19

**Verwischen fiel beim Rechnen in Streifen ganz weg.** Braucht ein Set mehr Speicher als eingestellt (Standard 10 GB), rechnet das Tool es in Streifen. Erreichte dabei ein Verwisch-Tupfer im aktuellen Streifen keinen einzigen Punkt, brach der ganze Verwisch-Schritt der Ebene ab („mask step Smudge failed: attempt to get argmin of an empty sequence“). Die Maske blieb dann unverwischt, an Fellkanten sah man das als Zacken und Kerben. Jetzt wird so ein Tupfer übersprungen. In Streifen und am Stück gerechnet weicht im Testprojekt nur noch eine Maske an 568 Pixeln am Streifenrand leicht ab.
*Smudge no longer fails as a whole when a set is computed in strips and a dab reaches nothing in the current strip; such dabs are skipped.*

## 1.0.18

**Pinselstriche schneller: Stelle unter dem Stift gezielter gesucht.** Für jeden Punkt eines Strichs wurden bisher alle Dreiecke des Modells darauf geprüft, ob sie unter dem Stift liegen. Jetzt sucht das Tool einmal je Strich die Dreiecke im Bereich des Strichs heraus und prüft nur diese. Dazu merkt es sich mehr Pinselgrößen und Kameraansichten, statt sie beim Rechnen auf mehreren Kernen ständig neu aufzubauen. Ergebnis bitgenau gleich; im Testprojekt in 4096 der Körper 427 → 304 s (gemessen, während der Rechner noch etwas anderes rechnete).
*Brush strokes look up the surface under the pen only among triangles near the stroke, and more brush sizes and camera views stay cached. Same result bit for bit, about 30 % faster on paint-heavy sets.*

## 1.0.17

**Masken rechnen auf mehreren Kernen, gut doppelt so schnell.** Das Nachbauen der Masken lief bisher auf einem einzigen Prozessorkern, der Rest des Rechners wartete. Jetzt rechnen Pinselstriche und Verwischen auf allen Kernen bis auf zwei; die zwei bleiben frei, damit der Rechner bedienbar bleibt. Was der Reihe nach passieren muss, weil ein Tupfer auf dem vorigen aufbaut, bleibt der Reihe nach. Das Ergebnis ist bitgenau dasselbe. Im Testprojekt in 4096: ein Schwanz mit viel Verwischen 738 → 246 s, der Körper 718 → 427 s.
*Mask reconstruction runs on all CPU cores but two (previously one). Same result bit for bit; in the test project the slowest sets got 1.7–3× faster.*

**Ein Randwert wird einmal statt bei jedem Strich gerechnet.** Für den weichen Pinselrand wurden bei jedem Strich alle Pixel des Sets sortiert, bei 4096 Millionen Werte.
*The soft-edge width is computed once per set instead of once per stroke.*

## 1.0.16

**Masken in Painters Auflösung statt immer 2048.** Die Masken wurden bisher höchstens in 2048 gerechnet und für 4096 hochskaliert. Kanten wurden dadurch treppig, jede Stufe zwei Pixel groß. Jetzt rechnet das Tool sie so fein, wie Painter das Set hat, und verkleinert sie bei kleinerer Wahl gemittelt. Im Testprojekt in 4096 sank die Abweichung zu Painter beim Körper um 35 %, bei Ohren und Schwänzen um 10–50 %.
*Masks are computed at Painter's own resolution (no longer capped at 2048 and scaled up), so edges at 4096 are no longer stair-stepped.*

**Weiche Pinselkanten.** Ein Tupfer galt an einer Stelle bisher als ganz drin oder ganz draußen. Jetzt hat sein Rand einen Übergang über ein Pixel, wie in Painter.
*Brush dabs get a one-pixel soft edge as in Painter instead of a hard cut.*

**Speichergrenze einstellbar, Standard 10 GB.** Unter ⚙ steht, wie viel Arbeitsspeicher das Rechnen der Masken brauchen darf (Kommandozeile: `--speicher`). Braucht ein Set mehr, wird es in Streifen gerechnet: gleiches Ergebnis, dauert länger. Einzige Ausnahme: Verwischen zieht Farbe entlang des ganzen Strichs und kann an einer Streifengrenze leicht anders ausfallen. Außerdem braucht der Aufbau selbst bei 4096 rund 5 GB weniger als vorher.
*Memory limit under ⚙ (default 10 GB, `--memory`). Sets that need more are computed in strips: same result, takes longer.*

**Auflösung „wie in Painter“ ist Standard, 8192 wählbar.** Bisher war 2048 voreingestellt, auch wenn das Projekt in Painter 4096 hat.
*“As in Painter” is now the default resolution; 8192 can be chosen.*

**Eingebettete Bilder bilinear ausgelesen.** Bilder in Füllungen wurden Pixel für Pixel ohne Zwischenwerte gelesen; Painter mischt zwischen den Nachbarpixeln. Bei 4096 fiel das an feinen Mustern (etwa Iris-Fasern) auf.
*Images in fills are sampled bilinearly as in Painter.*

## 1.0.15

**Fellkanten: Tupfer neben dem Modell richtig ausgerichtet.** Seit 1.0.14 malen Tupfer weiter, deren Pinselmitte neben dem Modell liegt. Sie zeigten dabei zur Kamera und reichten dadurch über die Kante hinaus, an anderen Stellen nicht weit genug: An Sockenkanten blieben Schlitze, am Innenbein malte Weiß über Schwarz. Jetzt behalten sie die Ausrichtung des letzten Treffers. An der Sockenkante im Testprojekt fehlt damit praktisch nichts mehr; die Abweichung beim Körper sank gegenüber 1.0.13 um gut ein Fünftel.
*Dabs whose centre misses the model now keep the orientation of the last hit instead of facing the camera. Fur edges close properly and nothing spills over.*

## 1.0.14

**Große Pinselstriche ließen am Rand Lücken.** Fährt man mit einem großen Pinsel an einer Kante entlang, liegt die Mitte des Pinsels oft neben dem Modell, nur sein Rand berührt es. Painter malt dann trotzdem: Der Tupfer hängt so tief im Raum wie der letzte Treffer und färbt, was in seiner Reichweite liegt. Das Tool warf solche Stiftpunkte bisher weg. An Fellkanten, etwa oben an Socken, fehlten dadurch keilförmige Stücke. Jetzt werden auch diese Tupfer gesetzt, wie in Painter nur nach einem ersten Treffer im Strich. Im Testprojekt sank die Abweichung beim Körper um rund 10 %, an den Sockenkanten fehlt statt 613 nur noch etwa ein Fünftel.
*Brush dabs whose centre misses the model (large brush along an edge) are now painted at the depth of the last hit, as in Painter, instead of being dropped. This closes wedge-shaped gaps at fur edges.*

## 1.0.13

**Verwischen mit der eingestellten Pinselspitze.** Painters Spitzen-Generator „shape“ hat eine Auswahl für die Form (Scheibe, Paraboloid, Gauß, Dorn, Kegel …). Welche Zahl welche Form ist, steht im Generator, den Painter in die Projektdatei einbettet. Das Tool nahm bisher immer eine breite runde Spitze. Ein Gauß-Pinsel verwischt aber nur schmal um die Mitte; mit der breiten Spitze wurden aus feinen Fell-Spitzen breite Lappen. Jetzt gilt die eingestellte Form.
*Smudging uses the brush tip shape set in Painter (disc, paraboloid, Gaussian, thorn, cone) instead of always a broad round tip.*

## 1.0.12

**Striche malten über ihr Ende hinaus.** Painters „Lazy Mouse“ lässt den Pinsel an einer Schnur hinter dem Stift herlaufen; am Ende eines Strichs bleibt er um diese Länge zurück. Das Tool malte bis zum letzten Stiftpunkt. Rutschte der Stift am Ende über eine Kante (etwa vom Mund auf die Nase), entstanden Flecken, die es in Painter nie gab. Jetzt läuft der Pinsel an der Schnur wie in Painter, in der 3D- wie in der UV-Ansicht. Im Testprojekt stieg der Körper auf 99,7 %, mehrere Ohren-Sets von 96–99 % auf über 99 %.
*Painter's lazy mouse is now applied: the brush trails the pen and stops short of the stroke's end, as in Painter.*

**Verwischen in Masken.** Verwisch-Schritte wurden bisher ausgelassen. Jetzt werden sie nachgespielt: Tupfer für Tupfer zieht jeder das herüber, was unter dem vorigen lag, mit Pinselform, Abstand und Stärke aus der Datei.
*Smudge steps in masks are replayed dab by dab instead of being left out.*

## 1.0.11

**Pinselstriche malten weit daneben.** Ein Strich wurde bisher als Scheibe auf das Bild der gespeicherten Kamera gelegt und färbte alles, was die Kamera dort sah. Painter malt anders: Jeder Tupfer sitzt auf der Stelle des Modells unter dem Stift und erreicht, was entlang der Oberfläche in seiner Größe liegt, egal was die Kamera sieht. Bei Strichen mit der Kamera nah am oder im Modell (etwa im Mund) wurde die Scheibe riesig und färbte ganze andere Körperteile. Jetzt werden die Tupfer wie in Painter gelegt; der Culling-Winkel des Pinsels gilt gegen die Richtung des Tupfers, die Symmetrie folgt der gespeicherten Spiegel-Matrix. Im Testprojekt stieg der Körper von 73 % auf 98 % wie in Painter.
*Brush strokes are laid as Painter lays them: dabs on the model, reaching along the surface, instead of a disc on the camera image that painted unrelated body parts.*

**Pinselgröße bei kleinen Texture Sets.** Die Pinselgröße wurde auf die Größe des jeweiligen Texture Sets bezogen. Painter bezieht sie auf die ganze Szene, die es auf Radius 1 bringt. Bei Schwänzen, Ohren und anderen kleinen Teilen waren Striche dadurch zu schmal, bei großen zu breit.
*Brush size now relates to the whole scene as in Painter, not to the texture set's own size.*

Die Regeln, wie Painter Tupfer legt, stammen aus Messungen im TextureCraft-Projekt (siehe THIRD_PARTY.md).
*The dab rules come from measurements in the TextureCraft project (see THIRD_PARTY.md).*

## 1.0.10

**Masken aus deinen Malschritten statt zurückgerechnet, keine Rest-Ebene mehr.** Bisher wurden Masken aus Painters fertigem Bild erraten. Was nicht passte, landete in einer Rest-Ebene, die einfach das fertige Bild enthielt. Damit sah das Projekt zwar aus wie in Painter, aber die Ebenen hatten nicht die Formen, die du gemalt hast, und weiterarbeiten ließ sich daran kaum. Painter speichert eine Maske als Folge von Schritten: Polygon-Füllklicks (Dreieck, Vieleck, Teil, UV-Insel), Pinsel- und Radierstriche mit Punkten, Größe und Kamera, Maskenfüllungen, Tonwerte, Weichzeichnen und Abstand zum UV-Rand. Diese Schritte werden jetzt nachgespielt, wie Painter es beim Öffnen tut. Dabei gelten Symmetrie, Rückseiten (Painter malt nicht auf Flächen, die man von hinten sieht) und Verdeckung. Jede Ebene bekommt so ihre eigene gemalte Form als Bitmap-Maske, die Rest-Ebene fällt weg.
*Masks are replayed from the steps you painted them with (fills, brush and eraser strokes, levels, blur …) instead of being guessed from the result; there is no rest layer any more.*

**Eingebettete Bilder liegen dort, wo Painter sie zeigt.** Ein Bild in einer Füllebene ging bisher ungeschoben über die ganze UV-Fläche, und durchsichtige Stellen wurden in TextureCraft schwarz. Ein Tattoo-Bild machte so ein ganzes Set schwarz. Jetzt wird das Bild wie in Painter platziert: über die UVs mit Skalierung, Verschiebung und ohne Wiederholung, oder mit Painters Ebenen-Projektion aus einer Box (Lage, Drehung, Größe, nur zur Box gewandte Flächen). Wo das Bild durchsichtig ist, liegt die Ebene nicht.
*Embedded images are placed as in Painter (UV scale/offset, planar projection); their transparency becomes the layer's mask.*

**Pinsel mit Substance-Muster.** Ein Strich, dessen Farbe eine Substance-Prozedur liefert (z. B. ein Fell-Pinsel), lässt sich außerhalb von Painter nicht nachrechnen. Als volle Fläche deckte er ganze Teile zu. Diese Striche fehlen jetzt und stehen im Bericht.
*Strokes painted with a Substance procedural (e.g. a fur brush) are left out and named in the report instead of covering everything.*

**Farben aus Paletten-Ebenen.** Verweist eine Ebene auf die Farbe einer anderen (Painters Referenz-Quelle, z. B. aus einer Farbpalette), wird diese Farbe samt Tonwerten übernommen, statt den Kanal leer zu lassen.
*Colours referenced from palette layers are carried over.*

## 1.0.9

**Rest-Ebene enthielt die ganze Textur.** Das Bild der Ebene „Rest aus Substance“ war Painters komplettes Endergebnis; erst die Maske schnitt es auf die Rest-Stellen zu. Im Bild stand dadurch auch alles, was längst als echte Ebene nachgebaut ist – verwirrend und beim Bearbeiten oder Abschalten der Maske falsch. Jetzt enthält das Bild nur noch die Stellen, die die Rest-Ebene übernimmt (mit 2 Pixeln Rand); der Rest ist durchsichtig. Das Aussehen ändert sich nicht.
*The rest layer's image now only contains the areas it takes over, not the whole texture.*

## 1.0.8

**Durchsichtige Teile aus einem eigenen Alpha-Kanal.** Manche Projekte steuern die Durchsichtigkeit (z. B. von Linsen über den Augen) nicht über Painters Deckkraft-Kanal, sondern über einen eigenen Kanal „Alpha“ oder „Opacity“, den erst der Shader im Spiel auswertet. Das Tool übernahm ihn nicht, die Teile waren in TextureCraft undurchsichtig. Jetzt wird er zum Deckkraft-Kanal des Sets, als oberste Ebene „Deckkraft aus Substance“.
*A custom Painter channel named “Alpha”/“Opacity” becomes the opacity channel in TextureCraft (top layer “Opacity from Substance”).*

## 1.0.7

**„Not enough GPU memory“ nach dem Umwandeln.** Seit 1.0.6 war „wie in Painter“ der Standard. TextureCraft hält aber alle Ebenen eines Sets im Grafikspeicher, anders als Painter. Ein Set mit 76 Ebenen und zwei 4096er-Kacheln brauchte so mehr als 12 GB und ließ sich nicht mehr anzeigen. Standard ist wieder 2048 für alle Sets. „Wie in Painter“ bleibt wählbar und ist als speicherhungrig gekennzeichnet.
*Default resolution is 2048 again; “as in Painter” stays available but can exceed GPU memory in TextureCraft.*

## 1.0.6

**Auflösung wie in Painter.** Das Tool nahm für jedes Texture Set dieselbe Auflösung (Standard 2048), auch wenn ein Set in Painter 4096 hat oder eine einzelne UV-Kachel kleiner gestellt ist. Neuer Standard ist „wie in Painter“: Jedes Set und jede abweichende Kachel bekommt die Größe, die sie dort hat (bis 4096; größer wird für die Rückrechnung im Speicher zu schwer und wird im Bericht genannt). Die festen Größen 1024/2048/4096 lassen sich weiter wählen.
*New default resolution “as in Painter”: each texture set and UV tile gets its Painter size (up to 4096).*

**Kanäle in 16 oder 32 Bit wurden falsch gelesen.** Painter kann jeden Kanal auch als 16-Bit- oder Gleitkomma-Bild speichern. Das Tool las Farbe, Rauheit und Metall immer als 8 Bit und Höhe/Normal immer als 16-Bit-Gleitkomma – bei anderen Formaten kamen still falsche Werte heraus. Jetzt wird Painters Formatangabe ausgewertet.
*Channels stored as 16-bit or floating point in Painter are now read correctly.*

**Materialnamen mit `#` oder Leerzeichen am Rand.** Die Namen gingen unverändert in die Modelldatei, in der `#` einen Kommentar einleitet. So ein Set fand das Tool in TextureCraft nicht wieder und übernahm es nur als fertiges Bild. Jetzt stehen dort neutrale Namen, die Sets werden danach auf Painters Namen umbenannt.
*Material names containing “#” or surrounding spaces no longer break a texture set.*

**Kleinere Fehler.** Nicht quadratische Sets ließen das Einlesen von Höhe/Normal abstürzen; ein unerwarteter Eintrag in Painters Zwischenspeicher brach das Lesen ab. Der Bericht listet die Sets jetzt in Painters Reihenfolge.
*Non-square sets and unexpected cache entries no longer crash; the report follows Painter's set order.*

## 1.0.5

**Rauheit dort, wo Painter keine hat.** Wo keine Ebene Rauheit oder Metall setzt – oder ein Texture Set diese Kanäle gar nicht hat –, rechnet Painters Shader mit festen Standardwerten: Rauheit 0,3, Metall 0. Das Tool übernahm dort 0 bzw. TextureCraft's eigene 0,5, deshalb wirkten z. B. glänzende schwarze Linsen matt. Jetzt liegt ganz unten eine Ebene „Grundwerte aus Substance“ mit diesen Werten, und der Vergleich rechnet mit Painters Standard. Bei einem Testprojekt musste die Rest-Ebene ein Linsen-Set dadurch nicht mehr ganz abdecken.
*Where no Painter layer sets roughness or metallic, Painter's own defaults (0.3 / 0) are used, in a bottom layer “Defaults from Substance”.*

## 1.0.4

**Leere Stellen kamen schwarz an.** Wo in Painter keine Ebene eine Farbe setzt, ist Painters gespeichertes Farbbild durchsichtig (Alpha 0), und Painter zeigt dort sein helles Standardmaterial. Das Tool las nur die Farbe darunter – Schwarz – und baute dafür schwarze Masken oder legte die Stellen in die Rest-Ebene. Jetzt bleiben diese Stellen leer, TextureCraft zeigt dort wie Painter sein Standardmaterial. Bei einem Testprojekt sank der Anteil der Rest-Ebene dadurch von 95 % auf 5 %.
*Areas where no Painter layer sets a colour no longer turn black; they stay empty, as in Painter.*

**Texture Sets in Painters Reihenfolge.** TextureCraft legte die Texture Sets in der Reihenfolge der Modellteile an, Painter listet sie nach Namen sortiert. Die Modellteile werden jetzt so geschrieben, dass die Liste in TextureCraft gleich aussieht.
*Texture sets appear in the same (name) order as in Painter.*

## 1.0.3

**Projekte mit UV-Kacheln (UDIM) kamen falsch an.** Bei mehreren Kacheln (1001, 1002 …) speichert Painter je Kachel ein eigenes fertiges Ergebnis. Das Tool las davon nur eines und legte es auf jede Kachel, deshalb blieben die übrigen schwarz oder zeigten die falsche Textur. Jetzt wird jede Kachel ihrem Ergebnis zugeordnet – über den Schlüssel, unter dem Painter sie ablegt (`hash_combine(u, v)`) – und Masken, Rest- und Relief-Ebene werden als ein Bild über alle Kacheln gelegt. Der Bericht nennt die Kacheln eines Sets.
*Projects with UV tiles (UDIM) now convert per tile instead of repeating one tile's result everywhere.*

## 1.0.2

**Zahnrad mit Update-Suche.** Bisher ließ sich eine neue Version nur über den Installer holen. Das Zahnrad ⚙ sucht jetzt bei GitHub, lädt das Update, prüft die SHA-256-Prüfsumme und startet das Programm neu – unter Linux ersetzt es sich selbst, unter Windows läuft das Setup still. Ohne passende Prüfsumme wird nichts eingespielt; dafür hängt am Release jetzt auch eine Prüfsumme für das Linux-Programm.
*The ⚙ gear button checks for updates, verifies the SHA-256 checksum and installs them.*

**Durchgehend Englisch.** Die Oberfläche richtete sich nach der Systemsprache, und Fehlermeldungen des Dateilesers standen immer auf Deutsch. Jetzt ist alles Englisch – Fenster, Bericht, Fehlermeldungen, Ebenennamen und Kommandozeile. Deutsch lässt sich im Zahnrad wählen.
*Everything is English now, including errors, report, layer names and command line; German can be chosen in the gear menu.*

## 1.0.1

**Neuere Painter-Dateien ließen sich nicht öffnen.** Neuere Painter-Versionen speichern den Ebenenaufbau anders (Dokument-Version 1): Klassen werden einmal mit ihrem Feldplan beschrieben und danach nur noch über ihre Nummer angesprochen, Typen und Längen sind 4 Byte groß. Das Tool kannte nur die ältere Form und brach mit „unpack_from requires a buffer …“ ab. Jetzt werden beide gelesen; der Aufbau folgt den Notizen von SubCraft.
*Projects saved by newer Painter versions (document version 1) failed with “unpack_from requires a buffer …”; both formats are read now.*

**Ausgeschaltete Kanäle.** Steht ein Kanal einer Ebene in Painter auf „Aus“ (Mischmodus 0, z. B. die Datenebene eines Fell-Smart-Materials), wird er auch in TextureCraft nicht gesetzt und nicht als „nicht übertragbar“ gemeldet.
*Channels switched off in Painter stay off and are no longer reported as unsupported.*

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
