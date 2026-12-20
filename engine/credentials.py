"""Loop 58: a session's credentials, by reference, said as configured or verified, never shown.

Owner, 2026-12-20: « reprise du profil standard, paramètres launch + credentials via références locales sécurisées,
clé Brain individuelle révoquée à l'archive et neuve au restore, diagnostic/rotation sans exposer secrets; vérifier
remote/brain/document/loop0 et distinguer configuré/vérifié. Pas de widening permissions. Réutiliser provisioning
GitHub/SSH existant. »

- A secret is named, never sent: a client names vault entries (Keys › vault) the owner ticked on its card; the value
  reaches the session's environment through the existing single-use ticket launcher (secret_launch.py), never through
  MCP, a log or the Brain.
- `view()`: for each credential, configured (set up here) and verified (seen working) apart: the Second Brain key
  (its own, per session; revoked when closed, a new one at restore: Loop 51e), each secret (in the vault, given at
  its last start, changed since), the repository's SSH key (its own deploy key, Loop 42/53: the public half only).
- `rotate_brain_key()`: a new Brain key for a session that does not run (the old one revoked at once).
Every rotation and refusal goes to audit/credentials.jsonl: names and ids only."""
from __future__ import annotations

import json
import os
import threading
import time


class Credentials:
    def __init__(self, sessions):
        self.s = sessions
        self._lock = threading.Lock()
        self.audit_path = os.path.join(sessions.home, "audit", "credentials.jsonl")

    def audit(self, entry: dict) -> None:
        line = json.dumps({"time": time.time(), **entry}, ensure_ascii=False)
        with self._lock:
            os.makedirs(os.path.dirname(self.audit_path), mode=0o700, exist_ok=True)
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    # ------------------------------------------------------------------ a client names secrets, never values
    def client_secrets(self, client: dict, names) -> list[str]:
        """The secret names a client asks for its new session: each ticked on its card by the owner and present in
        the vault, or the start is refused with the reason. Never widened."""
        if names in (None, []):
            return []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ValueError("secrets: a list of names from my_profile secrets")
        allowed = (client.get("profile") or {}).get("secrets", []) or []
        beyond = [n for n in names if n not in allowed]
        if beyond:
            raise PermissionError("secrets not ticked for this client: " + ", ".join(beyond)
                                  + " (my_profile secrets lists yours; the owner ticks them on your card)")
        missing = [n for n in names if not self.s.vault.exists(n)]
        if missing:
            raise ValueError("not in the owner's vault (Keys): " + ", ".join(missing) + ": nothing was started")
        return list(dict.fromkeys(names))

    # ------------------------------------------------------------------ what it has, configured and verified
    def _given_at(self, name: str, sid: str) -> float:
        for e in self.s.vault.journal(name, limit=200):
            if e.get("event") == "given" and e.get("sid") == sid:
                return float(e.get("ts", 0) or 0)
        return 0.0

    def view(self, sid: str, check_github: bool = False) -> dict:
        rec = self.s.store.get(sid)
        if not rec:
            raise KeyError(sid)
        launch = self.s.launch_state(sid)
        conn = launch.get("connections", {})
        brain = {"configured": bool(rec.get("brain_client")), "parked": bool(rec.get("brain_parked")),
                 "state": (conn.get("second_brain") or {}).get("state", "off"),
                 "detail": (conn.get("second_brain") or {}).get("detail", "")}
        if brain["parked"]:
            brain["detail"] = "its key was revoked when it was closed; restore gives it a new one"
        secrets = []
        for n in self.s.secrets_of(sid, rec):
            d = self.s.vault.describe(n) if self.s.vault.exists(n) else {}
            given = self._given_at(n, sid)
            item = {"name": n, "configured": bool(d), "given_at": given,
                    "state": "verified" if given else ("unverified" if d else "missing"),
                    "detail": ("handed to it at its last start (single-use ticket)" if given
                               else "in the vault; not handed yet (it is given at the next start)" if d
                               else "no longer in the vault: the owner adds it again in Keys")}
            if d and given and float(d.get("changed_at") or 0) > given:
                item.update(state="stale", detail="changed in the vault since it was handed: restart the session to give it the new value")
            secrets.append(item)
        github = {"state": "off"}
        rid = rec.get("repo_id") or ""
        if rid:
            try:
                kp = self.s.repos.key_path(rid)
                github = {"repo": rid, "configured": os.path.exists(kp) and os.path.exists(kp + ".pub"),
                          "state": "unverified", "detail": "its own SSH key here; GitHub not asked (check_github: true asks it)"}
                if not github["configured"]:
                    github.update(state="off", detail="no key of its own: the owner's usual access is used")
                elif check_github:
                    k = self.s.github_key_state(rid)   # gh, over HTTPS: the public key only
                    if k.get("found") is None:
                        github.update(detail="GitHub could not be asked: " + str(k.get("error", ""))[:120])
                    else:
                        github.update(state="verified" if k["found"] else "failed", writes=k.get("write"),
                                      detail="GitHub lists its public key as a deploy key" if k["found"] else "GitHub does not list its key")
            except Exception as e:   # never fails the view; never prints a key
                github = {"repo": rid, "state": "unverified", "detail": f"not checked: {type(e).__name__}"}
        return {"id": sid, "second_brain": brain, "secrets": secrets, "github": github,
                "remote_control": conn.get("remote_control", {"state": "off"}), "document": conn.get("document", {"state": "off"}),
                "loop0": conn.get("loop0", {"state": "off"}), "differences": launch.get("differences", []),
                "note": "configured: set up here; verified: seen working; values are never shown"}

    # ------------------------------------------------------------------ rotation
    def rotate_brain_key(self, sid: str, who: str) -> dict:
        """A new Second Brain key for a session that does not run: the old one is revoked at once, the new one is
        written in its configuration and used from its next start. Refused while it runs (its agent holds the old)."""
        d = self.s.get(sid)
        rec = self.s.store.get(sid) or {}
        if d.get("state") == "running":
            self.audit({"event": "rotate_brain_key", "session": sid, "by": who, "result": "refused", "why": "running"})
            raise ValueError("it is running and its agent uses its key now: stop it first (stop_session), rotate, then resume")
        if d.get("state") == "archived":
            raise ValueError("it is closed: restore_session gives it a new key")
        if not self.s.brain:
            raise ValueError("the Second Brain is not connected to Agent Manager")
        old = rec.get("brain_client") or ""
        if not old:
            raise ValueError("it has no Second Brain key (started without the Second Brain)")
        shared = any(r["id"] != sid and r.get("brain_client") == old for a in (False, True) for r in self.s.store.all(archived=a))
        if shared:
            raise ValueError("its key is shared with another session (a cloud machine): the owner rotates it there")
        self.s.store.update(sid, brain_client="", brain_direct=0)
        self.s.brain.revoke(old)
        self.s._connect_brain(self.s.store.get(sid))
        self.s._trust_key(sid)
        new = (self.s.store.get(sid) or {}).get("brain_client", "")
        self.audit({"event": "rotate_brain_key", "session": sid, "by": who, "result": "rotated" if new else "failed"})
        if not new:
            raise ValueError("the old key was revoked but the Second Brain gave no new one (is it running?): resume asks again")
        return {"id": sid, "rotated": True, "configured": True, "verified": False,
                "note": "a new key, the old one revoked; it is verified once the session calls the Brain after its next start"}
