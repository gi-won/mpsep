from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

TEST_APPDATA_DIR = PROJECT_ROOT / ".tmp" / "pytest-appdata"
TEST_TEMP_DIR = PROJECT_ROOT / ".tmp" / "pytest-temp"

os.environ.setdefault("MPSEP_APPDATA_DIR", str(TEST_APPDATA_DIR))
os.environ.setdefault("MPSEP_CONFIG_DIR", str(TEST_APPDATA_DIR))
os.environ.setdefault("MPSEP_LOG_DIR", str(TEST_APPDATA_DIR / "logs"))
os.environ.setdefault("MPSEP_KEY_DIR", str(TEST_APPDATA_DIR))

TEST_TEMP_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("TMP", str(TEST_TEMP_DIR))
os.environ.setdefault("TEMP", str(TEST_TEMP_DIR))
tempfile.tempdir = str(TEST_TEMP_DIR)
