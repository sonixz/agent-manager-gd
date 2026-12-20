"""Loop 59: MCP Tunnel Manager seen and driven from Agent Manager through its own command line.

Never the real manager, never a real tunnel: a stand-in program answers the manager's JSON contract (list, external,
status, start/stop/restart --yes, as its code and tests fix them on 2026-12-20) from a state file of its own, and
writes down every command it receives."""
import json
import os
import stat
import tempfile
import textwrap
import unittest

from tests.python.test_loop51 import Loop51Base

FAKE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    st = json.load(open(os.path.join(here, "state.json")))
    with open(os.path.join(here, "calls.log"), "a") as f:
        f.write(" ".join(sys.argv[1:]) + "\\n")
    cmd = sys.argv[1]
    if cmd == "list":
        print(json.dumps(st["list"])); sys.exit(0)
    if cmd == "external":
        print(json.dumps({"instances": st["instances"], "limits": [], "requests": []})); sys.exit(0)
    if cmd == "status":
        print(json.dumps(st["status"].get(sys.argv[2], {"verdict": "unreachable", "live": False, "ready": False,
                                                       "reason": "no answer"}))); sys.exit(0)
    if cmd in ("start", "stop", "restart"):
        if st.get("refuse"):
            print("refused: another client already serves this tunnel", file=sys.stderr); sys.exit(2)
        if st.get("detach"):   # like a tunnel-client left running, holding the output it was given
            import subprocess; subprocess.Popen(["sleep", "20"])
        print(cmd + "ed " + sys.argv[2]); sys.exit(0)
    sys.exit(1)
''')


def tunnel(name, managed=True, can_stop=True, can_restart=True, key="keyring", how="managed", health=""):
    return {"name": name, "tunnel_id": "tunnel_abcdef1234567890", "managed": managed, "kind": how, "adopted_pid": None,
            "lapsed": None, "mcp": "http://127.0.0.1:9000/mcp", "key_source": key, "health_url": health or None,
            "standing": {"stage": "managed" if managed else "registered", "how": how, "label": how, "ready_to_manage": managed,
                         "can_stop": can_stop, "can_restart": can_restart, "missing": [], "lapsed": None}}


class TunnelsBase(Loop51Base):
    def setUp(self):
        super().setUp()
        self.fake_dir = tempfile.mkdtemp(prefix="agmgd-fake-mtm-")
        self.prog = os.path.join(self.fake_dir, "mcp-tunnel-manager")
        with open(self.prog, "w") as f:
            f.write(FAKE)
        os.chmod(self.prog, stat.S_IRWXU)
        self.state({"list": [tunnel("docs", key="env:SECRET_VAR_NAME", health="http://127.0.0.1:41234"),
                             tunnel("brain", managed=False, can_stop=False, can_restart=False, how="watched", key="file:/home/x/k")],
                    "instances": [{"pid": 4242, "kind": "watched", "registered_as": "brain", "tunnel": "tunnel_abcd",
                                   "health_url": "http://127.0.0.1:18771", "verdict": "healthy", "live": True, "ready": True},
                                  {"pid": 777, "kind": "external", "registered_as": None, "tunnel": "tunnel_zzz",
                                   "health_url": "http://127.0.0.1:8080", "verdict": "healthy", "live": True, "ready": True}],
                    "status": {"docs": {"verdict": "stopped", "live": False, "ready": False, "reason": "not running"}}})
        self.t = self.s.tunnels
        self.t.set_policy({"cli": self.prog})

    def state(self, d):
        with open(os.path.join(self.fake_dir, "state.json"), "w") as f:
            json.dump(d, f)
        if hasattr(self, "t"):
            self.t._cache = (0.0, {})

    def calls(self):
        try:
            return open(os.path.join(self.fake_dir, "calls.log")).read().splitlines()
        except OSError:
            return []


class Seeing(TunnelsBase):
    def test_lists_tunnels_health_port_and_keeps_keys_out(self):
        st = self.t.state(fresh=True)
        self.assertTrue(st["manager"]["found"])
        self.assertEqual(st["manager"]["how"], "your choice")
        by = {t["name"]: t for t in st["tunnels"]}
        self.assertEqual(by["docs"]["port"], "41234")
        self.assertEqual(by["docs"]["verdict"], "stopped")
        self.assertEqual(by["docs"]["key"], "env")
        self.assertEqual(by["brain"]["port"], "18771")                      # from the running instance
        self.assertEqual(by["brain"]["instances"], 1)
        blob = json.dumps(st)
        self.assertNotIn("SECRET_VAR_NAME", blob)
        self.assertNotIn("/home/x/k", blob)
        self.assertEqual([e["pid"] for e in st["external"]], [777])         # shown, never adopted
        self.assertTrue(all(c.split()[0] in ("list", "external", "status") for c in self.calls()))   # read-only

    def test_nothing_may_be_done_by_default(self):
        st = self.t.state(fresh=True)
        self.assertEqual([t["actions"] for t in st["tunnels"]], [[], []])

    def test_not_found_says_how_to_without_guessing_versions(self):
        self.t.set_policy({"cli": ""})
        os.environ.pop("AGMGD_TUNNEL_MANAGER", None)
        old = os.environ["PATH"]
        os.environ["PATH"] = "/nonexistent"
        try:
            st = self.t.state(fresh=True)
        finally:
            os.environ["PATH"] = old
        self.assertFalse(st["manager"]["found"])
        self.assertIn("hint", st["manager"])

    def test_a_program_not_trusted_is_refused(self):
        with self.assertRaises(ValueError):
            self.t.set_policy({"cli": "relative/path"})
        os.chmod(self.prog, 0o666)
        with self.assertRaises(ValueError):
            self.t.set_policy({"cli": self.prog})


class Acting(TunnelsBase):
    def test_only_ticked_managed_tunnels_with_their_name_typed(self):
        with self.assertRaises(PermissionError) as e:
            self.t.act("docs", "start", "docs")
        self.assertIn("not ticked", str(e.exception))
        self.t.set_policy({"allowed": ["docs", "brain"]})
        with self.assertRaises(PermissionError) as e:
            self.t.act("docs", "start", "doc")
        self.assertIn("type the tunnel's name", str(e.exception))
        with self.assertRaises(PermissionError) as e:
            self.t.act("brain", "stop", "brain")
        self.assertIn("read-only", str(e.exception))
        r = self.t.act("docs", "start", "docs")
        self.assertEqual(r["result"], "done")
        self.assertIn("start docs --yes", self.calls())
        audit = [json.loads(l) for l in open(self.t.audit_path)]
        self.assertEqual([a.get("result") for a in audit if a["event"] == "start"], ["refused", "refused", "done"])

    def test_no_second_instance_and_the_managers_refusal_kept(self):
        self.t.set_policy({"allowed": ["docs"]})
        d = json.load(open(os.path.join(self.fake_dir, "state.json")))
        d["instances"].append({"pid": 5151, "kind": "managed", "registered_as": "docs", "verdict": "healthy", "live": True})
        self.state(d)
        with self.assertRaises(PermissionError) as e:
            self.t.act("docs", "start", "docs")
        self.assertIn("one instance only", str(e.exception))
        self.assertNotIn("start docs --yes", self.calls())
        d["refuse"] = True
        self.state(d)
        r = self.t.act("docs", "restart", "docs")
        self.assertEqual((r["result"], r["exit"]), ("refused by the manager", 2))

    def test_a_tunnel_left_running_does_not_hold_the_answer(self):
        import time
        self.t.set_policy({"allowed": ["docs"]})
        d = json.load(open(os.path.join(self.fake_dir, "state.json")))
        d["detach"] = True
        self.state(d)
        t0 = time.monotonic()
        r = self.t.act("docs", "start", "docs")
        self.assertEqual(r["result"], "done")
        self.assertLess(time.monotonic() - t0, 10)

    def test_owner_api_only(self):
        import urllib.request
        tok = open(os.path.join(self.tmp, "runtime", "api_token")).read().strip()
        port = self.srv.server_address[1]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/tunnels", headers={"Authorization": "Bearer " + tok})
        st = json.load(urllib.request.urlopen(req, timeout=30))
        self.assertEqual(len(st["tunnels"]), 2)
        import engine.mcp_agents as m
        names = {t["name"] for t in m.CLIENT_READ + m.CLIENT_DRIVE + m.CLIENT_PROVISION + m.CLIENT_TERMINAL}
        self.assertFalse([n for n in names if "tunnel" in n])               # no MCP door to tunnels


if __name__ == "__main__":
    unittest.main()
