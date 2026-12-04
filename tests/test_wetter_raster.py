import numpy as np
import pandas as pd
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("netCDF4")

from lcoh_tool import wetter_raster, wetterdaten
from lcoh_tool.config import WindpowerlibConfig
from lcoh_tool.wetter_raster import KURZNAMEN, hole_gebiet, lese_punkt, raster_datei


def _monat_ds(jahr, monat):
    zeit = pd.date_range(f"{jahr}-{monat:02d}-01", periods=pd.Period(f"{jahr}-{monat:02d}").days_in_month * 24, freq="h")
    lat, lon = [54.0, 53.75], [10.5, 10.75]
    form = (len(zeit), 2, 2)
    daten = {n: (("valid_time", "latitude", "longitude"), np.full(form, float(i + 1))) for i, n in enumerate(KURZNAMEN)}
    daten["t2m"] = (("valid_time", "latitude", "longitude"), np.full(form, 280.0))
    return xr.Dataset(daten, coords={"valid_time": zeit, "latitude": lat, "longitude": lon})


class FakeCds:
    pass


@pytest.fixture
def raster(tmp_path, monkeypatch):
    def fake(client, datensatz, anfrage, ziel, *rest):
        _monat_ds(int(anfrage["year"][0]), int(anfrage["month"][0])).to_netcdf(ziel)

    monkeypatch.setattr(wetterdaten, "_cds_abruf", fake)
    return hole_gebiet(2023, (54.0, 10.5, 53.75, 10.75), tmp_path / "wetter_raster", client=FakeCds(), melde=lambda *_: None)


def test_hole_gebiet_schreibt_jahresdatei_und_raeumt_auf(raster):
    assert raster.exists() and raster == raster_datei(raster.parent, 2023)
    assert not list((raster.parent / "_teile").glob("*.nc"))


def test_lese_punkt(raster):
    df = lese_punkt(raster, 53.8, 10.7)
    assert len(df) == 8760 and list(df.columns) == list(KURZNAMEN)
    assert df["t2m"].iloc[0] == 280.0
    assert lese_punkt(raster, 48.0, 9.0) is None


def test_lade_wetterdaten_aus_raster_und_nur_cache(raster, tmp_path, monkeypatch):
    cfg = WindpowerlibConfig(breitengrad=53.8, laengengrad=10.7, jahr=2023, wetter_cache_ordner=str(tmp_path / "wetter_cache"))
    monkeypatch.setattr(wetterdaten, "lade_era5", lambda *a: pytest.fail("kein Live-Abruf erwartet"))
    assert len(wetterdaten.lade_wetterdaten(cfg)) >= 8760
    monkeypatch.setenv("LCOH_NUR_CACHE", "1")
    cfg.breitengrad = 48.0
    with pytest.raises(FileNotFoundError, match="wetter_vorladen"):
        wetterdaten.lade_wetterdaten(cfg)
