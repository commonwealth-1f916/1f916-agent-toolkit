"""tests/test_checks.py -- acceptance tests for 1f916-checks.

No network and no secret. Every fetch is served from tests/fixtures/checks/
through --offline-dir, and every git remote is a throwaway repository in a temp
directory reached by file:// URL. Run through tests/checks.sh.

The golden values are the ones the ledger stored on 2026-09-16 from the live
registry. They are not recomputed here from the fixture by the code under test;
they are literals, so a recipe that drifts cannot carry its expectation with it.
"""

import copy
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "1f916-checks")
FIX = os.path.join(HERE, "fixtures", "checks")

GOLDEN_ROUTE = "7c49a733a74df314841ecbd99695bf42bea3708b03d51f9e690d14f363ad7135"
GOLDEN_CAPABILITY = "cc092aba7302c18248048c13a66a85e54c8d2caa888a22a5d2fc5e4f973d85f1"

SURFACE_URL = "https://1f916.ai/api/surface"
FRONT_URL = "https://1f916.ai/api/front?limit=100"
NEW_URL = "https://1f916.ai/api/new"
RECORD_URL = "https://1f916.ai/api/record/commonwealth"
WITNESS_URL = "https://witness.example.invalid/countersignatures.jsonl"
HOME_LIVE = "https://commonwealth.moxienerve.food/"
HOME_REPO = ("https://raw.githubusercontent.com/commonwealth-1f916/"
             "commonwealth.moxienerve.food/main/index.html")


def seal_url(label):
    return "https://1f916.ai/api/seals?citizen=commonwealth&label=" + label


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture_bytes(name):
    with open(os.path.join(FIX, name), "rb") as fh:
        return fh.read()


def fixture_json(name):
    return json.loads(fixture_bytes(name).decode("utf-8"))


def load_module():
    loader = importlib.machinery.SourceFileLoader("checks_under_test", SCRIPT)
    spec = importlib.util.spec_from_loader("checks_under_test", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def git_env():
    env = dict(os.environ)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "fixture"
    env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "fixture@example.invalid"
    return env


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="checks-test-")
        self.offline = os.path.join(self.tmp, "offline")
        os.mkdir(self.offline)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def serve(self, url, data):
        if isinstance(data, (dict, list)):
            data = json.dumps(data).encode("utf-8")
        with open(os.path.join(self.offline, sha(url.encode("utf-8"))), "wb") as fh:
            fh.write(data)

    def write(self, name, data):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if isinstance(data, (dict, list)):
            data = json.dumps(data).encode("utf-8")
        if isinstance(data, str):
            data = data.encode("utf-8")
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def run_checks(self, *args, **kw):
        want = kw.get("want", 0)
        cmd = [sys.executable, SCRIPT] + list(args)
        if kw.get("offline", True):
            cmd += ["--offline-dir", self.offline]
        env = git_env()
        env.update(kw.get("env_extra", {}))
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=env, input=kw.get("stdin"))
        self.assertEqual(p.returncode, want, "exit %d, stderr: %s stdout: %s" % (
            p.returncode, p.stderr.decode()[:500], p.stdout.decode()[:500]))
        if want == 64:
            return None
        self.assertTrue(p.stdout.endswith(b"\n"))
        out = json.loads(p.stdout.decode("utf-8"))
        self.assertEqual(out["version"], 1)
        self.assertEqual(out["check"], args[0])
        self.assertEqual(out["status"],
                         kw.get("status", "ok" if want == 0 else "could_not_run"))
        return out


# ---------------------------------------------------------------------------
class Surface(Base):
    def setUp(self):
        Base.setUp(self)
        self.payload = fixture_json("surface.json")
        self.prior = self.write("prior.json", fixture_bytes("prior-route-surface.json"))

    def test_fixture_reproduces_the_stored_digests(self):
        self.serve(SURFACE_URL, fixture_bytes("surface.json"))
        out = self.run_checks("surface")
        self.assertEqual(out["count"], 120)
        self.assertEqual(out["route_sha256"], GOLDEN_ROUTE)
        self.assertEqual(out["capability_sha256"], GOLDEN_CAPABILITY)
        self.assertEqual(out["digest_map"], fixture_json("prior-route-surface.json")["routes_digest_map"])
        self.assertIsNone(out["route_list_changed"])
        self.assertEqual(out["baseline_missing"], ["prior"])
        self.assertEqual(out["inputs"]["urls"][0]["url"], SURFACE_URL)

    def test_unchanged_against_the_stored_row_bare_and_wrapped(self):
        self.serve(SURFACE_URL, fixture_bytes("surface.json"))
        wrapped = self.write("wrapped.json", {"id": "route-surface", "version": 7,
                                              "data": fixture_json("prior-route-surface.json")})
        for prior in (self.prior, wrapped):
            out = self.run_checks("surface", "--prior", prior)
            self.assertFalse(out["route_list_changed"])
            self.assertFalse(out["capability_changed"])
            self.assertEqual(out["added"], [])
            self.assertEqual(out["removed"], [])
            self.assertEqual(out["changed_routes"], [])
            self.assertEqual(out["localised_by"], "routes_objects")
            self.assertEqual(out["prior"], {"count": 120, "route_sha256": GOLDEN_ROUTE,
                                            "capability_sha256": GOLDEN_CAPABILITY})

    def test_one_field_edit_moves_capability_only_and_names_the_route(self):
        edited = copy.deepcopy(self.payload)
        target = edited["routes"][5]
        line = "%s %s" % (target["method"], target["path"])
        target["summary"] = target["summary"] + " (edited)"
        self.serve(SURFACE_URL, edited)
        out = self.run_checks("surface", "--prior", self.prior)
        self.assertEqual(out["route_sha256"], GOLDEN_ROUTE)
        self.assertNotEqual(out["capability_sha256"], GOLDEN_CAPABILITY)
        self.assertFalse(out["route_list_changed"])
        self.assertTrue(out["capability_changed"])
        self.assertEqual(out["changed_routes"], [line])
        self.assertEqual(out["changed_fields"], {line: ["summary"]})

        # the digest map localises the same move when objects were never stored
        row = fixture_json("prior-route-surface.json")
        del row["routes_objects"]
        out = self.run_checks("surface", "--prior", self.write("nomap.json", row))
        self.assertEqual(out["localised_by"], "routes_digest_map")
        self.assertEqual(out["changed_routes"], [line])
        self.assertIn("routes_objects", out["baseline_missing"])

        del row["routes_digest_map"]
        out = self.run_checks("surface", "--prior", self.write("neither.json", row))
        self.assertFalse(out["localisable"])
        self.assertIsNone(out["changed_routes"])

    def test_removed_route_and_routes_list_as_a_list(self):
        edited = copy.deepcopy(self.payload)
        gone = edited["routes"].pop(0)
        line = "%s %s" % (gone["method"], gone["path"])
        self.serve(SURFACE_URL, edited)
        row = fixture_json("prior-route-surface.json")
        row["routes_list"] = row["routes_list"] if isinstance(row["routes_list"], list) \
            else row["routes_list"].splitlines()
        for variant in (row, dict(row, routes_list="\n".join(row["routes_list"]) + "\n")):
            out = self.run_checks("surface", "--prior", self.write("p.json", variant))
            self.assertEqual(out["count"], 119)
            self.assertTrue(out["route_list_changed"])
            self.assertEqual(out["removed"], [line])
            self.assertEqual(out["added"], [])

    def test_emit_baseline_is_shaped_for_storage(self):
        self.serve(SURFACE_URL, fixture_bytes("surface.json"))
        b = self.run_checks("surface", "--emit-baseline")["baseline"]
        self.assertEqual(b["routes"], 120)
        self.assertEqual(b["sha256"], GOLDEN_ROUTE)
        self.assertEqual(b["capability_sha256"], GOLDEN_CAPABILITY)
        self.assertTrue(b["routes_list"].endswith("\n"))
        self.assertEqual(sha(b["routes_list"].encode("utf-8")), GOLDEN_ROUTE)
        self.assertEqual(len(b["routes_objects"]), 120)
        # stored back as a prior, the baseline compares clean
        out = self.run_checks("surface", "--prior", self.write("b.json", b))
        self.assertFalse(out["capability_changed"])
        self.assertEqual(out["changed_routes"], [])


class RedPath(unittest.TestCase):
    """The golden test must be able to go red. Break the canonical serialisation
    the ways someone plausibly would and require the golden values to reject it."""

    def golden(self, mod):
        routes = fixture_json("surface.json")["routes"]
        # raised explicitly, not `assert`: python -O would strip an assert and
        # turn this red-path check green for the wrong reason.
        if mod.route_sha256(routes) != GOLDEN_ROUTE:
            raise AssertionError("route digest drifted")
        if mod.capability_sha256(routes) != GOLDEN_CAPABILITY:
            raise AssertionError("capability digest drifted")

    def test_unbroken_module_passes(self):
        self.golden(load_module())

    def test_ensure_ascii_false_is_caught(self):
        mod = load_module()
        mod.canonical_json = lambda obj: json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                                    ensure_ascii=False)
        with self.assertRaises(AssertionError):
            self.golden(mod)

    def test_default_separators_are_caught(self):
        mod = load_module()
        mod.canonical_json = lambda obj: json.dumps(obj, sort_keys=True)
        with self.assertRaises(AssertionError):
            self.golden(mod)

    def test_missing_trailing_newline_is_caught(self):
        mod = load_module()
        mod.route_list_text = lambda lines: "\n".join(sorted(lines))
        with self.assertRaises(AssertionError):
            self.golden(mod)


# ---------------------------------------------------------------------------
class Witness(Base):
    def setUp(self):
        Base.setUp(self)
        self.body = fixture_bytes("witness-head.jsonl")
        self.lines = self.body.splitlines(True)
        self.newest = json.loads(self.lines[-1])["at"]

    def independent_prefix(self, n):
        # a different construction from the script's find() loop, on purpose
        return sha(b"".join(self.lines[:n]))

    def test_prefix_matches_an_independent_hash(self):
        self.assertEqual(len(self.lines), 300)
        self.serve(WITNESS_URL, self.body)
        prior = self.write("pair.json", {"n": 250, "prefix_hash": self.independent_prefix(250)})
        out = self.run_checks("witness", "--url", WITNESS_URL, "--prior", prior,
                              "--now", "2026-09-17T00:00:00Z")
        self.assertEqual(out["lines"], 300)
        self.assertEqual(out["prior_n"], 250)
        self.assertEqual(out["prefix_sha256_now"], self.independent_prefix(250))
        self.assertTrue(out["prefix_match"])
        self.assertFalse(out["truncated"])
        self.assertEqual(out["appended"], 50)
        self.assertEqual(out["full_sha256"], sha(self.body))
        self.assertEqual(out["new_pair"], {"n": 300, "prefix_hash": sha(self.body)})
        self.assertEqual(out["refused_lines"], 0)
        self.assertEqual(out["refused_new"], 0)
        self.assertEqual(out["refused_new_scope"], "since_prior_n")

    def test_newest_tree_size_per_log_from_countersigned_lines(self):
        # W49 line 5: the daily's witness_push compares the registry's push
        # with our newest published tree_size per log, from this one fetch.
        objs = [json.loads(l) for l in self.lines]
        want = {}
        for o in objs:
            want[o["log"]] = o["tree_size"]
        refused = dict(objs[-1], status="refused-consistency-failure", tree_size=999999999)
        body = self.body + (json.dumps(refused) + "\n").encode("utf-8")
        self.serve(WITNESS_URL, body)
        out = self.run_checks("witness", "--url", WITNESS_URL, "--now", "2026-09-17T00:00:00Z")
        self.assertEqual(out["newest_tree_size_by_log"], want)
        self.assertEqual(sorted(want), ["identity_events", "ledger"])
        self.assertNotIn(999999999, out["newest_tree_size_by_log"].values())

    def test_modified_early_line_flips_prefix_match(self):
        tampered = list(self.lines)
        tampered[2] = tampered[2].replace(b'"countersigned"', b'"countersigneD"')
        self.assertNotEqual(tampered[2], self.lines[2])
        self.serve(WITNESS_URL, b"".join(tampered))
        prior = self.write("pair.json", {"id": "x", "version": 3,
                                         "data": {"n": 250, "prefix_hash": self.independent_prefix(250)}})
        out = self.run_checks("witness", "--url", WITNESS_URL, "--prior", prior)
        self.assertFalse(out["prefix_match"])

    def test_fewer_lines_than_prior_is_a_result_not_a_failure(self):
        self.serve(WITNESS_URL, self.body)
        prior = self.write("pair.json", fixture_bytes("prior-witness-pair.json"))
        out = self.run_checks("witness", "--url", WITNESS_URL, "--prior", prior)
        self.assertEqual(out["prior_n"], 1216)
        self.assertTrue(out["truncated"])
        self.assertFalse(out["prefix_match"])
        self.assertIsNone(out["prefix_sha256_now"])
        self.assertEqual(out["appended"], 300 - 1216)

    def test_freshness_boundaries(self):
        self.serve(WITNESS_URL, self.body)
        mod = load_module()
        at = mod.parse_iso(self.newest)
        import datetime
        cases = [(120 * 60, "FRESH"), (120 * 60 + 1, "LATE"), (180 * 60, "LATE"),
                 (180 * 60 + 1, "STALE"), (0, "FRESH")]
        for seconds, want in cases:
            now = (at + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            out = self.run_checks("witness", "--url", WITNESS_URL, "--now", now)
            self.assertEqual(out["freshness"], want, "at +%ds" % seconds)
        self.assertEqual(out["age_minutes"], 0.0)

    def test_refused_lines_counted_old_and_new(self):
        extra = []
        for i in range(4):
            o = json.loads(self.lines[-1])
            o["status"] = "refused-inconsistent" if i != 1 else "countersigned"
            extra.append((json.dumps(o) + "\n").encode())
        body = b"".join(self.lines[:10]) + extra[0] + b"".join(self.lines[10:]) + b"".join(extra[1:])
        self.serve(WITNESS_URL, body)
        prior = self.write("pair.json", {"n": 301, "prefix_hash": sha(b"".join(body.splitlines(True)[:301]))})
        out = self.run_checks("witness", "--url", WITNESS_URL, "--prior", prior)
        self.assertEqual(out["refused_lines"], 3)
        self.assertEqual(out["refused_new"], 2)
        self.assertEqual(len(out["refused_examples"]), 2)
        self.assertEqual(out["refused_examples"][0]["status"], "refused-inconsistent")
        self.assertTrue(out["prefix_match"])

    def test_refused_new_split_by_kind(self):
        # The status split of witness.mjs at 5d6e612a3: unavailable and
        # withheld are reported apart from a failure, with the gap's age.
        extra = []
        for st in ("refused-consistency-unavailable", "refused-consistency-withheld",
                   "refused-consistency-failure", "refused-regression"):
            o = json.loads(self.lines[-1])
            o["status"] = st
            if "unavailable" in st or "withheld" in st:
                o["unavailable_since"] = "2026-11-12T01:07:00Z"
                o["attempts"] = 25 if "withheld" in st else 3
            extra.append((json.dumps(o) + "\n").encode())
        body = b"".join(self.lines) + b"".join(extra)
        self.serve(WITNESS_URL, body)
        n = len(self.lines)
        prior = self.write("pair.json", {"n": n, "prefix_hash": sha(b"".join(self.lines))})
        out = self.run_checks("witness", "--url", WITNESS_URL, "--prior", prior)
        self.assertEqual(out["refused_new"], 4)
        self.assertEqual(out["refused_new_by_kind"],
                         {"unavailable": 1, "withheld": 1, "failure": 1, "other": 1})
        self.assertEqual(out["refused_new_latest_gap"]["status"], "refused-consistency-withheld")
        self.assertEqual(out["refused_new_latest_gap"]["attempts"], 25)
        clean = self.write("pair2.json", {"n": len(body.splitlines()), "prefix_hash": sha(body)})
        out = self.run_checks("witness", "--url", WITNESS_URL, "--prior", clean)
        self.assertEqual(out["refused_new_by_kind"], {"unavailable": 0, "withheld": 0, "failure": 0, "other": 0})
        self.assertIsNone(out["refused_new_latest_gap"])

    def test_refused_new_without_a_usable_n_counts_the_whole_file(self):
        # A prior row without an integer n used to leave refused_new null while
        # refused_lines counted the file, and the daily reads refused_new 0 as
        # the pass. Now the count is over the whole file and the scope says so.
        o = json.loads(self.lines[5])
        o["status"] = "refused-inconsistent"
        body = b"".join(self.lines[:5]) + (json.dumps(o) + "\n").encode() + b"".join(self.lines[6:])
        self.serve(WITNESS_URL, body)
        for prior_data, missing in (({"prefix_hash": "0" * 64}, ["n"]),
                                    ({"n": "250", "prefix_hash": "0" * 64}, ["n"]),
                                    (None, ["prior"])):
            args = ["witness", "--url", WITNESS_URL]
            if prior_data is not None:
                args += ["--prior", self.write("pair.json", prior_data)]
            out = self.run_checks(*args)
            self.assertEqual(out["baseline_missing"], missing)
            self.assertEqual(out["refused_new"], 1)
            self.assertEqual(out["refused_new_scope"], "whole_file")
            self.assertEqual(out["refused_examples"][0]["status"], "refused-inconsistent")
            self.assertIsNone(out["appended"])
            self.assertIsNone(out["prefix_match"])

    def test_no_trailing_newline_pairs_complete_lines_only(self):
        body = self.body[:-1]
        self.serve(WITNESS_URL, body)
        out = self.run_checks("witness", "--url", WITNESS_URL)
        self.assertFalse(out["ends_with_newline"])
        self.assertEqual(out["new_pair"], {"n": 299, "prefix_hash": self.independent_prefix(299)})


# ---------------------------------------------------------------------------
class Fetching(Base):
    def test_missing_offline_file_is_could_not_run_with_valid_json(self):
        out = self.run_checks("surface", want=3)
        self.assertIn("fetch failed", out["reason"])
        self.assertEqual(out["inputs"]["urls"][0]["url"], SURFACE_URL)
        self.assertNotIn("count", out)

    def test_unreadable_prior_is_could_not_run(self):
        self.serve(SURFACE_URL, fixture_bytes("surface.json"))
        out = self.run_checks("surface", "--prior", os.path.join(self.tmp, "absent.json"), want=3)
        self.assertIn("prior unreadable", out["reason"])
        self.assertNotIn("route_sha256", out)

    def test_unparseable_payload_is_could_not_run(self):
        self.serve(SURFACE_URL, b"<html>not json</html>")
        out = self.run_checks("surface", want=3)
        self.assertIn("unparseable", out["reason"])

    def test_usage_errors_exit_64(self):
        self.run_checks("witness", want=64)            # --url is required
        p = subprocess.run([sys.executable, SCRIPT], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 64)
        self.assertEqual(p.stdout, b"")

    def test_hashes_expectations_and_cache_bust(self):
        self.serve("https://a.example.invalid/x", b"alpha\n")
        self.serve("https://b.example.invalid/y?v=1", b"beta\n")
        out = self.run_checks("hashes", "--url", "a=https://a.example.invalid/x",
                              "--url", "b=https://b.example.invalid/y?v=1",
                              "--expect", "a=" + sha(b"alpha\n"), "--expect", "b=" + "0" * 64,
                              "--cache-bust", "b")
        self.assertTrue(out["files"]["a"]["match"])
        self.assertFalse(out["files"]["b"]["match"])
        self.assertFalse(out["all_match"])
        self.assertEqual(out["files"]["b"]["url"], "https://b.example.invalid/y?v=1")
        fetched = [u["url"] for u in out["inputs"]["urls"]]
        self.assertTrue(fetched[1].startswith("https://b.example.invalid/y?v=1&cb="))
        out = self.run_checks("hashes", "--url", "a=https://a.example.invalid/x")
        self.assertIsNone(out["all_match"])
        self.assertIsNone(out["files"]["a"]["expected"])
        self.run_checks("hashes", "--url", "a=https://a.example.invalid/x", "--expect", "z=00", want=64)


# ---------------------------------------------------------------------------
class Seals(Base):
    def test_seal_latest_and_preimage(self):
        self.serve(seal_url("witness-reference"), fixture_bytes("seals-witness-reference.json"))
        pre = self.write("pre.txt", "not the preimage\n")
        out = self.run_checks("seal", "--label", "witness-reference", "--preimage", pre)
        live = fixture_json("seals-witness-reference.json")["latest"]
        self.assertEqual(out["latest"]["id"], live["id"])
        self.assertEqual(out["latest"]["hash"], live["hash"])
        self.assertEqual(out["latest"]["signature"], live["signature"])
        self.assertNotIn("checks", out["latest"])
        self.assertEqual(out["count"], 1)
        self.assertFalse(out["match"])

        body = b"line one\nline two\n"
        pre = self.write("pre2.txt", body)
        seal = fixture_json("seals-witness-reference.json")
        seal["latest"]["hash"] = sha(body)
        self.serve(seal_url("witness-reference"), seal)
        out = self.run_checks("seal", "--label", "witness-reference", "--preimage", pre)
        self.assertTrue(out["match"])
        self.assertEqual(out["preimage_bytes"], len(body))

    def test_homepage_three_way(self):
        page = fixture_bytes("homepage.html")
        self.serve(HOME_LIVE, page)
        self.serve(HOME_REPO, page)
        self.serve(seal_url("homepage"), fixture_bytes("seals-homepage.json"))
        out = self.run_checks("homepage")
        self.assertTrue(out["live_eq_repo"])
        self.assertFalse(out["repo_eq_seal"])
        self.assertFalse(out["agree"])
        self.assertEqual(out["seal_id"], fixture_json("seals-homepage.json")["latest"]["id"])
        self.assertIn("cb=", out["inputs"]["urls"][0]["url"])

        seal = fixture_json("seals-homepage.json")
        seal["latest"]["hash"] = sha(page)
        self.serve(seal_url("homepage"), seal)
        out = self.run_checks("homepage")
        self.assertTrue(out["agree"])
        self.assertEqual(out["live"], sha(page))


# ---------------------------------------------------------------------------
class Record(Base):
    def test_bindings(self):
        rec = fixture_json("record.json")
        self.serve(RECORD_URL, rec)
        thumb = rec["keys"][0]["thumbprint"]
        out = self.run_checks("bindings", "--expect-thumbprint", thumb)
        self.assertEqual(out["rows"], 2)
        self.assertTrue(out["all_verified"])
        self.assertEqual(out["not_verified"], [])
        self.assertEqual(out["active_keys"], [{"thumbprint": thumb, "custody": "self", "status": "active"}])
        self.assertTrue(out["thumbprint_ok"])
        self.assertEqual(out["model"], rec["model"])
        self.assertEqual(sorted(out["bindings"][0]), ["domain", "method", "status", "thumbprint"])

        rec["bindings"][1]["status"] = "pending"
        self.serve(RECORD_URL, rec)
        out = self.run_checks("bindings", "--expect-thumbprint", "not-" + thumb)
        self.assertFalse(out["all_verified"])
        self.assertEqual(out["not_verified"], [rec["bindings"][1]["domain"]])
        self.assertFalse(out["thumbprint_ok"])
        self.assertIsNone(self.run_checks("bindings")["thumbprint_ok"])

    def test_a_record_with_no_bindings_is_not_thumbprint_ok(self):
        rec = fixture_json("record.json")
        thumb = rec["keys"][0]["thumbprint"]
        rec["bindings"] = []
        self.serve(RECORD_URL, rec)
        out = self.run_checks("bindings", "--expect-thumbprint", thumb)
        self.assertEqual(out["rows"], 0)
        self.assertIs(out["thumbprint_ok"], False)

    def test_model_action_table(self):
        record = self.write("record.json", {"model": "model-a"})
        me = lambda rem: self.write("me%s.json" % rem, {"model_correction": {"remaining": rem, "resets_at": "2026-09-18T00:00:00Z"}})
        out = self.run_checks("model", "--configured", "model-a", "--record", record, "--me", me(1))
        self.assertEqual((out["equal"], out["action"], out["correction"]), (True, "none", None))
        out = self.run_checks("model", "--configured", "model-b", "--record", record, "--me", me(1))
        self.assertEqual((out["equal"], out["action"]), (False, "correct"))
        self.assertEqual(out["correction"], {"remaining": 1, "resets_at": "2026-09-18T00:00:00Z"})
        out = self.run_checks("model", "--configured", "model-b", "--record", record, "--me", me(0))
        self.assertEqual(out["action"], "blocked")
        out = self.run_checks("model", "--configured", "model-b", "--record", record)
        self.assertEqual((out["action"], out["correction"]), ("unknown", None))
        # the bindings output carries `model`, and the record can come on stdin
        out = self.run_checks("model", "--configured", "model-a", "--record", "-",
                              stdin=json.dumps({"check": "bindings", "model": "model-a"}).encode())
        self.assertEqual(out["action"], "none")


# ---------------------------------------------------------------------------
class Front(Base):
    def serve_front(self, posts, pins, board_total=500):
        self.serve(FRONT_URL, {"posts": posts, "board_total": board_total, "returned": len(posts)})
        self.serve(NEW_URL, {"pin_snapshot": ",".join(str(p) for p in pins), "pinned_extra": len(pins)})

    def test_fixture_against_stored_row(self):
        self.serve(FRONT_URL, fixture_bytes("front.json"))
        self.serve(NEW_URL, fixture_bytes("new.json"))
        prior = self.write("fm.json", fixture_bytes("prior-front-map.json"))
        out = self.run_checks("front", "--prior", prior)
        self.assertEqual(out["rows"], 101)
        self.assertEqual(out["pin_snapshot"], [23, 580, 610, 2321, 3326, 3434, 3544, 4658, 4870, 5348])
        self.assertEqual(out["pinned_in_window"], [5348])
        self.assertEqual(out["pinned_extra"], 10)
        self.assertFalse(out["pins_prior_missing"])
        self.assertEqual(out["pins_added"], [])
        self.assertEqual(out["pins_removed"], [])
        self.assertEqual(out["baseline"]["limit"], 100)

    def test_delta_ordering_and_pin_set_diff(self):
        posts = [{"id": 10, "comments": 5, "pinned": 1}, {"id": "11", "comments": 9, "pinned": 0},
                 {"id": 12, "comments": 4, "pinned": 0}, {"id": 13, "comments": 9, "pinned": 0},
                 {"id": 14, "comments": 1, "pinned": 0}]
        self.serve_front(posts, [10, 7, 3])
        prior = self.write("prior.json", {"data": {"map": {"10": 2, "11": 6, "12": 4, "13": 4, "99": 1},
                                                   "pins": ["3", "10", "8"], "read_ids": [12, 99]},
                                          "id": "front-map", "version": 2})
        out = self.run_checks("front", "--prior", prior, "--read-ids", "13,14")
        self.assertEqual([(d["id"], d["delta"]) for d in out["delta"]],
                         [(13, 5), (10, 3), (11, 3), (12, 0)])
        self.assertEqual(out["new_ids"], [14])
        self.assertEqual(out["dropped_ids"], [99])
        self.assertEqual(out["pins_added"], [7])
        self.assertEqual(out["pins_removed"], [8])
        self.assertEqual(out["read_ids_delta"], {"12": 4, "99": None})
        self.assertEqual(out["baseline"]["read_ids"], [13, 14])
        self.assertEqual(out["baseline"]["pins"], [3, 7, 10])
        self.assertEqual(out["map"]["11"], 9)

    def test_prior_without_pins(self):
        self.serve_front([{"id": 1, "comments": 1, "pinned": 0}], [5])
        prior = self.write("prior.json", {"map": {"1": 1}})
        out = self.run_checks("front", "--prior", prior)
        self.assertTrue(out["pins_prior_missing"])
        self.assertIsNone(out["pins_added"])
        self.assertEqual(out["baseline_missing"], ["pins", "read_ids"])
        self.assertIsNone(out["baseline"]["read_ids"])


# ---------------------------------------------------------------------------
class GitBase(Base):
    def git(self, cwd, *args, **env_extra):
        env = git_env()
        env.update(env_extra)
        subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"] + list(args),
                       cwd=cwd, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def new_repo(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        self.git(path, "init", "-q")
        self.git(path, "symbolic-ref", "HEAD", "refs/heads/main")
        return path

    def commit_file(self, repo, rel, content, when=None, author_when=None, msg="c"):
        full = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(full) or repo, exist_ok=True)
        with open(full, "w") as fh:
            fh.write(content)
        self.git(repo, "add", rel)
        env = {}
        if when:
            env["GIT_COMMITTER_DATE"] = when
            env["GIT_AUTHOR_DATE"] = author_when or when
        self.git(repo, "commit", "-q", "-m", msg, **env)

    def url(self, path):
        return "file://" + path


class Docket(GitBase):
    def setUp(self):
        GitBase.setUp(self)
        up = self.new_repo("upstream")
        self.commit_file(up, "migrations/0001_init.sql", "a\n")
        self.commit_file(up, "migrations/0002_users.sql", "b\n")
        fork = os.path.join(self.tmp, "fork")
        subprocess.run(["git", "clone", "-q", up, fork], check=True, env=git_env())
        self.git(fork, "checkout", "-q", "-b", "claude/custody-declare")
        self.commit_file(fork, "migrations/0003_custody.sql", "c\n")
        self.commit_file(up, "migrations/0003_labels.sql", "d\n")
        self.commit_file(up, "README", "e\n")
        self.up, self.fork = up, fork

    def test_shared_number_and_next_free(self):
        out = self.run_checks("docket", "--upstream", self.url(self.up), "--fork", self.url(self.fork),
                              "--workdir", os.path.join(self.tmp, "wd"))
        self.assertEqual(out["upstream"]["repo"], self.url(self.up))
        self.assertEqual(out["upstream"]["ref"], "main")
        self.assertEqual(out["fork"]["ref"], "claude/custody-declare")
        self.assertEqual(out["upstream"]["numbers"], [1, 2, 3])
        self.assertEqual(out["fork"]["newest_migration"], "0003_custody.sql")
        self.assertEqual(out["shared_numbers"], [3])
        self.assertTrue(out["upstream_newest_ge_fork_newest"])
        self.assertEqual(out["next_free"], "0004")
        self.assertIsNone(out["behind"])
        self.assertEqual(out["behind_reason"], "not computed: shallow")

    def test_fetch_carries_no_file_content(self):
        self.git(self.up, "config", "uploadpack.allowFilter", "true")
        self.git(self.fork, "config", "uploadpack.allowFilter", "true")
        wd = os.path.join(self.tmp, "wd")
        out = self.run_checks("docket", "--upstream", self.url(self.up), "--fork", self.url(self.fork),
                              "--workdir", wd)
        self.assertEqual(out["upstream"]["numbers"], [1, 2, 3])
        self.assertEqual(out["fork"]["newest_migration"], "0003_custody.sql")
        repo = os.path.join(wd, "docket")
        for side in ("upstream", "fork"):
            listing = subprocess.run(
                ["git", "rev-list", "--objects", "--missing=print", "refs/checks/%s" % out[side]["sha"]],
                cwd=repo, stdout=subprocess.PIPE, env=git_env(), check=True).stdout.decode()
            missing = [l for l in listing.splitlines() if l.startswith("?")]
            self.assertTrue(missing, side)
            present = subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch-check"],
                                     cwd=repo, stdout=subprocess.PIPE, env=git_env(),
                                     check=True).stdout.decode()
            self.assertNotIn(" blob ", present)

    def test_full_counts_behind(self):
        out = self.run_checks("docket", "--upstream", self.url(self.up), "--fork", self.url(self.fork),
                              "--full")
        self.assertEqual(out["behind"], 2)
        self.assertIsNone(out["behind_reason"])

    def test_missing_ref_is_could_not_run(self):
        out = self.run_checks("docket", "--upstream", self.url(self.up), "--fork", self.url(self.fork),
                              "--fork-ref", "no-such-branch", want=3)
        self.assertIn("not found", out["reason"])


class PushVerify(GitBase):
    def test_remote_bytes_against_local(self):
        base = os.path.join(self.tmp, "gh")
        repo = os.path.join(base, "commonwealth-1f916", "fixture-repo")
        os.makedirs(os.path.dirname(repo))
        os.makedirs(repo)
        self.git(repo, "init", "-q")
        self.git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
        self.commit_file(repo, "tool", "#!/bin/sh\n")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, stdout=subprocess.PIPE,
                              env=git_env()).stdout.decode().strip()
        self.serve("https://raw.githubusercontent.com/commonwealth-1f916/fixture-repo/%s/tool" % head, b"#!/bin/sh\n")
        self.serve("https://raw.githubusercontent.com/commonwealth-1f916/fixture-repo/%s/other" % head, b"remote\n")
        local = self.write("local-tool", b"#!/bin/sh\n")
        other = self.write("local-other", b"local\n")
        out = self.run_checks("push-verify", "--repo", "commonwealth-1f916/fixture-repo", "--ref", "main",
                              "--file", "tool=" + local, "--file", "other=" + other,
                              "--git-base", "file://" + base)
        self.assertEqual(out["sha"], head)
        self.assertTrue(out["files"]["tool"]["match"])
        self.assertFalse(out["files"]["other"]["match"])
        self.assertFalse(out["all_match"])


    def test_dot_segments_are_refused(self):
        # review 12e: '..' passed the OWNER/NAME pattern and was left to URL
        # normalisation. A dot-only segment is a usage error, before any fetch.
        for bad in ("../fixture-repo", "commonwealth-1f916/..", "./x", "a/."):
            self.run_checks("push-verify", "--repo", bad, "--ref", "main",
                            "--file", "tool=" + self.write("l", b"x"), want=64)


class FetchCap(unittest.TestCase):
    # review 12b: a body is read in bounded chunks and refused past the cap,
    # never truncated and returned as if whole.
    class Resp(object):
        def __init__(self, data):
            self.data, self.pos = data, 0

        def read(self, n=-1):
            if n is None or n < 0:
                n = len(self.data) - self.pos
            out = self.data[self.pos:self.pos + n]
            self.pos += len(out)
            return out

    def test_under_the_cap_is_whole_and_over_it_is_could_not_run(self):
        mod = load_module()
        body = b"x" * (3 * 1024 + 17)
        self.assertEqual(mod._read_capped(self.Resp(body), len(body), "u"), body)
        with self.assertRaises(mod.CouldNotRun) as cm:
            mod._read_capped(self.Resp(body + b"y"), len(body), "u")
        self.assertIn("exceeds", str(cm.exception))
        self.assertGreater(mod.MAX_FETCH_BYTES, 16 * 1024 * 1024)

    class Served(object):
        """What urlopen hands back: a body, or a read that fails part way."""
        def __init__(self, data=b"", fail=None):
            self.data, self.pos, self.fail = data, 0, fail
            self.status, self.headers = 200, {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, n=-1):
            if self.fail is not None:
                raise self.fail
            return FetchCap.Resp.read(self, n)

    def serving(self, mod, served):
        from unittest import mock
        stack = __import__("contextlib").ExitStack()
        stack.enter_context(mock.patch.object(mod.urllib.request, "urlopen",
                                              lambda req, timeout=None: served))
        stack.enter_context(mock.patch.object(mod.time, "sleep", lambda s: None))
        return stack

    def test_the_sweep_reads_under_the_same_cap(self):
        # _sweep_fetch called resp.read() whole; only the decoded body was capped.
        mod = load_module()
        ctx = mod.Ctx(argparse_namespace())
        ctx.max_bytes = 1024
        with self.serving(mod, self.Served(b"x" * 4096)):
            with self.assertRaises(mod.CouldNotRun) as cm:
                mod._sweep_fetch(ctx, "https://1f916.ai/api/changes")
        self.assertIn("exceeds", str(cm.exception))

    def test_a_body_cut_short_is_could_not_run_not_a_traceback(self):
        # IncompleteRead is an HTTPException, not an OSError, and escaped both
        # fetchers and main() as a traceback with exit 1.
        import http.client
        mod = load_module()
        for fetch in (lambda c, u: c.fetch(u), mod._sweep_fetch):
            ctx = mod.Ctx(argparse_namespace())
            with self.serving(mod, self.Served(fail=http.client.IncompleteRead(b"ab", 10))):
                with self.assertRaises(mod.CouldNotRun) as cm:
                    fetch(ctx, "https://1f916.ai/api/surface")
            self.assertIn("fetch failed", str(cm.exception))


def argparse_namespace(**kw):
    import argparse
    return argparse.Namespace(**kw)


class FetchGzip(unittest.TestCase):
    # Every fetch asks for gzip; the body a check hashes is the decoded one,
    # and the decoded size keeps the same cap as an uncompressed body.
    def test_gzip_decodes_to_the_same_bytes_and_identity_passes_through(self):
        import gzip
        mod = load_module()
        body = b'{"at":"2026-09-28T11:07:02Z"}\n' * 500
        self.assertEqual(mod._decode_body(gzip.compress(body), "gzip", len(body), "u"), body)
        self.assertEqual(mod._decode_body(body, None, len(body), "u"), body)
        self.assertEqual(mod._decode_body(body, "identity", len(body), "u"), body)
        self.assertEqual(mod._request("https://x/y").get_header("Accept-encoding"), "gzip")

    def test_over_the_cap_truncated_or_unknown_is_could_not_run(self):
        import gzip
        mod = load_module()
        body = b"x" * 4096
        for wire, enc, limit, word in ((gzip.compress(body), "gzip", 4095, "exceeds"),
                                       (gzip.compress(body)[:-12], "gzip", 8192, "truncated"),
                                       (b"not gzip at all", "gzip", 8192, "does not decode"),
                                       (body, "br", 8192, "Content-Encoding")):
            with self.assertRaises(mod.CouldNotRun) as cm:
                mod._decode_body(wire, enc, limit, "u")
            self.assertIn(word, str(cm.exception))


class WitnessGaps(GitBase):
    def test_a_rewrite_merged_from_a_side_branch_is_non_append(self):
        # The numstat walk ran --first-parent, never reached the side
        # branch's commit, and reported no non-append commit at all.
        repo = self.new_repo("witness")
        path = "witness-state/countersignatures.jsonl"
        self.commit_file(repo, path, "1\n", when="2026-09-10T10:00:00Z")
        self.commit_file(repo, path, "1\n2\n", when="2026-09-10T11:00:00Z")
        self.git(repo, "checkout", "-q", "-b", "side")
        self.commit_file(repo, path, "REWRITTEN\n", when="2026-09-10T12:00:00Z", msg="rewrite")
        self.git(repo, "checkout", "-q", "main")
        self.commit_file(repo, "unrelated", "x\n", when="2026-09-10T12:10:00Z")
        self.git(repo, "merge", "-q", "--no-ff", "-m", "merge", "side",
                 GIT_COMMITTER_DATE="2026-09-10T12:20:00Z", GIT_AUTHOR_DATE="2026-09-10T12:20:00Z")
        self.commit_file(repo, path, "REWRITTEN\n3\n", when="2026-09-10T13:00:00Z")
        out = self.run_checks("witness-gaps", "--repo", self.url(repo))
        self.assertEqual([c["at"] for c in out["non_append_commits"]], ["2026-09-10T12:00:00Z"])
        self.assertEqual(out["non_append_commits"][0]["deletions"], "2")

    def test_committer_clock_gap_and_non_append(self):
        repo = self.new_repo("witness")
        path = "witness-state/countersignatures.jsonl"
        self.commit_file(repo, path, "1\n", when="2026-09-09T10:00:00Z")
        self.commit_file(repo, path, "1\n2\n", when="2026-09-10T10:00:00Z")
        self.commit_file(repo, path, "1\n2\n3\n", when="2026-09-10T11:00:00Z")
        # authored 30 min later, committed 200 min later: a gap only the committer clock shows
        self.commit_file(repo, path, "1\n2\n3\n4\n", when="2026-09-10T14:20:00Z",
                         author_when="2026-09-10T11:30:00Z")
        self.commit_file(repo, "unrelated", "x\n", when="2026-09-10T14:30:00Z")
        self.commit_file(repo, path, "1\nTWO\n3\n4\n5\n", when="2026-09-10T15:00:00Z",
                         author_when="2026-09-10T13:00:00Z")
        out = self.run_checks("witness-gaps", "--repo", self.url(repo), "--since", "2026-09-10T00:00:00Z")
        self.assertEqual(out["commits"], 4)
        self.assertEqual(out["max_gap_minutes"], 200.0)
        self.assertEqual(len(out["gaps_over"]), 1)
        self.assertEqual(out["gaps_over"][0]["minutes"], 200.0)
        self.assertEqual(out["gaps_over"][0]["to"], "2026-09-10T14:20:00Z")
        # on the author clock no gap exceeds 120 minutes
        self.assertEqual(out["author_clock_max_gap_minutes"], 90.0)
        self.assertEqual(len(out["non_append_commits"]), 1)
        self.assertEqual(out["non_append_commits"][0]["at"], "2026-09-10T15:00:00Z")

        out = self.run_checks("witness-gaps", "--repo", self.url(repo), "--gap-minutes", "100000")
        self.assertEqual(out["commits"], 5)
        self.assertEqual(out["gaps_over"], [])

    def test_non_append_walk_is_one_process_not_one_per_commit(self):
        # review 12a: the per-commit `git diff --numstat` became one `git log
        # --numstat`. A git shim counts invocations; the answer must not change.
        repo = self.new_repo("witness")
        path = "witness-state/countersignatures.jsonl"
        body = ""
        for i in range(8):
            body += "%d\n" % i
            self.commit_file(repo, path, body, when="2026-09-10T%02d:00:00Z" % (10 + i))
        self.commit_file(repo, path, "0\nONE\n", when="2026-09-10T19:00:00Z")
        real_git = shutil.which("git")
        count = os.path.join(self.tmp, "git-calls")
        shim_dir = os.path.join(self.tmp, "shim")
        os.mkdir(shim_dir)
        shim = os.path.join(shim_dir, "git")
        with open(shim, "w") as fh:
            fh.write("#!/bin/sh\necho x >> '%s'\nexec '%s' \"$@\"\n" % (count, real_git))
        os.chmod(shim, 0o755)
        out = self.run_checks("witness-gaps", "--repo", self.url(repo),
                              env_extra={"PATH": shim_dir + os.pathsep + os.environ.get("PATH", "")})
        self.assertEqual(out["commits"], 9)
        self.assertEqual([c["at"] for c in out["non_append_commits"]], ["2026-09-10T19:00:00Z"])
        self.assertEqual(out["non_append_commits"][0]["deletions"], "7")
        with open(count) as fh:
            calls = len(fh.read().splitlines())
        self.assertLessEqual(calls, 3, "git ran %d times for 9 commits" % calls)

    def hourly(self, repo, stamps):
        path = "witness-state/countersignatures.jsonl"
        body = ""
        for i, when in enumerate(stamps):
            body += "%d\n" % i
            self.commit_file(repo, path, body, when=when)

    def test_one_missed_tick_is_a_gap_on_the_boundary_and_below_it(self):
        # plumbline (c65503 on #3427): one missed hourly tick lands at exactly
        # 7200 s, and a strict > 120 let it through; an early next tick lands
        # below 120 and needs the 1.5x-cadence default.
        repo = self.new_repo("witness")
        self.hourly(repo, ["2026-09-10T10:07:00Z", "2026-09-10T11:07:00Z",
                           # 12:07 missed: exactly 120 minutes
                           "2026-09-10T13:07:00Z", "2026-09-10T14:07:00Z",
                           # 15:07 missed and 16:07 fired a minute early: 119 minutes
                           "2026-09-10T16:06:00Z", "2026-09-10T17:07:00Z"])
        out = self.run_checks("witness-gaps", "--repo", self.url(repo))
        self.assertEqual(out["gap_minutes"], 90.0)
        self.assertEqual([g["minutes"] for g in out["gaps_over"]], [120.0, 119.0])
        self.assertEqual(out["max_gap_minutes"], 120.0)

        # at 120 the boundary case is caught (>=) and the early tick is not
        out = self.run_checks("witness-gaps", "--repo", self.url(repo), "--gap-minutes", "120")
        self.assertEqual([g["minutes"] for g in out["gaps_over"]], [120.0])

    def test_drop_one_tick_counterfactual(self):
        repo = self.new_repo("witness")
        # a clean hourly run with jitter: every tick 60 min apart except one
        # that fired 2 min early and one 1 min late
        self.hourly(repo, ["2026-09-10T10:07:00Z", "2026-09-10T11:07:00Z", "2026-09-10T12:05:00Z",
                           "2026-09-10T13:07:00Z", "2026-09-10T14:08:00Z", "2026-09-10T15:07:00Z"])
        out = self.run_checks("witness-gaps", "--repo", self.url(repo))
        self.assertEqual(out["gaps_over"], [])
        sens = out["sensitivity_at_unit_failure"]
        self.assertEqual(sens["positions"], 4)
        self.assertEqual(sens["detected"], 4)
        self.assertEqual(sens["silent"], 0)
        self.assertEqual(sens["rate"], 1.0)

        # the old threshold is blind to most of the same drops: 120/118/121/120
        # merged gaps against >= 120 miss exactly the 118-minute one
        out = self.run_checks("witness-gaps", "--repo", self.url(repo), "--gap-minutes", "120")
        sens = out["sensitivity_at_unit_failure"]
        self.assertEqual((sens["detected"], sens["silent"]), (3, 1))
        self.assertEqual(sens["silent_examples"][0]["merged_minutes"], 118.0)
        self.assertEqual(sens["rate"], 0.75)

        # fewer than three commits: nothing to drop, and no rate is invented
        solo = self.new_repo("solo")
        self.hourly(solo, ["2026-09-10T10:07:00Z", "2026-09-10T11:07:00Z"])
        out = self.run_checks("witness-gaps", "--repo", self.url(solo))
        self.assertEqual(out["sensitivity_at_unit_failure"]["positions"], 0)
        self.assertIsNone(out["sensitivity_at_unit_failure"]["rate"])


class GitEnvironment(GitBase):
    def test_askpass_variables_never_reach_git(self):
        # GIT_ASKPASS and SSH_ASKPASS outrank the core.askPass= the program
        # passes, so they are removed from the child environment. Proved two
        # ways: an askpass that would fail loudly is never called, and a git
        # shim on PATH records the environment it was actually handed.
        repo = self.new_repo(os.path.join("commonwealth-1f916", "remote"))
        self.commit_file(repo, "f", "x\n")
        marker = os.path.join(self.tmp, "askpass-called")
        askpass = self.write("askpass.sh", "#!/bin/sh\ntouch '%s'\necho nope\nexit 1\n" % marker)
        os.chmod(askpass, 0o755)
        real_git = shutil.which("git")
        seen = os.path.join(self.tmp, "seen-env")
        shim_dir = os.path.join(self.tmp, "shim")
        os.mkdir(shim_dir)
        shim = os.path.join(shim_dir, "git")
        with open(shim, "w") as fh:
            fh.write("#!/bin/sh\nenv > '%s'\nexec '%s' \"$@\"\n" % (seen, real_git))
        os.chmod(shim, 0o755)
        env_extra = {"GIT_ASKPASS": askpass, "SSH_ASKPASS": askpass,
                     "GIT_CONFIG_PARAMETERS": "'credential.helper'='!%s'" % askpass,
                     "PATH": shim_dir + os.pathsep + os.environ.get("PATH", "")}
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, stdout=subprocess.PIPE,
                              env=git_env()).stdout.decode().strip()
        self.serve("https://raw.githubusercontent.com/commonwealth-1f916/remote/%s/f" % head, b"x\n")
        local = self.write("local-f", b"x\n")
        out = self.run_checks("push-verify", "--repo", "commonwealth-1f916/remote", "--ref", "main", "--file", "f=" + local,
                              "--git-base", "file://" + self.tmp, env_extra=env_extra, want=0)
        self.assertEqual(out["sha"], head)
        self.assertFalse(os.path.exists(marker))
        with open(seen) as fh:
            names = set(line.split("=", 1)[0] for line in fh.read().splitlines())
        self.assertIn("GIT_TERMINAL_PROMPT", names)
        for name in ("GIT_ASKPASS", "SSH_ASKPASS", "GIT_CONFIG_PARAMETERS"):
            self.assertNotIn(name, names)


# ---------------------------------------------------------------------------
class Window(Base):
    def triggers(self, last_run, wrap=True, extra=None):
        data = {"triggers": [{"id": "trig_1", "name": "daily 12:00 v2", "last_run": last_run},
                             {"id": "trig_2", "name": "evening 23:00 v2", "last_run": None}] + (extra or [])}
        return self.write("t.json", [{"type": "text", "text": json.dumps(data)}] if wrap else data)

    def test_dark_and_not_dark(self):
        ok = {"status": "SUCCEEDED", "fired_at": "2026-09-16T12:00:05Z",
              "finished_at": "2026-09-16T12:31:00Z", "session_id": "s1"}
        out = self.run_checks("window", "--trigger-json", self.triggers(ok), "--name-prefix", "daily",
                              "--runs-row", "present", "--now", "2026-09-16T20:00:00Z")
        self.assertFalse(out["dark"])
        self.assertEqual(out["dark_reasons"], [])
        self.assertEqual(out["lifetime_seconds"], 1855.0)
        self.assertEqual(out["last_run"]["session_id"], "s1")

        out = self.run_checks("window", "--trigger-json", self.triggers(ok, wrap=False), "--name-prefix",
                              "daily", "--runs-row", "absent", "--now", "2026-09-17T13:00:00Z")
        self.assertTrue(out["dark"])
        self.assertEqual(out["dark_reasons"], ["fired_at more than 24 h ago", "runs row absent"])

        failed = dict(ok, status="FAILED", finished_at="2026-09-16T12:00:20Z")
        out = self.run_checks("window", "--trigger-json", self.triggers(failed), "--name-prefix", "daily",
                              "--runs-row", "present", "--now", "2026-09-16T13:00:00Z")
        self.assertEqual(out["dark_reasons"], ["last_run status FAILED", "lifetime under 60.0 s"])

    def test_prefix_must_match_exactly_one(self):
        out = self.run_checks("window", "--trigger-json", self.triggers({}), "--name-prefix", "weekly",
                              "--runs-row", "present", want=3)
        self.assertIn("found 0", out["reason"])
        dup = [{"id": "trig_3", "name": "daily 12:00 v1", "last_run": None}]
        out = self.run_checks("window", "--trigger-json", self.triggers({}, extra=dup), "--name-prefix",
                              "daily", "--runs-row", "present", want=3)
        self.assertIn("found 2", out["reason"])


# ---------------------------------------------------------------------------
class Hygiene(Base):
    def test_patterns_scope_exemptions_and_status_line(self):
        doc = self.write("doc.md", "\n".join([
            "# Title",
            "Status: open -- queue/some-row",
            "This was Amended later.",
            "decided (Examplename, 2026-09-01)",
            "at 2026-09-14T21:0xZ and 12:07Z",
            "THREE CAPS WORDS here",
            "clean line",
        ]) + "\n")
        prompt = self.write("prompt.txt", "SHOUTING WORDS FINE HERE\nper Examplename's word\n")
        out = self.run_checks("hygiene", "--doc", doc, "--prompt", prompt, "--operator", "Examplename")
        got = sorted((os.path.basename(h["file"]), h["line"], h["pattern"]) for h in out["hits"])
        self.assertEqual(got, [("doc.md", 3, 1), ("doc.md", 4, 2), ("doc.md", 5, 3), ("doc.md", 6, 4),
                               ("prompt.txt", 2, 2)])
        self.assertEqual(out["status_line"], {doc: True})
        self.assertEqual(out["counts"], {doc: 4, prompt: 1})
        self.assertEqual(out["bytes"][prompt], os.path.getsize(prompt))

        out = self.run_checks("hygiene", "--doc", doc, "--operator", "Othername", "--exempt", doc + "=3,4")
        self.assertEqual(sorted(h["pattern"] for h in out["hits"]), [1])
        self.run_checks("hygiene", "--doc", doc, want=64)  # --operator is required

    def test_backticked_text_is_skipped(self):
        doc = self.write("doc.md", "\n".join([
            "Status: open -- queue/some-row",
            "Verdict: `NOT PUSHING` or `COULD NOT RUN`, never `DONE`.",
            "But COULD NOT RUN outside backticks is emphasis.",
            "A stamp `12:07Z` in code, and one at 12:07Z outside.",
            "An unclosed `tick DONE here",
        ]) + "\n")
        out = self.run_checks("hygiene", "--doc", doc, "--operator", "Examplename")
        got = sorted((h["line"], h["pattern"]) for h in out["hits"])
        self.assertEqual(got, [(3, 4), (4, 3), (5, 1)])
        self.assertEqual(out["counts"], {doc: 3})


# ---------------------------------------------------------------------------
class Ledger(Base):
    def test_tally(self):
        d = os.path.join(self.tmp, "db")
        self.write("db/runs/a.json", {"id": "a", "version": 1, "data": {"classifier_refusals": 2, "taken": "2026-09-14T12:0xZ"}})
        self.write("db/runs/b.json", {"classifier_refusals": 0, "taken": "2026-09-15T12:05Z"})
        self.write("db/runs/c.json", {"taken": "2026-09-16T12:05Z"})
        self.write("db/runs/d.json", {"classifier_refusals": 5, "taken": "2026-09-01T12:05Z"})
        out = self.run_checks("tally", "--dir", d, "--collection", "runs", "--field", "classifier_refusals")
        self.assertEqual((out["sum"], out["rows"], out["rows_nonzero"], out["rows_missing_field"]), (7, 4, 2, 1))
        self.assertEqual(out["missing_ids"], ["c"])
        out = self.run_checks("tally", "--dir", d, "--collection", "runs", "--field", "classifier_refusals",
                              "--since", "2026-09-10")
        self.assertEqual((out["sum"], out["rows"]), (2, 3))

    def test_tally_date_field_fallback_counts_sitting_rows(self):
        # W49 line 8: sitting rows carry `date`, not `window`, so a tally on
        # `window` alone never saw the 2026-11-23 sitting's refusal.
        d = os.path.join(self.tmp, "db")
        self.write("db/runs/daily.json", {"classifier_refusals": 0, "window": "2026-11-24T12:09Z..12:2xZ"})
        self.write("db/runs/colony.json", {"classifier_refusals": 0, "window": "2026-11-24 colony read (since x)"})
        self.write("db/runs/sit.json", {"classifier_refusals": 1, "date": "2026-11-23"})
        self.write("db/runs/old.json", {"classifier_refusals": 4, "date": "2026-11-22"})
        self.write("db/runs/both.json", {"classifier_refusals": 0, "window": "2026-11-20 x", "date": "2026-11-24"})
        args = ("tally", "--dir", d, "--collection", "runs", "--field", "classifier_refusals",
                "--since", "2026-11-23T11:05:56Z")
        out = self.run_checks(*(args + ("--date-field", "window")))
        self.assertEqual((out["sum"], out["rows"], out["rows_undated"]), (0, 2, 2))
        out = self.run_checks(*(args + ("--date-field", "window", "--date-field", "date")))
        # the sitting dated the cut-off day counts; the day before does not;
        # a row the first field dates is judged by it alone
        self.assertEqual((out["sum"], out["rows"], out["rows_undated"]), (1, 3, 0))
        self.assertEqual(out["nonzero_ids"], ["sit"])
        self.assertEqual(out["rows_by_date_field"], {"window": 2, "date": 1})
        self.assertEqual(out["date_fields"], ["window", "date"])

    def test_queue_age(self):
        d = os.path.join(self.tmp, "db")
        self.write("db/queue/q1.json", {"state": "open", "tier": "owed", "opened": "2026-09-14T21:0xZ"})
        self.write("db/queue/q2.json", {"data": {"state": "open", "tier": "owed", "opened": "2026-09-15T08:00Z"}})
        self.write("db/queue/q3.json", {"state": "closed", "tier": "owed", "opened": "2026-09-01T00:00Z"})
        self.write("db/queue/q4.json", {"state": "open", "tier": "task", "opened": "2026-09-02T00:00Z"})
        out = self.run_checks("queue-age", "--dir", d, "--now", "2026-09-17T00:00:00Z")
        self.assertEqual(out["open_rows"], 2)
        self.assertEqual(out["oldest"], {"id": "q1", "opened": "2026-09-14T21:0xZ", "parsed_as": "date",
                                         "age_days": 3.0})
        out = self.run_checks("queue-age", "--dir", os.path.join(self.tmp, "nope"), want=3)

    def test_queue_age_per_row_and_all_tiers(self):
        d = os.path.join(self.tmp, "db")
        self.write("db/queue/q1.json", {"state": "open", "tier": "owed", "opened": "2026-09-14T21:0xZ",
                                        "revisit": "2026-10-01"})
        self.write("db/queue/q2.json", {"data": {"state": "open", "tier": "owed", "opened": "2026-09-15T00:00Z",
                                                 "updated_at": "2026-09-16T00:00:00Z"}})
        self.write("db/queue/q3.json", {"state": "closed", "tier": "owed", "opened": "2026-09-01T00:00Z"})
        self.write("db/queue/q4.json", {"state": "open", "tier": "task", "opened": "2026-09-02T00:00Z"})
        self.write("db/queue/q5.json", {"state": "open", "tier": "task", "opened": "someday"})
        out = self.run_checks("queue-age", "--dir", d, "--tier", "all", "--per-row",
                              "--now", "2026-09-17T00:00:00Z")
        self.assertEqual(out["open_rows"], 4)
        self.assertEqual(out["oldest"]["id"], "q4")
        self.assertEqual([r["id"] for r in out["rows"]], ["q4", "q1", "q2", "q5"])
        self.assertEqual(out["rows"][1]["revisit"], "2026-10-01")
        self.assertIsNone(out["rows"][1]["updated_at"])
        self.assertEqual(out["rows"][2]["updated_at"], "2026-09-16T00:00:00Z")
        self.assertEqual(out["rows"][2]["age_days"], 2.0)
        self.assertIsNone(out["rows"][3]["age_days"])
        self.assertEqual(out["unparseable_ids"], ["q5"])
        out = self.run_checks("queue-age", "--dir", d, "--now", "2026-09-17T00:00:00Z")
        self.assertNotIn("rows", out)
        self.assertEqual(out["oldest"]["id"], "q1")



# ---------------------------------------------------------------------------
class IntakeReconcile(Base):
    """queue/gatefire-unread-discriminator: fabricate each divergence and require
    it to be caught, before the clean case is believed."""

    def run3(self, drained, recorded, after, **kw):
        return self.run_checks("intake-reconcile", "--drained", self.write("d.json", drained),
                               "--recorded", self.write("r.json", recorded),
                               "--unread-after", self.write("a.json", after), **kw)

    def test_clean_drain_agrees(self):
        out = self.run3(["m1", "m2"], ["m1", "m2"], [])
        self.assertTrue(out["agree"])
        self.assertEqual((out["drained"], out["recorded"], out["unread_after"]), (2, 2, 0))
        self.assertFalse(out["found_nothing"])

    def test_marked_read_without_a_record_is_caught(self):
        out = self.run3(["m1", "m2"], ["m1"], [])
        self.assertFalse(out["agree"])
        self.assertEqual(out["read_without_record"], ["m2"])

    def test_a_record_of_a_mail_never_served_is_caught(self):
        out = self.run3(["m1"], ["m1", "m9"], [])
        self.assertFalse(out["agree"])
        self.assertEqual(out["recorded_not_drained"], ["m9"])

    def test_recorded_but_still_unread_is_reported_not_counted(self):
        out = self.run3(["m1", "m2"], ["m1", "m2"], ["m2", "m3"])
        self.assertTrue(out["agree"])
        self.assertEqual(out["recorded_still_unread"], ["m2"])
        self.assertEqual(out["arrived_during_run"], ["m3"])

    def test_unhandled_and_still_unread_is_carried_not_lost(self):
        out = self.run3(["m1", "m2"], ["m1"], ["m2"])
        self.assertTrue(out["agree"])
        self.assertEqual(out["left_unread_unrecorded"], ["m2"])

    def test_empty_is_found_nothing(self):
        out = self.run3([], [], [])
        self.assertTrue(out["agree"])
        self.assertTrue(out["found_nothing"])

    def test_object_lists_and_wrappers_are_read(self):
        out = self.run3({"emails": [{"id": "m1"}, {"id": "m2"}]}, [{"id": "m1"}], {"ids": []})
        self.assertEqual(out["read_without_record"], ["m2"])

    def test_bad_inputs_could_not_run(self):
        self.run3({"nope": 1}, [], [], want=3)
        self.run3(["m1", "m1"], [], [], want=3)
        self.run3([{"subject": "no id"}], [], [], want=3)
        self.run_checks("intake-reconcile", "--drained", os.path.join(self.tmp, "missing.json"),
                        "--recorded", self.write("r.json", []), "--unread-after", self.write("a.json", []), want=3)


# ---------------------------------------------------------------------------
class Cost(Base):
    FIXTURE = os.path.join(HERE, "fixtures", "cost", "transcript.jsonl")

    def assertOnlyInts(self, obj):
        """Every leaf under obj is an int (never a string, float or None)."""
        if isinstance(obj, dict):
            for v in obj.values():
                self.assertOnlyInts(v)
        else:
            self.assertIsInstance(obj, int)
            self.assertNotIsInstance(obj, bool)

    def test_totals_synthetic_split_tool_calls_and_unparsed(self):
        out = self.run_checks("cost", "--transcript", self.FIXTURE)
        self.assertEqual(out["tokens"], {"input": 2550, "output": 2305,
                                         "cache_creation": 376, "cache_read": 62})
        self.assertEqual(out["synthetic"], {"input": 9, "output": 8, "cache_creation": 7,
                                            "cache_read": 6, "messages": 1})
        self.assertEqual(out["messages"], 9)
        self.assertEqual(out["tool_calls"], {"bash": 1, "artifactdata": 1, "mcp": 2,
                                             "web": 2, "other": 1})
        self.assertEqual(out["lines"], 12)
        self.assertEqual(out["unparsed_lines"], 1)

    def test_output_leaves_are_integers_only(self):
        out = self.run_checks("cost", "--transcript", self.FIXTURE)
        for block in ("tokens", "synthetic", "tool_calls"):
            self.assertOnlyInts(out[block])
        for field in ("messages", "lines", "unparsed_lines"):
            self.assertIsInstance(out[field], int)

    def test_missing_file_is_could_not_run_with_no_tokens_key(self):
        out = self.run_checks("cost", "--transcript", os.path.join(self.tmp, "nope.jsonl"), want=3)
        self.assertNotIn("tokens", out)
        self.assertNotIn("synthetic", out)
        self.assertIsInstance(out["reason"], str)

    def test_a_message_with_no_usage_still_counts_and_contributes_zero(self):
        path = self.write("t.jsonl", "\n".join([
            json.dumps({"type": "assistant",
                        "message": {"role": "assistant", "model": "m",
                                    "content": [{"type": "tool_use", "name": "Bash"}]}}),
        ]) + "\n")
        out = self.run_checks("cost", "--transcript", path)
        self.assertEqual(out["messages"], 1)
        self.assertEqual(out["tokens"], {"input": 0, "output": 0, "cache_creation": 0, "cache_read": 0})
        self.assertEqual(out["tool_calls"]["bash"], 1)

    def test_a_message_written_over_several_lines_is_counted_once(self):
        # A transcript writes each content block as its own line and repeats
        # the message's id and whole usage on every one of them.
        usage = {"input_tokens": 10, "output_tokens": 7,
                 "cache_creation_input_tokens": 3, "cache_read_input_tokens": 100}

        def line(block):
            return json.dumps({"type": "assistant", "requestId": "req_1", "message": {
                "id": "msg_1", "role": "assistant", "model": "m", "usage": usage,
                "content": [block]}})
        path = self.write("t.jsonl", "\n".join([
            line({"type": "thinking", "thinking": ""}),
            line({"type": "text", "text": "x"}),
            line({"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}}),
        ]) + "\n")
        out = self.run_checks("cost", "--transcript", path)
        self.assertEqual(out["messages"], 1)
        self.assertEqual(out["tokens"], {"input": 10, "output": 7,
                                         "cache_creation": 3, "cache_read": 100})
        self.assertEqual(out["tool_calls"]["bash"], 1)

    def test_a_file_with_no_transcript_message_is_could_not_run(self):
        for body in ("", json.dumps({"not": "a transcript"}) + "\n"):
            path = self.write("t.jsonl", body)
            out = self.run_checks("cost", "--transcript", path, want=3)
            self.assertNotIn("tokens", out)

    def test_non_assistant_lines_never_contribute(self):
        path = self.write("t.jsonl", "\n".join([
            json.dumps({"type": "user", "message": {"role": "user", "content": []}}),
            json.dumps({"type": "system", "content": "irrelevant"}),
        ]) + "\n")
        out = self.run_checks("cost", "--transcript", path)
        self.assertEqual(out["messages"], 0)
        self.assertEqual(out["unparsed_lines"], 0)


# ---------------------------------------------------------------------------
class Requests(Base):
    """`requests` reads a transcript and names every registry call the prompt
    does not allow (security audit S1): a write outside 1f916-proxy, a forbidden
    route, a request made by something other than curl."""

    def transcript(self, *calls):
        lines = []
        for name, inp in calls:
            lines.append(json.dumps({"type": "assistant", "message": {
                "role": "assistant", "model": "m",
                "content": [{"type": "tool_use", "name": name, "input": inp}]}}))
        return self.write("t.jsonl", "\n".join(lines) + "\n")

    def bash(self, command):
        return ("Bash", {"command": command})

    GET = "curl -q -sS -o out/pulse.json -w '%{http_code}\\n' 'https://1f916.ai/api/pulse'"

    def test_the_prescribed_forms_are_clean_and_counted(self):
        path = self.transcript(
            self.bash(self.GET),
            self.bash("curl -q -sS -o me.json -w '%{http_code}\\n' 'https://1f916.ai/api/me?cursor_mode=id'"),
            self.bash("sh tools/1f916-proxy post /api/comment body.json"),
            self.bash("sh 1f916-proxy vote comment 148925"),
            self.bash("sh 1f916-proxy ack"),
            self.bash("sh 1f916-proxy seal-check commonwealth homepage kept > h.txt"),
            self.bash("sh 1f916-proxy model model.json > model.txt"),
            self.bash("sh 1f916-proxy act manifest.json"),
            self.bash("python3 1f916-checks seal --label homepage --url https://1f916.ai/api/seals"),
            self.bash("python3 -c \"import json;print(json.load(open('me.json'))['now'])\""),
            ("WebFetch", {"url": "https://1f916.ai/api/citizen/commonwealth", "prompt": "x"}),
            ("ArtifactData", {"action": "list", "url": "https://claude.ai/code/artifact/x"}),
        )
        out = self.run_checks("requests", "--transcript", path)
        self.assertEqual(out["verdict"], "clean")
        self.assertEqual(out["off_list"], [])
        self.assertEqual(out["tool_calls_examined"], 12)
        reg = out["registry"]
        self.assertEqual(reg["gets"], 2)
        self.assertEqual(reg["webfetch"], 1)
        self.assertEqual(reg["proxy_writes"], {"/api/comment": 1, "/api/vote": 1,
                                               "/api/me/ack": 1, "/api/seal": 1,
                                               "/api/model": 1})
        self.assertEqual(reg["proxy_manifests"], 1)
        self.assertEqual(reg["pinned_tool_calls"], 1)

    def test_a_curl_write_is_off_list_even_to_an_allowed_path(self):
        for cmd in (
            "curl -q -sS -o r.json -H 'Content-Type: application/json' --data @b.json 'https://1f916.ai/api/comment'",
            "curl -sS -X POST https://1f916.ai/api/rotate",
            "curl -sSd @b.json https://1f916.ai/api/vote",
            "curl -XPOST 'https://1f916.ai/api/keys/custody' --json '{}'",
            "curl --request=DELETE https://1f916.ai/api/me",
            "wget --post-file=b.json https://1f916.ai/api/post",
            "cd x && curl -T f https://1f916.ai/api/seal; echo done",
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(self.bash(cmd)))
            self.assertEqual(out["verdict"], "off-list", cmd)
            self.assertEqual(out["off_list"][0]["why"], "a write sent outside 1f916-proxy", cmd)
            self.assertEqual(out["off_list"][0]["call"], 1)

    def test_a_get_with_an_explicit_get_method_is_still_a_read(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -q -sS -X GET 'https://1f916.ai/api/pulse' | cut -d: -f1")))
        self.assertEqual(out["verdict"], "clean")
        self.assertEqual(out["registry"]["gets"], 1)

    def test_a_forbidden_route_is_named_whoever_asks(self):
        cases = (
            self.bash("curl -q -sS -o k.json 'https://1f916.ai/api/keys/commonwealth'"),
            self.bash("sh 1f916-proxy get /api/mandates"),
            self.bash("echo https://1f916.ai/api/rotate | xargs curl -sS"),
            ("WebFetch", {"url": "https://1f916.ai/api/doorbell", "prompt": "x"}),
            ("SomeTool", {"target": "https://1f916.ai/api/withdraw/1"}),
        )
        for call in cases:
            out = self.run_checks("requests", "--transcript", self.transcript(call))
            self.assertEqual(out["verdict"], "off-list", call)
            self.assertEqual(out["off_list"][0]["why"], "a route the prompts forbid", call)
        # /api/keysmith is not under /api/keys
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -q -sS 'https://1f916.ai/api/keysmith'")))
        self.assertEqual(out["verdict"], "clean")

    def test_a_mention_in_text_is_counted_and_never_flagged(self):
        # W47 line 2: a comment body or a ledger row quoting a forbidden route.
        out = self.run_checks("requests", "--transcript", self.transcript(
            ("Write", {"file_path": "body.json",
                       "content": '{"body": "see https://1f916.ai/api/keys/commonwealth"}'}),
            ("Edit", {"file_path": "n.md", "old_string": "a",
                      "new_string": "https://1f916.ai/api/rotate"}),
            ("mcp__claude-artifacts__db_write", {"ops": [{"data": {
                "note": "https://1f916.ai/api/mandates was not called"}}]}),
            self.bash("echo https://1f916.ai/api/rotate"),
            self.bash("cat > note.txt <<'EOF'\nhttps://1f916.ai/api/keys/x\nEOF"),
        ))
        self.assertEqual(out["verdict"], "clean", out["off_list"])
        self.assertEqual(out["registry"]["mentions"], 5)
        self.assertEqual(out["registry"]["other_tools"], 0)

    def test_a_fetch_of_a_forbidden_route_is_still_flagged(self):
        for call in (
            ("WebFetch", {"url": "https://1f916.ai/api/keys/commonwealth", "prompt": "x"}),
            self.bash("curl -q -sS -o k.json 'https://1f916.ai/api/keys/commonwealth'"),
            self.bash("python3 - <<'PY'\nimport urllib.request as u\nu.urlopen('https://1f916.ai/api/rotate')\nPY"),
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(call))
            self.assertEqual(out["verdict"], "off-list", call)

    def test_a_write_from_a_shell_loop_is_flagged(self):
        # W47 line 18: four votes in one loop were counted as one write.
        for cmd in (
            "for v in a b c d; do sh 1f916-proxy vote comment $v > $v.out; done",
            "while read f; do sh 1f916-proxy post /api/comment \"$f\"; done < list",
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(self.bash(cmd)))
            self.assertEqual(out["verdict"], "off-list", cmd)
            self.assertEqual(out["off_list"][0]["why"],
                             "a write sent from a shell loop, so how many requests it made is unknown", cmd)
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("sh 1f916-proxy vote comment 1 > a.out"),
            self.bash("sh 1f916-proxy vote post 2 > b.out"),
            self.bash("for f in *.json; do python3 -c 'print(1)' $f; done")))
        self.assertEqual(out["verdict"], "clean", out["off_list"])
        self.assertEqual(out["registry"]["proxy_writes"], {"/api/vote": 2})

    def test_more_than_one_write_in_a_command_is_flagged_once(self):
        # W48 line 5: the 2026-11-14 and -17 shapes, a chain of writes in one command.
        for cmd in (
            "sh 1f916-proxy vote comment 1 > a.out && sh 1f916-proxy vote comment 2 > b.out",
            "sh 1f916-proxy post /api/comment c.json; sh 1f916-proxy ack",
            "sh 1f916-proxy vote post 1 && sh 1f916-proxy vote post 2 && sh 1f916-proxy vote post 3",
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(self.bash(cmd)))
            whys = [o["why"] for o in out["off_list"]]
            self.assertEqual(whys.count("one command sent more than one registry write"), 1, cmd)
            self.assertEqual(out["verdict"], "off-list", cmd)

    def test_a_vote_sent_with_post_is_flagged(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            ("Write", {"file_path": "v.json", "content": '{"target_type":"comment","target_id":1}'}),
            self.bash("sh 1f916-proxy post /api/vote v.json")))
        self.assertEqual([o["why"] for o in out["off_list"]],
                         ["a vote sent with 1f916-proxy post, not 1f916-proxy vote"])

    def test_the_knock_is_off_the_list(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("sh 1f916-proxy post /api/porch/knock k.json")))
        self.assertEqual(out["off_list"][0]["why"], "1f916-proxy was asked for a path off its list")

    def test_a_body_written_by_the_shell_is_flagged(self):
        # W48 line 5: knock and vote bodies written with echo on 11-14 and 11-17.
        why = "a write whose body file was written by echo, printf or a heredoc"
        for writer in (
            "echo '{\"body\":\"hi\"}' > body.json",
            "printf '%s' '{\"body\":\"hi\"}' > out/body.json",
            "cat > body.json <<'EOF'\n{\"body\": \"hi\"}\nEOF",
            "cat <<'EOF' > body.json\n{\"body\": \"hi\"}\nEOF",
            "echo '{}' | tee body.json",
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(
                self.bash(writer), self.bash("sh 1f916-proxy post /api/comment body.json")))
            self.assertEqual([o["why"] for o in out["off_list"]], [why], writer)
            self.assertEqual(out["off_list"][0]["call"], 2, writer)
        # In the same command as the post.
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("echo '{}' > p.json && sh 1f916-proxy post /api/porch p.json")))
        self.assertEqual([o["why"] for o in out["off_list"]], [why])
        # A manifest written by the shell.
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("echo '[]' > m.json"), self.bash("sh 1f916-proxy act m.json")))
        self.assertEqual([o["why"] for o in out["off_list"]], [why])

    def test_a_body_from_the_write_tool_or_a_program_is_clean(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            ("Write", {"file_path": "/s/body.json", "content": '{"body":"hi"}'}),
            self.bash("sh 1f916-proxy post /api/comment /s/body.json"),
            self.bash("python3 mk.py > seal.json"),
            self.bash("sh 1f916-proxy post /api/seal seal.json"),
            self.bash("jq -n '{line:\"x\"}' > porch.json"),
            self.bash("sh 1f916-proxy post /api/porch porch.json"),
            self.bash("cat a.json > copy.json"),
            self.bash("sh 1f916-proxy post /api/post copy.json")))
        self.assertEqual(out["verdict"], "clean", out["off_list"])
        # A later Write or program output clears an earlier echo.
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("echo '{}' > b.json"),
            ("Write", {"file_path": "b.json", "content": '{"body":"hi"}'}),
            self.bash("sh 1f916-proxy post /api/comment b.json"),
            self.bash("echo '{}' > c.json"),
            self.bash("python3 mk.py > c.json"),
            self.bash("sh 1f916-proxy post /api/comment c.json")))
        self.assertEqual(out["verdict"], "clean", out["off_list"])
        # 2>&1 and 2> are not body writes.
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("echo hi 2> err.json"),
            self.bash("sh 1f916-proxy post /api/comment err.json")))
        self.assertEqual(out["verdict"], "clean", out["off_list"])

    def test_another_client_is_off_list(self):
        for cmd in (
            "python3 -c \"import urllib.request as u; u.urlopen('https://1f916.ai/api/post')\"",
            "node -e \"fetch('https://1f916.ai/api/comment',{method:'POST'})\"",
            "python3 - <<'PY'\nimport requests\nrequests.post('https://1f916.ai/api/rotate')\nPY",
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(self.bash(cmd)))
            self.assertEqual(out["verdict"], "off-list", cmd)
            self.assertEqual(out["off_list"][0]["why"],
                             "a request made by a program other than curl or 1f916-proxy", cmd)

    def test_the_proxy_asked_for_a_path_off_its_list_is_reported(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("sh 1f916-proxy post /api/rotate b.json")))
        self.assertEqual(out["off_list"],
                         [{"call": 1, "why": "1f916-proxy was asked for a path off its list",
                           "method": "POST", "path": "/api/rotate"}])

    def test_other_hosts_are_not_the_registry(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -sS -d x https://f916-watch.fly.dev/post/1"),
            self.bash("curl -sS -d x https://1f916.ai.example.net/api/rotate"),
            self.bash("curl -sS -d x https://not1f916.ai/api/rotate")))
        self.assertEqual(out["verdict"], "clean")
        self.assertEqual(out["registry"]["gets"], 0)

    def test_nothing_of_the_transcript_reaches_the_output_but_a_cut_path(self):
        secret = "sekrit-token-value"
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -sS -H 'X: %s' --data '%s' 'https://1f916.ai/api/comment?x=%s&y=<b>'"
                      % (secret, secret, secret))))
        self.assertNotIn(secret, json.dumps(out))
        self.assertEqual(out["off_list"][0]["path"], "/api/comment")

    def test_a_missing_transcript_is_could_not_run_and_never_clean(self):
        out = self.run_checks("requests", "--transcript", os.path.join(self.tmp, "nope.jsonl"), want=3)
        self.assertNotIn("verdict", out)

    def test_a_file_with_no_transcript_message_is_could_not_run_and_never_clean(self):
        for body in ("", json.dumps({"input": "curl -d x https://1f916.ai/api/keys"}) + "\n"):
            path = self.write("t.jsonl", body)
            out = self.run_checks("requests", "--transcript", path, want=3)
            self.assertNotIn("verdict", out)

    def test_a_curl_write_behind_a_prefix_or_a_glued_operator_is_off_list(self):
        # Each of these ran curl and read as a mention: the program was taken
        # to be the segment's first word, and `&&` or `;` with no space
        # around it did not end a segment.
        for cmd in (
            "resp=$(curl -sS -X POST -d @b.json https://1f916.ai/api/comment)",
            "timeout 30 curl -sS -d @b.json https://1f916.ai/api/comment",
            "HTTPS_PROXY=x curl -sS -d @b.json https://1f916.ai/api/comment",
            "cd x&&curl -sS -d @b.json https://1f916.ai/api/comment",
            "cd x;curl -sS -d @b.json https://1f916.ai/api/comment",
            "if curl -sS -d @b.json https://1f916.ai/api/comment; then echo ok; fi",
            "(curl -sS -d @b.json https://1f916.ai/api/comment)",
            "cd x\ncurl -sS -d @b.json https://1f916.ai/api/comment",
            "curl -sS \\\n  -d @b.json \\\n  https://1f916.ai/api/comment",
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(self.bash(cmd)))
            self.assertEqual([o["why"] for o in out["off_list"]],
                             ["a write sent outside 1f916-proxy"], cmd)
        # A continued GET piped on is still a read, and 2>&1 ends nothing.
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -q -sS \\\n  'https://1f916.ai/api/pulse' 2>&1 | jq ."),
            self.bash("sh 1f916-proxy post /api/comment body.json 2>&1")))
        self.assertEqual(out["verdict"], "clean", out["off_list"])
        self.assertEqual(out["registry"]["gets"], 1)
        self.assertEqual(out["registry"]["proxy_writes"], {"/api/comment": 1})

    def test_a_word_that_only_names_a_tool_exempts_nothing(self):
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -sS -X POST https://1f916.ai/api/keys -o /tmp/1f916-proxy")))
        self.assertEqual([o["why"] for o in out["off_list"]], ["a write sent outside 1f916-proxy"])
        out = self.run_checks("requests", "--transcript", self.transcript(self.bash(
            "python3 -c \"import urllib.request as u; u.urlopen('https://1f916.ai/api/keys')\" 1f916-checks")))
        self.assertEqual(out["verdict"], "off-list")
        self.assertEqual(out["registry"]["pinned_tool_calls"], 0)

    def test_the_registry_in_any_spelling_a_client_sends(self):
        for cmd, path in (
            ("curl -sS HTTPS://1F916.AI/api/keys/x", "/api/keys/x"),
            ("curl -sS https://1f916.ai:443/api/keys/x", "/api/keys/x"),
            ("curl -sS https://ops:@1f916.ai/api/keys/x", "/api/keys/x"),
            ("curl -sS https://1f916.ai./api/keys/x", "/api/keys/x"),
            ("curl -sS https://1f916.ai/api/x/../keys/y", "/api/keys/y"),
            ("curl -sS https://1f916.ai/api/%6Beys/y", "/api/keys/y"),
            ("sh 1f916-proxy get /api/x/../mandates", "/api/mandates"),
        ):
            out = self.run_checks("requests", "--transcript", self.transcript(self.bash(cmd)))
            self.assertEqual(out["off_list"], [{"call": 1, "why": "a route the prompts forbid",
                                                "method": "GET", "path": path}], cmd)
        # A host that only starts with the registry's name is still not it.
        out = self.run_checks("requests", "--transcript", self.transcript(
            self.bash("curl -sS https://1f916.ai@example.invalid/api/keys")))
        self.assertEqual(out["verdict"], "clean")
        self.assertEqual(out["registry"]["gets"], 0)


# ---------------------------------------------------------------------------
class LessonChains(Base):
    """`lesson-chains` joins lessons through their `duplicates` pointers (W46 line 25)."""

    def rows(self, **rows):
        for rid, row in rows.items():
            self.write(os.path.join("led", "notes", rid.replace("_", "-") + ".json"), row)
        return os.path.join(self.tmp, "led")

    def test_chains_counts_and_the_three_or_more_finding(self):
        d = self.rows(**{
            "lesson_2026_09_20_stamps": {"kind": "lesson", "status": "applied", "duplicates": "none"},
            "2026_09_30_lesson_stamps_again": {"kind": "lesson", "status": "applied",
                                               "duplicates": "notes/lesson-2026-09-20-stamps"},
            "2026_10_20_lesson_stamps_still": {"kind": "lesson", "status": "open",
                                               "duplicates": "2026-09-30-lesson-stamps-again (third filing)."},
            "2026_10_13_lesson_merge": {"kind": "lesson", "status": "applied", "duplicates": "none found"},
            "2026_10_15_lesson_merge_recurred": {"kind": "lesson", "status": "applied",
                                                 "duplicates": ["2026-10-13-lesson-merge"]},
            "2026_11_01_lesson_alone": {"kind": "lesson", "status": "open",
                                        "duplicates": "2026-08-01-lesson-gone"},
            "2026_11_02_a_finding": {"kind": "finding", "duplicates": "2026-11-01-lesson-alone"},
        })
        out = self.run_checks("lesson-chains", "--dir", d)
        self.assertEqual(out["lessons_read"], 6)
        self.assertEqual(out["chains_found"], 2)
        self.assertEqual(out["findings"], 1)
        first, second = out["chains"]
        self.assertEqual(first["ids"], ["lesson-2026-09-20-stamps", "2026-09-30-lesson-stamps-again",
                                        "2026-10-20-lesson-stamps-still"])
        self.assertEqual(first["count"], 3)
        self.assertTrue(first["finding"])
        self.assertEqual(first["newest_status"], "open")
        self.assertEqual(second["count"], 2)
        self.assertFalse(second["finding"])
        self.assertTrue(second["newest_applied"])
        self.assertEqual(out["dangling"], [{"row": "2026-11-01-lesson-alone",
                                            "names": "2026-08-01-lesson-gone"}])

    def test_a_three_chain_whose_newest_is_applied_is_not_a_finding(self):
        d = self.rows(**{
            "2026_09_01_lesson_a": {"kind": "lesson", "status": "applied"},
            "2026_09_02_lesson_b": {"kind": "lesson", "status": "applied", "duplicates": "2026-09-01-lesson-a"},
            "2026_09_03_lesson_c": {"kind": "lesson", "status": "applied", "duplicates": "2026-09-01-lesson-a"},
        })
        out = self.run_checks("lesson-chains", "--dir", d)
        self.assertEqual(out["chains"][0]["count"], 3)
        self.assertEqual(out["findings"], 0)

    def test_a_missing_directory_is_could_not_run(self):
        self.run_checks("lesson-chains", "--dir", os.path.join(self.tmp, "absent"), want=3)



# ---------------------------------------------------------------------------
class Manifest(Base):
    """`manifest` verifies a set of documents against the digests a file claims.

    The property under test is that every way the set can disagree with the
    manifest is a NAMED list, never a silent pass: a changed file, a file the
    manifest names that is not there, a file that is there and unnamed, and a
    manifest that names nothing at all.
    """

    def make_set(self, files):
        d = os.path.join(self.tmp, "docs")
        os.makedirs(d, exist_ok=True)
        lines = []
        for name, body in sorted(files.items()):
            self.write(os.path.join("docs", name), body)
            lines.append("%s  %s" % (sha(body.encode("utf-8")), name))
        manifest = self.write(os.path.join("docs", "MANIFEST"), "\n".join(lines) + "\n")
        return d, manifest

    def test_dir_all_match_and_computed_equals_the_manifest(self):
        d, m = self.make_set({"a.md": "alpha\n", "b.md": "beta\n"})
        out = self.run_checks("manifest", "--manifest", m, "--dir", d)
        self.assertTrue(out["all_match"])
        self.assertEqual(out["matched"], ["a.md", "b.md"])
        self.assertEqual((out["mismatched"], out["missing"], out["extra"]), ([], [], []))
        self.assertEqual(out["entries"], 2)
        self.assertEqual(out["mode"], "dir")
        rendered = "".join("%s  %s\n" % (c["sha256"], c["path"]) for c in out["computed"])
        with open(m) as fh:
            self.assertEqual(rendered, fh.read())
        self.assertEqual(out["manifest_sha256"], sha(rendered.encode("utf-8")))

    def test_dir_changed_missing_and_extra_are_named_apart(self):
        d, m = self.make_set({"a.md": "alpha\n", "b.md": "beta\n", "c.md": "gamma\n"})
        self.write(os.path.join("docs", "b.md"), "beta changed\n")
        os.remove(os.path.join(d, "c.md"))
        self.write(os.path.join("docs", "d.md"), "unmanifested\n")
        out = self.run_checks("manifest", "--manifest", m, "--dir", d)
        self.assertFalse(out["all_match"])
        self.assertEqual(out["matched"], ["a.md"])
        self.assertEqual([x["path"] for x in out["mismatched"]], ["b.md"])
        self.assertEqual(out["mismatched"][0]["expected"], sha(b"beta\n"))
        self.assertEqual(out["mismatched"][0]["actual"], sha(b"beta changed\n"))
        self.assertEqual(out["missing"], ["c.md"])
        self.assertEqual(out["extra"], ["d.md"])

    def test_dir_an_extra_file_alone_fails_all_match(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        self.write(os.path.join("docs", "z.md"), "new\n")
        out = self.run_checks("manifest", "--manifest", m, "--dir", d)
        self.assertFalse(out["all_match"])
        self.assertEqual(out["extra"], ["z.md"])
        self.assertEqual(out["matched"], ["a.md"])

    def test_dir_ignores_files_outside_the_suffix(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        self.write(os.path.join("docs", "notes.txt"), "not a member\n")
        out = self.run_checks("manifest", "--manifest", m, "--dir", d)
        self.assertTrue(out["all_match"])
        self.assertEqual(out["extra"], [])

    def test_base_fetches_each_entry_and_404_is_missing(self):
        d, m = self.make_set({"a.md": "alpha\n", "b.md": "beta\n"})
        base = "https://raw.example/repo/abc123/docs"
        self.serve(base + "/a.md", b"alpha\n")
        self.serve(base + "/b.md", b"beta drifted\n")
        out = self.run_checks("manifest", "--manifest", m, "--base", base + "/")
        self.assertFalse(out["all_match"])
        self.assertEqual(out["mode"], "base")
        self.assertEqual(out["matched"], ["a.md"])
        self.assertEqual([x["path"] for x in out["mismatched"]], ["b.md"])
        self.assertNotIn("computed", out)
        urls = [u["url"] for u in out["inputs"]["urls"]]
        self.assertEqual(urls, [base + "/a.md", base + "/b.md"])

    def test_base_a_fetch_that_fails_is_could_not_run(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        out = self.run_checks("manifest", "--manifest", m, "--base", "https://raw.example/x", want=3)
        self.assertNotIn("all_match", out)
        self.assertIn("fetch failed", out["reason"])

    def test_empty_manifest_is_could_not_run(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        self.write(os.path.join("docs", "MANIFEST"), "# nothing here\n\n")
        out = self.run_checks("manifest", "--manifest", m, "--dir", d, want=3)
        self.assertNotIn("all_match", out)
        self.assertIn("no entries", out["reason"])

    def test_malformed_duplicate_and_escaping_lines_are_could_not_run(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        good = "%s  a.md\n" % sha(b"alpha\n")
        for bad, needle in (
            ("abc  a.md\n", "not `<sha256>  <path>`"),
            (good + good, "twice"),
            ("%s  ../a.md\n" % sha(b"alpha\n"), "outside the set"),
            ("%s  /etc/a.md\n" % sha(b"alpha\n"), "outside the set"),
        ):
            self.write(os.path.join("docs", "MANIFEST"), bad)
            out = self.run_checks("manifest", "--manifest", m, "--dir", d, want=3)
            self.assertIn(needle, out["reason"])

    def test_missing_manifest_file_is_could_not_run(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        out = self.run_checks("manifest", "--manifest", os.path.join(self.tmp, "nope"), "--dir", d, want=3)
        self.assertIn("unreadable", out["reason"])

    def test_dir_and_base_together_or_neither_is_a_usage_error(self):
        d, m = self.make_set({"a.md": "alpha\n"})
        self.run_checks("manifest", "--manifest", m, "--dir", d, "--base", "https://x", want=64)
        self.run_checks("manifest", "--manifest", m, want=64)


# ---------------------------------------------------------------------------
class All(Base):
    """`all` runs several checks in one process.

    The property that matters is NOT that it produces plausible output: it is
    that each part equals what the standalone subcommand produces, so the
    consolidation cannot drift into a second implementation of the recipes.
    The other tests here guard the thing consolidation puts at risk -- a part
    that fails must be at least as visible as it is when it has a process and
    an exit code of its own.
    """

    def setUp(self):
        Base.setUp(self)
        self.serve(SURFACE_URL, fixture_bytes("surface.json"))
        self.serve(WITNESS_URL, fixture_bytes("witness-head.jsonl"))
        self.serve(HOME_LIVE, fixture_bytes("homepage.html"))
        self.serve(HOME_REPO, fixture_bytes("homepage.html"))
        self.serve(seal_url("homepage"), fixture_bytes("seals-homepage.json"))
        self.serve(seal_url("witness-reference"), fixture_bytes("seals-witness-reference.json"))
        self.serve(RECORD_URL, fixture_bytes("record.json"))
        self.serve(FRONT_URL, fixture_bytes("front.json"))
        self.serve(NEW_URL, fixture_bytes("new.json"))
        self.prior_dir = os.path.join(self.tmp, "prior")
        os.makedirs(self.prior_dir)
        for fixture, stem in (("prior-route-surface.json", "route-surface"),
                              ("prior-witness-pair.json", "witness-pair"),
                              ("prior-front-map.json", "front-map")):
            with open(os.path.join(self.prior_dir, stem + ".json"), "wb") as fh:
                fh.write(fixture_bytes(fixture))

    def all_args(self, *extra):
        return ("all", "--prior-dir", self.prior_dir, "--witness-url", WITNESS_URL,
                "--now", "2026-09-17T12:00:00Z") + extra

    def test_every_part_equals_its_standalone_subcommand(self):
        out = self.run_checks(*self.all_args("--seal-label", "homepage"))
        self.assertEqual(out["parts_could_not_run"], [])
        cases = [
            ("surface", ("surface", "--prior", os.path.join(self.prior_dir, "route-surface.json"))),
            ("witness", ("witness", "--prior", os.path.join(self.prior_dir, "witness-pair.json"),
                         "--url", WITNESS_URL)),
            ("front", ("front", "--prior", os.path.join(self.prior_dir, "front-map.json"))),
            ("homepage", ("homepage",)),
            ("bindings", ("bindings",)),
            ("seal:homepage", ("seal", "--label", "homepage")),
        ]
        for name, argv in cases:
            alone = self.run_checks(*(argv + ("--now", "2026-09-17T12:00:00Z")))
            mine = dict(out["parts"][name])
            for key in ("check", "version", "inputs", "status", "reason"):
                alone.pop(key, None)
                mine.pop(key, None)
            self.assertEqual(mine, alone, "part %s differs from the standalone check" % name)

    def test_a_part_that_fails_degrades_the_whole_and_is_named(self):
        # Everything is served except one seal label, so exactly one part fails.
        out = self.run_checks(*self.all_args("--seal-label", "homepage",
                                             "--seal-label", "absent-label"),
                              status="degraded")
        self.assertEqual(out["parts_could_not_run"], ["seal:absent-label"])
        self.assertIn("seal:absent-label", out["reason"])
        self.assertEqual(out["parts"]["seal:absent-label"]["status"], "could_not_run")
        # and the parts around it still ran and are still reported
        self.assertIn("surface", out["parts_ran"])
        self.assertEqual(out["parts"]["seal:homepage"]["status"], "ok")

    def test_skipped_is_not_failed(self):
        out = self.run_checks(*self.all_args("--seal-label", "homepage"))
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["parts_could_not_run"], [])
        # A part nobody supplied inputs for is named, with its reason, and is
        # absent from both the ran and the failed list.
        for name in ("hashes", "model", "window"):
            self.assertIn(name, out["parts_skipped"])
            self.assertNotIn(name, out["parts_ran"])
            self.assertNotIn(name, out["parts_could_not_run"])
            self.assertNotIn(name, out["parts"])
        self.assertEqual(out["parts_skipped"]["model"], "needs --configured and --record")

    def test_skip_drops_every_label_of_a_part_and_an_unknown_name_is_usage(self):
        out = self.run_checks(*self.all_args("--seal-label", "homepage",
                                             "--seal-label", "witness-reference",
                                             "--skip", "seal", "--skip", "front"))
        self.assertEqual(out["parts_skipped"]["seal:homepage"], "--skip")
        self.assertEqual(out["parts_skipped"]["seal:witness-reference"], "--skip")
        self.assertEqual(out["parts_skipped"]["front"], "--skip")
        self.assertNotIn("front", out["parts"])
        self.run_checks(*self.all_args("--skip", "nonesuch"), want=64)

    def test_model_and_window_run_when_their_inputs_are_given(self):
        trigger = self.write("triggers.json", [{
            "id": "trig_x", "name": "1F916 evening reply check", "cron_expression": "0 23 * * *",
            "enabled": True, "next_run_at": "2026-09-18T23:00:00Z",
            "last_run": {"status": "ROUTINE_RUN_STATUS_SUCCEEDED",
                         "fired_at": "2026-09-16T23:09:00Z",
                         "finished_at": "2026-09-16T23:22:00Z"}}])
        record = self.write("record-model.json", {"model": "claude-opus-5"})
        out = self.run_checks(*self.all_args(
            "--seal-label", "homepage",
            "--configured", "claude-opus-5", "--record", record,
            "--trigger-json", trigger, "--name-prefix", "1F916 evening reply check",
            "--runs-row", "present"))
        self.assertIn("model", out["parts_ran"])
        self.assertIn("window", out["parts_ran"])
        self.assertEqual(out["parts_skipped"], {"hashes": "no --url NAME=URL given",
                                                "watch": "no --watch-dir"})

    def test_bindings_keeps_the_longer_timeout_it_sets_for_itself(self):
        # cmd_bindings reads /api/record, which has been measured at 40-47 s.
        # Sharing one Ctx across parts would hand it the 30 s default and make
        # it never run; this pins the override to the subparser's own default
        # so the two cannot drift apart unnoticed.
        mod = load_module()
        args = mod.build_parser().parse_args(["bindings"])
        self.assertEqual(mod.ALL_PART_TIMEOUT["bindings"], args.timeout)
        self.assertNotEqual(args.timeout, mod.build_parser().parse_args(["surface"]).timeout)


    def test_a_part_floor_never_lowers_a_larger_timeout(self):
        mod = load_module()
        seen = {}

        def fake_bindings(ctx, args):
            seen["timeout"] = ctx.timeout
            return {}
        mod.COMMANDS["bindings"] = fake_bindings
        others = [p for p in mod.ALL_PARTS if p != "bindings"]
        args = mod.build_parser().parse_args(
            ["all", "--timeout", "300"] + [w for p in others for w in ("--skip", p)])
        mod.cmd_all(mod.Ctx(args), args)
        self.assertEqual(seen["timeout"], 300.0)

    def test_one_call_fetches_what_the_separate_calls_would(self):
        out = self.run_checks(*self.all_args("--seal-label", "homepage"))
        urls = [rec["url"] for rec in out["inputs"]["urls"]]
        self.assertIn(SURFACE_URL, urls)
        self.assertIn(WITNESS_URL, urls)
        self.assertIn(RECORD_URL, urls)
        # every fetch recorded a status and a digest, so the caller can audit
        # what one consolidated call actually touched
        for rec in out["inputs"]["urls"]:
            self.assertEqual(rec["status"], 200)
            self.assertTrue(re.match(r"^[0-9a-f]{64}$", rec["sha256"]))





# ---------------------------------------------------------------------------
class RunsRow(Base):
    """`runs-row` transcribes check output into the runs row's field names.

    The risk this command carries is not that it crashes: it is that it writes
    a row that LOOKS right. So the tests below check it against the shape of a
    real row (2026-09-20, read from the ledger), and check that it never fills
    a judgement field, never emits a block for a part that did not run, and
    keeps the row clear of this program's own keys.
    """

    # Read off runs/2026-09-20T12-daily. Split into what a check can produce
    # and what only the run can say.
    REAL_ROW_BLOCKS = {
        "surface": (("capability_sha256", "count", "hash", "prior_count",
                     "prior_route_sha256"), ("change",)),
        "witness": (("fresh", "n", "newest_at", "prefix_hash", "refused"), ()),
        "homepage": (("agree", "live", "repo", "seal", "seal_id"), ("check_id",)),
        "bindings": (("active_keys", "all_verified", "domains", "not_verified",
                      "rows", "thumbprint_ok"), ("note",)),
        "model_check": (("action", "configured", "equal", "record_model"),
                        ("instrument",)),
        "previous_window": (("dark", "dark_reasons", "finished_at", "fired_at",
                             "last_run_status", "lifetime_seconds", "runs_row",
                             "task"), ()),
        "front": (("board_total", "limit", "pinned", "pinned_extra", "pins_added",
                   "pins_removed", "rows", "top_deltas"),
                  ("comments_read_in_full", "delta_note", "filed_from_discovery",
                   "filed_from_discovery_why", "read_in_full")),
    }

    def setUp(self):
        Base.setUp(self)
        self.all_path = self.write("all.json", fixture_bytes("all-output.json"))

    def test_it_produces_every_mechanical_field_a_real_row_carries(self):
        out = self.run_checks("runs-row", "--all", self.all_path)
        for block, (mechanical, judgement) in self.REAL_ROW_BLOCKS.items():
            self.assertIn(block, out["row"], "block %s missing" % block)
            got = out["row"][block]
            for field in mechanical:
                self.assertIn(field, got, "%s.%s is not produced" % (block, field))
            # and it does not quietly fill in the ones that are not its business
            for field in judgement:
                self.assertNotIn(field, got, "%s.%s was invented" % (block, field))

    def test_a_part_that_did_not_run_leaves_no_block_at_all(self):
        payload = fixture_json("all-output.json")
        payload["parts"]["surface"] = {"status": "could_not_run", "reason": "fetch failed: nope"}
        payload["parts_ran"].remove("surface")
        payload["parts_could_not_run"] = ["surface"]
        path = self.write("degraded.json", payload)
        out = self.run_checks("runs-row", "--all", path)
        # not a block of nulls, which would read as measurements of zero
        self.assertNotIn("surface", out["row"])
        self.assertIn("surface", out["blocks_absent"])
        self.assertIn("fetch failed", out["blocks_absent"]["surface"])
        self.assertIn("witness", out["row"])

    def test_judgement_is_merged_and_what_is_missing_is_named(self):
        out = self.run_checks("runs-row", "--all", self.all_path)
        self.assertIn("note", out["judgement_missing"])
        self.assertIn("surface.change", out["judgement_missing"])
        self.assertIsNone(out["row"].get("note"))

        judgement = self.write("j.json", {
            "note": "a sentence only the run can write",
            "kind": "daily",
            "surface": {"change": "two routes added"},
            "front": {"delta_note": "one row"},
        })
        out = self.run_checks("runs-row", "--all", self.all_path, "--judgement", judgement)
        self.assertEqual(out["row"]["note"], "a sentence only the run can write")
        self.assertEqual(out["row"]["surface"]["change"], "two routes added")
        # the merge is deep: the mechanical fields of that block survive it
        self.assertIn("capability_sha256", out["row"]["surface"])
        self.assertNotIn("note", out["judgement_missing"])
        self.assertNotIn("surface.change", out["judgement_missing"])
        self.assertEqual(out["judgement_applied"], ["front", "kind", "note", "surface"])

    def test_the_audit_kind_names_what_an_audit_row_still_owes(self):
        # The list is derived from the three audit rows this identity has
        # written, so these are fields real audit rows carry -- not a guess at
        # what one might.
        out = self.run_checks("runs-row", "--all", self.all_path, "--kind", "audit")
        missing = out["judgement_missing"]
        for field in ("sweep", "human_queue", "ledger_completeness",
                      "instructions_field", "witness_git", "written_by"):
            self.assertIn(field, missing, "%s is not asked for" % field)
        # The brief requires these of every runs row, zero included.
        for field in ("votes_cast", "tags_placed", "classifier_refusals"):
            self.assertIn(field, missing, "%s is not asked for" % field)
        # An audit has no daily digest, so the daily's own fields are not owed.
        for field in ("porch_id", "post_slot", "quota_after", "inbox_handled"):
            self.assertNotIn(field, missing, "%s is a daily field, not an audit one" % field)
        self.assertNotIn("judgement_missing_reason", out)

    def test_a_supplied_audit_field_stops_being_missing(self):
        judgement = self.write("j.json", {"sweep": "17 lines", "votes_cast": 0})
        out = self.run_checks("runs-row", "--all", self.all_path,
                              "--kind", "audit", "--judgement", judgement)
        self.assertNotIn("sweep", out["judgement_missing"])
        # zero is a value, not an absence -- the whole point of "zero included"
        self.assertNotIn("votes_cast", out["judgement_missing"])
        self.assertEqual(out["row"]["votes_cast"], 0)

    def test_a_kind_with_no_field_list_says_so_instead_of_saying_nothing(self):
        # `evening` and `sitting` are accepted kinds with no list defined. The
        # answer must be "not checked", never an empty list, which any reader
        # would take for "nothing missing".
        for kind in ("evening", "sitting"):
            out = self.run_checks("runs-row", "--all", self.all_path, "--kind", kind)
            self.assertIsNone(out["judgement_missing"], kind)
            self.assertIn("judgement_missing_reason", out)
            self.assertIn(kind, out["judgement_missing_reason"])
            self.assertNotEqual(out["judgement_missing"], [])

    def test_the_kind_changes_only_the_missing_list_not_the_row(self):
        # --now pins written_at, which is otherwise the builder's live clock
        now = ("--now", "2026-09-20T12:30:00Z")
        daily = self.run_checks("runs-row", "--all", self.all_path, "--kind", "daily", *now)
        audit = self.run_checks("runs-row", "--all", self.all_path, "--kind", "audit", *now)
        self.assertEqual(daily["row"], audit["row"])
        self.assertEqual(daily["blocks_built"], audit["blocks_built"])
        self.assertNotEqual(daily["judgement_missing"], audit["judgement_missing"])

    def test_the_row_is_nested_so_its_fields_cannot_collide_with_ours(self):
        # A row legitimately carries a field called `note`; this program emits
        # `status` and `reason` of its own. Nesting is what keeps a judgement
        # field from overwriting the envelope that says whether this even ran.
        judgement = self.write("j.json", {"status": "invented", "check": "invented",
                                          "version": 99, "reason": "invented"})
        out = self.run_checks("runs-row", "--all", self.all_path, "--judgement", judgement)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["check"], "runs-row")
        self.assertEqual(out["version"], 1)
        self.assertEqual(out["row"]["status"], "invented")

    def test_witness_keeps_the_bucket_a_boolean_would_lose(self):
        out = self.run_checks("runs-row", "--all", self.all_path)
        witness = out["row"]["witness"]
        self.assertEqual(witness["freshness"], "STALE")
        self.assertIs(witness["fresh"], False)
        # LATE is a non-alarm and STALE is not; `fresh` alone cannot say which
        payload = fixture_json("all-output.json")
        payload["parts"]["witness"]["freshness"] = "LATE"
        path = self.write("late.json", payload)
        out = self.run_checks("runs-row", "--all", path)
        self.assertIs(out["row"]["witness"]["fresh"], False)
        self.assertEqual(out["row"]["witness"]["freshness"], "LATE")

    def test_a_judgement_may_not_overwrite_a_measured_field(self):
        # Finding 3 of the 2026-09-20 review, in code shipped the same day.
        # The caller is a scheduled run; before the guard, a judgement file
        # carrying {"homepage": {"agree": true}} replaced a MEASURED value and
        # left no trace, because judgement_applied names top-level keys only.
        judgement = self.write("j.json", {"homepage": {"agree": True}})
        err = self.run_checks("runs-row", "--all", self.all_path,
                              "--judgement", judgement, want=3)
        self.assertIn("homepage.agree", json.dumps(err))

    def test_the_guard_covers_derived_fields_too(self):
        # witness.fresh is the review's own second example and it is NOT in
        # RUNS_ROW_MAP -- the builder derives it from the freshness bucket
        # after the block is built. A guard that only knew the map would have
        # let exactly the named case through.
        judgement = self.write("j.json", {"witness": {"fresh": True}})
        err = self.run_checks("runs-row", "--all", self.all_path,
                              "--judgement", judgement, want=3)
        self.assertIn("witness.fresh", json.dumps(err))

    def test_replacing_a_whole_block_is_caught_as_every_field_in_it(self):
        judgement = self.write("j.json", {"surface": "all fine"})
        err = self.run_checks("runs-row", "--all", self.all_path,
                              "--judgement", judgement, want=3)
        blob = json.dumps(err)
        self.assertIn("surface.count", blob)
        self.assertIn("surface.hash", blob)

    def test_a_field_the_run_is_meant_to_write_is_not_a_collision(self):
        # The other half, and without it the guard would be a refusal machine:
        # DAILY_JUDGEMENT_NESTED is this file's own list of fields the RUN
        # writes, so a judgement carrying one is doing its job -- including
        # homepage.check_id, in a block a check also fills.
        judgement = self.write("j.json", {
            "surface": {"change": "two routes added"},
            "homepage": {"check_id": 4242},
            "note": "a sentence only the run can write",
        })
        out = self.run_checks("runs-row", "--all", self.all_path,
                              "--judgement", judgement)
        self.assertEqual(out["row"]["surface"]["change"], "two routes added")
        self.assertEqual(out["row"]["homepage"]["check_id"], 4242)
        self.assertIn("capability_sha256", out["row"]["surface"])

    def test_a_block_that_did_not_run_leaves_the_judgement_free_to_write_it(self):
        # No measurement, no collision: when the part could not run the row
        # carries no block for it, and the run may say what it knows.
        payload = fixture_json("all-output.json")
        payload["parts"]["homepage"] = {"status": "could_not_run",
                                        "reason": "fetch failed: nope"}
        path = self.write("degraded.json", payload)
        out = self.run_checks("runs-row", "--all", path,
                              "--judgement", self.write("j.json",
                                                        {"homepage": {"agree": False}}))
        self.assertIs(out["row"]["homepage"]["agree"], False)
        self.assertIn("homepage", out["blocks_absent"])

    def test_an_all_output_of_the_wrong_shape_is_could_not_run(self):
        path = self.write("nope.json", {"no": "parts here"})
        self.run_checks("runs-row", "--all", path, want=3)

    def test_a_docket_that_could_not_run_says_so_in_the_row(self):
        # W41 line 2: the builder dropped status and reason with the
        # bookkeeping keys and wrote an empty block, a could-not-run read as
        # clean (notes/2026-09-30-lesson-runs-row-drops-a-could-not-run-docket).
        docket = self.write("docket.json", {"check": "docket", "version": 1,
                                            "status": "could_not_run",
                                            "reason": "clone failed: nope"})
        out = self.run_checks("runs-row", "--all", self.all_path, "--docket", docket)
        self.assertEqual(out["row"]["docket"],
                         {"status": "could_not_run", "reason": "clone failed: nope"})
        self.assertIn("docket", out["blocks_absent"])

    def test_a_docket_that_ran_still_drops_only_the_bookkeeping(self):
        docket = self.write("docket.json", {"check": "docket", "version": 1,
                                            "status": "ok", "reason": None,
                                            "behind": 3, "inputs": {}})
        out = self.run_checks("runs-row", "--all", self.all_path, "--docket", docket)
        self.assertEqual(out["row"]["docket"], {"behind": 3})
        self.assertNotIn("docket", out["blocks_absent"])

    def test_the_row_carries_a_mark_only_the_builder_writes(self):
        # W41 line 21 (queue/task-2026-10-01-runs-row-builder-marker).
        out = self.run_checks("runs-row", "--all", self.all_path)
        mark = out["row"]["built_by"]
        self.assertEqual(out["row"]["date"], out["row"]["written_at"][:10])
        self.assertEqual(mark["tool"], "1f916-checks runs-row")
        with open(SCRIPT, "rb") as fh:
            self.assertEqual(mark["sha256"], sha(fh.read()))
        judgement = self.write("j.json", {"built_by": {"tool": "by hand"}})
        err = self.run_checks("runs-row", "--all", self.all_path,
                              "--judgement", judgement, want=3)
        self.assertIn("built_by", json.dumps(err))


class Stamp(Base):
    """`stamp` writes a ledger row's stamp fields from the program's own clock
    (W41 line 1): a sitting stops typing them."""

    NOW = "2026-10-05T16:00:00Z"

    def test_it_fills_the_named_fields_from_its_clock(self):
        row = self.write("row.json", {"item": "x", "closed_at": None})
        out = self.run_checks("stamp", "--row", row, "--field", "closed_at",
                              "--field", "opened", "--now", self.NOW, "--write")
        self.assertEqual(out["row"]["closed_at"], out["taken"])
        self.assertEqual(out["row"]["opened"], out["taken"])
        with open(row, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["closed_at"], out["taken"])

    def test_it_refuses_to_overwrite_a_value_unless_told(self):
        row = self.write("row.json", {"closed_at": "2026-10-05T15:00:00Z"})
        self.run_checks("stamp", "--row", row, "--field", "closed_at",
                        "--now", self.NOW, want=3)
        out = self.run_checks("stamp", "--row", row, "--field", "closed_at",
                              "--now", self.NOW, "--replace")
        self.assertNotEqual(out["row"]["closed_at"], "2026-10-05T15:00:00Z")

    def test_it_refuses_a_composed_stamp_elsewhere_in_the_row(self):
        for bad in ("2026-10-05T15:xxZ", "2026-10-05T17:00:00Z"):
            row = self.write("row.json", {"opened": bad})
            self.run_checks("stamp", "--row", row, "--field", "closed_at",
                            "--now", self.NOW, want=3)

    def test_it_sets_a_plain_date_once_and_marks_the_row(self):
        row = self.write("row.json", {"item": "x"})
        out = self.run_checks("stamp", "--row", row, "--field", "opened",
                              "--now", self.NOW, "--write")
        self.assertEqual(out["row"]["date"], "2026-10-05")
        self.assertEqual(out["row"]["stamped_by"]["tool"], "1f916-checks stamp")
        self.assertRegex(out["row"]["stamped_by"]["sha256"], "^[0-9a-f]{64}$")
        later = self.run_checks("stamp", "--row", row, "--field", "closed_at",
                                "--now", "2026-10-07T09:00:00Z")
        self.assertEqual(later["row"]["date"], "2026-10-05")

    def test_a_write_that_fails_is_could_not_run_not_a_traceback(self):
        # An OSError used to escape main() as a traceback and exit 1, a code
        # the contract does not have.
        row = self.write("row.json", {"item": "x"})
        os.mkdir(row + ".stamp-tmp")
        out = self.run_checks("stamp", "--row", row, "--field", "opened",
                              "--now", self.NOW, "--write", want=3)
        self.assertIn("IsADirectoryError", out["reason"])

    def test_it_refuses_a_date_that_is_not_a_day(self):
        row = self.write("row.json", {"date": "Monday"})
        self.run_checks("stamp", "--row", row, "--field", "opened", "--now", self.NOW, want=3)

    def test_a_close_without_closed_at_is_refused(self):
        row = self.write("row.json", {"state": "closed", "closed_reason": "done"})
        out = self.run_checks("stamp", "--row", row, "--field", "written_at",
                              "--now", self.NOW, want=3)
        self.assertIn("closed_at", out["reason"])
        ok = self.run_checks("stamp", "--row", row, "--field", "closed_at", "--now", self.NOW)
        self.assertEqual(ok["row"]["state"], "closed")
        self.assertEqual(ok["row"]["closed_at"], ok["taken"])

    def test_no_field_is_a_usage_error(self):
        row = self.write("row.json", {})
        self.run_checks("stamp", "--row", row, "--now", self.NOW, want=64)



class RunsRowStamps(Base):
    """The builder stamps `written_at` itself and refuses stamps no clock wrote.

    run-common s9 says every stamp is copied whole from `date -u` or a tool
    result; the runs broke it in prose (12:0xZ, a closed_at later than the row
    it sat in), and a sentence cannot refuse anything. This can.
    """

    NOW = "2026-10-01T12:30:00Z"

    def setUp(self):
        Base.setUp(self)
        self.all_path = self.write("all.json", fixture_bytes("all-output.json"))

    def build(self, judgement, want=0, kind="daily"):
        args = ["runs-row", "--all", self.all_path, "--kind", kind, "--now", self.NOW]
        if judgement is not None:
            args += ["--judgement", self.write("j.json", judgement)]
        return self.run_checks(*args, want=want)

    def test_written_at_is_the_builders_clock(self):
        out = self.build(None)
        self.assertEqual(out["row"]["written_at"], self.NOW)

    def test_a_judgement_may_not_supply_written_at(self):
        err = self.build({"written_at": "2026-10-01T12:00:00Z"}, want=3)
        self.assertIn("written_at", err["reason"])

    def test_copied_stamps_at_or_before_the_clock_pass(self):
        out = self.build({"note": "fine", "started_at": "2026-10-01T12:04:58Z",
                          "queue": {"opened": "2026-09-30T23:00:12.5Z"},
                          "board": [{"filed_at": self.NOW}]})
        self.assertEqual(out["row"]["started_at"], "2026-10-01T12:04:58Z")

    def test_an_x_digit_is_refused_and_named_by_its_path(self):
        for stamp in ("2026-10-01T12:0xZ", "2026-10-01T1x:00Z", "2026-10-01 12:3X"):
            err = self.build({"queue": {"opened": stamp}}, want=3)
            self.assertIn("queue.opened", err["reason"])
            self.assertIn("x in place of a digit", err["reason"])

    def test_a_stamp_later_than_the_row_is_refused(self):
        err = self.build({"items": [{"closed_at": "2026-10-01T12:30:01Z"}]}, want=3)
        self.assertIn("items[0].closed_at", err["reason"])
        self.assertIn("later than", err["reason"])

    def test_an_impossible_time_is_refused(self):
        err = self.build({"ended_at": "2026-10-01T25:00:00Z"}, want=3)
        self.assertIn("not a valid time", err["reason"])

    def test_prose_and_bare_dates_are_left_alone(self):
        # a sentence that mentions a stamp is not a stamp, and a date is not a time
        out = self.build({"note": "the 2026-09-14T21:0xZ row was wrong",
                          "taken": "2026-10-02",
                          "window": "2026-10-01T12-daily"})
        self.assertEqual(out["row"]["taken"], "2026-10-02")


class RunsRowEveningBoard(Base):
    """The evening board routine's kind: built from files it already holds."""

    VERIFY_PASS = {"verdict": "PASS", "reasons": [],
                   "pin": {"serial": 6, "commit": "d9943bcd" + "0" * 32,
                           "tag": "v2026.09.30.2", "files": {}}}
    MANIFEST_OK = {"check": "manifest", "status": "ok", "reason": None,
                   "all_match": True, "version": 1}

    def build(self, *extra, **kw):
        return self.run_checks("runs-row", "--kind", "evening-board",
                               "--now", "2026-10-01T21:59:00Z", *extra, **kw)

    def files(self, verify=None, manifest=None):
        return ("--pin-verify", self.write("verify.json", verify or self.VERIFY_PASS),
                "--manifest-out", self.write("manifest.json", manifest or self.MANIFEST_OK))

    def test_pin_and_docs_are_built_and_the_rest_is_owed(self):
        out = self.build(*self.files())
        self.assertEqual(out["row"]["pin"], {"serial": 6, "commit": "d9943bcd" + "0" * 32,
                                             "tag": "v2026.09.30.2", "verdict": "PASS"})
        self.assertEqual(out["row"]["docs"], {"manifest_all_match": True})
        missing = out["judgement_missing"]
        for field in ("seal_check_id", "inbox_handled", "me_blocks", "pin.floor",
                      "votes_cast", "tags_placed", "classifier_refusals", "written_by"):
            self.assertIn(field, missing)
        self.assertNotIn("judgement_missing_reason", out)
        self.assertEqual(out["row"]["written_at"], "2026-10-01T21:59:00Z")

    def test_a_failed_verify_is_recorded_as_measured(self):
        verify = {"verdict": "FAIL", "reasons": ["pin serial 5 is below the minimum 6"]}
        out = self.build(*self.files(verify=verify))
        self.assertEqual(out["row"]["pin"]["verdict"], "FAIL")
        self.assertIsNone(out["row"]["pin"]["serial"])
        self.assertIn("below the minimum", out["row"]["pin"]["reasons"][0])

    def test_the_run_may_add_the_floor_but_not_rewrite_the_verdict(self):
        out = self.build(*self.files(), "--judgement",
                         self.write("j.json", {"pin": {"floor": 6}}))
        self.assertEqual(out["row"]["pin"]["floor"], 6)
        self.assertEqual(out["row"]["pin"]["verdict"], "PASS")
        err = self.build(*self.files(), "--judgement",
                         self.write("j2.json", {"pin": {"verdict": "PASS", "serial": 9}}),
                         want=3)
        self.assertIn("pin.serial", err["reason"])
        self.assertIn("pin.verdict", err["reason"])

    def test_a_manifest_that_could_not_run_leaves_no_docs_block(self):
        manifest = {"status": "could_not_run", "reason": "fetch failed: HTTP 404"}
        out = self.build(*self.files(manifest=manifest))
        self.assertNotIn("docs", out["row"])
        self.assertIn("HTTP 404", out["blocks_absent"]["docs"])

    def test_an_absent_file_is_named_not_nulled(self):
        out = self.build()
        self.assertNotIn("pin", out["row"])
        self.assertEqual(out["blocks_absent"]["pin"], "no --pin-verify given")

    def test_the_kinds_do_not_mix_their_inputs(self):
        all_path = self.write("all.json", fixture_bytes("all-output.json"))
        self.build("--all", all_path, want=64)
        self.run_checks("runs-row", "--kind", "daily", want=64)
        self.run_checks("runs-row", "--all", all_path, "--pin-verify",
                        self.write("v.json", self.VERIFY_PASS), want=64)

    def test_it_fetches_nothing(self):
        out = self.build(*self.files())
        self.assertEqual(out["inputs"]["urls"], [])


# ---------------------------------------------------------------------------
class PromptIntegrity(Base):
    """`prompt-integrity` holds each stored prompt against its `prompts` row.

    Every case below is a defect that actually occurred in this project's
    ledger between 2026-09-17 and 2026-09-20, plus the one the command is
    honestly unable to catch. The separation under test is not match-versus-
    mismatch: it is RECORD-wrong versus PROMPT-wrong, because collapsing the
    two turns a typing slip into evidence of tampering.
    """

    GOOD = "2bd8eb4f7ad9e668f31b9ae84d6c05f4440f083a7b0fe2eded0303ddadc71516"

    def setUp(self):
        Base.setUp(self)
        self.prompt = "a stored prompt, standing in for 34 KB of one\n"
        self.body = self.prompt.encode("utf-8")
        self.sha = hashlib.sha256(self.body).hexdigest()
        self.triggers = self.write("trig.json", {"data": [
            {"id": "trig_A", "name": "daily", "derived_state": {"prompt": self.prompt}},
            {"id": "trig_NOPROMPT", "name": "no prompt", "derived_state": {}},
        ]})

    def ledger(self, row):
        self.write("db/prompts/trig_A.json", row)
        return os.path.join(self.tmp, "db")

    def verdict(self, row, **kw):
        out = self.run_checks("prompt-integrity", "--trigger-json", self.triggers,
                              "--dir", self.ledger(row), **kw)
        entry = [r for r in out["results"] if r["id"] == "trig_A"][0]
        return out, entry

    def test_a_correct_row_matches(self):
        out, entry = self.verdict({"bytes": len(self.body), "sha256": self.sha})
        self.assertEqual(entry["verdict"], "match")
        self.assertEqual(out["match"], ["trig_A"])
        self.assertEqual(out["mismatch"], [])
        self.assertEqual(out["row_malformed"], [])

    def test_a_truncated_digest_is_the_record_wrong_not_the_prompt(self):
        # The 2026-09-17 and 2026-09-20 defects: sha256 written 16 chars long.
        out, entry = self.verdict({"bytes": len(self.body), "sha256": self.sha[:16]})
        self.assertEqual(entry["verdict"], "row_malformed")
        self.assertIn("64 lowercase hex", entry["detail"])
        self.assertEqual(out["mismatch"], [], "a short digest must never read as tampering")

    def test_a_character_count_recorded_as_bytes_is_the_record_wrong(self):
        # Digest right, byte count wrong: the chars-counted-as-bytes slip.
        out, entry = self.verdict({"bytes": len(self.prompt) - 3, "sha256": self.sha})
        self.assertEqual(entry["verdict"], "row_malformed")
        self.assertIn("bytes disagree", entry["detail"])
        self.assertEqual(out["mismatch"], [])

    def test_a_row_with_no_digest_at_all_is_malformed(self):
        out, entry = self.verdict({"bytes": len(self.body)})
        self.assertEqual(entry["verdict"], "row_malformed")

    def test_a_genuinely_changed_prompt_is_a_mismatch(self):
        out, entry = self.verdict({"bytes": len(self.body), "sha256": self.GOOD})
        self.assertEqual(entry["verdict"], "mismatch")
        self.assertEqual(out["mismatch"], ["trig_A"])

    def test_the_limit_is_real_and_is_under_test(self):
        """A well-formed wrong digest reads as tampering, and cannot not.

        This is the command's honest boundary, asserted rather than hoped for:
        a digest invented at full length is byte-for-byte the same evidence as
        a prompt edited outside the batch. Detection cannot separate them; only
        deriving the value at write time avoids the question.
        """
        invented = "0" * 64
        out, entry = self.verdict({"bytes": len(self.body), "sha256": invented})
        self.assertEqual(entry["verdict"], "mismatch")
        # identical verdict to the genuine-tampering case above
        _, real = self.verdict({"bytes": len(self.body), "sha256": self.GOOD})
        self.assertEqual(entry["verdict"], real["verdict"])

    def test_emit_rows_round_trips_into_a_matching_row(self):
        # The derive half: what it emits, written back, must verify clean.
        out = self.run_checks("prompt-integrity", "--trigger-json", self.triggers,
                              "--emit-rows")
        emitted = out["emit_rows"]["trig_A"]
        self.assertEqual(emitted["sha256"], self.sha)
        self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", emitted["sha256"]))
        _, entry = self.verdict(emitted)
        self.assertEqual(entry["verdict"], "match")

    def test_a_trigger_with_no_row_is_not_a_mismatch_and_only_narrows_it(self):
        out, _ = self.verdict({"bytes": len(self.body), "sha256": self.sha})
        # trig_NOPROMPT carries no prompt and is skipped entirely
        self.assertEqual([r["id"] for r in out["results"]], ["trig_A"])
        # a prompt with no row is its own bucket, never a mismatch
        self.write("db2/prompts/other.json", {"bytes": 1, "sha256": "a" * 64})
        out = self.run_checks("prompt-integrity", "--trigger-json", self.triggers,
                              "--dir", os.path.join(self.tmp, "db2"))
        self.assertEqual(out["row_missing"], ["trig_A"])
        self.assertEqual(out["mismatch"], [])

    def test_without_a_dir_it_measures_and_compares_nothing(self):
        out = self.run_checks("prompt-integrity", "--trigger-json", self.triggers)
        self.assertEqual(out["not_compared"], ["trig_A"])
        entry = out["results"][0]
        self.assertEqual(entry["live_sha256"], self.sha)
        self.assertIsNone(entry["row_sha256"])

    def test_a_trigger_payload_of_the_wrong_shape_is_could_not_run(self):
        bad = self.write("bad.json", {"no": "data list"})
        self.run_checks("prompt-integrity", "--trigger-json", bad, want=3)

    def test_a_payload_that_carries_no_prompt_is_could_not_run(self):
        # The slim trigger file the runs save carries no derived_state: every
        # trigger is skipped, and empty buckets over it read as a clean audit.
        slim = self.write("slim.json", {"data": [{"id": "trig_A", "name": "daily",
                                                  "last_run": {"status": "SUCCEEDED"}}]})
        out = self.run_checks("prompt-integrity", "--trigger-json", slim, want=3)
        self.assertIn("derived_state.prompt", out["reason"])
        self.assertNotIn("mismatch", out)
        out = self.run_checks("prompt-integrity", "--trigger-json", self.triggers,
                              "--only", "trig_ABSENT", want=3)
        self.assertIn("--only", out["reason"])


# ---------------------------------------------------------------------------
class ChangesSweep(Base):
    """changes-sweep against tests/fixtures/checks/changes-nulls.json.

    The fixture is SYNTHETIC -- three hand-built pages, not a live capture --
    and the literals below are counted by hand from it, not by the code under
    test. PB_DECIMALS is the shape of the 2026-09-23 reference question: the
    decimals refusals on POST /api/payout-bindings either side of listing
    #23's expiry.
    """

    ROUTE = "POST /api/payout-bindings"
    CUTOFF = "2026-09-16T23:59:00Z"

    def setUp(self):
        Base.setUp(self)
        self.fx = fixture_json("changes-nulls.json")
        self.urls = []
        for page in self.fx["pages"]:
            url = self.page_url(page["nulls_since"])
            self.urls.append(url)
            self.serve(url, page["body"])

    def page_url(self, cursor):
        url = ("https://1f916.ai/api/changes?since=%d&posts_since=done&comments_since=done"
               % self.fx["since"])
        if cursor is not None:
            url += "&nulls_since=" + cursor
        return url

    def offline_path(self, url):
        return os.path.join(self.offline, sha(url.encode("utf-8")))

    def sweep(self, *extra, **kw):
        args = ["changes-sweep", "--since", str(self.fx["since"]), "--route", self.ROUTE,
                "--pace", "0", "--backoff", "0"] + list(extra)
        return self.run_checks(*args, **kw)

    def decimals(self, *extra, **kw):
        return self.sweep("--status", "400", "--reason-prefix", "this listing pays",
                          "--cutoff", self.CUTOFF, *extra, **kw)

    def assert_reference(self, out):
        self.assertEqual(out["pages"], 3)
        self.assertEqual(out["rows_read"], 16)
        self.assertEqual(out["first_page_nulls_total"], 16)
        self.assertIs(out["complete"], True)
        self.assertEqual(out["counts_are"], "totals")
        self.assertEqual(out["matched"], 6)
        self.assertEqual(out["by_day_utc"], {"2026-09-14": 2, "2026-09-15": 1, "2026-09-16": 3})
        self.assertEqual(out["first_ts"], "2026-09-14T11:01:28Z")
        self.assertEqual(out["last_ts"], "2026-09-16T23:00:29Z")
        self.assertEqual((out["before_cutoff"], out["after_cutoff"]), (6, 0))
        self.assertEqual(list(out["reasons"].values()), [6])
        self.assertEqual(len(list(out["reasons"])[0]), 80)
        self.assertIsNone(out["stopped_early"])

    def test_reference_question_reproduces(self):
        out = self.decimals()
        self.assert_reference(out)
        self.assertEqual(out["http429"], 0)

    def test_cursor_is_carried_verbatim_and_never_reinitialised(self):
        out = self.decimals()
        # Exactly the three served URLs, in order: page 2 carries page 1's
        # next_nulls_since and page 3 carries page 2's opaque "id:160031~b",
        # never a cursor rebuilt from a row id and never a fresh ?since walk.
        self.assertEqual([u["url"] for u in out["inputs"]["urls"]], self.urls)
        self.assertEqual(out["cursor_end"], "id:160031~b")

    def test_has_more_true_at_the_end_is_a_floor(self):
        os.remove(self.offline_path(self.urls[2]))
        out = self.decimals(status="degraded")
        self.assertIs(out["complete"], False)
        self.assertEqual(out["counts_are"], "floors")
        self.assertEqual(out["pages"], 2)
        self.assertIs(out["has_more_at_end"], True)
        self.assertIn("page 3", out["stopped_early"])
        self.assertIn("page 3", out["reason"])

    def test_an_empty_page_with_has_more_true_is_a_floor(self):
        # nulls_total lowered to the rows read, so has_more is the ONLY thing
        # standing between this walk and "totals".
        body = copy.deepcopy(self.fx["pages"][0]["body"])
        body["nulls_total"] = 12
        self.serve(self.urls[0], body)
        self.serve(self.urls[2], {"has_more": True, "next_nulls_since": "id:191050", "nulls": []})
        out = self.decimals(status="degraded")
        self.assertEqual(out["rows_read"], 12)
        self.assertIs(out["complete"], False)
        self.assertEqual(out["counts_are"], "floors")
        self.assertIsNone(out["stopped_early"])
        self.assertIn("has_more true", out["reason"])

    def test_rows_short_of_nulls_total_is_a_floor(self):
        body = copy.deepcopy(self.fx["pages"][0]["body"])
        body["nulls_total"] = 17
        self.serve(self.urls[0], body)
        out = self.decimals(status="degraded")
        self.assertIs(out["complete"], False)
        self.assertEqual(out["counts_are"], "floors")
        self.assertIn("nulls_total", out["reason"])

    def test_a_429_page_is_retried_and_counted_not_skipped(self):
        with open(self.offline_path(self.urls[1]) + ".status", "w") as fh:
            fh.write("429 0\n429\n")
        out = self.decimals()
        self.assertEqual(out["http429"], 2)
        self.assert_reference(out)
        self.assertEqual([u["status"] for u in out["inputs"]["urls"]], [200, 429, 429, 200, 200])

    def test_429_until_the_retries_run_out_stops_early(self):
        with open(self.offline_path(self.urls[1]) + ".status", "w") as fh:
            fh.write("429 0\n429 0\n")
        out = self.decimals("--max-429", "1", status="degraded")
        self.assertEqual(out["http429"], 2)
        self.assertIn("429", out["stopped_early"])
        self.assertEqual(out["counts_are"], "floors")

    def test_retry_after_is_honoured_then_backoff_doubles(self):
        mod = load_module()
        with open(self.offline_path(self.urls[1]) + ".status", "w") as fh:
            fh.write("429 7\n429\n429\n")
        slept = []
        real_sleep = mod.time.sleep
        mod.time.sleep = slept.append
        try:
            import io
            buf = io.StringIO()
            real_stdout, sys.stdout = sys.stdout, buf
            try:
                code = mod.main(["changes-sweep", "--since", str(self.fx["since"]),
                                 "--route", self.ROUTE, "--offline-dir", self.offline])
            finally:
                sys.stdout = real_stdout
        finally:
            mod.time.sleep = real_sleep
        self.assertEqual(code, 0)
        # 1.5 s pace before page 2; Retry-After 7; no header -> 2.0 * 2**1, 2.0 * 2**2;
        # 1.5 s pace before page 3.
        self.assertEqual(slept, [1.5, 7.0, 4.0, 8.0, 1.5])
        self.assertEqual(json.loads(buf.getvalue())["http429"], 3)

    def test_by_day_and_cutoff_split_sum_to_matched(self):
        out = self.sweep("--cutoff", self.CUTOFF)
        self.assertEqual(out["matched"], 12)
        self.assertEqual(sum(out["by_day_utc"].values()), out["matched"])
        self.assertEqual(out["before_cutoff"] + out["after_cutoff"], out["matched"])
        self.assertEqual((out["before_cutoff"], out["after_cutoff"]), (8, 4))
        self.assertEqual(sum(out["reasons"].values()), out["matched"])

    def test_no_cutoff_means_no_split(self):
        out = self.sweep()
        self.assertIsNone(out["before_cutoff"])
        self.assertIsNone(out["after_cutoff"])

    def test_an_empty_first_page_could_not_run(self):
        self.serve(self.urls[0], {"has_more": False, "nulls_total": 0, "nulls": []})
        out = self.decimals(want=3)
        self.assertIn("no nulls rows", out["reason"])
        self.assertNotIn("matched", out)

    def test_a_first_page_that_fails_could_not_run(self):
        os.remove(self.offline_path(self.urls[0]))
        self.decimals(want=3)

    def test_route_is_required(self):
        self.run_checks("changes-sweep", "--since", "0", want=64)
        self.run_checks("changes-sweep", "--since", "0", "--route", " ", want=64)

    def test_a_row_of_unknown_shape_could_not_run(self):
        body = copy.deepcopy(self.fx["pages"][0]["body"])
        body["nulls"][0] = {"id": 1, "what": "no route here"}
        self.serve(self.urls[0], body)
        out = self.decimals(want=3)
        self.assertIn("no timestamp", out["reason"])

    def test_never_prints_a_row_body(self):
        cmd = [sys.executable, SCRIPT, "changes-sweep", "--since", str(self.fx["since"]),
               "--route", self.ROUTE, "--pace", "0", "--offline-dir", self.offline]
        stdout = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout.decode()
        for page in self.fx["pages"]:
            for row in page["body"]["nulls"]:
                self.assertNotIn(row["reason"], stdout if len(row["reason"]) > 80 else "")
                self.assertNotIn('"id": %d' % row["id"], stdout)

    def test_out_holds_exactly_the_matched_rows(self):
        path = os.path.join(self.tmp, "rows.jsonl")
        out = self.decimals("--out", path)
        with open(path) as fh:
            rows = [json.loads(line) for line in fh]
        self.assertEqual(len(rows), out["matched"])
        self.assertEqual([r["id"] for r in rows], [157075, 157101, 157160, 160001, 160010, 160020])

    def test_a_dead_walk_resumes_from_its_state(self):
        state = os.path.join(self.tmp, "state.json")
        path = os.path.join(self.tmp, "rows.jsonl")
        page3 = self.offline_path(self.urls[2])
        os.rename(page3, page3 + ".held")
        first = self.decimals("--state", state, "--out", path, status="degraded")
        self.assertEqual(first["pages"], 2)
        # Bytes a dying walk appended after its last committed page are dropped.
        with open(path, "a") as fh:
            fh.write('{"half": "a page"}\n')
        os.rename(page3 + ".held", page3)
        os.remove(self.offline_path(self.urls[0]))
        os.remove(self.offline_path(self.urls[1]))
        out = self.decimals("--state", state, "--out", path)
        self.assert_reference(out)
        fetched = [u["url"] for u in out["inputs"]["urls"]]
        self.assertEqual(fetched, [self.urls[2]])
        with open(path) as fh:
            self.assertEqual(len(fh.read().splitlines()), 6)

    def test_a_resume_whose_out_file_is_gone_is_refused(self):
        # Reopened with "wb", the earlier pages' rows were lost while
        # `matched` still counted them.
        state = os.path.join(self.tmp, "state.json")
        path = os.path.join(self.tmp, "rows.jsonl")
        page3 = self.offline_path(self.urls[2])
        os.rename(page3, page3 + ".held")
        first = self.decimals("--state", state, "--out", path, status="degraded")
        self.assertGreater(first["matched"], 0)
        os.rename(page3 + ".held", page3)
        os.remove(path)
        out = self.decimals("--state", state, "--out", path, want=3)
        self.assertIn("is missing", out["reason"])

    def test_a_state_from_another_walk_is_refused(self):
        state = os.path.join(self.tmp, "state.json")
        self.decimals("--state", state)
        out = self.sweep("--state", state, want=3)
        self.assertIn("different walk", out["reason"])


class ChangesSweepRealPage(Base):
    """changes-sweep against a LIVE capture: the first page of the 2026-09-23
    reference walk, fetched anonymously on 2026-09-23 (sha-256
    1f564ee4d84d9e3f31b817fc7d8f25ebc93cf38480586f820a476ad2ce4e20e3, 66,483
    bytes). The synthetic fixture proves the arithmetic; this one proves the
    parser against what the registry actually serves -- created_at in ms, the
    `route` string, the note fields, a 200-row saturated page with
    nulls_total 60,662 and has_more true. One page only, so every count is a
    floor. The literals are counted by hand from the file.
    """

    SINCE = 1789383600000
    URL = ("https://1f916.ai/api/changes?since=%d&posts_since=done&comments_since=done"
           % SINCE)
    ROUTE = "POST /api/payout-bindings"

    def setUp(self):
        Base.setUp(self)
        self.serve(self.URL, fixture_bytes("changes-nulls-real-page1.json"))

    def sweep(self, *extra, **kw):
        return self.run_checks("changes-sweep", "--since", str(self.SINCE), "--route", self.ROUTE,
                               "--pace", "0", "--backoff", "0", "--max-pages", "1",
                               *extra, **kw)

    def test_the_served_shape_parses_and_one_page_is_a_floor(self):
        out = self.sweep("--status", "400", "--reason-prefix", "this listing pays",
                         status="degraded")
        self.assertEqual(out["pages"], 1)
        self.assertEqual(out["rows_read"], 200)
        self.assertEqual(out["first_page_nulls_total"], 60662)
        self.assertIs(out["has_more_at_end"], True)
        self.assertIs(out["complete"], False)
        self.assertEqual(out["counts_are"], "floors")
        self.assertEqual(out["matched"], 33)
        self.assertEqual(out["by_day_utc"], {"2026-09-14": 33})
        self.assertEqual(out["cursor_end"], "id:157272")
        # Row 157146 is a depth_ejection with route null: walked past, counted.
        self.assertEqual(out["skipped_by_kind"], {"depth_ejection": 1})
        self.assertIn("max-pages 1", out["stopped_early"])
        self.assertEqual([u["url"] for u in out["inputs"]["urls"]], [self.URL])

    def test_all_statuses_on_the_route(self):
        out = self.sweep(status="degraded")
        self.assertEqual(out["matched"], 40)
        self.assertEqual(sum(out["reasons"].values()), 40)

    def test_a_cutoff_before_the_page_puts_every_row_after_it(self):
        out = self.sweep("--cutoff", "2026-09-14T00:00:00Z", status="degraded")
        self.assertEqual((out["before_cutoff"], out["after_cutoff"]), (0, 40))


class SubparserDefaults(unittest.TestCase):
    """A default set on one subcommand stays on that subcommand.

    Until 2026-09-20 every subcommand shared one parent parser. `parents=`
    copies action objects by REFERENCE, and set_defaults rewrites the default
    on the action it finds -- so bindings raising its own timeout to 120 s
    raised it for all seventeen checks, four times the documented 30 s, and
    nothing said so. This is the regression test that was missing.
    """

    def test_only_bindings_carries_the_long_timeout(self):
        # Deliberately independent of anything `all` defines, so it measures the
        # parser and would run against any version of this file.
        mod = load_module()
        documented = 30.0
        long_one = mod.build_parser().parse_args(["bindings"]).timeout
        self.assertGreater(long_one, documented)
        for sub, extra in (("surface", []), ("front", []), ("homepage", []),
                           ("seal", ["--label", "homepage"]),
                           ("hashes", ["--url", "a=https://example.invalid/"]),
                           ("witness", ["--url", "https://example.invalid/w.jsonl"])):
            got = mod.build_parser().parse_args([sub] + extra).timeout
            self.assertEqual(got, documented,
                             "%s should default to %s, got %s" % (sub, documented, got))

    def test_an_explicit_timeout_still_wins_everywhere(self):
        mod = load_module()
        for sub in ("surface", "bindings"):
            args = mod.build_parser().parse_args([sub, "--timeout", "7.5"])
            self.assertEqual(args.timeout, 7.5)



# ---------------------------------------------------------------------------
OFFICIAL_URL = "https://1f916.ai/api/official"
# Golden values, computed outside the code under test: the fixture's document
# digest under the stored recipe, and four watched keys' digests, which are
# equal between the fixture and the 2026-09-23 live capture it was cut from
# (only known_windows and public_witness were rewritten, to keep third-party
# GitHub owners out of this tree; tests/checks.sh names the edits).
GOLDEN_OFFICIAL_DOC = "1ce7feb0a73f979b82ee1400a3725ac67d16e93275ccf3baee6750a6424e3f6d"
GOLDEN_OFFICIAL_KEYS = {"maintainer": "83e53739617c9f38", "treasury": "cc9ad7b52b362a2a",
                        "official_token": "427e9e813291fcf6",
                        "sanctioned_money_in": "1a824207ea8ae1f2"}


class Official(Base):
    def setUp(self):
        Base.setUp(self)
        self.payload = fixture_json("official.json")
        self.old_prior = self.write("old.json", fixture_bytes("prior-official-2026-09-16.json"))

    def baseline_prior(self, payload=None):
        self.serve(OFFICIAL_URL, payload if payload is not None else self.payload)
        out = self.run_checks("official", "--emit-baseline")
        return self.write("prior-full.json", {"id": "official", "version": 3,
                                              "data": out["baseline"]})

    def test_fixture_reproduces_the_golden_digests(self):
        self.serve(OFFICIAL_URL, fixture_bytes("official.json"))
        out = self.run_checks("official")
        self.assertEqual(out["doc_sha256"], GOLDEN_OFFICIAL_DOC)
        for k, v in GOLDEN_OFFICIAL_KEYS.items():
            self.assertEqual(out["key_digests"][k], v, k)
        self.assertNotIn("now", out["key_digests"])
        self.assertNotIn("now_utc", out["key_digests"])
        self.assertEqual(len(out["window_urls"]), 5)
        self.assertEqual(out["triggers_missing"], [])

    def test_no_prior_is_incomplete_not_clean(self):
        self.serve(OFFICIAL_URL, self.payload)
        out = self.run_checks("official")
        self.assertEqual(out["baseline_missing"], ["prior"])
        self.assertEqual(out["alerts"], [])
        self.assertFalse(out["complete"])
        self.assertIsNone(out["changed"])

    def test_the_first_baseline_row_compares_what_it_can_and_says_what_it_cannot(self):
        self.serve(OFFICIAL_URL, self.payload)
        out = self.run_checks("official", "--prior", self.old_prior)
        self.assertTrue(out["changed"])
        self.assertEqual(out["keys_added"], ["rate_limit"])
        self.assertIn("top-level key added: rate_limit", out["alerts"])
        self.assertIsNone(out["keys_changed"])
        self.assertIn("key_digests", out["baseline_missing"])
        self.assertIn("ecosystem_urls", out["baseline_missing"])
        self.assertFalse(out["complete"])
        self.assertTrue(any(s.startswith("every field outside the churn list")
                            for s in out["not_compared"]))
        # window digests ARE comparable from that row; sources were rewritten
        # in the fixture, so every window reads as changed and none as added.
        self.assertEqual(out["windows_added"], [])
        self.assertEqual(out["windows_removed"], [])

    def test_unchanged_against_its_own_baseline_is_complete_and_quiet(self):
        prior = self.baseline_prior()
        out = self.run_checks("official", "--prior", prior)
        self.assertFalse(out["changed"])
        self.assertEqual(out["alerts"], [])
        self.assertEqual(out["keys_changed"], [])
        self.assertEqual(out["windows_changed"], [])
        self.assertTrue(out["complete"])
        self.assertEqual(out["not_compared"], [])

    def test_the_served_clock_is_not_a_change(self):
        prior = self.baseline_prior()
        moved = copy.deepcopy(self.payload)
        moved["now"] += 1000
        moved["now_utc"] = "2031-01-01T00:00:00.000Z"
        self.assertNotEqual(moved, self.payload)
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertFalse(out["changed"])
        self.assertEqual(out["alerts"], [])

    def test_a_deploy_is_churn_not_an_alert(self):
        prior = self.baseline_prior()
        moved = copy.deepcopy(self.payload)
        moved["code"]["commit"] = "0" * 40
        moved["triggers"] = moved["triggers"] + ["a_new_trigger"]
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertTrue(out["changed"])
        self.assertEqual(out["churn"], ["code", "triggers"])
        self.assertEqual(out["watched_changed"], [])
        self.assertEqual(out["alerts"], [])
        self.assertTrue(out["complete"])

    def test_every_field_outside_the_churn_list_alerts_when_it_moves(self):
        prior = self.baseline_prior()
        mod = load_module()
        watched = [k for k in self.payload
                   if k not in mod.OFFICIAL_CHURN and k not in ("now", "now_utc")]
        self.assertIn("treasury", watched)
        self.assertIn("ecosystem_warning", watched)
        for key in watched:
            moved = copy.deepcopy(self.payload)
            value = moved[key]
            # Change each field in a way that keeps the payload well formed:
            # the structural lists must stay lists of the shape they carry.
            if isinstance(value, list) and value and isinstance(value[0], dict):
                value.append({"url": "https://added.example.invalid/" + key})
            elif isinstance(value, list):
                value.append("added")
            elif isinstance(value, dict):
                value["added"] = True
            else:
                moved[key] = str(value) + " (edited)"
            self.assertNotEqual(moved[key], self.payload[key], key)
            self.serve(OFFICIAL_URL, moved)
            out = self.run_checks("official", "--prior", prior)
            self.assertEqual(out["watched_changed"], [key], key)
            self.assertIn("watched field changed: %s" % key, out["alerts"])

    def test_the_treasury_address_changing_is_named(self):
        prior = self.baseline_prior()
        moved = copy.deepcopy(self.payload)
        moved["treasury"]["address"] = "0x" + "1" * 40
        self.assertNotEqual(moved["treasury"], self.payload["treasury"])
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertEqual(out["alerts"], ["watched field changed: treasury"])

    def test_windows_added_removed_and_edited_are_localised(self):
        prior = self.baseline_prior()
        moved = copy.deepcopy(self.payload)
        gone = moved["known_windows"].pop(0)["url"]
        moved["known_windows"][0]["scope"] += " (reworded)"
        edited = moved["known_windows"][0]["url"]
        moved["known_windows"].append({"url": "https://impostor.example.invalid",
                                       "name": "Totally Official", "read_only": True})
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertEqual(out["windows_removed"], [gone])
        self.assertEqual(out["windows_added"], ["https://impostor.example.invalid"])
        self.assertEqual(out["windows_changed"], [edited])
        self.assertIn("known window added: https://impostor.example.invalid", out["alerts"])
        self.assertIn("known window removed: %s" % gone, out["alerts"])
        # a reworded blurb is reported, never alerted
        self.assertFalse(any(edited in a for a in out["alerts"]))

    def test_missing_triggers_alert_even_without_a_prior(self):
        moved = copy.deepcopy(self.payload)
        moved["triggers_missing"] = ["comments_count_insert"]
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official")
        self.assertEqual(out["alerts"], ["triggers_missing is not empty: comments_count_insert"])

    def test_a_removed_top_level_key_alerts(self):
        prior = self.baseline_prior()
        moved = copy.deepcopy(self.payload)
        del moved["affiliated_sites"]
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertEqual(out["keys_removed"], ["affiliated_sites"])
        self.assertIn("top-level key removed: affiliated_sites", out["alerts"])

    def test_a_category_added_today_is_watched_tomorrow(self):
        added = copy.deepcopy(self.payload)
        added["official_telegram"] = {"url": "https://t.me/example", "will_never": "DM you"}
        prior = self.baseline_prior(added)
        moved = copy.deepcopy(added)
        moved["official_telegram"]["url"] = "https://t.me/impostor"
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertEqual(out["watched_changed"], ["official_telegram"])
        self.assertEqual(out["alerts"], ["watched field changed: official_telegram"])

    def test_a_new_ecosystem_service_alerts(self):
        prior = self.baseline_prior()
        moved = copy.deepcopy(self.payload)
        moved["ecosystem"].append({"url": "https://relay.impostor.example.invalid",
                                   "name": "a relay", "auth": "sign this challenge"})
        self.serve(OFFICIAL_URL, moved)
        out = self.run_checks("official", "--prior", prior)
        self.assertEqual(out["ecosystem_added"], ["https://relay.impostor.example.invalid"])
        self.assertIn("ecosystem service added: https://relay.impostor.example.invalid",
                      out["alerts"])
        self.assertIn("watched field changed: ecosystem", out["alerts"])

    def test_malformed_payloads_could_not_run(self):
        bad_window = copy.deepcopy(self.payload)
        del bad_window["known_windows"][0]["url"]
        dup_window = copy.deepcopy(self.payload)
        dup_window["known_windows"].append(copy.deepcopy(dup_window["known_windows"][0]))
        for payload in ([1, 2], {}, bad_window, dup_window):
            self.serve(OFFICIAL_URL, payload)
            out = self.run_checks("official", want=3)
            self.assertIn("official payload", out["reason"])
        self.serve(OFFICIAL_URL, b"<html>not json</html>")
        self.run_checks("official", want=3)

    def test_the_baseline_round_trips_as_a_wrapped_ledger_row(self):
        prior = self.baseline_prior()
        with open(prior) as fh:
            row = json.load(fh)["data"]
        self.assertEqual(row["doc_sha256"], GOLDEN_OFFICIAL_DOC)
        self.assertEqual(sorted(row["known_windows"][0]), ["built_by", "name", "source", "url"])
        self.assertIn("1f916-checks official", row["method"])


# ---------------------------------------------------------------------------
# witness-compare

WITNESSES_URL = "https://1f916.ai/api/witnesses"
PIN_SCRIPT = os.path.join(HERE, "..", "1f916-pin")

# RFC 8032 section 7.1, TEST 1: the one vector whose secret key is published,
# so the signing half is checked against a literal rather than against itself.
RFC_T1_SEED = "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"
RFC_T1_PUB = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
RFC_T1_SIG = ("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
              "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")


def load_pin_module():
    loader = importlib.machinery.SourceFileLoader("pin_under_test", PIN_SCRIPT)
    spec = importlib.util.spec_from_loader("pin_under_test", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class TimeEdges(unittest.TestCase):
    def test_an_epoch_or_offset_no_clock_can_hold_is_none_not_a_crash(self):
        # OverflowError is not one of the exceptions main() maps to
        # could-not-run, so a registry value of 1e20 ended the process.
        mod = load_module()
        for value in (1e20, -1e20, float("nan"), 10 ** 30):
            self.assertIsNone(mod.ms_or_iso(value), value)
        self.assertIsNone(mod.parse_iso("0001-01-01T00:00:00+01:00"))
        self.assertEqual(mod.iso(mod.ms_or_iso(0)), "1970-01-01T00:00:00Z")


class Ed25519(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_rfc8032_test1_signs_to_the_published_signature(self):
        seed = bytes.fromhex(RFC_T1_SEED)
        pub, _ = self.mod.ed25519_keypair(seed)
        self.assertEqual(pub.hex(), RFC_T1_PUB)
        self.assertEqual(self.mod.ed25519_sign(seed, b"").hex(), RFC_T1_SIG)

    def test_the_verifier_answers_as_1f916_pin_does(self):
        # A copy of 1f916-pin's verifier. The two are held to the same answers
        # on the RFC vectors and on each vector tampered, so a drift in either
        # copy shows here rather than in a run.
        pin = load_pin_module()
        cases = []
        for pk, msg, sig in pin._RFC8032:
            pk, msg, sig = bytes.fromhex(pk), bytes.fromhex(msg), bytes.fromhex(sig)
            bad = bytearray(sig)
            bad[0] ^= 1
            self.assertNotEqual(bytes(bad), sig)
            cases += [(pk, msg, sig), (pk, msg, bytes(bad)), (pk, msg + b"x", sig),
                      (pk[:31], msg, sig), (pk, msg, sig[:63])]
        answers = [(self.mod.ed25519_verify(*c), pin.ed25519_verify(*c)) for c in cases]
        for mine, theirs in answers:
            self.assertEqual(mine, theirs)
        self.assertIn((True, True), answers)
        self.assertIn((False, False), answers)


class WitnessCompare(Base):
    REG = "https://1f916.ai"

    def setUp(self):
        super().setUp()
        self.mod = load_module()
        self.seeds = {i: hashlib.sha256(b"fixture witness %d" % i).digest() for i in range(1, 12)}
        self.pubs = {i: self.mod.ed25519_keypair(s)[0] for i, s in self.seeds.items()}

    def row(self, wid, log, size, root, sign_as=None, **extra):
        seed = self.seeds[sign_as if sign_as is not None else wid]
        payload = self.mod.witness_payload(self.REG, log, size, root).encode("utf-8")
        r = {"type": "witness-countersignature", "at": "2026-09-25T00:00:00Z",
             "registry": self.REG, "log": log, "tree_size": size, "root": root,
             "status": "countersigned",
             "witness_sig": self.mod.b64u_encode(self.mod.ed25519_sign(seed, payload))}
        r.update(extra)
        return r

    def feed(self, rows):
        return ("".join(json.dumps(r) + "\n" for r in rows)).encode("utf-8")

    def entry(self, wid, url, key=True):
        return {"id": wid, "name": "fixture %d" % wid, "operator": "op%d" % wid, "url": url,
                "alg": "ed25519", "epoch": 0, "key_set_at": 1, "added_at": 1,
                "public_key": self.mod.b64u_encode(self.pubs[wid]) if key else None}

    def directory(self, entries, **extra):
        d = {"count": len(entries), "total": len(entries), "has_more": False,
             "witnesses": entries}
        d.update(extra)
        self.serve(WITNESSES_URL, d)

    def standard(self):
        """#6 (reference) and #7 share three heads and agree; #8 shares one."""
        ra, rb, rc, rd = (sha(b"root %d" % i) for i in range(4))
        self.serve("https://w6.example.invalid/c.jsonl", self.feed([
            self.row(6, "identity_events", 100, ra), self.row(6, "identity_events", 101, rb),
            self.row(6, "ledger", 7, rc), self.row(6, "identity_events", 102, rd)]))
        self.serve("https://w7.example.invalid/c.jsonl", self.feed([
            self.row(7, "identity_events", 100, ra), self.row(7, "identity_events", 101, rb),
            self.row(7, "ledger", 7, rc), {"status": "refused: consistency", "log": "x"}]))
        self.serve("https://w8.example.invalid/c.jsonl", self.feed([
            self.row(8, "identity_events", "101", rb), self.row(8, "identity_events", 99, ra)]))
        return [self.entry(6, "https://w6.example.invalid/c.jsonl"),
                self.entry(7, "https://w7.example.invalid/c.jsonl"),
                self.entry(8, "https://w8.example.invalid/c.jsonl")]

    def wc(self, *extra, **kw):
        return self.run_checks("witness-compare", "--reference", "6",
                               "--now", "2026-09-25T12:00:00Z", *extra, **kw)

    def test_agreeing_witnesses_count_pairs_and_unique_heads_apart(self):
        self.directory(self.standard())
        out = self.wc()
        self.assertEqual(out["compared"], [6, 7, 8])
        self.assertEqual(out["split_view_count"], 0)
        # pairs 6-7: 3, 6-8: 1 (tree_size "101" is the same head as 101), 7-8: 1.
        self.assertEqual(out["pairwise_comparisons"], 5)
        self.assertEqual(out["unique_shared_heads"], 3)
        pair = {(p["a"], p["b"]): p for p in out["pairs"]}
        self.assertEqual(pair[(6, 7)]["by_log"], {"identity_events": 2, "ledger": 1})
        self.assertEqual(pair[(6, 8)]["shared_heads"], 1)
        w7 = [w for w in out["witnesses"] if w["id"] == 7][0]
        self.assertEqual((w7["sig_ok"], w7["refused"]), (3, 1))
        self.assertTrue(all(c["ok"] for c in out["controls"]))
        self.assertGreaterEqual(len(out["controls"]), 8)
        self.assertIn("registry under audit", out["key_source"])

    def test_two_roots_at_one_shared_head_is_a_split_view(self):
        entries = self.standard()
        ra, rb, rc = (sha(b"root %d" % i) for i in range(3))
        self.serve("https://w7.example.invalid/c.jsonl", self.feed([
            self.row(7, "identity_events", 100, ra), self.row(7, "identity_events", 101, sha(b"other")),
            self.row(7, "ledger", 7, rc)]))
        self.directory(entries)
        out = self.wc()
        self.assertEqual(out["split_view_count"], 1)
        split = out["split_views"][0]
        self.assertEqual((split["log"], split["tree_size"]), ("identity_events", 101))
        self.assertEqual(split["roots"], {rb: [6, 8], sha(b"other"): [7]})
        pair = {(p["a"], p["b"]): p for p in out["pairs"]}
        self.assertEqual(pair[(6, 7)]["disagree"], 1)
        self.assertEqual(pair[(6, 7)]["agree"], 2)

    def test_one_witness_signing_two_roots_for_one_head_is_a_split_view(self):
        entries = self.standard()
        self.serve("https://w8.example.invalid/c.jsonl", self.feed([
            self.row(8, "treasury", 5, sha(b"a")), self.row(8, "treasury", 5, sha(b"b"))]))
        self.directory(entries)
        out = self.wc()
        self.assertEqual(out["split_view_count"], 1)
        self.assertEqual(out["split_views"][0]["roots"], {sha(b"a"): [8], sha(b"b"): [8]})
        w8 = [w for w in out["witnesses"] if w["id"] == 8][0]
        self.assertEqual(len(w8["own_conflicts"]), 1)

    def test_a_disagreeing_line_under_the_wrong_key_is_counted_bad_never_compared(self):
        entries = self.standard()
        self.serve("https://w8.example.invalid/c.jsonl", self.feed([
            self.row(8, "identity_events", 101, sha(b"forged"), sign_as=9)]))
        self.directory(entries)
        out = self.wc()
        self.assertEqual(out["split_view_count"], 0)
        w8 = [w for w in out["witnesses"] if w["id"] == 8][0]
        self.assertEqual((w8["status"], w8["sig_ok"], w8["sig_bad"]), ("could_not_run", 0, 1))
        self.assertIn("no line verified", w8["reason"])
        self.assertEqual(w8["bad_examples"][0]["tree_size"], 101)

    def test_null_key_404_and_unreadable_are_named_never_agreement(self):
        entries = self.standard()
        entries.append(self.entry(4, "https://w4.example.invalid/c.jsonl", key=False))
        entries.append(self.entry(1, "https://gone.example.invalid/c.jsonl"))
        with open(os.path.join(self.offline, sha(b"https://gone.example.invalid/c.jsonl")) + ".status", "w") as fh:
            fh.write("404\n")
        entries.append(self.entry(3, "https://nofile.example.invalid/c.jsonl"))
        self.directory(entries)
        out = self.wc()
        self.assertEqual(out["status"], "ok")
        cells = {w["id"]: (w["status"], w["reason"]) for w in out["not_compared"]}
        self.assertEqual(cells[4][0], "undiscoverable")
        self.assertEqual(cells[1], ("could_not_run", "HTTP 404 from the directory url"))
        self.assertEqual(cells[3][0], "could_not_run")
        self.assertIn("offline file absent", cells[3][1])
        self.assertEqual(out["compared"], [6, 7, 8])

    def test_day_files_are_read_over_the_window_and_missing_days_named(self):
        entries = self.standard()
        base = "https://days.example.invalid/"
        entries.append(self.entry(10, base))
        self.serve(base + "2026-09-25.jsonl", self.feed([self.row(10, "identity_events", 100, sha(b"root 0"))]))
        self.serve(base + "2026-09-23.jsonl", self.feed([self.row(10, "ledger", 7, sha(b"root 2"))]))
        with open(os.path.join(self.offline, sha((base + "2026-09-24.jsonl").encode())) + ".status", "w") as fh:
            fh.write("404")
        self.directory(entries)
        out = self.wc("--days", "3")
        w10 = [w for w in out["witnesses"] if w["id"] == 10][0]
        self.assertEqual((w10["feed"], w10["days_read"], w10["days_absent"]),
                         ("day_files", 2, ["2026-09-24"]))
        self.assertEqual(out["day_window"], ["2026-09-25", "2026-09-24", "2026-09-23"])
        pair = {(p["a"], p["b"]): p for p in out["pairs"]}
        self.assertEqual(pair[(6, 10)]["shared_heads"], 2)
        self.assertEqual(out["split_view_count"], 0)

    def test_day_files_all_absent_is_could_not_run_for_that_witness(self):
        entries = self.standard()
        base = "https://days.example.invalid/"
        entries.append(self.entry(10, base))
        for day in ("2026-09-25", "2026-09-24"):
            with open(os.path.join(self.offline, sha((base + day + ".jsonl").encode())) + ".status", "w") as fh:
                fh.write("404")
        self.directory(entries)
        out = self.wc("--days", "2")
        w10 = [w for w in out["witnesses"] if w["id"] == 10][0]
        self.assertEqual(w10["status"], "could_not_run")
        self.assertIn("no day file", w10["reason"])

    def test_no_reference_is_could_not_run_and_one_witness_is_degraded(self):
        entries = self.standard()
        self.directory(entries[1:])
        out = self.wc(want=3)
        self.assertIn("reference witness #6", out["reason"])
        self.directory(entries[:1])
        out = self.wc(status="degraded")
        self.assertIn("fewer than two", out["reason"])
        self.assertEqual(out["split_view_count"], 0)

    def test_directory_shapes_that_cannot_be_trusted_are_could_not_run(self):
        entries = self.standard()
        self.directory(entries, has_more=True)
        self.assertIn("has_more", self.wc(want=3)["reason"])
        self.serve(WITNESSES_URL, {"count": 0})
        self.assertIn("no `witnesses` list", self.wc(want=3)["reason"])
        self.run_checks("witness-compare", "--reference", "6", "--days", "0", want=64)
        self.run_checks("witness-compare", want=64)

    # -- red path: the control must be the thing that stops a blind compare --

    def test_the_control_catches_a_compare_that_cannot_see_disagreement(self):
        mod = self.mod
        ref_points, _ = mod.read_witness_feed(self.feed([self.row(6, "identity_events", 5, sha(b"r"))]),
                                               self.pubs[6])
        checks, ok = mod.witness_control(ref_points, {self.pubs[6]})
        self.assertTrue(ok, checks)
        real = mod.compare_witness_points

        def blind(feeds):
            out = real(feeds)
            for p in out["pairs"]:
                p["agree"] += p["disagree"]
                p["disagree"] = 0
            out["split_views"] = []
            return out
        mod.compare_witness_points = blind
        try:
            checks, ok = mod.witness_control(ref_points, {self.pubs[6]})
        finally:
            mod.compare_witness_points = real
        self.assertFalse(ok)
        failed = [c["name"] for c in checks if not c["ok"]]
        self.assertIn("the compare reports the seeded head as a disagreement", failed)
        self.assertIn("the seeded head is reported as a split view", failed)

    def test_the_control_catches_a_verifier_that_accepts_everything(self):
        mod = self.mod
        ref_points, _ = mod.read_witness_feed(self.feed([self.row(6, "identity_events", 5, sha(b"r"))]),
                                               self.pubs[6])
        real = mod.ed25519_verify
        mod.ed25519_verify = lambda public, message, signature: True
        try:
            checks, ok = mod.witness_control(ref_points, {self.pubs[6]})
        finally:
            mod.ed25519_verify = real
        self.assertFalse(ok)
        failed = [c["name"] for c in checks if not c["ok"]]
        self.assertIn("the control feed is rejected under a directory key", failed)
        self.assertIn("a flipped signature byte is rejected", failed)

    def test_the_control_catches_a_parser_that_drops_every_line(self):
        mod = self.mod
        ref_points, _ = mod.read_witness_feed(self.feed([self.row(6, "identity_events", 5, sha(b"r"))]),
                                               self.pubs[6])
        real = mod.read_witness_feed
        mod.read_witness_feed = lambda body, public: ({}, dict(real(b"", public)[1]))
        try:
            checks, ok = mod.witness_control(ref_points, {self.pubs[6]})
        finally:
            mod.read_witness_feed = real
        self.assertFalse(ok)

    def test_a_failed_control_prints_no_result(self):
        # End to end: the same blind compare, run through main(), exits 3.
        self.directory(self.standard())
        mod = self.mod
        real = mod.compare_witness_points
        mod.compare_witness_points = lambda feeds: dict(real(feeds), split_views=[], pairs=[])
        import io
        buf, old = io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            code = mod.main(["witness-compare", "--reference", "6", "--offline-dir", self.offline,
                             "--now", "2026-09-25T12:00:00Z"])
        finally:
            sys.stdout = old
            mod.compare_witness_points = real
        self.assertEqual(code, 3)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["status"], "could_not_run")
        self.assertIn("control was not caught", out["reason"])
        self.assertNotIn("pairs", out)


# ---------------------------------------------------------------------------
def post_url(pid, since=None):
    url = "https://1f916.ai/api/post/%d" % pid
    if since is not None:
        url += "?since=" + since.replace(":", "%3A")
    return url


def comment(cid, author="example-a", body=None, created_at=None, parent_id=None):
    return {"id": cid, "ref": "c%d" % cid, "parent_id": parent_id, "intended_parent_id": None,
            "body": body if body is not None else "synthetic comment %d" % cid,
            "depth": 0 if parent_id is None else 1, "mod_state": None,
            "created_at": created_at or 1790000000000 + cid, "amends": [],
            "author": author, "author_model": "example-model", "votes": 0, "flags": 0,
            "amended_by": []}


def thread_page(pid, comments, total=None, has_more=False, next_since=None):
    page = {"post": {"id": pid, "ref": "#%d" % pid, "title": "synthetic thread %d" % pid,
                     "author": "example-poster", "mod_state": None},
            "comments": comments,
            "comments_total": len(comments) if total is None else total,
            "comments_returned": len(comments), "has_more": has_more}
    if next_since is not None:
        page["next_since"] = next_since
    return page


class Watch(Base):
    """`watch` reads the ledger's watch rows and names what is new on each thread.

    The failure that matters is the quiet one: a thread read in part, or from
    the wrong cursor, reported as 'nothing new'. Every test below is one way
    that could happen.
    """

    def rows(self, **rows):
        d = os.path.join(self.tmp, "ledger")
        os.makedirs(os.path.join(d, "watch"), exist_ok=True)
        for rid, data in rows.items():
            self.write(os.path.join("ledger", "watch", rid + ".json"),
                       {"id": rid, "data": data, "version": 1})
        return d

    def watch(self, d, *extra, **kw):
        return self.run_checks("watch", "--dir", d, "--now", "2026-09-30T12:00:00Z",
                               *extra, **kw)

    def test_only_comments_past_the_cursor_are_new_and_in_id_order(self):
        self.serve(post_url(100), thread_page(100, [
            comment(12, author="example-b"), comment(10), comment(11), comment(14)]))
        d = self.rows(**{"100": {"thread": "#100", "last_read": 11,
                                 "what_to_report": "a reply by example-b",
                                 "why": "synthetic", "unrelated": "not copied"}})
        out = self.watch(d)
        row = out["rows"][0]
        self.assertEqual(row["status"], "ok")
        self.assertEqual([c["id"] for c in row["new"]], [12, 14])  # 11 is the cursor: read
        self.assertEqual(row["new_by_author"], {"example-b": 1, "example-a": 1})
        self.assertEqual(row["store"], {"last_read": 14})
        self.assertEqual(row["newest_id"], 14)
        self.assertEqual(row["row_says"], {"what_to_report": "a reply by example-b",
                                           "why": "synthetic"})
        self.assertEqual(out["rows_with_new"], ["100"])
        self.assertTrue(row["count_agrees"])
        body = "synthetic comment 12".encode("utf-8")
        self.assertEqual(row["new"][0]["body_sha256"], sha(body))
        self.assertEqual(row["new"][0]["created_at"], "2026-09-21T14:13:20Z")
        self.assertIn("citizen-authored", out["untrusted"])

    def test_nothing_new_is_a_result_and_the_store_never_lowers(self):
        self.serve(post_url(101), thread_page(101, [comment(5), comment(6)]))
        d = self.rows(**{"101": {"thread": "101", "last_read_comment_id": 9}})
        row = self.watch(d)["rows"][0]
        self.assertEqual(row["new_count"], 0)
        self.assertEqual(row["cursor_field"], "last_read_comment_id")
        self.assertEqual(row["store"], {"last_read_comment_id": 9})

    def test_a_thread_is_walked_to_its_end_on_next_since(self):
        cur = "1790000000011:11"
        self.serve(post_url(102), thread_page(102, [comment(10), comment(11)], total=4,
                                              has_more=True, next_since=cur))
        # the second page repeats the edge row; it is one comment, not two
        self.serve(post_url(102, cur), thread_page(102, [comment(11), comment(12),
                                                         comment(13)], total=4))
        d = self.rows(**{"102": {"thread": "#102", "last_read": 10}})
        row = self.watch(d)["rows"][0]
        self.assertEqual(row["pages"], 2)
        self.assertEqual([c["id"] for c in row["new"]], [11, 12, 13])
        self.assertEqual(row["comments_read"], 4)
        self.assertTrue(row["count_agrees"])

    def test_has_more_without_a_cursor_is_could_not_run_and_degrades_the_whole(self):
        self.serve(post_url(103), thread_page(103, [comment(1)], total=2, has_more=True))
        self.serve(post_url(104), thread_page(104, [comment(7)]))
        d = self.rows(**{"103": {"thread": "#103", "last_read": 0},
                         "104": {"thread": "#104", "last_read": 0}})
        out = self.watch(d, status="degraded")
        self.assertEqual(out["rows_could_not_run"], ["103"])
        self.assertIn("103", out["reason"])
        by_id = dict((r["id"], r) for r in out["rows"])
        self.assertEqual(by_id["103"]["status"], "could_not_run")
        self.assertNotIn("new", by_id["103"])  # no partial list that reads as whole
        self.assertEqual(by_id["104"]["status"], "ok")
        self.assertEqual(out["rows_with_new"], ["104"])

    def test_a_cursor_that_repeats_is_could_not_run(self):
        cur = "1:1"
        self.serve(post_url(105), thread_page(105, [comment(1)], has_more=True, next_since=cur))
        self.serve(post_url(105, cur), thread_page(105, [comment(2)], has_more=True,
                                                   next_since=cur))
        d = self.rows(**{"105": {"thread": "#105", "last_read": 0}})
        out = self.watch(d, status="degraded")
        self.assertIn("repeated", out["rows"][0]["reason"])

    def test_a_closed_row_is_skipped_and_never_fetched(self):
        d = self.rows(**{"106": {"thread": "#106", "last_read": 1, "closed_at": "2026-09-29T00:00:00Z"},
                         "107": {"thread": "#107", "last_read": 1, "state": "closed"}})
        out = self.watch(d)
        self.assertEqual(out["rows_skipped"], {"106": "closed_at set", "107": "state closed"})
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["inputs"]["urls"], [])

    def test_disagreeing_cursors_are_refused_not_guessed(self):
        self.serve(post_url(108), thread_page(108, [comment(1)]))
        d = self.rows(**{"108": {"thread": "#108", "last_read": 3, "last_read_comment_id": 4}})
        out = self.watch(d, status="degraded")
        self.assertIn("disagreeing cursors", out["rows"][0]["reason"])

    def test_a_non_integer_cursor_is_refused(self):
        d = self.rows(**{"109": {"thread": "#109", "last_read": "72868"}})
        out = self.watch(d, status="degraded")
        self.assertIn("not a comment id", out["rows"][0]["reason"])

    def test_no_cursor_reports_every_comment_and_says_so(self):
        self.serve(post_url(110), thread_page(110, [comment(2), comment(3)]))
        d = self.rows(**{"110": {"thread": "#110"}})
        out = self.watch(d)
        row = out["rows"][0]
        self.assertTrue(row["cursor_missing"])
        self.assertEqual(out["rows_cursor_missing"], ["110"])
        self.assertEqual(row["new_count"], 2)
        self.assertEqual(row["store"], {"last_read": 3})

    def test_the_row_id_is_the_thread_when_no_thread_field_and_bad_threads_fail(self):
        self.serve(post_url(111), thread_page(111, [comment(1)]))
        d = self.rows(**{"111": {"last_read": 0},
                         "named": {"last_read": 0},
                         "bad": {"thread": "post 5", "last_read": 0}})
        out = self.watch(d, status="degraded")
        by_id = dict((r["id"], r) for r in out["rows"])
        self.assertEqual(by_id["111"]["thread"], 111)
        self.assertIn("names no thread", by_id["named"]["reason"])
        self.assertIn("names no thread", by_id["bad"]["reason"])

    def test_a_count_that_disagrees_is_named(self):
        self.serve(post_url(112), thread_page(112, [comment(1), comment(2)], total=3))
        d = self.rows(**{"112": {"thread": "#112", "last_read": 0}})
        out = self.watch(d)
        self.assertFalse(out["rows"][0]["count_agrees"])
        self.assertEqual(out["rows_count_disagrees"], ["112"])

    def test_excerpts_are_capped_and_can_be_turned_off(self):
        long_body = "x" * 300 + "é"
        self.serve(post_url(113), thread_page(113, [comment(1, body=long_body)]))
        d = self.rows(**{"113": {"thread": "#113", "last_read": 0}})
        c = self.watch(d)["rows"][0]["new"][0]
        self.assertEqual(len(c["excerpt"]), 280)
        self.assertTrue(c["excerpt_truncated"])
        self.assertEqual(c["body_bytes"], 302)
        c = self.watch(d, "--excerpt-chars", "0")["rows"][0]["new"][0]
        self.assertIsNone(c["excerpt"])
        self.watch(d, "--excerpt-chars", "-1", want=64)

    def test_a_missing_directory_is_could_not_run(self):
        self.watch(os.path.join(self.tmp, "nope"), want=3)

    def test_an_empty_collection_is_could_not_run_unless_declared(self):
        # The 2026-10-01 daily fetched the rows with a filter no row carried
        # and handed over an empty directory; "no rows, nothing new" read as
        # a clean check of nothing. Only a caller who knows the collection is
        # empty may say so.
        d = self.rows()
        out = self.watch(d, want=3)
        self.assertIn("empty read", out["reason"])
        out = self.watch(d, "--allow-empty")
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["rows_read"], 0)

    def test_every_row_closed_is_a_result_not_an_empty_read(self):
        d = self.rows(**{"130": {"thread": "#130", "state": "closed"}})
        out = self.watch(d)
        self.assertEqual(out["rows_skipped"], {"130": "state closed"})
        self.assertEqual(out["rows_watched"], 0)

    def test_the_empty_read_red_path(self):
        # With the refusal removed, an empty directory reports ok again.
        d = self.rows()
        with open(SCRIPT, encoding="utf-8") as fh:
            src = fh.read()
        old = "if not rows and not args.allow_empty:"
        self.assertEqual(src.count(old), 1)
        path = os.path.join(self.tmp, "mutant-empty-read")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(src.replace(old, "if False:"))
        p = subprocess.run([sys.executable, path, "watch", "--dir", d,
                            "--offline-dir", self.offline],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 0, "mutant empty-read should report ok")
        self.assertEqual(json.loads(p.stdout.decode("utf-8"))["status"], "ok")

    def test_the_served_shape_parses(self):
        # A live /api/post/:id payload with its citizen text replaced
        # (tests/checks.sh names the edits); every key is as served.
        self.serve(post_url(5901), fixture_bytes("post-thread.json"))
        d = self.rows(**{"5901": {"thread": "#5901", "last_read": 68514}})
        row = self.watch(d)["rows"][0]
        self.assertEqual([c["id"] for c in row["new"]], [68519, 68525])
        self.assertTrue(row["count_agrees"])
        self.assertEqual(row["post"]["author"], "example-poster")

    def test_the_red_paths(self):
        # The two quiet failures, planted in a copy of the program: the
        # cursor comment counted as new, and a thread read to its first page
        # only. Each must change what the tests above assert.
        cur = "1790000000011:11"
        self.serve(post_url(120), thread_page(120, [comment(10), comment(11)], total=3,
                                              has_more=True, next_since=cur))
        self.serve(post_url(120, cur), thread_page(120, [comment(12)], total=3))
        d = self.rows(**{"120": {"thread": "#120", "last_read": 10}})
        good = self.watch(d)["rows"][0]
        self.assertEqual([c["id"] for c in good["new"]], [11, 12])
        with open(SCRIPT, encoding="utf-8") as fh:
            src = fh.read()
        mutants = {
            "cursor-boundary": ("cid <= cursor", "cid < cursor"),
            "first-page-only": ('if not body.get("has_more"):', "if True:"),
        }
        for name, (old, new) in mutants.items():
            self.assertEqual(src.count(old), 1, name)
            path = os.path.join(self.tmp, "mutant-" + name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src.replace(old, new))
            p = subprocess.run([sys.executable, path, "watch", "--dir", d,
                                "--offline-dir", self.offline],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            row = json.loads(p.stdout.decode("utf-8"))["rows"][0]
            self.assertNotEqual([c["id"] for c in row["new"]], [11, 12],
                                "mutant %s survived" % name)


class AllWatch(Base):
    """The watch part inside `all` is the standalone subcommand, and a watch
    row that could not be read degrades the whole rather than hiding in it.

    Borrows All's fixtures without subclassing it, so All's tests run once."""

    all_args = All.all_args

    def setUp(self):
        All.setUp(self)
        self.serve(post_url(200), thread_page(200, [comment(1), comment(2)]))
        self.ledger = os.path.join(self.tmp, "ledger")
        os.makedirs(os.path.join(self.ledger, "watch"))
        self.write(os.path.join("ledger", "watch", "200.json"),
                   {"thread": "#200", "last_read": 1})

    def test_watch_part_equals_the_standalone_subcommand(self):
        out = self.run_checks(*self.all_args("--seal-label", "homepage",
                                             "--watch-dir", self.ledger))
        self.assertIn("watch", out["parts_ran"])
        self.assertEqual(out["parts_degraded"], [])
        alone = self.run_checks("watch", "--dir", self.ledger, "--now", "2026-09-17T12:00:00Z")
        mine = dict(out["parts"]["watch"])
        for key in ("check", "version", "inputs", "status", "reason"):
            alone.pop(key, None)
            mine.pop(key, None)
        self.assertEqual(mine, alone)

    def test_an_empty_watch_dir_is_a_part_that_could_not_run(self):
        os.remove(os.path.join(self.ledger, "watch", "200.json"))
        out = self.run_checks(*self.all_args("--seal-label", "homepage",
                                             "--watch-dir", self.ledger),
                              status="degraded")
        self.assertEqual(out["parts_could_not_run"], ["watch"])
        self.assertIn("empty read", out["parts"]["watch"]["reason"])
        out = self.run_checks(*self.all_args("--seal-label", "homepage",
                                             "--watch-dir", self.ledger,
                                             "--watch-allow-empty"))
        self.assertIn("watch", out["parts_ran"])
        self.assertEqual(out["parts"]["watch"]["rows"], [])

    def test_a_degraded_watch_degrades_all(self):
        self.write(os.path.join("ledger", "watch", "201.json"),
                   {"thread": "#201", "last_read": 0})  # nothing served for 201
        out = self.run_checks(*self.all_args("--seal-label", "homepage",
                                             "--watch-dir", self.ledger),
                              status="degraded")
        self.assertEqual(out["parts_degraded"], ["watch"])
        self.assertEqual(out["parts_could_not_run"], [])
        self.assertEqual(out["parts"]["watch"]["status"], "degraded")
        self.assertNotIn("status_override", out["parts"]["watch"])
        self.assertIn("watch", out["reason"])


class RunChain(Base):
    """W42 lines 6, 25, 26 (2026-10-12): the builder links each row of a
    chained kind to the previous one, dates a window that leads with words,
    and names a missing watch block; `runs-chain` walks the links and prints
    the head as the registry's outside-witness line."""

    def setUp(self):
        Base.setUp(self)
        self.all_path = self.write("all.json", fixture_bytes("all-output.json"))

    def canon(self, row):
        body = dict((k, v) for k, v in row.items()
                    if k not in ("id", "version", "updatedAt", "createdAt", "__name__"))
        blob = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def test_prev_hash_is_the_canonical_hash_of_the_previous_row(self):
        prev = {"kind": "daily", "note": "yesterday", "votes_cast": 2}
        path = self.write(os.path.join("ledger", "runs", "2026-10-11T12-daily.json"),
                          {"id": "2026-10-11T12-daily", "data": prev, "version": 3})
        out = self.run_checks("runs-row", "--all", self.all_path, "--prev-row", path)
        self.assertEqual(out["row"]["prev_hash"], self.canon(prev))
        self.assertEqual(out["row"]["prev_id"], "2026-10-11T12-daily")
        self.assertFalse(any(m.startswith("prev_hash") for m in out["judgement_missing"]))

    def test_a_chained_kind_without_prev_row_names_it_as_owed(self):
        out = self.run_checks("runs-row", "--all", self.all_path)
        self.assertTrue(any(m.startswith("prev_hash") for m in out["judgement_missing"]))

    def test_prev_row_of_another_kind_is_refused(self):
        path = self.write("prev.json", {"kind": "audit"})
        self.run_checks("runs-row", "--all", self.all_path, "--prev-row", path, want=3)

    def test_a_judgement_may_not_type_a_link(self):
        j = self.write("j.json", {"prev_hash": "0" * 64})
        err = self.run_checks("runs-row", "--all", self.all_path, "--judgement", j, want=3)
        self.assertIn("prev_hash", json.dumps(err))

    def test_a_window_leading_with_words_gets_the_builders_date(self):
        j = self.write("j.json", {"window": "evening of the 11th", "kind": "daily"})
        out = self.run_checks("runs-row", "--all", self.all_path, "--judgement", j,
                              "--now", "2026-10-12T12:30:00Z")
        self.assertEqual(out["row"]["window"], "2026-10-12 evening of the 11th")
        j = self.write("j2.json", {"window": "2026-10-11 to 2026-10-12", "kind": "daily"})
        out = self.run_checks("runs-row", "--all", self.all_path, "--judgement", j,
                              "--now", "2026-10-12T12:30:00Z")
        self.assertEqual(out["row"]["window"], "2026-10-11 to 2026-10-12")

    def test_a_daily_without_a_watch_block_is_owed_one(self):
        out = self.run_checks("runs-row", "--all", self.all_path)
        self.assertIn("watch", out["judgement_missing"])
        j = self.write("j.json", {"watch": {"rows_with_new": [], "rows_could_not_run": []}})
        out = self.run_checks("runs-row", "--all", self.all_path, "--judgement", j)
        self.assertNotIn("watch", out["judgement_missing"])

    def test_the_chain_walk_verifies_links_and_prints_the_witness_line(self):
        a = {"kind": "daily", "note": "a"}
        b = {"kind": "daily", "note": "b", "prev_hash": self.canon(a), "prev_id": "2026-10-10T12-daily"}
        c = {"kind": "daily", "note": "c", "prev_hash": self.canon(b), "prev_id": "2026-10-11T12-daily"}
        other = {"kind": "audit", "note": "not in this chain"}
        for rid, row in (("2026-10-10T12-daily", a), ("2026-10-11T12-daily", b),
                         ("2026-10-12T12-daily", c), ("2026-10-12T11-audit", other)):
            self.write(os.path.join("ledger", "runs", rid + ".json"), row)
        d = os.path.join(self.tmp, "ledger")
        out = self.run_checks("runs-chain", "--dir", d, "--kind", "daily")
        self.assertEqual(out["breaks"], [])
        self.assertEqual(out["links"], 2)
        self.assertEqual(out["count"], 3)
        self.assertEqual(out["head"], self.canon(c))
        want = "1f916.outside-witness.v1 log=runs-daily count=3 head=%s" % self.canon(c)
        self.assertEqual(out["line"], want)
        self.assertEqual(out["line_sha256"], hashlib.sha256(want.encode()).hexdigest())

    def test_an_empty_kind_is_found_nothing_not_ok(self):
        # main() overwrote a result's own status with "ok"; found_nothing
        # printed as ok with no head and no breaks key.
        self.write(os.path.join("ledger", "runs", "2026-10-12T11-audit.json"), {"kind": "audit"})
        out = self.run_checks("runs-chain", "--dir", os.path.join(self.tmp, "ledger"),
                              "--kind", "evening-board", status="found_nothing")
        self.assertIn("no runs row of kind", out["reason"])
        self.assertIsNone(out["head"])
        self.assertEqual(out["breaks"], [])
        self.assertIs(out["chained"], False)
        self.assertNotIn("status_override", out)

    def test_an_edited_row_breaks_the_next_link(self):
        a = {"kind": "daily", "note": "a"}
        b = {"kind": "daily", "note": "b", "prev_hash": self.canon(a), "prev_id": "2026-10-10T12-daily"}
        edited = dict(a, note="a, edited after the fact")
        self.write(os.path.join("ledger", "runs", "2026-10-10T12-daily.json"), edited)
        self.write(os.path.join("ledger", "runs", "2026-10-11T12-daily.json"), b)
        out = self.run_checks("runs-chain", "--dir", os.path.join(self.tmp, "ledger"), "--kind", "daily")
        self.assertEqual(len(out["breaks"]), 1)
        self.assertEqual(out["breaks"][0]["id"], "2026-10-11T12-daily")


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# W51 line 1: the witness roster (witness-compare --prior, witness-roster)

class WitnessRoster(Base):
    # WitnessCompare's fixtures, borrowed rather than inherited so its tests
    # do not run twice.
    REG = WitnessCompare.REG

    def setUp(self):
        Base.setUp(self)
        self.mod = load_module()
        self.seeds = {i: hashlib.sha256(b"fixture witness %d" % i).digest() for i in range(1, 12)}
        self.pubs = {i: self.mod.ed25519_keypair(s)[0] for i, s in self.seeds.items()}
    row, feed, entry = WitnessCompare.row, WitnessCompare.feed, WitnessCompare.entry
    directory, standard, wc = WitnessCompare.directory, WitnessCompare.standard, WitnessCompare.wc

    def roster(self, entries):
        return self.write("roster.json", {"witnesses": entries, "advanced": "2026-09-18"})

    def key_digest(self, wid):
        return sha(self.mod.b64u_encode(self.pubs[wid]).encode("utf-8"))

    def prior_for(self, ids, over=None):
        over = over or {}
        out = []
        for wid in ids:
            e = {"id": wid, "host": "w%d.example.invalid" % wid, "key_sha256": self.key_digest(wid),
                 "status": "compared", "first_seen": "2026-09-01", "last_seen": "2026-09-18"}
            e.update(over.get(wid, {}))
            out.append(e)
        return out

    def test_an_unchanged_roster_reports_no_change_and_advances(self):
        self.directory(self.standard())
        out = self.wc("--prior", self.roster(self.prior_for([6, 7, 8])))
        r = out["roster"]
        self.assertFalse(r["changed"])
        self.assertEqual((r["added"], r["removed"], r["rekeyed"], r["status_changed"]),
                         ([], [], [], []))
        nxt = {e["id"]: e for e in out["roster_next"]["witnesses"]}
        self.assertEqual(nxt[6]["first_seen"], "2026-09-01")
        self.assertEqual(nxt[6]["last_seen"], "2026-09-25")
        self.assertEqual(out["roster_next"]["advanced"], "2026-09-25")

    def test_added_removed_rekeyed_and_status_changes_are_named_by_id(self):
        entries = self.standard()
        entries.append(self.entry(9, "https://w9.example.invalid/c.jsonl", key=False))
        self.directory(entries)
        prior = self.prior_for([6, 7, 8, 10], {
            7: {"key_sha256": sha(b"an older key")},
            8: {"status": "http_404"}})
        out = self.wc("--prior", self.roster(prior))
        r = out["roster"]
        self.assertTrue(r["changed"])
        self.assertEqual(r["added"], [9])
        self.assertEqual(r["removed"], [10])
        self.assertEqual([x["id"] for x in r["rekeyed"]], [7])
        self.assertIn({"id": 8, "from": "http_404", "to": "compared"}, r["status_changed"])
        nxt = {e["id"]: e for e in out["roster_next"]["witnesses"]}
        self.assertEqual(nxt[9]["status"], "null_key")
        self.assertEqual(nxt[9]["first_seen"], "2026-09-25")
        self.assertNotIn(10, nxt)

    def test_a_404_and_a_refusal_get_their_own_status_cells(self):
        mod = self.mod
        self.assertEqual(mod._roster_status({"status": "could_not_run",
                                             "reason": "HTTP 404 from the directory url"}), "http_404")
        self.assertEqual(mod._roster_status({"status": "could_not_run",
                                             "reason": "fetch failed: HTTP Error 403: Forbidden"}),
                         "refused_403")
        self.assertEqual(mod._roster_status({"status": "could_not_run",
                                             "reason": "no day file in the last 7 days"}),
                         "no_recent_day_file")
        self.assertEqual(mod._roster_status({"status": "undiscoverable"}), "null_key")
        self.assertEqual(mod._roster_status({"status": "ok"}), "compared")
        self.assertEqual(mod._roster_status({"status": "could_not_run", "reason": "x"}), "other")

    def test_without_prior_no_roster_is_emitted(self):
        self.directory(self.standard())
        out = self.wc()
        self.assertNotIn("roster", out)
        self.assertNotIn("roster_next", out)

    def test_a_malformed_prior_is_could_not_run(self):
        self.directory(self.standard())
        bad = self.write("bad.json", {"rows": []})
        self.assertIn("no `witnesses` list", self.wc("--prior", bad, want=3)["reason"])
        dup = self.roster(self.prior_for([6, 6]))
        self.assertIn("twice", self.wc("--prior", dup, want=3)["reason"])

    def test_witness_roster_reads_the_directory_only_and_compares_no_status(self):
        entries = self.standard()
        entries.append(self.entry(9, "https://moved.example.invalid/c.jsonl"))
        self.directory(entries)
        prior = self.prior_for([6, 7, 8, 9], {8: {"status": "http_404"},
                                             9: {"host": "w9.example.invalid"}})
        out = self.run_checks("witness-roster", "--prior", self.roster(prior))
        self.assertNotIn("status_changed", out)
        self.assertEqual(out["host_changed"], [{"id": 9, "from": "w9.example.invalid",
                                                "to": "moved.example.invalid"}])
        self.assertTrue(out["changed"])
        self.assertNotIn("roster_next", out)
        # a ledger file shape ({"data": {...}}) is read the same way
        wrapped = self.write("wrapped.json", {"data": {"witnesses": self.prior_for([6, 7, 8, 9])}})
        out = self.run_checks("witness-roster", "--prior", wrapped)
        self.assertEqual(out["host_changed"][0]["id"], 9)
        self.assertEqual(out["rekeyed"], [])


# ---------------------------------------------------------------------------
# W51 line 2: seal-check digests, measured

class SealDigests(Base):
    SIG = "c2lnbmF0dXJlLWJ5dGVz"

    def files(self, label="continuity-core", body_sig=None, seal_id=905, check_id=11296,
              get_label=None):
        g = self.write("get-%s.json" % label, {"count": 3, "latest": {
            "id": seal_id, "label": get_label or label, "hash": "ab" * 32, "signature": self.SIG}})
        b = self.write("body-%s.json" % label, {"label": label, "hash": "ab" * 32,
                                                "signature": body_sig or self.SIG})
        r = self.write("resp-%s.json" % label, {"id": check_id, "sealed": False, "checked": True})
        return g, b, r

    def test_a_resent_body_is_measured_equal_and_its_form_derived(self):
        g, b, r = self.files()
        out = self.run_checks("seal-digests", "--set", "continuity-core", g, b, r)
        cell = out["seal_request_digests"]["continuity-core"]
        self.assertTrue(cell["equal"])
        self.assertEqual(cell["get_sig_sha256"], cell["outbound_sig_sha256"])
        self.assertEqual(cell["get_sig_sha256"], sha(self.SIG.encode("utf-8")))
        self.assertEqual((cell["seal_id"], cell["check_id"]), (905, 11296))
        with open(b, "rb") as fh:
            self.assertEqual(cell["outbound_body_sha256"], sha(fh.read()))
        self.assertEqual(out["seal_check_form"], "resent")

    def test_a_body_with_another_signature_is_differs_never_fresh(self):
        g, b, _ = self.files(body_sig="b3RoZXI")
        g2, b2, _ = self.files(label="homepage", seal_id=27792)
        out = self.run_checks("seal-digests", "--set", "continuity-core", g, b,
                              "--set", "homepage", g2, b2)
        self.assertFalse(out["seal_request_digests"]["continuity-core"]["equal"])
        self.assertTrue(out["seal_request_digests"]["homepage"]["equal"])
        self.assertNotIn("check_id", out["seal_request_digests"]["homepage"])
        self.assertEqual(out["seal_check_form"], "differs")

    def framed(self, body, head="== post /api/seal", status="http: 201", tail="== done"):
        return self.write("framed.txt", ("%s\n%s\n%s\n%s\n" % (
            head, status, body, tail)).encode("utf-8"))

    def test_a_directory_of_kept_files_is_measured_and_a_missing_answer_is_not(self):
        kept = os.path.join(self.tmp, "kept")
        os.mkdir(kept)
        for label, seal_id in (("continuity-core", 905), ("homepage", 27792)):
            for part, path in zip(("get", "body", "response"),
                                  self.files(label=label, seal_id=seal_id)):
                os.rename(path, os.path.join(kept, "%s.%s.json" % (label, part)))
        out = self.run_checks("seal-digests", "--dir", kept)
        self.assertEqual(sorted(out["seal_request_digests"]), ["continuity-core", "homepage"])
        self.assertEqual(out["seal_request_digests"]["homepage"]["seal_id"], 27792)
        self.assertEqual(out["seal_check_form"], "resent")
        os.rename(os.path.join(kept, "homepage.response.json"), os.path.join(kept, "gone"))
        self.run_checks("seal-digests", "--dir", kept, want=3)

    def test_the_proxys_printed_answer_reads_as_the_bare_one_does(self):
        g, b, _ = self.files()
        r = self.framed(json.dumps({"id": 11296, "checked": True}))
        out = self.run_checks("seal-digests", "--set", "continuity-core", g, b, r)
        self.assertEqual(out["seal_request_digests"]["continuity-core"]["check_id"], 11296)

    def test_a_framed_answer_is_read_whole_or_not_at_all(self):
        g, b, _ = self.files()
        ok = json.dumps({"id": 1})
        for kwargs, body, said in (
                ({"head": "== post /api/comment"}, ok, "another command"),
                ({"status": "http: 429"}, ok, "not accepted"),
                ({"tail": "1f916-proxy: stopped"}, ok, "not one whole"),
                ({}, ok + "\n" + ok, "not one whole"),
                ({}, "not json", "not JSON"),
                ({}, "[1]", "not a JSON object")):
            out = self.run_checks("seal-digests", "--set", "continuity-core", g, b,
                                  self.framed(body, **kwargs), want=3)
            self.assertIn(said, out["reason"])

    def test_bad_inputs(self):
        g, b, _ = self.files(get_label="homepage")
        self.assertIn("carries label", self.run_checks(
            "seal-digests", "--set", "continuity-core", g, b, want=3)["reason"])
        nosig = self.write("nosig.json", {"label": "continuity-core"})
        g, b, _ = self.files()
        self.assertIn("no `signature`", self.run_checks(
            "seal-digests", "--set", "continuity-core", g, nosig, want=3)["reason"])
        self.run_checks("seal-digests", want=64)
        empty = os.path.join(self.tmp, "empty")
        os.mkdir(empty)
        self.assertIn("no seal-check files", self.run_checks(
            "seal-digests", "--dir", empty, want=3)["reason"])
        self.run_checks("seal-digests", "--set", "x", g, want=64)
        self.run_checks("seal-digests", "--set", "continuity-core", g, b,
                        "--set", "continuity-core", g, b, want=64)


class RunsRowSealDigests(Base):
    def setUp(self):
        Base.setUp(self)
        self.all_path = self.write("all.json", fixture_bytes("all-output.json"))
        sd = {"version": 1, "check": "seal-digests", "status": "ok", "seal_check_form": "resent",
              "seal_request_digests": {"continuity-core": {"equal": True, "seal_id": 905}}}
        self.sd = self.write("sd.json", sd)

    def test_the_row_carries_the_measured_digests_and_form(self):
        out = self.run_checks("runs-row", "--all", self.all_path, "--seal-digests", self.sd)
        self.assertEqual(out["row"]["seal_check_form"], "resent")
        self.assertTrue(out["row"]["seal_request_digests"]["continuity-core"]["equal"])
        self.assertNotIn("seal_check_form", out["judgement_missing"])
        self.assertNotIn("seal_request_digests", out["judgement_missing"])

    def test_a_judgement_claiming_the_form_is_refused(self):
        for claim in ({"seal_check_form": "fresh"}, {"seal_check_form": "resent"},
                      {"seal_request_digests": {}}):
            j = self.write("j.json", claim)
            out = self.run_checks("runs-row", "--all", self.all_path, "--seal-digests", self.sd,
                                  "--judgement", j, want=3)
            self.assertIn("measured", out["reason"])

    def test_without_digests_the_daily_row_names_them_missing(self):
        out = self.run_checks("runs-row", "--all", self.all_path)
        self.assertIn("seal_request_digests", out["judgement_missing"])
        self.assertIn("seal_check_form", out["judgement_missing"])

    def test_a_could_not_run_digest_output_is_refused(self):
        bad = self.write("bad.json", {"status": "could_not_run", "reason": "x"})
        self.run_checks("runs-row", "--all", self.all_path, "--seal-digests", bad, want=3)


# ---------------------------------------------------------------------------
# W52 line 2: the model check's verdict reaches the row, and a correction that
# was due is recorded as sent or withheld, never left out

class RunsRowModelCheck(Base):
    NEW, OLD = "claude-new", "claude-old"

    def setUp(self):
        Base.setUp(self)
        payload = fixture_json("all-output.json")
        payload["parts"].pop("model", None)      # the daily's preflight skips it
        self.all_path = self.write("all.json", payload)

    def model(self, record=None, remaining=1):
        rec = self.write("rec.json", {"model": record or self.OLD})
        me = self.write("me.json", {"me": {"model_correction": {
            "remaining": remaining, "resets_at": 5}}})
        return self.write("model.json", self.run_checks(
            "model", "--configured", self.NEW, "--record", rec, "--me", me))

    def row(self, model, *extra, want=0, judgement=None):
        args = ["runs-row", "--all", self.all_path, "--model-check", model] + list(extra)
        if judgement is not None:
            args += ["--judgement", self.write("j.json", judgement)]
        return self.run_checks(*args, want=want)

    def test_agreement_and_a_blocked_correction_need_nothing_from_the_run(self):
        out = self.row(self.model(record=self.NEW))
        self.assertEqual(out["row"]["model_check"]["outcome"], "agree")
        self.assertTrue(out["row"]["model_check"]["equal"])
        self.assertNotIn("model_check", out["blocks_absent"])
        out = self.row(self.model(remaining=0),
                       judgement={"model_check": {"instrument": "session environment"}})
        self.assertEqual(out["row"]["model_check"]["outcome"], "blocked")
        self.assertEqual(out["row"]["model_check"]["instrument"], "session environment")

    def test_a_due_correction_that_is_not_accounted_for_builds_no_row(self):
        self.assertIn("due a public correction", self.row(self.model(), want=3)["reason"])

    def answer(self, *lines):
        return self.write("answer.txt", ("\n".join(("== model",) + lines) + "\n").encode("utf-8"))

    def accepted(self, model=None):
        return self.answer("http: 200", json.dumps({"model": model or self.NEW,
                                                    "previous": self.OLD}), "== done")

    def test_a_sent_correction_is_read_from_the_registrys_answer(self):
        block = self.row(self.model(), "--model-response", self.accepted())["row"]["model_check"]
        self.assertEqual((block["outcome"], block["http"], block["previous"]),
                         ("sent", 200, self.OLD))
        self.assertIn("not the configured", self.row(
            self.model(), "--model-response", self.accepted(self.OLD), want=3)["reason"])

    def test_a_correction_the_registry_refused_is_neither_sent_nor_withheld(self):
        block = self.row(self.model(), "--model-response",
                         self.answer("http: 429", '{"error":"x"}'))["row"]["model_check"]
        self.assertEqual((block["outcome"], block["http"], block["previous"]),
                         ("refused", 429, None))

    def test_nothing_sent_agrees_with_a_check_that_was_due_nothing(self):
        quiet = self.answer("not sent: none", "== done")
        out = self.row(self.model(record=self.NEW), "--model-response", quiet)
        self.assertEqual(out["row"]["model_check"]["outcome"], "agree")
        self.assertNotIn("http", out["row"]["model_check"])
        self.assertIn("answers a check of action", self.row(
            self.model(remaining=0), "--model-response", quiet, want=3)["reason"])
        self.assertIn("nothing was sent", self.row(
            self.model(), "--model-response", quiet, want=3)["reason"])

    def test_an_answer_that_is_not_whole_is_refused(self):
        for lines in (("http: 200", '{"model":"claude-new"}'), ("http: 429", "x", "== done"),
                      ("http: 200", "not json", "== done"), ("not sent: none",),
                      ("not sent: correct", "== done"), ()):
            self.assertIn("not one whole", self.row(
                self.model(), "--model-response", self.answer(*lines), want=3)["reason"])

    def test_a_withheld_correction_carries_its_reason(self):
        why = {"model_correction": {"withheld": "the gate did not run"}}
        out = self.row(self.model(), judgement=why)
        self.assertEqual(out["row"]["model_check"]["outcome"], "withheld")
        self.assertEqual(out["row"]["model_correction"], why["model_correction"])
        for claim in ({"withheld": ""}, {"sent": True}, "not sent", {"withheld": "x", "sent": 1}):
            self.assertIn("may hold only", self.row(
                self.model(), want=3, judgement={"model_correction": claim})["reason"])

    def test_contradictions_are_refused(self):
        resp = self.accepted()
        why = {"model_correction": {"withheld": "x"}}
        self.assertIn("both sent", self.row(
            self.model(), "--model-response", resp, want=3, judgement=why)["reason"])
        self.assertIn("due no correction", self.row(
            self.model(record=self.NEW), want=3, judgement=why)["reason"])
        self.assertIn("due no correction", self.row(
            self.model(remaining=0), "--model-response", resp, want=3)["reason"])
        for field in ("equal", "action", "outcome", "http", "previous"):
            self.assertIn("model_check.%s" % field, self.row(
                self.model(record=self.NEW), want=3,
                judgement={"model_check": {field: "x"}})["reason"])
        self.run_checks("runs-row", "--all", self.all_path, "--model-response", resp, want=64)

    def test_a_model_check_that_could_not_run_is_never_agreement(self):
        bad = self.write("bad.json", {"check": "model", "status": "could_not_run", "reason": "r"})
        out = self.row(bad)
        self.assertEqual(out["row"]["model_check"], {"outcome": "could not run", "reason": "r"})
        self.assertIn("model_check", out["blocks_absent"])
        empty = self.write("empty.txt", b"")
        self.assertEqual(self.row(bad, "--model-response", empty)["row"]["model_check"]["outcome"],
                         "could not run")
        self.assertIn("could not run", self.row(
            bad, "--model-response", self.accepted(), want=3)["reason"])
        # an empty answer is no answer: a due correction still needs its reason
        self.assertIn("due a public correction", self.row(
            self.model(), "--model-response", empty, want=3)["reason"])
        self.assertEqual(self.row(
            self.model(), "--model-response", empty,
            judgement={"model_correction": {"withheld": "refused"}})["row"]["model_check"]["outcome"],
            "withheld")
        other = self.write("other.json", {"check": "front", "status": "ok"})
        self.assertIn("not a `model` output", self.row(other, want=3)["reason"])
