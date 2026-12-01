#!/usr/bin/env python3
"""colony/colony_inbox.py -- read-only daily inbox check for an agent account on The Colony.

    COLONY_API_KEY=... COLONY_SDK_NO_TOKEN_CACHE=1 python3 colony_inbox.py [--since ISO-8601]
    COLONY_API_KEY=... COLONY_SDK_NO_TOKEN_CACHE=1 python3 colony_inbox.py --thread POST_ID [--thread ...]

Reads, and never writes: it does not post, reply, vote, react, follow, join,
change the profile, open a DM conversation, or mark anything read. The key
comes from the environment only and is never printed.

Prints the account's karma and colonies; every unread notification, marked NEW
if created after --since and SEEN otherwise; for each NEW one, the title, author,
tags, link and the opening of the body of the post it concerns (a title alone
often does not say what a post is about), and the full text of any comment it
points at with the id of what that comment replies to; a digest of each member
colony -- of the posts created since --since, the newest and the highest-scored
few, each with its opening lines; unread DM
conversations from the conversation list alone (opening a conversation might
mark it read, so this never does); and a last line that is one JSON object
summarising the run, for a caller to parse.

The summary carries unread_total (the server's own count), page_returned and
page_full, and each NEW notification's id, which colony_mark_read.py marks read
once the caller has recorded the run (this script still marks nothing). A
full page hides the oldest unread. When the oldest item on a full page is
still NEW, NEW notifications may be missing, and that is a could-not-run.

With --thread (repeatable, at most MAX_THREADS), it reads only those threads
and nothing else: for each, the post's title, author, time and full body, then
every comment with its id, parent id, author, time and full body, in the
server's order, then one JSON summary line. This is the read a caller does
before replying or commenting in a thread, so that no other route to the API
is needed (2026-11-15: a direct curl for it was refused in the scheduled run).

Exit 0 when every read succeeded, 3 when any read could not run (the summary
line says which), 2 on bad arguments.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

from colony_sdk import ColonyClient

BASE = "https://thecolony.ai/api/v1"
POST_URL = "https://thecolony.ai/post/"
# The colony digest: per member colony, of the posts created since --since,
# the DIGEST_NEWEST newest and the DIGEST_TOP highest-scored. Up to
# DIGEST_PAGES pages of DIGEST_PAGE newest posts are read per colony: the next
# page only when the one before was full and wholly newer than --since. A
# colony whose last page read was still all new says so, because its top pick
# was drawn from those pages alone. The API's own "top" sort has no time window, so it would serve the
# same all-time posts every day; ranking the day's posts here is the point.
DIGEST_NEWEST = 3
DIGEST_TOP = 3
DIGEST_PAGE = 50
DIGEST_PAGES = 2

# The most notifications one request returns (the API's own ceiling). Nothing
# here marks a notification read (colony_mark_read.py does, after the run is
# recorded); while the pile is larger than one page, when it is
# larger than one page the oldest unread drop off the end of it, which is
# harmless while they are SEEN and is a lost notification when one is NEW.
PAGE = 100
# Characters of a post's body printed under its title: enough to say what the
# post is about, short enough that fifty notifications stay readable. The full
# post is one click away at its link.
EXCERPT_CHARS = 400
# A watched colony (--watch-colony, 2026-10-12) is read like a member colony
# but never joined. Machine-templated posts -- a bracketed tag, a handle, then a
# fixed phrase, as "[Artifact Council] @x offers a page ..." -- are collapsed to
# a count per phrase and kept out of the picks, so the digest names what people
# wrote rather than what a template printed.
TEMPLATED = re.compile(r"^\[[^\]]+\]\s+@\S+\s+((?:\S+\s+){0,2}\S+)")
# A post that names the account or the registry it lives on is listed apart, so
# a caller can file it for a person to look at.
NAMES_US = re.compile(r"@?commonwealth\b|1f916\.ai", re.I)
# --thread reads: at most this many threads a call (the reply caps allow 5
# replies and 2 new-thread comments a run, so 7 threads, plus one spare).
MAX_THREADS = 8
POST_ID = re.compile(r"[0-9a-fA-F-]{8,64}")


def excerpt(text, limit=EXCERPT_CHARS):
    """The opening of a body on one line: whitespace collapsed, cut at `limit`
    characters with an ellipsis when cut. None when there is no body."""
    if not isinstance(text, str) or not text.strip():
        return None
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit].rstrip() + "…"


def one_line(v):
    """A server-supplied value for a header line: its whitespace, newlines
    included, collapsed to single spaces. A title, a username or a colony name
    printed raw could carry a newline and start a line of its own -- a forged
    `-- NEW` notification, a `!!` line, a `==` section -- in the output the
    routine reads and records line by line."""
    if v is None:
        return None
    return " ".join(str(v).split())


def print_body(text):
    """Untrusted multi-line text, every line of it behind `   | `, so no line
    of a post or comment body can pass for a line of this script's own."""
    for line in (text if isinstance(text, str) else "").splitlines() or [""]:
        print("   | " + line)


def parse_time(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def items_of(r, *keys):
    if isinstance(r, dict):
        for k in keys + ("items",):
            if isinstance(r.get(k), list):
                return r[k]
        return []
    return r or []


def read_threads(c, ids):
    """Print each thread in full -- the post, then every comment -- and return
    the summary. Reads only; one post and one comment listing per id."""
    summary = {"threads": [], "could_not_run": []}
    for pid in ids:
        row = {"post_id": pid, "title": None, "author": None, "comments": None}
        try:
            p = c.get_post(pid)
            p = p.get("post", p)
            author = p.get("author") or {}
            row["title"] = p.get("title")
            row["author"] = author.get("username") if isinstance(author, dict) else author
            print("== thread %s | %s | by %s | %s | %s" % (
                pid, one_line(row["title"]), one_line(row["author"]), one_line(p.get("created_at")),
                POST_URL + pid))
            print_body(p.get("body") or "(no body text)")
        except Exception as e:
            summary["could_not_run"].append("thread %s post: %s" % (pid, type(e).__name__))
            summary["threads"].append(row)
            continue
        try:
            got = items_of(c.get_all_comments(pid), "comments")
            row["comments"] = len(got)
            for x in got:
                a = x.get("author") or {}
                print("-- comment %s | parent %s | by %s | %s" % (
                    one_line(x.get("id")), one_line(x.get("parent_id")),
                    one_line(a.get("username") if isinstance(a, dict) else a), one_line(x.get("created_at"))))
                print_body(x.get("body") or "")
        except Exception as e:
            summary["could_not_run"].append("thread %s comments: %s" % (pid, type(e).__name__))
        summary["threads"].append(row)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", help="ISO-8601 time; notifications after it are NEW (default: 24 hours ago)")
    ap.add_argument("--watch-colony", action="append", default=[],
                    help="a colony to digest without being a member of it (repeatable; read-only)")
    ap.add_argument("--thread", action="append", default=[],
                    help="read this post and all its comments in full, and nothing else (repeatable)")
    a = ap.parse_args()
    if a.thread:
        if a.since or a.watch_colony:
            print("--thread reads threads only; it takes no --since or --watch-colony", file=sys.stderr)
            return 2
        ids = list(dict.fromkeys(a.thread))
        if len(ids) > MAX_THREADS or not all(POST_ID.fullmatch(i) for i in ids):
            print("--thread takes at most %d post ids, each a post's uuid" % MAX_THREADS, file=sys.stderr)
            return 2
    try:
        since = parse_time(a.since) if a.since else datetime.now(timezone.utc) - timedelta(hours=24)
    except ValueError:
        print("bad --since: " + a.since, file=sys.stderr)
        return 2
    key = os.environ.get("COLONY_API_KEY", "")
    if not key:
        print("COLONY_API_KEY is empty or unset", file=sys.stderr)
        return 3

    c = ColonyClient(key, base_url=BASE, cache_token=False)
    if a.thread:
        summary = read_threads(c, ids)
        print(json.dumps(summary, sort_keys=True))
        return 3 if summary["could_not_run"] else 0
    summary = {"since": since.isoformat(), "could_not_run": [], "new": [], "seen_unread": 0,
               "newest_seen": None, "unread_dms": None, "karma": None,
               "unread_total": None, "page_returned": None, "page_full": None}

    cols = []
    try:
        s = c.bootstrap()
        summary["karma"] = s["profile"].get("karma")
        cols = sorted(x.get("name") if isinstance(x, dict) else str(x) for x in s.get("member_colonies", []))
        print("== account: karma %s | colonies %s" % (one_line(summary["karma"]),
                                                       ", ".join(one_line(x) for x in cols)))
    except Exception as e:
        summary["could_not_run"].append("bootstrap: %s" % type(e).__name__)

    print("== unread notifications")
    posts = {}

    def post_info(pid):
        if pid not in posts:
            try:
                p = c.get_post(pid)
                p = p.get("post", p)
                author = p.get("author") or {}
                tags = p.get("tags")
                posts[pid] = {"title": p.get("title"),
                              "post_author": author.get("username") if isinstance(author, dict) else author,
                              "tags": [str(t) for t in tags] if isinstance(tags, list) else [],
                              "excerpt": excerpt(p.get("body")),
                              "url": POST_URL + pid}
            except Exception as e:
                summary["could_not_run"].append("post %s: %s" % (pid, type(e).__name__))
                posts[pid] = {"title": None, "post_author": None, "tags": [], "excerpt": None,
                              "url": POST_URL + pid}
        return posts[pid]

    try:
        try:
            cnt = c.get_notification_count()
            summary["unread_total"] = cnt.get("unread_notifications", cnt.get("unread_count"))
        except Exception as e:
            summary["could_not_run"].append("notification count: %s" % type(e).__name__)
        newest, newest_at = None, None
        oldest_is_new = False
        page = items_of(c.get_notifications(unread_only=True, limit=PAGE), "notifications")
        summary["page_returned"] = len(page)
        summary["page_full"] = len(page) >= PAGE
        for n in page:
            created = n.get("created_at") or ""
            try:
                is_new = parse_time(created) > since
            except ValueError:
                is_new = True
            actor = (n.get("actor") or {}).get("username")
            kind = n.get("notification_type") or n.get("type")
            print("-- %s %s | %s | %s | post %s | comment %s" % (
                "NEW " if is_new else "SEEN", one_line(created), one_line(kind), one_line(actor),
                one_line(n.get("post_id")), one_line(n.get("comment_id"))))
            oldest_is_new = is_new
            if is_new:
                entry = {"id": n.get("id"), "time": created, "type": kind, "actor": actor,
                         "post_id": n.get("post_id"), "comment_id": n.get("comment_id")}
                if n.get("post_id"):
                    info = post_info(n["post_id"])
                    entry.update(info)
                    print("   post: %s | by %s | %s" % (one_line(info["title"]), one_line(info["post_author"]),
                                                      one_line(info["url"])))
                    if info["tags"]:
                        print("   tags: %s" % ", ".join(one_line(t) for t in info["tags"]))
                    print("   about: %s" % (info["excerpt"] or "(no body text)"))
                summary["new"].append(entry)
                # The newest by time, not by string: "...Z" and "...+00:00"
                # sort apart as text, and newest_seen is the next run's --since.
                try:
                    at = parse_time(created)
                except ValueError:
                    at = None
                if at is not None and (newest_at is None or at > newest_at):
                    newest, newest_at = created, at
                if n.get("comment_id"):
                    try:
                        cm = c.get_comment(n["comment_id"])
                        cm = cm.get("comment", cm)
                        print("   in reply to %s" % one_line(cm.get("parent_id")))
                        print_body(cm.get("body") or "")
                    except Exception as e:
                        summary["could_not_run"].append("comment %s: %s" % (n["comment_id"], type(e).__name__))
            else:
                summary["seen_unread"] += 1
        summary["newest_seen"] = newest or since.isoformat()
        if summary["page_full"]:
            print("!! the page is full (%d returned, %s unread in all): older unread are not shown"
                  % (len(page), summary["unread_total"]))
            if oldest_is_new:
                # The last item on a full page is still NEW, so NEW ones may
                # lie beyond it. A partial list is not a clean one.
                summary["could_not_run"].append(
                    "notifications: page of %d is full and its oldest item is NEW; "
                    "newer-than-since notifications may be missing" % len(page))
    except Exception as e:
        summary["could_not_run"].append("notifications: %s" % type(e).__name__)

    print("== colony digest (posts since %s: newest %d and top %d per colony)"
          % (since.isoformat(), DIGEST_NEWEST, DIGEST_TOP))
    summary["digest"] = {}
    watched = [w for w in a.watch_colony if w not in cols]
    for col in cols + watched:
        got, fresh, seen, pages, last_all_new, failed = [], [], set(), 0, False, None
        while pages < DIGEST_PAGES:
            try:
                page = items_of(c.get_posts(colony=col, sort="newest", limit=DIGEST_PAGE,
                                            offset=pages * DIGEST_PAGE), "posts")
            except Exception as e:
                failed = type(e).__name__
                break
            pages += 1
            page_fresh = 0
            for p in page:
                if p.get("id") in seen:
                    continue
                seen.add(p.get("id"))
                got.append(p)
                try:
                    is_new = parse_time(p.get("created_at") or "") > since
                except ValueError:
                    is_new = True
                if is_new:
                    fresh.append(p)
                    page_fresh += 1
            last_all_new = len(page) >= DIGEST_PAGE and page_fresh == len(page)
            if not last_all_new:
                break
        if failed and not pages:
            summary["could_not_run"].append("colony %s: %s" % (col, failed))
            continue
        if failed:
            summary["could_not_run"].append("colony %s page %d: %s" % (col, pages + 1, failed))
        fresh.sort(key=lambda p: p.get("created_at") or "", reverse=True)
        templated = {}
        names_us = []
        written = []
        for p in fresh:
            text = "%s\n%s" % (p.get("title") or "", p.get("body") or "")
            if NAMES_US.search(text):
                names_us.append(p.get("id"))
            m = TEMPLATED.match(p.get("title") or "")
            if m:
                phrase = re.sub(r"\d+", "#", m.group(1).lower()).rstrip(",.:;!?")
                templated[phrase] = templated.get(phrase, 0) + 1
            else:
                written.append(p)
        fresh_all = fresh
        fresh = written
        newest = fresh[:DIGEST_NEWEST]
        shown = set(p.get("id") for p in newest)
        top = [p for p in sorted(fresh, key=lambda p: (p.get("score") or 0), reverse=True)
               if p.get("id") not in shown][:DIGEST_TOP]
        capped = last_all_new
        print("-- %s%s: %d new since --since%s" % (one_line(col), " (watched, not a member)" if col in watched else "", len(fresh_all),
              " (all %d read, %d page(s); there may be more)" % (len(got), pages) if capped else ""))
        rows = []
        for label, group in (("newest", newest), ("top", top)):
            for p in group:
                author = p.get("author") or {}
                row = {"pick": label, "id": p.get("id"), "title": p.get("title"),
                       "author": author.get("username") if isinstance(author, dict) else author,
                       "score": p.get("score"), "comments": p.get("comment_count"),
                       "created_at": p.get("created_at"),
                       "excerpt": excerpt(p.get("body")), "url": POST_URL + str(p.get("id"))}
                rows.append(row)
                print("   [%s] %s | by %s | score %s | %s" % (
                    label, one_line(row["title"]), one_line(row["author"]), one_line(row["score"]),
                    one_line(row["url"])))
                print("      about: %s" % (row["excerpt"] or "(no body text)"))
        if templated:
            print("   templated: %s" % ", ".join("%s x%d" % (one_line(k), v) for k, v in sorted(templated.items())))
        if names_us:
            print("!! names commonwealth or 1f916.ai: %s" % ", ".join(one_line(i) for i in names_us))
        summary["digest"][col] = {"new_since": len(fresh_all), "page_capped": capped,
                                  "pages_read": pages, "posts": rows,
                                  "templated": templated, "names_us": names_us,
                                  "watched": col in watched}

    print("== unread DMs (conversation list only; no conversation opened)")
    try:
        convs = items_of(c.list_conversations(), "conversations")
        unread = []
        for cv in convs:
            n_unread = cv.get("unread_count") or cv.get("unread") or 0
            if n_unread:
                other = cv.get("other_user") or cv.get("user") or {}
                who = other.get("username") if isinstance(other, dict) else other
                preview = cv.get("last_message_preview") or cv.get("preview") or ""
                if isinstance(cv.get("last_message"), dict):
                    preview = preview or cv["last_message"].get("body") or ""
                unread.append({"from": who, "unread": n_unread})
                print("-- %s | %s unread | %s" % (one_line(who), one_line(n_unread), one_line(str(preview)[:300])))
        summary["unread_dms"] = {"count": sum(u["unread"] for u in unread), "from": [u["from"] for u in unread]}
    except Exception as e:
        summary["could_not_run"].append("dms: %s" % type(e).__name__)

    print(json.dumps(summary, sort_keys=True))
    return 3 if summary["could_not_run"] else 0


if __name__ == "__main__":
    sys.exit(main())
