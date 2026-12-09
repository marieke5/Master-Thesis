"""Vergleich: Direktleitung (+ Netzbezug) gegen reinen Netzbezug.

Variante A (Referenz, ``berechne_netzbezug_referenz``): Der Wärmeerzeuger bezieht den
gesamten Strom aus dem Netz. Es gibt keine Direktleitung und keine preisgesteuerte
Betriebsweise. Der Wärmespeicher gehört zur Wärmeversorgung und ist in beiden
Varianten gleich (gleiche Investition, kein Einfluss auf den Strombezug in A).
Investition = Wärmepumpe + Backup + Speicher + Netzanschluss; Betriebskosten = Fixkosten + Strom * (Netzstrompreis + Netzentgelt +
Abgaben) plus Leistungspreis auf die Jahreshöchstlast des Strombezugs. Die Wärmepumpe wird vor dem Elektrodenkessel eingesetzt; die Leistungsgrenzen
gelten wie im Direktleitungs-Fall.

Variante B ist das Ergebnis der normalen Rechnung (``wirtschaftlichkeit.berechne_lcoh``).

``berechne_vergleich`` stellt beide gegenüber und bestimmt die
**Break-even-Leitungskosten**: die Investition in die Direktleitung (``capex_anschluss_eur``),
bei der B und A gleich teuer sind. Die LCOH ist linear in dieser Investition, daher gilt
exakt: x = capex_anschluss + (LCOH_A - LCOH_B) * Wärmemenge / Annuitätsfaktor.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from lcoh_tool.config import ToolConfig
from lcoh_tool.verfuegbarkeit import waermepumpe_betriebsbereit
from lcoh_tool.wirtschaftlichkeit import LCOHErgebnis, annuitaetsfaktor


@dataclass
class NetzbezugReferenz:
    lcoh_eur_pro_mwh: float
    strombedarf_mwh: float
    jahreskosten_kapital_eur: float
    ungedeckt_mwh: float  # Wärme, die WP + Backup (Leistungsgrenzen) nicht liefern
    netzbezug_spitze_kw: float = 0.0  # Jahreshöchstlast des Strombezugs in Variante A
    leistungspreis_kosten_eur: float = 0.0


@dataclass
class Vergleich:
    """Direktleitung (B) gegen reinen Netzbezug (A) beim angesetzten Netzstrompreis."""

    lcoh_direktleitung_eur_pro_mwh: float
    lcoh_netzbezug_eur_pro_mwh: float
    vorteil_direktleitung_eur_pro_mwh: float  # A - B; positiv = Direktleitung günstiger
    breakeven_leitungskosten_eur: float  # max. tragbare Investition Direktleitung
    leitungskosten_aktuell_eur: float
    direktleitung_lohnt_sich: bool  # mit PPA: gegen PPA über das Netz
    referenz: NetzbezugReferenz
    # Nur mit PPA (config.ppa): Fall 2 = PPA über das Netz (gleicher Betrieb wie B, aber mit
    # Netzentgelt, Abgaben und Leistungspreis auf den PPA-Strom, ohne Leitung).
    lcoh_ppa_netz_eur_pro_mwh: float | None = None
    vorteil_vs_ppa_netz_eur_pro_mwh: float | None = None  # Fall 2 - Fall 3
    breakeven_vs_ppa_netz_eur: float | None = None
    ppa_netz_spitze_kw: float = 0.0


def berechne_netzbezug_referenz(
    waermelast_kwh: pd.Series, config: ToolConfig, cop: pd.Series | None = None,
    netzpreis: pd.Series | None = None,
) -> NetzbezugReferenz:
    """LCOH der Variante A (reiner Netzbezug) beim angesetzten Netzstrompreis."""
    w = config.wirtschaft
    p_wp = config.waermepumpe.nennleistung_kw
    p_bk = config.backup.nennleistung_kw

    last = waermelast_kwh.clip(lower=0)
    # Gleiche Wartungs-/Störungsstunden der Wärmepumpe wie im Direktleitungs-Fall.
    p_wp = p_wp * waermepumpe_betriebsbereit(last.index, config.waermepumpe)
    waerme_wp = last.clip(upper=p_wp)
    waerme_bk = (last - waerme_wp).clip(upper=p_bk)
    ungedeckt_kwh = float((last - waerme_wp - waerme_bk).sum())
    cop_h = cop.reindex(last.index) if cop is not None else config.waermepumpe.jazl
    strom_h = waerme_wp / cop_h + waerme_bk / config.backup.wirkungsgrad
    strom_kwh = float(strom_h.sum())
    spitze_kw = float(strom_h.max()) if len(strom_h) else 0.0
    leistungskosten = spitze_kw * w.leistungspreis_eur_pro_kw_a
    strom_mwh = strom_kwh / 1000

    waermemenge_mwh = float(last.sum() / 1000)
    capex = (
        w.capex_waermepumpe_eur
        + w.capex_backup_eur
        + w.capex_speicher_eur
        + w.capex_netzanschluss_eur
    )
    kapital = capex * annuitaetsfaktor(w.wacc, w.abschreibungsdauer_jahre)

    aufschlaege = w.netzentgelt_eur_pro_mwh + w.abgaben_eur_pro_mwh
    if netzpreis is None:
        stromkosten = strom_mwh * (w.netzstrompreis_eur_pro_mwh + aufschlaege)
    else:
        stromkosten = float((strom_h / 1000 * (netzpreis.reindex(strom_h.index) + aufschlaege)).sum())
    lcoh = (kapital + w.opex_fix_eur_pro_jahr + leistungskosten + stromkosten) / waermemenge_mwh
    return NetzbezugReferenz(
        lcoh_eur_pro_mwh=lcoh,
        strombedarf_mwh=strom_mwh,
        jahreskosten_kapital_eur=kapital,
        ungedeckt_mwh=ungedeckt_kwh / 1000,
        netzbezug_spitze_kw=spitze_kw,
        leistungspreis_kosten_eur=leistungskosten,
    )


def berechne_ppa_ueber_netz(
    bilanz: pd.DataFrame, config: ToolConfig, netzpreis: pd.Series | None = None
) -> tuple[float, float]:
    """Fall 2: PPA über das Netz. Gleicher Betrieb (Bilanz) wie mit Direktleitung, aber der
    PPA-Strom zahlt zusätzlich Netzentgelt und Abgaben, der Leistungspreis gilt auf
    die Spitze des gesamten Strombezugs, und es gibt keine Leitungskosten.
    Gibt die LCOH und die Netzspitze (kW) zurück."""
    w, ppa = config.wirtschaft, config.ppa
    q_mwh = float(bilanz["waermelast_kwh"].sum() / 1000)
    capex = w.capex_waermepumpe_eur + w.capex_backup_eur + w.capex_speicher_eur + w.capex_netzanschluss_eur
    kapital = capex * annuitaetsfaktor(w.wacc, w.abschreibungsdauer_jahre)
    direkt_mwh = float(bilanz["direktanschluss_kwh"].sum() / 1000)
    rueck_mwh = float(bilanz["rueckfall_kwh"].sum() / 1000)
    spitze = float((bilanz["direktanschluss_kwh"] + bilanz["rueckfall_kwh"]).max()) if len(bilanz) else 0.0
    ppa_preis = ppa.preis_eur_pro_mwh + w.netzentgelt_eur_pro_mwh + w.abgaben_eur_pro_mwh
    aufschlaege = w.netzentgelt_eur_pro_mwh + w.abgaben_eur_pro_mwh
    if netzpreis is None:
        rueck_kosten = rueck_mwh * (w.netzstrompreis_eur_pro_mwh + aufschlaege)
    else:
        rueck_kosten = float((bilanz["rueckfall_kwh"] / 1000 * (netzpreis.reindex(bilanz.index) + aufschlaege)).sum())
    kosten = (
        w.opex_fix_eur_pro_jahr + direkt_mwh * ppa_preis + rueck_kosten
        + spitze * w.leistungspreis_eur_pro_kw_a
    )
    return (kapital + kosten) / q_mwh, spitze


def berechne_vergleich(
    lcoh_b: LCOHErgebnis, referenz: NetzbezugReferenz, config: ToolConfig,
    bilanz: pd.DataFrame | None = None, netzpreis: pd.Series | None = None,
) -> Vergleich:
    """Stellt Direktleitung (B) und Netzbezug (A) gegenüber und bestimmt den Break-even."""
    w = config.wirtschaft
    af = annuitaetsfaktor(w.wacc, w.abschreibungsdauer_jahre)
    q = lcoh_b.jaehrliche_waermemenge_mwh

    b = lcoh_b.lcoh_eur_pro_mwh
    a = referenz.lcoh_eur_pro_mwh
    vorteil = a - b
    breakeven = w.capex_anschluss_eur + vorteil * q / af
    ppa_netz = vorteil_ppa = breakeven_ppa = None
    spitze_ppa = 0.0
    lohnt = bool(vorteil > 0)
    if config.ppa is not None and bilanz is not None:
        ppa_netz, spitze_ppa = berechne_ppa_ueber_netz(bilanz, config, netzpreis)
        vorteil_ppa = ppa_netz - b
        breakeven_ppa = w.capex_anschluss_eur + vorteil_ppa * q / af
        lohnt = bool(vorteil_ppa > 0)
    return Vergleich(
        lcoh_direktleitung_eur_pro_mwh=b,
        lcoh_netzbezug_eur_pro_mwh=a,
        vorteil_direktleitung_eur_pro_mwh=vorteil,
        breakeven_leitungskosten_eur=breakeven,
        leitungskosten_aktuell_eur=w.capex_anschluss_eur,
        direktleitung_lohnt_sich=lohnt,
        referenz=referenz,
        lcoh_ppa_netz_eur_pro_mwh=ppa_netz,
        vorteil_vs_ppa_netz_eur_pro_mwh=vorteil_ppa,
        breakeven_vs_ppa_netz_eur=breakeven_ppa,
        ppa_netz_spitze_kw=spitze_ppa,
    )


def breakeven_eur(v: Vergleich) -> float:
    """Break-even der Leitungskosten: mit PPA gegen "Netzbezug mit PPA", sonst gegen reinen Netzbezug."""
    return v.breakeven_vs_ppa_netz_eur if v.breakeven_vs_ppa_netz_eur is not None else v.breakeven_leitungskosten_eur


def _meter(wert: float) -> str:
    return f"{wert:,.0f}".replace(",", ".")


def leitungslaenge_text(v: Vergleich, laenge_m: float | None) -> str | None:
    """Wie viel kürzer die Direktleitung sein müsste (oder länger sein dürfte), damit sie sich lohnt.

    Annahme: Die Leitungskosten wachsen proportional zur Länge. Ohne Länge oder Leitungskosten gibt es keinen Text.
    """
    kosten = v.leitungskosten_aktuell_eur
    if not laenge_m or laenge_m <= 0 or kosten <= 0:
        return None
    breakeven = breakeven_eur(v)
    if breakeven <= 0:
        return (f"Leitungslänge {_meter(laenge_m)} m (Luftlinie): Auch eine sehr kurze Leitung lohnt sich nicht, "
                "weil der Break-even der Leitungskosten nicht positiv ist.")
    laenge_be = laenge_m * breakeven / kosten
    diff = abs(laenge_m - laenge_be)
    if breakeven >= kosten:
        return (f"Leitungslänge {_meter(laenge_m)} m (Luftlinie): Die Leitung dürfte bis zu {_meter(laenge_be)} m lang "
                f"sein, also {_meter(diff)} m länger, bevor sich die Direktleitung nicht mehr lohnt.")
    return (f"Leitungslänge {_meter(laenge_m)} m (Luftlinie): Die Leitung müsste um {_meter(diff)} m "
            f"({diff / laenge_m * 100:.0f} %) kürzer sein, also höchstens {_meter(laenge_be)} m lang, damit sich "
            "die Direktleitung lohnt.")
