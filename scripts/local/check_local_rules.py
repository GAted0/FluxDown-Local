#!/usr/bin/env python3
"""Regression checks for localization rules that have landed so far.

These assertions must not be removed or weakened later; when a new official
baseline intentionally changes a protocol constant, update the expectation in
the same reviewed change.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_DOCS = [
    "localization/POLICY.md",
    "localization/UPSTREAM.json",
    "localization/BASELINE.md",
    "localization/WINDOWS-FILES.md",
    "localization/PROGRESS.md",
    "localization/UPDATE.md",
    "localization/CI.md",
    "localization/CONTRACTS.md",
]
REQUIRED_BUILD_FILES = [
    "scripts/local/platform/_common.py",
    "scripts/local/platform/build_windows_portable.py",
    "scripts/local/platform/build_docker.py",
    "scripts/local/verify_acceptance.py",
    "scripts/local/platform_build.py",
    "scripts/local/contracts/verify_contracts.py",
    "scripts/local/contracts/outbound_guard.py",
]
ALLOWED_WORKFLOWS = {"local-check.yml", "local-build.yml", "local-maint.yml"}
EXPECTED_PROTOCOL_VERSION = 36
EXPECTED_MIN_PROTOCOL_VERSION = 19
TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SECRET_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|"
    r"github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}"
)


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def read(rel: str) -> str:
    path = ROOT / rel
    if not path.is_file():
        fail(f"missing file: {rel}")
    return path.read_text(encoding="utf-8")


def main() -> int:
    for rel in REQUIRED_DOCS:
        read(rel)
    for rel in REQUIRED_BUILD_FILES:
        read(rel)

    upstream = json.loads(read("localization/UPSTREAM.json"))
    tag = upstream.get("tag")
    commit = upstream.get("commit")
    if not isinstance(tag, str) or not TAG_RE.match(tag) or "-local" in tag.lower():
        fail(f"UPSTREAM.json tag must be an original official tag without -local: {tag!r}")
    if not isinstance(commit, str) or not COMMIT_RE.match(commit):
        fail(f"UPSTREAM.json commit must be a 40-hex commit: {commit!r}")
    if (upstream.get("previous_tag") is None) != (upstream.get("previous_commit") is None):
        fail("UPSTREAM.json previous_tag / previous_commit must both be null or both set")

    workflow_dir = ROOT / ".github" / "workflows"
    actual = {p.name for p in workflow_dir.iterdir() if p.is_file()}
    if actual != ALLOWED_WORKFLOWS:
        fail(f"workflow whitelist mismatch: {sorted(actual)}")

    rpc = read("native/protocol/src/rpc.rs")
    for name, expected in [
        ("PROTOCOL_VERSION", EXPECTED_PROTOCOL_VERSION),
        ("MIN_PROTOCOL_VERSION", EXPECTED_MIN_PROTOCOL_VERSION),
    ]:
        match = re.search(rf"pub const {name}: u32 = ([0-9]+);", rpc)
        if not match or int(match.group(1)) != expected:
            fail(f"{name} must stay {expected} (localization must not change protocol version)")
    if 'option_env!("FLUXDOWN_APP_VERSION")' not in rpc:
        fail("APP_VERSION must read FLUXDOWN_APP_VERSION")
    if 'env!("CARGO_PKG_VERSION")' not in rpc:
        fail("APP_VERSION must keep the CARGO_PKG_VERSION fallback")

    win_ver = read("native/protocol/build/windows_version_info.rs")
    if "FLUXDOWN_APP_VERSION" not in win_ver:
        fail("windows_version_info.rs must read FLUXDOWN_APP_VERSION")

    engine_build = read("native/engine/build.rs")
    for token in [
        "cargo:rerun-if-env-changed=FLUXDOWN_APP_VERSION",
        "cargo:rustc-env=FLUXDOWN_APP_VERSION=",
    ]:
        if token not in engine_build:
            fail(f"native/engine/build.rs must keep {token!r}")
    dockerfile = read("docker/server.Dockerfile")
    for token in ["ARG FLUXDOWN_APP_VERSION", "ENV FLUXDOWN_APP_VERSION=$FLUXDOWN_APP_VERSION"]:
        if token not in dockerfile:
            fail(f"docker/server.Dockerfile missing {token!r}")

    local_build = read(".github/workflows/local-build.yml")
    for token in [
        "FLUXDOWN_APP_VERSION",
        "platform_build.py",
        "verify_acceptance.py",
        "version.py",
        "local-build-full-windows-x64-portable",
        "local-build-full-docker-amd64",
        "local-build-full-docker-arm64",
        "--mode full",
        "--arch",
        "GITHUB_STEP_SUMMARY",
        "acceptance-report.txt",
    ]:
        if token not in local_build:
            fail(f"local-build.yml must reference {token!r}")
    for forbidden in [
        "baseline",
        "local-build-meta",
        "local-build-${{ needs.resolve.outputs.mode }}",
        "build_extension.py",
        "make_source_bundle.py",
        "--platform extension",
        "local-build-full-extension",
        "local-build-full-source",
    ]:
        if forbidden in local_build:
            fail(f"local-build.yml must not retain old platform option/artifact {forbidden!r}")
    local_check = read(".github/workflows/local-check.yml")
    if "version.py" not in local_check:
        fail("local-check.yml must run scripts/local/version.py")
    build_windows = read("scripts/local/platform/build_windows_portable.py")
    for token in ("fluxdown_ui_app", "fluxdown_agent", "fluxdown_daemon", "local-portable"):
        if token not in build_windows:
            fail(f"build_windows_portable.py missing retained Windows target token {token!r}")
    if re.search(r'"-p"\s*,\s*"fluxdown_nmh"', build_windows):
        fail("build_windows_portable.py must not build fluxdown_nmh")
    platform_build = read("scripts/local/platform_build.py")
    for forbidden in ("build_extension.py", "make_source_bundle.py", "SOURCE_SCRIPT"):
        if forbidden in platform_build:
            fail(f"platform_build.py must not reference legacy entry {forbidden!r}")
    verify_acceptance = read("scripts/local/verify_acceptance.py")
    main_exes = re.search(r"MAIN_EXES\s*=\s*\[(.*?)\]", verify_acceptance, re.S)
    if main_exes is None or "fluxdown_nmh.exe" in main_exes.group(1):
        fail("verify_acceptance.py MAIN_EXES must exclude fluxdown_nmh.exe")
    windows_files = read("localization/WINDOWS-FILES.md")
    if "fluxdown_nmh.exe" in windows_files:
        fail("WINDOWS-FILES.md must not list fluxdown_nmh.exe as packaged")

    for wf in sorted(ALLOWED_WORKFLOWS):
        text = read(f".github/workflows/{wf}")
        for forbidden in ["FLUXDOWN_ANALYTICS_APP_KEY", "FLUXCLOUD_BASE_URL"]:
            if forbidden in text:
                fail(f"{wf} must not pass upstream cloud/analytics secrets ({forbidden})")

    for token in ["portable_data", "flux_down.db", "config", "agent.token", "daemon.token"]:
        if token not in windows_files:
            fail(f"WINDOWS-FILES.md is missing required entry {token!r}")

    for rel in REQUIRED_DOCS:
        text = read(rel)
        if SECRET_RE.search(text):
            fail(f"{rel} contains a high-confidence secret pattern")
        if re.search(r"[A-Za-z]:\\Users\\|[A-Za-z]:\\Projects\\", text):
            fail(f"{rel} contains a private absolute path")

    print(
        "OK  localization docs present; workflow whitelist; UPSTREAM.json valid; "
        f"protocol version {EXPECTED_PROTOCOL_VERSION}/{EXPECTED_MIN_PROTOCOL_VERSION}; "
        "FLUXDOWN_APP_VERSION wiring verified; no secrets/private paths"
    )
    print("landed localization rules regression passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
