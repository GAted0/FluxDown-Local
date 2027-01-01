#!/usr/bin/env python3
"""Build and verify one Docker architecture from the repository Dockerfile.

Runs on a native runner by default (ubuntu-24.04 for amd64, ubuntu-24.04-arm
for arm64). `--emulated` marks a Buildx+QEMU fallback run as simulated; it is
never used unless the workflow is explicitly changed and the gap is recorded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import media_tools  # noqa: E402

ROOT = common.ROOT
IMAGE_REPO = "fluxdown-server"
ARCH_ALIASES = {
    "amd64": {"x86_64", "amd64"},
    "arm64": {"aarch64", "arm64"},
}


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def _docker_exec(container: str, script: str, input_text: str | None = None) -> str:
    result = subprocess.run(
        ["docker", "exec", "-i", container, "/bin/sh", "-c", script],
        input=input_text,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    if result.returncode != 0:
        fail(f"docker exec failed: rc={result.returncode} stderr={result.stderr[-500:]!r}")
    return result.stdout


def verify_service_auth_and_volume(image_ref: str, arch: str) -> None:
    suffix = f"{arch}-{os.getpid()}"
    container = f"fluxdown-ci-{suffix}"
    volume = f"fluxdown-ci-{suffix}"
    token = "fluxdown-ci-test-2026"
    common.run(["docker", "volume", "create", volume], capture=True)
    try:
        common.run(
            ["docker", "run", "-d", "--name", container, "--network", "none",
             "-v", f"{volume}:/data", image_ref],
            capture=True,
        )
        first_id = common.run(
            ["docker", "inspect", "-f", "{{.Id}}", container], capture=True
        ).stdout.strip()
        deadline = time.monotonic() + 90
        while True:
            if common.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", container],
                capture=True,
            ).stdout.strip() != "true":
                fail("service container exited before readiness")
            try:
                if _docker_exec(container, "curl -fsS http://127.0.0.1:17800/ping >/dev/null").strip() == "":
                    break
            except SystemExit:
                pass
            if time.monotonic() > deadline:
                fail("service readiness timeout")
            time.sleep(2)
        _docker_exec(
            container,
            "curl -fsS http://127.0.0.1:17800/ | grep -qi '<div id=\"root\"'",
        )
        bootstrap = ""
        bootstrap_deadline = time.monotonic() + 30
        while not bootstrap:
            bootstrap = _docker_exec(
                container,
                "find /data -name setup-bootstrap -type f -exec cat {} \\; 2>/dev/null | head -n1",
            ).strip()
            if bootstrap:
                break
            if time.monotonic() > bootstrap_deadline:
                break
            time.sleep(1)
        if not bootstrap:
            fail("setup bootstrap is unavailable")
        _docker_exec(
            container,
            "cat > /tmp/fluxdown-setup.json",
            json.dumps({"token": token, "bootstrap": bootstrap}),
        )
        _docker_exec(
            container,
            "curl -fsS -X POST -H 'Content-Type: application/json' "
            "--data-binary @/tmp/fluxdown-setup.json http://127.0.0.1:17800/api/v1/setup >/dev/null",
        )
        _docker_exec(
            container,
            "test \"$(curl -s -o /dev/null -w '%{http_code}' "
            "http://127.0.0.1:17800/api/web/logs/export)\" = 401",
        )
        _docker_exec(
            container,
            f"curl -fsS -H 'Authorization: Bearer {token}' "
            "http://127.0.0.1:17800/api/web/logs/export >/dev/null",
        )
        common.run(["docker", "stop", container], capture=True)
        common.run(["docker", "rm", container], capture=True)
        common.run(
            ["docker", "run", "-d", "--name", container, "--network", "none",
             "-v", f"{volume}:/data", image_ref],
            capture=True,
        )
        second_id = common.run(
            ["docker", "inspect", "-f", "{{.Id}}", container], capture=True
        ).stdout.strip()
        if not first_id or not second_id or first_id == second_id:
            fail("service container identity did not change across volume reuse")
        deadline = time.monotonic() + 90
        while True:
            if common.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", container],
                capture=True,
            ).stdout.strip() != "true":
                fail("restarted service container exited before readiness")
            try:
                if _docker_exec(container, "curl -fsS http://127.0.0.1:17800/ping >/dev/null").strip() == "":
                    break
            except SystemExit:
                pass
            if time.monotonic() > deadline:
                fail("restarted service readiness timeout")
            time.sleep(2)
        _docker_exec(
            container,
            f"curl -fsS -H 'Authorization: Bearer {token}' "
            "http://127.0.0.1:17800/api/web/logs/export >/dev/null",
        )
    finally:
        common.run(["docker", "rm", "-f", container], check=False, capture=True)
        common.run(["docker", "volume", "rm", "-f", volume], check=False, capture=True)


def _image_bytes(image_ref: str, path: str) -> bytes:
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "/bin/cat", image_ref, path],
        capture_output=True,
        timeout=90,
        check=False,
    )
    if result.returncode != 0 or not result.stdout:
        fail(f"could not read {path} from final image")
    return result.stdout


def _elf_machine(data: bytes) -> int:
    if len(data) < 20 or data[:4] != b"\x7fELF":
        fail("final image tool is not an ELF file")
    return int.from_bytes(data[18:20], "little")


def verify_image_media_tools(image_ref: str, arch: str) -> dict:
    expected_machine = {"amd64": 0x3E, "arm64": 0xB7}[arch]
    manifest = media_tools.load_manifest()
    ytdlp_expected = manifest["platforms"][f"linux-{arch}"]["yt-dlp"]["sha256"]
    ffmpeg_sha = _image_bytes(image_ref, "/trust/ffmpeg.sha").decode().strip()
    ffprobe_sha = _image_bytes(image_ref, "/trust/ffprobe.sha").decode().strip()
    report = {"arch": arch, "tools": {}}
    for name, path, expected in (
        ("ffmpeg", "/usr/bin/ffmpeg", ffmpeg_sha),
        ("ffprobe", "/usr/bin/ffprobe", ffprobe_sha),
        ("yt-dlp", "/app/bin/yt-dlp", ytdlp_expected),
    ):
        data = _image_bytes(image_ref, path)
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            fail(f"final image {name} sha256 mismatch")
        if _elf_machine(data) != expected_machine:
            fail(f"final image {name} ELF architecture mismatch")
        _docker_exec_container(image_ref, f"test -f {path} && test -x {path}")
        report["tools"][name] = {"path": path, "sha256": actual, "architecture": arch}
    versions = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "/bin/sh",
            image_ref,
            "-c",
            "set -eu; /usr/bin/ffmpeg -version; /usr/bin/ffprobe -version; "
            "YTDLP_NO_PLUGINS=1 /app/bin/yt-dlp --ignore-config --no-plugin-dirs --no-js-runtimes --version",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if versions.returncode != 0:
        fail("final image media tool version command failed")
    if "7.1.6-0+deb13u1" not in versions.stdout or "2026.12.12" not in versions.stdout:
        fail("final image media tool version mismatch")
    probe = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "/bin/sh",
            image_ref,
            "-c",
            "set -eu; d=$(mktemp -d); trap 'rm -rf \"$d\"' EXIT; "
            "/usr/bin/ffmpeg -y -hide_banner -loglevel error -f lavfi -i color=c=black:s=64x64:d=1 -an -c:v mpeg4 \"$d/v.mp4\"; "
            "/usr/bin/ffmpeg -y -hide_banner -loglevel error -f lavfi -i sine=frequency=1000:duration=1 -vn -c:a aac \"$d/a.m4a\"; "
            "/usr/bin/ffmpeg -y -hide_banner -loglevel error -i \"$d/v.mp4\" -i \"$d/a.m4a\" -map 0:v:0 -map 1:a:0 -c copy \"$d/m.mp4\"; "
            "/usr/bin/ffprobe -v error -show_streams -show_format -of json \"$d/m.mp4\"",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if probe.returncode != 0:
        fail("final image media probe command failed")
    try:
        parsed = json.loads(probe.stdout)
    except json.JSONDecodeError as error:
        fail(f"final image ffprobe JSON invalid: {error}")
    issues = media_tools.validate_ffprobe_report(parsed)
    if issues:
        fail("final image ffprobe validation failed: " + "; ".join(issues))
    report["media_probe"] = {"valid": True, "issues": []}
    report["ytdlp_loopback_parse"] = verify_image_ytdlp_loopback(image_ref)
    return report


def verify_image_ytdlp_loopback(image_ref: str) -> bool:
    suffix = f"{os.getpid()}"
    target = f"fluxdown-ytdlp-target-{suffix}"
    helper = f"fluxdown-ytdlp-helper-{suffix}"
    helper_code = (
        "import http.server\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "  def do_GET(self):\n"
        "    body=(b'<html><head><title>Fixture</title></head><body><video src=\"/sample.mp4\"></video></body></html>'\n"
        "          if self.path=='/page' else b'\\x00\\x00\\x00\\x18ftypmp42\\x00\\x00\\x00\\x00mp42isom')\n"
        "    self.send_response(200); self.send_header('Content-Type', 'text/html' if self.path=='/page' else 'video/mp4')\n"
        "    self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)\n"
        "  def log_message(self, *a): pass\n"
        "http.server.ThreadingHTTPServer(('127.0.0.1', 18081), H).serve_forever()\n"
    )
    try:
        common.run(["docker", "run", "-d", "--name", target, "--network", "none",
                    "--entrypoint", "/bin/sh", image_ref, "-c", "sleep 120"], capture=True)
        common.run(["docker", "run", "-d", "--name", helper, "--network", f"container:{target}",
                    "python:3.12-slim", "python3", "-c", helper_code], capture=True)
        deadline = time.monotonic() + 30
        while True:
            ready = subprocess.run(
                ["docker", "exec", target, "curl", "-fsS", "http://127.0.0.1:18081/page"],
                capture_output=True,
                timeout=10,
                check=False,
            )
            if ready.returncode == 0:
                break
            if time.monotonic() > deadline:
                fail("yt-dlp loopback fixture readiness timeout")
            time.sleep(1)
        result = subprocess.run(
            [
                "docker", "exec", target, "/bin/sh", "-c",
                "YTDLP_NO_PLUGINS=1 /app/bin/yt-dlp --ignore-config --no-plugin-dirs "
                "--no-js-runtimes --skip-download --dump-single-json --proxy '' "
                "http://127.0.0.1:18081/page",
            ],
            capture_output=True, text=True, timeout=90, check=False,
        )
        if result.returncode != 0:
            fail(f"yt-dlp loopback parse failed: rc={result.returncode}")
        parsed = json.loads(result.stdout)
        formats = parsed.get("formats")
        if not isinstance(formats, list) or not formats or "sample.mp4" not in str(formats):
            fail("yt-dlp loopback parse returned no expected media format")
        return True
    finally:
        common.run(["docker", "rm", "-f", helper], check=False, capture=True)
        common.run(["docker", "rm", "-f", target], check=False, capture=True)


def _docker_exec_container(image_ref: str, script: str) -> None:
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "/bin/sh", image_ref, "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        fail(f"final image file check failed: {result.stderr[-300:]!r}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "full"], required=True)
    parser.add_argument("--program-version", required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--arch", choices=["amd64", "arm64"], required=True)
    parser.add_argument("--emulated", action="store_true")
    args = parser.parse_args()
    arch = args.arch
    machine = platform.machine().lower()
    if not args.emulated and machine not in ARCH_ALIASES[arch]:
        fail(
            f"native runner required for linux/{arch}; machine is {machine}. "
            "Use a native runner or explicitly opt into Buildx+QEMU (--emulated) "
            "and record the simulated coverage gap."
        )
    image_ref = f"{IMAGE_REPO}:{args.program_version}"
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for required in ["docker/server.Dockerfile", ".dockerignore", "localization/UPSTREAM.json"]:
        if not (ROOT / required).is_file():
            fail(f"required build input missing: {required}")
    if common.run(["docker", "--version"], capture=True).returncode != 0:
        fail("docker is not available on this runner")

    env = dict(os.environ)
    env["DOCKER_BUILDKIT"] = "1"
    ytdlp_dir = env.get("YTDLP_LINUX_INPUT_DIR", "").strip()
    if not ytdlp_dir:
        fail("YTDLP_LINUX_INPUT_DIR is required for the pinned Linux yt-dlp input")
    ytdlp = media_tools.verify_linux_ytdlp_inputs(Path(ytdlp_dir), arch)
    ytdlp_sha = media_tools.load_manifest()["platforms"][f"linux-{arch}"]["yt-dlp"]["sha256"]
    with tempfile.TemporaryDirectory(prefix="fluxdown-docker-ytdlp-") as ytdlp_context:
        shutil.copy2(ytdlp, Path(ytdlp_context) / "yt-dlp")
        ytdlp_context_path = Path(ytdlp_context)
        # No official cloud/analytics keys are injected; explicit empty build args.
        common.run(
            [
            "docker",
            "build",
            "--platform",
            f"linux/{arch}",
            "--build-context",
            f"ytdlp={ytdlp_context_path}",
            "--file",
            "docker/server.Dockerfile",
            "--tag",
            image_ref,
            "--build-arg",
            f"FLUXDOWN_APP_VERSION={args.program_version}",
            "--build-arg",
            "FLUXDOWN_ANALYTICS_APP_KEY=",
            "--build-arg",
            "FLUXCLOUD_BASE_URL=",
            "--build-arg",
            f"FLUXDOWN_BUNDLED_YTDLP_SHA256={ytdlp_sha}",
            ".",
            ],
            env=env,
        )
    inspect = common.run(["docker", "image", "inspect", image_ref], capture=True)
    details = json.loads(inspect.stdout)[0]
    actual_arch = details.get("Architecture")
    actual_os = details.get("Os")
    if actual_os != "linux" or actual_arch != arch:
        fail(f"image platform mismatch: Os={actual_os} Architecture={actual_arch}, expected linux/{arch}")
    common.run(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "/bin/sh",
            image_ref,
            "-c",
            "test -x /app/fluxdown-agent && test -x /app/fluxdownd && test -d /data && "
            "test ! -e /app/fluxdown && test ! -e /app/fluxdown-cli && "
            "test ! -e /app/fluxdown-nmh && test ! -e /app/fluxdown_offline_worker && echo OK",
        ]
    )
    common.run(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "/bin/sh",
            image_ref,
            "-c",
            "set -eu; . /etc/os-release; test \"$ID\" = debian; test \"$VERSION_ID\" = 13; "
            "test \"$VERSION_CODENAME\" = trixie; "
            "test \"$(dpkg --print-architecture)\" = \"$0\"; "
            "test \"$(dpkg-query -W -f='${Version}' ffmpeg)\" = '7:7.1.6-0+deb13u1'; "
            "test -x /usr/bin/ffmpeg && test -x /usr/bin/ffprobe && test -x /app/bin/yt-dlp; "
            "ffmpeg -version >/dev/null; ffprobe -version >/dev/null; "
            "YTDLP_NO_PLUGINS=1 /app/bin/yt-dlp --ignore-config --no-plugin-dirs --no-js-runtimes --version | grep -Fx '2026.12.12'; "
            "d=$(mktemp -d); trap 'rm -rf \"$d\"' EXIT; "
            "ffmpeg -y -hide_banner -loglevel error -f lavfi -i color=c=black:s=64x64:d=1 -an -c:v mpeg4 \"$d/v.mp4\"; "
            "ffmpeg -y -hide_banner -loglevel error -f lavfi -i sine=frequency=1000:duration=1 -vn -c:a aac \"$d/a.m4a\"; "
            "ffmpeg -y -hide_banner -loglevel error -i \"$d/v.mp4\" -i \"$d/a.m4a\" -map 0:v:0 -map 1:a:0 -c copy \"$d/m.mp4\"; "
            "ffprobe -v error -show_streams -show_format -of json \"$d/m.mp4\" > \"$d/p.json\"; "
            "test \"$(grep -c '\"codec_type\": \"video\"' \"$d/p.json\")\" -eq 1; "
            "test \"$(grep -c '\"codec_type\": \"audio\"' \"$d/p.json\")\" -eq 1; "
            "ffprobe -v error -show_entries format=duration -of csv=p=0 \"$d/m.mp4\" | grep -Eq '^[0-9]*[1-9]'",
            arch,
        ]
    )
    verify_service_auth_and_volume(image_ref, arch)
    service_and_volume_verified = True
    media_report = verify_image_media_tools(image_ref, arch)
    image_tar = out_dir / "image.tar"
    common.run(["docker", "save", "--output", str(image_tar), image_ref])
    if not image_tar.is_file() or image_tar.stat().st_size == 0:
        fail("docker save produced an empty image.tar")
    image_tar_sha256 = media_tools.file_sha256(image_tar)

    compose = "\n".join(
        [
            f"# Generated by FluxDown-Local local-build ({args.mode}); architecture linux/{arch}",
            "# Load image first: docker load -i image.tar",
            "services:",
            "  fluxdown-server:",
            f"    image: {image_ref}",
            "    container_name: fluxdown-server",
            "    restart: unless-stopped",
            "    ports:",
            '      - "17800:17800"',
            "    volumes:",
            "      - fluxdown-data:/data",
            "      - ./downloads:/root/Downloads",
            "volumes:",
            "  fluxdown-data:",
            "",
        ]
    )
    (out_dir / "compose.yaml").write_text(compose, encoding="utf-8")
    readme = "\n".join(
        [
            "# FluxDown-Local Docker 部署说明",
            "",
            f"- 架构：`linux/{arch}`；镜像标签：`{image_ref}`；模式：`{args.mode}`。",
            "- 本目录的 `image.tar` 由本仓 `docker/server.Dockerfile` 从源码构建并 `docker save` 得到。",
            "- 仅本地加载：未推送到任何镜像仓库；未使用 `latest` 标签；`compose.yaml` 无 `build` 项。",
            "",
            "## 部署",
            "",
            "1. 在目标主机选择**匹配架构**的归档目录。",
            "2. 导入镜像：`docker load -i image.tar`。",
            "3. 在同目录执行：`docker compose up -d`（`compose.yaml` 已引用上方的精确镜像标签）。",
            "4. 首次访问 `http://<宿主机>:17800/`：输入一次性初始化口令（见 `docker logs fluxdown-server` 或卷内",
            "   `agent/setup-bootstrap`），然后设置访问密钥；也可用 `FLUXDOWN_TOKEN` 预置。",
            "5. 数据卷 `fluxdown-data` 挂载到 `/data`；默认下载目录映射到容器内 `/root/Downloads`（原版目录约定；",
            "   非 root 运行目录将在 P10 实现）。",
            "",
            "## 说明",
            "",
            "- 未签名/未公证；不能承诺任何商店或平台信任。",
            "- 仅保留原版运行所需端口与卷；不包含官方云密钥或统计密钥。",
            "- `baseline` 归档仅用于原版对照，不是本地化成品。",
            "",
        ]
    )
    (out_dir / "README.md").write_text(readme, encoding="utf-8")
    image_info = {
        "arch": arch,
        "platform": f"linux/{arch}",
        "source_sha": common.git_output("rev-parse", "HEAD").strip(),
        "program_version": args.program_version,
        "release_tag": args.release_tag,
        "image_ref": image_ref,
        "image_id": details.get("Id", ""),
        "os": actual_os,
        "architecture": actual_arch,
        "loaded": True,
        "saved": True,
        "verified_agent_and_daemon": service_and_volume_verified,
        "pushed": False,
        "emulated": bool(args.emulated),
        "compose": "compose.yaml",
        "image_tar": "image.tar",
        "image_tar_sha256": image_tar_sha256,
        "debian_release": "13-trixie",
        "debian_id": "debian",
        "debian_version_id": "13",
        "debian_codename": "trixie",
        "dpkg_architecture": arch,
        "ffmpeg_package_version": "7:7.1.6-0+deb13u1",
        "verified_media_tools": bool(
            media_report["media_probe"]["valid"] and media_report["ytdlp_loopback_parse"]
        ),
        "media_verification": media_report,
        "service_verification": {
            "ready": service_and_volume_verified,
            "web": service_and_volume_verified,
            "unauthenticated_rejected": service_and_volume_verified,
            "authenticated_success": service_and_volume_verified,
            "volume_reused": service_and_volume_verified,
        },
        "verified_service_and_volume": service_and_volume_verified,
    }
    (out_dir / "image-info.json").write_text(
        json.dumps(image_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    extra_lines = [
        f"- Image ref: `{image_ref}` (arch `linux/{arch}`, emulated={bool(args.emulated)})",
        f"- Image id: `{details.get('Id', '')}`",
        "- Build: `docker build --platform linux/<arch> --file docker/server.Dockerfile --tag fluxdown-server:<version> "
        "--build-arg FLUXDOWN_APP_VERSION=<version> --build-arg FLUXDOWN_ANALYTICS_APP_KEY= --build-arg FLUXCLOUD_BASE_URL= .`",
        "- Verified: `docker image inspect` Os/Architecture, container `/app/fluxdown-agent` + `/app/fluxdownd` + `/data`, then `docker save`.",
        "- Artifact: `image.tar`, `compose.yaml`, `README.md`, `image-info.json`.",
        "- No registry push; no `latest` tag; compose has no `build` key.",
    ]
    if args.emulated:
        extra_lines.append("- **模拟执行（emulated，Buildx + QEMU）**：架构验证仅在模拟下完成，未在真实 arm64/amd64 硬件覆盖。")
    common.write_build_report(
        out_dir / "BUILD-REPORT.md",
        platform="docker",
        arch=arch,
        mode=args.mode,
        program_version=args.program_version,
        release_tag=args.release_tag,
        extra_lines=extra_lines,
    )
    common.write_test_summary(out_dir / "TEST-SUMMARY.txt", args.mode)
    common.write_third_party_notices(out_dir / "THIRD-PARTY-NOTICES.md")
    common.write_checksums(out_dir)
    print("Docker image saved:", image_ref, image_tar)
    return 0


if __name__ == "__main__":
    sys.exit(main())
