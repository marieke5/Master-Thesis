"""Preisgesteuerte Betriebsweise der Direktleitung (stundenscharf).

Regel (siehe ``config.SteuerungConfig``):

* **Direktleitung aktiv**, wenn der Marktpreis der Stunde <= Preisschwelle liegt
  (negativ oder sehr niedrig). Dann wird Waerme erzeugt, der Bedarf gedeckt und
  der Waermespeicher bis zur Kapazitaet geladen.
* **Notbetrieb**, wenn der Preis ueber der Schwelle liegt, der Speicher aber
  fast leer ist (Fuellstand <= Untergrenze) und Waerme gebraucht wird. Dann wird
  nur der aktuelle Bedarf aus Windstrom gedeckt (keine Speicherladung).
* Sonst deckt der Speicher den Bedarf.

Reihenfolge der Bedarfsdeckung je Stunde: Direktstrom -> Speicher -> Netzbezug
(Rueckfallstrom, mit Netzentgelt). Waermepumpe wird vor dem Elektrodenkessel
eingesetzt; ``nennleistung_kw`` von Waermepumpe und Backup gilt als thermische
Leistung, die Speicherkapazitaet als thermische Kapazitaet. Direktstrom wird zum
Marktpreis der Stunde bewertet (Opportunitaetskosten; negativ = Erloes). Mit
``regulatorik.netzentgeltbefreiung_direktanschluss: false`` kommt das Netzentgelt dazu.
Der Netzbezug (Rueckfallstrom) zahlt immer Netzentgelt.

Annahmen/Vereinfachungen: Speicher startet mit ``speicher_start_anteil``; der
Endfuellstand wird nicht bilanziert; Wind, der nicht verbraucht wird, bleibt
ausserhalb der Betrachtung.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from lcoh_tool.config import ToolConfig
from lcoh_tool.verfuegbarkeit import waermepumpe_betriebsbereit


def berechne_bilanz_preisgesteuert(
    erzeugung_kwh: pd.Series,
    waermelast_kwh: pd.Series,
    marktpreis_eur_mwh: pd.Series,
    config: ToolConfig,
    cop: pd.Series | None = None,
) -> pd.DataFrame:
    """Stundenbilanz mit preisgesteuerter Direktleitung (Spalten wie ``bilanz.berechne_bilanz``
    plus ``marktpreis_eur_mwh``, ``direktleitung_aktiv``, ``notbetrieb``, ...)."""
    st = config.steuerung
    if st is None:
        raise ValueError("Keine Steuerung (Block 'steuerung') in der Config gesetzt.")
    ppa = config.ppa
    if ppa is None and st.direktstrom_bepreisung == "fest" and st.direktstrompreis_eur_pro_mwh is None:
        raise ValueError("direktstrom_bepreisung 'fest' braucht direktstrompreis_eur_pro_mwh.")

    index = waermelast_kwh.index
    preis = marktpreis_eur_mwh.reindex(index)
    fehlend = int(preis.isna().sum())
    if fehlend:
        raise ValueError(
            f"Marktpreise fehlen fuer {fehlend} von {len(index)} Stunden der Waermelast "
            "(Zeitbasis und Jahr der Preisreihe pruefen)."
        )
    wind = erzeugung_kwh.reindex(index).fillna(0.0).to_numpy()
    last = waermelast_kwh.to_numpy()
    preis_np = preis.to_numpy()

    cop_np = (
        cop.reindex(index).to_numpy(dtype=float) if cop is not None else np.full(len(index), config.waermepumpe.jazl)
    )
    p_wp_nenn = config.waermepumpe.nennleistung_kw
    # Wartung/Stoerung der Waermepumpe: in Ausfallstunden hat sie keine Leistung.
    wp_ok = waermepumpe_betriebsbereit(index, config.waermepumpe).to_numpy()
    eta = config.backup.wirkungsgrad
    p_bk = config.backup.nennleistung_kw
    kap = config.speicher.kapazitaet_kwh
    verlust = config.speicher.verlust_pro_stunde
    if st.speicher_untergrenze_stunden is not None:
        untergrenze = min(st.speicher_untergrenze_stunden * float(last.max()), kap)
    else:
        untergrenze = st.speicher_untergrenze_anteil * kap
    # Mit PPA ist Windstrom immer guenstiger als Netzbezug: Direktleitung nutzt ihn, wann
    # immer er verfuegbar ist (Preisschwelle entfaellt).
    max_lade = config.speicher.max_ladeleistung_kw
    max_lade = float("inf") if max_lade is None else float(max_lade)
    schwelle = float("inf") if ppa is not None else st.preisschwelle_eur_pro_mwh

    n = len(index)
    aktiv = [False] * n
    notbetrieb = [False] * n
    direkt = [0.0] * n
    rueckfall = [0.0] * n
    stand = [0.0] * n
    waerme_direkt = [0.0] * n
    aus_speicher = [0.0] * n
    luecke = [0.0] * n
    wp_direkt = [0.0] * n  # Strom (kWh) je Erzeuger und Quelle, fuer Auswertungen/Plots
    bk_direkt = [0.0] * n
    wp_netz = [0.0] * n
    bk_netz = [0.0] * n
    beladung = [0.0] * n  # tatsaechlich in den Speicher geladene Waerme (kWh)

    s = st.speicher_start_anteil * kap
    for i in range(n):
        s *= 1 - verlust
        q, w, p = last[i], wind[i], preis_np[i]
        jazl = cop_np[i]  # COP dieser Stunde
        p_wp = p_wp_nenn * wp_ok[i]

        niedrig = p <= schwelle
        noet = (not niedrig) and q > 0 and s <= untergrenze
        aktiv[i] = niedrig or noet
        notbetrieb[i] = noet

        hw = hb = 0.0
        if aktiv[i]:
            ziel = q + min(max(kap - s, 0.0), max_lade) if niedrig else q
            hw = min(p_wp, ziel, w * jazl)
            # Mit PPA (Strom immer kostenpflichtig) laedt nur die Waermepumpe den Speicher; der
            # Kessel (Wirkungsgrad ~1) springt nur fuer die aktuelle Last ein.
            hb_ziel = max(q - hw, 0.0) if ppa is not None else ziel - hw
            hb = min(p_bk, hb_ziel, (w - hw / jazl) * eta)
            direkt[i] = hw / jazl + hb / eta
            wp_direkt[i] = hw / jazl
            bk_direkt[i] = hb / eta
        erzeugt = hw + hb
        waerme_direkt[i] = erzeugt

        gedeckt = min(erzeugt, q)
        s_vor = s
        s = min(kap, s + (erzeugt - gedeckt))
        beladung[i] = s - s_vor
        rest = q - gedeckt

        entnahme = min(rest, s)
        s -= entnahme
        rest -= entnahme
        aus_speicher[i] = entnahme

        if rest > 1e-9:
            hw2 = min(p_wp - hw, rest)
            hb2 = min(p_bk - hb, rest - hw2)
            rueckfall[i] = hw2 / jazl + hb2 / eta
            wp_netz[i] = hw2 / jazl
            bk_netz[i] = hb2 / eta
            rest -= hw2 + hb2
        luecke[i] = max(rest, 0.0)
        stand[i] = s

    direkt_s = pd.Series(direkt, index=index)
    if ppa is not None:
        strompreis = pd.Series(
            ppa.preis_eur_pro_mwh + ppa.abgaben_direktleitung_eur_pro_mwh, index=index, dtype=float
        )
    elif st.direktstrom_bepreisung == "fest":
        strompreis = pd.Series(st.direktstrompreis_eur_pro_mwh, index=index, dtype=float)
    else:
        strompreis = preis.astype(float)
        if not config.regulatorik.netzentgeltbefreiung_direktanschluss:
            # Ohne Befreiung faellt auf den Direktstrom ebenfalls Netzentgelt an.
            strompreis = strompreis + config.wirtschaft.netzentgelt_eur_pro_mwh

    return pd.DataFrame(
        {
            "waermelast_kwh": waermelast_kwh,
            "strombedarf_wp_kwh": waermelast_kwh / cop_np,
            "cop": cop_np,
            "wp_betriebsbereit": wp_ok > 0,
            "erzeugung_kwh": wind,
            "marktpreis_eur_mwh": preis,
            "direktleitung_aktiv": aktiv,
            "notbetrieb": notbetrieb,
            "speicherstand_kwh": stand,
            "direktanschluss_kwh": direkt_s,
            "rueckfall_kwh": rueckfall,
            "strom_wp_direkt_kwh": wp_direkt,
            "strom_bk_direkt_kwh": bk_direkt,
            "strom_wp_netz_kwh": wp_netz,
            "strom_bk_netz_kwh": bk_netz,
            "waerme_direkt_kwh": waerme_direkt,
            "waerme_in_speicher_kwh": beladung,
            "waerme_aus_speicher_kwh": aus_speicher,
            "deckungsluecke_kwh": luecke,
            "direktstrom_preis_eur_mwh": strompreis,
            "direktstrom_kosten_eur": direkt_s / 1000 * strompreis,
        },
        index=index,
    )
