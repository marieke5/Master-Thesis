import numpy as np
import pandas as pd
import pytest

pytest.importorskip("matplotlib")

from lcoh_tool.config import load_config
from lcoh_tool.einsatz import (einsatz_bilder, einsatz_reihen, einsatz_verfuegbar, figur_jahresuebersicht,
                               figur_woche, wochenstart_hoechste_last, wochenstarts)
from lcoh_tool.projekt import berechne_projekt
from tests.conftest import PARAMETER


@pytest.fixture(scope="module")
def jahreslauf():
    cfg = load_config(PARAMETER)
    cfg.waermepumpe.cop_modus = "konstant"
    cfg.waermepumpe.verfuegbarkeit = 1.0
    cfg.wirtschaft.netzstrom_modus = "fest"
    cfg.referenzjahr = None
    idx = pd.date_range("2027-01-01", periods=8760, freq="h")
    t = np.arange(8760)
    erzeugung = pd.Series(1200 + 1100 * np.sin(t / 37.0) ** 2, index=idx)
    last = pd.Series(600 + 400 * np.cos(2 * np.pi * t / 8760), index=idx)
    return cfg, berechne_projekt(cfg, erzeugungsprofil=erzeugung, waermelastprofil=last)


def test_waermebilanz_geht_auf(jahreslauf):
    cfg, erg = jahreslauf
    assert einsatz_verfuegbar(erg.bilanz)
    r = einsatz_reihen(erg.bilanz, cfg.backup.wirkungsgrad)
    erzeugt = r.wp_kw + r.kessel_kw + r.speicher_entladen_kw - r.speicher_laden_kw
    soll = r.last_kw - erg.bilanz["deckungsluecke_kwh"]
    assert (erzeugt - soll).abs().max() < 1e-6
    assert r.wp_kw.max() <= cfg.waermepumpe.nennleistung_kw + 1e-6
    assert r.kessel_kw.max() <= cfg.backup.nennleistung_kw + 1e-6


def test_wochenwahl(jahreslauf):
    cfg, erg = jahreslauf
    r = einsatz_reihen(erg.bilanz, cfg.backup.wirkungsgrad)
    starts = wochenstarts(r)
    assert starts[0] == pd.Timestamp("2027-01-01") and len(starts) == 53
    assert wochenstart_hoechste_last(r) in starts


def test_figuren_und_png(jahreslauf):
    cfg, erg = jahreslauf
    r = einsatz_reihen(erg.bilanz, cfg.backup.wirkungsgrad)
    fig = figur_jahresuebersicht(r, 800, 1000, 5000)
    assert len([a for a in fig.axes if a.get_title(loc="left")]) == 3
    fig2 = figur_woche(r, r.index[0], 5000)
    assert len(fig2.axes) == 2
    jahr, woche, start = einsatz_bilder(erg.bilanz, cfg)
    assert jahr.startswith(b"\x89PNG") and woche.startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        figur_woche(r, pd.Timestamp("2030-01-01"), 5000)


def test_ohne_stundenspalten_nicht_verfuegbar():
    assert not einsatz_verfuegbar(pd.DataFrame({"waermelast_kwh": [1.0]}))
