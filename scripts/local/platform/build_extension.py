#!/usr/bin/env python3
"""Build Chromium and Firefox extension ZIPs from fluxDown/ (unsigned).

The extension manifest version stays the numeric official version (restricted
numeric fields keep the official number); only the archive file name uses the
local program version (`<official>-local`). No store upload or signing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common  # noqa: E402

ROOT = common.ROOT
EXT_DIR = ROOT / "fluxDown"


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def zip_dir(source: Path, target: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(p for p in source.rglob("*") if p.is_file()):
            arcname = path.relative_to(source).as_posix()
            info = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())


def verify_zip(path: Path, official_version: str) -> str:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if "manifest.json" not in names:
            fail(f"{path.name}: manifest.json must be at the zip root")
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    version = str(manifest.get("version", ""))
    if "-local" in version or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        fail(f"{path.name}: manifest version must stay numeric, got {version!r}")
    if version != official_version and not version.startswith(official_version + "."):
        fail(f"{path.name}: manifest version {version!r} does not keep official {official_version!r}")
    if manifest.get("manifest_version") != 3:
        fail(f"{path.name}: manifest_version must be 3")
    return version


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "full"], required=True)
    parser.add_argument("--program-version", required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    official_version = (
        args.program_version[:-6] if args.program_version.endswith("-local") else args.program_version
    )
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", official_version):
        fail(f"official numeric version expected, got {official_version!r}")
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    package_json = EXT_DIR / "package.json"
    if not package_json.is_file() or not (EXT_DIR / "package-lock.json").is_file():
        fail("fluxDown/package.json or package-lock.json missing")
    original_package = package_json.read_bytes()
    env = dict(os.environ)
    for forbidden in ["FLUXCLOUD_BASE_URL", "FLUXCLOUD_BASE_URL_SECRET", "FLUXDOWN_ANALYTICS_APP_KEY"]:
        env.pop(forbidden, None)
    env["GITHUB_ACTIONS"] = "true"
    env["WXT_HIDE_BUILTIN_RULES"] = "1"
    env["FLUXDOWN_APP_VERSION"] = args.program_version
    try:
        common.run(["npm", "ci"], cwd=EXT_DIR, env=env)
        text = original_package.decode("utf-8")
        rewritten, count = re.subn(
            r'("version"\s*:\s*")[^"]*(")', rf"\g<1>{official_version}\g<2>", text, count=1
        )
        if count != 1:
            fail("could not find top-level package.json version to rewrite")
        package_json.write_text(rewritten, encoding="utf-8")
        output_dir = EXT_DIR / ".output"
        if output_dir.exists():
            shutil.rmtree(output_dir)
        common.run(["npm", "run", "build"], cwd=EXT_DIR, env=env)
        common.run(["npm", "run", "build:firefox"], cwd=EXT_DIR, env=env)
        chrome_src = output_dir / "chrome-mv3"
        firefox_src = output_dir / "firefox-mv3"
        for directory in [chrome_src, firefox_src]:
            if not (directory / "manifest.json").is_file():
                fail(f"build output missing manifest.json: {directory}")
        chrome_zip = out_dir / f"FluxDown-{args.program_version}-chrome.zip"
        firefox_zip = out_dir / f"FluxDown-{args.program_version}-firefox.zip"
        zip_dir(chrome_src, chrome_zip)
        zip_dir(firefox_src, firefox_zip)
        chrome_version = verify_zip(chrome_zip, official_version)
        firefox_version = verify_zip(firefox_zip, official_version)
    finally:
        package_json.write_bytes(original_package)
    extra_lines = [
        f"- Archives: `{chrome_zip.name}`, `{firefox_zip.name}`",
        f"- Manifest version (numeric official): `{chrome_version}` / `{firefox_version}`",
        "- Build env: `GITHUB_ACTIONS=true`, `WXT_HIDE_BUILTIN_RULES=1`; package.json version temporarily set to the numeric official version and restored afterwards.",
        "- Packaging: zip contents at archive root (manifest.json at root) for browser inspection.",
        "- Signing/store: 未签名，未提交任何商店，不承诺可永久安装或自动更新。",
    ]
    common.write_build_report(
        out_dir / "BUILD-REPORT.md",
        platform="extension",
        arch="all",
        mode=args.mode,
        program_version=args.program_version,
        release_tag=args.release_tag,
        extra_lines=extra_lines,
    )
    common.write_test_summary(out_dir / "TEST-SUMMARY.txt", args.mode)
    common.write_third_party_notices(out_dir / "THIRD-PARTY-NOTICES.md")
    common.write_checksums(out_dir)
    print("extension packages ready:", chrome_zip, firefox_zip)
    return 0


if __name__ == "__main__":
    sys.exit(main())
