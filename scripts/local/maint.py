#!/usr/bin/env python3
"""Local Maintenance helper (runs only inside GitHub Actions).

Modes:
  lock      - minimally sync the real lockfiles (Cargo metadata resolve,
              bun lockfile-only, npm package-lock-only); no dependency upgrades.
  format    - cargo fmt --all; only .rs files may change.
  generated - regenerate OpenAPI into website-v2/public/openapi.json.

After running tools, every changed path is checked against the mode allowlist;
secrets and conflict markers are rejected. A binary-safe patch (including
untracked/new allowed files via `git add -A` + `git diff --cached --binary`),
base-sha.txt and a change summary are written to --out-dir. Nothing is pushed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
]
LOCK_ALLOWED = {
    "Cargo.lock",
    "web/bun.lock",
    "scripts/bun.lock",
    "packages/plugin-sdk/bun.lock",
    "fluxDown/package-lock.json",
}
GENERATED_ALLOWED = {"website-v2/public/openapi.json"}


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def run(command: list[str], cwd: Path = ROOT, capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=str(cwd),
        capture_output=capture,
        check=False,
    )


def git_bytes(*args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, check=False
    ).stdout


def changed_paths() -> list[str]:
    raw = git_bytes("status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries = raw.split(b"\0")
    paths: list[str] = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        status = entry[:2].decode("ascii", "replace")
        path = entry[3:].decode("utf-8", "replace")
        paths.append(path)
        if "R" in status or "C" in status:
            index += 1
    return sorted(set(paths))


def allowed(path: str, mode: str) -> bool:
    if mode == "lock":
        return path in LOCK_ALLOWED
    if mode == "format":
        return path.endswith(".rs")
    if mode == "generated":
        return path in GENERATED_ALLOWED
    return False


def scan_file(path: str) -> list[str]:
    problems: list[str] = []
    full = ROOT / path
    if not full.is_file() or full.stat().st_size > 2_000_000:
        return problems
    data = full.read_bytes()
    if b"\0" in data[:1024]:
        return problems
    text = data.decode("utf-8", "replace")
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            problems.append(f"{path}: high-confidence secret pattern")
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("<<<<<<< ") or line == "=======" or line.startswith(">>>>>>> "):
            problems.append(f"{path}:{number}: conflict marker")
    return problems


def run_tools(mode: str) -> bool:
    if mode == "lock":
        result = run(["cargo", "metadata", "--format-version", "1", "--no-deps"])
        if result.returncode != 0:
            fail("cargo metadata failed: " + result.stderr.decode("utf-8", "replace"))
            return False
        for directory in ["web", "scripts", "packages/plugin-sdk"]:
            if (ROOT / directory / "bun.lock").is_file():
                result = run(["bun", "install", "--lockfile-only"], cwd=ROOT / directory)
                if result.returncode != 0:
                    fail(f"bun lockfile-only failed in {directory}: " + result.stderr.decode("utf-8", "replace"))
                    return False
        result = run(
            [
                "npm",
                "install",
                "--package-lock-only",
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
            ],
            cwd=ROOT / "fluxDown",
        )
        if result.returncode != 0:
            fail("npm package-lock-only failed: " + result.stderr.decode("utf-8", "replace"))
            return False
        return True
    if mode == "format":
        result = run(["cargo", "fmt", "--all"])
        if result.returncode != 0:
            fail("cargo fmt failed: " + result.stderr.decode("utf-8", "replace"))
            return False
        return True
    if mode == "generated":
        result = run(
            ["cargo", "run", "--quiet", "--locked", "-p", "fluxdown_api", "--example", "gen_openapi"]
        )
        if result.returncode != 0:
            fail("gen_openapi failed: " + result.stderr.decode("utf-8", "replace"))
            return False
        payload = result.stdout
        try:
            json.loads(payload)
        except json.JSONDecodeError as error:
            fail(f"gen_openapi output is not JSON: {error}")
            return False
        target = ROOT / "website-v2" / "public" / "openapi.json"
        if not target.is_file() or target.read_bytes() != payload:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
        return True
    fail(f"unknown mode {mode}")
    return False


def write_patch_report(out_dir: Path, mode: str, base_sha: str, paths: list[str]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    if paths:
        run(["git", "-C", str(ROOT), "add", "-A"])
        patch = git_bytes("diff", "--cached", "--binary", "--no-color", "--full-index")
        stat = git_bytes("diff", "--cached", "--stat").decode("utf-8", "replace")
        names = git_bytes("diff", "--cached", "--name-status").decode("utf-8", "replace")
        summary = (
            f"mode: {mode}\nbase-sha: {base_sha}\nchanged files: {len(paths)}\n\n"
            f"## name-status\n{names}\n## stat\n{stat}\n"
        )
        (out_dir / "changes.patch").write_bytes(patch)
    else:
        (out_dir / "changes.patch").write_bytes(b"")
        summary = f"mode: {mode}\nbase-sha: {base_sha}\n无改动（no changes）。\n"
    (out_dir / "changes-summary.txt").write_text(summary, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["lock", "format", "generated"], required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    base_sha = git_bytes("rev-parse", "HEAD").decode().strip()
    (out_dir / "base-sha.txt").write_text(base_sha + "\n", encoding="utf-8")
    dirty = git_bytes("status", "--porcelain=v1", "--untracked-files=all").decode("utf-8", "replace")
    if dirty.strip():
        fail("worktree is not clean before maintenance:\n" + dirty)
        (out_dir / "changes-summary.txt").write_text("refused: worktree not clean\n", encoding="utf-8")
        (out_dir / "changes.patch").write_bytes(b"")
        return 1

    ok = run_tools(args.mode)
    paths = changed_paths()
    problems: list[str] = []
    for path in paths:
        if not allowed(path, args.mode):
            problems.append(f"disallowed change for mode={args.mode}: {path}")
        problems.extend(scan_file(path))
    write_patch_report(out_dir, args.mode, base_sha, paths)
    if not ok:
        problems.append(f"tool execution failed for mode={args.mode}")
    if not paths and ok:
        print("无改动（no changes）: all generated/locked/formatted files already match.")
    for problem in problems:
        print("ERROR: " + problem, file=sys.stderr)
    if problems:
        return 1
    print(f"maintenance {args.mode} completed; changed files: {paths}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
