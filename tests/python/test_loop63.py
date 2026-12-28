"""Loop 63: where the running code comes from (provenance), the update check, and an engine restart that keeps its
sessions, all on isolated engines, tmux servers and data folders. Nothing here reaches the owner's tmux, engine,
tunnels or Brain: TMUX* is stripped, each tmux server has its own socket name and TMUX_TMPDIR, AGMGD_BRAIN=off."""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

from engine import provenance  # noqa: E402
from engine.api import load_token, serve  # noqa: E402
from engine.sessions import Sessions  # noqa: E402
from engine.store import Store  # noqa: E402
from engine.tmux import Tmux  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "tools"))
import update_check  # noqa: E402

GODOT = shutil.which("godot")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True,
                   env={**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


def clean_env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "AGMGD_"))}
    env.update(AGMGD_BRAIN="off", **extra)
    return env


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Provenance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-l63-")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.repo, "engine"))
        os.makedirs(os.path.join(self.repo, "app", "scripts"))
        os.makedirs(os.path.join(self.repo, "app", ".godot"))
        for rel, body in {"engine/a.py": "x = 1\n", "engine/b.py": "y = 2\n", "engine/notes.txt": "no\n",
                          "app/project.godot": "config_version=5\n", "app/scripts/m.gd": "extends Node\n",
                          "app/main.tscn": "[gd_scene]\n", "app/.godot/cache.gd": "ignored\n"}.items():
            with open(os.path.join(self.repo, rel), "w") as f:
                f.write(body)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "one")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def measured(self, component="engine", root=None):
        return provenance.complete(provenance.capture(component, root or self.repo))

    def test_a_clean_checkout_is_the_same_as_its_commit_and_an_edit_shows(self):
        i = self.measured()
        head = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual((i["kind"], i["commit"], i["verified"]), ("source", head, "same as commit"))
        self.assertIn("read", i["commit_from"])
        self.assertEqual(set(provenance.files_on_disk("engine", self.repo)), {"engine/a.py", "engine/b.py"})
        self.assertEqual(set(provenance.files_on_disk("app", self.repo)), {"app/project.godot", "app/scripts/m.gd", "app/main.tscn"})
        self.assertEqual(self.measured("app")["verified"], "same as commit")
        with open(os.path.join(self.repo, "engine", "a.py"), "a") as f:
            f.write("z = 3\n")
        self.assertEqual(self.measured()["verified"], "differs from commit")
        self.assertEqual(self.measured("app")["verified"], "same as commit")   # each component its own files

    def test_carriage_returns_do_not_count(self):
        a = provenance.digest({"engine/a.py": b"x = 1\n"})
        self.assertEqual(a, provenance.digest({"engine/a.py": b"x = 1\r\n"}))
        self.assertNotEqual(a, provenance.digest({"engine/b.py": b"x = 1\n"}))

    def test_the_commit_is_read_at_start_not_later(self):
        rec = provenance.capture("engine", self.repo)   # the files, now
        with open(os.path.join(self.repo, "engine", "a.py"), "w") as f:
            f.write("x = 99\n")
        git(self.repo, "commit", "-qam", "two")          # the checkout moves before git is asked
        provenance.complete(rec)
        self.assertEqual(rec["verified"], "differs from commit")   # never « same »: the files read were the old commit's

    def test_no_git_and_no_build_file_is_unknown_and_an_export_says_its_build(self):
        plain = os.path.join(self.tmp, "plain")
        shutil.copytree(self.repo, plain, ignore=shutil.ignore_patterns(".git"))
        i = self.measured(root=plain)
        self.assertEqual((i["kind"], i["commit"], i["verified"]), ("unknown", None, "unknown"))
        self.assertEqual(provenance.short(i).split(" · ")[2], "commit unknown")
        with open(os.path.join(plain, "BUILD.json"), "w") as f:
            json.dump({"version": "0.62.0-alpha", "commit": "a" * 40}, f)
        i = self.measured(root=plain)
        self.assertEqual((i["kind"], i["version"], i["commit_from"], i["verified"]), ("export", "0.62.0-alpha", "BUILD.json", "unknown"))
        with open(os.path.join(plain, "BUILD.json"), "w") as f:   # the digest a build records beside its files
            json.dump({"version": "0.63.0-alpha", "commit": "a" * 40,
                       "engine_sha256": provenance.digest(provenance.files_on_disk("engine", plain))}, f)
        self.assertEqual(self.measured(root=plain)["verified"], "same as build")
        with open(os.path.join(plain, "engine", "a.py"), "a") as f:
            f.write("# edited after the build\n")
        self.assertEqual(self.measured(root=plain)["verified"], "differs from build")
        inside = os.path.join(self.repo, "dist", "release")   # an export folder inside a checkout: never git's answer
        shutil.copytree(plain, inside)
        self.assertEqual(self.measured(root=inside)["verified"], "differs from build")

    def test_the_apps_report_is_checked_against_its_commit(self):
        head = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        code = provenance.digest(provenance.files_on_disk("app", self.repo))
        self.assertEqual(provenance.check_report({"code_sha256": code, "commit": head, "kind": "source"}, self.repo)["verified"], "same as commit")
        self.assertEqual(provenance.check_report({"code_sha256": "0" * 64, "commit": head}, self.repo)["verified"], "differs from commit")
        self.assertEqual(provenance.check_report({"code_sha256": code, "commit": "--output=/tmp/x"}, self.repo)["verified"], "unknown")
        self.assertEqual(provenance.check_report({"code_sha256": code}, self.repo)["verified"], "unknown")

    def test_a_record_is_written_and_removed_and_a_reused_pid_is_not_alive(self):
        rec = self.measured()
        home = os.path.join(self.tmp, "home")
        path = provenance.write(home, rec)
        self.assertTrue(os.path.exists(path))
        self.assertTrue(provenance.alive({"component": "mcp", "pid": os.getpid()}) is False)   # this pid is not mcp_agents.py
        self.assertFalse(provenance.alive({"component": "mcp", "pid": 0}))
        with open(path) as f:
            text = f.read()
        for word in ("token", "secret", "password"):
            self.assertNotIn(word, text.lower())


class Routes(unittest.TestCase):
    """/health says the engine's build; /provenance has the engine, the app (checked) and the MCP servers."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-l63r-")
        self.tmux = Tmux("agmgd-l63r", tmpdir=self.tmp)
        self.s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), self.tmux, self.tmp)
        self.s.provenance = provenance.complete(provenance.capture("engine"))
        self.srv = serve(self.s, load_token(self.tmp), 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.token = load_token(self.tmp)

    def tearDown(self):
        self.srv.shutdown()
        self.tmux.kill_server()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, method, path, body=None, auth=True):
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + self.token} if auth else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_health_carries_the_build_and_provenance_needs_the_owner(self):
        code, h = self.call("GET", "/health", auth=False)
        self.assertEqual(code, 200)
        self.assertEqual(h["build"]["commit"], self.s.provenance["commit"])
        self.assertIn(h["build"]["verified"], ("same as commit", "differs from commit"))
        self.assertNotIn("root", h["build"])
        self.assertEqual(self.call("GET", "/provenance", auth=False)[0], 401)

    def test_the_app_reports_and_the_engine_checks_and_compares(self):
        head = self.s.provenance["commit"]
        code = provenance.digest(provenance.files_on_disk("app"))
        c, r = self.call("POST", "/provenance/app", {"kind": "source", "commit": head, "code_sha256": code, "version": None})
        self.assertEqual(c, 200)
        self.assertIn(r["verified"], ("same as commit", "differs from commit"))
        os.makedirs(os.path.join(self.tmp, "provenance"))
        with open(os.path.join(self.tmp, "provenance", "mcp-999999999.json"), "w") as f:
            json.dump({"component": "mcp", "pid": 999999999, "commit": head}, f)
        c, v = self.call("GET", "/provenance")
        self.assertEqual(v["app"]["commit"], head)
        self.assertTrue(v["app_and_engine_same_commit"])
        self.assertEqual([(m["pid"], m["alive"]) for m in v["mcp"]], [(999999999, False)])
        self.call("POST", "/provenance/app", {"kind": "source", "commit": "b" * 40, "code_sha256": code})
        self.assertFalse(self.call("GET", "/provenance")[1]["app_and_engine_same_commit"])


class McpRecord(unittest.TestCase):
    def test_an_mcp_server_writes_what_it_loaded_and_removes_it_when_it_ends(self):
        tmp = tempfile.mkdtemp(prefix="agmgd-l63m-")
        load_token(tmp)   # the engine's token file, as a session finds it (a test one)
        try:
            p = subprocess.Popen([sys.executable, os.path.join(HERE, "engine", "mcp_agents.py")], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                 env=clean_env(AGMGD_HOME=tmp, AGMGD_PORT=str(free_port()), AGMGD_SESSION="abc123"))
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n")
            p.stdin.flush()
            self.assertEqual(json.loads(p.stdout.readline())["id"], 0)   # it answers at once; git runs aside
            path = os.path.join(tmp, "provenance", f"mcp-{p.pid}.json")
            t0 = time.monotonic()
            while not os.path.exists(path) and time.monotonic() - t0 < 30:
                time.sleep(0.2)
            with open(path) as f:
                rec = json.load(f)
            self.assertEqual((rec["component"], rec["session"], rec["kind"]), ("mcp", "abc123", "source"))
            self.assertEqual(rec["code_sha256"], provenance.digest(provenance.files_on_disk("mcp")))
            self.assertTrue(provenance.alive(rec))
            p.stdin.close()
            p.wait(timeout=20)
            p.stdout.close()
            self.assertFalse(os.path.exists(path))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(GODOT, "godot is not installed")
class AppDigest(unittest.TestCase):
    def test_the_app_measures_the_same_digest_and_commit_as_the_engine(self):
        out = subprocess.run([GODOT, "--headless", "--path", os.path.join(HERE, "app"), "--script", "res://tools_provenance.gd"],
                             capture_output=True, text=True, timeout=240, env=clean_env())
        line = next(l for l in out.stdout.splitlines() if l.startswith("PROVENANCE "))
        app = json.loads(line[len("PROVENANCE "):])
        self.assertEqual(app["kind"], "source")
        self.assertEqual(app["code_sha256"], provenance.digest(provenance.files_on_disk("app")))
        self.assertEqual(app["commit"], provenance.head())


class UpdateCheckVerdict(unittest.TestCase):
    def inv(self, **over):
        base = {"socket": "s", "port": 1, "checkout": HERE, "checkout_head": "c" * 40,
                "tmux": {"server": True, "sessions": [{"name": "am_1"}], "panes": [{"session": "am_1", "pane": "%0", "pid": 5, "dead": False, "command": "bash"}]},
                "engines": [{"pid": 10, "cwd": HERE, "record": None, "checkout_at_start_hint": None}],
                "health": {"ok": True}, "mcp": [], "tunnels": []}
        base.update(over)
        return base

    def test_ambiguity_is_refused_and_a_clear_picture_gets_a_plan_with_the_pid(self):
        self.assertEqual(update_check.verdict(self.inv())[0], [])
        self.assertIn("kill -TERM 10", "\n".join(update_check.plan(self.inv())))
        two = self.inv(engines=[{"pid": 10, "cwd": HERE, "record": None, "checkout_at_start_hint": None},
                                {"pid": 11, "cwd": HERE, "record": None, "checkout_at_start_hint": None}])
        self.assertIn("several engines", update_check.verdict(two)[0][0])
        self.assertIn("runs from", update_check.verdict(self.inv(engines=[{"pid": 10, "cwd": "/elsewhere", "record": None,
                                                                           "checkout_at_start_hint": None}]))[0][0])
        self.assertIn("no tmux server", update_check.verdict(self.inv(tmux={"server": False, "sessions": [], "panes": []}))[0][0])
        self.assertIn("does not answer", update_check.verdict(self.inv(health=None))[0][0])

    def test_nothing_that_looks_like_a_key_is_printed(self):
        self.assertEqual(update_check.redact("CONTROL_PLANE_API_KEY=abc123 x"), "CONTROL_PLANE_API_KEY=… x")
        self.assertNotIn("bcdefghijkl", update_check.redact("sk-proj-abcdefghijkl"))

    def test_reconcile_counts_sessions_without_a_server_and_servers_outside(self):
        inv = self.inv(tmux={"server": True, "sessions": [{"name": "am_1"}, {"name": "am_2"}],
                             "panes": [{"session": "am_1", "pane": "%0", "pid": 5, "dead": False, "command": "claude"},
                                       {"session": "am_2", "pane": "%1", "pid": 6, "dead": True, "command": "bash"}]},
                       mcp=[{"pid": 7, "session": "am_1", "where": "in a session", "client": None},
                            {"pid": 8, "session": None, "where": "a tunnel", "client": "b46"}])
        r = update_check.reconcile(inv)
        self.assertEqual((r["tmux_sessions"], r["mcp_servers"], r["sessions_with_mcp"]), (2, 2, 1))
        self.assertEqual(r["sessions_without_mcp"], [{"session": "am_2", "panes": ["ended"]}])
        self.assertEqual(r["mcp_outside_sessions"], [{"pid": 8, "where": "a tunnel", "client": "b46"}])


class OldMcpWithNewEngine(unittest.TestCase):
    """The MCP servers already running keep their code after an engine update: main's mcp_agents.py (before Loops
    55–63) against this engine, as an agent and as a client, on an isolated engine."""

    def test_main_s_mcp_server_still_lists_reads_and_drives(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_loop51 import Loop51Base   # its own engine, tmux socket and Brain stand-in
        old = subprocess.run(["git", "-C", HERE, "show", "main:engine/mcp_agents.py"], capture_output=True, text=True)
        if old.returncode != 0:
            self.skipTest("no local main to compare with")
        base = Loop51Base("setUp")
        base.setUp()
        try:
            d = os.path.join(base.tmp, "old-engine")
            os.makedirs(d)
            with open(os.path.join(d, "mcp_agents.py"), "w") as f:
                f.write(old.stdout)
            import test_loop51
            keep = test_loop51.AGENTS_MCP
            test_loop51.AGENTS_MCP = os.path.join(d, "mcp_agents.py")
            try:
                child = base.s.create("child", "shell", base.tmp, parent=base.owner["id"])
                listed, status, screen = base.agent(base.owner["id"], [("list_sessions", {}), ("session_status", {"id": child["id"]}),
                                                                         ("read_screen", {"id": child["id"], "lines": 5})])
                self.assertIn(child["id"], [x["id"] for x in listed["sessions"]])
                self.assertEqual(status.get("id"), child["id"])
                self.assertNotIn("error", screen)
            finally:
                test_loop51.AGENTS_MCP = keep
        finally:
            base.tearDown()


class EngineRestartKeepsSessions(unittest.TestCase):
    """A real engine process stopped with SIGTERM and a new one started on the same data and tmux socket: every session
    and pane survives with the same pid, and the new engine sees them running. All isolated."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-l63e-")
        self.home = os.path.join(self.tmp, "home")
        self.tmuxdir = os.path.join(self.tmp, "tmux")
        os.makedirs(self.tmuxdir)
        self.socket = "agmgd-l63e-%d" % os.getpid()
        self.port = free_port()
        self.env = clean_env(AGMGD_HOME=self.home, TMUX_TMPDIR=self.tmuxdir, HOME=self.tmp)
        self.engines = []

    def tearDown(self):
        for p in self.engines:
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
                try:
                    p.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    p.kill()
        subprocess.run(["tmux", "-L", self.socket, "kill-server"], env=self.env, capture_output=True)   # the private one only
        shutil.rmtree(self.tmp, ignore_errors=True)

    def start(self):
        p = subprocess.Popen([sys.executable, "-m", "engine", "--port", str(self.port), "--socket", self.socket], cwd=HERE,
                             env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.engines.append(p)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 60:
            h = update_check.http_json(f"http://127.0.0.1:{self.port}/health", 2)
            if h and h.get("ok"):
                return p
            time.sleep(0.3)
        self.fail("the isolated engine did not answer")

    def api(self, method, path, body=None):
        token = load_token(self.home)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())

    def panes(self):
        out = subprocess.run(["tmux", "-L", self.socket, "list-panes", "-a", "-F", "#{session_name} #{pane_pid}"],
                             env=self.env, capture_output=True, text=True).stdout
        return dict(l.split() for l in out.splitlines())

    def check(self, *extra):
        args = ["--socket", self.socket, "--port", str(self.port), "--home", self.home, "--checkout", HERE, "--tunnel", "", *extra]
        return subprocess.run([sys.executable, os.path.join(HERE, "tools", "update_check.py"), *args],
                              env=self.env, capture_output=True, text=True, timeout=120)

    def test_sigterm_then_a_new_engine_keeps_every_session_and_pane(self):
        a = self.start()
        made = [self.api("POST", "/sessions", {"name": f"keep {i}", "tool": "shell", "cwd": self.tmp, "brain": False})["id"]
                for i in range(3)]
        self.api("POST", f"/sessions/{made[0]}/send", {"text": "echo before-restart", "enter": True})
        before = self.panes()
        self.assertEqual(len(before), 3)
        rec_path = os.path.join(self.home, "provenance", f"engine-{a.pid}.json")
        t0 = time.monotonic()
        while not os.path.exists(rec_path) and time.monotonic() - t0 < 60:   # git measures aside: slower on a busy machine
            time.sleep(0.2)
        snap = os.path.join(self.tmp, "before.json")
        r = self.check("--save", snap)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"kill -TERM {a.pid}", r.stdout)
        self.assertIn("3 sessions", r.stdout)
        self.assertIn("same as commit" if "differs" not in r.stdout else "differs", r.stdout)   # the engine's record is read
        a.send_signal(signal.SIGTERM)
        a.wait(timeout=30)
        self.assertEqual(self.panes(), before)          # the engine is gone; every pane is there, same pid
        b = self.start()
        self.assertNotEqual(a.pid, b.pid)
        listed = {s["id"]: s for s in self.api("GET", "/sessions")["sessions"]}
        for sid in made:
            self.assertEqual(listed[sid]["state"], "running")
        self.api("POST", f"/sessions/{made[0]}/send", {"text": "echo after-restart", "enter": True})
        t0 = time.monotonic()
        text = ""
        while time.monotonic() - t0 < 20 and "after-restart" not in text.split("echo after-restart")[-1]:
            text = self.api("GET", f"/sessions/{made[0]}/preview?lines=40")["text"]
            time.sleep(0.3)
        self.assertIn("before-restart", text)           # the old screen is still in the pane
        self.assertIn("after-restart", text.split("echo after-restart")[-1])   # and the new engine drives it
        r = self.check("--compare", snap)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS tmux sessions kept: 3/3", r.stdout)
        self.assertIn("PASS panes with the same pid: 3/3", r.stdout)
        self.assertIn(f"PASS engine pid [{a.pid}] → [{b.pid}]", r.stdout)
        self.assertIn("PASS engine build: source", r.stdout)


if __name__ == "__main__":
    unittest.main()
