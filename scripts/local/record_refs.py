#!/usr/bin/env python3
"""Record github.sha, PR head SHA and the actual checkout HEAD.

Values come from environment variables set by the workflow (never by string
interpolation into shell). Writes refs.json/refs.md into --out-dir and appends
a markdown table to GITHUB_STEP_SUMMARY when available.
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
HEX40 = re.compile(r"^[0-9a-f]{40}$")


def fail(message: str) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


def main() -> int:
    # Windows runners default stdout to cp1252; the summary table contains Chinese.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    event = os.environ.get("GITHUB_EVENT_NAME", "")
    github_sha = os.environ.get("GITHUB_SHA_VALUE", "")
    github_ref = os.environ.get("GITHUB_REF_VALUE", "")
    pr_head = os.environ.get("PR_HEAD_SHA", "")
    pr_number = os.environ.get("PR_NUMBER", "")
    pr_base = os.environ.get("PR_BASE_REF", "")
    pr_head_repo = os.environ.get("PR_HEAD_REPO", "")
    head = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
        text=True,
        capture_output=True,
        check=False,
    ).stdout.strip()
    if not HEX40.match(github_sha):
        return fail(f"github.sha is not a 40-hex commit: {github_sha!r}")
    if not HEX40.match(head):
        return fail(f"checkout HEAD is not a commit: {head!r}")
    if event == "pull_request" and not HEX40.match(pr_head):
        return fail(f"pull_request head SHA is missing/invalid: {pr_head!r}")
    if head != github_sha:
        return fail(
            f"checkout HEAD {head} != github.sha {github_sha} "
            f"(event={event}, ref={github_ref})"
        )

    data = {
        "event_name": event,
        "github_ref": github_ref,
        "github_sha": github_sha,
        "pr_number": pr_number,
        "pr_head_sha": pr_head,
        "pr_base_ref": pr_base,
        "pr_head_repo": pr_head_repo,
        "checkout_head": head,
        "repository": os.environ.get("GITHUB_REPOSITORY", ""),
        "workflow": os.environ.get("GITHUB_WORKFLOW", ""),
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
    }
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "refs.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "| 项 | 值 |",
        "|---|---|",
        f"| event | `{event}` |",
        f"| github.ref | `{github_ref}` |",
        f"| github.sha | `{github_sha}` |",
        f"| PR head SHA | `{pr_head or '(非 PR)'}` |",
        f"| PR base / head repo | `{pr_base or '-'}` / `{pr_head_repo or '-'}` |",
        f"| checkout HEAD（git rev-parse HEAD） | `{head}` |",
    ]
    markdown = "\n".join(lines) + "\n"
    (out_dir / "refs.md").write_text(markdown, encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n## 构建引用（github.sha / PR head / checkout HEAD）\n\n")
            handle.write(markdown)
    print(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
