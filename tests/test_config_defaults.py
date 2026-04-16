import unittest

from app.models.config import AppConfig, DEFAULT_UPDATE_MANIFEST_URL
from app.models.profile import PathConfig


class ConfigDefaultsTests(unittest.TestCase):
    def test_default_update_manifest_url(self):
        config = AppConfig()
        self.assertEqual(config.update_manifest_url, DEFAULT_UPDATE_MANIFEST_URL)

    def test_path_config_defaults(self):
        cfg = PathConfig()
        self.assertFalse(cfg.use_download_filename_template)
        self.assertFalse(cfg.use_output_filename_template)
        self.assertEqual(cfg.download_filename_template, "{date}_{subject}_{original}")
        self.assertEqual(cfg.output_filename_template, "{date}_{subject}_{original}")

    def test_path_config_migrates_legacy_filename_template(self):
        cfg = PathConfig.from_dict({"filename_template": "{original}_{mmdd}"})
        self.assertTrue(cfg.use_download_filename_template)
        self.assertEqual(cfg.download_filename_template, "{original}_{mmdd}")
        self.assertFalse(cfg.use_output_filename_template)

    def test_path_config_new_schema_preserved(self):
        cfg = PathConfig.from_dict(
            {
                "use_download_filename_template": True,
                "download_filename_template": "{yyyymmdd}_{original}",
                "use_output_filename_template": True,
                "output_filename_template": "{subject}_{mmdd}",
            }
        )
        self.assertTrue(cfg.use_download_filename_template)
        self.assertEqual(cfg.download_filename_template, "{yyyymmdd}_{original}")
        self.assertTrue(cfg.use_output_filename_template)
        self.assertEqual(cfg.output_filename_template, "{subject}_{mmdd}")


if __name__ == "__main__":
    unittest.main()
