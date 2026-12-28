import unittest

from scripts.price_cap_stations import build_index, classify


class StationIndexTest(unittest.TestCase):
    def setUp(self):
        self.station = dict(latitude=49.0, longitude=8.5, name="West", street="Hauptstraße 1")
        self.areas = [(49.001, 8.5, "West", "A5")]

    def test_requires_matching_motorway_evidence(self):
        self.assertEqual(classify(dict(self.station, street="BAB A5"), self.areas), "motorway")
        for street in ("BAB A6", "BAB 6", "Bundesautobahn 6"):
            self.assertIsNone(classify(dict(self.station, street=street), self.areas))
        self.assertIsNone(classify(dict(self.station, street="Autohof A5"), self.areas))
        self.assertIsNone(classify(self.station, self.areas))
        self.assertIsNone(classify(dict(self.station, street="BAT A5"), []))

    def test_standard_requires_valid_location_and_clear_address(self):
        self.assertEqual(classify(self.station, []), "standard")
        for field in [dict(latitude=None), dict(longitude=0), dict(street=""), dict(street="An der Autobahn")]:
            self.assertIsNone(classify(dict(self.station, **field), []))

    def test_unknown_and_duplicate_ids_are_not_assumed_standard(self):
        row = dict(self.station, uuid="c98c6891-950c-4c87-b789-ccc65a40633b")
        self.assertEqual(build_index([row, row, self.station]),
                         {"version": 1, "standard": [], "motorway": []})
