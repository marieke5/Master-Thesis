"""Streamlit-Oberfläche für das LCOH-Tool.

Start (im Repo-Ordner, venv aktiv):
    pip install -e ".[gui]"
    streamlit run app.py

Zwei Seiten: **Eingabe** (alle Parameter, Karte für die Standorte, Uploads) und **Ergebnis**
(Kennzahlen, Vergleich, Zeitreihen). Grundlage ist genau eine vollständige Config
(``config/parameter.yaml``); die Maske überschreibt deren Werte. Gerechnet wird mit derselben Funktion
wie in der Kommandozeile (``berechne_projekt``). Alle vorbelegten Zahlen sind Platzhalter.
"""

from __future__ import annotations

import copy
import io
import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from lcoh_tool.cop import cop_aus_temperatur
from lcoh_tool.config import (
    GebaeudetypConfig,
    LpaggConfig,
    PpaConfig,
    SteuerungConfig,
    WeaConfig,
    WindpowerlibConfig,
    load_config,
)
from lcoh_tool.erzeugungsprofil import load_erzeugungsprofil
from lcoh_tool.plots import MONATE
from lcoh_tool.projekt import berechne_projekt
from lcoh_tool.vergleich import leitungslaenge_text
from lcoh_tool.waermebedarf import load_waermebedarf

CONFIG_PFAD = Path(__file__).parent / "config" / "parameter.yaml"
GEBAEUDETYPEN = ["EFH", "MFH", "GHD/G1", "GHA/G4"]  # weitere BDEW-Typen: in der YAML-Config
WOHNGEBAEUDE = ("EFH", "MFH")
BUNDESLAENDER = ["BW", "BY", "BE", "BB", "HB", "HH", "HE", "MV", "NI", "NW", "RP", "SL", "SN", "ST", "SH", "TH"]
QUELLEN_WIND = ["windpowerlib (Schnellabschätzung)", "CSV/WindPRO-Upload"]
QUELLEN_LAST = ["Gesamtwärmebedarf pro Jahr", "lpagg (Gebäudetypen wählen)", "CSV-Upload"]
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
            "modus_netz": MODI[0] if s["cfg"].wirtschaft.netzstrom_modus == "fest" else MODI[1],
            "waermenetz": (lp.breitengrad, lp.laengengrad) if lp and lp.breitengrad else (wl.breitengrad, wl.laengengrad),
        }
        s["uploads"] = {"wind": None, "last": None}
        s["ergebnis"] = None
    return s["cfg"], s["eingaben"], s["uploads"]


def merke_upload(uploads: dict, schluessel: str, datei) -> None:
    """Behält den Inhalt eines Uploads auch nach einem Seitenwechsel."""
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
    """Karte mit Windpark und Wärmeerzeuger; Klick setzt den gewählten Standort."""
    wl = cfg.windpark.windpowerlib
    wind = (wl.breitengrad, wl.laengengrad)
    netz = E["waermenetz"]
    links, rechts = st.columns([1, 2])

    with rechts:  # zuerst zeichnen, damit ein Klick vor den Eingabefeldern verarbeitet wird
        try:
            import folium
            from streamlit_folium import st_folium
        except ImportError:
            st.warning('Für die Karte: pip install -e ".[gui]" (streamlit-folium).')
            st.map(pd.DataFrame({"lat": [wind[0], netz[0]], "lon": [wind[1], netz[1]]}))
        else:
            if E.get("karte_start") is None:  # erste Ansicht: beide Standorte im Bild, danach nie mehr geändert
                km = abstand_km(wind, netz)
                E["karte_start"] = (((wind[0] + netz[0]) / 2, (wind[1] + netz[1]) / 2),
                                    12 if km < 5 else 10 if km < 20 else 9 if km < 60 else 7)
            mitte, zoom = E["karte_start"]
            # Die Karte selbst bleibt unverändert; Pins und Linie liegen in einer FeatureGroup, die
            # streamlit-folium ohne Neuaufbau der Karte aktualisiert. So bleibt der Ausschnitt beim
            # Schwenken, Zoomen und Verschieben der Pins erhalten.
            karte = folium.Map(location=mitte, zoom_start=zoom, control_scale=True)
            standorte = folium.FeatureGroup(name="Standorte")
            for pos, name, farbe, symbol in ((wind, "Windpark", "green", "bolt"),
                                             (netz, "Wärmeerzeuger", "red", "fire")):
                marker = folium.Marker(pos, tooltip=name, draggable=True,
                                       icon=folium.Icon(color=farbe, icon=symbol, prefix="fa"))
                marker.add_to(standorte)
                standorte.add_child(_zug_melder_klasse()(marker))  # Ziehen wird als Klick auf den Marker gemeldet
            folium.PolyLine([wind, netz], color="gray", weight=2, dash_array="6").add_to(standorte)
            antwort = st_folium(karte, height=430, use_container_width=True, key="karte",
                                feature_group_to_add=standorte,
                                returned_objects=["last_object_clicked", "last_object_clicked_tooltip"])
            gezogen = antwort.get("last_object_clicked") if antwort else None
            name = antwort.get("last_object_clicked_tooltip") if antwort else None
            if gezogen and name in ("Windpark", "Wärmeerzeuger") and gezogen != E.get("letzter_zug"):
                E["letzter_zug"] = gezogen
                neu = (round(gezogen["lat"], 4), round(gezogen["lng"], 4))
                if name == "Windpark":
                    wl.breitengrad, wl.laengengrad = neu
                else:
                    E["waermenetz"] = neu
                st.rerun()

    with links:
        st.caption("Standort setzen: Koordinaten eingeben oder die Pins auf der Karte ziehen.")
        st.markdown(":green[:material/location_on:] **Windpark**")
        c1, c2 = st.columns(2)
        wl.breitengrad = c1.number_input("Breitengrad Windpark", -90.0, 90.0, float(wl.breitengrad), 0.0001,
                                         format="%.4f")
        wl.laengengrad = c2.number_input("Längengrad Windpark", -180.0, 180.0, float(wl.laengengrad), 0.0001,
                                         format="%.4f")
        st.markdown(":red[:material/location_on:] **Wärmeerzeuger**")
        c3, c4 = st.columns(2)
        lat = c3.number_input("Breitengrad Wärmeerzeuger", -90.0, 90.0, float(E["waermenetz"][0]), 0.0001,
                              format="%.4f")
        lon = c4.number_input("Längengrad Wärmeerzeuger", -180.0, 180.0, float(E["waermenetz"][1]), 0.0001,
                              format="%.4f")
        E["waermenetz"] = (lat, lon)
        st.metric("Luftlinie Windpark - Wärmeerzeuger", f"{abstand_km((wl.breitengrad, wl.laengengrad), E['waermenetz']):.1f} km")
        st.caption("Der Windpark-Standort steuert das ERA5-Wetter für windpowerlib, der Wärmeerzeuger-Standort die "
                   "ERA5-Temperatur für lpagg. Die Entfernung ist ein Anhaltspunkt für die Leitungskosten.")


# ------------------------------------------------------------------ WEA-Auswahl
def wea_auswahl(wl: WindpowerlibConfig) -> None:
    """WEA-Typen des Parks (alle am selben Wärmeerzeuger): je Typ Dropdown mit Typ, Nabenhöhe und Anzahl;
    Leistung und Nabenhöhe erscheinen automatisch. Mehrere Typen werden im Profil aufsummiert."""
    try:
        from lcoh_tool.wea_katalog import bezeichnung, lade_wea_katalog

        katalog = st.session_state.setdefault("wea_katalog", lade_wea_katalog())
    except ImportError:
        c1, c2 = st.columns(2)
        wl.anlagentyp = c1.text_input("Anlagentyp (windpowerlib-Datenbank)", wl.anlagentyp)
        wl.nabenhoehe_m = c2.number_input("Nabenhöhe [m]", 10.0, 250.0, float(wl.nabenhoehe_m))
        st.warning('windpowerlib fehlt: pip install -e ".[wind]" für das Auswahlmenü.')
        return

    anlagen = [WeaConfig(wl.anlagentyp, wl.nabenhoehe_m, wl.anzahl_anlagen), *wl.weitere_anlagen]
    n = int(st.number_input("Anzahl WEA-Typen am Wärmeerzeuger", 1, 5, len(anlagen),
                            help="Verschiedene Anlagentypen/Nabenhöhen; die Erträge werden aufsummiert."))
    anlagen = (anlagen + [copy.copy(anlagen[-1]) for _ in range(n)])[:n]

    typen = katalog["turbine_type"].tolist()
    gesamt_kw, gesamt_n = 0.0, 0
    for i, a in enumerate(anlagen):
        suffix = f" {i + 1}" if n > 1 else ""
        if n > 1:
            st.markdown(f"**WEA-Typ {i + 1}**")
        c1, c2, c3 = st.columns(3)
        index = typen.index(a.anlagentyp) if a.anlagentyp in typen else 0
        typ = c1.selectbox(f"Anlagentyp{suffix} (windpowerlib-Datenbank)", typen, index=index,
                           format_func=lambda t: bezeichnung(katalog[katalog.turbine_type == t].iloc[0]))
        wea = katalog[katalog.turbine_type == typ].iloc[0]
        a.anlagentyp = typ
        hoehen = [float(h) for h in wea["nabenhoehen_m"]]
        if hoehen:
            stand = float(a.nabenhoehe_m)
            a.nabenhoehe_m = float(c2.selectbox(f"Nabenhöhe{suffix} [m]", hoehen,
                                                index=hoehen.index(stand) if stand in hoehen else len(hoehen) - 1,
                                                format_func=lambda h: f"{h:g}"))
        else:
            a.nabenhoehe_m = c2.number_input(f"Nabenhöhe{suffix} [m] (keine Angabe in der Datenbank)", 10.0, 250.0,
                                             float(a.nabenhoehe_m))
        a.anzahl = int(c3.number_input(f"Anzahl WEA{suffix}", 1, 50, int(a.anzahl)))
        m = st.columns(4)
        m[0].metric("Nennleistung je WEA", f"{wea['nennleistung_kw'] / 1000:.2f} MW".replace(".", ","))
        m[1].metric("Nabenhöhe", f"{a.nabenhoehe_m:g} m")
        rotor = wea["rotordurchmesser_m"]
        m[2].metric("Rotordurchmesser", f"{rotor:g} m" if pd.notna(rotor) else "-")
        m[3].metric("Leistung dieses Typs", f"{wea['nennleistung_kw'] * a.anzahl / 1000:.2f} MW".replace(".", ","))
        gesamt_kw += float(wea["nennleistung_kw"]) * a.anzahl
        gesamt_n += a.anzahl

    wl.anlagentyp, wl.nabenhoehe_m, wl.anzahl_anlagen = anlagen[0].anlagentyp, anlagen[0].nabenhoehe_m, anlagen[0].anzahl
    wl.weitere_anlagen = anlagen[1:]
    wl.parkwirkungsgrad = st.slider("Parkwirkungsgrad", 0.5, 1.0, float(wl.parkwirkungsgrad), 0.01)
    if n > 1:
        g = st.columns(2)
        g[0].metric("WEA gesamt", gesamt_n)
        g[1].metric("Parkleistung gesamt", f"{gesamt_kw / 1000:.2f} MW".replace(".", ","))


# ------------------------------------------------------------------ Seite Eingabe
def seite_eingabe() -> None:
    cfg, E, U = zustand()
    w = cfg.wirtschaft
    st.title("LCOH-Tool: Power-to-Heat mit Direktleitung")
    st.caption("Eingabe aller Parameter. Vorbelegte Werte stammen aus `config/parameter.yaml` und sind Platzhalter. "
               "Zum Rechnen im Tab **Strombezug** ganz unten auf **Berechnen** klicken; das Ergebnis erscheint auf der Seite **Ergebnis**.")
    cfg.projektname = st.text_input("Projektname", cfg.projektname)

    t_standort, t_profile, t_technik, t_wirtschaft, t_strom = st.tabs(
        ["Standort", "Zeitreihen", "Technik", "Wirtschaft", "Strombezug"])

    with t_standort:
        if cfg.windpark.windpowerlib is None:
            cfg.windpark.windpowerlib = WindpowerlibConfig(breitengrad=53.5209, laengengrad=10.6068)
        karte_standorte(cfg, E)

    with t_profile:
        st.subheader("Referenzjahr")
        cfg.referenzjahr = int(st.number_input("Referenzjahr (Wetter/Markt)", 2015, 2030,
                                               value=cfg.referenzjahr or 2023, step=1))

        st.subheader("Winderzeugung")
        E["quelle_wind"] = st.radio("Quelle", QUELLEN_WIND, index=QUELLEN_WIND.index(E["quelle_wind"]),
                                    horizontal=True)
        if E["quelle_wind"] == QUELLEN_WIND[1]:
            cfg.windpark.quelle = "csv"
            merke_upload(U, "wind", st.file_uploader("Erzeugungsprofil (CSV oder WindPRO-Export)", type=["csv", "txt"]))
            cfg.windpark.windpro_block = st.radio(
                "WindPRO-Block", ["je_wea", "gesamt"], horizontal=True,
                format_func={"je_wea": "Je WEA", "gesamt": "Gesamt"}.get,
                index=0 if cfg.windpark.windpro_block == "je_wea" else 1)
            if U["wind"] is None:
                st.error("Kein Erzeugungsprofil hochgeladen. Bitte eine CSV- oder WindPRO-Datei hochladen.")
        else:
            cfg.windpark.quelle = "windpowerlib"
            wl = cfg.windpark.windpowerlib
            wea_auswahl(wl)
            st.caption("Wetterquelle: ERA5 (fest), Wetterjahr = Referenzjahr, Standort siehe Tab Standort. ERA5 braucht "
                       "einen CDS-Account (~/.cdsapirc); der erste Abruf dauert, danach liegt er im Cache.")
        cfg.windpark.verfuegbarkeit = st.slider("Verfügbarkeit WEA", 0.80, 1.0,
                                                float(cfg.windpark.verfuegbarkeit), 0.01)

        st.subheader("Wärmelast")
        E["quelle_last"] = st.radio("Quelle", QUELLEN_LAST, index=QUELLEN_LAST.index(E["quelle_last"]),
                                    horizontal=True)
        if E["quelle_last"] == QUELLEN_LAST[2]:
            merke_upload(U, "last", st.file_uploader("Wärmelast (CSV: zeitstempel, waermelast_kwh)", type=["csv"]))
            if U["last"] is None:
                st.error("Keine Wärmelast hochgeladen. Bitte eine CSV-Datei hochladen.")
        else:
            cfg.waermebedarf.jahreswaermebedarf_mwh = st.number_input(
                "Gesamtwärmebedarf pro Jahr [MWh]", 0.0, value=float(cfg.waermebedarf.jahreswaermebedarf_mwh or 1000.0))
        if E["quelle_last"] == QUELLEN_LAST[1]:
            gebaeude_eingabe(cfg, E)

    with t_technik:
        st.markdown(
            "<style>div[data-testid='stHorizontalBlock']:has(.technik-trenner) > div[data-testid='stColumn']"
            ":not(:first-child){border-left:1px solid rgba(128,128,128,.4);padding-left:1.2rem}"
            "div[data-testid='stElementContainer']:has(.technik-trenner){display:none}</style>",
            unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("<span class='technik-trenner'></span>", unsafe_allow_html=True)
            st.markdown("**Wärmepumpe**")
            wp = cfg.waermepumpe
            cop_text = {"konstant": "Konstant (Jahresarbeitszahl)", "temperaturabhaengig": "Temperaturabhängig (ERA5)"}
            wp.cop_modus = {v: k for k, v in cop_text.items()}[st.radio(
                "COP-Modell", list(cop_text.values()), index=list(cop_text).index(wp.cop_modus),
                help="Temperaturabhängig: COP je Stunde aus der ERA5-Lufttemperatur am Standort des Wärmeerzeugers "
                     "(Wärmequelle Außenluft), Referenzjahr.")]
            if wp.cop_modus == "konstant":
                wp.jazl = st.number_input("Jahresarbeitszahl", 1.0, 8.0, float(wp.jazl), 0.1)
            else:
                wp.vorlauftemperatur_c = st.number_input("Vorlauftemperatur [°C]", 30.0, 120.0,
                                                         float(wp.vorlauftemperatur_c), 1.0)
                wp.guetegrad = st.number_input("Gütegrad (Anteil am Carnot-COP)", 0.2, 0.8, float(wp.guetegrad), 0.01)
                c_min, c_max = st.columns(2)
                wp.cop_min = c_min.number_input("COP min", 1.0, 6.0, float(wp.cop_min), 0.1)
                wp.cop_max = c_max.number_input("COP max", 2.0, 10.0, float(wp.cop_max), 0.1)
                beispiel = cop_aus_temperatur([-5.0, 0.0, 10.0, 20.0], wp)
                st.caption("COP bei -5 / 0 / 10 / 20 °C Außentemperatur: "
                           + " / ".join(f"{c:.2f}".replace(".", ",") for c in beispiel)
                           + ". Temperatur: ERA5 am Standort des Wärmeerzeugers (Tab Standort); erster Abruf dauert.")
            wp.nennleistung_kw = st.number_input("Nennleistung WP [kW]", 0.0, value=float(wp.nennleistung_kw))
            wp.verfuegbarkeit = st.slider(
                "Verfügbarkeit WP", 0.80, 1.0, float(wp.verfuegbarkeit), 0.01,
                help="Anteil der Jahresstunden, in denen die WP läuft. Ausfälle sind zufällige, reproduzierbare Blöcke.")
            wp.ausfall_dauer_h = int(st.number_input("Dauer eines Ausfalls [h]", 1, 1000, int(wp.ausfall_dauer_h),
                                                     help="Länge eines einzelnen Ausfallblocks."))
            ausfall_h = round((1 - wp.verfuegbarkeit) * 8760)
            st.caption(f"= ca. {ausfall_h} Ausfallstunden im Jahr, zufällig auf Blöcke von {wp.ausfall_dauer_h} h verteilt.")
        with c2:
            st.markdown("**Elektrodenkessel (Backup)**")
            cfg.backup.wirkungsgrad = st.number_input("Wirkungsgrad", 0.5, 1.0, float(cfg.backup.wirkungsgrad), 0.01)
            cfg.backup.nennleistung_kw = st.number_input("Nennleistung Kessel [kW]", 0.0,
                                                         value=float(cfg.backup.nennleistung_kw))
        with c3:
            st.markdown("**Wärmespeicher**")
            cfg.speicher.kapazitaet_kwh = st.number_input("Kapazität [kWh]", 0.0,
                                                          value=float(cfg.speicher.kapazitaet_kwh), step=1000.0)
            cfg.speicher.verlust_pro_stunde = st.number_input(
                "Verlust je Stunde [%]", 0.0, 5.0, round(float(cfg.speicher.verlust_pro_stunde) * 100, 4), 0.1,
                format="%.2f", help="Anteil des Speicherinhalts, der pro Stunde verloren geht.") / 100

    with t_wirtschaft:
        c1, c2 = st.columns(2)
        with c1:
            w.wacc = st.number_input(
                "WACC [%]", 0.0, 20.0, round(float(w.wacc) * 100, 4), 0.5, format="%.1f",
                help="Weighted Average Cost of Capital: gewichteter Kapitalkostensatz aus Eigen- und Fremdkapital. "
                     "Das Tool nutzt ihn als Zinssatz, um die Investition (CAPEX) über die Betrachtungsdauer in "
                     "jährliche Kosten umzurechnen (Annuität). Ein WACC von 6 % bedeutet 6 % Zinsen pro Jahr.") / 100
            st.caption("WACC: Verzinsung, die das eingesetzte Kapital mindestens verdienen muss. Höherer Wert = "
                       "höhere Kapitalkosten und höherer LCOH.")
            w.abschreibungsdauer_jahre = int(st.number_input("Betrachtungsdauer [Jahre]", 1, 40,
                                                             int(w.abschreibungsdauer_jahre)))
            w.opex_fix_eur_pro_jahr = st.number_input("Fixe OPEX [EUR/Jahr]", 0.0, value=float(w.opex_fix_eur_pro_jahr))
        with c2:
            w.capex_waermepumpe_eur = st.number_input("CAPEX Wärmepumpe [EUR]", 0.0, value=float(w.capex_waermepumpe_eur))
            w.capex_backup_eur = st.number_input("CAPEX Elektrodenkessel [EUR]", 0.0, value=float(w.capex_backup_eur))
            w.capex_speicher_eur = st.number_input("CAPEX Speicher [EUR]", 0.0, value=float(w.capex_speicher_eur))
            w.capex_anschluss_eur = st.number_input("CAPEX Direktleitung [EUR]", 0.0, value=float(w.capex_anschluss_eur))
            w.capex_netzanschluss_eur = st.number_input("CAPEX Netzanschluss [EUR]", 0.0,
                                                        value=float(w.capex_netzanschluss_eur))

    with t_strom:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Direktleitung**")
            E["modus"] = st.radio("Modus", MODI, index=MODI.index(E["modus"]))
            if cfg.steuerung is None:
                cfg.steuerung = SteuerungConfig()
            if E["modus"] == MODI[0]:
                ppa = cfg.ppa or PpaConfig(preis_eur_pro_mwh=60.0)
                ppa.preis_eur_pro_mwh = st.number_input("PPA-Preis [EUR/MWh]", value=float(ppa.preis_eur_pro_mwh))
                ppa.abgaben_direktleitung_eur_pro_mwh = st.number_input(
                    "Abgaben auf Direktstrom [EUR/MWh]", 0.0, value=float(ppa.abgaben_direktleitung_eur_pro_mwh))
                cfg.ppa = ppa
            else:
                cfg.ppa = None
                cfg.steuerung.preisschwelle_eur_pro_mwh = st.number_input(
                    "Preisschwelle Direktleitung [EUR/MWh]", value=float(cfg.steuerung.preisschwelle_eur_pro_mwh))
                cache = Path(cfg.steuerung.marktpreis_cache_ordner) / f"marktpreise_{cfg.referenzjahr}.csv"
                if cache.exists():
                    st.info(f"Marktpreise: ENTSO-E (Day-Ahead, {cfg.steuerung.marktpreis_zone}), bereits geladen: `{cache}`.")
                else:
                    st.info(f"Marktpreise: Abruf über ENTSO-E (Day-Ahead, {cfg.steuerung.marktpreis_zone}, "
                            f"Jahr {cfg.referenzjahr}) beim Berechnen. Token in der Umgebungsvariable ENTSOE_API_KEY nötig.")


        with c2:
            st.markdown("**Netzbezug / Rückfallstrom**")
            E["modus_netz"] = st.radio(
                "Preis des Netzstroms", MODI, index=MODI.index(E["modus_netz"]),
                help="PPA: ein fester Preis. Marktpreisgesteuert: stündlicher Day-Ahead-Preis (ENTSO-E) plus Aufschlag.")
            if E["modus_netz"] == MODI[0]:
                w.netzstrom_modus = "fest"
                w.netzstrompreis_eur_pro_mwh = st.number_input(
                    "Netzstrompreis (Energie, Rückfall) [EUR/MWh]", 0.0, value=float(w.netzstrompreis_eur_pro_mwh),
                    help="Ein fester Preis für den Hauptlauf.")
            else:
                w.netzstrom_modus = "markt"
            w.netzentgelt_eur_pro_mwh = st.number_input("Netzentgelt Arbeitspreis [EUR/MWh]", 0.0,
                                                        value=float(w.netzentgelt_eur_pro_mwh))
            w.leistungspreis_eur_pro_kw_a = st.number_input("Leistungspreis [EUR/(kW*Jahr)]", 0.0,
                                                            value=float(w.leistungspreis_eur_pro_kw_a))
            w.abgaben_eur_pro_mwh = st.number_input("Umlagen/Steuern Netzbezug [EUR/MWh]", 0.0,
                                                    value=float(w.abgaben_eur_pro_mwh))
            if E["modus_netz"] == MODI[1]:
                w.netzstrom_aufschlag_eur_pro_mwh = st.number_input(
                    "Abgaben auf den Marktpreis [EUR/MWh]", value=float(w.netzstrom_aufschlag_eur_pro_mwh),
                    help="Wird auf den stündlichen Day-Ahead-Preis addiert.")
        st.divider()
        if st.button("Berechnen", type="primary"):  # letzter Tab, alle Eingaben sind hier schon übernommen
            rechne(cfg, E, U)



def gebaeude_eingabe(cfg, E) -> None:
    """Gebäudetypen für lpagg wählen (Tabelle) plus Wetter-/Kalendereinstellungen."""
    lp = cfg.waermebedarf.lpagg or LpaggConfig(gebaeude={})
    st.markdown("**Gebäude (lpagg)**: Zeilen hinzufügen oder löschen, Typ aus der Liste wählen.")
    vorlage = pd.DataFrame(
        [
            {"Typ": g.house_type, "Anzahl": g.anzahl, "Heizwärme je Gebäude [kWh/Jahr]": g.q_heiz_a_kwh,
             "Personen": g.n_pers, "Wohneinheiten": g.n_we, "Gleichzeitigkeit (sigma)": g.sigma}
            for g in lp.gebaeude.values()
        ]
        or [{"Typ": "EFH", "Anzahl": 1, "Heizwärme je Gebäude [kWh/Jahr]": None,
             "Personen": 3, "Wohneinheiten": 1, "Gleichzeitigkeit (sigma)": 4}]
    )
    tabelle = st.data_editor(
        vorlage, num_rows="dynamic", width="stretch", key="lpagg_gebaeude",
        column_config={
            "Typ": st.column_config.SelectboxColumn("Typ", options=GEBAEUDETYPEN, required=True),
            "Anzahl": st.column_config.NumberColumn("Anzahl", min_value=1, step=1, default=1, required=True),
            "Heizwärme je Gebäude [kWh/Jahr]": st.column_config.NumberColumn(
                "Heizwärme je Gebäude [kWh/Jahr]", min_value=0.0,
                help="Optional. Nur das Verhältnis zwischen den Typen zählt; das Profil wird auf den Jahreswert skaliert."),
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
    st.caption(f"Wetter: ERA5-Temperatur des Referenzjahrs am Standort des Wärmeerzeugers "
               f"{lp.breitengrad:.4f}, {lp.laengengrad:.4f} (Tab Standort).")
    if not gebaeude:
        st.warning("Mindestens ein Gebäude eintragen.")
    cfg.waermebedarf.lpagg = lp


# ------------------------------------------------------------------ Rechnen
def rechne(cfg, E, U) -> None:
    """Führt die Berechnung aus, legt das Ergebnis im Zustand ab und wechselt zur Ergebnis-Seite."""
    lauf = copy.deepcopy(cfg)
    lauf.waermepumpe.breitengrad, lauf.waermepumpe.laengengrad = E["waermenetz"]  # ERA5-Temperatur für den COP
    wl = lauf.windpark.windpowerlib
    if wl is not None:  # Leitungslänge = Luftlinie Windpark - Wärmeerzeuger (für die Break-even-Länge)
        lauf.wirtschaft.leitungslaenge_m = abstand_km((wl.breitengrad, wl.laengengrad), E["waermenetz"]) * 1000
    try:
        with st.spinner("Rechne ..."):
            erzeugung = None  # windpowerlib: berechne_projekt erzeugt das Profil selbst
            if lauf.windpark.quelle == "csv":
                if U["wind"] is None:
                    raise ValueError("Kein Erzeugungsprofil hochgeladen (Tab Zeitreihen, Winderzeugung).")
                erzeugung = load_erzeugungsprofil(als_datei(U["wind"]), lauf.windpark.windpro_block)
            waermelast = None
            if E["quelle_last"] == QUELLEN_LAST[2]:
                if U["last"] is None:
                    raise ValueError("Keine Wärmelast hochgeladen (Tab Zeitreihen, Wärmelast).")
                waermelast = load_waermebedarf(als_datei(U["last"]))
            elif E["quelle_last"] == QUELLEN_LAST[0]:
                lauf.waermebedarf.waermelast_pfad = None
                lauf.waermebedarf.lpagg = None
            else:
                lauf.waermebedarf.waermelast_pfad = None
            erg = berechne_projekt(lauf, erzeugungsprofil=erzeugung, waermelastprofil=waermelast)  # Preise: ENTSO-E
    except Exception as e:  # Fehler verständlich anzeigen statt App-Absturz
        st.error(f"Berechnung fehlgeschlagen: {e}")
        return
    st.session_state["ergebnis"] = {"erg": erg, "jahr": lauf.referenzjahr}
    st.switch_page(SEITE_ERGEBNIS)


# ------------------------------------------------------------------ Seite Ergebnis
def seite_ergebnis() -> None:
    zustand()
    erg_state = st.session_state["ergebnis"]
    st.title("Ergebnis")
    st.page_link(SEITE_EINGABE, label="Eingaben ändern", icon=":material/edit:")
    if erg_state is None:
        st.info("Noch keine Berechnung. Auf der Seite **Eingabe** die Parameter einstellen und **Berechnen** klicken.")
        return
    erg = erg_state["erg"]
    v, k = erg.vergleich, erg.kennzahlen
    st.caption(f"Projekt: {erg.config.projektname} | Referenzjahr {erg_state['jahr']}")
    if "pdf" not in erg_state:  # einmal je Rechenlauf erzeugen, nicht bei jedem Rerun
        try:
            from lcoh_tool.bericht import erstelle_bericht

            erg_state["pdf"] = erstelle_bericht(erg, erg_state["jahr"])
        except Exception as e:  # fehlendes reportlab/matplotlib darf die Ergebnisseite nicht blockieren
            erg_state["pdf"] = None
            st.warning(f"PDF-Übersicht nicht verfügbar: {e}. Installieren mit: pip install reportlab matplotlib")
    if erg_state["pdf"]:
        st.download_button("Übersicht als PDF", erg_state["pdf"], file_name=f"uebersicht_{erg_state['jahr']}.pdf",
                           mime="application/pdf", icon=":material/picture_as_pdf:")
    if len(erg.bilanz) < 8760:
        st.warning(f"Die Bilanz umfasst nur {len(erg.bilanz)} Stunden statt eines Jahres (z. B. die "
                   "48-h-Beispieldateien). Die LCOH sind dann nicht aussagekräftig, weil die "
                   "Jahreskapitalkosten auf eine zu kleine Wärmemenge verteilt werden.")
    m = st.columns(4)
    m[0].metric("LCOH mit Direktleitung", f"{v.lcoh_direktleitung_eur_pro_mwh:.1f} EUR/MWh")
    if v.lcoh_ppa_netz_eur_pro_mwh is not None:
        m[1].metric("LCOH Netzbezug mit PPA", f"{v.lcoh_ppa_netz_eur_pro_mwh:.1f} EUR/MWh")
        breakeven = v.breakeven_vs_ppa_netz_eur
    else:
        m[1].metric("LCOH reiner Netzbezug", f"{v.lcoh_netzbezug_eur_pro_mwh:.1f} EUR/MWh")
        breakeven = v.breakeven_leitungskosten_eur
    m[2].metric("Break-even Leitungskosten", f"{breakeven / 1000:,.0f} kEUR",
                delta=f"{(breakeven - v.leitungskosten_aktuell_eur) / 1000:,.0f} kEUR ggü. Annahme")
    m[3].metric("Direktleitung lohnt sich", "ja" if v.direktleitung_lohnt_sich else "nein")
    laenge_text = leitungslaenge_text(v, erg.config.wirtschaft.leitungslaenge_m)
    if laenge_text:
        st.info(laenge_text + " Annahme: Die Leitungskosten wachsen proportional zur Länge.")

    zeilen = {"Netzbezug ohne PPA": v.lcoh_netzbezug_eur_pro_mwh}
    if v.lcoh_ppa_netz_eur_pro_mwh is not None:
        zeilen["Netzbezug mit PPA"] = v.lcoh_ppa_netz_eur_pro_mwh
    zeilen["Mit Direktleitung"] = v.lcoh_direktleitung_eur_pro_mwh
    st.subheader("LCOH je Fall [EUR/MWh]")
    st.dataframe(pd.Series(zeilen, name="LCOH").to_frame().style.format("{:.1f}"), width="stretch")

    for hinweis in k.hinweise:
        st.warning(hinweis)

    with st.expander("Kennzahlen"):
        st.dataframe(pd.Series({
            "Erzeugung WEA [MWh]": k.erzeugung_mwh,
            "Volllaststunden WEA [h]": k.erzeugung_volllaststunden,
            "Wärmebedarf [MWh]": k.waermebedarf_mwh,
            "Wärmespitzenlast [kW]": k.waermelast_spitze_kw,
            "Strombedarf WP [MWh]": k.strombedarf_wp_mwh,
            "Direktstrom [MWh]": k.direktstrom_mwh,
            "Netzbezug/Rückfall [MWh]": k.rueckfall_mwh,
            "Anteil Direktleitung [%]": erg.anteil_direktanschluss_prozent,
            "Stunden Direktleitung aktiv": k.direktleitung_stunden,
            "Stunden mit Netzbezug": k.rueckfall_stunden,
            "Ungedeckte Wärme [MWh]": k.deckungsluecke_mwh,
            "Stunden ohne Wärmepumpe (Ausfälle)": k.wp_ausfall_stunden,
            "Mittlerer COP der Wärmepumpe (wärmegewichtet)": round(k.cop_mittel, 2),
        }, name="Wert").round(1), width="stretch")

    st.subheader("Zeitreihen")
    b = erg.bilanz
    monat = b[["waermelast_kwh", "direktanschluss_kwh", "rueckfall_kwh"]].resample("MS").sum() / 1000
    monat.index = [MONATE[i.month - 1] for i in monat.index]  # deutsche Monatsnamen
    st.markdown("Monatssummen [MWh]")
    lang = (monat.rename(columns={"waermelast_kwh": "Wärmelast", "direktanschluss_kwh": "Direktstrom",
                                  "rueckfall_kwh": "Netzbezug"})
            .rename_axis("Monat").reset_index().melt("Monat", var_name="Reihe", value_name="MWh"))
    st.altair_chart(
        alt.Chart(lang).mark_bar().encode(
            x=alt.X("Monat:N", sort=MONATE, title=None, axis=alt.Axis(labelAngle=0)),  # Reihenfolge Jan bis Dez
            xOffset=alt.XOffset("Reihe:N", sort=["Wärmelast", "Direktstrom", "Netzbezug"]),
            y=alt.Y("MWh:Q", title="MWh"),
            color=alt.Color("Reihe:N", title=None, sort=["Wärmelast", "Direktstrom", "Netzbezug"],
                            scale=alt.Scale(domain=["Wärmelast", "Direktstrom", "Netzbezug"],
                                            range=["#eb6834", "#2a78d6", "#8b8a85"])),
            tooltip=["Monat", "Reihe", alt.Tooltip("MWh:Q", format=",.1f")],
        ),
        width="stretch",
    )
    if "speicherstand_kwh" in b:
        st.markdown("Speicherfüllstand [kWh]")
        verlauf = b["speicherstand_kwh"].rename("kWh").rename_axis("Zeit").reset_index()
        monatsnamen = str(MONATE).replace("'", '"')
        st.altair_chart(
            alt.Chart(verlauf).mark_line(color="#0068c9").encode(
                x=alt.X("Zeit:T", title=None, axis=alt.Axis(tickCount="month", labelExpr=f"{monatsnamen}[month(datum.value)]")),
                y=alt.Y("kWh:Q", title="kWh"),
                tooltip=[alt.Tooltip("Zeit:T", format="%d.%m. %H:%M"), alt.Tooltip("kWh:Q", format=",.0f")],
            ),
            width="stretch",
        )

    from lcoh_tool.einsatz import (als_png, einsatz_reihen, einsatz_verfuegbar, figur_jahresuebersicht, figur_woche,
                                   wochenstart_hoechste_last, wochenstarts)

    if einsatz_verfuegbar(b):
        st.subheader("Einsatz der Komponenten")
        st.caption("Wann Wärmepumpe und Elektrodenkessel laufen und wie der Speicher gefüllt ist. "
                   "Oben das ganze Jahr (Tag und Uhrzeit), darunter eine einzelne Woche.")
        try:
            cfg_e = erg.config
            reihen = einsatz_reihen(b, cfg_e.backup.wirkungsgrad)
            if "einsatz_jahr" not in erg_state:  # Jahresübersicht einmal je Rechenlauf rendern
                erg_state["einsatz_jahr"] = als_png(figur_jahresuebersicht(
                    reihen, cfg_e.waermepumpe.nennleistung_kw, cfg_e.backup.nennleistung_kw,
                    cfg_e.speicher.kapazitaet_kwh))
            st.image(erg_state["einsatz_jahr"])
            starts = wochenstarts(reihen)
            woche = st.select_slider("Woche ab", options=starts, value=wochenstart_hoechste_last(reihen),
                                     format_func=lambda t: t.strftime("%d.%m.%Y"))
            st.image(als_png(figur_woche(reihen, woche, cfg_e.speicher.kapazitaet_kwh)))
        except Exception as e:  # fehlendes matplotlib darf die Ergebnisseite nicht blockieren
            st.warning(f"Einsatzgrafik nicht verfügbar: {e}. Installieren mit: pip install matplotlib")

    st.download_button("Stundenbilanz als CSV", b.to_csv().encode("utf-8"),
                       file_name=f"bilanz_{erg_state['jahr']}.csv", mime="text/csv")


SEITE_EINGABE = st.Page(seite_eingabe, title="Eingabe", icon=":material/edit:", url_path="eingabe", default=True)
SEITE_ERGEBNIS = st.Page(seite_ergebnis, title="Ergebnis", icon=":material/analytics:", url_path="ergebnis")
st.navigation([SEITE_EINGABE, SEITE_ERGEBNIS]).run()
