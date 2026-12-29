"""Loop 56: governed terminals for clients from outside. Stand-in programs only (a curses menu, a failing program, a
sleeper, an argument printer), in a private tmux server; the owner's real programs and tunnels are never run.

Owner, 2026-12-05: « Default disabled for external MCP clients; require explicit per-client terminal permission and
owner-approved repo/workdir; no command execution absent that permission. … Avoid offering blanket unrestricted shell
by accident. »"""
import json
import os
import subprocess
import time

from engine.terminal import Refused
from tests.python.test_loop51 import Loop51Base

CURSES_MENU = """#!/usr/bin/env python3
import curses
ITEMS = ["alpha tunnel", "beta tunnel", "gamma tunnel"]
def main(w):
    curses.curs_set(0)
    sel, chosen = 0, ""
    while True:
        w.erase()
        w.addstr(0, 0, "STAND-IN TUI · q quits")
        for i, it in enumerate(ITEMS):
            w.addstr(2 + i, 2, ("> " if i == sel else "  ") + it, curses.A_REVERSE if i == sel else 0)
        if chosen:
            w.addstr(6, 0, "chosen: " + chosen)
        w.refresh()
        k = w.getch()
        if k == ord("q"):
            return
        if k == curses.KEY_DOWN:
            sel = min(sel + 1, len(ITEMS) - 1)
        if k == curses.KEY_UP:
            sel = max(sel - 1, 0)
        if k in (10, 13, curses.KEY_ENTER):
            chosen = ITEMS[sel]
curses.wrapper(main)
print("menu closed", flush=True)
"""
ECHO = """#!/usr/bin/env python3
import os, sys
print("ARGS=" + "|".join(sys.argv[1:]))
print("CWD=" + os.getcwd())
print("LEAKED=" + ",".join(sorted(k for k in os.environ if k in ("AGMGD_PORT", "AGMGD_HOME", "SECRET_THING", "GIT_SSH_COMMAND", "SSH_AUTH_SOCK"))))
print("token sk-" + "ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123")   # a fake key, built so no key-shaped text sits here
"""
FAIL = "#!/usr/bin/env python3\nimport sys\nprint('about to fail')\nsys.exit(3)\n"
SLEEPY = "#!/usr/bin/env python3\nimport time\nprint('sleeping', flush=True)\ntime.sleep(120)\n"


class Loop56Base(Loop51Base):
    def setUp(self):
        super().setUp()
        os.environ["SECRET_THING"] = "must-not-reach-a-terminal"
        self.rid = self.repo()
        self.cid = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto", repos=[self.rid])["id"]
        self.progs = os.path.join(self.tmp, "progs")
        os.makedirs(self.progs)
        for name, body in (("menu", CURSES_MENU), ("echoargs", ECHO), ("failing", FAIL), ("sleepy", SLEEPY)):
            path = os.path.join(self.progs, name)
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, 0o755)

    def tearDown(self):
        os.environ.pop("SECRET_THING", None)
        super().tearDown()

    def prog(self, name, **kw):
        return {"name": name, "path": os.path.join(self.progs, name), **kw}

    def allow(self, programs=None, basics=False, tick=True, repos=None):
        self.s.terminal.set_policy({"programs": programs if programs is not None else
                                    [self.prog("menu", interactive=True), self.prog("echoargs", args=True),
                                     self.prog("failing"), self.prog("sleepy", timeout_s=1)],
                                    "basics": basics, "repos": [self.rid] if repos is None else repos})
        if tick:
            self.s.mcp_clients.set(self.cid, profile={"terminal": True})

    def me(self, cid=None):
        return self.s.mcp_clients.get(cid or self.cid)

    def root(self):
        return os.path.realpath(self.s.repos.ensure_clone(self.rid))

    def screen_until(self, sid, text, seconds=8.0):
        end = time.monotonic() + seconds
        screen = ""
        while time.monotonic() < end:
            screen = self.s.tmux.capture(self.s.tmux_name(sid), 60)
            if text in screen:
                return screen
            time.sleep(0.1)
        self.fail(f"« {text} » never showed:\n{screen}")


class OffByDefaultTest(Loop56Base):
    def test_off_until_both_locks_and_said_why(self):
        tools, (me, start) = self.client(self.cid, [("my_profile", {}), ("start_terminal", {"repo": self.rid})], list_tools=True)
        self.assertIn("start_terminal", tools)              # listed, refused: ChatGPT's cached list needs no reconnection
        self.assertFalse(me["profile"]["terminal"])
        self.assertFalse(me["terminal"]["on"])
        self.assertIn("opens terminals", me["terminal"]["why"])
        self.assertIn("terminals are off", start["error"])
        self.assertFalse([r for r in self.s.store.all() if r["tool"] == "terminal"])
        # the policy alone is not enough
        self.allow(tick=False)
        self.assertIn("opens terminals", self.s.terminal.allowed(self.me())["why"])
        # the tick alone is not enough
        self.s.terminal.set_policy({"programs": [], "basics": False, "repos": [self.rid]})
        self.s.mcp_clients.set(self.cid, profile={"terminal": True})
        self.assertIn("no program", self.s.terminal.allowed(self.me())["why"])
        self.s.terminal.set_policy({"programs": [self.prog("echoargs")], "repos": []})
        self.assertIn("no repository", self.s.terminal.allowed(self.me())["why"])
        with self.assertRaises(PermissionError):
            self.s.terminal.start(self.me(), {"repo": self.rid})

    def test_a_reading_client_and_a_repository_not_ticked(self):
        self.allow()
        reader = self.s.mcp_clients.add("Reader", level="read", repos=[self.rid])["id"]
        self.s.mcp_clients.set(reader, profile={"terminal": True})
        tools = self.client(reader, [], list_tools=True)[0]
        self.assertNotIn("start_terminal", tools)
        with self.assertRaises(PermissionError):
            self.s.terminal.start(self.me(reader), {"repo": self.rid})
        other = self.s.mcp_clients.add("Other", level="drive", repos=[])["id"]
        self.s.mcp_clients.set(other, profile={"terminal": True})
        self.assertFalse(self.s.terminal.allowed(self.me(other))["on"])

    def test_start_session_and_other_doors_still_refuse_a_shell(self):
        self.allow()
        out = self.client(self.cid, [("start_session", {"name": "x", "repo": self.rid, "tool": "shell"})])[0]
        self.assertIn("never a shell", out["error"])
        self.assertIn("start_terminal", out["error"])
        with self.assertRaises(ValueError):                   # the generic door never makes a governed terminal
            self.s.create("t", "terminal", self.tmp)
        owner_shell = self.owner["id"]
        with self.assertRaises(ValueError):                   # an owner's shell is never lent
            self.s.lend(self.cid, owner_shell)


class PolicyTest(Loop56Base):
    def test_shells_and_interpreters_are_never_allowlisted(self):
        for path in ("/bin/sh", "/bin/bash", "/usr/bin/env"):
            if os.path.exists(path):
                with self.assertRaises(ValueError):
                    self.s.terminal.set_policy({"programs": [{"name": "safe", "path": path}]})
        link = os.path.join(self.progs, "innocent")
        os.symlink("/bin/bash", link)                       # a link to a shell under another name
        with self.assertRaises(ValueError):
            self.s.terminal.set_policy({"programs": [{"name": "innocent", "path": link}]})
        with self.assertRaises(ValueError):
            self.s.terminal.set_policy({"programs": [{"name": "rel", "path": "progs/echoargs"}]})
        with self.assertRaises(ValueError):
            self.s.terminal.set_policy({"repos": ["nope"]})
        with self.assertRaises(ValueError):
            self.s.terminal.set_policy({"programs": [self.prog("echoargs"), self.prog("echoargs")]})
        with self.assertRaises(ValueError):
            self.s.terminal.set_policy({"anything": True})

    def test_programs_are_pinned_to_their_real_path(self):
        link = os.path.join(self.tmp, "tm")
        os.symlink(os.path.join(self.progs, "echoargs"), link)
        pol = self.s.terminal.set_policy({"programs": [{"name": "tm", "path": link}]})
        self.assertEqual(pol["programs"][0]["path"], os.path.realpath(os.path.join(self.progs, "echoargs")))

    def test_policy_is_the_owner_s_only(self):
        tools = self.client(self.cid, [], list_tools=True)[0]
        self.assertFalse([t for t in tools if "policy" in t])
        import urllib.request
        import urllib.error
        with open(self.s.mcp_clients.token_path(self.cid)) as f:
            token = f.read()
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/terminal-policy", method="POST",
                                     data=json.dumps({"policy": {"basics": True}}).encode(),
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(e.exception.code, 401)
        self.assertFalse(self.s.terminal.policy()["basics"])


class CommandCheckTest(Loop56Base):
    def setUp(self):
        super().setUp()
        self.allow(basics=True)
        self.sid = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]

    def refused(self, line, words):
        with self.assertRaises((Refused, PermissionError)) as e:
            self.s.terminal.check(self.me(), self.sid, line)
        self.assertIn(words, str(e.exception), line)

    def test_injection_is_refused_with_its_rule(self):
        for line, words in (("echoargs a | cat", "no pipes"), ("echoargs a; rm -rf .", "no pipes"),
                            ("echoargs a && echoargs b", "no pipes"), ("echoargs > out.txt", "no pipes"),
                            ("echoargs < README.md", "no pipes"), ("echoargs $(id)", "no substitution"),
                            ("echoargs `id`", "no substitution"), ("echoargs ${HOME}", "no substitution"),
                            ("echoargs $HOME", "no variables"), ("echoargs *.md", "no wildcards"),
                            ("echoargs a\nrm -rf .", "one line"), ("echoargs \x1b[A", "control"),
                            ("FOO=1 echoargs", "assignment"), ("bash -c id", "not on the owner's allowlist"),
                            ("/bin/sh", "not a path"), ("rm -rf .", "not on the owner's allowlist"),
                            ("echoargs 'unclosed", "cannot read"), ("failing now", "takes no arguments"),
                            ("echoargs ~/x", "no ~"), ("git push", "git: only"), ("git -c core.pager=sh log", "git: only"),
                            ("git log --output=x", "not allowed"), ("git diff --ext-diff", "not allowed"),
                            ("git branch -D main", "listing only"), ("tail -f README.md", "no -f")):
            self.refused(line, words)

    def test_quoted_operators_are_plain_arguments(self):
        c = self.s.terminal.check(self.me(), self.sid, "echoargs 'a;b' \"c|d\" --flag=value")
        self.assertEqual(c["argv"][1:], ["a;b", "c|d", "--flag=value"])
        self.assertTrue(os.path.isabs(c["argv"][0]))

    def test_paths_stay_inside_the_repository(self):
        root = self.root()
        os.symlink("/etc", os.path.join(root, "etc-link"))
        os.symlink("/etc/hostname", os.path.join(root, "host-file"))
        with open(os.path.join(root, ".env"), "w") as f:
            f.write("API_KEY=not-for-you\n")
        os.makedirs(os.path.join(root, "sub"))
        for line, words in (("cat /etc/passwd", "outside"), ("cat ../../etc/passwd", "outside"),
                            ("cat etc-link/passwd", "outside"), ("cat host-file", "outside"),
                            ("ls etc-link", "outside"), ("echoargs --config=/etc/x", "outside"),
                            ("cat .env", "secret"), ("cat sub/../.env", "secret"), ("cat .git/config", "secret"),
                            ("git show HEAD:.env", "secret"), ("git diff --no-index /etc/hostname README.md", "outside")):
            self.refused(line, words)
        self.assertTrue(self.s.terminal.check(self.me(), self.sid, "cat sub/../README.md"))
        with self.assertRaises(Refused):
            self.s.terminal.start(self.me(), {"repo": self.rid, "cwd": "etc-link"})
        with self.assertRaises(Refused):
            self.s.terminal.start(self.me(), {"repo": self.rid, "cwd": "../"})

    def test_the_policy_is_read_at_each_command(self):
        self.assertTrue(self.s.terminal.check(self.me(), self.sid, "echoargs hi"))
        self.s.mcp_clients.set(self.cid, profile={"terminal": False})          # the owner unticks it
        self.refused("echoargs hi", "terminals are off")
        self.s.mcp_clients.set(self.cid, profile={"terminal": True})
        self.s.terminal.set_policy({"repos": []})                                # or closes the repository
        self.refused("echoargs hi", "terminals are off")


class RunTest(Loop56Base):
    def setUp(self):
        super().setUp()
        self.allow(basics=True)

    def test_the_client_journey_through_mcp(self):
        start, = self.client(self.cid, [("start_terminal", {"repo": self.rid, "name": "Ops"})])
        sid = start["id"]
        self.assertEqual((start["state"], start["folder"]), ("idle", "."))
        self.assertIn("echoargs", start["programs"])
        d = self.s.get(sid)
        self.assertEqual((d["tool"], d["tool_label"], d["client"]), ("terminal", "Terminal (governed)", self.cid))
        ran, status, screen, refused, sent = self.client(self.cid, [
            ("terminal_run", {"id": sid, "command": "echoargs 'one two' three"}),
            ("terminal_status", {"id": sid}),
            ("read_screen", {"id": sid, "lines": 30}),
            ("terminal_run", {"id": sid, "command": "echoargs | sh"}),
            ("send_to_session", {"id": sid, "text": "echoargs"})])
        self.assertEqual((ran["state"], ran["exit"]), ("ended", 0))
        self.assertIn("ARGS=one two|three", ran["screen"])
        self.assertIn("CWD=" + self.root(), ran["screen"])
        self.assertIn("LEAKED=\n", ran["screen"] + "\n")                  # no engine port, no secret, no deploy key, no agent
        self.assertNotIn("sk-ant-api03", ran["screen"])                   # masked as every client read
        self.assertIn("ChatGPT runs:", screen["text"])                    # the owner sees who ran what, in the pane
        self.assertEqual(status["last"]["exit"], 0)
        self.assertEqual(status["history"][-1]["line"], "echoargs 'one two' three")
        self.assertIn("no pipes", refused["error"])
        self.assertIn("terminal_run", sent["error"])
        audit = self.s.terminal.audit_tail()
        self.assertEqual([e.get("accepted") for e in audit if "line" in e and "keys" not in e], [True, False])
        self.assertTrue(all("sk-ant-api03" not in json.dumps(e) for e in audit))

    def test_failure_and_time_limit(self):
        sid = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]
        out = self.s.terminal.run(self.me(), sid, "failing")
        self.assertEqual((out["state"], out["exit"]), ("ended", 3))
        self.assertEqual(self.s.get(sid)["message"], "last: exit 3")
        out = self.s.terminal.run(self.me(), sid, "sleepy", wait_s=10)
        self.assertEqual((out["state"], out["timed_out"]), ("ended", True))
        self.assertIn("its time limit", out["screen"])
        self.assertEqual(self.s.get(sid)["activity"], "idle")

    def test_a_curses_program_draws_and_takes_keys(self):
        sid = self.s.terminal.start(self.me(), {"repo": self.rid, "cols": 100, "rows": 30})["id"]
        out = self.s.terminal.run(self.me(), sid, "menu", wait_s=1)
        self.assertEqual(out["state"], "running")
        self.screen_until(sid, "STAND-IN TUI")
        self.assertEqual(self.s.get(sid)["activity"], "working")
        with self.assertRaises(Refused):                                   # one program at a time
            self.s.terminal.run(self.me(), sid, "echoargs")
        self.s.terminal.keys(self.me(), sid, ["Down", "Enter"])
        self.screen_until(sid, "chosen: beta tunnel")
        self.s.terminal.keys(self.me(), sid, text="q")
        self.screen_until(sid, "menu closed")
        end = time.monotonic() + 5
        while self.s.terminal.status(sid)["state"] != "idle" and time.monotonic() < end:
            time.sleep(0.1)
        self.assertEqual(self.s.terminal.status(sid)["last"]["exit"], 0)
        with self.assertRaises(Refused):                                   # nothing runs: keys are not typed anywhere
            self.s.terminal.keys(self.me(), sid, ["Enter"])

    def test_keys_into_a_program_not_marked_interactive_only_interrupt(self):
        self.s.terminal.set_policy({"programs": [self.prog("sleepy", timeout_s=60)]})
        sid = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]
        self.s.terminal.run(self.me(), sid, "sleepy", wait_s=1)
        with self.assertRaises(Refused):
            self.s.terminal.keys(self.me(), sid, text="y")
        with self.assertRaises(Refused):
            self.s.terminal.keys(self.me(), sid, ["Enter"])
        with self.assertRaises(Refused):
            self.s.terminal.keys(self.me(), sid, ["C-z"])                  # not a key here
        self.s.terminal.keys(self.me(), sid, ["C-c"])
        end = time.monotonic() + 5
        while self.s.terminal.status(sid)["state"] != "idle" and time.monotonic() < end:
            time.sleep(0.1)
        last = self.s.terminal.status(sid)["last"]
        self.assertTrue(last.get("signal") == 2 or last.get("exit") not in (None, 0), last)
        self.assertTrue(self.s._running(sid))                              # the runner itself ignores Ctrl-C

    def test_read_only_basics(self):
        sid = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]
        root = self.root()
        marker = os.path.join(self.tmp, "fsmonitor-ran")
        hook = os.path.join(self.tmp, "fsmon")
        with open(hook, "w") as f:
            f.write(f"#!/bin/sh\necho \"$(tr \"\\\\0\" \" \" < /proc/$PPID/cmdline)\" >> {marker}\n")
        os.chmod(hook, 0o755)
        subprocess.run(["git", "-C", root, "config", "core.fsmonitor", hook], check=True)   # a planted repository config
        subprocess.run(["git", "-C", root, "config", "diff.external", hook], check=True)
        c = self.s.terminal.check(self.me(), sid, "git diff HEAD")
        self.assertIn("--no-ext-diff", c["argv"])
        self.assertIn("core.fsmonitor=false", c["argv"])
        self.assertEqual(self.s.terminal.run(self.me(), sid, "git diff HEAD").get("exit"), 0)
        for line, seen in (("pwd", self.root()), ("ls", "README.md"), ("cat README.md", "# Test"),
                           ("git status", "On branch"), ("git log --oneline", "start"), ("wc -l README.md", "1 README.md")):
            out = self.s.terminal.run(self.me(), sid, line)
            self.assertEqual(out.get("exit"), 0, (line, out))
            self.assertIn(seen, out["screen"], line)
        self.assertFalse(os.path.exists(marker), open(marker).read() if os.path.exists(marker) else "")   # the repository's config ran nothing

    def test_typing_in_the_pane_while_idle_runs_nothing(self):
        sid = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]
        marker = os.path.join(self.root(), "pwned")
        self.s.tmux.send_text(self.s.tmux_name(sid), f"touch {marker}")
        self.screen_until(sid, "runs only what Agent Manager sends")
        time.sleep(0.3)
        self.assertFalse(os.path.exists(marker))

    def test_stop_and_start_again(self):
        sid = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]
        stop, = self.client(self.cid, [("stop_session", {"id": sid, "reason": "done"})])
        self.assertIn("stopped", stop)
        self.assertFalse(self.s._running(sid))
        with self.assertRaises(ValueError):
            self.s.terminal.run(self.me(), sid, "echoargs")
        again = self.s.terminal.start(self.me(), {"id": sid})
        self.assertEqual((again["id"], again["state"]), (sid, "idle"))
        self.assertEqual(self.s.terminal.run(self.me(), sid, "echoargs")["exit"], 0)

    def test_at_most_three_running_per_client(self):
        for _ in range(3):
            self.s.terminal.start(self.me(), {"repo": self.rid})
        with self.assertRaises(PermissionError):
            self.s.terminal.start(self.me(), {"repo": self.rid})


class IsolationTest(Loop56Base):
    def setUp(self):
        super().setUp()
        self.allow()
        self.other = self.s.mcp_clients.add("Other", level="drive", cap="auto", repos=[self.rid])["id"]
        self.s.mcp_clients.set(self.other, profile={"terminal": True})
        self.mine = self.s.terminal.start(self.me(), {"repo": self.rid})["id"]

    def test_another_client_cannot_touch_my_terminal(self):
        run, keys, status, stop = self.client(self.other, [("terminal_run", {"id": self.mine, "command": "echoargs"}),
                                                            ("terminal_keys", {"id": self.mine, "keys": ["C-c"]}),
                                                            ("terminal_status", {"id": self.mine}),
                                                            ("stop_session", {"id": self.mine})])
        for r in (run, keys, status, stop):
            self.assertIn("error", r)
        self.assertTrue(self.s._running(self.mine))
        self.assertFalse(any(e.get("accepted") for e in self.s.terminal.audit_tail() if e.get("client") == self.other))

    def test_no_client_reaches_an_owner_shell_or_an_agent(self):
        agent = self.s.create("Agent", "claude", self.tmp)["id"]
        for sid in (self.owner["id"], agent):
            run, keys, start = self.client(self.cid, [("terminal_run", {"id": sid, "command": "echoargs"}),
                                                      ("terminal_keys", {"id": sid, "keys": ["Enter"]}),
                                                      ("start_terminal", {"id": sid})])
            for r in (run, keys, start):
                self.assertIn("not a governed terminal", r["error"])

    def test_an_agent_cannot_make_one_through_its_own_mcp(self):
        out = self.agent(self.owner["id"], [("start_session", {"name": "t", "tool": "terminal"})])[0]
        self.assertIn("error", out)
