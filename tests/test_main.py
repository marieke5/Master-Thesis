from pathlib import Path

from lcoh_tool.main import run

PARAMETER_CONFIG = Path(__file__).parents[1] / "config" / "parameter.yaml"


def test_run_end_to_end_ohne_fehler(capsys, tmp_path):
    """Rauchtest: das gesamte Beispielprojekt läuft ohne Exception durch
    und gibt ein LCOH-Ergebnis aus."""
    text = PARAMETER_CONFIG.read_text(encoding="utf-8").replace("cop_modus: temperaturabhaengig", "cop_modus: konstant").replace("netzstrom_modus: markt", "netzstrom_modus: fest")
    datei = tmp_path / "parameter.yaml"
    datei.write_text(text, encoding="utf-8")  # Standard ist ERA5-abhängig (Netzabruf), der Test bleibt offline
    run(str(datei))
    ausgabe = capsys.readouterr().out
    assert "LCOH Direktanschluss" in ausgabe
