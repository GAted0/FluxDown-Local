#!/usr/bin/env python3
"""Build the Windows x64 portable ZIP from source (full or baseline).

Only x64 non-installer portable ZIP is produced: no Inno Setup, no MSI/MSIX,
no setup/uninstaller. The ZIP root contains the three runtime executables,
the legacy compatibility launcher flux_down.exe, MSVC CRT DLLs, the zero-byte
`portable` marker, WINDOWS-FILES.md, LICENSE and THIRD-PARTY-NOTICES.md.
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as common  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import media_tools  # noqa: E402

ROOT = common.ROOT
TARGET = "x86_64-pc-windows-msvc"
BUILD_FEATURES = (
    "fluxdown_agent/desktop,"
    "fluxdown_agent/local-portable,"
    "fluxdown_ui_app/local-portable"
)
MAIN_EXES = [
    "fluxdown-desktop.exe",
    "fluxdown-agent.exe",
    "fluxdownd.exe",
]
LEGACY_LAUNCHER = "flux_down.exe"


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def build_env(program_version: str) -> dict[str, str]:
    env = dict(os.environ)
    for forbidden in [
        "FLUXCLOUD_BASE_URL",
        "FLUXCLOUD_BASE_URL_SECRET",
        "FLUXDOWN_ANALYTICS_APP_KEY",
        "ANALYTICS_APP_KEY",
    ]:
        env.pop(forbidden, None)
    env["FLUXDOWN_APP_VERSION"] = program_version
    env["CARGO_HTTP_MULTIPLEXING"] = "false"
    env["CARGO_NET_RETRY"] = "10"
    perl_prefixes = [
        str(path) for path in [Path(r"C:\Strawberry\perl\bin"), Path(r"C:\Strawberry\c\bin")] if path.is_dir()
    ]
    if perl_prefixes:
        env["PATH"] = os.pathsep.join(perl_prefixes) + os.pathsep + env.get("PATH", "")
        print("prepended PATH for openssl-src perl:", perl_prefixes)
    return env


def locate_vswhere() -> Path:
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    path = Path(pf86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not path.is_file():
        alt = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
        if alt.is_file():
            return alt
        fail(f"vswhere.exe not found at {path}")
    return path


def stage_crt(stage: Path) -> Path:
    vswhere = locate_vswhere()
    result = common.run(
        [str(vswhere), "-latest", "-products", "*", "-property", "installationPath"],
        capture=True,
    )
    roots = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not roots:
        fail("Visual Studio installation not found via vswhere")
    vs_root = Path(roots[0])
    crt_dirs = sorted(vs_root.glob("VC/Redist/MSVC/*/x64/Microsoft.VC1*.CRT"))
    if not crt_dirs:
        fail(f"MSVC x64 CRT redist not found under {vs_root}")
    crt_dir = crt_dirs[-1]
    copied: list[str] = []
    for pattern in ["msvcp140*.dll", "vcruntime140*.dll"]:
        matches = sorted(crt_dir.glob(pattern))
        if not matches:
            fail(f"no MSVC CRT file matching {pattern} in {crt_dir}")
        for path in matches:
            shutil.copy2(path, stage / path.name)
            copied.append(path.name)
    for required in ["msvcp140.dll", "vcruntime140.dll"]:
        if not (stage / required).is_file():
            fail(f"{required} missing after CRT copy")
    print("MSVC CRT copied from", crt_dir, ":", sorted(set(copied)))
    return crt_dir


def pe_machine(path: Path) -> int:
    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        fail(f"{path.name} is not a PE file (missing MZ)")
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[offset : offset + 4] != b"PE\0\0":
        fail(f"{path.name} is not a PE file (missing PE signature)")
    return struct.unpack_from("<H", data, offset + 4)[0]


def verify_ytdlp_local_parse(exe: Path, verify_root: Path, env: dict[str, str]) -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/page":
                body = b'<html><body><video src="/sample.mp4"></video></body></html>'
                content_type = "text/html"
            else:
                body = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
                content_type = "video/mp4"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    config_root = verify_root / ".ytdlp-config"
    (config_root / "yt-dlp").mkdir(parents=True, exist_ok=True)
    (config_root / "yt-dlp" / "yt-dlp.conf").write_text(
        "--proxy http://127.0.0.1:1\n", encoding="utf-8"
    )
    run_env = dict(env)
    run_env["YTDLP_NO_PLUGINS"] = "1"
    run_env["APPDATA"] = str(config_root)
    run_env["XDG_CONFIG_HOME"] = str(config_root)
    try:
        result = subprocess.run(
            [
                str(exe),
                "--ignore-config",
                "--no-warnings",
                "--no-progress",
                "--no-cache-dir",
                "--no-playlist",
                "--no-plugin-dirs",
                "--no-js-runtimes",
                "--force-generic-extractor",
                "--skip-download",
                "--dump-single-json",
                "--proxy",
                "",
                f"http://127.0.0.1:{server.server_address[1]}/page",
            ],
            cwd=str(verify_root),
            env=run_env,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
    if result.returncode != 0 or '"formats"' not in (result.stdout or ""):
        fail(
            f"extracted yt-dlp local HTTP parse failed: rc={result.returncode} "
            f"stdout={result.stdout!r} stderr={result.stderr!r}"
        )


def reserve_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def tail_text(path: Path, limit: int = 4096) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-limit:]
    except OSError:
        return ""


def verify_agent_server_startup(verify_root: Path, env: dict[str, str]) -> None:
    """Smoke the retained agent/daemon with a temp data root and controlled loopback only."""
    smoke_root = verify_root / ".agent-smoke"
    if smoke_root.exists():
        shutil.rmtree(smoke_root)
    smoke_root.mkdir(parents=True)
    for name in ("fluxdown-agent.exe", "fluxdownd.exe"):
        shutil.copy2(verify_root / name, smoke_root / name)
    port = reserve_loopback_port()
    smoke_env = dict(env)
    for key in (
        "FLUXDOWN_BIND",
        "FLUXDOWN_DATA_DIR",
        "FLUXDOWN_AGENT_DATA_DIR",
        "FLUXDOWN_SAVE_DIR",
        "FLUXDOWN_DAEMON_BIN",
        "FLUXDOWN_TOKEN",
        "FLUXDOWN_TOKEN_FORCE",
        "FLUXDOWN_AGENT_TOKEN_FILE",
        "FLUXDOWN_DAEMON_TOKEN_FILE",
        "FLUXDOWN_WEBROOT",
        "FLUXDOWN_ALLOW_LOCAL_PLATFORM",
        "FLUXDOWN_DEMO",
        "FLUXDOWN_DEMO_URL",
        "FLUXDOWN_DAEMON_URL",
        "FLUXDOWN_DAEMON_BIND",
        "FLUXDOWN_DATABASE_URL",
        "FLUXDOWN_SHUTDOWN_DRY_RUN",
    ):
        smoke_env.pop(key, None)
    data_root = smoke_root / "data"
    smoke_env.update(
        {
            "FLUXDOWN_BIND": f"127.0.0.1:{port}",
            "FLUXDOWN_DATA_DIR": str(data_root),
            "FLUXDOWN_AGENT_DATA_DIR": str(data_root / "agent"),
            "FLUXDOWN_SAVE_DIR": str(smoke_root / "downloads"),
            "FLUXDOWN_DAEMON_BIN": str(smoke_root / "fluxdownd.exe"),
            "FLUXDOWN_LANG": "en",
        }
    )
    stderr_path = smoke_root / "agent-smoke.stderr.log"
    stderr_handle = stderr_path.open("w", encoding="utf-8", errors="replace")
    process: subprocess.Popen[bytes] | None = None
    failure: str | None = None
    try:
        process = subprocess.Popen(
            [str(smoke_root / "fluxdown-agent.exe"), "--server"],
            cwd=str(smoke_root),
            env=smoke_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=stderr_handle,
        )
        deadline = time.monotonic() + 60
        ready = False
        while time.monotonic() < deadline:
            if process.poll() is not None:
                failure = (
                    f"fluxdown-agent --server exited before ready: rc={process.returncode}; "
                    f"stderr={tail_text(stderr_path)!r}"
                )
                break
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1.0) as connection:
                    origin = f"http://127.0.0.1:{port}"
                    connection.sendall(
                        (
                            "GET /api/v1/setup/status HTTP/1.1\r\n"
                            f"Host: 127.0.0.1:{port}\r\n"
                            f"Origin: {origin}\r\n"
                            "Connection: close\r\n\r\n"
                        ).encode("ascii")
                    )
                    response = bytearray()
                    while True:
                        chunk = connection.recv(4096)
                        if not chunk:
                            break
                        response.extend(chunk)
                head, _, body = bytes(response).partition(b"\r\n\r\n")
                if b" 200 " in head.split(b"\r\n", 1)[0] and b"setupRequired" in body:
                    ready = True
                    break
            except OSError:
                pass
            time.sleep(0.25)
        if not ready and failure is None:
            failure = (
                "fluxdown-agent --server loopback startup timed out; "
                f"stderr={tail_text(stderr_path)!r}"
            )
    finally:
        if process is not None:
            if process.poll() is None:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                    check=False,
                )
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        stderr_handle.close()
        shutil.rmtree(smoke_root, ignore_errors=True)
    if failure:
        fail(failure)


def verify_extracted(
    zip_path: Path,
    verify_root: Path,
    program_version: str,
    env: dict[str, str],
    ffmpeg_sha: str,
    ffprobe_sha: str,
) -> list[str]:
    if verify_root.exists():
        shutil.rmtree(verify_root)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(verify_root)
    names = sorted(p.name for p in verify_root.iterdir() if p.is_file())
    for required in [
        *MAIN_EXES,
        LEGACY_LAUNCHER,
        "msvcp140.dll",
        "vcruntime140.dll",
        "portable",
        "WINDOWS-FILES.md",
        "LICENSE",
        "THIRD-PARTY-NOTICES.md",
    ]:
        if required not in names:
            fail(f"extracted copy is missing {required}")
    if (verify_root / "portable").stat().st_size != 0:
        fail("portable marker must be a zero-byte file")
    for path in verify_root.rglob("*"):
        if path.is_file() and path.name.lower().endswith("_nmh.exe"):
            fail(f"extension Native Messaging Host must not be packaged: {path.name}")
    if (verify_root / "WINDOWS-FILES.md").read_bytes() != (ROOT / "localization" / "WINDOWS-FILES.md").read_bytes():
        fail("packaged WINDOWS-FILES.md does not match localization/WINDOWS-FILES.md")
    ytdlp = verify_root / "bin" / "yt-dlp.exe"
    if not ytdlp.is_file():
        fail("extracted copy is missing bin/yt-dlp.exe")
    manifest = media_tools.load_manifest()
    expected = manifest["platforms"]["windows-x64"]["yt-dlp"]
    if media_tools.file_sha256(ytdlp) != expected["sha256"]:
        fail("extracted bin/yt-dlp.exe sha256 mismatch")
    if ytdlp.stat().st_size != expected["size"]:
        fail("extracted bin/yt-dlp.exe size mismatch")
    if pe_machine(ytdlp) != 0x8664:
        fail("bin/yt-dlp.exe is not x86_64 PE")
    ffmpeg = verify_root / "bin" / "ffmpeg.exe"
    ffprobe = verify_root / "bin" / "ffprobe.exe"
    if not ffmpeg.is_file() or not ffprobe.is_file():
        fail("extracted copy is missing bin/ffmpeg.exe or bin/ffprobe.exe")
    if media_tools.file_sha256(ffmpeg) != ffmpeg_sha or media_tools.file_sha256(ffprobe) != ffprobe_sha:
        fail("extracted ffmpeg/ffprobe sha256 mismatch")
    if pe_machine(ffmpeg) != 0x8664 or pe_machine(ffprobe) != 0x8664:
        fail("bin/ffmpeg.exe or bin/ffprobe.exe is not x86_64 PE")
    ytdlp_env = dict(env)
    ytdlp_env["YTDLP_NO_PLUGINS"] = "1"
    version = subprocess.run(
        [str(ytdlp), "--version"],
        cwd=str(verify_root),
        env=ytdlp_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if version.returncode != 0 or (version.stdout or "").strip() != expected["version"]:
        fail(
            f"bin/yt-dlp.exe --version mismatch: rc={version.returncode} "
            f"stdout={version.stdout!r} stderr={version.stderr!r}"
        )
    verify_ytdlp_local_parse(ytdlp, verify_root, ytdlp_env)
    for name, expected_version in (("ffmpeg.exe", "9.1"), ("ffprobe.exe", "9.1")):
        result = subprocess.run(
            [str(verify_root / "bin" / name), "-version"],
            cwd=str(verify_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if result.returncode != 0 or expected_version not in (result.stdout or ""):
            fail(f"bin/{name} -version failed: rc={result.returncode}")
    media_dir = verify_root / ".media-check"
    media_dir.mkdir()
    video = media_dir / "video.mp4"
    audio = media_dir / "audio.m4a"
    merged = media_dir / "merged.mp4"
    for command in (
        [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=1", "-an", "-c:v", "mpeg4", str(video)],
        [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=1000:duration=1", "-vn", "-c:a", "aac", str(audio)],
        [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", str(merged)],
    ):
        result = subprocess.run(command, cwd=str(verify_root), env=env, capture_output=True, text=True, timeout=120, check=False)
        if result.returncode != 0:
            fail(f"bundled ffmpeg lavfi/mux step failed: {result.stderr!r}")
    probe = subprocess.run(
        [str(ffprobe), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(merged)],
        cwd=str(verify_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if probe.returncode != 0:
        fail("bundled ffprobe merged file probe failed")
    info = json.loads(probe.stdout)
    streams = info.get("streams", [])
    if (
        sum(stream.get("codec_type") == "video" for stream in streams) != 1
        or sum(stream.get("codec_type") == "audio" for stream in streams) != 1
        or float(info.get("format", {}).get("duration", "0")) <= 0
    ):
        fail("bundled ffprobe did not report one video, one audio and positive duration")
    for bad in names:
        lowered = bad.lower()
        if any(word in lowered for word in ("setup", "unins", "uninstall")):
            fail(f"installer/uninstaller artifact must not be packaged: {bad}")
        if lowered.endswith((".msi", ".msix", ".msixbundle", ".appx")) or lowered == "portable_data":
            fail(f"forbidden file packaged: {bad}")
    for exe in [*MAIN_EXES, LEGACY_LAUNCHER]:
        machine = pe_machine(verify_root / exe)
        if machine != 0x8664:
            fail(f"{exe} is not x86_64 PE (machine=0x{machine:04x})")
    for exe in MAIN_EXES:
        data = (verify_root / exe).read_bytes()
        for marker in ["FileVersion", "ProductVersion"]:
            if marker.encode("utf-16le") not in data:
                fail(f"{exe} lacks version resource marker {marker}")
        if program_version.encode("utf-16le") not in data:
            fail(f"{exe} version resource does not contain {program_version}")
    verify_agent_server_startup(verify_root, env)
    print("extracted-copy verification passed; fluxdown-agent --server loopback smoke ready")
    return names


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "full"], required=True)
    parser.add_argument("--program-version", required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--arch", default="x64")
    args = parser.parse_args()
    if args.arch != "x64":
        fail("Windows build only supports x64 portable ZIP")
    if os.name != "nt":
        fail("Windows build script must run on a Windows runner")
    program_version = args.program_version
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    env = build_env(program_version)
    ytdlp_input_dir = os.environ.get("YTDLP_INPUT_DIR", "").strip()
    if not ytdlp_input_dir:
        fail("YTDLP_INPUT_DIR is required for the pinned Windows yt-dlp inputs")
    ytdlp = media_tools.verify_windows_ytdlp_inputs(Path(ytdlp_input_dir))
    ffmpeg_input_dir = os.environ.get("FFMPEG_INPUT_DIR", "").strip()
    if not ffmpeg_input_dir:
        fail("FFMPEG_INPUT_DIR is required for the pinned Windows ffmpeg inputs")
    ffmpeg, ffprobe, ffmpeg_sha, ffprobe_sha = media_tools.verify_windows_ffmpeg_inputs(
        Path(ffmpeg_input_dir)
    )
    env["FLUXDOWN_BUNDLED_FFMPEG_SHA256"] = ffmpeg_sha
    env["FLUXDOWN_BUNDLED_FFPROBE_SHA256"] = ffprobe_sha

    common.run(
        [
            "cargo",
            "build",
            "--locked",
            "--release",
            "--target",
            TARGET,
            "-p",
            "fluxdown_ui_app",
            "-p",
            "fluxdown_agent",
            "-p",
            "fluxdown_daemon",
            "--features",
            BUILD_FEATURES,
            "--bins",
        ],
        env=env,
    )

    build_root = ROOT / "build" / "local-windows"
    if build_root.exists():
        shutil.rmtree(build_root)
    stage = build_root / "stage"
    stage.mkdir(parents=True)
    release_dir = ROOT / "target" / TARGET / "release"
    for name in [*MAIN_EXES, LEGACY_LAUNCHER]:
        source = release_dir / name
        if not source.is_file():
            fail(f"built executable missing: {source}")
        shutil.copy2(source, stage / name)
    stage_crt(stage)
    (stage / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ytdlp, stage / "bin" / "yt-dlp.exe")
    shutil.copy2(ffmpeg, stage / "bin" / "ffmpeg.exe")
    shutil.copy2(ffprobe, stage / "bin" / "ffprobe.exe")
    (stage / "portable").write_bytes(b"")
    shutil.copy2(ROOT / "localization" / "WINDOWS-FILES.md", stage / "WINDOWS-FILES.md")
    shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
    common.write_third_party_notices(stage / "THIRD-PARTY-NOTICES.md")

    zip_name = f"FluxDown-{program_version}-windows-x64-portable.zip"
    zip_path = out_dir / zip_name
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(p for p in stage.rglob("*") if p.is_file()):
            arcname = path.relative_to(stage).as_posix()
            info = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    names = verify_extracted(
        zip_path, build_root / "extracted", program_version, env, ffmpeg_sha, ffprobe_sha
    )
    media_report = {
        "platform": "windows-x64",
        "source_sha": common.git_output("rev-parse", "HEAD").strip(),
        "program_version": program_version,
        "archive_sha256": media_tools.file_sha256(zip_path),
        "tools": [
            {"name": "ffmpeg", "path": "bin/ffmpeg.exe", "version": "9.1", "sha256": ffmpeg_sha, "architecture": "x64", "source": "GyanD/codexffmpeg 9.1"},
            {"name": "ffprobe", "path": "bin/ffprobe.exe", "version": "9.1", "sha256": ffprobe_sha, "architecture": "x64", "source": "GyanD/codexffmpeg 9.1"},
            {"name": "yt-dlp", "path": "bin/yt-dlp.exe", "version": "2026.12.12", "sha256": media_tools.load_manifest()["platforms"]["windows-x64"]["yt-dlp"]["sha256"], "architecture": "x64", "source": "yt-dlp/yt-dlp 2026.12.12"},
        ],
    }
    (out_dir / "media-report.json").write_text(
        json.dumps(media_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    extra_lines = [
        f"- Artifact: `{zip_path.name}`",
        f"- Package files: {', '.join(f'`{name}`' for name in names)}",
        f"- Build command: `cargo build --locked --release --target x86_64-pc-windows-msvc -p fluxdown_ui_app -p fluxdown_agent -p fluxdown_daemon --features {BUILD_FEATURES} --bins`",
        "- Env: `FLUXDOWN_APP_VERSION` set to program version; official cloud/analytics variables removed from the build environment.",
        "- Installer/Inno Setup/MSI/MSIX: not built, not packaged.",
        "- Verification: extracted copy file list, zero-byte `portable`, PE x64 machine for 4 EXEs, version resource strings for 3 main EXEs, `fluxdown-agent --server` controlled loopback startup smoke with temp data directories (no bundled NMH).",
        "- Bundled media tool: `bin/yt-dlp.exe` 2026.12.12 (fixed SHA-256, GPG-verified official SHA2-256SUMS, PE x64, extracted `--version` and isolated local HTTP parse).",
        "- Offline runtime note: MSVC CRT DLLs are bundled; GUI apps are not launched in CI; the agent server smoke uses loopback only and temp data directories.",
    ]
    common.write_build_report(
        out_dir / "BUILD-REPORT.md",
        platform="windows",
        arch="x64",
        mode=args.mode,
        program_version=program_version,
        release_tag=args.release_tag,
        extra_lines=extra_lines,
    )
    common.write_test_summary(out_dir / "TEST-SUMMARY.txt", args.mode)
    common.write_third_party_notices(out_dir / "THIRD-PARTY-NOTICES.md")
    common.write_checksums(out_dir)
    print("Windows portable package ready:", zip_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
