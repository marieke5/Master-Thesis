from pathlib import Path

import pytest

from lcoh_tool.config import load_config

PARAMETER_CONFIG = Path(__file__).parents[1] / "config" / "parameter.yaml"


def test_load_config_liest_projektname():
    config = load_config(PARAMETER_CONFIG)
    assert config.projektname == "Direktanschluss Windpark an Wärmeerzeuger (Parameterbeispiel)"


def test_load_config_setzt_verschachtelte_werte():
    config = load_config(PARAMETER_CONFIG)
    assert config.waermepumpe.jazl == pytest.approx(3.2)
    assert config.backup.typ == "elektrodenkessel"
    assert config.wirtschaft.wacc == pytest.approx(0.05)


def test_load_config_liest_netzstrompreis():
    config = load_config(PARAMETER_CONFIG)
    assert config.wirtschaft.netzstrompreis_eur_pro_mwh == pytest.approx(90)


def test_load_config_uebernimmt_alte_strompreisszenarien(tmp_path):
    text = PARAMETER_CONFIG.read_text(encoding="utf-8").replace(
        "  netzstrompreis_eur_pro_mwh: 90",
        "  strompreisszenario_aktiv: worst_case\n  strompreisszenarien:\n"
        "    best_case_eur_pro_mwh: 70\n    realistisch_eur_pro_mwh: 90\n    worst_case_eur_pro_mwh: 130\n"
        "  #",
    )
    datei = tmp_path / "alt.yaml"
    datei.write_text(text, encoding="utf-8")
    assert load_config(datei).wirtschaft.netzstrompreis_eur_pro_mwh == pytest.approx(130)


def test_waermepumpe_standard_verfuegbarkeit_und_cop_modus():
    wp = load_config(PARAMETER_CONFIG).waermepumpe
    assert wp.verfuegbarkeit == 0.99
    assert wp.cop_modus == "temperaturabhaengig"


def test_alte_wartungsfelder_werden_ignoriert(tmp_path):
    text = PARAMETER_CONFIG.read_text(encoding="utf-8").replace("  jazl:", "  wartung_tage: 7\n  wartung_start: '07-01'\n  jazl:")
    datei = tmp_path / "alt.yaml"
    datei.write_text(text, encoding="utf-8")
    assert load_config(datei).waermepumpe.verfuegbarkeit == 0.99


def test_load_config_datei_fehlt():
    with pytest.raises(FileNotFoundError):
        load_config("config/existiert_nicht.yaml")


def test_weitere_anlagen_aus_yaml(tmp_path):
    text = PARAMETER_CONFIG.read_text(encoding="utf-8").replace(
        "    anzahl_anlagen: 1\n",
        "    anzahl_anlagen: 1\n    weitere_anlagen:\n      - {anlagentyp: E-82/2300, nabenhoehe_m: 108, anzahl: 2}\n",
    )
    datei = tmp_path / "mehrere.yaml"
    datei.write_text(text, encoding="utf-8")
    wl = load_config(datei).windpark.windpowerlib
    assert [(a.anlagentyp, a.nabenhoehe_m, a.anzahl) for a in wl.weitere_anlagen] == [("E-82/2300", 108, 2)]


def test_alter_block_fossile_referenz_wird_ignoriert(tmp_path):
    text = PARAMETER_CONFIG.read_text(encoding="utf-8") + "\nfossile_referenz:\n  aktiv: true\n  capex_eur: 1\n"
    datei = tmp_path / "alt.yaml"
    datei.write_text(text, encoding="utf-8")
    config = load_config(datei)
    assert not hasattr(config, "fossile_referenz")


def test_alter_sleeving_schluessel_wird_ignoriert(tmp_path):
    text = PARAMETER_CONFIG.read_text(encoding="utf-8").replace("ppa:\n", "ppa:\n  sleeving_eur_pro_mwh: 3\n", 1)
    datei = tmp_path / "alt.yaml"
    datei.write_text(text, encoding="utf-8")
    assert load_config(datei).ppa is not None
