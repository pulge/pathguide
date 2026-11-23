---
title: "Parallel work with Orca"
type: guide
tags: [pathguide, workflow, orca, agents]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[AGENTS]]"
  - "[[REFACTOR]]"
  - "[[STATUS]]"
  - "[[TESTING]]"
---

# Parallel work with Orca

How independent changes are built in parallel here: one **Orca worktree per task**, one agent per worktree, the
orchestrator (the main session) merges and reviews. Orca is the source of truth for worktrees and terminals, so use
the `orca` CLI, not raw `git worktree`.

## Setup facts (this machine)

- CLI: `orca` (`C:\Users\First Last\AppData\Local\Programs\orca\resources\bin\orca.exe`). `ORCA_CLI_COMMAND` and `ORCA_DEV_REPO_ROOT` are unset, so plain `orca`.
- Always pass `--json`. Version-matched guide: `orca skills get orca-cli` (details for browser/plugins via `--reference`).
- A worktree id is the whole `<repoId>::<worktreePath>` string from `orca worktree create --json`, not the repo id alone.
- Don't run `orca open` or restart Orca if a call fails with `runtime_access_denied`; re-run with permission instead.
- Compiling: see [[AGENTS]] (space-free data dir). **Each worktree uses its own `--build-path`** (e.g. `C:/ard-build-r03`) so parallel builds don't clobber each other.

## Rules for every worker

1. **Base branch is `fix/firmware-r02-local-lidar-warning`** (R-01 and R-02 aren't merged to `main` yet). Branch from it, not from `main`.
2. **Touch only your own hunks.** All firmware items edit `pathguide.ino`; keep changes inside your area (see table) so merges stay clean.
3. **Don't edit the shared status docs** (`CHANGELOG.md`, `docs/REFACTOR.md`, `docs/STATUS.md`). Report what should change; the orchestrator updates them once after merging. You may edit docs that describe your own change (e.g. `PROTOCOL.md` for a protocol change, in the same commit).
4. One finding per commit, Conventional Commits (`fix(firmware): R-0X ...`), **no co-author or "Generated with" trailer**.
5. Compile before reporting done. Say "compiled, not tested on device". Never claim a speed-up without numbers ([[TESTING]]).
6. Never print, copy or commit the Wi-Fi password or any token.
7. Finish with a short report: commit hash, what changed, compile result (flash/RAM), risks, and what the orchestrator must update in the shared docs.

## When not to parallelize (token budget)

Every worker starts cold and re-reads the repo, so parallel agents cost **more** tokens in total, not fewer. Use them
only when tasks are independent *and* large enough to pay for that. For the sprint, only R-03 was needed for the first
proof of concept, and it was done inline in the main session. Parked until there's budget and a reason: R-04, R-06,
R-05, R-07, the simulator.

## Which model and effort for which worker

Chosen from Anthropic's current docs (sources below). Effort is calibrated **per model**, so the same level name is not
the same amount of thinking on different models; treat this as a starting point and step up only on a measured failure.

| Worker | Task | Model | Effort | Why |
|---|---|---|---|---|
| W1 | R-03 Wi-Fi reconnect (`setup()`, `loop()`, new `wifiTask`) | `claude-opus-5-5` | **high** | P0 and safety-relevant, FreeRTOS tasks on two cores, a UDP restart race, and it can't be tested on a device. That is "work where verification matters or edge cases are likely". Opus 5.5 defaults to medium, so set high explicitly. Not xhigh (that's for 30+ minute tasks) and not max (small gains, overthinking). |
| W2 | R-04 command polling (`lidarTask`, `handleTelemetryCommands`) | `claude-sonnet-5-5` | **medium** | Small and well specified: the docs say start Sonnet 5.5 at medium for well-specified agentic coding, high for harder or longer. The one trap (changing the LiDAR rate breaks R-02's "2 readings" debounce, which assumes 10 Hz) goes in the prompt instead of buying more effort. |
| W3 | R-06 `secrets.h` + `secrets.example.h` (top of `pathguide.ino`, `.gitignore`) | `claude-haiku-5-5` | **medium** | Mechanical and well specified. Docs: Haiku at medium for most work including agentic coding; low is more likely to skip a check, and a skipped check here means a broken build or a leaked secret. Step up to Sonnet 5.5 medium if it fails the compile or leaves the password in a tracked file. |
| W4 | Simulator `tools/simulator/` (new files, Python) | `claude-sonnet-5-5` | **medium** | Greenfield but fully described by [[PROTOCOL]]; no overlap with the firmware files. |
| Review | After merge: one independent review of the combined firmware diff (concurrency, safety rule 1, protocol compatibility) | `claude-opus-5-5` | **high** | A second set of eyes on the riskiest code. Runs once, so the cost is small. |
| Orchestrator | Merges branches, updates shared docs, runs the final compile | the session model | session default | Mostly coordination, not deep reasoning. |

Not used: **Fable** (the docs aim it at the hardest, longest tasks; none of these are) and **max** anywhere.
Defaults to remember: Opus 5.5, Haiku 5.5 → medium; Sonnet 5.5 → high on the API. The effort page and the Claude Code
model page disagree on some defaults (e.g. Fable 5.2), so set effort explicitly rather than trusting the default.

Cost: every worker spends its own tokens and counts toward the same usage limits. Four small workers plus one review is
the ceiling for this sprint; don't spawn more than the table says.

## Commands (from the `orca-cli` guide)

```text
orca worktree create --name <task> --base-branch fix/firmware-r02-local-lidar-warning --no-parent \
     --agent claude --model <model-id> --effort <level> --prompt "<brief>" --json
orca worktree ps --json                          # who is running / waiting
orca worktree set --worktree active --comment "R-03: compiled, committing" --json   # card status line
orca terminal read --terminal <handle> --screen --json
orca terminal wait --terminal <handle> --for tui-idle --timeout-ms 300000 --json
orca worktree rm --worktree id:<repoId>::<worktreePath> --force --json              # only after merge
```

Address each agent through the single `launch.outcome.handle` from the create call. After an Orca restart, re-list
and use the replacement handle only. Results come back through a worker report (see the `orchestration` skill); use
`terminal send` only for one-off nudges.

## Sources

- Effort levels and per-model advice: [platform.claude.com, Effort](https://platform.claude.com/docs/en/build-with-claude/effort)
- Model aliases, effort in Claude Code: [Model configuration](https://code.claude.com/docs/en/model-config)
- Subagent `model` / `effort` fields and precedence: [Create custom subagents](https://code.claude.com/docs/en/sub-agents)
- Parallel agents and cost: [Dynamic workflows](https://code.claude.com/docs/en/workflows)
- Not read: the [model and effort blog post](https://claude.com/blog/claude-model-and-effort-level-in-claude-code).
  The two Claude Code pages were only partly retrieved, so details that matter should be re-checked on the live page.
