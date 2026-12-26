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
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "localization" / "media-tools.json"
PLATFORMS = ("windows-x64", "linux-amd64", "linux-arm64")
TOOLS = ("ffmpeg", "ffprobe", "yt-dlp")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SOURCE_PREFIXES = ("https://github.com/", "https://www.gyan.dev/ffmpeg/")


def _source_allowed(platform: str, tool: str, source: str, correspondence: bool = False) -> bool:
    if source.startswith(SOURCE_PREFIXES):
        return True
    if (
        platform in ("linux-amd64", "linux-arm64")
        and tool in ("ffmpeg", "ffprobe")
        and source.startswith("https://packages.debian.org/")
    ):
        arch = platform.removeprefix("linux-")
        return "/trixie/" in source and f"/{arch}/" in source and "ffmpeg" in source
    return False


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
            if entry.get("status") == "verified-from-archive":
                for key in ("version", "source", "archive_member", "license", "source_correspondence"):
                    if not entry.get(key):
                        issues.append(f"{platform}/{tool}: missing {key}")
                source = entry.get("source")
                if source and not _source_allowed(platform, tool, str(source), correspondence=True):
                    issues.append(f"{platform}/{tool}: untrusted source")
                continue
            for key in ("version", "source", "sha256", "license", "source_correspondence"):
                if not entry.get(key):
                    issues.append(f"{platform}/{tool}: missing {key}")
            source = entry.get("source")
            if source and not _source_allowed(platform, tool, str(source)):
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


def _gpg(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    gpg = shutil.which("gpg")
    if not gpg:
        raise MediaToolError("gpg is required for yt-dlp checksum signature verification")
    gpg_home = "." if os.name == "nt" else str(home)
    return subprocess.run(
        [gpg, "--homedir", gpg_home, "--batch", "--no-tty", *args],
        cwd=str(home),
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


def _safe_zip_files(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    files: dict[str, zipfile.ZipInfo] = {}
    seen: set[str] = set()
    for info in archive.infolist():
        normalized = info.filename.replace("\\", "/")
        path = PurePosixPath(normalized)
        if path.is_absolute() or any(part in ("", "..") for part in path.parts):
            raise MediaToolError(f"unsafe archive path: {info.filename}")
        if path.parts and ":" in path.parts[0]:
            raise MediaToolError(f"absolute archive path: {info.filename}")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise MediaToolError(f"symlink archive member: {info.filename}")
        if info.is_dir():
            continue
        key = path.as_posix().lower()
        if key in seen:
            raise MediaToolError(f"duplicate archive member: {info.filename}")
        seen.add(key)
        files[path.as_posix()] = info
    return files


def _unique_tool_member(files: dict[str, zipfile.ZipInfo], name: str) -> str:
    matches = [
        member
        for member in files
        if PurePosixPath(member).name.lower() == name.lower()
        and len(PurePosixPath(member).parts) >= 2
        and PurePosixPath(member).parts[-2].lower() == "bin"
    ]
    if len(matches) != 1:
        raise MediaToolError(f"archive must contain exactly one bin/{name}")
    return matches[0]


def verify_windows_ffmpeg_inputs(
    input_dir: Path, manifest: dict | None = None
) -> tuple[Path, Path, str, str]:
    """Verify the pinned Gyan archive and extract only ffmpeg/ffprobe."""
    manifest = load_manifest() if manifest is None else manifest
    issues = validate_manifest(manifest)
    if issues:
        raise MediaToolError("; ".join(issues))
    archive_meta = manifest["platforms"]["windows-x64"].get("archive")
    if not isinstance(archive_meta, dict):
        raise MediaToolError("windows ffmpeg archive metadata missing")
    if not input_dir.is_absolute():
        raise MediaToolError("FFMPEG_INPUT_DIR must be an absolute path")
    archive_path = input_dir / str(archive_meta["filename"])
    if not archive_path.is_file():
        raise MediaToolError(f"missing ffmpeg archive: {archive_path.name}")
    if archive_path.stat().st_size != int(archive_meta["size"]):
        raise MediaToolError("ffmpeg archive size mismatch")
    if file_sha256(archive_path) != str(archive_meta["sha256"]).lower():
        raise MediaToolError("ffmpeg archive sha256 mismatch")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            files = _safe_zip_files(archive)
            ffmpeg_member = _unique_tool_member(files, "ffmpeg.exe")
            ffprobe_member = _unique_tool_member(files, "ffprobe.exe")
            ffmpeg_parent = PurePosixPath(ffmpeg_member).parent
            ffprobe_parent = PurePosixPath(ffprobe_member).parent
            if ffmpeg_parent != ffprobe_parent:
                raise MediaToolError("ffmpeg and ffprobe are not from the same release directory")
            extracted = input_dir / "extracted"
            if extracted.exists():
                shutil.rmtree(extracted)
            extracted.mkdir(parents=True)
            ffmpeg = extracted / "ffmpeg.exe"
            ffprobe = extracted / "ffprobe.exe"
            ffmpeg.write_bytes(archive.read(files[ffmpeg_member]))
            ffprobe.write_bytes(archive.read(files[ffprobe_member]))
            for member, info in files.items():
                path = PurePosixPath(member)
                if path.parent != ffmpeg_parent:
                    continue
                if path.name.lower() in {"license", "license.txt", "readme.txt"}:
                    (extracted / path.name).write_bytes(archive.read(info))
    except zipfile.BadZipFile as error:
        raise MediaToolError(f"invalid ffmpeg archive: {error}") from error
    if _pe_machine(ffmpeg) != 0x8664 or _pe_machine(ffprobe) != 0x8664:
        raise MediaToolError("ffmpeg/ffprobe are not x86_64 PE")
    return ffmpeg, ffprobe, file_sha256(ffmpeg), file_sha256(ffprobe)


def _valid_signing_keys(status_output: str) -> set[str]:
    keys: set[str] = set()
    for line in status_output.splitlines():
        if line.startswith("[GNUPG:] VALIDSIG "):
            fields = line.split()[2:]
            if fields:
                keys.add(fields[0].upper())
                if len(fields) > 1:
                    keys.add(fields[-1].upper())
    return keys


def _checksum_from_sums(text: str, asset_name: str) -> str | None:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == asset_name:
            return parts[0].lower()
    return None


def verify_windows_ytdlp_inputs(input_dir: Path) -> Path:
    """Verify the four workflow-fetched local inputs without any network access."""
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
    if not input_dir.is_absolute():
        raise MediaToolError("YTDLP_INPUT_DIR must be an absolute path")
    asset = input_dir / entry["asset_name"]
    sums = input_dir / "SHA2-256SUMS"
    signature = input_dir / "SHA2-256SUMS.sig"
    public_key = input_dir / "public.key"
    for path in (asset, sums, signature, public_key):
        if not path.is_file():
            raise MediaToolError(f"missing yt-dlp release input: {path.name}")
    expected_size = entry.get("size")
    if expected_size is not None and asset.stat().st_size != int(expected_size):
        raise MediaToolError(
            f"yt-dlp.exe size mismatch: expected {expected_size}, got {asset.stat().st_size}"
        )
    with tempfile.TemporaryDirectory(prefix="fluxdown-ytdlp-gnupg-") as temp_home:
        home = Path(temp_home)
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
        verified = _gpg(home, "--status-fd", "1", "--verify", str(signature), str(sums))
        if verified.returncode != 0:
            raise MediaToolError(
                f"yt-dlp checksum signature verification failed: {verified.stderr.strip()}"
            )
        if expected_fingerprint not in _valid_signing_keys(verified.stdout):
            raise MediaToolError(
                "yt-dlp checksum signature is not made by the pinned primary key"
            )
    signed_hash = _checksum_from_sums(
        sums.read_text(encoding="utf-8"), entry["asset_name"]
    )
    if signed_hash is None:
        raise MediaToolError("yt-dlp.exe missing from signed SHA2-256SUMS")
    if signed_hash != str(entry["sha256"]).lower():
        raise MediaToolError("signed yt-dlp.exe checksum differs from the pinned manifest")
    if file_sha256(asset) != signed_hash:
        raise MediaToolError("downloaded yt-dlp.exe checksum mismatch")
    if _pe_machine(asset) != 0x8664:
        raise MediaToolError("downloaded yt-dlp.exe is not x86_64 PE")
    version = subprocess.run(
        [str(asset), "--version"],
        env={**os.environ, "YTDLP_NO_PLUGINS": "1"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if version.returncode != 0 or version.stdout.strip() != entry["version"]:
        raise MediaToolError("yt-dlp.exe --version does not match the pinned version")
    return asset


def _elf_machine(path: Path) -> int:
    header = path.read_bytes()[:20]
    if len(header) < 20 or header[:4] != b"\x7fELF":
        raise MediaToolError(f"{path.name} is not an ELF file")
    return int.from_bytes(header[18:20], "little")


def verify_linux_ytdlp_inputs(input_dir: Path, arch: str) -> Path:
    platform = f"linux-{arch}"
    manifest = load_manifest()
    issues = validate_manifest(manifest)
    if issues:
        raise MediaToolError("; ".join(issues))
    entry = manifest["platforms"][platform]["yt-dlp"]
    if not input_dir.is_absolute():
        raise MediaToolError("YTDLP_LINUX_INPUT_DIR must be an absolute path")
    asset = input_dir / entry["asset_name"]
    sums = input_dir / "SHA2-256SUMS"
    signature = input_dir / "SHA2-256SUMS.sig"
    public_key = input_dir / "public.key"
    for path in (asset, sums, signature, public_key):
        if not path.is_file():
            raise MediaToolError(f"missing linux yt-dlp input: {path.name}")
    if asset.stat().st_size != int(entry["size"]):
        raise MediaToolError("linux yt-dlp size mismatch")
    with tempfile.TemporaryDirectory(prefix="fluxdown-ytdlp-gnupg-") as temp_home:
        home = Path(temp_home)
        if _gpg(home, "--import", str(public_key)).returncode != 0:
            raise MediaToolError("yt-dlp public key import failed")
        listed = _gpg(home, "--with-colons", "--fingerprint", "--list-keys")
        fingerprints = {
            line.split(":")[9].replace(" ", "").upper()
            for line in listed.stdout.splitlines()
            if line.startswith("fpr:")
        }
        expected = str(entry["public_key_fingerprint"]).upper()
        if expected not in fingerprints:
            raise MediaToolError("yt-dlp public key fingerprint mismatch")
        verified = _gpg(home, "--status-fd", "1", "--verify", str(signature), str(sums))
        if verified.returncode != 0 or expected not in _valid_signing_keys(verified.stdout):
            raise MediaToolError("yt-dlp signature is not from the pinned primary key")
    signed = _checksum_from_sums(sums.read_text(encoding="utf-8"), entry["asset_name"])
    if signed != str(entry["sha256"]).lower() or file_sha256(asset) != signed:
        raise MediaToolError("linux yt-dlp checksum mismatch")
    expected_machine = {"amd64": 0x3E, "arm64": 0xB7}.get(arch)
    if expected_machine is None or _elf_machine(asset) != expected_machine:
        raise MediaToolError("linux yt-dlp ELF architecture mismatch")
    return asset


def docker_consistency_issues(dockerfile_text: str, manifest: dict) -> list[str]:
    issues: list[str] = []
    lines = [
        line.strip()
        for line in dockerfile_text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    for arch in ("amd64", "arm64"):
        platform = f"linux-{arch}"
        record = manifest.get("platforms", {}).get(platform, {})
        archive = record.get("archive")
        if not isinstance(archive, dict):
            issues.append(f"{platform}: missing archive record")
            continue
        if archive.get("package") != "ffmpeg" or archive.get("architecture") != arch:
            issues.append(f"{platform}: archive package/architecture mismatch")
        expected_name = f"ffmpeg_{str(archive.get('version', '')).split(':', 1)[-1]}_{arch}.deb"
        if archive.get("filename") != expected_name:
            issues.append(f"{platform}: archive filename/version/arch mismatch")
        if not re.fullmatch(r"[0-9a-f]{64}", str(archive.get("sha256", ""))):
            issues.append(f"{platform}: invalid archive sha256")
        branch = [
            line
            for line in lines
            if re.match(rf"^{re.escape(arch)}\)\s+deb_arch=", line)
        ]
        if len(branch) != 1:
            issues.append(f"{platform}: expected exactly one Dockerfile arch branch")
            continue
        match = re.fullmatch(
            rf"{re.escape(arch)}\)\s+deb_arch=([a-z0-9]+);"
            r"\s+expected_sha=([0-9a-f]{64});"
            r"\s+expected_size=(\d+)\s*;;\s*\\?",
            branch[0],
        )
        if not match:
            issues.append(f"{platform}: malformed Dockerfile arch branch")
            continue
        if match.group(1) != arch or match.group(2) != archive.get("sha256"):
            issues.append(f"{platform}: Dockerfile deb_arch or sha256 mismatch")
        if int(match.group(3)) != int(archive.get("size", -1)):
            issues.append(f"{platform}: Dockerfile expected_size mismatch")
        for tool in ("ffmpeg", "ffprobe"):
            entry = record.get(tool, {})
            member = entry.get("archive_member")
            if member not in ("usr/bin/ffmpeg", "usr/bin/ffprobe") or entry.get("version") != archive.get("version"):
                issues.append(f"{platform}/{tool}: archive member/version mismatch")
            if not any(f"cmp /tmp/ffmpeg-extracted/{member} /{member}" in line for line in lines):
                issues.append(f"{platform}/{tool}: Dockerfile missing member comparison")
    package_versions = {
        match.group(1)
        for line in lines
        if (match := re.search(r'apt-get download "ffmpeg=([^"]+)"', line))
    }
    if package_versions != {"7:7.1.6-0+deb13u1"}:
        issues.append("Dockerfile must pin exactly ffmpeg=7:7.1.6-0+deb13u1")
    if not any('apt-get install -y --no-install-recommends "/tmp/$deb"' in line for line in lines):
        issues.append("Dockerfile must install the verified local absolute .deb")
    return issues


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_ffprobe_report(report: object) -> list[str]:
    issues: list[str] = []
    if not isinstance(report, dict):
        return ["ffprobe report is not an object"]
    streams = report.get("streams")
    if not isinstance(streams, list):
        return ["ffprobe streams missing or invalid"]
    video = sum(isinstance(stream, dict) and stream.get("codec_type") == "video" for stream in streams)
    audio = sum(isinstance(stream, dict) and stream.get("codec_type") == "audio" for stream in streams)
    if video != 1:
        issues.append(f"expected exactly one video stream, got {video}")
    if audio != 1:
        issues.append(f"expected exactly one audio stream, got {audio}")
    duration_raw = report.get("format", {}).get("duration") if isinstance(report.get("format"), dict) else None
    try:
        duration = float(duration_raw)
    except (TypeError, ValueError):
        issues.append("duration is not numeric")
    else:
        if not (duration > 0 and duration != float("inf")):
            issues.append("duration must be finite and positive")
    return issues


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

    def test_missing_inputs_fail_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(MediaToolError):
                verify_windows_ytdlp_inputs(Path(temp) / "missing")

    def test_signed_signer_and_checksum_are_bound_to_pinned_inputs(self) -> None:
        expected = "AC0CBBE6848D6A873464AF4E57CF65933B5A7581"
        good = f"[GNUPG:] VALIDSIG ABCDEF 1 2 3 4 5 6 7 8 {expected}"
        wrong = "[GNUPG:] VALIDSIG ABCDEF 1 2 3 4 5 6 7 8 FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
        self.assertIn(expected, _valid_signing_keys(good))
        self.assertNotIn(expected, _valid_signing_keys(wrong))
        sums = "a" * 64 + "  yt-dlp.exe\n" + "b" * 64 + "  other\n"
        self.assertEqual(_checksum_from_sums(sums, "yt-dlp.exe"), "a" * 64)
        self.assertNotEqual(_checksum_from_sums(sums, "yt-dlp.exe"), "b" * 64)

    def test_manifest_has_verified_windows_ytdlp_pin(self) -> None:
        manifest = load_manifest()
        self.assertEqual(validate_manifest(manifest), [])
        entry = manifest["platforms"]["windows-x64"]["yt-dlp"]
        self.assertEqual(entry["version"], "2026.12.12")
        self.assertEqual(entry["sha256"], "4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6")
        self.assertEqual(entry["size"], 23676803)
        self.assertEqual(
            entry["public_key_fingerprint"].upper(),
            "AC0CBBE6848D6A873464AF4E57CF65933B5A7581",
        )

    def pe_bytes(self, machine: int = 0x8664) -> bytes:
        data = bytearray(0x100)
        data[:2] = b"MZ"
        data[0x3C:0x40] = (0x80).to_bytes(4, "little")
        data[0x80:0x84] = b"PE\0\0"
        data[0x84:0x86] = machine.to_bytes(2, "little")
        return bytes(data)

    def write_zip(self, path: Path, members: dict[str, bytes]) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)

    def ffmpeg_manifest(self, archive: Path) -> dict:
        manifest = self.manifest(False)
        manifest["platforms"]["windows-x64"]["archive"] = {
            "filename": archive.name,
            "sha256": file_sha256(archive),
            "size": archive.stat().st_size,
        }
        for tool in ("ffmpeg", "ffprobe"):
            manifest["platforms"]["windows-x64"][tool].update(
                {
                    "status": "verified-from-archive",
                    "archive_member": f"bin/{tool}.exe",
                    "version": "9.1",
                    "source": "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
                    "license": "GPL-3.0-or-later",
                    "source_correspondence": "https://github.com/FFmpeg/FFmpeg/commit/74e4393595",
                }
            )
        return manifest

    def test_ffmpeg_archive_extracts_unique_tools_from_unicode_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fluxdown ffmpeg 测试 ") as temp:
            root = Path(temp)
            archive = root / "ffmpeg-9.1-essentials_build.zip"
            prefix = "ffmpeg-9.1-essentials_build"
            self.write_zip(
                archive,
                {
                    f"{prefix}/bin/ffmpeg.exe": self.pe_bytes(),
                    f"{prefix}/bin/ffprobe.exe": self.pe_bytes() + b"ffprobe",
                    f"{prefix}/bin/ffplay.exe": self.pe_bytes(),
                    f"{prefix}/LICENSE": b"GPL",
                },
            )
            ffmpeg, ffprobe, ffmpeg_sha, ffprobe_sha = verify_windows_ffmpeg_inputs(
                root, self.ffmpeg_manifest(archive)
            )
            self.assertTrue(ffmpeg.is_file())
            self.assertTrue(ffprobe.is_file())
            self.assertNotEqual(ffmpeg_sha, ffprobe_sha)
            self.assertEqual(ffmpeg_sha, file_sha256(ffmpeg))
            self.assertEqual(ffprobe_sha, file_sha256(ffprobe))
            self.assertFalse((root / "extracted" / "ffplay.exe").exists())

    def test_ffmpeg_archive_rejects_escape_duplicate_missing_and_wrong_arch(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bad_zip = root / "bad.zip"
            self.write_zip(bad_zip, {"../evil": b"x"})
            with self.assertRaises(MediaToolError):
                verify_windows_ffmpeg_inputs(root, self.ffmpeg_manifest(bad_zip))
            duplicate = root / "duplicate.zip"
            self.write_zip(
                duplicate,
                {
                    "a/bin/ffmpeg.exe": self.pe_bytes(),
                    "b/bin/ffmpeg.exe": self.pe_bytes(),
                    "a/bin/ffprobe.exe": self.pe_bytes(),
                },
            )
            with self.assertRaises(MediaToolError):
                verify_windows_ffmpeg_inputs(root, self.ffmpeg_manifest(duplicate))
            missing = root / "missing.zip"
            self.write_zip(missing, {"a/bin/ffmpeg.exe": self.pe_bytes()})
            with self.assertRaises(MediaToolError):
                verify_windows_ffmpeg_inputs(root, self.ffmpeg_manifest(missing))
            wrong_arch = root / "wrong.zip"
            self.write_zip(
                wrong_arch,
                {
                    "a/bin/ffmpeg.exe": self.pe_bytes(0x14C),
                    "a/bin/ffprobe.exe": self.pe_bytes(),
                },
            )
            with self.assertRaises(MediaToolError):
                verify_windows_ffmpeg_inputs(root, self.ffmpeg_manifest(wrong_arch))

    def test_dockerfile_pins_match_linux_manifest_archives(self) -> None:
        dockerfile = (ROOT / "docker" / "server.Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(docker_consistency_issues(dockerfile, load_manifest()), [])
        manifest = load_manifest()
        swapped = json.loads(json.dumps(manifest))
        amd64 = swapped["platforms"]["linux-amd64"]["archive"]["sha256"]
        arm64 = swapped["platforms"]["linux-arm64"]["archive"]["sha256"]
        swapped["platforms"]["linux-amd64"]["archive"]["sha256"] = arm64
        swapped["platforms"]["linux-arm64"]["archive"]["sha256"] = amd64
        self.assertTrue(docker_consistency_issues(dockerfile, swapped))
        for bad_sha in ("a" * 63, "a" * 65, "g" * 64, ""):
            bad = json.loads(json.dumps(manifest))
            bad["platforms"]["linux-amd64"]["archive"]["sha256"] = bad_sha
            self.assertTrue(docker_consistency_issues(dockerfile, bad))
        comment_only = dockerfile.replace(
            "expected_sha=163a972a27fd8d268f6ffbaceca82fd3be0bcb47b1150fbdd0377867862384b3",
            "expected_sha=0" * 0 + "expected_sha=0000000000000000000000000000000000000000000000000000000000000000",
        )
        self.assertTrue(docker_consistency_issues(comment_only, manifest))
        self.assertTrue(docker_consistency_issues(dockerfile + "\n# 163a972a27fd8d268f6ffbaceca82fd3be0bcb47b1150fbdd0377867862384b3", manifest) == [])

    def test_ffprobe_report_validation_rejects_empty_missing_and_bad_duration(self) -> None:
        good = {
            "streams": [
                {"codec_type": "video"},
                {"codec_type": "audio"},
            ],
            "format": {"duration": "1.000000"},
        }
        self.assertEqual(validate_ffprobe_report(good), [])
        self.assertTrue(validate_ffprobe_report({}))
        self.assertTrue(validate_ffprobe_report({"streams": [{"codec_type": "video"}], "format": {"duration": "1"}}))
        self.assertTrue(validate_ffprobe_report({"streams": good["streams"], "format": {"duration": "0"}}))
        self.assertTrue(validate_ffprobe_report({"streams": good["streams"], "format": {"duration": "nan"}}))
        self.assertTrue(validate_ffprobe_report({"streams": good["streams"], "format": {"duration": "inf"}}))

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
