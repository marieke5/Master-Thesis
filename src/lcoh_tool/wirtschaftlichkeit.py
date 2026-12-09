"""Wirtschaftlichkeitsberechnung: Annuität, Betriebskosten und LCOH.

LCOH (Levelized Cost of Heat) = (Annuität der Investition + jährliche
Betriebskosten) / jährlich erzeugte Wärmemenge.

Die Berechnung ist bewusst modular gehalten (eigene Funktionen für
Annuitätsfaktor, Investitions- und Betriebskosten, LCOH), damit einzelne
Bausteine später unabhängig verfeinert werden können (z. B. detailliertere
CAPEX-Aufschlüsselung, Preissteigerungsraten).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from lcoh_tool.config import ToolConfig


def annuitaetsfaktor(wacc: float, laufzeit_jahre: int) -> float:
    """Kapitalwiedergewinnungsfaktor für gegebenen Zinssatz und Laufzeit."""
    if wacc == 0:
        return 1 / laufzeit_jahre
    return (wacc * (1 + wacc) ** laufzeit_jahre) / ((1 + wacc) ** laufzeit_jahre - 1)


@dataclass
class LCOHErgebnis:
    lcoh_eur_pro_mwh: float
    jahreskosten_kapital_eur: float
    jahreskosten_betrieb_eur: float
    jaehrliche_waermemenge_mwh: float
    direktstrom_kosten_eur: float = 0.0  # Direktstrom zum Marktpreis (nur mit Steuerung)
    netzbezug_spitze_kw: float = 0.0  # Jahreshöchstlast des Netzbezugs (Rückfallstrom)
    leistungspreis_kosten_eur: float = 0.0  # Leistungspreis auf diese Spitze


def berechne_lcoh(bilanz: pd.DataFrame, config: ToolConfig, netzpreis: pd.Series | None = None) -> LCOHErgebnis:
    """Berechnet die LCOH der Direktanschluss-Versorgung aus der Jahresbilanz.

    ``bilanz`` ist das Ergebnis von ``bilanz.berechne_bilanz`` und enthält
    u. a. die Spalten ``waermelast_kwh``, ``direktanschluss_kwh`` und
    ``rueckfall_kwh``. Der Rückfallstrom wird zum ``netzstrompreis_eur_pro_mwh``
    der Config bewertet (mit ``netzpreis``, einer Stundenreihe, stündlich); Preisvarianten rechnet die Sensitivitätsanalyse (``variation.py``).
    """
    wirtschaft = config.wirtschaft

    capex_gesamt = (
        wirtschaft.capex_waermepumpe_eur
        + wirtschaft.capex_backup_eur
        + wirtschaft.capex_speicher_eur
        + wirtschaft.capex_anschluss_eur
        + wirtschaft.capex_netzanschluss_eur
    )
    af = annuitaetsfaktor(wirtschaft.wacc, wirtschaft.abschreibungsdauer_jahre)
    jahreskosten_kapital = capex_gesamt * af

    rueckfall_kwh = bilanz["rueckfall_kwh"].sum()
    jaehrliche_waermemenge_mwh = bilanz["waermelast_kwh"].sum() / 1000

    # Direktstrom: nur bei preisgesteuertem Betrieb mit Kosten belegt (Marktpreis der
    # Stunde, negativ = Erlös); sonst kostenlos.
    if "direktstrom_kosten_eur" in bilanz:
        direktstrom_kosten = float(bilanz["direktstrom_kosten_eur"].sum())
    elif not config.regulatorik.netzentgeltbefreiung_direktanschluss:
        # Ohne Steuerung ist Direktstrom sonst kostenlos; ohne Befreiung zahlt er Netzentgelt.
        direktstrom_kosten = bilanz["direktanschluss_kwh"].sum() / 1000 * wirtschaft.netzentgelt_eur_pro_mwh
    else:
        direktstrom_kosten = 0.0

    netzbezug_spitze_kw = float(bilanz["rueckfall_kwh"].max()) if len(bilanz) else 0.0
    leistungspreis_kosten = netzbezug_spitze_kw * wirtschaft.leistungspreis_eur_pro_kw_a

    aufschlaege = wirtschaft.netzentgelt_eur_pro_mwh + wirtschaft.abgaben_eur_pro_mwh
    if netzpreis is None:
        kosten_rueckfallstrom = rueckfall_kwh / 1000 * (wirtschaft.netzstrompreis_eur_pro_mwh + aufschlaege)
    else:
        kosten_rueckfallstrom = float((bilanz["rueckfall_kwh"] / 1000 * (netzpreis.reindex(bilanz.index) + aufschlaege)).sum())
    jahreskosten_betrieb = (
        wirtschaft.opex_fix_eur_pro_jahr
        + kosten_rueckfallstrom
        + direktstrom_kosten
        + leistungspreis_kosten
    )
    lcoh = (jahreskosten_kapital + jahreskosten_betrieb) / jaehrliche_waermemenge_mwh

    return LCOHErgebnis(
        lcoh_eur_pro_mwh=lcoh,
        jahreskosten_kapital_eur=jahreskosten_kapital,
        jahreskosten_betrieb_eur=jahreskosten_betrieb,
        jaehrliche_waermemenge_mwh=jaehrliche_waermemenge_mwh,
        direktstrom_kosten_eur=direktstrom_kosten,
        netzbezug_spitze_kw=netzbezug_spitze_kw,
        leistungspreis_kosten_eur=leistungspreis_kosten,
    )
