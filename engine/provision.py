"""Loop 53: a new project for a client, provisioned end to end: a GitHub repository, its folder in a root the owner
chose, its own key added as its deploy key, the clone checked, the repository ticked for that client.

Owner, 2026-12-03 (through ChatGPT): « provisionner un nouveau projet dans la racine locale explicitement autorisée
par le propriétaire … créer repo GitHub public/privé (privé par défaut, public seulement explicitement autorisé),
créer/réutiliser connexion locale et paire de clés dédiée existante, enregistrer automatiquement UNIQUEMENT la clé
publique comme deploy key … aucune auto-élévation ». It is the Repos page's own workflow (Loop 42: gh creates, the
repository is connected with its own key, gh adds that key, git checks it), driven step by step and resumable:

- The owner's policy (Repos › Provisioning by clients) says where (roots: folders the owner names; none, and
  provisioning is off), whether a public repository may be made, whether deploy keys may write, and which GitHub
  accounts (the one gh is logged in to by default). A client may provision only when its card says so (off by
  default) and its level is « drives ».
- plan() changes nothing: every check, every step, what would be made. provision() runs the steps not done yet and
  records each, so a call that stopped midway (gh down, a key not added) is taken up again by calling it again.
- Nothing is overwritten nor deleted: a repository that exists on GitHub, a folder that is not empty, a connection
  that exists already, are collisions, said with what to do. The visibility of a repository is never changed.
- Only the public key leaves the computer (gh repo deploy-key add <key>.pub). The private key, gh's token and the
  owner's paths outside the roots never appear in an answer. Every command runs without a shell.
- GitHub's SSH host keys come from GitHub's API (gh, over HTTPS): known_hosts gets them before the first SSH contact,
  and a host key that differs stops the provisioning: the host key check is never bypassed.
- An empty repository has no branch: the clone is checked as « empty, its first push makes the branch ».
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from contextlib import closing

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
ACCOUNT = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
STEPS = ("create", "folder", "connect", "host_key", "deploy_key", "clone", "check", "give")
DEFAULT_POLICY = {"roots": [], "public": False, "write": True, "accounts": []}

SCHEMA = """
CREATE TABLE IF NOT EXISTS provisions (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    owner_repo TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    visibility TEXT NOT NULL,
    write INTEGER NOT NULL,
    local_path TEXT NOT NULL,
    repo_id TEXT NOT NULL DEFAULT '',
    steps TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT 'planned',
    created REAL NOT NULL,
    updated REAL NOT NULL
);
"""


def _clean_text(t: str, n: int) -> str:
    return "".join(c for c in str(t or "") if c.isprintable())[:n].strip()


class Provisioner:
    def __init__(self, sessions):
        self.s = sessions
        self._lock = threading.Lock()
        with closing(self._db()) as db, db:
            db.executescript(SCHEMA)

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.s.store.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    # ---------------------------------------------------------------- the owner's policy
    def policy(self) -> dict:
        try:
            p = json.loads(self.s.store.setting("provision_policy", "") or "{}")
        except ValueError:
            p = {}
        return {**DEFAULT_POLICY, **{k: v for k, v in p.items() if k in DEFAULT_POLICY}}

    def set_policy(self, p: dict) -> dict:
        """The owner's only (the engine's token): roots that exist, are folders and are not links; booleans."""
        if not isinstance(p, dict) or any(k not in DEFAULT_POLICY for k in p):
            raise ValueError("policy: roots, public, write, accounts")
        out = {**self.policy(), **p}
        roots = []
        for r in out["roots"] or []:
            path = self._norm(str(r))
            if not os.path.isabs(path) or path in ("/", "") or not os.path.isdir(path):
                raise ValueError(f"no such folder: {r}")
            if os.path.realpath(path) != path:
                raise ValueError(f"{r} goes through a link: give the folder it leads to ({os.path.realpath(path)})")
            if path == os.path.realpath(self.s.home) or path.startswith(os.path.realpath(self.s.home) + os.sep):
                raise ValueError("a root inside Agent Manager's own data folder is refused")
            roots.append(path)
        out["roots"] = list(dict.fromkeys(roots))
        for k in ("public", "write"):
            if not isinstance(out[k], bool):
                raise ValueError(f"policy {k}: true or false")
        if not isinstance(out["accounts"], list) or not all(isinstance(a, str) and ACCOUNT.match(a) for a in out["accounts"]):
            raise ValueError("policy accounts: GitHub account names")
        self.s.store.set_setting("provision_policy", json.dumps(out))
        return out

    @staticmethod
    def _norm(path: str) -> str:
        from .repos import Repos
        p = Repos.norm(path)
        return os.path.normpath(p) if p else p

    def capability(self, client: dict) -> dict:
        """What my_profile says of provisioning for this client (nothing secret, no gh call)."""
        p = self.policy()
        allowed = bool((client.get("profile") or {}).get("provision")) and client.get("level") == "drive"
        return {"allowed": allowed and bool(p["roots"]), "permission": allowed, "roots": p["roots"],
                "public_allowed": p["public"], "write_keys": p["write"], "accounts": p["accounts"],
                "note": ("" if allowed and p["roots"] else
                         "the owner turns on « provisions repositories » in your card" if not allowed else
                         "the owner names a root folder in Repos › Provisioning by clients")}

    # ---------------------------------------------------------------- records
    def record(self, owner_repo: str) -> dict | None:
        with closing(self._db()) as db:
            r = db.execute("SELECT * FROM provisions WHERE owner_repo = ?", (owner_repo,)).fetchone()
        return self._out(r) if r else None

    def get(self, pid: str, client: dict | None = None) -> dict:
        with closing(self._db()) as db:
            r = db.execute("SELECT * FROM provisions WHERE id = ?", (pid,)).fetchone()
        if not r or (client is not None and r["client_id"] != client["id"]):
            raise KeyError(pid)
        return self._out(r)

    def all(self) -> list[dict]:
        with closing(self._db()) as db:
            return [self._out(r) for r in db.execute("SELECT * FROM provisions ORDER BY created DESC")]

    @staticmethod
    def _out(r) -> dict:
        d = dict(r)
        d["steps"] = json.loads(d.get("steps") or "{}")
        d["write"] = bool(d["write"])
        return d

    def _save(self, pid: str, **f) -> None:
        if "steps" in f:
            f["steps"] = json.dumps(f["steps"], ensure_ascii=False)
        f["updated"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in f)
        with closing(self._db()) as db, db:
            db.execute(f"UPDATE provisions SET {sets} WHERE id = ?", (*f.values(), pid))

    # ---------------------------------------------------------------- host keys
    def known_hosts(self) -> str:
        return os.path.join(self.s.repos.keys, "known_hosts")

    def host_key_state(self, published: list[str]) -> tuple[str, str]:
        """(state, detail): « known » (every github.com key known here is a published one), « absent » (none known
        yet: the published ones are added), « mismatch » (a key known here is not published: stop)."""
        path = self.known_hosts()
        if not os.path.exists(path):
            return "absent", "no host key known yet: GitHub's published keys are added before the first contact"
        out = subprocess.run(["ssh-keygen", "-F", "github.com", "-f", path], capture_output=True, text=True, timeout=20)
        mine = [" ".join(line.split()[1:3]) for line in out.stdout.splitlines() if line and not line.startswith("#")]
        if not mine:
            return "absent", "no github.com host key known yet: GitHub's published keys are added before the first contact"
        odd = [k for k in mine if k not in published]
        if odd:
            return "mismatch", ("a github.com host key known here is not one GitHub publishes: nothing is done; the owner "
                                "checks " + self.known_hosts() + " (ssh-keygen -F github.com)")
        return "known", "github.com's host key is known here and matches what GitHub publishes"

    def _add_host_keys(self, published: list[str]) -> None:
        os.makedirs(os.path.dirname(self.known_hosts()), mode=0o700, exist_ok=True)
        with open(self.known_hosts(), "a", encoding="utf-8") as f:
            for k in published:
                f.write(f"github.com {k}\n")

    # ---------------------------------------------------------------- what would be done
    def _args(self, client: dict, a: dict) -> dict:
        pol = self.policy()
        name = str(a.get("name") or "").strip()
        vis = str(a.get("visibility") or "private").lower()
        write = pol["write"] if a.get("write") is None else bool(a["write"])
        root = str(a.get("root") or "")
        if root:
            root = self._norm(root)
        elif pol["roots"]:
            root = pol["roots"][0]
        return {"name": name, "visibility": vis, "write": write, "root": root,
                "description": _clean_text(a.get("description", ""), 300), "policy": pol}

    def plan(self, client: dict, a: dict) -> dict:
        """Every check and every step, and nothing changed (gh is asked to read only)."""
        x = self._args(client, a)
        pol, name, root = x["policy"], x["name"], x["root"]
        checks = []

        def check(what, ok, detail="", action=""):
            checks.append({"check": what, "ok": bool(ok), "detail": detail, **({"action": action} if action and not ok else {})})
            return bool(ok)

        cap = self.capability(client)
        check("permission", cap["permission"], "provisioning is allowed for this client" if cap["permission"] else
              "this client may not provision repositories", "the owner turns on « provisions repositories » in its card")
        check("root", root and root in pol["roots"], f"in {root}" if root in pol["roots"] else
              ("no root is named by the owner" if not pol["roots"] else "this folder is not one of the owner's roots"),
              "the owner names root folders in Repos › Provisioning by clients" if not pol["roots"] else
              "use one of: " + ", ".join(pol["roots"]))
        name_ok = check("name", NAME.match(name) and not name.lower().endswith(".git"),
                        f"« {name} »" if NAME.match(name or "") else "a name of letters, digits, dots, dashes or underscores, "
                        "starting with a letter or a digit, 100 at most", "choose another name")
        check("visibility", x["visibility"] == "private" or (x["visibility"] == "public" and pol["public"]),
              x["visibility"] if x["visibility"] in ("private", "public") else "private or public",
              "the owner allows public repositories in Repos › Provisioning by clients" if x["visibility"] == "public" else "")
        check("write", not x["write"] or pol["write"], "its deploy key may push" if x["write"] else "its deploy key reads only",
              "ask write: false (the owner's policy gives read-only keys)")
        gh = self.s.github.status(fresh=True)
        check("gh", gh["installed"] and gh["logged_in"] and gh["can_create"] and gh["can_add_keys"],
              f"gh {gh.get('version', '')} logged in as {gh.get('account', '')}" if gh["logged_in"] else
              ("gh is not installed" if not gh["installed"] else "gh is not logged in, or its token cannot create repositories"),
              "the owner logs in with gh in Repos (Log in with gh…)")
        account = gh.get("account", "")
        check("account", account and (not pol["accounts"] or account in pol["accounts"]),
              f"under {account}" if account else "no GitHub account", "the owner adds this account to the policy, or logs gh in to another")
        owner_repo = f"{account}/{name}" if account and name_ok else ""
        rec = self.record(owner_repo) if owner_repo else None
        if rec and rec["client_id"] != client["id"]:
            check("record", False, "another client provisions this repository", "choose another name")
            rec = None
        target = os.path.join(root, name) if root and name_ok else ""
        if target and root in pol["roots"]:
            if not os.path.isdir(root) or os.path.realpath(root) != root:
                check("folder", False, f"the root {root} is gone or now goes through a link", "the owner checks its roots")
            elif os.path.islink(target):
                check("folder", False, f"{target} is a link", "choose another name")
            elif os.path.exists(target) and not os.path.isdir(target):
                check("folder", False, f"{target} is a file", "choose another name")
            elif os.path.isdir(target) and os.listdir(target) and not (rec and rec["local_path"] == target):
                check("folder", False, f"{target} exists and is not empty: it is never written over", "choose another name")
            elif not os.path.isdir(target) and any(e.lower() == name.lower() for e in os.listdir(root)):
                check("folder", False, f"another folder of {root} has this name in other letters", "choose another name")
            elif os.path.realpath(os.path.dirname(target)) != root:
                check("folder", False, "the folder would not be in the root", "choose another name")
            else:
                check("folder", True, target + (" (made, empty)" if os.path.isdir(target) else " (to make)"))
        if owner_repo and gh["logged_in"]:
            info = self.s.github.repo_info(owner_repo)
            mine = bool(rec and rec["steps"].get("create", {}).get("state") == "done")
            if info["exists"] is None:
                check("github", False, "GitHub could not be asked: " + info["error"], "try again")
            elif info["exists"] and not mine and not (rec and info.get("empty")):
                check("github", False, f"{owner_repo} exists on GitHub already: it is never taken over",
                      "choose another name, or the owner connects it in Repos")
            elif info["exists"] and info.get("visibility") and info["visibility"] != (rec or {}).get("visibility", x["visibility"]):
                check("github", False, f"{owner_repo} is {info['visibility']}: a visibility is never changed", "the owner decides")
            else:
                check("github", True, f"{owner_repo} " + ("made by this provisioning" if info["exists"] else "is free"))
        url = self.remote_url(owner_repo) if owner_repo else ""
        if url:
            have = next((r for r in self.s.repos.all() if self.s.repos._same_remote(r["url"], url)), None)
            if have and not (rec and rec["repo_id"] == have["id"]):
                check("connection", False, f"{owner_repo} is connected in Agent Manager already",
                      "the owner ticks it for this client in its card")
            else:
                check("connection", True, "its own key is made" if not have else "its connection is taken up again")
        try:
            hk, detail = self.host_key_state(self.s.github.ssh_host_keys()) if gh["logged_in"] else ("unknown", "gh is not logged in")
        except ValueError as e:
            hk, detail = "unknown", str(e)
        check("host_key", hk in ("known", "absent"), detail, "the owner checks the host key" if hk == "mismatch" else "try again")
        steps = {k: (rec["steps"].get(k) if rec else None) or {"state": "to do"} for k in STEPS}
        return {"ready": all(c["ok"] for c in checks), "owner_repo": owner_repo, "url": url, "local_path": target,
                "visibility": x["visibility"], "write": x["write"], "checks": checks, "steps": steps,
                "provision": rec["id"] if rec else "", "resumes": bool(rec)}

    def remote_url(self, owner_repo: str) -> str:
        return f"git@github.com:{owner_repo}.git"

    # ---------------------------------------------------------------- doing it
    def provision(self, client: dict, a: dict) -> dict:
        with self._lock:
            return self._provision(client, a)

    def _provision(self, client: dict, a: dict) -> dict:
        pl = self.plan(client, a)
        if not pl["ready"]:
            return {**pl, "state": "refused", "error": "not provisioned: " + "; ".join(
                f"{c['check']}: {c['detail']}" for c in pl["checks"] if not c["ok"])}
        x = self._args(client, a)
        rec = self.record(pl["owner_repo"])
        if not rec:
            pid = secrets.token_hex(4)
            now = time.time()
            with closing(self._db()) as db, db:
                db.execute("INSERT INTO provisions (id, client_id, owner_repo, name, visibility, write, local_path, created, updated) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (pid, client["id"], pl["owner_repo"], x["name"], x["visibility"],
                                                                 int(x["write"]), pl["local_path"], now, now))
            rec = self.get(pid)
        steps = {k: rec["steps"].get(k) or {"state": "to do"} for k in STEPS}
        self._save(rec["id"], state="running", steps=steps)
        for step in STEPS:
            if steps[step].get("state") == "done":
                continue
            try:
                steps[step] = {"state": "done", "at": time.time(), **(getattr(self, "_step_" + step)(rec, x, client) or {})}
            except Exception as e:   # the step is said, the next call starts again from it
                steps[step] = {"state": "failed", "at": time.time(), "detail": str(e)[:300],
                               "action": "call provision_repo again with the same name once this is fixed"}
                self._save(rec["id"], state="partial", steps=steps)
                return {**self._view(self.get(rec["id"])), "error": f"stopped at « {step} »: {str(e)[:300]}"}
            self._save(rec["id"], steps=steps)
            rec = self.get(rec["id"])
        self._save(rec["id"], state="done")
        return self._view(self.get(rec["id"]))

    def _view(self, rec: dict) -> dict:
        out = {k: rec[k] for k in ("id", "owner_repo", "name", "visibility", "write", "local_path", "repo_id", "state", "steps")}
        out["provision"] = out.pop("id")
        if rec["repo_id"]:
            try:
                r = self.s.repos.get(rec["repo_id"], fresh=False)
                out["repo"] = {"id": r["id"], "status": r["status"], "url": r["url"], "fingerprint": r["fingerprint"]}
            except KeyError:
                out["repo"] = None
        return out

    def _step_create(self, rec, x, client):
        info = self.s.github.repo_info(rec["owner_repo"])
        if info["exists"]:   # made before an interruption (the plan let only this record's own, empty one through)
            return {"detail": f"{rec['owner_repo']} found on GitHub ({info['visibility']}): taken up again"}
        made = self.s.github.create_repo(rec["name"], rec["visibility"], x["description"])
        if made["owner_repo"].lower() != rec["owner_repo"].lower():
            raise ValueError(f"gh made {made['owner_repo']}, not {rec['owner_repo']}: the owner checks it")
        return {"detail": f"{made['owner_repo']} made, {rec['visibility']}"}

    def _step_folder(self, rec, x, client):
        path = rec["local_path"]
        root = os.path.dirname(path)
        if root not in self.policy()["roots"] or os.path.realpath(root) != root:
            raise ValueError("its root is no longer one of the owner's roots")
        if os.path.islink(path):
            raise ValueError(f"{path} became a link")
        if not os.path.isdir(path):
            os.mkdir(path, 0o755)
        elif os.listdir(path) and not os.path.isdir(os.path.join(path, ".git")):
            raise ValueError(f"{path} is no longer empty")
        return {"detail": path}

    def _step_connect(self, rec, x, client):
        if rec["repo_id"]:
            try:
                self.s.repos.get(rec["repo_id"], fresh=False)
                return {"detail": "its connection is there: its key is kept"}
            except KeyError:
                pass
        r = self.s.repos.add(self.remote_url(rec["owner_repo"]), rec["local_path"], rec["name"])
        self._save(rec["id"], repo_id=r["id"])
        return {"detail": f"connected with its own {r['key_type']} key ({r['fingerprint']})"}

    def _step_host_key(self, rec, x, client):
        published = self.s.github.ssh_host_keys()
        if not published:
            raise ValueError("GitHub published no host key")
        state, detail = self.host_key_state(published)
        if state == "mismatch":
            raise ValueError(detail)
        if state == "absent":
            self._add_host_keys(published)
            return {"detail": f"{len(published)} host keys GitHub publishes added to Agent Manager's known_hosts"}
        return {"detail": detail}

    def _step_deploy_key(self, rec, x, client):
        rid = self.get(rec["id"])["repo_id"]
        pub = self.s.repos.key_path(rid) + ".pub"
        got = self.s.github.add_deploy_key(rec["owner_repo"], pub, f"Agent Manager GD · {rec['name']}", rec["write"])
        if not got.get("found"):
            raise ValueError("GitHub does not list the key: " + (got.get("error") or "not found"))
        if bool(got.get("write")) != rec["write"]:
            raise ValueError(f"the key on GitHub {'may' if got.get('write') else 'may not'} push, "
                             f"and {'write' if rec['write'] else 'read-only'} was asked: the owner checks it")
        return {"detail": "its public key added as its deploy key" + (", write access" if rec["write"] else ", read only")}

    def _step_clone(self, rec, x, client):
        rid = self.get(rec["id"])["repo_id"]
        path = rec["local_path"]
        env = {**os.environ, "GIT_SSH_COMMAND": self.s.repos.ssh_command(rid).replace("StrictHostKeyChecking=accept-new",
                                                                                     "StrictHostKeyChecking=yes"),
               "GIT_TERMINAL_PROMPT": "0"}
        if not os.path.isdir(os.path.join(path, ".git")):
            out = subprocess.run(["git", "clone", "--", self.s.repos.get(rid, fresh=False)["url"], path],
                                 capture_output=True, text=True, timeout=600, env=env)
            if out.returncode != 0:
                raise ValueError("clone failed: " + out.stderr.strip()[-300:])
        return self.sync_state(path)

    @staticmethod
    def sync_state(path: str) -> dict:
        """The clone as it is: a branch with commits, or empty (no commit: HEAD names a branch that does not exist
        yet, its first push makes it). Nothing assumes a branch."""
        def git(*a):
            o = subprocess.run(["git", "-C", path, *a], capture_output=True, text=True, timeout=30)
            return o.returncode, o.stdout.strip()
        rc, head = git("symbolic-ref", "--quiet", "--short", "HEAD")
        has = git("rev-parse", "--verify", "--quiet", "HEAD")[0] == 0
        rc2, origin = git("remote", "get-url", "origin")
        return {"empty": not has, "branch": head if rc == 0 and has else "", "unborn": head if rc == 0 and not has else "",
                "origin": origin if rc2 == 0 else "",
                "detail": ("empty: no branch yet, its first push makes « %s »" % head) if not has else f"on {head}"}

    def _step_check(self, rec, x, client):
        rid = self.get(rec["id"])["repo_id"]
        r = self.s.repos.check(rid)
        if r["status"] != "connected":
            raise ValueError(r.get("message") or "the key does not reach the repository yet")
        return {"detail": "git reaches it with its own key"}

    def _step_give(self, rec, x, client):
        rid = self.get(rec["id"])["repo_id"]
        cur = self.s.mcp_clients.get(client["id"])
        if rid not in cur["repos"]:   # the repository it made, and only it: its level, cap and profile stay
            self.s.mcp_clients.set(client["id"], repos=cur["repos"] + [rid])
        trusted = self.s.trust.add_provisioned(rid, client["id"])   # Loop 55: only if the owner's policy says so
        return {"detail": "ticked for " + cur["name"] + ": start_session may use it (repo " + rid + ")"
                + ("; Claude Code will trust its folder (the owner's policy for provisioned repositories)" if trusted else "")}
