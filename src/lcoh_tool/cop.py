"""COP der Waermepumpe je Stunde: konstant (JAZ) oder temperaturabhaengig mit ERA5-Lufttemperatur.

Temperaturabhaengig: Carnot-Modell mit Guetegrad
``COP = guetegrad * (T_vorlauf + 273,15) / (T_vorlauf - T_quelle)``, begrenzt auf ``cop_min`` bis
``cop_max``. Waermequelle ist die Aussenluft (ERA5-Lufttemperatur in 2 m am Standort der
Waermepumpe, Referenzjahr). Standort: ``waermepumpe.breitengrad/laengengrad``, sonst der
Windpark-Standort (windpowerlib) bzw. der lpagg-Standort.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from lcoh_tool.config import ToolConfig, WaermepumpeConfig

MODI = ("konstant", "temperaturabhaengig")


def cop_aus_temperatur(temperatur_c, wp: WaermepumpeConfig):
    """COP fuer Quellentemperatur(en) in Grad Celsius (Skalar oder Array)."""
    t_vl = wp.vorlauftemperatur_c
    hub = np.maximum(t_vl - np.asarray(temperatur_c, dtype=float), 1.0)  # mind. 1 K Temperaturhub
    cop = wp.guetegrad * (t_vl + 273.15) / hub
    return np.clip(cop, wp.cop_min, wp.cop_max)


def _standort(config: ToolConfig) -> tuple[float, float]:
    wp = config.waermepumpe
    if wp.breitengrad is not None and wp.laengengrad is not None:
        return wp.breitengrad, wp.laengengrad
    wl = config.windpark.windpowerlib
    if wl is not None:
        return wl.breitengrad, wl.laengengrad
    lp = config.waermebedarf.lpagg
    if lp is not None and lp.breitengrad is not None and lp.laengengrad is not None:
        return lp.breitengrad, lp.laengengrad
    raise ValueError(
        "Der temperaturabhaengige COP braucht einen Standort: waermepumpe.breitengrad/laengengrad setzen."
    )


def lade_temperatur(config: ToolConfig, jahr: int) -> pd.Series:
    """ERA5-Lufttemperatur (Grad C, stuendlich) am WP-Standort fuer ``jahr`` (mit Cache)."""
    from lcoh_tool.config import WindpowerlibConfig
    from lcoh_tool.wetterdaten import lade_wetterdaten

    breite, laenge = _standort(config)
    wl = config.windpark.windpowerlib
    wetter = lade_wetterdaten(
        WindpowerlibConfig(
            breitengrad=breite,
            laengengrad=laenge,
            jahr=jahr,
            wetter_cache_ordner=wl.wetter_cache_ordner if wl is not None else "data/wetter_cache",
        )
    )
    return wetter["temperatur_c"]


def temperatur_auf_index(temperatur: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """Ordnet die Temperaturreihe den Stunden von ``index`` zu (nach Monat/Tag/Stunde, jahresunabhaengig)."""
    quelle = pd.Series(
        temperatur.to_numpy(),
        index=pd.MultiIndex.from_arrays([temperatur.index.month, temperatur.index.day, temperatur.index.hour]),
    )
    quelle = quelle[~quelle.index.duplicated()]
    tag = np.asarray(index.day)
    if (2, 29, 0) not in quelle.index:  # Quelljahr ohne 29. Februar: Werte des 28. Februar nehmen
        tag = np.where((index.month == 2) & (index.day == 29), 28, tag)
    ziel = pd.MultiIndex.from_arrays([index.month, tag, index.hour])
    werte = quelle.reindex(ziel).ffill().bfill()
    return pd.Series(werte.to_numpy(), index=index, name="temperatur_c")


def cop_reihe(config: ToolConfig, index: pd.DatetimeIndex, temperatur: pd.Series | None = None) -> pd.Series:
    """COP je Stunde von ``index``. ``temperatur`` (Grad C) ueberspringt den ERA5-Abruf (Tests)."""
    wp = config.waermepumpe
    if wp.cop_modus == "konstant":
        return pd.Series(float(wp.jazl), index=index, name="cop")
    if wp.cop_modus != "temperaturabhaengig":
        raise ValueError(f"cop_modus muss einer von {MODI} sein, nicht '{wp.cop_modus}'.")
    if temperatur is None:
        jahr = config.referenzjahr if config.referenzjahr is not None else int(index[0].year)
        temperatur = lade_temperatur(config, jahr)
    t = temperatur_auf_index(temperatur, index)
    return pd.Series(cop_aus_temperatur(t.to_numpy(), wp), index=index, name="cop")
