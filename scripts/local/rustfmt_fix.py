#!/usr/bin/env python3
"""Generate a downloadable rustfmt-only fix patch for a failed Local Check.

This helper runs only inside GitHub Actions. It verifies that the failure is a
rustfmt formatting diff, reuses Local Maintenance's format implementation, and
rejects anything that is not a `.rs` formatting change. It never commits or
pushes. The original `cargo fmt --all --check` step remains failed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(command: list[str], cwd: Path = ROOT) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(command, cwd=str(cwd), capture_output=True, check=False)


def text(result: subprocess.CompletedProcess[bytes]) -> str:
    return (result.stdout + result.stderr).decode("utf-8", "replace")


def fail(message: str) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


def append_step_summary(markdown: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as summary:
        summary.write(markdown.rstrip() + "\n")


def set_output(**values: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as output:
        for key, value in values.items():
            output.write(f"{key}={value}\n")


def git_text(*args: str) -> str:
    result = run(["git", "-C", str(ROOT), *args])
    if result.returncode != 0:
        raise RuntimeError(text(result).strip() or "git command failed")
    return result.stdout.decode("utf-8", "replace")


def apply_instructions(artifact: str, base_sha: str) -> str:
    return "\n".join(
        [
            "### 下载并应用修复补丁（Git Bash）",
            "",
            f"1. 下载本次 Actions Artifact `{artifact}`。",
            "2. 解压后确认其中包含 `changes.patch`、`base-sha.txt`、`summary.txt`。",
            f"3. 确认当前检出提交为 `{base_sha}`，然后在仓库根目录执行：",
            "",
            "```bash",
            "git apply --check changes.patch",
            "git apply changes.patch",
            "cargo fmt --all --check",
            "```",
            "",
            "原始 `cargo fmt --all --check` 检查仍保持失败状态；本补丁不会自动提交或推送。",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    initial = run(["cargo", "fmt", "--all", "--check"])
    if initial.returncode == 0:
        append_step_summary(
            "## rustfmt 修复补丁未生成\n\n"
            "`cargo fmt --all --check` 本次没有报告格式差异，因此不生成补丁。"
        )
        print("no rustfmt differences; no patch generated")
        return 0

    initial_output = text(initial)
    if "Diff in " not in initial_output:
        append_step_summary(
            "## rustfmt 修复补丁未生成\n\n"
            "本次失败不是可识别的 rustfmt 格式差异（可能是语法错误、工具链缺失或其他错误），"
            "因此没有生成可能误导的修复补丁。请查看原始 `Rust formatting` 步骤日志。"
        )
        print("rustfmt check failed for a non-format reason; no patch generated")
        return 0

    with tempfile.TemporaryDirectory(prefix="rustfmt-fix-") as temp:
        maint_out = Path(temp)
        maint = run(
            [
                sys.executable,
                str(ROOT / "scripts" / "local" / "maint.py"),
                "--mode",
                "format",
                "--out-dir",
                str(maint_out),
            ]
        )
        if maint.returncode != 0:
            append_step_summary(
                "## rustfmt 修复补丁未生成\n\n"
                "`cargo fmt --all` 未能成功完成（可能是语法错误、工具链缺失或维护脚本拒绝），"
                "没有生成补丁；请查看原始 `Rust formatting` 步骤的真实错误。"
            )
            print("format maintenance failed; no patch generated")
            print(text(maint), file=sys.stderr)
            return 0

        recheck = run(["cargo", "fmt", "--all", "--check"])
        if recheck.returncode != 0:
            append_step_summary(
                "## rustfmt 修复补丁未生成\n\n"
                "格式化后复检仍未通过，说明失败不只是 rustfmt 格式差异；没有生成补丁。"
            )
            print("rustfmt recheck failed; no patch generated")
            return 0

        base_sha = (maint_out / "base-sha.txt").read_text(encoding="utf-8").strip()
        actual_sha = git_text("rev-parse", "HEAD").strip()
        if not base_sha or base_sha != actual_sha:
            return fail("base SHA mismatch; refusing to publish a patch")

        changed = [
            line.strip()
            for line in git_text("diff", "--cached", "--name-only").splitlines()
            if line.strip()
        ]
        if not changed:
            append_step_summary(
                "## rustfmt 修复补丁未生成\n\n"
                "格式化后没有可导出的文件变化；没有生成补丁。"
            )
            print("no changed files; no patch generated")
            return 0
        if any(not path.endswith(".rs") for path in changed):
            return fail("format patch contains non-.rs paths; refusing to publish it")

        patch = (maint_out / "changes.patch").read_bytes()
        if not patch:
            append_step_summary(
                "## rustfmt 修复补丁未生成\n\n"
                "格式化后补丁为空；没有生成补丁。"
            )
            print("empty patch; no patch generated")
            return 0

        artifact = f"rustfmt-fix-{base_sha}"
        names = git_text("diff", "--cached", "--name-status")
        stat = git_text("diff", "--cached", "--stat")
        summary = "\n".join(
            [
                "mode: format",
                f"base-sha: {base_sha}",
                f"artifact: {artifact}",
                f"changed files: {len(changed)}",
                "",
                "## name-status",
                names.rstrip(),
                "## stat",
                stat.rstrip(),
                "",
                apply_instructions(artifact, base_sha),
                "",
            ]
        )
        (out_dir / "changes.patch").write_bytes(patch)
        (out_dir / "base-sha.txt").write_text(base_sha + "\n", encoding="utf-8")
        (out_dir / "summary.txt").write_text(summary, encoding="utf-8")
        set_output(generated="true", sha=base_sha)
        append_step_summary(
            "\n".join(
                [
                    "## Rustfmt 修复补丁已生成",
                    "",
                    f"Artifact：`{artifact}`（包含 `changes.patch`、`base-sha.txt`、`summary.txt`）。",
                    "原始 `cargo fmt --all --check` 检查仍然失败，需要应用补丁后重新运行。",
                    "",
                    apply_instructions(artifact, base_sha),
                ]
            )
        )
        print(f"rustfmt fix patch generated: {len(changed)} file(s), base {base_sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
