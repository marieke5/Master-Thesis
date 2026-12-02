from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).parents[1]


@pytest.fixture
def app(monkeypatch):
    monkeypatch.chdir(ROOT)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()


def test_start_ohne_fehler_und_ohne_config_auswahl(app):
    assert not app.exception
    assert [t.label for t in app.tabs][0] == "Standort"
    alle = list(app.selectbox) + list(app.sidebar.selectbox)
    assert not any("Config" in s.label for s in alle)


def test_wea_auswahl_zeigt_leistung_und_nabenhoehe(app):
    wind = [r for r in app.radio if "windpowerlib (Schnellabschaetzung)" in r.options][0]
    wind.set_value("windpowerlib (Schnellabschaetzung)")
    app.run()
    werte = {m.label: m.value for m in app.metric}
    assert werte["Nennleistung je WEA"] == "4,20 MW"  # Standardtyp E-141/4200
    assert werte["Nabenhoehe"] == "129 m"
    assert any(s.label.startswith("Nabenhoehe") for s in app.selectbox)


def test_berechnen_wechselt_auf_ergebnisseite_mit_sensitivitaet(app):
    assert not any("Sensitivitaet" in c.label for c in app.checkbox)
    [t for t in app.text_input if t.label.startswith("Weitere Netzstrompreise")][0].set_value("70, 130")
    app.run()
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert [t.value for t in app.title] == ["Ergebnis"]
    labels = [m.label for m in app.metric]
    assert "LCOH mit Direktleitung" in labels
    assert any("Sensitivitaet" in s.value for s in app.subheader)


def test_standort_koordinaten_und_entfernung(app):
    werte = {m.label: m.value for m in app.metric}
    assert werte["Luftlinie Windpark - Waermenetz"].endswith("km")
    assert {n.label for n in app.number_input} >= {"Breitengrad Windpark", "Laengengrad Waermenetz"}


def test_berechnen_ohne_preisliste_hat_keine_sensitivitaet(app):
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert not any("Sensitivitaet" in s.value for s in app.subheader)


def test_wp_ausfall_einstellbar_und_wirkt(app):
    [s for s in app.slider if s.label.startswith("Verfuegbarkeit WP")][0].set_value(0.9)
    [n for n in app.number_input if n.label.startswith("Zufallsmuster")][0].set_value(5)
    app.run()
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
    assert [t.value for t in app.title] == ["Ergebnis"]
    assert "Berechnen" in [b.label for b in app.button]  # auch auf der Ergebnisseite
    assert app.session_state["ergebnis"]["erg"].kennzahlen.wp_ausfall_stunden > 0
    [b for b in app.button if b.label == "Berechnen"][0].click().run()
    assert not app.exception and not app.error
