"""Konfiguration des Tools: Laden und Validieren der Eingabeparameter aus
einer YAML-Datei in strukturierte, typisierte Dataclasses.

Die Parameter orientieren sich am aktuellen Stand der Masterarbeit
(Erstgespraech Green Wind): Windpark-Input, Waermeerzeuger-Konfiguration,
wirtschaftliche und regulatorische Parameter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

import yaml

BackupTyp = Literal["elektrodenkessel"]  # gaskessel: fuer eine spaetere Version vorgesehen



@dataclass
class WeaConfig:
    """Ein weiterer WEA-Typ im Windpark (``anzahl`` gleiche Anlagen)."""

    anlagentyp: str
    nabenhoehe_m: float = 129.0
    anzahl: int = 1


@dataclass
class WindpowerlibConfig:
    """Parameter fuer die Schnellabschaetzung des Erzeugungsprofils mit
    windpowerlib (siehe ``windpark.py``). Ersetzt kein Ertragsgutachten."""

    breitengrad: float
    laengengrad: float
    jahr: int = 2023  # Wetterjahr
    anlagentyp: str = "E-141/4200"  # Name aus der windpowerlib-Anlagendatenbank
    nabenhoehe_m: float = 129.0
    anzahl_anlagen: int = 1
    # Weitere WEA-Typen am selben Waermeerzeuger (gleicher Standort/Wetter); die Felder oben sind die erste WEA.
    weitere_anlagen: list[WeaConfig] = field(default_factory=list)
    parkwirkungsgrad: float = 0.9  # pauschale Abschattungs-/Parkverluste (0..1)
    # Wetterquelle ist immer ERA5 (Copernicus CDS, Lizenz erlaubt auch kommerzielle Nutzung).
    wetter_cache_ordner: Optional[str] = "data/wetter_cache"


@dataclass
class WindparkConfig:
    """Input des Windparks.

    ``quelle="csv"``: extern erstelltes Erzeugungsprofil (z. B. Ertragsgutachten),
    stundenscharf (8760 Werte), Pfad in ``erzeugungsprofil_pfad``.
    ``quelle="windpowerlib"``: Schnellabschaetzung aus Wetterdaten, siehe
    ``WindpowerlibConfig``.
    """

    erzeugungsprofil_pfad: Optional[Any] = None  # CSV-Pfad oder hochgeladene Datei
    quelle: Literal["csv", "windpowerlib"] = "csv"
    windpowerlib: Optional[WindpowerlibConfig] = None
    windpro_block: Literal["gesamt", "je_wea"] = "gesamt"
    # Verfuegbarkeit der WEA (Anteil der Stunden, 0..1). Ausfaelle werden in Bloecken von
    # ``ausfall_dauer_h`` Stunden zufaellig (reproduzierbar ueber ``ausfall_seed``) auf Null gesetzt.
    # Nur setzen, wenn der Ertrag (z. B. WindPRO-Reihe) keine Verfuegbarkeit enthaelt.
    verfuegbarkeit: float = 1.0
    ausfall_dauer_h: int = 48
    ausfall_seed: int = 42


@dataclass
class GebaeudetypConfig:
    """Ein Gebaeudetyp fuer lpagg (VDI 4655 / BDEW), ggf. mit mehreren Kopien."""

    house_type: str  # "EFH", "MFH" oder BDEW-Typ wie "GHD/G1", "GHA/G4"
    # Jaehrlicher Heizenergieverbrauch je Gebaeude. Optional: Ohne Angabe wird der
    # Gesamtwaermebedarf gleichmaessig auf alle Gebaeude verteilt.
    q_heiz_a_kwh: Optional[float] = None
    anzahl: int = 1  # Anzahl identischer Gebaeude ("copies" in lpagg)
    q_tww_a_kwh: Any = "calculate"  # Trinkwarmwasser je Gebaeude oder "calculate"
    w_a_kwh: Any = "calculate"  # Strombedarf je Gebaeude oder "calculate" (hier ohne Einfluss)
    q_kalt_a_kwh: Optional[float] = None  # Kaeltebedarf (nur Gewerbe, hier ohne Einfluss)
    n_pers: int = 0
    n_we: int = 0  # Wohneinheiten
    sigma: int = 0  # Zeitverschiebung der Kopien (Gleichzeitigkeit), in Zeitschritten


@dataclass
class LpaggConfig:
    """Waermelast aus Gebaeudetypen ueber lpagg (siehe ``lastprofil_lpagg.py``)."""

    gebaeude: dict[str, GebaeudetypConfig]
    # Wetter fuer die Lastverteilung ist immer ERA5: Temperatur des Wetterjahres aus dem CDS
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
    """Input der Waermelast.

    Drei Wege, siehe waermebedarf.py (Prioritaet in dieser Reihenfolge):
    1. ``waermelast_pfad``: eine bereits vorliegende stundenscharfe CSV-Zeitreihe
       (Pfad oder hochgeladene Datei).
    2. ``lpagg``: Gebaeudetypen und -anzahl; lpagg liefert nur die Lastverteilung
       (VDI 4655/BDEW). Ist ``jahreswaermebedarf_mwh`` gesetzt, wird das Profil
       auf diesen Jahreswert skaliert.
    3. ``jahreswaermebedarf_mwh``: Gesamtwaermebedarf mit einfachem Platzhalter-
       Muster (saisonal), ohne Gebaeudebezug.
    """

    waermelast_pfad: Optional[Any] = None  # CSV-Pfad oder hochgeladene Datei
    lpagg: Optional[LpaggConfig] = None
    jahreswaermebedarf_mwh: Optional[float] = None  # Fallback: Jahreswert + Lastverteilung
    anzahl_gebaeude: Optional[int] = None  # fuer die (noch zu ergaenzende) nPro-Lastverteilung
    lastprofil_typ: Optional[str] = None  # z. B. "VDI4655" (fuer spaetere Erweiterung)


@dataclass
class WaermepumpeConfig:
    jazl: float  # Jahresarbeitszahl (konstanter COP, wenn cop_modus "konstant")
    nennleistung_kw: float
    # COP-Modell (siehe ``cop.py``): "konstant" (= jazl) oder "temperaturabhaengig": Carnot-Modell mit
    # Guetegrad und ERA5-Lufttemperatur (Waermequelle Aussenluft) am Standort der Waermepumpe.
    cop_modus: str = "konstant"
    vorlauftemperatur_c: float = 70.0
    guetegrad: float = 0.5
    cop_min: float = 1.5
    cop_max: float = 6.0
    breitengrad: Optional[float] = None  # Standort fuer die ERA5-Temperatur; sonst Windpark-Standort
    laengengrad: Optional[float] = None
    # Ausfaelle der Waermepumpe (siehe ``verfuegbarkeit.py``): Waehrend eines Ausfalls hat sie
    # keine Leistung; Elektrodenkessel, Speicher und Netz muessen die Waerme liefern.
    # Stoerung/Defekt: Anteil der Jahresstunden, in dem die WP laeuft (1.0 = keine Ausfaelle),
    # verteilt auf zufaellige, aber reproduzierbare (seed) Bloecke von ``ausfall_dauer_h`` Stunden.
    verfuegbarkeit: float = 1.0
    ausfall_dauer_h: int = 72
    ausfall_seed: int = 7


@dataclass
class BackupConfig:
    typ: BackupTyp
    wirkungsgrad: float  # z. B. 0.98 fuer Elektrodenkessel
    nennleistung_kw: float


@dataclass
class SpeicherConfig:
    kapazitaet_kwh: float
    verlust_pro_stunde: float = 0.0  # Anteil Speicherverlust je Stunde (0..1)
    # Maximale thermische Ladeleistung (kW Waerme) in den Speicher, zusaetzlich zur Deckung der
    # aktuellen Last. None = nur durch Waermepumpe + Kessel begrenzt.
    max_ladeleistung_kw: Optional[float] = None


@dataclass
class WirtschaftConfig:
    wacc: float  # gewichtete Kapitalkosten, z. B. 0.05
    abschreibungsdauer_jahre: int
    netzentgelt_eur_pro_mwh: float
    # Energiepreis des Netzbezugs (Rueckfall, Fall 1) in EUR/MWh ohne Netzentgelt und Abgaben.
    # Ein einzelner Wert; Preisvarianten (best/realistisch/worst) gehoeren in die
    # Sensitivitaetsanalyse (variation.py, --netzstrompreise).
    netzstrompreis_eur_pro_mwh: float = 90.0
    capex_waermepumpe_eur: float = 0.0
    capex_backup_eur: float = 0.0
    capex_speicher_eur: float = 0.0
    capex_anschluss_eur: float = 0.0  # Direktleitung (nur im Direktleitungs-Fall)
    capex_netzanschluss_eur: float = 0.0  # Netzanschluss/-verstaerkung (in beiden Faellen)
    abgaben_eur_pro_mwh: float = 0.0  # Umlagen/Steuern auf Netzbezug (zusaetzlich zum Netzentgelt)
    # Leistungspreis des Netzentgelts: EUR je kW und Jahr auf die Jahreshoechstlast des
    # Netzbezugs (wie bei registrierender Leistungsmessung). 0 = nicht beruecksichtigt.
    leistungspreis_eur_pro_kw_a: float = 0.0
    opex_fix_eur_pro_jahr: float = 0.0


@dataclass
class RegulatorikConfig:
    netzentgeltbefreiung_direktanschluss: bool = True


@dataclass
class FossileReferenzConfig:
    """Optionaler Vergleichsoutput: LCOH der fossilen Referenzversorgung."""

    aktiv: bool = False
    wirkungsgrad_kessel: float = 0.9
    brennstoffpreis_eur_pro_mwh: float = 0.0
    capex_eur: float = 0.0


@dataclass
class SteuerungConfig:
    """Preisgesteuerte Betriebsweise der Direktleitung (siehe ``betrieb.py``).

    Die Direktleitung wird nur genutzt, wenn der Marktpreis der Stunde
    (Day-Ahead) bei oder unter ``preisschwelle_eur_pro_mwh`` liegt (negativ
    oder sehr niedrig). Dann wird Waerme erzeugt, der Waermebedarf gedeckt und
    der Waermespeicher geladen. Bei hohen Preisen deckt der Speicher den Bedarf.
    Faellt der Speicherstand auf ``speicher_untergrenze_anteil`` der Kapazitaet
    (fast leer), wird bei Waermebedarf trotzdem erzeugt (Notbetrieb).
    ``speicher.kapazitaet_kwh`` gilt in dieser Betriebsweise als thermische
    Kapazitaet (kWh Waerme), ``waermepumpe``/``backup.nennleistung_kw`` als
    thermische Leistung.
    """

    marktpreis_zone: str = "DE_LU"
    marktpreis_cache_ordner: str = "data"
    preisschwelle_eur_pro_mwh: float = 0.0
    speicher_untergrenze_anteil: float = 0.1
    # Alternative zum Anteil: "fast leer" als Stunden der Waermespitzenlast (unabhaengig von
    # der Speichergroesse). Hat Vorrang vor speicher_untergrenze_anteil, wenn gesetzt.
    speicher_untergrenze_stunden: Optional[float] = None
    speicher_start_anteil: float = 0.5  # Fuellstand zu Jahresbeginn
    direktstrom_bepreisung: Literal["marktpreis", "fest"] = "marktpreis"
    direktstrompreis_eur_pro_mwh: Optional[float] = None  # nur bei bepreisung "fest"


@dataclass
class PpaConfig:
    """Stromversorgung per PPA (fester Preis, Abrechnung pay-as-consumed).

    Verglichen werden drei Faelle mit demselben Betrieb und demselben PPA-Preis:
    (1) reiner Netzbezug ohne PPA, (2) PPA ueber das Netz, (3) PPA mit Direktleitung.
    Mit PPA nutzt die Waermeseite Windstrom, wann immer er verfuegbar ist; die
    Preisschwelle der ``steuerung`` und die Marktpreisreihe werden nicht gebraucht.
    ``wirtschaft.abgaben_eur_pro_mwh`` (alle Umlagen/Steuern auf Netzstrom) fallen im Fall 2
    auf den PPA-Strom an, im Fall 3 nur ``abgaben_direktleitung_eur_pro_mwh`` (z. B. Stromsteuer).
    """

    preis_eur_pro_mwh: float
    sleeving_eur_pro_mwh: float = 0.0  # Lieferantenaufschlag/Bilanzierung, nur PPA ueber das Netz
    abgaben_direktleitung_eur_pro_mwh: float = 0.0  # Abgaben, die auch auf Direktstrom anfallen
    # Vergleichswert der WEA (Stromgestehungskosten oder Marktwert): Liegt der PPA-Preis
    # darunter, gibt das Tool einen Hinweis (Deal fuer den Windpark unattraktiv).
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
    fossile_referenz: FossileReferenzConfig = field(default_factory=FossileReferenzConfig)
    steuerung: Optional[SteuerungConfig] = None
    # Referenzjahr: ein Wetter-/Marktjahr fuer alles (Wind per windpowerlib, ERA5-Temperatur
    # fuer lpagg, Auswahl aus mehrjaehrigen Wind-/Preis-CSV). Siehe projekt.py.
    referenzjahr: Optional[int] = None
    ppa: Optional[PpaConfig] = None


def _ohne_wetterquelle(block: dict, weitere: tuple[str, ...]) -> dict:
    """Entfernt die frueheren Wetter-Schluessel aus alten Configs. Die Wetterquelle ist immer ERA5;
    eine andere (open_meteo, csv, try) wird nicht mehr unterstuetzt und fuehrt zu einem Fehler."""
    block = dict(block)
    quelle = block.pop("wetterquelle", "era5")
    if quelle != "era5":
        raise ValueError(
            f"wetterquelle '{quelle}' wird nicht mehr unterstuetzt: Wetterdaten kommen immer aus ERA5."
        )
    for schluessel in weitere:
        block.pop(schluessel, None)
    return block


def load_config(pfad: str | Path) -> ToolConfig:
    """Laedt eine YAML-Konfigurationsdatei und baut daraus ein ToolConfig-Objekt.

    Wirft ``FileNotFoundError`` bzw. ``KeyError``, wenn die Datei fehlt oder
    Pflichtfelder nicht gesetzt sind.
    """
    pfad = Path(pfad)
    if not pfad.exists():
        raise FileNotFoundError(f"Konfigurationsdatei nicht gefunden: {pfad}")

    with pfad.open("r", encoding="utf-8") as f:
        rohdaten = yaml.safe_load(f)

    wirtschaft_rohdaten = dict(rohdaten["wirtschaft"])
    # Aeltere Configs enthalten drei Strompreisszenarien: daraus wird der aktive Wert uebernommen.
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
        ),  # alte Wartungs-Schluessel werden ignoriert: Ausfaelle laufen nur ueber verfuegbarkeit
        backup=BackupConfig(**rohdaten["backup"]),
        speicher=SpeicherConfig(**rohdaten["speicher"]),
        wirtschaft=WirtschaftConfig(**wirtschaft_rohdaten),
        regulatorik=RegulatorikConfig(**rohdaten.get("regulatorik", {})),
        fossile_referenz=FossileReferenzConfig(**rohdaten.get("fossile_referenz", {})),
        steuerung=(
            SteuerungConfig(**rohdaten["steuerung"])
            if rohdaten.get("steuerung")
            else None
        ),
        referenzjahr=rohdaten.get("referenzjahr"),
        ppa=PpaConfig(**rohdaten["ppa"]) if rohdaten.get("ppa") else None,
    )
