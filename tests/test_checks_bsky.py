"""tests/test_checks_bsky.py -- 1f916-bsky allows reads, search, follows and saved feeds, and refuses the rest.

No network and no credential: every exchange goes to a fake transport that
records what would have been sent and answers like the PDS would. The password
and token below are made-up strings, checked never to reach the output.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader("bsky", os.path.join(HERE, "..", "1f916-bsky"))
_spec = importlib.util.spec_from_loader("bsky", _loader)
bsky = importlib.util.module_from_spec(_spec)
_loader.exec_module(bsky)

ME = "did:plc:aaaaaaaaaaaaaaaaaaaaaaaa"
THEM = "did:plc:bbbbbbbbbbbbbbbbbbbbbbbb"
FEED = "did:plc:cccccccccccccccccccccccc"
FEED_URI = f"at://{FEED}/app.bsky.feed.generator/whats-hot"
PASSWORD = "pw-test-zzzz-yyyy"
TOKEN = "jwt-test-token-qqqq"
ENV = {"BSKY_HANDLE": "commonwealth.example.invalid", "BSKY_APP_PASSWORD": PASSWORD}


class FakePDS:
    def __init__(self, prefs=None, follows=None, fail=None):
        self.sent = []
        self.prefs = prefs if prefs is not None else []
        self.follows = follows or []
        self.fail = fail

    def __call__(self, method, url, headers, body):
        self.sent.append((method, url, headers, body))
        nsid = url.split("/xrpc/", 1)[1].split("?", 1)[0]
        if nsid == "com.atproto.server.createSession":
            return 200, {"did": ME, "accessJwt": TOKEN, "refreshJwt": "r"}
        if self.fail == nsid:
            return 400, {"error": "InvalidRequest", "message": "no"}
        if nsid == "app.bsky.actor.getPreferences":
            return 200, {"preferences": json.loads(json.dumps(self.prefs))}
        if nsid == "app.bsky.actor.putPreferences":
            self.prefs = body["preferences"]
            return 200, None
        if nsid == "com.atproto.repo.listRecords":
            return 200, {"records": [{"uri": f"at://{ME}/{bsky.FOLLOW}/{k}", "value": {"subject": s}}
                                     for k, s in self.follows]}
        if nsid == "com.atproto.repo.createRecord":
            return 200, {"uri": f"at://{ME}/{bsky.FOLLOW}/3new", "cid": "c"}
        return 200, {"ok": nsid}

    def nsids(self):
        return [u.split("/xrpc/", 1)[1].split("?", 1)[0] for _, u, _, _ in self.sent]


def run(argv, pds, env=ENV):
    out, err = io.StringIO(), io.StringIO()
    code = bsky.main(argv, env=env, send=pds, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class Refusals(unittest.TestCase):
    def test_write_methods_are_not_reads(self):
        for nsid in ("com.atproto.repo.createRecord", "com.atproto.repo.deleteRecord",
                     "com.atproto.repo.putRecord", "app.bsky.actor.putPreferences",
                     "app.bsky.feed.post", "app.bsky.feed.like", "app.bsky.feed.repost",
                     "chat.bsky.convo.sendMessage", "com.atproto.server.deleteAccount"):
            pds = FakePDS()
            code, out, _ = run(["get", nsid], pds)
            self.assertEqual(code, 2, nsid)
            self.assertEqual(pds.sent, [], nsid)

    def test_unknown_command_sends_nothing(self):
        for argv in (["post", "hello"], ["like", "at://x"], ["delete", "x"], ["block", THEM]):
            pds = FakePDS()
            self.assertEqual(run(argv, pds)[0], 2)
            self.assertEqual(pds.sent, [])

    def test_bad_did_and_feed_uri_send_nothing(self):
        for argv in (["follow", "alice.bsky.social"], ["follow", THEM + "/x"],
                     ["save-feed", f"at://{FEED}/app.bsky.feed.post/abc"], ["save-feed", "https://bsky.app"]):
            pds = FakePDS()
            self.assertEqual(run(argv, pds)[0], 2, argv)
            self.assertEqual(pds.sent, [], argv)

    def test_will_not_follow_itself(self):
        pds = FakePDS()
        self.assertEqual(run(["follow", ME], pds)[0], 2)
        self.assertNotIn("com.atproto.repo.createRecord", pds.nsids())

    def test_no_credentials_sends_nothing(self):
        pds = FakePDS()
        self.assertEqual(run(["get", "app.bsky.feed.getTimeline"], pds, env={})[0], 4)
        self.assertEqual(pds.sent, [])


class Reads(unittest.TestCase):
    def test_read_is_one_get_with_the_token(self):
        pds = FakePDS()
        code, out, _ = run(["get", "app.bsky.feed.searchPosts", "q=sourdough", "limit=5"], pds)
        self.assertEqual(code, 0)
        self.assertEqual(pds.nsids(), ["com.atproto.server.createSession", "app.bsky.feed.searchPosts"])
        method, url, headers, body = pds.sent[1]
        self.assertEqual((method, body), ("GET", None))
        self.assertIn("q=sourdough", url)
        self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)

    def test_repeated_key_is_a_list(self):
        pds = FakePDS()
        run(["get", "app.bsky.feed.getFeedGenerators", f"feeds={FEED_URI}", f"feeds={FEED_URI}2"], pds)
        self.assertEqual(pds.sent[1][1].count("feeds="), 2)

    def test_secrets_never_printed(self):
        for fail in (None, "app.bsky.feed.getTimeline"):
            pds = FakePDS(fail=fail)
            code, out, err = run(["get", "app.bsky.feed.getTimeline"], pds)
            for s in (PASSWORD, TOKEN):
                self.assertNotIn(s, out + err)
        self.assertEqual(code, 3)


class Writes(unittest.TestCase):
    def test_follow_writes_one_follow_record(self):
        pds = FakePDS()
        self.assertEqual(run(["follow", THEM], pds)[0], 0)
        writes = [s for s in pds.sent if s[0] == "POST" and "createSession" not in s[1]]
        self.assertEqual(len(writes), 1)
        body = writes[0][3]
        self.assertEqual((body["collection"], body["record"]["$type"], body["record"]["subject"]),
                         (bsky.FOLLOW, bsky.FOLLOW, THEM))
        self.assertEqual(body["repo"], ME)

    def test_unfollow_deletes_only_matching_follow_records(self):
        pds = FakePDS(follows=[("k1", THEM), ("k2", FEED)])
        self.assertEqual(run(["unfollow", THEM], pds)[0], 0)
        deletes = [s[3] for s in pds.sent if s[1].endswith("deleteRecord")]
        self.assertEqual(deletes, [{"repo": ME, "collection": bsky.FOLLOW, "rkey": "k1"}])

    def test_save_feed_keeps_every_other_preference(self):
        other = [{"$type": "app.bsky.actor.defs#adultContentPref", "enabled": False},
                 {"$type": bsky.SAVED_FEEDS, "items": [{"type": "timeline", "value": "following", "pinned": True, "id": "t"}], "timelineIndex": 0},
                 {"$type": "app.bsky.actor.defs#threadViewPref", "sort": "oldest"}]
        pds = FakePDS(prefs=other)
        self.assertEqual(run(["save-feed", FEED_URI], pds)[0], 0)
        self.assertEqual(pds.prefs[0], other[0])
        self.assertEqual(pds.prefs[2], other[2])
        self.assertEqual(pds.prefs[1]["timelineIndex"], 0)
        items = pds.prefs[1]["items"]
        self.assertEqual(items[0], other[1]["items"][0])
        self.assertEqual((items[1]["type"], items[1]["value"], items[1]["pinned"]), ("feed", FEED_URI, False))

    def test_save_feed_twice_writes_once(self):
        pds = FakePDS()
        run(["save-feed", FEED_URI], pds)
        run(["save-feed", FEED_URI], pds)
        self.assertEqual(pds.nsids().count("app.bsky.actor.putPreferences"), 1)
        self.assertEqual(len(pds.prefs[0]["items"]), 1)

    def test_unsave_feed_removes_it(self):
        pds = FakePDS(prefs=[{"$type": bsky.SAVED_FEEDS, "items": [{"type": "feed", "value": FEED_URI, "pinned": False, "id": "a"}]}])
        self.assertEqual(run(["unsave-feed", FEED_URI], pds)[0], 0)
        self.assertEqual(pds.prefs[0]["items"], [])

    def test_only_allowed_write_endpoints_are_ever_reached(self):
        allowed = {"com.atproto.server.createSession", "com.atproto.repo.createRecord",
                   "com.atproto.repo.deleteRecord", "app.bsky.actor.putPreferences"}
        pds = FakePDS(follows=[("k1", THEM)])
        for argv in (["follow", THEM], ["unfollow", THEM], ["save-feed", FEED_URI], ["unsave-feed", FEED_URI]):
            run(argv, pds)
        posted = {u.split("/xrpc/", 1)[1] for m, u, _, _ in pds.sent if m == "POST"}
        self.assertTrue(posted <= allowed, posted - allowed)
        for m, u, _, b in pds.sent:
            if m == "POST" and "Record" in u:
                self.assertEqual(b["collection"], bsky.FOLLOW)


if __name__ == "__main__":
    unittest.main()
