import unittest
from pathlib import Path
import zipfile
from unittest.mock import patch

from app.core.updater import (
    _build_update_helper_script,
    _suggest_installer_filename,
    _suggest_asset_filename,
    check_for_updates,
    consume_pending_update_marker,
    download_update_asset,
    extract_installer_from_zip,
    fetch_rollback_info,
    is_same_or_newer_version,
    is_newer_version,
    parse_version,
    verify_installer_sha256,
    write_pending_update_marker,
)


class UpdaterTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(parse_version("0.9.0"), (0, 9, 0))
        self.assertEqual(parse_version("1.2.3-beta1"), (1, 2, 3))

    def test_is_newer_version(self):
        self.assertTrue(is_newer_version("0.9.1", "0.9.0"))
        self.assertFalse(is_newer_version("0.9.0", "0.9.0"))
        self.assertFalse(is_newer_version("0.8.9", "0.9.0"))

    def test_is_same_or_newer_version(self):
        self.assertTrue(is_same_or_newer_version("0.9.5", "0.9.5"))
        self.assertTrue(is_same_or_newer_version("0.9.5", "0.9.4-r3"))
        self.assertTrue(is_same_or_newer_version("0.9.5", "0.9.5-r1"))
        self.assertFalse(is_same_or_newer_version("0.9.4", "0.9.5"))

    def test_suggest_installer_filename(self):
        self.assertEqual(
            _suggest_installer_filename("https://example.com/releases/MPSEP_Setup_v0.9.1.exe"),
            "MPSEP_Setup_v0.9.1.exe",
        )
        self.assertEqual(
            _suggest_installer_filename("https://example.com/latest"),
            "latest.exe",
        )
        self.assertEqual(
            _suggest_asset_filename("https://example.com/releases/MPSEP_Setup_v0.9.1.zip"),
            "MPSEP_Setup_v0.9.1.zip",
        )

    def test_verify_installer_sha256(self):
        temp_file = Path("tests/.tmp_updater_hash_test.bin")
        temp_file.write_bytes(b"abc123")
        try:
            self.assertTrue(
                verify_installer_sha256(
                    str(temp_file),
                    "6ca13d52ca70c883e0f0bb101e425a89e8624de51db2d2392593af6a84118090",
                )
            )
            self.assertFalse(
                verify_installer_sha256(
                    str(temp_file),
                    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                )
            )
        finally:
            temp_file.unlink(missing_ok=True)

    def test_extract_installer_from_zip(self):
        temp_dir = Path("tests/.tmp_updater_zip_test")
        temp_dir.mkdir(exist_ok=True)
        zip_path = temp_dir / "MPSEP_Setup_v0.9.0.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("MPSEP_Setup_v0.9.0.exe", b"fake-exe-content")

        try:
            extracted = extract_installer_from_zip(str(zip_path))
            self.assertTrue(extracted.lower().endswith(".exe"))
            self.assertTrue(Path(extracted).exists())
        finally:
            zip_path.unlink(missing_ok=True)
            temp_dir.rmdir()

    def test_helper_script_does_not_use_pid_polling_loop(self):
        script = _build_update_helper_script(
            app_pid=12345,
            installer_abs=r"C:\temp\MPSEP_Setup_v0.9.4.exe",
            app_abs=r"C:\workspace\MPSEP\dist\MPSEP\MPSEP.exe",
            app_program_files=r"C:\Program Files\MPSEP\MPSEP.exe",
            app_program_files_x86=r"C:\Program Files (x86)\MPSEP\MPSEP.exe",
            helper_log=r"C:\mpsep\updates\update_helper.log",
        ).lower()

        self.assertIn("wait-process -id $env:target_pid", script)
        self.assertIn("installer_exit=", script)
        self.assertNotIn("tasklist", script)
        self.assertNotIn("findstr", script)
        self.assertNotIn("find ", script)

    def test_download_update_asset_with_progress_callback(self):
        target_bytes = b"abcdefghij" * 256

        class FakeResponse:
            def __init__(self, data: bytes):
                self._data = data
                self._offset = 0
                self.headers = {"Content-Length": str(len(data))}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self, size: int = -1) -> bytes:
                if self._offset >= len(self._data):
                    return b""
                if size < 0:
                    size = len(self._data) - self._offset
                start = self._offset
                end = min(len(self._data), self._offset + size)
                self._offset = end
                return self._data[start:end]

        progress_events: list[tuple[int, int]] = []

        with patch("app.core.updater.urlopen", return_value=FakeResponse(target_bytes)):
            downloaded_path = download_update_asset(
                "https://example.com/MPSEP_Setup_v0.9.4.zip",
                progress_callback=lambda read_size, total_size: progress_events.append(
                    (read_size, total_size)
                ),
            )

        try:
            self.assertTrue(Path(downloaded_path).is_file())
            self.assertEqual(Path(downloaded_path).read_bytes(), target_bytes)
            self.assertTrue(progress_events)
            self.assertEqual(progress_events[-1], (len(target_bytes), len(target_bytes)))
        finally:
            Path(downloaded_path).unlink(missing_ok=True)


    def test_check_for_updates_exposes_rollback_fields(self):
        import json as _json

        class FakeResp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return self._payload

        payload = _json.dumps({
            "version": "0.9.5",
            "download_url": "https://example.com/MPSEP_Setup_v0.9.5.exe",
            "stable_version": "0.9.4-r2",
            "rollback_url": "https://example.com/MPSEP_Setup_v0.9.4-r2.exe",
        }).encode("utf-8")

        with patch("app.core.updater.urlopen", return_value=FakeResp(payload)):
            info = check_for_updates("0.9.4", "https://example.com/manifest.json")
        self.assertTrue(info.available)
        self.assertEqual(info.stable_version, "0.9.4-r2")
        self.assertEqual(info.rollback_url, "https://example.com/MPSEP_Setup_v0.9.4-r2.exe")

    def test_fetch_rollback_info_available_when_stable_differs(self):
        import json as _json

        class FakeResp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return self._payload

        payload = _json.dumps({
            "version": "0.9.5-r1",
            "stable_version": "0.9.4-r2",
            "rollback_url": "https://example.com/MPSEP_Setup_v0.9.4-r2.exe",
        }).encode("utf-8")

        with patch("app.core.updater.urlopen", return_value=FakeResp(payload)):
            info = fetch_rollback_info("0.9.5-r1", "https://example.com/manifest.json")
        self.assertTrue(info.available)
        self.assertEqual(info.stable_version, "0.9.4-r2")

        # If already on stable, nothing to roll back to.
        with patch("app.core.updater.urlopen", return_value=FakeResp(payload)):
            info2 = fetch_rollback_info("0.9.4-r2", "https://example.com/manifest.json")
        self.assertFalse(info2.available)

    def test_fetch_rollback_info_missing_fields(self):
        import json as _json

        class FakeResp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return self._payload

        payload = _json.dumps({"version": "0.9.5"}).encode("utf-8")
        with patch("app.core.updater.urlopen", return_value=FakeResp(payload)):
            info = fetch_rollback_info("0.9.5", "https://example.com/manifest.json")
        self.assertFalse(info.available)


    def test_pending_update_marker_round_trip(self):
        # consume clears any pre-existing marker from prior runs.
        consume_pending_update_marker()
        self.assertIsNone(consume_pending_update_marker())

        write_pending_update_marker("0.9.4-r3")
        self.assertEqual(consume_pending_update_marker(), "0.9.4-r3")
        # Second read after consume returns None (marker removed).
        self.assertIsNone(consume_pending_update_marker())


if __name__ == "__main__":
    unittest.main()
