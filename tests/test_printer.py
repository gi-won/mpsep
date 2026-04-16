import unittest
from unittest.mock import patch

from app.core.printer import print_pdf
from app.models.profile import PrintConfig


class PrinterTests(unittest.TestCase):
    @patch("app.core.printer.sys.platform", "linux")
    def test_print_pdf_non_windows_simulation(self):
        ok, msg = print_pdf(__file__, PrintConfig())
        self.assertTrue(ok)
        self.assertIn("시뮬레이션", msg)

    @patch("app.core.printer.sys.platform", "win32")
    @patch("app.core.printer._do_print")
    @patch("app.core.printer.get_default_printer", return_value="Test Printer")
    def test_print_pdf_retry_then_success(self, _default, do_print):
        do_print.side_effect = [(False, "fail once"), (True, "ok")]
        ok, msg = print_pdf(__file__, PrintConfig(mode="auto", copies=1, duplex=False))
        self.assertTrue(ok)
        self.assertEqual(do_print.call_count, 2)
        self.assertEqual(msg, "ok")


if __name__ == "__main__":
    unittest.main()
