"""Konfiguration des Tools: Laden und Validieren der Eingabeparameter aus
einer YAML-Datei in strukturierte, typisierte Dataclasses.

Die Parameter orientieren sich am aktuellen Stand der Masterarbeit
(Erstgespräch Green Wind): Windpark-Input, Wärmeerzeuger-Konfiguration,
wirtschaftliche und regulatorische Parameter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

import yaml

BackupTyp = Literal["elektrodenkessel"]  # gaskessel: für eine spätere Version vorgesehen



@dataclass
class WeaConfig:
    """Ein weiterer WEA-Typ im Windpark (``anzahl`` gleiche Anlagen)."""

    anlagentyp: str
    nabenhoehe_m: float = 129.0
    anzahl: int = 1


@dataclass
class WindpowerlibConfig:
    """Parameter für die Schnellabschätzung des Erzeugungsprofils mit
    windpowerlib (siehe ``windpark.py``). Ersetzt kein Ertragsgutachten."""

    breitengrad: float
    laengengrad: float
    jahr: int = 2023  # Wetterjahr
    anlagentyp: str = "E-141/4200"  # Name aus der windpowerlib-Anlagendatenbank
    nabenhoehe_m: float = 129.0
    anzahl_anlagen: int = 1
    # Weitere WEA-Typen am selben Wärmeerzeuger (gleicher Standort/Wetter); die Felder oben sind die erste WEA.
    weitere_anlagen: list[WeaConfig] = field(default_factory=list)
    parkwirkungsgrad: float = 0.9  # pauschale Abschattungs-/Parkverluste (0..1)
    # Wetterquelle ist immer ERA5 (Copernicus CDS, Lizenz erlaubt auch kommerzielle Nutzung).
    wetter_cache_ordner: Optional[str] = "data/wetter_cache"


@dataclass
class WindparkConfig:
    """Input des Windparks.

    ``quelle="csv"``: extern erstelltes Erzeugungsprofil (z. B. Ertragsgutachten),
    stundenscharf (8760 Werte), Pfad in ``erzeugungsprofil_pfad``.
    ``quelle="windpowerlib"``: Schnellabschätzung aus Wetterdaten, siehe
    ``WindpowerlibConfig``.
    """

    erzeugungsprofil_pfad: Optional[Any] = None  # CSV-Pfad oder hochgeladene Datei
    quelle: Literal["csv", "windpowerlib"] = "csv"
    windpowerlib: Optional[WindpowerlibConfig] = None
    windpro_block: Literal["gesamt", "je_wea"] = "gesamt"
    # Verfügbarkeit der WEA (Anteil der Stunden, 0..1). Ausfälle werden in Blöcken von
    # ``ausfall_dauer_h`` Stunden zufällig (reproduzierbar über ``ausfall_seed``) auf Null gesetzt.
    # Nur setzen, wenn der Ertrag (z. B. WindPRO-Reihe) keine Verfügbarkeit enthält.
    verfuegbarkeit: float = 1.0
    ausfall_dauer_h: int = 48
    ausfall_seed: int = 42


@dataclass
class GebaeudetypConfig:
    """Ein Gebäudetyp für lpagg (VDI 4655 / BDEW), ggf. mit mehreren Kopien."""

    house_type: str  # "EFH", "MFH" oder BDEW-Typ wie "GHD/G1", "GHA/G4"
    # Jährlicher Heizenergieverbrauch je Gebäude. Optional: Ohne Angabe wird der
    # Gesamtwärmebedarf gleichmäßig auf alle Gebäude verteilt.
    q_heiz_a_kwh: Optional[float] = None
    anzahl: int = 1  # Anzahl identischer Gebäude ("copies" in lpagg)
    q_tww_a_kwh: Any = "calculate"  # Trinkwarmwasser je Gebäude oder "calculate"
    w_a_kwh: Any = "calculate"  # Strombedarf je Gebäude oder "calculate" (hier ohne Einfluss)
    q_kalt_a_kwh: Optional[float] = None  # Kältebedarf (nur Gewerbe, hier ohne Einfluss)
    n_pers: int = 0
    n_we: int = 0  # Wohneinheiten
    sigma: int = 0  # Zeitverschiebung der Kopien (Gleichzeitigkeit), in Zeitschritten


@dataclass
class LpaggConfig:
    """Wärmelast aus Gebäudetypen über lpagg (siehe ``lastprofil_lpagg.py``)."""

    gebaeude: dict[str, GebaeudetypConfig]
    # Wetter für die Lastverteilung ist immer ERA5: Temperatur des Wetterjahres aus dem CDS
    # (gleicher Standort/Jahr wie der Windpark, falls nicht eigens angegeben).
    wetterjahr: Optional[int] = None  # Standard: Jahr des Windparks
    breitengrad: Optional[float] = None  # Standard: Standort des Windparks
    laengengrad: Optional[float] = None
    wetter_cache_ordner: Optional[str] = "data/wetter_cache"
    jahr: int = 2027
    sommer_temperaturgrenze_c: float = 12.0
    feiertage_land: str = "DE"
    feiertage_bundesland: Optional[str] = "SH"


@dataclass
class WaermebedarfConfig:
    """Input der Wärmelast.

    Drei Wege, siehe waermebedarf.py (Priorität in dieser Reihenfolge):
    1. ``waermelast_pfad``: eine bereits vorliegende stundenscharfe CSV-Zeitreihe
       (Pfad oder hochgeladene Datei).
    2. ``lpagg``: Gebäudetypen und -anzahl; lpagg liefert nur die Lastverteilung
       (VDI 4655/BDEW). Ist ``jahreswaermebedarf_mwh`` gesetzt, wird das Profil
       auf diesen Jahreswert skaliert.
    3. ``jahreswaermebedarf_mwh``: Gesamtwärmebedarf mit einfachem Platzhalter-
       Muster (saisonal), ohne Gebäudebezug.
    """

    waermelast_pfad: Optional[Any] = None  # CSV-Pfad oder hochgeladene Datei
    lpagg: Optional[LpaggConfig] = None
    jahreswaermebedarf_mwh: Optional[float] = None  # Fallback: Jahreswert + Lastverteilung
    anzahl_gebaeude: Optional[int] = None  # für die (noch zu ergänzende) nPro-Lastverteilung
    lastprofil_typ: Optional[str] = None  # z. B. "VDI4655" (für spätere Erweiterung)


@dataclass
class WaermepumpeConfig:
    jazl: float  # Jahresarbeitszahl (konstanter COP, wenn cop_modus "konstant")
    nennleistung_kw: float
    # COP-Modell (siehe ``cop.py``): "konstant" (= jazl) oder "temperaturabhängig": Carnot-Modell mit
    # Gütegrad und ERA5-Lufttemperatur (Wärmequelle Außenluft) am Standort der Wärmepumpe.
    cop_modus: str = "konstant"
    vorlauftemperatur_c: float = 70.0
    guetegrad: float = 0.5
    cop_min: float = 1.5
    cop_max: float = 6.0
    breitengrad: Optional[float] = None  # Standort für die ERA5-Temperatur; sonst Windpark-Standort
    laengengrad: Optional[float] = None
    # Ausfälle der Wärmepumpe (siehe ``verfuegbarkeit.py``): Während eines Ausfalls hat sie
    # keine Leistung; Elektrodenkessel, Speicher und Netz müssen die Wärme liefern.
    # Störung/Defekt: Anteil der Jahresstunden, in dem die WP läuft (1.0 = keine Ausfälle),
    # verteilt auf zufällige, aber reproduzierbare (seed) Blöcke von ``ausfall_dauer_h`` Stunden.
    verfuegbarkeit: float = 1.0
    ausfall_dauer_h: int = 72
    ausfall_seed: int = 7


@dataclass
class BackupConfig:
    typ: BackupTyp
    wirkungsgrad: float  # z. B. 0.98 für Elektrodenkessel
    nennleistung_kw: float


@dataclass
class SpeicherConfig:
    kapazitaet_kwh: float
    verlust_pro_stunde: float = 0.0  # Anteil Speicherverlust je Stunde (0..1)
    # Maximale thermische Ladeleistung (kW Wärme) in den Speicher, zusätzlich zur Deckung der
    # aktuellen Last. None = nur durch Wärmepumpe + Kessel begrenzt.
    max_ladeleistung_kw: Optional[float] = None


@dataclass
class WirtschaftConfig:
    wacc: float  # gewichtete Kapitalkosten, z. B. 0.05
    abschreibungsdauer_jahre: int
    netzentgelt_eur_pro_mwh: float
    # Energiepreis des Netzbezugs (Rückfall, Fall 1) in EUR/MWh ohne Netzentgelt und Abgaben.
    # Ein einzelner Wert; Preisvarianten (best/realistisch/worst) gehören in die
    # Sensitivitätsanalyse (variation.py, --netzstrompreise).
    netzstrompreis_eur_pro_mwh: float = 90.0
    # Preisbildung des Netzstroms: "fest" (PPA/Liefervertrag, ein Preis) oder "markt" (stündlicher
    # ENTSO-E-Day-Ahead-Preis plus ``netzstrom_aufschlag_eur_pro_mwh``; ersetzt dann den festen Preis).
    netzstrom_modus: str = "fest"
    netzstrom_aufschlag_eur_pro_mwh: float = 0.0
    capex_waermepumpe_eur: float = 0.0
    capex_backup_eur: float = 0.0
    capex_speicher_eur: float = 0.0
    capex_anschluss_eur: float = 0.0  # Direktleitung (nur im Direktleitungs-Fall)
    capex_netzanschluss_eur: float = 0.0  # Netzanschluss/-verstärkung (in beiden Fällen)
    abgaben_eur_pro_mwh: float = 0.0  # Umlagen/Steuern auf Netzbezug (zusätzlich zum Netzentgelt)
    # Leistungspreis des Netzentgelts: EUR je kW und Jahr auf die Jahreshöchstlast des
    # Netzbezugs (wie bei registrierender Leistungsmessung). 0 = nicht berücksichtigt.
    leistungspreis_eur_pro_kw_a: float = 0.0
    opex_fix_eur_pro_jahr: float = 0.0
    # Länge der Direktleitung in m (Luftlinie Windpark - Wärmenetz); setzt die Oberfläche aus den Standorten.
    # Mit ihr rechnet das Tool aus, um wie viel die Leitung kürzer sein müsste (Kosten proportional zur Länge).
    leitungslaenge_m: Optional[float] = None


@dataclass
class RegulatorikConfig:
    netzentgeltbefreiung_direktanschluss: bool = True


@dataclass
class SteuerungConfig:
    """Preisgesteuerte Betriebsweise der Direktleitung (siehe ``betrieb.py``).

    Die Direktleitung wird nur genutzt, wenn der Marktpreis der Stunde
    (Day-Ahead) bei oder unter ``preisschwelle_eur_pro_mwh`` liegt (negativ
    oder sehr niedrig). Dann wird Wärme erzeugt, der Wärmebedarf gedeckt und
    der Wärmespeicher geladen. Bei hohen Preisen deckt der Speicher den Bedarf.
    Fällt der Speicherstand auf ``speicher_untergrenze_anteil`` der Kapazität
    (fast leer), wird bei Wärmebedarf trotzdem erzeugt (Notbetrieb).
    ``speicher.kapazitaet_kwh`` gilt in dieser Betriebsweise als thermische
    Kapazität (kWh Wärme), ``wärmepumpe``/``backup.nennleistung_kw`` als
    thermische Leistung.
    """

    marktpreis_zone: str = "DE_LU"
    marktpreis_cache_ordner: str = "data"
    preisschwelle_eur_pro_mwh: float = 0.0
    speicher_untergrenze_anteil: float = 0.1
    # Alternative zum Anteil: "fast leer" als Stunden der Wärmespitzenlast (unabhängig von
    # der Speichergröße). Hat Vorrang vor speicher_untergrenze_anteil, wenn gesetzt.
    speicher_untergrenze_stunden: Optional[float] = None
    speicher_start_anteil: float = 0.5  # Füllstand zu Jahresbeginn
    direktstrom_bepreisung: Literal["marktpreis", "fest"] = "marktpreis"
    direktstrompreis_eur_pro_mwh: Optional[float] = None  # nur bei bepreisung "fest"


@dataclass
class PpaConfig:
    """Stromversorgung per PPA (fester Preis, Abrechnung pay-as-consumed).

    Verglichen werden drei Fälle mit demselben Betrieb und demselben PPA-Preis:
    (1) reiner Netzbezug ohne PPA, (2) PPA über das Netz, (3) PPA mit Direktleitung.
    Mit PPA nutzt die Wärmeseite Windstrom, wann immer er verfügbar ist; die
    Preisschwelle der ``steuerung`` und die Marktpreisreihe werden nicht gebraucht.
    ``wirtschaft.abgaben_eur_pro_mwh`` (alle Umlagen/Steuern auf Netzstrom) fallen im Fall 2
    auf den PPA-Strom an, im Fall 3 nur ``abgaben_direktleitung_eur_pro_mwh`` (z. B. Stromsteuer).
    """

    preis_eur_pro_mwh: float
    abgaben_direktleitung_eur_pro_mwh: float = 0.0  # Abgaben, die auch auf Direktstrom anfallen
    # Vergleichswert der WEA (Stromgestehungskosten oder Marktwert): Liegt der PPA-Preis
    # darunter, gibt das Tool einen Hinweis (Deal für den Windpark unattraktiv).
    vergleichswert_eur_pro_mwh: Optional[float] = None


@dataclass
class ToolConfig:
    projektname: str
    windpark: WindparkConfig
    waermebedarf: WaermebedarfConfig
    waermepumpe: WaermepumpeConfig
    backup: BackupConfig
    speicher: SpeicherConfig
    wirtschaft: WirtschaftConfig
    regulatorik: RegulatorikConfig = field(default_factory=RegulatorikConfig)
    steuerung: Optional[SteuerungConfig] = None
    # Referenzjahr: ein Wetter-/Marktjahr für alles (Wind per windpowerlib, ERA5-Temperatur
    # für lpagg, Auswahl aus mehrjährigen Wind-/Preis-CSV). Siehe projekt.py.
    referenzjahr: Optional[int] = None
    ppa: Optional[PpaConfig] = None


def _ohne_wetterquelle(block: dict, weitere: tuple[str, ...]) -> dict:
    """Entfernt die früheren Wetter-Schlüssel aus alten Configs. Die Wetterquelle ist immer ERA5;
    eine andere (open_meteo, csv, try) wird nicht mehr unterstützt und führt zu einem Fehler."""
    block = dict(block)
    quelle = block.pop("wetterquelle", "era5")
    if quelle != "era5":
        raise ValueError(
            f"wetterquelle '{quelle}' wird nicht mehr unterstützt: Wetterdaten kommen immer aus ERA5."
        )
    for schluessel in weitere:
        block.pop(schluessel, None)
    return block


def load_config(pfad: str | Path) -> ToolConfig:
    """Lädt eine YAML-Konfigurationsdatei und baut daraus ein ToolConfig-Objekt.

    Wirft ``FileNotFoundError`` bzw. ``KeyError``, wenn die Datei fehlt oder
    Pflichtfelder nicht gesetzt sind.
    """
    pfad = Path(pfad)
    if not pfad.exists():
        raise FileNotFoundError(f"Konfigurationsdatei nicht gefunden: {pfad}")

    with pfad.open("r", encoding="utf-8") as f:
        rohdaten = yaml.safe_load(f)

    wirtschaft_rohdaten = dict(rohdaten["wirtschaft"])
    # Ältere Configs enthalten drei Strompreisszenarien: daraus wird der aktive Wert übernommen.
    szenarien = wirtschaft_rohdaten.pop("strompreisszenarien", None)
    aktiv = wirtschaft_rohdaten.pop("strompreisszenario_aktiv", "realistisch")
    if szenarien and "netzstrompreis_eur_pro_mwh" not in wirtschaft_rohdaten:
        wirtschaft_rohdaten["netzstrompreis_eur_pro_mwh"] = szenarien[f"{aktiv}_eur_pro_mwh"]

    windpark_rohdaten = dict(rohdaten["windpark"])
    if windpark_rohdaten.get("windpowerlib") is not None:
        wl_rohdaten = _ohne_wetterquelle(windpark_rohdaten["windpowerlib"], ("wetter_pfad", "wind_messhoehe_m", "rauigkeitsquelle", "rauigkeitslaenge_m"))
        wl_rohdaten["weitere_anlagen"] = [WeaConfig(**a) for a in wl_rohdaten.get("weitere_anlagen") or []]
        windpark_rohdaten["windpowerlib"] = WindpowerlibConfig(**wl_rohdaten)

    waermebedarf_rohdaten = dict(rohdaten.get("waermebedarf") or {})
    if waermebedarf_rohdaten.get("lpagg") is not None:
        lpagg_rohdaten = _ohne_wetterquelle(waermebedarf_rohdaten["lpagg"], ("try_region", "wetter_pfad"))
        lpagg_rohdaten["gebaeude"] = {
            name: GebaeudetypConfig(**werte)
            for name, werte in lpagg_rohdaten["gebaeude"].items()
        }
        waermebedarf_rohdaten["lpagg"] = LpaggConfig(**lpagg_rohdaten)

    return ToolConfig(
        projektname=rohdaten["projektname"],
        windpark=WindparkConfig(**windpark_rohdaten),
        waermebedarf=WaermebedarfConfig(**waermebedarf_rohdaten),
        waermepumpe=WaermepumpeConfig(
            **{k: v for k, v in rohdaten["waermepumpe"].items() if k not in ("wartung_tage", "wartung_start")}
        ),  # alte Wartungs-Schlüssel werden ignoriert: Ausfälle laufen nur über verfügbarkeit
        backup=BackupConfig(**rohdaten["backup"]),
        speicher=SpeicherConfig(**rohdaten["speicher"]),
        wirtschaft=WirtschaftConfig(**wirtschaft_rohdaten),
        regulatorik=RegulatorikConfig(**rohdaten.get("regulatorik", {})),
        steuerung=(
            SteuerungConfig(**rohdaten["steuerung"])
            if rohdaten.get("steuerung")
            else None
        ),
        referenzjahr=rohdaten.get("referenzjahr"),
        ppa=PpaConfig(**{k: v for k, v in rohdaten["ppa"].items() if k != "sleeving_eur_pro_mwh"})  # alter Schlüssel
        if rohdaten.get("ppa") else None,
    )
