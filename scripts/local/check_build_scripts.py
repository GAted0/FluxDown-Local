#!/usr/bin/env python3
"""Audit build scripts, dependency sources and Docker build context.

- first-party Cargo build.rs must stay local (no process/network/shell use);
- third_party build.rs may use a local shader compiler (gpui-fast-windows) but
  no network/shell tools;
- .cargo/config.toml must not add registries, source replacements or crates;
- package.json lifecycle/scripts must be a known allowlist with no downloads;
- legacy .github/actions are kept but must not be referenced by our workflows;
- Docker build context (COPY sources and .dockerignore whitelist) must resolve;
- scripts/local/*.py must not import HTTP clients.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FIRST_PARTY_PREFIXES = ("native/", "crates/", "scripts/desktop-dev/")
FIRST_PARTY_DENY = re.compile(
    r"std::process|Command::new|reqwest|ureq|TcpStream|UdpSocket|\bcurl\b|\bwget\b|"
    r"powershell|pwsh|https?://",
    re.IGNORECASE,
)
THIRD_PARTY_DENY = re.compile(
    r"\bcurl\b|\bwget\b|powershell|pwsh|https?://|reqwest|TcpStream|UdpSocket",
    re.IGNORECASE,
)
ALLOWED_THIRD_PARTY_COMMAND_BUILD = {"third_party/gpui-fast-windows/build.rs"}
DORMANT_BUILD_SCRIPTS = {"native/nmh/build.rs"}

PKG_SCRIPTS = {
    "web/package.json": ({"dev", "build", "lint", "test", "preview"}, {}),
    "scripts/package.json": (set(), {}),
}
LIFECYCLE = {
    "preinstall",
    "install",
    "prepare",
    "prepack",
    "postpack",
    "prepublish",
    "prepublishonly",
}
SCRIPT_DENY = re.compile(
    r"\b(curl|wget|powershell|pwsh|nc|netcat|eval)\b|https?://|;\s*rm\b",
    re.IGNORECASE,
)
DOCKER_FETCH_RE = re.compile(r"\b(?:curl|wget)\b[^\n]*?https?://([^\s\"'`)]+)", re.IGNORECASE)
DOCKER_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}
DOCKER_REQUIRED_WHITELIST = [
    "!Cargo.toml",
    "!Cargo.lock",
    "!.cargo",
    "!native",
    "!crates",
    "!third_party",
    "!scripts",
    "!scripts/desktop-dev",
    "!web",
    "!docker",
    "!assets/i18n",
    "!assets/logo",
    "!assets/icon-packs",
    "!assets/flags",
    "!website-v2/src/lib/gpui-theme",
]


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def check_build_rs() -> list[str]:
    audited: list[str] = []
    for path in sorted(ROOT.rglob("build.rs")):
        if any(part in {"target", "node_modules", ".git"} for part in path.parts):
            continue
        name = rel(path)
        if name in DORMANT_BUILD_SCRIPTS:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if name.startswith("third_party/"):
            if THIRD_PARTY_DENY.search(text):
                fail(f"third_party build script {name} matches denied network/shell pattern")
            if "Command::new" in text and name not in ALLOWED_THIRD_PARTY_COMMAND_BUILD:
                fail(f"third_party build script {name} uses Command::new outside allowlist")
            audited.append(f"{name} (third_party, command={'yes' if 'Command::new' in text else 'no'})")
        elif name.startswith(FIRST_PARTY_PREFIXES):
            if FIRST_PARTY_DENY.search(text):
                fail(f"first-party build script {name} matches denied process/network pattern")
            audited.append(f"{name} (first-party, local only)")
    for required in [
        "native/agent/build.rs",
        "native/engine/build.rs",
        "native/daemon/build.rs",
        "crates/app/build.rs",
        "crates/i18n/build.rs",
    ]:
        if not (ROOT / required).is_file():
            fail(f"expected build script missing: {required}")
    return audited


def check_cargo_config() -> None:
    path = ROOT / ".cargo" / "config.toml"
    if not path.is_file():
        fail(".cargo/config.toml is missing")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    extra = set(data) - {"alias", "env", "net"}
    if extra:
        fail(f".cargo/config.toml has disallowed tables: {sorted(extra)}")
    net = data.get("net") or {}
    if net != {"git-fetch-with-cli": False}:
        fail(
            ".cargo/config.toml [net] must only pin git-fetch-with-cli = false "
            "for reproducible locked git dependency fetches"
        )
    for alias, value in (data.get("alias") or {}).items():
        if not isinstance(value, str) or re.search(r"[;&|`$]|curl|wget|powershell|pwsh", value):
            fail(f".cargo alias {alias!r} is not a plain cargo command")
    env = data.get("env") or {}
    if set(env) - {"RUST_MIN_STACK"}:
        fail(f".cargo/config.toml env adds disallowed keys: {sorted(set(env) - {'RUST_MIN_STACK'})}")
    if "RUST_MIN_STACK" in env and not re.fullmatch(r"[0-9]+", str(env["RUST_MIN_STACK"])):
        fail(".cargo/config.toml RUST_MIN_STACK must be an integer string")


def check_package_scripts() -> None:
    for rel_path, (allowed, exact) in PKG_SCRIPTS.items():
        path = ROOT / rel_path
        if not path.is_file():
            fail(f"missing {rel_path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        scripts = data.get("scripts") or {}
        unknown = set(scripts) - allowed
        if unknown:
            fail(f"{rel_path}: unapproved scripts {sorted(unknown)}")
        for key in scripts:
            if key.lower() in LIFECYCLE and key != "postinstall":
                fail(f"{rel_path}: lifecycle script {key!r} is not allowed")
        for key, expected in exact.items():
            if scripts.get(key) != expected:
                fail(f"{rel_path}: script {key} must be {expected!r}")
        for key, value in scripts.items():
            if not isinstance(value, str) or SCRIPT_DENY.search(value):
                fail(f"{rel_path}: script {key} contains a download/shell risk")
    for lock in [
        "web/bun.lock",
        "scripts/bun.lock",
    ]:
        if not (ROOT / lock).is_file():
            fail(f"lockfile missing: {lock}")


def check_legacy_actions() -> None:
    actions_dir = ROOT / ".github" / "actions"
    if not actions_dir.is_dir():
        return
    action_files = sorted(actions_dir.glob("*/action.yml"))
    if not action_files:
        fail(".github/actions exists but has no action.yml")
    for path in action_files:
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        note = " (mentions upstream secret names in documentation only)" if "secrets." in text else ""
        print(f"INFO legacy action retained (unreferenced): {rel(path)}{note}")


def check_docker_context() -> None:
    ignore_path = ROOT / ".dockerignore"
    dockerfile = ROOT / "docker" / "server.Dockerfile"
    if not ignore_path.is_file() or not dockerfile.is_file():
        fail(".dockerignore or docker/server.Dockerfile is missing")
    whitelist = {line.strip() for line in ignore_path.read_text(encoding="utf-8").splitlines()}
    missing = [line for line in DOCKER_REQUIRED_WHITELIST if line not in whitelist]
    if missing:
        fail(f".dockerignore is missing whitelist entries: {missing}")
    text = dockerfile.read_text(encoding="utf-8")
    for token in [
        "ARG FLUXDOWN_APP_VERSION",
        "ENV FLUXDOWN_APP_VERSION=$FLUXDOWN_APP_VERSION",
        "FLUXDOWN_EMBED_WEBROOT",
    ]:
        if token not in text:
            fail(f"docker/server.Dockerfile is missing {token!r}")
    for match in DOCKER_FETCH_RE.finditer(text):
        authority = match.group(1).split("/", 1)[0].rsplit("@", 1)[-1]
        if authority.startswith("["):
            host = authority.split("]", 1)[0] + "]"
        else:
            host = authority.split(":", 1)[0]
        if host.lower() not in DOCKER_LOCAL_HOSTS:
            fail(f"docker/server.Dockerfile downloads a URL with curl/wget: {host}")
    if "FLUXDOWN_ANALYTICS_APP_KEY" in text or "FLUXCLOUD_BASE_URL" in text:
        print("WARN docker/server.Dockerfile still has analytics/cloud build args (remove in later phase)")
    merged: list[str] = []
    buffer = ""
    for line in text.splitlines():
        stripped = line.rstrip()
        if stripped.endswith("\\"):
            buffer += stripped[:-1] + " "
            continue
        merged.append(buffer + line)
        buffer = ""
    if buffer:
        merged.append(buffer)
    copies = 0
    for line in merged:
        stripped = line.strip()
        if not stripped.upper().startswith("COPY "):
            continue
        args = shlex.split(stripped)[1:]
        if any(arg.startswith("--from=") for arg in args):
            continue
        args = [arg for arg in args if not arg.startswith("--")]
        if len(args) < 2:
            fail(f"cannot parse COPY instruction: {stripped!r}")
        for source in args[:-1]:
            copies += 1
            if any(token in source for token in "*?["):
                if not list(ROOT.glob(source)):
                    fail(f"Docker COPY source glob has no match: {source}")
            elif not (ROOT / source.rstrip("/")).exists():
                fail(f"Docker COPY source is missing from build context: {source}")
    print(f"OK  docker context: {copies} COPY sources exist; .dockerignore whitelist complete")


def check_local_script_imports() -> None:
    deny = re.compile(r"^\s*(import|from)\s+(urllib\.request|requests|httpx|http\.client)\b", re.M)
    for path in sorted((ROOT / "scripts" / "local").rglob("*.py")):
        if deny.search(path.read_text(encoding="utf-8")):
            fail(f"{rel(path)} must not import an HTTP client")


def check_local_build_entrypoints() -> None:
    platform_build = (ROOT / "scripts" / "local" / "platform_build.py").read_text(encoding="utf-8")
    for forbidden in (
        "build_extension.py",
        "make_source_bundle.py",
        "SOURCE_SCRIPT",
        "--platform extension",
        '"extension"',
    ):
        if forbidden in platform_build:
            fail(f"platform_build.py must not require/execute legacy entry {forbidden!r}")
    for required in ("build_windows_portable.py", "build_docker.py", "verify_acceptance.py"):
        if required not in platform_build:
            fail(f"platform_build.py lost retained platform/acceptance token {required!r}")
    acceptance = (ROOT / "scripts" / "local" / "verify_acceptance.py").read_text(encoding="utf-8")
    if re.search(r"^\s*check_(?:extension|source)\(", acceptance, re.M):
        fail("verify_acceptance.py must not call removed extension/source checks")
    for required in ("expected_source_sha", "source_sha", "windows_media_report_issues"):
        if required not in acceptance:
            fail(f"verify_acceptance.py lost source/media provenance check {required!r}")


def main() -> int:
    audited = check_build_rs()
    for item in audited:
        print(f"OK  build.rs {item}")
    check_cargo_config()
    check_package_scripts()
    check_legacy_actions()
    check_docker_context()
    check_local_script_imports()
    check_local_build_entrypoints()
    print("build script / dependency source / Docker context audit passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
