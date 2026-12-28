"""Build the shared KHPV station index. No prices or user locations are involved.

BALM, selection of managed motorway rest areas, September 2023, dl-de/by-2-0.
See README for attribution and limits of coverage. Proximity alone never grants
the motorway surcharge. Ambiguous station IDs are absent from both sets.
"""
from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from pathlib import Path
from uuid import UUID

AREAS = Path(__file__).with_name("balm-rest-areas.csv")
MOTORWAY = re.compile(r"\b(?:bat|bab|bundesautobahn|autobahntankstelle)\b|\ba\s*\d{1,3}\b", re.I)
CAUTION = re.compile(
    r"autobahn|rasthof|rastst[aä]tte|rastanlage|rastplatz|autohof|tank\s*(?:&|und)\s*rast"
    r"|distelrasen|\b(?:bab|bat)\s*\d|\btr[- ]|schnellweg|\b[anow]seite\b", re.I
)
ROAD = re.compile(r"\b(?:(?:bab|bundesautobahn)\s*a?|a)\s*(\d{1,3})\b", re.I)


def rest_areas():
    with AREAS.open(encoding="utf-8") as file:
        rows = [(float(r["lat"]), float(r["lon"]), r["name"], r["road"].replace(" ", ""))
                for r in csv.DictReader(file)]
    if len(rows) != 428:
        raise ValueError("Incomplete BALM reference. Review before changing coverage.")
    return rows


def classify(station, areas):
    lat, lon = station.get("latitude"), station.get("longitude")
    if not isinstance(lat, (float, int)) or not isinstance(lon, (float, int)):
        return None
    if not (47.2 <= lat <= 55.1 and 5.85 <= lon <= 15.1):
        return None
    street = str(station.get("street") or "").strip()
    if not street:
        return None
    address = f"{station.get('name') or ''} {street} {station.get('house_number') or ''}"
    dx = 111_320 * math.cos(math.radians(lat))
    nearby = [(math.hypot((lat - y) * 111_320, (lon - x) * dx), name, road)
              for y, x, name, road in areas if abs(y - lat) < 0.01 and abs(x - lon) < 0.018]
    distance, name, road = min(nearby, default=(math.inf, "", ""))
    if MOTORWAY.search(address):
        route = ROAD.search(address)
        if (distance <= 400 and "autohof" not in (name + " " + address).casefold()
                and (not route or road == "A" + route[1])):
            return "motorway"
        return None
    if distance <= 1000 or CAUTION.search(address):
        return None
    return "standard"


def build_index(stations):
    areas = rest_areas()
    counts = Counter(str(row.get("uuid")).lower() for row in stations)
    result = {"version": 1, "standard": [], "motorway": []}
    for row in stations:
        key = str(row.get("uuid")).lower()
        try:
            if str(UUID(key)) != key or counts[key] != 1:
                continue
        except ValueError:
            continue
        kind = classify(row, areas)
        if kind:
            result[kind].append(key)
    for category in ("standard", "motorway"):
        result[category].sort()
    return result


def write_index(path: Path):
    result = build_index(json.loads(path.read_text(encoding="utf-8")))
    path.with_name("price-cap-stations.json").write_text(
        json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    write_index(Path(__file__).resolve().parents[1] / "data" / "stations.json")
