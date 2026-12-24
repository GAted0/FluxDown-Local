#!/usr/bin/env python3
"""Create the matching full-source artifact (git archive of HEAD) + report."""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common  # noqa: E402

ROOT = common.ROOT
REQUIRED_PATHS = [
    "Cargo.toml",
    "Cargo.lock",
    ".cargo/config.toml",
    "LICENSE",
    "localization/UPSTREAM.json",
    "localization/POLICY.md",
    "localization/WINDOWS-FILES.md",
    "docker/server.Dockerfile",
    ".dockerignore",
    "web/package.json",
    "web/bun.lock",
    "fluxDown/package.json",
    "fluxDown/package-lock.json",
    "native/nmh/src/main.rs",
    "native/agent/src/main.rs",
    "native/daemon/src/main.rs",
    "crates/app/src/main.rs",
    "assets/i18n/en.json",
    "assets/icon-packs/lucide.json",
    "website-v2/src/lib/gpui-theme",
    "scripts/local/version.py",
    "scripts/local/platform/build_windows_portable.py",
    "scripts/local/platform/build_docker.py",
    "scripts/local/platform/build_extension.py",
    "scripts/local/platform/make_source_bundle.py",
]


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "full"], required=True)
    parser.add_argument("--program-version", required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if (ROOT / ".gitmodules").exists():
        fail("git submodules are not supported; record and resolve the gap before packaging")
    attributes = ROOT / ".gitattributes"
    if attributes.is_file() and "filter=lfs" in attributes.read_text(encoding="utf-8", errors="replace"):
        fail("Git LFS is not allowed in the source bundle")
    staged = common.git_output("ls-files", "--stage")
    if any(line.startswith("160000 ") for line in staged.splitlines()):
        fail("gitlink/submodule entries found; not supported in source bundle")
    for rel in REQUIRED_PATHS:
        if not (ROOT / rel).exists():
            fail(f"required source/build input missing: {rel}")

    zip_name = f"FluxDown-{args.program_version}-source.zip"
    zip_path = out_dir / zip_name
    prefix = f"FluxDown-{args.program_version}-source/"
    common.run(
        ["git", "archive", "--format=zip", f"--prefix={prefix}", f"--output={zip_path}", "HEAD"]
    )
    if not zip_path.is_file() or zip_path.stat().st_size == 0:
        fail("git archive produced no source zip")
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    normalized = [name[len(prefix):] if name.startswith(prefix) else name for name in names]
    normalized_set = set(normalized)
    for rel in REQUIRED_PATHS:
        probe = rel + "/" if (ROOT / rel).is_dir() else rel
        if probe not in normalized_set and not any(n.startswith(probe) for n in normalized):
            fail(
                f"source archive is missing tracked input {rel}; commit build scripts and localization files "
                "before running Local Build"
            )
    forbidden_prefixes = ("target/", "node_modules/", ".git/", "portable_data/")
    for name in normalized:
        if any(name.startswith(prefix_) for prefix_ in forbidden_prefixes):
            fail(f"source archive contains forbidden path: {name}")
        base = name.rsplit("/", 1)[-1].lower()
        if base in {"flux_down.db", "agent-state.json", "daemon.token", "agent.token"}:
            fail(f"source archive contains state/credential-ish file: {name}")
    extra_lines = [
        f"- Source archive: `{zip_name}` (from `git archive HEAD`, prefix `{prefix}`)",
        f"- File count: {len([n for n in normalized if n and not n.endswith('/')])}",
        "- Submodules: none (`.gitmodules` absent, no gitlink entries).",
        "- Git LFS: none (`.gitattributes` has no filter=lfs).",
        "- Generated/required inputs verified present: assets/i18n, assets/icon-packs, gpui-theme, lockfiles, build scripts, Dockerfile.",
        "- Archive contains tracked HEAD only; untracked workspace files, target/, node_modules/, databases, caches and logs are not included.",
    ]
    common.write_build_report(
        out_dir / "BUILD-REPORT.md",
        platform="source",
        arch="all",
        mode=args.mode,
        program_version=args.program_version,
        release_tag=args.release_tag,
        extra_lines=extra_lines,
    )
    common.write_test_summary(out_dir / "TEST-SUMMARY.txt", args.mode)
    common.write_third_party_notices(out_dir / "THIRD-PARTY-NOTICES.md")
    common.write_checksums(out_dir)
    print("source bundle ready:", zip_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
