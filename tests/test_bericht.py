import numpy as np
import pandas as pd
import pytest

pytest.importorskip("reportlab")
pytest.importorskip("matplotlib")

from lcoh_tool.bericht import eingabe_bloecke, erstelle_bericht, kennzahl_zeilen, lcoh_faelle, zahl
from lcoh_tool.config import load_config
from lcoh_tool.projekt import berechne_projekt
from tests.conftest import PARAMETER, basis_config, steuerung_config


def _jahreslauf(cfg):
    idx = pd.date_range("2027-01-01", periods=8760, freq="h")
    t = np.arange(8760)
    erzeugung = pd.Series(1500 + 1000 * np.sin(t / 37.0) ** 2, index=idx)
    last = pd.Series(300 + 250 * np.cos(2 * np.pi * t / 8760), index=idx)
    return berechne_projekt(cfg, erzeugungsprofil=erzeugung, waermelastprofil=last)


def _seiten(pdf: bytes) -> int:
    return pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page ") - pdf.count(b"/Type /Pages")


def test_zahl_deutsch():
    assert zahl(1234.56, 1) == "1.234,6"
    assert zahl(5, 0, "kW") == "5 kW"
    assert zahl(None) == "-"


@pytest.mark.parametrize("cfg", [basis_config, steuerung_config], ids=["ohne_ppa", "gesteuert"])
def test_bericht_ohne_ppa(cfg):
    erg = berechne_projekt(cfg())
    pdf = erstelle_bericht(erg, 2023)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 10_000


def test_bericht_jahreslauf_mit_ppa_hat_drei_seiten():
    cfg = load_config(PARAMETER)
    cfg.waermepumpe.cop_modus = "konstant"
    cfg.waermepumpe.verfuegbarkeit = 1.0
    cfg.wirtschaft.netzstrom_modus = "fest"
    cfg.referenzjahr = None
    assert cfg.ppa is not None
    erg = _jahreslauf(cfg)
    pdf = erstelle_bericht(erg, 2023)
    assert pdf.startswith(b"%PDF")
    assert b"/Count 3" in pdf  # Kernergebnis, Kennzahlen/Zeitreihen, Einsatz der Komponenten
    namen = [n for n, _ in lcoh_faelle(erg)]
    assert "Netzbezug mit PPA" in namen and "Mit Direktleitung" in namen


def test_eingabebloecke_und_kennzahlen_sind_gefuellt():
    erg = berechne_projekt(basis_config())
    bloecke = dict(eingabe_bloecke(erg))
    assert {"Windpark", "Technik", "Strombezug", "Kosten und Wirtschaft"} <= set(bloecke)
    assert all(zeilen for zeilen in bloecke.values())
    assert any(n == "Erzeugung WEA" for n, _ in kennzahl_zeilen(erg))
