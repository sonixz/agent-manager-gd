"""Loop 58: credentials by reference, configured vs verified, rotation; never a value through MCP.

Owner, 2026-12-20: launch parameters and credentials through secure local references; an individual Brain key revoked
at close and new at restore; diagnosis and rotation without exposing secrets; configured vs verified; no widening.
A test vault of its own (a temporary data folder); the value below must never come back in any answer or audit."""
import json
import os
import time
import unittest
from unittest import mock

from tests.python.test_loop51 import Loop51Base

VALUE = "sk-demo-NEVER-SHOWN-7f3a9c"


class CredBase(Loop51Base):
    def setUp(self):
        super().setUp()
        self.rid = self.repo()
        self.c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto", repos=[self.rid])
        self.s.vault.set("DEMO_TOKEN", VALUE, "a test value")

    def allow(self, **p):
        self.c = self.s.mcp_clients.set(self.c["id"], profile=p)

    def no_value_anywhere(self, *answers):
        blob = json.dumps(answers, ensure_ascii=False)
        self.assertNotIn(VALUE, blob)
        for folder in ("audit",):
            d = os.path.join(self.tmp, folder)
            for root, _, files in os.walk(d):
                for f in files:
                    with open(os.path.join(root, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotIn(VALUE, fh.read(), f)


class SecretsByName(CredBase):
    def test_none_by_default_never_widened(self):
        before = len(self.s.store.all())
        prof, r = self.client(self.c["id"], [("my_profile", {}),
                                             ("start_session", {"name": "S", "repo": self.rid, "brain": False, "secrets": ["DEMO_TOKEN"]})])
        self.assertEqual(prof["profile"]["secrets"], [])
        self.assertIn("not ticked for this client", r["error"])
        self.assertEqual(len(self.s.store.all()), before)                    # nothing started
        self.no_value_anywhere(prof, r)

    def test_a_ticked_name_is_given_by_reference_and_said_configured(self):
        self.allow(secrets=["DEMO_TOKEN", "NOT_THERE"])
        before = len(self.s.store.all())
        missing, = self.client(self.c["id"], [("start_session", {"name": "M", "repo": self.rid, "brain": False, "secrets": ["NOT_THERE"]})])
        self.assertIn("not in the owner's vault", missing["error"])
        self.assertEqual(len(self.s.store.all()), before)
        ok, = self.client(self.c["id"], [("start_session", {"name": "S", "repo": self.rid, "brain": False, "secrets": ["DEMO_TOKEN"]})])
        sid = ok["id"]
        self.assertEqual(self.s.secrets_of(sid), ["DEMO_TOKEN"])
        sec = ok["credentials"]["secrets"][0]
        self.assertEqual((sec["name"], sec["configured"]), ("DEMO_TOKEN", True))
        self.no_value_anywhere(ok, missing)

    def test_handed_at_start_is_verified_then_stale_after_a_rotation_in_the_vault(self):
        self.allow(secrets=["DEMO_TOKEN"])
        ok, = self.client(self.c["id"], [("start_session", {"name": "S", "repo": self.rid, "brain": False, "secrets": ["DEMO_TOKEN"]})])
        sid = ok["id"]
        self.s.port = self.srv.server_address[1]
        cmd = self.s.with_secrets(sid, ["true"])
        ticket = cmd[cmd.index("--") - 1]
        self.assertEqual(self.s.redeem_ticket(ticket)["env"]["DEMO_TOKEN"], VALUE)   # the launcher's door, once
        (v,) = self.client(self.c["id"], [("session_credentials", {"id": sid})])
        self.assertEqual(v["secrets"][0]["state"], "verified")
        time.sleep(0.05)
        self.s.vault.set("DEMO_TOKEN", VALUE + "-rotated")                            # the owner rotates it in Keys
        (v2,) = self.client(self.c["id"], [("session_credentials", {"id": sid})])
        self.assertEqual(v2["secrets"][0]["state"], "stale")
        self.assertIn("restart", v2["secrets"][0]["detail"])
        self.no_value_anywhere(v, v2)


class BrainKey(CredBase):
    def test_configured_then_rotated_only_when_it_does_not_run(self):
        ok, = self.client(self.c["id"], [("start_session", {"name": "B", "repo": self.rid})])
        sid = ok["id"]
        old = self.s.store.get(sid)["brain_client"]
        self.assertTrue(old)
        busy, view = self.client(self.c["id"], [("rotate_brain_key", {"id": sid}), ("session_credentials", {"id": sid})])
        self.assertIn("stop it first", busy["error"])
        self.assertTrue(view["second_brain"]["configured"])
        self.assertIn(view["second_brain"]["state"], ("unverified", "verified", "failed"))
        self.client(self.c["id"], [("stop_session", {"id": sid})])
        rot, = self.client(self.c["id"], [("rotate_brain_key", {"id": sid})])
        self.assertTrue(rot["rotated"] and rot["configured"] and not rot["verified"])
        new = self.s.store.get(sid)["brain_client"]
        self.assertTrue(new and new != old)
        self.assertIn(old, self.brain.revoked)
        audit = open(os.path.join(self.tmp, "audit", "credentials.jsonl")).read()
        self.assertIn("rotated", audit)
        self.assertNotIn(new, audit)                                                   # ids of keys never written there

    def test_another_clients_session_is_not_readable(self):
        ok, = self.client(self.c["id"], [("start_session", {"name": "B", "repo": self.rid, "brain": False})])
        other = self.s.mcp_clients.add("Other", level="drive", cap="auto")
        a, b = self.client(other["id"], [("session_credentials", {"id": ok["id"]}), ("rotate_brain_key", {"id": ok["id"]})])
        self.assertIn("not yours", a["error"])
        self.assertIn("not yours", b["error"])

    def test_close_revokes_restore_comes_back_with_a_new_key_said_configured(self):
        self.allow(lifecycle="own")
        ok, = self.client(self.c["id"], [("start_session", {"name": "B", "repo": self.rid})])
        sid = ok["id"]
        old = self.s.store.get(sid)["brain_client"]
        with mock.patch.object(self.s, "activity", return_value=("idle", "")):
            closed, view = self.client(self.c["id"], [("close_session", {"id": sid, "include_remote_control": True}),
                                                      ("session_credentials", {"id": sid})])
        self.assertTrue(closed.get("closed"), closed)
        self.assertFalse(view["second_brain"]["configured"])
        self.assertTrue(view["second_brain"]["parked"])
        (back,) = self.client(self.c["id"], [("restore_session", {"id": sid})])
        self.assertTrue(back["credentials"]["second_brain"]["configured"])
        self.assertNotEqual(self.s.store.get(sid)["brain_client"], old)


class GitHubKey(CredBase):
    def test_its_own_key_configured_and_github_asked_only_when_said(self):
        ok, = self.client(self.c["id"], [("start_session", {"name": "G", "repo": self.rid, "brain": False})])
        (v,) = self.client(self.c["id"], [("session_credentials", {"id": ok["id"]})])
        self.assertEqual(v["github"]["repo"], self.rid)
        self.assertIn(v["github"]["state"], ("off", "unverified"))                    # never asked without check_github
        with mock.patch.object(self.s, "github_key_state", return_value={"found": True, "write": True}):
            os.makedirs(os.path.dirname(self.s.repos.key_path(self.rid)), exist_ok=True)
            for suffix in ("", ".pub"):
                with open(self.s.repos.key_path(self.rid) + suffix, "w") as f:
                    f.write("test key material (not a real key)\n")
            (v2,) = self.client(self.c["id"], [("session_credentials", {"id": ok["id"], "check_github": True})])
        self.assertEqual(v2["github"]["state"], "verified")
        self.assertNotIn("test key material", json.dumps(v2))


if __name__ == "__main__":
    unittest.main()
