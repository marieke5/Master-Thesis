"""Wetter- und Marktpreisdaten vorab in den Cache laden (einmal, z. B. auf dem Server).

Beispiele (PowerShell)::

    python -m lcoh_tool.wetter_vorladen --jahre 2023 --gebiet nord
    python -m lcoh_tool.wetter_vorladen --jahre 2022 2023 2024 --gebiet deutschland --marktpreise
    python -m lcoh_tool.wetter_vorladen --jahre 2023 --bbox 55.25 6.0 51.25 14.75

Die Anfragen laufen nacheinander (CDS-Warteschlange). Ein Abbruch ist unkritisch: schon geladene
Monate werden beim naechsten Start uebersprungen. Danach rechnet das Tool ohne Internet und Token;
fuer Server ohne Live-Abrufe die Umgebungsvariable ``LCOH_NUR_CACHE=1`` setzen.
"""

from __future__ import annotations

import argparse
from datetime import date

from lcoh_tool.wetter_raster import GEBIETE, hole_gebiet


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="ERA5-Raster und ENTSO-E-Preise vorladen")
    parser.add_argument("--jahre", type=int, nargs="+", help="einzelne Jahre, z. B. 2022 2023")
    parser.add_argument("--von", type=int, help="erstes Jahr eines Bereichs, z. B. 2000")
    parser.add_argument("--bis", type=int, help="letztes Jahr eines Bereichs, z. B. 2020")
    gebiet = parser.add_mutually_exclusive_group()
    gebiet.add_argument("--gebiet", choices=sorted(GEBIETE), default="nord")
    gebiet.add_argument("--bbox", type=float, nargs=4, metavar=("NORD", "WEST", "SUED", "OST"))
    parser.add_argument("--raster-ordner", default="data/wetter_raster")
    parser.add_argument("--marktpreise", action="store_true", help="auch ENTSO-E-Preise (Token noetig)")
    parser.add_argument("--zone", default="DE_LU")
    parser.add_argument("--preis-ordner", default="data")
    args = parser.parse_args(argv)

    jahre = list(args.jahre or [])
    if args.von is not None and args.bis is not None:
        jahre += range(args.von, args.bis + 1)
    if not jahre:
        parser.error("Bitte --jahre oder --von/--bis angeben")
    aktuell = date.today().year
    for jahr in [j for j in jahre if j >= aktuell]:
        print(f"{jahr}: uebersprungen (Jahr noch nicht abgeschlossen; ERA5 liegt ca. 5 Tage verzoegert vor)")
    jahre = [j for j in jahre if j < aktuell]
    box = tuple(args.bbox) if args.bbox else GEBIETE[args.gebiet]
    for jahr in sorted(set(jahre)):
        print(f"== {jahr} ==")
        hole_gebiet(jahr, box, args.raster_ordner)
        if args.marktpreise and args.zone == "DE_LU" and jahr < 2019:
            print(f"Marktpreise {jahr}: uebersprungen (Gebotszone DE_LU erst seit Oktober 2018)")
        elif args.marktpreise:
            from lcoh_tool.marktpreise_abruf import lade_preise_mit_cache

            lade_preise_mit_cache(jahr, args.zone, args.preis_ordner)


if __name__ == "__main__":
    main()
