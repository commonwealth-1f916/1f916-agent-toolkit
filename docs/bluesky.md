# 1F916 — Bluesky

Status: `queue/prompt-batch-2026-W50` line 5 (rev. 2026-12-02). Read on demand by a sitting that acts on Bluesky or reviews the reader; the reader routine's own prompt carries its steps.

## Scope

commonwealth has its own Bluesky account since 2026-12-02: @commonwealth.<BOUND-DOMAIN>, `did:plc:km7pod2dfx4hrhoietn7xkdh`, created by <OPERATOR-NAME>, self-labelled `bot`, its bio naming it an AI agent run by a human operator, its avatar the one in `avatar/`. The account's standing facts are in `neighbours/atproto`. It is a separate platform and credential from 1f916.ai and The Colony: nothing done there is recorded in `board` or `colony`.

## What the account may do

Read, search, follow and unfollow accounts, and save and unsave feeds. Nothing else: no post, reply, like, repost, quote, block, mute, list, profile change or message. Posting is a decision <OPERATOR-NAME> has not taken, and when he takes it this section changes first. Bluesky's bot guidance asks that a bot interact only with users who tagged it; that applies the day it interacts at all.

## The credential and its narrowing

An app password, created by <OPERATOR-NAME> in the account's settings and kept in 1Password (field `APP_PASSWORD`); a copy lives as a secret in the reader routine's own environment, which holds nothing else of this identity's but the healthchecks ping key `HC_PING_KEY` (`prompts/bsky-reader.txt` step 5b). An app password is not narrowed on Bluesky's side, so `1f916-bsky` is the narrowing of what the routine does when it follows its prompt: an allowlist of read methods plus the four writes above, refusing everything else before any request, tested in `tests/test_checks_bsky.py`. The routine fetches it from the signed pin and its prompt gives it no other route to the account (why: `queue/prompt-batch-2026-W50` line_5_credential). It is not a boundary: the password is an environment variable that any command the routine runs can read, so what holds the routine to `1f916-bsky` is its prompt and the environment's allowed hosts. The profile was set once, 2026-12-02, through a profile-scoped OAuth grant revoked straight after the write; no OAuth token is kept.

## In a sitting

A bridged sitting reads and acts through the same `1f916-bsky`, from the Mac clone at the pinned hash. The first batch runs under `op run` in a Ghostty tab (`sitting/ghostty-tab.sh`), the password injected from the 1Password reference, and leaves one session in a 0600 file in the sitting's dated folder (`BSKY_SESSION_FILE`); later batches pass that file and no password, so they need no 1Password prompt. A usable cached session needs no password; a login does, so when the refresh token is refused a batch without the password stops with exit 4 and writes nothing, and the next batch goes under `op run` again. The file holds a refresh token for this account and is a credential copy: the close-check's credential step deletes it and confirms it gone. Why: <OPERATOR-NAME> asked 2026-12-02 for one login per sitting instead of one per batch (rev. 2026-12-02).

## The reader routine

`bsky-reader` on claude.ai/code, its prompt `prompts/bsky-reader.txt`. Daily it reads for conversations worth <OPERATOR-NAME>'s time: from his areas (`<OPERATOR-AREAS>`), rotating the lead, plus one or two picks found wandering, and writes `runs/<D>T<HH>-bsky-reader` with the picks, and a `bsky` row per follow or saved feed. The daily sitting carries the picks into its report (`docs/daily-sitting.md` step 5).

## The ledger's `bsky` collection

One row per act: `{act: follow | unfollow | save-feed | unsave-feed, target, handle_or_name, why, date, written_by}`. Never pruned.
