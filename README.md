# [Untertägige Preisveränderungen für Treibstoffe](https://tankzeit.de)

[Finden Sie die beste Zeit zum Tanken](https://tankzeit.de)

Dieses Repository beobachtet die Preisveränderungen innerhalb eines Tages für Diesel, E10 und E5 an allen deutschen Tankstellen.

Datenquelle: MTS-K via [Tankerkönig](https://www.tankerkoenig.de/).

![Marktübersicht](img/marketview.png)

Die berechneten Preisunterschiede und stündlichen Mittelwerte der Preise für *jede Tankstelle* werden per GitHub Actions erzeugt und in diesem Repository gespeichert.

## Datenpipeline (Python)

Die tägliche Aktualisierung läuft via GitHub Actions und schreibt die Ergebnisse in dieses Repository.

Erforderlich:
- GitHub Secrets `TK_USER` und `TK_PASS` (Zugang zum Tankerkönig Data Repository)

Die CI-Workflows installieren Python-Pakete aus `requirements.lock` mit
Hash-Prüfung. `requirements.txt` bleibt die Eingabeliste für Updates; nach
Änderungen an den direkten Abhängigkeiten muss `requirements.lock` neu erzeugt
werden.

Abbildung der MTS-K Tankstellen ID auf Ordnerstrukur aus

Beispiel OMV Bad Herrenalb (ID b4ed695f-2cfc-4688-8ecf-268b10cdb93e)

wird

[/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/tree/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/) 

mit Daten der jeweiligen Tankstelle


* [Diesel](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/diesel.csv)
* [E10](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/e10.csv)
* [E5](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/e5.csv)

In jedem Ordner finden sich auch JSON Dateien für 

* [Diesel](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/diesel.json)
* [E10](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/e10.json)
* [E5](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data2/b4ed695f/2cfc/4688/8ecf/268b10cdb93e/e5.json)

### Günstigste Stunden des Vortags

`scripts/generate_data.py` wertet für jede Tankstelle und jeden Kraftstoff den gesamten Vortag von Mitternacht bis zur nächsten Mitternacht in `Europe/Berlin` aus. Jeder Preis zählt so lange, wie er tatsächlich galt. Der letzte bekannte Preis vor Tagesbeginn gilt bis zur ersten Änderung weiter. Ohne verlässlichen Startpreis oder bei einer Lücke in der Preisverfügbarkeit entfällt das Profil. Mit `--analysis-days` lässt sich der Rückblick für den Startpreis verlängern. Das Profil selbst umfasst immer einen Tag.

Die CSV-Dateien behalten die Spalten `hour` und `price` für die Ortsstunde und die Abweichung vom zeitgewichteten Tagesmittel in Euro pro Liter. Das JSON unter `data2/<station>/<fuel>.json` enthält zusätzlich die absoluten Stundendurchschnitte in `hourly[].average_price`, das Tagesmittel in `daily_average`, die Stations-ID `station_id`, den Kraftstoff `fuel` und das Datum in `analysis_start` und `analysis_end`. Die Kennung `profile_type` lautet `berlin_day_hourly_v1`. Bei der Zeitumstellung im Frühjahr entfällt die Stunde 2. Im Herbst fließen beide Durchläufe der Stunde 2 nach Dauer gewichtet in denselben Wert ein.

`besthours` enthält alle Stunden mit dem kleinsten Stundendurchschnitt. Die Mittelwerte werden für den Vergleich auf neun Nachkommastellen in Euro pro Liter gespeichert. Erst die Anzeige rundet auf die üblichen Preisstellen. Eine einzelne kurze Preissenkung ist daher kein eigener Zeitvorschlag.

`scripts/generate_simple_advice.py` schreibt die bundesweiten Werte nach `data/simple/latest.json` und `data/simple/YYYY-MM-DD.json`. Für jeden Kraftstoff gehen in jede Stunde dieselben Tankstellen mit vollständigem Profil ein. `fuels.<fuel>` enthält `station_count`, `hourly` und `besthours`. Fehlen Daten für alle Sorten, meldet die aktuelle Datei `status=unavailable`. Ältere Mittagsreihen bleiben archiviert. Die laufende Auswertung braucht sie nicht.

## Website Build

SEO-Landingpages pro Tankstelle sowie `sitemap.xml` werden mit folgendem Skript erzeugt:

```bash
python scripts/build_site.py
```

Das Skript aktualisiert:

- `station/*.html`
- `sitemap.xml`
- `robots.txt`

## Android Play Store Assets

Metadaten und Basisgrafiken für den bestehenden Google-Play-Draft lassen sich so erzeugen:

```bash
python scripts/generate_android_play_store_assets.py
```

# Frequently Asked Questions (FAQ)

## Wozu? Weshalb? Warum?

Wer sparen will tankt zum richtigen Zeitpunkt. Siehe [Untertägige Preisveränderungen für Treibstoffe](https://tankzeit.de).

## Wie funktioniert das ?

Tankstellen sind gesetzlich verpflichtet ihre Preise an das Bundeskartellamt zu melden. Dieses Amt publiziert den Datensatz MTS-K auf umständlicher Weise. Tankerkönig veröffentlicht und archiviert diese Preise. Die Preise des letzten Tages werden von uns aufbereitet, um die Preisveränderungen nach Stunde darzustellen. Das macht das Script `scripts/generate_data.py`, welches Sie mit Python auf einem System Ihrer Wahl selbst ausführen und den eigenen Bedürfnissen anpassen können.

## Wer hat das gemacht ?

Bei Fragen kontaktieren Sie bitte Raphael Volz (raphael.volz@hs-pforzheim.de). Alle Anregungen sind willkommen.

## Welche Tankstellen gibt es denn in Deutschland und was ist deren MTS-K ID ?

[Eine Liste der Tankstellen und deren ID im Format JSON finden Sie hier](https://huggingface.co/datasets/loffenauer/fuel-prices-germany/resolve/main/data/stations.json), diese Liste entspricht meist der letzten [CSV Datei, die Tankerkönig in ihrem Repository publizieren](https://dev.azure.com/tankerkoenig/_git/tankerkoenig-data). [Sie können die Tankstellen auch alle auf einer Karte betrachten (ACHTUNG: Rechner wird schwitzen...)](https://rpubs.com/loffenauer/mts-k)

## Kraftstoffhöchstpreise

`price-caps.js` ruft die bundesweiten Höchstpreise der [MTS-K](https://mobilithek.info/offers/1070746357198643200) ausschließlich über `https://live-eu.woladen.de/v1/fuel/price-caps` ab. Nur bestätigte, aktuell geltende Veröffentlichungen und frische, geöffnete Tankstellen mit eindeutiger Zuordnung erlauben den Vergleich. Bei einer regionalen Abweichung ist die Anzeige im Backend bis zur Klärung auszusetzen. Eine Überschreitung des gemeldeten Preises ist ein Hinweis. Die zuständigen Behörden entscheiden über Verstöße.

Die tägliche Aktualisierung von `data/stations.json` erzeugt auch `data/price-cap-stations.json` für Website, iOS und Android. Ein erneuter lokaler Aufbau ist mit `python3 scripts/price_cap_stations.py` möglich. Der Index enthält nur Tankstellen-IDs, keine Preise. Er ist eine konservative Zuordnung, kein amtliches Konzessionsverzeichnis. Eine Autobahnzuordnung setzt ein ausdrückliches Merkmal in der Stationsbezeichnung oder Anschrift und eine passende Rastanlage im Umkreis von 400 m voraus. Eine erkennbare Autobahnnummer muss übereinstimmen. Andere Stationen im Umkreis von 1 km, unklare Autobahnbezüge sowie fehlende oder doppelte IDs bleiben ohne Vergleich. Neue oder geänderte Rastanlagen sind anhand der Referenz zu prüfen.

Quelle der abgeleiteten Referenztabelle `scripts/balm-rest-areas.csv` ist das Bundesamt für Logistik und Mobilität (BALM), [Auswahl von bewirtschafteten Rastanlagen mit Lkw-Stellplatzpotenzial](https://www.balm.bund.de/SharedDocs/Downloads/DE/Verkehrsdatenmanagement/Rastanlagen.html), Stand September 2023, [Datenlizenz Deutschland – Namensnennung – Version 2.0](https://www.govdata.de/dl-de/by-2-0). Enthalten sind Straßen, Namen und Koordinaten der 428 Einträge mit normalisierten Spalten und Dezimalzeichen. Die Liste ist unvollständig. Tankstellendaten stammen wie bisher von Tankerkönig.

Tests mit `node --test tests/node/*.test.js` und `python3 -m unittest discover -s tests -p 'test_price_cap_stations.py'`.
