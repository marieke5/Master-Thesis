"""Einsatz der Komponenten: wann laufen Waermepumpe und Kessel, wann wird der Speicher be- und entladen.

Die Auswertung nutzt die Stundenbilanz der Betriebsrechnung (``betrieb.py``) und liefert zwei Grafiken:
eine Jahresuebersicht (Tag x Stunde) und eine Wochenansicht mit der Waermeerzeugung je Komponente.
Benoetigt matplotlib.
"""

from __future__ import annotations

import pandas as pd

from lcoh_tool.plots import FARBEN, MONATE, TEXT2, _plt

SPALTEN = ("strom_wp_direkt_kwh", "strom_wp_netz_kwh", "strom_bk_direkt_kwh", "strom_bk_netz_kwh",
           "cop", "waerme_in_speicher_kwh", "waerme_aus_speicher_kwh", "speicherstand_kwh", "waermelast_kwh")


def einsatz_verfuegbar(bilanz: pd.DataFrame) -> bool:
    """Nur die Betriebsweisen mit Stundenwerten je Erzeuger (PPA oder Preissteuerung) liefern diese Spalten."""
    return all(s in bilanz.columns for s in SPALTEN)


def einsatz_reihen(bilanz: pd.DataFrame, wirkungsgrad_kessel: float) -> pd.DataFrame:
    """Waermeleistung je Komponente in kW (Stundenwerte), jeweils aus Direkt- und Netzstrom."""
    b = bilanz
    return pd.DataFrame(
        {
            "wp_kw": (b["strom_wp_direkt_kwh"] + b["strom_wp_netz_kwh"]) * b["cop"],
            "kessel_kw": (b["strom_bk_direkt_kwh"] + b["strom_bk_netz_kwh"]) * wirkungsgrad_kessel,
            "speicher_laden_kw": b["waerme_in_speicher_kwh"],
            "speicher_entladen_kw": b["waerme_aus_speicher_kwh"],
            "last_kw": b["waermelast_kwh"],
            "speicherstand_kwh": b["speicherstand_kwh"],
        },
        index=bilanz.index,
    )


def wochenstarts(reihen: pd.DataFrame) -> list[pd.Timestamp]:
    """Beginn aller (ganzen oder angebrochenen) Wochen im Zeitraum, jeweils 7 Tage ab dem ersten Tag."""
    erster = reihen.index[0].normalize()
    return list(pd.date_range(erster, reihen.index[-1], freq="7D"))


def wochenstart_hoechste_last(reihen: pd.DataFrame) -> pd.Timestamp:
    """Start der 7-Tage-Woche mit der hoechsten Waermelast (Standardansicht)."""
    starts = wochenstarts(reihen)
    summen = [reihen.loc[s: s + pd.Timedelta(days=7) - pd.Timedelta(hours=1), "last_kw"].sum() for s in starts]
    return starts[int(pd.Series(summen).idxmax())]


def _farbverlauf(farbe: str):
    from matplotlib.colors import LinearSegmentedColormap

    return LinearSegmentedColormap.from_list("verlauf", ["#f4f3ef", farbe])


def _tag_stunde(serie: pd.Series):
    """Matrix Stunde (Zeilen) x Tag (Spalten) und die Tagesdaten."""
    tabelle = serie.groupby([serie.index.normalize(), serie.index.hour]).mean().unstack()
    return tabelle.T.reindex(range(24)), tabelle.index


def figur_jahresuebersicht(reihen: pd.DataFrame, wp_nennleistung_kw: float, kessel_nennleistung_kw: float,
                           speicher_kapazitaet_kwh: float):
    """Drei Heatmaps (Tag x Stunde): Auslastung Waermepumpe und Kessel, Fuellstand des Speichers."""
    plt = _plt()
    felder = [
        ("Wärmepumpe: Auslastung [% der Nennleistung]", reihen["wp_kw"] / max(wp_nennleistung_kw, 1e-9) * 100,
         FARBEN["wp"]),
        ("Elektrodenkessel: Auslastung [% der Nennleistung]",
         reihen["kessel_kw"] / max(kessel_nennleistung_kw, 1e-9) * 100, FARBEN["ek"]),
        ("Speicher: Füllstand [% der Kapazität]",
         reihen["speicherstand_kwh"] / max(speicher_kapazitaet_kwh, 1e-9) * 100, FARBEN["speicher"]),
    ]
    fig, achsen = plt.subplots(len(felder), 1, figsize=(7.0, 1.45 * len(felder) + 0.4), sharex=True)
    for ax, (titel, serie, farbe) in zip(achsen, felder):
        matrix, tage = _tag_stunde(serie)
        bild = ax.imshow(matrix.to_numpy(dtype=float), aspect="auto", origin="lower", cmap=_farbverlauf(farbe),
                         vmin=0, vmax=100, interpolation="nearest",
                         extent=(0, len(tage), -0.5, 23.5))
        ax.set_title(titel)
        ax.set_yticks([0, 6, 12, 18])
        ax.set_ylabel("Uhr")
        ax.grid(False)
        leiste = fig.colorbar(bild, ax=ax, pad=0.01, fraction=0.025)
        leiste.ax.tick_params(labelsize=7)
    monatsanfang = [i for i, t in enumerate(tage) if t.day == 1]
    achsen[-1].set_xticks([i + 0.5 for i in monatsanfang])
    achsen[-1].set_xticklabels([MONATE[tage[i].month - 1] for i in monatsanfang])
    fig.tight_layout()
    return fig


def figur_woche(reihen: pd.DataFrame, start: pd.Timestamp, speicher_kapazitaet_kwh: float):
    """Eine Woche: gestapelte Waermeerzeugung (Waermepumpe, Kessel, Speicherentnahme) gegen die Last und der Speicherstand."""
    plt = _plt()
    woche = reihen.loc[start: start + pd.Timedelta(days=7) - pd.Timedelta(hours=1)]
    if woche.empty:
        raise ValueError(f"Keine Daten für die Woche ab {start:%d.%m.%Y}.")
    import matplotlib.dates as mdates

    fig, (oben, unten) = plt.subplots(2, 1, figsize=(7.0, 4.4), sharex=True,
                                      gridspec_kw={"height_ratios": [2.2, 1]})
    oben.stackplot(woche.index, woche["wp_kw"], woche["kessel_kw"], woche["speicher_entladen_kw"],
                   colors=[FARBEN["wp"], FARBEN["ek"], FARBEN["entladung"]], step="post",
                   labels=["Wärmepumpe", "Elektrodenkessel", "Speicher entlädt"])
    oben.step(woche.index, woche["last_kw"], where="post", color="#0b0b0b", linewidth=1.0, label="Wärmelast")
    oben.step(woche.index, woche["last_kw"] + woche["speicher_laden_kw"], where="post", color=FARBEN["beladung"],
              linewidth=0.9, linestyle="--", label="Last + Speicher lädt")
    oben.set_ylabel("Wärmeleistung [kW]")
    oben.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.25), fontsize=8)
    unten.fill_between(woche.index, woche["speicherstand_kwh"], step="post", color=FARBEN["speicher"], alpha=0.35)
    unten.step(woche.index, woche["speicherstand_kwh"], where="post", color=FARBEN["speicher"], linewidth=1.0)
    unten.set_ylabel("Speicher [kWh]")
    unten.set_ylim(0, max(speicher_kapazitaet_kwh, 1) * 1.05)
    tage = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    unten.xaxis.set_major_locator(mdates.DayLocator())
    unten.xaxis.set_major_formatter(plt.FuncFormatter(
        lambda v, _: f"{tage[mdates.num2date(v).weekday()]} {mdates.num2date(v):%d.%m.}"))
    fig.tight_layout()
    return fig


def als_png(fig, dpi: int = 160) -> bytes:
    """Rendert die Figur als PNG-Bytes und gibt sie frei (kein globaler matplotlib-Zustand)."""
    import io

    puffer = io.BytesIO()
    fig.savefig(puffer, format="png", dpi=dpi, bbox_inches="tight")
    _plt().close(fig)
    return puffer.getvalue()


def einsatz_bilder(bilanz: pd.DataFrame, config, start: pd.Timestamp | None = None) -> tuple[bytes, bytes, pd.Timestamp]:
    """Jahresuebersicht und Wochenansicht als PNG sowie den Start der gezeigten Woche."""
    reihen = einsatz_reihen(bilanz, config.backup.wirkungsgrad)
    start = start if start is not None else wochenstart_hoechste_last(reihen)
    kap = config.speicher.kapazitaet_kwh
    jahr = figur_jahresuebersicht(reihen, config.waermepumpe.nennleistung_kw, config.backup.nennleistung_kw, kap)
    woche = figur_woche(reihen, start, kap)
    return als_png(jahr), als_png(woche), start
