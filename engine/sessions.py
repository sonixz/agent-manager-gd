"""Sessions: a record (store) plus a tmux session named am_<id>. tmux is the truth for what is alive."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import uuid
import subprocess
import shutil
from functools import wraps

from .store import Store
from .tmux import CONF, PREFIX, Tmux

# What each tool runs. The user's own installed CLI, with their own login and config: never a token of ours.
TOOLS = {
    "claude": {"label": "Claude Code", "command": ["claude"]},
    "codex": {"label": "Codex", "command": ["codex"]},
    "shell": {"label": "Shell", "command": []},
    # Loop 56: a governed terminal, started only by a client the owner allows (engine/terminal.py): never a shell
    "terminal": {"label": "Terminal (governed)", "command": []},
}
NAME_OK = re.compile(r"^[^\x00-\x1f]{1,60}$")
WIN_PATH = re.compile(r"^([A-Za-z]):[\\/](.*)$")
WSL_UNC = re.compile(r"^[\\/]{2}wsl(?:\.localhost|\$)[\\/][^\\/]+(?:[\\/](.*))?$", re.I)  # \\wsl.localhost\Ubuntu\home\x


def host_path(path: str) -> str:
    """A Windows path (C:\\git\\x) as WSL sees it (/mnt/c/git/x); other paths unchanged."""
    m = WIN_PATH.match(path or "")
    if m and os.path.isdir("/mnt/" + m.group(1).lower()):
        return "/mnt/" + m.group(1).lower() + "/" + m.group(2).replace("\\", "/")
    u = WSL_UNC.match(path or "")  # a WSL folder picked from Windows: the same folder inside WSL
    if u:
        return "/" + (u.group(1) or "").replace("\\", "/").rstrip("/")
    return path


HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hook.py")
AGENTS_MCP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp_agents.py")
SANDBOX_ATTACH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sandbox_attach.py")
SECRET_LAUNCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secret_launch.py")
TICKET_LIFE = 90.0   # seconds a session's ticket for its secrets stays good (its program starts within it)
CLAUDE_EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Notification", "Stop",
                 "SubagentStop", "PreCompact", "SessionEnd"]
SHELLS = {"bash", "zsh", "fish", "sh", "dash", "pwsh", "nu"}
APPROVAL_HINTS = re.compile(r"(allow|approve|run this command|would you like to|do you want to)", re.I)
ACTIVE_SECONDS = 2.5
CLAUDE_BUSY = re.compile(r"esc to interrupt", re.I)   # what Claude Code shows while it works
STALE_WORKING_SECONDS = 15

# Loop 25: the orchestrator. Sessions started by agents are capped: how many run at once under one root session, and
# how deep the tree goes (the orchestrator, its sessions, their helpers). Pushing and merging stay the owner's.
MAX_RUNNING_CHILDREN = 4
MAX_DEPTH = 2
GIT_PUSH_RULES = ["Bash(git push)", "Bash(git push *)"]
GIT_MERGE_RULES = ["Bash(git merge *)", "Bash(git rebase *)"]
OWNER_ONLY_GIT = GIT_PUSH_RULES + GIT_MERGE_RULES
ORCH_NOTE = (
    "You are the orchestrator of Agent Manager GD: you plan, delegate, follow up and check; you rarely code yourself. "
    "Your agent-manager MCP tools: list_repos, list_experts, list_sessions, start_session (repo, worktree, level, model, "
    "document, expert), "
    "send_to_session, wait_for_session, read_screen, ask_owner, finish_session. How you work: "
    "1. Orient: the Second Brain (project cards, open questions, recent decisions) if you have it, then list_repos and "
    "list_sessions. "
    "2. Before starting anything, propose a short plan to the owner: the tasks, the repository, the tool and model for "
    "each and why; then call ask_owner with it and stop until the owner's answer arrives in your terminal. "
    "3. Delegate each task to its own session with start_session, in a worktree (worktree: true) on the right "
    "repository, with a precise brief and how to check it. At most {max_children} of your sessions run at once; they "
    "cannot start sessions of their own beyond one level. "
    "4. Follow them with wait_for_session and read_screen; send corrections with send_to_session. Their permission "
    "requests go to the owner, not to you. "
    "5. When a task is done, check it (tests, the diff), then call finish_session: the owner reviews and merges. You and "
    "your sessions never push nor merge (it is refused). "
    "6. Report briefly to the owner, and record the plan, your routing choices and a journal in the Second Brain. "
    "Experts: list_experts shows agents that know a trade (their skills, the secrets they need); give a task that "
    "matches one to start_session with expert: its name. "
    "Routing: call routing_rules first and follow the owner's rules to choose each task's tool and model; say why when "
    "you depart from them. After the owner's OK, write the plan with set_plan (each task: title, repo, tool, model, "
    "why) and keep it current with update_task (running with its session id, review, done). Check usage before "
    "starting sessions: when today's token budget is spent, sessions cannot be started.")

# Loop 24: permission levels, from the fewest rights to the most. Claude Code and Codex flags of this launch only.
LEVELS = ["ask", "edits", "auto", "full"]
# Loop 52: the launch options a start_session may ask for by name, and require (refused rather than lowered).
# loop0 is the server of ⌁ MCP named loop0 (the name the loop0 expert uses too).
LAUNCH_OPTIONS = ("remote", "brain", "document", "loop0")
LOOP0 = "loop0"
# « config » (Loop 27): Agent Manager passes no level option, so the owner's own Claude Code or Codex settings decide;
# only for a session the owner starts (an agent's child gets a known level)
OWNER_LEVELS = LEVELS + ["config"]
LEVEL_FLAGS = {
    "claude": {"ask": ["--permission-mode", "default"], "edits": ["--permission-mode", "acceptEdits"],
               "auto": ["--permission-mode", "auto"], "full": ["--dangerously-skip-permissions"], "config": []},
    "codex": {"ask": ["-a", "on-request", "-s", "workspace-write"], "edits": ["-a", "never", "-s", "workspace-write"],
              "auto": ["-a", "never", "-s", "workspace-write"], "full": ["--dangerously-bypass-approvals-and-sandbox"],
              "config": []},
}
APPLY_WHEN = ("now", "turn", "next")
# Loop 29: file access, from the least to the most restricted. Claude Code's own keys do it (v2.1.314+): its file tools
# refuse reads and writes outside its working directories; « readonly » also refuses edits inside. Shell commands are not
# covered (only an OS sandbox does that, Loop 30). Codex: readonly is its own read-only sandbox.
ACCESS = ["open", "contained", "readonly"]   # restart at once, at the end of its turn, or at its next start


def level_rank(level: str) -> int:
    """For caps: « config » counts as « auto » (what Claude Code does by default)."""
    return LEVELS.index(level if level in LEVELS else "auto")

WRAPUP_PROMPT = (
    "Agent Manager GD is closing this session. Please write a short summary of it in Markdown to the file {path} "
    "with these sections: ## What was done, ## Decisions (and why), ## Files touched, ## What is left, "
    "## How to continue. Be concrete (names, paths, commands), at most about 300 words. "
    "{brain}Then answer only: summary written.")
BRAIN_HINT = ("If the second-brain MCP tools are available, also propose it with propose_item (title: "
              "\"Session summary · {name} · {date}\", the summary as its text) so the owner can approve it. ")
BRAIN_DOCUMENT_NOTE = (
    "Agent Manager: the owner asked you to document this session in their Second Brain, in real time, through the "
    "second-brain MCP tools. The Brain's archivist is the only door: you propose (propose_item), it files and links; "
    "never write project notes anywhere else. The repository holds the code; the Brain holds the project: vision, "
    "decisions, the owner's words, where things stand, what each session did. "
    "1. Orient first, before changing anything: call overview, search the Brain for this project (« {project} ») and "
    "read its project card, its latest session journal, its open questions and recent decisions, and the "
    "documentation guidelines note if there is one (follow it: it is the owner's method and wins over this summary). "
    "Check that context against the repository: compare the last commit the Brain knows with `git log` and say so "
    "if work is missing from the Brain. See what other agents are doing: their journals in the Brain, and live "
    "sessions with the agent-manager list_sessions tool. Then tell the user in two lines where the project stands. "
    "2. While you work, propose at milestones, not after every prompt: the owner's directives, wishes and refusals "
    "at once (close to their words, dated); each decision (context, choice, why, alternatives, who decided); a "
    "session journal entry at each commit or finished task (title « Session journal · {name} », with goal, done, "
    "decisions, commits, what is left, how to continue); a pitfall as soon as one bites. "
    "3. Before the session ends, complete the journal (how to continue) and propose an update to the project card. "
    "Ask for an update of the existing item rather than a duplicate; cite your sources (file, commit, date); mark "
    "each claim as established, a hypothesis or a wish. Never put source code, secrets, keys or tokens in the Brain. "
    "If the second-brain tools are missing, say so once and carry on with the work.")
BRIEF_PROMPT = ("Context from earlier sessions on this project, kept by Agent Manager GD: read {path} (the latest "
                "session summary){brain}. Then say in two lines what you understood and wait for instructions.")



def _epoch(iso) -> float:
    """The Brain's UTC times (2026-11-09T14:02:11.123Z) as seconds; 0 when missing or unreadable."""
    import datetime
    try:
        d = datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def _after(ours: tuple, hs: dict, margin: float = 0.0, hook_first: bool = False) -> bool:
    """Event order between something the engine did (ours: wall time, monotonic time) and the agent's last hook.
    hook_first=False: our action came after the hook; True: the hook came more than `margin` after our action.
    The monotonic clock is used when the hook wrote it (the wall clock can step back under WSL)."""
    if "mono" in hs:
        a, b = ours[1], float(hs["mono"])
    else:
        a, b = ours[0], float(hs.get("time", 0) or 0)
    return b > a + margin if hook_first else a > b


def one_start(fn):
    """Loop 64: one start or stop at a time for a session, whoever asks (Resume, Restart, restart_session,
    resume_session, Stop, Archive): the state is looked at and the terminal opened or closed under the same lock, so
    two calls never open or cut the same one, and a stop is never seen before its note is written."""
    @wraps(fn)
    def held(self, sid: str, *a, **kw):
        with self.start_lock(sid):
            return fn(self, sid, *a, **kw)
    return held


class Sessions:
    def __init__(self, store: Store, tmux: Tmux, home: str = "", brain=None):
        from .orchestra import Orchestra
        self.orchestra = Orchestra(home or os.path.dirname(os.path.dirname(store.path)))
        self._wrapping: dict = {}  # per engine (the class-level dict was shared by every instance in one process)
        self._pending_level: dict[str, bool] = {}  # session id -> a new level waits for the end of its turn (Loop 27)
        self._start_locks: dict[str, threading.RLock] = {}   # session id -> who starts it now (Loop 64)
        self._questions: dict[str, dict] = {}  # session id -> its pending question for the owner (ask_owner, finish_session)
        self._revived: dict[str, dict] = {}    # session id -> which session brought it back (restart_session), and when
        self._conv_seen: dict[tuple, float] = {}  # (session id, conversation) -> when « seen now » was last written
        self._once = threading.local()  # what list() looks up once for everybody, in the thread that runs it
        self._answered: dict[str, tuple] = {}  # session id -> (wall time, monotonic time) of your answer from the app  # session id -> when you answered it (Approve, Refuse, a reply) from the app
        self.store = store
        self.tmux = tmux
        self.brain = brain  # engine.brain.Brain or None (tests, or the Brain switched off)
        self.home = home or os.path.dirname(os.path.dirname(store.path))
        from .repos import Repos
        from .keys import Keys
        self.repos = Repos(store.path, self.home)
        from .experts import Experts
        self.experts = Experts(self.home)   # Loop 44: skills and the experts made of them
        from .machine_requests import Requests
        self.machine_requests = Requests(store.path)   # Loop 46: what agents ask for cloud machines
        from .gh import GitHub
        self.github = GitHub()   # Loop 42: the owner's own gh, under Repos; its token is never read
        from .provision import Provisioner
        self.provisioner = Provisioner(self)   # Loop 53: new repositories for clients, in the owner's roots
        from .workspace_trust import WorkspaceTrust
        self.trust = WorkspaceTrust(self)   # Loop 55: Claude Code's trust, for the repositories the owner ticks
        from .terminal import Terminals
        self.terminal = Terminals(self)        # Loop 56: governed terminals for clients the owner allows
        from .lifecycle import Lifecycle
        self.lifecycle = Lifecycle(self)       # Loop 57: close, restore, cleanup plan/apply, real last activity
        from .recovery import Recovery
        self.recovery = Recovery(self)         # Loop 64: resume_session, checked before and after
        from .credentials import Credentials
        self.credentials = Credentials(self)   # Loop 58: credentials by reference, configured vs verified, rotation
        from .tunnels import Tunnels
        self.tunnels = Tunnels(self)           # Loop 59: MCP Tunnel Manager through its own command line (owner only)
        self.keys_store = Keys(self.home)
        from .vault import Vault
        self.vault = Vault(self.home, self.keys_store)   # named secrets, given session by session (Loop 39)
        from .mcp_catalog import McpCatalog
        self.mcp = McpCatalog(store.path)   # Loop 49a: the owner's MCP servers, ticked session by session
        from .mcp_clients import McpClients
        self.mcp_clients = McpClients(store.path, self.home)   # Loop 50: clients from outside (ChatGPT), each with a level
        self._brain_seen = (0.0, {}, [], {"connected": False})   # Loop 52: the Brain's keys and proposals, kept 15 s
        self._known = (0.0, set())   # SHA-256 of the owner's secret values, to mask them in what a client reads
        self._tickets: dict[str, tuple[str, float]] = {}  # single-use tickets a session's launcher trades for its secrets
        self._tickets_lock = threading.Lock()
        from .sandboxes import Sandboxes
        self.sandboxes = Sandboxes(store.path, self.home, self.keys_store)

    def start_lock(self, sid: str):
        return self._start_locks.setdefault(sid, threading.RLock())

    # ---------------------------------------------------------------- launching
    def repo_note(self, rec: dict) -> str:
        """For a session on a connected repository: one paragraph added to the agent's instructions (this launch
        only, never written into the repository)."""
        if not rec.get("repo_id"):
            return ""
        try:
            r = self.repos.get(rec["repo_id"], fresh=False)
        except KeyError:
            return ""
        return (f"Agent Manager: this session works in the connected repository « {r['name']} » ({r['url']}). git already "
                "authenticates with that repository's own deploy key through the GIT_SSH_COMMAND environment variable: "
                "use plain git fetch, pull and push. To check access, run `git ls-remote origin` (a bare `ssh -T "
                "git@github.com` ignores GIT_SSH_COMMAND and shows another key). Never create SSH keys, never edit ~/.ssh "
                "and never look into Agent Manager's key folder. If a push is refused for write access, tell the user to "
                "tick « Allow write access » on the repository's deploy key.")

    def brain_note(self, rec: dict) -> str:
        """For a session asked to document itself in the Second Brain (and sharing it): how to orient in the Brain,
        what to propose and when. This launch only, never written into the repository."""
        rec = (self.store.get(rec["id"]) or rec) if rec.get("id") else rec   # the key is stored after the record
        if not (rec.get("brain_document") and rec.get("brain_client")):
            return ""
        project = self._repo_name(rec.get("repo_id", "")) or os.path.basename((rec.get("base_repo") or rec.get("cwd") or "").rstrip("/"))
        return BRAIN_DOCUMENT_NOTE.format(project=project or rec["name"], name=rec["name"])

    def remote_name(self, rec: dict) -> str:
        """The name Remote Control shows in claude.ai/code: « Group · Session »; without a group, a child is named after
        its parent (« Orchestrator · Task 1 »); otherwise the session's name alone."""
        parent = (self.store.get(rec["parent"]) or {}) if rec.get("parent") else {}
        prefix = rec.get("grp") or parent.get("name", "")
        return (f"{prefix} · {rec['name']}" if prefix else rec["name"])[:80]

    def level_for(self, level: str, grp: str = "", parent: str = "") -> str:
        """The level asked for, or the group's default, or « auto » (Claude Code's own default in its terminal);
        never more rights than the session that starts it (an agent's children stay at or below its level)."""
        if level and level not in OWNER_LEVELS:
            raise ValueError("level must be one of " + ", ".join(OWNER_LEVELS))
        if not level:
            level = next((g.get("level", "") for g in self.store.groups() if g["name"] == grp), "") or "auto"
        if parent:
            cap = self._cap(parent)
            if level == "config" or level_rank(level) > level_rank(cap):
                level = cap
        return level

    def _group_access(self, grp: str) -> str:
        return next((g.get("access", "") for g in self.store.groups() if g["name"] == grp), "") if grp else ""

    def permissions_overview(self) -> dict:
        """Loop 31: every agent with what it may do (the Agent Permissions view), and each group's defaults."""
        rows = []
        for d in self.list():
            if d["tool"] == "shell" or d.get("archived"):
                continue
            rows.append({k: d.get(k) for k in ("id", "name", "tool", "grp", "parent", "state", "activity", "level",
                                              "level_pending", "access", "extra_dirs", "os_sandbox", "git_rights", "role")})
        groups = [{"name": g["name"], "level": g.get("level", ""), "access": g.get("access", "")}
                  for g in self.store.groups() if g["name"]]
        return {"agents": rows, "groups": groups, "claude_sandbox": self.native_sandbox()}

    def access_for(self, access: str, parent: str = "") -> str:
        """The file access asked for (« open » by default); a child is never less restricted than its parent."""
        if access and access not in ACCESS:
            raise ValueError("access must be one of " + ", ".join(ACCESS))
        access = access or "open"
        if parent:
            floor = self.access_of(self.store.get(parent) or {})
            if ACCESS.index(access) < ACCESS.index(floor):
                access = floor
        return access

    def os_sandbox_for(self, wanted: bool, parent: str = "") -> bool:
        """Its own sandbox when asked, or when its parent has one (a child is never less contained)."""
        on = bool(wanted) or bool(parent and (self.store.get(parent) or {}).get("os_sandbox"))
        if on and not self.native_sandbox()["available"]:
            if wanted:
                raise ValueError("Claude Code's sandbox needs " + " and ".join(self.native_sandbox()["missing"]) +
                                 " (install: " + self.native_sandbox()["install"] + ")")
        return on

    def _cap(self, parent: str) -> str:
        """The most a child of `parent` may get: its level (« config » counts as « auto »)."""
        cap = (self.store.get(parent) or {}).get("level") or "auto"
        return cap if cap in LEVELS else "auto"

    def set_permissions(self, sid: str, level: str = "", git_push: bool | None = None, git_merge: bool | None = None,
                        when: str = "turn", access: str = "", extra_dirs: list | None = None,
                        os_sandbox: bool | None = None) -> dict:
        """Loop 27-28: the owner's permissions for one agent (from the app; no agent tool does this): its level, and
        its git rights (« Enable git push », « Enable git merge and rebase », Claude Code only: they lift the deny rules).
        Applied like a level, on the same conversation."""
        rec = self.store.get(sid)
        if not rec:
            raise ValueError("no such session")
        if os_sandbox is not None:
            self._set_os_sandbox(rec, os_sandbox)
            if not access and extra_dirs is None and git_push is None and git_merge is None and \
                    (not level or level == (rec.get("level") or "auto")):
                return {"id": sid, "level": rec.get("level") or "auto", "was": rec.get("level") or "auto",
                        "os_sandbox": os_sandbox, "applied": self._apply_level(sid, when), "lowered": [], "children": {}}
        if access or extra_dirs is not None:
            self._set_access(rec, access, extra_dirs)
            if git_push is None and git_merge is None and (not level or level == (rec.get("level") or "auto")):
                return {"id": sid, "level": rec.get("level") or "auto", "was": rec.get("level") or "auto",
                        "access": self.access_of(self.store.get(sid)), "applied": self._apply_level(sid, when),
                        "lowered": [], "children": {}}
        if git_push is None and git_merge is None:
            return self.set_level(sid, level or rec.get("level") or "auto", when)
        if rec["tool"] != "claude":
            raise ValueError("git rights are Claude Code deny rules; Codex and shells have none")
        before = self.git_rights(rec)
        self.store.update(sid, **{f"git_{k}": ("on" if v else "off") for k, v in (("push", git_push), ("merge", git_merge))
                                  if v is not None})
        after = self.git_rights(self.store.get(sid))
        self._log(sid, {"git": [{k: before[k] for k in ("push", "merge")}, {k: after[k] for k in ("push", "merge")}]})
        if level and level != (rec.get("level") or "auto"):
            return self.set_level(sid, level, when)   # restarts once, with both changes
        return {"id": sid, "level": rec.get("level") or "auto", "was": rec.get("level") or "auto", "git": after,
                "applied": self._apply_level(sid, when), "lowered": [], "children": {}}

    def _set_os_sandbox(self, rec: dict, on: bool) -> None:
        if rec["tool"] != "claude":
            raise ValueError("this sandbox is Claude Code's (Codex has its own)")
        if not on and rec.get("parent") and (self.store.get(rec["parent"]) or {}).get("os_sandbox"):
            raise ValueError("its parent is contained by the system: it stays contained too")
        self.os_sandbox_for(on)          # refuses when bubblewrap or socat is missing
        self.store.update(rec["id"], os_sandbox=int(on))
        if on:
            for d in self.descendants(rec["id"]):
                if not d.get("os_sandbox") and d["tool"] == "claude":
                    self.store.update(d["id"], os_sandbox=1)
                    self._apply_level(d["id"], "turn")
        self._log(rec["id"], {"os_sandbox": [bool(rec.get("os_sandbox")), on]})

    def _set_access(self, rec: dict, access: str, extra_dirs: list | None) -> None:
        """Loop 29: its file access and extra folders. Never less restricted than its parent; its children follow."""
        if rec["tool"] not in ("claude", "codex"):
            raise ValueError("a shell has no file access setting")
        sid, old = rec["id"], self.access_of(rec)
        new = self.access_for(access or old, rec.get("parent", ""))
        if access and new != access:
            raise ValueError(f"never less restricted than the session that started it ({new})")
        fields = {"access": new}
        if extra_dirs is not None:
            fields["extra_dirs"] = json.dumps(self._clean_dirs(extra_dirs))
        self.store.update(sid, **fields)
        for d in self.descendants(sid):
            if ACCESS.index(self.access_of(d)) < ACCESS.index(new):
                self.store.update(d["id"], access=new)
                self._apply_level(d["id"], "turn")
        self._log(sid, {"access": [old, new], **({"extra_dirs": json.loads(fields["extra_dirs"])} if "extra_dirs" in fields else {})})

    def set_level(self, sid: str, level: str, when: str = "turn") -> dict:
        """Loop 27: the owner changes an agent's permission level (from the app; no agent tool does this). A level is
        set at launch, so it applies when the session starts again on its own conversation (resume): now, at the end
        of its turn, or at its next start. Its children above the new level come down to it too."""
        rec = self.store.get(sid)
        if not rec:
            raise ValueError("no such session")
        if rec["tool"] not in ("claude", "codex"):
            raise ValueError("a shell has no permission level")
        if level not in OWNER_LEVELS:
            raise ValueError("level must be one of " + ", ".join(OWNER_LEVELS))
        if when not in APPLY_WHEN:
            raise ValueError("when must be one of " + ", ".join(APPLY_WHEN))
        if rec.get("parent"):
            cap = self._cap(rec["parent"])
            if level == "config":
                raise ValueError("« per my config » is for sessions you start; an agent's child gets a known level")
            if level_rank(level) > level_rank(cap):
                raise ValueError(f"never more than the session that started it ({cap})")
        old = rec.get("level") or "auto"
        self.store.update(sid, level=level)
        lowered = []
        for d in self.descendants(sid):
            if level_rank(d.get("level") or "auto") > level_rank(level) or d.get("level") == "config":
                self.store.update(d["id"], level=self._cap(d["parent"]))
                lowered.append(d["id"])
        self._log(sid, {"level": [old, level], "children_lowered": lowered})
        applied = {sid: self._apply_level(sid, when)}
        for c in lowered:
            applied[c] = self._apply_level(c, "turn" if when == "now" else when)
        return {"id": sid, "level": level, "was": old, "applied": applied[sid], "lowered": lowered, "children": applied}

    def _apply_level(self, sid: str, when: str) -> str:
        """« restarted », « at the end of its turn » or « at its next start »."""
        d = self.get(sid)
        if d["state"] != "running" or when == "next":
            self._pending_level.pop(sid, None)
            return "at its next start"
        if when == "turn" and d["activity"] in ("working", "approval", "wrapping"):
            self._pending_level[sid] = True
            return "at the end of its turn"
        self._pending_level.pop(sid, None)
        self.resume(sid)
        return "restarted"

    def _log(self, sid: str, change: dict) -> None:
        """Each change is kept in the session's folder (permissions.log, one JSON line each)."""
        folder = os.path.join(self.home, "sessions", sid)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "permissions.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), "by": "owner", **change}) + "\n")

    def level_log(self, sid: str) -> list[dict]:
        try:
            with open(os.path.join(self.home, "sessions", sid, "permissions.log"), encoding="utf-8") as f:
                return [json.loads(x) for x in f if x.strip()]
        except (OSError, ValueError):
            return []

    # ---------------------------------------------------------------- the session tree (Loop 25)
    def root_of(self, sid: str) -> str:
        seen = set()
        while sid and sid not in seen:
            seen.add(sid)
            parent = (self._rec(sid) or {}).get("parent", "")
            if not parent:
                return sid
            sid = parent
        return sid

    def depth_of(self, sid: str) -> int:
        d, seen = 0, set()
        while sid and sid not in seen:
            seen.add(sid)
            sid = (self.store.get(sid) or {}).get("parent", "")
            d += 1 if sid else 0
        return d

    def descendants(self, sid: str) -> list[dict]:
        out, todo = [], [sid]
        rows = self.store.all()
        while todo:
            cur = todo.pop()
            kids = [r for r in rows if r.get("parent") == cur]
            out += kids
            todo += [k["id"] for k in kids]
        return out

    def under_orchestrator(self, sid: str) -> bool:
        return (self._rec(self.root_of(sid)) or {}).get("role") == "orchestrator" if sid else False

    def check_caps(self, parent: str) -> None:
        """A session started by an agent: not deeper than MAX_DEPTH, not more than MAX_RUNNING_CHILDREN running at once
        under the same root session."""
        if self.depth_of(parent) + 1 > MAX_DEPTH:
            raise ValueError(f"too deep: sessions started by agents stop at {MAX_DEPTH} levels")
        live = self.tmux.sessions()
        running = [r for r in self.descendants(self.root_of(parent))
                   if (t := live.get(self.tmux_name(r["id"]))) is not None and not t.pane_dead]
        if self.under_orchestrator(parent):
            budget, used = self.orchestra.budget(), self.orchestrated_tokens_today()
            if budget and used >= budget:
                raise ValueError(f"today's token budget is spent ({used:,} of {budget:,} tokens): the owner can raise it")
        if len(running) >= MAX_RUNNING_CHILDREN:
            raise ValueError(f"already {len(running)} sessions running under this one (the limit is "
                             f"{MAX_RUNNING_CHILDREN}): wait for one to finish, or finish one")

    def orchestrated_tokens_today(self) -> int:
        """Tokens the orchestrator and every session under it used today (UTC day), from the agents' own logs."""
        o = next((r for r in self.store.all() if r.get("role") == "orchestrator"), None)
        if not o:
            return 0
        from . import usage
        from .orchestra import today
        ids = {o["id"]} | {r["id"] for r in self.descendants(o["id"])}
        total = 0
        for s in self.store.history():
            if s["id"] not in ids:
                continue
            for c in s.get("conversations", []):
                u = usage.conversation_usage(s["tool"], c["conversation"])
                if u:
                    total += usage.total(u["days"].get(today(), {}))
        return total

    # ---------------------------------------------------------------- the orchestrator (Loop 25)
    def orchestrator(self) -> dict | None:
        rec = next((r for r in self.store.all() if r.get("role") == "orchestrator"), None)
        return self.describe(rec) if rec else None

    def start_orchestrator(self, cwd: str = "~", level: str = "auto", model: str = "") -> dict:
        """The one orchestrator: started once, then resumed on its own conversation when it is not running."""
        cur = self.orchestrator()
        if cur and cur["state"] == "running":
            return cur
        if cur:
            if not cur.get("remote_control"):  # an orchestrator started before it had Remote Control gets it now
                self.store.update(cur["id"], remote_control=1)
            return self.resume(cur["id"]) if hasattr(self, "resume") else cur
        # Remote Control like the app's default: the owner follows and answers it from claude.ai/code or the Claude app
        return self.create("Orchestrator", "claude", cwd, "", brain=True, document=True, level=level or "auto",
                           model=model, role="orchestrator", remote=True)

    def stop_orchestrator(self) -> list[str]:
        """Stops the orchestrator and every session under it (they stay in the list, ended; nothing is deleted)."""
        cur = self.orchestrator()
        if not cur:
            return []
        stopped = []
        for r in [cur] + self.descendants(cur["id"]):
            try:
                self.tmux.kill(self.tmux_name(r["id"]))
                stopped.append(r["id"])
            except Exception:
                pass
        return stopped

    def ask_owner(self, sid: str, question: str, options: list | None = None) -> dict:
        """A question for the owner: the session shows « asks you something » with it until the owner replies, from the
        app (send) or in its terminal (its next prompt, seen by the UserPromptSubmit hook)."""
        q = " ".join(str(question).split())[:400]
        if not q:
            raise ValueError("an empty question")
        opts = [str(o)[:80] for o in (options or [])][:6]
        self._questions[sid] = {"question": q, "options": opts, "at": time.time(), "mono": time.monotonic()}
        return {"asked": True, "note": "the owner's answer will arrive as a message in your terminal; stop until then"}

    def ready_for_review(self, child: str, by: str, note: str = "") -> dict:
        """finish_session: a child's work is done; the owner reviews and merges it (never the agent)."""
        rec = self.store.get(child)
        if not rec or rec.get("parent") != by:
            raise ValueError("you may only finish sessions you started")
        what = f"ready for your review: {note.strip()[:200]}" if note.strip() else "ready for your review"
        how = " · Finish merges its branch" if rec.get("worktree") else ""
        self._questions[child] = {"question": what + how, "options": [], "at": time.time(), "review": True}
        return {"ok": True, "note": "the owner reviews and merges it; you do not push nor merge"}

    @staticmethod
    def extra_dirs(rec: dict) -> list[dict]:
        raw = rec.get("extra_dirs") or "[]"   # JSON in the store, already a list in a described session
        try:
            dirs = raw if isinstance(raw, list) else json.loads(raw)
        except ValueError:
            return []
        return [d for d in dirs if isinstance(d, dict) and d.get("path")]

    def _clean_dirs(self, dirs: list) -> list[dict]:
        """Extra folders: absolute, existing, never Agent Manager's own data; each read and write or read only."""
        out = []
        for d in dirs or []:
            path, write = (d.get("path", ""), bool(d.get("write", True))) if isinstance(d, dict) else (str(d), True)
            path = os.path.abspath(os.path.expanduser(str(path).strip()))
            if not str(path).strip() or not os.path.isdir(path):
                raise ValueError(f"not a folder: {path}")
            home = os.path.abspath(self.home)
            if path == home or path.startswith(home + os.sep) or home.startswith(path + os.sep):
                raise ValueError("Agent Manager's own data folder cannot be given to an agent")
            if path not in [x["path"] for x in out]:
                out.append({"path": path, "write": write})
        return out[:12]

    def access_of(self, rec: dict) -> str:
        return rec.get("access") if rec.get("access") in ACCESS else "open"

    @staticmethod
    def native_sandbox() -> dict:
        """Loop 30: can Claude Code's own sandbox run here? Linux and WSL2 need bubblewrap and socat (installed by the
        owner: they need administrator rights; Agent Manager never installs them)."""
        missing = [b for b in ("bwrap", "socat") if not shutil.which(b)]
        ok = sys.platform.startswith("linux") and not missing
        return {"available": ok, "missing": missing,
                "install": "" if ok else "sudo apt-get install " + " ".join({"bwrap": "bubblewrap"}.get(m, m) for m in missing)}

    def sandbox_settings(self, rec: dict) -> dict:
        """Claude Code's « sandbox » block for its shell commands: the operating system (bubblewrap) refuses what its
        file access says, scripts included. Never a silent fallback: if the sandbox cannot start, Claude Code stops
        (failIfUnavailable) and no command runs outside it (allowUnsandboxedCommands false)."""
        access, cwd = self.access_of(rec), os.path.abspath(os.path.expanduser(rec["cwd"]))
        dirs = self.extra_dirs(rec)
        fs: dict = {"denyRead": ["~/.ssh", "~/.aws", "~/.gnupg", "~/.config/gh", os.path.join(os.path.abspath(self.home), "keys"),
                                 os.path.join(os.path.abspath(self.home), "runtime"),
                                 os.path.join(os.path.abspath(self.home), "mcp-clients")]}
        if access in ("contained", "readonly"):
            fs["denyRead"].append("~/")   # its home is closed; its folder and extra folders are opened again below
            fs["allowRead"] = [cwd] + [d["path"] for d in dirs]
        if access == "readonly":
            fs["denyWrite"] = [cwd] + [d["path"] for d in dirs]
        else:
            ro = [d["path"] for d in dirs if not d["write"]]
            if ro:
                fs["denyWrite"] = ro
        return {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False, "filesystem": fs}

    def access_settings(self, rec: dict) -> dict:
        """The native permissions keys for its file access (merged into its per-launch settings)."""
        access, out, deny = self.access_of(rec), {}, []
        dirs = self.extra_dirs(rec)
        if dirs:
            out["additionalDirectories"] = [d["path"] for d in dirs]
            deny += [f"Edit(/{d['path']}/**)" for d in dirs if not d["write"]]
        if access in ("contained", "readonly"):
            out["blockReadsOutsideWorkingDirectories"] = True
            out["blockWritesOutsideWorkingDirectories"] = True
        if access == "readonly":
            deny.append(f"Edit(/{os.path.abspath(os.path.expanduser(rec['cwd']))}/**)")
            deny += [f"Edit(/{d['path']}/**)" for d in dirs if d["write"]]
        return {"keys": out, "deny": deny}

    def deny_rules(self, rec: dict | None = None) -> list[str]:
        """Paths no agent may read or change, at every level, « No permission » included (Claude Code applies deny
        rules in every mode). Its built-in file tools and the file commands it recognises in Bash are covered; a
        script that opens files itself is not (only an OS sandbox would stop that)."""
        paths = ["~/.ssh/**", "~/.aws/**", "~/.gnupg/**", "~/.config/gh/**", "**/.env", "**/.env.keys", "**/.env.local",
                 "/" + os.path.join(os.path.abspath(self.home), "keys") + "/**",
                 # the engine's API token: with it an agent could call the app's own routes (change its level, Loop 27)
                 "/" + os.path.join(os.path.abspath(self.home), "runtime") + "/**",
                 # Loop 50: the tokens of MCP clients from outside (ChatGPT): with one an agent would be that client
                 "/" + os.path.join(os.path.abspath(self.home), "mcp-clients") + "/**"]
        if self.brain and getattr(self.brain, "home", ""):
            for sub in ("runtime", "mcp"):
                paths.append("/" + os.path.join(os.path.abspath(self.brain.home), sub) + "/**")
        out = [f"Read({p})" for p in paths] + [f"Edit({p})" for p in paths]
        if rec and rec.get("id"):
            rights = self.git_rights(rec)
            out += ([] if rights["push"] else GIT_PUSH_RULES) + ([] if rights["merge"] else GIT_MERGE_RULES)
        return out

    def git_rights(self, rec: dict) -> dict:
        """Loop 28: may it push, merge and rebase? By default the orchestrator and its sessions may not (pushing and
        merging are the owner's), a session the owner started may; the owner's checkbox (on / off) wins either way."""
        default = not self.under_orchestrator(rec["id"])
        return {k: {"on": True, "off": False}.get(rec.get("git_" + k) or "", default) for k in ("push", "merge")} | \
            {"default": default}

    def command_for(self, rec: dict, mode: str = "new", conversation: str = "") -> list[str]:
        """The tool's command with this session's hooks: options of this launch only, never the user's settings.
        mode: new (a fresh conversation), resume (its own conversation), fork (a copy of a conversation)."""
        hook = [sys.executable or "python3", HOOK]
        if rec["tool"] == "claude":
            cmd = " ".join(_q(c) for c in hook + ["claude"])
            settings = {"hooks": {e: [{"matcher": "", "hooks": [{"type": "command", "command": cmd, "timeout": 5}]}]
                                  for e in CLAUDE_EVENTS},
                        "permissions": {"deny": self.deny_rules(rec)}}
            acc = self.access_settings(rec)
            settings["permissions"].update(acc["keys"])
            settings["permissions"]["deny"] += acc["deny"]
            if rec.get("os_sandbox"):
                settings["sandbox"] = self.sandbox_settings(rec)
            folder = os.path.join(self.home, "sessions", rec["id"])
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, "claude-settings.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(settings, f)
            base = ["claude", "--settings", path] + LEVEL_FLAGS["claude"][rec.get("level") or "auto"] + self._claude_mcp(rec)
            if rec.get("model"):
                base += ["--model", rec["model"]]
            if rec.get("remote_control"):  # seen and driven from claude.ai/code or the Claude app, under this name
                base += ["--remote-control", self.remote_name(rec)]
            # how git already authenticates here (the agent never goes looking for a key in ~/.ssh), and, when asked,
            # how to document the session in the Second Brain: one --append-system-prompt for both
            orch = ORCH_NOTE.format(max_children=MAX_RUNNING_CHILDREN) if rec.get("role") == "orchestrator" else ""
            expert_note = ""
            if rec.get("expert"):   # Loop 44: its skills as a plugin of this session, its context in the note
                parts = self.experts.claude_parts(rec["expert"], rec["id"], brain=bool((self.store.get(rec["id"]) or rec).get("brain_client")))
                base += parts["args"]
                expert_note = parts["note"]
            note = "\n\n".join(n for n in (orch, expert_note, self.repo_note(rec), self.brain_note(rec)) if n)
            if note:
                base += ["--append-system-prompt", note]
            if mode == "resume" and conversation:
                return base + ["--resume", conversation]
            if mode == "fork" and conversation:
                return base + ["--resume", conversation, "--fork-session"]
            # a fresh conversation: we choose its id, so it is known (and kept) from the first second
            new_id = str(uuid.uuid4())
            self.store.touch_conversation(rec["id"], "claude", new_id)
            return base + ["--session-id", new_id]
        if rec["tool"] == "codex":
            flags = LEVEL_FLAGS["codex"][rec.get("level") or "auto"]
            if self.access_of(rec) == "readonly":   # Codex's own read-only sandbox, whatever its level
                flags = ["-a", flags[1] if flags[:1] == ["-a"] else "never", "-s", "read-only"]
            notify = ["-c", "notify=" + json.dumps(hook + ["codex"])] + flags + self._codex_mcp(rec)
            if rec.get("model"):
                notify += ["-m", rec["model"]]
            if rec.get("expert"):   # Loop 44: its skills in .agents/skills of its folder, its context as instructions
                notify += self.experts.codex_parts(rec["expert"], rec["cwd"], brain=bool((self.store.get(rec["id"]) or rec).get("brain_client")))["args"]
            if mode == "resume":  # without a known id Codex shows its own picker
                return ["codex", "resume"] + notify + ([conversation] if conversation else [])
            if mode == "fork":
                return ["codex", "fork"] + notify + ([conversation] if conversation else [])
            return ["codex"] + notify
        if rec["tool"] == "terminal":   # Loop 56: its runner, never a shell
            return self.terminal.command(rec["id"])
        return list(TOOLS[rec["tool"]]["command"])

    # ---------------------------------------------------------------- the Second Brain (Loop 6)
    def _servers(self, rec: dict) -> dict:
        """The MCP servers an agent session gets: Agent Manager itself (6C) and, when shared, the Second Brain."""
        out = {}
        if rec.get("id"):   # Loop 49a: the owner's servers ticked for it, and those given to every session
            out.update(self.mcp.for_session(self.mcps_of(rec["id"])))
        out["agent-manager"] = {"type": "stdio", "command": sys.executable or "python3", "args": [AGENTS_MCP]}
        spec = self._brain_spec(rec)
        if spec:
            out["second-brain"] = {"type": "stdio", **spec}
        return out

    def _brain_spec(self, rec: dict) -> dict | None:
        cid = (self.store.get(rec["id"]) or {}).get("brain_client", "") if rec.get("id") else ""
        return self.brain.server_spec(cid) if (self.brain and cid) else None

    def _claude_mcp(self, rec: dict) -> list[str]:
        folder = os.path.join(self.home, "sessions", rec["id"])
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "mcp.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": self._servers(rec)}, f)
        return ["--mcp-config", path]

    def _codex_mcp(self, rec: dict) -> list[str]:
        out = []
        for k, v in self._servers(rec).items():
            if v.get("type") == "http":   # Codex reaches a Streamable HTTP server by its url (codex mcp add --url)
                out += ["-c", f"mcp_servers.{k}.url=" + json.dumps(v["url"])]
            else:
                out += ["-c", f"mcp_servers.{k}.command=" + json.dumps(v["command"]),
                        "-c", f"mcp_servers.{k}.args=" + json.dumps(v["args"])]
        return out

    def brain_label(self, rec: dict) -> str:
        """Loop 51d: the name of a session's Brain key says where it comes from, so the Brain's timeline traces each
        proposal: « ChatGPT › Work #ab12cd » for a client's session, « Lead › Kid #ab12cd » for an agent's child, the
        session's name alone for the owner's."""
        rec = self.store.get(rec["id"]) or rec
        origin = ""
        if rec.get("client"):
            try:
                origin = self.mcp_clients.get(rec["client"])["name"]
            except KeyError:
                origin = "a client"
        elif rec.get("parent"):
            origin = (self.store.get(rec["parent"]) or {}).get("name", "")
        if not origin:
            return rec["name"]
        tail = " #" + rec["id"][:6]
        room = 60 - len("Agent Manager · ") - len(tail)
        body = f"{origin} › {rec['name']}"
        return (body if len(body) <= room else body[:room - 1] + "…") + tail

    def _connect_brain(self, rec: dict, label: str = "") -> None:
        if self.brain and rec["tool"] in ("claude", "codex"):
            cid = self.brain.connect(label or self.brain_label(rec))
            if cid:
                self.store.update(rec["id"], brain_client=cid)

    port = 8790  # the engine's API port, for the agents' MCP server (set by __main__)

    def session_env(self, sid: str) -> dict:
        env = {"AGMGD_SESSION": sid, "AGMGD_HOME": self.home, "AGMGD_PORT": str(self.port)}
        rec = self.store.get(sid) or {}
        if rec.get("repo_id"):  # git in this session uses the repository's deploy key only
            try:
                env.update(self.repos.env(rec["repo_id"]))
            except KeyError:
                pass
        return env

    _branches: dict = {}
    _branch_reading: set = set()   # folders whose branch is being read again aside

    def branch(self, cwd: str) -> str:
        """The folder's current git branch ('' outside a repository), cached for 15 seconds. When it is older, the
        known one is answered at once and read again aside: on /mnt/c a lookup takes 0.1–0.2 s, and the list asked for
        every session's branch one after the other every 15 s (about a second with 11 sessions, measured 2026-11-15)."""
        now = time.monotonic()
        hit = self._branches.get(cwd)
        if hit and now - hit[0] < 15:
            return hit[1]
        if hit:
            if cwd not in self._branch_reading:
                self._branch_reading.add(cwd)
                threading.Thread(target=self._read_branch, args=(cwd,), daemon=True).start()
            return hit[1]
        return self._read_branch(cwd)

    def _read_branch(self, cwd: str) -> str:
        import subprocess
        try:
            from . import safegit
            out = safegit.run(cwd, "rev-parse", "--abbrev-ref", "HEAD", timeout=3, filters=False)
            name = out.stdout.strip() if out.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            name = ""
        self._branches[cwd] = (time.monotonic(), name)
        self._branch_reading.discard(cwd)
        return name

    def hook_state(self, sid: str) -> dict:
        try:
            with open(os.path.join(self.home, "state", sid + ".json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    @staticmethod
    def tmux_name(sid: str) -> str:
        return PREFIX + sid

    def create(self, name: str, tool: str, cwd: str, grp: str = "", width: int = 160, height: int = 48,
               worktree: bool = False, brain: bool = True, parent: str = "", brief: bool = False,
               repo: str = "", host: str = "local", remote: bool | None = None, document: bool | None = False,
               level: str = "", model: str = "", role: str = "", access: str = "", extra_dirs: list | None = None,
               os_sandbox: bool = False, secrets: list | None = None, sandbox: str = "", expert: str = "",
               mcps: list | None = None, first: str = "", client: str = "", require: list | None = None,
               requested: dict | None = None) -> dict:
        if document is None:   # Loop 51b: not said: a child documents itself when its parent does (opt-out)
            document = bool(parent and (self.store.get(parent) or {}).get("brain_document"))
        need = set(require or [])
        if parent and mcps:    # Loop 51b: an agent gives its child only MCP servers its own session has
            beyond = [m for m in self._clean_mcps(mcps) if m not in self.mcps_allowed_to(parent)]
            if beyond:
                raise ValueError("your session does not have these MCP servers, so it cannot give them: " + ", ".join(beyond))
        if expert:   # Loop 44: launched as an expert: its secrets go with it (those the vault holds)
            e = self.experts.expert(expert)
            if tool not in ("claude", "codex"):
                raise ValueError("an expert runs in Claude Code or Codex")
            missing = [n for n in e["secrets"] if not self.vault.exists(n)]
            if missing:
                raise ValueError("add these secrets in Keys › Secrets first: " + ", ".join(missing))
            if parent:   # Loop 45: an agent never gets a secret by launching an expert: only those it holds already
                beyond = [n for n in e["secrets"] if n not in self.secrets_of(parent)]
                if beyond:
                    raise ValueError("this expert needs secrets your session was not given: " + ", ".join(beyond)
                                     + " (the owner launches it, or gives them to you first)")
            secrets = list(dict.fromkeys(list(secrets or []) + e["secrets"]))
            gone = [m for m in e.get("mcps", []) if m not in self.mcp.names()]
            if gone:   # Loop 49c: the expert's MCP servers come with it
                raise ValueError("add these MCP servers in ⌁ MCP first: " + ", ".join(gone))
            mcps = list(dict.fromkeys(list(mcps or []) + e.get("mcps", [])))
        if need:   # Loop 52: what is required is checked before anything is made (no worktree, no key, no terminal)
            if host == "sandbox":
                raise ValueError("require is checked for sessions on this computer only, not yet on a cloud machine")
            eff_remote = remote if remote is not None else bool(parent and (self.store.get(parent) or {}).get("remote_control"))
            refused = self.launch_refusals(need, tool, eff_remote, brain, document, list(mcps or []))
            if refused:
                raise ValueError("not started, required but not possible: " + "; ".join(refused))
        if host == "sandbox":
            if parent and not sandbox:   # an agent never makes a machine (a cost): it may add a session to one
                raise ValueError("an agent may add a session to an existing sandbox (sandbox), never make a new machine")
            d = self.create_sandbox_session(name, tool, grp, repo, brain, on=sandbox, parent=parent,
                                            secrets=secrets, expert=expert, mcps=self._clean_mcps(mcps))
            return self.get(d["id"])
        if tool not in TOOLS or tool == "terminal":   # Loop 56: a terminal only through Terminals.start
            raise ValueError(f"unknown tool: {tool}")
        if not NAME_OK.match(name or ""):
            raise ValueError("a name of 1 to 60 characters")
        if repo:  # a connected repository: its local folder (cloned with its key when needed)
            cwd = self.repos.ensure_clone(repo)
        cwd = os.path.expanduser(host_path((cwd or "~").strip()))
        if not os.path.isdir(cwd):
            raise ValueError(f"no such folder: {cwd}")
        if not repo:  # a folder that belongs to a connected repository: the session gets that repository's key too
            repo = self.repos.owner_of(cwd)
        wt, base = ("", "")
        if expert and tool == "codex" and not worktree and self._git_top(cwd):
            worktree = True   # Codex reads skills from its folder: its own worktree, so no other session sees them
        if worktree:
            wt, base = self._add_worktree(cwd, name)
            cwd = wt
        if parent and not self.store.get(parent):
            raise ValueError("unknown parent session")
        level = self.level_for(level, grp, parent)
        if parent:
            self.check_caps(parent)
        if model and not re.match(r"^[A-Za-z0-9._\-\[\]]{1,60}$", model):
            raise ValueError("a model name of letters, digits, dots and dashes")
        from .review import head
        rec = self.store.add(name.strip(), tool, cwd, grp, worktree=wt, base_repo=base, parent=parent, start_commit=head(cwd),
                             repo_id=repo)
        if client:   # Loop 51d: known before its Brain key is made (the key's name says it)
            self.store.update(rec["id"], client=client)
        self.store.update(rec["id"], level=level, model=model, role=role, access=self.access_for(access or self._group_access(grp), parent),
                          extra_dirs=json.dumps(self._clean_dirs(extra_dirs or [])),
                          os_sandbox=int(self.os_sandbox_for(os_sandbox, parent)),
                          secrets=json.dumps(self._clean_secrets(secrets or [])), expert=expert,
                          mcps=json.dumps(self._clean_mcps(mcps)))
        rec = self.store.get(rec["id"])
        if remote is None:  # not said: a child follows its parent (the orchestrator's children too), else no
            remote = bool(parent and (self.store.get(parent) or {}).get("remote_control"))
        if remote and tool == "claude":
            self.store.update(rec["id"], remote_control=1)
            rec = self.store.get(rec["id"])
        if brain:
            self._connect_brain(rec)
            if document and tool == "claude" and (self.store.get(rec["id"]) or {}).get("brain_client"):
                self.store.update(rec["id"], brain_document=1)   # Claude Code only: Codex gets no instructions yet
                self._trust_key(rec["id"])
        if need & {"brain", "document"} and not (self.store.get(rec["id"]) or {}).get("brain_client"):
            self.store.delete(rec["id"])   # Loop 52: the Brain gave no key: nothing was started, the worktree goes too
            if wt:
                from . import safegit
                safegit.run(base, "worktree", "remove", "--force", wt, timeout=30, filters=False)
            raise ValueError("not started, required but not possible: brain: the Second Brain gave no key (is it running?)")
        if requested is not None:
            self.store.update(rec["id"], launch_request=json.dumps({**requested, "require": sorted(need)}, ensure_ascii=False))
        cmd = self.command_for(rec)
        if brief and tool in ("claude", "codex"):
            last = self.store.summaries(cwd=cwd)
            if last:  # the first message: read the latest summary of this folder (a small prompt, owner-approved)
                hint = " and search the Second Brain for this project if you need more" if self.store.get(rec["id"]).get("brain_client") else ""
                cmd = cmd + [BRIEF_PROMPT.format(path=last[0]["path"], brain=hint)]
        first = (first or "").strip()
        if first and tool in ("claude", "codex"):
            # Loop 49a: its first message, given by the owner (an MCP server's prompt, like /mcp__loop0__start "idea").
            # It takes the place of the brief: a slash command must be the message's beginning.
            if len(first) > 4000 or "\x00" in first:
                raise ValueError("a first message of at most 4000 characters")
            cmd = cmd[:-1] if (cmd and cmd[-1].startswith("Context from earlier sessions")) else cmd
            if not (tool == "claude" and first.startswith("/")):
                cmd = cmd + [first]
        self.trust.prepare(rec["id"], cwd, repo, tool)   # Loop 55: before its terminal starts; never raises
        try:
            self.tmux.new_session(self.tmux_name(rec["id"]), cwd, self.with_secrets(rec["id"], cmd),
                                  env=self.session_env(rec["id"]), width=width, height=height)
        except Exception:
            self.store.delete(rec["id"])
            raise
        if first and tool == "claude" and first.startswith("/"):
            threading.Thread(target=self._first_when_ready, args=(rec["id"], first), daemon=True).start()
        return self.get(rec["id"])

    # ---------------------------------------------------------------- the owner's MCP servers (Loop 49a)
    FIRST_READY_S = 120.0   # how long to wait for the agent to start (its folder may ask to be trusted first)
    FIRST_SETTLE_S = 4.0    # then a little more: its MCP servers connect after it starts
    FIRST_RETRY_S = 3.0
    FIRST_TRIES = 8

    def _first_when_ready(self, sid: str, text: str) -> None:
        """A first message that is a slash command (an MCP server's prompt, /mcp__loop0__start "idea") is typed once
        Claude Code is ready, not given on its command line: given there, Claude Code reads it before its MCP servers
        have connected and answers « Unknown command » (seen with Claude Code 2.1.326, 2026-11-16). Typed again a few
        seconds later while it still answers that, a few times at most."""
        end = time.monotonic() + self.FIRST_READY_S
        while time.monotonic() < end:
            try:
                if self.get(sid)["state"] != "running":
                    return
            except KeyError:
                return
            if self.hook_state(sid).get("state"):   # its SessionStart hook: started, past « trust this folder? »
                break
            time.sleep(0.5)
        else:
            return   # never started (its folder still waits to be trusted?): nothing is typed into a question
        time.sleep(self.FIRST_SETTLE_S)
        command = text.split()[0]
        for _ in range(self.FIRST_TRIES):
            try:
                seen = self._screen_tail(sid).count("Unknown command: " + command)
                self.send(sid, text)
            except (KeyError, ValueError):
                return
            time.sleep(self.FIRST_RETRY_S)
            if self._screen_tail(sid).count("Unknown command: " + command) <= seen:
                return

    def _screen_tail(self, sid: str) -> str:
        try:
            return self.tmux.capture(self.tmux_name(sid), 40)
        except Exception:
            return ""

    def _clean_mcps(self, names) -> list[str]:
        known = self.mcp.names()
        missing = [str(n) for n in (names or []) if str(n) not in known]
        if missing:
            raise ValueError("no MCP server named " + ", ".join(missing) + " in the list (🔌 MCP)")
        return self.mcp.clean(names)

    def mcps_of(self, sid: str, rec: dict | None = None) -> list[str]:
        try:
            return [str(x) for x in json.loads(((rec if rec is not None else self.store.get(sid)) or {}).get("mcps") or "[]")]
        except ValueError:
            return []

    def set_mcps(self, sid: str, names: list) -> dict:
        """The MCP servers ticked for this session, from its next start (a running agent keeps those it started with)."""
        if not self.store.get(sid):
            raise KeyError(sid)
        clean = self._clean_mcps(names)
        before = self.mcps_of(sid)
        self.store.update(sid, mcps=json.dumps(clean))
        self._log(sid, {"mcps": [before, clean]})
        return {"id": sid, "mcps": clean, "from": "its next start"}

    # ---------------------------------------------------------------- secrets given to a session (Loop 39)
    def _clean_secrets(self, names: list) -> list[str]:
        out = []
        for n in names:
            n = self.vault.check_name(str(n))
            if not self.vault.exists(n):
                raise ValueError(f"no secret named {n} in the vault")
            if n not in out:
                out.append(n)
        return out[:32]

    def secrets_of(self, sid: str, rec: dict | None = None) -> list[str]:
        try:
            return [str(x) for x in json.loads(((rec if rec is not None else self.store.get(sid)) or {}).get("secrets") or "[]")]
        except ValueError:
            return []

    def set_secrets(self, sid: str, names: list) -> dict:
        """The secrets this session is given, from its next start (a running program's environment cannot change)."""
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        # Loop 43 (owner, 2026-11-14: « go pour… 3 »): a session on a cloud machine may be given secrets too. They
        # reach the machine when its terminal connects, in one file only root reads there (see sandbox_attach.py).
        clean = self._clean_secrets(names)
        before = self.secrets_of(sid)
        self.store.update(sid, secrets=json.dumps(clean))
        self._log(sid, {"secrets": [before, clean]})
        return {"id": sid, "secrets": clean, "from": "its next connection" if rec.get("cwd") == "/work" else "its next start"}

    def machine_secrets(self, sbid: str) -> list[str]:
        """Loop 43: every secret given to a session on this cloud machine. In a machine every session is root and
        can read them all: they are given to the machine, and the app says so."""
        out = []
        for sid in self.sandboxes.sessions_on(sbid):
            for n in self.secrets_of(sid):
                if n not in out:
                    out.append(n)
        return out

    def with_secrets(self, sid: str, cmd: list[str]) -> list[str]:
        """The command, behind the launcher that fetches this session's secrets with a single-use ticket; the
        command as it is when the session has none."""
        if not self.secrets_of(sid) or not self.port:
            return cmd
        if not cmd:   # a shell: tmux would start the login shell itself; the launcher starts the same one
            cmd = [os.environ.get("SHELL") or "/bin/bash", "-l"]
        import secrets as _rand
        ticket = _rand.token_urlsafe(32)
        with self._tickets_lock:
            now = time.monotonic()
            self._tickets = {t: v for t, v in self._tickets.items() if v[1] > now}
            self._tickets[ticket] = (sid, now + TICKET_LIFE)
        return [sys.executable or "python3", SECRET_LAUNCH, str(self.port), ticket, "--", *cmd]

    def redeem_ticket(self, ticket: str) -> dict:
        """The values for a ticket, once: the launcher's only way to them. An unknown, used or old ticket gets
        nothing."""
        with self._tickets_lock:
            got = self._tickets.pop(str(ticket), None)
        if not got or got[1] < time.monotonic():
            raise PermissionError("no such ticket")
        sid = got[0]
        rec = self.store.get(sid) or {}
        env, missing = {}, []
        for n in self.secrets_of(sid):
            v = self.vault.get(n)
            if v:
                env[n] = v
                self.vault.log(n, "given", sid, rec.get("name", ""))
            else:
                missing.append(n)
        return {"env": env, "missing": missing}

    def describe(self, rec: dict, live: dict | None = None) -> dict:
        live = self.tmux.sessions() if live is None else live
        t = live.get(self.tmux_name(rec["id"]))
        state = "missing" if t is None else ("exited" if t.pane_dead else "running")
        sb_info = self.sandboxes.by_session(rec["id"]) if rec.get("cwd") == "/work" else None
        hs = self.hook_state(rec["id"])
        if hs.get("conversation"):
            # « seen now » is written at once for a new conversation, then at most once a minute: written at every
            # refresh it was a database commit per agent every 2 seconds (about 12 ms each, measured in Loop 33)
            key, now = (rec["id"], hs["conversation"]), time.monotonic()
            if now - self._conv_seen.get(key, -1e9) > 60:
                self._conv_seen[key] = now
                self.store.touch_conversation(rec["id"], rec["tool"], hs["conversation"])
        activity, message = self.activity(rec, t, hs) if state == "running" else (state, "")
        asks = next((r for r in self._pending_machine_requests() if r["sid"] == rec["id"]), None)
        machine_request = None
        if asks and state == "running":   # Loop 46: it waits for the owner's answer to a machine request
            from .machine_requests import describe as _say
            machine_request = {"id": asks["id"], "kind": asks["kind"], "what": _say(asks)}
            activity, message = "waiting", "asks you to " + machine_request["what"]
        if state == "running":
            self.lifecycle.observe(rec, activity)   # Loop 57: seen busy = active now (written at most every 30 s)
        if rec.get("archived"):
            state, activity = "archived", "archived"
        elif rec["id"] in self._wrapping and state == "running":
            activity, message = "wrapping", "writing its summary"
        elif rec["id"] in self._questions and state == "running" and not self._answered_in_terminal(rec["id"], hs):
            q = self._questions[rec["id"]]
            activity, message = "waiting", q["question"] + ("  [" + " / ".join(q["options"]) + "]" if q["options"] else "")
        if rec["id"] in self._pending_level and state == "running" and activity in ("done", "idle", "waiting"):
            self._pending_level.pop(rec["id"], None)   # its turn is over: start it again with its new level
            try:
                self.resume(rec["id"])
            except Exception:
                pass
        return {**rec, "tool_label": TOOLS.get(rec["tool"], {}).get("label", rec["tool"]), "state": state,
                "activity": activity, "message": message, "conversation": hs.get("conversation", ""),
                "since": float(hs.get("time", 0) or (t.activity if t else 0) or rec["created"]),
                "last_conversation": self.last_conversation(rec["id"]),
                "brain": bool(rec.get("brain_client")),
                "brain_document": bool(rec.get("brain_client") and rec.get("brain_document")),
                "level": rec.get("level") or "auto",
                "level_pending": rec["id"] in self._pending_level,
                "revived": self._revived.get(rec["id"]),
                "stopped": self._stopped_info(rec, state),
                "lent": self._lent_info(rec["id"]),
                "git_rights": self.git_rights(rec),
                "access": self.access_of(rec), "extra_dirs": self.extra_dirs(rec),
                "os_sandbox": bool(rec.get("os_sandbox")),
                "secrets": self.secrets_of(rec["id"], rec),
                "mcps": self.mcps_of(rec["id"], rec),
                "remote_control": bool(rec.get("remote_control")),
                "repo_name": self._repo_name(rec.get("repo_id", "")),
                "host": "sandbox" if sb_info else "local",
                "sandbox": {k: sb_info[k] for k in ("id", "region", "finished", "destroyed", "machine", "first", "kind")} if sb_info else None,
                "branch": self.branch(rec["cwd"]),
                "machine_request": machine_request,
                "machines_auto": bool(rec.get("machines_auto")),
                "tmux": self.tmux_name(rec["id"]), "attached": bool(t and t.attached),
                "command": t.pane_command if t else ""}

    def _answered_in_terminal(self, sid: str, hs: dict) -> bool:
        """The owner answered an ask_owner question by typing in the session's terminal: a prompt reached the agent
        after the question (before: only a reply from the app cleared it, and « waits for an answer » stayed)."""
        q = self._questions.get(sid)
        if not q or q.get("review") or "prompt_mono" not in hs:
            return False
        prompt = {"time": hs.get("prompt_time", 0), "mono": hs["prompt_mono"]}
        if not _after((q["at"], q.get("mono", 0.0)), prompt, hook_first=True):
            return False
        self._questions.pop(sid, None)
        return True

    def _screen(self, rec: dict) -> str:
        """The whole visible screen (no history): where Claude Code shows « esc to interrupt ». During list(), the
        first session that needs its screen has every agent's screen read in one tmux call, kept for that refresh."""
        name, snap = self.tmux_name(rec["id"]), self._snap()
        if snap is not None:
            if snap["screens"] is None:
                recs, live = snap["recs"], snap["live"]
                snap["screens"] = self.tmux.screens([n for n, t in live.items() if not t.pane_dead
                                                     and (recs.get(n[len(PREFIX):]) or {}).get("tool") in ("claude", "codex")])
            if name in snap["screens"]:
                return snap["screens"][name]
        try:
            return self.tmux.run("capture-pane", "-p", "-J", "-t", name)
        except Exception:
            return ""

    def _tail(self, rec: dict, lines: int = 15) -> str:
        try:
            return "\n".join(self.tmux.capture(self.tmux_name(rec["id"]), lines).splitlines()[-lines:])
        except Exception:
            return ""

    def _trust_question(self, rec: dict) -> str:
        """The folder named by Claude Code's trust question on this session's screen, or ""."""
        from .workspace_trust import prompt_folder
        return prompt_folder(self._screen(rec))

    def trust_state(self, sid: str) -> dict:
        """Loop 55: what was decided at its launch (pre_trusted, trusted, not_covered, refused) and what is seen now
        (asking: its question is on the screen). No secret: a path and a reason."""
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        launch = self.trust.last.get(sid) or next(iter(reversed(self.trust.history(sid, 5))), None)
        out = {"launch": {k: v for k, v in (launch or {}).items() if k in ("state", "repo", "path", "detail", "notes", "time")} or None}
        if rec["tool"] != "claude":
            out["state"] = "not_applicable"
            return out
        d = self.get(sid)
        out["state"] = ("awaiting_trust" if d["activity"] == "awaiting_trust" else
                        "past" if d["state"] == "running" and d["activity"] != "starting" else
                        "starting" if d["state"] == "running" else "not_running")
        if out["state"] == "awaiting_trust":
            out["detail"] = d["message"]
        return out

    def approve_trust(self, sid: str) -> dict:
        """Loop 55: the owner's explicit answer to Claude Code's trust question, from the app (the engine's token)."""
        d = self.get(sid)
        if d["tool"] != "claude" or d["state"] != "running" or self._in_sandbox(d):
            raise ValueError("only a Claude Code session running on this computer asks this")
        name = self.tmux_name(sid)
        return self.trust.approve(sid, lambda: self.tmux.run("capture-pane", "-p", "-J", "-t", name),
                                  lambda k: self.tmux.run("send-keys", "-t", name, k), d["cwd"])

    def activity(self, rec: dict, t, hs: dict) -> tuple[str, str]:
        """working | approval | waiting | done | idle, from the hooks first, the terminal second."""
        now = time.time()
        busy = bool(t and t.activity and now - t.activity < ACTIVE_SECONDS)
        if rec.get("cwd") == "/work" and self.sandboxes.by_session(rec["id"]):
            # no hooks in a sandbox: what the agent shows, not the screen's redraws
            if rec["tool"] == "shell":
                return ("working" if busy else "idle"), "in a cloud sandbox"
            tail = self._tail(rec) if t else ""
            if CLAUDE_BUSY.search(self._screen(rec) if t else ""):
                return "working", "in a cloud sandbox"
            if APPROVAL_HINTS.search(tail):
                return "approval", "in a cloud sandbox"
            return "idle", "in a cloud sandbox"
        if rec["tool"] == "claude" and t and "prompt_mono" not in hs and hs.get("state", "") in ("", "idle"):
            # Loop 55: before its first prompt, Claude Code may still be asking whether to trust its folder. Then it
            # does nothing at all: « awaiting_trust », never « working » (a session blocked there looked active).
            folder = self._trust_question(rec)
            if folder:
                return "awaiting_trust", f"Claude Code asks whether to trust {folder}: answer in its terminal, or Approve in the app"
            if not hs.get("state"):   # no hook yet: working only if Claude Code itself shows it
                return ("working", "") if CLAUDE_BUSY.search(self._screen(rec)) else ("starting", "")
        if rec["tool"] == "claude" and hs.get("state"):
            st, since, message = hs["state"], float(hs.get("time", 0) or 0), str(hs.get("message", ""))
            if st in ("approval", "waiting"):
                # Claude Code says nothing between your answer and the end of the tool you allowed (a test run can take
                # minutes): answered from the app, or the prompt is gone and it works again (answered in its terminal)
                answered = self._answered.get(rec["id"])
                if answered and _after(answered, hs):
                    st, since, message = "working", answered[0], ""
                elif t and now - since > 3:
                    screen = self._screen(rec)
                    if CLAUDE_BUSY.search(screen) and not APPROVAL_HINTS.search("\n".join(screen.splitlines()[-12:])):
                        st, message = "working", ""
            # the last hook said « working » a while ago and Claude Code does not show « esc to interrupt »: the turn
            # ended without a Stop hook (Esc, an error). Screen redraws do not count: full-screen mode redraws by itself.
            if st == "working" and t and now - since > STALE_WORKING_SECONDS \
                    and not CLAUDE_BUSY.search(self._screen(rec)):
                return "idle", "stopped (interrupted?)"
            return ("idle" if st == "ended" else st), message
        if rec["tool"] == "codex":
            if busy and not (hs.get("state") == "done" and hs.get("time", 0) >= t.activity - 0.5):
                return "working", ""
            tail = "\n".join(self.tmux.capture(self.tmux_name(rec["id"]), 12).splitlines()[-12:]) if t else ""
            if APPROVAL_HINTS.search(tail):
                return "approval", ""
            if hs.get("state") == "done":
                return "done", str(hs.get("message", ""))
            return "idle", ""
        if rec["tool"] == "terminal":   # Loop 56: what its runner says
            st = self.terminal.status(rec["id"])
            cur = st.get("current") or {}
            if st.get("state") == "running":
                return "working", "runs " + str(cur.get("program", ""))
            last = st.get("last") or {}
            return "idle", ("" if not last else "last: " + ("timed out" if last.get("timed_out") else "refused" if last.get("refused")
                                                           else f"exit {last.get('exit')}" if last.get("exit") is not None
                                                           else f"signal {last.get('signal')}"))
        if t and t.pane_command and t.pane_command not in SHELLS:
            return "working", t.pane_command
        return ("working" if busy and rec["tool"] != "shell" else "idle"), ""

    # ---------------------------------------------------------------- the Brain keys Agent Manager made
    def brain_keys(self) -> list[dict]:
        """Each key with what uses it (a session, an archived one, a sandbox) or nothing: only unused keys are revocable."""
        used = {}
        for archived in (False, True):
            for r in self.store.all(archived=archived):
                if r.get("brain_client"):
                    used[r["brain_client"]] = ("archived session" if archived else "session") + " « %s »" % r["name"]
        for sb in self.sandboxes.all():
            if sb.get("brain_client") and not sb["destroyed"]:
                used.setdefault(sb["brain_client"], "sandbox %s" % sb["id"])
        direct = {r["brain_client"] for a in (False, True) for r in self.store.all(archived=a) if r.get("brain_direct")}
        return [{**{k: c.get(k) for k in ("id", "name", "created_at", "last_seen", "calls")},
                 "used_by": used.get(c["id"], ""), "direct": c["id"] in direct} for c in self.brain.clients()]

    # ---------------------------------------------------------------- Loop 51d: the trust given to Agent Manager's keys
    # Owner, 2026-12-02: « propositions de création de notes/journaux auto-appliquées par l'archiviste si autorisées,
    # révocation/audit, opérations sensibles restent protégées … confiance/publication directe désactivée par défaut,
    # ajouts seulement, jamais suppressions/modifications ». Off by default. On: the keys of NEW documenting sessions
    # file their journals and notes without waiting (the archivist still files them by the owner's rules, Undo works);
    # their level stays propose_items (a change, a move or a deletion is never possible). Off again: taken back from
    # every key at once. The key is made with the Brain's app token, as before: the Brain-side identity of its own is a
    # separate mission in the Brain's repository.
    def brain_trust(self) -> dict:
        on = self.store.setting("brain_direct", "0") == "1"
        keys = [r for r in self.store.all() if r.get("brain_direct")]
        return {"direct": on, "keys_direct": len(keys), "changed_at": float(self.store.setting("brain_direct_at", "0") or 0),
                "scope": "new items only (propose_items): never a change, a move or a deletion"}

    def set_brain_trust(self, on: bool, confirmed: bool = False) -> dict:
        if on and not confirmed:
            raise ValueError("turning it on needs the owner's confirmation")
        self.store.set_setting("brain_direct", "1" if on else "0")
        self.store.set_setting("brain_direct_at", str(time.time()))
        failed = []
        if not on:   # taken back from every key at once
            for r in [r for r in self.store.all() if r.get("brain_direct")] + [r for r in self.store.all(archived=True) if r.get("brain_direct")]:
                if self.brain and r.get("brain_client") and not self.brain.set_direct(r["brain_client"], False):
                    failed.append(r["name"])
                else:
                    self.store.update(r["id"], brain_direct=0)
        return {**self.brain_trust(), "failed": failed}

    def _trust_key(self, sid: str) -> None:
        """A new documenting session's key files directly, when the owner turned it on (never an existing key)."""
        rec = self.store.get(sid) or {}
        if self.store.setting("brain_direct", "0") != "1" or not (self.brain and rec.get("brain_client") and rec.get("brain_document")):
            return
        if self.brain.set_direct(rec["brain_client"], True):
            self.store.update(sid, brain_direct=1)
            self._log(sid, {"by": "owner", "brain_direct": True})

    QUIET = 30 * 60  # a documenting session that worked this long after its last proposal gets a gentle hint

    def brain_activity(self, now: float | None = None) -> dict:
        """The Second Brain as the app shows it: is it there, which sessions hold a key, what each one did with it
        (calls, last use, proposals and how they ended), today's proposals and the latest ones. Never a key."""
        now = now or time.time()
        recs = [r for r in self.store.all() if r.get("brain_client")]
        st = self.brain.status() if self.brain else {"connected": False, "reason": "off"}
        keys, props = ({}, [])
        if st["connected"]:
            keys, props = self.brain.keys_activity(), self.brain.proposals()
        by_key = {r["brain_client"]: r for r in recs}
        lt = time.localtime(now)
        midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        sessions = {}
        for r in recs:
            cid, k = r["brain_client"], keys.get(r["brain_client"])
            mine = [p for p in props if p["client_id"] == cid]
            last_p = max((_epoch(p["created_at"]) for p in mine), default=0.0)
            problem = ("" if k else "its key no longer works") if st["connected"] else "the Second Brain is not running"
            worked = float(self.hook_state(r["id"]).get("time", 0) or 0)
            doc = bool(r.get("brain_document"))
            sessions[r["id"]] = {
                "document": doc, "problem": problem, "direct": bool(r.get("brain_direct")),
                "calls": int(k.get("calls", 0) or 0) if k else 0, "last_seen": _epoch(k.get("last_seen")) if k else 0.0,
                "proposals": len(mine), "applied": sum(p["status"] == "applied" for p in mine),
                "pending": sum(p["status"] == "pending" for p in mine),
                "refused": sum(p["status"] in ("rejected", "failed") for p in mine), "last_proposal": last_p,
                "quiet": bool(doc and not problem and worked - (last_p or float(r["created"])) > self.QUIET)}
        ours = [p for p in props if p["client_id"] in by_key]
        return {"connected": bool(st["connected"]), "reason": st.get("reason", ""), "sessions": sessions,
                "agents": sum(1 for r in self.store.all() if r["tool"] != "shell"),
                "today": sum(1 for p in ours if _epoch(p["created_at"]) >= midnight),
                "recent": [{"title": p["title"], "session": by_key[p["client_id"]]["name"], "status": p["status"],
                            "at": _epoch(p["created_at"])} for p in ours[:6]]}

    def revoke_brain_key(self, cid: str, confirmed: bool) -> dict:
        if not confirmed:
            raise ValueError("revoking needs the owner's confirmation")
        key = next((k for k in self.brain_keys() if k["id"] == cid), None)
        if key is None:
            raise ValueError("not a Brain key made by Agent Manager")
        if key["used_by"]:
            raise ValueError(f"this key is used by {key['used_by']}: remove that session or sandbox instead")
        if not self.brain.revoke(cid):
            raise ValueError("the Second Brain did not revoke it")
        return {"revoked": cid}

    _last_enforce = 0.0

    def enforce_caps(self) -> None:
        """At most every minute: the owner's optional sandbox caps (pause only), from the terminals' idle time."""
        if time.time() - self._last_enforce < 60 or not self.sandboxes.all():
            return
        self._last_enforce = time.time()
        b = self.sandboxes.budget()
        if not (b["stop_idle_minutes"] or b["stop_over_budget"]):
            return
        live = self.tmux.sessions()
        idle = {}
        for sb in self.sandboxes.all():
            if sb["destroyed"]:
                continue
            # Loop 40: a sandbox is idle only when none of its sessions shows activity
            seen = [t.activity for t in (live.get(self.tmux_name(x)) for x in self.sandboxes.sessions_on(sb["id"])) if t and t.activity]
            if seen:
                idle[sb["id"]] = time.time() - max(seen)
        try:
            self.sandboxes.enforce(idle)
        except Exception:
            pass

    def list(self) -> list[dict]:
        """Every session, described. The app asks every 2 seconds, so everybody is looked up together (Loop 33): the
        records and each session's last conversation in two database calls, the screens that must be read in one
        tmux call. Before, it was two database calls and up to one tmux call per session."""
        self.check_wrapups()
        self.enforce_caps()
        try:
            self.park_archived_keys()
        except Exception:
            pass
        live = self.tmux.sessions()
        recs = self.store.all()
        self._once.snap = {"recs": {r["id"]: r for r in recs},
                           "convs": self.store.last_conversations([r["id"] for r in recs]),
                           "live": live, "screens": None}
        try:
            return [self.describe(r, live) for r in recs]
        finally:
            self._once.snap = None

    def _snap(self) -> dict | None:
        """What list() looked up for everybody, while it runs (in its own thread only)."""
        return getattr(self._once, "snap", None)

    def _rec(self, sid: str) -> dict | None:
        snap = self._snap()
        if snap and sid in snap["recs"]:
            return snap["recs"][sid]
        return self.store.get(sid)

    _loans_seen: tuple = (0.0, {})

    def _lent_info(self, sid: str) -> dict | None:
        """Loop 51c: the client a session is lent to (read once a second for the whole list)."""
        at, by_sid = self._loans_seen
        if time.monotonic() - at > 1.0:
            names = {c["id"]: c["name"] for c in self.mcp_clients.all()}
            by_sid = {x["session_id"]: {"client": x["client_id"], "name": names.get(x["client_id"], ""), "attached": x["attached"],
                                        "expires_at": x["expires_at"]} for x in self.mcp_clients.loans()}
            self._loans_seen = (time.monotonic(), by_sid)
        return by_sid.get(sid)

    @staticmethod
    def _stopped_info(rec: dict, state: str) -> dict | None:
        """Loop 51a: who stopped it, when and why, while it has not started again."""
        if not rec.get("stopped_at") or state == "running":
            return None
        try:
            final = json.loads(rec.get("final_state") or "{}")
        except ValueError:
            final = {}
        final.pop("screen", None)
        return {"by": rec.get("stopped_by", ""), "by_name": rec.get("stopped_by_name", ""), "at": rec["stopped_at"],
                "reason": rec.get("stop_reason", ""), "final": final}

    def final_state(self, sid: str) -> dict:
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        try:
            return json.loads(rec.get("final_state") or "{}")
        except ValueError:
            return {}

    def get(self, sid: str) -> dict:
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        return self.describe(rec)

    # ---------------------------------------------------------------- Loop 51b: the launch profile, said out loud
    def mcps_everywhere(self) -> list[str]:
        return [m["name"] for m in self.mcp.all() if m.get("everywhere")]

    def mcps_allowed_to(self, sid: str) -> list[str]:
        """The MCP servers a session has: those ticked for it and those for every session."""
        return list(dict.fromkeys(self.mcps_of(sid) + self.mcps_everywhere()))

    def launch_profile(self, sid: str) -> dict:
        """What a session was really started with: what start_session answers, so nothing is implicit."""
        rec = self.store.get(sid) or {}
        sb = self.sandboxes.by_session(sid)
        return {"tool": rec.get("tool", ""), "level": rec.get("level") or "auto", "model": rec.get("model", ""),
                "brain": bool(rec.get("brain_client")),
                "document": bool(rec.get("brain_client") and rec.get("brain_document")),
                "remote_control": bool(rec.get("remote_control")),
                "mcps": self.mcps_allowed_to(sid) if rec.get("tool") in ("claude", "codex") else [],
                "expert": rec.get("expert", ""), "access": self.access_of(rec) if rec else "",
                "worktree": bool(rec.get("worktree")), "repo": rec.get("repo_id", ""),
                "parent": rec.get("parent", ""), "client": rec.get("client", ""),
                "host": "sandbox" if sb else "local",
                "loop0": rec.get("tool") in ("claude", "codex") and LOOP0 in self.mcps_allowed_to(sid)}

    # ---------------------------------------------------------------- Loop 52: launch options asked, applied, verified
    # Owner, 2026-12-03: every session ChatGPT starts has Remote Control, Loop0, the Second Brain and documenting on;
    # « vérifier la configuration effective au lancement; ne pas lancer de session non conforme si le standard ne peut
    # être garanti ». A call names what it requires: the session starts with each really on, or not at all.
    @staticmethod
    def parse_launch(a: dict, by: str) -> tuple[dict, list[str]]:
        """What a start_session asked for (None: not said, the profile or the parent decides) and what it requires.
        Requiring an option asks for it; requiring one while asking it off is a contradiction."""
        req = {k: (bool(a[k]) if a.get(k) is not None else None) for k in LAUNCH_OPTIONS}
        need = a.get("require") or []
        if isinstance(need, str):
            need = [need]
        if not isinstance(need, list) or any(str(x) not in LAUNCH_OPTIONS for x in need):
            raise ValueError("require: a list among " + ", ".join(LAUNCH_OPTIONS))
        need = sorted({str(x) for x in need})
        for k in need:
            if req[k] is False:
                raise ValueError(f"{k}: asked off and required at once")
            req[k] = True
        if req["document"] and req["brain"] is None:
            req["brain"] = True   # documenting needs the Brain
        if req["document"] and req["brain"] is False:
            raise ValueError("document needs the Second Brain: brain is off")
        req["mcps"] = [str(m) for m in (a.get("mcps") or [])]
        req["level"] = str(a.get("level") or "")
        req["by"] = by
        req["at"] = time.time()
        return req, need

    @staticmethod
    def with_loop0(mcps: list, loop0) -> list:
        mcps = [str(m) for m in (mcps or [])]
        return list(dict.fromkeys(mcps + [LOOP0])) if loop0 else mcps

    def launch_refusals(self, need: set, tool: str, remote: bool, brain: bool, document: bool, mcps: list) -> list[str]:
        """Why each required option could not be on, said before anything is made (empty: all can be)."""
        out = []
        if "remote" in need:
            if tool != "claude":
                out.append("remote: Remote Control is Claude Code's (not " + tool + ")")
            elif not remote:
                out.append("remote: off for this session")
        if need & {"brain", "document"}:
            if not brain:
                out.append("brain: off for this session")
            elif tool not in ("claude", "codex"):
                out.append("brain: for Claude Code or Codex only")
            elif not self.brain:
                out.append("brain: no Second Brain on this computer")
            elif not self._brain_snapshot()[0].get("connected"):
                out.append("brain: the Second Brain is not answering")
        if "document" in need:
            if tool != "claude":
                out.append("document: Claude Code only (Codex gets no instructions yet)")
            elif not document:
                out.append("document: off for this session")
        if LOOP0 in need:
            if LOOP0 not in self.mcp.names():
                out.append("loop0: no MCP server named loop0 in ⌁ MCP (the owner adds it)")
            elif tool not in ("claude", "codex"):
                out.append("loop0: for Claude Code or Codex only")
            elif LOOP0 not in list(mcps or []) + self.mcps_everywhere():
                out.append("loop0: not given to this session")
        return out

    BRAIN_SEEN_S = 15.0

    def _brain_snapshot(self) -> tuple[dict, dict, list]:
        """The Brain's state, its keys' activity and its proposals, asked at most every 15 s (session_status may be
        called in a loop). Nothing secret: counts and times per key."""
        at, keys, props, st = self._brain_seen
        if time.monotonic() - at > self.BRAIN_SEEN_S or not at:
            st = {"connected": False, "reason": "off"}
            keys, props = {}, []
            if self.brain:
                try:
                    st = self.brain.status()
                    if st.get("connected"):
                        keys, props = self.brain.keys_activity(), self.brain.proposals()
                except Exception as e:   # the Brain away: said, never raised
                    st = {"connected": False, "reason": str(e)[:120]}
            self._brain_seen = (time.monotonic(), keys, props, st)
        return st, keys, props

    def launch_state(self, sid: str) -> dict:
        """Loop 52: what the launch asked for, what the session really got, and what is known of each connection:
        verified (seen working), unverified (set up, not seen yet or not visible from here), failed, off. No secret."""
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        applied = self.launch_profile(sid)
        try:
            req = json.loads(rec.get("launch_request") or "null")
        except ValueError:
            req = None
        diff = []
        if req:
            for k, got in (("remote", applied["remote_control"]), ("brain", applied["brain"]),
                           ("document", applied["document"]), ("loop0", applied["loop0"])):
                if req.get(k) is not None and bool(req[k]) != bool(got):
                    diff.append(f"{k}: asked {'on' if req[k] else 'off'}, {'on' if got else 'off'} now")
            missing = [m for m in req.get("mcps") or [] if m not in applied["mcps"]]
            if missing:
                diff.append("mcps asked and not there now: " + ", ".join(missing))
            if req.get("level") and req["level"] != applied["level"]:
                diff.append(f"level: asked {req['level']}, {applied['level']} given")
        try:
            trust = self.trust_state(sid)   # Loop 55: Claude Code's trust question, never hidden behind « working »
        except Exception:
            trust = {"state": "unknown"}
        return {"workspace_trust": trust, "requested": req, "required": (req or {}).get("require", []),
                "note": "" if req else "started before Loop 52 or by an older path: what its launch asked for was not recorded",
                "applied": applied, "differences": diff, "connections": self._connections(rec, applied)}

    def _connections(self, rec: dict, applied: dict) -> dict:
        try:
            running = self.get(rec["id"])["state"] == "running"
        except KeyError:
            running = False
        out = {}
        if not applied["remote_control"]:
            out["remote_control"] = {"state": "off"}
        else:
            out["remote_control"] = {"state": "unverified" if running else "not running",
                                     "detail": f"started with Claude Code's --remote-control « {self.remote_name(rec)} »; "
                                               "whether claude.ai/code shows it is not visible from Agent Manager"}
        cid = rec.get("brain_client") or ""
        if not applied["brain"]:
            out["second_brain"] = {"state": "off"}
            out["document"] = {"state": "off"}
        else:
            st, keys, props = self._brain_snapshot()
            if cid and cid not in keys:   # a key made since the last look (a session just started): ask once more
                self._brain_seen = (0.0, {}, [], {"connected": False})
                st, keys, props = self._brain_snapshot()
            k = keys.get(cid)
            mine = [p for p in props if p.get("client_id") == cid]
            if not st.get("connected"):
                out["second_brain"] = {"state": "unverified", "detail": "the Second Brain is not answering now"}
            elif not k:
                out["second_brain"] = {"state": "failed", "detail": "its key no longer works"}
            elif int(k.get("calls", 0) or 0) > 0:
                out["second_brain"] = {"state": "verified", "calls": int(k["calls"]), "last_seen": _epoch(k.get("last_seen")),
                                       "detail": "the Brain answered calls made with its key"}
            else:
                out["second_brain"] = {"state": "unverified", "calls": 0, "detail": "its key is valid; no call from it yet"}
            if not applied["document"]:
                out["document"] = {"state": "off"}
            elif not st.get("connected") or not k:
                out["document"] = {"state": out["second_brain"]["state"], "detail": "depends on the Second Brain"}
            elif mine:
                out["document"] = {"state": "verified", "proposals": len(mine),
                                   "applied": sum(p.get("status") == "applied" for p in mine),
                                   "pending": sum(p.get("status") == "pending" for p in mine),
                                   "detail": "the Brain received items it proposed"}
            else:
                out["document"] = {"state": "unverified", "proposals": 0, "detail": "asked to document itself; nothing proposed yet"}
        servers = {}
        for m in applied["mcps"]:
            try:
                srv = self.mcp.get(m)
            except KeyError:
                servers[m] = {"state": "failed", "detail": "no longer in ⌁ MCP"}
                continue
            lt = srv.get("last_test") or {}
            servers[m] = {"state": "unverified", "everywhere": bool(srv.get("everywhere")),
                          "detail": "in its MCP configuration; whether the agent connected is not visible from Agent Manager",
                          "last_test": {"ok": bool(lt.get("ok")), "at": lt.get("at", 0)} if lt else None}
        out["mcps"] = servers
        out["loop0"] = servers.get(LOOP0, {"state": "off"})
        return out

    def client_launch_options(self, client: dict) -> dict:
        """Loop 52: the launch options a client may ask for, their default (its profile) and whether it may turn
        each on: what my_profile says, so ChatGPT can ask and require without guessing."""
        p = client.get("profile") or {}
        every = self.mcps_everywhere()
        catalogue = self.mcp.names()
        allowed = list(dict.fromkeys(list(p.get("mcps") or []) + every))
        return {"remote": {"default": bool(p.get("remote")), "may_turn_on": bool(p.get("remote")), "tools": ["claude"]},
                "brain": {"default": bool(p.get("brain", True)), "may_turn_on": bool(p.get("brain", True)), "tools": ["claude", "codex"],
                          "running": bool(self.brain) and bool(self._brain_snapshot()[0].get("connected"))},
                "document": {"default": bool(p.get("document")), "may_turn_on": bool(p.get("brain", True)), "tools": ["claude"],
                             "needs": "brain"},
                "loop0": {"default": LOOP0 in every, "may_turn_on": LOOP0 in allowed and LOOP0 in catalogue,
                          "in_catalogue": LOOP0 in catalogue, "tools": ["claude", "codex"]},
                "mcps": {"default": [m for m in every if m in catalogue], "may_add": [m for m in allowed if m in catalogue]},
                "require": "a list among remote, brain, document, loop0: the session starts with each really on, or is not started"}

    def check_client_profile(self, prof: dict) -> None:
        """A client's profile set by the owner: its MCP servers exist, its experts exist and need no secret (a client
        holds none: an expert with secrets is launched by the owner)."""
        if not isinstance(prof, dict) or prof.get("accept_defaults"):
            return
        if "mcps" in prof:
            self._clean_mcps(prof.get("mcps") or [])
        for name in prof.get("experts") or []:
            try:
                e = self.experts.expert(str(name))
            except KeyError:
                raise ValueError(f"no expert named {name}") from None
            if e.get("secrets"):
                raise ValueError(f"the expert {name} needs secrets ({', '.join(e['secrets'])}): a client never gets one")

    # ---------------------------------------------------------------- Loop 50: MCP clients from outside (ChatGPT…)
    CLIENT_BRIEF = ("id", "name", "tool", "grp", "state", "activity", "message", "level", "model", "branch", "client", "parent", "stopped", "lent")

    def known_secret_hashes(self) -> set:
        """SHA-256 of the owner's keys and vault values (never kept in clear), refreshed every 10 minutes in the
        background: what a client reads is masked with what is known so far."""
        at, known = self._known
        if time.time() - at > 600:
            self._known = (time.time(), known)

            def work() -> None:
                from .keys import SLOTS
                from .mcp_clients import _sha
                vals = set()
                for get, names in ((self.keys_store.get, list(SLOTS)), (self.vault.get, self.vault.names())):
                    for n in names:
                        try:
                            v = (get(n) or "").strip()
                        except Exception:  # a key that cannot be read is simply not known
                            continue
                        if len(v) >= 8:
                            vals.add(_sha(v))
                self._known = (time.time(), vals)
            threading.Thread(target=work, daemon=True).start()
        return known

    def client_view(self, s: dict) -> dict:
        from .mcp_clients import mask
        known = self.known_secret_hashes()
        out = {k: s.get(k) for k in self.CLIENT_BRIEF}
        out["message"] = mask(str(out.get("message") or ""), known)
        return out

    def client_screen(self, sid: str, lines: int = 40) -> str:
        from .mcp_clients import mask
        return mask(self.preview(sid, max(5, min(200, int(lines)))), self.known_secret_hashes())

    @staticmethod
    def client_text(text: str) -> str:
        """What a client may type: plain text only. No control characters (an escape sequence presses keys: modes,
        approvals), no slash command, no « ! » line (Claude Code runs it in a shell without asking)."""
        text = "".join(c for c in str(text or "") if c in "\n\t" or (ord(c) >= 32 and ord(c) != 127 and not 0x80 <= ord(c) < 0xA0))
        text = text.strip()
        if not text:
            raise ValueError("an empty message")
        if len(text) > 8000:
            raise ValueError("a message of at most 8000 characters")
        if text.startswith("/"):
            raise ValueError("no slash command from a client: write what to do in words")
        if any(line.lstrip().startswith("!") for line in text.splitlines()):
            raise ValueError("no line starting with « ! » (a shell command): write what to do in words")
        return text

    def client_start(self, client: dict, a: dict) -> dict:
        """A session started by a drive client: Claude Code or Codex, in a repository ticked for it, at most its cap.
        Loop 51b: its launch profile (the owner's, in the client's card) gives the defaults and the ceiling; a call may
        narrow it, never widen it. The answer says what the session really got, and what was refused or lowered."""
        if client["level"] != "drive":
            raise PermissionError("this client may only read (level read)")
        tool = str(a.get("tool") or "claude")
        if tool not in ("claude", "codex"):
            raise ValueError("a client starts Claude Code (claude) or Codex (codex), never a shell"
                             + (" (a governed terminal: start_terminal, if the owner allows it)" if tool in ("shell", "terminal") else ""))
        repo = str(a.get("repo") or "")
        if not repo or repo not in client["repos"]:
            raise PermissionError("a repository ticked for this client is needed (list_repos)")
        p = client.get("profile") or {}
        requested, need = self.parse_launch(a, "client:" + client["id"])   # Loop 52
        a = {**a, **{k: requested[k] for k in LAUNCH_OPTIONS if requested[k] is not None}}
        notes, lowered = [], {}
        level = str(a.get("level") or p.get("level") or client["cap"])
        if level not in LEVELS or level_rank(level) > level_rank(client["cap"]):
            notes.append(f"level « {level} » asked: « {client['cap']} » given (your cap)")
            level = client["cap"]
        brain = bool(p.get("brain", True)) and bool(a.get("brain", True))
        if a.get("brain") and not p.get("brain", True):
            notes.append("brain: not on for this client (the owner turns it on in its card)")
            lowered["brain"] = lowered["document"] = notes[-1]
        document = bool(a["document"]) if "document" in a else bool(p.get("document", False))
        if document and not brain:
            notes.append("document: needs the Second Brain, off for this session")
            lowered.setdefault("document", notes[-1])
            document = False
        remote = bool(p.get("remote", False)) and bool(a.get("remote", True))
        if a.get("remote") and not p.get("remote", False):
            notes.append("remote: Remote Control is not on for this client (the owner turns it on in its card)")
            lowered["remote"] = notes[-1]
        if remote and tool != "claude":
            remote = False
        mcps = self.with_loop0(a.get("mcps"), a.get("loop0"))
        if a.get("loop0") is False and LOOP0 in self.mcps_everywhere():
            notes.append("loop0: given to every session (the owner's choice in ⌁ MCP): it stays")
        beyond = [m for m in mcps if m not in p.get("mcps", []) and m not in self.mcps_everywhere()]
        if beyond:
            raise PermissionError("MCP servers not ticked for this client: " + ", ".join(beyond) + " (my_profile lists yours)")
        expert = str(a.get("expert") or "")
        if expert:
            if expert not in p.get("experts", []):
                raise PermissionError(f"the expert {expert} is not ticked for this client (my_profile lists yours)")
            try:
                if self.experts.expert(expert).get("secrets"):
                    raise PermissionError(f"the expert {expert} needs secrets: only the owner launches it")
            except KeyError:
                raise ValueError(f"no expert named {expert}") from None
        refused = [lowered[k] for k in need if k in lowered]
        if refused:
            raise PermissionError("not started, required but not allowed: " + "; ".join(dict.fromkeys(refused)))
        secrets = self.credentials.client_secrets(client, a.get("secrets"))   # Loop 58: names only, ticked, in the vault
        first = self.client_text(a["prompt"]) if str(a.get("prompt") or "").strip() else ""
        rec = self.create(str(a.get("name") or "")[:60], tool, "", grp=str(a.get("group") or client["name"])[:40],
                          repo=repo, worktree=bool(a.get("worktree", False)), level=level, brain=brain, remote=remote,
                          model=str(a.get("model") or ""), document=document, first=first, mcps=mcps, expert=expert,
                          client=client["id"], require=need, requested=requested, secrets=secrets)
        self.store.update(rec["id"], client=client["id"], level=level)
        if document and brain and not (self.store.get(rec["id"]) or {}).get("brain_client"):
            notes.append("document: the Second Brain is not running, so the session does not document itself")
        return {**self.client_view(self.get(rec["id"])), "profile": self.launch_profile(rec["id"]), "notes": notes,
                "launch": self.launch_state(rec["id"]),
                **({"credentials": self.credentials.view(rec["id"])} if secrets else {})}

    def client_owns(self, client: dict, sid: str) -> dict:
        """Where a client may write: a session it started, or one the owner lent it that it has taken (Loop 51c),
        while that session's level is still within its cap."""
        s = self.get(sid)
        if client["level"] == "drive" and s.get("client") == client["id"]:
            return s
        loan = self.loan_of(sid)
        if client["level"] == "drive" and loan and loan["client_id"] == client["id"]:
            if not loan["attached"]:
                raise PermissionError("this session is lent to you: take it first (attach_session)")
            self._loan_within_cap(client, s)
            return s
        raise PermissionError("you may only write to sessions you started (start_session) or that the owner lent you (attach_session)")

    # ---------------------------------------------------------------- Loop 51c: the owner lends a session to a client
    # Owner, 2026-12-02: « rattacher/déléguer une session existante à un client externe autorisé par le propriétaire,
    # sans nouveau terminal, contexte conservé, accès révocable, concurrence et contrôle serveur, plafond de
    # permissions inchangé ». The session keeps its terminal, conversation and level; the client writes to it in words
    # (like its own sessions); one writer besides the owner: its parent agent waits while the client holds it.
    def loan_of(self, sid: str) -> dict | None:
        return next(iter(self.mcp_clients.loans(sid=sid)), None)

    @staticmethod
    def _loan_within_cap(client: dict, s: dict) -> None:
        lvl = s.get("level") or "auto"
        if lvl not in LEVELS or level_rank(lvl) > level_rank(client["cap"]):
            raise PermissionError(f"this session's level « {lvl} » is above your cap « {client['cap']} »: "
                                  "the owner lowers it, or raises your cap, first")

    def lend(self, cid: str, sid: str, hours: float = 0) -> dict:
        """The owner lends a session to a client, within what the client may do: never more."""
        client = self.mcp_clients.get(cid)
        if client["level"] != "drive":
            raise ValueError(f"{client['name']} only reads: make it « drives » first")
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        if rec.get("archived"):
            raise ValueError("this session is archived")
        if rec["tool"] not in ("claude", "codex"):
            raise ValueError("a client drives Claude Code or Codex, never a shell")
        if rec.get("role") == "orchestrator":
            raise ValueError("the orchestrator is yours: it is never lent")
        if self.sandboxes.by_session(sid):
            raise ValueError("a session on a cloud machine is not lent (yet)")
        if not rec.get("repo_id") or rec["repo_id"] not in client["repos"]:
            raise ValueError(f"its repository is not ticked for {client['name']}: tick it in its card first")
        self._loan_within_cap(client, self.get(sid))
        loan = self.mcp_clients.lend(cid, sid, hours)
        self._loans_seen = (0.0, {})
        self._log(sid, {"lent_to": client["name"], "client": cid, "hours": hours})
        return loan

    def take_back(self, sid: str) -> dict:
        n = self.mcp_clients.take_back(sid)
        self._loans_seen = (0.0, {})
        if n:
            self._log(sid, {"taken_back": True})
        return {"ok": True, "taken_back": n}

    def client_attach(self, client: dict, sid: str, on: bool) -> dict:
        if client["level"] != "drive":
            raise PermissionError("this client may only read (level read)")
        if on:
            self._loan_within_cap(client, self.get(sid))
        loan = self.mcp_clients.set_attached(client["id"], sid, on)
        self._loans_seen = (0.0, {})
        self._log(sid, {"by": "client:" + client["id"], "attached" if on else "detached": True})
        return {**self.client_view(self.get(sid)), "lent": {"attached": loan["attached"], "expires_at": loan["expires_at"]},
                "note": ("yours to write to (send_to_session), in words; the owner can take it back at any time" if on
                         else "given back: its parent agent, if any, writes to it again")}

    def client_loans(self, client: dict) -> list[dict]:
        out = []
        for loan in self.mcp_clients.loans(cid=client["id"]):
            try:
                out.append({**self.client_view(self.get(loan["session_id"])), "attached": loan["attached"],
                            "expires_at": loan["expires_at"]})
            except KeyError:
                continue
        return out

    def attach_command(self, sid: str) -> list[str]:
        """What a terminal runs to show this session (the app prefixes wsl.exe on Windows)."""
        self.get(sid)
        return [self.tmux.binary, "-L", self.tmux.socket, "-f", CONF, "attach-session", "-t", self.tmux_name(sid)]

    def preview(self, sid: str, lines: int = 30) -> str:
        if self.get(sid)["state"] == "missing":
            return ""
        return self.tmux.capture(self.tmux_name(sid), lines)

    def send(self, sid: str, text: str, enter: bool = True) -> None:
        d = self.get(sid)
        if d["state"] != "running":
            raise ValueError("the session is not running")
        if d["activity"] == "awaiting_trust":   # Loop 55: Enter would answer « No, exit » and end it
            raise ValueError("Claude Code asks whether to trust this session's folder: the owner answers that first "
                             "(Trust this folder in the app); nothing was typed")
        self.tmux.send_text(self.tmux_name(sid), text, enter)
        self._answered[sid] = (time.time(), time.monotonic())
        self._questions.pop(sid, None)
        self.lifecycle.touch(sid)   # Loop 57: a message sent to it is activity

    KEYS = {"Enter", "Escape", "Up", "Down", "Left", "Right", "Tab", "BTab", "y", "n", "1", "2", "3"}

    def keys(self, sid: str, keys: list[str]) -> None:
        """Named keys only (approve with Enter, refuse with Escape…): never arbitrary tmux key strings."""
        if self.get(sid)["state"] != "running":
            raise ValueError("the session is not running")
        bad = [k for k in keys if k not in self.KEYS]
        if bad or not keys or len(keys) > 8:
            raise ValueError("keys must be among " + ", ".join(sorted(self.KEYS)))
        self.tmux.run("send-keys", "-t", self.tmux_name(sid), *keys)
        self._answered[sid] = (time.time(), time.monotonic())

    def _in_sandbox(self, d: dict) -> tuple[list[str], str] | None:
        """For a session that lives in a cloud sandbox: its terminal's command (which reaches the sandbox) and the
        folder to start it in. Before, starting such a session again (after WSL restarted, or « Resume ») ran the
        tool here, in a shell of this computer, while the session still said « in a cloud sandbox »."""
        sb = self.sandboxes.by_session(d["id"]) if d.get("cwd") == "/work" else None
        if not sb or sb.get("destroyed"):
            return None
        return self._attach_cmd(sb, d["id"]), self.home

    @staticmethod
    def _attach_cmd(sb: dict, sid: str) -> list[str]:
        """The terminal of a sandbox session: its first session's, or an added one's (Loop 40)."""
        return [sys.executable or "python3", SANDBOX_ATTACH, sb["id"]] + ([] if sb.get("first", True) else [sid])

    @one_start
    def restart(self, sid: str) -> dict:
        """Starts the tool again in the same session (fresh conversation); recreates the tmux session if it is gone."""
        self._revived.pop(sid, None)   # started again by the owner: no longer « brought back by » a session
        self._clear_stop(sid)
        if not (self.store.get(sid) or {}).get("archived"):
            self._unpark_brain_key(sid)
        d = self.get(sid)
        cmd = self.command_for(d)
        there = self._in_sandbox(d)
        if there:
            cmd, folder = there
            if d["state"] == "missing":
                self.tmux.new_session(d["tmux"], folder, cmd, env=self.session_env(sid))
            else:
                self.tmux.respawn(d["tmux"], folder, cmd)
            return self.get(sid)
        try:
            os.remove(os.path.join(self.home, "state", sid + ".json"))
        except OSError:
            pass
        cmd = self.with_secrets(sid, cmd)
        self.trust.prepare(sid, d["cwd"], d.get("repo_id") or "", d["tool"])
        if d["state"] == "missing":
            self.tmux.new_session(d["tmux"], d["cwd"], cmd, env=self.session_env(sid))
        else:
            self.tmux.respawn(d["tmux"], d["cwd"], cmd)
        return self.get(sid)

    def stop(self, sid: str, reason: str = "") -> dict:
        """The owner stops a session (its Stop button): what it was doing is kept, like a stop by an agent (Loop 51a)."""
        if self._running(sid):
            self._stop_recorded(sid, "owner", "you", reason)
        else:
            self.tmux.kill(self.tmux_name(sid))
        return self.get(sid)

    # ---------------------------------------------------------------- Loop 51a: stopping a session, said and kept
    # Owner, 2026-12-02: « stop_session natif pour sessions autorisées, interne/externe et enfants, arrêt propre avec
    # état final et conservation du contexte, politique explicite pour descendants et sessions actives … pas de
    # suppression implicite ». A stop ends the session's terminal; its record, its conversation (resume brings it back)
    # and its Brain key stay. Archive and remove stay the owner's.
    def _running(self, sid: str) -> bool:
        t = self.tmux.sessions().get(self.tmux_name(sid))
        return t is not None and not t.pane_dead

    def _ancestors(self, sid: str) -> set:
        out, seen = set(), set()
        cur = (self.store.get(sid) or {}).get("parent", "")
        while cur and cur not in seen:
            seen.add(cur)
            out.add(cur)
            cur = (self.store.get(cur) or {}).get("parent", "")
        return out

    def client_reaches(self, client: dict, sid: str) -> bool:
        """A session the client started, or one started under it (its descendants)."""
        mine = {r["id"] for r in self.store.all() if r.get("client") == client["id"]}
        return sid in mine or bool(self._ancestors(sid) & mine)

    def stoppable_by(self, sid: str, by: str = "", client: dict | None = None, mode: str = "stop") -> dict:
        """The session, when `by` (a session of Agent Manager) or `client` (from outside) may stop or interrupt it:
        an agent, its descendants; a client, the sessions it started and theirs. Otherwise why not."""
        rec = self.store.get(sid)
        if not rec:
            raise KeyError(sid)
        if client is None and not by:
            raise PermissionError("only a session of Agent Manager, or a client the owner made, may stop a session")
        if by and not self.store.get(by):
            raise PermissionError("only a session of Agent Manager may stop a session")
        if by and by == sid:
            raise PermissionError("a session does not stop itself: end your turn instead")
        if rec.get("archived"):
            raise PermissionError("this session is archived: the owner put it away")
        if rec.get("role") == "orchestrator":
            raise PermissionError("the orchestrator is the owner's: only the owner stops it")
        if self.sandboxes.by_session(sid):
            raise PermissionError("this session runs on a cloud machine: pause the machine (stop_machine) or ask the owner")
        loan = self.loan_of(sid)
        if by and loan and loan["attached"]:
            raise PermissionError("this session is lent to a client who holds it now: the owner takes it back first")
        if client is not None:
            if client["level"] != "drive":
                raise PermissionError("this client may only read (level read)")
            if loan and loan["client_id"] == client["id"] and not self.client_reaches(client, sid):
                if mode != "interrupt":
                    raise PermissionError("a session lent to you may be interrupted, never stopped: give it back (detach_session)")
                if not loan["attached"]:
                    raise PermissionError("this session is lent to you: take it first (attach_session)")
                return rec
            if not self.client_reaches(client, sid):
                raise PermissionError("you may only stop sessions you started and the sessions they started; "
                                      "the owner stops the others in Agent Manager")
        elif by not in self._ancestors(sid):
            raise PermissionError("you may only stop sessions you started (and the sessions they started); "
                                  "the owner stops the others in Agent Manager")
        return rec

    @staticmethod
    def _reason(text: str) -> str:
        text = "".join(c for c in str(text or "") if c == " " or (ord(c) >= 32 and ord(c) != 127)).strip()
        return text[:300]

    @one_start
    def _stop_recorded(self, sid: str, by: str, by_name: str, reason: str) -> dict:
        """Ends the session's terminal after writing down what it was doing (masked: what a client may read)."""
        from .mcp_clients import mask
        d = self.get(sid)
        known = self.known_secret_hashes()
        screen = "\n".join(self._screen_tail(sid).rstrip("\n").splitlines()[-30:])
        final = {"activity": d.get("activity", ""), "message": mask(str(d.get("message") or ""), known),
                 "conversation": self.last_conversation(sid) or str(d.get("conversation") or ""),
                 "pending_approval": d.get("activity") == "approval", "screen": mask(screen, known)}
        self.tmux.kill(self.tmux_name(sid))   # tmux hangs up: the agent ends, its conversation is already on disk
        at = time.time()
        self.store.update(sid, stopped_at=at, stopped_by=by, stopped_by_name=by_name, stop_reason=reason,
                          final_state=json.dumps(final, ensure_ascii=False))
        self._log(sid, {"by": by, "stopped": reason or "(no reason given)"})
        return {"id": sid, "name": d["name"], "at": at, "by_name": by_name, "reason": reason, "final": final}

    def stop_by(self, sid: str, mode: str = "stop", reason: str = "", descendants: str = "refuse",
                by: str = "", client: dict | None = None) -> dict:
        """stop_session (MCP). interrupt: Escape (Ctrl-C in a shell), the session keeps running. stop: its terminal
        ends, what it was doing is kept, resume brings it back on its conversation. A session with sessions still
        running under it is not stopped, unless descendants is « cascade »: then the deepest go first, each kept."""
        rec = self.stoppable_by(sid, by, client, mode)
        if by:
            who, who_name = by, str((self.store.get(by) or {}).get("name", ""))
        else:
            who, who_name = "client:" + client["id"], str(client["name"])
        reason = self._reason(reason)
        if mode == "interrupt":
            if not self._running(sid):
                raise ValueError("this session is not running")
            self.tmux.run("send-keys", "-t", self.tmux_name(sid), "C-c" if rec["tool"] in ("shell", "terminal") else "Escape")
            self._log(sid, {"by": who, "interrupted": reason or "(no reason given)"})
            return {"interrupted": sid, "name": rec["name"], "note": "its current turn is interrupted; it keeps running"}
        if mode != "stop":
            raise ValueError("mode: interrupt or stop")
        if descendants not in ("refuse", "cascade"):
            raise ValueError("descendants: refuse or cascade")
        under = [d for d in self.descendants(sid) if self._running(d["id"])]
        if under and descendants != "cascade":
            raise ValueError("sessions still run under it: " + ", ".join(f"« {d['name']} » ({d['id']})" for d in under)
                             + ". Stop them first, or ask again with descendants: cascade")
        if any(self.sandboxes.by_session(d["id"]) for d in under):
            raise PermissionError("a session under it runs on a cloud machine: the owner stops that one")
        if not under and not self._running(sid):   # Loop 57: idempotent, said, nothing done
            return {"stopped": [], "already_stopped": True, "id": sid, "name": rec["name"],
                    "note": "this session has already ended: nothing done (restart_session or resume brings it back)"}
        order = sorted(under, key=lambda d: -self.depth_of(d["id"])) + ([rec] if self._running(sid) else [])
        return {"stopped": [self._stop_recorded(d["id"], who, who_name, reason) for d in order],
                "note": "ended, nothing deleted: resume or restart_session brings each one back on its conversation"}

    def _clear_stop(self, sid: str) -> None:
        if (self.store.get(sid) or {}).get("stopped_at"):
            self.store.update(sid, stopped_at=0, stopped_by="", stopped_by_name="", stop_reason="", final_state="")

    @one_start
    def remove(self, sid: str) -> None:
        rec = self.store.get(sid) or {}
        sb = self.sandboxes.by_session(sid)
        if sb and sb["first"]:
            raise ValueError("this session has a cloud sandbox: destroy it first in Sandboxes")
        if sb:
            self._leave_sandbox(sb, sid)
        if self.brain and rec.get("brain_client"):
            self.brain.revoke(rec["brain_client"])  # its key stops working at once
        self.tmux.kill(self.tmux_name(sid))
        self.store.delete(sid)
        shutil.rmtree(os.path.join(self.home, "sessions", sid), ignore_errors=True)
        shutil.rmtree(os.path.join(self.home, "terminals", sid), ignore_errors=True)   # Loop 56
        try:
            os.remove(os.path.join(self.home, "state", sid + ".json"))
        except OSError:
            pass

    # ---------------------------------------------------------------- cloud sandboxes (Loop 13)
    def _leave_sandbox(self, sb: dict, sid: str) -> None:
        """Loop 40: an added session leaves its sandbox: its tmux session in the machine is closed when the machine
        can be reached (aside, never waited for), its record removed. Its worktree and files stay in the machine."""
        name = self.sandboxes.seat(sb["id"], sid)["tmux"]
        self.sandboxes.drop_session(sid)
        sbx = self.sandboxes

        def close() -> None:
            try:
                from .sandbox_ops import ssh_run
                ssh_run(sbx, sb["id"], f"tmux kill-session -t {name} 2>/dev/null; true", 40)
            except Exception:
                pass
        if sb.get("machine"):
            import threading
            threading.Thread(target=close, daemon=True).start()

    def create_sandbox_session(self, name: str, tool: str, grp: str, repo: str, brain: bool, on: str = "", parent: str = "",
                               secrets: list | None = None, expert: str = "", size: str = "", persist: bool = False,
                               mcps: list | None = None) -> dict:
        if tool not in TOOLS or tool == "terminal":   # Loop 56: a terminal only through Terminals.start
            raise ValueError(f"unknown tool: {tool}")
        if not NAME_OK.match(name or ""):
            raise ValueError("a name of 1 to 60 characters")
        if on:  # Loop 40: one more session on a sandbox that is there already: no new machine
            return self._add_to_sandbox(on, name.strip(), tool, grp, parent, secrets=secrets, expert=expert, mcps=mcps)
        rec = self.store.add(name.strip(), tool, "/work", grp, repo_id=repo, parent=parent)
        # what the machine gets at its first connection: written before the terminal starts (Loops 43, 45, 49b); a child
        # of an agent never more than its parent (Loop 46: its level is passed to the tool in the machine)
        self.store.update(rec["id"], secrets=json.dumps(self._clean_secrets(secrets or [])), expert=expert,
                          mcps=json.dumps(list(mcps or [])),
                          **({"level": self.level_for("", grp, parent)} if parent else {}))
        try:
            sb = self.sandboxes.create(rec["id"], size=size, repo_id=repo, persist=persist)
        except Exception:
            self.store.delete(rec["id"])
            raise
        if brain and self.brain and tool in ("claude", "codex"):
            cid = self.brain.connect(rec["name"] + " ☁")
            if cid:
                self.store.update(rec["id"], brain_client=cid)
                self.sandboxes._set(sb["id"], brain_client=cid)
        self.tmux.new_session(self.tmux_name(rec["id"]), self.home, [sys.executable or "python3", SANDBOX_ATTACH, sb["id"]],
                              env=self.session_env(rec["id"]))
        return self.get(rec["id"])

    def create_online_session(self, name: str, tool: str, grp: str, port: int, volume_gb: int = 1, size: str = "",
                              repo: str = "", brain: bool = True, secrets: list | None = None, expert: str = "",
                              parent: str = "", persist: bool = False) -> dict:
        """Loop 41: an Online machine (its own Fly app, a volume, 443 toward `port` once exposed) and its first
        session, the one that works on the service. Private until the owner exposes it."""
        if tool not in TOOLS or tool == "terminal":   # Loop 56: a terminal only through Terminals.start
            raise ValueError(f"unknown tool: {tool}")
        if expert:   # Loop 45: an Online machine's first session may work as an expert (its secrets go with it)
            e = self.experts.expert(expert)
            missing = [n for n in e["secrets"] if not self.vault.exists(n)]
            if missing:
                raise ValueError("add these secrets in Keys › Secrets first: " + ", ".join(missing))
            secrets = list(dict.fromkeys(list(secrets or []) + e["secrets"]))
        name = self.sandboxes.check_name(name)   # Loop 48: a name is optional, a volume too (none: a sandbox in its own app)
        rec = self.store.add((name or "cloud machine")[:60], tool, "/work", grp or ("Online" if volume_gb else "Cloud"), repo_id=repo, parent=parent)
        self.store.update(rec["id"], expert=expert, **({"level": self.level_for("", grp, parent)} if parent else {}))
        if secrets:   # Loop 43: written before its terminal first connects, so the machine has them from the start
            self.store.update(rec["id"], secrets=json.dumps(self._clean_secrets(secrets)))
        try:
            if int(volume_gb):
                sb = self.sandboxes.create_online(rec["id"], name, int(port or 0), size, int(volume_gb), repo, persist)
            else:
                sb = self.sandboxes._new_machine(rec["id"], "sandbox", name, size, 0, repo, int(port or 0), persist)
        except Exception:
            self.store.delete(rec["id"])
            raise
        if brain and self.brain and tool in ("claude", "codex"):
            cid = self.brain.connect(rec["name"])
            if cid:
                self.store.update(rec["id"], brain_client=cid)
                self.sandboxes._set(sb["id"], brain_client=cid)
        self.tmux.new_session(self.tmux_name(rec["id"]), self.home, [sys.executable or "python3", SANDBOX_ATTACH, sb["id"]],
                              env=self.session_env(rec["id"]))
        return self.get(rec["id"])

    # ---------------------------------------------------------------- agents and cloud machines (Loop 46)
    def machine_owner_root(self, sb: dict) -> str:
        """The root session a machine belongs to: its first session's root (the owner's own machines: that session)."""
        return self.root_of(sb["session_id"]) if sb.get("session_id") else ""

    def agent_machines(self, sid: str) -> list[dict]:
        """Every live machine, as an agent sees it: no secret, and « yours » when it may act on it."""
        root = self.root_of(sid)
        out = []
        for row in self.sandboxes.overview()["sandboxes"]:
            if row["destroyed"]:
                continue
            on = row.get("online") or {}
            out.append({"id": row["id"], "kind": row.get("kind", "sandbox"), "state": row["state"], "size": row["size"],
                        "region": row["region"], "sessions": row.get("sessions", []), "repo": self._repo_name(row.get("repo_id", "")),
                        "yours": False, "exposed": bool(on.get("exposed")), "url": on.get("url", ""), "port": on.get("port", 0),
                        "cost_today": row.get("cost_today", 0.0)})
        for m in out:   # an agent's own machines: their first session descends from its root (never the owner's own)
            sb = self.sandboxes.get(m["id"])
            first = self.store.get(sb["session_id"]) or {}
            m["yours"] = bool(first.get("parent")) and self.root_of(sb["session_id"]) == root
        return out

    _mr_cache: tuple = (0.0, [])

    def _pending_machine_requests(self) -> list[dict]:
        """Read at most once a second (the list describes every session every 2 seconds)."""
        now = time.monotonic()
        if now - self._mr_cache[0] > 1.0:
            self._mr_cache = (now, self.machine_requests.pending())
        return self._mr_cache[1]

    def _own_machine(self, sid: str, sbid: str) -> dict:
        sb = self.sandboxes.get(sbid)
        first = self.store.get(sb["session_id"]) or {}
        if sb["destroyed"] or not first.get("parent") or self.root_of(sb["session_id"]) != self.root_of(sid):
            raise PermissionError("not one of your machines: only machines your session (or its root) asked for")
        return sb

    def machine_request(self, sid: str, kind: str, params: dict) -> dict:
        """An agent asks; the owner decides in the app. Checked now: what it asks for is possible and within caps."""
        from .machine_requests import KINDS, MAX_PER_ROOT
        from .sandboxes import PRICES, DEFAULT_SIZE
        if kind not in KINDS:
            raise ValueError("create, destroy or expose")
        if not self.store.get(sid):
            raise KeyError(sid)
        p: dict = {}
        if kind == "create":
            root = self.root_of(sid)
            mine = [m for m in self.agent_machines(sid) if m["yours"]]
            # waiting for the owner or being done (a request approved without asking is « running » for a minute)
            waiting = [r for r in self.machine_requests.active() if r["kind"] == "create" and self.root_of(r["sid"]) == root]
            if len(mine) + len(waiting) >= MAX_PER_ROOT:
                raise ValueError(f"at most {MAX_PER_ROOT} machines per root session (with the requests waiting)")
            mk = str(params.get("kind", "sandbox"))
            if mk not in ("sandbox", "online"):
                raise ValueError("kind: sandbox (private) or online (can face the internet once exposed)")
            tool = str(params.get("tool", "shell"))
            if tool not in TOOLS or tool == "terminal":   # Loop 56: a terminal only through Terminals.start
                raise ValueError(f"unknown tool: {tool}")
            size = str(params.get("size") or self.sandboxes.config("size", DEFAULT_SIZE))
            if size not in PRICES:
                raise ValueError("a size of: " + ", ".join(PRICES))
            if not self.sandboxes.status()["ready"]:
                raise ValueError("cloud machines are not prepared (the owner builds the image in Sandboxes)")
            repo = str(params.get("repo", ""))
            repo_name = self._repo_name(repo) if repo else ""
            if repo and not repo_name:
                raise ValueError(f"no connected repository {repo}")
            held = self.secrets_of(sid)
            want = [str(x) for x in params.get("secrets") or []]
            expert = str(params.get("expert", ""))
            if expert:
                want = list(dict.fromkeys(want + self.experts.expert(expert)["secrets"]))
            beyond = [n for n in want if n not in held]
            if beyond:   # an agent never gets a secret it does not hold already
                raise ValueError("secrets your session was not given: " + ", ".join(beyond))
            name = str(params.get("name", "") or "cloud " + mk)[:60]
            if not NAME_OK.match(name):
                raise ValueError("a name of 1 to 60 characters")
            p = {"kind": mk, "name": name, "tool": tool, "size": size, "repo": repo, "repo_name": repo_name, "expert": expert,
                 "secrets": want, "month": PRICES[size], "persist": bool(params.get("persistent"))}
            if mk == "online":
                p.update(online_name=self.sandboxes.check_name(str(params.get("online_name") or "")[:30]),
                         port=int(params.get("port") or 0), volume_gb=int(params.get("volume_gb", 1)))
        else:
            sb = self._own_machine(sid, str(params.get("sandbox", "")))
            if kind == "expose" and self.sandboxes.door_kind(sb) == "none":
                raise ValueError("this sandbox was made before machines had a door: it stays private")
            first = self.store.get(sb["session_id"]) or {}
            port = int(params.get("port") or sb.get("port") or 0) if kind == "expose" else int(sb.get("port") or 0)
            if kind == "expose" and not port:
                raise ValueError("port: the port of your machine to bind to its public URL")
            p = {"sandbox": sb["id"], "label": first.get("name", sb["id"]), "app": sb["app"], "port": port}
        req = self.machine_requests.add(sid, kind, p)
        self._mr_cache = (0.0, [])
        by = self.machines_auto_for(sid)
        if by:   # the owner said so for this agent: approved at once, kept in the requests with who allowed it
            self.machine_requests.set(req["id"], params=json.dumps({**p, "approved_by": "without asking (Permissions of « %s »)"
                                                                  % (self.store.get(by) or {}).get("name", by)}))
            self.decide_machine_request(req["id"], True)
            req = self.machine_requests.get(req["id"])
        from .machine_requests import describe
        self._log(sid, {"machine_request": [req["id"], kind]})
        return {**req, "what": describe(req)}

    def machines_auto_for(self, sid: str) -> str:
        """The session (itself or an ancestor) whose machine requests the owner lets through without asking, or ''."""
        seen = set()
        while sid and sid not in seen:
            seen.add(sid)
            rec = self.store.get(sid) or {}
            if rec.get("machines_auto"):
                return sid
            sid = rec.get("parent", "")
        return ""

    def set_machines_auto(self, sid: str, on: bool) -> dict:
        """The owner's choice (Permissions): this agent and the sessions under it ask for machines without waiting for
        an answer, for when the owner drives it from afar. The limits stay: own machines, two per root session, the
        monthly budget, secrets it holds."""
        if not self.store.get(sid):
            raise KeyError(sid)
        self.store.update(sid, machines_auto=int(bool(on)))
        self._log(sid, {"machines_auto": bool(on)})
        return {"id": sid, "machines_auto": bool(on)}

    def decide_machine_request(self, rid: str, approve: bool) -> dict:
        """The owner's answer (from the app). Approved, it runs aside: a machine takes up to a minute."""
        from .machine_requests import run_later
        req = self.machine_requests.get(rid)
        if req["status"] != "pending":
            raise ValueError("already answered")
        self._mr_cache = (0.0, [])
        if not approve:
            self.machine_requests.set(rid, status="refused", decided=time.time())
            return self.machine_requests.get(rid)
        self.machine_requests.set(rid, status="running", decided=time.time())
        run_later(lambda: self._run_machine_request(rid))
        return self.machine_requests.get(rid)

    def _run_machine_request(self, rid: str) -> None:
        req = self.machine_requests.get(rid)
        p, sid = req["params"], req["sid"]
        try:
            if req["kind"] == "create":
                if p["kind"] == "online":
                    # an Online machine's name is in its address: the session is named after it
                    d = self.create_online_session(p["online_name"], p["tool"], "", int(p["port"]), int(p["volume_gb"]), p["size"],
                                                   p.get("repo", ""), True, p.get("secrets") or [], p.get("expert", ""), parent=sid,
                                                   persist=bool(p.get("persist")))
                else:
                    d = self.create_sandbox_session(p["name"], p["tool"], "", p.get("repo", ""), True, parent=sid,
                                                    secrets=p.get("secrets") or [], expert=p.get("expert", ""), size=p["size"],
                                                    persist=bool(p.get("persist")))
                sb = self.sandboxes.by_session(d["id"]) or {}
                result = {"session": d["id"], "sandbox": sb.get("id", ""), "kind": p["kind"]}
            elif req["kind"] == "destroy":
                on = self.sandboxes.sessions_on(p["sandbox"])
                self.sandboxes.destroy(p["sandbox"], True, self.brain)
                for x in on:
                    self.tmux.kill(self.tmux_name(x))
                result = {"destroyed": p["sandbox"]}
            else:   # Loop 48: the port the agent named bound to the machine's public URL (its door set, then its addresses)
                from .sandbox_ops import ssh_run
                result = self.sandboxes.bind(p["sandbox"], int(p.get("port") or 0), True, lambda i, c: ssh_run(self.sandboxes, i, c))
            self.machine_requests.set(rid, status="done", result=result)
        except Exception as e:   # said to the agent and to the owner
            self.machine_requests.set(rid, status="failed", result={"error": str(e)[:300]})

    def agent_machine_action(self, sid: str, sbid: str, act: str) -> dict:
        """Done at once on the agent's own machine: stop (saves money), start (within the budget), unexpose."""
        sb = self._own_machine(sid, sbid)
        if act == "stop":
            self.sandboxes.stop(sb["id"])
        elif act == "start":
            self.sandboxes.guard_new()   # the monthly budget holds for starting again too
            self.sandboxes.start(sb["id"])
        elif act == "unexpose":
            from .sandbox_ops import ssh_run
            self.sandboxes.unbind(sb["id"], lambda i, c: ssh_run(self.sandboxes, i, c))
        else:
            raise ValueError("stop, start or unexpose")
        return next((m for m in self.agent_machines(sid) if m["id"] == sb["id"]), {"id": sb["id"]})

    # ---------------------------------------------------------------- GitHub's CLI (Loop 42)
    def github_terminal(self, what: str) -> dict:
        """Logging in or out of gh happens in a terminal the owner sees: a shell session here, the command typed in
        it, the owner answers (the browser code, the account). The app never sees the token."""
        cmd = self.github.command(what)
        d = self.create("GitHub " + ("login" if what == "login" else "logout"), "shell", "~", "", brain=False)
        time.sleep(0.4)  # the shell's prompt first
        self.tmux.send_text(self.tmux_name(d["id"]), cmd)
        self.github.forget()
        return self.get(d["id"])

    def _owner_repo(self, rid: str) -> tuple[dict, str]:
        r = self.repos.get(rid)
        if r["host_kind"] != "github":
            raise ValueError("gh adds deploy keys on GitHub only")
        from .repos import parse_url
        return r, parse_url(r["url"])[1].removesuffix(".git")

    def github_deploy_key(self, rid: str, write: bool) -> dict:
        """The repository's own key added as its deploy key by gh, then checked with that key (git ls-remote)."""
        r, owner_repo = self._owner_repo(rid)
        got = self.github.add_deploy_key(owner_repo, self.repos.key_path(rid) + ".pub", f"Agent Manager GD · {r['name']}", write)
        return {"repo": self.repos.check(rid), "deploy_key": got}

    def github_key_state(self, rid: str) -> dict:
        r, owner_repo = self._owner_repo(rid)
        return self.github.deploy_key(owner_repo, self.repos.key_path(rid) + ".pub")

    def github_create(self, name: str, visibility: str = "private", description: str = "", local_path: str = "",
                      write: bool = True) -> dict:
        """A new repository on GitHub (private unless chosen), connected here with its own key, added as its deploy
        key (write access by default: agents push their branches), and checked."""
        made = self.github.create_repo(name, visibility, description)
        r = self.repos.add(made["url"], local_path, name)
        try:
            out = self.github_deploy_key(r["id"], write)
        except ValueError as e:
            return {"created": made, "repo": self.repos.get(r["id"]), "deploy_key": {"found": False, "error": str(e)}}
        return {"created": made, **out}

    def _add_to_sandbox(self, sbid: str, name: str, tool: str, grp: str, parent: str = "", secrets: list | None = None,
                        expert: str = "", mcps: list | None = None) -> dict:
        """Its own tmux session in the machine, its own git worktree when the sandbox holds a repository and the
        tool is an agent (two agents never edit one checkout), the sandbox's Second Brain (one per machine)."""
        sb = self.sandboxes.get(sbid)
        if sb["destroyed"]:
            raise ValueError("this sandbox was destroyed")
        first = self.store.get(sb["session_id"]) or {}
        if parent and not self.store.get(parent):
            raise ValueError(f"unknown parent session: {parent}")
        rec = self.store.add(name, tool, "/work", grp or first.get("grp", ""), parent=parent, repo_id=sb["repo_id"])
        self.store.update(rec["id"], secrets=json.dumps(self._clean_secrets(secrets or [])), expert=expert,
                          mcps=json.dumps(list(mcps or [])), **({"level": self.level_for("", grp, parent)} if parent else {}))
        try:
            self.sandboxes.add_session(sbid, rec["id"], worktree=tool in ("claude", "codex"))
        except Exception:
            self.store.delete(rec["id"])
            raise
        self.tmux.new_session(self.tmux_name(rec["id"]), self.home, self._attach_cmd({**sb, "first": False}, rec["id"]),
                              env=self.session_env(rec["id"]))
        return self.get(rec["id"])

    # ---------------------------------------------------------------- history, resume, fork (Loop 5)
    def _repo_name(self, rid: str) -> str:
        if not rid:
            return ""
        try:
            return self.repos.get(rid, fresh=False)["name"]   # a name: no git command (the list asks every 2 s)
        except KeyError:
            return ""

    def repo_branches(self, rid: str) -> dict:
        """The repository's branch map, with the open sessions that work in each branch's folder."""
        data = self.repos.branches(rid)
        if not data.get("read") or not data.get("base"):
            return data
        by_folder: dict[str, list[dict]] = {}
        for s in self.store.history():
            if s.get("archived") or s.get("repo_id") != rid and not s.get("worktree"):
                continue
            folder = s.get("worktree") or s.get("cwd") or ""
            if folder:
                by_folder.setdefault(os.path.realpath(folder), []).append({"id": s["id"], "name": s["name"]})
        for b in [data["base"]] + data["branches"]:
            b["sessions"] = by_folder.get(os.path.realpath(b["worktree"]), []) if b["worktree"] else []
        return data

    def repo_sessions(self, rid: str) -> list[dict]:
        return [{"id": r["id"], "name": r["name"], "archived": r["archived"], "created": r["created"]}
                for r in self.store.history() if r.get("repo_id") == rid]

    def last_conversation(self, sid: str) -> str:
        snap = self._snap()
        if snap and sid in snap["recs"]:
            return snap["convs"].get(sid, "")
        convs = self.store.conversations(sid)
        return convs[0]["conversation"] if convs else ""

    def _launch(self, d: dict, cmd: list[str]) -> None:
        try:
            os.remove(os.path.join(self.home, "state", d["id"] + ".json"))
        except OSError:
            pass
        there = self._in_sandbox(d)
        if there:   # its terminal reaches the sandbox, where tmux keeps the agent and its conversation
            cmd = there[0]
            d = {**d, "cwd": there[1]}
        else:
            cmd = self.with_secrets(d["id"], cmd)
            self.trust.prepare(d["id"], d["cwd"], d.get("repo_id") or "", d["tool"])
        if d["state"] in ("missing", "archived") or d["tmux"] not in self.tmux.sessions():
            self.tmux.new_session(d["tmux"], d["cwd"], cmd, env=self.session_env(d["id"]))
        else:
            self.tmux.respawn(d["tmux"], d["cwd"], cmd)

    @one_start
    def resume(self, sid: str, conversation: str = "") -> dict:
        """Starts the session again on its own conversation (the latest one unless told), so no context is lost."""
        self._revived.pop(sid, None)
        self._clear_stop(sid)
        d = self.get(sid)
        if d["tool"] in ("shell", "terminal"):
            return self.restart(sid)
        conv = conversation or self.last_conversation(sid)
        if conversation and conversation not in [c["conversation"] for c in self.store.conversations(sid)]:
            raise ValueError("not a conversation of this session")
        if d.get("archived"):
            self.store.update(sid, archived=0, archived_at=0)
        self._unpark_brain_key(sid)
        d = self.get(sid)
        self._launch(d, self.command_for(d, "resume", conv))
        return self.get(sid)

    @one_start
    def revive(self, sid: str, by: str, fresh: bool = False) -> dict:
        """restart_session (MCP): another session brings back one that has ended, any session, the owner's too.
        The owner keeps control (owner, 2026-11-16: « ok pour l'outil restart_session pour toutes les sessions. Mais
        on garde le contrôle »): only a session that has ended or is gone is started again, never one that runs
        (its work is never cut); an archived one stays archived (the owner put it away); a session of Agent Manager
        asks, never a tool from outside; and the session shows who brought it back, and when.
        It starts again on its own conversation (no context lost), or a fresh one when asked."""
        caller = self.store.get(by) if by else None
        if not caller:
            raise ValueError("only a session of Agent Manager can bring a session back")
        if by == sid:
            raise ValueError("a session cannot bring itself back")
        d = self.get(sid)
        if d["state"] == "archived":
            raise ValueError("this session is archived: the owner put it away, only the owner brings it back")
        if d["state"] == "running":
            raise ValueError("this session is running: it is never stopped nor restarted by another session, only by the owner")
        plain = d["tool"] in ("shell", "terminal")
        out = self.restart(sid) if fresh or plain else self.resume(sid)
        self._revived[sid] = {"by": by, "by_name": caller.get("name", ""), "at": time.time(), "fresh": bool(fresh or plain)}
        return {**out, "revived": self._revived[sid]}

    def fork(self, sid: str, name: str = "", conversation: str = "") -> dict:
        """A new session continuing a copy of this session's conversation (same tool, folder and group)."""
        d = self.get(sid)
        if d["tool"] in ("shell", "terminal"):
            raise ValueError("a shell has no conversation to fork")
        conv = conversation or self.last_conversation(sid)
        if not conv and d["tool"] == "claude":
            raise ValueError("no conversation recorded yet for this session")
        rec = self.store.add((name or d["name"] + " (fork)").strip()[:60], d["tool"], d["cwd"], d["grp"], parent=sid)
        if d.get("brain_client"):
            self._connect_brain(rec, rec["name"])
            if d.get("brain_document"):  # a fork keeps documenting, with a key of its own
                self.store.update(rec["id"], brain_document=1)
        src = self.store.get(sid) or {}
        if src.get("secrets", "[]") != "[]":   # the owner forks it: the fork keeps the secrets it was given
            self.store.update(rec["id"], secrets=src["secrets"])
        self.trust.prepare(rec["id"], rec["cwd"], src.get("repo_id") or "", d["tool"])
        self.tmux.new_session(self.tmux_name(rec["id"]), rec["cwd"], self.with_secrets(rec["id"], self.command_for(rec, "fork", conv)),
                              env=self.session_env(rec["id"]))
        return self.get(rec["id"])

    # ---------------------------------------------------------------- wrap up (Loop 7)
    _wrapping: dict = {}   # session id -> (start time, summary path, archive afterwards)

    def wrap_up(self, sid: str, archive: bool = True) -> dict:
        """Asks the agent to write its own summary (and propose it to the Second Brain with its own key); when it is
        done, the summary is kept with the session (History) and the session is archived."""
        d = self.get(sid)
        self._no_hidden_sandbox(sid)
        if d["tool"] in ("shell", "terminal"):
            raise ValueError("a shell has no conversation to summarise")
        if d["state"] != "running":
            raise ValueError("start the session first (Resume), then wrap it up")
        folder = os.path.join(self.home, "sessions", sid)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, time.strftime("summary-%Y%m%d-%H%M%S.md"))
        brain = BRAIN_HINT.format(name=d["name"], date=time.strftime("%Y-%m-%d")) if d.get("brain") else ""
        self._wrapping[sid] = ((time.time(), time.monotonic()), path, archive)
        self.tmux.send_text(self.tmux_name(sid), WRAPUP_PROMPT.format(path=path, brain=brain))
        return {**self.get(sid), "summary_path": path}

    def check_wrapups(self) -> list[str]:
        """Called regularly: a wrap-up is finished when the summary file exists and the agent is no longer working."""
        finished = []
        for sid, (start, path, archive) in list(self._wrapping.items()):
            rec = self.store.get(sid)
            if not rec:
                self._wrapping.pop(sid, None)
                continue
            hs = self.hook_state(sid)
            settled = hs.get("state") in ("done", "waiting", "idle") and _after(start, hs, 1.0, hook_first=True)
            waited = time.monotonic() - start[1]
            if os.path.exists(path) and (settled or waited > 900):
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read().strip()[:20000]
                self.store.add_summary(sid, self.last_conversation(sid), rec["cwd"], path, text)
                self._wrapping.pop(sid, None)
                if archive:
                    self.archive(sid)
                finished.append(sid)
            elif waited > 1800:  # gave up: the session stays as it is
                self._wrapping.pop(sid, None)
        return finished

    def _no_hidden_sandbox(self, sid: str) -> None:
        """Loop 16: a sandbox always has its session in the list; archiving it would hide a running cost. An added
        session (Loop 40) may go: the first one keeps the sandbox in the list."""
        sb = self.sandboxes.by_session(sid)
        if sb and sb["first"]:
            raise ValueError("this session has a cloud sandbox: destroy the sandbox first (it shows the work not pushed), "
                             "then archive or wrap up")

    @one_start
    def archive(self, sid: str) -> dict:
        """Out of the way but never forgotten: the record and every conversation id stay (History)."""
        self.get(sid)
        self._no_hidden_sandbox(sid)
        sb = self.sandboxes.by_session(sid)
        if sb:  # an added session (the first one was refused above): its tmux in the machine closes with it
            self._leave_sandbox(sb, sid)
        self.tmux.kill(self.tmux_name(sid))
        self.store.update(sid, archived=1, archived_at=time.time())
        self._park_brain_key(sid)
        return self.get(sid)

    # ---------------------------------------------------------------- Brain keys of archived sessions (Loop 51e)
    def _park_brain_key(self, sid: str) -> bool:
        """Loop 51e (owner, 2026-12-03: « oui, retire la clé d'une session archivée … pas de clé là »): an archived
        session holds no Brain key. Its key is revoked in the Brain; the session remembers it had one (brain_parked),
        so Resume makes it a new one, documenting as before. A key a cloud machine shares with other sessions is only
        let go, not revoked. If the Brain does not answer, the key stays recorded and is tried again later."""
        rec = self.store.get(sid) or {}
        cid = rec.get("brain_client", "")
        if not cid or not rec.get("archived"):
            return False
        shared = any(sb.get("brain_client") == cid and not sb.get("destroyed") for sb in self.sandboxes.all()) or \
            any(r["id"] != sid and r.get("brain_client") == cid for a in (False, True) for r in self.store.all(archived=a))
        if not shared:
            if not (self.brain and self.brain.revoke(cid)):
                return False
        self.store.update(sid, brain_client="", brain_direct=0, brain_parked=1)
        self._log(sid, {"by": "owner", "brain_key": "taken back (archived)"})
        return True

    _last_park = 0.0

    def park_archived_keys(self, force: bool = False) -> int:
        """At most every ten minutes: archived sessions that still hold a key (archived before Loop 51e, or the Brain
        was away) give it back."""
        if not self.brain or (not force and time.time() - self._last_park < 600):
            return 0
        self._last_park = time.time()
        return sum(1 for r in self.store.all(archived=True) if r.get("brain_client") and self._park_brain_key(r["id"]))

    def _unpark_brain_key(self, sid: str) -> None:
        """Resume of a session archived with a key: it gets a new one (named as before), and the owner's trust if on."""
        rec = self.store.get(sid) or {}
        if not rec.get("brain_parked") or rec.get("brain_client"):
            return
        self.store.update(sid, brain_parked=0)
        self._connect_brain(rec)
        self._trust_key(sid)

    def history(self, query: str = "") -> list[dict]:
        return [{**r, "tool_label": TOOLS.get(r["tool"], {}).get("label", r["tool"])} for r in self.store.history(query)]

    # ---------------------------------------------------------------- git worktrees (Loop 5C)
    @staticmethod
    def _git(cwd: str, *args: str, check: bool = True) -> str:
        from . import safegit   # Loop 56 hardening: no fsmonitor, hook, filter or external diff of the repository's
        out = safegit.run(cwd, *args, timeout=30)
        if check and out.returncode != 0:
            raise ValueError("git " + args[0] + ": " + (out.stderr.strip() or out.stdout.strip())[:300])
        return out.stdout.strip()

    def _git_top(self, cwd: str) -> str:
        """The top folder of the git repository holding `cwd`, or '' outside one."""
        try:
            return self._git(cwd, "rev-parse", "--show-toplevel", check=False) or ""
        except Exception:
            return ""

    def _add_worktree(self, cwd: str, name: str) -> tuple[str, str]:
        root = self._git(cwd, "rev-parse", "--show-toplevel")
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "session"
        base_path = f"{root}-worktrees/{slug}"
        path, n = base_path, 2
        while os.path.exists(path) or self._git(root, "rev-parse", "--verify", "--quiet", f"am/{os.path.basename(path)}", check=False):
            path, n = f"{base_path}-{n}", n + 1
        self._git(root, "worktree", "add", "-b", f"am/{os.path.basename(path)}", path)
        return path, root

    def worktree_status(self, sid: str) -> dict:
        d = self.get(sid)
        if not d.get("worktree"):
            return {"worktree": ""}
        branch = self._git(d["worktree"], "rev-parse", "--abbrev-ref", "HEAD")
        target = self._git(d["base_repo"], "rev-parse", "--abbrev-ref", "HEAD")
        dirty = self._git(d["worktree"], "status", "--porcelain")
        ahead = int(self._git(d["base_repo"], "rev-list", "--count", f"{target}..{branch}") or 0)
        return {"worktree": d["worktree"], "base_repo": d["base_repo"], "branch": branch, "target": target,
                "uncommitted": len([x for x in dirty.splitlines() if x.strip()]), "commits_ahead": ahead}

    def finish(self, sid: str, merge: bool, delete_branch: bool) -> dict:
        """Ends a worktree session: optionally merges its branch into the repository's current branch, then removes
        the worktree. Refused while changes are uncommitted; a merge that conflicts is undone."""
        st = self.worktree_status(sid)
        if not st["worktree"]:
            raise ValueError("this session has no worktree of its own")
        if st["uncommitted"]:
            raise ValueError(f"{st['uncommitted']} uncommitted change(s) in the worktree: commit or discard them first")
        merged = False
        if merge and st["commits_ahead"]:
            if self._git(st["base_repo"], "status", "--porcelain"):
                raise ValueError("the main checkout has uncommitted changes: merge refused")
            from . import safegit
            named = safegit.programs_in_config(st["base_repo"])
            if named:   # an agent can write the shared .git/config: a merge would run what it names
                raise ValueError("the repository's config names programs a merge could run (" + ", ".join(named[:5])
                                 + "): merge it yourself after checking them")
            out = safegit.run(st["base_repo"], "merge", "--no-edit", st["branch"], timeout=60, filters=False)
            if out.returncode != 0:
                safegit.run(st["base_repo"], "merge", "--abort", timeout=30, filters=False)
                raise ValueError("the merge conflicts; nothing was changed: " + (out.stdout + out.stderr).strip()[:300])
            merged = True
        self.tmux.kill(self.tmux_name(sid))
        self._git(st["base_repo"], "worktree", "remove", st["worktree"])
        deleted = False
        if delete_branch:
            from . import safegit
            deleted = safegit.run(st["base_repo"], "branch", "-d", st["branch"], timeout=30).returncode == 0  # -d: never deletes unmerged work
        self.store.update(sid, archived=1, archived_at=time.time(), cwd=st["base_repo"], worktree="")
        return {"merged": merged, "branch_deleted": deleted, "branch": st["branch"], "target": st["target"]}

    # ---------------------------------------------------------------- diff review (Loop 8)
    def diff(self, sid: str, mode: str = "uncommitted") -> dict:
        from . import review
        d = self.get(sid)
        if mode not in ("uncommitted", "session", "branch"):
            raise ValueError("mode: uncommitted, session or branch")
        target = ""
        if mode == "branch":
            if not d.get("worktree"):
                raise ValueError("this session has no git branch of its own: use « uncommitted » or « since start »")
            target = self._git(d["base_repo"], "rev-parse", "--abbrev-ref", "HEAD")
        return {**review.diff(d["cwd"], mode, d.get("start_commit", ""), target), "comments": self.store.comments(sid)}

    def send_review(self, sid: str) -> dict:
        from . import review
        d = self.get(sid)
        if d["state"] != "running":
            raise ValueError("the session is not running: Resume it first")
        open_ = [c for c in self.store.comments(sid) if c["status"] == "open"]
        if not open_:
            raise ValueError("no open comment to send")
        self.tmux.send_text(self.tmux_name(sid), review.compose(open_))
        for c in open_:
            self.store.set_comment(c["id"], status="sent")
        return {"sent": len(open_)}

    def tree(self) -> dict:
        """Groups in order, each with its sessions in order; sessions without a group first."""
        items = self.list()
        groups = [{"name": "", "folded": False, "sessions": [s for s in items if not s["grp"]]}]
        for g in self.store.groups():
            groups.append({"name": g["name"], "folded": bool(g["folded"]), "level": g.get("level", ""), "access": g.get("access", ""),
                           "sessions": [s for s in items if s["grp"] == g["name"]]})
        return {"groups": groups}

    def move(self, sid: str, grp: str, index: int) -> None:
        self.get(sid)
        if grp and not NAME_OK.match(grp):
            raise ValueError("a group name of 1 to 60 characters")
        self.store.move(sid, grp.strip(), index)

    def rename(self, sid: str, name: str) -> dict:
        if not NAME_OK.match(name or ""):
            raise ValueError("a name of 1 to 60 characters")
        self.get(sid)
        self.store.update(sid, name=name.strip())
        return self.get(sid)


def _q(s: str) -> str:
    if s and all(c.isalnum() or c in "-_./=:@%+," for c in s):
        return s
    return "'" + s.replace("'", "'\\''") + "'"
