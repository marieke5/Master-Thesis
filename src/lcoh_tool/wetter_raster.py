"""ERA5-Gebietsdaten (Raster) fuer ein ganzes Gebiet statt vieler Punktabrufe.

Ein Gebietsabruf (``reanalysis-era5-single-levels``, netCDF, je Monat eine Anfrage) holt alle
Gitterpunkte eines Rechtecks auf einmal und speichert sie als eine Datei pro Jahr:
``<raster_ordner>/era5_raster_<jahr>.nc``. ``lade_wetterdaten`` liest daraus den
naechstgelegenen Gitterpunkt, ohne Internet und ohne CDS-Account.

Vorladen (einmal, z. B. auf dem Server)::

    python -m lcoh_tool.wetter_vorladen --jahre 2023 --gebiet nord

Braucht ``cdsapi`` und ``xarray``/``netCDF4`` (Extra ``era5``).
"""

from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path

import pandas as pd

VARIABLEN = [
    "100m_u_component_of_wind",
    "100m_v_component_of_wind",
    "10m_u_component_of_wind",
    "10m_v_component_of_wind",
    "2m_temperature",
    "surface_pressure",
]
KURZNAMEN = ("u100", "v100", "u10", "v10", "t2m", "sp")

# Gebiete als (Nord, West, Sued, Ost) in Grad; Gitterpunkte liegen auf Vielfachen von 0,25 Grad.
VORLADEN_WARTEZEITEN_S = (300,) * 72  # beim Vorladen bis zu 6 h auf freie Plaetze in der CDS-Warteschlange warten

GEBIETE = {
    "nord": (55.25, 6.0, 51.25, 14.75),  # Schleswig-Holstein, Mecklenburg-Vorpommern, Niedersachsen
    "deutschland": (55.25, 5.75, 47.25, 15.25),
}


def raster_datei(raster_ordner: str | Path, jahr: int) -> Path:
    return Path(raster_ordner) / f"era5_raster_{jahr}.nc"


def _oeffne(datei: Path):
    try:
        import xarray as xr
    except ImportError as fehler:  # pragma: no cover
        raise ImportError('Das ERA5-Raster braucht xarray/netCDF4: pip install -e ".[era5]"') from fehler
    return xr.open_dataset(datei)


def lese_punkt(datei: Path, breitengrad: float, laengengrad: float) -> pd.DataFrame | None:
    """Rohdaten (Spalten u100, v100, u10, v10, t2m, sp, Index valid_time) des naechsten Gitterpunkts.

    Gibt ``None`` zurueck, wenn der Punkt ausserhalb des gespeicherten Gebiets liegt.
    """
    with _oeffne(datei) as ds:
        lat, lon = ds["latitude"].to_numpy(), ds["longitude"].to_numpy()
        schritt = 0.25
        if not (lat.min() - schritt / 2 <= breitengrad <= lat.max() + schritt / 2
                and lon.min() - schritt / 2 <= laengengrad <= lon.max() + schritt / 2):
            return None
        punkt = ds[list(KURZNAMEN)].sel(latitude=breitengrad, longitude=laengengrad, method="nearest")
        df = punkt.to_dataframe()
    zeit = "valid_time" if "valid_time" in df.index.names else "time"
    if df.index.nlevels > 1:  # zusaetzliche Dimension (expver/number): mitteln
        df = df.groupby(level=zeit).mean(numeric_only=True)
    df = df[list(KURZNAMEN)]
    df.index = pd.DatetimeIndex(df.index, name="valid_time")
    return df


def hole_gebiet(
    jahr: int,
    gebiet: tuple[float, float, float, float],
    raster_ordner: str | Path = "data/wetter_raster",
    client=None,
    melde=print,
) -> Path:
    """Holt ein Jahr ERA5 fuer ``gebiet`` (Nord, West, Sued, Ost) nacheinander je Monat und speichert es.

    Schon geladene Monatsteile (``_teile/``) werden uebersprungen, ein abgebrochener Lauf kann also
    fortgesetzt werden.
    """
    from lcoh_tool.wetterdaten import _cds_abruf

    if client is None:
        import cdsapi

        client = cdsapi.Client()
    ordner = Path(raster_ordner)
    teile = ordner / "_teile"
    teile.mkdir(parents=True, exist_ok=True)
    nord, west, sued, ost = gebiet
    dateien = []
    for monat in range(1, 13):
        teil = teile / f"era5_{jahr}_{monat:02d}.nc"
        dateien.append(teil)
        if teil.exists():
            melde(f"{jahr}-{monat:02d}: schon vorhanden")
            continue
        anfrage = {
            "product_type": ["reanalysis"],
            "variable": VARIABLEN,
            "year": [str(jahr)],
            "month": [f"{monat:02d}"],
            "day": [f"{d:02d}" for d in range(1, 32)],
            "time": [f"{h:02d}:00" for h in range(24)],
            "area": [nord, west, sued, ost],
            "data_format": "netcdf",
            "download_format": "unarchived",
        }
        melde(f"{jahr}-{monat:02d}: Abruf ...")
        roh = teil.with_suffix(".tmp")
        _cds_abruf(client, "reanalysis-era5-single-levels", anfrage, str(roh), VORLADEN_WARTEZEITEN_S, melde)
        _entpacke(roh, teil)
        melde(f"{jahr}-{monat:02d}: fertig")
    ziel = raster_datei(ordner, jahr)
    _fuege_zusammen(dateien, ziel)
    for teil in dateien:
        teil.unlink(missing_ok=True)
    melde(f"Gespeichert: {ziel}")
    return ziel


def _entpacke(roh: Path, ziel: Path) -> None:
    """Die CDS-Antwort ist eine netCDF-Datei, bei Mischformaten ein ZIP mit netCDF-Dateien."""
    if zipfile.is_zipfile(roh):
        import xarray as xr

        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(roh) as archiv:
            namen = [n for n in archiv.namelist() if n.lower().endswith(".nc")]
            if not namen:
                raise ValueError(f"ERA5-ZIP enthaelt keine netCDF-Datei: {archiv.namelist()}")
            archiv.extractall(tmp)
            teile = [xr.open_dataset(Path(tmp) / n) for n in namen]
            xr.merge(teile, compat="override").load().to_netcdf(ziel)
            for t in teile:
                t.close()
        roh.unlink()
    else:
        roh.replace(ziel)


def _fuege_zusammen(dateien: list[Path], ziel: Path) -> None:
    """Fuegt die Monatsteile zeitlich zusammen und speichert komprimiert (atomar)."""
    import xarray as xr

    teile = [xr.open_dataset(d) for d in dateien]  # ohne dask: Monatsteile einzeln oeffnen
    try:
        zeit = "valid_time" if "valid_time" in teile[0].dims else "time"
        ds = xr.concat([t[[n for n in KURZNAMEN if n in t]] for t in teile], dim=zeit).sortby(zeit).load()
    finally:
        for t in teile:
            t.close()
    fehlend = [n for n in KURZNAMEN if n not in ds]
    if fehlend:
        raise ValueError(f"ERA5-Gebietsdaten ohne Variablen: {fehlend}")
    kodierung = {n: {"zlib": True, "complevel": 4, "dtype": "float32"} for n in KURZNAMEN}
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_suffix(".tmp")
    ds.to_netcdf(tmp, encoding=kodierung)
    tmp.replace(ziel)
