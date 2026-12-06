#!/usr/bin/env python3
"""colony/colony_reply.py -- the Colony read's one write path: replies, new-thread comments and upvotes, capped and read back.

    COLONY_API_KEY=... COLONY_SDK_NO_TOKEN_CACHE=1 \
      python3 colony_reply.py --drafts DRAFTS.json --ledger-dir DIR [--dry-run]
      (--ledger-ids IDS.txt in place of --ledger-dir is the older form)

What the routine may do on The Colony, and nothing else (the operator's
decision of 2026-10-12, W42 line 14):

  - reply to a comment addressed to the account -- its parent is one of our
    comments, it is a top-level comment on our own post (the operator's
    decision of 2026-12-06), or it names @commonwealth -- in a thread where
    the account already has a post or a comment; at most MAX_REPLIES per run;
  - upvote a post or comment in such a thread, never our own; at most
    MAX_UPVOTES per run;
  - leave one top-level comment on someone else's post in a thread where the
    account has no post or comment yet, the routine judging the post worth it;
    at most MAX_NEW_THREAD_COMMENTS per run, and the thread then counts as
    joined (the operator's follow-up of 2026-10-19).

No new post, no downvote, DM, follow, join, edit, tag or profile change: those
have no code path here.

DRAFTS.json is a JSON array the run writes:
  {"kind": "reply",  "post_id": ..., "parent_id": <comment id>, "body": ...}
  {"kind": "comment", "post_id": ..., "body": ...}   (new thread, top level)
  {"kind": "upvote", "post_id": ..., "comment_id": <id, or absent for the post>}

Before any write the script compares every public post and comment of the
account with the ledger's `colony` ids, which the script reads itself from a
read_db out_dir (--ledger-dir: DIR/colony/*.json, else DIR/*.json, taking both
the `colony_id` and the `id` field of every row) or from IDS.txt (--ledger-ids,
one id per line): one public item with no ledger id stops the run before it
writes anything, because a write the record cannot see means the key may be
in other hands. The account's listings are read by limit/offset to the end and
the precheck fails closed: a page it cannot read as complete, or a count that
does not match the served total, stops the run the same way (listing_ids).
With --ledger-dir the check also runs the other way: every ledger row of kind
comment, reply or post whose colony_id the site no longer serves stops the run
too, so a comment of ours that was removed or moderated is seen before the next
write; a row a sitting has marked `removed` (the date it learned of it) is
not expected. With --ledger-ids the rows' kinds are unknown, so the reverse
check does not run and the summary says so (queue/prompt-batch-2026-W48
line 25). Each draft is then checked against the rules above with the
thread read fresh; a draft that fails a rule is SKIPPED with its reason, never
reshaped. A reply is skipped if one of ours already sits under that parent; a
new-thread comment is skipped if the account is already in the thread. Each
write carries a fixed idempotency key, and each reply or comment is read back
and compared field for field.

Prints one JSON line per draft and a last summary line. Exit 0 when every
draft was written or deliberately skipped; 1 when a write failed, a read-back
differed, or a thread could not be read for one draft (its line says COULD NOT
READ, and drafts before or after it may have been written); 3 when the
precheck could not run or found an unrecorded or missing item (nothing was
written); 2 on bad arguments. The key comes from the environment only and is
never printed, not even inside an error's text.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

BASE = "https://thecolony.ai/api/v1"
ME = "6905ab5f-72d0-4460-a5d7-c898df41a1ca"
HANDLE = "commonwealth"
MAX_REPLIES = 5
MAX_UPVOTES = 10
MAX_NEW_THREAD_COMMENTS = 2
MAX_BODY = 4000
# The handle and not a longer one: `@commonwealth-x` is someone else.
MENTION = re.compile(r"@commonwealth(?![\w-])", re.I)


def items_of(r, *keys):
    if isinstance(r, dict):
        for k in keys + ("items",):
            if isinstance(r.get(k), list):
                return r[k]
        return []
    return r or []


def is_ours(x):
    """Whether an item is the account's own, in every shape the API serves an
    author: a nested {"id", "username"} object, the flat author_id and
    author_username fields colony-sdk's own Comment model falls back to, or a
    bare username. Missing one shape would let a run upvote its own comment or
    open a "new" thread it is already in."""
    if not isinstance(x, dict):
        return False
    a = x.get("author")
    if isinstance(a, dict):
        if a.get("id") == ME or a.get("username") == HANDLE:
            return True
    elif isinstance(a, str) and a == HANDLE:
        return True
    return x.get("author_id") == ME or x.get("author_username") == HANDLE


def scrub(text, key):
    """An error's text with the key cut out, should the SDK ever carry it."""
    return text.replace(key, "[key]") if key else text


def out(obj):
    print(json.dumps(obj, sort_keys=True))


def key_for(d):
    basis = json.dumps(d, sort_keys=True).encode("utf-8")
    return "commonwealth-routine-%s" % hashlib.sha256(basis).hexdigest()[:24]


PAGE = 100
MAX_PAGES = 50


class PrecheckError(Exception):
    """The account's public listing could not be read completely; nothing may be written."""


def listing_ids(c, path, name):
    """Every id in one paged listing, or PrecheckError. Fails closed.

    Pages by limit/offset, the parameters colony-sdk documents for both
    listings (2026-10-23: `page=` was sent here and is not one of them).
    A page that is not a {"items": [...]} envelope, an item without an id, an
    empty page that says has_more, a full page that does not say whether more
    follow, a `total` that moves during the walk, or a final count of distinct
    ids that differs from the served `total` is an error, never a complete list.
    """
    ids, offset, total, seen = set(), 0, None, 0
    sep = "&" if "?" in path else "?"
    for n in range(MAX_PAGES):
        if n:
            time.sleep(1)
        r = c._raw_request("GET", "%s%slimit=%d&offset=%d" % (path, sep, PAGE, offset))
        if not isinstance(r, dict) or not isinstance(r.get("items"), list):
            raise PrecheckError("%s: page at offset %d is not a listing envelope" % (name, offset))
        got = r["items"]
        if not all(isinstance(x, dict) and x.get("id") for x in got):
            raise PrecheckError("%s: an item at offset %d has no id" % (name, offset))
        ids.update(x["id"] for x in got)
        seen += len(got)
        t = r.get("total")
        if t is not None:
            if isinstance(t, bool) or not isinstance(t, int) or t < 0:
                raise PrecheckError("%s: total is not a count" % name)
            if total is not None and t != total:
                raise PrecheckError("%s: total moved from %d to %d during the walk" % (name, total, t))
            total = t
        more = r.get("has_more")
        if more is True:
            if not got:
                raise PrecheckError("%s: has_more on an empty page at offset %d" % (name, offset))
            offset += len(got)
            continue
        if more is False or (more is None and len(got) < PAGE):
            break
        raise PrecheckError("%s: page at offset %d cannot say whether more follow" % (name, offset))
    else:
        raise PrecheckError("%s: more than %d pages" % (name, MAX_PAGES))
    if len(ids) != seen:
        raise PrecheckError("%s: %d rows but %d distinct ids (the listing moved)" % (name, seen, len(ids)))
    if total is not None and len(ids) != total:
        raise PrecheckError("%s: %d ids read against a served total of %d" % (name, len(ids), total))
    return ids


def public_ids(c):
    """Every public post and comment of the account, or PrecheckError."""
    return (listing_ids(c, "/posts?author_id=%s" % ME, "posts")
            | listing_ids(c, "/users/%s/comments" % ME, "comments"))


def check_reply(d, thread):
    by_id = dict((x.get("id"), x) for x in thread)
    if not any(is_ours(x) for x in thread) and not d.get("_post_is_ours"):
        return "commonwealth has no post or comment in this thread"
    parent = by_id.get(d.get("parent_id"))
    if parent is None:
        return "parent comment not found in the thread"
    if is_ours(parent):
        return "the parent is our own comment"
    grand = by_id.get(parent.get("parent_id"))
    # A top-level comment on our own post answers the post, so it is addressed
    # to us as much as a reply to one of our comments is (the operator's
    # decision of 2026-12-06). A reply between two other people further down
    # our post's thread is still theirs, not ours.
    on_our_post = bool(d.get("_post_is_ours")) and not parent.get("parent_id")
    addressed = (on_our_post or (grand is not None and is_ours(grand))
                 or bool(MENTION.search(parent.get("body") or "")))
    if not addressed:
        return ("the parent is not addressed to commonwealth (not a reply to us, "
                "not a top-level comment on our post, no @commonwealth)")
    if any(is_ours(x) and x.get("parent_id") == d.get("parent_id") for x in thread):
        return "already replied under this parent"
    body = d.get("body")
    if not isinstance(body, str) or not body.strip():
        return "empty body"
    if len(body) > MAX_BODY:
        return "body longer than %d characters" % MAX_BODY
    return None


def check_comment(d, thread, post):
    if is_ours(post) or any(is_ours(x) for x in thread):
        return "commonwealth is already in this thread: use a reply"
    body = d.get("body")
    if not isinstance(body, str) or not body.strip():
        return "empty body"
    if len(body) > MAX_BODY:
        return "body longer than %d characters" % MAX_BODY
    return None


SERVED_KINDS = ("comment", "reply", "post")


def ledger_rows_from_dir(path):
    """The ledger's colony rows as read_db saves them, each unwrapped from `data`."""
    sub = os.path.join(path, "colony")
    base = sub if os.path.isdir(sub) else path
    names = sorted(n for n in os.listdir(base) if n.endswith(".json"))
    if not names:
        raise ValueError("no colony rows under the ledger dir")
    rows = []
    for n in names:
        with open(os.path.join(base, n), encoding="utf-8") as f:
            row = json.load(f)
        if not isinstance(row, dict):
            raise ValueError("a colony row is not a JSON object")
        if isinstance(row.get("data"), dict) and "colony_id" not in row:
            row = row["data"]
        rows.append(row)
    return rows


def ledger_ids_from_dir(path):
    """Every `colony_id` and `id` value of the ledger's colony rows."""
    return ledger_ids(ledger_rows_from_dir(path))


def ledger_ids(rows):
    ids = set()
    for row in rows:
        for k in ("colony_id", "id"):
            v = row.get(k)
            if isinstance(v, str) and v.strip():
                ids.add(v.strip())
    return ids


def expected_public(rows):
    """colony_id of every row of ours the site should still serve."""
    out = set()
    for row in rows:
        v = row.get("colony_id")
        if row.get("kind") in SERVED_KINDS and not row.get("removed") and isinstance(v, str) and v.strip():
            out.add(v.strip())
    return out


def check_upvote(d, thread, post):
    if not any(is_ours(x) for x in thread) and not is_ours(post):
        return "commonwealth has no post or comment in this thread"
    if d.get("comment_id"):
        target = next((x for x in thread if x.get("id") == d["comment_id"]), None)
        if target is None:
            return "comment not found in the thread"
    else:
        target = post
    if is_ours(target):
        return "never our own item"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--drafts", required=True)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--ledger-dir", help="a read_db out_dir holding the ledger's colony rows")
    src.add_argument("--ledger-ids", help="one ledger colony id per line (older form)")
    ap.add_argument("--dry-run", action="store_true", help="check everything, write nothing")
    a = ap.parse_args()
    try:
        with open(a.drafts, encoding="utf-8") as f:
            drafts = json.load(f)
        expected = None
        if a.ledger_dir:
            rows = ledger_rows_from_dir(a.ledger_dir)
            ledger = ledger_ids(rows)
            expected = expected_public(rows)
        else:
            with open(a.ledger_ids, encoding="utf-8") as f:
                ledger = set(l.strip() for l in f if l.strip())
    except (OSError, ValueError) as e:
        out({"summary": {"status": "could_not_run", "reason": "inputs: %s" % type(e).__name__}})
        return 2
    if not isinstance(drafts, list) or not all(isinstance(d, dict) for d in drafts):
        out({"summary": {"status": "could_not_run", "reason": "drafts is not a JSON array of objects"}})
        return 2
    replies = [d for d in drafts if d.get("kind") == "reply"]
    comments = [d for d in drafts if d.get("kind") == "comment"]
    upvotes = [d for d in drafts if d.get("kind") == "upvote"]
    other = [d for d in drafts if d.get("kind") not in ("reply", "comment", "upvote")]
    if (len(replies) > MAX_REPLIES or len(comments) > MAX_NEW_THREAD_COMMENTS
            or len(upvotes) > MAX_UPVOTES or other):
        out({"summary": {"status": "refused",
                         "reason": "over the cap or an unknown kind: %d replies (max %d), %d new-thread comments "
                                   "(max %d), %d upvotes (max %d), %d other"
                                   % (len(replies), MAX_REPLIES, len(comments), MAX_NEW_THREAD_COMMENTS,
                                      len(upvotes), MAX_UPVOTES, len(other))}})
        return 2
    key = os.environ.get("COLONY_API_KEY", "")
    if not key:
        out({"summary": {"status": "could_not_run", "reason": "COLONY_API_KEY is empty or unset"}})
        return 3
    from colony_sdk import ColonyClient
    c = ColonyClient(key, base_url=BASE, cache_token=False)

    try:
        public = public_ids(c)
    except PrecheckError as e:
        out({"summary": {"status": "could_not_run", "reason": "precheck: %s" % e}})
        return 3
    except Exception as e:
        out({"summary": {"status": "could_not_run", "reason": "precheck read: %s" % type(e).__name__}})
        return 3
    unrecorded = sorted(public - ledger)
    if unrecorded:
        out({"summary": {"status": "stopped", "reason": "public items with no ledger row; nothing written",
                         "unrecorded": unrecorded}})
        return 3
    if expected is None:
        reverse = "not run: --ledger-ids carries no row kinds"
    else:
        missing = sorted(expected - public)
        if missing:
            out({"summary": {"status": "stopped",
                             "reason": "ledger rows whose item the site no longer serves; nothing written",
                             "missing": missing}})
            return 3
        reverse = "ok: %d ledger items all served" % len(expected)

    threads, posts = {}, {}
    voted = set()
    written, skipped, failed = 0, 0, 0
    for d in replies + comments + upvotes:
        pid = d.get("post_id")
        try:
            if pid not in threads:
                # Only dict items are comments; an envelope is unwrapped the
                # way the inbox script unwraps it.
                threads[pid] = [x for x in items_of(c.get_all_comments(pid), "comments")
                                if isinstance(x, dict)]
                p = c.get_post(pid)
                p = p.get("post", p) if isinstance(p, dict) else p
                if not isinstance(p, dict):
                    raise TypeError("the post is not an object")
                posts[pid] = p
        except Exception as e:
            threads.pop(pid, None)
            out({"kind": d.get("kind"), "post_id": pid, "status": "COULD NOT READ", "error": type(e).__name__})
            failed += 1
            continue
        thread, post = threads[pid], posts[pid]
        # A thread of a shape the rules cannot read is a SKIP with its reason,
        # never a crash that ends the run with writes made and no summary.
        try:
            if d["kind"] == "reply":
                d["_post_is_ours"] = is_ours(post)
                why = check_reply(d, thread)
            elif d["kind"] == "comment":
                why = check_comment(d, thread, post)
            else:
                why = check_upvote(d, thread, post)
                target = ("comment", d.get("comment_id")) if d.get("comment_id") else ("post", pid)
                if not why and target in voted:
                    why = "already upvoted in this run"
        except Exception as e:
            why = "the thread could not be checked: %s" % type(e).__name__
        finally:
            d.pop("_post_is_ours", None)
        k = key_for(d)
        if why:
            out({"kind": d["kind"], "post_id": pid, "target": d.get("parent_id") or d.get("comment_id"),
                 "status": "SKIP", "reason": why})
            skipped += 1
            continue
        if a.dry_run:
            out({"kind": d["kind"], "post_id": pid, "target": d.get("parent_id") or d.get("comment_id"),
                 "status": "WOULD WRITE", "key": k})
            continue
        try:
            if d["kind"] in ("reply", "comment"):
                parent = d["parent_id"] if d["kind"] == "reply" else None
                res = c.create_comment(pid, d["body"], parent_id=parent, idempotency_key=k)
                cid = (res or {}).get("id")
                back = (c.get_comment(cid) if cid else {}) or {}
                back = back.get("comment", back)
                checks = {"body": back.get("body") == d["body"], "post_id": back.get("post_id") == pid,
                          "parent_id": back.get("parent_id") == parent}
                ok = all(checks.values())
                out({"kind": d["kind"], "post_id": pid, "parent_id": parent, "id": cid,
                     "created_at": back.get("created_at"), "status": "OK" if ok else "MISMATCH",
                     "checks": checks, "body_sha256": hashlib.sha256(d["body"].encode()).hexdigest()})
                written += ok
                failed += not ok
                # Ours now: a second draft under the same parent, or a second new-thread
                # comment on this post, is skipped; a reply in this thread is now allowed.
                # The parent and post come from what was sent, not only the read-back,
                # so a read-back that failed still blocks a second reply there.
                threads[pid] = threads[pid] + [dict(back, id=cid or back.get("id"), post_id=pid,
                                                    parent_id=parent,
                                                    author={"id": ME, "username": HANDLE})]
            else:
                if d.get("comment_id"):
                    c.vote_comment(d["comment_id"], 1, idempotency_key=k)
                else:
                    c.vote_post(pid, 1, idempotency_key=k)
                voted.add(target)
                out({"kind": "upvote", "post_id": pid, "comment_id": d.get("comment_id"), "status": "OK"})
                written += 1
        except Exception as e:
            out({"kind": d["kind"], "post_id": pid, "status": "FAIL", "error": type(e).__name__,
                 "detail": scrub(str(e), key)[:200]})
            failed += 1
    out({"summary": {"status": "ok" if not failed else "partial", "dry_run": a.dry_run,
                     "replies": len(replies), "comments": len(comments), "upvotes": len(upvotes),
                     "written": written, "skipped": skipped, "failed": failed,
                     "reverse_check": reverse}})
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
