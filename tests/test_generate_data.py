import unittest
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from scripts.berlin_day import PROFILE_TYPE, day_profile, hour_slots
from scripts.generate_data import (
    DateRange,
    _brand_distribution_summary,
    _daily_noon_reset_metrics,
    _fetch_brent_crude_snapshot,
    _fuel_events,
    _hourly_variation,
    _load_prices,
    _noon_to_noon_markdown_profile,
    _raw_noon_snapshot,
    generate,
)


class LoadPricesTests(unittest.TestCase):
    @patch("scripts.generate_data._read_csv_from_url")
    def test_load_prices_normalizes_mixed_dst_offsets_to_utc(self, mock_read_csv) -> None:
        mock_read_csv.return_value = pd.DataFrame(
            {
                "date": [
                    "2026-03-29T01:30:00+01:00",
                    "2026-03-29T03:30:00+02:00",
                ],
                "station_uuid": ["station-1", "station-1"],
            }
        )

        data = _load_prices(DateRange(date(2026, 3, 29), date(2026, 3, 29)))

        self.assertEqual(str(data["date"].dt.tz), "UTC")
        self.assertTrue(data["date"].is_monotonic_increasing)
        self.assertEqual(
            data["date"].dt.strftime("%Y-%m-%dT%H:%M:%S%z").tolist(),
            [
                "2026-03-29T00:30:00+0000",
                "2026-03-29T01:30:00+0000",
            ],
        )

    @patch("scripts.generate_data._read_csv_from_url")
    def test_load_prices_treats_naive_source_timestamps_as_berlin_local_time(self, mock_read_csv) -> None:
        mock_read_csv.return_value = pd.DataFrame(
            {
                "date": [
                    "2026-04-06 12:00:00",
                    "2026-04-06 13:00:00",
                ],
                "station_uuid": ["station-1", "station-1"],
            }
        )

        data = _load_prices(DateRange(date(2026, 4, 6), date(2026, 4, 6)))

        self.assertEqual(str(data["date"].dt.tz), "UTC")
        self.assertEqual(
            data["date"].dt.strftime("%Y-%m-%dT%H:%M:%S%z").tolist(),
            [
                "2026-04-06T10:00:00+0000",
                "2026-04-06T11:00:00+0000",
            ],
        )

    @patch("scripts.generate_data._read_csv_from_url")
    def test_load_prices_accepts_short_utc_offset_suffixes(self, mock_read_csv) -> None:
        mock_read_csv.return_value = pd.DataFrame(
            {
                "date": [
                    "2026-04-06T12:00:00+02",
                    "2026-04-06T13:00:00+02",
                ],
                "station_uuid": ["station-1", "station-1"],
            }
        )

        data = _load_prices(DateRange(date(2026, 4, 6), date(2026, 4, 6)))

        self.assertEqual(str(data["date"].dt.tz), "UTC")
        self.assertEqual(
            data["date"].dt.strftime("%Y-%m-%dT%H:%M:%S%z").tolist(),
            [
                "2026-04-06T10:00:00+0000",
                "2026-04-06T11:00:00+0000",
            ],
        )


class BrentSnapshotTests(unittest.TestCase):
    @patch("scripts.generate_data._read_text_from_url")
    def test_fetch_brent_snapshot_converts_to_eur_using_matching_ecb_day(
        self,
        mock_read_text,
    ) -> None:
        mock_read_text.side_effect = [
            "DATE,DCOILBRENTEU\n2026-03-27,121.47\n2026-03-30,121.88\n",
            """
            <?xml version="1.0" encoding="UTF-8"?>
            <gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
              xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
              <Cube>
                <Cube time="2026-04-02"><Cube currency="USD" rate="1.1525"/></Cube>
                <Cube time="2026-03-30"><Cube currency="USD" rate="1.1484"/></Cube>
              </Cube>
            </gesmes:Envelope>
            """,
        ]

        snapshot = _fetch_brent_crude_snapshot()

        self.assertAlmostEqual(snapshot["barrel_liters"], 158.987295, places=6)
        self.assertEqual(snapshot["brent_as_of"], "2026-03-30")
        self.assertEqual(snapshot["usd_per_eur_as_of"], "2026-03-30")
        self.assertEqual(snapshot["brent_usd_per_barrel"], 121.88)
        self.assertEqual(snapshot["usd_per_eur"], 1.1484)
        self.assertAlmostEqual(snapshot["brent_eur_per_barrel"], 106.1303, places=4)
        self.assertAlmostEqual(snapshot["brent_eur_per_crude_liter"], 0.667539, places=6)


class DailyNoonResetMetricTests(unittest.TestCase):
    def build_series(self) -> pd.Series:
        return pd.Series(
            [1.70, 1.68, 1.75, 1.72, 1.70, 1.69, 1.67, 1.74, 1.70, 1.68],
            index=pd.DatetimeIndex(
                [
                    "2026-03-31 23:40",
                    "2026-04-01 08:00",
                    "2026-04-01 12:00",
                    "2026-04-01 15:30",
                    "2026-04-01 18:00",
                    "2026-04-01 22:15",
                    "2026-04-02 10:00",
                    "2026-04-02 12:00",
                    "2026-04-02 16:00",
                    "2026-04-02 20:00",
                ],
                tz="Europe/Berlin",
            ),
        )

    def test_daily_metrics_use_completed_noon_cycle_and_first_day_midnight_reference(self) -> None:
        series = self.build_series()

        daily, summary = _daily_noon_reset_metrics(
            series,
            [date(2026, 4, 1), date(2026, 4, 2)],
        )

        self.assertEqual(len(daily), 1)

        self.assertEqual(daily[0]["date"], "2026-04-01")
        self.assertEqual(daily[0]["window_kind"], "full")
        self.assertEqual(daily[0]["noon_price"], 1.75)
        self.assertEqual(daily[0]["prior_reference_label"], "00:00")
        self.assertEqual(daily[0]["prior_reference_price"], 1.7)
        self.assertEqual(daily[0]["window_end_timestamp"], "2026-04-02T11:59+02:00")
        self.assertEqual(daily[0]["max_price_delta_vs_prior"], 0.05)
        self.assertEqual(daily[0]["post_noon_decreases"], 4)
        self.assertEqual(daily[0]["min_time_text"], "10:00")
        self.assertEqual(daily[0]["min_duration_minutes"], 120)
        self.assertEqual(daily[0]["min_duration_text"], "2h")

        self.assertEqual(summary["days"], 1)
        self.assertEqual(summary["analysis_start"], "2026-04-01")
        self.assertEqual(summary["analysis_end"], "2026-04-01")
        self.assertEqual(summary["full_cycles"], 1)
        self.assertEqual(summary["partial_cycles"], 0)
        self.assertEqual(summary["noon_price_avg"], 1.75)
        self.assertEqual(summary["prior_reference_price_avg"], 1.7)
        self.assertEqual(summary["max_price_delta_vs_prior_avg"], 0.05)
        self.assertEqual(summary["post_noon_decreases_avg"], 4.0)
        self.assertEqual(summary["min_time_text"], "10:00")
        self.assertEqual(summary["min_duration_text"], "2h")

    def test_daily_metrics_fall_back_to_partial_cycle_before_first_completed_noon_window(self) -> None:
        daily, summary = _daily_noon_reset_metrics(
            self.build_series(),
            [date(2026, 4, 1)],
        )

        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0]["window_kind"], "partial")
        self.assertEqual(daily[0]["prior_reference_label"], "00:00")
        self.assertEqual(daily[0]["post_noon_decreases"], 3)
        self.assertEqual(daily[0]["min_price"], 1.69)
        self.assertEqual(daily[0]["min_time_text"], "22:15")
        self.assertEqual(daily[0]["min_duration_minutes"], 105)
        self.assertEqual(summary["partial_cycles"], 1)
        self.assertEqual(summary["full_cycles"], 0)

    def test_daily_metrics_exclude_next_noon_from_previous_cycle(self) -> None:
        series = pd.Series(
            [1.70, 1.75, 1.67, 1.60, 1.62],
            index=pd.DatetimeIndex(
                [
                    "2026-03-31 23:40",
                    "2026-04-01 12:00",
                    "2026-04-02 10:00",
                    "2026-04-02 12:00",
                    "2026-04-02 13:00",
                ],
                tz="Europe/Berlin",
            ),
        )

        daily, _ = _daily_noon_reset_metrics(
            series,
            [date(2026, 4, 1), date(2026, 4, 2)],
        )

        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0]["window_end_timestamp"], "2026-04-02T11:59+02:00")
        self.assertEqual(daily[0]["min_price"], 1.67)
        self.assertEqual(daily[0]["min_time_text"], "10:00")

    def test_daily_metrics_track_actual_post_noon_maximum_and_increases(self) -> None:
        series = pd.Series(
            [1.70, 1.75, 1.78, 1.74, 1.69],
            index=pd.DatetimeIndex(
                [
                    "2026-03-31 12:00",
                    "2026-04-01 12:00",
                    "2026-04-01 13:15",
                    "2026-04-01 18:00",
                    "2026-04-02 09:30",
                ],
                tz="Europe/Berlin",
            ),
        )

        daily, summary = _daily_noon_reset_metrics(
            series,
            [date(2026, 4, 1), date(2026, 4, 2)],
        )

        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0]["noon_price"], 1.75)
        self.assertEqual(daily[0]["max_price"], 1.78)
        self.assertEqual(daily[0]["max_price_delta_vs_prior"], 0.08)
        self.assertEqual(daily[0]["post_noon_decreases"], 2)
        self.assertEqual(daily[0]["post_noon_increases"], 1)
        self.assertEqual(daily[0]["daily_range"], 0.09)
        self.assertEqual(summary["max_price_avg"], 1.78)
        self.assertEqual(summary["post_noon_increases_avg"], 1.0)

    def test_daily_metrics_use_selected_noon_reference_with_short_delay(self) -> None:
        series = pd.Series(
            [1.70, 1.70, 1.88, 1.84, 1.78],
            index=pd.DatetimeIndex(
                [
                    "2026-03-31 12:00",
                    "2026-04-01 12:00",
                    "2026-04-01 12:08",
                    "2026-04-01 13:00",
                    "2026-04-02 10:00",
                ],
                tz="Europe/Berlin",
            ),
        )

        daily, summary = _daily_noon_reset_metrics(
            series,
            [date(2026, 4, 1), date(2026, 4, 2)],
        )

        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0]["window_start_timestamp"], "2026-04-01T12:08+02:00")
        self.assertEqual(daily[0]["noon_price"], 1.88)
        self.assertEqual(daily[0]["noon_reference_method"], "increase")
        self.assertEqual(daily[0]["post_noon_decreases"], 2)
        self.assertEqual(daily[0]["post_noon_increases"], 0)
        self.assertEqual(summary["noon_price_avg"], 1.88)

    def test_cycle_profile_tracks_markdown_from_previous_noon_across_24_hours(self) -> None:
        cycle_hourly, cycle_summary = _noon_to_noon_markdown_profile(
            self.build_series(),
            [date(2026, 4, 1), date(2026, 4, 2)],
        )

        self.assertEqual(cycle_summary["days"], 1)
        self.assertEqual(cycle_summary["cycle_start"], "2026-04-01")
        self.assertEqual(cycle_summary["cycle_end"], "2026-04-02")
        self.assertFalse(cycle_summary["partial"])
        self.assertEqual(len(cycle_hourly), 25)

        first = cycle_hourly[0]
        late_afternoon = cycle_hourly[4]
        late_evening = cycle_hourly[11]
        next_morning = cycle_hourly[22]
        next_noon = cycle_hourly[24]

        self.assertEqual(first["label"], "12")
        self.assertEqual(first["markdown_median"], 0.0)
        self.assertEqual(late_afternoon["label"], "16")
        self.assertEqual(late_afternoon["markdown_median"], 0.03)
        self.assertEqual(late_evening["label"], "23")
        self.assertEqual(late_evening["markdown_median"], 0.06)
        self.assertEqual(next_morning["label"], "10")
        self.assertEqual(next_morning["markdown_median"], 0.08)
        self.assertEqual(next_noon["label"], "12")
        self.assertEqual(next_noon["markdown_median"], 0.01)

    def test_cycle_profile_uses_selected_noon_reference_with_short_delay(self) -> None:
        series = pd.Series(
            [1.80, 1.88, 1.84, 1.78],
            index=pd.DatetimeIndex(
                [
                    "2026-04-01 12:00",
                    "2026-04-01 12:08",
                    "2026-04-01 13:00",
                    "2026-04-02 12:00",
                ],
                tz="Europe/Berlin",
            ),
        )

        cycle_hourly, cycle_summary = _noon_to_noon_markdown_profile(
            series,
            [date(2026, 4, 1), date(2026, 4, 2)],
        )

        self.assertEqual(cycle_summary["days"], 1)
        self.assertEqual(cycle_hourly[0]["delta_median"], 0.0)
        self.assertEqual(cycle_hourly[0]["markdown_median"], 0.0)
        self.assertEqual(cycle_hourly[1]["delta_median"], -0.04)
        self.assertEqual(cycle_hourly[24]["delta_median"], -0.1)

    def test_cycle_profile_exposes_partial_interim_window_until_midnight(self) -> None:
        cycle_hourly, cycle_summary = _noon_to_noon_markdown_profile(
            self.build_series(),
            [date(2026, 4, 1)],
        )

        self.assertEqual(cycle_summary["days"], 1)
        self.assertTrue(cycle_summary["partial"])
        self.assertEqual(cycle_summary["cycle_start"], "2026-04-01")
        self.assertEqual(cycle_summary["cycle_end"], "2026-04-02")
        self.assertEqual(cycle_summary["last_label"], "00")
        self.assertEqual(len(cycle_hourly), 13)
        self.assertEqual(cycle_hourly[0]["label"], "12")
        self.assertEqual(cycle_hourly[-1]["label"], "00")
        self.assertEqual(cycle_hourly[-1]["markdown_median"], 0.06)

    def test_hourly_variation_switches_reference_at_noon(self) -> None:
        series = pd.Series(
            [2.00, 1.95, 2.10, 2.05],
            index=pd.DatetimeIndex(
                [
                    "2026-04-01 12:00",
                    "2026-04-02 00:00",
                    "2026-04-02 12:00",
                    "2026-04-02 13:00",
                ],
                tz="Europe/Berlin",
            ),
        )

        hourly, best_hourly, _, _, used_days, _ = _hourly_variation(
            series,
            window_start=pd.Timestamp("2026-04-02 00:00").to_pydatetime(),
            window_end=pd.Timestamp("2026-04-02 23:59").to_pydatetime(),
            analysis_days=[date(2026, 4, 2)],
            noon_reference_prices={
                date(2026, 4, 1): 2.00,
                date(2026, 4, 2): 2.10,
            },
        )

        self.assertEqual(used_days, 1)
        self.assertEqual(hourly.loc[hourly["hour"] == 0, "price"].item(), -0.05)
        self.assertEqual(hourly.loc[hourly["hour"] == 11, "price"].item(), -0.05)
        self.assertEqual(hourly.loc[hourly["hour"] == 12, "price"].item(), 0.0)
        self.assertEqual(hourly.loc[hourly["hour"] == 13, "price"].item(), -0.05)
        self.assertEqual(best_hourly.loc[best_hourly["hour"] == 0, "price"].item(), 1.95)
        self.assertEqual(best_hourly.loc[best_hourly["hour"] == 12, "price"].item(), 2.1)

    def test_hourly_variation_averages_minutely_filled_hour(self) -> None:
        series = pd.Series(
            [2.00, 1.95, 2.05, 2.00],
            index=pd.DatetimeIndex(
                [
                    "2026-04-01 12:00",
                    "2026-04-02 00:00",
                    "2026-04-02 00:30",
                    "2026-04-02 01:00",
                ],
                tz="Europe/Berlin",
            ),
        )

        hourly, best_hourly, _, _, used_days, _ = _hourly_variation(
            series,
            window_start=pd.Timestamp("2026-04-02 00:00").to_pydatetime(),
            window_end=pd.Timestamp("2026-04-02 23:59").to_pydatetime(),
            analysis_days=[date(2026, 4, 2)],
            noon_reference_prices={
                date(2026, 4, 1): 2.00,
                date(2026, 4, 2): 2.00,
            },
        )

        self.assertEqual(used_days, 1)
        self.assertEqual(hourly.loc[hourly["hour"] == 0, "price"].item(), 0.0)
        self.assertEqual(hourly.loc[hourly["hour"] == 1, "price"].item(), 0.0)
        self.assertEqual(best_hourly.loc[best_hourly["hour"] == 0, "price"].item(), 2.0)
        self.assertEqual(best_hourly.loc[best_hourly["hour"] == 1, "price"].item(), 2.0)

    def test_hourly_variation_keeps_post_noon_increase_in_hour_12_bucket(self) -> None:
        series = pd.Series(
            [2.00, 1.90, 2.10],
            index=pd.DatetimeIndex(
                [
                    "2026-04-05 12:00",
                    "2026-04-06 09:00",
                    "2026-04-06 12:01",
                ],
                tz="Europe/Berlin",
            ),
        )

        hourly, best_hourly, _, _, used_days, _ = _hourly_variation(
            series,
            window_start=pd.Timestamp("2026-04-05 00:00").to_pydatetime(),
            window_end=pd.Timestamp("2026-04-06 23:59").to_pydatetime(),
            analysis_days=[date(2026, 4, 5), date(2026, 4, 6)],
            noon_reference_prices={
                date(2026, 4, 5): 2.00,
                date(2026, 4, 6): 2.10,
            },
        )

        self.assertEqual(used_days, 1)
        self.assertEqual(hourly.loc[hourly["hour"] == 9, "price"].item(), -0.1)
        self.assertEqual(hourly.loc[hourly["hour"] == 10, "price"].item(), -0.1)
        self.assertEqual(hourly.loc[hourly["hour"] == 11, "price"].item(), -0.1)
        self.assertEqual(hourly.loc[hourly["hour"] == 12, "price"].item(), -0.0)
        self.assertEqual(best_hourly.loc[best_hourly["hour"] == 11, "price"].item(), 1.9)
        self.assertEqual(best_hourly.loc[best_hourly["hour"] == 12, "price"].item(), 2.097)

    def test_hourly_variation_uses_midnight_reference_before_noon_on_law_effective_day(self) -> None:
        series = pd.Series(
            [2.20, 2.00, 1.95, 2.10],
            index=pd.DatetimeIndex(
                [
                    "2026-03-31 12:00",
                    "2026-04-01 00:00",
                    "2026-04-01 08:00",
                    "2026-04-01 12:00",
                ],
                tz="Europe/Berlin",
            ),
        )

        hourly, _, _, _, used_days, _ = _hourly_variation(
            series,
            window_start=pd.Timestamp("2026-03-31 00:00").to_pydatetime(),
            window_end=pd.Timestamp("2026-04-01 23:59").to_pydatetime(),
            analysis_days=[date(2026, 3, 31), date(2026, 4, 1)],
            noon_reference_prices={
                date(2026, 3, 31): 2.20,
                date(2026, 4, 1): 2.10,
            },
        )

        self.assertEqual(used_days, 1)
        self.assertEqual(hourly.loc[hourly["hour"] == 8, "price"].item(), -0.25)
        self.assertEqual(hourly.loc[hourly["hour"] == 12, "price"].item(), 0.0)


class BrandDistributionSummaryTests(unittest.TestCase):
    def test_brand_distribution_groups_top_brands_and_misc(self) -> None:
        snapshot = pd.DataFrame(
            {
                "station_uuid": ["s1", "s2", "s3", "s4", "s5"],
                "diesel": [1.70, 1.72, 1.74, 1.73, 0.0],
            }
        )
        stations = pd.DataFrame(
            {
                "station_uuid": ["s1", "s2", "s3", "s4", "s5"],
                "brand": ["ARAL", "ARAL", "SHELL", "Q1", "JET"],
            }
        )

        rows = _brand_distribution_summary(snapshot, stations, "diesel", top_n_brands=1)

        self.assertEqual([row["brand"] for row in rows], ["Gesamtmarkt", "ARAL", "MISC"])
        self.assertEqual(rows[0]["count"], 4)
        self.assertEqual(rows[0]["median"], 1.725)
        self.assertEqual(rows[1]["count"], 2)
        self.assertEqual(rows[1]["median"], 1.71)
        self.assertEqual(rows[2]["count"], 2)
        self.assertEqual(rows[2]["median"], 1.735)


class RawNoonReferenceSnapshotTests(unittest.TestCase):
    def test_raw_noon_snapshot_uses_daily_increase_reference_and_noon_fallback(self) -> None:
        prices = pd.DataFrame(
            {
                "station_uuid": [
                    "station-1",
                    "station-1",
                    "station-1",
                    "station-2",
                    "station-2",
                    "station-2",
                ],
                "date": pd.to_datetime(
                    [
                        "2026-04-04T21:30:00Z",
                        "2026-04-05T10:01:43Z",
                        "2026-04-05T10:04:45Z",
                        "2026-04-04T21:40:00Z",
                        "2026-04-05T09:20:00Z",
                        "2026-04-05T11:10:00Z",
                    ],
                    utc=True,
                ),
                "diesel": [1.70, 1.77, 1.76, 1.65, 1.64, 1.63],
                "e10": [1.75, 1.82, 1.81, 1.70, 1.69, 1.68],
                "e5": [1.80, 1.87, 1.86, 1.75, 1.74, 1.73],
            }
        )

        snapshot = _raw_noon_snapshot(
            prices,
            ["station-1", "station-2"],
            date(2026, 4, 5),
            ("diesel", "e10", "e5"),
        )

        station_1 = snapshot.loc[snapshot["station_uuid"] == "station-1"].iloc[0]
        self.assertEqual(station_1["diesel"], 1.77)
        self.assertEqual(station_1["last_update"], "2026-04-05T12:01:43+02:00")

        station_2 = snapshot.loc[snapshot["station_uuid"] == "station-2"].iloc[0]
        self.assertEqual(station_2["diesel"], 1.64)
        self.assertEqual(station_2["last_update"], "2026-04-05T11:20:00+02:00")

    def test_raw_noon_snapshot_tracks_mixed_increase_and_fallback_per_fuel(self) -> None:
        prices = pd.DataFrame(
            {
                "station_uuid": [
                    "station-1",
                    "station-1",
                    "station-1",
                    "station-1",
                ],
                "date": pd.to_datetime(
                    [
                        "2026-04-04T21:30:00Z",
                        "2026-04-05T08:55:00Z",
                        "2026-04-05T10:03:00Z",
                        "2026-04-05T10:08:00Z",
                    ],
                    utc=True,
                ),
                "diesel": [1.70, 1.68, 1.74, 1.73],
                "e10": [1.75, 1.72, 1.72, 1.72],
                "e5": [1.80, 1.78, 1.78, 1.82],
            }
        )

        snapshot = _raw_noon_snapshot(
            prices,
            ["station-1"],
            date(2026, 4, 5),
            ("diesel", "e10", "e5"),
        )

        station = snapshot.loc[snapshot["station_uuid"] == "station-1"].iloc[0]
        self.assertEqual(station["diesel"], 1.74)
        self.assertEqual(station["diesel_last_update"], "2026-04-05T12:03:00+02:00")
        self.assertEqual(station["diesel_selection_method"], "increase")
        self.assertEqual(station["e10"], 1.72)
        self.assertEqual(station["e10_last_update"], "2026-04-05T10:55:00+02:00")
        self.assertEqual(station["e10_selection_method"], "fallback")
        self.assertEqual(station["e5"], 1.82)
        self.assertEqual(station["e5_last_update"], "2026-04-05T12:08:00+02:00")
        self.assertEqual(station["e5_selection_method"], "increase")
        self.assertEqual(station["last_update"], "2026-04-05T12:08:00+02:00")



class PriorDayProfileTests(unittest.TestCase):
    def test_unchanged_flag_bootstraps_then_keeps_the_last_active_price(self):
        day = date(2026, 12, 27)
        station = pd.DataFrame(
            {"e5": [1.71, 0.0, 1.65, 1.80], "e5change": [0, 0, 1, 0]},
            index=pd.to_datetime([
                "2026-12-26T20:00Z", "2026-12-27T06:00Z",
                "2026-12-27T17:00Z", "2026-12-27T18:00Z",
            ], utc=True),
        )
        profile = day_profile(_fuel_events(station, "e5"), day)
        self.assertEqual(profile["besthours"], [18, 19, 20, 21, 22, 23])
        self.assertEqual(profile["hourly"][7]["average_price"], 1.71)

    def test_removal_overrides_price_until_new_explicit_update(self):
        day = date(2026, 12, 27)
        station = pd.DataFrame(
            {"e5": [1.71, 1.71, 1.71, 1.65], "e5change": [1, 2, 0, 3]},
            index=pd.to_datetime([
                "2026-12-26T19:00Z", "2026-12-26T20:00Z",
                "2026-12-26T21:00Z", "2026-12-26T22:00Z",
            ], utc=True),
        )
        self.assertIsNone(day_profile(_fuel_events(station.iloc[:3], "e5"), day))
        self.assertEqual(day_profile(_fuel_events(station, "e5"), day)["daily_average"], 1.65)
        station.index += pd.Timedelta(hours=5)
        self.assertIsNone(day_profile(_fuel_events(station, "e5"), day))

    def test_exact_elapsed_time_beats_event_count_and_early_cent_rounding(self):
        day = date(2026, 12, 27)
        start = hour_slots(day)[0][0]
        second = 1_000_000_000
        hour = 3600 * second
        profile = day_profile([
            (start - hour, 1.800),
            (start + 3599 * second, 1.797),
            (start + hour, 1.802),
            (start + 3 * hour, 1.803),
            (start + 4 * hour, 1.800),
            (start + 24 * hour, 0.600),
        ], day)
        self.assertAlmostEqual(profile["hourly"][0]["average_price"], 1.799999167, places=9)
        self.assertEqual(profile["besthours"], [0])
        self.assertEqual(profile["minabs"], 1.797)
        self.assertAlmostEqual(sum(row["price"] for row in profile["hourly"]), 0, places=7)

    def test_duplicate_updates_and_true_ties(self):
        day = date(2026, 4, 2)
        slots = hour_slots(day)
        start = slots[0][0]
        profile = day_profile([
            (start, 1.600), (start, 1.700), (start + 1800_000_000_000, 1.900),
            (slots[1][0], 1.800), (slots[2][0], 1.801),
        ], day)
        self.assertEqual(profile["besthours"], [0, 1])
        self.assertEqual(profile["hourly"][0]["average_price"], 1.8)
        self.assertEqual(profile["hourly"][0]["price"], profile["hourly"][1]["price"])

    def test_incomplete_or_unavailable_price_is_not_a_cheap_hour(self):
        day = date(2026, 4, 1)
        slots = hour_slots(day)
        self.assertIsNone(day_profile([(slots[1][0], 1.9)], day))
        for bad in (0, -1, float("nan"), float("inf"), 99):
            self.assertIsNone(day_profile([
                (slots[0][0], 1.9), (slots[2][0], bad), (slots[3][0], 1.9)
            ], day))

    def test_spring_omits_nonexistent_hour_and_fall_merges_both_occurrences(self):
        spring = date(2026, 3, 29)
        slots = hour_slots(spring)
        profile = day_profile([(slots[0][0], 1.9)], spring)
        self.assertEqual(len(profile["hourly"]), 23)
        self.assertEqual(profile["besthours"], [h for h in range(24) if h != 2])
        autumn = date(2026, 10, 25)
        slots = hour_slots(autumn)
        self.assertEqual(len(slots), 25)
        profile = day_profile([
            (slots[0][0], 2.0),
            (pd.Timestamp("2026-10-25T02:00:00+02:00").value, 1.5),
            (pd.Timestamp("2026-10-25T02:00:00+01:00").value, 1.7),
            (slots[4][0], 2.0),
        ], autumn)
        self.assertEqual(len(profile["hourly"]), 24)
        self.assertEqual(profile["hourly"][2]["average_price"], 1.6)
        self.assertEqual(profile["daily_average"], 1.968)
        self.assertEqual(profile["besthours"], [2])

    @patch("scripts.generate_data._fetch_brent_crude_snapshot", return_value={})
    @patch("scripts.generate_data.download_stations")
    @patch("scripts.generate_data._load_prices_with_days")
    def test_delayed_daily_input_cannot_substitute_the_carry_day(self, prices, stations, _brent):
        prices.return_value = (pd.DataFrame(), [date(2026, 12, 26)])
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with self.assertRaisesRegex(RuntimeError, "Required raw price day 2026-12-27"):
                generate(root, today_override=date(2026, 12, 28))
            prices.assert_called_once_with(DateRange(date(2026, 12, 26), date(2026, 12, 27)))
            stations.assert_not_called()
            self.assertFalse((root / "data2").exists())

    @patch("scripts.generate_data._fetch_brent_crude_snapshot", return_value={})
    @patch("scripts.generate_data.download_stations")
    @patch("scripts.generate_data._read_csv_from_url")
    def test_header_only_or_misdated_daily_file_cannot_extend_carry(self, read, stations, _brent):
        carry = pd.DataFrame({
            "station_uuid": ["s1"], "date": ["2026-12-26T22:59:59Z"], "diesel": [1.8],
        })
        # 23:00 UTC on 27 December is already Berlin midnight on 28 December.
        next_day = carry.assign(date="2026-12-27T23:00:00Z")
        for daily in (carry.iloc[:0], carry, next_day):
            with self.subTest(dates=daily["date"].tolist()), TemporaryDirectory() as tmpdir:
                read.side_effect = [carry, daily]
                with self.assertRaisesRegex(RuntimeError, "Required raw price day 2026-12-27"):
                    generate(Path(tmpdir), today_override=date(2026, 12, 28))
                stations.assert_not_called()
                self.assertFalse((Path(tmpdir) / "data2").exists())

    @patch("scripts.generate_data._fetch_brent_crude_snapshot", return_value={"series_id": "brent"})
    @patch("scripts.generate_data.download_stations")
    @patch("scripts.generate_data._load_prices_with_days")
    def test_generate_uses_only_previous_berlin_day_and_preserves_history(
        self, prices, stations, _brent
    ):
        stations.return_value = pd.DataFrame({"uuid": ["s1", "s2"], "brand": ["ARAL", "SHELL"]})
        prices.return_value = (
            pd.DataFrame({
                "station_uuid": ["s1"] * 6 + ["s2"],
                "date": pd.to_datetime([
                    "2026-04-04T10:00:00Z",
                    "2026-04-05T21:59:59Z",
                    "2026-04-06T09:00:00Z",
                    "2026-04-06T10:00:00Z",
                    "2026-04-06T16:00:00Z",
                    "2026-04-06T18:00:00Z",
                    "2026-04-06T09:00:00Z",
                ], utc=True),
                "diesel": [0.70, 1.80, 1.75, 1.85, 1.70, 1.90, 1.00],
                "e5": [1.50, 1.90, 1.80, 1.80, 1.95, 1.95, 1.90],
            }),
            [date(2026, 4, i) for i in [4, 5, 6]],
        )
        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            old_history = root / "data2/s1/diesel/history.csv"
            old_history.parent.mkdir(parents=True)
            old_history.write_text("unchanged", encoding="utf-8")
            generate(root, analysis_days_count=2, today_override=date(2026, 4, 7))
            self.assertEqual(prices.call_args.args[0], DateRange(date(2026, 4, 4), date(2026, 4, 6)))
            stations.assert_called_once_with(root / "data/stations.json", date(2026, 4, 6))
            self.assertEqual(old_history.read_text(), "unchanged")
            self.assertFalse((root / "data/noon.csv").exists())
            self.assertFalse((root / "data2/2026/04/06/noon.csv").exists())
            self.assertFalse((root / "data2/s2/diesel.json").exists())
            self.assertTrue((root / "data/brent.json").exists())
            profile = json.loads((root / "data2/s1/diesel.json").read_text())
            self.assertEqual(profile["profile_type"], PROFILE_TYPE)
            self.assertEqual(profile["station_id"], "s1")
            self.assertEqual(profile["fuel"], "diesel")
            self.assertEqual(profile["analysis_start"], "2026-04-06")
            self.assertEqual(profile["analysis_end"], "2026-04-06")
            self.assertEqual(profile["analysis_days"], 1)
            self.assertEqual(profile["hourly"][0]["average_price"], 1.80)
            self.assertEqual(profile["hourly"][12]["average_price"], 1.85)
            self.assertEqual(profile["besthours"], [18, 19])
            self.assertEqual(profile["text"], "18 - 20h")
            self.assertFalse(any("noon" in k or "cycle" in k for k in profile))
            self.assertEqual((root / "data2/s1/diesel.csv").read_text().splitlines()[0], "hour,price")
            summary = json.loads((root / "data2/2026/04/06/management_boxplots.json").read_text())
            self.assertEqual(summary["view_modes"]["diesel"], "hourly")
            self.assertEqual(summary["station_counts"]["diesel"], 1)
            self.assertEqual(summary["bucket_counts"]["diesel"], 24)
            self.assertEqual(summary["brand_snapshot_label"], "Tagesmittel")
            self.assertEqual(summary["fuels"]["diesel"][18]["median"], profile["min"])
            self.assertAlmostEqual(
                summary["brand_distributions"]["diesel"][0]["median"], profile["daily_average"], places=3
            )


if __name__ == "__main__":
    unittest.main()
