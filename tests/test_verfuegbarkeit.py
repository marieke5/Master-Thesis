import numpy as np
import pandas as pd
import pytest

from lcoh_tool.verfuegbarkeit import wende_verfuegbarkeit_an


def _reihe(n=8760):
    return pd.Series(100.0, index=pd.date_range("2023-01-01", periods=n, freq="h"))


def test_ohne_ausfall_unveraendert():
    r = _reihe()
    assert wende_verfuegbarkeit_an(r, 1.0).equals(r)


def test_anteil_der_ausfallstunden_und_bloecke():
    r = wende_verfuegbarkeit_an(_reihe(), 0.95, dauer_h=48, seed=1)
    aus = (r == 0)
    assert aus.sum() == round(0.05 * 8760)
    # Ausfaelle bestehen aus zusammenhaengenden Bloecken (nicht Einzelstunden)
    wechsel = (aus != aus.shift()).sum()
    assert wechsel <= 2 * (aus.sum() // 48 + 2)


def test_reproduzierbar_und_seed_abhaengig():
    a = wende_verfuegbarkeit_an(_reihe(), 0.9, seed=3)
    b = wende_verfuegbarkeit_an(_reihe(), 0.9, seed=3)
    c = wende_verfuegbarkeit_an(_reihe(), 0.9, seed=4)
    assert a.equals(b) and not a.equals(c)


def test_ungueltige_verfuegbarkeit():
    with pytest.raises(ValueError):
        wende_verfuegbarkeit_an(_reihe(), 0.0)


# --- Waermepumpe: Wartung und Stoerung ---------------------------------------------------------
from lcoh_tool.config import WaermepumpeConfig
from lcoh_tool.verfuegbarkeit import waermepumpe_betriebsbereit


def _wp(**kw):
    return WaermepumpeConfig(jazl=3.0, nennleistung_kw=100, **kw)


def test_wp_ohne_ausfaelle_immer_betriebsbereit():
    assert (waermepumpe_betriebsbereit(_reihe().index, _wp()) == 1.0).all()


def test_wp_wartung_ist_ein_block_ab_startdatum():
    ok = waermepumpe_betriebsbereit(_reihe().index, _wp(wartung_tage=7, wartung_start="07-01"))
    aus = ok[ok == 0]
    assert len(aus) == 7 * 24
    assert aus.index[0] == pd.Timestamp("2023-07-01 00:00")
    assert aus.index[-1] == pd.Timestamp("2023-07-07 23:00")


def test_wp_stoerung_anteil_und_reproduzierbar():
    a = waermepumpe_betriebsbereit(_reihe().index, _wp(verfuegbarkeit=0.95, ausfall_seed=1))
    b = waermepumpe_betriebsbereit(_reihe().index, _wp(verfuegbarkeit=0.95, ausfall_seed=1))
    assert (a == 0).sum() == round(0.05 * 8760)
    assert a.equals(b)


def test_wp_wartung_und_stoerung_addieren_sich():
    nur_wartung = waermepumpe_betriebsbereit(_reihe().index, _wp(wartung_tage=7))
    beides = waermepumpe_betriebsbereit(_reihe().index, _wp(wartung_tage=7, verfuegbarkeit=0.95))
    assert (beides == 0).sum() >= (nur_wartung == 0).sum()
    assert (beides[nur_wartung == 0] == 0).all()
