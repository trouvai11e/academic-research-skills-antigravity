#!/usr/bin/env python3
"""Sync and build the Antigravity native plugin from upstream academic-research-skills.

Usage examples:
  # Sync from upstream GitHub (default)
  uv run tools/sync_from_repo.py

  # Sync from a local upstream checkout
  uv run tools/sync_from_repo.py --source ../academic-research-skills

  # Sync a specific tag/branch/commit via a custom mirror URL
  uv run tools/sync_from_repo.py --repo-url https://gh-proxy.com/https://github.com/Imbad0202/academic-research-skills.git --ref main

  # Validate current repository without modifying files
  uv run tools/sync_from_repo.py --check-only

  # Mount/install into ~/.gemini/config/plugins/academic-research-skills
  uv run tools/sync_from_repo.py --check-only --install
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM_URL = "https://github.com/Imbad0202/academic-research-skills.git"
DEFAULT_PLUGIN_REPO_URL = "https://github.com/trouvai11e/academic-research-skills-antigravity"
PLUGIN_NAME = "academic-research-skills"
PLUGIN_DISPLAY_NAME = "Academic Research Skills"

SUGGESTED_PROMPTS = [
    "用 academic-paper 的 plan 模式帮我规划一篇学术论文的章节结构",
    "用 deep-research 对我的研究主题做系统性文献调研并核查来源",
    "用 academic-paper-reviewer 对我的论文草稿进行多视角模拟同行评审",
]

ALLOWED_PLUGIN_JSON_KEYS = {
    "name",
    "displayName",
    "description",
    "version",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}

CLAUDE_TO_AGY_TOOL_MAP: dict[str, list[str]] = {
    "Read": ["read_file"],
    "Glob": ["read_file"],
    "Grep": ["read_file"],
    "Write": ["write_file"],
    "Edit": ["edit_file"],
    "MultiEdit": ["edit_file"],
    "Bash": ["run_command", "manage_task"],
    "WebSearch": ["search_web"],
    "WebFetch": ["search_web"],
}

ROOT_FILES_TO_SYNC = [
    "LICENSE",
    "NOTICE.md",
    "CITATION.cff",
    "MODE_REGISTRY.md",
    "POSITIONING.md",
]

EXCLUDED_DIR_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".git",
}

EXCLUDED_FILE_NAMES = {
    ".DS_Store",
    "Thumbs.db",
}

MARKDOWN_LINK_RE = re.compile(r"(\[[^\]]*\]\()([^)\s]+)(\))")
ROUTING_BEGIN = "<!-- routing-core:begin -->"
ROUTING_END = "<!-- routing-core:end -->"
MAX_RULE_BYTES = 24 * 1024


def _handle_remove_readonly(func: Any, path: str, _exc: Any) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def safe_rmtree(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or _is_windows_junction(path):
        path.unlink() if path.is_symlink() else os.rmdir(path)
        return
    shutil.rmtree(path, onerror=_handle_remove_readonly)


def _is_windows_junction(path: Path) -> bool:
    if os.name != "nt":
        return False
    try:
        st = os.lstat(path)
        return bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def run_git(args: list[str], cwd: Path | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed (exit {proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout.strip()


def clone_upstream(repo_url: str, ref: str | None, tmp_dir: Path) -> Path:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    clone_dir = tmp_dir / f"upstream-sync-{os.getpid()}"
    safe_rmtree(clone_dir)

    if ref:
        # Try shallow branch/tag clone first; fall back to full fetch if ref is a commit SHA.
        try:
            run_git(["clone", "--depth", "1", "--branch", ref, repo_url, str(clone_dir)])
            return clone_dir
        except RuntimeError:
            safe_rmtree(clone_dir)
            run_git(["clone", "--no-checkout", repo_url, str(clone_dir)])
            run_git(["checkout", ref], cwd=clone_dir)
            return clone_dir

    run_git(["clone", "--depth", "1", repo_url, str(clone_dir)])
    return clone_dir


def copy_filtered_tree(
    src: Path,
    dst: Path,
    *,
    exclude_top_dirs: set[str] | None = None,
    exclude_top_file_prefixes: tuple[str, ...] = (),
    exclude_top_files: set[str] | None = None,
) -> int:
    exclude_top_dirs = exclude_top_dirs or set()
    exclude_top_files = exclude_top_files or set()
    copied = 0

    for root, dirs, files in os.walk(src):
        rel_root = Path(root).relative_to(src)
        is_top = rel_root == Path(".")

        dirs[:] = sorted(
            d
            for d in dirs
            if d not in EXCLUDED_DIR_NAMES and not (is_top and d in exclude_top_dirs)
        )

        target_dir = dst / rel_root
        target_dir.mkdir(parents=True, exist_ok=True)

        for fname in sorted(files):
            if fname in EXCLUDED_FILE_NAMES:
                continue
            if is_top and (fname in exclude_top_files or fname.startswith(exclude_top_file_prefixes)):
                continue
            src_file = Path(root) / fname
            dst_file = target_dir / fname
            shutil.copy2(src_file, dst_file)
            copied += 1

    return copied


def rewrite_skill_markdown_links(
    content: str,
    orig_rel_posix: str,
    skill_names: set[str],
) -> tuple[str, int]:
    """Adjust relative markdown links inside files moved from <skill>/... to skills/<skill>/..."""
    new_rel_posix = f"skills/{orig_rel_posix}"
    orig_dir = posixpath.dirname(orig_rel_posix)
    new_dir = posixpath.dirname(new_rel_posix)
    rewrites = 0

    def _replace(match: re.Match[str]) -> str:
        nonlocal rewrites
        prefix, raw_target, suffix = match.group(1), match.group(2), match.group(3)

        if (
            raw_target.startswith(("http://", "https://", "mailto:", "file://", "#", "/"))
            or "<" in raw_target
            or ">" in raw_target
        ):
            return match.group(0)

        anchor = ""
        path_part = raw_target
        if "#" in raw_target:
            path_part, anchor = raw_target.split("#", 1)
            anchor = f"#{anchor}"

        if not path_part or not path_part.startswith("../"):
            return match.group(0)

        trailing_slash = path_part.endswith("/")
        norm_orig_target = posixpath.normpath(posixpath.join(orig_dir, path_part))
        if norm_orig_target.startswith(".."):
            return match.group(0)

        first_segment = norm_orig_target.split("/", 1)[0]
        if first_segment in skill_names:
            new_target = f"skills/{norm_orig_target}"
        else:
            new_target = norm_orig_target

        recomputed = posixpath.relpath(new_target, new_dir)
        if trailing_slash and not recomputed.endswith("/"):
            recomputed += "/"

        if recomputed != path_part:
            rewrites += 1
        return f"{prefix}{recomputed}{anchor}{suffix}"

    updated = MARKDOWN_LINK_RE.sub(_replace, content)
    return updated, rewrites


def split_frontmatter(text: str) -> tuple[str, str]:
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        raise ValueError("Missing YAML frontmatter opening '---'")
    end_idx = normalized.find("\n---\n", 4)
    if end_idx == -1:
        raise ValueError("Missing YAML frontmatter closing '---'")
    return normalized[4:end_idx], normalized[end_idx + 5 :]


def parse_simple_frontmatter(fm_text: str) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in fm_text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            continue
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        data[key.strip()] = val.strip()
    return data


def strip_yaml_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def convert_agent_file(src_file: Path, dst_file: Path) -> dict[str, Any]:
    raw = src_file.read_text(encoding="utf-8")
    fm_text, body = split_frontmatter(raw)
    fm = parse_simple_frontmatter(fm_text)

    name = strip_yaml_quotes(fm.get("name", src_file.stem.replace("_", "-")))
    description = strip_yaml_quotes(fm.get("description", ""))
    if not description:
        raise ValueError(f"Agent {src_file.name} is missing a description")

    raw_tools = fm.get("tools", "")
    mapped_tools: list[str] = []
    if not raw_tools:
        mapped_tools = ["read_file", "edit_file", "write_file", "run_command", "manage_task", "search_web"]
    else:
        tokens = [t.strip().strip("'\"") for t in raw_tools.strip("[]").split(",") if t.strip()]
        for token in tokens:
            for agy_tool in CLAUDE_TO_AGY_TOOL_MAP.get(token, []):
                if agy_tool not in mapped_tools:
                    mapped_tools.append(agy_tool)

    if not mapped_tools:
        raise ValueError(f"Agent {src_file.name} mapped to empty tools list from {raw_tools!r}")

    escaped_desc = json.dumps(description, ensure_ascii=False)
    tools_yaml = ", ".join(mapped_tools)
    new_frontmatter = (
        "---\n"
        f"name: {name}\n"
        f"description: {escaped_desc}\n"
        "subagent: true\n"
        "mainAgent: false\n"
        f"tools: [{tools_yaml}]\n"
        "---\n"
    )
    dst_file.parent.mkdir(parents=True, exist_ok=True)
    dst_file.write_text(new_frontmatter + "\n" + body.lstrip("\n"), encoding="utf-8", newline="\n")
    return {"file": dst_file.name, "name": name, "tools": mapped_tools}


def extract_routing_core(upstream_root: Path) -> str:
    routing_path = upstream_root / "shared" / "references" / "routing_core.md"
    text = routing_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    start = text.find(ROUTING_BEGIN)
    end = text.find(ROUTING_END)
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"Could not find routing-core markers in {routing_path}")
    return text[start + len(ROUTING_BEGIN) : end].strip()


def build_rules_markdown(routing_core: str, version: str) -> str:
    return f"""# Academic Research Skills (ARS v{version} — Antigravity Native Plugin)

This plugin bundles the five core Academic Research Skills (`deep-research`, `academic-paper`, `academic-paper-reviewer`, `academic-pipeline`, `sr-screener`), four role-restricted subagents, shared protocols, and deterministic Python verification scripts.

> Apply the rules below only to academic research, paper writing, peer review, and study screening requests. Requests unrelated to academic research do not invoke ARS.

## Plugin Resource Resolution

When working inside any user paper/research workspace, resolve ARS bundled resources from this plugin's installation root (default `~/.gemini/config/plugins/{PLUGIN_NAME}`, or the active plugin directory shown in the loaded `SKILL.md` paths) rather than the user's paper workspace:

- Skills: `<plugin_root>/skills/<skill>/SKILL.md`
- Shared protocols & schemas: `<plugin_root>/shared/...`
- Runtime verification & helper scripts: `<plugin_root>/scripts/...`
- Mode registry & capability boundaries: `<plugin_root>/MODE_REGISTRY.md`, `<plugin_root>/POSITIONING.md`, `<plugin_root>/docs/...`

## Executing Bundled Python Scripts

- Prefer `uv run <plugin_root>/scripts/<script>.py ...` (setting `UV_CACHE_DIR` under a temporary directory such as `./tmp/` when project conventions require it).
- If `uv` is unavailable on the user's machine, fall back to `python3` (Unix/macOS) or `py -3` (Windows).
- Never assume `scripts/` exists inside the user's paper workspace unless the user is working directly inside the ARS repository.

## Routing Discipline (Synced from `shared/references/routing_core.md`)

{ROUTING_BEGIN}
{routing_core}
{ROUTING_END}

## Mode & Utility Quick Reference

Antigravity loads the 5 core skills directly (no `/ars-*` slash wrappers are required). Map user intent directly to the corresponding skill and mode:

| Intent / Former `/ars-*` | Target Skill | Mode / Action |
| :--- | :--- | :--- |
| Full pipeline (`/ars-full`) | `academic-pipeline` | `(pipeline)` 10-stage end-to-end orchestrator |
| 3-way literature scan (`/ars-3w`) | `deep-research` | `three-way-scan` (WHY / HOW / WHAT) |
| Simulated peer review (`/ars-reviewer`) | `academic-paper-reviewer` | `full` (5-seat panel + synthesis) |
| Paper planning (`/ars-plan`) | `academic-paper` | `plan` (Socratic chapter planning) |
| Detailed outline (`/ars-outline`) | `academic-paper` | `outline-only` (outline + evidence map) |
| Literature review (`/ars-lit-review`) | `academic-paper` | `lit-review` (paper-format annotated bibliography) |
| Bilingual abstract (`/ars-abstract`) | `academic-paper` | `abstract-only` (abstract + keywords) |
| Citation check (`/ars-citation-check`) | `academic-paper` | `citation-check` (citation error report) |
| Paper revision (`/ars-revision`) | `academic-paper` | `revision` (revised draft + R&R responses) |
| Revision coaching (`/ars-revision-coach`) | `academic-paper` | `revision-coach` (roadmap / ethics-review skeleton) |
| Rebuttal audit (`/ars-rebuttal-audit`) | `academic-paper` | `rebuttal-audit` (QA existing rebuttal draft) |
| Format conversion (`/ars-format-convert`) | `academic-paper` | `format-convert` (LaTeX / DOCX / PDF / Markdown) |
| AI disclosure (`/ars-disclosure`) | `academic-paper` | `disclosure` (venue applicability / policy anchor) |
| Mark/unmark human read (`/ars-mark-read`, `/ars-unmark-read`) | Script utility | Run `<plugin_root>/scripts/ars_mark_read.py` (`--unmark` to rescind) |
| Invalidate citation cache (`/ars-cache-invalidate`) | Script utility | Run `<plugin_root>/scripts/ars_cache_invalidate.py` |

## Subagents & Control Boundaries (Honest Degradation)

- **Bundled subagents**: `research-architect-agent`, `synthesis-agent`, `report-compiler-agent` (file read/write/edit only; no shell or web access) and `screening-reviewer-agent` (strictly read-only `read_file` for blinded screening).
- **Hooks omitted**: Claude Code's `SessionStart` and `PreToolUse` write-scope guard hooks are not ported because Antigravity's `PreToolUse` payload does not carry a subagent `agent_type` field. Routing discipline is delivered via this rule file, and phase write-scope isolation relies on each agent's prompt-level Phase Boundary plus the native tool allowlists above.
"""


def build_plugin_json(upstream_manifest: dict[str, Any], plugin_repo_url: str) -> dict[str, Any]:
    version = str(upstream_manifest.get("version", "0.0.0"))
    author = upstream_manifest.get("author") or {
        "name": "Cheng-I Wu",
        "url": "https://github.com/Imbad0202",
    }
    description = (
        f"Antigravity native plugin port of Academic Research Skills (upstream v{version}): "
        "contract-audited academic research pipeline (research -> write -> review -> revise -> finalize) "
        "with 5 core skills, 35 modes, 4 role-restricted subagents, and deterministic citation/integrity verification scripts."
    )
    return {
        "name": PLUGIN_NAME,
        "displayName": PLUGIN_DISPLAY_NAME,
        "version": version,
        "description": description,
        "logo": "assets/logo.svg",
        "suggestedPrompts": SUGGESTED_PROMPTS,
        "author": author,
        "homepage": plugin_repo_url,
        "repository": {
            "type": "git",
            "url": plugin_repo_url,
        },
    }


def sync_from_upstream(
    upstream_root: Path,
    target_root: Path,
    *,
    upstream_url: str,
    plugin_repo_url: str,
) -> dict[str, Any]:
    manifest_path = upstream_root / ".claude-plugin" / "plugin.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Upstream manifest not found: {manifest_path}")

    upstream_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw_skills = upstream_manifest.get("skills", [])
    skill_names = [Path(s).name for s in raw_skills]
    if not skill_names:
        raise ValueError("Upstream manifest declared no skills")
    skill_name_set = set(skill_names)

    # Read upstream git metadata if available.
    upstream_commit = "unknown"
    upstream_commit_date = "unknown"
    try:
        upstream_commit = run_git(["rev-parse", "HEAD"], cwd=upstream_root)
        upstream_commit_date = run_git(["show", "-s", "--format=%cI", "HEAD"], cwd=upstream_root)
    except RuntimeError:
        pass

    # Clean managed directories before syncing.
    for managed_dir in ("skills", "agents", "shared", "scripts", "docs", "rules"):
        safe_rmtree(target_root / managed_dir)

    # 1. Sync 5 core skills and rewrite cross-directory relative markdown links.
    total_skill_files = 0
    total_link_rewrites = 0
    for skill in skill_names:
        src_skill_dir = upstream_root / skill
        if not src_skill_dir.is_dir():
            raise FileNotFoundError(f"Declared skill folder missing in upstream: {src_skill_dir}")
        dst_skill_dir = target_root / "skills" / skill
        total_skill_files += copy_filtered_tree(src_skill_dir, dst_skill_dir)

        for md_file in dst_skill_dir.rglob("*.md"):
            orig_rel = f"{skill}/{md_file.relative_to(dst_skill_dir).as_posix()}"
            text = md_file.read_text(encoding="utf-8")
            updated, count = rewrite_skill_markdown_links(text, orig_rel, skill_name_set)
            if count > 0:
                md_file.write_text(updated, encoding="utf-8", newline="\n")
                total_link_rewrites += count

    # 2. Convert plugin-level agents into Antigravity subagent format.
    agents_meta: list[dict[str, Any]] = []
    src_agents_dir = upstream_root / "agents"
    if src_agents_dir.is_dir():
        for agent_file in sorted(src_agents_dir.glob("*.md")):
            meta = convert_agent_file(agent_file, target_root / "agents" / agent_file.name)
            agents_meta.append(meta)

    # 3. Sync shared/, runtime scripts/, runtime docs/, and root compliance/reference files.
    shared_files = copy_filtered_tree(upstream_root / "shared", target_root / "shared")
    script_files = copy_filtered_tree(
        upstream_root / "scripts",
        target_root / "scripts",
        exclude_top_dirs={"fixtures", "legacy"},
        exclude_top_file_prefixes=("test_",),
        exclude_top_files={"conftest.py"},
    )
    doc_files = copy_filtered_tree(
        upstream_root / "docs",
        target_root / "docs",
        exclude_top_dirs={"changelog-archive"},
    )

    for root_file in ROOT_FILES_TO_SYNC:
        src_f = upstream_root / root_file
        if src_f.is_file():
            shutil.copy2(src_f, target_root / root_file)

    # 4. Generate plugin.json and rules/AGENTS.md.
    plugin_json = build_plugin_json(upstream_manifest, plugin_repo_url)
    (target_root / "plugin.json").write_text(
        json.dumps(plugin_json, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    routing_core = extract_routing_core(upstream_root)
    rules_md = build_rules_markdown(routing_core, plugin_json["version"])
    rules_path = target_root / "rules" / "AGENTS.md"
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    rules_path.write_text(rules_md, encoding="utf-8", newline="\n")

    # 5. Write UPSTREAM.json lockfile.
    upstream_lock = {
        "upstream_repo": upstream_url,
        "upstream_version": plugin_json["version"],
        "upstream_commit": upstream_commit,
        "upstream_commit_date": upstream_commit_date,
        "synced_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "skills": skill_names,
        "agents": agents_meta,
        "stats": {
            "skill_files": total_skill_files,
            "shared_files": shared_files,
            "script_files": script_files,
            "doc_files": doc_files,
            "markdown_link_rewrites": total_link_rewrites,
        },
    }
    (target_root / "UPSTREAM.json").write_text(
        json.dumps(upstream_lock, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return upstream_lock


def validate_plugin(target_root: Path) -> list[str]:
    errors: list[str] = []

    # 1. Validate plugin.json
    plugin_json_path = target_root / "plugin.json"
    if not plugin_json_path.is_file():
        errors.append("Missing plugin.json")
        return errors

    try:
        manifest = json.loads(plugin_json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"Invalid JSON in plugin.json: {exc}")
        return errors

    unknown_keys = set(manifest.keys()) - ALLOWED_PLUGIN_JSON_KEYS
    if unknown_keys:
        errors.append(f"Unknown top-level keys in plugin.json: {sorted(unknown_keys)}")

    if not manifest.get("name"):
        errors.append("plugin.json missing 'name'")
    if not manifest.get("description"):
        errors.append("plugin.json missing 'description'")

    logo_rel = manifest.get("logo")
    if logo_rel and not (target_root / logo_rel).is_file():
        errors.append(f"plugin.json logo file does not exist: {logo_rel}")

    prompts = manifest.get("suggestedPrompts", [])
    if prompts and (not isinstance(prompts, list) or len(prompts) > 3):
        errors.append("plugin.json suggestedPrompts must be a list of at most 3 items")

    homepage = manifest.get("homepage", "")
    if homepage and not homepage.startswith("https://"):
        errors.append(f"plugin.json homepage must start with https://: {homepage}")

    repo_field = manifest.get("repository")
    repo_url = repo_field.get("url", "") if isinstance(repo_field, dict) else (repo_field or "")
    if repo_url and not repo_url.startswith("https://"):
        errors.append(f"plugin.json repository URL must start with https://: {repo_url}")

    # 2. Validate hooks.json absence (by design)
    if (target_root / "hooks.json").exists():
        errors.append("Unexpected hooks.json present (hooks are intentionally omitted)")

    # 3. Validate skills/
    skills_dir = target_root / "skills"
    if not skills_dir.is_dir():
        errors.append("Missing skills/ directory")
    else:
        skill_dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir())
        if len(skill_dirs) != 5:
            errors.append(f"Expected 5 skills in skills/, found {len(skill_dirs)}: {[p.name for p in skill_dirs]}")
        for sdir in skill_dirs:
            skill_md = sdir / "SKILL.md"
            if not skill_md.is_file():
                errors.append(f"Missing SKILL.md in {sdir}")
                continue
            try:
                fm_text, _ = split_frontmatter(skill_md.read_text(encoding="utf-8"))
                fm = parse_simple_frontmatter(fm_text)
                if strip_yaml_quotes(fm.get("name", "")) != sdir.name:
                    errors.append(f"Skill frontmatter name mismatch in {skill_md}: {fm.get('name')!r} != {sdir.name!r}")
                if not strip_yaml_quotes(fm.get("description", "")):
                    errors.append(f"Empty description in {skill_md}")
            except (OSError, ValueError) as exc:
                errors.append(f"Failed parsing frontmatter in {skill_md}: {exc}")

        # Validate rewritten relative ../ markdown links in skills/**/*.md
        for md_file in skills_dir.rglob("*.md"):
            text = md_file.read_text(encoding="utf-8")
            for match in MARKDOWN_LINK_RE.finditer(text):
                raw_target = match.group(2)
                if (
                    raw_target.startswith(("http://", "https://", "mailto:", "file://", "#", "/"))
                    or "<" in raw_target
                    or ">" in raw_target
                ):
                    continue
                path_part = raw_target.split("#", 1)[0]
                if not path_part.startswith("../"):
                    continue
                resolved = (md_file.parent / path_part).resolve()
                try:
                    resolved.relative_to(target_root.resolve())
                except ValueError:
                    errors.append(f"Link escapes plugin root in {md_file.relative_to(target_root)}: {raw_target}")
                    continue
                if not resolved.exists():
                    errors.append(f"Broken relative link in {md_file.relative_to(target_root)}: {raw_target}")

    # 4. Validate agents/
    agents_dir = target_root / "agents"
    if not agents_dir.is_dir():
        errors.append("Missing agents/ directory")
    else:
        agent_files = sorted(agents_dir.glob("*.md"))
        if len(agent_files) != 4:
            errors.append(f"Expected 4 agents in agents/, found {len(agent_files)}")
        for af in agent_files:
            try:
                fm_text, _ = split_frontmatter(af.read_text(encoding="utf-8"))
                fm = parse_simple_frontmatter(fm_text)
                if fm.get("subagent") != "true":
                    errors.append(f"Agent {af.name} missing 'subagent: true'")
                if fm.get("mainAgent") != "false":
                    errors.append(f"Agent {af.name} missing 'mainAgent: false'")
                if "model" in fm:
                    errors.append(f"Agent {af.name} must not define 'model'")
                if not fm.get("tools"):
                    errors.append(f"Agent {af.name} missing 'tools'")
            except (OSError, ValueError) as exc:
                errors.append(f"Failed parsing agent frontmatter in {af.name}: {exc}")

    # 5. Validate rules/AGENTS.md
    rules_path = target_root / "rules" / "AGENTS.md"
    if not rules_path.is_file():
        errors.append("Missing rules/AGENTS.md")
    else:
        rules_bytes = rules_path.read_bytes()
        if len(rules_bytes) > MAX_RULE_BYTES:
            errors.append(f"rules/AGENTS.md exceeds 24 KB limit ({len(rules_bytes)} bytes)")
        rules_text = rules_bytes.decode("utf-8")
        if rules_text.startswith("---\n"):
            errors.append("rules/AGENTS.md should be plain markdown without frontmatter")
        if ROUTING_BEGIN not in rules_text or ROUTING_END not in rules_text:
            errors.append("rules/AGENTS.md missing routing-core block")

    # 6. Validate pruning and compliance files
    scripts_dir = target_root / "scripts"
    if scripts_dir.is_dir():
        stray_tests = list(scripts_dir.glob("test_*.py"))
        if stray_tests:
            errors.append(f"Found unpruned test files in scripts/: {len(stray_tests)}")
        if (scripts_dir / "fixtures").exists():
            errors.append("Found unpruned scripts/fixtures/ directory")

    for req_file in ("LICENSE", "NOTICE.md", "MODE_REGISTRY.md", "POSITIONING.md", "UPSTREAM.json"):
        if not (target_root / req_file).is_file():
            errors.append(f"Missing required root file: {req_file}")

    return errors


def install_plugin(target_root: Path, install_dir: Path, mode: str) -> str:
    install_dir.parent.mkdir(parents=True, exist_ok=True)
    resolved_src = target_root.resolve()

    if install_dir.exists() or install_dir.is_symlink() or _is_windows_junction(install_dir):
        if install_dir.resolve() == resolved_src and not _is_windows_junction(install_dir) and not install_dir.is_symlink():
            return f"Already located directly at {install_dir}"
        safe_rmtree(install_dir)

    if mode == "link" or (mode == "auto" and os.name != "nt"):
        try:
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(install_dir), str(resolved_src)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode != 0:
                    raise OSError(proc.stderr.strip() or proc.stdout.strip())
                return f"Mounted via Windows directory junction: {install_dir} -> {resolved_src}"
            os.symlink(resolved_src, install_dir, target_is_directory=True)
            return f"Mounted via symlink: {install_dir} -> {resolved_src}"
        except OSError as exc:
            if mode == "link":
                raise RuntimeError(f"Failed to link plugin into {install_dir}: {exc}") from exc

    # Copy fallback (skip .git, .github, tmp)
    copy_filtered_tree(
        resolved_src,
        install_dir,
        exclude_top_dirs={".git", ".github", "tmp", ".tmp"},
    )
    return f"Installed via copy to {install_dir}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync and validate the Academic Research Skills Antigravity native plugin."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=None,
        help="Path to an existing local upstream academic-research-skills checkout.",
    )
    parser.add_argument(
        "--repo-url",
        default=os.environ.get("ARS_UPSTREAM_URL", DEFAULT_UPSTREAM_URL),
        help="Upstream Git URL to shallow-clone when --source is not given.",
    )
    parser.add_argument(
        "--ref",
        default=None,
        help="Optional upstream git tag, branch, or commit SHA to sync.",
    )
    parser.add_argument(
        "--plugin-repo-url",
        default=os.environ.get("ARS_PLUGIN_REPO_URL", DEFAULT_PLUGIN_REPO_URL),
        help="Homepage/repository URL written to plugin.json.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Only validate the current repository without syncing from upstream.",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install/mount this plugin into Antigravity's global plugins directory.",
    )
    parser.add_argument(
        "--install-dir",
        type=Path,
        default=Path.home() / ".gemini" / "config" / "plugins" / PLUGIN_NAME,
        help="Target Antigravity plugin installation directory.",
    )
    parser.add_argument(
        "--install-mode",
        choices=("auto", "link", "copy"),
        default="auto",
        help="Install mode: auto (copy on Windows since Antigravity skips junctions; symlink on Unix), link, or copy.",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent

    if not args.check_only:
        cloned_dir: Path | None = None
        try:
            if args.source is not None:
                upstream_root = args.source.resolve()
                upstream_url = DEFAULT_UPSTREAM_URL
            else:
                upstream_url = args.repo_url
                cloned_dir = clone_upstream(upstream_url, args.ref, repo_root / "tmp")
                upstream_root = cloned_dir

            lock = sync_from_upstream(
                upstream_root,
                repo_root,
                upstream_url=upstream_url,
                plugin_repo_url=args.plugin_repo_url,
            )
            stats = lock["stats"]
            print(
                f"Synced upstream v{lock['upstream_version']} ({lock['upstream_commit'][:10]}): "
                f"{stats['skill_files']} skill files, {len(lock['agents'])} agents, "
                f"{stats['shared_files']} shared, {stats['script_files']} runtime scripts, "
                f"{stats['doc_files']} docs ({stats['markdown_link_rewrites']} relative links rewritten)."
            )
        finally:
            if cloned_dir is not None:
                safe_rmtree(cloned_dir)

    errors = validate_plugin(repo_root)
    if errors:
        print("Validation FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("Validation PASSED: plugin.json, 5 skills, 4 agents, rules/AGENTS.md, and relative links OK.")

    if args.install:
        msg = install_plugin(repo_root, args.install_dir, args.install_mode)
        print(msg)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
