# Master-Thesis: Techno-ökonomisches Tool "Direktanschluss"

Python-Tool zur techno-ökonomischen Analyse eines netzentgeltfreien
**Direktanschlusses** eines Windparks an Wärmeerzeuger (Wärmepumpe,
Elektrodenkessel als Backup) mit Wärmespeicher. Zentrale
Zielgröße ist die **LCOH** (Levelized Cost of Heat, Wärmegestehungskosten).

## Konzept / Scope

- **Input Windpark** (stundenscharfes Erzeugungsprofil, 8.760 Werte/Jahr), zwei Wege:
  - **Projektbezogene CSV** (Standard, z. B. aus dem Ertragsgutachten) – die
    Erzeugung wird dann **nicht** im Tool modelliert. Auch als Datei-Upload
    (z. B. aus einer GUI) möglich.
  - **Schnellabschätzung mit windpowerlib** (optional): Standort, ein oder mehrere WEA-Typen (Block `weitere_anlagen`, alle am selben Wärmeerzeuger und Standort, Erträge werden aufsummiert), Anlagentyp,
    Nabenhöhe und Anlagenzahl genügen; Wetterdaten kommen immer aus ERA5
    (direkt über den Copernicus CDS, auch kommerziell nutzbar). Die Rauigkeitslänge für die Höhenumrechnung des Windes ist fest auf 0,15 m gesetzt (`windpark.py`, nicht einstellbar). Grobe Näherung (ca. 30 km Auflösung, pauschale Parkverluste),
    ersetzt kein Ertragsgutachten.
- **Input Wärmebedarf** (stundenscharf), drei Wege in dieser Priorität:
  1. **Projektbezogene CSV** (auch als Upload).
  2. **Gebäudetypen und -anzahl über lpagg:** Aus EFH/MFH/Gewerbe, jährlichem
     Heizenergie- und Warmwasserbedarf und Gebäudeanzahl erzeugt lpagg ein
     Stundenprofil (VDI 4655 für Wohngebäude, BDEW für Gewerbe) auf Basis der
     ERA5-Temperatur des Wetterjahres inkl. Feiertagen, Sommerzeit und Gleichzeitigkeit. Enthalten
     sind Raumheizung und Trinkwarmwasser; Kälte und Netzverluste nicht.
  3. **Nur Jahreswärmebedarf:** einfaches saisonales Platzhalter-Muster.
- **Bilanz:** Für jede Stunde wird geprüft, ob die Windleistung den
  Strombedarf der Wärmeerzeugung deckt (→ Direktanschluss, netzentgeltfrei)
  oder ob auf Netzbezug zurückgefallen werden muss (→ Rückfallstrom, mit
  Netzentgelt).
- **Wärmeerzeugung:** Wärmepumpe als Hauptquelle, Elektrodenkessel als
  Backup; das Tool ist so aufgebaut, dass weitere Quellen (z. B. ein
  Gaskessel als Backup-Alternative, Industrieabwärme) später ergänzt
  werden können.
- **Output:** LCOH der Direktanschluss-Versorgung.
- **Explizit außerhalb des Scopes:** Umbau/Erweiterung des Nahwärmenetzes
  selbst sowie die Modellierung der Windenergieerzeugung.

## Vergleich: Direktleitung oder reiner Netzbezug

Das Tool stellt zwei Varianten gegenüber (`vergleich.py`, Ausgabe „Vergleich“):
**A** = nur Netzbezug (Wärmepumpe + Backup + Wärmespeicher, Strom zu Netzstrompreis + Netzentgelt + Abgaben,
keine Leitung; der Wärmespeicher gilt in beiden Varianten gleich) und **B** = Direktleitung + Netzbezug (normale Rechnung).
Ausgegeben werden LCOH beider Varianten (ein Netzstrompreis, `wirtschaft.netzstrompreis_eur_pro_mwh`), der Vorteil der Direktleitung (A − B,
positiv = lohnt sich) und die **Break-even-Leitungskosten**: die maximale Investition in die
Direktleitung (`capex_anschluss_eur`), bei der beide gleich teuer sind. Die Variationsrechnung
enthält beides als Spalten. Regulatorik: `regulatorik.netzentgeltbefreiung_direktanschluss` (Standard `true`) legt fest, ob der
Direktstrom netzentgeltfrei ist. Bei `false` zahlt auch er das Netzentgelt; der Netzbezug
(Rückfall, z. B. bei Windstille) zahlt es immer. Leistungspreis: `leistungspreis_eur_pro_kw_a` (€/kW und Jahr) wird auf die Jahreshöchstlast des
Netzbezugs berechnet (A: höchste Stundenleistung der Wärmeerzeuger; B: höchster Rückfallstrom).
Annahmen: gleiche Fixkosten in A und B; `abgaben_eur_pro_mwh` und
`capex_netzanschluss_eur` (Standard 0) gelten für beide Varianten.

## Referenzjahr

`referenzjahr` (oberste Ebene der YAML) legt ein Wetter-/Marktjahr für alles fest: ERA5-Wind
(windpowerlib), ERA5-Temperatur für lpagg und die Auswahl aus mehrjährigen Wind-/Preis-CSV.
Eine WindPRO-CSV sollte genau ein Jahr enthalten; enthält ein Profil mehrere Jahre und ist kein
Referenzjahr gesetzt, bricht das Tool mit einer Fehlermeldung ab. Die Marktpreise holst du für
dasselbe Jahr (`marktpreise_abruf --jahr <Referenzjahr>`).

## Wärmelast mit lpagg (nur Lastverteilung)

Priorität 1 ist die hochgeladene Wärmelast-CSV (`waermelast_pfad`). Ohne CSV werden
`jahreswaermebedarf_mwh` und die Gebäudetypen/-anzahl (`lpagg.gebaeude`) manuell
angegeben. lpagg liefert dann **nur die Verteilung** (VDI 4655 / BDEW, Feiertage,
Gleichzeitigkeit); das Profil wird auf den Jahreswert skaliert. `q_heiz_a_kwh` je
Gebäudetyp ist optional (relative Größe); ohne Angabe wird gleichmäßig verteilt.

Wetter für die Lastverteilung: Die Temperatur des Wetterjahres kommt aus ERA5
(Copernicus CDS; Standort und Jahr des Windparks, oder eigene
`breitengrad`/`laengengrad`/`wetterjahr`; gleicher Cache wie beim Wind).

## Preisgesteuerte Direktleitung

Mit dem optionalen Block `steuerung` in der YAML-Config (Beispiel:
`config/parameter.yaml`) wird die Direktleitung nur bei negativen oder
sehr niedrigen Marktpreisen genutzt (`betrieb.py`):

- **Preis <= `preisschwelle_eur_pro_mwh`** (Standard 0): Direktleitung aktiv, Wärme
  deckt den Bedarf und lädt den Speicher.
- **Preis darüber:** der Speicher deckt den Bedarf. **Ausnahme Notbetrieb:** Ist der
  Speicher fast leer (`speicher_untergrenze_anteil`, Standard 10 %) und wird Wärme
  gebraucht, läuft die Direktleitung trotzdem und deckt den aktuellen Bedarf. „Fast leer“
  lässt sich alternativ als Stunden der Wärmespitzenlast angeben
  (`speicher_untergrenze_stunden`, hat Vorrang), unabhängig von der Speichergröße.
- Reihenfolge der Bedarfsdeckung: Direktstrom -> Speicher -> Netzbezug (Rückfallstrom
  mit Netzentgelt). Wärmepumpe vor Elektrodenkessel.
- Direktstrom wird zum **Marktpreis der Stunde** bewertet (Opportunitätskosten;
  negativer Preis = Erlös). Alternativ `direktstrom_bepreisung: fest`.
- Marktpreise: in der Maske nur über ENTSO-E (Abschnitt „Marktpreise (ENTSO-E)“), kein Upload. In der
  Kommandozeilen-Bibliothek ist eine eigene CSV (`zeitstempel`, `preis_eur_mwh`) weiterhin möglich;
  Jahr wird wie bei den Profilen auf das Jahr der Wärmelast gelegt.
  `data/marktpreise_beispiel_jahr.csv` ist ein **synthetischer Platzhalter**
  (nicht korreliert mit dem Wind), `marktpreise_beispiel.csv` hat 48 Stunden.

Annahmen: Speicherkapazität und `nennleistung_kw` von Wärmepumpe/Backup gelten in
dieser Betriebsweise als **thermisch**; Leistungsgrenzen werden angewendet (nicht
gedeckte Wärme erscheint als Deckungslücke). Ohne Block `steuerung` bleibt das
bisherige Verhalten (Direktstrom kostenlos) unverändert.

## Projektstruktur

```
master-thesis/
├── config/                    Beispiel-Konfigurationen (YAML)
├── data/                      Beispiel-Inputdaten (CSV)
├── src/lcoh_tool/              Python-Paket mit den Tool-Modulen
│   ├── config.py              Konfiguration laden/validieren
│   ├── erzeugungsprofil.py    Windpark-Erzeugungsprofil aus CSV einlesen
│   ├── windpark.py            Erzeugungsprofil per windpowerlib (optional)
│   ├── wetterdaten.py         Wetterdaten: ERA5 (Copernicus CDS)
│   ├── waermebedarf.py        Wärmelastprofil aus CSV / Jahreswert
│   ├── lastprofil_lpagg.py    Wärmelastprofil aus Gebäudetypen per lpagg (optional)
│   ├── bilanz.py              Stundenscharfe Bilanz Erzeugung vs. Bedarf
│   ├── wirtschaftlichkeit.py  Investitions-/Betriebskosten, LCOH-Berechnung
│   ├── projekt.py             Gesamtablauf, gibt ein Ergebnisobjekt zurück
│   └── main.py                CLI-Einstiegspunkt
├── tests/                     Unit-Tests (pytest)
└── notebooks/                 Explorative Auswertungen (nicht Teil des Tools)
```

Jedes Modul deckt einen Baustein aus dem Exposee ab (Erzeugungsprofil,
Wärmebedarf, techno-ökonomische Analyse inkl. Anschlusskosten und
Versorgungssicherheit) und kann unabhängig weiterentwickelt und getestet
werden.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                   # Paket im "editable"-Modus installieren
```

Optionale Bausteine (nur bei Bedarf):

```bash
pip install -e ".[wind]"           # windpowerlib: Erzeugungsprofil-Schnellabschätzung
pip install -e ".[lpagg]"          # lpagg: Wärmelast aus Gebäudetypen
pip install -e ".[era5]"           # ERA5-Direktabruf (benötigt CDS-Account/API-Key)
pip install -e ".[alle]"           # alles inklusive pytest
```

lpagg liegt nicht auf PyPI und wird aus dem GitHub-Archiv installiert. Die
Konfiguration aller Quellen steht in der einen Datei `config/parameter.yaml`
(Einträge nicht benötigter Quellen einfach entfernen).

## Ausführen

```bash
python -m lcoh_tool.main --config config/parameter.yaml
```

## Tests

```bash
pytest
```

## Status

Erstes Gerüst (Platzhalter-Logik in `bilanz.py` und `wirtschaftlichkeit.py`,
lauffähig mit Beispieldaten). Die eigentliche Modellierung wird im Laufe der
Bearbeitung ergänzt.

### Marktpreise (ENTSO-E)

Die Day-Ahead-Preise des `referenzjahr` werden immer automatisch von ENTSO-E geholt (Token in
`$env:ENTSOE_API_KEY`, `pip install -e ".[entsoe]"`) und als `data/marktpreise_<jahr>.csv`
gespeichert. Ist die Datei da, braucht der Lauf weder Token noch Internet.

### Mehrjahresvergleich

`python -m lcoh_tool.mehrjahre --config config/parameter.yaml --von 2016 --bis 2025 --ausgabe data/mehrjahre.csv`
rechnet jedes Referenzjahr einzeln (Wind, Temperatur, ENTSO-E-Preise des Jahres) und zeigt
LCOH, Vorteil der Direktleitung und Break-even je Jahr sowie Mittel/Min/Max. Neue Jahre
laden ERA5 und ENTSO-E nach (einige Minuten je Jahr), danach kommt alles aus dem Cache.
Für DE_LU gibt es Preise erst ab 1.10.2018; davor holt das Tool automatisch die
Vorgängerzone DE_AT_LU (2018 beide kombiniert). Jahre mit Fehler werden übersprungen.

### WindPRO-Zeitreihe als Erzeugungsprofil

Die WindPRO-Textdatei ("Time Variation", Semikolon, Dezimalkomma) wird direkt gelesen, ohne
Umformatieren: `windpark.quelle: csv`, `erzeugungsprofil_pfad: data/<Datei>.txt` und
`windpro_block: gesamt` (alle WEA) oder `je_wea` (eine WEA). Die Datei darf mehrere Jahre
enthalten; das `referenzjahr` wählt das Jahr. WindPRO beschriftet Stunden mit dem Ende
(01:00 = 00-01 Uhr); das Tool setzt auf den Stundenbeginn zurück. Für die ERA5-Temperatur
der Wärmelast (lpagg) dann `breitengrad`/`laengengrad` im Block `lpagg` setzen, weil es keinen
`windpowerlib`-Block mehr gibt.

### Direktstrompreis variieren

`python -m lcoh_tool.variation --config ... --speicher 20000 --schwellen 40 --capex-pro-kwh 3 --direktstrompreise 20 40 60 80`
bewertet den Windstrom zu festen Preisen (statt Marktpreis) und nennt den Direktstrompreis,
bis zu dem sich die Direktleitung bei den angesetzten Leitungskosten gegenüber reinem
Netzbezug lohnt.

### Plots zum Betrieb

`python -m lcoh_tool.plots --config config/parameter.yaml --ausgabe plots`
schreibt `betrieb_jahr.png` (Monatssummen: Windstrom, Strombedarf von Wärmepumpe und
Elektrodenkessel aus Direktleitung bzw. Netz) und `betrieb_woche.png` (eine Woche stündlich:
Windleistung, Strombezug je Erzeuger und Quelle, Speicherstand, Marktpreis mit Preisschwelle)
und `betrieb_speicher.png` (Füllstand, Be- und Entladen des Wärmespeichers: Jahr, Monate, Woche).
`--woche 2023-01-09` wählt die Woche, sonst die mit der höchsten Wärmelast. Braucht matplotlib
(`pip install matplotlib`, kommt mit lpagg ohnehin mit).

### PPA-Betrieb: drei Fälle vergleichen

Mit dem Block `ppa` in der Config (fester PPA-Preis, pay-as-consumed) vergleicht das Tool
(1) Netzbezug ohne PPA, (2) PPA über das Netz, (3) PPA mit Direktleitung. Betrieb und
PPA-Preis sind in (2) und (3) gleich: Windstrom wird genutzt, wann immer er verfügbar ist
(Preisschwelle und Marktpreisreihe entfallen, kein ENTSO-E-Token nötig). Unterschied:
(2) zahlt auf den PPA-Strom Netzentgelt, `wirtschaft.abgaben_eur_pro_mwh` und
Leistungspreis, hat aber keine Leitungskosten; (3) zahlt nur
`ppa.abgaben_direktleitung_eur_pro_mwh` (z. B. Stromsteuer) und die Leitung
(`capex_anschluss_eur`). Der Break-even der Leitungskosten bezieht sich auf Fall 2.
`ppa.vergleichswert_eur_pro_mwh` (Stromgestehungskosten/Marktwert der WEA) löst einen Hinweis
aus, wenn der PPA-Preis darunter liegt. Die Variation des PPA-Preises:
`python -m lcoh_tool.variation ... --direktstrompreise 40 50 60 70`.
Vereinfachung: Beladung des Speichers läuft mit voller Leistung; in Fall 2 zählt sie zur
Netzspitze (Leistungspreis) und kann diesen Fall verteuern.

### Ladeleistung des Speichers und Verfügbarkeit der WEA

* `speicher.max_ladeleistung_kw` (thermisch) begrenzt die Beladung zusätzlich zur Lastdeckung.
  Im PPA-Betrieb lädt ausschließlich die Wärmepumpe den Speicher; der Elektrodenkessel deckt nur
  die aktuelle Last. Das verhindert unrealistische Netzspitzen (Leistungspreis) im Fall "PPA über das Netz".
* `windpark.verfuegbarkeit` (0..1), `ausfall_dauer_h`, `ausfall_seed`: Ausfälle der WEA als
  Blöcke zufällig, aber reproduzierbar auf Null setzen. Nur ansetzen, wenn der Ertrag (z. B. WindPRO)
  keine Verfügbarkeit enthält. Erst durch Ausfälle entsteht Netzbezug mit Direktleitung; ein Speicher
  überbrückt kurze Ausfälle.

### Wärmepumpe: Ausfälle und COP

* `waermepumpe.verfuegbarkeit` (0..1), `ausfall_dauer_h`, `ausfall_seed`: Ausfälle als zufällige,
  reproduzierbare Blöcke, in denen die WP keine Leistung hat (eine getrennte Wartungsangabe gibt es nicht).
* `waermepumpe.cop_modus`: `konstant` (COP = `jazl`) oder `temperaturabhaengig`: COP je Stunde nach
  `COP = guetegrad * (T_vorlauf + 273,15) / (T_vorlauf - T_aussen)`, begrenzt auf `cop_min`..`cop_max`.
  Die Außentemperatur kommt aus ERA5 (2 m Lufttemperatur, Referenzjahr) am WP-Standort
  (`waermepumpe.breitengrad/laengengrad`, sonst Windpark). Kennzahl: wärmegewichteter mittlerer COP.
* In Ausfallstunden springen Elektrodenkessel, Speicher und Netz ein; die Referenz "Netzbezug ohne PPA"
  nutzt dieselben Ausfallstunden. Kennzahl: `wp_ausfall_stunden`.

### Netzstrompreis

Der Preis des Netzstroms ist wählbar (Tab Strombezug, Block Netzbezug): `wirtschaft.netzstrom_modus: fest` nutzt einen festen Wert
(`wirtschaft.netzstrompreis_eur_pro_mwh`, PPA), `markt` bewertet Rückfallstrom und Referenz stündlich zum ENTSO-E-Day-Ahead-Preis
plus `wirtschaft.netzstrom_aufschlag_eur_pro_mwh`.
Die drei Strompreisszenarien (best/realistisch/worst) und die Preis-Sensitivität sind entfallen.
Alte Configs mit `strompreisszenarien` werden weiter gelesen (der aktive Wert wird übernommen).

### Streamlit-Oberfläche

Start: `pip install -e ".[gui]"` (und bei Bedarf `.[wind]`, `.[lpagg]`), dann `streamlit run app.py`.

* **Zwei Seiten:** *Eingabe* (alle Parameter) und *Ergebnis* (Kennzahlen, Fallvergleich,
  Zeitreihen, CSV-Download). "Berechnen" (Tab Strombezug, ganz unten) wechselt automatisch auf die Ergebnisseite.
* **Eine Config:** Grundlage ist `config/parameter.yaml` (vollständig, Platzhalterwerte); es gibt keine Config-Auswahl.
* **Karte (Tab Standort):** Windpark und Wärmenetz als Marker; die Pins lassen sich per Drag and Drop verschieben (der Kartenausschnitt bleibt dabei gleich); alternativ die Koordinaten eingeben. Ein Klick auf die Karte setzt nichts mehr.
  Angezeigt wird die Luftlinie.
  Der Windpark-Standort steuert das ERA5-Wetter für windpowerlib, der Wärmenetz-Standort die ERA5-Temperatur
  für lpagg.
* **Uploads:** CSV-Wind- und Wärmelast brauchen einen Upload; ohne Upload erscheint eine Fehlermeldung, es wird kein Beispielprofil verwendet.
* **Wetterquelle:** fest ERA5 (Wind und Wärmelast-Temperatur), in der Maske nicht änderbar.
* **WEA-Auswahl:** Mit Quelle windpowerlib wählt man den Anlagentyp aus der windpowerlib-Datenbank
  (`wea_katalog.py`); Nennleistung, Rotordurchmesser und die angebotenen Nabenhöhen erscheinen automatisch.
* **lpagg-Gebäude:** Bei der Wärmelast-Quelle lpagg pflegt man die Gebäude in einer Tabelle
  (Typ, Anzahl, Heizwärme je Gebäude, Personen, Wohneinheiten, sigma) plus Wetterquelle, Kalenderjahr, Bundesland.

### Gemeinsamer Server: Daten vorladen (Cache)

Auf einem gemeinsamen Server sollen die Nutzer weder einen CDS-Account noch einen ENTSO-E-Token brauchen.
Die Daten werden einmal vorgeladen und liegen dann im Ordner `data/`:

```powershell
pip install -e ".[era5]"
python -m lcoh_tool.wetter_vorladen --jahre 2023 --gebiet nord          # Test: SH, MV, NI
python -m lcoh_tool.wetter_vorladen --jahre 2023 --gebiet deutschland --marktpreise
```

- ERA5 wird je Monat und nacheinander als Gebiet geladen (`data/wetter_raster/era5_raster_<jahr>.nc`, ca. 0,25°-Raster).
  Ein Abbruch ist unkritisch, fertige Monate werden übersprungen. Die Dauer hängt von der CDS-Warteschlange ab.
- Das Tool nimmt für jeden Standort den nächsten Gitterpunkt aus dem Raster (Standorte in derselben 0,25°-Zelle teilen sich die Daten).
- Reihenfolge beim Rechnen: Punkt-Cache (CSV) → Raster → Live-Abruf.
- Servermodus ohne Live-Abrufe: Umgebungsvariable `LCOH_NUR_CACHE=1`. Fehlen Daten, erscheint eine klare Meldung.
- Marktpreise: `--marktpreise` lädt ENTSO-E nach `data/marktpreise_<jahr>.csv` (einmal Token in `ENTSOE_API_KEY`).
- Lizenzbedingungen von ERA5 und ENTSO-E für die gemeinsame Nutzung bitte prüfen; die Cache-Dateien gehören nicht ins Git.

### PDF-Übersicht

Auf der Ergebnisseite erzeugt die App mit **Übersicht als PDF** zwei A4-Seiten: Kernergebnis (LCOH je Fall,
Break-even), die wichtigsten Eingaben (Windpark, Wärmebedarf, Technik,
Strombezug, Kosten), Kennzahlen, Hinweise und Diagramme (Monatssummen, Speicherfüllstand).
Braucht `reportlab` und `matplotlib` (`pip install reportlab matplotlib` oder `pip install -e ".[gui]"`).
Der Code steht in `src/lcoh_tool/bericht.py`.
