"""One complete local day's prices, weighted by time in force at each station."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import Iterable
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
PROFILE_TYPE = "berlin_day_hourly_v1"
HOUR_NS = 3_600_000_000_000


def yesterday() -> date:
    return datetime.now(BERLIN).date() - timedelta(days=1)


@lru_cache(maxsize=32)
def hour_slots(day: date) -> tuple[tuple[int, int], ...]:
    """Return real hour boundaries as (UTC epoch nanoseconds, Berlin clock hour)."""
    start = datetime.combine(day, time.min, tzinfo=BERLIN)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=BERLIN)
    return tuple(
        (instant * 1_000_000_000, datetime.fromtimestamp(instant, BERLIN).hour)
        for instant in range(int(start.timestamp()), int(end.timestamp()), 3600)
    )


def cheapest(prices: dict[int, float]) -> list[int]:
    if not prices:
        return []
    minimum = min(prices.values())
    return sorted(hour for hour, price in prices.items() if price == minimum)


def day_profile(events: Iterable[tuple[int, float]], day: date) -> dict | None:
    """Integrate change intervals, ending at the next local midnight (exclusive).

    Inputs are UTC epoch nanoseconds and EUR/l. The latest row at an instant
    wins. An unavailable price invalidates the interval until a valid update.
    A missing opening price must never be backfilled from a later event.
    """
    slots = hour_slots(day)
    changes = iter(sorted(dict(events).items()))
    upcoming = next(changes, None)
    active = None
    totals: dict[int, int] = defaultdict(int)
    durations: dict[int, int] = defaultdict(int)
    observed = set()
    for start, hour in slots:
        end = start + HOUR_NS
        cursor = start
        while cursor < end:
            while upcoming is not None and upcoming[0] <= cursor:
                active = upcoming[1]
                upcoming = next(changes, None)
            if active is None or not 0.50 <= active <= 5.00:
                return None
            # Pump prices are reported to 0.001 EUR. Integer products retain
            # exact ties even for different sequences of intrahour changes.
            milli = round(active * 1000)
            stop = min(end, upcoming[0]) if upcoming is not None else end
            totals[hour] += milli * (stop - cursor)
            durations[hour] += stop - cursor
            observed.add(milli)
            cursor = stop

    mean = sum(totals.values()) / (1000 * sum(durations.values()))
    prices = {
        hour: round(totals[hour] / (1000 * durations[hour]), 9) for hour in totals
    }
    hourly = [
        {"hour": hour, "average_price": price, "price": round(price - mean, 9)}
        for hour, price in prices.items()
    ]
    deltas = [row["price"] for row in hourly]
    return {
        "profile_type": PROFILE_TYPE,
        "analysis_start": day.isoformat(),
        "analysis_end": day.isoformat(),
        "analysis_days": 1,
        "hourly": hourly,
        "besthours": cheapest(prices),
        "daily_average": round(mean, 9),
        "min": min(deltas),
        "max": max(deltas),
        "span": round(max(prices.values()) - min(prices.values()), 9),
        "minabs": min(observed) / 1000,
        "maxabs": max(observed) / 1000,
    }


def profile_prices(payload: object, day: date) -> dict[int, float] | None:
    """Validate profiles shared by the aggregate and the station page builder."""
    if (
        not isinstance(payload, dict)
        or payload.get("profile_type") != PROFILE_TYPE
        or payload.get("analysis_start") != day.isoformat()
        or payload.get("analysis_end") != day.isoformat()
        or payload.get("analysis_days") != 1
        or not isinstance(payload.get("hourly"), list)
    ):
        return None
    prices = {}
    for row in payload["hourly"]:
        if not isinstance(row, dict):
            return None
        hour = row.get("hour")
        price = row.get("average_price")
        if (
            type(hour) is not int
            or hour in prices
            or not isinstance(price, (float, int))
            or isinstance(price, bool)
            or not math.isfinite(price)
            or not 0.50 <= price <= 5.00
        ):
            return None
        prices[hour] = price
    if list(prices) != sorted({hour for _, hour in hour_slots(day)}):
        return None
    if payload.get("besthours") != cheapest(prices):
        return None
    return prices
