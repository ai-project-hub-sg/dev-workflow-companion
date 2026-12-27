#!/usr/bin/env python3
"""Check that commits being pushed or merged use allowed author identities."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_FILE = ROOT / ".github" / "allowed-authors.txt"
ZERO_SHA = "0000000000000000000000000000000000000000"


def run_git(args):
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def load_allowed():
    if not ALLOWED_FILE.exists():
        raise RuntimeError("缺少 .github/allowed-authors.txt，无法判断允许提交身份")
    allowed = []
    for line in ALLOWED_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            allowed.append(line)
    if not allowed:
        raise RuntimeError(".github/allowed-authors.txt 是空的，无法判断允许提交身份")
    return set(allowed)


def commit_exists(ref):
    if not ref or ref == ZERO_SHA:
        return False
    return run_git(["cat-file", "-e", ref + "^{commit}"]).returncode == 0


def commits_in_range(base, head):
    if not commit_exists(head):
        raise RuntimeError(f"找不到要检查的提交：{head or '(空)'}")
    rev_range = f"{base}..{head}" if commit_exists(base) else head
    result = run_git(["log", "--format=%H%x00%an%x00%ae", rev_range])
    if result.returncode != 0:
        raise RuntimeError("无法读取提交记录：" + result.stderr.strip())
    commits = []
    for line in result.stdout.splitlines():
        parts = line.split("\x00")
        if len(parts) == 3:
            commits.append({"sha": parts[0], "name": parts[1], "email": parts[2]})
    return commits


def scan(base, head):
    allowed = load_allowed()
    commits = commits_in_range(base, head)
    bad = []
    for commit in commits:
        identity = f"{commit['name']} <{commit['email']}>"
        if identity not in allowed:
            bad.append((commit, identity))
    return commits, bad, allowed


def print_failure(bad, allowed, mode):
    print("提交作者检查未通过。")
    print("这些提交使用了项目不允许的名字或邮箱：")
    for commit, identity in bad:
        print(f"- {commit['sha'][:12]}: {identity}")
    print("当前允许的身份是：")
    for identity in sorted(allowed):
        print(f"- {identity}")
    if mode == "all":
        print("注意：--mode all 会把历史提交也按当前名单检查。项目如果曾经合法更换身份，这不代表当前违规；合并申请和推送应使用范围检查。")
    print("如果这是合法新身份，请先请项目所有者确认并更新允许名单；否则请修正提交身份后再继续。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["prepush", "range", "all"], default="prepush")
    parser.add_argument("--base", default="")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()

    if args.mode == "prepush":
        base = os.environ.get("PRE_COMMIT_FROM_REF", "")
        head = os.environ.get("PRE_COMMIT_TO_REF", "HEAD") or "HEAD"
    elif args.mode == "range":
        base = args.base
        head = args.head
    else:
        base = ""
        head = "HEAD"

    try:
        commits, bad, allowed = scan(base, head)
    except RuntimeError as exc:
        print("提交作者检查无法完成：" + str(exc))
        return 2

    if bad:
        print_failure(bad, allowed, args.mode)
        return 1
    print(f"提交作者检查通过：检查了 {len(commits)} 笔提交")
    return 0


if __name__ == "__main__":
    sys.exit(main())
