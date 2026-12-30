"""OurAirports reference files in miniature, for the importer and the app that runs it."""

from pathlib import Path

AIRPORTS_CSV = """\
type,name,latitude_deg,longitude_deg,continent,iso_country,iso_region,municipality,scheduled_service,iata_code
large_airport,San Diego Intl,32.73,-117.19,NA,US,US-CA,San Diego,yes,SAN
large_airport,Narita Intl,35.76,140.39,AS,JP,JP-12,Narita,yes,NRT
medium_airport,Okadama,43.12,141.38,AS,JP,JP-01,,yes,OKD
small_airport,Catalina,33.40,-118.42,NA,US,US-CA,Avalon,yes,AVX
small_airport,Pristina Field,42.57,21.04,EU,XK,XK-01,Pristina,yes,PRN
heliport,Downtown Heliport,40.70,-74.01,NA,US,US-NY,New York,yes,JRB
large_airport,Edwards Air Base,34.91,-117.88,NA,US,US-CA,Edwards,no,EDW
medium_airport,Unnamed Strip,10.0,10.0,AF,NG,NG-AB,Somewhere,yes,
small_airport,McMurdo Ice,-77.85,166.47,AN,AQ,AQ-U-A,McMurdo,yes,MCM
"""
COUNTRIES_CSV = """\
code,name
US,United States
JP,Japan
"""
REGIONS_CSV = """\
code,name
US-CA,California
JP-12,Chiba Prefecture
"""
COMMERCIAL_AIRPORTS = {"SAN", "NRT", "OKD", "AVX", "PRN"}
FILES = {"airports.csv": AIRPORTS_CSV, "countries.csv": COUNTRIES_CSV, "regions.csv": REGIONS_CSV}


def write_reference_files(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for filename, text in FILES.items():
        (directory / filename).write_text(text, encoding="utf-8")
