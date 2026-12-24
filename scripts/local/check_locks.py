#!/usr/bin/env python3
"""Static lockfile consistency audit (no dependency resolution, no network).

- Cargo.lock package sources are crates.io or the exact pinned git sources
  declared in the root Cargo.toml [patch] section;
- every workspace member manifest is represented in Cargo.lock;
- all known JS lockfiles are present.
Actual `--locked`/frozen installs are verified by cargo/npm/bun steps.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"
JS_LOCKFILES = [
    "web/bun.lock",
    "fluxDown/package-lock.json",
    "scripts/bun.lock",
    "packages/plugin-sdk/bun.lock",
]


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> int:
    cargo_toml_path = ROOT / "Cargo.toml"
    cargo_lock_path = ROOT / "Cargo.lock"
    if not cargo_toml_path.is_file() or not cargo_lock_path.is_file():
        fail("Cargo.toml or Cargo.lock is missing")
    manifest = tomllib.loads(cargo_toml_path.read_text(encoding="utf-8"))
    lock = tomllib.loads(cargo_lock_path.read_text(encoding="utf-8"))
    packages = lock.get("package") or []
    lock_set = {(p.get("name"), p.get("version")) for p in packages}

    allowed_git: set[str] = set()
    patch = manifest.get("patch") or {}
    for source_name, entries in patch.items():
        if not isinstance(entries, dict):
            continue
        for crate, spec in entries.items():
            if isinstance(spec, dict) and "git" in spec and "rev" in spec:
                allowed_git.add(f"git+{spec['git']}?rev={spec['rev']}#{spec['rev']}")

    sources = [p.get("source") for p in packages if p.get("source")]
    bad = sorted(
        {s for s in sources if s != CRATES_IO and s not in allowed_git}
    )
    if bad:
        fail(f"Cargo.lock has non-allowlisted sources: {bad}")
    git_used = sorted({s for s in sources if s.startswith("git+")})
    if set(git_used) != allowed_git:
        fail(f"Cargo.lock git sources {git_used} != Cargo.toml [patch] {sorted(allowed_git)}")

    members = (manifest.get("workspace") or {}).get("members") or []
    if not members:
        fail("Cargo.toml workspace.members is empty")
    member_count = 0
    for pattern in members:
        glob_pattern = pattern if pattern.endswith("Cargo.toml") else f"{pattern}/Cargo.toml"
        for path in sorted(ROOT.glob(glob_pattern)):
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            pkg = data.get("package") or {}
            name, version = pkg.get("name"), pkg.get("version")
            if not name or not version:
                fail(f"{path.relative_to(ROOT)} has no [package] name/version")
            if (name, version) not in lock_set:
                fail(f"workspace member {name} {version} is missing from Cargo.lock")
            member_count += 1
    if member_count == 0:
        fail("no workspace member manifests found")

    for lockfile in JS_LOCKFILES:
        if not (ROOT / lockfile).is_file():
            fail(f"missing JS lockfile: {lockfile}")

    print(
        f"OK  Cargo.lock: {len(packages)} packages, crates.io={sources.count(CRATES_IO)}, "
        f"git={len(git_used)}, workspace_members_checked={member_count}"
    )
    print("lockfile consistency audit passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
