#!/usr/bin/env python3
"""Outbound-observation helper for Linux test runs (stdlib only).

This does not touch the network by itself. It parses strace network/process
traces and rejects non-loopback socket operations and forbidden helper
processes. `--self-test` verifies the detector against controlled failure
samples; `--wrap -- <cmd>` runs a command under strace and checks its trace.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IPV4 = re.compile(r'inet_addr\("([^"]+)"\)')
IPV6 = re.compile(r'inet_pton\(AF_INET6, "([^"]+)"')
EXECVE = re.compile(r'\bexecve\("([^"]+)"')
NETWORK_CALLS = ("connect(", "sendto(", "sendmsg(", "sendmmsg(")
FORBIDDEN_EXEC = {
    "curl",
    "wget",
    "powershell",
    "pwsh",
    "cmd.exe",
    "nc",
    "netcat",
    "ncat",
    "socat",
    "ssh",
    "scp",
}


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def allowed_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


def scan_trace(trace: str) -> tuple[list[str], set[str]]:
    violations: list[str] = []
    executed: set[str] = set()
    for line in trace.splitlines():
        if "sa_family=AF_INET" in line and any(call in line for call in NETWORK_CALLS):
            ips = IPV4.findall(line) + IPV6.findall(line)
            for ip in ips:
                if not allowed_ip(ip):
                    violations.append(f"non-loopback socket target {ip}: {line.strip()[:240]}")
            if not ips:
                violations.append(f"unparsed AF_INET socket line: {line.strip()[:240]}")
        match = EXECVE.search(line)
        if match:
            path = match.group(1)
            executed.add(path)
            if Path(path).name.lower() in FORBIDDEN_EXEC:
                violations.append(f"forbidden helper process: {path}")
    return violations, executed


def self_test() -> None:
    allowed = "\n".join(
        [
            'connect(3, {sa_family=AF_INET, sin_port=htons(80), sin_addr=inet_addr("127.0.0.1")}, 16) = 0',
            'sendto(4, "x", 1, 0, {sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("127.0.0.53")}, 16) = 1',
            'connect(5, {sa_family=AF_INET6, sin6_port=htons(443), inet_pton(AF_INET6, "::1", &sin6_addr)}, 28) = 0',
            'execve("/usr/bin/python3", ["python3"], 0x0) = 0',
        ]
    )
    if scan_trace(allowed)[0]:
        fail("self-test: loopback/local test sample was wrongly flagged")
    controlled_failures = [
        'connect(3, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("203.0.113.10")}, 16) = -1 EINPROGRESS',
        'connect(3, {sa_family=AF_INET6, sin6_port=htons(443), inet_pton(AF_INET6, "2001:db8::1", &sin6_addr)}, 28) = 0',
        'sendto(4, "x", 1, 0, {sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("8.8.8.8")}, 16) = 1',
        'execve("/usr/bin/curl", ["curl", "https://example.invalid/"], 0x0) = 0',
    ]
    for sample in controlled_failures:
        if not scan_trace(sample)[0]:
            fail(f"self-test: controlled failure sample was not detected: {sample[:80]}")
    print("OK  outbound_guard self-test: loopback allowed; controlled non-loopback/DNS/exec failures detected")


def parse_file(path: Path) -> int:
    if not path.is_file():
        fail(f"trace file missing: {path}")
    violations, executed = scan_trace(path.read_text(encoding="utf-8", errors="replace"))
    print(f"observed execve count={len(executed)}; forbidden/non-loopback violations={len(violations)}")
    for path_name in sorted(executed):
        print(f"  exec: {path_name}")
    for violation in violations:
        print(f"  VIOLATION: {violation}", file=sys.stderr)
    return 1 if violations else 0


def wrap(command: list[str]) -> int:
    strace = shutil.which("strace")
    if strace is None:
        fail("strace is not available; capture a trace elsewhere and use --parse")
    if not command:
        fail("--wrap needs a command after --")
    with tempfile.TemporaryDirectory(prefix="fluxdown-outbound-") as temp:
        trace_path = Path(temp) / "trace.log"
        result = subprocess.run(
            [strace, "-f", "-qq", "-e", "trace=network,process", "-o", str(trace_path), "--", *command],
            check=False,
        )
        scan_rc = parse_file(trace_path)
    if result.returncode != 0:
        return result.returncode
    return scan_rc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--parse", type=Path)
    parser.add_argument("--wrap", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if args.parse is not None:
        return parse_file(args.parse)
    if args.wrap is not None:
        command = args.wrap
        if command and command[0] == "--":
            command = command[1:]
        return wrap(command)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
