"""Loop 64: bring back a session whose terminal is gone (a WSL or tmux crash, a stop), checked before and after.

Owner, 2026-12-30 (Second Brain f6090f13dfd14fcb): « resume_session(id) MCP … conserver même ID, repo/branche/worktree et
profil, conversation Claude/Codex quand identifiant vérifiable … préflight, verrou atomique et idempotence, rollback sur
échec sans perdre metadata, erreurs structurées, audit sans secrets. Si reprise native impossible, signaler clairement,
proposer reprise contextuelle explicite via Brain sans prétendre à la même conversation ».

It starts nothing by itself: the launch is Sessions.resume, the owner's own Resume. What it adds is around it:
- who: a client the owner allows (Lifecycle on its card), its sessions, in a repository ticked for it, at most its cap;
- a preflight that changes nothing: folder, worktree, branch, program, tmux, conversation, a process left behind;
- the conversation is resumed only when the agent's own log of it is there, for this folder. Otherwise the answer says
  so (`native_unavailable`), and `mode: contextual`, asked for by name, starts a NEW conversation told that it is one;
- one start at a time for a session (Sessions.start_lock, shared with Resume, Restart, restart_session and restore);
- a watch after the launch: a program that ends at once is a failure, and the record is put back as it was.

Never: a running session cut or restarted, a worktree recreated, a branch changed, a permission, a level, a secret or
Claude Code's trust widened. Every decision goes to audit/lifecycle.jsonl (names and ids, no screen, no secret)."""
from __future__ import annotations

import os
import re
import shutil
import threading
import time

from . import safegit, usage

AGENTS = ("claude", "codex")
MODES = ("native", "contextual")
CONVERSATION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z-]{7,63}$")   # it becomes an argument and a file name: never an option
STOP_FIELDS = ("stopped_at", "stopped_by", "stopped_by_name", "stop_reason", "final_state", "last_activity")
DENIED = {"lifecycle_off", "not_yours", "repo_not_allowed", "above_cap", "orchestrator", "cloud", "lent"}   # HTTP 403

CONTEXT_PROMPT = (
    "Agent Manager GD: you are a NEW conversation in the session « {name} » (#{sid}). Its earlier conversation could not be "
    "resumed after its terminal was lost ({why}). You do not have it: never say that you remember it. Rebuild the context "
    "from what is written: {sources}. Then say in a few lines what you found, what looks unfinished and what you are not "
    "sure of, and wait for instructions before changing anything.")


class Refused(Exception):
    """A refusal or a failure the caller can act on: a code, what it means, what to do."""

    def __init__(self, code: str, message: str, action: str = "", **more):
        super().__init__(message)
        self.code, self.action, self.more = code, action, more

    @property
    def status(self) -> int:
        return 403 if self.code in DENIED else 500 if self.code == "launch_failed" else 409

    def body(self) -> dict:
        return {"error": str(self), "code": self.code, "action": self.action, **self.more}


class Recovery:
    SETTLE_S = 3.0    # a program that is still there after this did start
    VERIFY_S = 8.0    # how long to wait for Claude Code to say which conversation it opened

    def __init__(self, sessions):
        self.s = sessions
        self._limit = threading.Lock()              # counting the running children and starting one more: one at a time
        self._inflight: set[str] = set()
        self._expected: dict[str, tuple[int, str]] = {}   # session -> (pane pid, conversation) of its last resume here

    # ------------------------------------------------------------------ who
    def check_access(self, d: dict, client: dict) -> None:
        a = self.s.lifecycle.allowed(client)
        if not a["on"]:
            raise Refused("lifecycle_off", a["why"], "the owner chooses Lifecycle on this client's card in Agent Manager")
        why = self.s.lifecycle.check_access(d, client)
        if why:
            raise Refused("not_yours", why)
        if d.get("role") == "orchestrator":
            raise Refused("orchestrator", "the orchestrator is the owner's: only the owner starts it")
        if self.s.sandboxes.by_session(d["id"]) or d.get("cwd") == "/work":
            raise Refused("cloud", "it ran on a cloud machine: the owner brings it back")
        loan = self.s.loan_of(d["id"])
        if loan and loan["client_id"] != client["id"]:
            raise Refused("lent", "it is lent to another client: the owner takes it back first")
        if not d.get("repo_id") or d["repo_id"] not in client["repos"]:
            raise Refused("repo_not_allowed", "its repository is not ticked for this client (list_repos lists yours)",
                          "the owner ticks it on this client's card, or resumes the session in the app")
        try:
            self.s._loan_within_cap(client, d)
        except PermissionError as e:
            raise Refused("above_cap", str(e)) from None

    # ------------------------------------------------------------------ preflight: reads only
    def _folder(self, d: dict) -> tuple[list[dict], str]:
        """Its folder, its worktree, its branch as they are on disk now. Folder names only, never a whole path."""
        cwd, wt = d["cwd"], d.get("worktree") or ""
        name = os.path.basename((wt or cwd).rstrip("/"))
        if not os.path.isdir(cwd) or (wt and not os.path.isdir(wt)):
            action = "nothing was changed: the owner puts the folder back, then ask again"
            if wt and os.path.isdir(d.get("base_repo") or ""):
                b = "am/" + name
                there = safegit.run(d["base_repo"], "rev-parse", "--verify", "--quiet", "refs/heads/" + b, filters=False)
                if there.returncode == 0:
                    action = (f"its branch {b} is still in the repository: the owner may recreate the worktree at the same "
                              f"place (git worktree add <folder> {b}), then ask again; work not committed there is not in it")
            return [{"check": "worktree" if wt else "folder", "ok": False, "detail": f"« {name} » is no longer there",
                     "action": action}], ""
        top = safegit.run(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel", filters=False)
        if top.returncode != 0:
            return [{"check": "worktree" if wt else "folder", "ok": False, "detail": f"git does not read « {name} »",
                     "action": "the owner checks it (git status in the folder; git worktree repair in the repository)"}], ""
        checks = []
        if self.s.repos.owner_of(cwd) != d.get("repo_id"):
            checks.append({"check": "repo", "ok": False, "detail": f"« {name} » no longer belongs to this session's repository",
                           "action": "the owner checks the folder: another one may have taken its place"})
        if wt:
            from .workspace_trust import registered_worktrees
            ok = os.path.realpath(top.stdout.strip()) == os.path.realpath(wt) and \
                os.path.realpath(wt) in registered_worktrees(d.get("base_repo") or "")
            checks.append({"check": "worktree", "ok": ok, "detail": f"« {name} »" + ("" if ok else " is not a worktree its repository lists"),
                           **({} if ok else {"action": "the owner checks it (git worktree list; git worktree repair)"})})
        else:
            checks.append({"check": "folder", "ok": True, "detail": f"« {name} »"})
        branch = self._branch(cwd)
        checks.append({"check": "branch", "ok": True, "detail": branch or "no branch (detached): left as it is"})
        lock = safegit.run(cwd, "rev-parse", "--path-format=absolute", "--git-path", "index.lock", filters=False)
        if lock.returncode == 0 and os.path.exists(lock.stdout.strip()):
            checks.append({"check": "git_lock", "ok": True, "warning": True,
                           "detail": "git's index.lock is there: a crash may have left it; nothing removes it here"})
        return checks, branch

    @staticmethod
    def _branch(cwd: str) -> str:
        out = safegit.run(cwd, "symbolic-ref", "--quiet", "--short", "HEAD", filters=False)
        return out.stdout.strip() if out.returncode == 0 else ""

    def _conversation(self, d: dict) -> tuple[str, str]:
        """(its conversation, '') when the agent's own log of it is there for this folder; otherwise ('', why not)."""
        conv = str(self.s.hook_state(d["id"]).get("conversation") or "") or self.s.last_conversation(d["id"])
        if not conv:
            return "", "no conversation was recorded for it" + (
                " (Codex names its own at the end of its first turn)" if d["tool"] == "codex" else "")
        if not CONVERSATION.match(conv):
            return "", "the conversation recorded for it is not a valid identifier"
        found = usage.conversation_in(d["tool"], conv, d["cwd"])
        if found == "missing":
            return "", f"{d['tool_label']} has no log of its last conversation (nothing was said in it, or the log was removed)"
        if found == "elsewhere":
            return "", f"{d['tool_label']}'s log of its last conversation belongs to another folder"
        for r in self.s.store.all():
            if r["id"] != d["id"] and self.s.hook_state(r["id"]).get("conversation") == conv and self.s._running(r["id"]):
                return "", f"its conversation is open in another session (« {r['name']} »)"
        return conv, ""

    @staticmethod
    def _left_behind(sid: str, conv: str) -> list[int]:
        """Processes of this user whose command line names this session or its conversation: its agent outlived its
        terminal. Command lines only, never an environment."""
        marks = [f"/sessions/{sid}/".encode()] + ([conv.encode()] if conv else [])
        out = []
        for p in os.listdir("/proc") if os.path.isdir("/proc") else []:
            if not p.isdigit() or int(p) == os.getpid():
                continue
            try:
                if os.stat("/proc/" + p).st_uid != os.getuid():
                    continue
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    args = f.read().split(b"\0")
            except OSError:
                continue
            if any(os.path.basename(a) in (b"claude", b"codex") for a in args[:3]) and any(m in a for m in marks for a in args):
                out.append(int(p))
        return out

    def preflight(self, d: dict) -> dict:
        """Everything a resume needs, each check named. Changes nothing."""
        checks, branch = self._folder(d)
        cli = shutil.which(d["tool"])
        checks.append({"check": "cli", "ok": bool(cli), "detail": d["tool_label"] + (" is installed" if cli else " is not found on this computer"),
                       **({} if cli else {"action": f"install {d['tool_label']} or put it back on the PATH, then restart the engine"})})
        tm = self.s.tmux.available()
        checks.append({"check": "tmux", "ok": tm, "detail": "tmux is " + ("there" if tm else "not found"),
                       **({} if tm else {"action": "install tmux"})})
        conv, why = self._conversation(d)
        checks.append({"check": "conversation", "ok": bool(conv), "detail": why or "its log is there, for this folder"})
        left = self._left_behind(d["id"], conv)
        checks.append({"check": "process", "ok": not left, "detail": "no agent of it left running" if not left else
                       "its agent still runs outside its terminal (pid " + ", ".join(map(str, left)) + ")",
                       **({} if not left else {"action": "the owner ends that process first: two agents on one conversation would mix"})})
        gone = [n for n in d.get("secrets") or [] if not self.s.vault.exists(n)]
        if gone:
            checks.append({"check": "secrets", "ok": True, "warning": True, "detail": "no longer in the vault: " + ", ".join(gone)})
        base = all(c["ok"] for c in checks if c["check"] != "conversation")
        sources = (["the Second Brain"] if d.get("brain") else []) + \
            (["its own summary"] if self.s.store.summaries(sid=d["id"]) else []) + ["its folder and git history"]
        return {"checks": checks, "branch": branch, "conversation": conv, "why": why, "base": base,
                "native": base and bool(conv), "contextual": {"possible": base and not conv, "sources": sources,
                "note": "a NEW conversation in the same session, told that it is one: never the same conversation"}}

    @staticmethod
    def _public(p: dict) -> dict:
        return {"checks": p["checks"], "native": {"possible": p["native"], "conversation": p["conversation"], "why": p["why"]},
                "contextual": p["contextual"]}

    # ------------------------------------------------------------------ the call
    def resume(self, sid: str, client: dict, mode: str = "native", check_only: bool = False) -> dict:
        who = self.s.lifecycle._who(client)
        d = self.s.get(sid)
        said = {"event": "resume", "session": sid, "name": d["name"], "by": who, "mode": str(mode)[:20]}
        try:
            self.check_access(d, client)
            if mode not in MODES:
                raise Refused("bad_mode", "mode: native (its own conversation) or contextual (a new one)")
            if d["tool"] not in AGENTS:
                raise Refused("no_conversation_tool", "a shell or a terminal has no conversation to resume",
                              "restore_session with start: true opens a fresh one; a governed terminal: start_terminal with its id")
            if check_only:
                return self._check_only(d)
            with self.s.start_lock(sid):
                started = self._start(sid, client, mode)
            if "launch" not in started:   # already there, or being started: nothing was done
                self.s.lifecycle.audit({**said, "result": started["status"]})
                return started
            try:
                out = self._watch(sid, started)
            finally:
                self._inflight.discard(sid)
        except Refused as e:
            self.s.lifecycle.audit({**said, "result": "failed" if e.code == "launch_failed" else "refused", "code": e.code})
            raise
        self.s.lifecycle.audit({**said, "result": out["status"], "conversation": out["conversation"][:8],
                                "same_conversation": out["same_conversation"], "continuity": out["continuity"]})
        return out

    def _check_only(self, d: dict) -> dict:
        head = {"id": d["id"], "name": d["name"], "state": d["state"], "check_only": True}
        if d["state"] == "running":
            return {**head, "status": "already_active", "note": "it runs: resume_session would do nothing"}
        if d["state"] == "archived":
            return {**head, "status": "archived", "note": "it is in History: restore_session brings it back first"}
        p = self.preflight(d)
        return {**head, "status": "ready" if p["native"] else "contextual_only" if p["contextual"]["possible"] else "not_ready",
                "branch": p["branch"], **self._public(p), "note": "nothing was changed"}

    def _already(self, d: dict) -> dict:
        pid, conv = self._expected.get(d["id"], (0, ""))
        t = self.s.tmux.sessions().get(d["tmux"])
        conv = conv if t and t.pane_pid == pid else ""
        return {"id": d["id"], "name": d["name"], "status": "already_active", "already_active": True, "state": d["state"],
                "activity": d["activity"], **({"continuity": self._continuity(d["id"], conv)} if conv else {}),
                "note": "it runs: nothing done, its work is never cut"}

    def _continuity(self, sid: str, conv: str) -> str:
        seen = str(self.s.hook_state(sid).get("conversation") or "")
        return "unverified" if not seen else "verified" if seen == conv else "different"

    def _start(self, sid: str, client: dict, mode: str) -> dict:
        """Under the session's start lock: looks again, checks, launches. What it must undo is kept in the answer."""
        d = self.s.get(sid)
        if sid in self._inflight:
            return {"id": sid, "name": d["name"], "status": "in_progress", "in_progress": True,
                    "note": "another call is bringing it back: nothing done; session_status says when it runs"}
        self.check_access(d, client)
        if d["state"] == "running":
            return self._already(d)
        if d["state"] == "archived":
            raise Refused("archived", "it is in History, its Brain key taken back", "restore_session first, then resume_session")
        p = self.preflight(d)
        bad = [c for c in p["checks"] if not c["ok"] and c["check"] != "conversation"]
        if bad:
            raise Refused(bad[0]["check"] + "_not_ready", "not started: " + "; ".join(c["detail"] for c in bad),
                          bad[0].get("action", ""), **self._public(p))
        if mode == "native" and not p["native"]:
            raise Refused("native_unavailable", "not started: its own conversation cannot be resumed: " + p["why"],
                          "resume_session with mode: contextual starts a NEW conversation in the same session, which reads "
                          + ", ".join(p["contextual"]["sources"]) + "; or the owner picks an older conversation in History", **self._public(p))
        if mode == "contextual" and p["native"]:
            raise Refused("native_possible", "its own conversation can be resumed: a new one would lose it",
                          "resume_session without mode", **self._public(p))
        before = {"rec": self.s.store.get(sid), "hook": self._read_hook(sid), "state": d["state"], "branch": p["branch"],
                  "profile": self.s.launch_profile(sid), "conversations": {c["conversation"] for c in self.s.store.conversations(sid)},
                  "revived": self.s._revived.get(sid)}
        error = ""
        with self._limit:
            if d.get("parent"):
                try:
                    self.s.check_caps(d["parent"])
                except ValueError as e:
                    raise Refused("limit_reached", "not started: " + str(e)) from None
            try:
                if mode == "native":
                    self.s.resume(sid, p["conversation"])
                else:
                    self.s._revived.pop(sid, None)
                    self.s._clear_stop(sid)
                    self.s._launch(d, self.s.command_for(d) + [self._context_prompt(d, p)])
            except Exception as e:   # tmux, the vault, an expert that is gone…
                error = f"{type(e).__name__}: {e}"
        t = self._pane(d["tmux"])
        if t is None or (error and before["state"] == "exited" and t.pane_dead):
            self._roll_back(sid, before, 0)
            raise self._failure(error or "its terminal did not open", "")
        self._inflight.add(sid)
        new = self.s.last_conversation(sid) if mode == "contextual" and d["tool"] == "claude" else ""
        return {"launch": True, "before": before, "pid": t.pane_pid, "mode": mode, "d": d, "client": client,
                "conversation": p["conversation"] or new, "sources": p["contextual"]["sources"]}

    def _context_prompt(self, d: dict, p: dict) -> str:
        parts = []
        last = self.s.store.summaries(sid=d["id"])
        if last:
            parts.append(f"read {last[0]['path']} (the summary this session wrote)")
        if d.get("brain"):
            parts.append(f"with the second-brain tools, search « {d['name']} » and this project, and read the latest session "
                         "journal, the decisions and the open questions")
        parts.append("read git status, the branch and the latest commits of this folder")
        return CONTEXT_PROMPT.format(name=d["name"], sid=d["id"], why=p["why"], sources="; ".join(parts))

    # ------------------------------------------------------------------ after the launch
    def _pane(self, name: str):
        t = self.s.tmux.sessions().get(name)
        if t is None:   # one empty answer is not a proof: tmux may have been busy
            time.sleep(0.4)
            t = self.s.tmux.sessions().get(name)
        return t

    def _watch(self, sid: str, st: dict) -> dict:
        """Until the program has settled: still there, and for Claude Code the conversation it says it opened."""
        d, conv, start = st["d"], st["conversation"], time.monotonic()
        while True:
            t, gone = self._pane(d["tmux"]), time.monotonic() - start
            self._not_stopped(sid)
            if t is not None and t.pane_pid != st["pid"]:
                break   # the owner started it again meanwhile: theirs, left alone
            if t is None or t.pane_dead:
                screen = self.s.client_screen(sid, 15).strip() if t is not None else ""
                with self.s.start_lock(sid):   # a stop holds it from the end of the terminal to its note
                    self._not_stopped(sid)
                    self._roll_back(sid, st["before"], st["pid"])
                raise self._failure("its program ended as soon as it started", screen)
            if gone >= self.SETTLE_S and (gone >= self.VERIFY_S or d["tool"] == "codex" or not conv
                                          or self._continuity(sid, conv) != "unverified"):
                break
            time.sleep(0.25)
        now = self.s.get(sid)
        with self.s.start_lock(sid):
            self._expected[sid] = (st["pid"], conv)
            self.s._revived[sid] = {"by": self.s.lifecycle._who(st["client"]), "by_name": st["client"]["name"], "at": time.time(),
                                    "fresh": st["mode"] == "contextual"}
        self.s.lifecycle.touch(sid)
        native, cont = st["mode"] == "native", self._continuity(sid, conv) if conv else "unverified"
        branch, was = self._branch(d["cwd"]), st["before"]
        note = {"verified": "resumed: its agent says it opened the same conversation" if native else
                            "a NEW conversation in the same session, not the earlier one",
                "different": "its agent opened ANOTHER conversation than the one asked: read its screen before going on",
                "unverified": "started on its own conversation; its agent has not said yet which one it opened" if native else
                              "a NEW conversation in the same session, not the earlier one"}[cont]
        if now["activity"] == "awaiting_trust":
            note += "; it asks whether to trust its folder: only the owner answers"
        return {"id": sid, "name": now["name"], "status": "resumed" if native else "resumed_contextual", "state": now["state"],
                "activity": now["activity"], "same_conversation": native and cont != "different", "conversation": conv,
                "continuity": cont, **({} if native else {"sources": st["sources"]}),
                "kept": {"id": True, "folder": now["cwd"] == was["rec"]["cwd"] and now["worktree"] == was["rec"]["worktree"],
                         "branch": branch, "branch_same": branch == was["branch"],
                         "profile_same": self.s.launch_profile(sid) == was["profile"]},
                "profile": self.s.launch_profile(sid), "note": note}

    def _not_stopped(self, sid: str) -> None:
        rec = self.s.store.get(sid) or {}
        if not rec or rec.get("archived") or rec.get("stopped_at"):
            raise Refused("stopped_meanwhile", "it was stopped or closed while it started: left as it is now")

    def _failure(self, what: str, screen: str) -> Refused:
        from .mcp_clients import mask
        return Refused("launch_failed", "not started: " + mask(what, self.s.known_secret_hashes())[:300],
                       "its record, stop note and conversations are as they were; read `screen`, then try again or resume it in the app",
                       **({"screen": screen[-1500:]} if screen else {}))

    # ------------------------------------------------------------------ rollback
    def _hook_path(self, sid: str) -> str:
        return os.path.join(self.s.home, "state", sid + ".json")

    def _read_hook(self, sid: str) -> bytes | None:
        try:
            with open(self._hook_path(sid), "rb") as f:
                return f.read()
        except OSError:
            return None

    def _roll_back(self, sid: str, was: dict, pid: int) -> None:
        """The record as it was: who stopped it and why, its last activity, what its agent last said, and no
        conversation that never took place. Only the dead terminal this launch opened is removed, never a live one."""
        name = self.s.tmux_name(sid)
        t = self.s.tmux.sessions().get(name)
        if t is not None and not t.pane_dead:
            return   # it lives after all (someone started it): nothing of it is touched
        if t is not None and was["state"] == "missing" and t.pane_pid == pid:
            self.s.tmux.kill(name)
        self.s.store.update(sid, **{k: was["rec"][k] for k in STOP_FIELDS})
        for c in self.s.store.conversations(sid):
            if c["conversation"] not in was["conversations"] and not usage.conversation_file(c["tool"], c["conversation"]):
                self.s.store.forget_conversation(sid, c["conversation"])
        if was["hook"] is not None:
            os.makedirs(os.path.dirname(self._hook_path(sid)), exist_ok=True)
            tmp = self._hook_path(sid) + ".back"
            with open(tmp, "wb") as f:
                f.write(was["hook"])
            os.replace(tmp, self._hook_path(sid))
        if was["revived"]:
            self.s._revived[sid] = was["revived"]
