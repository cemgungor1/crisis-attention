"""Geographic proximity between a crisis country and a Western reference point.

Single responsibility: great-circle distance (km) from a crisis country's
centroid to a reference Western-Europe centroid, used as the ``log_proximity``
regression moderator (CLAUDE.md §6 ``geo.py``). Centroids are a small static
lookup to keep the module dependency-light and deterministic.
"""

from __future__ import annotations

from geopy.distance import great_circle

# Approximate country centroids (lat, lon) for the crisis countries in the seed
# table. ISO-3166 alpha-2 keys to match data/manual/crises.csv.
COUNTRY_CENTROIDS: dict[str, tuple[float, float]] = {
    "TR": (39.0, 35.0),    # Turkey
    "MA": (31.8, -7.1),    # Morocco
    "LY": (27.0, 17.0),    # Libya
    "AF": (33.9, 67.7),    # Afghanistan
    "ID": (-2.5, 118.0),   # Indonesia
    "HT": (19.0, -72.4),   # Haiti
    "MZ": (-18.7, 35.5),   # Mozambique
    "PK": (30.4, 69.3),    # Pakistan
    "UA": (48.4, 31.2),    # Ukraine
    "PS": (31.5, 34.5),    # Palestine (Gaza)
    "SD": (15.5, 30.2),    # Sudan
    "ET": (9.1, 40.5),     # Ethiopia
    "MM": (21.9, 96.0),    # Myanmar
    "AZ": (40.1, 47.6),    # Azerbaijan
}

# Centroid of Western Europe (mean of UK, Germany, France, Netherlands centroids),
# used as the reference "where Western attention is centred" point.
WESTERN_EUROPE_CENTROID: tuple[float, float] = (50.75, 4.1)


def great_circle_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance in km between two (lat, lon) points."""
    return float(great_circle(a, b).km)


def proximity(crisis_iso2: str, outlet_point: tuple[float, float] | None = None) -> float:
    """Great-circle km from a crisis country's centroid to a reference point.

    Defaults the reference to the Western-Europe centroid (CLAUDE.md uses
    distance to a Western centroid as the proximity moderator). Raises KeyError
    for an unknown crisis ISO-2 so missing centroids surface loudly.
    """
    point = WESTERN_EUROPE_CENTROID if outlet_point is None else outlet_point
    crisis_point = COUNTRY_CENTROIDS[crisis_iso2.strip().upper()]
    return great_circle_km(crisis_point, point)
