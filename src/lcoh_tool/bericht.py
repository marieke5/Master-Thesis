"""PDF-Übersicht eines Rechenlaufs: wichtigste Eingaben und Ergebnisse auf zwei A4-Seiten.

``erstelle_bericht(ergebnis, jahr)`` liefert die PDF-Datei als Bytes (für den Download-Button der
Oberfläche). Braucht reportlab und matplotlib (Extra ``gui``).
"""

from __future__ import annotations

import io
from datetime import date

import pandas as pd

from lcoh_tool.plots import FARBEN, MONATE, TEXT, TEXT2, _plt
from lcoh_tool.vergleich import leitungslaenge_text

SCHRIFT, SCHRIFT_FETT = "Helvetica", "Helvetica-Bold"
AKZENT = "#1f4e79"
HELL = "#e7eef5"
LINIE = "#bbbbbb"


def zahl(wert: float | None, stellen: int = 0, einheit: str = "") -> str:
    """Deutsche Zahlenschreibweise (1.234,5)."""
    if wert is None:
        return "-"
    text = f"{wert:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} {einheit}".strip()


def _ja_nein(wert: bool) -> str:
    return "ja" if wert else "nein"


# ------------------------------------------------------------------ Eingaben
def eingabe_bloecke(erg) -> list[tuple[str, list[tuple[str, str]]]]:
    """Die wichtigsten Eingabeparameter, gruppiert (Titel, [(Name, Wert), ...])."""
    c, k = erg.config, erg.kennzahlen
    w, wp, bk, sp, wi = c.windpark, c.waermepumpe, c.backup, c.speicher, c.wirtschaft

    wind = []
    wl = w.windpowerlib
    if w.quelle == "windpowerlib" and wl is not None:
        anlagen = [(wl.anlagentyp, wl.anzahl_anlagen, wl.nabenhoehe_m)] + [
            (a.anlagentyp, a.anzahl, a.nabenhoehe_m) for a in wl.weitere_anlagen
        ]
        wind.append(("Quelle", "windpowerlib (ERA5)"))
        for typ, anzahl, nabe in anlagen:
            wind.append(("WEA", f"{anzahl} x {typ}, Nabenhöhe {zahl(nabe)} m"))
        wind.append(("Standort", f"{wl.breitengrad:.4f} / {wl.laengengrad:.4f}"))
        wind.append(("Parkwirkungsgrad", zahl(wl.parkwirkungsgrad * 100, 0, "%")))
    else:
        block = "je WEA" if w.windpro_block == "je_wea" else "gesamt"
        wind.append(("Quelle", f"Zeitreihe (WindPRO, {block})"))
    wind.append(("Erzeugung", zahl(k.erzeugung_mwh, 0, "MWh/Jahr")))
    wind.append(("Volllaststunden", zahl(k.erzeugung_volllaststunden, 0, "h")))
    wind.append(("Verfügbarkeit WEA", zahl(w.verfuegbarkeit * 100, 1, "%")))

    waerme = [
        ("Wärmebedarf", zahl(k.waermebedarf_mwh, 0, "MWh/Jahr")),
        ("Wärmespitzenlast", zahl(k.waermelast_spitze_kw, 0, "kW")),
    ]
    lp = c.waermebedarf.lpagg
    if c.waermebedarf.waermelast_pfad is not None:
        waerme.append(("Quelle", "Zeitreihe (Upload)"))
    elif lp is not None:
        waerme.append(("Quelle", "Gebäudetypen (lpagg)"))
    else:
        waerme.append(("Quelle", "Jahreswert"))
    if c.referenzjahr:
        waerme.append(("Referenzjahr", str(c.referenzjahr)))

    if wp.cop_modus == "temperaturabhaengig":
        cop = f"temperaturabhängig, Ø {zahl(k.cop_mittel, 2)}"
    else:
        cop = f"konstant {zahl(wp.jazl, 2)}"
    technik = [
        ("Wärmepumpe", zahl(wp.nennleistung_kw, 0, "kW")),
        ("COP", cop),
    ]
    if wp.cop_modus == "temperaturabhaengig":
        technik.append(("Vorlauf / Gütegrad", f"{zahl(wp.vorlauftemperatur_c)} °C / {zahl(wp.guetegrad, 2)}"))
    technik += [
        ("Verfügbarkeit WP", zahl(wp.verfuegbarkeit * 100, 1, "%")),
        ("Backup", f"{str(bk.typ).capitalize()}, {zahl(bk.nennleistung_kw, 0)} kW, η {zahl(bk.wirkungsgrad, 2)}"),
        ("Speicher", f"{zahl(sp.kapazitaet_kwh, 0, 'kWh')} (thermisch)"),
    ]

    strom = []
    if c.ppa is not None:
        strom.append(("Strombezug", "PPA, pay-as-consumed"))
        strom.append(("PPA-Preis", zahl(c.ppa.preis_eur_pro_mwh, 1, "€/MWh")))
    elif c.steuerung is not None:
        strom.append(("Strombezug", "preisgesteuert (ENTSO-E)"))
        strom.append(("Preisschwelle", zahl(c.steuerung.preisschwelle_eur_pro_mwh, 1, "€/MWh")))
    if wi.netzstrom_modus == "markt":
        strom.append(("Netzstrompreis", f"Marktpreis (ENTSO-E) + {zahl(wi.netzstrom_aufschlag_eur_pro_mwh, 1, '€/MWh')}"))
    else:
        strom.append(("Netzstrompreis", zahl(wi.netzstrompreis_eur_pro_mwh, 1, "€/MWh")))
    strom.append(("Netzentgelt", zahl(wi.netzentgelt_eur_pro_mwh, 1, "€/MWh")))
    if wi.abgaben_eur_pro_mwh:
        strom.append(("Abgaben", zahl(wi.abgaben_eur_pro_mwh, 1, "€/MWh")))
    if wi.leistungspreis_eur_pro_kw_a:
        strom.append(("Leistungspreis", zahl(wi.leistungspreis_eur_pro_kw_a, 1, "€/kW und Jahr")))
    strom.append(("Netzentgeltbefreiung", _ja_nein(c.regulatorik.netzentgeltbefreiung_direktanschluss)))

    kosten = [
        ("WACC", zahl(wi.wacc * 100, 1, "%")),
        ("Abschreibungsdauer", zahl(wi.abschreibungsdauer_jahre, 0, "Jahre")),
        ("Wärmepumpe", zahl(wi.capex_waermepumpe_eur / 1000, 0, "k€")),
        ("Backup", zahl(wi.capex_backup_eur / 1000, 0, "k€")),
        ("Speicher", zahl(wi.capex_speicher_eur / 1000, 0, "k€")),
        ("Direktleitung", zahl(wi.capex_anschluss_eur / 1000, 0, "k€")),
        ("Netzanschluss", zahl(wi.capex_netzanschluss_eur / 1000, 0, "k€")),
        ("Fixe Betriebskosten", zahl(wi.opex_fix_eur_pro_jahr / 1000, 1, "k€/Jahr")),
    ]

    return [("Windpark", wind), ("Wärmebedarf", waerme), ("Technik", technik),
            ("Strombezug", strom), ("Kosten und Wirtschaft", kosten)]


# ------------------------------------------------------------------ Ergebnisse
def lcoh_faelle(erg) -> list[tuple[str, float]]:
    v = erg.vergleich
    faelle = [("Netzbezug ohne PPA", v.lcoh_netzbezug_eur_pro_mwh)]
    if v.lcoh_ppa_netz_eur_pro_mwh is not None:
        faelle.append(("Netzbezug mit PPA", v.lcoh_ppa_netz_eur_pro_mwh))
    faelle.append(("Mit Direktleitung", v.lcoh_direktleitung_eur_pro_mwh))
    return faelle


def kennzahl_zeilen(erg) -> list[tuple[str, str]]:
    k = erg.kennzahlen
    zeilen = [
        ("Erzeugung WEA", zahl(k.erzeugung_mwh, 0, "MWh")),
        ("Wärmebedarf", zahl(k.waermebedarf_mwh, 0, "MWh")),
        ("Strombedarf Wärmepumpe", zahl(k.strombedarf_wp_mwh, 0, "MWh")),
        ("Direktstrom", zahl(k.direktstrom_mwh, 0, "MWh")),
        ("Netzbezug / Rückfall", zahl(k.rueckfall_mwh, 0, "MWh")),
        ("Stunden mit Netzbezug", zahl(k.rueckfall_stunden, 0, "h")),
        ("Anteil Direktleitung", zahl(erg.anteil_direktanschluss_prozent, 1, "%")),
        ("Ungedeckte Wärme", zahl(k.deckungsluecke_mwh, 0, "MWh")),
        ("Stunden ohne Wärmepumpe", zahl(k.wp_ausfall_stunden, 0, "h")),
        ("Mittlerer COP (wärmegewichtet)", zahl(k.cop_mittel, 2)),
    ]
    if erg.config.ppa is None:
        zeilen.insert(7, ("Stunden Direktleitung aktiv", zahl(k.direktleitung_stunden, 0, "h")))
    return zeilen


# ------------------------------------------------------------------ Diagramme
def _png(fig) -> io.BytesIO:
    puffer = io.BytesIO()
    fig.savefig(puffer, format="png", dpi=200, bbox_inches="tight")
    _plt().close(fig)
    puffer.seek(0)
    return puffer


def diagramm_lcoh(erg) -> io.BytesIO:
    plt = _plt()
    faelle = lcoh_faelle(erg)
    fig, ax = plt.subplots(figsize=(7.0, 0.55 * len(faelle) + 0.7))
    namen = [n for n, _ in faelle][::-1]
    werte = [x for _, x in faelle][::-1]
    farben = [FARBEN["wind"] if n.startswith("Mit") else FARBEN["netz"] for n in namen]
    ax.barh(namen, werte, color=farben, height=0.6)
    for y, x in enumerate(werte):
        ax.text(x, y, f" {zahl(x, 1)}", va="center", fontsize=9, color=TEXT)
    ax.set_xlabel("LCOH [€/MWh]")
    ax.set_xlim(0, max(werte) * 1.18)
    ax.grid(axis="y", visible=False)
    return _png(fig)


def diagramm_monate(erg) -> io.BytesIO:
    plt = _plt()
    b = erg.bilanz
    m = b[["waermelast_kwh", "direktanschluss_kwh", "rueckfall_kwh"]].resample("MS").sum() / 1000
    fig, ax = plt.subplots(figsize=(7.0, 2.6))
    x = range(len(m))
    breite = 0.27
    for i, (spalte, name, farbe) in enumerate([
        ("waermelast_kwh", "Wärmelast", FARBEN["wp"]),
        ("direktanschluss_kwh", "Direktstrom", FARBEN["wind"]),
        ("rueckfall_kwh", "Netzbezug", FARBEN["netz"]),
    ]):
        ax.bar([p + (i - 1) * breite for p in x], m[spalte], breite, label=name, color=farbe)
    ax.set_xticks(list(x))
    ax.set_xticklabels([MONATE[t.month - 1] for t in m.index])
    ax.set_ylabel("MWh")
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.15))
    return _png(fig)


def diagramm_speicher(erg) -> io.BytesIO | None:
    b = erg.bilanz
    if "speicherstand_kwh" not in b:
        return None
    plt = _plt()
    import matplotlib.dates as mdates

    fig, ax = plt.subplots(figsize=(7.0, 2.2))
    ax.plot(b.index, b["speicherstand_kwh"], color=FARBEN["speicher"], linewidth=0.7)
    ax.set_ylabel("kWh")
    ax.set_ylim(bottom=0)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: MONATE[mdates.num2date(v).month - 1]))
    return _png(fig)


# ------------------------------------------------------------------ PDF
def erstelle_bericht(erg, jahr: int | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    breite = A4[0] - 30 * mm
    h1 = ParagraphStyle("h1", fontName=SCHRIFT_FETT, fontSize=17, leading=21, textColor=colors.HexColor(AKZENT))
    h2 = ParagraphStyle("h2", fontName=SCHRIFT_FETT, fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=4,
                        textColor=colors.HexColor(AKZENT))
    klein = ParagraphStyle("klein", fontName=SCHRIFT, fontSize=8.5, leading=11, textColor=colors.HexColor(TEXT2),
                           alignment=TA_LEFT)
    norm = ParagraphStyle("norm", fontName=SCHRIFT, fontSize=9, leading=11.5)
    hinweis = ParagraphStyle("hinweis", parent=norm, backColor=colors.HexColor("#fff4d6"), borderPadding=4,
                             spaceAfter=4)
    hinweis_blau = ParagraphStyle("hb", parent=norm, backColor=colors.HexColor(HELL), borderPadding=4)
    zelle_n = ParagraphStyle("zn", fontName=SCHRIFT, fontSize=8.5, leading=10.5)
    zelle_f = ParagraphStyle("zf", fontName=SCHRIFT_FETT, fontSize=8.5, leading=10.5)
    kachel_w = ParagraphStyle("kw", fontName=SCHRIFT_FETT, fontSize=15, leading=18, textColor=colors.HexColor(AKZENT))
    kachel_t = ParagraphStyle("kt", fontName=SCHRIFT, fontSize=8, leading=10, textColor=colors.HexColor(TEXT2))

    erg_c = erg.config
    v = erg.vergleich
    jahr = jahr or erg_c.referenzjahr
    inhalt = [
        Paragraph("Übersicht Wärmeversorgung mit Windpark-Direktanschluss", h1),
        Paragraph(f"Projekt: {erg_c.projektname} &nbsp;|&nbsp; Referenzjahr {jahr} &nbsp;|&nbsp; "
                  f"erstellt am {date.today().strftime('%d.%m.%Y')}", klein),
        Spacer(1, 6),
    ]

    # Kernergebnis als vier Kacheln
    if v.lcoh_ppa_netz_eur_pro_mwh is not None:
        vergleich_name, vergleich_wert = "LCOH Netzbezug mit PPA", v.lcoh_ppa_netz_eur_pro_mwh
        breakeven = v.breakeven_vs_ppa_netz_eur
    else:
        vergleich_name, vergleich_wert = "LCOH reiner Netzbezug", v.lcoh_netzbezug_eur_pro_mwh
        breakeven = v.breakeven_leitungskosten_eur
    kacheln = [
        (f"{zahl(v.lcoh_direktleitung_eur_pro_mwh, 1)} €/MWh", "LCOH mit Direktleitung"),
        (f"{zahl(vergleich_wert, 1)} €/MWh", vergleich_name),
        (f"{zahl(breakeven / 1000, 0)} k€", f"Break-even Leitungskosten (Annahme {zahl(v.leitungskosten_aktuell_eur / 1000, 0)} k€)"),
        ("ja" if v.direktleitung_lohnt_sich else "nein", "Direktleitung lohnt sich"),
    ]
    kt = Table([[Paragraph(w, kachel_w) for w, _ in kacheln], [Paragraph(t, kachel_t) for _, t in kacheln]],
               colWidths=[breite / 4] * 4)
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(HELL)),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor(LINIE)),
        ("LINEAFTER", (0, 0), (-2, -1), 0.5, colors.white),
        ("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    laenge_text = leitungslaenge_text(v, erg_c.wirtschaft.leitungslaenge_m)
    inhalt += [kt, Spacer(1, 4)]
    if laenge_text:
        inhalt += [Paragraph(laenge_text + " Annahme: Die Leitungskosten wachsen proportional zur Länge.", hinweis_blau),
                   Spacer(1, 4)]
    inhalt += [Image(diagramm_lcoh(erg), width=breite, height=breite * 0.20 * len(lcoh_faelle(erg)) / 3.2 + 12)]


    # Eingaben: zwei Spalten
    def block(titel, zeilen, w):
        daten = [[Paragraph(titel, zelle_f), ""]] + [[Paragraph(n, zelle_n), Paragraph(x, zelle_n)] for n, x in zeilen]
        t = Table(daten, colWidths=[w * 0.42, w * 0.58])
        t.setStyle(TableStyle([
            ("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (1, 0), colors.HexColor(HELL)),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor(LINIE)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        return t

    bloecke = eingabe_bloecke(erg)
    spalte_w = breite / 2 - 4
    links = [block(t, z, spalte_w) for t, z in bloecke[0::2]]
    rechts = [block(t, z, spalte_w) for t, z in bloecke[1::2]]
    inhalt.append(Paragraph("Wichtigste Eingaben", h2))
    spalten = Table([[_stapel(links, Spacer), _stapel(rechts, Spacer)]], colWidths=[breite / 2, breite / 2])
    spalten.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (0, 0), 8), ("RIGHTPADDING", (1, 0), (1, 0), 0)]))
    inhalt.append(spalten)

    # Seite 2: Kennzahlen, Hinweise, Zeitreihen
    inhalt += [PageBreak(), Paragraph("Kennzahlen", h2)]
    kz = Table([[Paragraph(n, zelle_n), Paragraph(x, zelle_f)] for n, x in kennzahl_zeilen(erg)],
               colWidths=[breite * 0.55, breite * 0.45])
    kz.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor(LINIE)),
                            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
    inhalt.append(kz)
    if erg.kennzahlen.hinweise:
        inhalt.append(Paragraph("Hinweise zur Plausibilität", h2))
        inhalt += [Paragraph(h, hinweis) for h in erg.kennzahlen.hinweise]
    inhalt.append(Paragraph("Monatssummen [MWh]", h2))
    inhalt.append(Image(diagramm_monate(erg), width=breite, height=breite * 2.6 / 7.0))
    sp = diagramm_speicher(erg)
    if sp is not None:
        inhalt.append(KeepTogether([Paragraph("Speicherfüllstand [kWh]", h2),
                                    Image(sp, width=breite, height=breite * 2.2 / 7.0)]))

    from lcoh_tool.einsatz import einsatz_bilder, einsatz_verfuegbar

    if einsatz_verfuegbar(erg.bilanz):
        jahr_png, woche_png, start = einsatz_bilder(erg.bilanz, erg_c)
        inhalt += [PageBreak(), Paragraph("Einsatz der Komponenten", h2),
                   Paragraph("Auslastung von Wärmepumpe und Elektrodenkessel sowie Füllstand des Speichers über das Jahr "
                             "(Tag und Uhrzeit).", klein),
                   Image(io.BytesIO(jahr_png), width=breite, height=breite * 0.69),
                   Paragraph(f"Woche mit der höchsten Wärmelast (ab {start:%d.%m.%Y})", h2),
                   Image(io.BytesIO(woche_png), width=breite * 0.93, height=breite * 0.93 * 0.62)]

    def fuss(canvas, doc):
        canvas.saveState()
        canvas.setFont(SCHRIFT, 7.5)
        canvas.setFillColor(colors.HexColor(TEXT2))
        canvas.drawString(15 * mm, 9 * mm, "LCOH-Tool Direktanschluss | Ergebnis eines Modelllaufs, keine Planungsgrundlage")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    puffer = io.BytesIO()
    SimpleDocTemplate(puffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                      bottomMargin=16 * mm, title=f"Übersicht {erg_c.projektname}", author="LCOH-Tool").build(
        inhalt, onFirstPage=fuss, onLaterPages=fuss)
    return puffer.getvalue()


def _stapel(tabellen, spacer):
    """Mehrere Tabellen untereinander in einer Zelle."""
    from reportlab.platypus import Table

    zeilen = []
    for t in tabellen:
        zeilen += [[t], [spacer(1, 6)]]
    return Table(zeilen[:-1], style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                      ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)])
