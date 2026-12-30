#!/usr/bin/env python3
"""Call the P03 platform packaging scripts under a fail-closed contract.

P03 provides (all complete, runnable, no placeholders):
  scripts/local/platform/build_windows_portable.py
  scripts/local/platform/build_docker.py
  scripts/local/verify_acceptance.py

Common CLI contract for each retained platform script:
  --mode full
  --program-version <version>   (<official>-local)
  --release-tag <tag>           (<official tag>-local)
  --out-dir <dir>               (write artifacts only under this directory)
  --arch <amd64|arm64>          (docker only; native runner for that arch)
Environment also carries FLUXDOWN_APP_VERSION=<program-version>.

Expected artifacts (verified by scripts/local/verify_acceptance.py):
  windows   -> <out>/FluxDown-<program_version>-windows-x64-portable.zip + reports/checksums
  docker    -> <out>/image.tar, compose.yaml, README.md, image-info.json + reports/checksums

Only the retained local products are selectable: Windows x64 portable and
Linux Docker amd64/arm64. Legacy non-retained scripts stay in the tree for
upstream merging but are not invoked by this local entrypoint.

If P03 scripts are missing, --preflight (and the build) fails explicitly.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLATFORM_SCRIPTS = {
    "windows": "scripts/local/platform/build_windows_portable.py",
    "docker": "scripts/local/platform/build_docker.py",
}
VER_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,63}$")


def fail(message: str, code: int = 1) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return code


def expected_versions(mode: str) -> tuple[str, str]:
    data = json.loads((ROOT / "localization" / "UPSTREAM.json").read_text(encoding="utf-8"))
    tag = data["tag"]
    official = tag[1:]
    if mode == "full":
        return f"{official}-local", f"{tag}-local"
    raise ValueError(f"unsupported local build mode: {mode}")


def preflight() -> int:
    required = [
        *PLATFORM_SCRIPTS.values(),
        "scripts/local/verify_acceptance.py",
    ]
    missing = [path for path in required if not (ROOT / path).is_file()]
    if missing:
        print("P03 platform packaging/acceptance is not landed yet; missing:", file=sys.stderr)
        for path in missing:
            print(f"  - {path}", file=sys.stderr)
        print(
            "full builds must fail closed until these scripts exist. "
            "See localization/CI.md for the exact input/output contract.",
            file=sys.stderr,
        )
        return 1
    print("P03 platform contract present: " + ", ".join(sorted(PLATFORM_SCRIPTS.values())))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--platform", choices=["windows", "docker"], default="windows")
    parser.add_argument("--mode", choices=["full"], default="full")
    parser.add_argument("--program-version")
    parser.add_argument("--release-tag")
    parser.add_argument("--out-dir")
    parser.add_argument("--arch", choices=["amd64", "arm64"])
    parser.add_argument("--emulated", action="store_true")
    args = parser.parse_args()

    if args.preflight:
        return preflight()
    for value, label in [
        (args.program_version, "--program-version"),
        (args.release_tag, "--release-tag"),
        (args.out_dir, "--out-dir"),
    ]:
        if not value:
            return fail(f"{label} is required")
    if not VER_RE.match(args.program_version) or not VER_RE.match(args.release_tag):
        return fail("program-version / release-tag contain unsupported characters")
    try:
        want_program, want_tag = expected_versions(args.mode)
    except ValueError as error:
        return fail(str(error))
    if args.program_version != want_program or args.release_tag != want_tag:
        return fail(
            f"version mismatch for mode={args.mode}: got {args.program_version}/{args.release_tag}, "
            f"expected {want_program}/{want_tag}"
        )
    script = ROOT / PLATFORM_SCRIPTS[args.platform]
    if not script.is_file():
        return fail(
            f"P03 platform script missing: {PLATFORM_SCRIPTS[args.platform]} "
            "(full builds fail closed; see localization/CI.md)",
            code=2,
        )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.platform == "docker" and not args.arch:
        return fail("--arch amd64|arm64 is required for --platform docker")
    env = dict(os.environ)
    env["FLUXDOWN_APP_VERSION"] = args.program_version
    env["LOCAL_MODE"] = args.mode
    env["LOCAL_RELEASE_TAG"] = args.release_tag
    command = [
        sys.executable,
        str(script),
        "--mode",
        args.mode,
        "--program-version",
        args.program_version,
        "--release-tag",
        args.release_tag,
        "--out-dir",
        str(out_dir),
    ]
    if args.platform == "docker":
        command.extend(["--arch", args.arch])
        if args.emulated:
            command.append("--emulated")
    print("running:", " ".join(command))
    result = subprocess.run(command, cwd=str(ROOT), env=env)
    if result.returncode != 0:
        return fail(
            f"platform script {PLATFORM_SCRIPTS[args.platform]} failed with {result.returncode}"
        )
    produced = [p for p in out_dir.rglob("*") if p.is_file()]
    if not produced:
        return fail(f"platform script produced no files under {out_dir}")
    print(f"platform {args.platform} produced {len(produced)} file(s) under {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
