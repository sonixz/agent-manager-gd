"""Loop 57: a session's lifecycle from a client the owner allows, and from the app; nothing is ever deleted.

Owner, 2026-12-06 (Second Brain 889d0bde214f4fed) and 2026-12-20: list by activity and age, stop, close/archive,
restore, cleanup with a dry run and an express confirmation; never treat stop as delete; protect work in progress,
services, Remote Control, unpushed work; the client's own sessions by default, the owner's only when allowed.
Sessions here are the test's own (an engine of its own, a private tmux socket): never the owner's."""
import json
import os
import subprocess
import time
import unittest
from unittest import mock

from engine.lifecycle import PLAN_LIFE_S
from tests.python.test_loop51 import Loop51Base, git


class LifecycleBase(Loop51Base):
    def setUp(self):
        super().setUp()
        self.c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto")

    def allow(self, mode="own"):
        self.c = self.s.mcp_clients.set(self.c["id"], profile={"lifecycle": mode})

    def mine(self, name, tool="shell", cwd=None, client=None, **kw):
        d = self.s.create(name, tool, cwd or self.tmp, **kw)
        self.s.store.update(d["id"], client=(client or self.c)["id"])
        return d["id"]

    def audit(self):
        try:
            with open(self.s.lifecycle.audit_path) as f:
                return [json.loads(x) for x in f]
        except OSError:
            return []


class Access(LifecycleBase):
    def test_off_by_default_said_why_and_nothing_changes(self):
        sid = self.mine("Mine")
        prof, close, plan = self.client(self.c["id"], [("my_profile", {}), ("close_session", {"id": sid}),
                                                       ("cleanup_plan", {"idle_more_than_h": 0})])
        self.assertFalse(prof["lifecycle"]["on"])
        self.assertEqual(prof["lifecycle"]["mode"], "off")
        self.assertIn("has not allowed", close["error"])
        self.assertIn("has not allowed", plan["error"])
        self.assertEqual(self.s.get(sid)["state"], "running")
        self.assertEqual(self.audit()[-1]["result"], "refused")

    def test_own_reaches_its_sessions_not_the_owners_nor_another_clients(self):
        self.allow("own")
        other = self.s.mcp_clients.add("Other", level="drive", cap="auto")
        theirs = self.mine("Theirs", client=other)
        r_owner, r_other = self.client(self.c["id"], [("close_session", {"id": self.owner["id"]}),
                                                      ("close_session", {"id": theirs})])
        self.assertIn("owner's sessions are not yours", r_owner["error"])
        self.assertIn("another client", r_other["error"])
        self.allow("owner")
        r_owner, r_other = self.client(self.c["id"], [("close_session", {"id": self.owner["id"], "reason": "fini"}),
                                                      ("close_session", {"id": theirs})])
        self.assertTrue(r_owner["closed"])
        self.assertIn("another client", r_other["error"])     # never another client's, even with « owner »

    def test_a_reader_never_acts(self):
        r = self.s.mcp_clients.add("Reader", level="read")
        sid = self.mine("R", client=r)
        tools = self.client(r["id"], [], list_tools=True)[0]
        self.assertNotIn("close_session", tools)
        self.assertNotIn("cleanup_apply", tools)
        self.assertEqual(self.s.get(sid)["state"], "running")


class CloseRestore(LifecycleBase):
    def test_close_is_stop_plus_history_idempotent_and_restore_brings_a_new_brain_key(self):
        self.allow("own")
        sid = self.mine("Work", tool="claude", brain=True)
        key = self.s.store.get(sid)["brain_client"]
        self.assertTrue(key)
        (busy,) = self.client(self.c["id"], [("close_session", {"id": sid})])
        self.assertIn("work in progress is never cut", busy["error"])     # the stand-in never leaves « starting »
        with mock.patch.object(self.s, "activity", return_value=("idle", "")):   # now its turn is over
            done, again = self.client(self.c["id"], [("close_session", {"id": sid, "reason": "tâche finie"}),
                                                     ("close_session", {"id": sid})])
        self.assertTrue(done.get("closed") and done["stopped"], done)
        self.assertTrue(again.get("already_archived"), again)
        rec = self.s.store.get(sid)
        self.assertTrue(rec["archived"])
        self.assertEqual(rec["stop_reason"], "tâche finie")
        self.assertIn(key, self.brain.revoked)                 # Loop 51e: an archived session holds no key
        self.assertEqual(rec["brain_client"], "")
        back, back_again, started = self.client(self.c["id"], [("restore_session", {"id": sid}),
                                                               ("restore_session", {"id": sid}),
                                                               ("restore_session", {"id": sid, "start": True})])
        self.assertTrue(back["restored"])
        self.assertTrue(back_again["already_restored"])
        new_key = self.s.store.get(sid)["brain_client"]
        self.assertTrue(new_key and new_key != key)            # a new key, never the revoked one
        self.assertTrue(started["started"])
        self.assertEqual(self.s.get(sid)["state"], "running")
        self.assertTrue(self.s.store.get(sid))                 # nothing was ever deleted
        (running,) = self.client(self.c["id"], [("restore_session", {"id": sid, "start": True})])
        self.assertTrue(running["already_running"])
        events = [(a["event"], a["result"]) for a in self.audit()]
        self.assertIn(("close", "closed"), events)
        self.assertIn(("restore", "restored"), events)

    def test_stop_session_is_idempotent_for_a_client(self):
        sid = self.mine("S")
        first, second = self.client(self.c["id"], [("stop_session", {"id": sid}), ("stop_session", {"id": sid})])
        self.assertEqual(len(first["stopped"]), 1)
        self.assertTrue(second["already_stopped"])
        self.assertEqual(second["stopped"], [])


class Protections(LifecycleBase):
    def reasons(self, sid, **kw):
        return [p["reason"] for p in self.s.lifecycle.protections(self.s.get(sid), **kw)]

    def test_each_protection_is_named_and_refuses_the_close(self):
        self.allow("own")
        a = self.mine("Plain")
        self.assertEqual(self.reasons(a), [])
        self.s.lifecycle.set_keep(a, True)
        self.assertEqual(self.reasons(a), ["keep"])
        (r,) = self.client(self.c["id"], [("close_session", {"id": a})])
        self.assertIn("pinned", r["error"])
        self.assertEqual(self.s.get(a)["state"], "running")
        svc = self.mine("OpenAI tunnel — health")
        self.assertIn("service", self.reasons(svc))
        brain = self.mine("Second Brain watcher")
        self.assertIn("service", self.reasons(brain))
        rc = self.mine("RC")
        self.s.store.update(rc, remote_control=1)
        self.assertIn("remote_control", self.reasons(rc))
        self.assertNotIn("remote_control", self.reasons(rc, include_remote_control=True))
        (r,) = self.client(self.c["id"], [("close_session", {"id": rc, "include_remote_control": True})])
        self.assertTrue(r["closed"])                           # included explicitly

    def test_busy_descendants_cloud_and_loan(self):
        parent = self.mine("Parent")
        child = self.s.create("Child", "shell", self.tmp, parent=parent)
        self.assertIn("descendants", self.reasons(parent))
        d = {**self.s.get(child["id"]), "activity": "working"}
        self.assertIn("busy", [p["reason"] for p in self.s.lifecycle.protections(d)])
        d = {**self.s.get(child["id"]), "cwd": "/work"}
        self.assertIn("cloud", [p["reason"] for p in self.s.lifecycle.protections(d)])
        with mock.patch.object(self.s, "loan_of", return_value={"client_id": "x", "attached": False}):
            self.assertIn("loan", self.reasons(child["id"]))

    def test_uncommitted_unpushed_and_unmerged_work_is_protected(self):
        work = os.path.join(self.tmp, "proj")
        os.makedirs(work)
        git(work, "init", "-q", "-b", "main")
        git(work, "commit", "-q", "--allow-empty", "-m", "start")
        sid = self.mine("In a repo", cwd=work)
        self.assertIn("unpushed", self.reasons(sid))           # commits on no remote
        with open(os.path.join(work, "new.txt"), "w") as f:
            f.write("x")
        self.s.lifecycle._git_cache.clear()
        self.assertIn("dirty", self.reasons(sid))
        wt = os.path.join(self.tmp, "proj-wt")
        git(work, "worktree", "add", "-q", "-b", "am/w", wt)
        git(wt, "commit", "-q", "--allow-empty", "-m", "work")
        rec = {**self.s.get(sid), "worktree": wt, "base_repo": work}
        self.assertIn("unmerged", [p["reason"] for p in self.s.lifecycle.protections(rec)])


class Cleanup(LifecycleBase):
    def test_plan_is_a_dry_run_apply_needs_the_phrase_and_checks_again(self):
        self.allow("own")
        a, b, c = self.mine("A"), self.mine("B"), self.mine("C")
        kept = self.mine("Kept")
        self.s.lifecycle.set_keep(kept, True)
        (plan,) = self.client(self.c["id"], [("cleanup_plan", {"idle_more_than_h": 0, "mine": True})])
        self.assertTrue(plan["dry_run"])
        self.assertEqual(sorted(x["id"] for x in plan["would_close"]), sorted([a, b, c]))
        self.assertIn(kept, [x["id"] for x in plan["left_alone"]])
        self.assertNotIn(self.owner["id"], [x["id"] for x in plan["would_close"]])   # mine: true
        self.assertEqual(plan["confirm"], "close 3 sessions")
        for sid in (a, b, c, kept):
            self.assertEqual(self.s.get(sid)["state"], "running")                      # nothing changed
        self.s.lifecycle.touch(b)                                                         # B is used meanwhile
        time.sleep(1.1)
        wrong, = self.client(self.c["id"], [("cleanup_apply", {"plan_id": plan["plan_id"], "hash": plan["hash"], "confirm": "yes"})])
        self.assertIn("close 3 sessions", wrong["error"])
        done, twice = self.client(self.c["id"], [("cleanup_apply", {"plan_id": plan["plan_id"], "hash": plan["hash"], "confirm": plan["confirm"]}),
                                                 ("cleanup_apply", {"plan_id": plan["plan_id"], "hash": plan["hash"], "confirm": plan["confirm"]})])
        self.assertEqual(sorted(x["id"] for x in done["closed"]), sorted([a, c]))
        self.assertEqual([x["id"] for x in done["skipped"]], [b])
        self.assertIn("changed since the plan", done["skipped"][0]["why"])
        self.assertTrue(twice["already_applied"])
        for sid in (a, b, c, kept):
            self.assertTrue(self.s.store.get(sid))                                       # never deleted
        self.assertEqual(self.s.get(kept)["state"], "running")

    def test_a_session_used_after_the_plan_is_skipped_even_when_the_wall_clock_went_back(self):
        """Gate 55–62: seen in a full run, the wall clock (WSL) stepped back, so B's « used now » was older than its
        creation and the plan still closed it. A use is counted, and its time never goes back."""
        from unittest import mock
        from engine import lifecycle as lc
        self.allow("own")
        a, b = self.mine("A"), self.mine("B")
        (plan,) = self.client(self.c["id"], [("cleanup_plan", {"idle_more_than_h": 0, "mine": True})])
        before = self.s.store.get(b)["last_activity"]
        with mock.patch.object(lc, "_now_wall", return_value=1000.0):                      # far in the past
            self.s.lifecycle.touch(b)
        self.assertGreater(self.s.store.get(b)["last_activity"], max(before, self.s.store.get(b)["created"]))
        (done,) = self.client(self.c["id"], [("cleanup_apply", {"plan_id": plan["plan_id"], "hash": plan["hash"], "confirm": plan["confirm"]})])
        self.assertEqual([x["id"] for x in done["closed"]], [a])
        self.assertEqual([x["id"] for x in done["skipped"]], [b])

    def test_a_plan_expires_and_is_only_its_makers(self):
        self.allow("owner")
        self.mine("A")
        (plan,) = self.client(self.c["id"], [("cleanup_plan", {"idle_more_than_h": 0, "mine": True})])
        other = self.s.mcp_clients.add("Other", level="drive", cap="auto")
        self.s.mcp_clients.set(other["id"], profile={"lifecycle": "own"})
        (r,) = self.client(other["id"], [("cleanup_apply", {"plan_id": plan["plan_id"], "hash": plan["hash"], "confirm": plan["confirm"]})])
        self.assertIn("not yours", r["error"])
        self.s.lifecycle._plans[plan["plan_id"]]["expires"] -= PLAN_LIFE_S + 1
        (r,) = self.client(self.c["id"], [("cleanup_apply", {"plan_id": plan["plan_id"], "hash": plan["hash"], "confirm": plan["confirm"]})])
        self.assertIn("expired", r["error"])

    def test_a_plan_needs_a_filter(self):
        self.allow("own")
        (r,) = self.client(self.c["id"], [("cleanup_plan", {})])
        self.assertIn("at least one filter", r["error"])


class Listing(LifecycleBase):
    def test_real_last_activity_not_merely_alive(self):
        sid = self.mine("L")
        la, src = self.s.lifecycle.last_activity(self.s.get(sid))
        self.assertEqual(src, "created")
        self.s.lifecycle.observe(self.s.store.get(sid), "idle")              # alive and idle: not activity
        self.assertEqual(self.s.store.get(sid)["last_activity"], 0)
        self.s.lifecycle.observe(self.s.store.get(sid), "working")
        self.assertGreater(self.s.store.get(sid)["last_activity"], 0)
        self.s.send(sid, "echo hi")
        self.assertEqual(self.s.lifecycle.last_activity(self.s.get(sid))[1], "seen busy or acted on")

    def test_list_sessions_filters_and_lifecycle_through_mcp(self):
        self.allow("own")
        a = self.mine("Alpha one")
        self.mine("Beta")
        tools, (all_, flt) = self.client(self.c["id"], [("list_sessions", {}),
                                                         ("list_sessions", {"name": "alpha", "lifecycle": True, "states": ["running"]})],
                                         list_tools=True)
        for t in ("close_session", "restore_session", "cleanup_plan", "cleanup_apply"):
            self.assertIn(t, tools)
        self.assertFalse(any(t in tools for t in ("remove_session", "delete_session", "purge")))
        self.assertNotIn("lifecycle", all_["sessions"][0])                    # unchanged without filters
        self.assertEqual([s["id"] for s in flt["sessions"]], [a])
        lc = flt["sessions"][0]["lifecycle"]
        for k in ("created", "last_activity", "last_activity_source", "idle_h", "age_h", "protected", "actions", "git"):
            self.assertIn(k, lc)
        self.assertIn("close", lc["actions"])

    def test_the_owners_api(self):
        sid = self.mine("Owner view")
        import urllib.request
        port = self.srv.server_address[1]
        tok = open(os.path.join(self.tmp, "runtime", "api_token")).read().strip()

        def call(method, path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        out = call("GET", "/lifecycle?states=running")
        self.assertIn(sid, [s["id"] for s in out["sessions"]])
        call("POST", f"/sessions/{sid}/keep", {"on": True})
        plan = call("POST", "/lifecycle/plan", {"idle_more_than_h": 0})
        self.assertIn(sid, [x["id"] for x in plan["left_alone"]])
        call("POST", f"/sessions/{sid}/keep", {"on": False})
        self.assertTrue(call("POST", f"/sessions/{sid}/close", {"reason": "done"})["closed"])
        self.assertTrue(call("POST", f"/sessions/{sid}/restore", {})["restored"])


if __name__ == "__main__":
    unittest.main()
