"""Stundenscharfe Bilanz: Winderzeugung vs. Strombedarf der Wärmeerzeugung.

Kernidee (siehe Exposee): Für jede Stunde wird geprüft, ob die
Windleistung den Strombedarf der Wärmepumpe (bzw. des Backups) deckt.
- Deckt die Windleistung den Bedarf -> Direktanschluss-Strom, netzentgeltfrei.
- Reicht sie nicht -> Rückfall auf Netzbezug (mit Netzentgelt).

Der Wärmespeicher wird hier als einfacher Puffer berücksichtigt: Überschuss
an Windenergie (nach Deckung des aktuellen Bedarfs) kann - bis zur
Speicherkapazität - für spätere Stunden vorgehalten werden. Backup wird
aktiviert, sobald die Wärmepumpe (inkl. Speicherentnahme) den Bedarf nicht
mehr decken kann; die konkrete Aufteilung Wärmepumpe/Backup ist ein
Platzhalter für die methodische Vertiefung.
"""

from __future__ import annotations

import pandas as pd

from lcoh_tool.config import ToolConfig


def berechne_bilanz(
    erzeugung_kwh: pd.Series,
    waermelast_kwh: pd.Series,
    config: ToolConfig,
    cop: pd.Series | None = None,
) -> pd.DataFrame:
    """Berechnet die stundenscharfe Energiebilanz für ein Jahr.

    Gibt ein DataFrame mit einer Zeile je Stunde und den Spalten zurück:
    - ``waermelast_kwh``: Wärmebedarf
    - ``strombedarf_wp_kwh``: Strombedarf der Wärmepumpe zur Deckung der Last
    - ``erzeugung_kwh``: verfügbare Windenergie
    - ``speicherstand_kwh``: Füllstand des Wärmespeichers am Stundenende
    - ``direktanschluss_kwh``: aus Windstrom gedeckter Strombedarf
    - ``rueckfall_kwh``: aus Netzbezug gedeckter Strombedarf
    - ``deckungsluecke_kwh``: verbleibende, ungedeckte Wärmelast (Backup-Bedarf)
    """
    index = waermelast_kwh.index
    erzeugung = erzeugung_kwh.reindex(index).fillna(0.0)

    cop = cop.reindex(index) if cop is not None else pd.Series(config.waermepumpe.jazl, index=index)
    speicher_kapazitaet = config.speicher.kapazitaet_kwh
    speicherverlust = config.speicher.verlust_pro_stunde

    strombedarf_wp = waermelast_kwh / cop

    direktanschluss = pd.Series(0.0, index=index)
    rueckfall = pd.Series(0.0, index=index)
    speicherstand = pd.Series(0.0, index=index)

    aktueller_speicherstand = 0.0
    for zeitpunkt in index:
        verfuegbare_windenergie = erzeugung.loc[zeitpunkt]
        bedarf = strombedarf_wp.loc[zeitpunkt]

        # Speicherverlust seit letzter Stunde
        aktueller_speicherstand *= 1 - speicherverlust

        if verfuegbare_windenergie >= bedarf:
            # Windenergie deckt den Bedarf direkt; Überschuss geht (bis zur
            # Kapazitätsgrenze) in den Speicher.
            direktanschluss.loc[zeitpunkt] = bedarf
            ueberschuss = verfuegbare_windenergie - bedarf
            aktueller_speicherstand = min(
                speicher_kapazitaet, aktueller_speicherstand + ueberschuss
            )
        else:
            # Windenergie reicht nicht: erst Speicher nutzen, dann Rückfall.
            luecke = bedarf - verfuegbare_windenergie
            direktanschluss.loc[zeitpunkt] = verfuegbare_windenergie
            entnahme = min(luecke, aktueller_speicherstand)
            aktueller_speicherstand -= entnahme
            direktanschluss.loc[zeitpunkt] += entnahme
            luecke -= entnahme
            rueckfall.loc[zeitpunkt] = luecke

        speicherstand.loc[zeitpunkt] = aktueller_speicherstand

    ergebnis = pd.DataFrame(
        {
            "waermelast_kwh": waermelast_kwh,
            "strombedarf_wp_kwh": strombedarf_wp,
            "cop": cop,
            "erzeugung_kwh": erzeugung,
            "speicherstand_kwh": speicherstand,
            "direktanschluss_kwh": direktanschluss,
            "rueckfall_kwh": rueckfall,
        }
    )
    # Deckungslücke: bislang wird davon ausgegangen, dass WP+Speicher+Rückfall-
    # Strom den Strombedarf immer vollständig decken (kein Leistungslimit).
    # Ein Leistungslimit (Nennleistung WP/Backup) ist ein TODO für die
    # methodische Vertiefung.
    ergebnis["deckungsluecke_kwh"] = 0.0

    return ergebnis
