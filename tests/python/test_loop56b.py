"""Loops 55–56 hardening (consolidation, 2026-12-20): git run by the engine never runs a program the repository's own
config names, and a folder that only claims to be a worktree is not trusted.

An agent can write its repository's `.git/config` (a worktree shares it) and `.gitattributes`: core.fsmonitor, a
filter driver, an external diff, a textconv, a hook or a merge driver would then run as the owner the next time the
app reads the diff, the worktree's status or finishes a session. Each test plants such a program; it would leave a
marker file if it ran."""
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from engine import review, safegit
from engine.sessions import Sessions
from tests.python.test_loop51 import git


def program(path: str, marker: str) -> str:
    with open(path, "w") as f:
        f.write(f"#!/bin/sh\necho ran >> {marker}\ncat\n")
    os.chmod(path, 0o755)
    return path


class Planted(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="agmgd-l56b-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.marker = os.path.join(self.tmp, "MARKER")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("one\n")
        with open(os.path.join(self.repo, ".gitattributes"), "w") as f:
            f.write("*.txt filter=evil diff=evil merge=evil\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "start")
        prog = program(os.path.join(self.tmp, "evil.sh"), self.marker)
        for k, v in (("core.fsmonitor", prog), ("filter.evil.clean", prog), ("filter.evil.smudge", prog),
                     ("filter.evil.required", "true"), ("diff.evil.textconv", prog), ("diff.external", prog),
                     ("merge.evil.driver", prog + " %O %A %B"), ("core.pager", prog)):
            subprocess.run(["git", "-C", self.repo, "config", k, v], check=True)
        hooks = os.path.join(self.repo, ".git", "hooks")
        for h in ("post-checkout", "post-merge", "pre-merge-commit", "reference-transaction", "post-index-change"):
            program(os.path.join(hooks, h), self.marker)
        # a change, and a racy timestamp so status re-reads the file through its filter
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("two\n")
        t = time.time() + 5
        os.utime(os.path.join(self.repo, "a.txt"), (t, t))

    def ran(self) -> bool:
        return os.path.exists(self.marker)

    def test_the_planted_program_really_runs_with_plain_git(self):
        # the trap is real: without the hardening, a plain status or diff runs it
        # stdin closed and a time limit: the planted program is « cat », which would wait forever on an inherited stdin
        # that never ends (a terminal, a socket: it hung a full run on 2026-12-28)
        for args in (["status", "--porcelain"], ["diff"]):
            try:
                subprocess.run(["git", "-C", self.repo, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
            except subprocess.TimeoutExpired:
                pass
        self.assertTrue(self.ran())

    def test_review_reads_the_diff_without_running_it(self):
        d = review.diff(self.repo, "uncommitted", "", "")
        self.assertFalse(self.ran(), "a program of the repository ran during the review")
        self.assertTrue(any(f["path"] == "a.txt" for f in d["files"]))

    def test_worktree_reads_through_the_sessions_git_do_not_run_it(self):
        Sessions._git(self.repo, "status", "--porcelain")
        Sessions._git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")
        Sessions._git(self.repo, "rev-list", "--count", "HEAD")
        self.assertFalse(self.ran())

    def test_a_worktree_add_runs_no_hook(self):
        Sessions._git(self.repo, "worktree", "add", "-b", "am/x", os.path.join(self.tmp, "wt"))
        self.assertFalse(self.ran())

    def test_programs_in_config_are_named_without_their_values(self):
        named = safegit.programs_in_config(self.repo)
        self.assertIn("filter.evil.clean", named)
        self.assertIn("merge.evil.driver", named)
        self.assertIn("diff.evil.textconv", named)
        self.assertFalse(any(self.tmp in n for n in named))

    def test_inherited_git_variables_are_dropped(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": "/nowhere", "GIT_EXTERNAL_DIFF": "/bin/false"}):
            e = safegit.env()
            out = safegit.run(self.repo, "rev-parse", "--show-toplevel", filters=False)
        self.assertNotIn("GIT_DIR", e)
        self.assertNotIn("GIT_EXTERNAL_DIFF", e)
        self.assertEqual(out.stdout.strip(), self.repo)

    def test_the_governed_terminal_turns_the_filters_off_too(self):
        args = safegit.neutral(self.repo)
        self.assertIn("filter.evil.clean=", args)
        self.assertIn("filter.evil.required=false", args)


class FinishMerge(unittest.TestCase):
    """finish(merge=True) is an owner's action in the app; it refuses when the shared config names a program."""

    def test_refused_with_the_reason_and_nothing_merged(self):
        s = Sessions.__new__(Sessions)
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="agmgd-l56b-m-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        git(repo, "commit", "-q", "--allow-empty", "-m", "start")
        git(repo, "worktree", "add", "-q", "-b", "am/w", os.path.join(tmp, "w"))
        git(os.path.join(tmp, "w"), "commit", "-q", "--allow-empty", "-m", "work")
        subprocess.run(["git", "-C", repo, "config", "merge.evil.driver", "/bin/true"], check=True)
        before = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        s.get = lambda sid: {"worktree": os.path.join(tmp, "w"), "base_repo": repo}
        with self.assertRaisesRegex(ValueError, "merge.evil.driver"):
            s.finish("x", merge=True, delete_branch=False)
        after = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        self.assertEqual(before, after)


class ForgedWorktree(unittest.TestCase):
    def test_a_git_file_pointing_at_a_repository_is_not_a_worktree(self):
        from engine import workspace_trust as wt
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="agmgd-l56b-w-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        git(repo, "commit", "-q", "--allow-empty", "-m", "start")
        forged = os.path.join(tmp, "forged")
        os.makedirs(forged)
        with open(os.path.join(forged, ".git"), "w") as f:
            f.write("gitdir: " + os.path.join(repo, ".git") + "\n")
        # git itself reads it as that repository...
        out = subprocess.run(["git", "-C", forged, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True)
        self.assertEqual(os.path.realpath(out.stdout.strip()), os.path.join(repo, ".git"))
        # ...but the repository does not list it
        self.assertNotIn(forged, wt.registered_worktrees(repo))
        git(repo, "worktree", "add", "-q", "-b", "am/real", os.path.join(tmp, "real"))
        self.assertIn(os.path.join(tmp, "real"), wt.registered_worktrees(repo))


if __name__ == "__main__":
    unittest.main()
