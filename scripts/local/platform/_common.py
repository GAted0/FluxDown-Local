#!/usr/bin/env python3
"""Shared helpers for the P03 local platform packaging scripts (stdlib only)."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is not None:
        try:
            _reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass

CHECK_COMMANDS = [
    "scripts/local/check_workflows.py",
    "scripts/local/check_build_scripts.py",
    "scripts/local/check_locks.py",
    "scripts/local/check_local_rules.py",
    "scripts/local/version.py --mode full",
    "cargo fmt --all --check",
    "cargo metadata --locked --no-deps --format-version 1",
    "cargo check --locked -p <core crates>",
    "cargo test --locked --lib -p fluxdown_api/protocol/logfile/link/engine/daemon/agent",
    "cargo check --locked -p fluxdown_ui_app -p fluxdown_agent -p fluxdown_daemon -p fluxdown_nmh --features fluxdown_agent/desktop --bins",
    "web: bun install --frozen-lockfile && bun run lint && bun run test && bun run build",
    "extension: npm ci && bun test && npm run typecheck && npm run build && npm run build:firefox",
]


def read_upstream() -> dict:
    return json.loads((ROOT / "localization" / "UPSTREAM.json").read_text(encoding="utf-8"))


def run(
    command: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(str(part) for part in command), flush=True)
    result = subprocess.run(
        command,
        cwd=str(cwd or ROOT),
        env=env,
        text=True,
        capture_output=capture,
        check=False,
    )
    if check and result.returncode != 0:
        stderr = result.stderr or ""
        stdout = result.stdout or ""
        raise SystemExit(
            f"command failed ({result.returncode}): {' '.join(command)}\n{stdout}\n{stderr}"
        )
    return result


def git_output(*args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False
    )
    return result.stdout.strip()


def source_commit() -> str:
    return os.environ.get("GITHUB_SHA", "").strip() or git_output("rev-parse", "HEAD")


def tool_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    candidates = [
        ("python", [sys.executable, "--version"]),
        ("git", ["git", "--version"]),
        ("rustc", ["rustc", "--version"]),
        ("cargo", ["cargo", "--version"]),
        ("node", ["node", "--version"]),
        ("npm", ["npm", "--version"]),
        ("bun", ["bun", "--version"]),
        ("docker", ["docker", "--version"]),
    ]
    for name, command in candidates:
        executable = command[0]
        if name != "python":
            resolved = shutil.which(executable)
            if resolved is None:
                versions[name] = "(not available)"
                continue
            # Use the resolved path: on Windows npm may resolve to npm.CMD.
            command = [resolved, *command[1:]]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as error:
            versions[name] = f"(unavailable: {type(error).__name__})"
            continue
        value = (result.stdout or result.stderr).strip().splitlines()
        versions[name] = value[0] if value else "(unknown)"
    return versions


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(out_dir: Path) -> Path:
    target = out_dir / "SHA256SUMS.txt"
    lines: list[str] = []
    for path in sorted(p for p in out_dir.rglob("*") if p.is_file()):
        if path.resolve() == target.resolve():
            continue
        rel = path.relative_to(out_dir).as_posix()
        lines.append(f"{sha256_file(path)}  {rel}")
    target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return target


def write_third_party_notices(path: Path, extra_note: str = "") -> None:
    lines = [
        "# Third-Party Notices",
        "",
        "- FluxDown-Local is a modified edition of FluxDown. The upstream project is licensed under",
        "  GNU Affero General Public License v3 (see `LICENSE` in this package/repository).",
        "- Upstream copyright, license texts and attribution notices are retained.",
        "- Rust dependencies are declared in `Cargo.toml` / `Cargo.lock`; npm dependencies in",
        "  `web/package.json` / `web/bun.lock` and `fluxDown/package.json` / `fluxDown/package-lock.json`.",
        "  Their license metadata is recorded by the registries and by each package's LICENSE files.",
        "- Vendored/patched third-party components under `third_party/`:",
    ]
    for manifest in sorted((ROOT / "third_party").glob("*/Cargo.toml")):
        text = manifest.read_text(encoding="utf-8", errors="replace")
        name = next(
            (line.split("=", 1)[1].strip().strip('"') for line in text.splitlines() if line.strip().startswith("name =")),
            manifest.parent.name,
        )
        license_line = next(
            (line.split("=", 1)[1].strip().strip('"') for line in text.splitlines() if line.strip().startswith("license =")),
            "see license files",
        )
        license_files = sorted(
            p.name for p in manifest.parent.glob("LICENSE*") if p.is_file()
        )
        lines.append(
            f"  - `{manifest.parent.name}` ({name}): {license_line}; license files: {', '.join(license_files) or 'n/a'}"
        )
    patches = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "third_party" / "patches").glob("*/*.patch"))
    lines.append("  - Patches applied to vendored sources: " + (", ".join(f"`{p}`" for p in patches) or "none"))
    if extra_note:
        lines.extend(["", extra_note])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_build_report(
    path: Path,
    *,
    platform: str,
    arch: str,
    mode: str,
    program_version: str,
    release_tag: str,
    extra_lines: list[str] | None = None,
) -> None:
    upstream = read_upstream()
    versions = tool_versions()
    lines = [
        f"# Build report — {platform} / {arch}",
        "",
        f"- Mode: `{mode}`" + (" — 原版对照（UPSTREAM BASELINE），不是本地化成品" if mode == "baseline" else ""),
        f"- Program version: `{program_version}`",
        f"- Release tag: `{release_tag}`",
        f"- Upstream tag: `{upstream['tag']}`",
        f"- Upstream commit: `{upstream['commit']}`",
        f"- Source commit: `{source_commit() or '(unknown)'}`",
        *(
            [f"- PR head SHA: `{os.environ['PR_HEAD_SHA']}`"]
            if os.environ.get("PR_HEAD_SHA")
            else []
        ),
        f"- Repository: `{os.environ.get('GITHUB_REPOSITORY', '(local)')}`",
        f"- Workflow run: `{os.environ.get('GITHUB_RUN_ID', '(local)')}` "
        f"`{os.environ.get('GITHUB_RUN_ATTEMPT', '')}`",
        f"- Runner: `{os.environ.get('RUNNER_OS', '')}/{os.environ.get('RUNNER_ARCH', '')}` "
        f"`{os.environ.get('RUNNER_NAME', '')}`",
        f"- Generated (UTC): `{_dt.datetime.now(_dt.timezone.utc).isoformat(timespec='seconds')}`",
        "- Signature: **未签名（unsigned）** — 无可信代码签名/公证，不能承诺商店或系统信任。",
        "- Deployability: 只有 `full` 模式若全部前置检查与最终验收通过才可作为本地化成品；`baseline` 仅为原版对照。",
        "",
        "## Tool versions",
        "",
    ]
    for name, value in versions.items():
        lines.append(f"- {name}: `{value}`")
    if extra_lines:
        lines.extend(["", "## Build details", ""])
        lines.extend(extra_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_test_summary(path: Path, mode: str, extra_lines: list[str] | None = None) -> None:
    lines = [
        "# Test / verification summary",
        "",
        f"- Mode: `{mode}`",
        f"- Local Check reusable workflow result: `{os.environ.get('CHECK_RESULT', '(not provided)')}`",
        f"- Workflow run: `{os.environ.get('GITHUB_RUN_ID', '(local)')}`",
        "- Local Check runs (contract tests reused by local-build):",
    ]
    lines.extend(f"  - `{command}`" for command in CHECK_COMMANDS)
    lines.extend(
        [
            "- Runtime validation policy: 原版/本地桌面、agent、daemon 均未在 CI 中启动（原版可能主动联网，且 CI 无桌面会话）。",
            "  仅对解压副本做文件清单、PE 架构/版本资源、零字节 `portable` 标记与 `fluxdown_nmh --version`（不联网）检查。",
            "- 跳过项：GUI 首次启动/交互、真实下载与网络协议、Docker 容器首次设置流程、扩展在真实浏览器中的安装与签名验证。",
        ]
    )
    if extra_lines:
        lines.extend([""] + extra_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
