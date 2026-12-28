import unittest
from copy import deepcopy
from datetime import date, datetime
from zoneinfo import ZoneInfo

from scripts.berlin_day import day_profile
from scripts.station_profile import valid_profile_prices

BERLIN = ZoneInfo("Europe/Berlin")


def event(day, hour, minute, price, *, fold=0):
    instant = datetime(2026, *day, hour, minute, tzinfo=BERLIN, fold=fold)
    return int(instant.timestamp()) * 1_000_000_000, float(price) if price is not None else float("nan")


class BerlinDayTests(unittest.TestCase):
    def test_elapsed_prices_and_short_lived_minimum(self):
        profile = day_profile(
            [
                event((12, 30), 23, 0, "2.0"),
                event((12, 31), 10, 0, "1.5"),
                event((12, 31), 10, 1, "2.0"),
                event((12, 31), 11, 0, "1.8"),
                event((12, 31), 12, 0, "2.0"),
            ],
            date(2026, 12, 31),
        )
        self.assertEqual(profile["besthours"], [11])
        self.assertEqual(profile["hourly"][10]["average_price"], 1.991666667)
        self.assertEqual(profile["hourly"][11]["average_price"], 1.8)

    def test_all_day_tie_and_exact_midnight(self):
        profile = day_profile(
            [event((12, 31), 0, 0, "1.6")],
            date(2026, 12, 31),
        )
        self.assertEqual(profile["besthours"], list(range(24)))
        self.assertEqual(profile["daily_average"], 1.6)

    def test_missing_carry_or_removal_excludes_profile(self):
        self.assertIsNone(day_profile([event((12, 31), 0, 1, "1.6")], date(2026, 12, 31)))
        self.assertIsNone(day_profile([
            event((12, 30), 23, 0, "1.6"),
            event((12, 31), 12, 0, None),
            event((12, 31), 13, 0, "1.7"),
        ], date(2026, 12, 31)))

    def test_spring_missing_hour(self):
        profile = day_profile([event((3, 28), 23, 0, "1.6")], date(2026, 3, 29))
        self.assertEqual(len(profile["hourly"]), 23)
        self.assertNotIn(2, profile["besthours"])

    def test_autumn_repeated_hour_weighted_by_elapsed_time(self):
        profile = day_profile([
            event((10, 24), 23, 0, "2.0"),
            event((10, 25), 2, 0, "1.0", fold=0),
            event((10, 25), 2, 0, "1.5", fold=1),
            event((10, 25), 3, 0, "2.0"),
        ], date(2026, 10, 25))
        self.assertEqual(profile["hourly"][2]["average_price"], 1.25)
        self.assertEqual(profile["besthours"], [2])
        self.assertEqual(profile["daily_average"], 1.94)

    def test_invalid_prices_exclude_profile(self):
        for price in ("NaN", "0"):
            with self.subTest(price=price):
                self.assertIsNone(day_profile(
                    [event((12, 30), 23, 0, price)], date(2026, 12, 31)
                ))

    def test_partial_profile_is_rejected_by_readers(self):
        day = date(2026, 12, 31)
        profile = day_profile([event((12, 30), 23, 0, 1.6)], day)
        self.assertIsNotNone(valid_profile_prices(profile, day))
        for field in ("daily_average", "minabs", "maxabs"):
            broken = deepcopy(profile)
            del broken[field]
            self.assertIsNone(valid_profile_prices(broken, day))
        broken = deepcopy(profile)
        del broken["hourly"][0]["price"]
        self.assertIsNone(valid_profile_prices(broken, day))


if __name__ == "__main__":
    unittest.main()
