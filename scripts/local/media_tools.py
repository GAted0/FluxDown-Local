#!/usr/bin/env python3
"""Validate and stage pinned local media tools without runtime downloading.

Entries remain unusable until a maintainer records a pinned version, official
https source, independent SHA-256, license and source correspondence. Staging
refuses atomically when any required tool for a platform is not verified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "localization" / "media-tools.json"
PLATFORMS = ("windows-x64", "linux-amd64", "linux-arm64")
TOOLS = ("ffmpeg", "ffprobe", "yt-dlp")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SOURCE_PREFIXES = ("https://github.com/", "https://www.gyan.dev/ffmpeg/")


class MediaToolError(ValueError):
    pass


def load_manifest(path: Path = DEFAULT_MANIFEST) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_manifest(manifest: dict) -> list[str]:
    issues: list[str] = []
    if manifest.get("schema") != 1:
        issues.append("manifest schema must be 1")
    platforms = manifest.get("platforms")
    if not isinstance(platforms, dict):
        return issues + ["manifest.platforms must be an object"]
    for platform in PLATFORMS:
        tools = platforms.get(platform)
        if not isinstance(tools, dict):
            issues.append(f"missing platform: {platform}")
            continue
        for tool in TOOLS:
            entry = tools.get(tool)
            if not isinstance(entry, dict):
                issues.append(f"missing tool: {platform}/{tool}")
                continue
            if entry.get("status") == "pending":
                continue
            for key in ("version", "source", "sha256", "license", "source_correspondence"):
                if not entry.get(key):
                    issues.append(f"{platform}/{tool}: missing {key}")
            source = entry.get("source")
            if source and not str(source).startswith(SOURCE_PREFIXES):
                issues.append(f"{platform}/{tool}: untrusted source")
            sha = entry.get("sha256")
            if sha and not SHA256_RE.fullmatch(str(sha)):
                issues.append(f"{platform}/{tool}: invalid sha256")
    return issues


def verified_tools(manifest: dict, platform: str) -> list[str]:
    tools = manifest.get("platforms", {}).get(platform, {})
    missing = []
    for tool in TOOLS:
        entry = tools.get(tool, {})
        if (
            entry.get("status") != "verified"
            or not entry.get("version")
            or not entry.get("source")
            or not SHA256_RE.fullmatch(str(entry.get("sha256", "")))
            or not entry.get("license")
            or not entry.get("source_correspondence")
        ):
            missing.append(tool)
    return missing


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stage_platform(manifest: dict, platform: str, source_dir: Path, dest_dir: Path) -> None:
    issues = validate_manifest(manifest)
    if issues:
        raise MediaToolError("; ".join(issues))
    missing = verified_tools(manifest, platform)
    if missing:
        raise MediaToolError(
            f"unverified media tools for {platform}: {', '.join(missing)}; refusing to stage"
        )
    tools = manifest["platforms"][platform]
    for tool in TOOLS:
        source = source_dir / tool
        if not source.is_file():
            raise MediaToolError(f"missing source file: {tool}")
        expected = tools[tool]["sha256"]
        if file_sha256(source) != expected:
            raise MediaToolError(f"sha256 mismatch: {tool}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    for tool in TOOLS:
        shutil.copy2(source_dir / tool, dest_dir / tool)


class MediaToolsTests(unittest.TestCase):
    def manifest(self, verified: bool) -> dict:
        entry = {
            "version": "test-1",
            "source": "https://github.com/example/release/tool",
            "sha256": "0" * 64 if verified else None,
            "license": "MIT",
            "source_correspondence": "https://github.com/example/release/tag",
            "status": "verified" if verified else "pending",
        }
        return {
            "schema": 1,
            "platforms": {
                platform: {tool: dict(entry) for tool in TOOLS} for platform in PLATFORMS
            },
        }

    def test_pending_tools_refuse_atomically(self) -> None:
        manifest = self.manifest(False)
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "src"
            dest = Path(temp) / "dest"
            source.mkdir()
            for tool in TOOLS:
                (source / tool).write_bytes(tool.encode())
            with self.assertRaises(MediaToolError):
                stage_platform(manifest, "linux-amd64", source, dest)
            self.assertFalse(dest.exists())

    def test_verified_tools_stage_only_with_matching_sha(self) -> None:
        manifest = self.manifest(True)
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "src"
            dest = Path(temp) / "dest"
            source.mkdir()
            for tool in TOOLS:
                content = tool.encode()
                (source / tool).write_bytes(content)
                manifest["platforms"]["linux-amd64"][tool]["sha256"] = hashlib.sha256(
                    content
                ).hexdigest()
            stage_platform(manifest, "linux-amd64", source, dest)
            self.assertEqual(
                sorted(path.name for path in dest.iterdir()), sorted(TOOLS)
            )
            (source / "ffmpeg").write_bytes(b"tampered")
            with self.assertRaises(MediaToolError):
                stage_platform(manifest, "linux-amd64", source, dest)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--platform")
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--dest-dir", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(MediaToolsTests)
        )
        return 0 if result.wasSuccessful() else 1
    manifest = load_manifest(args.manifest)
    issues = validate_manifest(manifest)
    if issues:
        print("\n".join(issues), file=sys.stderr)
        return 1
    if args.validate:
        pending = {
            platform: verified_tools(manifest, platform) for platform in PLATFORMS
        }
        print(json.dumps({"pending": pending}, ensure_ascii=False, sort_keys=True))
    if args.platform and args.source_dir and args.dest_dir:
        stage_platform(manifest, args.platform, args.source_dir, args.dest_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
