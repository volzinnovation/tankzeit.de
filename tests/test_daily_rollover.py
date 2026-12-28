"""Exercise the daily scripts on both sides of Berlin New Year without any network calls."""
import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from scripts import build_site, generate_data, generate_simple_advice

STATION = "01234567-89ab-cdef-0123-456789abcdef"


def synthetic_csv(url, **_kwargs):
    day = url.split("/")[-1][:10]
    if "/stations/" in url:
        csv = ("uuid,name,brand,street,house_number,post_code,city,latitude,longitude\n"
               f"{STATION},Teststation,TEST,Testweg,1,10115,Berlin,52.52,13.4\n")
    else:
        csv = ("date,station_uuid,diesel,e5,e10,dieselchange,e5change,e10change\n"
               f"{day} 00:15:00+01,{STATION},1.6,1.8,1.7,1,1,1\n"
               f"{day} 01:00:00+01,{STATION},1.9,2.1,2.0,1,1,1\n"
               f"{day} 23:00:00+01,{STATION},1.8,2.0,1.9,1,1,1\n")
    return SimpleNamespace(text=csv, raise_for_status=lambda: None)


def aggregate(root, day):
    with patch.object(generate_simple_advice, "yesterday", return_value=day), patch(
        "sys.argv", ["generate_simple_advice.py", "--repo-root", str(root), "--verify-coverage"]
    ):
        generate_simple_advice.main()


class DailyRolloverTests(unittest.TestCase):
    @patch("scripts.generate_data._fetch_brent_crude_snapshot", return_value={})
    @patch("scripts.generate_data.requests.get", side_effect=synthetic_csv)
    def test_january_first_and_second_publish_the_correct_berlin_day(self, get, _brent):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            simple = root / "data/simple"
            latest = simple / "latest.json"
            station = root / "data2" / STATION.replace("-", "/") / "diesel.json"
            for today in (date(2027, 1, 1), date(2027, 1, 2)):
                day = today - timedelta(days=1)
                generate_data.generate(root, today_override=today)
                self.assertIn(f"/prices/{day:%Y/%m/%Y-%m-%d}-prices.csv", get.call_args_list[-2].args[0])
                carry = day - timedelta(days=1)
                self.assertIn(f"/prices/{carry:%Y/%m/%Y-%m-%d}-prices.csv", get.call_args_list[-3].args[0])
                with patch.multiple(
                    build_site, ROOT=root, STATIONS_PATH=root / "data/stations.json",
                    DATA2_DIR=root / "data2", STATION_DIR=root / "station",
                    SITEMAP_PATH=root / "sitemap.xml", ROBOTS_PATH=root / "robots.txt",
                    yesterday=lambda: day,
                ):
                    build_site.main()
                aggregate(root, day)
                data = json.loads(station.read_text())
                self.assertEqual(data["analysis_end"], day.isoformat())
                self.assertEqual(data["besthours"], [0])
                self.assertEqual(data["hourly"][0]["average_price"], 1.65)
                self.assertEqual(len(data["hourly"]), 24)
                html = (root / f"station/{STATION}.html").read_text()
                self.assertIn(f"Günstigste Stunden am {day:%d.%m.%Y}", html)
                self.assertIn(STATION, (root / "sitemap.xml").read_text())
                self.assertIn(STATION, json.loads((root / "data/price-cap-stations.json").read_text())["standard"])
                self.assertEqual(latest.read_bytes(), (simple / f"{day}.json").read_bytes())
                report = json.loads(latest.read_text())
                self.assertEqual(report["analysis_date"], day.isoformat())
                self.assertEqual(report["fuels"]["diesel"]["hourly"][0]["average_price"], 1.65)
                self.assertEqual(report["fuels"]["diesel"]["besthours"], [0])
                self.assertFalse((root / "data/noon.csv").exists())

            self.assertTrue((simple / "2026-12-31.json").exists())
            good = latest.read_bytes()
            aggregate(root, day)
            self.assertEqual(latest.read_bytes(), good)
            report_path = root / "data2/2027/01/01/management_boxplots.json"
            report = json.loads(report_path.read_text())
            report["generated_at"] = "invalid"
            report_path.write_text(json.dumps(report))
            with self.assertRaisesRegex(RuntimeError, "Invalid coverage timestamp"):
                aggregate(root, day)
            self.assertEqual(latest.read_bytes(), good)
            report["generated_at"] = json.loads(good)["generated_at"]
            report_path.write_text(json.dumps(report))
            station.write_text("{}")
            with self.assertRaisesRegex(RuntimeError, "Incomplete station profiles"):
                aggregate(root, day)
            self.assertEqual(latest.read_bytes(), good)
            self.assertEqual((simple / "2027-01-01.json").read_bytes(), good)

    @patch("scripts.generate_data._fetch_brent_crude_snapshot", return_value={})
    @patch("scripts.generate_data.requests.get", side_effect=[OSError(), synthetic_csv("2027-01-01")])
    def test_missing_december_carry_fails_before_publishing_january(self, _get, _brent):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "Required carry-in day 2026-12-31"):
                generate_data.generate(Path(tmp), today_override=date(2027, 1, 2))
            self.assertFalse((Path(tmp) / "data2").exists())

    @patch("scripts.generate_data.requests.get")
    def test_header_only_station_catalogue_preserves_current_index(self, get):
        get.return_value.text = "uuid,name,latitude,longitude,brand\n"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "stations.json"
            path.write_text("unchanged")
            with self.assertRaisesRegex(RuntimeError, "No usable stations"):
                generate_data.download_stations(path, date(2026, 12, 31))
            self.assertEqual(path.read_text(), "unchanged")

    @patch("scripts.generate_data.requests.get")
    def test_station_catalogue_keeps_address_strings_and_fills_missing_names(self, get):
        get.return_value.text = (
            "uuid,name,brand,street,house_number,post_code,city,latitude,longitude\n"
            f"{STATION}, ,007,Testweg,007,01234,Berlin,52.52,13.4\n"
            "11234567-89ab-cdef-0123-456789abcdef,,,Testweg,02,00012,Berlin,52.52,13.4\n"
            "21234567-89ab-cdef-0123-456789abcdef,001,002,Testweg,03,01235,Berlin,52.52,13.4\n"
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "stations.json"
            generate_data.download_stations(path, date(2026, 12, 31))
            stations = json.loads(path.read_text())
            self.assertEqual([station["name"] for station in stations], ["007", "Tankstelle", "001"])
            self.assertEqual(stations[0]["brand"], "007")
            self.assertEqual([station["post_code"] for station in stations], ["01234", "00012", "01235"])
            self.assertEqual([station["house_number"] for station in stations], ["007", "02", "03"])
            for station in stations:
                for field in ("name", "street", "post_code", "house_number", "city"):
                    self.assertIsInstance(station[field], str)

    @patch("scripts.generate_data._fetch_brent_crude_snapshot", return_value={})
    @patch("scripts.generate_data._read_csv_from_url")
    def test_misdated_carry_file_cannot_be_substituted_by_analysis_file(self, read, _brent):
        import pandas as pd

        day = pd.DataFrame({
            "date": ["2026-12-31T12:00:00+01:00"],
            "station_uuid": [STATION], "diesel": [1.8],
        })
        read.side_effect = [day.copy(), day.copy()]
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "Required carry-in day 2026-12-30"):
                generate_data.generate(Path(tmp), today_override=date(2027, 1, 1))
