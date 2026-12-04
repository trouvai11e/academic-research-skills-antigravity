# Academic Research Skills — Antigravity Native Plugin

> Unofficial **Antigravity** native plugin port of [Imbad0202/academic-research-skills](https://github.com/Imbad0202/academic-research-skills) (by Cheng-I Wu), licensed under [CC-BY-NC-4.0](LICENSE).

面向 **Google Antigravity** 的原生插件移植版，完整打包了上游 **Academic Research Skills (ARS)** 的 5 个核心学术研究与论文写作技能、4 个权限隔离的 Subagent、共享协议与确定性 Python 校验脚本。仓库根目录本身就是一个合法的 Antigravity 插件，支持直接克隆安装与自动跟踪上游更新。

---

## 快速安装 / Quick Install

### 方式 1：直接克隆到 Antigravity 插件目录（推荐新机器使用）

```bash
git clone https://github.com/trouvai11e/academic-research-skills-antigravity.git \
  ~/.gemini/config/plugins/academic-research-skills
```

Windows PowerShell：

```powershell
git clone https://github.com/trouvai11e/academic-research-skills-antigravity.git `
  "$HOME\.gemini\config\plugins\academic-research-skills"
```

### 方式 2：克隆到独立开发目录 + 一键安装同步

```bash
git clone https://github.com/trouvai11e/academic-research-skills-antigravity.git
cd academic-research-skills-antigravity
uv run tools/sync_from_repo.py --check-only --install
# 无 uv 时可回退：python3 tools/sync_from_repo.py --check-only --install
```

> 说明：Windows 下 Antigravity 不会遍历目录联接（Junction），因此 `--install` 在 Windows 上默认执行干净的目录复制；macOS / Linux 默认创建符号链接（均可通过 `--install-mode copy|link` 手动覆盖）。

安装完成后无需重启，下一轮对话即可自动加载；你也可以在 Antigravity 的 Customizations / Plugins 页面随时一键启用或禁用。

---

## 插件包含内容 / What's Included

| 组件 | 内容 | 说明 |
| :--- | :--- | :--- |
| **5 个核心 Skills** (`skills/`) | `deep-research`, `academic-paper`, `academic-paper-reviewer`, `academic-pipeline`, `sr-screener` | 完整保留 35 种研究/写作/审稿/筛选模式，已自动修正迁入 `skills/` 后的跨目录相对链接 |
| **4 个原生 Subagents** (`agents/`) | `research-architect-agent`, `synthesis-agent`, `report-compiler-agent`, `screening-reviewer-agent` | 已转为 Antigravity `subagent: true` 格式；前 3 个限定 `[read_file, write_file, edit_file]`（无 shell/联网），`screening-reviewer-agent` 严格只读 `[read_file]` |
| **常驻规则** (`rules/AGENTS.md`) | 资源路径解析、Python 执行指引、路由核心、模式/脚本速查表、控制边界声明 | 自动从上游 `shared/references/routing_core.md` 同步，控制在 24 KB 限制内 |
| **运行期共享资源** | `shared/`, `scripts/`, `docs/`, `MODE_REGISTRY.md`, `POSITIONING.md` | 已裁剪开发测试与评测目录（`evals/`, `audits/`, `tests/`, `scripts/test_*.py`, `scripts/fixtures/` 等） |
| **上游版本锁与同步工具** | `UPSTREAM.json`, `tools/sync_from_repo.py`, `.github/workflows/sync-upstream.yml` | 支持一键从上游 GitHub 或本地克隆重新同步并执行结构/链接自检 |

---

## 与 Claude Code 原版的差异（控制边界说明）

为了遵循上游项目诚实披露控制能力的原则，明确列出本移植版与 Claude Code 原生插件的差异：

1. **未移植 `/ars-*` 斜杠命令包装文件**：Antigravity 插件不加载 `commands/`；全部 35 种模式均可直接通过 5 个核心 Skill 和自然语言触发（速查表已内置于 [`rules/AGENTS.md`](rules/AGENTS.md)）。
2. **未移植 Claude Code Hooks（`SessionStart` 与 `PreToolUse`）**：
   - 原 `SessionStart` 路由公告已并入常驻规则 [`rules/AGENTS.md`](rules/AGENTS.md)，零会话启动开销；
   - 原 `PreToolUse` 写范围护栏依赖 Claude Code payload 中的 `agent_type` 字段识别 subagent 身份，而 Antigravity 的 `PreToolUse` payload 不包含该字段，因此未移植。阶段隔离由各 Agent prompt 内的 Phase Boundary 与上述 Antigravity 原生 `tools` 白名单共同承担。
3. **Python 脚本调用**：在任意论文工作区运行时，插件规则会指引 Agent 从本插件安装目录解析 `scripts/`，优先使用 `uv run` 执行（无 `uv` 时回退 `python3` / `py -3`）。

---

## 从上游同步更新 / Syncing from Upstream

```bash
# 1. 默认浅克隆上游 GitHub 最新版本并校验
uv run tools/sync_from_repo.py

# 2. 指定镜像/代理 URL 或特定 tag / commit
uv run tools/sync_from_repo.py \
  --repo-url https://gh-proxy.com/https://github.com/Imbad0202/academic-research-skills.git \
  --ref main

# 3. 从本机已克隆的上游目录离线同步
uv run tools/sync_from_repo.py --source ../academic-research-skills

# 4. 仅运行结构与链接校验（不修改文件）
uv run tools/sync_from_repo.py --check-only
```

本仓库还配置了 [`.github/workflows/sync-upstream.yml`](.github/workflows/sync-upstream.yml)，每周自动检查上游更新；当上游有新提交或构建产物发生变化时，会自动提交 PR 供审核合并。当前同步的上游版本与 commit SHA 记录在 [`UPSTREAM.json`](UPSTREAM.json)。

---

## 许可与署名 / License & Attribution

- **Upstream Author**: Cheng-I Wu ([Imbad0202](https://github.com/Imbad0202))
- **Upstream Repository**: <https://github.com/Imbad0202/academic-research-skills>
- **License**: Creative Commons Attribution-NonCommercial 4.0 International (**CC-BY-NC-4.0**). See [`LICENSE`](LICENSE), [`NOTICE.md`](NOTICE.md), and [`CITATION.cff`](CITATION.cff).
- **Port Changes**: Repackaged into Antigravity native plugin layout (`plugin.json`, `skills/`, `agents/`, `rules/AGENTS.md`, `assets/logo.svg`), rewrote cross-directory relative Markdown links for `skills/<name>/`, mapped subagent tool allowlists to Antigravity native tool names, pruned test/eval fixtures, omitted Claude Code-specific `hooks/` and `commands/`, and added automated upstream sync tooling (`tools/sync_from_repo.py`).
