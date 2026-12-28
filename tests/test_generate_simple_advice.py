from __future__ import annotations

import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.berlin_day import PROFILE_TYPE, day_profile, hour_slots
from scripts.generate_simple_advice import build_summary, write_outputs


DAY = date(2026, 7, 24)


def store_profile(
    data: Path, station: str, *, fuel="diesel", day=DAY, low=1.75, high=1.90, **patch
):
    station = f"00000000-0000-0000-0000-{ord(station[-1]):012x}"
    slots = hour_slots(day)
    profile = day_profile(
        [(slots[0][0], high), (slots[-2][0], low), (slots[-1][0], high)], day
    )
    profile.update(station_id=station, fuel=fuel)
    profile.update(patch)
    directory = data.joinpath(*station.split("-"))
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{fuel}.json").write_text(json.dumps(profile))


class SimpleAdviceTests(unittest.TestCase):
    def test_one_complete_cohort_excludes_old_and_incorrect_profiles(self):
        with TemporaryDirectory() as tmpdir:
            data = Path(tmpdir)
            store_profile(data, "a-b-c-d-e")
            store_profile(data, "a-b-c-d-f", low=1.85)
            store_profile(data, "a-b-c-d-g", day=date(2026, 7, 23))
            store_profile(data, "a-b-c-d-h", profile_type=None, cycle_hourly=[])
            store_profile(data, "a-b-c-d-i", hourly=[])
            store_profile(data, "a-b-c-d-j", station_id="wrong")
            store_profile(data, "a-b-c-d-k", besthours=[11])
            store_profile(data, "a-b-c-d-l", daily_average=None)
            store_profile(data, "a-b-c-d-m", minabs=None)
            store_profile(data, "a-b-c-d-e", fuel="e10", low=1.90)
            store_profile(data, "a-b-c-d-e", fuel="e5")
            summary = build_summary(data, DAY)
            self.assertEqual(summary["profile_type"], PROFILE_TYPE)
            self.assertEqual(summary["status"], "available")
            self.assertEqual(summary["analysis_date"], "2026-07-24")
            diesel = summary["fuels"]["diesel"]
            self.assertEqual(diesel["station_count"], 2)
            self.assertEqual(diesel["besthours"], [22])
            self.assertEqual(diesel["hourly"][22], {"hour": 22, "average_price": 1.80})
            self.assertEqual(summary["fuels"]["e10"]["besthours"], list(range(24)))
            self.assertEqual(summary["fuels"]["e5"]["station_count"], 1)

    def test_dated_and_latest_summaries_do_not_rewrite_old_history(self):
        with TemporaryDirectory() as tmpdir:
            data = Path(tmpdir)
            spring = date(2026, 3, 29)
            for fuel in ("diesel", "e10", "e5"):
                store_profile(data, "a-b-c-d-e", day=spring, fuel=fuel)
            summary = build_summary(data, spring)
            self.assertEqual(len(summary["fuels"]["diesel"]["hourly"]), 23)
            (data / "history.csv").write_text("unchanged")
            write_outputs(summary, data)
            self.assertEqual(
                (data / "latest.json").read_text(),
                (data / "2026-03-29.json").read_text(),
            )
            self.assertEqual((data / "history.csv").read_text(), "unchanged")
            write_outputs(build_summary(data, DAY), data)
            self.assertEqual(
                json.loads((data / "latest.json").read_text())["status"], "unavailable"
            )
            self.assertFalse((data / "2026-07-24.json").exists())


if __name__ == "__main__":
    unittest.main()
