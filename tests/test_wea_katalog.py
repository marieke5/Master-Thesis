import pytest

pytest.importorskip("windpowerlib")

from lcoh_tool.wea_katalog import _hoehen, bezeichnung, lade_wea_katalog


def test_hoehen_werden_zerlegt():
    assert _hoehen("99; 129; 135; 159") == [99.0, 129.0, 135.0, 159.0]
    assert _hoehen("87,5; 100;") == [87.5, 100.0]
    assert _hoehen(float("nan")) == []


def test_katalog_enthaelt_e141_mit_leistung_und_nabenhoehen():
    k = lade_wea_katalog()
    z = k[k.turbine_type == "E-141/4200"].iloc[0]
    assert z.nennleistung_kw == pytest.approx(4200)
    assert z.rotordurchmesser_m == pytest.approx(141)
    assert 129.0 in z.nabenhoehen_m
    assert "4,2 MW" in bezeichnung(z)


def test_katalog_nur_typen_mit_leistungskurve_ohne_duplikate():
    k = lade_wea_katalog()
    assert len(k) > 20
    assert k["turbine_type"].is_unique
