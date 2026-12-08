from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).parents[1]


@pytest.fixture
def app_ohne_upload(monkeypatch):
    monkeypatch.chdir(ROOT)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()


@pytest.fixture
def app(app_ohne_upload):
    """App mit hochgeladenen 48-h-Beispieldateien (der Upload selbst ist in AppTest nicht moeglich)."""
    def datei(name):
        pfad = ROOT / "data" / name
        return (pfad.name, pfad.read_bytes())

    app_ohne_upload.session_state["uploads"] = {
        "wind": datei("erzeugungsprofil_beispiel.csv"),
        "last": datei("waermelast_beispiel.csv"),
    }
    return app_ohne_upload.run()


def test_start_ohne_fehler_und_ohne_config_auswahl(app):
    assert not app.exception
    assert [t.label for t in app.tabs][0] == "Standort"
    alle = list(app.selectbox) + list(app.sidebar.selectbox)
    assert not any("Config" in s.label for s in alle)


def test_wea_auswahl_zeigt_leistung_und_nabenhoehe(app):
    wind = [r for r in app.radio if "windpowerlib (Schnellabschätzung)" in r.options][0]
    wind.set_value("windpowerlib (Schnellabschätzung)")
    app.run()
    werte = {m.label: m.value for m in app.metric}
    assert werte["Nennleistung je WEA"] == "4,20 MW"  # Standardtyp E-141/4200
    assert werte["Nabenhöhe"] == "129 m"
    assert any(s.label.startswith("Nabenhöhe") for s in app.selectbox)


def test_berechnen_wechselt_auf_ergebnisseite(app):
    assert not any("Sensitivität" in c.label for c in app.checkbox)
    assert not any("Weitere Netzstrompreise" in t.label for t in app.text_input)
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert [t.value for t in app.title] == ["Ergebnis"]
    labels = [m.label for m in app.metric]
    assert "LCOH mit Direktleitung" in labels
    assert not any("Sensitivität" in s.value for s in app.subheader)


def test_standort_koordinaten_und_entfernung(app):
    werte = {m.label: m.value for m in app.metric}
    assert werte["Luftlinie Windpark - Wärmenetz"].endswith("km")
    assert {n.label for n in app.number_input} >= {"Breitengrad Windpark", "Längengrad Wärmenetz"}


def test_berechnen_ohne_preisliste_hat_keine_sensitivitaet(app):
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert not any("Sensitivität" in s.value for s in app.subheader)


def test_wp_ausfall_einstellbar_und_wirkt(app):
    [s for s in app.slider if s.label.startswith("Verfügbarkeit WP")][0].set_value(0.9)
    [n for n in app.number_input if n.label.startswith("Zufallsmuster")][0].set_value(5)
    app.run()
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert [t.value for t in app.title] == ["Ergebnis"]
    assert "Berechnen" not in [b.label for b in app.button]  # Button nur auf der Eingabeseite
    assert app.session_state["ergebnis"]["erg"].kennzahlen.wp_ausfall_stunden > 0


def test_cop_modell_umschaltbar_und_wartung_entfernt(app):
    labels = {n.label for n in app.number_input}
    assert "JAZ" in labels and "Vorlauftemperatur [°C]" not in labels
    assert not any("Wartung" in n.label for n in app.number_input)
    [r for r in app.radio if r.label == "COP-Modell"][0].set_value("Temperaturabhängig (ERA5)")
    app.run()
    labels = {n.label for n in app.number_input}
    assert "Vorlauftemperatur [°C]" in labels and "JAZ" not in labels
    assert any("COP bei -5" in c.value for c in app.caption)


def test_ohne_upload_gibt_fehlermeldungen_und_rechnet_nicht(app_ohne_upload):
    app = app_ohne_upload
    fehler = [e.value for e in app.error]
    assert any("Erzeugungsprofil" in f for f in fehler) and any("Wärmelast" in f for f in fehler)
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert any("Kein Erzeugungsprofil hochgeladen" in e.value for e in app.error)
    assert app.session_state["ergebnis"] is None


def test_beschriftungen_je_wea_gesamt_und_gesamtwaermebedarf(app):
    block = [r for r in app.radio if r.label == "WindPRO-Block"][0]
    assert block.options == ["Je WEA", "Gesamt"]
    last = [r for r in app.radio if r.label == "Quelle" and any("Gesamtwärmebedarf" in o for o in r.options)]
    assert last


def test_standort_nur_per_koordinaten_oder_pins(app):
    assert not any("Klick auf die Karte" in r.label for r in app.radio)


def test_marktpreise_nur_aus_entsoe_kein_upload(app):
    modus = [r for r in app.radio if any("Marktpreisgesteuert" in o for o in r.options)][0]
    modus.set_value("Marktpreisgesteuert (ENTSO-E)")
    app.run()
    assert not any("Marktpreise" in str(u.label) for u in app.get("file_uploader"))
    assert any("ENTSO-E" in i.value for i in app.info)


def test_mehrere_wea_typen_waehlbar(app):
    w = [r for r in app.radio if r.label == "Quelle" and "windpowerlib (Schnellabschätzung)" in r.options][0]
    w.set_value("windpowerlib (Schnellabschätzung)")
    app.run()
    [n for n in app.number_input if n.label.startswith("Anzahl WEA-Typen")][0].set_value(2)
    app.run()
    assert not app.exception
    labels = [s.label for s in app.selectbox]
    assert any(l.startswith("Anlagentyp 1") for l in labels) and any(l.startswith("Anlagentyp 2") for l in labels)
    assert any(m.label == "Parkleistung gesamt" for m in app.metric)
    cfg = app.session_state["cfg"].windpark.windpowerlib
    assert len(cfg.weitere_anlagen) == 1


def test_ergebnisseite_erzeugt_pdf_uebersicht(app):
    pytest.importorskip("reportlab")
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert app.session_state["ergebnis"]["pdf"].startswith(b"%PDF")


def test_monatsdiagramm_ist_chronologisch_und_deutsch(app):
    import json

    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    # Elementname je nach Streamlit-Version
    diagramme = list(app.get("vega_lite_chart")) + list(app.get("arrow_vega_lite_chart"))
    specs = [json.loads(e.proto.spec) if isinstance(e.proto.spec, str) else e.proto.spec for e in diagramme]
    monate = [sort for sp in specs for sort in [sp.get("encoding", {}).get("x", {}).get("sort")]
              if isinstance(sort, list)]
    assert monate and monate[0][:3] == ["Jan", "Feb", "Mär"] and monate[0][-1] == "Dez"


def test_ergebnisseite_zeigt_einsatz_der_komponenten(app):
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert "Einsatz der Komponenten" in [s.value for s in app.subheader]
    assert app.session_state["ergebnis"]["einsatz_jahr"].startswith(b"\x89PNG")
    assert any(s.label == "Woche ab" for s in app.select_slider)


def test_ergebnis_zeigt_netzbezugsstunden_und_leitungslaenge(app):
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    erg = app.session_state["ergebnis"]["erg"]
    assert erg.config.wirtschaft.leitungslaenge_m and erg.config.wirtschaft.leitungslaenge_m > 0
    assert not any("überschreitet" in w.value or "ueberschreitet" in w.value for w in app.warning)
    assert any("Leitungslänge" in i.value for i in app.info)
    tabelle = [d.value for d in app.dataframe]
    assert any("Stunden mit Netzbezug" in df.index for df in tabelle if hasattr(df, "index"))
    assert not any("Stunden Notbetrieb" in df.index for df in tabelle if hasattr(df, "index"))
