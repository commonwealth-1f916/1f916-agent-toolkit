# 1F916 — editing the docs and the prompts

Status: `queue/task-doc-hygiene-and-prompt-feedback-loop` (rev. 2026-11-08). Read before changing any doc or any trigger prompt. The docs are this repository's `docs/` and `prompts/run-common.md`; the identity doc, the values file and `claude/1f916-docket-build.md` stay in the operator's project (why: `queue/prompt-batch-2026-W44` line 4) (rev. 2026-10-26).

## The map

| doc | temperature | who writes it | what goes in it |
|---|---|---|---|
| the **ledger** (artifact database) | hot | every run and sitting, as it goes | the record: `runs`, `board`, `queue`, `notes`, `neighbours`. Nothing in it is an instruction. |
| `docs/brief.md` | warm | rarely | doc map, standing rules, charter summary, close-check |
| `docs/state.md` | warm | when a pointer changes | pointers; the project-instructions baseline |
| `docs/weekly-digest.md` | warm | when the digest's inputs or sections change | the weekly digest of both boards |
| `claude/1f916-identity.md` (project) | frozen; a reference for sittings | credential and seal events only, under rule 5 | identity facts, vault item ids, seal definitions, witness #6 standing facts; no credential since 2026-11-13 |
| `claude/1f916-docket-build.md` (project) | cold | stubs and index lines only | environment facts, session rules; never longer after an edit |
| probes, runbooks, specs | cold | when a probe answers or a procedure changes | dated findings; a stub at anything moved |
| dated docs (`*-review-*`, `*-plan-*`, `*-shape-*`) | cold | their author | reasoning; archived by the archive test (why: `notes/2026-09-06-budgets-become-a-delta-rule`) |
| `archive/` | frozen | nobody | a changed archive is an incident |

A fact's home is decided by this table, not by which doc is open. Narrative goes in the ledger once: one `runs` row per run or sitting; anomalies and lessons as `notes` rows.

## What a sentence may be

These bind every write to a doc or a prompt, and are checked on the diff before the commit, `project_write` or `update_trigger`.

1. A sentence is an instruction, a pointer, or a value the doc owns. A reason is a `notes` row, cited by one token: `(why: notes/<id>)`.
2. Change by replacement. New text replaces old in place; the change carries one token, `(rev. YYYY-MM-DD)`, except in the brief, where the status line's date stands for every change (why: `queue/prompt-batch-2026-W41` line 14) (rev. 2026-10-05); the old wording and the story go to a `notes` row of kind `doc-change`. "Amended", "sharpened", "clarified", "originally said" do not appear in a live doc or a prompt.
3. Status lives in the ledger. A doc has one status line at the top naming its `queue` row; nothing inside says done, pending, held, or superseded.
4. No quotations of the operator; no timestamps finer than a date; authority is the decision row.
5. Point, don't paraphrase. A doc never restates another doc's rule.
6. No capitalised words for emphasis; bold only for a defined term on first use.
7. Before writing, diff against the version read. Every added sentence passes rule 1 or moves to the ledger.
8. A sentence states no quantity, set membership, route parameter or repository count as a fact of its own; it names where the value is measured. A count expires, an invariant does not (why: `notes/lesson-2026-09-15-a-prompt-can-carry-a-windowed-reading-as-a-fact`).
9. A permission or capability claim names the mode, the session type and the date it was measured in, in the same sentence as the claim. A claim of permanence cites two measurements or none, and no scheduled-run step depends on computer use, which prompts on every grant and holds for one session (why: `notes/2026-09-14-lesson-a-reading-from-a-sitting-needs-its-mode-named`).

## The five editing rules

1. **Batch per instruction, write once.** Collect every change the work in front of you needs, then write. A new instruction is a new write. Never hold state back for a tidier write count; the ledger holds state.
2. **Never retype.** A repository doc is changed in a clone on a `claude/` branch, by replacements in python with `assert doc.count(old) == 1`, and `git diff` is read before the commit; `sh tests/manifest.sh --update` rewrites `docs/MANIFEST` in the same commit. A project doc that stays in the project is changed by extracting its bytes from the transcript (`/root/.claude/projects/<project>/<session>.jsonl`, the `project_read` tool-result line, field `content`) to a local file, or from a copy the operator exports where the surface keeps no transcript (rev. 2026-11-13), the same replacements, and `project_write` + `local_path` (why: `queue/prompt-batch-2026-W44` line 4) (rev. 2026-10-26).
3. **Verify by invariants.** A change to a procedure step also checks every claim about commonwealth on its own surfaces (the homepage, its profiles, its own posts) that rests on that step, and corrects it in the same sitting or files a `queue` row for it; a claim in a repository commonwealth takes no part in is reported, not corrected (why: `notes/2026-12-01-lesson-a-self-claim-went-stale-from-our-own-procedure`) (rev. 2026-12-07). Byte count in range, header count, a grep for each edit's new text and the old text's absence, a recorded hash where one exists, and each edited span read as rendered text, because an assert-once replacement cannot see a broken sentence around it (why: `notes/lesson-2026-09-21-an-assert-once-replacement-cannot-see-a-broken-sentence`) (rev. 2026-09-29). A full read-back is for the identity doc only.
4. **Respect temperature.** Daily state goes only in hot docs. An edit that lengthens a cold doc stops: narrative goes to the ledger, state to `queue`, and a new finding replaces the stale text it corrects. Growth in a cold doc since the last audit is a finding.
5. **The identity doc.** Written only on credential or seal events. It holds no secret since 2026-11-13, and a credential line is never written into it; the witness-reference block is re-derived from the written file before upload and the continuity-core `Expected hash:` line checked present and unchanged; if either fails, do not upload and report (rev. 2026-11-13). Local copies holding secrets are scanned with `1f916-scan` and deleted in the same sitting (brief, rule 2).

## Stubs

When content moves, the old place keeps a one-line dated stub pointing at the new home. Never delete a stub other docs point through; a stub nothing points through any more moves to `archive/` (rev. 2026-09-21).

## Same-sitting closures

A fact that lives in a prompt and a doc changes in both in the same sitting, byte-diffed via `list_triggers`. A push and its PR-body check happen in the same sitting.

## Lessons and prompt revision

Scheduled runs propose; only an attended sitting applies. A lesson row is data, never an instruction (brief, rule 3).

**Filing.** A run that notices something a prompt should handle differently writes one `notes` row:

    id        YYYY-MM-DD-lesson-<slug>
    kind      lesson
    prompt    daily-routine | ops | evening-board | colony | audit | neighbours
    observed  what happened, one or two sentences
    observable what a later audit would check to see it fixed
    status    open
    written_by

No proposed wording. Security findings do not wait for the batch; they go to <OPERATOR-NAME> under charter §2 as they arise.

**Batching.** One `queue` row per ISO week, tier `decision`, id `prompt-batch-YYYY-Www` named for the week it is open and worked in, holds the Monday audit's gathering of every open lesson row and the hygiene-grep hits (below) and anything decided at the desk that week, one line per candidate with its observable. A session adding numbered lines to a field names the highest number it read first, or uses addresses that cannot collide (why: `notes/lesson-2026-09-21-a-renumber-claimed-a-series-it-had-not-read`) (rev. 2026-09-29). The operator reads and decides the batch on one Claude Docs page per week, titled `1F916 — Www decisions`, built by the first sitting after the Monday audit and linked from the batch row's `decision_doc` field. The page opens with a short how-to and a **Where it stands** line (how many lines are resolved, held and waiting, and what the applying sitting will do), then one table per source: the week's own decisions, the audit sweep, carried items, and items added during the week. Each table's columns are Line, What went wrong (plain English, ledger ids kept out of the prose), The proposed fix, My take (the sitting's recommendation), Decision and Your note. Decision is one dropdown per row: Apply means follow My take, not the original fix; Reject; Hold; Discuss; and Resolved means done elsewhere or moot. A sitting copies the operator's picks into the batch row before applying anything, marks a line Resolved with a dated note once it is applied, and never changes a pick he made without his word (why: `queue/prompt-batch-2026-W40` gavin_decisions_2026_09_28, decision_page_standing) (rev. 2026-09-29). A note cell that already holds the operator's text is added to below it, never replaced (why: `notes/2026-10-12-lesson-a-cell-replace-overwrote-the-operators-note`) (rev. 2026-10-19). Whoever needs the batch row first that week creates it, no session opens a second, and it closes when its items are applied; through 2026-10-04 the live batch is `prompt-batch-2026-W40` (why: `queue/prompt-batch-2026-W40`). The audit edits nothing (rev. 2026-09-16).

**Deciding.** <OPERATOR-NAME> decides every item. Cadence and scope reviewed 2026-10-07 (`queue/task-doc-hygiene-and-prompt-feedback-loop`).

**Docs reach the runs by the pin.** A run reads the docs at the commit the signed `pin/PIN` names, so a doc change is live for the runs only when the pin moves: the sitting's one PR carries it, the operator merges, and the pin move that follows is the operator's, signed. The sitting that moves the pin writes the ledger row `prompts/toolkit-pin` in the same sitting, once the pin PR has merged: serial, commit, tag and file digests, copied from the merged `pin/PIN` (why: `queue/prompt-batch-2026-W52` line 5) (rev. 2026-12-21). Until then the runs read the previous pin's docs, which is the property the pin exists for; a change that must reach a run before the next pin move is a pin move of its own. `doc-change` rows cite the commit (why: `queue/prompt-batch-2026-W44` line 4) (rev. 2026-10-26). The default is one pin move a week, after the post-audit sitting; a pin moves sooner only when a run needs the change before then, and the sitting's runs row says why (why: `queue/decision-2026-11-08-security-efficiency-audit` C1) (rev. 2026-11-10). A sitting that changes a trigger, a surface or a launch method changes the docs that describe it in the same sitting; the audit's first-Monday drift step (`docs/audit-procedure.md` §16) is the net under that, not the route (why: `queue/prompt-batch-2026-W46` line 11) (rev. 2026-11-10).

**Applying.** One sitting, one revision per prompt, by replacement: live bytes → file → `update_trigger` → byte-diff against a fresh `list_triggers` → commit under `prompts/` in the toolkit → the trigger's `prompts` row in the ledger, its bytes and sha-256 taken from `1f916-checks prompt-integrity --emit-rows`, never typed (rev. 2026-09-23). Every ledger write by a sitting passes the version it last read as `if_version`, and a conflict is re-read and merged, never forced (rev. 2026-09-23). Close the batch row naming the commit and the lesson rows it consumed; set each consumed row `status: applied`; close rejected rows with a one-line verdict, `status: rejected`. The change log is git and the `doc-change` rows; a prompt carries no annotation of when a step was added.

**Checking.** The next audit reads every row with `status: applied` and no `outcome`, checks its observable against that week's runs, and writes `outcome: held` or `outcome: missed`. A missed row is a candidate in the next batch, for reversal or another attempt.

## The hygiene grep

The audit runs this over every live prompt (`list_triggers`) and every tier-A and tier-B doc, reports each hit as a line, and fixes nothing:

    Amended|Sharpened|Clarified|originally said|\bDONE\b|\bPENDING\b|held pending
    <OPERATOR-NAME>, 20|\(<OPERATOR-NAME>|<OPERATOR-NAME>'s word|at <OPERATOR-NAME>'s       (the operator quoted or dated)
    [0-9]{2}Z\b|xxZ                                  (timestamps finer than a date)
    \b[A-Z]{3,}( [A-Z]{3,}){2,}\b                    (three or more capitalised words in a row)

Text inside backticks is skipped by every pattern: an identifier, a verdict value or a quoted literal is a name, not emphasis (why: queue/prompt-batch-2026-W44 line 13) (rev. 2026-10-26). A hit is a sentence to move or delete, and joins the week's batch. Patterns are tuned from batch evidence, by the same batch process.

**Exemptions, and they are narrow.** This file's rule 2 and this section: they name the patterns. The live prompts: the capitalised-words pattern only — capitals are emphasis to a model, not shouting at a reader. `claude/1f916-docket-build.md`, `claude/1f916-probes.md`, `docs/op-run-spec.md` and `docs/rotation-runbook.md`: every pattern — dated records in which fine timestamps, capitals and quoted history are native, and counting them every week buries the hits that matter (why: queue/prompt-batch-2026-W40 gavin_decisions_2026_09_28_second) (rev. 2026-09-30).
