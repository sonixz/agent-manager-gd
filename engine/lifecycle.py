"""Loop 57: a session's lifecycle, from the app and from a client the owner allows, without ever deleting anything.

Owner, 2026-12-06 (Second Brain 889d0bde214f4fed): many obsolete sessions; control their lifecycle from ChatGPT and
from the app; list by activity and age; stop, close/archive finished ones without destructive deletion; restore;
optional cleanup with express confirmation. « Ne traite PAS stop comme delete ». Excluded: work in progress, tunnels,
the Second Brain and independent services, Remote Control sessions, branches with unpushed commits.
Owner, 2026-12-20: sessions of the client by default, the owner's sessions only on explicit authorisation; no
deletion of data or git through MCP.

Words (plan eb658fab0dfa4f15):
- interrupt: Escape / Ctrl-C, it keeps running (stop_session mode interrupt).
- stop: its terminal ends; record, conversation and Brain key stay; resume brings it back. Idempotent.
- close: stop + archive (History): its Brain key is revoked (Loop 51e), restore gives it a new one. Idempotent.
- restore: out of History, back in the list; with start, it resumes on its conversation (or a fresh one).
- remove (delete) stays the owner's, in the app only: never here.

Protections (a session that has one is never closed by a client nor by a cleanup; each is named):
busy (working, asking, approval, trust question), self / ancestors / running descendants, the orchestrator, a cloud
machine, a loan, the owner's « keep » pin, a service by its name (tunnel, Second Brain, MCP Test Server, IPO...),
Remote Control (unless explicitly included), a folder with uncommitted changes, commits on no remote, a worktree
branch not merged into its repository's branch.

Every decision (done, refused, skipped) is written to audit/lifecycle.jsonl. Plans live in memory only: an engine
restart forgets them, which is the safe side."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time

from . import safegit

BUSY = {"working", "approval", "waiting", "awaiting_trust", "starting", "wrapping"}
SERVICE = re.compile(r"(?i)tunnel|second[\s_-]*brain|mcp[\s_-]*test[\s_-]*server|\bipo\b|\bservice\b")
LIFECYCLE_MODES = ("off", "own", "owner")
PLAN_LIFE_S = 600          # a cleanup plan expires after ten minutes (steady clock)
PLAN_MAX = 50              # at most this many sessions in one plan
STATES = ("running", "ended", "missing", "archived")


def _now_wall() -> float:
    return time.time()


class Lifecycle:
    def __init__(self, sessions):
        self.s = sessions
        self._lock = threading.Lock()
        self._plans: dict[str, dict] = {}
        self._git_cache: dict[str, tuple[float, dict]] = {}
        self._seen_busy: dict[str, float] = {}
        # Gate 55–62: each time a session is acted on or seen busy, its count goes up. A plan's fingerprint holds it,
        # so a session used after the plan is skipped even when WSL's wall clock went back (its time then did not move).
        self._acts: dict[str, int] = {}
        self.audit_path = os.path.join(sessions.home, "audit", "lifecycle.jsonl")

    # ------------------------------------------------------------------ audit
    def audit(self, entry: dict) -> None:
        line = json.dumps({"time": _now_wall(), **entry}, ensure_ascii=False)
        with self._lock:
            os.makedirs(os.path.dirname(self.audit_path), mode=0o700, exist_ok=True)
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def history(self, limit: int = 50) -> list[dict]:
        try:
            with open(self.audit_path, encoding="utf-8") as f:
                lines = f.readlines()[-limit:]
        except OSError:
            return []
        out = []
        for ln in lines:
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
        return out

    # ------------------------------------------------------------------ real last activity
    def observe(self, rec: dict, activity: str) -> None:
        """Called by describe(): a session seen busy now is active now. Written at most every 30 s per session."""
        if activity not in BUSY:
            return
        now = time.monotonic()
        if now - self._seen_busy.get(rec["id"], -1e9) < 30:
            return
        self._seen_busy[rec["id"]] = now
        try:
            self._mark(rec["id"])
        except Exception:
            pass

    def touch(self, sid: str) -> None:
        """Something was done to it (a message sent, started, resumed): that is activity too."""
        self._seen_busy.pop(sid, None)
        self._mark(sid)

    def _mark(self, sid: str) -> None:
        """Activity now: counted, and its time written never earlier than the one already there or its creation
        (the wall clock steps back on WSL; a later act must never look older)."""
        self._acts[sid] = self._acts.get(sid, 0) + 1
        rec = self.s.store.get(sid) or {}
        floor = max(float(rec.get("last_activity") or 0), float(rec.get("created") or 0))
        self.s.store.update(sid, last_activity=max(_now_wall(), floor + 0.001))

    def last_activity(self, d: dict) -> tuple[float, str]:
        """The latest of: seen busy or acted on (recorded), the agent's own last event (its hook file), its creation.
        Never « alive », and a stop is not activity: a session idle for days stays idle for days."""
        cands = [(float(d.get("last_activity") or 0), "seen busy or acted on"), (float(d.get("created") or 0), "created")]
        try:
            hs = self.s.hook_state(d["id"])
            cands.append((float(hs.get("time", 0) or 0), "its agent's last event"))
        except Exception:
            pass
        return max(cands, key=lambda c: c[0])

    # ------------------------------------------------------------------ git state of its folder
    def git_state(self, d: dict) -> dict:
        """Uncommitted changes, commits on no remote, worktree branch not merged: read-only, no program of the
        repository's own (safegit), cached 30 s."""
        folder = d.get("worktree") or d.get("cwd") or ""
        if not folder or not os.path.isdir(folder) or d.get("cwd") == "/work":
            return {}
        hit = self._git_cache.get(folder)
        if hit and time.monotonic() - hit[0] < 30:
            return hit[1]
        out: dict = {}
        top = safegit.run(folder, "rev-parse", "--show-toplevel", timeout=10, filters=False)
        if top.returncode == 0:
            st = safegit.run(folder, "status", "--porcelain", timeout=20)
            out["dirty"] = len([x for x in st.stdout.splitlines() if x.strip()]) if st.returncode == 0 else -1
            un = safegit.run(folder, "rev-list", "--count", "HEAD", "--not", "--remotes", timeout=20, filters=False)
            out["unpushed"] = int(un.stdout.strip() or 0) if un.returncode == 0 and un.stdout.strip().isdigit() else 0
            br = safegit.run(folder, "rev-parse", "--abbrev-ref", "HEAD", timeout=10, filters=False)
            out["branch"] = br.stdout.strip() if br.returncode == 0 else ""
            if d.get("worktree") and d.get("base_repo") and os.path.isdir(d["base_repo"]):
                tgt = safegit.run(d["base_repo"], "rev-parse", "--abbrev-ref", "HEAD", timeout=10, filters=False).stdout.strip()
                if tgt and out["branch"]:
                    n = safegit.run(d["base_repo"], "rev-list", "--count", f"{tgt}..{out['branch']}", timeout=20, filters=False)
                    out["unmerged"] = int(n.stdout.strip() or 0) if n.returncode == 0 and n.stdout.strip().isdigit() else 0
                    out["target"] = tgt
        self._git_cache[folder] = (time.monotonic(), out)
        return out

    # ------------------------------------------------------------------ who may do what
    @staticmethod
    def mode_of(client: dict) -> str:
        m = str((client.get("profile") or {}).get("lifecycle", "off") or "off")
        return m if m in LIFECYCLE_MODES else "off"

    def allowed(self, client: dict) -> dict:
        """my_profile.lifecycle: on or not, and why."""
        mode = self.mode_of(client)
        why = ""
        if client.get("level") != "drive":
            why = "this client may only read (level read)"
        elif mode == "off":
            why = "the owner has not allowed this client to close, restore, resume or clean up sessions (its card in Agent Manager: Lifecycle)"
        return {"on": not why, "mode": mode, "why": why,
                "reaches": {"off": "nothing", "own": "the sessions you started and theirs",
                            "owner": "the sessions you started and theirs, and the owner's own sessions (never another client's)"}[mode],
                "never": "delete, remove a worktree or a branch, merge: those stay the owner's, in Agent Manager"}

    def reaches(self, client: dict, sid: str) -> bool:
        """The client's own sessions and theirs, History included (Sessions.client_reaches sees the list only)."""
        recs = self.s.store.all(False) + self.s.store.all(True)
        mine = {r["id"] for r in recs if r.get("client") == client["id"]}
        return sid in mine or bool(self.s._ancestors(sid) & mine)

    def check_access(self, d: dict, client: dict | None) -> str:
        """'' when the caller may act on this session, otherwise why not. None: the owner (the app)."""
        if client is None:
            return ""
        a = self.allowed(client)
        if not a["on"]:
            return a["why"]
        if self.reaches(client, d["id"]):
            return ""
        if d.get("client"):
            return "this session belongs to another client"
        if a["mode"] == "owner":
            return ""
        return ("the owner's sessions are not yours to close or restore (the owner may allow it on your card: "
                "Lifecycle › the owner's sessions too)")

    # ------------------------------------------------------------------ protections
    def protections(self, d: dict, include_remote_control: bool = False, by: str = "") -> list[dict]:
        out: list[dict] = []
        add = lambda reason, detail: out.append({"reason": reason, "detail": detail})  # noqa: E731
        sid = d["id"]
        running = d.get("state") == "running"
        if running and d.get("activity") in BUSY:
            add("busy", f"it is {d.get('activity')}: work in progress is never cut")
        if by and (sid == by or sid in self.s._ancestors(by)):
            add("self", "the session asking, or one above it")
        if d.get("role") == "orchestrator":
            add("orchestrator", "the orchestrator is the owner's")
        under = [x for x in self.s.descendants(sid) if self.s._running(x["id"])]
        if under:
            add("descendants", "sessions still run under it: " + ", ".join(x["name"] for x in under[:5]))
        if self.s.sandboxes.by_session(sid) or d.get("cwd") == "/work":
            add("cloud", "it runs on a cloud machine: the owner pauses or destroys the machine")
        loan = self.s.loan_of(sid)
        if loan:
            add("loan", "it is lent to a client: the owner takes it back first")
        if d.get("keep"):
            add("keep", "the owner pinned it (keep)")
        if SERVICE.search(f"{d.get('name', '')} {d.get('grp', '')}"):
            add("service", "its name says it is a service (tunnel, Second Brain, MCP Test Server, IPO...): the owner closes it")
        if d.get("remote_control") and not include_remote_control:
            add("remote_control", "Remote Control is on: include it explicitly (include_remote_control) to close it")
        g = self.git_state(d)
        if g.get("dirty"):
            add("dirty", f"{g['dirty']} uncommitted change(s) in its folder" if g["dirty"] > 0 else "its folder's state could not be read")
        if g.get("unpushed"):
            add("unpushed", f"{g['unpushed']} commit(s) on no remote")
        if g.get("unmerged"):
            add("unmerged", f"its branch has {g['unmerged']} commit(s) not merged into {g.get('target', 'its target')}")
        return out

    # ------------------------------------------------------------------ the view
    def view(self, d: dict, client: dict | None = None, include_remote_control: bool = False, by: str = "") -> dict:
        la, src = self.last_activity(d)
        now = _now_wall()
        prot = self.protections(d, include_remote_control, by)
        access = self.check_access(d, client)
        ended = d.get("state") in ("exited", "missing")
        archived = d.get("state") == "archived"
        actions = []
        if not access:
            if d.get("state") == "running":
                actions += ["interrupt", "stop"]
            if not archived and not prot:
                actions.append("close")
            if archived:
                actions += ["restore", "restore_and_start"]
            elif ended:
                actions += ["start"] + (["resume"] if d.get("tool") in ("claude", "codex") else [])   # Loop 64
        g = self.git_state(d)
        return {"created": d.get("created", 0), "last_activity": la, "last_activity_source": src,
                "age_h": round(max(0.0, now - float(d.get("created") or now)) / 3600, 1),
                "idle_h": round(max(0.0, now - la) / 3600, 1),
                "lifecycle_state": "archived" if archived else ("ended" if ended else "running"),
                "stopped": bool(d.get("stopped_at")), "archived_at": d.get("archived_at", 0),
                "remote_control": bool(d.get("remote_control")), "keep": bool(d.get("keep")),
                "owner_session": not d.get("client"), "git": {k: g[k] for k in ("dirty", "unpushed", "unmerged", "branch") if k in g},
                "protected": prot, "actions": actions, **({"not_yours": access} if access else {})}

    def _all(self, archived: bool) -> list[dict]:
        live = self.s.tmux.sessions()
        recs = self.s.store.all(archived=archived)
        return [self.s.describe(r, live) for r in recs]

    @staticmethod
    def _bucket(d: dict) -> str:
        st = d.get("state")
        if st == "archived":
            return "archived"
        if st == "missing":
            return "missing"
        if st == "exited":
            return "ended"
        return "running"

    def select(self, f: dict, client: dict | None = None) -> list[dict]:
        """Sessions matching the filters, each with its lifecycle view. Filters: states (running, ended, missing,
        archived), activity, tool, group, name (contains), idle_more_than_h, older_than_h, mine (a client's own),
        include_remote_control."""
        states = [x for x in (f.get("states") or []) if x in STATES]
        want_arch = "archived" in states or bool(f.get("archived"))
        rows = self._all(False) + (self._all(True) if want_arch else [])
        out = []
        for d in rows:
            if states and self._bucket(d) not in states:
                continue
            if f.get("activity") and d.get("activity") not in (f["activity"] if isinstance(f["activity"], list) else [f["activity"]]):
                continue
            if f.get("tool") and d.get("tool") != f["tool"]:
                continue
            if f.get("group") and d.get("grp") != f["group"]:
                continue
            if f.get("name") and str(f["name"]).lower() not in str(d.get("name", "")).lower():
                continue
            if client is not None and f.get("mine") and not self.reaches(client, d["id"]):
                continue
            v = self.view(d, client, bool(f.get("include_remote_control")))
            if f.get("idle_more_than_h") is not None and v["idle_h"] < float(f["idle_more_than_h"]):
                continue
            if f.get("older_than_h") is not None and v["age_h"] < float(f["older_than_h"]):
                continue
            out.append((d, v))
        return out

    # ------------------------------------------------------------------ actions
    def close(self, sid: str, client: dict | None = None, reason: str = "", include_remote_control: bool = False,
              by_name: str = "") -> dict:
        """Stop (kept) + archive (History, Brain key revoked). Idempotent. Refused, with the reasons, when protected."""
        d = self.s.get(sid)
        who = self._who(client)
        access = self.check_access(d, client)
        if access:
            self.audit({"event": "close", "session": sid, "by": who, "result": "refused", "why": access})
            raise PermissionError(access)
        if d.get("state") == "archived":
            return {"id": sid, "name": d["name"], "already_archived": True, "note": "already closed: nothing done"}
        prot = self.protections(d, include_remote_control)
        if prot:
            self.audit({"event": "close", "session": sid, "by": who, "result": "refused", "protected": [p["reason"] for p in prot]})
            raise PermissionError("protected: " + "; ".join(p["detail"] for p in prot))
        reason = self.s._reason(reason)
        stopped = None
        if self.s._running(sid):
            stopped = self.s._stop_recorded(sid, who, by_name or self._who_name(client), reason or "closed")
        self.s.archive(sid)
        self.audit({"event": "close", "session": sid, "name": d["name"], "by": who, "result": "closed", "reason": reason,
                    "was": d.get("state")})
        return {"id": sid, "name": d["name"], "closed": True, "stopped": bool(stopped),
                "note": "stopped and put in History, nothing deleted: restore_session brings it back (with a new Brain key)"}

    def restore(self, sid: str, client: dict | None = None, start: bool = False, fresh: bool = False) -> dict:
        with self.s.start_lock(sid):   # Loop 64: looked at and started under one lock
            return self._restore(sid, client, start, fresh)

    def _restore(self, sid: str, client: dict | None, start: bool, fresh: bool) -> dict:
        """Out of History; with start, it starts again on its conversation (fresh: a new one). Idempotent."""
        d = self.s.get(sid)
        who = self._who(client)
        access = self.check_access(d, client)
        if access:
            self.audit({"event": "restore", "session": sid, "by": who, "result": "refused", "why": access})
            raise PermissionError(access)
        if d.get("state") == "running":
            return {"id": sid, "name": d["name"], "already_running": True, "note": "it runs: nothing done"}
        if (self.s.sandboxes.by_session(sid) or d.get("cwd") == "/work") and client is not None:
            raise PermissionError("it ran on a cloud machine: the owner brings it back")
        was_archived = d.get("state") == "archived"
        if not was_archived and not start:
            return {"id": sid, "name": d["name"], "already_restored": True, "note": "not archived: nothing done (start: true starts it)"}
        if was_archived:
            self.s.store.update(sid, archived=0, archived_at=0)
            self.s._unpark_brain_key(sid)      # Loop 51e: a new Brain key, documenting as before
        if start:
            out = self.s.restart(sid) if fresh or d["tool"] in ("shell", "terminal") else self.s.resume(sid)
            self.touch(sid)
        else:
            out = self.s.get(sid)
        self.audit({"event": "restore", "session": sid, "name": d["name"], "by": who, "result": "restored",
                    "was_archived": was_archived, "started": bool(start), "fresh": bool(fresh)})
        try:   # Loop 58: what it came back with, configured vs verified (names, never values)
            creds = self.s.credentials.view(sid)
        except Exception:
            creds = None
        return {"id": sid, "name": d["name"], "restored": was_archived, "started": bool(start),
                "state": out.get("state"), "brain": bool(out.get("brain")), "credentials": creds,
                "note": "back in the list" + (", started again on " + ("a fresh conversation" if fresh else "its conversation") if start else "")}

    def set_keep(self, sid: str, on: bool) -> dict:
        """The owner's pin (app only): a kept session is never closed by a client or a cleanup."""
        d = self.s.get(sid)
        self.s.store.update(sid, keep=1 if on else 0)
        self.audit({"event": "keep", "session": sid, "name": d["name"], "by": "owner", "on": bool(on)})
        return {"id": sid, "keep": bool(on)}

    # ------------------------------------------------------------------ cleanup: plan, then apply

    def _fingerprint(self, d: dict, v: dict) -> str:
        key = [d["id"], d.get("state"), d.get("activity"), round(float(v["last_activity"]), 0), self._acts.get(d["id"], 0), bool(d.get("remote_control")),
               bool(d.get("keep")), [p["reason"] for p in v["protected"]]]
        return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]

    def plan(self, f: dict, client: dict | None = None) -> dict:
        """A dry run: what a cleanup (close) would do, what it leaves and why. Changes nothing. The plan expires in
        ten minutes; apply needs its id and its confirmation phrase, and checks every session again."""
        if client is not None:
            a = self.allowed(client)
            if not a["on"]:
                raise PermissionError(a["why"])
        if f.get("idle_more_than_h") is None and f.get("older_than_h") is None and not f.get("states"):
            raise ValueError("name at least one filter: idle_more_than_h, older_than_h or states")
        f = {**f, "states": [x for x in (f.get("states") or ["ended", "missing", "running"]) if x != "archived"]}
        rows = self.select(f, client)
        cand, left = [], []
        for d, v in rows:
            item = {"id": d["id"], "name": d["name"], "group": d.get("grp", ""), "tool": d.get("tool"),
                    "state": d.get("state"), "activity": d.get("activity"), "idle_h": v["idle_h"], "age_h": v["age_h"],
                    "owner_session": v["owner_session"]}
            if v.get("not_yours"):
                left.append({**item, "why": [v["not_yours"]]})
            elif v["protected"]:
                left.append({**item, "why": [p["detail"] for p in v["protected"]]})
            else:
                cand.append({**item, "fingerprint": self._fingerprint(d, v)})
        cand = cand[:PLAN_MAX]
        pid = "plan-" + secrets.token_hex(5)
        phrase = f"close {len(cand)} sessions"
        body = {"filters": f, "items": [(c["id"], c["fingerprint"]) for c in cand], "by": self._who(client)}
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:20]
        with self._lock:
            now = time.monotonic()
            self._plans = {k: v for k, v in self._plans.items() if v["expires"] > now}
            self._plans[pid] = {**body, "hash": digest, "expires": now + PLAN_LIFE_S, "applied": False}
        self.audit({"event": "cleanup_plan", "plan": pid, "by": body["by"], "candidates": len(cand), "left": len(left),
                    "filters": {k: v for k, v in f.items() if k != "name"}})
        return {"plan_id": pid, "hash": digest, "action": "close", "dry_run": True,
                "expires_in_s": PLAN_LIFE_S, "expires_at": _now_wall() + PLAN_LIFE_S,
                "confirm": phrase, "would_close": cand, "left_alone": left,
                "note": "nothing was changed. To apply: cleanup_apply with plan_id, hash and confirm exactly as given, "
                        "within ten minutes; each session is checked again then, and skipped if it changed."}

    def apply(self, pid: str, digest: str, confirm: str, client: dict | None = None, include_remote_control: bool = False) -> dict:
        who = self._who(client)
        with self._lock:
            p = self._plans.get(pid)
            if not p or p["expires"] < time.monotonic():
                self._plans.pop(pid, None)
                raise ValueError("no such plan, or it expired: make a new one with cleanup_plan")
            if p["by"] != who:
                raise PermissionError("this plan is not yours")
            if p["applied"]:
                return {"plan_id": pid, "already_applied": True, "note": "this plan was applied already: nothing done"}
            if digest != p["hash"]:
                raise ValueError("the hash does not match this plan")
            want = f"close {len(p['items'])} sessions"
            if str(confirm).strip() != want:
                raise ValueError(f"confirmation: type exactly « {want} »")
            p["applied"] = True
        if client is not None and not self.allowed(client)["on"]:
            raise PermissionError(self.allowed(client)["why"])
        done, skipped = [], []
        for sid, fp in p["items"]:
            try:
                d = self.s.get(sid)
            except KeyError:
                skipped.append({"id": sid, "why": "gone"})
                continue
            v = self.view(d, client, bool(p["filters"].get("include_remote_control") or include_remote_control))
            if v.get("not_yours"):
                skipped.append({"id": sid, "name": d["name"], "why": v["not_yours"]})
            elif v["protected"]:
                skipped.append({"id": sid, "name": d["name"], "why": "now protected: " + "; ".join(x["detail"] for x in v["protected"])})
            elif self._fingerprint(d, v) != fp:
                skipped.append({"id": sid, "name": d["name"], "why": "it changed since the plan (activity or state): make a new plan"})
            else:
                try:
                    done.append(self.close(sid, client, "cleanup " + pid, bool(p["filters"].get("include_remote_control"))))
                except (PermissionError, ValueError) as e:
                    skipped.append({"id": sid, "name": d["name"], "why": str(e)[:200]})
        self.audit({"event": "cleanup_apply", "plan": pid, "by": who, "closed": [x["id"] for x in done],
                    "skipped": [x["id"] for x in skipped]})
        return {"plan_id": pid, "closed": done, "skipped": skipped,
                "note": "closed sessions are in History: restore_session brings any back. Nothing was deleted."}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _who(client: dict | None) -> str:
        return "owner" if client is None else "client:" + str(client["id"])

    @staticmethod
    def _who_name(client: dict | None) -> str:
        return "you" if client is None else str(client.get("name", ""))
