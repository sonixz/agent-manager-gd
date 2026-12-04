"""Loop 52: the launch options of start_session named and required, and what a session got said in session_status.

Owner, 2026-12-03 (Second Brain, « Standard de lancement des sessions via Agent Manager »): every session ChatGPT
starts has Remote Control, Loop0, the Second Brain and documenting on; « vérifier la configuration effective au
lancement; ne pas lancer de session non conforme si le standard ne peut être garanti »."""
import json
import os
import subprocess
import unittest

from engine.sessions import Sessions
from tests.python.test_loop51 import Loop51Base, StubBrain

ALL = ["remote", "brain", "document", "loop0"]


class Brain52(StubBrain):
    """The stand-in Brain, whose state, calls and proposals a test sets."""
    def __init__(self, home):
        super().__init__(home)
        self.up, self.give_keys, self.calls, self.props = True, True, {}, []

    def connect(self, name):
        return super().connect(name) if self.give_keys else ""

    def status(self):
        return {"connected": self.up}

    def keys_activity(self):
        return {cid: {"calls": self.calls.get(cid, 0), "last_seen": "2026-12-03T10:00:00Z"} for cid in self.names if cid not in self.revoked}

    def proposals(self):
        return self.props


class Loop52Base(Loop51Base):
    def setUp(self):
        super().setUp()
        self.brain = Brain52(os.path.join(self.tmp, "brain"))
        self.s.brain = self.brain
        self.s.BRAIN_SEEN_S = 0.0   # every call asks the stand-in again
        self.s.mcp.add("loop0", url="https://example.invalid/loop0")
        self.rid = self.repo()

    def chatgpt(self, profile=None):
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto", repos=[self.rid])
        if profile is not None:
            self.s.mcp_clients.set(c["id"], profile=profile)
        return c["id"]

    def count(self):
        return len(self.s.store.all())


class ClientLaunchTest(Loop52Base):
    def test_my_profile_says_each_option_its_default_and_whether_it_may_be_turned_on(self):
        cid = self.chatgpt({"mcps": ["loop0"]})
        (me,) = self.client(cid, [("my_profile", {})])
        o = me["launch_options"]
        self.assertEqual((o["remote"]["default"], o["brain"]["default"], o["document"]["default"]), (True, True, True))
        self.assertEqual((o["loop0"]["default"], o["loop0"]["may_turn_on"], o["loop0"]["in_catalogue"]), (False, True, True))
        self.assertTrue(o["brain"]["running"])
        cid2 = self.chatgpt()                                              # loop0 not ticked for it
        (me2,) = self.client(cid2, [("my_profile", {})])
        self.assertFalse(me2["launch_options"]["loop0"]["may_turn_on"])

    def test_the_standard_required_starts_with_all_four_on_and_says_it(self):
        cid = self.chatgpt({"mcps": ["loop0"]})
        tools, (w,) = self.client(cid, [("start_session", {"name": "Work", "repo": self.rid, "loop0": True, "require": ALL,
                                                            "prompt": "Read the README"})], list_tools=True)
        self.assertNotIn("error", w, w)
        p = w["profile"]
        self.assertEqual((p["remote_control"], p["brain"], p["document"], p["loop0"]), (True, True, True, True))
        lr = w["launch"]
        self.assertEqual(lr["required"], sorted(ALL))
        self.assertEqual(lr["requested"]["by"], "client:" + cid)
        self.assertEqual(lr["differences"], [])
        con = lr["connections"]
        self.assertEqual(con["remote_control"]["state"], "unverified")      # claude.ai's side is not visible from here
        self.assertEqual((con["second_brain"]["state"], con["document"]["state"]), ("unverified", "unverified"))
        self.assertEqual(con["loop0"]["state"], "unverified")
        rec = self.s.store.get(w["id"])
        with open(os.path.join(self.tmp, "sessions", w["id"], "mcp.json")) as f:
            servers = json.load(f)["mcpServers"]
        self.assertIn("loop0", servers)
        self.assertIn("second-brain", servers)
        self.assertIn("--remote-control", self.s.command_for(self.s.get(w["id"])))
        self.assertNotIn(rec["brain_client"], json.dumps(lr))               # never a key id
        # the Brain sees calls, then an item proposed: verified
        self.brain.calls[rec["brain_client"]] = 3
        self.brain.props = [{"client_id": rec["brain_client"], "status": "pending", "title": "j", "created_at": "2026-12-03T10:00:00Z"}]
        (st,) = self.client(cid, [("session_status", {"id": w["id"]})])
        con = st["launch"]["connections"]
        self.assertEqual((con["second_brain"]["state"], con["second_brain"]["calls"]), ("verified", 3))
        self.assertEqual((con["document"]["state"], con["document"]["proposals"]), ("verified", 1))
        # its key gone: failed, said
        self.brain.revoked.append(rec["brain_client"])
        (st,) = self.client(cid, [("session_status", {"id": w["id"]})])
        self.assertEqual(st["launch"]["connections"]["second_brain"]["state"], "failed")

    def test_required_but_not_allowed_starts_nothing(self):
        cid = self.chatgpt()
        self.make_legacy(cid)                                              # Loop 50's client: no Remote Control
        before = self.count()
        rem, l0, contra, cx, ok = self.client(cid, [
            ("start_session", {"name": "R", "repo": self.rid, "require": ["remote"]}),
            ("start_session", {"name": "L", "repo": self.rid, "require": ["loop0"]}),
            ("start_session", {"name": "C", "repo": self.rid, "remote": False, "require": ["remote"]}),
            ("start_session", {"name": "X", "repo": self.rid, "tool": "codex", "require": ["document"]}),
            ("start_session", {"name": "Fine", "repo": self.rid, "remote": True})])
        self.assertIn("required but not allowed: remote", rem["error"])
        self.assertIn("not ticked for this client: loop0", l0["error"])
        self.assertIn("asked off and required", contra["error"])
        self.assertIn("document: Claude Code only", cx["error"])
        self.assertEqual(self.count(), before + 1)                         # only the call without require started
        self.assertFalse(ok["profile"]["remote_control"])                  # lowered, as in Loop 51, and said
        self.assertIn("remote: asked on, off now", ok["launch"]["differences"])

    def test_the_brain_away_or_giving_no_key_starts_nothing_and_leaves_no_worktree(self):
        cid = self.chatgpt()
        self.brain.up = False
        (down,) = self.client(cid, [("start_session", {"name": "Down", "repo": self.rid, "worktree": True, "require": ["brain"]})])
        self.assertIn("the Second Brain is not answering", down["error"])
        self.brain.up, self.brain.give_keys = True, False
        before = self.count()
        (nokey,) = self.client(cid, [("start_session", {"name": "Nokey", "repo": self.rid, "worktree": True, "require": ["document"]})])
        self.assertIn("gave no key", nokey["error"])
        self.assertEqual(self.count(), before)
        clone = self.s.repos.ensure_clone(self.rid)
        listed = subprocess.run(["git", "-C", clone, "worktree", "list"], capture_output=True, text=True).stdout
        self.assertNotIn("nokey", listed)
        # without require the same launch goes on, lowered and said (Loop 51's behaviour)
        (soft,) = self.client(cid, [("start_session", {"name": "Soft", "repo": self.rid, "document": True})])
        self.assertFalse(soft["profile"]["document"])
        self.assertIn("document: asked on, off now", soft["launch"]["differences"])

    def test_a_key_made_just_now_is_not_said_failed_by_the_brain_kept_in_memory(self):
        self.s.BRAIN_SEEN_S = 15.0                                         # the engine's own pace
        cid = self.chatgpt()
        self.s.launch_refusals({"brain"}, "claude", True, True, True, [])   # fills the memory before the key exists
        (w,) = self.client(cid, [("start_session", {"name": "Fresh", "repo": self.rid, "require": ["brain"]})])
        self.assertEqual(w["launch"]["connections"]["second_brain"]["state"], "unverified")

    def test_a_client_reads_the_launch_of_its_own_sessions_only(self):
        cid = self.chatgpt()
        (w,) = self.client(cid, [("start_session", {"name": "Mine", "repo": self.rid})])
        other = self.s.create("Owner's agent", "claude", self.tmp)
        mine, theirs = self.client(cid, [("session_status", {"id": w["id"]}), ("session_status", {"id": other["id"]})])
        self.assertIn("launch", mine)
        self.assertNotIn("launch", theirs)
        self.assertEqual(theirs["id"], other["id"])                        # its state stays readable, as before

    def test_without_the_new_options_nothing_changes(self):
        cid = self.chatgpt()
        (w,) = self.client(cid, [("start_session", {"name": "Plain", "repo": self.rid})])
        p = w["profile"]
        self.assertEqual((p["remote_control"], p["brain"], p["document"], p["loop0"]), (True, True, True, False))
        self.assertEqual(w["launch"]["required"], [])
        self.assertEqual(w["launch"]["requested"]["remote"], None)          # not said: the profile decided


class AgentLaunchTest(Loop52Base):
    def test_an_agent_gives_loop0_and_requires_it_only_when_its_session_has_it(self):
        lead = self.s.create("Lead", "claude", self.tmp, mcps=["loop0"], remote=True)
        bare = self.s.create("Bare", "claude", self.tmp)
        tools, (kid, st) = self.agent(lead["id"], [
            ("start_session", {"name": "Kid", "tool": "claude", "loop0": True, "require": ALL, "document": True}),
            ("session_status", {"id": lead["id"]})], list_tools=True)
        self.assertNotIn("error", kid, kid)
        p = kid["profile"]
        self.assertEqual((p["remote_control"], p["brain"], p["document"], p["loop0"]), (True, True, True, True))
        self.assertEqual(kid["launch"]["requested"]["by"], "agent:" + lead["id"])
        self.assertIn("launch", st)
        (no,) = self.agent(bare["id"], [("start_session", {"name": "Kid2", "tool": "claude", "loop0": True})])
        self.assertIn("does not have these MCP servers", no["error"])
        (sh,) = self.agent(bare["id"], [("start_session", {"name": "Sh", "tool": "shell", "require": ["remote"]})])
        self.assertIn("Remote Control is Claude Code's", sh["error"])

    def test_the_owners_launch_is_recorded_and_an_old_session_says_it_is_not_known(self):
        old = self.s.create("Old", "claude", self.tmp)                       # straight through create: no request
        self.assertIn("not recorded", self.s.launch_state(old["id"])["note"])
        req, need = Sessions.parse_launch({"remote": True, "document": True, "brain": True}, "owner")
        self.assertEqual((req["remote"], req["brain"], need), (True, True, []))
        with self.assertRaisesRegex(ValueError, "require: a list"):
            Sessions.parse_launch({"require": ["secrets"]}, "owner")
        with self.assertRaisesRegex(ValueError, "needs the Second Brain"):
            Sessions.parse_launch({"document": True, "brain": False}, "owner")


if __name__ == "__main__":
    unittest.main()
