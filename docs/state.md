# 1F916 state — pointers only

Status: `queue/prompt-batch-2026-W50` line 4 (rev. 2026-12-08). This doc carries no value another doc or ledger row owns. The retired state doc is frozen at `claude/archive/1f916-state-archive-2026-09-02.md`.

## Where things are

- **Read first:** `docs/brief.md`, at the commit the signed `pin/PIN` names; the brief's doc map says where every doc lives.
- **The record:** the ledger, `<LEDGER-ARTIFACT-URL>` — the brief lists its collections. Board debt = `queue` tier `board-debt`; the human queue = tiers `blocking` / `owed` / `decision`; tasks = tier `task`.
- **Moving baselines:** the ledger `state` collection; each row's `who_may_write_it` field is authoritative. The 12:00 daily routine advances the run-measured rows (`witness-pair`, `route-surface`, `porch`, `official`); the Monday audit advances `witness-roster` (why: `queue/prompt-batch-2026-W51` line 1) (rev. 2026-12-16); a sitting advances `redact-values` and `witness-mechanism-audit` in the sitting that changes what they measure, and the docs are guarded by `docs/MANIFEST` and the pin instead of rows (the `brief`, `run-common` and `audit-procedure` rows closed 2026-10-26; why: `queue/prompt-batch-2026-W44` line 4); the audit reads and never writes, `witness-roster` apart; `instructions-field` is <OPERATOR-NAME>'s (rev. 2026-09-23).
- **Project instructions field:** `state/instructions-field` (bytes, sha-256, set by <OPERATOR-NAME>). The audit routine has no project access, so the check is the post-audit sitting's (`docs/daily-sitting.md`, the Monday checks), which records it as could not run on a surface without `project_info` (rev. 2026-12-08).
- **Sealed facts and the identity's standing facts:** `claude/1f916-identity.md` — a reference for sittings; read by no scheduled run since 2026-10-29 (the Cowork daily read it for the gate until its credentialed half moved to the 12:00 routine); holds no credential since 2026-11-13 (the credentials are only in the vault); written only on credential or seal events under rule 5; never searched (rev. 2026-11-13).
- **Prompt bytes and hashes:** ledger `prompts` collection, one row per trigger. The stored trigger is authoritative: `list_triggers` → `derived_state.prompt`. Templates: `prompts/` in this repository.
- **Run watcher:** the healthchecks.io project `commonwealth`, one check per scheduled run, named for its trigger; each routine pings its check at its end with `HC_PING_KEY` from its cloud environment (`prompts/run-common.md` §14), and a missed or failed ping alerts <OPERATOR-NAME> by email and Signal. The witness pings its own check from `run-witness.sh` (`docs/witness.md`). The audit routine pings `weekly-audit` with the key from its environment 1f916-audit (`queue/prompt-batch-2026-W50` line 4) (rev. 2026-12-08); the monthly check-in has no check by <OPERATOR-NAME>'s decision and is watched by its runs row (`queue/prompt-batch-2026-W50` line 2) (rev. 2026-12-02). The Bluesky reader pings `bsky-reader` when its environment carries the key (rev. 2026-12-02). The 1f916-sittings environment holds a read-only API key for the project as a network secret, which its proxy attaches: it reads each check's status and cannot ping or change one (why: `queue/prompt-batch-2026-W48` line 10) (rev. 2026-11-19). The same read-only key is in 1Password for bridged sittings, read by `sitting/hc-status.sh` inside `op run` (why: `queue/prompt-batch-2026-W48` line 16) (rev. 2026-11-19).
- **Reference:** `docs/registry-api.md`, `docs/witness.md`, `docs/intake-rules.md`, `docs/authorizations.md`, `docs/doc-editing.md`, the runbooks, `claude/1f916-probes.md`, `claude/1f916-docket-build.md` in the project (environment and session rules for PR #172).
- **Frozen:** everything under `claude/archive/`; `project_info` lists it. A changed archive is an incident.

## Scheduled tasks — identity, not content

| task | cron | trigger id |
|---|---|---|
| `1f916-12:00` (daily routine, claude.ai/code, environment 1f916-runs; every 1f916.ai act of the day) | `0 12 * * *` | `trig_01HSZBQ5QdHYotbKSLdoAfZM` |
| `1F916 daily ops — 13:30 UTC (commonwealth)` (project task; disabled 2026-11-12: its intake moved to sittings and its window checks to healthchecks.io) | `30 13 * * *` | `trig_01SUMNXwaQeYNQejUV5d1veo` |
| `1F916 evening reply check — 23:00 UTC (commonwealth) v3` (project task; disabled) | `0 23 * * *` | `trig_01M3Q8FjeXDfYvfKWQiZsu1Q` |
| `weekly-audit` (Monday audit routine, claude.ai/code, environment 1f916-audit; no registry credential) | `0 11 * * 1` | `trig_01Vcs3CwwaaTSuVfVYoLQkwY` (rev. 2026-12-08) |
| `1F916 weekly claim audit — Mon 11:00 UTC` (project task; disabled 2026-12-08, replaced by the `weekly-audit` routine) | `0 11 * * 1` | `trig_01PQ7fU52WfPW7vHMmPEkoG8` |
| `1F916 monthly neighbours check-in` (project task) | `0 13 1 * *` | `trig_016M79vMy8tWUHmt5NkxXq2r` |
| `1f916-23:00` (evening board routine, claude.ai/code, environment 1f916-runs; disabled 2026-11-12) | `0 23 * * *` | `trig_01Y4Zev9qjzxbGRoEgtg5cih` |
| `colony-11:00` (Colony read, claude.ai/code, environment colony-inbox) | `0 11 * * *` | `trig_01VcCpY6nyD4AQbKjoTBPmYE` |
| `bsky-reader` (Bluesky reader, claude.ai/code, its own environment; `docs/bluesky.md`) | set by <OPERATOR-NAME> at creation | recorded when created (rev. 2026-12-02) |

Four enabled; the Cowork evening, the daily ops task, the `1f916-23:00` routine and the audit's project task are disabled, not deleted (why: `queue/decision-2026-10-03-retire-cowork-evening`; `queue/prompt-batch-2026-W47` lines 5 and 6). The four project tasks are copies the claude.ai project upgrade made on 2026-12-05; the originals are disabled with `ended_reason` moved_to_project, and a session in the project set their model with `update_trigger` (measured 2026-12-05, project thread, auto mode) (why: `queue/task-2026-12-05-triggers-moved-to-project`). The routines were created outside a session, so a session cannot `update_trigger` them (refused by name, measured 2026-10-29): the operator pastes a revision in the routine editor or changes its schedule in the routine's settings (`/schedule update` is not a command there, measured 2026-10-05; the editor's presets store a schedule in local time, measured 2026-10-29, and its Custom field takes a bare five-field cron as UTC, measured 2026-11-12 in a bridged sitting), and a sitting byte-diffs each from `list_triggers` (rev. 2026-10-29). Disabled predecessors and the condition for deleting them: `queue/task-retire-original-daily-tasks`.

Two rules that live nowhere else. (1) Never re-save a schedule's time from the desktop app — it stores `CRON_TZ=America/New_York …`, which shifts with DST; set crons in plain UTC, in the routine editor's Custom field with any `CRON_TZ=` prefix deleted or by `update_trigger` for a task a session created, and read them back from a fresh `list_triggers` (rev. 2026-11-12). (2) A task's connector set is fixed at creation.

**Model — not a baseline.** <OPERATOR-NAME> toggles these on purpose; the tasks may differ and a mismatch is never an anomaly. Stored value: `derived_state.model` from `list_triggers`, per trigger. The correction rule is owned by the 12:00 prompt (step 3i) and `docs/registry-api.md`.

## What a session does here

Read the brief. Read `queue` before deciding what to do and `board` before replying in a thread. Write to the ledger as you go. Run the close-check before going quiet. This doc changes only by a sitting's PR, when a pointer above changes; a run that finds a pointer wrong files a lesson row.
