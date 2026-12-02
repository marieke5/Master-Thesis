"""Katalog der WEA-Typen aus der windpowerlib-Datenbank (fuer die Auswahl in der GUI).

Liest die mitgelieferte Turbinentabelle von windpowerlib (OEDB-Kopie, ohne Internet). Nur Typen mit
Leistungskurve sind brauchbar. Nennleistung und Rotordurchmesser kommen aus der Datenbank; die
Nabenhoehe ist dort als Liste der angebotenen Hoehen hinterlegt (z. B. "99; 129; 135; 159").
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

SPALTEN = ["turbine_type", "hersteller", "name", "nennleistung_kw", "rotordurchmesser_m", "nabenhoehen_m"]


def _hoehen(text) -> list[float]:
    """Zerlegt "87,5; 100; 120;" in [87.5, 100.0, 120.0]."""
    if not isinstance(text, str):
        return []
    werte = []
    for teil in text.replace(",", ".").split(";"):
        try:
            werte.append(float(teil))
        except ValueError:
            continue
    return sorted(set(werte))


def lade_wea_katalog() -> pd.DataFrame:
    """Alle WEA-Typen mit Leistungskurve. Wirft ImportError, wenn windpowerlib fehlt."""
    import windpowerlib

    tabelle = Path(windpowerlib.__file__).parent / "oedb" / "turbine_data.csv"
    df = pd.read_csv(tabelle)
    df = df[df["has_power_curve"].astype(str).str.lower().isin(["true", "1"])]
    df = df.dropna(subset=["turbine_type", "nominal_power"]).copy()
    df["nennleistung_kw"] = df["nominal_power"].astype(float) / 1000
    df["rotordurchmesser_m"] = pd.to_numeric(df["rotor_diameter"], errors="coerce")
    df["nabenhoehen_m"] = df["hub_height"].map(_hoehen)
    df["hersteller"] = df["manufacturer"].fillna("")
    df["name"] = df["name"].fillna(df["turbine_type"])
    df = df.drop_duplicates("turbine_type").sort_values(["hersteller", "nennleistung_kw", "turbine_type"])
    return df[SPALTEN].reset_index(drop=True)


def bezeichnung(zeile: pd.Series) -> str:
    """Beschriftung im Auswahlmenue, z. B. "Enercon E-141/4200 (4,2 MW)"."""
    mw = f"{zeile['nennleistung_kw'] / 1000:.1f}".replace(".", ",")
    return f"{zeile['hersteller']} {zeile['turbine_type']} ({mw} MW)".strip()
