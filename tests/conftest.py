from pathlib import Path

import pytest

from lcoh_tool.marktpreise import load_marktpreise

BEISPIEL = Path(__file__).parents[1] / "data" / "marktpreise_beispiel.csv"


@pytest.fixture(autouse=True)
def marktpreise_ohne_entsoe(monkeypatch):
    """Tests rufen ENTSO-E nie auf, sondern lesen die 48-Stunden-Beispieldatei."""
    import lcoh_tool.projekt as projekt
    import lcoh_tool.variation as variation

    lade = lambda config: load_marktpreise(BEISPIEL)
    monkeypatch.setattr(projekt, "lade_marktpreisreihe", lade)
    monkeypatch.setattr(variation, "lade_marktpreisreihe", lade)


PARAMETER = Path(__file__).parents[1] / "config" / "parameter.yaml"


def basis_config():
    """Beispielprojekt ohne PPA und ohne preisgesteuerte Betriebsweise (48-h-Beispieldaten)."""
    from lcoh_tool.config import load_config

    cfg = load_config(PARAMETER)
    cfg.waermepumpe.cop_modus = "konstant"  # Standard der Beispiel-Config ist ERA5-abhängig (Netzabruf)
    cfg.waermepumpe.verfuegbarkeit = 1.0
    cfg.wirtschaft.netzstrom_modus = "fest"  # Standard der Beispiel-Config ist marktpreisgesteuert
    cfg.ppa = None
    cfg.steuerung = None
    cfg.windpark.verfuegbarkeit = 1.0
    cfg.referenzjahr = None
    cfg.speicher.max_ladeleistung_kw = None
    return cfg


def steuerung_config():
    """Beispielprojekt mit preisgesteuerter Direktleitung (ohne PPA)."""
    from lcoh_tool.config import SteuerungConfig, load_config

    cfg = basis_config()
    cfg.steuerung = load_config(PARAMETER).steuerung or SteuerungConfig()
    return cfg
