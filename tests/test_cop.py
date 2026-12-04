import numpy as np
import pandas as pd
import pytest

from lcoh_tool.config import WaermepumpeConfig
from lcoh_tool.cop import cop_aus_temperatur, cop_reihe, temperatur_auf_index
from lcoh_tool.projekt import berechne_projekt
from tests.conftest import basis_config


def _wp(**kw):
    return WaermepumpeConfig(jazl=3.0, nennleistung_kw=100, cop_modus="temperaturabhaengig", **kw)


def test_cop_steigt_mit_der_aussentemperatur_und_wird_begrenzt():
    wp = _wp(vorlauftemperatur_c=70, guetegrad=0.5, cop_min=1.5, cop_max=6.0)
    cop = cop_aus_temperatur([-10.0, 0.0, 10.0, 20.0], wp)
    assert np.all(np.diff(cop) > 0)
    assert cop[1] == pytest.approx(0.5 * 343.15 / 70)
    assert cop_aus_temperatur(69.5, wp) == pytest.approx(6.0)   # nahe Vorlauf: auf cop_max begrenzt
    assert cop_aus_temperatur(-60.0, _wp(guetegrad=0.2)) == pytest.approx(1.5)


def test_temperatur_wird_nach_monat_tag_stunde_zugeordnet():
    t = pd.Series(np.arange(8760.0), index=pd.date_range("2023-01-01", periods=8760, freq="h"))
    ziel = pd.date_range("2027-03-01 05:00", periods=3, freq="h")
    erwartet = t.loc["2023-03-01 05:00":"2023-03-01 07:00"].to_numpy()
    assert temperatur_auf_index(t, ziel).to_numpy() == pytest.approx(erwartet)
    schaltjahr = pd.date_range("2024-02-29 00:00", periods=2, freq="h")
    assert temperatur_auf_index(t, schaltjahr).notna().all()


def test_konstanter_cop_ist_die_jazl():
    cfg = basis_config()
    idx = pd.date_range("2023-01-01", periods=5, freq="h")
    assert (cop_reihe(cfg, idx) == cfg.waermepumpe.jazl).all()


def test_ungueltiger_cop_modus():
    cfg = basis_config()
    cfg.waermepumpe.cop_modus = "magie"
    with pytest.raises(ValueError, match="cop_modus"):
        cop_reihe(cfg, pd.date_range("2023-01-01", periods=2, freq="h"))


def test_temperaturabhaengiger_cop_wirkt_in_der_rechnung(monkeypatch):
    import lcoh_tool.cop as cop_modul

    kalt = pd.Series(-5.0, index=pd.date_range("2023-01-01", periods=8760, freq="h"))
    warm = kalt + 25
    cfg = basis_config()
    basis = berechne_projekt(cfg)
    cfg.waermepumpe.cop_modus = "temperaturabhaengig"
    monkeypatch.setattr(cop_modul, "lade_temperatur", lambda config, jahr: kalt)
    schlecht = berechne_projekt(cfg)
    monkeypatch.setattr(cop_modul, "lade_temperatur", lambda config, jahr: warm)
    gut = berechne_projekt(cfg)
    assert schlecht.kennzahlen.cop_mittel < gut.kennzahlen.cop_mittel
    assert schlecht.kennzahlen.strombedarf_wp_mwh > gut.kennzahlen.strombedarf_wp_mwh
    assert basis.kennzahlen.cop_mittel == pytest.approx(cfg.waermepumpe.jazl)
