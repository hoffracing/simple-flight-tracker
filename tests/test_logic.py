import unittest
from datetime import date, time as dtime

import app


class TestDateGeneration(unittest.TestCase):
    def test_generate_weekend_date_pairs_from_tuesday(self) -> None:
        # Tue Jan 6 2026 -> next Thu Jan 8 2026, return Sun Jan 11 2026
        pairs = app.generate_weekend_date_pairs(
            today=date(2026, 1, 6),
            departure_weekday=app.WEEKDAY_TO_INT["Thursday"],
            return_weekday=app.WEEKDAY_TO_INT["Sunday"],
            num_weekends=2,
        )
        self.assertEqual(pairs, [(date(2026, 1, 8), date(2026, 1, 11)), (date(2026, 1, 15), date(2026, 1, 18))])


class TestParsing(unittest.TestCase):
    def test_parse_hhmm_valid(self) -> None:
        self.assertEqual(app.parse_hhmm("20:05", fallback=dtime(0, 0)), dtime(20, 5))

    def test_parse_hhmm_invalid_uses_fallback(self) -> None:
        self.assertEqual(app.parse_hhmm("bad", fallback=dtime(1, 2)), dtime(1, 2))

    def test_validate_iata_codes(self) -> None:
        valid, invalid = app.validate_iata_codes(["jfk", " EWR ", "123", "abcd", "", "mia"])
        self.assertEqual(valid, ["JFK", "EWR", "MIA"])
        self.assertEqual(invalid, ["123", "abcd"])


if __name__ == "__main__":
    unittest.main()
