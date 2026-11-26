---
title: "Parallel work with Orca and Gemini (Antigravity)"
type: guide
tags: [pathguide, workflow, orca, agents, gemini]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[AGENTS]]"
  - "[[REFACTOR]]"
  - "[[SPEC]]"
  - "[[STATUS]]"
  - "[[TESTING]]"
---

# Parallel work with Orca and Gemini (Antigravity)

How independent changes are built in parallel here: one **isolated worktree per task**, one agent per worktree, and the
orchestrator (the main session) merges, updates shared docs, and runs final checks. When Orca is managing workspaces, use
the `orca` CLI, not raw `git worktree`. When working inside Google Antigravity (`agy`), you can use its built-in
worktree subagents (`Workspace: "branch"` or `"share"`) without needing Orca running.

## Setup facts (this machine)

- Installed agent CLIs:
  - `orca` (`C:\Users\First Last\AppData\Local\Programs\orca\resources\bin\orca.exe`) — `ORCA_CLI_COMMAND` and `ORCA_DEV_REPO_ROOT` are unset, so plain `orca`.
  - `agy` (`C:\Users\First Last\AppData\Local\agy\bin\agy.exe`) — Antigravity CLI for Gemini (and configured partner) models; check live IDs with `agy models`.
  - `claude` (Claude Code) and `codex` (OpenAI Codex).
- Orca conventions:
  - Always pass `--json`. Version-matched guide: `orca skills get orca-cli` (details for browser/plugins via `--reference`).
  - A worktree id is the whole `<repoId>::<worktreePath>` string from `orca worktree create --json`, not the repo id alone.
  - Don't run `orca open` or restart Orca if a call fails with `runtime_access_denied`; re-run with permission instead.
- Build isolation across parallel worktrees:
  - Firmware: see [[AGENTS]] (space-free data dir). **Each worktree uses its own `--build-path`** (e.g. `C:/ard-build-r03`) so parallel builds don't clobber each other.
  - Native app (`native/`): generated `native/android/` and `native/.tools/` are gitignored; do not run two Gradle builds against the same `GRADLE_USER_HOME` cache concurrently if locking occurs.

## Rules for every worker

1. **Base branch is `main`.** R-01 to R-04 and R-06 are merged to `main`. Check `git branch -a` before creating a worktree; pass `--base-branch <branch>` only when intentionally stacking on an unmerged feature branch.
2. **Touch only your own files and hunks.** Keep changes inside your assigned area (`firmware/pathguide/pathguide.ino`, `native/`, `alerts/`, `mobile/`, `tools/simulator/`) so merges stay clean. Respect the server preservation constraint in [[AGENTS]]: never modify `Pathguide/` or `backups/`.
3. **Don't edit the shared status docs** (`CHANGELOG.md`, `docs/REFACTOR.md`, `docs/STATUS.md`) in parallel workers. Report what should change; the orchestrator updates them once after merging so there are no merge conflicts and the line numbers checked by `python tools/test_pathguide.py` stay intact. You may edit docs dedicated to your own change (e.g. `docs/PROTOCOL.md` or `docs/NATIVE-APP.md`) in the same commit.
4. One logical change per commit, Conventional Commits (`feat(native): ...`, `fix(firmware): ...`), **no co-author or "Generated with" trailer**.
5. Commands written in docs or printed by tools must work in **Windows PowerShell 5.1** (see [[AGENTS]]).
6. Compile and run your area's checks before reporting done. Mark unverified hardware edits "compiled, not tested on device" (firmware) or "not tested on a real phone" (native/mobile). Never claim a speed-up without before/after numbers ([[TESTING]]).
7. Never print, copy or commit Wi-Fi passwords, bot tokens, pair codes or device keys.
8. Finish with a short report: commit hash, what changed, build/test results, risks, and what the orchestrator must update in the shared docs.

## When to use worktrees vs stay inline (token and quota budget)

Every parallel worker starts cold and re-reads the repo (`AGENTS.md`, `docs/STATUS.md`, area docs), so parallel agents spend
**more** tokens in total, not fewer, and count toward the same usage limits.

| Situation | Recommended mode | Why |
|---|---|---|
| Small (<15 min), sequential, or overlapping files (e.g. two edits to `pathguide.ino` or `App.tsx`) | **Inline in the main session** | No cold-start token overhead and no merge conflicts. |
| Broad codebase survey, log inspection, or independent diff review (no file edits) | **Read-only subagent** (`Workspace: "inherit"` in Antigravity) | Clean context window without creating a worktree or duplicating builds. |
| Two or more **independent, disjoint** tasks large enough to pay for cold-start cost (e.g. `firmware/` + `native/` + `tools/simulator/`), or an isolated experiment (e.g. `server/` recovery comparison) | **Isolated worktree** (`orca worktree create` or Antigravity `Workspace: "branch"` / `"share"`) | Parallel edits and builds cannot step on each other or dirty a known-good checkout. |
| Near a 5-hour or weekly quota cap | **Inline only** | Avoid duplicating context across workers. |

Ceiling: keep parallel workers bounded (at most 3–4 small workers plus 1 post-merge review).

## Which model and effort for which worker

Effort (or Gemini `thinking_level`) is calibrated **per model**, so the same level name does not mean the same amount of
thinking across models or providers. Defaults also differ by model, so **always set effort explicitly** instead of relying
on defaults. Start at the recommended tier and step up only on a measured failure (failed build, missed edge case, wrong logic).

### Gemini models and effort levels (Antigravity `agy` and Gemini API)

Run `agy models` to verify the live list on this machine. In `agy`, pass `--model <id> --effort <level>` (or switch interactively with `/effort`). In the Gemini API, the equivalent field is `thinking_level` (`minimal`, `low`, `medium`, `high`, `xhigh`).

| Tier | Model ID (`agy models`) | Supported effort | Default | Best fit in PathGuide |
|---|---|---|---|---|
| Frontier reasoning | `gemini-4-neon` (or `gemini-4-hydrogen`) | `low`, `medium`, `high`, `xhigh` | `high` | P0/safety-critical code, concurrency (FreeRTOS, Android foreground service), server recovery equivalence review, hard debugging. Use **`high`** by default; reserve **`xhigh`** for deep multi-file root-cause bugs or architecture where `high` failed. |
| Balanced coding | `gemini-4-carbon` (or `gemini-4-argon`) | `low`, `medium`, `high` | `medium` | Well-specified agentic coding, UI screens (`native/`, `mobile/`), relay/bot features, greenfield modules (`tools/simulator/`), writing tests. Start at **`medium`**; step up to **`high`** on failure. |
| Fast / low-cost | `gemini-3.8-flash` | `low`, `medium`, `high` (API Flash variants also support `minimal`) | `medium` | Mechanical edits, config/boilerplate, doc updates, read-only codebase research subagents. Use **`medium`** for code/config edits (`low` is more likely to skip checks or miss a secret/PowerShell rule). |
| Orchestrator | `gemini-pro-orchestrator-neon` / `gemini-pro-orchestrator` / `gemini-pro-orchestrator-argon` | preset | preset | Multi-agent coordination when fanning out subagents or workflows; otherwise use the session model. |

### Task-to-model matrix (Gemini and Claude)

| Task class | Example PathGuide work | Gemini (`agy`) | Claude (`claude`) | Why |
|---|---|---|---|---|
| Safety-critical / concurrent / hardware-untested | Firmware R-03/R-08/R-15, Android `ListeningService` lifecycle, server recovery behavior verification | `gemini-4-neon` (`high`; `xhigh` only on failure) | `claude-opus-5-5` (`high`) | Edge cases and races cannot be verified on hardware here; needs deep first-pass verification without overthinking (`xhigh`/`max`). |
| Well-specified coding & greenfield modules | Firmware R-04, `tools/simulator/`, `native/` UI & tests, `alerts/` features | `gemini-4-carbon` or `gemini-4-argon` (`medium`; `high` on failure) | `claude-sonnet-5-5` (`medium`) | Clear spec in [[PROTOCOL]]/[[SPEC]]; put known traps directly in the prompt instead of buying higher effort. |
| Mechanical edits, docs, config & research | `secrets.h` wiring, doc updates, read-only codebase research | `gemini-3.8-flash` (`medium`; step up to `gemini-4-carbon` `medium` if checks fail) | `claude-haiku-5-5` (`medium`) | Fast and cheap; `medium` avoids skipped compile, PowerShell, or secret checks. |
| Independent post-merge review | Combined diff audit (concurrency, safety rule 1, protocol contract, server business-logic preservation) | `gemini-4-neon` (`high`) or `gemini-4-hydrogen` (`high`) | `claude-opus-5-5` (`high`) | Runs once per merge; high-leverage second set of eyes. |
| Orchestrator | Merges branches, updates `STATUS.md`/`CHANGELOG.md`/`REFACTOR.md`, runs final checks | `gemini-pro-orchestrator` or session model (`medium`) | session default | Mostly coordination, not deep reasoning. |

Claude defaults to remember: Opus 5.5 and Haiku 5.5 default to `medium`; Sonnet 5.5 defaults to `high` on the API. Do not use **Fable** or `max` for routine PathGuide work. Codex workers use `--agent codex --model <model-id> --effort <level>` with the same principle: start balanced (`medium`/`high`) and escalate only on failure.

## Commands

Replace every `<placeholder>` with the real value **without the brackets** (for example `--name native-webview` instead of `--name <task>`).

### Antigravity (`agy` / Gemini)

```powershell
agy models
agy --model gemini-4-carbon-medium --effort medium --prompt "Implement the simulator tests"
```

Inside an interactive `agy` session:
- Use `/effort` to change reasoning effort mid-session, `/agents` to monitor background subagents (`Alt+J` jumps to the next approval, `Ctrl+K` approves inline), and `/compact` when context grows long.
- When delegating from an Antigravity agent: use `invoke_subagent` with `Workspace: "inherit"` for read-only research/review, or `Workspace: "branch"` / `"share"` for parallel code edits in an isolated worktree.

### Orca (`orca`, PowerShell 5.1)

```powershell
# Launch a Claude or Codex worker in a new worktree from main:
orca worktree create --name <task> --no-parent --agent claude --model claude-sonnet-5-5 --effort medium --prompt "<brief>" --json
orca worktree create --name <task> --no-parent --agent codex --model <model-id> --effort high --prompt "<brief>" --json

# Or create an Orca worktree and run agy (Gemini) inside its terminal:
orca worktree create --name <task> --no-parent --json

# Monitor and clean up:
orca worktree ps --json
orca worktree set --worktree active --comment "native: engine checks passing" --json
orca terminal read --terminal <handle> --screen --json
orca terminal wait --terminal <handle> --for tui-idle --timeout-ms 300000 --json
orca worktree rm --worktree id:<repoId>::<worktreePath> --force --json
```

Address each Orca agent through the single `launch.outcome.handle` from the create call. After an Orca restart, re-list
and use the replacement handle only. Note: Orca's documented `--agent` IDs are `claude`, `codex`, `omp`, `pi`, `grok`
(and other configured agents); for Gemini via `agy`, either use Antigravity's built-in worktree subagents or launch `agy`
in a plain Orca worktree terminal.

## Server worktree (C# recovery and client response-log feature)

Work on `server/Pathguide/` — including recovering missing files and implementing the client-required **real-time response-log feature** ([[SPEC#C# server real-time response logs: planning considerations]]) — MUST run in its own isolated Orca worktree so it never dirties the known-good main checkout or collides with firmware/native work.

### Mandatory server guardrails (brief every server worker with these)

1. **Snapshot and reference are read-only.** Never modify `backups/server-before-refactor-20261126-090242/server-and-compiled-app.zip` or the compiled `Pathguide/` reference folder ([[REFACTOR#Server snapshot and recovery]]).
2. **Preserve existing server behavior first.** Keep all prompts, guardrails, thresholds, alert priority and wording, timing rules, protocol messages, settings defaults, and error/reconnect behavior unchanged during recovery. Do not silently simplify or "fix" behavior. Verify equivalence against the compiled reference before adding the response-log feature (a successful build alone does not prove equivalence).
3. **Separate recovery from the response-log feature.** Keep the initial recovered baseline intact for comparison (its own commit or folder) before adding the client-requested real-time response logs. Any decompilation of missing DLLs requires explicit client permission first ([[REFACTOR]] S-02).
4. **Response-log contract ([[SPEC]]).** Track server uptime separately from per-event object/person/hazard response durations; record only timing points the server actually observes, and never report unavailable band-delivery timing as measured end-to-end latency.
5. **Recommended model and effort.** Use frontier reasoning (`gemini-4-neon` at `high`, or `claude-opus-5-5` at `high`) for recovery equivalence verification and concurrency/timing review in C#.

### Creating and running the server worktree (PowerShell 5.1)

Replace `<task>` with the worktree name **without the brackets** (for example `server-response-logs`).

```powershell
# Option A: plain Orca worktree (open its terminal and run agy / Gemini or dotnet directly)
orca worktree create --name server-response-logs --no-parent --json

# Option B: Orca worktree launching a Claude worker directly
orca worktree create --name server-response-logs --no-parent --agent claude --model claude-opus-5-5 --effort high --prompt "Read AGENTS.md, docs/STATUS.md, docs/REFACTOR.md (Server snapshot and recovery) and docs/SPEC.md (C# server real-time response logs). Never modify backups/ or Pathguide/. Keep changes inside server/Pathguide/ and report discrepancies and test results." --json

# Inside the server worktree, verify build and alert-bot connector:
dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64
python tools/e2e/notifier_check.py
```

When finished, do **not** edit `docs/STATUS.md`, `docs/REFACTOR.md`, or `CHANGELOG.md` inside the server worktree; report the commit hash, equivalence checks, response-log test results, and discrepancies so the orchestrator merges and updates shared docs once.

## Sources

- Gemini thinking levels and per-model defaults: [ai.google.dev, Gemini Thinking](https://ai.google.dev/gemini-api/docs/thinking)
- Antigravity CLI flags, models, effort and subagents: [antigravity.google, CLI Reference](https://antigravity.google/docs/cli/reference.md) and [Features](https://antigravity.google/docs/features.md)
- Claude effort levels and per-model advice: [platform.claude.com, Effort](https://platform.claude.com/docs/en/build-with-claude/effort)
- Claude Code model configuration and subagents: [Model configuration](https://code.claude.com/docs/en/model-config), [Create custom subagents](https://code.claude.com/docs/en/sub-agents), [Dynamic workflows](https://code.claude.com/docs/en/workflows)
