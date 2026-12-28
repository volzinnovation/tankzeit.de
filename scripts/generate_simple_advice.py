#!/usr/bin/env python3
"""Aggregate yesterday's complete station profiles using only the Python standard library."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

try:
    from .berlin_day import BERLIN, PROFILE_TYPE, cheapest, yesterday
    from .station_profile import valid_profile_prices
except ImportError:  # Running the script directly in the web-advice workflow.
    from berlin_day import BERLIN, PROFILE_TYPE, cheapest, yesterday
    from station_profile import valid_profile_prices

ROOT = Path(__file__).resolve().parents[1]
FUELS = ("diesel", "e10", "e5")


def build_summary(data2_dir: Path, day: date) -> dict:
    # Each station contributes exactly one value to every hour for a fuel.
    # Accumulate integer billionths of a euro to avoid order-dependent ties.
    totals: dict[str, dict[int, int]] = {fuel: {} for fuel in FUELS}
    counts = dict.fromkeys(FUELS, 0)
    for path in data2_dir.glob("*/*/*/*/*/*.json"):
        fuel = path.stem
        if fuel not in totals:
            continue
        station_id = "-".join(path.relative_to(data2_dir).parts[:-1]).lower()
        try:
            if str(UUID(station_id)) != station_id:
                continue
        except ValueError:
            continue
        try:
            profile = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        prices = valid_profile_prices(profile, day)
        if (
            prices is None
            or profile.get("station_id") != station_id
            or profile.get("fuel") != fuel
        ):
            continue
        counts[fuel] += 1
        for hour, price in prices.items():
            totals[fuel][hour] = totals[fuel].get(hour, 0) + round(
                price * 1_000_000_000
            )

    fuels = {}
    for fuel in FUELS:
        prices = {
            hour: round(total / (counts[fuel] * 1_000_000_000), 9)
            for hour, total in totals[fuel].items()
        }
        fuels[fuel] = {
            "station_count": counts[fuel],
            "hourly": [
                {"hour": hour, "average_price": price} for hour, price in prices.items()
            ],
            "besthours": cheapest(prices),
        }
    return {
        "profile_type": PROFILE_TYPE,
        "analysis_date": day.isoformat(),
        "generated_at": datetime.now(BERLIN).isoformat(timespec="seconds"),
        "status": "available" if all(counts.values()) else "unavailable",
        "fuels": fuels,
    }


def verify_coverage(data2_dir: Path, day: date, summary: dict) -> None:
    """Check the files read from disk against the daily generator before publishing."""
    snapshot = data2_dir / day.strftime("%Y/%m/%d") / "management_boxplots.json"
    report = json.loads(snapshot.read_text(encoding="utf-8"))
    counts = {fuel: summary["fuels"][fuel]["station_count"] for fuel in FUELS}
    try:
        generated_at = datetime.fromisoformat(report["generated_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Invalid coverage timestamp for {day}.") from exc
    if (
        report.get("profile_type") != PROFILE_TYPE
        or report.get("snapshot_date") != day.isoformat()
        or report.get("analysis_start") != day.isoformat()
        or report.get("analysis_end") != day.isoformat()
        or generated_at.utcoffset() is None
        or not all(counts.values())
        or counts != report.get("station_counts")
    ):
        raise RuntimeError(f"Incomplete station profiles for {day}. Refusing to replace the national summary.")
    # A follow-up run for the same station data should not create a second commit.
    summary["generated_at"] = report["generated_at"]


def write_outputs(summary: dict, output_dir: Path, *, latest: bool = True) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    serialized = (
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    )
    if latest:
        (output_dir / "latest.json").write_text(serialized, encoding="utf-8")
    if summary["status"] == "available":
        (output_dir / f"{summary['analysis_date']}.json").write_text(
            serialized, encoding="utf-8"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument(
        "--verify-coverage", action="store_true",
        help="Require all fuels and the exact station counts from the daily generator.",
    )
    args = parser.parse_args()
    prior_day = yesterday()
    target = args.date or prior_day
    summary = build_summary(args.repo_root / "data2", target)
    if args.verify_coverage:
        verify_coverage(args.repo_root / "data2", target, summary)
    write_outputs(
        summary, args.repo_root / "data" / "simple", latest=target == prior_day
    )
    print(f"Web hourly averages for {target}: {summary['status']}")


if __name__ == "__main__":
    main()
