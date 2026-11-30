"""Streamlit-Oberflaeche fuer das LCOH-Tool.

Start (im Repo-Ordner, venv aktiv):
    pip install -e ".[gui]"
    streamlit run app.py

Die Oberflaeche nimmt eine YAML-Config als Grundlage, ueberschreibt die wichtigsten
Parameter ueber Eingabefelder und nimmt Zeitreihen per Upload entgegen. Gerechnet wird
mit derselben Funktion wie in der Kommandozeile (``berechne_projekt``).
Alle vorbelegten Zahlen stammen aus der gewaehlten Config und sind Platzhalter, bis
reale Projektdaten vorliegen.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd
import streamlit as st

from lcoh_tool.config import PpaConfig, SteuerungConfig, WindpowerlibConfig, load_config
from lcoh_tool.erzeugungsprofil import load_erzeugungsprofil
from lcoh_tool.marktpreise import load_marktpreise
from lcoh_tool.projekt import berechne_projekt
from lcoh_tool.waermebedarf import load_waermebedarf

CONFIG_ORDNER = Path(__file__).parent / "config"
SZENARIEN = {"best_case": "Best Case", "realistisch": "Realistisch", "worst_case": "Worst Case"}

st.set_page_config(page_title="LCOH-Tool", layout="wide")
st.title("LCOH-Tool: Power-to-Heat mit Direktleitung")
st.caption("Vorbelegte Werte stammen aus der gewaehlten Config und sind Platzhalter.")


# ---------------------------------------------------------------- Grundlage
configs = sorted(CONFIG_ORDNER.glob("*.yaml"))
if not configs:
    st.error(f"Keine Config im Ordner {CONFIG_ORDNER} gefunden.")
    st.stop()
config_datei = st.sidebar.selectbox("Grundlage (Config)", configs, format_func=lambda p: p.name)
basis = load_config(config_datei)
cfg = copy.deepcopy(basis)
w = cfg.wirtschaft

# ---------------------------------------------------------------- Eingaben
tab_profile, tab_technik, tab_wirtschaft, tab_strom = st.tabs(
    ["Zeitreihen", "Technik", "Wirtschaft", "Strombezug"]
)

with tab_profile:
    st.subheader("Referenzjahr")
    cfg.referenzjahr = int(st.number_input("Referenzjahr (Wetter/Markt)", 2015, 2030,
                                           value=cfg.referenzjahr or 2023, step=1))

    st.subheader("Winderzeugung")
    quelle_wind = st.radio("Quelle", ["CSV/WindPRO-Upload", "windpowerlib (Schnellabschaetzung)"],
                           index=1 if cfg.windpark.quelle == "windpowerlib" else 0, horizontal=True,
                           key="quelle_wind")
    wind_upload = None
    beispiel_wind = Path("data/erzeugungsprofil_beispiel.csv")
    if quelle_wind.startswith("CSV"):
        cfg.windpark.quelle = "csv"
        wind_upload = st.file_uploader("Erzeugungsprofil (CSV oder WindPRO-Export)", type=["csv", "txt"])
        cfg.windpark.windpro_block = st.radio(
            "WindPRO-Block", ["je_wea", "gesamt"], horizontal=True,
            index=0 if cfg.windpark.windpro_block == "je_wea" else 1,
        )
        if wind_upload is None:
            st.info(f"Ohne Upload: Beispielprofil `{beispiel_wind}` (nur 48 h).")
    else:
        cfg.windpark.quelle = "windpowerlib"
        wl = cfg.windpark.windpowerlib or WindpowerlibConfig(breitengrad=53.5, laengengrad=10.75)
        c1, c2 = st.columns(2)
        wl.breitengrad = c1.number_input("Breitengrad", -90.0, 90.0, float(wl.breitengrad), 0.01)
        wl.laengengrad = c2.number_input("Laengengrad", -180.0, 180.0, float(wl.laengengrad), 0.01)
        wl.anlagentyp = c1.text_input("Anlagentyp (windpowerlib-Datenbank)", wl.anlagentyp)
        wl.nabenhoehe_m = c2.number_input("Nabenhoehe [m]", 10.0, 250.0, float(wl.nabenhoehe_m))
        wl.anzahl_anlagen = int(c1.number_input("Anzahl WEA", 1, 50, int(wl.anzahl_anlagen)))
        wl.parkwirkungsgrad = c2.slider("Parkwirkungsgrad", 0.5, 1.0, float(wl.parkwirkungsgrad), 0.01)
        wl.wetterquelle = c1.selectbox("Wetterquelle", ["era5", "open_meteo"],
                                       index=0 if wl.wetterquelle != "open_meteo" else 1)
        wl.rauigkeitsquelle = c2.selectbox("Rauigkeit z0", ["auto", "era5", "konstant"],
                                           index=["auto", "era5", "konstant"].index(wl.rauigkeitsquelle))
        cfg.windpark.windpowerlib = wl
        st.caption("Wetterjahr = Referenzjahr. ERA5 braucht einen CDS-Account (~/.cdsapirc); der "
                   "erste Abruf dauert, danach liegt er im Cache. open_meteo nur nicht-kommerziell.")
    cfg.windpark.verfuegbarkeit = st.slider("Verfuegbarkeit WEA", 0.80, 1.0,
                                            float(cfg.windpark.verfuegbarkeit), 0.01)

    st.subheader("Waermelast")
    quelle_last = st.radio(
        "Quelle", ["CSV-Upload", "lpagg (aus Config)", "Jahreswert (Platzhalter-Profil)"],
        index=0, horizontal=True,
    )
    last_upload = None
    if quelle_last == "CSV-Upload":
        last_upload = st.file_uploader("Waermelast (CSV: zeitstempel, waermelast_kwh)", type=["csv"])
        if last_upload is None:
            st.info("Ohne Upload: Beispielprofil `data/waermelast_beispiel.csv`.")
    else:
        cfg.waermebedarf.jahreswaermebedarf_mwh = st.number_input(
            "Jahreswaermebedarf [MWh]", 0.0, value=float(cfg.waermebedarf.jahreswaermebedarf_mwh or 1000.0))
        if quelle_last.startswith("lpagg") and cfg.waermebedarf.lpagg is None:
            st.warning("Die gewaehlte Config enthaelt keinen lpagg-Block.")

with tab_technik:
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Waermepumpe**")
        cfg.waermepumpe.jazl = st.number_input("JAZ", 1.0, 8.0, float(cfg.waermepumpe.jazl), 0.1)
        cfg.waermepumpe.nennleistung_kw = st.number_input(
            "Nennleistung WP [kW]", 0.0, value=float(cfg.waermepumpe.nennleistung_kw))
    with c2:
        st.markdown("**Elektrodenkessel (Backup)**")
        cfg.backup.wirkungsgrad = st.number_input("Wirkungsgrad", 0.5, 1.0, float(cfg.backup.wirkungsgrad), 0.01)
        cfg.backup.nennleistung_kw = st.number_input(
            "Nennleistung Kessel [kW]", 0.0, value=float(cfg.backup.nennleistung_kw))
    with c3:
        st.markdown("**Waermespeicher**")
        cfg.speicher.kapazitaet_kwh = st.number_input(
            "Kapazitaet [kWh]", 0.0, value=float(cfg.speicher.kapazitaet_kwh), step=1000.0)
        cfg.speicher.verlust_pro_stunde = st.number_input(
            "Verlust je Stunde [-]", 0.0, 0.05, float(cfg.speicher.verlust_pro_stunde), 0.001, format="%.3f")

with tab_wirtschaft:
    c1, c2 = st.columns(2)
    with c1:
        w.wacc = st.number_input("WACC [-]", 0.0, 0.2, float(w.wacc), 0.005, format="%.3f")
        w.abschreibungsdauer_jahre = int(st.number_input("Betrachtungsdauer [a]", 1, 40, int(w.abschreibungsdauer_jahre)))
        w.opex_fix_eur_pro_jahr = st.number_input("Fixe OPEX [EUR/a]", 0.0, value=float(w.opex_fix_eur_pro_jahr))
    with c2:
        w.capex_waermepumpe_eur = st.number_input("CAPEX Waermepumpe [EUR]", 0.0, value=float(w.capex_waermepumpe_eur))
        w.capex_backup_eur = st.number_input("CAPEX Elektrodenkessel [EUR]", 0.0, value=float(w.capex_backup_eur))
        w.capex_speicher_eur = st.number_input("CAPEX Speicher [EUR]", 0.0, value=float(w.capex_speicher_eur))
        w.capex_anschluss_eur = st.number_input("CAPEX Direktleitung [EUR]", 0.0, value=float(w.capex_anschluss_eur))
        w.capex_netzanschluss_eur = st.number_input("CAPEX Netzanschluss [EUR]", 0.0, value=float(w.capex_netzanschluss_eur))

with tab_strom:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Netzbezug**")
        w.strompreisszenario_aktiv = st.selectbox(
            "Aktives Strompreisszenario", list(SZENARIEN), format_func=SZENARIEN.get,
            index=list(SZENARIEN).index(w.strompreisszenario_aktiv))
        sp = w.strompreisszenarien
        sp.best_case_eur_pro_mwh = st.number_input("Strompreis Best Case [EUR/MWh]", value=float(sp.best_case_eur_pro_mwh))
        sp.realistisch_eur_pro_mwh = st.number_input("Strompreis realistisch [EUR/MWh]", value=float(sp.realistisch_eur_pro_mwh))
        sp.worst_case_eur_pro_mwh = st.number_input("Strompreis Worst Case [EUR/MWh]", value=float(sp.worst_case_eur_pro_mwh))
        w.netzentgelt_eur_pro_mwh = st.number_input("Netzentgelt Arbeitspreis [EUR/MWh]", 0.0, value=float(w.netzentgelt_eur_pro_mwh))
        w.leistungspreis_eur_pro_kw_a = st.number_input("Leistungspreis [EUR/(kW*a)]", 0.0, value=float(w.leistungspreis_eur_pro_kw_a))
        w.abgaben_eur_pro_mwh = st.number_input("Umlagen/Steuern Netzbezug [EUR/MWh]", 0.0, value=float(w.abgaben_eur_pro_mwh))
    with c2:
        st.markdown("**Betriebsweise Direktleitung**")
        modus = st.radio("Modus", ["PPA (fester Preis)", "Marktpreisgesteuert (ENTSO-E)"],
                         index=0 if cfg.ppa is not None else 1)
        if cfg.steuerung is None:
            cfg.steuerung = SteuerungConfig()
        preis_upload = None
        if modus.startswith("PPA"):
            ppa = cfg.ppa or PpaConfig(preis_eur_pro_mwh=60.0)
            ppa.preis_eur_pro_mwh = st.number_input("PPA-Preis [EUR/MWh]", value=float(ppa.preis_eur_pro_mwh))
            ppa.sleeving_eur_pro_mwh = st.number_input("Sleeving (nur PPA ueber Netz) [EUR/MWh]", 0.0, value=float(ppa.sleeving_eur_pro_mwh))
            ppa.abgaben_direktleitung_eur_pro_mwh = st.number_input(
                "Abgaben auf Direktstrom [EUR/MWh]", 0.0, value=float(ppa.abgaben_direktleitung_eur_pro_mwh))
            cfg.ppa = ppa
        else:
            cfg.ppa = None
            cfg.steuerung.preisschwelle_eur_pro_mwh = st.number_input(
                "Preisschwelle Direktleitung [EUR/MWh]", value=float(cfg.steuerung.preisschwelle_eur_pro_mwh))
            preis_upload = st.file_uploader("Marktpreise (optional, CSV: zeitstempel, preis_eur_mwh)", type=["csv"])
            cache = Path(cfg.steuerung.marktpreis_cache_ordner) / f"marktpreise_{cfg.referenzjahr}.csv"
            if preis_upload is None:
                if cache.exists():
                    st.info(f"Ohne Upload: ENTSO-E-Cache `{cache}`.")
                else:
                    st.warning(f"Kein Cache `{cache}`: Abruf ueber ENTSO-E (Token in ENTSOE_API_KEY noetig).")

# ---------------------------------------------------------------- Rechnen
if not st.sidebar.button("Berechnen", type="primary", width="stretch"):
    st.sidebar.info("Parameter einstellen und auf **Berechnen** klicken.")
    st.stop()

try:
    with st.spinner("Rechne ..."):
        erzeugung = None  # windpowerlib: berechne_projekt erzeugt das Profil selbst
        if cfg.windpark.quelle == "csv":
            erzeugung = load_erzeugungsprofil(wind_upload or beispiel_wind, cfg.windpark.windpro_block)
        waermelast = None
        if quelle_last == "CSV-Upload":
            waermelast = load_waermebedarf(last_upload or Path("data/waermelast_beispiel.csv"))
        elif quelle_last.startswith("Jahreswert"):
            cfg.waermebedarf.waermelast_pfad = None
            cfg.waermebedarf.lpagg = None
        else:
            cfg.waermebedarf.waermelast_pfad = None
        marktpreise = load_marktpreise(preis_upload) if preis_upload is not None else None
        erg = berechne_projekt(cfg, erzeugungsprofil=erzeugung, waermelastprofil=waermelast,
                               marktpreisprofil=marktpreise)
except Exception as e:  # Fehler verstaendlich anzeigen statt App-Absturz
    st.error(f"Berechnung fehlgeschlagen: {e}")
    st.stop()

# ---------------------------------------------------------------- Ergebnisse
v, k, aktiv = erg.vergleich, erg.kennzahlen, erg.config.wirtschaft.strompreisszenario_aktiv
st.header("Ergebnis")
if len(erg.bilanz) < 8760:
    st.warning(f"Die Bilanz umfasst nur {len(erg.bilanz)} Stunden statt eines Jahres (z. B. die "
               "48-h-Beispieldateien). Die LCOH sind dann nicht aussagekraeftig, weil die "
               "Jahreskapitalkosten auf eine zu kleine Waermemenge verteilt werden.")
m = st.columns(4)
m[0].metric("LCOH mit Direktleitung", f"{v.lcoh_direktleitung_eur_pro_mwh[aktiv]:.1f} EUR/MWh")
if v.lcoh_ppa_netz_eur_pro_mwh is not None:
    m[1].metric("LCOH PPA ueber Netz", f"{v.lcoh_ppa_netz_eur_pro_mwh[aktiv]:.1f} EUR/MWh")
    breakeven = v.breakeven_vs_ppa_netz_eur[aktiv]
else:
    m[1].metric("LCOH reiner Netzbezug", f"{v.lcoh_netzbezug_eur_pro_mwh[aktiv]:.1f} EUR/MWh")
    breakeven = v.breakeven_leitungskosten_eur[aktiv]
m[2].metric("Break-even Leitungskosten", f"{breakeven / 1000:,.0f} kEUR",
            delta=f"{(breakeven - v.leitungskosten_aktuell_eur) / 1000:,.0f} kEUR ggue. Annahme")
m[3].metric("Direktleitung lohnt sich", "ja" if v.direktleitung_lohnt_sich else "nein")

zeilen = {"Netzbezug ohne PPA": v.lcoh_netzbezug_eur_pro_mwh}
if v.lcoh_ppa_netz_eur_pro_mwh is not None:
    zeilen["PPA ueber Netz"] = v.lcoh_ppa_netz_eur_pro_mwh
zeilen["Mit Direktleitung"] = v.lcoh_direktleitung_eur_pro_mwh
tabelle = pd.DataFrame(zeilen).T.rename(columns=SZENARIEN)
st.subheader("LCOH je Fall und Strompreisszenario [EUR/MWh]")
st.dataframe(tabelle.style.format("{:.1f}"), width="stretch")
if erg.lcoh.lcoh_fossile_referenz_eur_pro_mwh is not None:
    st.caption(f"Fossile Referenz: {erg.lcoh.lcoh_fossile_referenz_eur_pro_mwh:.1f} EUR/MWh")

for hinweis in k.hinweise:
    st.warning(hinweis)

with st.expander("Kennzahlen"):
    st.dataframe(pd.Series({
        "Erzeugung WEA [MWh]": k.erzeugung_mwh,
        "Volllaststunden WEA [h]": k.erzeugung_volllaststunden,
        "Waermebedarf [MWh]": k.waermebedarf_mwh,
        "Waermespitzenlast [kW]": k.waermelast_spitze_kw,
        "Strombedarf WP [MWh]": k.strombedarf_wp_mwh,
        "Direktstrom [MWh]": k.direktstrom_mwh,
        "Netzbezug/Rueckfall [MWh]": k.rueckfall_mwh,
        "Anteil Direktleitung [%]": erg.anteil_direktanschluss_prozent,
        "Stunden Direktleitung aktiv": k.direktleitung_stunden,
        "Stunden Notbetrieb": k.notbetrieb_stunden,
        "Ungedeckte Waerme [MWh]": k.deckungsluecke_mwh,
    }, name="Wert").round(1), width="stretch")

st.subheader("Zeitreihen")
b = erg.bilanz
monat = b[["waermelast_kwh", "direktanschluss_kwh", "rueckfall_kwh"]].resample("MS").sum() / 1000
monat.index = monat.index.strftime("%b")
st.markdown("Monatssummen [MWh]")
st.bar_chart(monat.rename(columns={"waermelast_kwh": "Waermelast", "direktanschluss_kwh": "Direktstrom",
                                   "rueckfall_kwh": "Netzbezug"}), stack=False)
if "speicherstand_kwh" in b:
    st.markdown("Speicherfuellstand [kWh]")
    st.line_chart(b["speicherstand_kwh"])

st.download_button("Stundenbilanz als CSV", b.to_csv().encode("utf-8"),
                   file_name=f"bilanz_{cfg.referenzjahr}.csv", mime="text/csv")
