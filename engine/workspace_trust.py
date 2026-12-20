"""Loop 55: Claude Code's workspace trust, for the repositories the owner names, and never a pretence when it is missing.

What Claude Code does (checked 2026-12-05 with Claude Code 2.1.337 and its documentation):
- In an interactive session it asks « Accessing workspace: <folder> … Yes, I trust this folder » the first time it is
  started in a folder that is not trusted; the default answer is « No, exit ». Nothing runs until it is answered.
- Trust is kept in its own configuration file (~/.claude.json, or $CLAUDE_CONFIG_DIR/.claude.json) as
  projects["<repository root>"].hasTrustDialogAccepted. Its documentation (code.claude.com/docs/en/permissions, « What
  runs before you trust a folder ») says to trust a folder by hand by setting that key, where <path> is the repository
  root. In a repository the trust is keyed on the git root and covers its subfolders; a worktree uses its main
  checkout's root (both verified here with a disposable repository: no question in either once the root was trusted).
- No command-line flag trusts a folder for an interactive session (-p skips the question, which is no answer for an
  interactive session; --dangerously-skip-permissions is something else and is never used here).

So, what this module does, and only that:
- The owner's policy (off by default): the connected repositories the owner ticks, and optionally the repositories
  provisioned for a client in the owner's roots. Nothing else: no folder, no parent, no « all ».
- Before a Claude Code session starts in such a repository (its folder, a subfolder or one of its worktrees), the
  repository's main checkout is checked (a real folder, no link anywhere on its path, owned by the user, the top of a
  git repository whose .git is a folder, not a home or a root) and that one key is set in Claude Code's file,
  everything else in the file left as it was: read, change one key, write a new file beside it, replace it at once,
  read it back. The folder is checked again after the write (same device, same inode): if it changed, the key is put
  back as it was and the launch is told so.
- Every decision is written to an audit log (no secret: a path, a repository id, a session id, a result).
- When the folder is not covered (no policy, refused check), the session starts as before and its question is
  detected: the session is « awaiting_trust », never « working », until the owner answers (in its terminal, or with
  the app's Approve, which answers only that question, for that folder, after reading it on the screen).
"""
from __future__ import annotations

import errno
import json
import os
import re
import stat
import subprocess
import threading
import time

from . import safegit

POLICY_KEY = "workspace_trust_policy"
DEFAULT_POLICY = {"repos": [], "provisioned": False}

# The question as Claude Code 2.1.337 shows it (and the older wording), read on the session's screen
TRUST_PROMPT = re.compile(r"Yes, I trust this folder|Do you trust the files in this folder|Accessing workspace:")
SELECTED_YES = re.compile(r"^\s*(?:❯|>)\s*(?:\d\.\s*)?Yes, I trust this folder", re.M)
SELECTED_NO = re.compile(r"^\s*(?:❯|>)\s*(?:\d\.\s*)?No, exit", re.M)


def config_path() -> str:
    """Claude Code's own configuration file. AGMGD_CLAUDE_CONFIG (tests) wins; then CLAUDE_CONFIG_DIR; then ~."""
    forced = os.environ.get("AGMGD_CLAUDE_CONFIG", "")
    if forced:
        return forced
    d = os.environ.get("CLAUDE_CONFIG_DIR", "")
    return os.path.join(d, ".claude.json") if d else os.path.join(os.path.expanduser("~"), ".claude.json")


def prompt_folder(screen: str) -> str:
    """The folder Claude Code's trust question names, or "" when the screen shows no such question."""
    if not TRUST_PROMPT.search(screen or ""):
        return ""
    lines = [ln.strip() for ln in (screen or "").splitlines()]
    for i, ln in enumerate(lines):
        if ln.startswith("Accessing workspace:"):
            rest = ln[len("Accessing workspace:"):].strip()
            if rest:
                return rest
            for nxt in lines[i + 1:i + 4]:
                if nxt.startswith("/"):
                    return nxt
    return "?"


def _loose_mount(path: str) -> bool:
    """A Windows drive seen from WSL (9p/drvfs): its mode bits say 777 whatever Windows' rights are."""
    best, kind = "", ""
    try:
        with open("/proc/mounts", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3:
                    mnt = parts[1].replace("\\040", " ")
                    if (path == mnt or path.startswith(mnt.rstrip("/") + "/")) and len(mnt) > len(best):
                        best, kind = mnt, parts[2]
    except OSError:
        return False
    return kind in ("9p", "drvfs", "v9fs")


def check_root(path: str) -> dict:
    """The main checkout of a repository, checked as a trust target. Returns {"path", "dev", "ino", "notes"}; raises
    ValueError with the reason when it is refused."""
    if not path or not os.path.isabs(path):
        raise ValueError("not an absolute path")
    norm = os.path.normpath(path)
    if norm != path.rstrip("/") and path != "/":
        raise ValueError("not a canonical path (dots or doubled slashes)")
    real = os.path.realpath(path)
    if real != norm:
        raise ValueError(f"the path goes through a link (it leads to {real})")
    home = os.path.realpath(os.path.expanduser("~"))
    if norm in ("/", home) or norm.count("/") < 2 or re.fullmatch(r"/mnt/[A-Za-z]", norm):
        raise ValueError("a home folder or a root is never trusted")
    if home.startswith(norm + "/"):
        raise ValueError("a folder that holds the home folder is never trusted")
    # every folder on the way, from the top: a real folder (no link), and not writable by others unless sticky
    notes = []
    cur = ""
    for part in norm.split("/")[1:]:
        cur += "/" + part
        st = os.lstat(cur)
        if stat.S_ISLNK(st.st_mode):
            raise ValueError(f"{cur} is a link")
        if not stat.S_ISDIR(st.st_mode):
            raise ValueError(f"{cur} is not a folder")
        if st.st_mode & stat.S_IWOTH and not st.st_mode & stat.S_ISVTX and cur != norm and not _loose_mount(cur):
            raise ValueError(f"{cur} can be changed by any user")
    st = os.lstat(norm)
    if st.st_uid != os.getuid():
        raise ValueError("the folder is not owned by this user")
    if st.st_mode & stat.S_IWOTH and not _loose_mount(norm):
        raise ValueError("the folder can be changed by any user")
    if _loose_mount(norm):
        notes.append("on a Windows drive: its rights are Windows' own, not checked here")
    g = os.lstat(os.path.join(norm, ".git")) if os.path.lexists(os.path.join(norm, ".git")) else None
    if g is None or stat.S_ISLNK(g.st_mode) or not stat.S_ISDIR(g.st_mode):
        raise ValueError("not the main checkout of a git repository (its .git is not a folder)")
    out = safegit.run(norm, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir", timeout=20,
                      filters=False)
    lines = out.stdout.strip().splitlines()
    if out.returncode != 0 or len(lines) != 2:
        raise ValueError("git does not read it as a repository")
    if os.path.realpath(lines[0]) != norm or os.path.realpath(lines[1]) != os.path.join(norm, ".git"):
        raise ValueError("it is not the top of its own repository")
    return {"path": norm, "dev": st.st_dev, "ino": st.st_ino, "notes": notes}


def registered_worktrees(root: str) -> set[str]:
    """The worktrees the repository itself lists (git worktree list), each by its real path."""
    out = safegit.run(root, "worktree", "list", "--porcelain", timeout=20, filters=False)
    return {os.path.realpath(line[9:]) for line in out.stdout.splitlines() if line.startswith("worktree ")} \
        if out.returncode == 0 else set()


def same_folder(target: dict) -> bool:
    """The folder is still the one checked (no swap for a link or another folder since)."""
    try:
        st = os.lstat(target["path"])
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_dev == target["dev"] and st.st_ino == target["ino"] \
        and os.path.realpath(target["path"]) == target["path"]


class ConfigBusy(Exception):
    pass


class ClaudeConfig:
    """Claude Code's file, changed one key at a time without losing what Claude Code writes meanwhile."""
    LOCK_STALE_S = 10.0
    TRIES = 6

    def __init__(self, path: str | None = None):
        self.path = path or config_path()
        self._mutex = threading.Lock()

    def _read(self) -> tuple[dict, os.stat_result]:
        with open(self.path, "rb") as f:
            st = os.fstat(f.fileno())
            raw = f.read()
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Claude Code's configuration is not a JSON object")
        return data, st

    def trusted(self, folder: str) -> bool:
        try:
            data, _ = self._read()
        except (OSError, ValueError):
            return False
        p = (data.get("projects") or {}).get(folder)
        return bool(isinstance(p, dict) and p.get("hasTrustDialogAccepted") is True)

    def _lock(self) -> str:
        """The lock folder beside the file (the mkdir convention of proper-lockfile): taken, or waited for."""
        lock = self.path + ".lock"
        end = time.monotonic() + 5.0
        while True:
            try:
                os.mkdir(lock)
                return lock
            except FileExistsError:
                try:
                    if time.time() - os.stat(lock).st_mtime > self.LOCK_STALE_S:
                        os.rmdir(lock)   # left by a process that ended
                        continue
                except OSError:
                    continue
                if time.monotonic() > end:
                    raise ConfigBusy("Claude Code's configuration stays locked")
                time.sleep(0.05)

    def set_trust(self, folder: str, value: bool | None) -> dict:
        """projects[folder].hasTrustDialogAccepted = value (None: the key removed, as before). Returns {"changed",
        "before"}. Never writes a file it could not read; never creates the file."""
        with self._mutex:
            lock = self._lock()
            try:
                for _ in range(self.TRIES):
                    data, st = self._read()
                    projects = data.setdefault("projects", {})
                    if not isinstance(projects, dict):
                        raise ValueError("Claude Code's configuration has no projects table")
                    entry = projects.get(folder)
                    before = entry.get("hasTrustDialogAccepted") if isinstance(entry, dict) else None
                    if before is value or (value is None and not isinstance(entry, dict)):
                        return {"changed": False, "before": before}
                    if value is None:
                        entry.pop("hasTrustDialogAccepted", None)
                    else:
                        if not isinstance(entry, dict):
                            entry = projects[folder] = {}
                        entry["hasTrustDialogAccepted"] = value
                    body = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
                    tmp = f"{self.path}.agmgd.{os.getpid()}.{threading.get_ident()}.tmp"
                    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, stat.S_IMODE(st.st_mode) or 0o600)
                    try:
                        with os.fdopen(fd, "wb") as f:
                            f.write(body)
                            f.flush()
                            os.fsync(f.fileno())
                        now = os.stat(self.path)
                        if (now.st_ino, now.st_size, now.st_mtime_ns) != (st.st_ino, st.st_size, st.st_mtime_ns):
                            os.unlink(tmp)   # Claude Code wrote it meanwhile: read again
                            time.sleep(0.05)
                            continue
                        os.replace(tmp, self.path)
                    except BaseException:
                        try:
                            os.unlink(tmp)
                        except OSError:
                            pass
                        raise
                    return {"changed": True, "before": before}
                raise ConfigBusy("Claude Code's configuration kept changing while it was written")
            finally:
                try:
                    os.rmdir(lock)
                except OSError:
                    pass


class WorkspaceTrust:
    """The owner's policy, the pre-trust before a launch, the audit log, and the owner's explicit answer."""

    def __init__(self, sessions, config: ClaudeConfig | None = None):
        self.s = sessions
        self.config = config or ClaudeConfig()
        self.audit_path = os.path.join(sessions.home, "audit", "workspace-trust.jsonl")
        self.last: dict[str, dict] = {}   # per session: what was decided at its launch
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- the owner's policy
    def policy(self) -> dict:
        try:
            p = json.loads(self.s.store.setting(POLICY_KEY, "") or "{}")
        except ValueError:
            p = {}
        out = {**DEFAULT_POLICY, **{k: v for k, v in p.items() if k in DEFAULT_POLICY}}
        known = {r["id"] for r in self.s.repos.all()}
        out["repos"] = [r for r in out["repos"] if r in known]   # a disconnected repository is no longer trusted
        return out

    def set_policy(self, p: dict) -> dict:
        """The owner's only (the engine's token, the app). repos: ids of connected repositories; provisioned: bool."""
        if not isinstance(p, dict) or any(k not in DEFAULT_POLICY for k in p):
            raise ValueError("policy: repos, provisioned")
        out = {**self.policy(), **p}
        known = {r["id"] for r in self.s.repos.all()}
        if not isinstance(out["repos"], list) or not all(isinstance(r, str) and r in known for r in out["repos"]):
            raise ValueError("policy repos: ids of connected repositories")
        if not isinstance(out["provisioned"], bool):
            raise ValueError("policy provisioned: true or false")
        out["repos"] = list(dict.fromkeys(out["repos"]))
        old = self.policy()
        self.s.store.set_setting(POLICY_KEY, json.dumps(out))
        self.audit({"event": "policy", "by": "owner", "repos": out["repos"], "provisioned": out["provisioned"],
                    "was": old})
        return out

    def add_provisioned(self, rid: str, client: str = "") -> bool:
        """A repository provisioned for a client: trusted only when the owner's policy says so."""
        pol = self.policy()
        if not pol["provisioned"] or rid in pol["repos"]:
            return False
        pol["repos"].append(rid)
        self.s.store.set_setting(POLICY_KEY, json.dumps(pol))
        self.audit({"event": "policy", "by": "provisioning", "repo": rid, "client": client,
                    "detail": "provisioned in the owner's root; the owner's policy trusts provisioned repositories"})
        return True

    # ---------------------------------------------------------------- audit
    def audit(self, entry: dict) -> None:
        line = json.dumps({"time": time.time(), **entry}, ensure_ascii=False)
        with self._lock:
            os.makedirs(os.path.dirname(self.audit_path), mode=0o700, exist_ok=True)
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def history(self, sid: str = "", limit: int = 50) -> list[dict]:
        try:
            with open(self.audit_path, encoding="utf-8") as f:
                rows = [json.loads(x) for x in f if x.strip()]
        except (OSError, ValueError):
            return []
        if sid:
            rows = [r for r in rows if r.get("session") == sid]
        return rows[-limit:]

    # ---------------------------------------------------------------- before a launch
    def covering_repo(self, cwd: str, repo_id: str) -> dict | None:
        """The connected repository whose main checkout covers this folder (itself, a subfolder, a worktree of it)."""
        if not repo_id:
            repo_id = self.s.repos.owner_of(cwd)
        if not repo_id:
            return None
        try:
            r = self.s.repos.get(repo_id, fresh=False)
        except KeyError:
            return None
        return r if r.get("local_path") else None

    def prepare(self, sid: str, cwd: str, repo_id: str = "", tool: str = "claude") -> dict:
        """Called before a session's terminal starts. Never raises: a refusal only means its question will be asked."""
        try:
            out = self._prepare(cwd, repo_id, tool)
        except Exception as e:   # a launch never fails because of this: the question will simply be asked
            out = {"state": "refused", "detail": f"not checked: {type(e).__name__}"}
        out["session"] = sid
        self.last[sid] = out
        if out["state"] != "not_claude":
            try:
                self.audit({"event": "launch", "session": sid, **{k: v for k, v in out.items() if k != "session"}})
            except OSError:
                pass
        return out

    def _prepare(self, cwd: str, repo_id: str, tool: str) -> dict:
        if tool != "claude":
            return {"state": "not_claude"}
        r = self.covering_repo(cwd, repo_id)
        rid = (r or {}).get("id", repo_id or "")
        if r is None:
            return {"state": "not_covered", "repo": rid, "detail": "not in a connected repository: Claude Code asks if it does not trust the folder"}
        if rid not in self.policy()["repos"]:
            return {"state": "not_covered", "repo": rid, "detail": "the owner has not ticked this repository for Claude Code's trust"}
        try:
            target = check_root(os.path.normpath(r["local_path"]))
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return {"state": "refused", "repo": rid, "detail": str(e)}
        # the session's folder must be inside that checkout or be one of its worktrees
        real_cwd = os.path.realpath(cwd)
        inside = real_cwd == target["path"] or real_cwd.startswith(target["path"] + "/")
        if not inside:
            rc = safegit.run(real_cwd, "rev-parse", "--path-format=absolute", "--git-common-dir", timeout=20, filters=False)
            inside = rc.returncode == 0 and os.path.realpath(rc.stdout.strip()) == os.path.join(target["path"], ".git") \
                and real_cwd in registered_worktrees(target["path"])   # a .git file elsewhere cannot claim to be one
        if not inside:
            return {"state": "refused", "repo": rid, "path": target["path"],
                    "detail": "the session's folder is neither inside the repository nor one of its worktrees"}
        try:
            if self.config.trusted(target["path"]):
                if not same_folder(target):
                    return {"state": "refused", "repo": rid, "path": target["path"], "detail": "the folder changed while it was checked"}
                return {"state": "trusted", "repo": rid, "path": target["path"], "detail": "already trusted in Claude Code",
                        "notes": target["notes"]}
            done = self.config.set_trust(target["path"], True)
        except FileNotFoundError:
            return {"state": "refused", "repo": rid, "path": target["path"],
                    "detail": "Claude Code's configuration file does not exist yet (start Claude Code once)"}
        except (OSError, ValueError, ConfigBusy) as e:
            return {"state": "refused", "repo": rid, "path": target["path"], "detail": f"not written: {e}"}
        if not same_folder(target) or not self.config.trusted(target["path"]):
            try:   # the folder was swapped meanwhile (or the key did not hold): put the key back as it was
                self.config.set_trust(target["path"], done["before"])
            except (OSError, ValueError, ConfigBusy):
                pass
            return {"state": "refused", "repo": rid, "path": target["path"],
                    "detail": "the folder changed during the write, or the key did not hold: put back as it was"}
        return {"state": "pre_trusted", "repo": rid, "path": target["path"],
                "detail": "trusted in Claude Code's configuration by the owner's policy", "notes": target["notes"]}

    # ---------------------------------------------------------------- after a launch
    def screen_state(self, screen: str) -> dict:
        folder = prompt_folder(screen)
        return {"asking": bool(folder), "folder": folder}

    def approve(self, sid: str, screen_reader, send_keys, cwd: str) -> dict:
        """The owner's explicit answer, from the app: only when the screen shows the question for this session's
        folder. Moves to « Yes, I trust this folder », reads the screen again, and confirms only then."""
        folder = prompt_folder(screen_reader())
        if not folder:
            raise ValueError("this session is not asking to trust its folder")
        real = os.path.realpath(cwd)
        if folder != cwd and folder != real:
            self.audit({"event": "approve", "session": sid, "result": "refused", "asked": folder, "cwd": real})
            raise ValueError(f"the question names {folder}, not this session's folder")
        for _ in range(3):
            screen = screen_reader()
            if SELECTED_YES.search(screen):
                break
            send_keys("Down")
            time.sleep(0.3)
        else:
            raise ValueError("could not select « Yes, I trust this folder »")
        if prompt_folder(screen_reader()) != folder:
            raise ValueError("the question changed: nothing confirmed")
        send_keys("Enter")
        self.audit({"event": "approve", "session": sid, "result": "answered", "path": real, "by": "owner"})
        return {"approved": True, "folder": folder}
