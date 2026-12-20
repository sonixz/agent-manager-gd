"""Loop 55: Claude Code's workspace trust for the repositories the owner ticks, and « awaiting_trust » otherwise.

Incident (owner, 2026-12-05, Second Brain 6396526a39924084): the first session of a freshly provisioned repository
showed Claude Code's « Yes, I trust this folder » and waited for the owner while it looked active.

A stand-in for Claude Code (never the real one here) behaves as Claude Code 2.1.337 was seen to: it reads its own
configuration file (a temporary one: never the owner's ~/.claude.json), asks « Accessing workspace: … » with
« No, exit » selected unless the repository's main checkout is trusted, and records the trust itself when answered."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from engine import workspace_trust as wt
from engine.mcp_agents import DONE
from tests.python.test_loop51 import Loop51Base, git

STANDIN = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, termios, tty
CONFIG = %r
cwd = os.environ.get("PWD") or os.getcwd()
out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
root = os.path.dirname(out.stdout.strip()) if out.returncode == 0 else os.path.realpath(cwd)
def load():
    try:
        return json.load(open(CONFIG))
    except Exception:
        return {}
def trusted():
    p = load().get("projects", {})
    return any(p.get(k, {}).get("hasTrustDialogAccepted") for k in (root, os.path.realpath(cwd)))
def ready():
    print("STANDIN READY in " + cwd, flush=True)
    for line in sys.stdin:
        print("got:", line.strip(), flush=True)
    sys.exit(0)
if trusted():
    ready()
sel = 0
def draw():
    sys.stdout.write("\x1b[2J\x1b[H Accessing workspace:\r\n " + cwd + "\r\n Quick safety check: Is this a project you created or one you trust?\r\n")
    sys.stdout.write((" ❯ No, exit\r\n   Yes, I trust this folder\r\n" if sel == 0 else "   No, exit\r\n ❯ Yes, I trust this folder\r\n"))
    sys.stdout.write(" Enter to confirm · Esc to cancel\r\n")
    sys.stdout.flush()
fd = sys.stdin.fileno()
old = termios.tcgetattr(fd)
tty.setraw(fd)
draw()
buf = b""
try:
    while True:
        buf += os.read(fd, 16)
        if buf.endswith(b"\x1b[B"):
            sel, buf = 1, b""
        elif buf.endswith(b"\x1b[A"):
            sel, buf = 0, b""
        elif buf.endswith(b"\r") or buf.endswith(b"\n"):
            break
        draw()
finally:
    termios.tcsetattr(fd, termios.TCSADRAIN, old)
if sel == 0:
    sys.exit(1)
c = load()
c.setdefault("projects", {}).setdefault(root, {})["hasTrustDialogAccepted"] = True
json.dump(c, open(CONFIG, "w"))
sys.stdout.write("\x1b[2J\x1b[H")
ready()
'''


def wait_for(fn, timeout=12.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.2)
    return fn()


class TrustBase(Loop51Base):
    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.config = os.path.join(self.tmp, "claude-config", ".claude.json")
        os.makedirs(os.path.dirname(self.config))
        with open(self.config, "w") as f:
            json.dump({"numStartups": 3, "oauthAccount": {"note": "kept as it is"},
                       "projects": {"/somewhere/else": {"hasTrustDialogAccepted": True, "allowedTools": ["x"]}}}, f)
        os.chmod(self.config, 0o600)
        self.s.trust.config = wt.ClaudeConfig(self.config)
        with open(os.path.join(self.tmp, "bin", "claude"), "w") as f:
            f.write(STANDIN % self.config)

    def project(self, name="proj"):
        """A local repository connected to Agent Manager, its folder the owner's own clone."""
        bare = os.path.join(self.tmp, name + ".git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", bare], check=True)
        work = os.path.join(self.tmp, "code", name)
        os.makedirs(work)
        git(work, "init", "-q", "-b", "main")
        git(work, "commit", "-q", "--allow-empty", "-m", "start")
        git(work, "remote", "add", "origin", "file://" + bare)
        return self.s.repos.add("file://" + bare, local_path=work)["id"], work

    def cfg(self):
        with open(self.config) as f:
            return json.load(f)

    def screen(self, sid):
        return self.s.tmux.capture(self.s.tmux_name(sid), 40)


class RootChecks(TrustBase):
    def test_a_real_main_checkout_is_accepted(self):
        _, work = self.project()
        t = wt.check_root(work)
        self.assertEqual(t["path"], work)
        self.assertTrue(wt.same_folder(t))

    def test_links_subfolders_worktrees_and_plain_folders_are_refused(self):
        _, work = self.project()
        link = os.path.join(self.tmp, "link-to-proj")
        os.symlink(work, link)
        with self.assertRaisesRegex(ValueError, "link"):
            wt.check_root(link)
        hop = os.path.join(self.tmp, "hop")
        os.symlink(os.path.join(self.tmp, "code"), hop)
        with self.assertRaisesRegex(ValueError, "link"):
            wt.check_root(os.path.join(hop, "proj"))            # a link further up the path
        os.makedirs(os.path.join(work, "sub"))
        with self.assertRaisesRegex(ValueError, "main checkout"):
            wt.check_root(os.path.join(work, "sub"))
        tree = os.path.join(self.tmp, "code", "proj-wt")
        git(work, "worktree", "add", "-q", tree, "-b", "side")
        with self.assertRaisesRegex(ValueError, "main checkout"):
            wt.check_root(tree)                                   # its .git is a file: the main checkout is the target
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        with self.assertRaisesRegex(ValueError, "main checkout"):
            wt.check_root(plain)
        with self.assertRaisesRegex(ValueError, "canonical"):
            wt.check_root(work + "/../proj")
        with self.assertRaisesRegex(ValueError, "home|root"):
            wt.check_root(os.path.realpath(os.path.expanduser("~")))
        with self.assertRaisesRegex(ValueError, "home|root"):
            wt.check_root("/")

    def test_a_folder_others_can_change_is_refused(self):
        if wt._loose_mount(self.tmp):
            self.skipTest("on a Windows drive the mode bits mean nothing")
        _, work = self.project()
        os.chmod(work, 0o777)
        try:
            with self.assertRaisesRegex(ValueError, "any user"):
                wt.check_root(work)
        finally:
            os.chmod(work, 0o755)


class ConfigWrites(TrustBase):
    def test_one_key_changes_everything_else_stays(self):
        c = wt.ClaudeConfig(self.config)
        self.assertEqual(c.set_trust("/a/b", True), {"changed": True, "before": None})
        d = self.cfg()
        self.assertTrue(d["projects"]["/a/b"]["hasTrustDialogAccepted"])
        self.assertEqual(d["oauthAccount"], {"note": "kept as it is"})
        self.assertEqual(d["projects"]["/somewhere/else"], {"hasTrustDialogAccepted": True, "allowedTools": ["x"]})
        self.assertEqual(stat.S_IMODE(os.stat(self.config).st_mode), 0o600)
        self.assertFalse(os.path.exists(self.config + ".lock"))
        self.assertEqual(c.set_trust("/a/b", True)["changed"], False)      # already: nothing written
        c.set_trust("/a/b", None)                                            # put back as it was
        self.assertNotIn("hasTrustDialogAccepted", self.cfg()["projects"]["/a/b"])
        self.assertEqual([f for f in os.listdir(os.path.dirname(self.config)) if ".tmp" in f], [])

    def test_a_write_by_claude_code_meanwhile_is_not_lost(self):
        c = wt.ClaudeConfig(self.config)
        real_read, done = c._read, []

        def read_then_claude_writes():
            got = real_read()
            if not done:   # Claude Code rewrites its file between our read and our replace
                done.append(1)
                d = json.load(open(self.config))
                d["numStartups"] = 4
                time.sleep(0.02)
                with open(self.config, "w") as f:
                    json.dump(d, f, indent=1)
            return got
        c._read = read_then_claude_writes
        self.assertTrue(c.set_trust("/a/b", True)["changed"])
        d = self.cfg()
        self.assertEqual(d["numStartups"], 4)
        self.assertTrue(d["projects"]["/a/b"]["hasTrustDialogAccepted"])

    def test_an_unreadable_or_missing_file_is_never_written(self):
        missing = wt.ClaudeConfig(os.path.join(self.tmp, "nothing.json"))
        with self.assertRaises(FileNotFoundError):
            missing.set_trust("/a/b", True)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "nothing.json")))
        with open(self.config, "w") as f:
            f.write("{broken")
        with self.assertRaises(ValueError):
            wt.ClaudeConfig(self.config).set_trust("/a/b", True)
        self.assertEqual(open(self.config).read(), "{broken")

    def test_tests_never_point_at_the_owners_file(self):
        self.assertIn("agmgd-tests-no-claude-config", wt.config_path())


class Policy(TrustBase):
    def test_off_by_default_and_only_connected_repositories(self):
        self.assertEqual(self.s.trust.policy(), {"repos": [], "provisioned": False})
        rid, _ = self.project()
        with self.assertRaises(ValueError):
            self.s.trust.set_policy({"repos": ["nope"]})
        with self.assertRaises(ValueError):
            self.s.trust.set_policy({"all": True})
        self.assertEqual(self.s.trust.set_policy({"repos": [rid]})["repos"], [rid])
        self.s.repos.disconnect(rid)
        self.assertEqual(self.s.trust.policy()["repos"], [])                # disconnected: no longer trusted
        self.assertEqual(self.s.trust.history()[-1]["event"], "policy")

    def test_provisioned_repositories_only_when_the_owner_says_so(self):
        rid, _ = self.project()
        self.assertFalse(self.s.trust.add_provisioned(rid, "c1"))
        self.s.trust.set_policy({"provisioned": True})
        self.assertTrue(self.s.trust.add_provisioned(rid, "c1"))
        self.assertEqual(self.s.trust.policy()["repos"], [rid])

    def test_the_api_is_the_owners(self):
        import urllib.request
        port = self.srv.server_address[1]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/workspace-trust", data=b'{"provisioned": true}', method="POST")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(e.exception.code, 401)
        self.assertFalse(self.s.trust.policy()["provisioned"])


class Launches(TrustBase):
    """The end-to-end path: a session is started the way the app and the clients start it, in a tmux of the test's own."""

    def test_not_ticked_it_awaits_trust_never_working_then_the_owner_approves(self):
        rid, work = self.project()
        d = self.s.create("First session", "claude", work, brain=False)
        sid = d["id"]
        self.assertTrue(wait_for(lambda: "Accessing workspace" in self.screen(sid)))
        g = self.s.get(sid)
        self.assertEqual(g["activity"], "awaiting_trust")
        self.assertIn(work, g["message"])
        self.assertIn("awaiting_trust", DONE)                                # wait_for_session hands it back
        st = self.s.launch_state(sid)["workspace_trust"]
        self.assertEqual(st["state"], "awaiting_trust")
        self.assertEqual(st["launch"]["state"], "not_covered")
        self.assertNotIn(work, self.cfg()["projects"])                       # nothing written by Agent Manager
        with self.assertRaisesRegex(ValueError, "trust"):
            self.s.send(sid, "hello")                                        # Enter would answer « No, exit »
        self.assertIn("Accessing workspace", self.screen(sid))
        out = self.s.approve_trust(sid)
        self.assertEqual(out["folder"], work)
        self.assertTrue(wait_for(lambda: "STANDIN READY" in self.screen(sid)))
        self.assertNotEqual(self.s.get(sid)["activity"], "awaiting_trust")
        self.assertTrue(self.cfg()["projects"][work]["hasTrustDialogAccepted"])   # written by « Claude Code » itself
        ev = [e for e in self.s.trust.history(sid) if e["event"] == "approve"]
        self.assertEqual(ev[-1]["result"], "answered")
        with self.assertRaisesRegex(ValueError, "not asking"):
            self.s.approve_trust(sid)                                        # nothing typed into a running agent

    def test_ticked_the_first_session_starts_without_a_question(self):
        rid, work = self.project()
        self.s.trust.set_policy({"repos": [rid]})
        d = self.s.create("First session", "claude", work, brain=False)
        self.assertTrue(wait_for(lambda: "STANDIN READY" in self.screen(d["id"])))
        self.assertNotIn("Accessing workspace", self.screen(d["id"]))
        self.assertTrue(self.cfg()["projects"][work]["hasTrustDialogAccepted"])
        self.assertEqual(self.cfg()["oauthAccount"], {"note": "kept as it is"})
        launch = self.s.trust.history(d["id"])[-1]
        self.assertEqual((launch["state"], launch["repo"], launch["path"]), ("pre_trusted", rid, work))
        st = self.s.launch_state(d["id"])["workspace_trust"]
        self.assertEqual(st["launch"]["state"], "pre_trusted")
        self.assertNotEqual(self.s.get(d["id"])["activity"], "awaiting_trust")
        # a second session: already trusted, nothing written again
        before = os.stat(self.config).st_mtime_ns
        d2 = self.s.create("Second", "claude", work, brain=False)
        self.assertEqual(self.s.trust.history(d2["id"])[-1]["state"], "trusted")
        self.assertEqual(os.stat(self.config).st_mtime_ns, before)

    def test_a_worktree_of_a_ticked_repository_uses_its_main_checkout(self):
        rid, work = self.project()
        self.s.trust.set_policy({"repos": [rid]})
        d = self.s.create("In a worktree", "claude", work, worktree=True, brain=False)
        self.assertNotEqual(d["cwd"], work)
        self.assertTrue(wait_for(lambda: "STANDIN READY" in self.screen(d["id"])))
        self.assertEqual(self.s.trust.history(d["id"])[-1]["path"], work)
        self.assertNotIn(d["cwd"], self.cfg()["projects"])                   # only the main checkout is written

    def test_another_repository_is_not_trusted_by_the_ticked_one(self):
        rid, _ = self.project("one")
        _, other = self.project("two")
        self.s.trust.set_policy({"repos": [rid]})
        d = self.s.create("Other", "claude", other, brain=False)
        self.assertTrue(wait_for(lambda: self.s.get(d["id"])["activity"] == "awaiting_trust"))
        self.assertNotIn(other, self.cfg()["projects"])

    def test_a_folder_that_only_claims_to_be_a_worktree_is_refused(self):
        # consolidation 2026-12-20: a .git file elsewhere naming the repository is not one of its worktrees
        rid, work = self.project()
        self.s.trust.set_policy({"repos": [rid]})
        forged = os.path.join(self.tmp, "forged")
        os.makedirs(forged)
        with open(os.path.join(forged, ".git"), "w") as f:
            f.write("gitdir: " + os.path.join(work, ".git") + "\n")
        out = self.s.trust.prepare("x", forged, rid)
        self.assertEqual(out["state"], "refused")
        self.assertIn("neither inside the repository nor one of its worktrees", out["detail"])
        self.assertNotIn("hasTrustDialogAccepted", self.cfg()["projects"].get(work, {}))

    def test_a_folder_swapped_during_the_write_is_put_back(self):
        rid, work = self.project()
        self.s.trust.set_policy({"repos": [rid]})
        with mock.patch.object(wt, "same_folder", return_value=False):
            out = self.s.trust.prepare("x", work, rid)
        self.assertEqual(out["state"], "refused")
        self.assertNotIn("hasTrustDialogAccepted", self.cfg()["projects"].get(work, {}))

    def test_a_connected_folder_reached_through_a_link_is_refused(self):
        rid, work = self.project()
        link = os.path.join(self.tmp, "via-link")
        os.symlink(work, link)
        self.s.repos._set(rid, local_path=link)
        self.s.trust.set_policy({"repos": [rid]})
        out = self.s.trust.prepare("x", work, rid)
        self.assertEqual(out["state"], "refused")
        self.assertIn("link", out["detail"])
        self.assertNotIn(link, self.cfg()["projects"])
        self.assertNotIn(work, self.cfg()["projects"])

    def test_approve_refuses_a_question_about_another_folder(self):
        _, work = self.project()
        d = self.s.create("First", "claude", work, brain=False)
        self.assertTrue(wait_for(lambda: self.s.get(d["id"])["activity"] == "awaiting_trust"))
        with self.assertRaisesRegex(ValueError, "not this session's folder"):
            self.s.trust.approve(d["id"], lambda: " Accessing workspace:\n /elsewhere\n ❯ No, exit\n   Yes, I trust this folder",
                                 lambda k: self.fail("no key may be sent"), work)

    def test_other_tools_are_left_alone(self):
        rid, work = self.project()
        self.s.trust.set_policy({"repos": [rid]})
        d = self.s.create("Codex", "codex", work, brain=False)
        self.assertEqual(self.s.trust.history(d["id"]), [])
        self.assertNotIn(work, self.cfg()["projects"])

    def test_the_owner_answers_through_the_api(self):
        import urllib.request
        _, work = self.project()
        d = self.s.create("First", "claude", work, brain=False)
        self.assertTrue(wait_for(lambda: self.s.get(d["id"])["activity"] == "awaiting_trust"))
        port = self.srv.server_address[1]
        from engine.api import load_token
        req = urllib.request.Request(f"http://127.0.0.1:{port}/sessions/{d['id']}/trust", data=b"{}", method="POST",
                                     headers={"Authorization": "Bearer " + load_token(self.tmp)})
        self.assertTrue(json.load(urllib.request.urlopen(req, timeout=20))["approved"])
        self.assertTrue(wait_for(lambda: "STANDIN READY" in self.screen(d["id"])))


class ScreenReading(unittest.TestCase):
    def test_the_question_as_claude_code_2_1_337_shows_it(self):
        screen = ("────\n Accessing workspace:\n /tmp/x/repo\n Quick safety check: Is this a project you created or one you trust?\n"
                  " ❯ No, exit\n   Yes, I trust this folder\n Enter to confirm · Esc to cancel")
        self.assertEqual(wt.prompt_folder(screen), "/tmp/x/repo")
        self.assertTrue(wt.SELECTED_NO.search(screen))
        self.assertFalse(wt.SELECTED_YES.search(screen))
        self.assertEqual(wt.prompt_folder(" ▝▝   ▝▝   /tmp/x/repo\n❯ Try \"edit <filepath> to…\""), "")


if __name__ == "__main__":
    unittest.main()
