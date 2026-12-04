import pytest

import lcoh_tool.wetterdaten as wd


class _Antwort:
    def download(self, ziel):
        pass


class _Client:
    def __init__(self, fehler_bis):
        self.aufrufe = 0
        self.fehler_bis = fehler_bis

    def retrieve(self, datensatz, anfrage):
        self.aufrufe += 1
        if self.aufrufe <= self.fehler_bis:
            raise RuntimeError("400 Client Error ... Maximum number queued requests for this dataset has been reached")
        return _Antwort()


def test_volle_warteschlange_wird_mit_wartezeit_wiederholt(monkeypatch):
    pausen = []
    monkeypatch.setattr("time.sleep", pausen.append)
    client = _Client(fehler_bis=2)
    wd._cds_abruf(client, "datensatz", {}, "ziel")
    assert client.aufrufe == 3 and pausen == list(wd.CDS_WARTEZEITEN_S[:2])


def test_dauerhaft_volle_warteschlange_gibt_klare_meldung(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="cds.climate.copernicus.eu/requests"):
        wd._cds_abruf(_Client(fehler_bis=99), "datensatz", {}, "ziel")


def test_andere_fehler_werden_nicht_wiederholt(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: pytest.fail("kein Warten bei anderen Fehlern"))

    class Kaputt:
        def retrieve(self, *a):
            raise ValueError("falscher Parameter")

    with pytest.raises(ValueError):
        wd._cds_abruf(Kaputt(), "datensatz", {}, "ziel")
