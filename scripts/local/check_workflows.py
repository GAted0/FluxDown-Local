#!/usr/bin/env python3
"""Workflow whitelist and safety policy for FluxDown-Local.

Only three workflow files are allowed in .github/workflows:
local-check.yml, local-build.yml, local-maint.yml.
All jobs must use GitHub-hosted runners, contents: read, no secrets, no
privileged triggers, no self-hosted runners, no scheduled jobs and no
untrusted ${{ }} interpolation inside `run:` scripts.
"""

from __future__ import annotations

import argparse
import copy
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
    "continue-on-error",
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
LOCAL_CHECK_JOBS = {
    "static",
    "rust-core",
    "rust-tests",
    "contract-tests",
    "gpui-check",
    "web",
}
DISABLED_PLATFORM_RUN_TOKENS = (
    "fluxdown_nmh",
    "fluxdown_cli",
    "fluxdown_mobile",
    "--workspace",
    "--all-targets",
    "--all-features",
    "fluxdown/package",
    "fluxdown/package-lock",
    "npm ",
    "npm ci",
    "npm run",
    "wxt ",
    "build_extension.py",
)
DISABLED_PLATFORM_USES = {"actions/setup-node@v4"}
LOCAL_BUILD_JOBS = {
    "resolve",
    "preflight",
    "check",
    "windows-portable",
    "docker",
    "acceptance",
}
LOCAL_BUILD_PRODUCTS = {
    "local-build-full-windows-x64-portable": "dist/windows",
    "local-build-full-docker-amd64": "dist/docker/amd64",
    "local-build-full-docker-arm64": "dist/docker/arm64",
}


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


def job_run_texts(job: dict) -> list[str]:
    texts: list[str] = []
    for step in job.get("steps") or []:
        if isinstance(step, dict) and isinstance(step.get("run"), str):
            texts.append(step["run"])
    return texts


def logical_run_lines(run_text: str) -> list[str]:
    """Join shell backslash continuations before checking cargo commands."""
    lines: list[str] = []
    buffer = ""
    for line in run_text.splitlines():
        stripped = line.rstrip()
        if stripped.endswith("\\"):
            buffer += stripped[:-1].rstrip() + " "
        else:
            lines.append(buffer + stripped)
            buffer = ""
    if buffer:
        lines.append(buffer.rstrip())
    return lines


def disabled_platform_issues(doc: dict, *, check_setup_node: bool = False) -> list[str]:
    issues: list[str] = []
    jobs = doc.get("jobs") or {}
    if not isinstance(jobs, dict):
        return ["jobs must be a mapping"]
    if "extension" in jobs:
        issues.append("disabled extension job is present")
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            if check_setup_node and step.get("uses") in DISABLED_PLATFORM_USES:
                issues.append(f"{job_id}: disabled setup-node action is present")
            run_text = step.get("run")
            if not isinstance(run_text, str):
                continue
            lowered = run_text.lower()
            for token in DISABLED_PLATFORM_RUN_TOKENS:
                if token in lowered:
                    issues.append(f"{job_id}: disabled platform command token {token!r}")
            for logical in logical_run_lines(run_text):
                for match in re.finditer(
                    r"\bcargo\s+(?:check|nextest|build|test)\b([^\n]*)", logical
                ):
                    if " -p " not in f" {match.group(1)} ":
                        issues.append(
                            f"{job_id}: cargo command lacks an explicit -p target: {match.group(0).strip()}"
                        )
    return issues


def _matrix_include(job: dict) -> list[dict] | None:
    strategy = job.get("strategy") or {}
    matrix = strategy.get("matrix") or {}
    include = matrix.get("include") if isinstance(matrix, dict) else None
    if not isinstance(include, list) or not include:
        return None
    if any(not isinstance(entry, dict) for entry in include):
        return None
    return include


def _expanded_step_values(job: dict, step: dict) -> list[tuple[str | None, str | None]]:
    with_map = step.get("with") or {}
    name = with_map.get("name")
    path = with_map.get("path")
    if not isinstance(name, str) or not isinstance(path, str):
        return [(name if isinstance(name, str) else None, path if isinstance(path, str) else None)]
    entries = _matrix_include(job) or [None]
    values: list[tuple[str | None, str | None]] = []
    for entry in entries:
        expanded_name = name
        expanded_path = path
        if entry is not None:
            for key, value in entry.items():
                expanded_name = expanded_name.replace("${{ matrix." + key + " }}", str(value))
                expanded_path = expanded_path.replace("${{ matrix." + key + " }}", str(value))
        values.append((expanded_name, expanded_path))
    return values


def local_build_scope_issues(doc: dict) -> list[str]:
    issues: list[str] = []
    jobs = doc.get("jobs") or {}
    if not isinstance(jobs, dict):
        return ["jobs must be a mapping"]
    if set(jobs) != LOCAL_BUILD_JOBS:
        issues.append(
            f"local-build jobs must be exactly {sorted(LOCAL_BUILD_JOBS)}, got {sorted(jobs)}"
        )
    expected_ref = (
        "${{ github.event_name == 'pull_request' && "
        "format('refs/pull/{0}/merge', github.event.pull_request.number) || github.sha }}"
    )
    for job_id in ("resolve", "preflight", "windows-portable", "docker", "acceptance"):
        job = jobs.get(job_id)
        if not isinstance(job, dict):
            issues.append(f"local-build missing retained job {job_id}")
            continue
        has_same_ref = any(
            isinstance(step, dict)
            and step.get("uses") == "actions/checkout@v4"
            and (step.get("with") or {}).get("ref") == expected_ref
            for step in job.get("steps") or []
        )
        if not has_same_ref:
            issues.append(f"{job_id}: checkout must bind the same github.sha/PR merge ref")
    uploads: list[tuple[str, str | None, str | None]] = []
    downloads: list[tuple[str, str | None, str | None]] = []
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            uses = step.get("uses")
            if uses == "actions/upload-artifact@v4":
                for name, path in _expanded_step_values(job, step):
                    uploads.append((job_id, name, path))
            elif uses == "actions/download-artifact@v4":
                for name, path in _expanded_step_values(job, step):
                    downloads.append((job_id, name, path))
    if sorted((name, path) for _, name, path in uploads) != sorted(
        LOCAL_BUILD_PRODUCTS.items()
    ):
        issues.append(
            "local-build upload-artifact set must equal exactly the three retained products, "
            f"got {sorted((name, path) for _, name, path in uploads)}"
        )
    if any(job_id not in {"windows-portable", "docker"} for job_id, _, _ in uploads):
        issues.append("local-build upload-artifact must only run in windows-portable/docker")
    if sorted((name, path) for _, name, path in downloads) != sorted(
        LOCAL_BUILD_PRODUCTS.items()
    ):
        issues.append(
            "local-build download-artifact set must equal exactly the three retained products, "
            f"got {sorted((name, path) for _, name, path in downloads)}"
        )
    if any(job_id != "acceptance" for job_id, _, _ in downloads):
        issues.append("local-build download-artifact must only run in acceptance")
    if any("matrix." in str(name) or "matrix." in str(path) for _, name, path in uploads + downloads):
        issues.append("local-build artifact names/paths must expand all matrix expressions")
    docker = jobs.get("docker")
    if isinstance(docker, dict):
        matrix = _matrix_include(docker) or []
        expected_matrix = [
            {"arch": "amd64", "runner": "ubuntu-24.04"},
            {"arch": "arm64", "runner": "ubuntu-24.04-arm"},
        ]
        if matrix != expected_matrix:
            issues.append(
                f"docker matrix must be native amd64/arm64 runners {expected_matrix}, got {matrix}"
            )
    acceptance = jobs.get("acceptance")
    if isinstance(acceptance, dict):
        if set(acceptance.get("needs") or []) != {
            "resolve",
            "check",
            "windows-portable",
            "docker",
        }:
            issues.append("acceptance needs must be resolve/check/windows-portable/docker")
        acceptance_text = "\n".join(job_run_texts(acceptance))
        for token in ("verify_acceptance.py", "acceptance-report.txt", "GITHUB_STEP_SUMMARY", 'exit "$status"'):
            if token not in acceptance_text:
                issues.append(f"acceptance lost summary/failure handling token {token!r}")
    resolve_text = "\n".join(job_run_texts(jobs.get("resolve") or {}))
    for token in ("record_refs.py", "version.py --mode full", "GITHUB_STEP_SUMMARY"):
        if token not in resolve_text:
            issues.append(f"resolve lost provenance/summary token {token!r}")
    raw = str(doc).lower()
    for forbidden in ("baseline", "local_mode", "build_extension.py", "make_source_bundle.py"):
        if forbidden in raw:
            issues.append(f"local-build still references removed platform option/script {forbidden!r}")
    return issues


def local_check_scope_issues(doc: dict) -> list[str]:
    issues = disabled_platform_issues(doc, check_setup_node=True)
    jobs = doc.get("jobs") or {}
    if not isinstance(jobs, dict):
        return [*issues, "jobs must be a mapping"]
    if set(jobs) != LOCAL_CHECK_JOBS:
        issues.append(
            f"local-check jobs must be exactly {sorted(LOCAL_CHECK_JOBS)}, got {sorted(jobs)}"
        )
    gpui = jobs.get("gpui-check")
    if not isinstance(gpui, dict):
        return [*issues, "gpui-check job is missing"]
    if gpui.get("runs-on") != "windows-latest":
        issues.append("gpui-check must run on windows-latest")
    gpui_text = "\n".join(job_run_texts(gpui))
    if "apt-get" in gpui_text.lower():
        issues.append("gpui-check must not install Linux desktop packages")
    if "Strawberry" not in gpui_text or "/c/Strawberry/perl/bin" not in gpui_text:
        issues.append("gpui-check must prepend Strawberry Perl for openssl-src on Windows")
    if "--target x86_64-pc-windows-msvc" not in gpui_text:
        issues.append("gpui-check must use --target x86_64-pc-windows-msvc")
    for token in (
        "-p fluxdown_ui_app",
        "-p fluxdown_agent",
        "-p fluxdown_daemon",
        "--features fluxdown_agent/desktop",
        "fluxdown_agent/local-portable",
        "fluxdown_ui_app/local-portable",
        "--bins",
    ):
        if token not in gpui_text:
            issues.append(f"gpui-check lost required compile argument {token!r}")
    if "store::tests::local_settings_writes_do_not_route_through_cloud_sync" not in gpui_text:
        issues.append("gpui-check must run the full C4 local settings test path")
    if "--lib" not in gpui_text or "running 1 test" not in gpui_text:
        issues.append("gpui-check C4 regression must assert one executed library test")
    toolchain_target = False
    for step in gpui.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if step.get("uses") == "dtolnay/rust-toolchain@stable":
            targets = (step.get("with") or {}).get("targets", "")
            toolchain_target = "x86_64-pc-windows-msvc" in str(targets)
    if not toolchain_target:
        issues.append("gpui-check must install the x86_64-pc-windows-msvc target")
    cache_key = False
    for step in gpui.get("steps") or []:
        if not isinstance(step, dict) or step.get("uses") != "Swatinem/rust-cache@v2":
            continue
        key = (step.get("with") or {}).get("key")
        if isinstance(key, str) and key.startswith("local-check-gpui"):
            cache_key = True
    if not cache_key:
        issues.append("gpui-check lost its isolated Windows cache key")
    web = jobs.get("web")
    if not isinstance(web, dict):
        issues.append("web job is missing")
    else:
        web_text = "\n".join(job_run_texts(web))
        for token in (
            "bun install --frozen-lockfile",
            "bun run test",
            "bun run build",
            "SCENARIO=clean",
            "SCENARIO=legacy",
        ):
            if token not in web_text:
                issues.append(f"web job lost required command {token!r}")
    static = jobs.get("static")
    if not isinstance(static, dict):
        issues.append("static job is missing")
    else:
        static_text = "\n".join(job_run_texts(static))
        if "cargo fmt --all --check" not in static_text:
            issues.append("static job lost cargo fmt --all --check")
        if "scripts/local/version.py" not in static_text:
            issues.append("static job lost version.py check")
    all_text = "\n".join(
        "\n".join(job_run_texts(job))
        for job in jobs.values()
        if isinstance(job, dict)
    )
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        job_text = "\n".join(job_run_texts(job))
        if re.search(r"test\([^)]*\)\s*\|\s*test\(", job_text):
            issues.append(
                f"{job_id}: critical test selector must not collapse multiple tests behind an OR filter"
            )
    for token in (
        "legacy_cloud_notify_state_downloads_after_save_dir_patch_and_restart",
        "cloud_observer_counts_only_matching_product_methods_and_paths",
        "legacy_sync_account_state_preserves_preferences_without_sync_requests",
        "pages::new_download::context_tests::legacy_cloud_target_is_unavailable_and_never_falls_back_to_local",
        "pages::new_download::context_tests::paired_targets_exclude_revoked_and_never_include_cloud_devices",
        "components::task_table::tests::legacy_remote_rows_never_generate_local_or_remote_commands",
        "controller::tests::legacy_remote_tasks_event_is_ignored_without_surfacing_rows",
        "submission::tests::legacy_cloud_target_never_dispatches_or_creates_local_tasks",
        "submission::tests::paired_target_uses_link_dispatch_with_explicit_dir",
        "fluxdown_ui_downloads --lib",
        "FLUXDOWN_TEST_DAEMON_BIN",
        "--exact --ignored",
    ):
        if token not in all_text:
            issues.append(f"local-check lost retained legacy stack test entry {token!r}")
    if "--features web-ui" not in all_text:
        issues.append("local-check lost the Docker web-ui compile combination")
    return issues


def self_test() -> None:
    valid_web = {
        "jobs": {
            "web": {
                "steps": [
                    {
                        "shell": "bash",
                        "working-directory": "web",
                        "run": "bun install --frozen-lockfile\nbun run lint\nbun run test\nbun run build",
                    },
                    {
                        "shell": "bash",
                        "run": "SCENARIO=clean bun scripts/local/web/assistant_browser_check.mjs\nSCENARIO=legacy bun scripts/local/web/assistant_browser_check.mjs",
                    },
                ]
            }
        }
    }
    assert not disabled_platform_issues(valid_web, check_setup_node=True)
    valid_cargo = {
        "jobs": {
            "rust-core": {
                "steps": [
                    {
                        "shell": "bash",
                        "run": "cargo check --locked \\\n  -p fluxdown_engine",
                    }
                ]
            }
        }
    }
    assert not disabled_platform_issues(valid_cargo)
    invalid_cargo = {
        "jobs": {
            "rust-core": {
                "steps": [
                    {
                        "shell": "bash",
                        "run": "cargo check --locked --target x86_64-pc-windows-msvc",
                    }
                ]
            }
        }
    }
    assert disabled_platform_issues(invalid_cargo)
    invalid_extension = {
        "jobs": {
            "extension": {
                "steps": [
                    {
                        "shell": "bash",
                        "working-directory": "fluxDown",
                        "run": "npm ci\nbun test\nnpm run build",
                    }
                ]
            }
        }
    }
    assert disabled_platform_issues(invalid_extension, check_setup_node=True)
    invalid_npm = {
        "jobs": {
            "web": {
                "steps": [
                    {
                        "shell": "bash",
                        "working-directory": "web",
                        "run": "bun install --frozen-lockfile\nnpm ci",
                    }
                ]
            }
        }
    }
    assert disabled_platform_issues(invalid_npm, check_setup_node=True)
    valid_build = load_yaml(WORKFLOW_DIR / "local-build.yml")
    assert not local_build_scope_issues(valid_build)
    extra_upload = copy.deepcopy(valid_build)
    extra_upload["jobs"]["resolve"]["steps"].append(
        {
            "uses": "actions/upload-artifact@v4",
            "with": {"name": "local-build-full-extra", "path": "dist/extra"},
        }
    )
    assert local_build_scope_issues(extra_upload)
    duplicate_upload = copy.deepcopy(valid_build)
    duplicate_upload["jobs"]["resolve"]["steps"].append(
        {
            "uses": "actions/upload-artifact@v4",
            "with": {
                "name": "local-build-full-windows-x64-portable",
                "path": "dist/windows",
            },
        }
    )
    assert local_build_scope_issues(duplicate_upload)
    print("OK  check_workflows self-test: valid Web/three-product build accepted; regressions rejected")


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
        allowed_inputs = set()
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

    if name == "local-check.yml":
        scope_issues = local_check_scope_issues(doc)
    elif name == "local-maint.yml":
        scope_issues = disabled_platform_issues(doc, check_setup_node=True)
    elif name == "local-build.yml":
        scope_issues = [*disabled_platform_issues(doc), *local_build_scope_issues(doc)]
    else:
        scope_issues = []
    if scope_issues:
        fail(f"{name}: {scope_issues[0]}")

    for match in SCRIPT_RE.findall(raw):
        if not (ROOT / match).is_file():
            fail(f"{name}: referenced local script does not exist: {match}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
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
    self_test()
    print("workflow whitelist check passed: only local-check/local-build/local-maint")
    return 0


if __name__ == "__main__":
    sys.exit(main())
