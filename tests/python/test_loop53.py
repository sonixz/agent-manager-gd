"""Loop 53: a new project provisioned for a client, against a stand-in gh (tests/python/standins/gh) and local bare
repositories: no repository is made on GitHub, no key leaves this computer, no token exists here."""
import json
import os
import shutil
import subprocess
import tempfile

from engine.gh import GitHub
from engine.provision import Provisioner
from tests.python.test_loop51 import Loop51Base

STANDIN = os.path.join(os.path.dirname(__file__), "standins", "gh")


class Loop53Base(Loop51Base):
    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.tmp, "gh.json")
        os.environ["GH_STANDIN"] = self.state
        self.s.github = GitHub(STANDIN)
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="agmgd-Git2026-"))   # outside the engine's data folder
        self.bares = os.path.join(self.tmp, "github")
        os.makedirs(self.bares)
        self.host_keys = [self.keypair("host1"), self.keypair("host2")]
        self.gh(logged_in=True, account="dev", ssh_keys=self.host_keys)
        self.p = self.s.provisioner
        self.p.remote_url = self.bare_url                                   # GitHub stands as local bare repositories
        self.cid = self.s.mcp_clients.add("ChatGPT", level="drive", cap="auto")["id"]

    def tearDown(self):
        os.environ.pop("GH_STANDIN", None)
        shutil.rmtree(self.root, ignore_errors=True)
        super().tearDown()

    def keypair(self, name):
        path = os.path.join(self.tmp, name)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path], check=True, capture_output=True)
        return " ".join(open(path + ".pub").read().split()[:2])

    def bare_url(self, owner_repo):
        path = os.path.join(self.bares, owner_repo.replace("/", "__") + ".git")
        if not os.path.isdir(path):
            subprocess.run(["git", "init", "-q", "--bare", path], check=True)
        return "file://" + path

    def gh(self, **st):
        cur = json.load(open(self.state)) if os.path.exists(self.state) else {}
        cur.update(st)
        json.dump(cur, open(self.state, "w"))
        self.s.github.forget()

    def ghs(self):
        return json.load(open(self.state))

    def calls(self, *head):
        path = self.state + ".calls"
        found = [json.loads(line)["args"] for line in open(path)] if os.path.exists(path) else []
        return [c for c in found if c[:len(head)] == list(head)]

    def allow(self, **policy):
        self.p.set_policy({"roots": [self.root], **policy})
        self.s.mcp_clients.set(self.cid, profile={"provision": True})


class ProvisionTest(Loop53Base):
    def test_off_by_default_and_said(self):
        tools, (me, plan) = self.client(self.cid, [("my_profile", {}), ("provision_plan", {"name": "shop"})], list_tools=True)
        self.assertIn("provision_repo", tools)
        self.assertFalse(me["profile"]["provision"])
        self.assertFalse(me["provisioning"]["allowed"])
        self.assertFalse(plan["ready"])
        failing = {c["check"] for c in plan["checks"] if not c["ok"]}
        self.assertEqual(failing, {"permission", "root"})
        self.assertTrue(all("action" in c for c in plan["checks"] if not c["ok"]))   # each says what to do

    def test_the_plan_changes_nothing(self):
        self.allow()
        (plan,) = self.client(self.cid, [("provision_plan", {"name": "shop"})])
        self.assertTrue(plan["ready"], plan)
        self.assertEqual((plan["owner_repo"], plan["visibility"], plan["write"]), ("dev/shop", "private", True))
        self.assertEqual(plan["local_path"], os.path.join(self.root, "shop"))
        self.assertEqual(self.calls("repo", "create"), [])
        self.assertEqual(self.calls("repo", "deploy-key"), [])
        self.assertFalse(os.path.exists(os.path.join(self.root, "shop")))
        self.assertEqual((self.s.repos.all(), self.p.all()), ([], []))
        self.assertFalse(os.path.exists(self.p.known_hosts()))

    def test_provisioned_end_to_end_then_a_session_starts_there(self):
        self.allow()
        (out,) = self.client(self.cid, [("provision_repo", {"name": "shop", "description": "a\x1b[31m shop"})])
        self.assertEqual(out["state"], "done", out)
        self.assertTrue(all(st["state"] == "done" for st in out["steps"].values()))
        self.assertEqual(self.ghs()["visibility"]["dev/shop"], "private")                # private unless chosen
        create = self.calls("repo", "create")[0]
        self.assertIn("--private", create)
        self.assertNotIn("\x1b", " ".join(create))                                       # no control character reaches gh
        add = self.calls("repo", "deploy-key", "add")[0]
        self.assertTrue(add[3].endswith(".pub"))                                          # the public key only
        self.assertIn("--allow-write", add)
        rid = out["repo"]["id"]
        self.assertEqual(out["repo"]["status"], "connected")
        path = os.path.join(self.root, "shop")
        self.assertEqual(self.s.repos.get(rid)["local_path"], path)
        clone = out["steps"]["clone"]
        self.assertEqual((clone["empty"], clone["branch"]), (True, ""))                   # no branch assumed
        self.assertTrue(clone["unborn"])
        hosts = subprocess.run(["ssh-keygen", "-F", "github.com", "-f", self.p.known_hosts()], capture_output=True, text=True).stdout
        self.assertTrue(all(k.split()[1] in hosts for k in self.host_keys))
        private = open(self.s.repos.key_path(rid)).read()
        self.assertNotIn(private.strip().splitlines()[1], json.dumps(out))
        self.assertNotIn("PRIVATE KEY", json.dumps(out))
        self.assertIn(rid, self.s.mcp_clients.get(self.cid)["repos"])                    # ticked for it, nothing more
        self.assertEqual(self.s.mcp_clients.get(self.cid)["cap"], "auto")
        (st, work) = self.client(self.cid, [("provision_status", {"id": out["provision"]}),
                                            ("start_session", {"name": "Build", "repo": rid, "require": ["brain", "document", "remote"]})])
        self.assertEqual(st["state"], "done")
        self.assertNotIn("error", work, work)
        self.assertEqual(self.s.get(work["id"])["cwd"], path)

    def test_called_again_it_does_nothing_twice(self):
        self.allow()
        first, again = self.client(self.cid, [("provision_repo", {"name": "shop"}), ("provision_repo", {"name": "shop"})])
        self.assertEqual((first["state"], again["state"]), ("done", "done"), again)
        self.assertEqual(first["provision"], again["provision"])
        self.assertEqual(len(self.calls("repo", "create")), 1)
        self.assertEqual(len(self.calls("repo", "deploy-key", "add")), 1)
        self.assertEqual(len(self.s.repos.all()), 1)

    def test_stopped_midway_it_is_taken_up_again(self):
        self.allow()
        self.gh(create_fails=True)
        (out,) = self.client(self.cid, [("provision_repo", {"name": "shop"})])
        self.assertEqual(out["state"], "partial")
        self.assertEqual(out["steps"]["create"]["state"], "failed")
        self.assertIn("call provision_repo again", out["steps"]["create"]["action"])
        self.assertEqual(out["steps"]["clone"]["state"], "to do")
        self.gh(create_fails=False)
        (out,) = self.client(self.cid, [("provision_repo", {"name": "shop"})])
        self.assertEqual(out["state"], "done", out)
        # a repository made before an interruption (gh made it, the record did not say so) is taken up, never made twice
        self.gh(repos={**self.ghs()["repos"], "dev/cut": []}, visibility={**self.ghs()["visibility"], "dev/cut": "private"})
        rec = self.p.plan(self.s.mcp_clients.get(self.cid), {"name": "cut"})
        self.assertFalse(rec["ready"])                                                    # not ours: a collision
        self.gh(repos={k: v for k, v in self.ghs()["repos"].items() if k != "dev/cut"})
        self.gh(create_fails=True)
        self.client(self.cid, [("provision_repo", {"name": "cut"})])                     # the record exists now
        self.gh(create_fails=False, repos={**self.ghs()["repos"], "dev/cut": []})
        (out,) = self.client(self.cid, [("provision_repo", {"name": "cut"})])
        self.assertEqual(out["state"], "done", out)
        self.assertIn("taken up again", out["steps"]["create"]["detail"])

    def test_collisions_are_never_taken_over(self):
        self.allow()
        self.gh(repos={"dev/taken": []}, visibility={"dev/taken": "private"})
        os.makedirs(os.path.join(self.root, "busy"))
        open(os.path.join(self.root, "busy", "notes.txt"), "w").write("mine")
        os.makedirs(os.path.join(self.root, "Mixed"))
        open(os.path.join(self.root, "Mixed", "x"), "w").write("x")
        os.symlink(self.tmp, os.path.join(self.root, "link"))
        self.s.repos.add(self.bare_url("dev/known"))                                      # connected by the owner
        outs = self.client(self.cid, [("provision_repo", {"name": n}) for n in ("taken", "busy", "mixed", "link", "known", "../up", "a/b", ".hidden")])
        why = [{c["check"] for c in o["checks"] if not c["ok"]} for o in outs]
        self.assertEqual(why[:5], [{"github"}, {"folder"}, {"folder"}, {"folder"}, {"connection"}])
        self.assertTrue(all("name" in w for w in why[5:]))
        self.assertTrue(all(o["state"] == "refused" for o in outs))
        self.assertEqual(self.calls("repo", "create"), [])
        self.assertEqual(open(os.path.join(self.root, "busy", "notes.txt")).read(), "mine")
        (other,) = self.client(self.cid, [("provision_plan", {"name": "x", "root": self.tmp})])
        self.assertIn("root", {c["check"] for c in other["checks"] if not c["ok"]})
        shutil.rmtree(self.root)                                                          # a root gone since
        (gone,) = self.client(self.cid, [("provision_plan", {"name": "x"})])
        self.assertIn("gone", next(c["detail"] for c in gone["checks"] if c["check"] == "folder"))

    def test_public_and_write_only_as_the_owner_allows(self):
        self.allow()
        pub, rw = self.client(self.cid, [("provision_repo", {"name": "open", "visibility": "public"}),
                                         ("provision_plan", {"name": "ro", "write": False})])
        self.assertIn("visibility", {c["check"] for c in pub["checks"] if not c["ok"]})
        self.assertTrue(rw["ready"])
        self.allow(public=True, write=False)
        pub, w, ro = self.client(self.cid, [("provision_repo", {"name": "open", "visibility": "public", "write": False}),
                                            ("provision_plan", {"name": "w", "write": True}),
                                            ("provision_repo", {"name": "ro"})])
        self.assertEqual(pub["state"], "done", pub)
        self.assertEqual(self.ghs()["visibility"]["dev/open"], "public")
        self.assertIn("write", {c["check"] for c in w["checks"] if not c["ok"]})
        self.assertEqual((ro["state"], ro["write"]), ("done", False))
        self.assertNotIn("--allow-write", self.calls("repo", "deploy-key", "add")[-1])
        self.allow(accounts=["someone"])
        (acc,) = self.client(self.cid, [("provision_plan", {"name": "z"})])
        self.assertIn("account", {c["check"] for c in acc["checks"] if not c["ok"]})

    def test_a_host_key_that_differs_stops_everything(self):
        self.allow()
        os.makedirs(os.path.dirname(self.p.known_hosts()), exist_ok=True)
        with open(self.p.known_hosts(), "w") as f:
            f.write("github.com " + self.keypair("evil") + "\n")
        (out,) = self.client(self.cid, [("provision_repo", {"name": "shop"})])
        self.assertEqual(out["state"], "refused")
        self.assertIn("host_key", {c["check"] for c in out["checks"] if not c["ok"]})
        self.assertEqual(self.calls("repo", "create"), [])

    def test_the_owners_policy_and_the_permission(self):
        with self.assertRaisesRegex(ValueError, "link"):
            os.symlink(self.root, os.path.join(self.tmp, "alias"))
            self.p.set_policy({"roots": [os.path.join(self.tmp, "alias")]})
        with self.assertRaisesRegex(ValueError, "data folder"):
            self.p.set_policy({"roots": [self.tmp]})
        with self.assertRaisesRegex(ValueError, "no such folder"):
            self.p.set_policy({"roots": [os.path.join(self.tmp, "nowhere")]})
        with self.assertRaisesRegex(ValueError, "true or false"):
            self.s.mcp_clients.set(self.cid, profile={"provision": "yes"})
        self.s.mcp_clients.set(self.cid, profile={"provision": True})
        self.assertTrue(self.s.mcp_clients.set(self.cid, profile={"accept_defaults": True})["profile"]["provision"])
        reader = self.s.mcp_clients.add("Reader", level="read")
        tools, (r,) = self.client(reader["id"], [("provision_repo", {"name": "x"})], list_tools=True)
        self.assertNotIn("provision_repo", tools)
        self.assertIn("error", r)

    def test_another_client_never_reads_nor_takes_up_a_provisioning(self):
        self.allow()
        (out,) = self.client(self.cid, [("provision_repo", {"name": "shop"})])
        other = self.s.mcp_clients.add("Other", level="drive", cap="auto")["id"]
        self.s.mcp_clients.set(other, profile={"provision": True})
        st, again = self.client(other, [("provision_status", {"id": out["provision"]}), ("provision_repo", {"name": "shop"})])
        self.assertIn("error", st)
        self.assertEqual(again["state"], "refused")

    def test_a_clone_with_commits_says_its_branch(self):
        work = os.path.join(self.tmp, "w")
        subprocess.run(["git", "init", "-q", "-b", "trunk", work], check=True)
        subprocess.run(["git", "-C", work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        st = Provisioner.sync_state(work)
        self.assertEqual((st["empty"], st["branch"], st["unborn"]), (False, "trunk", ""))
