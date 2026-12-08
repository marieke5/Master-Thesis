import pytest

from lcoh_tool.vergleich import breakeven_eur, leitungslaenge_text


class _V:
    def __init__(self, kosten, breakeven, ppa=None):
        self.leitungskosten_aktuell_eur = kosten
        self.breakeven_leitungskosten_eur = breakeven
        self.breakeven_vs_ppa_netz_eur = ppa


def test_zu_teuer_leitung_muss_kuerzer_sein():
    text = leitungslaenge_text(_V(400_000, 300_000), 2000)
    assert "um 500 m (25 %) kürzer" in text and "höchstens 1.500 m" in text


def test_lohnt_sich_leitung_darf_laenger_sein():
    text = leitungslaenge_text(_V(400_000, 500_000), 2000)
    assert "bis zu 2.500 m" in text and "500 m länger" in text


def test_breakeven_nicht_positiv():
    assert "nicht" in leitungslaenge_text(_V(400_000, -1000), 2000)


def test_ohne_laenge_oder_kosten_kein_text():
    assert leitungslaenge_text(_V(400_000, 300_000), None) is None
    assert leitungslaenge_text(_V(0, 300_000), 2000) is None


def test_breakeven_mit_ppa_hat_vorrang():
    assert breakeven_eur(_V(1, 2, ppa=3)) == 3 and breakeven_eur(_V(1, 2)) == 2
