#!/usr/bin/env python3
"""Workflow whitelist and safety policy for FluxDown-Local.

Only three workflow files are allowed in .github/workflows:
local-check.yml, local-build.yml, local-maint.yml.
All jobs must use GitHub-hosted runners, contents: read, no secrets, no
privileged triggers, no self-hosted runners, no scheduled jobs and no
untrusted ${{ }} interpolation inside `run:` scripts.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github" / "workflows"

ALLOWED_FILES = {"local-check.yml", "local-build.yml", "local-maint.yml"}
ALLOWED_RUNNERS = {
    "ubuntu-latest",
    "ubuntu-22.04",
    "ubuntu-24.04",
    "ubuntu-24.04-arm",
    "windows-latest",
}
ALLOWED_USES = {
    "actions/checkout@v4",
    "actions/setup-python@v5",
    "actions/setup-node@v4",
    "actions/upload-artifact@v4",
    "actions/download-artifact@v4",
    "dtolnay/rust-toolchain@stable",
    "Swatinem/rust-cache@v2",
    "oven-sh/setup-bun@v2",
    "taiki-e/install-action@nextest",
}
ALLOWED_LOCAL_WORKFLOW_USE = "./.github/workflows/local-check.yml"
FORBIDDEN_TEXT = [
    "pull_request_target",
    "workflow_run",
    "self-hosted",
    "secrets.",
    "secrets[",
    "secrets:",
    "schedule:",
    "${{ secrets",
    "actions/cache/save",
    "./.github/actions/",
    "pwsh",
    "powershell",
    "invoke-expression",
]
FORBIDDEN_RUN = [
    "${{",
    "pwsh",
    "powershell",
    "cmd /c",
    "cmd.exe",
    "setx ",
    "invoke-expression",
    "curl ",
    "wget ",
]
SCRIPT_RE = re.compile(r"scripts/local/[A-Za-z0-9_./-]+\.py")


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_yaml(path: Path):
    try:
        import yaml  # type: ignore
    except ImportError as error:  # pragma: no cover
        fail(f"PyYAML is required to parse {path}: {error}")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        fail(f"invalid YAML in {path.relative_to(ROOT)}: {error}")


def get_trigger(doc: dict) -> dict:
    # PyYAML (YAML 1.1) loads the bare key `on` as boolean True.
    trigger = doc.get("on", doc.get(True))
    if not isinstance(trigger, dict):
        fail("top-level `on:` trigger must be a mapping")
    return trigger


def check_inputs(trigger: dict, workflow: str, allowed: set[str]) -> None:
    dispatch = trigger.get("workflow_dispatch")
    inputs = {}
    if isinstance(dispatch, dict):
        inputs = dispatch.get("inputs") or {}
    if set(inputs) != allowed:
        fail(f"{workflow}: workflow_dispatch inputs must be exactly {sorted(allowed)}, got {sorted(inputs)}")
    for name, spec in inputs.items():
        if spec.get("type") != "choice":
            fail(f"{workflow}: input {name} must be type: choice (no free-form ref/command input)")
        options = spec.get("options")
        default = spec.get("default")
        if not isinstance(options, list) or not options or default not in options:
            fail(f"{workflow}: input {name} needs choice options and a default within them")
        if spec.get("required") is not True:
            fail(f"{workflow}: input {name} must be required")


def check_workflow(path: Path, doc: dict) -> None:
    name = path.name
    raw = path.read_text(encoding="utf-8")
    lowered = raw.lower()
    for token in FORBIDDEN_TEXT:
        if token in lowered:
            fail(f"{name}: forbidden text {token!r}")
    if "permissions" not in doc or doc["permissions"] != {"contents": "read"}:
        fail(f"{name}: top-level permissions must be exactly contents: read")
    concurrency = doc.get("concurrency")
    if not isinstance(concurrency, dict) or "group" not in concurrency:
        fail(f"{name}: top-level concurrency.group is required")
    if "cancel-in-progress" not in concurrency:
        fail(f"{name}: top-level concurrency.cancel-in-progress is required")

    trigger = get_trigger(doc)
    if name == "local-check.yml":
        if set(trigger) != {"push", "workflow_dispatch", "workflow_call"}:
            fail(f"{name}: triggers must be push/workflow_dispatch/workflow_call")
        push = trigger["push"] or {}
        if push.get("branches") != ["work/**", "sync/**"] or "paths" in push:
            fail(f"{name}: push.branches must be ['work/**','sync/**'] without paths filter")
        if trigger.get("workflow_dispatch") is not None:
            fail(f"{name}: workflow_dispatch must not declare inputs")
        if trigger.get("workflow_call") is not None:
            fail(f"{name}: workflow_call must not declare inputs")
        allowed_inputs: set[str] = set()
    elif name == "local-build.yml":
        if set(trigger) != {"push", "pull_request", "workflow_dispatch"}:
            fail(f"{name}: triggers must be push/pull_request/workflow_dispatch")
        if (trigger.get("push") or {}).get("branches") != ["local"]:
            fail(f"{name}: push.branches must be ['local']")
        pr = trigger.get("pull_request") or {}
        if pr.get("branches") != ["local"]:
            fail(f"{name}: pull_request.branches must be ['local']")
        allowed_inputs = {"mode"}
        check_inputs(trigger, name, allowed_inputs)
    elif name == "local-maint.yml":
        if set(trigger) != {"workflow_dispatch"}:
            fail(f"{name}: triggers must be workflow_dispatch only")
        allowed_inputs = {"mode"}
        check_inputs(trigger, name, allowed_inputs)
    else:
        fail(f"unexpected workflow file {name}")

    if "inputs" in trigger:
        fail(f"{name}: unexpected top-level inputs")

    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        fail(f"{name}: jobs must be a non-empty mapping")
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            fail(f"{name}: job {job_id} must be a mapping")
        if "uses" in job:
            if job["uses"] != ALLOWED_LOCAL_WORKFLOW_USE:
                fail(f"{name}: job {job_id} uses disallowed workflow {job['uses']!r}")
            if "steps" in job:
                fail(f"{name}: job {job_id} cannot have both uses and steps")
            continue
        runner = job.get("runs-on")
        if runner == "${{ matrix.runner }}":
            matrix = (job.get("strategy") or {}).get("matrix") or {}
            entries = matrix.get("include") if isinstance(matrix, dict) else None
            if not isinstance(entries, list) or not entries:
                fail(f"{name}: job {job_id} matrix runner requires a static include list")
            runners = [entry.get("runner") for entry in entries if isinstance(entry, dict)]
            if not runners or any(value not in ALLOWED_RUNNERS for value in runners):
                fail(f"{name}: job {job_id} matrix runners must be GitHub-hosted allowlisted: {runners}")
        elif runner not in ALLOWED_RUNNERS:
            fail(f"{name}: job {job_id} runs-on must be a GitHub-hosted runner, got {runner!r}")
        timeout = job.get("timeout-minutes")
        if not isinstance(timeout, int) or not (0 < timeout <= 360):
            fail(f"{name}: job {job_id} needs a sane timeout-minutes")
        if "permissions" in job and job["permissions"] != {"contents": "read"}:
            fail(f"{name}: job {job_id} permissions must not widen contents: read")
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps:
            fail(f"{name}: job {job_id} must have non-empty steps")
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or not (("uses" in step) ^ ("run" in step)):
                fail(f"{name}: job {job_id} step #{index} must have exactly one of uses/run")
            if "uses" in step:
                uses = step["uses"]
                if uses not in ALLOWED_USES:
                    fail(f"{name}: job {job_id} step #{index} uses unapproved action {uses!r}")
                if uses == "actions/checkout@v4":
                    with_map = step.get("with") or {}
                    if with_map.get("persist-credentials") is not False:
                        fail(
                            f"{name}: job {job_id} step #{index} checkout must set "
                            "persist-credentials: false"
                        )
            else:
                run_text = step["run"] or ""
                if step.get("shell") != "bash":
                    fail(f"{name}: job {job_id} step #{index} run steps must set shell: bash")
                lowered_run = run_text.lower()
                for token in FORBIDDEN_RUN:
                    if token in lowered_run:
                        fail(f"{name}: job {job_id} step #{index} run contains forbidden {token!r}")

    for match in SCRIPT_RE.findall(raw):
        if not (ROOT / match).is_file():
            fail(f"{name}: referenced local script does not exist: {match}")


def main() -> int:
    if not WORKFLOW_DIR.is_dir():
        fail(".github/workflows is missing")
    actual = {p.name for p in WORKFLOW_DIR.iterdir() if p.is_file()}
    if actual != ALLOWED_FILES:
        missing = sorted(ALLOWED_FILES - actual)
        extra = sorted(actual - ALLOWED_FILES)
        fail(f"workflow whitelist mismatch: missing={missing} extra={extra}")
    for name in sorted(ALLOWED_FILES):
        path = WORKFLOW_DIR / name
        doc = load_yaml(path)
        if not isinstance(doc, dict):
            fail(f"{name}: top-level YAML must be a mapping")
        expected_name = {
            "local-check.yml": "Local Check",
            "local-build.yml": "Local Build",
            "local-maint.yml": "Local Maintenance",
        }[name]
        if doc.get("name") != expected_name:
            fail(f"{name}: name must be {expected_name!r}, got {doc.get('name')!r}")
        check_workflow(path, doc)
        print(f"OK  {name}: name/triggers/jobs policy verified")
    print("workflow whitelist check passed: only local-check/local-build/local-maint")
    return 0


if __name__ == "__main__":
    sys.exit(main())
