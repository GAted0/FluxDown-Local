#!/usr/bin/env python3
"""P04 static contract checks against the real dispatch source and fixtures.

This is intentionally stdlib-only and read-only. It complements the existing
Rust integration tests (which exercise real HTTP/WS routes) by pinning the
method/notification inventories, token rules, route registrations, OpenAPI
paths and the presence of the required contract tests.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = Path(__file__).resolve().parent


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def read(rel: str) -> str:
    path = ROOT / rel
    if not path.is_file():
        fail(f"missing required file: {rel}")
    return path.read_text(encoding="utf-8")


def load_fixture(name: str) -> dict:
    path = CONTRACTS / name
    if not path.is_file():
        fail(f"missing fixture: {name}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        fail(f"invalid JSON in {name}: {error}")


def extract_const_str(source: str, name: str) -> str:
    match = re.search(
        rf"pub(?:\(crate\))?\s+const\s+{re.escape(name)}\s*:\s*&str\s*=\s*\"((?:[^\"\\]|\\.)*)\"",
        source,
    )
    if not match:
        fail(f"missing string constant {name}")
    return match.group(1)


def extract_str_array(source: str, name: str) -> list[str]:
    match = re.search(
        rf"pub(?:\(crate\))?\s+const\s+{re.escape(name)}\s*:\s*&\[&str\]\s*=\s*&\[(.*?)\];",
        source,
        re.S,
    )
    if not match:
        fail(f"missing &[&str] constant {name}")
    body = match.group(1)
    values = re.findall(r"\"((?:[^\"\\]|\\.)*)\"", body)
    if not values:
        fail(f"constant {name} has no string entries")
    return values


def check_aria2() -> int:
    fixture = load_fixture("aria2_contract.json")
    source = read("native/api/src/aria2.rs")
    jsonrpc = read("native/api/src/jsonrpc.rs")
    jsonrpc_ws = read("native/api/src/jsonrpc_ws.rs")
    auth = read("native/api/src/auth.rs")
    methods = fixture["methods"]
    names = [entry["name"] for entry in methods]
    if len(names) != len(set(names)):
        fail("aria2 fixture has duplicate method names")
    if len(names) != 36:
        fail(f"aria2 fixture must list 36 methods, got {len(names)}")
    if extract_const_str(source, "ARIA2_VERSION") != fixture["aria2_version"]:
        fail("ARIA2_VERSION drift")
    if extract_str_array(source, "ENABLED_FEATURES") != fixture["enabled_features"]:
        fail("ENABLED_FEATURES drift")
    if extract_str_array(source, "METHOD_NAMES") != names:
        fail("METHOD_NAMES drift against aria2_contract.json")
    if extract_str_array(source, "NOTIFICATION_NAMES") != fixture["notifications"]:
        fail("NOTIFICATION_NAMES drift")
    by_behavior: dict[str, set[str]] = {}
    for entry in methods:
        by_behavior.setdefault(entry["behavior"], set()).add(entry["name"])
        if f'"{entry["name"]}"' not in jsonrpc:
            fail(f"method missing from jsonrpc dispatch source: {entry['name']}")
    expected = {
        "degraded_empty_array": set(fixture["degraded_empty_array_methods"]),
        "degraded_ok": set(fixture["degraded_ok_methods"]),
        "rejected": set(fixture["rejected_methods"]),
    }
    for behavior, expected_names in expected.items():
        if by_behavior.get(behavior, set()) != expected_names:
            fail(f"fixture behavior group {behavior} does not match methods[]")
    if "token:" not in jsonrpc or 'strip_prefix("token:")' not in jsonrpc:
        fail("token: parameter rule missing in jsonrpc.rs")
    if "X-FluxDown-Token" not in auth:
        fail("X-FluxDown-Token header rule missing in auth.rs")
    if "handle_jsonrpc(host, config_token, false, text.as_bytes())" not in jsonrpc_ws:
        fail("WS /jsonrpc must not trust a per-frame token header")
    print(
        f"OK  aria2 contract: version={fixture['aria2_version']} "
        f"methods={len(names)} notifications={len(fixture['notifications'])} "
        f"behaviors={sorted(by_behavior)}"
    )
    return len(names)


def check_rpc_surface() -> int:
    fixture = load_fixture("rpc_surface_contract.json")
    checked = 0
    for endpoint in fixture["endpoints"]:
        source = read(endpoint["source"])
        if endpoint["needle"] not in source:
            fail(f"endpoint registration drift for {endpoint['name']}: {endpoint['source']}")
        checked += 1
    openapi = fixture["openapi"]
    if openapi["route_const_needle"] not in read(openapi["route_const_file"]):
        fail("OpenAPI route constant drift")
    spec = json.loads(read(openapi["file"]))
    paths = spec.get("paths") or {}
    routes_src = read(openapi["route_const_file"])
    for path in openapi["required_paths"]:
        if path not in paths:
            fail(f"OpenAPI file is missing preserved path: {path}")
        if f'"{path}"' not in routes_src:
            fail(f"routes.rs is missing preserved path constant: {path}")
        checked += 1
    method_policy = fixture["protocol_methods"]
    method_src = read(method_policy["source"])
    consts = dict(
        re.findall(
            r'pub const ([A-Z0-9_]+): &str = "([^"]+)";',
            method_src,
        )
    )
    match = re.search(
        r"pub const ALL_METHODS: &\[&str\] = &\[(.*?)\];", method_src, re.S
    )
    if not match:
        fail("ALL_METHODS not found")
    all_methods: list[str] = []
    for line in match.group(1).splitlines():
        line = line.split("//", 1)[0].strip()
        if not line or line.startswith("//"):
            continue
        ident = re.match(r"^([A-Z][A-Z0-9_]*),?$", line)
        if not ident:
            fail(f"unparsed ALL_METHODS entry: {line!r}")
        if ident.group(1) not in consts:
            fail(f"ALL_METHODS references unknown const: {ident.group(1)}")
        all_methods.append(consts[ident.group(1)])
    if len(all_methods) != len(set(all_methods)):
        fail("ALL_METHODS has duplicates")
    issues = protocol_method_issues(all_methods, method_policy)
    if issues:
        fail(issues[0])
    prefixes = tuple(method_policy["removable_prefixes"])
    exact = set(method_policy["removable_exact"])
    removed = [name for name in all_methods if name.startswith(prefixes) or name in exact]
    preserved = [name for name in all_methods if name not in set(removed)]
    print(
        f"OK  rpc surface: endpoints={checked} protocol_methods total={len(all_methods)} "
        f"preserved={len(preserved)} removable={len(removed)}"
    )
    return checked + len(all_methods)


def check_sync_schema_removed() -> int:
    fixture = load_fixture("rpc_surface_contract.json")["sync_schema_removed"]
    checked = 0
    for rel, tokens in fixture["files"].items():
        source = read(rel)
        for token in tokens:
            if token in source:
                fail(f"C6 sync schema removed but token returned: {rel} :: {token}")
            checked += 1
    print(f"OK  C6 sync schema removed: files={len(fixture['files'])} tokens={checked}")
    return checked


def protocol_method_issues(all_methods: list[str], method_policy: dict) -> list[str]:
    issues: list[str] = []
    forbidden_prefixes = tuple(method_policy.get("forbidden_prefixes", []))
    for name in all_methods:
        if name.startswith(forbidden_prefixes):
            issues.append(f"forbidden protocol method prefix returned: {name}")
    prefixes = tuple(method_policy["removable_prefixes"])
    exact = set(method_policy["removable_exact"])
    for prefix in prefixes:
        if not any(name.startswith(prefix) for name in all_methods):
            issues.append(f"removable prefix matches no method: {prefix}")
    removed = {name for name in all_methods if name.startswith(prefixes) or name in exact}
    for name in method_policy["preserved_must_exist"]:
        if name in removed or name not in all_methods:
            issues.append(f"preserved protocol method missing/classified removable: {name}")
    return issues


CLIENT_METHOD_TABLES = {
    "rust": ("native/protocol/src/method.rs", r'pub const [A-Z0-9_]+: &str = "([^"]+)";'),
    "web": ("web/src/lib/rpc/protocol/method.ts", "^\\s*[A-Z0-9_]+:\\s*['\"]([^'\"]+)['\"],"),
}

EXCLUDED_PRODUCT_ROOTS = ("mobile/", "native/mobile/")


def is_excluded_product_path(rel: str) -> bool:
    """Dormant mobile/FFI trees are excluded from current-product checks only."""
    return rel.startswith(EXCLUDED_PRODUCT_ROOTS)


def client_method_table_issues(kind: str, source: str) -> list[str]:
    _, pattern = CLIENT_METHOD_TABLES[kind]
    methods = re.findall(pattern, source, re.M)
    if len(methods) < 20:
        return [f"{kind}: production method table missing or incomplete ({len(methods)})"]
    issues: list[str] = []
    for name in methods:
        if name.startswith("agent.assistant."):
            issues.append(f"{kind}: removed assistant method returned: {name}")
        if name.startswith("agent.cloudNotify."):
            issues.append(f"{kind}: removed cloud notify method returned: {name}")
        if name.startswith("agent.sync."):
            issues.append(f"{kind}: removed sync method returned: {name}")
        if name.startswith("agent.remote."):
            issues.append(f"{kind}: removed cloud remote method returned: {name}")
        if name.startswith("agent.device."):
            issues.append(f"{kind}: removed cloud device method returned: {name}")
        if name.startswith(("agent.plan.", "agent.order.", "agent.referral.")):
            issues.append(f"{kind}: removed cloud billing method returned: {name}")
        if name.startswith("agent.profile."):
            issues.append(f"{kind}: removed cloud profile method returned: {name}")
        if kind == "web" and (
            name == "agent.session.get"
            or name.startswith(
                (
                    "agent.auth.",
                    "agent.plan.",
                    "agent.order.",
                    "agent.referral.",
                    "agent.cloud.",
                )
            )
        ):
            issues.append(f"{kind}: removed cloud account method returned: {name}")
    return issues


def check_client_method_tables() -> int:
    checked = 0
    for kind, (path, _) in CLIENT_METHOD_TABLES.items():
        source = read(path)
        issues = client_method_table_issues(kind, source)
        if issues:
            fail(issues[0])
        checked += 1
    print(f"OK  client method tables: {checked} files without removed client methods")
    return checked


def check_mcp_removed() -> int:
    fixture = load_fixture("rpc_surface_contract.json")["mcp_removed"]
    if (ROOT / "native/api/src/mcp.rs").exists():
        fail("native/api/src/mcp.rs must be deleted")
    allowed = fixture["allowed_negative_test_file"]
    suffixes = tuple(fixture["forbidden_source_suffixes"])
    scanned = 0
    for base in ["native", "crates/settings/src", "web/src"]:
        for path in (ROOT / base).rglob("*"):
            if not path.is_file() or path.suffix not in suffixes:
                continue
            rel = path.relative_to(ROOT).as_posix()
            if is_excluded_product_path(rel):
                continue
            if rel == allowed:
                continue
            if "mcp" in path.read_text(encoding="utf-8", errors="ignore").lower():
                fail(f"MCP reference remains in product source: {rel}")
            scanned += 1
    spec = json.loads(read("website-v2/public/openapi.json"))
    if "/mcp" in (spec.get("paths") or {}):
        fail("website-v2/public/openapi.json still documents /mcp")
    if any(str(tag.get("name", "")).lower() == "mcp" for tag in spec.get("tags", [])):
        fail("website-v2/public/openapi.json still has an mcp tag")
    tests = read(allowed)
    for function in fixture["negative_tests"]:
        if not re.search(rf"\bfn\s+{re.escape(function)}\s*\(", tests):
            fail(f"missing P05 MCP negative test: {function}")
    print(f"OK  MCP removed: product_files_scanned={scanned} negative_tests={len(fixture['negative_tests'])}")
    return scanned


def check_test_evidence() -> int:
    fixture = load_fixture("test_evidence.json")
    total_functions = 0
    for case in fixture["cases"]:
        if case["level"] not in fixture["levels"]:
            fail(f"unknown test level in {case['id']}: {case['level']}")
        for target in case["targets"]:
            text = read(target["file"])
            for function in target["functions"]:
                if not re.search(rf"\bfn\s+{re.escape(function)}\s*\(", text):
                    fail(f"required test missing: {case['id']} :: {target['file']} :: {function}")
                total_functions += 1
    print(
        f"OK  test evidence: cases={len(fixture['cases'])} "
        f"required_functions={total_functions}"
    )
    return total_functions


def outbound_baseline_issues(fixture: dict) -> list[str]:
    issues: list[str] = []
    for anchor in fixture["anchors"]:
        text = read(anchor["file"])
        if anchor["needle"] and anchor["needle"] not in text:
            issues.append(
                f"outbound baseline anchor drift: {anchor['id']} ({anchor['file']})"
            )
    for removed in fixture.get("removed", []):
        if (ROOT / removed["file"]).exists():
            issues.append(f"outbound baseline removal incomplete: {removed['file']}")
    for item in fixture.get("forbidden_tokens", []):
        target = ROOT / item["file"]
        if target.is_dir():
            sources = [
                (
                    path.relative_to(ROOT).as_posix(),
                    path.read_text(encoding="utf-8", errors="ignore"),
                )
                for path in sorted(target.rglob("*.rs"))
                if path.is_file()
            ]
        else:
            sources = [(item["file"], read(item["file"]))]
        for source_path, text in sources:
            for token in item["tokens"]:
                if token in text:
                    issues.append(
                        f"outbound baseline forbidden token returned: {source_path} :: {token}"
                    )
    return issues


def check_outbound_baseline() -> int:
    fixture = load_fixture("outbound_baseline.json")
    issues = outbound_baseline_issues(fixture)
    if issues:
        fail(issues[0])
    print(f"OK  outbound baseline anchors: {len(fixture['anchors'])} (removal targets, not exceptions)")
    return len(fixture["anchors"])


def check_p06_outbound() -> int:
    fixture = load_fixture("p06_outbound_contract.json")
    for rel in fixture["removed_files"]:
        if (ROOT / rel).exists():
            fail(f"P06 outbound removal incomplete, file still exists: {rel}")
    checked = 0
    for item in fixture["forbidden_source"]:
        text = read(item["file"])
        for token in item["tokens"]:
            if token in text:
                fail(f"P06 outbound marker remains: {item['file']} :: {token}")
            checked += 1
    for item in fixture["required_tests"]:
        text = read(item["file"])
        if not re.search(rf"\bfn\s+{re.escape(item['function'])}\s*\(", text):
            fail(f"missing P06 outbound test: {item['file']} :: {item['function']}")
        checked += 1
    print(
        f"OK  P06 outbound: removed={len(fixture['removed_files'])} "
        f"forbidden_tokens={checked} tests={len(fixture['required_tests'])}"
    )
    return checked


GPUI_SYNC_FORBIDDEN = (
    "AGENT_SYNC_",
    "SyncScopeView",
    "SyncConsentUi",
    "PluginSync",
    "sync_consent",
    "sync_key_state",
    "set_sync_local_only",
    "sync_members",
    "sync_drafts",
    "accept_sync_pending",
    "sync_status",
    "AccountCommand::Sync",
)


def gpui_sync_markers(source: str) -> list[str]:
    return [token for token in GPUI_SYNC_FORBIDDEN if token in source]


def check_gpui_sync_removed() -> int:
    removed = [
        "crates/settings/src/store/sync.rs",
        "crates/settings/src/sections/sync_mark.rs",
        "crates/settings/src/sections/webhook_sync.rs",
        "crates/account/src/sync_scope.rs",
        "crates/account/src/sync_view.rs",
        "crates/account/src/sync_view/editor.rs",
        "crates/account/src/sync_view/history.rs",
        "crates/account/src/sync_view/pending.rs",
        "crates/account/src/dialogs/sync.rs",
        "crates/extensions/src/pages/sync_consent.rs",
        "crates/extensions/src/components/plugin_sync.rs",
        "crates/rss/src/sync.rs",
    ]
    for rel in removed:
        if (ROOT / rel).exists():
            fail(f"GPUI sync UI removal incomplete, file still exists: {rel}")
    checked = 0
    for base in [
        "crates/settings/src",
        "crates/account/src",
        "crates/extensions/src",
        "crates/rss/src",
        "crates/app/src",
    ]:
        for path in (ROOT / base).rglob("*.rs"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            markers = gpui_sync_markers(text)
            if markers:
                fail(
                    "GPUI sync UI marker returned: "
                    f"{path.relative_to(ROOT).as_posix()} :: {markers[0]}"
                )
            checked += len(GPUI_SYNC_FORBIDDEN)
    print(
        f"OK  GPUI sync UI removed: files_absent={len(removed)} "
        f"forbidden_tokens_checked={checked}"
    )
    return checked


def check_gpui_offline_removed() -> int:
    removed = [
        "crates/offline/Cargo.toml",
        "crates/app/src/offline_visibility.rs",
    ]
    for rel in removed:
        if (ROOT / rel).exists():
            fail(f"GPUI cloud offline removal incomplete, file still exists: {rel}")
    app_manifest = read("crates/app/Cargo.toml")
    if "fluxdown_ui_offline" in app_manifest:
        fail("GPUI cloud offline dependency returned in crates/app/Cargo.toml")
    markers = [
        "fluxdown_ui_offline",
        "OfflineView",
        "AgentOfflinePort",
        "offline_visibility",
        "offline_available",
        "build_offline_items",
        "OfflineDraft",
        "OfflineItem",
        "with_offline_submit",
        "set_offline_available",
        "ActivityEntry::Offline",
        "downloadToCloudOffline",
    ]
    checked = 0
    for base in ["crates/app/src", "crates/downloads/src"]:
        for path in (ROOT / base).rglob("*.rs"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in markers:
                if marker in text:
                    fail(
                        "GPUI cloud offline marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
                checked += 1
    print(
        f"OK  GPUI cloud offline UI removed: files_absent={len(removed)} "
        f"markers_checked={checked}"
    )
    return checked


def check_cloud_offline_backend_removed() -> int:
    removed = [
        "native/agent/src/offline/cloud.rs",
        "native/agent/src/offline/paths.rs",
        "native/agent/src/offline/resolve.rs",
        "native/agent/src/offline/mod.rs",
        "native/agent/src/offline/renew.rs",
        "native/agent/src/offline/request.rs",
        "native/agent/src/offline/tests.rs",
        "native/agent/src/offline/flow_tests.rs",
        "native/protocol/src/cloud_offline.rs",
        "native/offline_worker/Cargo.toml",
    ]
    for rel in removed:
        if (ROOT / rel).exists():
            fail(f"cloud offline backend removal incomplete, file still exists: {rel}")
    markers = [
        "OfflineService",
        "offline_bindings",
        "OfflineBinding",
        "merge_offline_request",
        "take_for_offline",
        "settle_offline",
        "offline_visibility",
        "fn offline_request",
    ]
    checked = 0
    for path in (ROOT / "native/agent/src").rglob("*.rs"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if path.name == "gateway.rs":
            # The authenticated-RPC regression intentionally names removed methods.
            text = text.split("mod tests", 1)[0]
        for marker in markers:
            if marker in text:
                fail(
                    "cloud offline backend marker returned: "
                    f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                )
            checked += 1
    method_src = read("native/protocol/src/method.rs")
    for marker in ["AGENT_OFFLINE_", "CAPABILITY_AGENT_OFFLINE"]:
        if marker in method_src:
            fail(f"cloud offline protocol marker returned: {marker}")
        checked += 1
    lib_src = read("native/protocol/src/lib.rs")
    if "cloud_offline" in lib_src:
        fail("cloud offline protocol module re-export returned")
    error_src = read("native/protocol/src/error.rs")
    for marker in [
        "OfflineDisabled",
        "OfflineQuotaExceeded",
        "OfflineSourceInvalid",
        "OfflineDeliveryUnavailable",
        "OfflineContentBlocked",
        "OfflineNotReady",
        "OfflineSourceUnsupported",
        "OfflineDeliveryMonthlyExceeded",
        "OfflineDeliveryDailyExceeded",
    ]:
        if marker in error_src:
            fail(f"cloud offline error reason returned: {marker}")
        checked += 1
    print(
        f"OK  cloud offline backend removed: files_absent={len(removed)} "
        f"markers_checked={checked}"
    )
    return checked


def check_product_build_scope() -> int:
    manifest = tomllib.loads(read("Cargo.toml"))
    workspace = manifest.get("workspace", {})
    forbidden = {
        "fluxdown_offline_worker",
        "fluxdown-offline-worker",
        "fluxdown_ui_offline",
    }
    forbidden_product_tokens = forbidden | {
        "fluxdown_cli",
        "fluxdown_nmh",
        "fluxdown_mobile",
    }
    checked = 0
    for pattern in workspace.get("members", []):
        glob_pattern = pattern if pattern.endswith("Cargo.toml") else f"{pattern}/Cargo.toml"
        for path in sorted(ROOT.glob(glob_pattern)):
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            name = (data.get("package") or {}).get("name", "")
            if name in forbidden:
                fail(f"forbidden workspace member in retained product scope: {name}")
            checked += 1
    for item in workspace.get("default-members", []):
        if any(token in str(item) for token in forbidden):
            fail(f"forbidden workspace default member: {item}")
        checked += 1
    windows = read("scripts/local/platform/build_windows_portable.py")
    dockerfile = read("docker/server.Dockerfile")
    docker_script = read("scripts/local/platform/build_docker.py")
    for rel_path, text in [
        ("scripts/local/platform/build_windows_portable.py", windows),
        ("docker/server.Dockerfile", dockerfile),
        ("scripts/local/platform/build_docker.py", docker_script),
    ]:
        for token in forbidden_product_tokens:
            if token in text:
                fail(f"forbidden product build token in {rel_path}: {token}")
            checked += 1
    main_exes = re.search(r"MAIN_EXES\s*=\s*\[(.*?)\]", windows, re.S)
    assert main_exes is not None
    names = set(re.findall(r'"([^"]+\.exe)"', main_exes.group(1)))
    if names != {"fluxdown-desktop.exe", "fluxdown-agent.exe", "fluxdownd.exe"}:
        fail(f"Windows portable executable scope drift: {sorted(names)}")
    cargo_lines = "\n".join(
        line for line in dockerfile.splitlines() if "cargo " in line
    )
    docker_packages = set(re.findall(r"-p\s+([a-zA-Z0-9_]+)", cargo_lines))
    if not docker_packages or not docker_packages <= {"fluxdown_agent", "fluxdown_daemon"}:
        fail(f"Docker build package scope drift: {sorted(docker_packages)}")
    for required in [
        "COPY --from=server /usr/local/bin/fluxdown-agent /usr/local/bin/fluxdownd /app/",
        "cargo build --release --locked -p fluxdown_agent --features web-ui",
        "cargo build --release --locked -p fluxdown_daemon",
    ]:
        if required not in dockerfile:
            fail(f"Docker scope assertion missing: {required!r}")
    print(
        f"OK  product build scope: workspace_members={checked} "
        f"windows_exes={len(names)} docker_packages={len(docker_packages)}"
    )
    return checked


def check_web_cloud_account_removed() -> int:
    removed_files = [
        "web/src/shell/AccountMenu.tsx",
        "web/src/shell/AccountAvatar.tsx",
        "web/src/shell/accountAvatarState.ts",
        "web/src/lib/cloud-presence.ts",
        "web/src/pages/settings/sections/account/AuthDialogs.tsx",
        "web/src/pages/settings/sections/account/ProfileCard.tsx",
        "web/src/pages/settings/sections/account/SecurityCard.tsx",
        "web/src/pages/settings/sections/account/DevicesCard.tsx",
        "web/src/pages/settings/sections/account/PlanDialog.tsx",
        "web/src/pages/settings/sections/account/PlanBadge.tsx",
        "web/src/pages/settings/sections/account/CloudFeaturesCard.tsx",
        "web/src/pages/settings/sections/account/AvatarCropDialog.tsx",
        "web/src/pages/settings/sections/account/PasswordDialogs.tsx",
        "web/src/pages/settings/sections/account/billing.ts",
        "web/src/pages/settings/sections/account/deviceList.ts",
        "web/src/pages/settings/sections/account/planBadgeText.ts",
        "web/src/pages/settings/sections/account/profileEditing.ts",
        "web/src/pages/settings/sections/account/passwordRules.ts",
        "web/src/pages/settings/sections/account/sentCodes.ts",
        "web/src/pages/settings/sections/account/useCodeForm.ts",
        "web/src/pages/settings/sections/account/sessionNotice.ts",
        "web/src/lib/rpc/protocol/avatar.test.ts",
    ]
    for rel in removed_files:
        if (ROOT / rel).exists():
            fail(f"Web cloud account removal incomplete, file still exists: {rel}")
    for rel in [
        "web/src/pages/auth/LoginPage.tsx",
        "web/src/pages/auth/SetupPage.tsx",
        "web/src/lib/access/setup.ts",
        "web/src/pages/settings/sections/account/AccountSettings.tsx",
        "web/src/pages/settings/sections/account/PairedDevicesCard.tsx",
        "web/src/pages/settings/sections/account/AddDeviceDialog.tsx",
        "web/src/pages/settings/sections/account/pairing.ts",
    ]:
        if not (ROOT / rel).is_file():
            fail(f"local login/LAN page file missing: {rel}")
    markers = [
        "rpc.agent.auth.",
        "rpc.agent.profile.",
        "rpc.agent.device.",
        "rpc.agent.plan.",
        "rpc.agent.order.",
        "rpc.agent.referral.",
        "METHOD.AGENT_AUTH_",
        "METHOD.AGENT_PROFILE_",
        "METHOD.AGENT_DEVICE_",
        "METHOD.AGENT_PLAN_",
        "METHOD.AGENT_ORDER_",
        "METHOD.AGENT_REFERRAL_",
        "AGENT_SESSION_GET",
        "AGENT_CLOUD_ENDPOINT_",
        "LoginDialog",
        "RegisterDialog",
        "AccountMenu",
        "AccountAvatar",
        "accountAvatarOf",
        "useAccountAvatar",
        "cloudPresenceKnown",
        "snapshot.session",
    ]
    checked = 0
    for path in sorted((ROOT / "web/src").rglob("*")):
        if path.suffix not in {".ts", ".tsx"} or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker in text:
                fail(
                    "Web cloud account marker returned: "
                    f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                )
        checked += 1
    print(
        f"OK  Web cloud account removed: files_absent={len(removed_files)} "
        f"local_files_retained=7 source_files_checked={checked}"
    )
    return checked


CLOUD_DEVICE_REMOVED_MARKERS = [
    "CloudDevice",
    "CloudDevicesChanged",
    "cloud_devices_from_value",
    "AGENT_DEVICE_LIST",
    "AGENT_DEVICE_RENAME",
    "AGENT_DEVICE_DELETE",
    "AGENT_DEVICE_DISCONNECT",
]


CLOUD_BILLING_REMOVED_MARKERS = [
    "AGENT_PLAN_LIST",
    "AGENT_ORDER_CREATE",
    "AGENT_ORDER_GET",
    "AGENT_ORDER_LIST",
    "AGENT_REFERRAL_SUMMARY",
    "AGENT_REFERRAL_LIST_CODES",
    "AGENT_REFERRAL_CREATE_CODE",
    "AGENT_REFERRAL_DELETE_CODE",
    "AGENT_REFERRAL_LIST_RECORDS",
    "AGENT_REFERRAL_VALIDATE",
    "CAPABILITY_AGENT_BILLING",
    "CAPABILITY_AGENT_REFERRALS",
    "CloudOrder",
    "CloudReferral",
    "PaymentDisabled",
    "PaymentGatewayFailed",
    "PlanNotPurchasable",
    "PlanAlreadyOwned",
    "PlanNotUpgrade",
    "PlanTierNotHigher",
    "SubscriptionConflict",
    "ReferralCodeInvalid",
    "ReferralSelfUse",
    "ReferralAlreadyUsed",
    "ReferralPlanExcluded",
    "ReferralCodeTaken",
    "/api/v1/plans/catalog",
    "/api/v1/orders",
    "/api/v1/referral",
    "fn order_get",
    "referral_list_codes",
    "referral_delete_code",
    "referral_list_records",
    "referral_validate",
]


def check_cloud_billing_removed() -> int:
    for rel, markers in {
        "native/protocol/src/method.rs": CLOUD_BILLING_REMOVED_MARKERS[:12],
        "native/protocol/src/error.rs": CLOUD_BILLING_REMOVED_MARKERS[14:26],
        "native/protocol/src/agent.rs": ["CloudOrder", "CloudReferral", "default_order_status"],
        "native/protocol/src/lib.rs": ["CloudOrder", "CloudReferral"],
        "native/agent/src/gateway.rs": [
            "CAPABILITY_AGENT_BILLING",
            "CAPABILITY_AGENT_REFERRALS",
            "fn order_get",
            "fn referral_list_codes",
            "fn referral_delete_code",
            "fn referral_list_records",
            "fn referral_validate",
        ],
        "web/src/lib/rpc/protocol/error.ts": [
            "paymentDisabled",
            "paymentGatewayFailed",
            "planNotPurchasable",
            "planAlreadyOwned",
            "planNotUpgrade",
            "planTierNotHigher",
            "subscriptionConflict",
            "referralCodeInvalid",
            "referralSelfUse",
            "referralAlreadyUsed",
            "referralPlanExcluded",
            "referralCodeTaken",
        ],
        "web/src/pages/settings/sections/account/errorText.ts": [
            "accountPlanError",
            "accountReferralCodeTaken",
        ],
    }.items():
        text = read(rel)
        for marker in markers:
            if marker in text:
                fail(f"cloud billing API marker returned: {rel} :: {marker}")
    for base in ["native/protocol/src", "native/agent/src", "web/src", "crates/downloads/src", "crates/settings/src"]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for marker in CLOUD_BILLING_REMOVED_MARKERS:
                if marker in text:
                    fail(
                        "cloud billing API marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("native/protocol/src/agent.rs", "pub struct AgentPreferencesDto"),
        ("native/protocol/src/method.rs", "AGENT_PLUGIN_FAVORITE_LIST"),
        ("native/agent/src/gateway.rs", "AGENT_LINK_"),
        ("web/src/lib/rpc/protocol/agent.ts", "GatewayStatusDto"),
    ]:
        if marker not in read(rel):
            fail(f"cloud billing removal lost retained marker: {rel} :: {marker}")
    print("OK  cloud plan/order/referral APIs removed; CloudPlan session metadata retained")
    return 1


CLOUD_PROFILE_REMOVED_MARKERS = [
    "AGENT_PROFILE_",
    "CloudProfile",
    "ProfileAvatarSetParams",
    "AvatarCrop",
    "AVATAR_SOURCE_MAX_BYTES",
    "avatar_url",
    "profile_refreshes",
    "persist_profile",
    "profile_call",
    "refresh_profile",
    "upload_avatar",
    "resolve_avatar",
    "decode_avatar",
    "normalize_avatar",
    "profile_request",
    "fn set_avatar",
    "fn clear_avatar",
    "fn delete_account",
    "/api/v1/me/avatar",
    "/origin-id",
    "/nickname",
    "/delete/code",
    "OriginIdTaken",
    "OriginIdChangeNotAllowed",
    "OriginIdAlreadyChanged",
    "StorageUnavailable",
]


def check_cloud_profile_api_removed() -> int:
    for rel, markers in {
        "native/protocol/src/method.rs": ["AGENT_PROFILE_"],
        "native/protocol/src/agent.rs": [
            "CloudProfile",
            "ProfileAvatarSetParams",
            "AvatarCrop",
            "AVATAR_SOURCE_MAX_BYTES",
            "avatar_url",
        ],
        "native/protocol/src/lib.rs": [
            "CloudProfile",
            "ProfileAvatarSetParams",
            "AvatarCrop",
            "AVATAR_SOURCE_MAX_BYTES",
        ],
        "native/protocol/src/error.rs": [
            "OriginIdTaken",
            "OriginIdChangeNotAllowed",
            "OriginIdAlreadyChanged",
            "StorageUnavailable",
        ],
        "native/agent/src/gateway.rs": [
            "AGENT_PROFILE_",
            "fn profile_request",
            "fn set_avatar",
            "fn clear_avatar",
            "fn delete_account",
            "resolve_avatar_value",
        ],
        "web/src/lib/rpc/protocol/error.ts": [
            "originIdTaken",
            "originIdChangeNotAllowed",
            "originIdAlreadyChanged",
            "storageUnavailable",
        ],
        "web/src/lib/rpc/protocol/agent.ts": ["avatarUrl"],
        "web/src/pages/settings/sections/account/errorText.ts": ["accountOriginIdError"],
    }.items():
        text = read(rel)
        for marker in markers:
            if marker in text:
                fail(f"cloud profile API marker returned: {rel} :: {marker}")
    for base in ["native/protocol/src", "native/agent/src", "web/src"]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for marker in CLOUD_PROFILE_REMOVED_MARKERS:
                if marker in text:
                    fail(
                        "cloud profile API marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("native/protocol/src/agent.rs", "pub struct AgentPreferencesDto"),
        ("native/protocol/src/method.rs", "AGENT_PREFERENCES_PATCH"),
        ("native/agent/src/gateway.rs", "AGENT_LINK_"),
        ("web/src/lib/rpc/protocol/agent.ts", "GatewayStatusDto"),
    ]:
        if marker not in read(rel):
            fail(f"cloud profile removal lost retained marker: {rel} :: {marker}")
    print("OK  cloud profile/avatar APIs removed; local auth and LAN retained")
    return 1


CLOUD_RUNTIME_REMOVED_MARKERS = [
    "AGENT_CLOUD_ENDPOINT_",
    "CloudEndpointDto",
    "CloudEndpointSetParams",
    "cloud_base_url_override",
    "restore_endpoint_override",
    "set_endpoint",
    "ENDPOINT_EDITABLE",
    "CloudApi",
    "MemberCredentials",
    "MemberTokenSource",
    "member_download_token",
    "DOWNLOAD_UNLIMITED",
    "with_cloud",
    "member_tokens",
    "server_now_ms",
    "clock_offset_ms",
    "issued_elsewhere",
    "parse_http_date_ms",
]


def check_cloud_runtime_dependencies_removed() -> int:
    for rel in [
        "native/agent/src/cloud/api.rs",
        "native/agent/src/update/member.rs",
    ]:
        if (ROOT / rel).exists():
            fail(f"cloud runtime dependency removal incomplete, file still exists: {rel}")
    for rel, markers in {
        "native/protocol/src/method.rs": ["AGENT_CLOUD_ENDPOINT_"],
        "native/protocol/src/agent.rs": ["CloudEndpointDto", "CloudEndpointSetParams"],
        "native/protocol/src/lib.rs": ["CloudEndpointDto", "CloudEndpointSetParams"],
        "native/agent/src/gateway.rs": [
            "AGENT_CLOUD_ENDPOINT_",
            "CloudApi",
            "fn cloud_value",
            "fn cloud_error_data",
        ],
        "native/agent/src/runtime.rs": [
            "CloudApi",
            "cloud_api",
            "with_cloud",
            "restore_endpoint_override",
        ],
        "native/agent/src/embedded.rs": ["CloudApi", "member_tokens", "MemberTokenSource"],
        "native/agent/src/nmh.rs": ["CloudApi", "with_cloud"],
        "native/agent/src/state.rs": ["cloud_base_url_override", "pub issuer"],
    }.items():
        text = read(rel)
        for marker in markers:
            if marker in text:
                fail(f"cloud runtime dependency marker returned: {rel} :: {marker}")
    for base in ["native/protocol/src", "native/agent/src", "web/src", "crates/downloads/src", "crates/settings/src"]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for marker in CLOUD_RUNTIME_REMOVED_MARKERS:
                if marker in text:
                    fail(
                        "cloud runtime dependency marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("native/agent/src/state.rs", "pub struct AgentState"),
        ("native/agent/src/gateway.rs", "pub struct GatewayService"),
        ("native/agent/src/restart.rs", "pub struct RestartPlan"),
        ("native/agent/src/gateway.rs", "AGENT_LINK_"),
    ]:
        if marker not in read(rel):
            fail(f"cloud runtime dependency removal lost retained marker: {rel} :: {marker}")
    print("OK  cloud endpoint/config/update-member dependencies removed")
    return 1


CLOUD_AUTH_REMOVED_MARKERS = [
    "AGENT_AUTH_",
    "AGENT_SESSION_GET",
    "CAPABILITY_AGENT_AUTH",
    "CloudAuthService",
    "CloudClient",
    "CloudCredentials",
    "AgentSessionDto",
    "AgentLoginResult",
    "AuthVerificationDto",
    "CloudConnectionDto",
    "CloudConnectionState",
    "CloudConnectionChanged",
    "CloudUser",
    "CloudPlan",
    "CloudSubscription",
    "Entitlements",
    "SessionDeviceDto",
    "SessionChanged",
    "SessionRevoked",
    "cloudConnectionChanged",
    "sessionChanged",
    "sessionRevoked",
    "fluxcloud_base_url",
    "start_cloud_services",
    "CloudServices",
]


def check_cloud_auth_removed() -> int:
    for rel in [
        "native/agent/src/cloud/auth.rs",
        "native/agent/src/cloud/client.rs",
        "native/agent/src/cloud/models.rs",
        "native/agent/src/cloud/mod.rs",
    ]:
        if (ROOT / rel).exists():
            fail(f"cloud auth removal incomplete, file still exists: {rel}")
    for rel, markers in {
        "native/protocol/src/method.rs": [
            "AGENT_AUTH_",
            "AGENT_SESSION_GET",
            "CAPABILITY_AGENT_AUTH",
        ],
        "native/protocol/src/agent.rs": [
            "AgentSessionDto",
            "AgentLoginResult",
            "AuthVerificationDto",
            "CloudUser",
            "CloudPlan",
            "CloudSubscription",
            "CloudConnection",
            "SessionDeviceDto",
            "Entitlements",
        ],
        "native/protocol/src/event.rs": [
            "SessionChanged",
            "SessionRevoked",
            "CloudConnectionChanged",
            "pub session",
            "cloud_connection",
        ],
        "native/agent/src/gateway.rs": [
            "CloudAuthService",
            "AGENT_SESSION_GET",
            "CAPABILITY_AGENT_AUTH",
            "auth: Arc<",
        ],
        "native/agent/src/runtime.rs": [
            "fluxcloud_base_url",
            "CloudServices",
            "start_cloud_services",
            "CloudAuthService",
        ],
        "native/agent/src/embedded.rs": [
            "fluxcloud_base_url",
            "CloudServices",
            "start_cloud_services",
        ],
        "native/agent/src/state.rs": [
            "CloudCredentials",
            "AgentSessionDto",
            "pub credentials",
            "pub session",
        ],
        "native/agent/src/diagnostics.rs": ["signedIn"],
        "crates/settings/src/store.rs": [
            "AgentSessionDto",
            "SessionChanged",
            "fn session(",
        ],
        "crates/downloads/src/pages/downloads.rs": ["SessionChanged"],
        "crates/extensions/src/lib.rs": ["SessionChanged", "snapshot.session"],
        "web/src/lib/rpc/protocol/event.ts": [
            "AgentSessionDto",
            "CloudConnectionDto",
            "sessionChanged",
            "sessionRevoked",
            "cloudConnectionChanged",
        ],
        "web/src/lib/rpc/protocol/agent.ts": [
            "AgentSessionDto",
            "CloudUser",
            "CloudPlan",
            "CloudSubscription",
            "CloudConnection",
            "SessionDeviceDto",
            "Entitlements",
        ],
        "web/src/lib/rpc/apply.ts": [
            "sessionChanged",
            "cloudConnectionChanged",
            "sessionRevoked",
            "cloudConnection",
        ],
    }.items():
        text = read(rel)
        for marker in markers:
            if marker in text:
                fail(f"cloud auth marker returned: {rel} :: {marker}")
    for base in [
        "native/protocol/src",
        "native/agent/src",
        "web/src",
        "crates/downloads/src",
        "crates/settings/src",
        "crates/extensions/src",
    ]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            if path.name.endswith(".test.ts") or path.name.endswith(".test.tsx"):
                continue
            if path.relative_to(ROOT).as_posix() == "web/src/lib/rpc/protocol/rpc.ts":
                continue
            text = path.read_text(encoding="utf-8")
            for marker in CLOUD_AUTH_REMOVED_MARKERS:
                if marker in text:
                    fail(
                        "cloud auth marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("native/protocol/src/method.rs", "CAPABILITY_AGENT_DEVICE_LINK"),
        ("native/protocol/src/method.rs", "AGENT_PREFERENCES_PATCH"),
        ("native/protocol/src/agent.rs", "pub struct AgentPreferencesDto"),
        ("native/protocol/src/event.rs", "pub struct AgentSnapshot"),
        ("native/agent/src/gateway.rs", "pub struct GatewayService"),
        ("native/agent/src/gateway.rs", "mod session_auth;"),
        ("native/agent/src/gateway.rs", "AGENT_LINK_"),
        ("native/agent/src/server_mode.rs", "AuthThrottle"),
        ("native/agent/src/state.rs", "pub struct AgentState"),
        ("native/agent/src/runtime.rs", "finalize_device_identity"),
        ("web/src/lib/rpc/protocol/agent.ts", "GatewayStatusDto"),
        ("web/src/lib/rpc/protocol/event.ts", "linkDiscoveredChanged"),
    ]:
        if marker not in read(rel):
            fail(f"cloud auth removal lost retained marker: {rel} :: {marker}")
    print("OK  FluxCloud login/register/token refresh removed; local auth, LAN and downloads retained")
    return 1


def check_cloud_runtime_assembly_and_state_cleaned() -> int:
    for rel, markers in {
        "native/agent/src/gateway.rs": [
            "Lane::Cloud",
            "CLOUD_PREFIXES",
            "self.cloud",
            "RequestLanes.cloud",
        ],
        "native/agent/src/runtime.rs": [
            "CloudServices",
            "start_cloud_services",
            "fluxcloud_base_url",
        ],
        "native/agent/src/embedded.rs": [
            "CloudServices",
            "start_cloud_services",
            "fluxcloud_base_url",
        ],
    }.items():
        text = read(rel)
        for marker in markers:
            if marker in text:
                fail(f"cloud runtime assembly marker returned: {rel} :: {marker}")
    for rel, marker in [
        ("native/agent/src/gateway.rs", "Lane::Plugin"),
        ("native/agent/src/gateway.rs", "PLUGIN_PREFIXES"),
        ("native/agent/src/gateway.rs", "mod session_auth;"),
        ("native/agent/src/runtime.rs", "migrate_legacy_cloud_bindings"),
        ("native/agent/src/embedded.rs", "migrate_legacy_cloud_bindings"),
        ("native/agent/src/state.rs", "LEGACY_CLOUD_BINDING_KEYS"),
        ("native/agent/src/state.rs", "cloudBaseUrlOverride"),
        ("native/agent/src/state.rs", "migrate_legacy_cloud_bindings"),
    ]:
        if marker not in read(rel):
            fail(f"cloud runtime assembly cleanup lost retained marker: {rel} :: {marker}")
    print("OK  cloud client assembly and legacy state cleanup retained; local lanes/auth intact")
    return 1


def check_update_runtime_removed() -> int:
    for rel in [
        "native/agent/src/update/mod.rs",
        "native/agent/src/update/download.rs",
        "native/agent/src/update/release.rs",
        "native/agent/src/update/windows_portable.rs",
        "native/agent/src/update/install/mod.rs",
    ]:
        if (ROOT / rel).exists():
            fail(f"update runtime removal incomplete, file still exists: {rel}")
    markers = [
        "UpdateService",
        "DEFAULT_API_BASES",
        "UpdateStatusDto",
        "UpdateChanged",
        "UpdatePhase",
        "UpdateFailure",
        "UpdateInstallKind",
        "UpdateManualReason",
        "ReleaseNoteDto",
    ]
    for base in ["native/agent/src", "native/protocol/src", "crates", "web/src"]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            if "target" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            for marker in markers:
                if marker in text:
                    fail(
                        "update runtime marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("native/agent/src/restart.rs", "pub struct RestartPlan"),
        ("native/agent/src/restart.rs", "desktop_relaunch"),
        ("native/agent/src/restart.rs", "scheduled_server_restart"),
        ("native/agent/src/bundle_watch.rs", "current_exe_path"),
        ("native/agent/src/gateway.rs", "removed_update_rpcs_over_authenticated_rpc_are_rejected"),
        ("native/protocol/src/event.rs", "pub struct AgentSnapshot"),
        ("native/engine/src/db.rs", "auto_check_update"),
    ]:
        if marker not in read(rel):
            fail(f"update runtime removal lost retained marker: {rel} :: {marker}")
    print("OK  update service/state/protocol removed; local restart and about/version retained")
    return 1


def check_official_update_entry_removed() -> int:
    markers = [
        "WindowKey::UpdatePrompt",
        "checkUpdate",
        "installUpdate",
        "downloadUpdate",
        "autoCheckUpdate",
        "updateChannel",
        "silentAutoUpdate",
        "updateAvailableToast",
        "updateRestartNow",
        "general.update_channel",
        "general.auto_check_update",
        "general.silent_auto_update",
    ]
    for base in ["crates/app/src", "crates/settings/src", "web/src"]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for marker in markers:
                if marker in text:
                    fail(
                        "official update entry marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("crates/settings/src/sections/about.rs", "currentVersion"),
        ("crates/settings/src/sections/about.rs", "settingsCatAbout"),
        ("web/src/pages/settings/sections/about/AboutSettings.tsx", "currentVersion"),
        ("web/src/pages/settings/categories.ts", "settingsCatAbout"),
        ("web/src/shell/UpdateStatus.tsx", "connection.restarting"),
        ("native/engine/src/db.rs", "auto_check_update"),
    ]:
        if marker not in read(rel):
            fail(f"official update entry removal lost retained marker: {rel} :: {marker}")
    print("OK  official in-app update entries/settings removed; about/version and restart overlay retained")
    return 1


def check_cloud_device_api_removed() -> int:
    for rel, markers in {
        "native/protocol/src/agent.rs": ["CloudDevice", "effective_path_style"],
        "native/protocol/src/event.rs": ["cloud_devices", "CloudDevicesChanged", "CloudDevice"],
        "native/protocol/src/method.rs": [
            "AGENT_DEVICE_LIST",
            "AGENT_DEVICE_RENAME",
            "AGENT_DEVICE_DELETE",
            "AGENT_DEVICE_DISCONNECT",
        ],
        "native/agent/src/gateway.rs": [
            "device_list(",
            "device_rename(",
            "device_delete(",
            "device_disconnect(",
            "cloud_devices_from_value",
            "CloudDevicesChanged",
        ],
        "crates/downloads/src/model/devices.rs": ["CloudDevice", "other_devices("],
        "crates/settings/src/store.rs": ["cloud_devices", "CloudDevicesChanged"],
        "web/src/lib/rpc/protocol/event.ts": ["cloudDevices", "cloudDevicesChanged"],
        "web/src/lib/rpc/protocol/agent.ts": ["CloudDevice"],
        "web/src/lib/rpc/apply.ts": ["cloudDevices", "cloudDevicesChanged"],
    }.items():
        text = read(rel)
        for marker in markers:
            if marker in text:
                fail(f"cloud device API marker returned: {rel} :: {marker}")
    for base in ["native/agent/src", "native/protocol/src", "crates/downloads/src", "crates/settings/src", "web/src"]:
        for path in sorted((ROOT / base).rglob("*")):
            if path.suffix not in {".rs", ".ts", ".tsx"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for marker in CLOUD_DEVICE_REMOVED_MARKERS:
                if marker in text:
                    fail(
                        "cloud device API marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
    for rel, marker in [
        ("native/protocol/src/method.rs", "CAPABILITY_AGENT_DEVICE_LINK"),
        ("native/protocol/src/agent.rs", "pub struct AgentPreferencesDto"),
        ("native/agent/src/gateway.rs", "AGENT_LINK_"),
        ("web/src/lib/rpc/protocol/agent.ts", "GatewayStatusDto"),
    ]:
        if marker not in read(rel):
            fail(f"cloud device removal lost local/retained marker: {rel} :: {marker}")
    print("OK  cloud device API removed; LAN pairing and local device identity retained")
    return 1


GPUI_ACCOUNT_MARKERS = [
    "AccountRailButton",
    "open_plan_purchase",
    "AccountCommand::Auth",
    "AccountCommand::Profile",
    "AccountCommand::Device",
    "AccountCommand::Plan",
    "AccountCommand::Order",
    "AccountCommand::Referral",
    "AccountCommand::CloudEndpoint",
    "AGENT_AUTH_",
    "AGENT_PROFILE_",
    "AGENT_DEVICE_",
    "AGENT_PLAN_",
    "AGENT_ORDER_",
    "AGENT_REFERRAL_",
    "AGENT_CLOUD_ENDPOINT_",
    "AccountHostEvent::SessionRevoked",
    "open_account",
    "fetch_avatar",
    "AccountAssets",
    "CLOUD_ICON_PATH",
    "CROWN_ICON_PATH",
    "ActivityEntry::Account",
    "settingsCatAccount",
    "accountLoginDialogTitle",
]


def check_gpui_cloud_account_removed() -> int:
    gpui_account_removed = [
        "crates/account/src/avatar.rs",
        "crates/account/src/avatar_crop.rs",
        "crates/account/src/billing.rs",
        "crates/account/src/profile_edit.rs",
        "crates/account/src/rail.rs",
        "crates/account/src/rpc.rs",
        "crates/account/src/assets.rs",
        "crates/account/src/pages/hero.rs",
        "crates/account/src/pages/profile.rs",
        "crates/account/src/pages/security.rs",
        "crates/account/src/pages/cloud_features.rs",
        "crates/account/src/pages/server_address.rs",
        "crates/account/src/dialogs/avatar_crop.rs",
        "crates/account/src/dialogs/code_step.rs",
        "crates/account/src/dialogs/email.rs",
        "crates/account/src/dialogs/login.rs",
        "crates/account/src/dialogs/password.rs",
        "crates/account/src/dialogs/password_field.rs",
        "crates/account/src/dialogs/password_reset.rs",
        "crates/account/src/dialogs/plan_purchase.rs",
        "crates/account/src/dialogs/profile.rs",
        "crates/account/src/dialogs/register.rs",
    ]
    for rel in gpui_account_removed:
        if (ROOT / rel).exists():
            fail(f"GPUI cloud account removal incomplete, file still exists: {rel}")
    for rel in [
        "crates/account/src/controller.rs",
        "crates/account/src/host.rs",
        "crates/account/src/link.rs",
        "crates/account/src/view.rs",
        "crates/account/src/pages/devices.rs",
        "crates/account/src/dialogs/add_device.rs",
        "crates/account/src/dialogs/device.rs",
        "crates/account/src/dialogs/pairing_prompt.rs",
    ]:
        if not (ROOT / rel).is_file():
            fail(f"GPUI pairing/local page file missing: {rel}")
    checked = 0
    for base in ["crates/account/src", "crates/app/src", "crates/settings/src", "crates/extensions/src"]:
        for path in sorted((ROOT / base).rglob("*.rs")):
            text = path.read_text(encoding="utf-8")
            for marker in GPUI_ACCOUNT_MARKERS:
                if marker in text:
                    fail(
                        "GPUI cloud account marker returned: "
                        f"{path.relative_to(ROOT).as_posix()} :: {marker}"
                    )
            checked += 1
    print(
        f"OK  GPUI cloud account removed: files_absent={len(gpui_account_removed)} "
        f"pairing_files_retained=8 source_files_checked={checked}"
    )
    return checked


def self_test() -> None:
    # Controlled failure samples for the method classifier.
    assert "agent.cloud.endpointGet".startswith(("agent.cloud.",))
    assert not "daemon.task.list".startswith(("agent.cloud.",))
    assert load_fixture("rpc_surface_contract.json")["sync_schema_removed"]["status"] == "removed-in-C6"
    policy = load_fixture("rpc_surface_contract.json")["protocol_methods"]
    method_src = read("native/protocol/src/method.rs")
    consts = dict(re.findall(r'pub const ([A-Z0-9_]+): &str = "([^"]+)";', method_src))
    block = re.search(
        r"pub const ALL_METHODS: &\[&str\] = &\[(.*?)\];", method_src, re.S
    )
    assert block is not None
    baseline = []
    for line in block.group(1).splitlines():
        line = line.split("//", 1)[0].strip()
        if not line:
            continue
        ident = re.match(r"^([A-Z][A-Z0-9_]*),?$", line)
        assert ident is not None
        baseline.append(consts[ident.group(1)])
    assert not protocol_method_issues(baseline, policy), "baseline policy should pass"
    restored = [*baseline, "agent.assistant.ask"]
    restored_issues = protocol_method_issues(restored, policy)
    assert any("forbidden protocol method prefix returned" in issue for issue in restored_issues)
    restored_cloud = [*baseline, "agent.cloudNotify.get"]
    restored_cloud_issues = protocol_method_issues(restored_cloud, policy)
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.cloudNotify.get" in issue
        for issue in restored_cloud_issues
    )
    restored_sync = [*baseline, "agent.sync.get"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.sync.get" in issue
        for issue in protocol_method_issues(restored_sync, policy)
    )
    restored_remote = [*baseline, "agent.remote.list"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.remote.list" in issue
        for issue in protocol_method_issues(restored_remote, policy)
    )
    restored_device = [*baseline, "agent.device.list"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.device.list" in issue
        for issue in protocol_method_issues(restored_device, policy)
    )
    for restored_method in [
        "agent.plan.list",
        "agent.order.create",
        "agent.order.get",
        "agent.order.list",
        "agent.referral.summary",
        "agent.referral.listCodes",
        "agent.referral.createCode",
        "agent.referral.deleteCode",
        "agent.referral.listRecords",
        "agent.referral.validate",
    ]:
        restored_billing = [*baseline, restored_method]
        assert any(
            "forbidden protocol method prefix returned" in issue
            and restored_method in issue
            for issue in protocol_method_issues(restored_billing, policy)
        )
    restored_profile = [*baseline, "agent.profile.changeNickname"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.profile.changeNickname" in issue
        for issue in protocol_method_issues(restored_profile, policy)
    )
    restored_cloud_endpoint = [*baseline, "agent.cloud.endpointGet"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.cloud.endpointGet" in issue
        for issue in protocol_method_issues(restored_cloud_endpoint, policy)
    )
    restored_cloud_auth = [*baseline, "agent.auth.login"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.auth.login" in issue
        for issue in protocol_method_issues(restored_cloud_auth, policy)
    )
    restored_cloud_session = [*baseline, "agent.session.get"]
    assert any(
        "forbidden protocol method prefix returned" in issue
        and "agent.session.get" in issue
        for issue in protocol_method_issues(restored_cloud_session, policy)
    )
    outbound = load_fixture("outbound_baseline.json")
    assert not outbound_baseline_issues(outbound), "outbound baseline should pass"
    assert any(
        item["file"] == "native/agent/src/device_meta.rs"
        for item in outbound.get("removed", [])
    )
    assert any(
        item["id"] == "agent-sync-module"
        for item in outbound.get("removed", [])
    )
    assert any(
        item["id"] == "agent-cloud-api-module"
        for item in outbound.get("removed", [])
    )
    probe = {
        "anchors": [],
        "removed": [{"id": "present", "file": "native/agent/src/runtime.rs"}],
        "forbidden_tokens": [
            {
                "file": "native/agent/src/runtime.rs",
                "tokens": ["fn run_agent_with_paths"],
            }
        ],
    }
    probe_issues = outbound_baseline_issues(probe)
    assert any("removal incomplete" in issue for issue in probe_issues)
    assert any("forbidden token returned" in issue for issue in probe_issues)
    directory_probe = {
        "anchors": [],
        "removed": [],
        "forbidden_tokens": [
            {
                "file": "native/agent/src",
                "tokens": ["notify_feed"],
            }
        ],
    }
    assert not outbound_baseline_issues(directory_probe)
    missing = [name for name in baseline if name != "daemon.task.list"]
    missing_issues = protocol_method_issues(missing, policy)
    assert any("preserved protocol method missing" in issue for issue in missing_issues)
    for kind, (path, _) in CLIENT_METHOD_TABLES.items():
        source = read(path)
        assert not client_method_table_issues(kind, source), f"{kind} baseline should pass"
        restored_source = source + '\nagent.assistant.ask\n'
        if kind in ("rust", "kotlin", "swift"):
            # The extra line is only a token; inject a syntactically shaped row too.
            restored_source = source + (
                '\npub const ASSISTANT_PROBE: &str = "agent.assistant.ask";\n'
                if kind == "rust"
                else 'const val assistantProbe = "agent.assistant.ask"\n'
                if kind == "kotlin"
                else 'public static let assistantProbe = "agent.assistant.ask"\n'
            )
        else:
            restored_source = source + "\n  ASSISTANT_PROBE: 'agent.assistant.ask',\n"
        assert any(
            "removed assistant method returned" in issue
            for issue in client_method_table_issues(kind, restored_source)
        )
        cloud_source = source + (
            '\npub const CLOUD_NOTIFY_PROBE: &str = "agent.cloudNotify.get";\n'
            if kind == "rust"
            else 'const val cloudNotifyProbe = "agent.cloudNotify.get"\n'
            if kind == "kotlin"
            else 'public static let cloudNotifyProbe = "agent.cloudNotify.get"\n'
            if kind == "swift"
            else "\n  CLOUD_NOTIFY_PROBE: 'agent.cloudNotify.get',\n"
        )
        assert any(
            "removed cloud notify method returned" in issue
            for issue in client_method_table_issues(kind, cloud_source)
        )
        sync_source = source + (
            '\npub const SYNC_PROBE: &str = "agent.sync.get";\n'
            if kind == "rust"
            else "\n  SYNC_PROBE: 'agent.sync.get',\n"
        )
        assert any(
            "removed sync method returned" in issue
            for issue in client_method_table_issues(kind, sync_source)
        )
        remote_source = source + (
            '\npub const REMOTE_PROBE: &str = "agent.remote.list";\n'
            if kind == "rust"
            else "\n  REMOTE_PROBE: 'agent.remote.list',\n"
        )
        assert any(
            "removed cloud remote method returned" in issue
            for issue in client_method_table_issues(kind, remote_source)
        )
        if kind == "web":
            account_source = source + "\n  ACCOUNT_PROBE: 'agent.auth.login',\n"
            assert any(
                "removed cloud account method returned" in issue
                for issue in client_method_table_issues(kind, account_source)
            )
        assert client_method_table_issues(kind, "")
    assert set(CLIENT_METHOD_TABLES) == {"rust", "web"}
    assert not any(
        is_excluded_product_path(path)
        for path, _ in CLIENT_METHOD_TABLES.values()
    )
    assert is_excluded_product_path("native/mobile/src/sections.rs")
    assert is_excluded_product_path("mobile/Android/app/src/main/Main.kt")
    assert not is_excluded_product_path("native/agent/src/runtime.rs")
    assert not is_excluded_product_path("crates/settings/src/store.rs")
    assert not is_excluded_product_path("web/src/lib/rpc/protocol/method.ts")
    assert gpui_sync_markers("panic!(\"SyncScopeView must be removed\")") == [
        "SyncScopeView"
    ]
    assert gpui_sync_markers("fn local_settings_write() {}") == []
    assert any(
        marker in "AccountCommand::Auth { method, params }"
        for marker in GPUI_ACCOUNT_MARKERS
    )
    assert not any(
        marker in "fn local_pairing() {}" for marker in GPUI_ACCOUNT_MARKERS
    )
    try:
        json.loads("{broken")
    except json.JSONDecodeError:
        pass
    else:
        fail("self-test: invalid JSON was not rejected")
    print("OK  verify_contracts self-test: controlled failures detected")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    check_aria2()
    check_rpc_surface()
    check_sync_schema_removed()
    check_client_method_tables()
    check_mcp_removed()
    check_p06_outbound()
    check_gpui_sync_removed()
    check_gpui_offline_removed()
    check_cloud_offline_backend_removed()
    check_product_build_scope()
    check_web_cloud_account_removed()
    check_gpui_cloud_account_removed()
    check_cloud_device_api_removed()
    check_cloud_billing_removed()
    check_cloud_profile_api_removed()
    check_cloud_runtime_dependencies_removed()
    check_cloud_auth_removed()
    check_cloud_runtime_assembly_and_state_cleaned()
    check_update_runtime_removed()
    check_official_update_entry_removed()
    check_test_evidence()
    check_outbound_baseline()
    print("contract fixtures/static checks passed (P04 + P05 MCP removal)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
