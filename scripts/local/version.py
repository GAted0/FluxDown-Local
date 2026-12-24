#!/usr/bin/env python3
"""Resolve the local version from localization/UPSTREAM.json.

- `tag` is the original official tag and must NOT contain `-local`.
- `commit` must be the 40-hex commit of that official tag, verified against git
  (locally if the tag exists, otherwise fetched from `upstream_repo`).
- full     -> release_tag = <tag>-local, program_version = <tag without v>-local
- baseline -> release_tag = <tag>,        program_version = <tag without v>
  (manual upstream reference build only; never a release/PR gate)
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
UPSTREAM = ROOT / "localization" / "UPSTREAM.json"

TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$")


def fail(message: str) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args],
        text=True,
        capture_output=True,
        check=False,
    )


def load_upstream() -> dict:
    if not UPSTREAM.is_file():
        raise ValueError(f"missing {UPSTREAM.relative_to(ROOT)}")
    data = json.loads(UPSTREAM.read_text(encoding="utf-8"))
    required = ["upstream_repo", "tag", "commit", "previous_tag", "previous_commit"]
    for key in required:
        if key not in data:
            raise ValueError(f"UPSTREAM.json missing key: {key}")
    tag = data["tag"]
    commit = data["commit"]
    repo = data["upstream_repo"]
    if not isinstance(tag, str) or not TAG_RE.match(tag):
        raise ValueError(f"invalid official tag: {tag!r}")
    if "-local" in tag.lower():
        raise ValueError(f"official tag must not contain -local: {tag!r}")
    if not isinstance(commit, str) or not COMMIT_RE.match(commit):
        raise ValueError(f"invalid commit (need 40 lowercase hex): {commit!r}")
    if not isinstance(repo, str) or not REPO_RE.match(repo):
        raise ValueError(f"invalid upstream_repo (need https://github.com/owner/repo): {repo!r}")
    for key in ("previous_tag", "previous_commit"):
        value = data[key]
        if value is None:
            continue
        if key == "previous_tag" and (not isinstance(value, str) or not TAG_RE.match(value)):
            raise ValueError(f"invalid previous_tag: {value!r}")
        if key == "previous_commit" and (not isinstance(value, str) or not COMMIT_RE.match(value)):
            raise ValueError(f"invalid previous_commit: {value!r}")
    if (data["previous_tag"] is None) != (data["previous_commit"] is None):
        raise ValueError("previous_tag and previous_commit must both be null or both set")
    return data


def verify_official_commit(data: dict, allow_fetch: bool) -> None:
    tag, commit, repo = data["tag"], data["commit"], data["upstream_repo"]
    local = git("rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
    if local.returncode == 0:
        resolved = local.stdout.strip()
        if resolved != commit:
            raise ValueError(
                f"local tag {tag} points to {resolved}, UPSTREAM.json says {commit}"
            )
    else:
        if not allow_fetch:
            raise ValueError(f"tag {tag} is not available locally and fetch is disabled")
        fetched = git("fetch", "--no-tags", "--depth=1", repo, f"refs/tags/{tag}")
        if fetched.returncode != 0:
            raise ValueError(
                f"cannot fetch official tag {tag} from upstream_repo: {fetched.stderr.strip()}"
            )
        resolved = git("rev-parse", "FETCH_HEAD^{commit}").stdout.strip()
        if resolved != commit:
            raise ValueError(
                f"upstream tag {tag} resolves to {resolved}, UPSTREAM.json says {commit}"
            )
    present = git("cat-file", "-e", f"{commit}^{{commit}}")
    if present.returncode != 0:
        raise ValueError(f"declared official commit {commit} is not present in git objects")
    ancestor = git("merge-base", "--is-ancestor", commit, "HEAD")
    if ancestor.returncode != 0:
        raise ValueError(
            f"declared official commit {commit} is not an ancestor of HEAD "
            f"({git('rev-parse', 'HEAD').stdout.strip()})"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["full", "baseline"], required=True)
    parser.add_argument("--github-output", action="store_true")
    parser.add_argument("--out-json")
    parser.add_argument("--no-fetch", action="store_true")
    args = parser.parse_args()

    try:
        data = load_upstream()
        verify_official_commit(data, allow_fetch=not args.no_fetch)
    except ValueError as error:
        return fail(str(error))

    tag = data["tag"]
    official_version = tag[1:]
    if args.mode == "baseline":
        release_tag = tag
        program_version = official_version
        is_baseline = "true"
        label = "UPSTREAM BASELINE（原版对照）"
    else:
        release_tag = f"{tag}-local"
        program_version = f"{official_version}-local"
        is_baseline = "false"
        label = "FluxDown-Local"

    outputs = {
        "mode": args.mode,
        "upstream_tag": tag,
        "upstream_commit": data["commit"],
        "release_tag": release_tag,
        "program_version": program_version,
        "docker_tag": program_version,
        "is_baseline": is_baseline,
        "label": label,
    }
    if args.github_output:
        target = os.environ.get("GITHUB_OUTPUT")
        if not target:
            return fail("GITHUB_OUTPUT is not set")
        with open(target, "a", encoding="utf-8") as handle:
            for key, value in outputs.items():
                handle.write(f"{key}={value}\n")
    if args.out_json:
        out = Path(args.out_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(outputs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for key, value in outputs.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
