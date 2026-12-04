import pandas as pd
import pytest

from lcoh_tool.wetterdaten import lade_wetterdaten  # noqa: F401


def test_alte_wetterquellen_werden_abgelehnt_und_era5_toleriert(tmp_path):
    from pathlib import Path

    from lcoh_tool.config import load_config

    basis = (Path(__file__).parents[1] / "config" / "parameter.yaml").read_text(encoding="utf-8")
    ok = tmp_path / "ok.yaml"
    ok.write_text(basis, encoding="utf-8")  # enthaelt kein wetterquelle-Feld
    assert load_config(ok).windpark.windpowerlib.anlagentyp
    alt = tmp_path / "alt.yaml"
    alt.write_text(basis.replace("    anlagentyp:", "    wetterquelle: era5\n    anlagentyp:"), encoding="utf-8")
    assert load_config(alt).windpark.windpowerlib is not None
    falsch = tmp_path / "falsch.yaml"
    falsch.write_text(basis.replace("    anlagentyp:", "    wetterquelle: open_meteo\n    anlagentyp:"), encoding="utf-8")
    with pytest.raises(ValueError, match="nicht mehr unterstuetzt"):
        load_config(falsch)


def test_standard_wetterquelle_ist_era5():
    from lcoh_tool.config import WindpowerlibConfig

    assert not hasattr(WindpowerlibConfig(breitengrad=53.6, laengengrad=10.6), "wetterquelle")


ERA5_BEISPIEL_CSV = (
    "valid_time,u100,v100,u10,v10,t2m,sp,latitude,longitude\n"
    "2023-01-01 00:00:00,11.190704,8.6180725,6.7195435,5.484909,288.70737,100161.13,53.5,10.5\n"
    "2023-01-01 01:00:00,10.829803,8.948929,6.4891205,5.629593,288.91345,100170.22,53.5,10.5\n"
)


def test_era5_csv_wird_in_normiertes_format_uebersetzt(tmp_path):
    from lcoh_tool.wetterdaten import _era5_csv_zu_df

    pfad = tmp_path / "era5.csv"
    pfad.write_text(ERA5_BEISPIEL_CSV)
    df = _era5_csv_zu_df(pfad)
    assert list(df.columns) == ["wind_10m_ms", "wind_100m_ms", "temperatur_c", "druck_hpa"]
    assert df.index[0] == pd.Timestamp("2023-01-01 00:00")
    assert df["wind_100m_ms"].iloc[0] == pytest.approx((11.190704**2 + 8.6180725**2) ** 0.5)
    assert df["temperatur_c"].iloc[0] == pytest.approx(288.70737 - 273.15)
    assert df["druck_hpa"].iloc[0] == pytest.approx(1001.6113)


def test_era5_antwort_als_zip_wird_entpackt(tmp_path):
    import zipfile

    from lcoh_tool.wetterdaten import _era5_antwort_zu_df

    pfad = tmp_path / "antwort"
    with zipfile.ZipFile(pfad, "w") as archiv:
        archiv.writestr("reanalysis-era5-single-levels-timeseries-abc.csv", ERA5_BEISPIEL_CSV)
    df = _era5_antwort_zu_df(pfad)
    assert len(df) == 2


def test_era5_csv_mit_fehlenden_spalten_wirft_fehler(tmp_path):
    from lcoh_tool.wetterdaten import _era5_csv_zu_df

    pfad = tmp_path / "era5.csv"
    pfad.write_text("valid_time,u100\n2023-01-01 00:00:00,1.0\n")
    with pytest.raises(ValueError, match="fehlen Spalten"):
        _era5_csv_zu_df(pfad)


def test_alte_rauigkeitsfelder_in_configs_werden_ignoriert(tmp_path):
    from pathlib import Path

    from lcoh_tool.config import load_config

    basis = (Path(__file__).parents[1] / "config" / "parameter.yaml").read_text(encoding="utf-8")
    alt = tmp_path / "alt.yaml"
    alt.write_text(basis.replace("    anlagentyp:", "    rauigkeitsquelle: era5\n    rauigkeitslaenge_m: 0.3\n    anlagentyp:"),
                   encoding="utf-8")
    wl = load_config(alt).windpark.windpowerlib
    assert not hasattr(wl, "rauigkeitsquelle")
