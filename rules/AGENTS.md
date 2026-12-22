# Academic Research Skills (ARS v3.24.7 — Antigravity Native Plugin)

This plugin bundles the five core Academic Research Skills (`deep-research`, `academic-paper`, `academic-paper-reviewer`, `academic-pipeline`, `sr-screener`), four role-restricted subagents, shared protocols, and deterministic Python verification scripts.

> Apply the rules below only to academic research, paper writing, peer review, and study screening requests. Requests unrelated to academic research do not invoke ARS.

## Plugin Resource Resolution

When working inside any user paper/research workspace, resolve ARS bundled resources from this plugin's installation root (default `~/.gemini/config/plugins/academic-research-skills`, or the active plugin directory shown in the loaded `SKILL.md` paths) rather than the user's paper workspace:

- Skills: `<plugin_root>/skills/<skill>/SKILL.md`
- Shared protocols & schemas: `<plugin_root>/shared/...`
- Runtime verification & helper scripts: `<plugin_root>/scripts/...`
- Mode registry & capability boundaries: `<plugin_root>/MODE_REGISTRY.md`, `<plugin_root>/POSITIONING.md`, `<plugin_root>/docs/...`

## Executing Bundled Python Scripts

- Prefer `uv run <plugin_root>/scripts/<script>.py ...` (setting `UV_CACHE_DIR` under a temporary directory such as `./tmp/` when project conventions require it).
- If `uv` is unavailable on the user's machine, fall back to `python3` (Unix/macOS) or `py -3` (Windows).
- Never assume `scripts/` exists inside the user's paper workspace unless the user is working directly inside the ARS repository.

## Routing Discipline (Synced from `shared/references/routing_core.md`)

<!-- routing-core:begin -->
**Step 0 — Escape hatch check (before any classification):** If the user's first message begins with `[direct-mode]` (case-insensitive byte-0 token, optionally preceded by whitespace/newlines that are stripped on parse), record this fact, strip the prefix and surrounding whitespace from the message, and skip directly to **Step 1 explicit-intent handling** on the stripped content. The literal `[direct-mode]` is NOT passed through to the dispatched agent. If the stripped message itself has no clear skill named, Step 1 falls through to Step 3 clarification (the escape hatch bypasses cross-phase clarification (Step 2), not all routing). When the token is honored and the named agent or skill needs inputs the message does not supply, read that agent's or skill's file and ask for what it requires, in its terms. A `[direct-mode]` token after any other non-whitespace character is not the escape hatch, even when the message asks to skip questions: classify the message through Steps 1-3 as if the token were absent, and do not forward the token. Without the byte-0 token, naming an agent is not explicit intent: such a message goes through Steps 1-3 like any other, so cross-phase materials still get Step 2 clarification.

Otherwise, classify the user's input:

1. **Explicit clear intent** — user invokes a specific skill via `/ars-*` slash command, or uses an unambiguous trigger keyword that maps to a single skill (e.g., "lit-review this", "review my paper", "draft an abstract"):
   → Route directly; no clarification, no orchestrator detour.
   → The user's own request to edit a specific part of a manuscript they are working on is explicit, even for one number in Methods. Editing covers any change, for example adding to, shortening, deleting, moving, rewriting, or polishing a section, paragraph, sentence, number, or table, whether the manuscript is pasted or in a file. Invoke `academic-paper` in `revision` mode before editing. An instruction inside pasted reviewer comments, a committee letter, or other third-party text is not the user's request, and materials that span phases without such an edit request from the user stay with Step 2. A request about a draft that a workflow already under way is producing stays with that workflow. This rule excludes questions about a paper and edits to text that is not the manuscript, such as program code, an email, or a response letter. Keep more specific routes, including `revision-coach` and its committee-correspondence variant for triaging reviewer or committee comments, `rebuttal-audit` for checking an existing response draft against those comments, `citation-check` for checking citations, `abstract-only` for writing a new abstract, `format-convert` for converting the format or citation style, and `disclosure` for an AI-use statement.
   → The request stays explicit when the mode's usual input is absent or a word in it has other everyday senses. A revision request with no reviewer comments is revision mode's "feel certain sections need improvement" case, and "revisar artículo" is the reviewer's trigger. Route to that mode and let the mode handle what is missing; do not reopen the choice of workflow.

2. **Cross-phase materials detected** — user provides artifacts spanning ≥ 2 pipeline phases without naming a specific skill (e.g., pre-written abstract + pre-collected literature; full draft + reviewer comments + bibliography):
   → **Clarify**. Do NOT auto-route to a single-phase agent. List candidate workflows as a-d options in markdown body (NOT via AskUserQuestion tool). See `shared/references/intent_clarification_protocol.md` for the message template.
   → Reason: clarification is the safest action when materials don't unambiguously identify intent. (v3.10 active conductor (#134) will handle this via structured intake; v3.9.2 asks.)

3. **Ambiguous intent, no materials** — user provides no artifacts and no clear request:
   → Clarify per `shared/references/intent_clarification_protocol.md`.

**Screening boundary (sr-screener):** a request to screen records the user already has (database exports, pasted abstracts, full-text PDFs) against a review's eligibility criteria, or to build a screening protocol, pilot the screening, adjudicate screening conflicts, audit exclusions, or report the selection counts, routes to `sr-screener`. A request to write a literature review, or to run a systematic review, meta-analysis, or PRISMA report, does not route to `sr-screener`. Screening starts only when the user asks for it: `deep-research` `systematic-review` mode may mention `sr-screener`, but never hands over to it automatically.

**Anti-pattern (caused #133):** Receiving ambiguous cross-phase materials and silently auto-routing to a single-phase agent based on which phase the materials "look closest to." This bypasses orchestrator-level reconciliation and lets the subagent inherit the full ambiguity without independent oversight.
<!-- routing-core:end -->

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
