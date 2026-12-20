"""Loop 51: sessions under control. 51b the launch profile said out loud (clients from outside and agents' children).

Owner, 2026-12-02 (through ChatGPT): « profil de lancement des sessions externes et enfants : auto dans le plafond
autorisé, Second Brain connecté et document=true par défaut pour les sessions de travail, Loop0 et MCP/expert options
disponibles selon configuration, Remote Control Claude Code activé par défaut (héritage/opt-out) … ne pas modifier les
permissions existantes à l'insu du propriétaire »."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

from engine.api import load_token, serve
from engine.mcp_clients import DEFAULT_PROFILE, LEGACY_PROFILE
from engine.sessions import AGENTS_MCP, Sessions
from engine.store import Store
from engine.tmux import Tmux

FAKE = """#!/usr/bin/env python3
import sys
print("agent started:", " ".join(sys.argv[1:])[-200:], flush=True)
for line in sys.stdin:
    print("got:", line.strip(), flush=True)
"""


class StubBrain:
    """A Second Brain that answers: each session gets a key (no network, never the owner's Brain)."""
    def __init__(self, home):
        self.home, self.n, self.direct, self.revoked, self.names = home, 0, {}, [], {}

    def connect(self, name):
        self.n += 1
        cid = f"k{self.n:03d}"
        self.direct[cid] = False
        self.names[cid] = name
        return cid

    def set_direct(self, cid, on):
        self.direct[cid] = bool(on)
        return True

    def server_spec(self, cid):
        return {"type": "stdio", "command": "true", "args": []}

    def revoke(self, cid):
        self.revoked.append(cid)
        return True

    def status(self):
        return {"connected": True}

    def keys_activity(self):
        return {cid: {"calls": 0} for cid in self.names}

    def proposals(self):
        return []


def git(cwd, *a):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)


@unittest.skipUnless(shutil.which("tmux"), "tmux is needed")
class Loop51Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-l51-")
        os.environ["AGMGD_ALLOW_FILE_REPOS"] = "1"
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        for tool in ("claude", "codex"):
            with open(os.path.join(bin_dir, tool), "w") as f:
                f.write(FAKE)
            os.chmod(os.path.join(bin_dir, tool), 0o755)
        self.old_path = os.environ["PATH"]
        os.environ["PATH"] = bin_dir + os.pathsep + self.old_path
        self.tmux = Tmux("agmgd-l51", tmpdir=self.tmp)
        self.brain = StubBrain(os.path.join(self.tmp, "brain"))
        self.s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), self.tmux, self.tmp, brain=self.brain)
        self.srv = serve(self.s, load_token(self.tmp), 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.owner = self.s.create("Owner's work", "shell", self.tmp)

    def tearDown(self):
        os.environ["PATH"] = self.old_path
        os.environ.pop("AGMGD_ALLOW_FILE_REPOS", None)
        self.srv.shutdown()
        self.tmux.kill_server()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def repo(self):
        work = os.path.join(self.tmp, "seed")
        os.makedirs(work)
        git(work, "init", "-q", "-b", "main")
        with open(os.path.join(work, "README.md"), "w") as f:
            f.write("# Test\n")
        git(work, "add", ".")
        git(work, "commit", "-q", "-m", "start")
        bare = os.path.join(self.tmp, "test.git")
        subprocess.run(["git", "clone", "-q", "--bare", work, bare], check=True)
        return self.s.repos.add("file://" + bare)["id"]

    def _run(self, args, env, calls, list_tools=False):
        msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]
        msgs += [{"jsonrpc": "2.0", "id": i + 2, "method": "tools/call", "params": {"name": n, "arguments": a}}
                 for i, (n, a) in enumerate(calls)]
        out = subprocess.run([sys.executable, AGENTS_MCP, *args], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                             capture_output=True, text=True, env=env, timeout=120)
        replies = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
        tools = [t["name"] for t in replies[1]["result"]["tools"]]
        results = [json.loads(replies[i + 2]["result"]["content"][0]["text"]) for i in range(len(calls))]
        return (tools, results) if list_tools else results

    def client(self, cid, calls, list_tools=False):
        env = {k: v for k, v in os.environ.items() if k != "AGMGD_SESSION"}
        env.update(AGMGD_HOME=self.tmp, AGMGD_PORT=str(self.srv.server_address[1]))
        return self._run(["--client", cid], env, calls, list_tools)

    def agent(self, me, calls, list_tools=False):
        env = {**os.environ, "AGMGD_SESSION": me, "AGMGD_HOME": self.tmp, "AGMGD_PORT": str(self.srv.server_address[1])}
        return self._run([], env, calls, list_tools)

    def make_legacy(self, cid):
        """A client as Loop 50 made it: no profile stored."""
        with sqlite3.connect(self.s.store.path) as db:
            db.execute("UPDATE mcp_clients SET profile = '' WHERE id = ?", (cid,))


class LaunchProfileTest(Loop51Base):
    def test_a_new_client_gets_the_new_defaults_a_client_from_loop_50_keeps_its_behaviour(self):
        new = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto")
        self.assertEqual(new["profile"], DEFAULT_PROFILE)
        self.assertFalse(new["profile_legacy"])
        old = self.s.mcp_clients.add("Old", level="drive")
        self.make_legacy(old["id"])
        old = self.s.mcp_clients.get(old["id"])
        self.assertEqual(old["profile"], LEGACY_PROFILE)                  # unchanged until the owner accepts
        self.assertTrue(old["profile_legacy"])
        self.s.mcp_clients.set(old["id"], repos=[])                        # another change does not accept for them
        self.assertTrue(self.s.mcp_clients.get(old["id"])["profile_legacy"])
        old = self.s.mcp_clients.set(old["id"], profile={"accept_defaults": True})
        self.assertEqual((old["profile"]["remote"], old["profile"]["document"], old["profile_legacy"]), (True, True, False))

    def test_the_profile_level_stays_within_the_cap(self):
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto")
        c = self.s.mcp_clients.set(c["id"], profile={"level": "auto"})
        self.assertEqual(c["profile"]["level"], "auto")
        c = self.s.mcp_clients.set(c["id"], cap="edits")                  # a lower cap lowers it with it
        self.assertEqual(c["profile"]["level"], "")
        with self.assertRaisesRegex(ValueError, "above its cap"):
            self.s.mcp_clients.set(c["id"], profile={"level": "auto"})
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.s.mcp_clients.set(c["id"], profile={"tokens": ["X"]})   # Loop 58: « secrets » is a list of names now
        with self.assertRaisesRegex(ValueError, "true or false"):
            self.s.mcp_clients.set(c["id"], profile={"remote": "yes"})

    def test_a_client_session_starts_with_its_profile_and_the_answer_says_it(self):
        rid = self.repo()
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto", repos=[rid])
        self.s.mcp_clients.set(c["id"], profile={"level": "auto"})
        tools, (prof, work) = self.client(c["id"], [("my_profile", {}),
                                                    ("start_session", {"name": "Work", "repo": rid, "prompt": "Read the README"})],
                                          list_tools=True)
        self.assertIn("my_profile", tools)
        self.assertEqual(prof["profile"]["level"], "auto")
        p = work["profile"]
        self.assertEqual((p["level"], p["brain"], p["document"], p["remote_control"], p["client"]),
                         ("auto", True, True, True, c["id"]))
        rec = self.s.store.get(work["id"])
        self.assertTrue(rec["remote_control"] and rec["brain_document"] and rec["brain_client"])
        self.assertIn("--remote-control", self.s.command_for(self.s.get(work["id"])))
        # narrowed by the call: no Remote Control, no documenting, no Brain
        (quiet,) = self.client(c["id"], [("start_session", {"name": "Quiet", "repo": rid, "remote": False, "document": False, "brain": False})])
        self.assertEqual((quiet["profile"]["remote_control"], quiet["profile"]["document"], quiet["profile"]["brain"]), (False, False, False))
        # Codex has no Remote Control
        (cx,) = self.client(c["id"], [("start_session", {"name": "Cx", "repo": rid, "tool": "codex"})])
        self.assertFalse(cx["profile"]["remote_control"])

    def test_a_call_never_widens_the_profile(self):
        rid = self.repo()
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="edits", repos=[rid])
        self.make_legacy(c["id"])                                          # remote off, document off
        self.s.mcp.add("loop0", url="https://example.invalid/mcp")
        self.s.mcp.add("other", url="https://example.invalid/other")
        up, rem, mcp = self.client(c["id"], [("start_session", {"name": "Up", "repo": rid, "level": "auto"}),
                                             ("start_session", {"name": "Rem", "repo": rid, "remote": True}),
                                             ("start_session", {"name": "M", "repo": rid, "mcps": ["loop0"]})])
        self.assertEqual(up["profile"]["level"], "edits")
        self.assertIn("your cap", up["notes"][0])
        self.assertFalse(rem["profile"]["remote_control"])
        self.assertIn("Remote Control is not on", rem["notes"][0])
        self.assertFalse(rem["profile"]["document"])                       # Loop 50's behaviour kept
        self.assertIn("not ticked for this client", mcp["error"])
        self.s.mcp_clients.set(c["id"], profile={"mcps": ["loop0"]})
        ok, other = self.client(c["id"], [("start_session", {"name": "M", "repo": rid, "mcps": ["loop0"]}),
                                          ("start_session", {"name": "O", "repo": rid, "mcps": ["other"]})])
        self.assertIn("loop0", ok["profile"]["mcps"])
        self.assertIn("other", other["error"])

    def test_an_expert_with_secrets_is_never_given_to_a_client(self):
        with self.assertRaisesRegex(ValueError, "no expert"):
            self.s.check_client_profile({"experts": ["nobody"]})
        with self.assertRaisesRegex(ValueError, "MCP server"):
            self.s.check_client_profile({"mcps": ["nothing-here"]})
        self.s.experts.expert = lambda name: {"name": name, "secrets": ["FLY_API_TOKEN"], "mcps": []}
        with self.assertRaisesRegex(ValueError, "never gets one"):
            self.s.check_client_profile({"experts": ["fly"]})

    def test_an_agents_child_documents_itself_like_its_parent_and_gets_only_its_mcp_servers(self):
        launched = []
        self.s.tmux.new_session = lambda name, cwd, cmd, **kw: launched.append(cmd)
        self.s.mcp.add("loop0", url="https://example.invalid/mcp")
        self.s.mcp.add("other", url="https://example.invalid/other")
        lead = self.s.create("Lead", "claude", self.tmp, document=True, mcps=["loop0"])
        quiet = self.s.create("Quiet lead", "claude", self.tmp)
        kid, nodoc, given, refused = self.agent(lead["id"], [
            ("start_session", {"name": "Kid", "tool": "claude"}),
            ("start_session", {"name": "NoDoc", "tool": "claude", "document": False}),
            ("start_session", {"name": "Given", "tool": "claude", "mcps": ["loop0"]}),
            ("start_session", {"name": "Beyond", "tool": "claude", "mcps": ["other"]})])
        self.assertTrue(kid["profile"]["document"])                        # inherited
        self.assertEqual(kid["profile"]["mcps"], [])                       # servers are given, not inherited
        self.assertFalse(nodoc["profile"]["document"])                     # opt-out
        self.assertEqual(given["profile"]["mcps"], ["loop0"])
        self.assertIn("cannot give them", refused["error"])
        (qkid,) = self.agent(quiet["id"], [("start_session", {"name": "Kid", "tool": "claude"})])
        self.assertFalse(qkid["profile"]["document"])                      # a parent that does not: neither


class StopSessionTest(Loop51Base):
    """51a: « stop_session natif … arrêt propre avec état final et conservation du contexte … pas de suppression implicite »."""

    def test_an_agent_stops_its_descendants_never_while_others_run_under_them_unless_cascade(self):
        lead = self.s.create("Lead", "shell", self.tmp)
        (child,) = self.agent(lead["id"], [("start_session", {"name": "Child", "tool": "shell"})])
        (grand,) = self.agent(child["id"], [("start_session", {"name": "Grand", "tool": "shell"})])
        refused, = self.agent(lead["id"], [("stop_session", {"id": child["id"], "reason": "done"})])
        self.assertIn("still run under it", refused["error"])
        self.assertIn("Grand", refused["error"])                          # listed
        self.assertEqual(self.s.get(child["id"])["state"], "running")     # nothing was cut
        done, = self.agent(lead["id"], [("stop_session", {"id": child["id"], "reason": "tâche finie", "descendants": "cascade"})])
        self.assertEqual([x["id"] for x in done["stopped"]], [grand["id"], child["id"]])   # the deepest first
        for sid in (child["id"], grand["id"]):
            d = self.s.get(sid)
            self.assertNotEqual(d["state"], "running")
            self.assertEqual((d["stopped"]["by"], d["stopped"]["by_name"], d["stopped"]["reason"]), (lead["id"], "Lead", "tâche finie"))
            self.assertTrue(self.s.store.get(sid))                         # nothing deleted
        again, = self.agent(lead["id"], [("stop_session", {"id": child["id"]})])
        self.assertTrue(again["already_stopped"])                          # Loop 57: idempotent, nothing done
        self.assertEqual(again["stopped"], [])
        self.s.resume(child["id"])                                         # brought back: the mark goes
        self.assertEqual(self.s.get(child["id"])["state"], "running")
        self.assertIsNone(self.s.get(child["id"])["stopped"])

    def test_a_grandchild_can_be_stopped_by_the_grandparent_and_interrupt_keeps_it_running(self):
        lead = self.s.create("Lead", "shell", self.tmp)
        (child,) = self.agent(lead["id"], [("start_session", {"name": "Child", "tool": "shell"})])
        (grand,) = self.agent(child["id"], [("start_session", {"name": "Grand", "tool": "shell"})])
        inter, = self.agent(lead["id"], [("stop_session", {"id": grand["id"], "mode": "interrupt"})])
        self.assertEqual(inter["interrupted"], grand["id"])
        self.assertEqual(self.s.get(grand["id"])["state"], "running")
        stopped, = self.agent(lead["id"], [("stop_session", {"id": grand["id"], "reason": "x"})])
        self.assertEqual(stopped["stopped"][0]["id"], grand["id"])
        bad, = self.agent(lead["id"], [("stop_session", {"id": child["id"], "mode": "erase"})])
        self.assertIn("interrupt or stop", bad["error"])

    def test_what_an_agent_may_never_stop(self):
        lead = self.s.create("Lead", "shell", self.tmp)
        (child,) = self.agent(lead["id"], [("start_session", {"name": "Child", "tool": "shell"})])
        (orch_child,) = self.agent(lead["id"], [("start_session", {"name": "O", "tool": "shell"})])
        self.s.store.update(orch_child["id"], role="orchestrator")
        (arch,) = self.agent(lead["id"], [("start_session", {"name": "A", "tool": "shell"})])
        self.s.store.update(arch["id"], archived=1)
        tools, (owner, me, up, orch, archived, nobody) = self.agent(lead["id"], [
            ("stop_session", {"id": self.owner["id"]}), ("stop_session", {"id": lead["id"]}),
            ("stop_session", {"id": "nope"}),
            ("stop_session", {"id": orch_child["id"]}), ("stop_session", {"id": arch["id"]}),
            ("list_sessions", {})], list_tools=True)
        self.assertIn("only stop sessions you started", owner["error"])
        self.assertIn("does not stop itself", me["error"])
        self.assertIn("error", up)
        self.assertIn("orchestrator", orch["error"])
        self.assertIn("archived", archived["error"])
        (from_child,) = self.agent(child["id"], [("stop_session", {"id": lead["id"]})])
        self.assertIn("only stop sessions you started", from_child["error"])    # never its parent
        env = {k: v for k, v in os.environ.items() if k != "AGMGD_SESSION"}
        env.update(AGMGD_HOME=self.tmp, AGMGD_PORT=str(self.srv.server_address[1]))
        (outside,) = self._run([], env, [("stop_session", {"id": child["id"]})])
        self.assertIn("only a session of Agent Manager", outside["error"])
        for t in tools:                                                    # no MCP path archives or removes
            self.assertNotIn("archive", t)
            self.assertNotIn("remove", t)
            self.assertNotIn("delete", t)
        self.assertEqual(self.s.get(self.owner["id"])["state"], "running")

    def test_the_brain_key_and_the_conversation_stay_and_the_final_state_is_masked(self):
        launched = []
        real_new = self.s.tmux.new_session
        self.s.tmux.new_session = lambda name, cwd, cmd, **kw: (launched.append(cmd), real_new(name, cwd, cmd, **kw))[1]
        lead = self.s.create("Lead", "shell", self.tmp)
        (kid,) = self.agent(lead["id"], [("start_session", {"name": "Kid", "tool": "claude"})])
        key = self.s.store.get(kid["id"])["brain_client"]
        self.assertTrue(key)
        self.s.send(kid["id"], "export OPENAI_API_KEY=sk-live-abcdefghijklmnopqrstuvwxyz")
        import time
        time.sleep(0.5)
        done, = self.agent(lead["id"], [("stop_session", {"id": kid["id"], "reason": "fin"})])
        final = done["stopped"][0]["final"]
        self.assertNotIn("sk-live-abc", json.dumps(final))
        self.assertEqual(self.s.store.get(kid["id"])["brain_client"], key)   # its key stays
        self.assertEqual(self.brain.revoked, [])
        self.assertNotIn("screen", self.s.get(kid["id"])["stopped"]["final"])  # the list stays light
        self.assertIn("screen", self.s.final_state(kid["id"]))

    def test_the_owners_stop_is_kept_too(self):
        self.s.stop(self.owner["id"], "pause café")
        st = self.s.get(self.owner["id"])["stopped"]
        self.assertEqual((st["by"], st["by_name"], st["reason"]), ("owner", "you", "pause café"))

    def test_a_client_stops_its_sessions_and_theirs_and_nothing_else(self):
        rid = self.repo()
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto", repos=[rid])
        other = self.s.mcp_clients.add("Other", level="drive", repos=[rid])
        reader = self.s.mcp_clients.add("Reader", level="read")
        (parent,) = self.client(c["id"], [("start_session", {"name": "Parent", "repo": rid})])
        (child,) = self.agent(parent["id"], [("start_session", {"name": "Child", "tool": "shell"})])
        tools, (owner, refused, grand) = self.client(c["id"], [
            ("stop_session", {"id": self.owner["id"]}),
            ("stop_session", {"id": parent["id"]}),
            ("stop_session", {"id": child["id"], "reason": "plus besoin"})], list_tools=True)
        self.assertIn("stop_session", tools)
        self.assertIn("only stop sessions you started", owner["error"])
        self.assertIn("still run under it", refused["error"])
        self.assertEqual(grand["stopped"][0]["by_name"], "ChatGPT")
        self.assertEqual(self.s.get(child["id"])["stopped"]["by"], "client:" + c["id"])
        (theirs,) = self.client(other["id"], [("stop_session", {"id": parent["id"]})])
        self.assertIn("only stop sessions you started", theirs["error"])
        tools, (ro,) = self.client(reader["id"], [("stop_session", {"id": parent["id"]})], list_tools=True)
        self.assertNotIn("stop_session", tools)
        self.assertIn("only read", ro["error"])
        (ok,) = self.client(c["id"], [("stop_session", {"id": parent["id"]})])
        self.assertEqual(ok["stopped"][0]["id"], parent["id"])


class LendSessionTest(Loop51Base):
    """51c: « rattacher/déléguer une session existante à un client externe autorisé par le propriétaire, sans nouveau
    terminal, contexte conservé, accès révocable, concurrence et contrôle serveur, plafond de permissions inchangé »."""

    def setUp(self):
        super().setUp()
        self.rid = self.repo()
        self.c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="edits", repos=[self.rid])

    def work(self, level="edits", **kw):
        return self.s.create("Work", "claude", "", repo=self.rid, level=level, **kw)

    def test_lent_taken_written_given_back_taken_back_in_the_same_terminal(self):
        w = self.work()
        terminal = self.s.get(w["id"])["tmux"]
        before = set(self.s.tmux.sessions())
        (early,) = self.client(self.c["id"], [("send_to_session", {"id": w["id"], "text": "hello"})])
        self.assertIn("only write to sessions you started", early["error"])            # not lent yet
        self.s.lend(self.c["id"], w["id"])
        self.assertEqual(self.s.get(w["id"])["lent"]["name"], "ChatGPT")
        tools, (listed, not_taken, taken, sent, stop, inter, detached, after) = self.client(self.c["id"], [
            ("list_delegations", {}),
            ("send_to_session", {"id": w["id"], "text": "hello"}),
            ("attach_session", {"id": w["id"]}),
            ("send_to_session", {"id": w["id"], "text": "continue the plan, déjà"}),
            ("stop_session", {"id": w["id"]}),
            ("stop_session", {"id": w["id"], "mode": "interrupt"}),
            ("detach_session", {"id": w["id"]}),
            ("send_to_session", {"id": w["id"], "text": "again"})], list_tools=True)
        self.assertTrue({"list_delegations", "attach_session", "detach_session"} <= set(tools))
        self.assertEqual([x["id"] for x in listed["sessions"]], [w["id"]])
        self.assertIn("take it first", not_taken["error"])
        self.assertTrue(taken["lent"]["attached"])
        self.assertEqual(sent, {"ok": True})
        self.assertIn("never stopped", stop["error"])
        self.assertEqual(inter["interrupted"], w["id"])
        self.assertIn("given back", detached["note"])
        self.assertIn("take it first", after["error"])
        self.assertEqual(set(self.s.tmux.sessions()), before)                           # no new terminal
        self.assertEqual(self.s.get(w["id"])["tmux"], terminal)
        self.assertEqual(self.s.get(w["id"])["state"], "running")
        self.assertEqual(self.s.get(w["id"])["level"], "edits")                         # its level unchanged
        self.s.take_back(w["id"])
        (gone, back) = self.client(self.c["id"], [("list_delegations", {}), ("attach_session", {"id": w["id"]})])
        self.assertEqual(gone["sessions"], [])
        self.assertIn("not lent to you", back["error"])

    def test_one_writer_besides_the_owner_the_parent_agent_waits(self):
        lead = self.s.create("Lead", "shell", self.tmp, level="edits")
        (kid,) = self.agent(lead["id"], [("start_session", {"name": "Kid", "tool": "claude", "repo": self.rid})])
        self.s.lend(self.c["id"], kid["id"])
        self.client(self.c["id"], [("attach_session", {"id": kid["id"]})])
        waits, nostop = self.agent(lead["id"], [("send_to_session", {"id": kid["id"], "text": "hi"}),
                                                ("stop_session", {"id": kid["id"]})])
        self.assertIn("lent to ChatGPT", waits["error"])
        self.assertIn("lent to a client", nostop["error"])
        self.client(self.c["id"], [("detach_session", {"id": kid["id"]})])
        (again,) = self.agent(lead["id"], [("send_to_session", {"id": kid["id"], "text": "hi"})])
        self.assertEqual(again, {"ok": True})

    def test_what_the_owner_can_never_lend(self):
        reader = self.s.mcp_clients.add("Reader", level="read")
        w = self.work()
        with self.assertRaisesRegex(ValueError, "only reads"):
            self.s.lend(reader["id"], w["id"])
        with self.assertRaisesRegex(ValueError, "never a shell"):
            self.s.lend(self.c["id"], self.owner["id"])
        loose = self.s.create("Elsewhere", "claude", self.tmp, level="edits")
        with self.assertRaisesRegex(ValueError, "not ticked"):
            self.s.lend(self.c["id"], loose["id"])
        high = self.work(level="auto")
        with self.assertRaisesRegex(PermissionError, "above your cap"):
            self.s.lend(self.c["id"], high["id"])
        self.s.lend(self.c["id"], w["id"])
        with self.assertRaisesRegex(ValueError, "already lent"):
            self.s.lend(self.c["id"], w["id"])
        arch = self.work()
        self.s.store.update(arch["id"], archived=1)
        with self.assertRaisesRegex(ValueError, "archived"):
            self.s.lend(self.c["id"], arch["id"])

    def test_the_cap_is_checked_on_every_write_and_another_client_never_takes_it(self):
        w = self.work()
        other = self.s.mcp_clients.add("Other", level="drive", cap="auto", repos=[self.rid])
        self.s.lend(self.c["id"], w["id"])
        (theirs,) = self.client(other["id"], [("attach_session", {"id": w["id"]})])
        self.assertIn("not lent to you", theirs["error"])
        self.client(self.c["id"], [("attach_session", {"id": w["id"]})])
        self.s.store.update(w["id"], level="auto")                                       # the owner raised it since
        (refused,) = self.client(self.c["id"], [("send_to_session", {"id": w["id"], "text": "go"})])
        self.assertIn("above your cap", refused["error"])

    def test_removing_the_client_or_the_time_ends_the_loan(self):
        w = self.work()
        self.s.lend(self.c["id"], w["id"])
        self.s.mcp_clients.revoke(self.c["id"])
        self.s._loans_seen = (0.0, {})
        self.assertIsNone(self.s.loan_of(w["id"]))
        self.assertIsNone(self.s.get(w["id"])["lent"])
        c2 = self.s.mcp_clients.add("ChatGPT2", level="drive", cap="edits", repos=[self.rid])
        self.s.lend(c2["id"], w["id"], hours=1e-7)                                       # ends almost at once
        import time
        time.sleep(0.05)
        self.assertIsNone(self.s.loan_of(w["id"]))


class BrainTrustTest(Loop51Base):
    """51d: « provenance par session et héritage borné, propositions de création de notes/journaux auto-appliquées par
    l'archiviste si autorisées, révocation/audit » · « désactivée par défaut, ajouts seulement, jamais
    suppressions/modifications; identité vérifiable et traçabilité »."""

    def test_each_key_says_where_its_session_comes_from(self):
        rid = self.repo()
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="edits", repos=[rid])
        (work,) = self.client(c["id"], [("start_session", {"name": "Work", "repo": rid})])
        (kid,) = self.agent(work["id"], [("start_session", {"name": "Kid", "tool": "claude"})])
        mine = self.s.create("Mine", "claude", self.tmp)
        names = {self.s.store.get(x)["brain_client"]: x for x in (work["id"], kid["id"], mine["id"])}
        label = {sid: self.brain.names[k] for k, sid in names.items()}
        self.assertEqual(label[work["id"]], f"ChatGPT › Work #{work['id'][:6]}")
        self.assertEqual(label[kid["id"]], f"Work › Kid #{kid['id'][:6]}")
        self.assertEqual(label[mine["id"]], "Mine")                        # the owner's: as before
        long = self.s.create("x" * 60, "claude", self.tmp, parent=mine["id"])
        self.assertLessEqual(len("Agent Manager · " + self.brain.names[self.s.store.get(long["id"])["brain_client"]]), 60)

    def test_off_by_default_on_only_for_new_documenting_keys_off_again_for_all(self):
        rid = self.repo()
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="edits", repos=[rid])
        self.assertFalse(self.s.brain_trust()["direct"])
        (before,) = self.client(c["id"], [("start_session", {"name": "Before", "repo": rid})])
        self.assertEqual(set(self.brain.direct.values()), {False})        # nothing filed directly by default
        with self.assertRaisesRegex(ValueError, "confirmation"):
            self.s.set_brain_trust(True)
        self.s.set_brain_trust(True, confirmed=True)
        (doc, nodoc) = self.client(c["id"], [("start_session", {"name": "Doc", "repo": rid}),
                                             ("start_session", {"name": "NoDoc", "repo": rid, "document": False})])
        key = lambda sid: self.s.store.get(sid)["brain_client"]
        self.assertTrue(self.brain.direct[key(doc["id"])])
        self.assertTrue(self.s.store.get(doc["id"])["brain_direct"])
        self.assertFalse(self.brain.direct[key(nodoc["id"])])             # not documenting: waits
        self.assertFalse(self.brain.direct[key(before["id"])])            # an existing key is never changed
        self.assertEqual(self.s.brain_trust()["keys_direct"], 1)
        self.assertTrue(self.s.brain_activity()["sessions"][doc["id"]]["direct"])
        out = self.s.set_brain_trust(False)                               # taken back from every key at once
        self.assertEqual((out["direct"], out["keys_direct"], out["failed"]), (False, 0, []))
        self.assertFalse(self.brain.direct[key(doc["id"])])

    def test_the_brain_is_asked_for_new_items_only(self):
        from engine.brain import LEVEL, Brain
        b = Brain.__new__(Brain)
        seen = []
        b.call = lambda method, path, body=None: (seen.append((method, path, body)), (200, {}))[1]
        self.assertTrue(b.set_direct("c123", True))
        self.assertEqual(seen, [("POST", "/mcp/clients/c123/level", {"level": "propose_items", "direct": True})])
        self.assertEqual(LEVEL, "propose_items")                          # never propose_changes



class ArchivedKeyTest(Loop51Base):
    """51e (owner, 2026-12-03): « oui, retire la clé d'une session archivée … pas de clé là »."""

    def test_archive_takes_the_key_back_and_resume_makes_a_new_one(self):
        self.s.set_brain_trust(True, confirmed=True)
        d = self.s.create("Docs", "claude", self.tmp, document=True)
        old = self.s.store.get(d["id"])["brain_client"]
        self.assertTrue(old and self.brain.direct[old])
        self.s.archive(d["id"])
        rec = self.s.store.get(d["id"])
        self.assertIn(old, self.brain.revoked)                            # it no longer works in the Brain
        self.assertEqual((rec["brain_client"], rec["brain_direct"], rec["brain_parked"]), ("", 0, 1))
        self.s.resume(d["id"])
        rec = self.s.store.get(d["id"])
        self.assertTrue(rec["brain_client"] and rec["brain_client"] != old)    # a new key, documenting as before
        self.assertEqual((rec["brain_document"], rec["brain_parked"]), (1, 0))
        self.assertTrue(self.brain.direct[rec["brain_client"]])           # the owner's trust, still on

    def test_a_session_without_a_key_stays_without_and_the_brain_away_is_tried_again(self):
        plain = self.s.create("Plain", "claude", self.tmp, brain=False)
        self.s.archive(plain["id"])
        self.s.resume(plain["id"])
        self.assertEqual(self.s.store.get(plain["id"])["brain_client"], "")    # never one it did not have
        d = self.s.create("Away", "claude", self.tmp)
        cid = self.s.store.get(d["id"])["brain_client"]
        self.brain.revoke = lambda c: False                                    # the Brain does not answer
        self.s.archive(d["id"])
        self.assertEqual(self.s.store.get(d["id"])["brain_client"], cid)      # kept, so it is tried again
        del self.brain.revoke                                                  # back
        self.assertEqual(self.s.park_archived_keys(force=True), 1)
        self.assertEqual(self.s.store.get(d["id"])["brain_client"], "")
        self.assertIn(cid, self.brain.revoked)


if __name__ == "__main__":
    unittest.main()
