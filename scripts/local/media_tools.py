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
import subprocess
import sys
import tempfile
import unittest
import urllib.request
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


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "FluxDown-tool-verifier"})
    with urllib.request.urlopen(request, timeout=120) as response:
        with destination.open("wb") as stream:
            shutil.copyfileobj(response, stream)


def _gpg(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    gpg = shutil.which("gpg")
    if not gpg:
        raise MediaToolError("gpg is required for yt-dlp checksum signature verification")
    return subprocess.run(
        [gpg, "--homedir", str(home), "--batch", "--no-tty", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _pe_machine(path: Path) -> int:
    with path.open("rb") as stream:
        header = stream.read(0x1000)
    if len(header) < 0x40 or header[:2] != b"MZ":
        raise MediaToolError(f"{path.name} is not a PE file")
    offset = int.from_bytes(header[0x3C:0x40], "little")
    if offset + 6 > len(header) or header[offset : offset + 4] != b"PE\0\0":
        raise MediaToolError(f"{path.name} has no PE signature")
    return int.from_bytes(header[offset + 4 : offset + 6], "little")


def fetch_verified_windows_ytdlp(cache_dir: Path) -> Path:
    manifest = load_manifest()
    issues = validate_manifest(manifest)
    if issues:
        raise MediaToolError("; ".join(issues))
    entry = manifest["platforms"]["windows-x64"].get("yt-dlp", {})
    if entry.get("status") != "verified" or not SHA256_RE.fullmatch(str(entry.get("sha256", ""))):
        raise MediaToolError("windows x64 yt-dlp is not pinned and verified")
    for key in (
        "source",
        "checksums_url",
        "signature_url",
        "public_key_url",
        "public_key_fingerprint",
        "version",
        "asset_name",
    ):
        if not entry.get(key):
            raise MediaToolError(f"windows x64 yt-dlp missing {key}")
    cache_dir.mkdir(parents=True, exist_ok=True)
    asset = cache_dir / entry["asset_name"]
    sums = cache_dir / "SHA2-256SUMS"
    signature = cache_dir / "SHA2-256SUMS.sig"
    public_key = cache_dir / "public.key"
    _download(entry["source"], asset)
    _download(entry["checksums_url"], sums)
    _download(entry["signature_url"], signature)
    _download(entry["public_key_url"], public_key)
    expected_size = entry.get("size")
    if expected_size is not None and asset.stat().st_size != int(expected_size):
        raise MediaToolError(
            f"yt-dlp.exe size mismatch: expected {expected_size}, got {asset.stat().st_size}"
        )
    home = cache_dir / "gnupg"
    home.mkdir(mode=0o700, exist_ok=True)
    imported = _gpg(home, "--import", str(public_key))
    if imported.returncode != 0:
        raise MediaToolError(f"yt-dlp public key import failed: {imported.stderr.strip()}")
    listed = _gpg(home, "--with-colons", "--fingerprint", "--list-keys")
    fingerprints = {
        line.split(":")[9].replace(" ", "").upper()
        for line in listed.stdout.splitlines()
        if line.startswith("fpr:")
    }
    expected_fingerprint = str(entry["public_key_fingerprint"]).replace(" ", "").upper()
    if expected_fingerprint not in fingerprints:
        raise MediaToolError("yt-dlp public key fingerprint does not match the pinned key")
    verified = _gpg(home, "--verify", str(signature), str(sums))
    if verified.returncode != 0:
        raise MediaToolError(f"yt-dlp checksum signature verification failed: {verified.stderr.strip()}")
    signed_hash = None
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == entry["asset_name"]:
            signed_hash = parts[0].lower()
            break
    if signed_hash is None:
        raise MediaToolError("yt-dlp.exe missing from signed SHA2-256SUMS")
    if signed_hash != str(entry["sha256"]).lower():
        raise MediaToolError("signed yt-dlp.exe checksum differs from the pinned manifest")
    if file_sha256(asset) != signed_hash:
        raise MediaToolError("downloaded yt-dlp.exe checksum mismatch")
    if _pe_machine(asset) != 0x8664:
        raise MediaToolError("downloaded yt-dlp.exe is not x86_64 PE")
    return asset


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
