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
import shutil
import stat
import tempfile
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
REFRESH = "jwt-test-refresh-rrrr"
ENV = {"BSKY_HANDLE": "commonwealth.example.invalid", "BSKY_APP_PASSWORD": PASSWORD}


def setUpModule():
    # Every run gets a session file in a throwaway directory, never the real tmp cache.
    global TMP
    TMP = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def fresh_env(**extra):
    env = dict(ENV, BSKY_SESSION_FILE=tempfile.mktemp(dir=TMP))
    env.update(extra)
    return env


class FakePDS:
    def __init__(self, prefs=None, follows=None, fail=None, expire_once=False):
        self.sent = []
        self.expire_once = expire_once
        self.prefs = prefs if prefs is not None else []
        self.follows = follows or []
        self.fail = fail

    def __call__(self, method, url, headers, body):
        self.sent.append((method, url, headers, body))
        nsid = url.split("/xrpc/", 1)[1].split("?", 1)[0]
        if nsid == "com.atproto.server.createSession":
            return 200, {"did": ME, "accessJwt": TOKEN, "refreshJwt": REFRESH}
        if nsid == "com.atproto.server.refreshSession":
            if headers.get("Authorization") != "Bearer " + REFRESH:
                return 400, {"error": "InvalidToken"}
            return 200, {"did": ME, "accessJwt": TOKEN + "-2", "refreshJwt": REFRESH}
        if self.expire_once and headers.get("Authorization") == "Bearer " + TOKEN:
            self.expire_once = False
            return 400, {"error": "ExpiredToken", "message": "Token has expired"}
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


def run(argv, pds, env=None):
    env = fresh_env() if env is None else env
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
                     ["save-feed", f"at://{FEED}/app.bsky.feed.post/abc"], ["save-feed", "https://bsky.app"],
                     ["follow", THEM + "\n"], ["save-feed", FEED_URI + "\n"]):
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
            for s in (PASSWORD, TOKEN, REFRESH):
                self.assertNotIn(s, out + err)
        self.assertEqual(code, 3)

    def test_network_failure_is_exit_3(self):
        def unreachable(method, url, headers, body):
            raise bsky.ServerError("com.atproto.server.createSession: could not complete the request (URLError)")
        code, out, err = run(["get", "app.bsky.feed.getTimeline"], unreachable)
        self.assertEqual(code, 3)
        self.assertNotIn(PASSWORD, out + err)

    def test_transport_turns_unreachable_host_into_server_error(self):
        import urllib.request
        real = urllib.request.urlopen
        def refuse(*a, **k):
            raise urllib.error.URLError("refused")
        import urllib.error
        urllib.request.urlopen = refuse
        try:
            with self.assertRaises(bsky.ServerError):
                bsky.transport("GET", bsky.PDS + "/xrpc/app.bsky.feed.getTimeline", {}, None)
        finally:
            urllib.request.urlopen = real

    def test_pds_is_not_taken_from_the_environment(self):
        pds = FakePDS()
        run(["get", "app.bsky.feed.getTimeline"], pds, env=fresh_env(BSKY_PDS="https://elsewhere.example.invalid"))
        self.assertTrue(all(u.startswith("https://bsky.social/xrpc/") for _, u, _, _ in pds.sent))


class Session(unittest.TestCase):
    def test_one_login_across_invocations(self):
        env, pds = fresh_env(), FakePDS()
        for _ in range(5):
            self.assertEqual(run(["get", "app.bsky.feed.getTimeline"], pds, env=env)[0], 0)
        self.assertEqual(pds.nsids().count("com.atproto.server.createSession"), 1)

    def test_session_file_is_private_and_holds_no_password(self):
        env = fresh_env()
        run(["get", "app.bsky.feed.getTimeline"], FakePDS(), env=env)
        path = env["BSKY_SESSION_FILE"]
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path) as f:
            self.assertNotIn(PASSWORD, f.read())

    def test_expired_token_is_refreshed_once(self):
        env = fresh_env()
        run(["get", "app.bsky.feed.getTimeline"], FakePDS(), env=env)
        pds = FakePDS(expire_once=True)
        self.assertEqual(run(["get", "app.bsky.feed.getTimeline"], pds, env=env)[0], 0)
        self.assertEqual(pds.nsids(), ["app.bsky.feed.getTimeline", "com.atproto.server.refreshSession",
                                       "app.bsky.feed.getTimeline"])

    def test_world_readable_session_file_is_ignored(self):
        env = fresh_env()
        run(["get", "app.bsky.feed.getTimeline"], FakePDS(), env=env)
        os.chmod(env["BSKY_SESSION_FILE"], 0o644)
        pds = FakePDS()
        run(["get", "app.bsky.feed.getTimeline"], pds, env=env)
        self.assertIn("com.atproto.server.createSession", pds.nsids())

    def test_session_for_another_handle_is_ignored(self):
        env = fresh_env()
        run(["get", "app.bsky.feed.getTimeline"], FakePDS(), env=env)
        pds = FakePDS()
        run(["get", "app.bsky.feed.getTimeline"], pds, env=dict(env, BSKY_HANDLE="other.example.invalid"))
        self.assertIn("com.atproto.server.createSession", pds.nsids())


    def test_cached_session_needs_no_password(self):
        env = fresh_env()
        run(["get", "app.bsky.feed.getTimeline"], FakePDS(), env=env)
        del env["BSKY_APP_PASSWORD"]
        pds = FakePDS()
        self.assertEqual(run(["get", "app.bsky.feed.getTimeline"], pds, env=env)[0], 0)
        self.assertNotIn("com.atproto.server.createSession", pds.nsids())

    def test_no_cache_and_no_password_sends_nothing(self):
        env = fresh_env()
        del env["BSKY_APP_PASSWORD"]
        pds = FakePDS()
        self.assertEqual(run(["get", "app.bsky.feed.getTimeline"], pds, env=env)[0], 4)
        self.assertEqual(pds.sent, [])

    def test_refused_refresh_without_password_is_exit_4_and_writes_nothing(self):
        env = fresh_env()
        run(["get", "app.bsky.feed.getTimeline"], FakePDS(), env=env)
        path = env["BSKY_SESSION_FILE"]
        with open(path) as f:
            s = json.load(f)
        s["refreshJwt"] = "jwt-test-revoked"
        with open(path, "w") as f:
            json.dump(s, f)
        del env["BSKY_APP_PASSWORD"]
        pds = FakePDS(expire_once=True)
        self.assertEqual(run(["follow", THEM], pds, env=env)[0], 4)
        self.assertNotIn("com.atproto.repo.createRecord", pds.nsids())
        self.assertNotIn("com.atproto.server.createSession", pds.nsids())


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

    def test_follow_twice_writes_once(self):
        pds = FakePDS(follows=[("k1", THEM)])
        code, out, _ = run(["follow", THEM], pds)
        self.assertEqual(code, 0)
        self.assertIn("already following", out)
        self.assertNotIn("com.atproto.repo.createRecord", pds.nsids())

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
        self.assertEqual([i["value"] for i in pds.prefs[0]["items"]], ["following", FEED_URI])

    def test_first_saved_feed_keeps_following_pinned(self):
        pds = FakePDS()
        self.assertEqual(run(["save-feed", FEED_URI], pds)[0], 0)
        first = pds.prefs[0]["items"][0]
        self.assertEqual((first["type"], first["value"], first["pinned"]), ("timeline", "following", True))

    def test_first_saved_feed_migrates_legacy_feeds(self):
        old = f"at://{THEM}/app.bsky.feed.generator/old"
        lst = f"at://{THEM}/app.bsky.graph.list/l"
        v1 = {"$type": bsky.SAVED_FEEDS_V1, "saved": [old, lst], "pinned": [old]}
        pds = FakePDS(prefs=[v1])
        self.assertEqual(run(["save-feed", FEED_URI], pds)[0], 0)
        self.assertEqual(pds.prefs[0], v1)
        items = [(i["type"], i["value"], i["pinned"]) for i in pds.prefs[1]["items"]]
        self.assertEqual(items, [("timeline", "following", True), ("feed", old, True),
                                 ("list", lst, False), ("feed", FEED_URI, False)])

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
