#!/usr/bin/env python3
"""Final acceptance checks for local-build artifacts (fail closed).

Expected layout under --out-dir:
  windows/   FluxDown-<program_version>-windows-x64-portable.zip + SHA256SUMS.txt + reports
  docker/amd64/ image.tar, compose.yaml, README.md, image-info.json + reports
  docker/arm64/ image.tar, compose.yaml, README.md, image-info.json + reports
  extension/ FluxDown-<program_version>-{chrome,firefox}.zip + SHA256SUMS.txt + reports
  source/    FluxDown-<program_version>-source.zip + SHA256SUMS.txt + reports
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VER_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,63}$")
NUMERIC_RE = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}$")
SHA_LINE = re.compile(r"^([0-9a-f]{64})  (.+)$")
MAIN_EXES = [
    "fluxdown-desktop.exe",
    "fluxdown-agent.exe",
    "fluxdownd.exe",
]
WINDOWS_REQUIRED = [
    *MAIN_EXES,
    "flux_down.exe",
    "msvcp140.dll",
    "vcruntime140.dll",
    "portable",
    "WINDOWS-FILES.md",
    "LICENSE",
    "THIRD-PARTY-NOTICES.md",
    "bin/yt-dlp.exe",
    "bin/ffmpeg.exe",
    "bin/ffprobe.exe",
]
EVIDENCE = ["SHA256SUMS.txt", "BUILD-REPORT.md", "TEST-SUMMARY.txt", "THIRD-PARTY-NOTICES.md"]
FORBIDDEN_ARCHIVE_SUFFIXES = {".msi", ".msix", ".msixbundle", ".appx", ".appxbundle"}
SOURCE_REQUIRED = [
    "Cargo.toml",
    "Cargo.lock",
    "LICENSE",
    "localization/UPSTREAM.json",
    "localization/WINDOWS-FILES.md",
    "docker/server.Dockerfile",
    "web/package.json",
    "fluxDown/package.json",
    "scripts/local/version.py",
    "scripts/local/platform/build_windows_portable.py",
    "scripts/local/platform/build_docker.py",
    "scripts/local/platform/build_extension.py",
    "scripts/local/platform/make_source_bundle.py",
]


def windows_archive_member_issues(names: set[str]) -> list[str]:
    return [
        f"windows: extension Native Messaging Host must not be packaged: {name}"
        for name in sorted(names)
        if name.rsplit("/", 1)[-1].lower().endswith("_nmh.exe")
    ]


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.failed = False

    def ok(self, message: str) -> None:
        self.lines.append(f"PASS {message}")
        print(f"PASS {message}")

    def bad(self, message: str) -> None:
        self.lines.append(f"FAIL {message}")
        self.failed = True
        print(f"FAIL {message}", file=sys.stderr)


def restore_events(report: Report) -> bool:
    """Return True when no failure has occurred yet."""
    return not report.failed


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_checksums(directory: Path, required: list[str], report: Report) -> None:
    sums = directory / "SHA256SUMS.txt"
    if not sums.is_file():
        report.bad(f"{directory.name}: SHA256SUMS.txt is missing")
        return
    listed: dict[str, str] = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        match = SHA_LINE.match(line.strip())
        if not match:
            report.bad(f"{directory.name}: malformed SHA256SUMS line: {line!r}")
            continue
        listed[match.group(2)] = match.group(1)
    for name in required:
        if name not in listed:
            report.bad(f"{directory.name}: SHA256SUMS.txt is missing {name}")
    for name, expected in listed.items():
        path = directory / name
        if not path.is_file():
            report.bad(f"{directory.name}: SHA256SUMS.txt references missing {name}")
        elif sha256_file(path) != expected:
            report.bad(f"{directory.name}: sha256 mismatch for {name}")
    actual = {
        p.relative_to(directory).as_posix()
        for p in directory.rglob("*")
        if p.is_file() and p.name != "SHA256SUMS.txt"
    }
    if set(listed) != actual:
        report.bad(
            f"{directory.name}: SHA256SUMS coverage mismatch extra={sorted(actual - set(listed))} "
            f"missing={sorted(set(listed) - actual)}"
        )


def check_report(path: Path, report: Report, required: list[str], label: str) -> None:
    if not path.is_file():
        report.bad(f"{label}: {path.name} is missing")
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    for token in required:
        if token not in text:
            report.bad(f"{label}: {path.name} missing {token!r}")


def pe_machine(path: Path) -> int | None:
    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[offset : offset + 4] != b"PE\0\0":
        return None
    return struct.unpack_from("<H", data, offset + 4)[0]


WINDOWS_MEDIA_TOOLS = {
    "ffmpeg": ("bin/ffmpeg.exe", "9.1", "GyanD/codexffmpeg 9.1"),
    "ffprobe": ("bin/ffprobe.exe", "9.1", "GyanD/codexffmpeg 9.1"),
    "yt-dlp": ("bin/yt-dlp.exe", "2026.12.12", "yt-dlp/yt-dlp 2026.12.12"),
}


def windows_media_report_issues(report: object, zip_path: Path, expected_sha: str) -> list[str]:
    issues: list[str] = []
    if not isinstance(report, dict):
        return ["windows: media-report must be an object"]
    if expected_sha and report.get("source_sha") != expected_sha:
        issues.append("windows: media-report source_sha mismatch")
    if not zip_path.is_file() or report.get("archive_sha256") != sha256_file(zip_path):
        issues.append("windows: media-report archive_sha256 mismatch")
    tools = report.get("tools")
    if not isinstance(tools, list):
        return issues + ["windows: media-report tools must be an array"]
    names = [item.get("name") for item in tools if isinstance(item, dict)]
    if len(tools) != 3 or len(set(names)) != 3 or set(names) != set(WINDOWS_MEDIA_TOOLS):
        issues.append("windows: media-report must contain exactly ffmpeg, ffprobe and yt-dlp")
        return issues
    try:
        with zipfile.ZipFile(zip_path) as zf:
            members = set(zf.namelist())
            for item in tools:
                name = item["name"]
                path, version, source = WINDOWS_MEDIA_TOOLS[name]
                if item.get("path") != path:
                    issues.append(f"windows: media-report tool path mismatch for {name}")
                if item.get("version") != version or item.get("source") != source or item.get("architecture") != "x64":
                    issues.append(f"windows: media-report provenance mismatch for {name}")
                sha = item.get("sha256")
                if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
                    issues.append(f"windows: media-report sha256 invalid for {name}")
                elif path not in members:
                    issues.append(f"windows: ZIP missing {path}")
                else:
                    actual = hashlib.sha256(zf.read(path)).hexdigest()
                    if actual != sha:
                        issues.append(f"windows: media-report hash mismatch for {name}")
    except (OSError, zipfile.BadZipFile) as error:
        issues.append(f"windows: cannot read media ZIP: {error}")
    return issues


def check_windows(out: Path, program_version: str, mode: str, upstream: dict, report: Report) -> None:
    directory = out / "windows"
    if not directory.is_dir():
        report.bad("windows artifact directory is missing")
        return
    before = report.failed
    expected = f"FluxDown-{program_version}-windows-x64-portable.zip"
    files = sorted(p for p in directory.iterdir() if p.is_file())
    zips = [p for p in files if p.suffix.lower() == ".zip"]
    if [p.name for p in zips] != [expected]:
        report.bad(f"windows: expected only {expected}, got {[p.name for p in zips]}")
    for path in files:
        name = path.name.lower()
        if path.suffix.lower() == ".exe":
            report.bad(f"windows: installer executable artifact is not allowed: {path.name}")
        if path.suffix.lower() in FORBIDDEN_ARCHIVE_SUFFIXES:
            report.bad(f"windows: forbidden installer/package artifact {path.name}")
        if any(word in name for word in ("setup", "unins", "uninstall")):
            report.bad(f"windows: forbidden installer-like artifact name {path.name}")
        if path.suffix.lower() not in {".zip", ".json", ".txt", ".md", ".sha256", ".log"}:
            report.bad(f"windows: unexpected artifact {path.name}")
    for evidence in EVIDENCE:
        if not (directory / evidence).is_file():
            report.bad(f"windows: missing evidence file {evidence}")
    media_report_path = directory / "media-report.json"
    if mode == "full" and not media_report_path.is_file():
        report.bad("windows: missing media-report.json")
    if media_report_path.is_file():
        try:
            media_report = json.loads(media_report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            report.bad(f"windows: invalid media-report.json: {error}")
            media_report = {}
        expected_sha = expected_source_sha()
        if zips and zips[0].is_file():
            for issue in windows_media_report_issues(media_report, zips[0], expected_sha):
                report.bad(issue)
    if zips:
        archive = zips[0]
        if archive.is_file():
            try:
                with zipfile.ZipFile(archive) as zf:
                    infos = {info.filename.lstrip("./"): info for info in zf.infolist() if not info.is_dir()}
                    names = set(infos)
                    for name in WINDOWS_REQUIRED:
                        if name not in names:
                            report.bad(f"windows: ZIP is missing {name}")
                    if not any(n.startswith("msvcp140") and n.endswith(".dll") for n in names):
                        report.bad("windows: no msvcp140*.dll in ZIP")
                    if not any(n.startswith("vcruntime140") and n.endswith(".dll") for n in names):
                        report.bad("windows: no vcruntime140*.dll in ZIP")
                    if "portable" in infos and infos["portable"].file_size != 0:
                        report.bad("windows: portable marker must be zero-byte")
                    for required_doc in ["WINDOWS-FILES.md", "LICENSE", "THIRD-PARTY-NOTICES.md"]:
                        if required_doc in infos and infos[required_doc].file_size == 0:
                            report.bad(f"windows: {required_doc} must not be empty")
                    for name in names:
                        lowered = name.lower()
                        base = lowered.rsplit("/", 1)[-1]
                        if lowered.startswith("portable_data/"):
                            report.bad(f"windows: ZIP must not bundle user data: {name}")
                        if any(word in base for word in ("setup", "unins", "uninstall")):
                            report.bad(f"windows: ZIP contains installer/uninstaller: {name}")
                        if base.endswith(tuple(FORBIDDEN_ARCHIVE_SUFFIXES)):
                            report.bad(f"windows: ZIP contains forbidden package: {name}")
                        if base in {"flux_down.db", "agent-state.json"} or base.endswith(".db"):
                            report.bad(f"windows: ZIP contains user data: {name}")
                    for issue in windows_archive_member_issues(names):
                        report.bad(issue)
                    for exe in [*MAIN_EXES, "flux_down.exe"]:
                        if exe not in names:
                            continue
                        data = zf.read(exe)
                        if pe_machine_from_bytes(data) != 0x8664:
                            report.bad(f"windows: {exe} is not x86_64 PE")
                        if exe in MAIN_EXES and program_version.encode("utf-16le") not in data:
                            report.bad(f"windows: {exe} version resource lacks {program_version}")
                    if "bin/yt-dlp.exe" in names:
                        ytdlp = zf.read("bin/yt-dlp.exe")
                        if pe_machine_from_bytes(ytdlp) != 0x8664:
                            report.bad("windows: bin/yt-dlp.exe is not x86_64 PE")
                    for media_tool in ("bin/ffmpeg.exe", "bin/ffprobe.exe"):
                        if media_tool in names:
                            if pe_machine_from_bytes(zf.read(media_tool)) != 0x8664:
                                report.bad(f"windows: {media_tool} is not x86_64 PE")
            except zipfile.BadZipFile as error:
                report.bad(f"windows: invalid ZIP: {error}")
        verify_checksums(directory, [expected, "BUILD-REPORT.md", "TEST-SUMMARY.txt", "THIRD-PARTY-NOTICES.md"], report)
        check_report(
            directory / "BUILD-REPORT.md",
            report,
            [upstream["tag"], upstream["commit"], program_version, mode, "未签名"],
            "windows/BUILD-REPORT.md",
        )
        if mode == "baseline":
            check_report(directory / "BUILD-REPORT.md", report, ["原版对照"], "windows/BUILD-REPORT.md")
    if report.failed == before:
        report.ok("windows portable ZIP accepted: files, PE, version resources, checksums, reports")


def pe_machine_from_bytes(data: bytes) -> int | None:
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[offset : offset + 4] != b"PE\0\0":
        return None
    return struct.unpack_from("<H", data, offset + 4)[0]


def check_extension(out: Path, program_version: str, mode: str, upstream: dict, report: Report) -> None:
    directory = out / "extension"
    if not directory.is_dir():
        report.bad("extension artifact directory is missing")
        return
    before = report.failed
    official = program_version[:-6] if program_version.endswith("-local") else program_version
    expected = [
        f"FluxDown-{program_version}-chrome.zip",
        f"FluxDown-{program_version}-firefox.zip",
    ]
    files = sorted(p for p in directory.iterdir() if p.is_file())
    zips = [p for p in files if p.suffix.lower() == ".zip"]
    if sorted(p.name for p in zips) != sorted(expected):
        report.bad(f"extension: expected zips {expected}, got {[p.name for p in zips]}")
    for path in files:
        if path.suffix.lower() not in {".zip", ".json", ".txt", ".md", ".sha256", ".log"}:
            report.bad(f"extension: unexpected artifact {path.name}")
    for name in expected:
        path = directory / name
        if not path.is_file():
            continue
        try:
            with zipfile.ZipFile(path) as zf:
                manifests = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == "manifest.json"]
                if len(manifests) != 1:
                    report.bad(f"extension: {name} must contain exactly one manifest.json")
                    continue
                manifest = json.loads(zf.read(manifests[0]).decode("utf-8"))
        except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError) as error:
            report.bad(f"extension: cannot read {name}: {error}")
            continue
        version = str(manifest.get("version", ""))
        if "-local" in version or not NUMERIC_RE.match(version):
            report.bad(f"extension: {name} manifest version must stay numeric, got {version!r}")
        elif NUMERIC_RE.match(official) and not (version == official or version.startswith(official + ".")):
            report.bad(f"extension: {name} manifest version {version!r} does not keep official {official!r}")
    for evidence in EVIDENCE:
        if not (directory / evidence).is_file():
            report.bad(f"extension: missing evidence file {evidence}")
    verify_checksums(directory, [*expected, "BUILD-REPORT.md", "TEST-SUMMARY.txt", "THIRD-PARTY-NOTICES.md"], report)
    check_report(
        directory / "BUILD-REPORT.md",
        report,
        [upstream["tag"], upstream["commit"], program_version, mode, "未签名"],
        "extension/BUILD-REPORT.md",
    )
    if report.failed == before:
        report.ok("extension chrome/firefox packages accepted (numeric manifest, checksums, reports)")


def expected_source_sha(explicit: str | None = None) -> str:
    value = (explicit or os.environ.get("GITHUB_SHA", "")).strip()
    if not value:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False,
        )
        value = result.stdout.strip() if result.returncode == 0 else ""
    return value


def docker_info_issues(info: object, arch: str, mode: str, expected_sha: str) -> list[str]:
    if not isinstance(info, dict):
        return [f"docker/{arch}: image-info.json is not an object"]
    issues: list[str] = []
    expected_ref = f"fluxdown-server:{info.get('program_version', '')}"
    if info.get("arch") != arch or info.get("architecture") != arch:
        issues.append(f"docker/{arch}: architecture mismatch")
    if info.get("platform") != f"linux/{arch}":
        issues.append(f"docker/{arch}: platform mismatch")
    if info.get("os") != "linux":
        issues.append(f"docker/{arch}: os mismatch")
    if expected_sha and info.get("source_sha") != expected_sha:
        issues.append(f"docker/{arch}: source_sha mismatch")
    if mode == "full" and not re.fullmatch(r"[0-9a-f]{40}", str(info.get("source_sha", ""))):
        issues.append(f"docker/{arch}: source_sha invalid")
    if info.get("debian_id") != "debian" or info.get("debian_version_id") != "13" or info.get("debian_codename") != "trixie":
        issues.append(f"docker/{arch}: Debian 13 identity mismatch")
    if info.get("dpkg_architecture") != arch:
        issues.append(f"docker/{arch}: dpkg architecture mismatch")
    if info.get("ffmpeg_package_version") != "7:7.1.6-0+deb13u1":
        issues.append(f"docker/{arch}: ffmpeg package version mismatch")
    if not isinstance(info.get("image_id"), str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", info["image_id"]):
        issues.append(f"docker/{arch}: image_id invalid")
    for flag in ("loaded", "saved", "verified_agent_and_daemon"):
        if info.get(flag) is not True:
            issues.append(f"docker/{arch}: {flag} must be boolean true")
    if info.get("pushed") is not False:
        issues.append(f"docker/{arch}: pushed must be false")
    if info.get("image_ref") != expected_ref:
        issues.append(f"docker/{arch}: image_ref mismatch")
    if mode == "full":
        for flag in ("verified_service_and_volume", "verified_media_tools"):
            if info.get(flag) is not True:
                issues.append(f"docker/{arch}: {flag} must be boolean true")
        service = info.get("service_verification")
        if not isinstance(service, dict) or not all(service.get(key) is True for key in (
            "ready", "web", "unauthenticated_rejected", "authenticated_success", "volume_reused"
        )):
            issues.append(f"docker/{arch}: service_verification incomplete")
        media = info.get("media_verification")
        if not isinstance(media, dict):
            issues.append(f"docker/{arch}: media_verification missing")
        else:
            if not isinstance(media.get("tools"), dict) or set(media["tools"]) != {"ffmpeg", "ffprobe", "yt-dlp"}:
                issues.append(f"docker/{arch}: media tools missing")
            if not isinstance(media.get("media_probe"), dict) or media["media_probe"].get("valid") is not True:
                issues.append(f"docker/{arch}: media probe not valid")
            if media.get("ytdlp_loopback_parse") is not True:
                issues.append(f"docker/{arch}: yt-dlp loopback parse missing")
    return issues


def check_docker(out: Path, program_version: str, mode: str, upstream: dict, report: Report) -> None:
    before = report.failed
    image_ref = f"fluxdown-server:{program_version}"
    source_sha = expected_source_sha()
    tars: dict[str, str] = {}
    for arch in ["amd64", "arm64"]:
        directory = out / "docker" / arch
        if not directory.is_dir():
            report.bad(f"docker/{arch}: directory is missing")
            continue
        for name in [
            "image.tar",
            "compose.yaml",
            "README.md",
            "image-info.json",
            *EVIDENCE,
        ]:
            if not (directory / name).is_file():
                report.bad(f"docker/{arch}: missing {name}")
        info_path = directory / "image-info.json"
        if info_path.is_file():
            try:
                info = json.loads(info_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                report.bad(f"docker/{arch}: invalid image-info.json: {error}")
                info = {}
            if info.get("arch") != arch or info.get("architecture") != arch:
                report.bad(f"docker/{arch}: image arch mismatch {info.get('arch')}/{info.get('architecture')}")
            if info.get("os") != "linux":
                report.bad(f"docker/{arch}: os must be linux")
            if info.get("image_ref") != image_ref:
                report.bad(f"docker/{arch}: image_ref must be {image_ref}")
            if info.get("program_version") != program_version:
                report.bad(f"docker/{arch}: program_version mismatch")
            if info.get("loaded") is not True or info.get("saved") is not True or info.get("verified_agent_and_daemon") is not True:
                report.bad(f"docker/{arch}: loaded/saved/verified flags must be true")
            if mode == "full" and info.get("verified_service_and_volume") is not True:
                report.bad(f"docker/{arch}: full mode requires verified_service_and_volume")
            if mode == "full" and info.get("verified_media_tools") is not True:
                report.bad(f"docker/{arch}: full mode requires verified_media_tools")
            tar = directory / "image.tar"
            image_tar_sha = info.get("image_tar_sha256")
            if not tar.is_file() or tar.stat().st_size == 0:
                report.bad(f"docker/{arch}: image.tar is missing or empty")
            elif mode == "full":
                if not isinstance(image_tar_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", image_tar_sha):
                    report.bad(f"docker/{arch}: full mode requires image_tar_sha256")
                elif image_tar_sha != sha256_file(tar):
                    report.bad(f"docker/{arch}: image_tar_sha256 does not match image.tar")
            elif image_tar_sha is not None and image_tar_sha != sha256_file(tar):
                report.bad(f"docker/{arch}: image_tar_sha256 does not match image.tar")
            if info.get("pushed") is not False:
                report.bad(f"docker/{arch}: pushed must be false")
            if info.get("emulated") is True:
                check_report(directory / "BUILD-REPORT.md", report, ["模拟"], f"docker/{arch}/BUILD-REPORT.md")
            for issue in docker_info_issues(info, arch, mode, source_sha):
                report.bad(issue)
        compose_path = directory / "compose.yaml"
        if compose_path.is_file():
            compose = compose_path.read_text(encoding="utf-8")
            if f"image: {image_ref}" not in compose:
                report.bad(f"docker/{arch}: compose.yaml must reference image: {image_ref}")
            if re.search(r"^\s*build\s*:", compose, re.M):
                report.bad(f"docker/{arch}: compose.yaml must not contain build:")
            if "latest" in compose:
                report.bad(f"docker/{arch}: compose.yaml must not use latest")
        readme = directory / "README.md"
        if readme.is_file() and "docker load -i image.tar" not in readme.read_text(encoding="utf-8"):
            report.bad(f"docker/{arch}: README.md must document docker load")
        tar = directory / "image.tar"
        if tar.is_file():
            if tar.stat().st_size == 0:
                report.bad(f"docker/{arch}: image.tar is empty")
            tars[arch] = sha256_file(tar)
        verify_checksums(
            directory,
            ["image.tar", "compose.yaml", "README.md", "image-info.json", "BUILD-REPORT.md", "TEST-SUMMARY.txt", "THIRD-PARTY-NOTICES.md"],
            report,
        )
        check_report(
            directory / "BUILD-REPORT.md",
            report,
            [upstream["tag"], upstream["commit"], program_version, mode, "未签名"],
            f"docker/{arch}/BUILD-REPORT.md",
        )
        if mode == "baseline":
            check_report(directory / "BUILD-REPORT.md", report, ["原版对照"], f"docker/{arch}/BUILD-REPORT.md")
    if len(tars) == 2 and tars["amd64"] == tars["arm64"]:
        report.bad("docker: amd64 and arm64 image.tar are identical (cannot rename the same binary)")
    if report.failed == before:
        report.ok("docker amd64+arm64 artifacts accepted (image metadata, compose, checksums, reports)")


def check_source(out: Path, program_version: str, mode: str, upstream: dict, report: Report) -> None:
    directory = out / "source"
    before = report.failed
    if not directory.is_dir():
        report.bad("source artifact directory is missing")
        return
    expected = f"FluxDown-{program_version}-source.zip"
    for name in [expected, *EVIDENCE]:
        if not (directory / name).is_file():
            report.bad(f"source: missing {name}")
    zip_path = directory / expected
    if zip_path.is_file():
        try:
            with zipfile.ZipFile(zip_path) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile as error:
            report.bad(f"source: invalid zip: {error}")
            names = []
        norm = [n.split("/", 1)[1] if "/" in n else n for n in names]
        for rel in SOURCE_REQUIRED:
            if rel not in norm and not any(n.startswith(rel + "/") for n in norm):
                report.bad(f"source: archive missing {rel}")
        if not any(n.startswith("website-v2/src/lib/gpui-theme/") for n in norm):
            report.bad("source: archive missing website-v2/src/lib/gpui-theme")
        for name in norm:
            if name.startswith(("target/", "node_modules/", "portable_data/", ".git/")):
                report.bad(f"source: forbidden path in archive: {name}")
    verify_checksums(directory, [expected, "BUILD-REPORT.md", "TEST-SUMMARY.txt", "THIRD-PARTY-NOTICES.md"], report)
    check_report(
        directory / "BUILD-REPORT.md",
        report,
        [upstream["tag"], upstream["commit"], program_version, mode, "Submodules: none", "Git LFS: none"],
        "source/BUILD-REPORT.md",
    )
    if report.failed == before:
        report.ok("source bundle accepted (tracked HEAD, required inputs, checksums)")


def self_test() -> int:
    def good(arch: str) -> dict:
        info = {
            "arch": arch,
            "architecture": arch,
            "platform": f"linux/{arch}",
            "os": "linux",
            "source_sha": "a" * 40,
            "program_version": "0.6.14-local",
            "image_ref": "fluxdown-server:0.6.14-local",
            "image_id": "sha256:" + "b" * 64,
            "loaded": True,
            "saved": True,
            "pushed": False,
            "verified_agent_and_daemon": True,
            "verified_service_and_volume": True,
            "verified_media_tools": True,
            "debian_id": "debian",
            "debian_version_id": "13",
            "debian_codename": "trixie",
            "dpkg_architecture": arch,
            "ffmpeg_package_version": "7:7.1.6-0+deb13u1",
            "service_verification": {
                "ready": True,
                "web": True,
                "unauthenticated_rejected": True,
                "authenticated_success": True,
                "volume_reused": True,
            },
            "media_verification": {
                "tools": {"ffmpeg": {}, "ffprobe": {}, "yt-dlp": {}},
                "media_probe": {"valid": True},
                "ytdlp_loopback_parse": True,
            },
        }
        return info

    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "portable.zip"
        members = {
            "bin/ffmpeg.exe": b"ffmpeg-fixture",
            "bin/ffprobe.exe": b"ffprobe-fixture",
            "bin/yt-dlp.exe": b"ytdlp-fixture",
        }
        with zipfile.ZipFile(zpath, "w") as zf:
            for name, data in members.items():
                zf.writestr(name, data)
        report = {
            "source_sha": "a" * 40,
            "archive_sha256": sha256_file(zpath),
            "tools": [
                {
                    "name": name,
                    "path": f"bin/{name}.exe" if name != "yt-dlp" else "bin/yt-dlp.exe",
                    "version": "9.1" if name != "yt-dlp" else "2026.12.12",
                    "source": "GyanD/codexffmpeg 9.1" if name != "yt-dlp" else "yt-dlp/yt-dlp 2026.12.12",
                    "architecture": "x64",
                    "sha256": hashlib.sha256(members["bin/" + ("yt-dlp.exe" if name == "yt-dlp" else f"{name}.exe")]).hexdigest(),
                }
                for name in ("ffmpeg", "ffprobe", "yt-dlp")
            ],
        }
        assert windows_media_report_issues(report, zpath, "a" * 40) == []
        assert windows_archive_member_issues({"fluxdown_nmh.exe"})
        assert not windows_archive_member_issues(
            {"fluxdown-desktop.exe", "fluxdown-agent.exe", "fluxdownd.exe", "flux_down.exe"}
        )
        for mutate in ("missing", "duplicate", "path", "sha", "arch", "source", "archive"):
            bad = json.loads(json.dumps(report))
            if mutate == "missing":
                bad["tools"].pop()
            elif mutate == "duplicate":
                bad["tools"][1]["name"] = "ffmpeg"
            elif mutate == "path":
                bad["tools"][0]["path"], bad["tools"][1]["path"] = bad["tools"][1]["path"], bad["tools"][0]["path"]
            elif mutate == "sha":
                bad["tools"][0]["sha256"] = "0" * 64
            elif mutate == "arch":
                bad["tools"][0]["architecture"] = "arm64"
            elif mutate == "source":
                bad["tools"][2]["source"] = "unknown"
            else:
                bad["archive_sha256"] = "0" * 64
            assert windows_media_report_issues(bad, zpath, "a" * 40), mutate
        assert windows_media_report_issues(report, zpath, "b" * 40)
    assert docker_info_issues(good("amd64"), "amd64", "full", "a" * 40) == []
    cases = []
    missing = good("amd64")
    del missing["source_sha"]
    cases.append(missing)
    string_true = good("amd64")
    string_true["verified_media_tools"] = "true"
    cases.append(string_true)
    swapped = good("arm64")
    swapped["dpkg_architecture"] = "amd64"
    cases.append(swapped)
    wrong_sha = good("amd64")
    wrong_sha["source_sha"] = "c" * 40
    cases.append(wrong_sha)
    failed_service = good("amd64")
    failed_service["service_verification"]["ready"] = False
    cases.append(failed_service)
    missing_track = good("amd64")
    missing_track["media_verification"]["media_probe"]["valid"] = False
    cases.append(missing_track)
    for item in cases:
        assert docker_info_issues(item, "amd64", "full", "a" * 40), item
    print("verify_acceptance self-test passed")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["full", "baseline"])
    parser.add_argument("--program-version")
    parser.add_argument("--release-tag")
    parser.add_argument("--out-dir")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if not all((args.mode, args.program_version, args.release_tag, args.out_dir)):
        parser.error("mode, program-version, release-tag and out-dir are required")
    if not VER_RE.match(args.program_version) or not VER_RE.match(args.release_tag):
        print("ERROR: invalid version/tag", file=sys.stderr)
        return 1
    upstream = json.loads((ROOT / "localization" / "UPSTREAM.json").read_text(encoding="utf-8"))
    out = Path(args.out_dir)
    report = Report()
    report.ok(f"mode={args.mode} program_version={args.program_version} release_tag={args.release_tag}")
    if args.mode == "baseline":
        report.ok("原版对照（UPSTREAM BASELINE）：手动 baseline 构建，不是本地化成品，不作发布/PR 门槛")
    check_windows(out, args.program_version, args.mode, upstream, report)
    check_extension(out, args.program_version, args.mode, upstream, report)
    check_docker(out, args.program_version, args.mode, upstream, report)
    check_source(out, args.program_version, args.mode, upstream, report)
    report_path = out / "acceptance-report.txt"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report.lines) + "\n", encoding="utf-8")
    if report.failed:
        print("acceptance FAILED", file=sys.stderr)
        return 1
    print("acceptance passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
