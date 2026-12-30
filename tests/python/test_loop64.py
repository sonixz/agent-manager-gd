"""Loop 64: resume_session, a session brought back after a WSL or tmux crash, checked before and after.

Owner, 2026-12-30 (Second Brain f6090f13dfd14fcb). Every crash here is simulated on this file's own tmux server, engine
and data folder. A guard refuses to run a test, or to kill anything, if the tmux server is not that private one: never
the owner's agmgd, sessions, tunnels, database or WSL. Stand-ins play Claude Code and Codex: they keep a log of their
conversations where the real ones do, call Agent Manager's hook, and refuse a conversation they have no log of."""
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from engine import usage
from engine.api import load_token, serve
from engine.recovery import Recovery
from engine.sessions import Sessions
from engine.store import Store
from engine.tmux import Tmux
from tests.python.test_loop51 import Loop51Base

AGENT = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys, uuid
tool, args = os.path.basename(sys.argv[0]), sys.argv[1:]
home = os.environ["AGMGD_TEST_AGENTS"]
if os.path.exists(os.path.join(home, "fail")):
    print("fatal: cannot start, OPENAI_API_KEY=sk-test-" + "a1B2" * 8, flush=True); sys.exit(7)
def after(flag):
    return args[args.index(flag) + 1] if flag in args else ""
def hook(cmd, *a, **payload):
    subprocess.run(cmd if isinstance(cmd, str) else cmd + list(a), input=json.dumps(payload), text=True, shell=isinstance(cmd, str))
if tool == "claude":
    asked = after("--resume")
    conv = asked or after("--session-id")
    folder = os.path.join(os.environ["AGMGD_CLAUDE_DIR"], re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
    log = os.path.join(folder, conv + ".jsonl")
    if asked and not os.path.exists(log):
        print("No conversation found with session ID: " + asked, flush=True); sys.exit(1)
    if os.path.exists(os.path.join(home, "other")):
        conv = "00000000-dead-beef-0000-000000000000"
    cmd = json.load(open(after("--settings")))["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    if not os.path.exists(os.path.join(home, "mute")):
        hook(cmd, hook_event_name="SessionStart", session_id=conv)
    said = args[-1] if not asked and args[-2] != "--session-id" else ""
else:
    asked = args[-1] if args[:1] == ["resume"] else ""
    logs = os.path.join(os.environ["AGMGD_CODEX_DIR"], "2026", "12", "30")
    conv = asked or str(uuid.uuid4())
    log = os.path.join(logs, "rollout-2026-12-30T10-00-00-" + conv + ".jsonl")
    if asked and not os.path.exists(log):
        print("no rollout found", flush=True); sys.exit(1)
    said = args[-1] if not asked and args[-1].startswith("Agent Manager GD:") else ""
def write(line):
    os.makedirs(os.path.dirname(log), exist_ok=True)
    new = not os.path.exists(log)
    with open(log, "a") as f:
        if new and tool == "codex":
            f.write(json.dumps({"type": "session_meta", "payload": {"id": conv, "cwd": os.getcwd()}}) + "\n")
        f.write(json.dumps({"said": line}) + "\n")
    if tool == "codex":
        n = json.loads(next(a for a in args if a.startswith("notify="))[7:])
        hook(n, json.dumps({"type": "agent-turn-complete", "thread-id": conv, "last-assistant-message": "ok"}))
with open(os.path.join(home, "starts"), "a") as f:
    f.write(json.dumps({"tool": tool, "sid": os.environ.get("AGMGD_SESSION"), "pid": os.getpid(), "args": args, "cwd": os.getcwd(),
                        "secret": bool(os.environ.get("DEMO_VALUE"))}) + "\n")
print("resumed " + conv if asked else "started " + conv, flush=True)
if os.path.exists(log):
    print("remembers:", open(log).read()[-200:], flush=True)
if said:
    print("first message:", said, flush=True); write(said)
for line in sys.stdin:
    if line.strip():
        print("got:", line.strip(), flush=True); write(line.strip())
'''


@unittest.skipUnless(shutil.which("tmux"), "tmux is needed")
class Base(Loop51Base):
    def setUp(self):
        self.outer = mock.patch.dict(os.environ)
        self.outer.start()
        self.addCleanup(self.outer.stop)
        for k in [k for k in os.environ if k.startswith(("TMUX", "AGMGD_SESSION", "AGMGD_HOME", "AGMGD_PORT"))]:
            del os.environ[k]
        agents = tempfile.mkdtemp(prefix="agmgd-l64-agents-")
        self.addCleanup(shutil.rmtree, agents, True)
        self.agents = agents
        os.environ.update(AGMGD_TEST_AGENTS=agents, AGMGD_CLAUDE_DIR=os.path.join(agents, "claude"),
                          AGMGD_CODEX_DIR=os.path.join(agents, "codex"))
        super().setUp()
        for tool in ("claude", "codex"):
            with open(os.path.join(self.tmp, "bin", tool), "w") as f:
                f.write(AGENT)
        self.s.port = self.srv.server_address[1]   # never the owner's engine on 8790
        self.guard()
        self.rid = self.repo()
        self.c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto")
        self.c = self.s.mcp_clients.set(self.c["id"], repos=[self.rid], profile={"lifecycle": "own"})
        self.quick = mock.patch.multiple(Recovery, SETTLE_S=1.0, VERIFY_S=6.0)
        self.quick.start()
        self.addCleanup(self.quick.stop)

    # ---------------------------------------------------------------- the guard, and the crash
    def guard(self) -> int:
        """The pid of this test's own tmux server; anything else stops the test before it acts."""
        self.assertNotEqual(self.tmux.socket, "agmgd")
        self.assertNotIn("TMUX", self.tmux.env)
        self.assertEqual(self.tmux.env["TMUX_TMPDIR"], self.tmp)
        path, pid = self.tmux.run("display-message", "-p", "#{socket_path}\t#{pid}").strip().split("\t")
        self.assertTrue(os.path.realpath(path).startswith(os.path.realpath(self.tmp) + "/"), path)
        self.assertNotEqual(self.s.port, 8790)
        return int(pid)

    def crash(self):
        """What a WSL crash leaves: the tmux server and every program in it killed at once (SIGKILL: no goodbye, a stale
        socket), then a new engine on the same data."""
        pid = self.guard()
        panes = [t.pane_pid for t in self.tmux.sessions().values()]
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            self.assertIn(self.tmux.socket.encode(), f.read())
        kids = [int(x) for p in panes for x in subprocess.run(["pgrep", "-P", str(p)], capture_output=True, text=True).stdout.split()]
        for p in [pid] + panes + kids:
            try:
                os.kill(p, signal.SIGKILL)
            except ProcessLookupError:
                pass
        end = time.monotonic() + 5
        while self.tmux.sessions() and time.monotonic() < end:
            time.sleep(0.05)
        self.srv.shutdown()
        self.tmux = Tmux("agmgd-l51", tmpdir=self.tmp)
        self.s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), self.tmux, self.tmp, brain=self.brain)
        self.srv = serve(self.s, load_token(self.tmp), 0)
        self.s.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    # ---------------------------------------------------------------- helpers
    def until(self, ok, what, s=10):
        end = time.monotonic() + s
        while time.monotonic() < end:
            if ok():
                return
            time.sleep(0.05)
        self.fail("not seen in time: " + what)

    def working(self, tool="claude", say="the plan is B", **kw):
        """A session of the client that said something: its conversation has a log."""
        d = self.s.client_start(self.c, {"name": f"Work {tool}", "tool": tool, "repo": self.rid, "worktree": True, **kw})
        sid = d["id"]
        self.until(lambda: "started" in self.s.preview(sid), "the agent's start")
        if say:
            self.s.send(sid, say)
            self.until(lambda: usage.conversation_file(tool, str(self.s.hook_state(sid).get("conversation") or "-")), "its log")
        return sid

    def resume(self, sid, **a):
        return self.client(self.c["id"], [("resume_session", {"id": sid, **a})])[0]

    def snap(self, sid):
        rec = self.s.store.get(sid)
        return rec, self.s.recovery._read_hook(sid), [c["conversation"] for c in self.s.store.conversations(sid)]

    def starts(self, sid):
        with open(os.path.join(self.agents, "starts")) as f:
            return [r for r in map(json.loads, f) if r["sid"] == sid]

    def flag(self, name):
        open(os.path.join(self.agents, name), "w").close()

    def audit(self):
        return [a for a in self.s.lifecycle.history(500) if a["event"] == "resume"]


class AfterACrash(Base):
    def comes_back(self, tool):
        sid = self.working(tool)
        d = self.s.get(sid)
        conv, prof = self.s.hook_state(sid)["conversation"], self.s.launch_profile(sid)
        subprocess.run(["git", "-C", d["worktree"], "checkout", "-q", "-b", "feature/moved"], check=True)   # not the one it began on
        with open(os.path.join(d["worktree"], "draft.txt"), "w") as f:
            f.write("not committed\n")
        self.crash()
        self.assertEqual(self.s.get(sid)["state"], "missing")
        ready, out, again = self.client(self.c["id"], [("resume_session", {"id": sid, "check_only": True}),
                                                       ("resume_session", {"id": sid}), ("resume_session", {"id": sid})])
        self.assertEqual((ready["status"], ready["native"]["conversation"], ready["branch"]), ("ready", conv, "feature/moved"), ready)
        self.assertEqual((out.get("status"), out["id"], out["conversation"], out["same_conversation"]), ("resumed", sid, conv, True), out)
        self.assertEqual(out["kept"], {"id": True, "folder": True, "branch": "feature/moved", "branch_same": True, "profile_same": True})
        self.assertEqual(self.s.launch_profile(sid), prof)
        now = self.s.get(sid)
        self.assertEqual((now["cwd"], now["worktree"], now["state"]), (d["cwd"], d["worktree"], "running"))
        head = subprocess.run(["git", "-C", d["worktree"], "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(head, "feature/moved")
        self.assertTrue(os.path.exists(os.path.join(d["worktree"], "draft.txt")))
        self.until(lambda: "the plan is B" in self.s.preview(sid), "its earlier conversation")
        self.assertEqual((again["status"], again["already_active"]), ("already_active", True))
        self.assertEqual(len(self.starts(sid)), 2)           # the first start, and one resume
        self.assertEqual(self.starts(sid)[1]["cwd"], d["cwd"])
        return sid, conv, out

    def test_claude_code_comes_back_on_its_conversation_verified(self):
        sid, conv, out = self.comes_back("claude")
        self.assertEqual(out["continuity"], "verified")      # its own hook said which conversation it opened
        self.assertIn(conv, self.starts(sid)[1]["args"])
        self.assertEqual([a["result"] for a in self.audit()], ["resumed", "already_active"])
        self.assertEqual(self.s.get(sid)["revived"]["by_name"], "ChatGPT")   # the owner sees who brought it back

    def test_codex_comes_back_on_its_thread_and_says_unverified_until_its_next_turn(self):
        sid, conv, out = self.comes_back("codex")
        self.assertEqual(out["continuity"], "unverified")
        self.s.send(sid, "go on")
        self.until(lambda: self.s.hook_state(sid).get("conversation") == conv, "its next turn")
        self.assertEqual(self.resume(sid)["continuity"], "verified")

    def test_a_stopped_session_comes_back_and_its_stop_note_goes(self):
        sid = self.working()
        self.s.stop(sid, "lunch")
        self.assertEqual(self.s.get(sid)["stopped"]["reason"], "lunch")
        self.assertEqual(self.resume(sid)["status"], "resumed")
        self.assertIsNone(self.s.get(sid)["stopped"])

    def test_an_active_session_is_left_alone(self):
        sid = self.working()
        pid = self.tmux.sessions()[self.s.tmux_name(sid)].pane_pid
        self.assertEqual(self.resume(sid)["status"], "already_active")
        self.assertEqual(self.resume(sid, mode="contextual")["status"], "already_active")
        self.assertEqual(self.tmux.sessions()[self.s.tmux_name(sid)].pane_pid, pid)

    def test_ten_calls_at_once_open_one_terminal(self):
        sid = self.working()
        self.crash()
        got, gate = [], threading.Barrier(10)

        def one(i):
            gate.wait()
            if i == 0:     # the other ways in go through the same lock
                try:
                    got.append(self.s.revive(sid, self.owner["id"])["state"])
                except ValueError as e:
                    got.append("running" if "running" in str(e) else str(e))
            else:
                got.append(self.s.recovery.resume(sid, self.c)["status"])
        ts = [threading.Thread(target=one, args=(i,)) for i in range(10)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        self.assertEqual(len(got), 10)
        self.assertLessEqual(set(got), {"resumed", "in_progress", "already_active", "running"}, got)
        self.assertLessEqual(got.count("resumed"), 1)
        self.assertEqual(len(self.starts(sid)), 2)            # one start before the crash, one after


class Refusals(Base):
    def refused(self, sid, code, **a):
        before = self.snap(sid)
        r = self.resume(sid, **a)
        self.assertEqual(r.get("code"), code, r)
        self.assertTrue(r["error"])
        self.assertEqual(self.snap(sid), before)
        self.assertNotIn(self.s.tmux_name(sid), self.tmux.sessions())
        self.assertEqual((self.audit()[-1]["result"], self.audit()[-1]["code"]), ("refused", code))
        return r

    def test_access(self):
        sid = self.working()
        mine = self.s.create("The owner's", "claude", self.s.repos.get(self.rid)["local_path"], repo=self.rid)["id"]
        self.crash()
        cid = self.c["id"]
        self.s.mcp_clients.set(cid, profile={"lifecycle": "off"})             # ChatGPT's real setting
        for a in ({}, {"check_only": True}, {"mode": "contextual"}):
            r = self.refused(sid, "lifecycle_off", **a)
            self.assertNotIn("checks", r)                                     # nothing more is said
        self.assertEqual(self.s.mcp_clients.get(cid)["profile"]["lifecycle"], "off")
        self.s.mcp_clients.set(cid, profile={"lifecycle": "own"})
        self.refused(mine, "not_yours")
        self.s.store.update(sid, client="another")
        self.s.mcp_clients.set(cid, profile={"lifecycle": "owner"})
        self.refused(sid, "not_yours")                                        # another client's: never
        self.s.store.update(sid, client=cid, role="orchestrator")
        self.refused(sid, "orchestrator")
        self.s.store.update(sid, role="", level="full")
        self.refused(sid, "above_cap")
        self.s.store.update(sid, level="auto")
        other = self.s.mcp_clients.set(self.s.mcp_clients.add("Other", level="drive", cap="auto")["id"], repos=[self.rid])
        self.s.lend(other["id"], sid)
        self.refused(sid, "lent")
        self.s.take_back(sid)
        self.s.mcp_clients.set(cid, repos=[])
        self.refused(sid, "repo_not_allowed")
        reader = self.s.mcp_clients.add("Reader", level="read")
        tools, (r,) = self.client(reader["id"], [("resume_session", {"id": sid})], list_tools=True)
        self.assertNotIn("resume_session", tools)
        self.assertIn("only read", r["error"])
        self.assertEqual(len(self.starts(sid)), 1)

    def test_listed_for_a_driver_and_an_unknown_or_archived_session(self):
        sid = self.working()
        tools, (none,) = self.client(self.c["id"], [("resume_session", {"id": "nope"})], list_tools=True)
        self.assertIn("resume_session", tools)
        self.assertIn("no such session", none["error"])
        self.s.archive(sid)
        self.assertIn("restore_session", self.refused(sid, "archived")["action"])
        shell = self.s.create("Shell", "shell", self.s.repos.get(self.rid)["local_path"], repo=self.rid, client=self.c["id"])["id"]
        self.s.stop(shell)
        self.refused(shell, "no_conversation_tool")
        self.refused(shell, "bad_mode", mode="fork")

    def test_the_worktree_is_gone_or_is_not_its_own_any_more(self):
        sid = self.working()
        self.crash()
        wt = self.s.store.get(sid)["worktree"]
        shutil.move(wt, wt + ".away")
        r = self.refused(sid, "worktree_not_ready")
        self.assertIn("git worktree add", r["action"])
        self.assertNotIn(self.tmp, json.dumps(r))                             # no path of the owner's computer
        self.assertFalse(os.path.exists(wt))                                  # never made again by itself
        self.refused(sid, "worktree_not_ready", mode="contextual")
        os.makedirs(wt)                                                       # an empty folder took its place
        self.refused(sid, "worktree_not_ready")
        subprocess.run(["git", "init", "-q", wt], check=True)                 # then another repository
        self.refused(sid, "repo_not_ready")
        shutil.rmtree(wt)
        shutil.move(wt + ".away", wt)
        self.assertEqual(self.resume(sid)["status"], "resumed")

    def test_the_program_or_tmux_is_missing(self):
        sid = self.working()
        self.crash()
        real = shutil.which
        with mock.patch("engine.recovery.shutil.which", lambda n: None if n == "claude" else real(n)):
            self.assertIn("PATH", self.refused(sid, "cli_not_ready")["action"])
        with mock.patch.object(self.tmux, "available", return_value=False):
            self.refused(sid, "tmux_not_ready")

    def test_its_agent_outlived_its_terminal(self):
        sid = self.working()
        self.crash()
        fake = os.path.join(self.tmp, "claude")
        with open(fake, "w") as f:
            f.write("import time; time.sleep(60)")
        p = subprocess.Popen(["python3", fake, "--settings", os.path.join(self.tmp, "sessions", sid, "claude-settings.json")])
        try:
            self.assertIn(str(p.pid), self.refused(sid, "process_not_ready")["error"])
        finally:
            p.kill()
            p.wait()
        self.assertEqual(self.resume(sid)["status"], "resumed")

    def test_the_limit_of_running_children(self):
        boss = self.working()
        kid = self.s.create("Kid", "claude", "", repo=self.rid, parent=boss)["id"]
        self.until(lambda: "started" in self.s.preview(kid), "the kid")
        self.s.send(kid, "hello")
        self.until(lambda: usage.conversation_file("claude", self.s.last_conversation(kid)), "its log")
        self.s.stop(kid)
        with mock.patch("engine.sessions.MAX_RUNNING_CHILDREN", 0):
            self.refused(kid, "limit_reached")
        self.assertEqual(self.resume(kid)["status"], "resumed")


class NoNativeWay(Base):
    def test_nothing_was_said_then_the_contextual_way_only_when_asked(self):
        for tool in ("claude", "codex"):
            with self.subTest(tool):
                sid = self.working(tool, say="")
                self.crash()
                before = self.snap(sid)
                r = self.resume(sid)
                self.assertEqual(r["code"], "native_unavailable", r)
                self.assertIn("mode: contextual", r["action"])
                self.assertEqual((r["native"]["possible"], r["contextual"]["possible"]), (False, True))
                self.assertIn("the Second Brain", r["contextual"]["sources"])
                self.assertEqual(self.snap(sid), before)
                self.assertNotIn(self.s.tmux_name(sid), self.tmux.sessions())     # no blank agent, no picker
                self.assertEqual(self.resume(sid, check_only=True)["status"], "contextual_only")
                out = self.resume(sid, mode="contextual")
                self.assertEqual((out["status"], out["id"], out["same_conversation"]), ("resumed_contextual", sid, False), out)
                self.assertIn("NEW conversation", out["note"])
                self.assertTrue(out["kept"]["profile_same"] and out["kept"]["branch_same"])
                said = self.starts(sid)[-1]["args"][-1]
                self.assertIn("never say that you remember it", said)
                self.assertIn("second-brain", said)
                self.assertTrue(self.s.get(sid)["revived"]["fresh"])

    def test_a_log_that_was_removed_or_belongs_to_another_folder(self):
        sid = self.working()
        conv = self.s.hook_state(sid)["conversation"]
        self.crash()
        log = usage.conversation_file("claude", conv)
        away = os.path.join(self.agents, "claude", "-somewhere-else")
        os.makedirs(away)
        shutil.move(log, away)
        self.assertIn("another folder", self.resume(sid)["error"])
        shutil.move(os.path.join(away, conv + ".jsonl"), log)
        self.assertEqual(self.resume(sid, mode="contextual")["code"], "native_possible")   # never lost by mistake
        os.remove(log)
        self.assertEqual(self.resume(sid)["code"], "native_unavailable")

    def test_a_hook_file_cannot_smuggle_an_option(self):
        sid = self.working()
        self.crash()
        for bad in ("--dangerously-skip-permissions", "../../x", "*", "a b; id"):
            with open(os.path.join(self.tmp, "state", sid + ".json"), "w") as f:
                json.dump({"state": "done", "conversation": bad}, f)
            self.assertEqual(self.resume(sid)["code"], "native_unavailable", bad)
        self.assertEqual(len(self.starts(sid)), 1)


class FailedLaunch(Base):
    def test_a_program_that_ends_at_once_leaves_everything_as_it_was(self):
        for how in ("missing", "stopped", "contextual"):
            with self.subTest(how):
                sid = self.working(say="" if how == "contextual" else "hello")
                self.s.stop(sid, "why it was stopped") if how != "missing" else self.crash()
                before = self.snap(sid)
                self.flag("fail")
                r = self.resume(sid, **({"mode": "contextual"} if how == "contextual" else {}))
                os.remove(os.path.join(self.agents, "fail"))
                self.assertEqual(r["code"], "launch_failed", r)
                self.assertNotIn("a1B2a1B2", json.dumps(r) + json.dumps(self.audit()))   # what it printed is masked
                self.assertEqual(self.snap(sid), before)
                self.assertNotIn(self.s.tmux_name(sid), self.tmux.sessions())
                self.assertEqual(self.audit()[-1]["result"], "failed")
                if how == "stopped":
                    self.assertEqual(self.s.get(sid)["stopped"]["reason"], "why it was stopped")
                if how != "contextual":
                    self.assertEqual(self.resume(sid)["status"], "resumed")               # and it can be tried again

    def test_tmux_refuses(self):
        sid = self.working()
        self.crash()
        before = self.snap(sid)
        with mock.patch.object(self.tmux, "new_session", side_effect=RuntimeError("tmux new-session: no space")):
            self.assertEqual(self.resume(sid)["code"], "launch_failed")
        self.assertEqual(self.snap(sid), before)

    def test_a_stop_seen_before_its_note_is_not_a_failure(self):
        sid = self.working()
        self.crash()
        self.flag("mute")
        real, got = self.s.tmux.kill, []

        def slow(name):   # the terminal is gone, its stop note is not written yet
            real(name)
            time.sleep(1.5)
        t = threading.Thread(target=lambda: got.append(self.resume(sid)))
        t.start()
        self.until(lambda: self.s._running(sid), "its start")
        with mock.patch.object(self.s.tmux, "kill", slow):
            self.s.stop(sid, "not now")
        t.join(30)
        self.assertEqual(got[0]["code"], "stopped_meanwhile")
        self.assertEqual(self.s.get(sid)["stopped"]["reason"], "not now")

    def test_stopped_by_the_owner_while_it_starts_stays_stopped(self):
        sid = self.working()
        self.crash()
        self.flag("mute")
        got = []
        t = threading.Thread(target=lambda: got.append(self.resume(sid)))
        t.start()
        self.until(lambda: self.s._running(sid), "its start")
        self.s.stop(sid, "not now")
        t.join(30)
        self.assertEqual(got[0]["code"], "stopped_meanwhile")
        self.assertEqual(self.s.get(sid)["stopped"]["reason"], "not now")

    def test_another_conversation_is_said_never_hidden(self):
        sid = self.working()
        self.crash()
        self.flag("other")
        out = self.resume(sid)
        self.assertEqual((out["continuity"], out["same_conversation"]), ("different", False))
        self.assertIn("ANOTHER", out["note"])


class NoLeak(Base):
    def test_a_secret_goes_to_the_session_and_nowhere_else(self):
        value = "zq-" + "7Kd9" * 8
        self.s.vault.set("DEMO_VALUE", value)
        self.c = self.s.mcp_clients.set(self.c["id"], profile={"secrets": ["DEMO_VALUE"]})
        sid = self.working(secrets=["DEMO_VALUE"])
        self.crash()
        check, out = self.client(self.c["id"], [("resume_session", {"id": sid, "check_only": True}), ("resume_session", {"id": sid})])
        self.assertEqual(out["status"], "resumed", out)
        self.assertTrue(self.starts(sid)[-1]["secret"])      # it has what it had
        with open(self.s.lifecycle.audit_path) as f:
            written = f.read()
        for text in (json.dumps(check), json.dumps(out), written):
            self.assertNotIn(value, text)
            self.assertNotIn(self.tmp, text)
            self.assertNotIn(self.s.store.get(sid)["brain_client"], text)


if __name__ == "__main__":
    unittest.main()
