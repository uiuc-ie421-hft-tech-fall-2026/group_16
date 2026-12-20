"""Sites, great-circle distances and the physical floor on one-way delay."""

import math

LIGHT_KM_S = 299_792.458
FIBER_INDEX = 1.47          # same value as tools/speed_bump/lead_lag_rigor.py
EARTH_KM = 6371.0

# Reported or assumed locations. None of these is an official statement by a venue.
SITES = {
    "Tokyo": (35.68, 139.77),        # Binance spot, as reported by third parties (AWS ap-northeast-1)
    "London": (51.51, -0.13),        # Polymarket CLOB, as reported (AWS eu-west-2)
    "N. Virginia": (39.04, -77.49),  # AWS us-east-1
    "Chicago": (41.88, -87.63),
    "Champaign": (40.11, -88.24),    # this project's own recorder
}


def parse_site(value):
    """A name from SITES, a 'lat,lon' string or a (lat, lon) pair; None stays None."""
    if value is None:
        return None
    if isinstance(value, str):
        if value in SITES:
            return SITES[value]
        try:
            lat, lon = (float(part) for part in value.split(","))
        except ValueError:
            raise ValueError(f"unknown site {value!r}: use one of {sorted(SITES)} or 'lat,lon'") from None
    else:
        lat, lon = map(float, value)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"invalid latitude or longitude: {value!r}")
    return lat, lon


def great_circle_km(a, b):
    (lat1, lon1), (lat2, lon2) = ((math.radians(x), math.radians(y)) for x, y in (a, b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(min(1.0, h)))


def one_way_ms(km, index=1.0):
    """Time for a signal to cover km at the speed of light divided by a refractive index (1.0 = vacuum)."""
    return km / (LIGHT_KM_S / index) * 1000
