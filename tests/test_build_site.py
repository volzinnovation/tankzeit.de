from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from scripts.build_site import (
    build_legacy_alias_page,
    build_station_page,
    load_station_stats,
    json_for_script,
)


def _station() -> dict[str, object]:
    return {
        "uuid": "station-1",
        "name": "Beispiel Tankstelle",
        "brand": "Beispiel",
        "street": "Hauptstraße",
        "house_number": "1",
        "post_code": "12345",
        "city": "Berlin",
        "latitude": 52.5,
        "longitude": 13.4,
    }


def _generic_stats() -> dict[str, object]:
    return {
        "profile_type": "berlin_day_hourly_v1",
        "station_id": "station-1",
        "fuel": "diesel",
        "text": "18 - 24h",
        "besthours": [18, 19, 20, 21, 22, 23],
        "minabs": 2.139,
        "maxabs": 2.219,
        "span": 0.08,
        "analysis_start": "2026-04-08",
        "analysis_end": "2026-04-08",
        "analysis_days": 1,
        "daily_average": 2.199,
        "hourly": [
            {"hour": h, "average_price": 2.139 if h >= 18 else 2.219,
             "price": -0.06 if h >= 18 else 0.02}
            for h in range(24)
        ],
    }


class BuildSiteTests(unittest.TestCase):
    def test_station_page_uses_large_social_card_metadata(self) -> None:
        stats_by_fuel = {
            "diesel": _generic_stats(),
            "e10": _generic_stats(),
            "e5": _generic_stats(),
        }

        with patch("scripts.build_site.load_station_stats", return_value=stats_by_fuel):
            _path, html = build_station_page(_station(), {})

        self.assertIn('<meta name="twitter:card" content="summary_large_image" />', html)
        self.assertIn('content="https://tankzeit.de/img/social-card-v2.png"', html)
        self.assertIn(
            'content="Günstigste Stunden für Diesel am 08.04.2026 · 18 - 24h. Direktlinks zu Diesel-, E10- und E5-Charts auf tankzeit.de."',
            html,
        )
        self.assertIn('name="twitter:image:alt"', html)

    def test_station_reports_only_current_profiles_and_no_noon_reference(self):
        with TemporaryDirectory() as tmpdir, patch(
            "scripts.build_site.DATA2_DIR", Path(tmpdir)
        ), patch("scripts.build_site.yesterday", return_value=date(2026, 4, 8)):
            directory = Path(tmpdir) / "station" / "1"
            directory.mkdir(parents=True)
            profile = _generic_stats()
            (directory / "diesel.json").write_text(json.dumps(profile))
            (directory / "e5.json").write_text(json.dumps(
                dict(profile, fuel="e5", analysis_end="2026-04-07")
            ))
            (directory / "e10.json").write_text(json.dumps(
                dict(profile, fuel="e10", profile_type=None, cycle_hourly=[])
            ))
            self.assertEqual(list(load_station_stats("station-1")), ["diesel"])
            _path, html = build_station_page(_station(), {})
        self.assertIn("Diesel: 18 - 24h", html)
        self.assertIn("<strong>Günstigste Stunden am 08.04.2026</strong> 18 - 24h", html)
        self.assertIn("<strong>Preisspanne am 08.04.2026</strong>", html)
        self.assertIn('data-profile-day="2026-04-08" hidden> · 08.04.2026', html)
        self.assertIn("el.dataset.profileDay === day", html)
        self.assertIn("Keine aktuellen Tagesdaten verfügbar.", html)
        self.assertNotIn("gestern", html)
        self.assertNotIn("Vortag", html)
        self.assertIn("niedrigsten Durchschnittspreis", html)
        self.assertNotIn("12:00", html)
        self.assertNotIn("Mittag", html)

    def test_delayed_build_does_not_relabel_an_old_profile(self):
        with TemporaryDirectory() as tmpdir, patch(
            "scripts.build_site.DATA2_DIR", Path(tmpdir)
        ), patch("scripts.build_site.yesterday", return_value=date(2026, 4, 9)):
            directory = Path(tmpdir) / "station" / "1"
            directory.mkdir(parents=True)
            (directory / "diesel.json").write_text(json.dumps(_generic_stats()))
            self.assertEqual(load_station_stats("station-1"), {})
            _path, html = build_station_page(_station(), {})
        self.assertIn("Keine Bestzeit hinterlegt.", html)
        self.assertNotIn("18 - 24h", html)
        self.assertNotIn("08.04.2026", html)
        self.assertNotIn("09.04.2026", html)
        self.assertNotIn("gestern", html)

    def test_station_page_offers_default_navigation_app_link(self) -> None:
        stats_by_fuel = {
            "diesel": _generic_stats(),
            "e10": _generic_stats(),
            "e5": _generic_stats(),
        }

        with patch("scripts.build_site.load_station_stats", return_value=stats_by_fuel):
            _path, html = build_station_page(_station(), {})

        self.assertIn(
            'href="geo:52.5,13.4?q=52.5,13.4(Beispiel%20Tankstelle)"',
            html,
        )
        self.assertIn(">Navigation-App</a>", html)
        self.assertIn(">Google Maps</a>", html)

    def test_json_ld_escapes_script_terminators(self) -> None:
        station = _station()
        station["name"] = "Bad </script><script>alert(1)</script>"
        stats_by_fuel = {
            "diesel": _generic_stats(),
            "e10": _generic_stats(),
            "e5": _generic_stats(),
        }

        with patch("scripts.build_site.load_station_stats", return_value=stats_by_fuel):
            _path, html = build_station_page(station, {})

        json_ld = next(
            line for line in html.splitlines() if 'application/ld+json' in line
        )
        self.assertIn("\\u003c/script\\u003e", json_ld)
        self.assertNotIn("</script><script>", json_ld)

    def test_json_for_script_escapes_html_sensitive_characters(self) -> None:
        encoded = json_for_script({"name": "</script><img src=x onerror=alert(1)>"})

        self.assertIn("\\u003c/script\\u003e", encoded)
        self.assertIn("\\u003cimg", encoded)
        self.assertNotIn("</script>", encoded)

    def test_legacy_alias_redirect_uses_script_safe_json(self) -> None:
        html = build_legacy_alias_page("/station/bad</script><script>alert(1)</script>")

        self.assertIn("\\u003c/script\\u003e", html)
        self.assertNotIn("</script><script>", html)


if __name__ == "__main__":
    unittest.main()
