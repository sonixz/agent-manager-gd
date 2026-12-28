"""Loop 13: the sandbox manager against a fake Fly (every command recorded)."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from urllib.error import HTTPError

import engine.sessions as sessions_mod
from engine.api import load_token, serve
from engine.keys import Keys
from engine.sandboxes import Sandboxes
from engine.sessions import Sessions
from engine.store import Store
from engine.tmux import Tmux


class FakeFly:
    def __init__(self):
        self.calls = []
        self.machines = [{"id": "orphan-1", "name": "sandbox-old", "state": "stopped", "events": []}]
        self.ips = []

    def available(self):
        return True

    def env(self):
        return dict(os.environ)

    def run(self, *args, timeout=0, cwd=None, inp=None):
        self.calls.append(args)
        if args[:2] == ("machine", "run"):
            name = args[args.index("--name") + 1]
            self.machines.append({"id": "m-" + name, "name": name, "state": "started", "events": [
                {"type": "launch", "timestamp": 1_000_000}, {"type": "stop", "timestamp": 1_000_000 + 3_600_000},
                {"type": "start", "timestamp": 1_000_000 + 7_200_000}]})
        if args[:2] == ("machine", "destroy"):
            self.machines = [m for m in self.machines if m["id"] != args[2]]
        if args[:2] == ("ips", "allocate-v6"):
            self.ips.append({"Address": "2a09:8280:1::1", "Type": "v6", "ID": "ip6"})
        if args[:2] == ("ips", "allocate-v4"):
            self.ips.append({"Address": "66.241.124.10", "Type": "shared_v4", "ID": ""})
        if args[:2] == ("ips", "release"):
            self.ips = [i for i in self.ips if i["Address"] != args[2]]
        if args[:2] == ("volumes", "create") and getattr(self, "fail_volume", False):
            return 1, self.fail_volume if isinstance(self.fail_volume, str) else "no capacity"
        return 0, "ok"

    def json(self, *args):
        self.calls.append(args)
        if args[:2] == ("orgs", "list"):
            return {"agent-manager": "Agent Manager"}
        if args[:2] == ("machine", "list"):
            return self.machines
        if args[:2] == ("ips", "list"):
            return list(self.ips)
        if args[:2] == ("apps", "list"):
            return [{"Name": "agmgd-spike-96416e", "Status": "deployed"}] + getattr(self, "apps_extra", [])
        return []


class FakeBrain:
    def __init__(self):
        self.revoked = []

    def connect(self, name):
        return "cbrain1"

    def revoke(self, cid):
        self.revoked.append(cid)
        return True

    def clients(self):
        return [{"id": c, "name": "Agent Manager · " + c, "created_at": "", "last_seen": None, "calls": 0}
                for c in ("cbrain1", "cold-test") if c not in self.revoked]

    def status(self):
        return {"connected": True}

    def mcp_forward(self, cid, body, session):
        return {"status": 200, "text": json.dumps({"client": cid, "echo": json.loads(body)}), "session": "s1"}

    def server_spec(self, cid):
        return {"command": "x", "args": []}


@unittest.skipUnless(shutil.which("tmux"), "tmux is needed")
class SandboxesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-sbx-")
        os.environ["AGMGD_KEYS_PLAIN"] = "1"
        self.old_attach = sessions_mod.SANDBOX_ATTACH
        dummy = os.path.join(self.tmp, "attach.py")
        with open(dummy, "w") as f:
            f.write("import time\nprint('attached')\ntime.sleep(600)\n")
        sessions_mod.SANDBOX_ATTACH = dummy
        self.tmux = Tmux("agmgd-sbx", tmpdir=self.tmp)
        self.brain = FakeBrain()
        self.s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), self.tmux, self.tmp, self.brain)
        self.fly = FakeFly()
        self.s.sandboxes = Sandboxes(self.s.store.path, self.tmp, Keys(self.tmp), fly=self.fly)
        self.s.keys_store.set("fly", "FlyV1 fake-token")

    def tearDown(self):
        sessions_mod.SANDBOX_ATTACH = self.old_attach
        os.environ.pop("AGMGD_KEYS_PLAIN", None)
        self.tmux.kill_server()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_prepare_then_a_sandbox_session_with_its_own_key_and_brain(self):
        with self.assertRaises(ValueError):
            self.s.create("Cloud", "claude", "", host="sandbox")          # not prepared yet
        st = self.s.sandboxes.prepare()
        self.assertTrue(st["ready"])
        self.assertTrue(st["app"].startswith("agmgd-"))
        self.assertIn(("apps", "create", st["app"], "--org", "agent-manager"), self.fly.calls)
        d = self.s.create("Cloud work", "claude", "", host="sandbox")
        self.assertEqual(d["host"], "sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        self.assertTrue(os.path.exists(self.s.sandboxes.key_path(sb["id"])))
        run = next(c for c in self.fly.calls if c[:2] == ("machine", "run"))
        self.assertIn("--region", run)
        self.assertTrue(any(a.startswith("AGMGD_AUTHORIZED_KEY=ssh-ed25519") for a in run))   # a public key, not a secret
        self.assertFalse(any("fake-token" in a for c in self.fly.calls for a in c))            # the Fly token never in arguments
        self.assertEqual(sb["brain_client"], "cbrain1")

    def test_each_image_build_has_its_own_label_and_new_machines_run_the_latest(self):
        # owner, 2026-11-15: a machine made after the rebuild ran the image of Loop 12 (every build was pushed as v1)
        first = self.s.sandboxes.prepare()["image"]
        time.sleep(1.1)
        second = self.s.sandboxes.prepare()["image"]
        self.assertNotEqual(first, second)
        self.assertNotIn(":v1", second)
        labels = [c[c.index("--image-label") + 1] for c in self.fly.calls if c[:1] == ("deploy",)]
        self.assertEqual(len(set(labels)), 2)
        self.assertTrue(second.endswith(":" + labels[-1]))
        self.s.create("Web", "shell", "", host="sandbox")
        run = [c for c in self.fly.calls if c[:2] == ("machine", "run")][-1]
        self.assertEqual(run[2], second)                                            # the machine runs the latest build
        self.assertFalse(self.s.sandboxes.image_info()["outdated"])
        self.s.sandboxes.set_config("image", first.rsplit(":", 1)[0] + ":v1")      # an install built before this fix
        self.assertTrue(self.s.sandboxes.image_info()["outdated"])                   # offers Rebuild

    def test_a_new_machine_that_is_not_in_the_list_at_once_is_still_found(self):
        self.s.sandboxes.prepare()
        listed, real = [], self.fly.json

        def late(*args):  # Fly's list shows the new machine only the second time it is asked
            out = real(*args)
            if args[:2] == ("machine", "list"):
                listed.append(1)
                if len(listed) == 1:
                    return [m for m in out if not m["name"].startswith("sandbox-") or m["name"] == "sandbox-old"]
            return out
        self.fly.json = late
        d = self.s.create("Slow list", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        self.assertEqual(sb["machine"], "m-sandbox-" + sb["id"])  # before: recorded without its machine, never reachable

    def test_the_sandbox_terminal_says_what_it_does_reopens_its_tunnel_and_tries_again(self):
        from engine import sandbox_attach as sa

        class Tunnel:
            def __init__(self, fell):
                self.fell = fell

            def poll(self):
                return 1 if self.fell else None

        # the tunnel fell while the machine was starting: it is opened again, and the wait ends when the sandbox answers
        told, opened, answers = [], [], iter([False, False, True])
        ok, tunnel = sa.wait_until_reachable(lambda: next(answers), Tunnel(True), lambda: (opened.append(1), Tunnel(False))[1],
                                             pause=0, tell=told.append)
        self.assertEqual((ok, len(opened), tunnel.fell), (True, 1, False))
        # it never answers: a line every ten tries says so, then the wait gives up
        ok, _ = sa.wait_until_reachable(lambda: False, Tunnel(False), lambda: Tunnel(False), tries=20, pause=0, tell=told.append)
        self.assertFalse(ok)
        self.assertEqual(len([t for t in told if "still waiting" in t]), 2)

        def scripted(outcomes):
            calls, left = [], iter(outcomes)

            def connect(may_start):
                calls.append(may_start)
                o = next(left)
                if isinstance(o, Exception):
                    raise o
                return o
            return calls, connect

        # a failure, a lost connection, a failure: three tries, then it waits for Enter and tries again; never a traceback
        told, asked = [], []
        calls, connect = scripted([RuntimeError("it did not answer"), sa.SSH_LOST, RuntimeError("Traceback…\nno such tool"), 0])
        self.assertEqual(sa.keep_connected(connect, tell=told.append, ask=lambda: asked.append(1), pause=0), 0)
        self.assertEqual(calls, [True, False, False, True])  # only the first try and the one after Enter may start the machine
        self.assertEqual(len(asked), 1)
        self.assertIn("Press Enter to try again", told[2])
        self.assertIn("no such tool", told[2])
        self.assertNotIn("Traceback", "".join(told))
        # paused by a cap while connected: never started again by itself, it asks at once
        told, asked = [], []
        calls, connect = scripted([sa.SSH_LOST, sa.Paused(), 0])
        self.assertEqual(sa.keep_connected(connect, tell=told.append, ask=lambda: asked.append(1), pause=0), 0)
        self.assertEqual((calls, len(asked)), ([True, False, True], 1))
        self.assertIn("paused", told[-1])
        self.assertIn("Press Enter to start it", told[-1])

    def test_overview_costs_and_orphans_never_touched(self):
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud work", "shell", "", host="sandbox")
        ov = self.s.sandboxes.overview()
        row = ov["sandboxes"][0]
        self.assertGreaterEqual(row["running_seconds"], 3600)            # 1 h before the stop, then running again
        self.assertGreater(row["cost_usd"], 0)
        names = {(o["app"], o["name"]) for o in ov["orphans"]}
        self.assertIn(("agmgd-spike-96416e", "(another Agent Manager app)"), names)
        self.assertTrue(any(o["machine"] == "orphan-1" for o in ov["orphans"]))
        self.assertFalse(any(c[:2] == ("machine", "destroy") for c in self.fly.calls))   # nothing destroyed on its own

    def test_destroy_only_when_confirmed_and_the_session_cannot_be_removed_before(self):
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud work", "claude", "", host="sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        with self.assertRaises(ValueError):
            self.s.remove(d["id"])
        with self.assertRaises(ValueError):
            self.s.sandboxes.destroy(sb["id"], confirmed=False)
        self.s.sandboxes.destroy(sb["id"], confirmed=True, brain=self.brain)
        self.assertIn(("machine", "destroy", sb["machine"], "--app", sb["app"], "--force"), self.fly.calls)
        self.assertEqual(self.brain.revoked, ["cbrain1"])
        self.assertFalse(os.path.exists(self.s.sandboxes.key_path(sb["id"])))
        self.s.remove(d["id"])                                            # now it can go

    def test_budget_refuses_new_sandboxes_and_caps_only_pause(self):
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud work", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        # the fake machine ran 1 h (then runs again): with a tiny budget, it is reached
        self.s.sandboxes.set_budget(0.001, 0, False)
        ov = self.s.sandboxes.overview()
        self.assertGreaterEqual(ov["budget_percent"], 100)
        with self.assertRaises(ValueError):
            self.s.create("Another", "shell", "", host="sandbox")
        self.s.sandboxes.set_budget(0.001, 30, True)
        stopped = self.s.sandboxes.enforce({sb["id"]: 3600})
        self.assertEqual(stopped, [sb["machine"]])
        self.assertTrue(any(c[:3] == ("machine", "stop", sb["machine"]) for c in self.fly.calls))
        self.assertFalse(any(c[:2] == ("machine", "destroy") for c in self.fly.calls))      # caps never destroy
        self.s.sandboxes.set_budget(0, 10, False)
        self.assertEqual(self.s.sandboxes.enforce({sb["id"]: 60}), [])                          # not idle long enough

    def test_orphans_are_destroyed_only_on_request_and_never_a_known_sandbox(self):
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud work", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        app = self.s.sandboxes.config("app")
        self.fly.apps_extra = [{"Name": app}]
        with self.assertRaises(ValueError):
            self.s.sandboxes.destroy_orphan(app, "orphan-1", False)                  # needs the confirmation
        with self.assertRaises(ValueError):
            self.s.sandboxes.destroy_orphan(app, sb["machine"], True)               # a known sandbox: from its card
        with self.assertRaises(ValueError):
            self.s.sandboxes.destroy_orphan(app, "", True)                          # the app in use
        with self.assertRaises(ValueError):
            self.s.sandboxes.destroy_orphan("someone-else", "", True)               # not an Agent Manager app
        self.assertEqual(self.s.sandboxes.destroy_orphan(app, "orphan-1", True), {"destroyed": "orphan-1"})
        self.assertEqual([m["id"] for m in self.s.sandboxes.orphan_contents("agmgd-spike-96416e")], [m["id"] for m in self.fly.machines])
        self.assertEqual(self.s.sandboxes.destroy_orphan("agmgd-spike-96416e", "", True), {"destroyed": "agmgd-spike-96416e"})
        self.assertIn(("apps", "destroy", "agmgd-spike-96416e", "--yes"), self.fly.calls)

    def test_only_unused_brain_keys_are_revoked(self):
        self.s.sandboxes.prepare()
        self.s.create("Cloud agent", "claude", "", host="sandbox")    # takes cbrain1
        keys = {k["id"]: k["used_by"] for k in self.s.brain_keys()}
        self.assertTrue(keys["cbrain1"])
        self.assertEqual(keys["cold-test"], "")
        with self.assertRaises(ValueError):
            self.s.revoke_brain_key("cbrain1", True)
        with self.assertRaises(ValueError):
            self.s.revoke_brain_key("cold-test", False)
        self.assertEqual(self.s.revoke_brain_key("cold-test", True), {"revoked": "cold-test"})
        self.assertEqual(self.brain.revoked, ["cold-test"])

    def test_a_sandbox_never_hides_behind_an_archived_session(self):
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud agent", "claude", "", host="sandbox")
        with self.assertRaises(ValueError):
            self.s.archive(d["id"])
        with self.assertRaises(ValueError):
            self.s.wrap_up(d["id"])
        sb = self.s.sandboxes.by_session(d["id"])
        port_file = os.path.join(self.tmp, "runtime", f"sandbox-{sb['id']}.port")
        os.makedirs(os.path.dirname(port_file), exist_ok=True)
        open(port_file, "w").write("12345")
        self.s.sandboxes.destroy(sb["id"], True)
        self.assertFalse(os.path.exists(port_file))                          # nothing left behind
        self.assertEqual(self.s.archive(d["id"])["state"], "archived")

    def test_measured_costs_survive_the_machine_and_estimates_come_first(self):
        est = self.s.sandboxes.estimate()
        self.assertAlmostEqual(est["per_hour"], round(6.70 / 730, 4))
        self.assertGreater(est["paused_per_month"], 0)
        self.assertTrue(self.s.sandboxes.image_info()["contents"])
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud work", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        now = 1_000_000 + 7_200 + 1_800                         # the fake machine: ran 1 h, stopped 1 h, running again 30 min
        m = next(m for m in self.fly.machines if m["id"] == sb["machine"])
        self.assertEqual(self.s.sandboxes.intervals(m), [(1000.0, 4600.0), (8200.0, None)])
        self.s.sandboxes.sync_runs({sb["machine"]: m})
        self.s.sandboxes.destroy(sb["id"], True)                  # the history stays
        runs = self.s.sandboxes.runs()
        self.assertEqual(len(runs), 2)
        series = self.s.sandboxes.cost_series(days=3, now=now)
        self.assertEqual(len(series["day_cost"]), 3)
        self.assertGreater(series["per_sandbox"][sb["id"]]["total"], 0)
        self.assertIsNotNone(series["per_sandbox"][sb["id"]]["running_since"])

    def test_the_inventory_keeps_a_destroyed_sandbox_with_its_runs_and_its_cost(self):
        self.s.sandboxes.prepare()
        kept = self.s.create("Still there", "shell", "", host="sandbox")
        gone = self.s.create("Cloud work", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(gone["id"])
        m = next(m for m in self.fly.machines if m["id"] == sb["machine"])
        self.s.sandboxes.sync_runs({sb["machine"]: m})                  # ran 1 h, stopped 1 h, running again
        self.s.sandboxes.destroy(sb["id"], True)
        inv = self.s.sandboxes.overview()["inventory"]
        by = {r["id"]: r for r in inv["sandboxes"]}
        self.assertEqual(len(by), 2)                                     # the destroyed one is still listed
        dead = by[sb["id"]]
        self.assertEqual((dead["state"], dead["destroyed"], dead["running_now"]), ("destroyed", True, False))
        self.assertEqual(dead["runs"][0], [1000.0, 4600.0])              # each period its machine ran, as Fly.io told it
        self.assertEqual(dead["first_start"], 1000.0)
        self.assertGreaterEqual(dead["run_seconds"], 3600)
        self.assertGreater(dead["cost_usd"], 0)
        self.assertNotIn("secret", dead)                                 # nothing of its secret in what the page gets
        alive = by[self.s.sandboxes.by_session(kept["id"])["id"]]
        self.assertEqual((alive["state"], alive["destroyed"]), ("started", False))
        # what Fly.io holds now: asked and answered, a machine of ours, and one Agent Manager does not know
        self.assertEqual((inv["at_fly"]["reachable"], inv["at_fly"]["unknown_here"] >= 1), (True, True))
        self.assertGreaterEqual(inv["at_fly"]["machines"], 2)
        def no_network(*args):
            raise RuntimeError("no network")
        self.fly.json = no_network
        self.s.sandboxes.forget_machines()                               # nothing kept from before: Fly.io must be asked
        offline = self.s.sandboxes.overview()["inventory"]               # Fly.io not reached: the inventory is still there
        self.assertEqual((offline["at_fly"]["reachable"], len(offline["sandboxes"])), (False, 2))
        self.assertEqual({r["id"]: r["state"] for r in offline["sandboxes"]}[sb["id"]], "destroyed")

    def test_the_size_is_chosen_priced_and_given_to_fly(self):
        sz = self.s.sandboxes.sizes()
        self.assertEqual([x["id"] for x in sz["sizes"]][:3], ["shared-cpu-1x-256", "shared-cpu-1x-512", "shared-cpu-1x-1024"])
        self.assertEqual((sz["chosen"], sz["source"]), ("shared-cpu-1x-1024", "docs.fly.io/about/pricing, read 2026-11-12"))
        self.assertEqual((sz["region"], sz["region_note"]), ("iad", ""))   # the default region is one the page prices
        with self.assertRaises(ValueError):
            self.s.sandboxes.choose_size("huge-cpu-64x")
        self.assertEqual(self.s.sandboxes.choose_size("performance-cpu-2x-4096")["chosen"], "performance-cpu-2x-4096")
        self.assertAlmostEqual(self.s.sandboxes.estimate()["per_month_on"], 66.00)
        self.s.sandboxes.prepare()
        d = self.s.create("Big work", "shell", "", host="sandbox")
        run = next(c for c in self.fly.calls if c[:2] == ("machine", "run"))
        self.assertEqual(run[run.index("--vm-cpu-kind") + 1:run.index("--vm-cpu-kind") + 6], ("performance", "--vm-cpus", "2", "--vm-memory", "4096"))
        self.assertEqual(self.s.sandboxes.by_session(d["id"])["size"], "performance-cpu-2x-4096")
        self.s.sandboxes.set_config("region", "lhr")
        self.assertIn("floors", self.s.sandboxes.sizes()["region_note"])   # lhr is not one of the regions the page prices
        self.s.sandboxes.set_config("region", "iad")
        self.assertEqual(self.s.sandboxes.sizes()["region_note"], "")

    def test_a_region_fly_is_closing_sends_new_machines_where_fly_moves_it(self):
        """Owner, 2026-12-22: « on s'en va à Ashburn ». Fly.io closes Toronto (changelog of 2026-12-10): a volume asked
        there is refused (« region yyz not found »). What « prepare » kept stays; new machines go to the destination."""
        from engine import sandboxes as sbx
        self.assertEqual(self.s.sandboxes.status()["region"], "iad")                  # nothing kept yet: the default
        self.assertEqual(self.s.sandboxes.status()["region_closing"], "")
        self.s.sandboxes.prepare()
        self.s.sandboxes.set_config("region", "yyz")                                   # what a cloud prepared before kept
        st = self.s.sandboxes.status()
        self.assertEqual((st["region"], st["region_closing"]), ("iad", "yyz"))
        sz = self.s.sandboxes.sizes()
        self.assertEqual((sz["region"], sz["region_closing"]), ("iad", "yyz"))
        self.assertIn("closing yyz", sz["region_note"])
        self.assertIn("new machines go to iad", sz["region_note"])
        self.assertNotIn("floors", sz["region_note"])                                  # iad is priced by the page
        d = self.s.create_online_session("lab", "shell", "", 8080, volume_gb=3)
        vol = next(c for c in self.fly.calls if c[:2] == ("volumes", "create"))
        run = next(c for c in self.fly.calls if c[:2] == ("machine", "run"))
        self.assertEqual(vol[vol.index("--region") + 1], "iad")
        self.assertEqual(run[run.index("--region") + 1], "iad")
        self.assertEqual(self.s.sandboxes.by_session(d["id"])["region"], "iad")        # its record says where it really is
        self.assertFalse(any("yyz" in a for c in self.fly.calls for a in c if isinstance(a, str)))
        self.assertEqual(self.s.sandboxes.config("region"), "yyz")                     # creating a machine rewrites nothing
        self.assertEqual({sbx.open_region(r) for r in sbx.CLOSING_REGIONS}, {"iad", "sjc", "sin", "fra"})
        self.assertEqual((sbx.open_region("lhr"), sbx.open_region(" YYZ "), sbx.open_region("")), ("lhr", "iad", ""))

    def test_prepare_keeps_the_region_in_use_unless_one_is_given(self):
        """« Rebuild » sends no region: it used to put Toronto back every time."""
        self.s.sandboxes.prepare()
        self.assertEqual(self.s.sandboxes.config("region"), "iad")                     # the default is kept, written down
        self.s.sandboxes.prepare(region="lhr")
        self.assertEqual(self.s.sandboxes.config("region"), "lhr")
        self.s.sandboxes.prepare()                                                     # no region: the one in use stays
        self.assertEqual(self.s.sandboxes.config("region"), "lhr")
        self.s.sandboxes.prepare(region="yyz")                                         # a closing one: its destination
        self.assertEqual(self.s.sandboxes.config("region"), "iad")
        self.assertEqual(self.s.sandboxes.status()["region_closing"], "")
        self.s.sandboxes.set_config("region", "yyz")
        self.s.sandboxes.prepare()                                                     # a rebuild moves what was kept
        self.assertEqual(self.s.sandboxes.config("region"), "iad")
        for bad in ("Toronto", "ia", "iad; rm", "../x"):
            with self.assertRaises(ValueError):
                self.s.sandboxes.prepare(region=bad)
        self.assertEqual(self.s.sandboxes.config("region"), "iad")

    def test_a_region_fly_refuses_says_what_to_do(self):
        from engine import sandboxes as sbx
        self.assertIn("takes no new machine in xyz", sbx.region_hint("Error: region xyz not found", "xyz"))
        self.assertEqual(sbx.region_hint("no capacity", "iad"), "")
        self.s.sandboxes.prepare()
        self.fly.fail_volume = "Error: region iad not found"
        with self.assertRaises(ValueError) as e:
            self.s.create_online_session("blog", "shell", "", 3000)
        self.assertIn("region iad not found", str(e.exception))
        self.assertIn("Choose another region", str(e.exception))

    def test_fly_is_not_asked_at_every_look(self):
        self.s.sandboxes.prepare()
        asked = lambda: len([c for c in self.fly.calls if c[:2] == ("machine", "list")])   # noqa: E731
        self.s.sandboxes.overview()
        first = asked()
        self.s.sandboxes.overview()
        self.s.sandboxes.overview()
        self.assertEqual(asked(), first)                                  # kept: the page did not wait on Fly.io again
        self.s.create("Work", "shell", "", host="sandbox")                # a change made from here: asked again
        self.assertGreater(asked(), first)
        self.s.sandboxes.overview()
        self.s.sandboxes._machines = (self.s.sandboxes.config("app"), 0.0, self.s.sandboxes._machines[2])   # older than ten seconds
        n = asked()
        self.s.sandboxes.overview()                                       # given at once, asked aside
        import time
        end = time.monotonic() + 5
        while time.monotonic() < end and asked() == n:
            time.sleep(0.02)
        self.assertEqual(asked(), n + 1)

    def test_a_sandbox_session_started_again_reaches_its_sandbox_not_a_shell_here(self):
        self.s.sandboxes.prepare()
        for tool in ("shell", "claude"):
            d = self.s.create("Cloud " + tool, tool, "", host="sandbox")
            sb = self.s.sandboxes.by_session(d["id"])
            self.tmux.kill(d["tmux"])                                       # as after WSL was restarted
            self.assertEqual(self.s.get(d["id"])["state"], "missing")
            started = []
            real = self.tmux.new_session
            self.tmux.new_session = lambda name, cwd, cmd, env=None: (started.append((cwd, cmd)), real(name, cwd, cmd, env=env))[1]
            try:
                (self.s.restart if tool == "shell" else self.s.resume)(d["id"])
            finally:
                self.tmux.new_session = real
            cwd, cmd = started[-1]
            self.assertEqual(cmd[1:], [sessions_mod.SANDBOX_ATTACH, sb["id"]], tool)   # the terminal of the sandbox
            self.assertNotEqual(cwd, "/work")

    def test_several_sessions_on_one_sandbox_each_its_own_tmux_and_no_new_machine(self):
        """Loop 40 (owner, 2026-11-14: « ouvrir plusieurs sessions SSH sur la même VM Fly »)."""
        self.s.sandboxes.prepare()
        first = self.s.create("Backend", "claude", "", host="sandbox")
        sb = self.s.sandboxes.by_session(first["id"])
        self.assertTrue(sb["first"])
        runs = len([c for c in self.fly.calls if c[:2] == ("machine", "run")])
        started = []
        real = self.tmux.new_session
        self.tmux.new_session = lambda name, cwd, cmd, env=None: (started.append(cmd), real(name, cwd, cmd, env=env))[1]
        try:
            second = self.s.create("Frontend", "codex", "", host="sandbox", sandbox=sb["id"])
            third = self.s.create("Logs", "shell", "", host="sandbox", sandbox=sb["id"])
        finally:
            self.tmux.new_session = real
        self.assertEqual(len([c for c in self.fly.calls if c[:2] == ("machine", "run")]), runs)   # no new machine
        self.assertEqual(started[0][1:], [sessions_mod.SANDBOX_ATTACH, sb["id"], second["id"]])     # its own terminal
        self.assertEqual(self.s.sandboxes.sessions_on(sb["id"]), [first["id"], second["id"], third["id"]])
        self.assertEqual(second["host"], "sandbox")
        self.assertFalse(second["sandbox"]["first"])
        self.assertEqual(self.s.sandboxes.seat(sb["id"], first["id"])["tmux"], "am")             # existing sandboxes unchanged
        self.assertEqual(self.s.sandboxes.seat(sb["id"], second["id"]), {"tmux": "am-" + second["id"], "first": False, "worktree": False})
        over = {r["id"]: r for r in self.s.sandboxes.overview()["sandboxes"]}
        self.assertEqual(over[sb["id"]]["sessions"], [first["id"], second["id"], third["id"]])
        # started again (after WSL restarted): an added session reaches its own seat, not the first one's
        self.tmux.kill(second["tmux"])
        cmd, _ = self.s._in_sandbox(self.s.get(second["id"]))
        self.assertEqual(cmd[-2:], [sb["id"], second["id"]])
        # an added session may go; the first one keeps the sandbox in the list
        self.assertEqual(self.s.archive(third["id"])["state"], "archived")
        self.s.remove(second["id"])
        self.assertEqual(self.s.sandboxes.sessions_on(sb["id"]), [first["id"]])
        with self.assertRaises(ValueError):
            self.s.archive(first["id"])
        with self.assertRaises(ValueError):
            self.s.remove(first["id"])

    def test_an_added_session_gets_a_worktree_only_with_a_repository_and_a_cap_holds(self):
        from engine import sandboxes as sbmod
        self.s.sandboxes.prepare()
        first = self.s.create("Main", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(first["id"])
        self.s.sandboxes._set(sb["id"], repo_id="r1")
        a = self.s.create("Agent", "claude", "", host="sandbox", sandbox=sb["id"])
        b = self.s.create("Shell", "shell", "", host="sandbox", sandbox=sb["id"])
        self.assertTrue(self.s.sandboxes.seat(sb["id"], a["id"])["worktree"])     # an agent: its own worktree
        self.assertFalse(self.s.sandboxes.seat(sb["id"], b["id"])["worktree"])    # a shell: the sandbox's folder
        self.assertEqual(self.s.get(a["id"])["repo_id"], "r1")
        while len(self.s.sandboxes.sessions_on(sb["id"])) < sbmod.MAX_SESSIONS_PER_SANDBOX:
            self.s.create("More", "shell", "", host="sandbox", sandbox=sb["id"])
        before = len(self.s.store.all())
        with self.assertRaises(ValueError):
            self.s.create("One too many", "shell", "", host="sandbox", sandbox=sb["id"])
        self.assertEqual(len(self.s.store.all()), before)                           # nothing half made
        # an agent (a parent) may add a session to a sandbox, never make a machine
        with self.assertRaises(ValueError):
            self.s.create("Machine", "shell", "", host="sandbox", parent=first["id"])
        # destroyed: nobody can be added, and every session is free to go
        self.s.sandboxes.destroy(sb["id"], True)
        with self.assertRaises(ValueError):
            self.s.create("Late", "shell", "", host="sandbox", sandbox=sb["id"])
        self.assertIsNone(self.s.sandboxes.by_session(a["id"]))
        self.s.remove(a["id"])

    def test_the_idle_cap_looks_at_every_session_of_a_sandbox(self):
        self.s.sandboxes.prepare()
        first = self.s.create("Quiet", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(first["id"])
        busy = self.s.create("Busy", "shell", "", host="sandbox", sandbox=sb["id"])
        self.s.sandboxes.set_budget(0, 1, False)
        seen = {}
        self.s.sandboxes.enforce = lambda idle: seen.update(idle) or []

        class T:
            def __init__(self, activity):
                self.activity = activity
        import time as _t
        self.tmux.sessions = lambda: {self.s.tmux_name(first["id"]): T(_t.time() - 3600), self.s.tmux_name(busy["id"]): T(_t.time() - 5)}
        self.s._last_enforce = 0
        self.s.enforce_caps()
        self.assertLess(seen[sb["id"]], 60)        # before: only the first session's terminal counted (an hour idle)

    def test_an_added_sessions_terminal_starts_its_own_tool_and_is_found_again(self):
        """The command run in the machine, against a real tmux on this computer (no SSH, no Fly)."""
        from engine.sandbox_attach import seat_command, worktree_command
        import subprocess
        # Never the owner's tmux: inside a session of Agent Manager $TMUX names its server and wins over TMUX_TMPDIR
        # (a « kill-server » here once ended every session of the owner, 2026-11-14). A socket of this test only.
        env = {k: v for k, v in os.environ.items() if not k.startswith("TMUX")}
        env["TMUX_TMPDIR"] = self.tmp
        sock = os.path.join(self.tmp, f"tmux-{os.getuid()}", "default")
        work = os.path.join(self.tmp, "it's here")
        os.makedirs(work)
        cmd = seat_command("am-x1", work, "sleep 60").replace("exec tmux attach -t am-x1", "true")
        for _ in range(2):                                                  # the second time finds it, starts nothing more
            subprocess.run(["bash", "-c", cmd], env=env, check=True, timeout=20)
        out = subprocess.run(["tmux", "-S", sock, "list-panes", "-a", "-F", "#{session_name} #{pane_current_path}"], env=env,
                             capture_output=True, text=True, timeout=20).stdout.splitlines()
        subprocess.run(["tmux", "-S", sock, "kill-server"], env=env, capture_output=True, timeout=20)
        self.assertEqual(out, ["am-x1 " + work])
        # its worktree: made once beside the clone, on its own branch; asked again, it is there
        repo = os.path.join(self.tmp, "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        for _ in range(2):
            self.assertEqual(subprocess.run(["bash", "-c", worktree_command(repo, repo + "-x1", "am/s1-x1")]).returncode, 0)
        self.assertEqual(subprocess.run(["git", "-C", repo + "-x1", "branch", "--show-current"], capture_output=True, text=True).stdout.strip(), "am/s1-x1")

    def test_an_online_machine_has_its_own_app_a_volume_and_is_private_until_exposed(self):
        """Loop 41 (owner, 2026-11-14: « un service sur le port 443. Le reste ce serait en backend »; named « Online »)."""
        self.s.sandboxes.prepare()
        with self.assertRaises(ValueError):
            self.s.create_online_session("Bad Name!", "claude", "", 8080)
        with self.assertRaises(ValueError):
            self.s.create_online_session("shop", "claude", "", 2222)                  # SSH's port is never the service's
        d = self.s.create_online_session("shop", "claude", "", 8080, volume_gb=3)
        sb = self.s.sandboxes.by_session(d["id"])
        self.assertEqual(sb["kind"], "online")
        self.assertTrue(sb["app"].startswith("agmgd-on-shop-"))
        self.assertEqual(sb["workdir"], "/data/work")                                  # its work lives on the volume
        self.assertIn(("apps", "create", sb["app"], "--org", "agent-manager"), self.fly.calls)
        vol = next(c for c in self.fly.calls if c[:2] == ("volumes", "create"))
        self.assertEqual(vol[vol.index("--size") + 1], "3")
        run = next(c for c in self.fly.calls if c[:2] == ("machine", "run") and sb["app"] in c)
        ports = [run[i + 1] for i, a in enumerate(run) if a == "--port"]
        self.assertEqual(ports, ["443:8443/tcp:tls:http"])                               # one door (Loop 48: ours, 8443); no plain HTTP
        self.assertIn("data:/data", run)
        self.assertFalse(any(c[:2] == ("ips", "allocate-v4") or c[:2] == ("ips", "allocate-v6") for c in self.fly.calls))  # private
        self.assertEqual(d["sandbox"]["kind"], "online")
        info = self.s.sandboxes.online_info(sb["id"])
        self.assertEqual((info["exposed"], info["url"]), (False, ""))
        # exposed only when confirmed; a sandbox is never exposed
        with self.assertRaises(ValueError):
            self.s.sandboxes.expose(sb["id"], confirmed=False)
        plain = self.s.create("Private", "shell", "", host="sandbox")
        with self.assertRaises(ValueError):
            self.s.sandboxes.expose(self.s.sandboxes.by_session(plain["id"])["id"], confirmed=True)
        with self.assertRaises(ValueError):                                              # Loop 48: its door first, by bind
            self.s.sandboxes.expose(sb["id"], confirmed=True)
        info = self.s.sandboxes.bind(sb["id"], 8080, True, lambda i, c: (0, "DOOR-RUNS"))
        self.assertEqual(info["url"], f"https://{sb['app']}.fly.dev")
        self.assertIn(("ips", "allocate-v4", "--shared", "--app", sb["app"]), self.fly.calls)   # shared: free
        self.s.sandboxes.bind(sb["id"], 8080, True, lambda i, c: (0, "DOOR-RUNS"))      # again: no second address
        self.assertEqual(len([c for c in self.fly.calls if c[:2] == ("ips", "allocate-v6")]), 1)
        info = self.s.sandboxes.unexpose(sb["id"])
        self.assertEqual((info["exposed"], self.fly.ips), (False, []))
        # its app is not an orphan; pauses of the owner's caps never touch it
        over = self.s.sandboxes.overview()
        self.assertFalse(any(o["app"] == sb["app"] for o in over["orphans"]))
        self.assertEqual(next(r for r in over["sandboxes"] if r["id"] == sb["id"])["online"]["name"], "shop")
        self.s.sandboxes.set_budget(0, 1, False)
        self.assertEqual(self.s.sandboxes.enforce({sb["id"]: 99999}), [])
        self.assertNotIn(sb["machine"], self.s.sandboxes.stop_all())
        # destroyed: its whole app goes (volume and addresses with it)
        self.s.sandboxes.destroy(sb["id"], True)
        self.assertIn(("apps", "destroy", sb["app"], "--yes"), self.fly.calls)

    # ------------------------------------------------------------ Loop 48: one Cloud page, a public URL per machine
    def test_every_new_machine_has_its_own_app_and_a_door_but_no_address(self):
        """Owner, 2026-11-14: « Bind to a public URL » beside « Bring to my localhost »; model A chosen (« t'es reco sont
        bonne »): each machine in its own Fly app, 443 → our door 8443 declared at its making, no address."""
        from engine.sandboxes import DOOR_PORT
        self.s.sandboxes.prepare()
        d = self.s.create("Plain", "shell", "", host="sandbox")
        sb = self.s.sandboxes.by_session(d["id"])
        self.assertTrue(sb["app"].startswith("agmgd-sb-"))
        self.assertNotEqual(sb["app"], self.s.sandboxes.config("app"))
        self.assertEqual((sb["door"], sb["own_app"], sb["kind"], sb["workdir"]), (DOOR_PORT, 1, "sandbox", "/work"))
        self.assertIn(("apps", "create", sb["app"], "--org", "agent-manager"), self.fly.calls)
        run = next(c for c in self.fly.calls if c[:2] == ("machine", "run") and sb["app"] in c)
        self.assertEqual([run[i + 1] for i, a in enumerate(run) if a == "--port"], ["443:8443/tcp:tls:http"])
        self.assertNotIn("--volume", run)
        self.assertNotIn("--restart", run)                       # a sandbox is not started again by Fly on its own
        self.assertFalse(any(c[:2] in (("ips", "allocate-v4"), ("ips", "allocate-v6")) for c in self.fly.calls))
        self.assertEqual(self.s.sandboxes.door_kind(sb), "relay")
        over = self.s.sandboxes.overview()
        row = next(r for r in over["sandboxes"] if r["id"] == sb["id"])
        self.assertEqual((row["door"]["door"], row["door"]["exposed"], row["door"]["url"]), ("relay", False, ""))
        self.assertIsNone(row["online"])
        self.assertFalse(any(o["app"] == sb["app"] for o in over["orphans"]))
        # a named one with a volume: a machine for a service; a name is optional, twice the same is refused
        d2 = self.s.create_online_session("", "shell", "", 0, volume_gb=2)
        sb2 = self.s.sandboxes.by_session(d2["id"])
        self.assertEqual((sb2["kind"], sb2["workdir"], sb2["volume_gb"], sb2["door"]), ("online", "/data/work", 2, DOOR_PORT))
        d3 = self.s.create_online_session("api", "shell", "", 0, volume_gb=0)     # a name without a volume: a sandbox
        sb3 = self.s.sandboxes.by_session(d3["id"])
        self.assertTrue(sb3["app"].startswith("agmgd-sb-api-"))
        self.assertEqual(sb3["kind"], "sandbox")
        with self.assertRaises(ValueError):
            self.s.create_online_session("api", "shell", "", 0, volume_gb=1)
        # stop_all and the idle cap reach a sandbox in its own app (they asked only the shared app before)
        self.assertIn(sb["machine"], self.s.sandboxes.stop_all())
        self.assertNotIn(sb2["machine"], self.s.sandboxes.stop_all())                   # a service is never paused by them
        # destroyed: its own app goes with it
        self.s.sandboxes.destroy(sb["id"], True)
        self.assertIn(("apps", "destroy", sb["app"], "--yes"), self.fly.calls)

    def test_persistent_or_sandbox_is_chosen_at_the_making(self):
        """Owner, 2026-11-14: « Est-ce que c'est persistant ou c'est sandbox? C'est ça la différence. »"""
        self.s.sandboxes.prepare()
        plain = self.s.sandboxes.by_session(self.s.create_online_session("", "shell", "", 0, volume_gb=0)["id"])
        kept = self.s.sandboxes.by_session(self.s.create_online_session("keep", "shell", "", 0, volume_gb=0, persist=True)["id"])
        served = self.s.sandboxes.by_session(self.s.create_online_session("svc", "shell", "", 0, volume_gb=1, persist=True)["id"])

        def run_of(sb):
            return next(c for c in self.fly.calls if c[:2] == ("machine", "run") and sb["app"] in c)
        self.assertNotIn("--rootfs-persist", run_of(plain))                       # a sandbox: the image's disk again
        for sb in (kept, served):
            r = run_of(sb)
            self.assertEqual(r[r.index("--rootfs-persist") + 1], "always")
        self.assertEqual((plain["persist"], kept["persist"], served["persist"]), (0, 1, 1))
        self.assertTrue(self.s.sandboxes.online_info(kept["id"])["persist"])
        lead = self._lead()                                                       # an agent asks for one, the owner sees it
        req = self.s.machine_request(lead, "create", {"kind": "sandbox", "persistent": True})
        self.assertIn("persistent", req["what"])
        self.assertTrue(self.s.machine_requests.get(req["id"])["params"]["persist"])

    def test_binding_a_port_sets_the_door_then_gives_addresses_live(self):
        from engine.sandboxes import door_command
        self.s.sandboxes.prepare()
        sb = self.s.sandboxes.by_session(self.s.create("Web", "shell", "", host="sandbox")["id"])
        sent = []

        def ssh(i, c, answer="DOOR-RUNS"):
            sent.append(c)
            return 0, answer
        with self.assertRaises(ValueError):
            self.s.sandboxes.bind(sb["id"], 3000, False, ssh)                      # the owner's confirmation first
        for bad in (22, 2222, 8443, 8765, 0, 70000):
            with self.assertRaises(ValueError):
                self.s.sandboxes.bind(sb["id"], bad, True, ssh)
        self.assertEqual(sent, [])
        with self.assertRaises(ValueError):                                        # an image without the door
            self.s.sandboxes.bind(sb["id"], 3000, True, lambda i, c: (0, "NO-DOOR"))
        self.assertEqual(self.fly.ips, [])                                         # and then no address is given
        before = len(self.fly.calls)
        info = self.s.sandboxes.bind(sb["id"], 3000, True, ssh)
        self.assertEqual(sent, [door_command(3000)])
        self.assertEqual((info["exposed"], info["port"], info["url"]), (True, 3000, f"https://{sb['app']}.fly.dev"))
        self.assertEqual(len(self.fly.ips), 2)
        live = [c for c in self.fly.calls[before:] if c[:1] == ("machine",)]
        self.assertFalse(any(c[1] in ("update", "restart", "stop") for c in live))     # live: the machine is not restarted
        info = self.s.sandboxes.bind(sb["id"], 5173, True, ssh)                     # another port: the door moves
        self.assertEqual((sent[-1], info["port"], len(self.fly.ips)), (door_command(5173), 5173, 2))
        info = self.s.sandboxes.unbind(sb["id"], ssh)
        self.assertEqual((info["exposed"], self.fly.ips, sent[-1]), (False, [], door_command(0)))
        self.assertIn("rm -f", door_command(0))
        self.assertNotIn("nohup", door_command(0))                         # closing never starts it
        self.assertIn("echo 3000 > /var/lib/agmgd/door", door_command(3000))
        self.assertIn("[a]gmgd-door", door_command(3000))                 # never matches the shell that asks

    def test_a_door_that_stopped_is_started_again_and_one_that_dies_says_why(self):
        # owner, 2026-11-15: a machine made after the rebuild said « no door »: the door was not running there
        from engine.sandboxes import door_start
        tmp = tempfile.mkdtemp(prefix="agmgd-door-")
        try:
            name = "agmgdtest-" + os.urandom(4).hex()                                       # nothing else on this computer has it
            door, log = os.path.join(tmp, name), os.path.join(tmp, "door.log")
            run = lambda: subprocess.run(["sh", "-c", door_start(door, log)], capture_output=True, text=True, timeout=20).stdout  # noqa: E731
            self.assertEqual(run().split()[0], "NO-DOOR")                                  # an image without it
            with open(door, "w") as f:
                f.write("import sys\nprint('OSError: [Errno 98] address already in use', file=sys.stderr)\nsys.exit(1)\n")
            out = run()
            self.assertEqual(out.split()[0], "DOOR-DIED")                                 # it is there, it does not stay up
            self.assertIn("address already in use", out)                                  # and its log says why
            with open(door, "w") as f:
                f.write("import time\ntime.sleep(30)\n")
            self.assertEqual(run().split()[0], "DOOR-RUNS")                               # started again
            self.assertEqual(run().split()[0], "DOOR-RUNS")                               # running: not a second one
            self.assertEqual(len(subprocess.run(["pgrep", "-f", door], capture_output=True, text=True).stdout.split()), 1)
        finally:
            subprocess.run(["pkill", "-f", tmp + "/agmgdtest-"])
            shutil.rmtree(tmp, ignore_errors=True)

    def test_machines_made_before_keep_their_ways(self):
        """A sandbox of the shared app stays private; an Online machine made before binds its own port only."""
        import sqlite3, time as _t
        self.s.sandboxes.prepare()
        with sqlite3.connect(self.s.store.path) as db:
            db.execute("INSERT INTO sandboxes (id, session_id, app, machine, region, size, secret, created) VALUES "
                       "('old1', '', ?, 'm-old1', 'yyz', 'shared-cpu-1x-256', 's1', ?)", (self.s.sandboxes.config("app"), _t.time()))
            db.execute("INSERT INTO sandboxes (id, session_id, app, machine, region, size, secret, created, kind, name, port, volume_gb) "
                       "VALUES ('old2', '', 'agmgd-on-shop-old2', 'm-old2', 'yyz', 'shared-cpu-1x-256', 's2', ?, 'online', 'shop', 8080, 1)", (_t.time(),))
        sbx = self.s.sandboxes
        self.assertEqual((sbx.door_kind(sbx.get("old1")), sbx.door_kind(sbx.get("old2"))), ("none", "fixed"))
        with self.assertRaises(ValueError):
            sbx.bind("old1", 3000, True, lambda i, c: (0, "DOOR-RUNS"))
        with self.assertRaises(ValueError):
            sbx.bind("old2", 3000, True, None)                                     # its door goes to 8080 only
        self.assertTrue(sbx.bind("old2", 8080, True, None)["exposed"])            # no SSH needed: Fly's door is its port
        self.assertTrue(sbx.expose("old2", True)["exposed"])                      # as before Loop 48
        self.assertFalse(sbx.own_app(sbx.get("old1")))
        self.assertTrue(sbx.own_app(sbx.get("old2")))

    def test_the_door_passes_on_to_the_bound_port_read_at_each_connection(self):
        """sandbox/door.py itself, on this computer: nothing passes without a door file; binding another port needs
        no restart."""
        import socket, subprocess, sys, threading, time as _t
        from engine.sandbox_attach import free_port

        def serve(word):
            srv = socket.socket()
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", 0))
            srv.listen(5)

            def loop():
                while True:
                    try:
                        c, _ = srv.accept()
                    except OSError:
                        return
                    c.recv(100)
                    c.sendall(word)
                    c.close()
            threading.Thread(target=loop, daemon=True).start()
            return srv
        a, b = serve(b"from A"), serve(b"from B")
        door_file = os.path.join(self.tmp, "door")
        listen = free_port()
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        proc = subprocess.Popen([sys.executable, os.path.join(here, "sandbox", "door.py")],
                                env={**os.environ, "AGMGD_DOOR_LISTEN": str(listen), "AGMGD_DOOR_FILES": door_file,
                                     "AGMGD_DOOR_HOST": "127.0.0.1"})

        def ask():
            for _ in range(50):
                try:
                    c = socket.create_connection(("127.0.0.1", listen), timeout=3)
                    break
                except OSError:
                    _t.sleep(0.1)
            c.sendall(b"GET /")
            got = b""
            while True:
                try:
                    part = c.recv(100)
                except ConnectionResetError:   # closed at once by the door: nothing passed
                    break
                if not part:
                    break
                got += part
            c.close()
            return got
        try:
            self.assertEqual(ask(), b"")                                            # no door file: nothing passes
            with open(door_file, "w") as f:
                f.write(f"{a.getsockname()[1]}\n")
            self.assertEqual(ask(), b"from A")
            with open(door_file, "w") as f:
                f.write(str(b.getsockname()[1]))
            self.assertEqual(ask(), b"from B")                                      # moved, the door not restarted
        finally:
            proc.kill()
            proc.wait()
            a.close()
            b.close()

    def test_the_image_holds_the_door(self):
        from engine.sandboxes import IMAGE_DIR, IMAGE_VERSION
        with open(os.path.join(IMAGE_DIR, "Dockerfile")) as f:
            docker = f.read()
        with open(os.path.join(IMAGE_DIR, "start.sh")) as f:
            start = f.read()
        self.assertIn("COPY door.py /usr/local/bin/agmgd-door", docker)
        self.assertIn("python3 /usr/local/bin/agmgd-door", start)
        self.assertGreaterEqual(IMAGE_VERSION, 3)

    def test_an_online_machine_half_made_leaves_nothing_billed(self):
        self.s.sandboxes.prepare()
        self.fly.fail_volume = True
        before = len(self.s.store.all())
        with self.assertRaises(ValueError):
            self.s.create_online_session("blog", "shell", "", 3000)
        app = next(c[2] for c in self.fly.calls if c[:2] == ("apps", "create") and c[2].startswith("agmgd-on-"))
        self.assertIn(("apps", "destroy", app, "--yes"), self.fly.calls)
        self.assertEqual(len(self.s.store.all()), before)

    def test_secrets_go_to_a_cloud_machine_quoted_and_only_when_given(self):
        """Loop 43 (owner, 2026-11-14: « go pour 1, 2 et 3 »): Keys › Secrets reach cloud machines."""
        from engine import sandbox_attach as sa
        import subprocess
        tricky = "a'b $HOME `x` \\ \"q\""
        script = sa.secrets_text({"API_KEY": tricky, "OTHER": "plain"})
        out = subprocess.run(["bash", "-c", script + 'printf %s "$API_KEY"'], capture_output=True, text=True).stdout
        self.assertEqual(out, tricky)                                         # whatever it holds, exactly
        self.s.sandboxes.prepare()
        self.s.vault.set("API_KEY", "v1", "")
        self.s.vault.set("DB_URL", "postgres://x", "")
        first = self.s.create("Main", "shell", "", host="sandbox", secrets=["API_KEY"])
        sb = self.s.sandboxes.by_session(first["id"])
        added = self.s.create("Worker", "shell", "", host="sandbox", sandbox=sb["id"], secrets=["DB_URL", "API_KEY"])
        self.assertEqual(self.s.secrets_of(added["id"]), ["DB_URL", "API_KEY"])
        self.assertEqual(self.s.machine_secrets(sb["id"]), ["API_KEY", "DB_URL"])   # the machine has them all
        sent = []
        real = sa.subprocess.run
        sa.subprocess.run = lambda cmd, **kw: (sent.append((cmd[-1], kw.get("input", ""))), real(["true"]))[1]
        try:
            sa.give_secrets(self.s.sandboxes, self.s.sandboxes.get(sb["id"]), self.s.store, self.s.keys_store, ["ssh"])
        finally:
            sa.subprocess.run = real
        cmd, text = sent[-1]
        self.assertIn("umask 077", cmd)
        self.assertIn("/root/.agmgd/secrets", cmd)
        self.assertNotIn("/data/", cmd)                                       # a sandbox has no volume
        self.assertEqual(text, "export API_KEY=v1\nexport DB_URL=postgres://x\n")
        self.assertFalse(any("v1" in a for c, _ in sent for a in [c]))       # values on stdin, never in the command
        journal = self.s.vault.journal(limit=10)
        self.assertTrue(any("cloud machine" in str(j) for j in journal))

    def test_each_session_of_a_cloud_machine_gets_its_own_mcp_servers_on_the_internet_only(self):
        """Loop 49b (owner, 2026-11-16: « quand je crée une session, je serais capable d'y ajouter un MCP »)."""
        from engine import sandbox_attach as sa
        import shlex
        import subprocess
        self.s.sandboxes.prepare()
        self.s.mcp.add("loop0", url="https://loop0.example/mcp")
        self.s.mcp.add("notes", url="http://localhost:3000/mcp")                # on this computer: not on the machine
        self.s.mcp.add("figma", url="https://figma.example/mcp", everywhere=True)
        first = self.s.create("Main", "claude", "", host="sandbox", mcps=["loop0", "notes"])
        sb = self.s.sandboxes.by_session(first["id"])
        added = self.s.create("Worker", "codex", "", host="sandbox", sandbox=sb["id"])
        with self.assertRaises(ValueError):
            self.s.create("Typo", "claude", "", host="sandbox", sandbox=sb["id"], mcps=["lopo0"])
        self.assertEqual(self.s.mcps_of(first["id"]), ["loop0", "notes"])
        sent = []
        real = sa.subprocess.run
        sa.subprocess.run = lambda cmd, **kw: (sent.append((cmd[-1], kw.get("input", ""))), real(["true"]))[1]
        try:
            given = sa.give_mcp(self.s.sandboxes, self.s.sandboxes.get(sb["id"]), self.s.store, ["ssh"])
        finally:
            sa.subprocess.run = real
        self.assertEqual(set(given[first["id"]]), {"loop0", "figma"})                # notes stays on this computer
        self.assertEqual(set(given[added["id"]]), {"figma"})                         # every session's server only
        # the script really writes one file per session, with only root reading it
        root = tempfile.mkdtemp(prefix="agmgd-mcpcloud-")
        script = sent[-1][1].replace("/root/", root + "/")
        subprocess.run(["bash", "-s"], input=script, text=True, check=True)
        with open(os.path.join(root, ".agmgd", f"mcp-{first['id']}.json")) as f:
            conf = json.load(f)["mcpServers"]
        self.assertEqual(conf["loop0"], {"type": "http", "url": "https://loop0.example/mcp"})
        self.assertNotIn("notes", conf)
        self.assertEqual(oct(os.stat(os.path.join(root, ".agmgd", f"mcp-{first['id']}.json")).st_mode & 0o777), "0o600")
        shutil.rmtree(root, ignore_errors=True)
        # the commands: Claude Code reads its own file, Codex gets each server by its URL, quoted for the machine's shell
        main_cmd = sa.agent_command(self.s.store.get(first["id"]), False, given[first["id"]])
        self.assertEqual(main_cmd, f"claude --mcp-config /root/.agmgd/mcp-{first['id']}.json")
        codex_cmd = sa.agent_command(self.s.store.get(added["id"]), False, given[added["id"]])
        self.assertEqual(shlex.split(codex_cmd), ["codex", "-c", 'mcp_servers.figma.url="https://figma.example/mcp"'])
        seat = sa.seat_command("am-x", "/work", codex_cmd)
        self.assertIn("mcp_servers.figma.url", seat)

    def test_an_online_machine_gets_its_repository_its_secrets_a_restart_policy_and_its_guide(self):
        from engine import sandbox_attach as sa
        self.s.sandboxes.prepare()
        self.s.vault.set("STRIPE_KEY", "sk", "")
        d = self.s.create_online_session("shop", "claude", "", 8080, repo="r42", secrets=["STRIPE_KEY"])
        sb = self.s.sandboxes.by_session(d["id"])
        self.assertEqual((sb["repo_id"], self.s.secrets_of(d["id"])), ("r42", ["STRIPE_KEY"]))
        run = next(c for c in self.fly.calls if c[:2] == ("machine", "run") and sb["app"] in c)
        self.assertEqual(run[run.index("--restart") + 1], "always")            # Fly starts a service again
        sent = []
        real = sa.subprocess.run
        sa.subprocess.run = lambda cmd, **kw: (sent.append((cmd[-1], kw.get("input", ""))), real(["true"]))[1]
        try:
            sa.give_secrets(self.s.sandboxes, self.s.sandboxes.get(sb["id"]), self.s.store, self.s.keys_store, ["ssh"])
        finally:
            sa.subprocess.run = real
        self.assertIn("/data/.agmgd/secrets", sent[-1][0])                     # for its start script, on the volume
        guide = sa.online_guide(8080, sb["app"])
        self.assertIn("0.0.0.0:8080", guide)
        self.assertIn("/data/start.sh", guide)
        self.assertIn("localhost", guide)
        self.assertIn("never expose it yourself", guide)

    def test_the_start_script_runs_at_boot_with_the_secrets(self):
        """sandbox/start.sh's boot part, run against a folder standing for /data (no machine)."""
        import subprocess
        data = os.path.join(self.tmp, "data")
        os.makedirs(os.path.join(data, ".agmgd"))
        with open(os.path.join(data, ".agmgd", "secrets"), "w") as f:
            f.write("export SECRET_X='it works'\n")
        with open(os.path.join(data, "start.sh"), "w") as f:
            f.write('#!/bin/sh\necho "service up with $SECRET_X"\n')
        os.chmod(os.path.join(data, "start.sh"), 0o755)
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        boot = open(os.path.join(here, "sandbox", "start.sh")).read()
        part = boot[boot.index("if [ -x /data/start.sh ]"):boot.index("exec sleep infinity")].replace("/data", data)
        subprocess.run(["sh", "-c", part + "wait"], check=True, timeout=20)
        log = open(os.path.join(data, "start.log")).read()
        self.assertIn("== boot", log)
        self.assertIn("service up with it works", log)
        os.remove(os.path.join(data, "start.sh"))                             # none: nothing runs, nothing fails
        subprocess.run(["sh", "-c", part], check=True, timeout=20)

    def test_an_image_built_before_start_scripts_says_so(self):
        self.s.sandboxes.prepare()
        self.assertFalse(self.s.sandboxes.image_info()["outdated"])
        self.s.sandboxes.set_config("image_version", "1")
        self.assertTrue(self.s.sandboxes.image_info()["outdated"])

    def _lead(self, level="auto"):
        work = os.path.join(self.tmp, "lead")
        os.makedirs(work, exist_ok=True)
        d = self.s.create("Lead", "shell", work, brain=False)
        self.s.store.update(d["id"], level=level)
        return d["id"]

    def _settle(self, rid, timeout=30):
        import time as _t
        end = _t.monotonic() + timeout
        while _t.monotonic() < end:
            r = self.s.machine_requests.get(rid)
            if r["status"] in ("done", "failed", "refused"):
                return r
            _t.sleep(0.1)
        return self.s.machine_requests.get(rid)

    def test_an_agent_asks_for_a_machine_and_the_owner_decides(self):
        """Loop 46: creating costs money: asked by the agent, decided by the owner in the app, done by the engine."""
        self.s.sandboxes.prepare()
        lead = self._lead(level="edits")
        runs = len([c for c in self.fly.calls if c[:2] == ("machine", "run")])
        req = self.s.machine_request(lead, "create", {"kind": "sandbox", "name": "Builder", "tool": "claude"})
        self.assertEqual(req["status"], "pending")
        self.assertIn("create a private cloud sandbox", req["what"])
        self.assertEqual(len([c for c in self.fly.calls if c[:2] == ("machine", "run")]), runs)   # nothing yet
        d = self.s.get(lead)
        self.assertEqual((d["activity"], d["machine_request"]["id"]), ("waiting", req["id"]))       # in « They wait for you »
        self.s.decide_machine_request(req["id"], False)
        self.assertEqual(self.s.machine_requests.get(req["id"])["status"], "refused")
        with self.assertRaises(ValueError):
            self.s.decide_machine_request(req["id"], True)                     # answered once
        req = self.s.machine_request(lead, "create", {"kind": "sandbox", "name": "Builder", "tool": "claude"})
        self.s.decide_machine_request(req["id"], True)
        done = self._settle(req["id"])
        self.assertEqual(done["status"], "done", done["result"])
        child = self.s.store.get(done["result"]["session"])
        self.assertEqual((child["parent"], child["level"]), (lead, "edits"))  # its child, never above it
        mine = {m["id"]: m for m in self.s.agent_machines(lead)}
        self.assertTrue(mine[done["result"]["sandbox"]]["yours"])
        owners = self.s.create("Owner's", "shell", "", host="sandbox")                 # the owner's own machine
        self.assertFalse({m["id"]: m for m in self.s.agent_machines(lead)}[self.s.sandboxes.by_session(owners["id"])["id"]]["yours"])
        with self.assertRaises(PermissionError):
            self.s.agent_machine_action(lead, self.s.sandboxes.by_session(owners["id"])["id"], "stop")
        self.s.agent_machine_action(lead, done["result"]["sandbox"], "stop")     # its own: at once
        self.assertIn(("machine", "stop"), [c[:2] for c in self.fly.calls])

    def test_caps_secrets_and_what_only_an_online_machine_can_do(self):
        self.s.sandboxes.prepare()
        lead = self._lead()
        self.s.vault.set("HELD", "v", "")
        self.s.vault.set("NOT_HELD", "v", "")
        self.s.set_secrets(lead, ["HELD"])
        with self.assertRaises(ValueError):                                    # never a secret it does not hold
            self.s.machine_request(lead, "create", {"kind": "sandbox", "secrets": ["NOT_HELD"]})
        with self.assertRaises(ValueError):
            self.s.machine_request(lead, "create", {"kind": "online", "online_name": "Bad Name!"})   # Loop 48: a name is optional, a bad one refused
        a = self.s.machine_request(lead, "create", {"kind": "online", "online_name": "shop", "port": 3000, "secrets": ["HELD"]})
        self.s.machine_request(lead, "create", {"kind": "sandbox"})
        with self.assertRaises(ValueError):                                    # two per root session, waiting ones counted
            self.s.machine_request(lead, "create", {"kind": "sandbox"})
        self.s.decide_machine_request(a["id"], True)
        done = self._settle(a["id"])
        self.assertEqual(done["status"], "done", done["result"])
        sbid = done["result"]["sandbox"]
        self.assertEqual(self.s.sandboxes.get(sbid)["kind"], "online")
        self.assertEqual(self.s.secrets_of(done["result"]["session"]), ["HELD"])
        from unittest import mock
        doors = []
        with mock.patch("engine.sandbox_ops.ssh_run", lambda sbx, i, c, timeout=60: (doors.append(c), (0, "DOOR-RUNS"))[1]):
            ex = self.s.machine_request(lead, "expose", {"sandbox": sbid})       # its port: the one it said at its making
            self.assertIn("https://", ex["what"])
            self.assertIn("port 3000", ex["what"])
            self.assertFalse(self.fly.ips)                                      # asked, not done
            self.s.decide_machine_request(ex["id"], True)
            self.assertEqual(self._settle(ex["id"])["status"], "done")
            self.assertTrue(self.fly.ips)
            self.assertIn("echo 3000 >", doors[0])                              # Loop 48: its door set first
            self.s.agent_machine_action(lead, sbid, "unexpose")                 # closing: at once
            self.assertEqual(self.fly.ips, [])
        de = self.s.machine_request(lead, "destroy", {"sandbox": sbid})
        self.s.decide_machine_request(de["id"], True)
        self.assertEqual(self._settle(de["id"])["status"], "done")
        self.assertTrue(self.s.sandboxes.get(sbid)["destroyed"])

    def test_without_asking_when_the_owner_drives_it_from_afar_the_limits_stay(self):
        """Loop 46 (owner: « j'aimerais avoir un mode sans confirmation. Des fois je pilote un agent à distance »)."""
        self.s.sandboxes.prepare()
        lead = self._lead()
        self.assertFalse(self.s.get(lead)["machines_auto"])
        self.s.set_machines_auto(lead, True)
        self.assertTrue(self.s.get(lead)["machines_auto"])
        req = self.s.machine_request(lead, "create", {"kind": "sandbox", "name": "Remote"})
        self.assertIn(req["status"], ("running", "done"))                     # no waiting for the owner
        self.assertIn("without asking", self.s.machine_requests.get(req["id"])["params"]["approved_by"])
        done = self._settle(req["id"])
        self.assertEqual(done["status"], "done", done["result"])
        self.assertNotEqual(self.s.get(lead)["activity"], "waiting")          # nothing in « They wait for you »
        child = done["result"]["session"]                                      # a session under it inherits it
        self.assertEqual(self.s.machines_auto_for(child), lead)
        self.s.machine_request(lead, "create", {"kind": "sandbox"})
        with self.assertRaises(ValueError):                                    # the cap holds without asking too
            self.s.machine_request(lead, "create", {"kind": "sandbox"})
        self.s.vault.set("NOT_HELD", "v", "")
        with self.assertRaises(ValueError):
            self.s.machine_request(child, "create", {"kind": "sandbox", "secrets": ["NOT_HELD"]})
        self.s.set_machines_auto(lead, False)
        self.assertEqual(self.s.machines_auto_for(child), "")

    def test_a_childs_tool_in_the_machine_gets_its_level_and_only_reads_when_exposed(self):
        from engine.sandbox_attach import agent_command
        self.assertEqual(agent_command({"tool": "claude"}), "claude --mcp-config /root/.agmgd/mcp.json")       # the owner's: unchanged
        self.assertEqual(agent_command({"tool": "claude", "parent": "p", "level": "edits"}),
                         "claude --mcp-config /root/.agmgd/mcp.json --permission-mode acceptEdits")
        self.assertIn("--permission-mode plan", agent_command({"tool": "claude", "parent": "p", "level": "full"}, exposed=True))
        self.assertIn("-s read-only", agent_command({"tool": "codex", "parent": "p", "level": "auto"}, exposed=True))
        self.assertEqual(agent_command({"tool": "shell", "parent": "p"}), "bash -l")

    def test_the_machine_tools_wait_for_the_owners_answer(self):
        from engine import mcp_agents as m
        answers = iter([{"id": "r1", "status": "pending"}, {"id": "r1", "status": "running"}, {"id": "r1", "status": "done", "result": {"sandbox": "s1"}}])
        calls = []

        class Eng:
            me = "lead"

            def call(self, method, path, body=None):
                calls.append((method, path, body))
                return next(answers)
        real = m.time.sleep
        m.time.sleep = lambda s: None
        try:
            out = m.run_tool(Eng(), "create_machine", {"kind": "sandbox", "name": "B", "secrets": ["HELD"]})
        finally:
            m.time.sleep = real
        self.assertEqual(out["status"], "done")
        self.assertEqual(calls[0][1], "/sessions/lead/machine-requests")
        self.assertEqual(calls[0][2]["params"]["secrets"], ["HELD"])
        names = [t["name"] for t in m.TOOLS]
        for t in ("list_machines", "create_machine", "machine_status", "stop_machine", "start_machine", "destroy_machine",
                  "expose_machine", "unexpose_machine"):
            self.assertIn(t, names)

    def test_the_owner_routes_answer_over_http(self):
        """The API routes themselves (a generic /sandboxes/<id>/<action> route once swallowed the orphan ones)."""
        tok = load_token(self.tmp)
        srv = serve(self.s, tok, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def call(method, path, body=None):
            req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read())
        try:
            self.assertEqual(len(call("GET", "/sandboxes/orphans/agmgd-spike-96416e")["machines"]), 1)
            self.assertEqual(call("POST", "/sandboxes/orphans/destroy", {"app": "agmgd-spike-96416e", "machine": "", "confirmed": True}),
                             {"destroyed": "agmgd-spike-96416e"})
            self.assertEqual({k["id"] for k in call("GET", "/brain/keys")["keys"]}, {"cbrain1", "cold-test"})
            self.assertEqual(call("POST", "/brain/keys/cold-test/revoke", {"confirmed": True}), {"revoked": "cold-test"})
            self.assertEqual(call("POST", "/sandboxes/budget", {"monthly_usd": 5})["monthly_usd"], 5.0)
            self.assertEqual(call("POST", "/sandboxes/stop-all", {}), {"stopped": []})
        finally:
            srv.shutdown()

    def test_the_brain_relay_answers_only_to_a_sandbox_secret(self):
        self.s.sandboxes.prepare()
        d = self.s.create("Cloud work", "claude", "", host="sandbox")
        secret = self.s.sandboxes.by_session(d["id"])["secret"]
        srv = serve(self.s, load_token(self.tmp), 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}/sandbox-brain"
        try:
            with urllib.request.urlopen(base + f"/{secret}/health", timeout=5) as r:
                self.assertTrue(json.loads(r.read())["brain"])
            req = urllib.request.Request(base + f"/{secret}/mcp", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode(), method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(json.loads(r.read())["client"], "cbrain1")
                self.assertEqual(r.headers["Mcp-Session-Id"], "s1")
            with self.assertRaises(HTTPError) as e:
                urllib.request.urlopen(base + "/wrong-secret/health", timeout=5)
            self.assertEqual(e.exception.code, 404)
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
