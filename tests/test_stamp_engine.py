import os
import tempfile
import unittest

import fitz

from app.core.stamp_engine import apply_stamp, get_pdf_page_count
from app.models.profile import StampConfig


class StampEngineTests(unittest.TestCase):
    def test_apply_stamp_last_page(self):
        with tempfile.TemporaryDirectory() as td:
            pdf_path = os.path.join(td, "in.pdf")
            out_path = os.path.join(td, "out.pdf")
            png_path = os.path.join(td, "stamp.png")

            doc = fitz.open()
            doc.new_page(width=595, height=842)
            doc.new_page(width=595, height=842)
            doc.save(pdf_path)
            doc.close()

            img_doc = fitz.open()
            img_page = img_doc.new_page(width=180, height=80)
            img_page.draw_rect(fitz.Rect(0, 0, 180, 80), color=(1, 0, 0), fill=(1, 0, 0))
            pix = img_page.get_pixmap()
            pix.save(png_path)
            img_doc.close()

            cfg = StampConfig(
                image_path=png_path,
                apply_to="last_page",
                scale_percent=100,
            )

            result = apply_stamp(pdf_path, out_path, cfg)
            self.assertTrue(os.path.exists(result))
            self.assertEqual(get_pdf_page_count(result), 2)


if __name__ == "__main__":
    unittest.main()
