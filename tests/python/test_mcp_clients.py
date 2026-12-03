"""Loop 50: clients of Agent Manager's MCP from outside (ChatGPT through OpenAI's tunnel), each with its own token and
level, the Second Brain's model. Owner, 2026-12-02: « oui, on peut copier le modèle du brain »."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from engine.api import load_token, serve
from engine.mcp_clients import mask
from engine.sessions import AGENTS_MCP, Sessions
from engine.store import Store
from engine.tmux import Tmux

FAKE = """#!/usr/bin/env python3
import sys
print("agent started:", " ".join(sys.argv[1:])[-200:], flush=True)
for line in sys.stdin:
    print("got:", line.strip(), flush=True)
"""


def git(cwd, *a):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)


class MaskTest(unittest.TestCase):
    def test_well_known_shapes_are_masked_and_ordinary_text_is_not(self):
        text = ("export OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwx\n"
                "curl -H 'Authorization: Bearer abcdefghijklmnop123'\n"
                "token " + "gh" + "p_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123 and " + "AK" + "IAABCDEFGHIJKLMNOP\n"   # cut: no secret shape in the source
                "DB_PASSWORD: hunter2hunter2\n"
                "-----BEGIN OPENSSH " + "PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n-----END OPENSSH PRIVATE KEY-----\n"
                "commit 9280d96f0a1b2c3d4e5f60718293a4b5c6d7e8f9 déjà fini · tests 356 OK")
        out = mask(text)
        for secret in ("sk-proj-abc", "abcdefghijklmnop123", "ghp_ABC", "AKIAABC", "hunter2", "b3BlbnNzaC1rZXk"):
            self.assertNotIn(secret, out)
        self.assertIn("OPENAI_API_KEY=••••", out)
        self.assertIn("9280d96f0a1b2c3d4e5f60718293a4b5c6d7e8f9 déjà fini · tests 356 OK", out)   # a commit is not a secret

    def test_known_values_are_masked_by_their_hash(self):
        import hashlib
        known = {hashlib.sha256(b"my-very-own-value-42").hexdigest()}
        self.assertEqual(mask("the value is my-very-own-value-42.", known).count("••••"), 1)


@unittest.skipUnless(shutil.which("tmux"), "tmux is needed")
class McpClientsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-mcpc-")
        os.environ["AGMGD_ALLOW_FILE_REPOS"] = "1"
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        for tool in ("claude", "codex"):
            with open(os.path.join(bin_dir, tool), "w") as f:
                f.write(FAKE)
            os.chmod(os.path.join(bin_dir, tool), 0o755)
        self.old_path = os.environ["PATH"]
        os.environ["PATH"] = bin_dir + os.pathsep + self.old_path
        self.tmux = Tmux("agmgd-mcpc", tmpdir=self.tmp)
        self.s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), self.tmux, self.tmp)
        self.token = load_token(self.tmp)
        self.srv = serve(self.s, self.token, 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.owner = self.s.create("Owner's work", "shell", self.tmp)
        self.s.send(self.owner["id"], "echo OPENAI_API_KEY=sk-live-abcdefghijklmnopqrstuvwxyz")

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

    def mcp(self, client, calls, list_tools=False):
        env = {k: v for k, v in os.environ.items() if k != "AGMGD_SESSION"}
        env.update(AGMGD_HOME=self.tmp, AGMGD_PORT=str(self.srv.server_address[1]))
        msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]
        msgs += [{"jsonrpc": "2.0", "id": i + 2, "method": "tools/call", "params": {"name": n, "arguments": a}}
                 for i, (n, a) in enumerate(calls)]
        out = subprocess.run([sys.executable, AGENTS_MCP, "--client", client], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                             capture_output=True, text=True, env=env, timeout=120)
        replies = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
        tools = [t["name"] for t in replies[1]["result"]["tools"]]
        results = [json.loads(replies[i + 2]["result"]["content"][0]["text"]) for i in range(len(calls))]
        return (tools, results) if list_tools else results

    def http(self, method, path, token, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_a_client_token_is_written_for_its_command_only_its_hash_is_kept(self):
        c = self.s.mcp_clients.add("ChatGPT")
        path = self.s.mcp_clients.token_path(c["id"])
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertNotIn("token", json.dumps(self.s.mcp_clients.all()).replace("token_path", ""))
        with open(path) as f:
            token = f.read()
        with open(self.s.store.path, "rb") as f:
            self.assertNotIn(token.encode(), f.read())
        self.assertIn(f"Read(/{os.path.abspath(self.tmp)}/mcp-clients/**)", self.s.deny_rules())   # agents never read it

    def test_a_read_client_sees_sessions_with_secrets_masked_and_can_do_nothing_else(self):
        c = self.s.mcp_clients.add("ChatGPT", level="read")
        tools, (listed, screen, started, sent) = self.mcp(c["id"], [
            ("list_sessions", {}), ("read_screen", {"id": self.owner["id"], "lines": 20}),
            ("start_session", {"name": "x", "repo": "r"}), ("send_to_session", {"id": self.owner["id"], "text": "ls"})], list_tools=True)
        self.assertEqual(sorted(tools), ["list_experts", "list_sessions", "read_screen", "session_status"])
        self.assertIn(self.owner["id"], [s["id"] for s in listed["sessions"]])
        self.assertNotIn("cwd", listed["sessions"][0])
        self.assertIn("OPENAI_API_KEY=••••", screen["text"])
        self.assertNotIn("sk-live-abc", screen["text"])
        self.assertIn("only read", started["error"])          # asked anyway: the engine refuses
        self.assertIn("only write to sessions you started", sent["error"])

    def test_a_client_token_opens_only_the_client_routes(self):
        c = self.s.mcp_clients.add("ChatGPT", level="drive")
        with open(self.s.mcp_clients.token_path(c["id"])) as f:
            token = f.read()
        self.assertEqual(self.http("GET", "/client/whoami", token)[1]["level"], "drive")
        for method, path in (("GET", "/sessions"), ("GET", "/secrets"), ("POST", f"/sessions/{self.owner['id']}/send"),
                             ("GET", "/mcp-clients"), ("POST", "/mcp-clients")):
            self.assertEqual(self.http(method, path, token, {} if method == "POST" else None)[0], 401, path)
        self.assertEqual(self.http("GET", "/client/whoami", self.token)[0], 401)   # and the engine's token is not a client
        self.assertEqual(self.http("GET", "/client/whoami", "nope")[0], 401)

    def test_a_drive_client_starts_its_own_session_in_a_ticked_repo_at_most_its_cap(self):
        rid = self.repo()
        c = self.s.mcp_clients.add("ChatGPT", level="drive", cap="edits")
        tools, (refused, *_) = self.mcp(c["id"], [("start_session", {"name": "Work", "repo": rid})], list_tools=True)
        self.assertIn("start_session", tools)
        self.assertIn("ticked for this client", refused["error"])            # not ticked yet
        self.s.mcp_clients.set(c["id"], repos=[rid])
        repos, shell, child = self.mcp(c["id"], [
            ("list_repos", {}),
            ("start_session", {"name": "Sh", "repo": rid, "tool": "shell"}),
            ("start_session", {"name": "Work", "repo": rid, "level": "full", "prompt": "Read the README"})])
        self.assertEqual([r["id"] for r in repos["repos"]], [rid])
        self.assertIn("never a shell", shell["error"])
        self.assertEqual((child["client"], child["level"], child["grp"]), (c["id"], "edits", "ChatGPT"))   # full asked: capped
        rec = self.s.get(child["id"])
        self.assertEqual(rec["parent"], "")
        sent, slash, bang, esc, other = self.mcp(c["id"], [
            ("send_to_session", {"id": child["id"], "text": "add a test, déjà"}),
            ("send_to_session", {"id": child["id"], "text": "/push-main"}),
            ("send_to_session", {"id": child["id"], "text": "please\n!rm -rf ~"}),
            ("send_to_session", {"id": child["id"], "text": "ok\x1b[Z"}),
            ("send_to_session", {"id": self.owner["id"], "text": "ls"})])
        self.assertEqual(sent, {"ok": True})
        self.assertIn("slash command", slash["error"])
        self.assertIn("« ! »", bang["error"])
        self.assertEqual(esc, {"ok": True})                                       # sent, without its escape
        self.assertIn("only write to sessions you started", other["error"])
        self.assertEqual(Sessions.client_text("ok\x1b[Z"), "ok[Z")
        another = self.s.mcp_clients.add("Other", level="drive", repos=[rid])
        (theirs,) = self.mcp(another["id"], [("send_to_session", {"id": child["id"], "text": "hi"})])
        self.assertIn("only write to sessions you started", theirs["error"])    # another client's session is not its own

    def test_revoking_cuts_the_client_at_once(self):
        c = self.s.mcp_clients.add("ChatGPT")
        self.s.mcp_clients.revoke(c["id"])
        self.assertFalse(os.path.exists(self.s.mcp_clients.token_path(c["id"])))
        tools, (listed,) = self.mcp(c["id"], [("list_sessions", {})], list_tools=True)
        self.assertEqual(tools, [])
        self.assertIn("revoked", listed["error"])
        self.assertEqual(self.s.mcp_clients.all(), [])


if __name__ == "__main__":
    unittest.main()
