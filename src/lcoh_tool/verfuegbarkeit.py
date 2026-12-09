"""Verfügbarkeit der WEA: Ausfallblöcke (Wartung, Störung, Abschaltung) im Erzeugungsprofil.

Ein Ertragsgutachten oder eine WindPRO-Reihe liefert meist den Ertrag ohne Ausfälle. Für die
Frage, wie oft die Wärmeseite auf Netzbezug zurückfallen muss, werden deshalb
``(1 - verfügbarkeit)`` der Stunden in Blöcken von ``dauer_h`` Stunden zufällig, aber
reproduzierbar (``seed``) auf Null gesetzt.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def ausfallmaske(n: int, verfuegbarkeit: float, dauer_h: int, seed: int) -> np.ndarray:
    """Boolesche Maske (True = Ausfall) mit ``(1 - verfügbarkeit) * n`` Stunden in Blöcken."""
    if not 0 < verfuegbarkeit <= 1:
        raise ValueError("verfuegbarkeit muss zwischen 0 (ausschließlich) und 1 liegen.")
    n_aus = int(round((1 - verfuegbarkeit) * n))
    maske = np.zeros(n, dtype=bool)
    if n_aus == 0 or n == 0:
        return maske
    dauer = max(int(dauer_h), 1)
    rng = np.random.default_rng(seed)
    for start in rng.permutation(np.arange(0, n, dauer)):
        fehlt = n_aus - int(maske.sum())
        if fehlt <= 0:
            break
        maske[start : start + min(dauer, fehlt)] = True
    return maske


def wende_verfuegbarkeit_an(
    erzeugung: pd.Series, verfuegbarkeit: float = 1.0, dauer_h: int = 48, seed: int = 42
) -> pd.Series:
    maske = ausfallmaske(len(erzeugung), verfuegbarkeit, dauer_h, seed)
    if not maske.any():
        return erzeugung
    return erzeugung.where(~maske, 0.0)


def waermepumpe_betriebsbereit(index: pd.DatetimeIndex, wp) -> pd.Series:
    """Je Stunde 1.0 (WP kann laufen) oder 0.0 (Ausfall).

    ``wp`` ist die ``WärmepumpeConfig``. Ausfälle: zufällige, reproduzierbare Blöcke
    gemäß ``verfügbarkeit`` (wie bei der WEA, eigener Seed).
    """
    aus = ausfallmaske(len(index), wp.verfuegbarkeit, wp.ausfall_dauer_h, wp.ausfall_seed)
    return pd.Series((~aus).astype(float), index=index, name="wp_betriebsbereit")
