import unittest
from datetime import datetime

from app.core.mail_fetcher import _build_search_criteria, _parse_time
from app.models.profile import FilterConfig


class MailFetcherTests(unittest.TestCase):
    def test_parse_time(self):
        parsed = _parse_time("09:30")
        self.assertEqual(parsed.hour, 9)
        self.assertEqual(parsed.minute, 30)

    def test_build_search_criteria_with_from_and_subject(self):
        fc = FilterConfig(
            subject_keywords=["일일보고", "추가키워드"],
            from_address="report@company.com",
        )
        criteria = _build_search_criteria(fc)
        today = datetime.now().strftime("%d-%b-%Y")
        self.assertIn(f'SINCE "{today}"', criteria)
        self.assertIn("BEFORE", criteria)
        self.assertIn('FROM "report@company.com"', criteria)
        self.assertNotIn("SUBJECT", criteria)

    def test_build_search_criteria_specific_date(self):
        fc = FilterConfig(date_mode="specific", specific_date="2026-04-10")
        criteria = _build_search_criteria(fc)
        self.assertIn('SINCE "10-Apr-2026"', criteria)
        self.assertIn('BEFORE "11-Apr-2026"', criteria)

    def test_build_search_criteria_date_range(self):
        fc = FilterConfig(
            date_mode="range",
            range_start_date="2026-04-10",
            range_end_date="2026-04-12",
        )
        criteria = _build_search_criteria(fc)
        self.assertIn('SINCE "10-Apr-2026"', criteria)
        self.assertIn('BEFORE "13-Apr-2026"', criteria)

    def test_build_search_criteria_date_range_swapped(self):
        fc = FilterConfig(
            date_mode="range",
            range_start_date="2026-04-15",
            range_end_date="2026-04-12",
        )
        criteria = _build_search_criteria(fc)
        self.assertIn('SINCE "12-Apr-2026"', criteria)
        self.assertIn('BEFORE "16-Apr-2026"', criteria)


if __name__ == "__main__":
    unittest.main()
