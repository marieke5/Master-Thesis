"""Streamlit-Oberflaeche fuer das LCOH-Tool.

Start (im Repo-Ordner, venv aktiv):
    pip install -e ".[gui]"
    streamlit run app.py

Zwei Seiten: **Eingabe** (alle Parameter, Karte fuer die Standorte, Uploads) und **Ergebnis**
(Kennzahlen, Vergleich, Zeitreihen, Sensitivitaet). Grundlage ist genau eine vollstaendige Config
(``config/standard.yaml``); die Maske ueberschreibt deren Werte. Gerechnet wird mit derselben Funktion
wie in der Kommandozeile (``berechne_projekt``). Alle vorbelegten Zahlen sind Platzhalter.
"""

from __future__ import annotations

import copy
import io
import math
import re
from pathlib import Path

import pandas as pd
import streamlit as st

from lcoh_tool.config import (
    GebaeudetypConfig,
    LpaggConfig,
    PpaConfig,
    SteuerungConfig,
    WindpowerlibConfig,
    load_config,
)
from lcoh_tool.erzeugungsprofil import load_erzeugungsprofil
from lcoh_tool.marktpreise import load_marktpreise
from lcoh_tool.projekt import berechne_projekt
from lcoh_tool.variation import variiere
from lcoh_tool.waermebedarf import load_waermebedarf

CONFIG_PFAD = Path(__file__).parent / "config" / "standard.yaml"
BEISPIEL_WIND = Path("data/erzeugungsprofil_beispiel.csv")
BEISPIEL_LAST = Path("data/waermelast_beispiel.csv")
GEBAEUDETYPEN = ["EFH", "MFH", "GHD/G1", "GHA/G4"]  # weitere BDEW-Typen: in der YAML-Config
WOHNGEBAEUDE = ("EFH", "MFH")
BUNDESLAENDER = ["BW", "BY", "BE", "BB", "HB", "HH", "HE", "MV", "NI", "NW", "RP", "SL", "SN", "ST", "SH", "TH"]
QUELLEN_WIND = ["CSV/WindPRO-Upload", "windpowerlib (Schnellabschaetzung)"]
QUELLEN_LAST = ["CSV-Upload", "lpagg (Gebaeudetypen waehlen)", "Jahreswert (Platzhalter-Profil)"]
MODI = ["PPA (fester Preis)", "Marktpreisgesteuert (ENTSO-E)"]

st.set_page_config(page_title="LCOH-Tool", layout="wide")


# ------------------------------------------------------------------ Zustand
def zustand() -> tuple:
    """Config, Auswahl-Eingaben, Uploads und Ergebnis bleiben beim Seitenwechsel erhalten."""
    s = st.session_state
    if "cfg" not in s:
        s["cfg"] = load_config(CONFIG_PFAD)
        lp = s["cfg"].waermebedarf.lpagg
        wl = s["cfg"].windpark.windpowerlib
        s["eingaben"] = {
            "quelle_wind": QUELLEN_WIND[0],
            "quelle_last": QUELLEN_LAST[0],
            "modus": MODI[0] if s["cfg"].ppa is not None else MODI[1],
            "standort_setzen": "Windpark",
            "waermenetz": (lp.breitengrad, lp.laengengrad) if lp and lp.breitengrad else (wl.breitengrad, wl.laengengrad),
            "letzter_klick": None,
            "netzpreise": "",
        }
        s["uploads"] = {"wind": None, "last": None, "preis": None}
        s["ergebnis"] = None
    return s["cfg"], s["eingaben"], s["uploads"]


def merke_upload(uploads: dict, schluessel: str, datei) -> None:
    """Behaelt den Inhalt eines Uploads auch nach einem Seitenwechsel."""
    if datei is not None:
        uploads[schluessel] = (datei.name, datei.getvalue())
    if uploads[schluessel] is not None:
        st.caption(f"Verwendet: `{uploads[schluessel][0]}`")


def als_datei(upload):
    if upload is None:
        return None
    datei = io.BytesIO(upload[1])
    datei.name = upload[0]
    return datei


def abstand_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Luftlinie zwischen zwei Koordinaten (Haversine)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


# ------------------------------------------------------------------ Karte
def _zug_melder_klasse():
    """MacroElement: meldet das Ende eines Pin-Zugs als Klick (Position + Name) an streamlit-folium."""
    from branca.element import MacroElement
    from jinja2 import Template

    class ZugMelder(MacroElement):
        _template = Template(
            "{% macro script(this, kwargs) %}"
            "{{ this.marker_name }}.on('dragend', function() { "
            "{{ this.marker_name }}.fire('click', { latlng: {{ this.marker_name }}.getLatLng() }, true); });"
            "{% endmacro %}")

        def __init__(self, marker):
            super().__init__()
            self._name = "ZugMelder"
            self.marker_name = marker.get_name()

    return ZugMelder


def karte_standorte(cfg, E) -> None:
    """Karte mit Windpark und Waermenetz; Klick setzt den gewaehlten Standort."""
    wl = cfg.windpark.windpowerlib
    wind = (wl.breitengrad, wl.laengengrad)
    netz = E["waermenetz"]
    links, rechts = st.columns([1, 2])

    with rechts:  # zuerst zeichnen, damit ein Klick vor den Eingabefeldern verarbeitet wird
        try:
            import folium
            from streamlit_folium import st_folium
        except ImportError:
            st.warning('Fuer die Karte: pip install -e ".[gui]" (streamlit-folium).')
            st.map(pd.DataFrame({"lat": [wind[0], netz[0]], "lon": [wind[1], netz[1]]}))
        else:
            mitte = ((wind[0] + netz[0]) / 2, (wind[1] + netz[1]) / 2)
            km = abstand_km(wind, netz)
            zoom = 12 if km < 5 else 10 if km < 20 else 9 if km < 60 else 7
            karte = folium.Map(location=mitte, zoom_start=zoom, control_scale=True)
            for pos, name, farbe, symbol in ((wind, "Windpark", "green", "bolt"),
                                             (netz, "Waermenetz", "red", "fire")):
                marker = folium.Marker(pos, tooltip=name, draggable=True,
                                       icon=folium.Icon(color=farbe, icon=symbol, prefix="fa"))
                marker.add_to(karte)
                karte.add_child(_zug_melder_klasse()(marker))  # Ziehen wird als Klick auf den Marker gemeldet
            folium.PolyLine([wind, netz], color="gray", weight=2, dash_array="6").add_to(karte)
            antwort = st_folium(karte, height=430, use_container_width=True, key="karte",
                                returned_objects=["last_clicked", "last_object_clicked", "last_object_clicked_tooltip"])
            gezogen = antwort.get("last_object_clicked") if antwort else None
            name = antwort.get("last_object_clicked_tooltip") if antwort else None
            if gezogen and name in ("Windpark", "Waermenetz") and gezogen != E.get("letzter_zug"):
                E["letzter_zug"] = gezogen
                E["letzter_klick"] = antwort.get("last_clicked")  # Zug nicht zusaetzlich als Karten-Klick werten
                neu = (round(gezogen["lat"], 4), round(gezogen["lng"], 4))
                if name == "Windpark":
                    wl.breitengrad, wl.laengengrad = neu
                else:
                    E["waermenetz"] = neu
                st.rerun()
            klick = antwort.get("last_clicked") if antwort else None
            if klick and klick != E["letzter_klick"]:
                E["letzter_klick"] = klick
                neu = (round(klick["lat"], 4), round(klick["lng"], 4))
                if E["standort_setzen"] == "Windpark":
                    wl.breitengrad, wl.laengengrad = neu
                else:
                    E["waermenetz"] = neu
                st.rerun()

    with links:
        E["standort_setzen"] = st.radio(
            "Klick auf die Karte setzt den Standort von ... (oder Pins ziehen)", ["Windpark", "Waermenetz"],
            index=["Windpark", "Waermenetz"].index(E["standort_setzen"]), horizontal=True)
        st.markdown("**Windpark**")
        c1, c2 = st.columns(2)
        wl.breitengrad = c1.number_input("Breitengrad Windpark", -90.0, 90.0, float(wl.breitengrad), 0.0001,
                                         format="%.4f")
        wl.laengengrad = c2.number_input("Laengengrad Windpark", -180.0, 180.0, float(wl.laengengrad), 0.0001,
                                         format="%.4f")
        st.markdown("**Waermenetz / Waermeerzeuger**")
        c3, c4 = st.columns(2)
        lat = c3.number_input("Breitengrad Waermenetz", -90.0, 90.0, float(E["waermenetz"][0]), 0.0001,
                              format="%.4f")
        lon = c4.number_input("Laengengrad Waermenetz", -180.0, 180.0, float(E["waermenetz"][1]), 0.0001,
                              format="%.4f")
        E["waermenetz"] = (lat, lon)
        st.metric("Luftlinie Windpark - Waermenetz", f"{abstand_km((wl.breitengrad, wl.laengengrad), E['waermenetz']):.1f} km")
        st.caption("Der Windpark-Standort steuert das ERA5-Wetter fuer windpowerlib, der Waermenetz-Standort die "
                   "ERA5-Temperatur fuer lpagg. Die Entfernung ist ein Anhaltspunkt fuer die Leitungskosten.")


# ------------------------------------------------------------------ WEA-Auswahl
def wea_auswahl(wl: WindpowerlibConfig) -> None:
    """Dropdown mit den WEA-Typen der windpowerlib-Datenbank; Leistung und Nabenhoehe erscheinen automatisch."""
    c1, c2 = st.columns(2)
    try:
        from lcoh_tool.wea_katalog import bezeichnung, lade_wea_katalog

        katalog = st.session_state.setdefault("wea_katalog", lade_wea_katalog())
    except ImportError:
        wl.anlagentyp = c1.text_input("Anlagentyp (windpowerlib-Datenbank)", wl.anlagentyp)
        wl.nabenhoehe_m = c2.number_input("Nabenhoehe [m]", 10.0, 250.0, float(wl.nabenhoehe_m))
        st.warning('windpowerlib fehlt: pip install -e ".[wind]" fuer das Auswahlmenue.')
        return

    typen = katalog["turbine_type"].tolist()
    index = typen.index(wl.anlagentyp) if wl.anlagentyp in typen else 0
    typ = c1.selectbox("Anlagentyp (windpowerlib-Datenbank)", typen, index=index,
                       format_func=lambda t: bezeichnung(katalog[katalog.turbine_type == t].iloc[0]))
    wea = katalog[katalog.turbine_type == typ].iloc[0]
    wl.anlagentyp = typ
    hoehen = [float(h) for h in wea["nabenhoehen_m"]]
    if hoehen:
        stand = float(wl.nabenhoehe_m)
        wl.nabenhoehe_m = float(c2.selectbox("Nabenhoehe [m]", hoehen,
                                             index=hoehen.index(stand) if stand in hoehen else len(hoehen) - 1,
                                             format_func=lambda h: f"{h:g}"))
    else:
        wl.nabenhoehe_m = c2.number_input("Nabenhoehe [m] (keine Angabe in der Datenbank)", 10.0, 250.0,
                                          float(wl.nabenhoehe_m))
    wl.anzahl_anlagen = int(c1.number_input("Anzahl WEA", 1, 50, int(wl.anzahl_anlagen)))
    wl.parkwirkungsgrad = c2.slider("Parkwirkungsgrad", 0.5, 1.0, float(wl.parkwirkungsgrad), 0.01)
    m = st.columns(4)
    m[0].metric("Nennleistung je WEA", f"{wea['nennleistung_kw'] / 1000:.2f} MW".replace(".", ","))
    m[1].metric("Nabenhoehe", f"{wl.nabenhoehe_m:g} m")
    rotor = wea["rotordurchmesser_m"]
    m[2].metric("Rotordurchmesser", f"{rotor:g} m" if pd.notna(rotor) else "-")
    m[3].metric("Parkleistung", f"{wea['nennleistung_kw'] * wl.anzahl_anlagen / 1000:.2f} MW".replace(".", ","))


# ------------------------------------------------------------------ Seite Eingabe
def berechnen_knopf(schluessel: str) -> None:
    """Berechnen-Knopf links oben; setzt nur ein Flag, damit die Eingabeseite erst alle Felder uebernimmt."""
    def _setze():
        st.session_state["_rechnen"] = True
    links, _ = st.columns([1, 3])
    links.button("Berechnen", type="primary", width="stretch", key=schluessel, on_click=_setze)


def seite_eingabe() -> None:
    cfg, E, U = zustand()
    w = cfg.wirtschaft
    st.title("LCOH-Tool: Power-to-Heat mit Direktleitung")
    st.caption("Eingabe aller Parameter. Vorbelegte Werte stammen aus `config/standard.yaml` und sind Platzhalter. "
               "Zum Rechnen unten auf **Berechnen** klicken; das Ergebnis erscheint auf der Seite **Ergebnis**.")
    berechnen_knopf("berechnen_eingabe")
    cfg.projektname = st.text_input("Projektname", cfg.projektname)

    t_standort, t_profile, t_technik, t_wirtschaft, t_strom = st.tabs(
        ["Standort", "Zeitreihen", "Technik", "Wirtschaft", "Strombezug"])

    with t_standort:
        if cfg.windpark.windpowerlib is None:
            cfg.windpark.windpowerlib = WindpowerlibConfig(breitengrad=53.5, laengengrad=10.6)
        karte_standorte(cfg, E)

    with t_profile:
        st.subheader("Referenzjahr")
        cfg.referenzjahr = int(st.number_input("Referenzjahr (Wetter/Markt)", 2015, 2030,
                                               value=cfg.referenzjahr or 2023, step=1))

        st.subheader("Winderzeugung")
        E["quelle_wind"] = st.radio("Quelle", QUELLEN_WIND, index=QUELLEN_WIND.index(E["quelle_wind"]),
                                    horizontal=True)
        if E["quelle_wind"] == QUELLEN_WIND[0]:
            cfg.windpark.quelle = "csv"
            merke_upload(U, "wind", st.file_uploader("Erzeugungsprofil (CSV oder WindPRO-Export)", type=["csv", "txt"]))
            cfg.windpark.windpro_block = st.radio(
                "WindPRO-Block", ["je_wea", "gesamt"], horizontal=True,
                index=0 if cfg.windpark.windpro_block == "je_wea" else 1)
            if U["wind"] is None:
                st.info(f"Ohne Upload: Beispielprofil `{BEISPIEL_WIND}` (nur 48 h).")
        else:
            cfg.windpark.quelle = "windpowerlib"
            wl = cfg.windpark.windpowerlib
            wea_auswahl(wl)
            wl.rauigkeitsquelle = st.selectbox("Rauigkeit z0", ["auto", "era5", "konstant"],
                                               index=["auto", "era5", "konstant"].index(wl.rauigkeitsquelle))
            st.caption("Wetterquelle: ERA5 (fest), Wetterjahr = Referenzjahr, Standort siehe Tab Standort. ERA5 braucht "
                       "einen CDS-Account (~/.cdsapirc); der erste Abruf dauert, danach liegt er im Cache.")
        cfg.windpark.verfuegbarkeit = st.slider("Verfuegbarkeit WEA", 0.80, 1.0,
                                                float(cfg.windpark.verfuegbarkeit), 0.01)

        st.subheader("Waermelast")
        E["quelle_last"] = st.radio("Quelle", QUELLEN_LAST, index=QUELLEN_LAST.index(E["quelle_last"]),
                                    horizontal=True)
        if E["quelle_last"] == QUELLEN_LAST[0]:
            merke_upload(U, "last", st.file_uploader("Waermelast (CSV: zeitstempel, waermelast_kwh)", type=["csv"]))
            if U["last"] is None:
                st.info(f"Ohne Upload: Beispielprofil `{BEISPIEL_LAST}`.")
        else:
            cfg.waermebedarf.jahreswaermebedarf_mwh = st.number_input(
                "Jahreswaermebedarf [MWh]", 0.0, value=float(cfg.waermebedarf.jahreswaermebedarf_mwh or 1000.0))
        if E["quelle_last"] == QUELLEN_LAST[1]:
            gebaeude_eingabe(cfg, E)

    with t_technik:
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("**Waermepumpe**")
            wp = cfg.waermepumpe
            wp.jazl = st.number_input("JAZ", 1.0, 8.0, float(wp.jazl), 0.1)
            wp.nennleistung_kw = st.number_input("Nennleistung WP [kW]", 0.0, value=float(wp.nennleistung_kw))
            wp.verfuegbarkeit = st.slider(
                "Verfuegbarkeit WP (Stoerung/Defekt)", 0.80, 1.0, float(wp.verfuegbarkeit), 0.01,
                help="Anteil der Jahresstunden, in denen die WP laeuft. Ausfaelle sind zufaellige, reproduzierbare Bloecke.")
            wp.ausfall_dauer_h = int(st.number_input("Dauer eines Ausfalls [h]", 1, 1000, int(wp.ausfall_dauer_h),
                                                     help="Laenge eines einzelnen Ausfallblocks."))
            wp.ausfall_seed = int(st.number_input("Zufallsmuster (Seed)", 0, 99999, int(wp.ausfall_seed),
                                                  help="Bestimmt, wann die Ausfaelle ueber das Jahr verteilt liegen. "
                                                       "Gleicher Wert = gleiche Verteilung, anderer Wert = andere."))
            ausfall_h = round((1 - wp.verfuegbarkeit) * 8760)
            st.caption(f"= ca. {ausfall_h} Ausfallstunden im Jahr, zufaellig auf Bloecke von {wp.ausfall_dauer_h} h verteilt.")
            wp.wartung_tage = st.number_input("Wartung [Tage am Stueck]", 0.0, 60.0, float(wp.wartung_tage), 1.0,
                                              help="Geplanter Stillstand der WP, 0 = keine Wartung.")
            if wp.wartung_tage > 0:
                monat, tag = (int(x) for x in str(wp.wartung_start).split("-"))
                start = st.date_input("Wartungsbeginn", pd.Timestamp(2023, monat, tag).date(), format="DD.MM.YYYY")
                wp.wartung_start = f"{start.month:02d}-{start.day:02d}"
        with c2:
            st.markdown("**Elektrodenkessel (Backup)**")
            cfg.backup.wirkungsgrad = st.number_input("Wirkungsgrad", 0.5, 1.0, float(cfg.backup.wirkungsgrad), 0.01)
            cfg.backup.nennleistung_kw = st.number_input("Nennleistung Kessel [kW]", 0.0,
                                                         value=float(cfg.backup.nennleistung_kw))
        with c3:
            st.markdown("**Waermespeicher**")
            cfg.speicher.kapazitaet_kwh = st.number_input("Kapazitaet [kWh]", 0.0,
                                                          value=float(cfg.speicher.kapazitaet_kwh), step=1000.0)
            cfg.speicher.verlust_pro_stunde = st.number_input(
                "Verlust je Stunde [-]", 0.0, 0.05, float(cfg.speicher.verlust_pro_stunde), 0.001, format="%.3f")

    with t_wirtschaft:
        c1, c2 = st.columns(2)
        with c1:
            w.wacc = st.number_input("WACC [-]", 0.0, 0.2, float(w.wacc), 0.005, format="%.3f")
            w.abschreibungsdauer_jahre = int(st.number_input("Betrachtungsdauer [a]", 1, 40,
                                                             int(w.abschreibungsdauer_jahre)))
            w.opex_fix_eur_pro_jahr = st.number_input("Fixe OPEX [EUR/a]", 0.0, value=float(w.opex_fix_eur_pro_jahr))
        with c2:
            w.capex_waermepumpe_eur = st.number_input("CAPEX Waermepumpe [EUR]", 0.0, value=float(w.capex_waermepumpe_eur))
            w.capex_backup_eur = st.number_input("CAPEX Elektrodenkessel [EUR]", 0.0, value=float(w.capex_backup_eur))
            w.capex_speicher_eur = st.number_input("CAPEX Speicher [EUR]", 0.0, value=float(w.capex_speicher_eur))
            w.capex_anschluss_eur = st.number_input("CAPEX Direktleitung [EUR]", 0.0, value=float(w.capex_anschluss_eur))
            w.capex_netzanschluss_eur = st.number_input("CAPEX Netzanschluss [EUR]", 0.0,
                                                        value=float(w.capex_netzanschluss_eur))

    with t_strom:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Netzbezug**")
            w.netzstrompreis_eur_pro_mwh = st.number_input(
                "Netzstrompreis (Energie, Rueckfall) [EUR/MWh]", 0.0, value=float(w.netzstrompreis_eur_pro_mwh),
                help="Ein Wert fuer den Hauptlauf.")
            E["netzpreise"] = st.text_input(
                "Weitere Netzstrompreise fuer Sensitivitaet [EUR/MWh]", E["netzpreise"],
                help="Optional, z. B. 70, 90, 130. Leer lassen = keine Sensitivitaetsrechnung.")
            w.netzentgelt_eur_pro_mwh = st.number_input("Netzentgelt Arbeitspreis [EUR/MWh]", 0.0,
                                                        value=float(w.netzentgelt_eur_pro_mwh))
            w.leistungspreis_eur_pro_kw_a = st.number_input("Leistungspreis [EUR/(kW*a)]", 0.0,
                                                            value=float(w.leistungspreis_eur_pro_kw_a))
            w.abgaben_eur_pro_mwh = st.number_input("Umlagen/Steuern Netzbezug [EUR/MWh]", 0.0,
                                                    value=float(w.abgaben_eur_pro_mwh))
        with c2:
            st.markdown("**Betriebsweise Direktleitung**")
            E["modus"] = st.radio("Modus", MODI, index=MODI.index(E["modus"]))
            if cfg.steuerung is None:
                cfg.steuerung = SteuerungConfig()
            if E["modus"] == MODI[0]:
                ppa = cfg.ppa or PpaConfig(preis_eur_pro_mwh=60.0)
                ppa.preis_eur_pro_mwh = st.number_input("PPA-Preis [EUR/MWh]", value=float(ppa.preis_eur_pro_mwh))
                ppa.sleeving_eur_pro_mwh = st.number_input("Sleeving (nur PPA ueber Netz) [EUR/MWh]", 0.0,
                                                           value=float(ppa.sleeving_eur_pro_mwh))
                ppa.abgaben_direktleitung_eur_pro_mwh = st.number_input(
                    "Abgaben auf Direktstrom [EUR/MWh]", 0.0, value=float(ppa.abgaben_direktleitung_eur_pro_mwh))
                cfg.ppa = ppa
            else:
                cfg.ppa = None
                cfg.steuerung.preisschwelle_eur_pro_mwh = st.number_input(
                    "Preisschwelle Direktleitung [EUR/MWh]", value=float(cfg.steuerung.preisschwelle_eur_pro_mwh))
                merke_upload(U, "preis", st.file_uploader(
                    "Marktpreise (optional, CSV: zeitstempel, preis_eur_mwh)", type=["csv"]))
                cache = Path(cfg.steuerung.marktpreis_cache_ordner) / f"marktpreise_{cfg.referenzjahr}.csv"
                if U["preis"] is None:
                    if cache.exists():
                        st.info(f"Ohne Upload: ENTSO-E-Cache `{cache}`.")
                    else:
                        st.warning(f"Kein Cache `{cache}`: Abruf ueber ENTSO-E (Token in ENTSOE_API_KEY noetig).")

    st.divider()
    if st.session_state.pop("_rechnen", False):  # Button oben: erst nach Uebernahme aller Eingaben rechnen
        rechne(cfg, E, U)


def gebaeude_eingabe(cfg, E) -> None:
    """Gebaeudetypen fuer lpagg waehlen (Tabelle) plus Wetter-/Kalendereinstellungen."""
    lp = cfg.waermebedarf.lpagg or LpaggConfig(gebaeude={})
    st.markdown("**Gebaeude (lpagg)**: Zeilen hinzufuegen oder loeschen, Typ aus der Liste waehlen.")
    vorlage = pd.DataFrame(
        [
            {"Typ": g.house_type, "Anzahl": g.anzahl, "Heizwaerme je Gebaeude [kWh/a]": g.q_heiz_a_kwh,
             "Personen": g.n_pers, "Wohneinheiten": g.n_we, "Gleichzeitigkeit (sigma)": g.sigma}
            for g in lp.gebaeude.values()
        ]
        or [{"Typ": "EFH", "Anzahl": 1, "Heizwaerme je Gebaeude [kWh/a]": None,
             "Personen": 3, "Wohneinheiten": 1, "Gleichzeitigkeit (sigma)": 4}]
    )
    tabelle = st.data_editor(
        vorlage, num_rows="dynamic", width="stretch", key="lpagg_gebaeude",
        column_config={
            "Typ": st.column_config.SelectboxColumn("Typ", options=GEBAEUDETYPEN, required=True),
            "Anzahl": st.column_config.NumberColumn("Anzahl", min_value=1, step=1, default=1, required=True),
            "Heizwaerme je Gebaeude [kWh/a]": st.column_config.NumberColumn(
                "Heizwaerme je Gebaeude [kWh/a]", min_value=0.0,
                help="Optional. Nur das Verhaeltnis zwischen den Typen zaehlt; das Profil wird auf den Jahreswert skaliert."),
            "Personen": st.column_config.NumberColumn("Personen", min_value=0, step=1, default=0),
            "Wohneinheiten": st.column_config.NumberColumn("Wohneinheiten", min_value=0, step=1, default=0),
            "Gleichzeitigkeit (sigma)": st.column_config.NumberColumn(
                "Gleichzeitigkeit (sigma)", min_value=0, step=1, default=0,
                help="Zeitversatz der Kopien eines Typs in Zeitschritten."),
        },
    )
    gebaeude = {}
    for i, z in enumerate(tabelle.dropna(subset=["Typ"]).itertuples(index=False), start=1):
        typ, anzahl, q_heiz, pers, we, sigma = z
        wohn = typ in WOHNGEBAEUDE
        gebaeude[f"{typ}_{i}"] = GebaeudetypConfig(
            house_type=typ, anzahl=int(anzahl), q_heiz_a_kwh=None if pd.isna(q_heiz) else float(q_heiz),
            n_pers=0 if pd.isna(pers) else int(pers), n_we=0 if pd.isna(we) else int(we),
            sigma=0 if pd.isna(sigma) else int(sigma),
            q_tww_a_kwh="calculate" if wohn else 0.0, w_a_kwh="calculate" if wohn else 0.0,
        )
    lp.gebaeude = gebaeude
    c2, c3 = st.columns(2)
    lp.jahr = int(c2.number_input("Kalenderjahr der Last", 2020, 2060, int(lp.jahr), 1,
                                  help="Bestimmt Wochentage und Feiertage."))
    lp.feiertage_bundesland = c3.selectbox(
        "Bundesland (Feiertage)", BUNDESLAENDER,
        index=BUNDESLAENDER.index(lp.feiertage_bundesland) if lp.feiertage_bundesland in BUNDESLAENDER
        else BUNDESLAENDER.index("SH"))
    lp.breitengrad, lp.laengengrad = E["waermenetz"]
    st.caption(f"Wetter: ERA5-Temperatur des Referenzjahrs am Waermenetz-Standort "
               f"{lp.breitengrad:.4f}, {lp.laengengrad:.4f} (Tab Standort).")
    if not gebaeude:
        st.warning("Mindestens ein Gebaeude eintragen.")
    cfg.waermebedarf.lpagg = lp


# ------------------------------------------------------------------ Rechnen
def rechne(cfg, E, U) -> None:
    """Fuehrt die Berechnung aus, legt das Ergebnis im Zustand ab und wechselt zur Ergebnis-Seite."""
    lauf = copy.deepcopy(cfg)
    try:
        with st.spinner("Rechne ..."):
            erzeugung = None  # windpowerlib: berechne_projekt erzeugt das Profil selbst
            if lauf.windpark.quelle == "csv":
                erzeugung = load_erzeugungsprofil(als_datei(U["wind"]) or BEISPIEL_WIND, lauf.windpark.windpro_block)
            waermelast = None
            if E["quelle_last"] == QUELLEN_LAST[0]:
                waermelast = load_waermebedarf(als_datei(U["last"]) or BEISPIEL_LAST)
            elif E["quelle_last"] == QUELLEN_LAST[2]:
                lauf.waermebedarf.waermelast_pfad = None
                lauf.waermebedarf.lpagg = None
            else:
                lauf.waermebedarf.waermelast_pfad = None
            marktpreise = load_marktpreise(als_datei(U["preis"])) if U["preis"] is not None else None
            erg = berechne_projekt(lauf, erzeugungsprofil=erzeugung, waermelastprofil=waermelast,
                                   marktpreisprofil=marktpreise)
            sens = None
            if E["netzpreise"].strip():
                preise = [float(x.replace(",", ".")) for x in re.split(r"[;\s]+|,\s+", E["netzpreise"].strip()) if x]
                sens = variiere(lauf, [lauf.speicher.kapazitaet_kwh], [lauf.steuerung.preisschwelle_eur_pro_mwh],
                                erzeugung=erzeugung,
                                waermelast=waermelast if waermelast is not None else erg.waermelast_kwh,
                                marktpreis=marktpreise, netzstrompreise_eur_mwh=preise)
    except Exception as e:  # Fehler verstaendlich anzeigen statt App-Absturz
        st.error(f"Berechnung fehlgeschlagen: {e}")
        return
    st.session_state["ergebnis"] = {"erg": erg, "sens": sens, "jahr": lauf.referenzjahr}
    st.switch_page(SEITE_ERGEBNIS)


# ------------------------------------------------------------------ Seite Ergebnis
def seite_ergebnis() -> None:
    cfg_e, E_e, U_e = zustand()
    erg_state = st.session_state["ergebnis"]
    st.title("Ergebnis")
    berechnen_knopf("berechnen_ergebnis")
    if st.session_state.pop("_rechnen", False):
        rechne(cfg_e, E_e, U_e)
    st.page_link(SEITE_EINGABE, label="Eingaben aendern", icon=":material/edit:")
    if erg_state is None:
        st.info("Noch keine Berechnung. Auf der Seite **Eingabe** die Parameter einstellen und **Berechnen** klicken.")
        return
    erg, sens = erg_state["erg"], erg_state["sens"]
    v, k = erg.vergleich, erg.kennzahlen
    st.caption(f"Projekt: {erg.config.projektname} | Referenzjahr {erg_state['jahr']}")
    if len(erg.bilanz) < 8760:
        st.warning(f"Die Bilanz umfasst nur {len(erg.bilanz)} Stunden statt eines Jahres (z. B. die "
                   "48-h-Beispieldateien). Die LCOH sind dann nicht aussagekraeftig, weil die "
                   "Jahreskapitalkosten auf eine zu kleine Waermemenge verteilt werden.")
    m = st.columns(4)
    m[0].metric("LCOH mit Direktleitung", f"{v.lcoh_direktleitung_eur_pro_mwh:.1f} EUR/MWh")
    if v.lcoh_ppa_netz_eur_pro_mwh is not None:
        m[1].metric("LCOH PPA ueber Netz", f"{v.lcoh_ppa_netz_eur_pro_mwh:.1f} EUR/MWh")
        breakeven = v.breakeven_vs_ppa_netz_eur
    else:
        m[1].metric("LCOH reiner Netzbezug", f"{v.lcoh_netzbezug_eur_pro_mwh:.1f} EUR/MWh")
        breakeven = v.breakeven_leitungskosten_eur
    m[2].metric("Break-even Leitungskosten", f"{breakeven / 1000:,.0f} kEUR",
                delta=f"{(breakeven - v.leitungskosten_aktuell_eur) / 1000:,.0f} kEUR ggue. Annahme")
    m[3].metric("Direktleitung lohnt sich", "ja" if v.direktleitung_lohnt_sich else "nein")

    zeilen = {"Netzbezug ohne PPA": v.lcoh_netzbezug_eur_pro_mwh}
    if v.lcoh_ppa_netz_eur_pro_mwh is not None:
        zeilen["PPA ueber Netz"] = v.lcoh_ppa_netz_eur_pro_mwh
    zeilen["Mit Direktleitung"] = v.lcoh_direktleitung_eur_pro_mwh
    st.subheader("LCOH je Fall [EUR/MWh]")
    st.dataframe(pd.Series(zeilen, name="LCOH").to_frame().style.format("{:.1f}"), width="stretch")
    if erg.lcoh.lcoh_fossile_referenz_eur_pro_mwh is not None:
        st.caption(f"Fossile Referenz: {erg.lcoh.lcoh_fossile_referenz_eur_pro_mwh:.1f} EUR/MWh")

    if sens is not None:
        st.subheader("Sensitivitaet: Netzstrompreis")
        ausgabe = pd.DataFrame({
            "Netzstrompreis [EUR/MWh]": sens["netzstrompreis_eur_mwh"],
            "LCOH Netzbezug (Fall 1)": sens["lcoh_eur_mwh"] + sens["vorteil_vs_netzbezug_eur_mwh"],
            "LCOH mit Direktleitung": sens["lcoh_eur_mwh"],
            "Vorteil Direktleitung": sens["vorteil_vs_netzbezug_eur_mwh"],
            "Break-even Leitungskosten [EUR]": sens["breakeven_leitung_eur"],
        }).set_index("Netzstrompreis [EUR/MWh]")
        st.dataframe(ausgabe.style.format("{:,.1f}"), width="stretch")
        st.line_chart(ausgabe[["LCOH Netzbezug (Fall 1)", "LCOH mit Direktleitung"]])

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
            "Stunden ohne Waermepumpe (Wartung/Stoerung)": k.wp_ausfall_stunden,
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
                       file_name=f"bilanz_{erg_state['jahr']}.csv", mime="text/csv")


SEITE_EINGABE = st.Page(seite_eingabe, title="Eingabe", icon=":material/edit:", url_path="eingabe", default=True)
SEITE_ERGEBNIS = st.Page(seite_ergebnis, title="Ergebnis", icon=":material/analytics:", url_path="ergebnis")
st.navigation([SEITE_EINGABE, SEITE_ERGEBNIS]).run()
