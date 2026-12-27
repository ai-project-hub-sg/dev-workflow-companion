#!/usr/bin/env python3
"""Small repository hygiene checks for dev-workflow-companion."""

from pathlib import Path
import json
import re
import subprocess
import sys
from urllib.parse import unquote

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    ".md", ".py", ".yml", ".yaml", ".txt", ".json", ".gitignore",
}
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache"}
PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")

# These terms are allowed in agent/internal documentation, but not in the
# user-facing templates. The templates should stay understandable without
# a glossary.
TEMPLATE_BLOCKED_TERMS = [
    "AMA", "APD", "CI", "PR", "ruleset", "pre-commit", "workflow",
    "required check", "frontmatter", "hook",
]


def tracked_files():
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode == 0 and result.stdout.strip():
        return [ROOT / line for line in result.stdout.splitlines() if line.strip()]

    files = []
    for path in ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def looks_binary(data):
    return b"\0" in data[:4096]


def check_text_file(path, errors):
    rel = path.relative_to(ROOT).as_posix()
    data = path.read_bytes()
    if looks_binary(data):
        return
    if data.startswith(b"\xef\xbb\xbf"):
        errors.append(f"{rel}: 文件带有 UTF-8 BOM；本项目统一使用 UTF-8 无 BOM")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"{rel}: 不能按 UTF-8 读取（位置 {exc.start}）")
        return
    if PRIVATE_KEY_RE.search(text):
        errors.append(f"{rel}: 发现疑似私钥内容，不能提交")


def check_markdown_links(path, text, errors):
    rel = path.relative_to(ROOT).as_posix()
    for match in MD_LINK_RE.finditer(text):
        target = match.group(1).strip().strip("<>")
        if not target or target.startswith("#"):
            continue
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
            continue
        target_path = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if not target_path:
            continue
        candidate = (path.parent / target_path).resolve()
        try:
            candidate.relative_to(ROOT.resolve())
        except ValueError:
            errors.append(f"{rel}: 链接 {target} 指到仓库外")
            continue
        if not candidate.exists():
            errors.append(f"{rel}: 相对链接不存在：{target}")


def check_templates(errors):
    template_dir = ROOT / "templates"
    for path in sorted(template_dir.glob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        for term in TEMPLATE_BLOCKED_TERMS:
            pattern = r"(?<![A-Za-z0-9_-])" + re.escape(term) + r"(?![A-Za-z0-9_-])"
            if re.search(pattern, text, flags=re.IGNORECASE):
                errors.append(f"{rel}: 用户模板出现未翻译术语：{term}")


def check_skill(errors):
    path = ROOT / ".devin" / "skills" / "dev-workflow-companion" / "SKILL.md"
    rel = path.relative_to(ROOT).as_posix()
    if not path.exists():
        errors.append(f"{rel}: 文件不存在")
        return
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        errors.append(f"{rel}: 缺少开头的 YAML frontmatter")
        return
    end = text.find("\n---\n", 4)
    if end < 0:
        errors.append(f"{rel}: frontmatter 没有正确结束")
        return
    frontmatter = text[4:end]
    if not re.search(r"^name:\s*dev-workflow-companion\s*$", frontmatter, re.M):
        errors.append(f"{rel}: frontmatter 缺少正确 name")
    if not re.search(r"^description:\s*\S+", frontmatter, re.M):
        errors.append(f"{rel}: frontmatter 缺少 description")


def check_plugin_manifest(errors):
    plugin_root = ROOT / "plugins" / "dev-workflow-companion"
    path = plugin_root / ".devin-plugin" / "plugin.json"
    rel = path.relative_to(ROOT).as_posix()
    if not path.exists():
        errors.append(f"{rel}: 插件配置不存在")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"{rel}: 不是合法 JSON（第 {exc.lineno} 行）")
        return
    if data.get("name") != "dev-workflow-companion":
        errors.append(f"{rel}: name 必须是 dev-workflow-companion")
    version = data.get("version")
    if not version:
        errors.append(f"{rel}: 缺少 version")
    else:
        versions_doc = ROOT / "docs" / "plugin-versions.md"
        if not versions_doc.exists():
            errors.append("docs/plugin-versions.md: 插件版本说明不存在")
        elif not re.search(rf"^###\s+{re.escape(version)}\s*$", versions_doc.read_text(encoding="utf-8"), re.M):
            errors.append(f"docs/plugin-versions.md: 缺少当前插件版本 {version} 的白话说明")
    skills = data.get("skills")
    if not isinstance(skills, str) or not skills:
        errors.append(f"{rel}: skills 必须指向插件内部目录")
        return
    parts = Path(skills).parts
    if Path(skills).is_absolute() or ".." in parts:
        errors.append(f"{rel}: skills 不能指到插件外部")
        return
    skill_file = plugin_root / skills / "dev-workflow-companion" / "SKILL.md"
    if not skill_file.exists():
        errors.append(f"{rel}: skills 指向的目录里没有 dev-workflow-companion/SKILL.md")
        return
    if (plugin_root / "AGENTS.md").exists():
        errors.append("plugins/dev-workflow-companion/AGENTS.md: 插件包不应携带仓库维护规则")
    canonical_skill = ROOT / ".devin" / "skills" / "dev-workflow-companion" / "SKILL.md"
    if canonical_skill.exists() and canonical_skill.read_bytes() != skill_file.read_bytes():
        errors.append("plugins/dev-workflow-companion/skills/dev-workflow-companion/SKILL.md: 与仓库内 skill 内容不一致")


def check_workflow(errors):
    path = ROOT / ".github" / "workflows" / "quality.yml"
    rel = path.relative_to(ROOT).as_posix()
    if not path.exists():
        errors.append(f"{rel}: 自动检查配置不存在")
        return
    text = path.read_text(encoding="utf-8")
    for needle in ["push:", "pull_request:", "quality:", "pre-commit", "check_outgoing_authors.py"]:
        if needle not in text:
            errors.append(f"{rel}: 缺少关键内容 {needle}")


def main():
    errors = []
    files = tracked_files()
    for path in files:
        if not path.exists() or any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix in TEXT_SUFFIXES or path.name in {"LICENSE", ".gitignore"}:
            check_text_file(path, errors)
            if path.suffix == ".md":
                try:
                    check_markdown_links(path, path.read_text(encoding="utf-8"), errors)
                except UnicodeDecodeError:
                    pass
    check_templates(errors)
    check_skill(errors)
    check_plugin_manifest(errors)
    check_workflow(errors)

    if errors:
        print("仓库检查未通过：")
        for item in errors:
            print("- " + item)
        return 1
    print(f"仓库检查通过：检查了 {len(files)} 个被跟踪文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
