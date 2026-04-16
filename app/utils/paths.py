"""
MPSEP runtime path helpers.

Environment overrides are intended for tests and developer runs so they do not
write into the real user profile. Production installs use the platform defaults.
"""

from __future__ import annotations

import os
import sys


def get_appdata_dir() -> str:
    """Return the root directory for MPSEP user data."""
    override = os.environ.get("MPSEP_APPDATA_DIR")
    if override:
        return override

    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "MPSEP")
    return os.path.join(os.path.expanduser("~"), ".mpsep")


def get_config_dir() -> str:
    """Return the directory that stores config.json and processed_ids.json."""
    return os.environ.get("MPSEP_CONFIG_DIR", get_appdata_dir())


def get_log_dir() -> str:
    """Return the directory that stores daily log files."""
    return os.environ.get("MPSEP_LOG_DIR", os.path.join(get_appdata_dir(), "logs"))


def get_key_dir() -> str:
    """Return the directory that stores the encrypted Fernet key."""
    return os.environ.get("MPSEP_KEY_DIR", get_appdata_dir())
