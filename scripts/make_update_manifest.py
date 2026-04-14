from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Generate MPSEP update manifest.json from installer file."
    )
    p.add_argument("--version", required=True, help="e.g. 0.9.0")
    p.add_argument(
        "--installer",
        required=True,
        type=Path,
        help="Path to MPSEP_Setup_vX.Y.Z.exe",
    )
    p.add_argument(
        "--base-url",
        default="https://mpsep-updates.cellestasoft.com",
        help="Public base URL for update server",
    )
    p.add_argument("--notes", default="", help="Release notes")
    p.add_argument(
        "--zip-asset",
        type=Path,
        help="Optional ZIP asset path for unsigned/manual install flow",
    )
    p.add_argument(
        "--output",
        default=Path("manifest.json"),
        type=Path,
        help="Output manifest path",
    )
    return p


def main() -> int:
    args = _build_parser().parse_args()
    installer = args.installer.resolve()
    if not installer.is_file():
        raise FileNotFoundError(f"Installer not found: {installer}")

    size_bytes = installer.stat().st_size
    filename = installer.name
    base_url = args.base_url.rstrip("/")
    manifest = {
        "version": args.version,
        "download_url": f"{base_url}/{filename}",
        "notes": args.notes,
        "published_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "size_bytes": size_bytes,
        "sha256": _sha256(installer),
    }

    if args.zip_asset:
        zip_asset = args.zip_asset.resolve()
        if not zip_asset.is_file():
            raise FileNotFoundError(f"ZIP asset not found: {zip_asset}")
        manifest["download_url_zip"] = f"{base_url}/{zip_asset.name}"
        manifest["zip_size_bytes"] = zip_asset.stat().st_size
        manifest["zip_sha256"] = _sha256(zip_asset)

    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(str(output.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
