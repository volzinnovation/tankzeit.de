"""Strict validation of published Berlin-day station profiles."""

import math
from datetime import date

try:
    from .berlin_day import profile_prices
except ImportError:
    from berlin_day import profile_prices


def valid_profile_prices(payload: object, day: date) -> dict[int, float] | None:
    prices = profile_prices(payload, day)
    if prices is None:
        return None

    def number(value: object) -> bool:
        return type(value) in (float, int) and math.isfinite(value)

    if type(payload.get("analysis_days")) is not int:
        return None
    if not all(number(payload.get(key)) for key in ("daily_average", "minabs", "maxabs")):
        return None
    if not 0.50 <= payload["minabs"] <= payload["daily_average"] <= payload["maxabs"] <= 5.00:
        return None
    if not all(type(hour) is int for hour in payload["besthours"]):
        return None
    for row in payload["hourly"]:
        price, deviation = row["average_price"], row.get("price")
        if (
            not payload["minabs"] <= price <= payload["maxabs"]
            or not number(deviation)
            or abs(deviation - (price - payload["daily_average"])) > 0.000000002
        ):
            return None
    return prices
