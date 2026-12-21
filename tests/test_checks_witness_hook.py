"""witness-pre-commit against throwaway repositories: no network, no secret.

Every case commits through real git with the program installed as the hook, so
what is tested is that the commit is refused, not only that a function says so.
"""

import os
import shutil
import subprocess
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "witness-pre-commit")
FEED = "witness-state/countersignatures.jsonl"
GOOD = b'{"at":"2026-12-20T00:07:00Z","tree_size":1}\n'


class WitnessPreCommit(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo)
        self.env = dict((k, v) for k, v in os.environ.items() if not k.startswith("GIT_"))
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")
        self.git("init", "-q")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        hook = os.path.join(self.repo, ".git", "hooks", "pre-commit")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        shutil.copy(HOOK, hook)
        os.chmod(hook, 0o755)

    def git(self, *args):
        return subprocess.run(("git",) + args, cwd=self.repo, env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def put(self, name, data):
        path = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)

    def commit(self):
        self.git("add", "-A")
        done = self.git("commit", "-q", "-m", "m")
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def test_whole_files_commit_and_so_does_the_next_append(self):
        self.put(FEED, GOOD)
        self.assertEqual(self.commit(), (0, ""))
        self.put(FEED, GOOD * 3)
        self.put("witness-state/empty.jsonl", b"")
        self.assertEqual(self.commit(), (0, ""))

    def test_a_damaged_file_is_refused_and_nothing_is_committed(self):
        self.put(FEED, GOOD)
        self.commit()
        head = self.git("rev-parse", "HEAD").stdout
        for tail, line, said in ((b"\0" * 40, 2, "40 NUL"),
                                 (GOOD[:20], 2, "no newline"),
                                 (GOOD + b"{oops}\n", 3, "not a JSON object"),
                                 (b"[1]\n", 2, "not a JSON object"),
                                 (b"\n", 2, "not a JSON object"),
                                 (b"\xff\n", 2, "not a JSON object")):
            self.put(FEED, GOOD + tail)
            code, out = self.commit()
            self.assertNotEqual(code, 0, tail)
            self.assertIn(said, out)
            self.assertIn("line %d:" % line, out)
            self.assertNotIn("oops", out)
            self.assertEqual(self.git("rev-parse", "HEAD").stdout, head)
        self.put(FEED, GOOD * 2)
        self.assertEqual(self.commit()[0], 0)

    def test_the_staged_bytes_are_read_not_the_working_tree(self):
        self.put(FEED, GOOD + b"\0")
        self.git("add", "-A")
        self.put(FEED, GOOD)
        self.assertNotEqual(self.git("commit", "-q", "-m", "m").returncode, 0)

    def test_other_files_and_a_removal_are_not_its_business(self):
        self.put(FEED, GOOD)
        self.put("notes/x.jsonl", b"\0")
        self.put("witness-state/heads.bin", b"\0")
        self.assertEqual(self.commit()[0], 0)
        os.remove(os.path.join(self.repo, FEED))
        self.assertEqual(self.commit()[0], 0)

    def test_a_check_that_cannot_run_refuses(self):
        env = dict(self.env, GIT_DIR=os.path.join(self.repo, "nowhere"))
        done = subprocess.run([HOOK], cwd=self.repo, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 1)
        self.assertIn(b"could not run", done.stderr)


if __name__ == "__main__":
    unittest.main()
