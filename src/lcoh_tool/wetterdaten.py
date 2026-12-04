"""Wetterdaten fuer die Windertragsabschaetzung (siehe ``windpark.py``).

Alle Quellen liefern dasselbe flache Format (stuendlich, UTC, Index
``zeitstempel``) mit den Spalten:

- ``wind_<h>m_ms``: Windgeschwindigkeit in m/s auf <h> Meter Hoehe
  (z. B. ``wind_10m_ms``, ``wind_100m_ms``)
- ``temperatur_c``: Lufttemperatur in 2 m Hoehe in Grad Celsius
- ``druck_hpa``: Luftdruck an der Oberflaeche in hPa

Quelle ist immer ERA5: direkter Abruf aus dem Copernicus Climate Data Store (CDS) per
``cdsapi``. Braucht einen CDS-Account mit API-Key (``~/.cdsapirc``), akzeptierte
Lizenz und das Paket ``cdsapi`` (Extra ``era5``). Anfrage und Antwortformat
(ZIP mit CSV) wurden an einem echten Abruf geprueft.

Heruntergeladene Daten werden optional als CSV zwischengespeichert, damit
Rechnungen reproduzierbar sind und nicht bei jedem Lauf neu geladen wird.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from lcoh_tool.config import WindpowerlibConfig


GITTER_GRAD = 0.25  # ERA5-Rasterweite: Standorte in derselben Zelle teilen sich Daten und Cache


def _gitterpunkt(wert: float) -> float:
    return round(wert / GITTER_GRAD) * GITTER_GRAD


def nur_cache() -> bool:
    """Servermodus: ``LCOH_NUR_CACHE=1`` verbietet Live-Abrufe (CDS, ENTSO-E)."""
    import os

    return os.environ.get("LCOH_NUR_CACHE", "").strip().lower() in ("1", "true", "ja", "yes")


def lade_wetterdaten(cfg: WindpowerlibConfig) -> pd.DataFrame:
    """Liefert die ERA5-Wetterdaten fuer ``cfg``.

    Reihenfolge: (1) Punkt-Cache (CSV), (2) ERA5-Raster (``wetter_vorladen``), (3) Live-Abruf aus dem CDS,
    ausser im Servermodus (``LCOH_NUR_CACHE``). Standorte werden auf den ERA5-Gitterpunkt gerundet.
    """
    breite, laenge = _gitterpunkt(cfg.breitengrad), _gitterpunkt(cfg.laengengrad)
    for cache_datei in (_cache_datei(cfg), _cache_datei(cfg, exakt=True)):  # zweiter: aelteres Namensschema
        if cache_datei is not None and cache_datei.exists():
            return _lese_normiert(cache_datei)

    if cfg.wetter_cache_ordner:
        from lcoh_tool.wetter_raster import lese_punkt, raster_datei

        raster = raster_datei(Path(cfg.wetter_cache_ordner).parent / "wetter_raster", cfg.jahr)
        if raster.exists():
            roh = lese_punkt(raster, breite, laenge)
            if roh is not None:
                return _era5_df_zu_wetter(roh.reset_index())

    if nur_cache():
        raise FileNotFoundError(
            f"Keine Wetterdaten im Cache fuer {breite:g}/{laenge:g}, Jahr {cfg.jahr} (Servermodus ohne Live-Abruf). "
            f"Bitte vorladen: python -m lcoh_tool.wetter_vorladen --jahre {cfg.jahr} --gebiet deutschland"
        )

    wetter = lade_era5(breite, laenge, cfg.jahr)
    cache_datei = _cache_datei(cfg)
    if cache_datei is not None:
        cache_datei.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_datei.with_suffix(".tmp")
        wetter.to_csv(tmp, index_label="zeitstempel")
        tmp.replace(cache_datei)  # atomar: kein halb geschriebener Cache
    return wetter


CDS_WARTEZEITEN_S = (30, 60, 120, 240)  # Wartezeiten vor erneutem Versuch bei voller CDS-Warteschlange


def _cds_abruf(client, datensatz: str, anfrage: dict, ziel: str, wartezeiten: tuple = CDS_WARTEZEITEN_S, melde=None) -> None:
    """Holt einen CDS-Datensatz nacheinander. Bei voller Warteschlange ("Maximum number queued
    requests") wird mit steigender Wartezeit wiederholt, danach mit klarer Meldung abgebrochen."""
    import time

    for versuch in range(len(wartezeiten) + 1):
        try:
            client.retrieve(datensatz, anfrage).download(ziel)
            return
        except Exception as fehler:  # noqa: BLE001 - cdsapi wirft requests.HTTPError u. a.
            voll = "queued requests" in str(fehler) or "Maximum number" in str(fehler)
            if not voll:
                raise
            if versuch == len(wartezeiten):
                raise RuntimeError(
                    "Die CDS-Warteschlange ist voll: Es stehen noch eigene Anfragen offen. Offene/alte Anfragen "
                    "unter https://cds.climate.copernicus.eu/requests loeschen oder warten, bis sie fertig sind, "
                    "dann erneut berechnen (bereits geladene Daten liegen im Cache)."
                ) from fehler
            if melde:
                melde(f"CDS-Warteschlange voll, neuer Versuch in {wartezeiten[versuch]} s ({versuch + 1}/{len(wartezeiten)})")
            time.sleep(wartezeiten[versuch])


def lade_era5(breitengrad: float, laengengrad: float, jahr: int) -> pd.DataFrame:
    """Holt ein Jahr ERA5-Daten fuer einen Punkt aus dem CDS.

    Nutzt den Datensatz ``reanalysis-era5-single-levels-timeseries``
    (Punktabfrage, naechstgelegener Gitterpunkt). Der CDS liefert die Daten als
    ZIP mit einer CSV (Spalten ``valid_time, u100, v100, u10, v10, t2m, sp,
    latitude, longitude``); das Format wurde an einem echten Abruf geprueft.
    """
    try:
        import cdsapi
    except ImportError as fehler:  # pragma: no cover
        raise ImportError(
            "Fuer wetterquelle 'era5' wird cdsapi benoetigt: "
            'pip install -e ".[era5]"'
        ) from fehler

    import tempfile

    anfrage = {
        "variable": [
            "100m_u_component_of_wind",
            "100m_v_component_of_wind",
            "10m_u_component_of_wind",
            "10m_v_component_of_wind",
            "2m_temperature",
            "surface_pressure",
        ],
        "location": {"longitude": laengengrad, "latitude": breitengrad},
        "date": [f"{jahr}-01-01/{jahr}-12-31"],
        "data_format": "csv",
    }
    with tempfile.TemporaryDirectory() as ordner:
        ziel = Path(ordner) / "era5_antwort"
        _cds_abruf(cdsapi.Client(), "reanalysis-era5-single-levels-timeseries", anfrage, str(ziel))
        return _era5_antwort_zu_df(ziel)


def _era5_antwort_zu_df(datei: Path) -> pd.DataFrame:
    """Liest die CDS-Antwort (ZIP mit CSV oder direkt eine CSV)."""
    import tempfile
    import zipfile

    if zipfile.is_zipfile(datei):
        with zipfile.ZipFile(datei) as archiv:
            csv_namen = [n for n in archiv.namelist() if n.lower().endswith(".csv")]
            if not csv_namen:
                raise ValueError(f"ERA5-ZIP enthaelt keine CSV: {archiv.namelist()}")
            with tempfile.TemporaryDirectory() as ordner:
                archiv.extract(csv_namen[0], ordner)
                return _era5_csv_zu_df(Path(ordner) / csv_namen[0])
    return _era5_csv_zu_df(datei)


def _era5_csv_zu_df(pfad: Path) -> pd.DataFrame:
    """Uebersetzt die ERA5-CSV ins normierte Wetterformat (UTC, m/s, Grad C, hPa)."""
    return _era5_df_zu_wetter(pd.read_csv(pfad, parse_dates=["valid_time"]))


def _era5_df_zu_wetter(df: pd.DataFrame) -> pd.DataFrame:
    """Rohspalten (valid_time, u100, v100, u10, v10, t2m, sp) ins normierte Wetterformat."""
    fehlende = {"valid_time", "u100", "v100", "u10", "v10", "t2m", "sp"} - set(df.columns)
    if fehlende:
        raise ValueError(f"ERA5-CSV fehlen Spalten: {sorted(fehlende)}")
    return pd.DataFrame(
        {
            "wind_10m_ms": np.hypot(df["u10"], df["v10"]).to_numpy(),
            "wind_100m_ms": np.hypot(df["u100"], df["v100"]).to_numpy(),
            "temperatur_c": (df["t2m"] - 273.15).to_numpy(),
            "druck_hpa": (df["sp"] / 100.0).to_numpy(),
        },
        index=pd.DatetimeIndex(df["valid_time"], name="zeitstempel"),
    )


def _cache_datei(cfg: WindpowerlibConfig, exakt: bool = False) -> Path | None:
    if not cfg.wetter_cache_ordner:
        return None
    breite, laenge = (cfg.breitengrad, cfg.laengengrad) if exakt else (_gitterpunkt(cfg.breitengrad), _gitterpunkt(cfg.laengengrad))
    return Path(cfg.wetter_cache_ordner) / f"era5_{breite:.3f}_{laenge:.3f}_{cfg.jahr}.csv"


def _lese_normiert(pfad: Path) -> pd.DataFrame:
    df = pd.read_csv(pfad, index_col="zeitstempel", parse_dates=True)
    return df
