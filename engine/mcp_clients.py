"""Loop 50: clients of Agent Manager's MCP from outside, each with a level (the Second Brain's model).

Owner, 2026-12-02: « c'est un petit peu la même chose que j'aimerais faire avec toi pour que je puisse donner accès à
ton MCP à notre ChatGPT … oui, on peut copier le modèle du brain ».

A client (ChatGPT, through OpenAI's tunnel, for one) is made by the owner in the app. It gets its own token, written
in <home>/mcp-clients/<id>.token (0600) for the command that starts the MCP server (`mcp_agents.py --client <id>`);
the engine keeps only its SHA-256. With that token the engine answers only the /client routes, and only those its
level allows; the engine's own token never leaves the computer's files.

Levels:
- read: the sessions (list, state), their screens with secrets masked, the experts' names.
- drive: read, plus starting Claude Code or Codex sessions of its own in the repositories ticked for it, writing to
  those, and only those; their level never above the client's cap. Never a shell, a cloud machine, a port, an
  expert's secrets, nor a session it did not start. Loop 56: a governed terminal (allowlisted programs, no shell)
  only when the owner ticks « opens terminals » in its card and allows programs and repositories (engine/terminal.py).
Revoking deletes the token at once: the next call gets 401.

Loop 51b: each client has a launch profile, the defaults and the ceiling of the sessions it starts: the level (at most
its cap), the Second Brain, documenting, Claude Code's Remote Control, and the MCP servers and experts the owner ticked
for it. A call may narrow it, never widen it. A client made before Loop 51 keeps its Loop 50 behaviour (no Remote
Control, no documenting by default) until the owner accepts the new defaults in its card.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing

LEVELS = ("read", "drive")
CAPS = ("ask", "edits", "auto")          # never « full » nor « config » for a client from outside
NAME_OK = re.compile(r"^[\w .·'-]{1,40}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS mcp_clients (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'read',
    cap TEXT NOT NULL DEFAULT 'edits',
    repos TEXT NOT NULL DEFAULT '[]',
    token_sha256 TEXT NOT NULL,
    created REAL NOT NULL,
    revoked REAL NOT NULL DEFAULT 0,
    last_call REAL NOT NULL DEFAULT 0,
    calls INTEGER NOT NULL DEFAULT 0
);
"""

# Loop 51c: a session the owner lends to a client. One active loan per session; the client takes it (attach) to write
# to it, gives it back (detach); the owner takes it back at any time (revoked_at), or it ends by itself (expires_at).
DELEG_SCHEMA = """
CREATE TABLE IF NOT EXISTS mcp_delegations (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    granted_at REAL NOT NULL,
    expires_at REAL NOT NULL DEFAULT 0,
    revoked_at REAL NOT NULL DEFAULT 0,
    attached_at REAL NOT NULL DEFAULT 0
);
"""

# Loop 51b: the launch profile of a client's sessions. A new client gets DEFAULT_PROFILE; one made before Loop 51 has
# none stored and keeps LEGACY_PROFILE (its Loop 50 behaviour) until the owner accepts the new defaults.
# Loop 53: provision (new repositories, Repos › Provisioning by clients) is a permission of its own, off for every client.
# Loop 56: terminal (governed terminals, Repos › Terminals for clients) is a permission of its own, off for every client.
# Loop 58: secrets are names of the owner's vault (Keys) this client may give its sessions; never values; none by default.
# Loop 57: lifecycle (close, restore, cleanup of sessions) is a permission of its own, off for every client:
# « own » its sessions and theirs, « owner » the owner's sessions too (never another client's).
DEFAULT_PROFILE = {"level": "", "brain": True, "document": True, "remote": True, "mcps": [], "experts": [], "provision": False,
                   "terminal": False, "lifecycle": "off", "secrets": []}
LEGACY_PROFILE = {"level": "", "brain": True, "document": False, "remote": False, "mcps": [], "experts": [], "provision": False,
                  "terminal": False, "lifecycle": "off", "secrets": []}


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class McpClients:
    def __init__(self, path: str, home: str):
        self.path = path
        self.folder = os.path.join(home, "mcp-clients")
        with closing(self._db()) as db, db:
            db.executescript(SCHEMA)
            db.executescript(DELEG_SCHEMA)
            if "profile" not in {r[1] for r in db.execute("PRAGMA table_info(mcp_clients)")}:   # Loop 51b
                db.execute("ALTER TABLE mcp_clients ADD COLUMN profile TEXT NOT NULL DEFAULT ''")

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def token_path(self, cid: str) -> str:
        return os.path.join(self.folder, cid + ".token")

    @staticmethod
    def _out(r: sqlite3.Row) -> dict:
        d = dict(r)
        d.pop("token_sha256", None)
        d["repos"] = json.loads(d.get("repos") or "[]")
        stored = d.pop("profile", "") or ""
        d["profile_legacy"] = not stored
        d["profile"] = McpClients._profile_out(json.loads(stored) if stored else LEGACY_PROFILE, d.get("cap", "edits"))
        return d

    @staticmethod
    def _profile_out(p: dict, cap: str) -> dict:
        """A profile as used: every key present, its level never above the cap (lowering the cap lowers it too)."""
        out = {**LEGACY_PROFILE, **{k: v for k, v in (p or {}).items() if k in LEGACY_PROFILE}}
        if out["level"] and (out["level"] not in CAPS or CAPS.index(out["level"]) > CAPS.index(cap if cap in CAPS else "edits")):
            out["level"] = ""
        return out

    @staticmethod
    def _profile_check(p: dict, cap: str) -> str:
        """The profile the owner sets, checked: the level at most the cap, booleans, names."""
        if not isinstance(p, dict):
            raise ValueError("profile: an object")
        unknown = [k for k in p if k not in DEFAULT_PROFILE]
        if unknown:
            raise ValueError("profile: unknown " + ", ".join(sorted(unknown)))
        out = {**DEFAULT_PROFILE, **p}
        lvl = str(out["level"] or "")
        if lvl and lvl not in CAPS:
            raise ValueError("profile level: ask, edits or auto (or empty: its cap)")
        if lvl and CAPS.index(lvl) > CAPS.index(cap):
            raise ValueError(f"profile level « {lvl} » is above its cap « {cap} »")
        for k in ("brain", "document", "remote", "provision", "terminal"):
            if not isinstance(out[k], bool):
                raise ValueError(f"profile {k}: true or false")
        if out["lifecycle"] not in ("off", "own", "owner"):
            raise ValueError("profile lifecycle: off, own or owner")
        for k in ("mcps", "experts", "secrets"):
            if not isinstance(out[k], list) or not all(isinstance(x, str) and 0 < len(x) <= 80 for x in out[k]):
                raise ValueError(f"profile {k}: a list of names")
            out[k] = list(dict.fromkeys(out[k]))
        out["level"] = lvl
        return json.dumps(out, ensure_ascii=False)

    def all(self) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT * FROM mcp_clients WHERE revoked = 0 ORDER BY created").fetchall()
        return [self._out(r) for r in rows]

    def get(self, cid: str) -> dict:
        with closing(self._db()) as db:
            r = db.execute("SELECT * FROM mcp_clients WHERE id = ? AND revoked = 0", (cid,)).fetchone()
        if not r:
            raise KeyError(cid)
        return self._out(r)

    @staticmethod
    def _check(level: str, cap: str, repos: list) -> tuple[str, str, str]:
        if level not in LEVELS:
            raise ValueError("level must be read or drive")
        if cap not in CAPS:
            raise ValueError("cap must be ask, edits or auto")
        return level, cap, json.dumps([str(r) for r in dict.fromkeys(repos or [])])

    def add(self, name: str, level: str = "read", cap: str = "edits", repos: list | None = None) -> dict:
        name = (name or "").strip()
        if not NAME_OK.match(name):
            raise ValueError("a name of 1 to 40 characters (letters, digits, spaces)")
        level, cap, rj = self._check(level, cap, repos or [])
        cid = secrets.token_hex(5)
        token = secrets.token_urlsafe(32)
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        fd = os.open(self.token_path(cid), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(token)
        with closing(self._db()) as db, db:
            db.execute("INSERT INTO mcp_clients (id, name, level, cap, repos, token_sha256, created, profile) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (cid, name, level, cap, rj, _sha(token), time.time(), self._profile_check(DEFAULT_PROFILE, cap)))
        return self.get(cid)

    def set(self, cid: str, level: str | None = None, cap: str | None = None, repos: list | None = None,
            profile: dict | None = None) -> dict:
        """Its level, cap, repositories, and (Loop 51b) its launch profile: a dict of the keys to change, or
        {"accept_defaults": true} to take the new defaults. The profile's level stays at most the cap."""
        cur = self.get(cid)
        level, cap, rj = self._check(level or cur["level"], cap or cur["cap"], cur["repos"] if repos is None else repos)
        pj = None
        if profile is not None:
            if profile.get("accept_defaults"):
                pj = self._profile_check({**DEFAULT_PROFILE, "mcps": cur["profile"]["mcps"], "experts": cur["profile"]["experts"],
                                          "provision": cur["profile"]["provision"], "terminal": cur["profile"]["terminal"]}, cap)
            else:
                pj = self._profile_check({**cur["profile"], **profile}, cap)
        elif not cur["profile_legacy"]:   # a lower cap lowers the profile's level with it
            pj = json.dumps(self._profile_out(cur["profile"], cap), ensure_ascii=False)
        with closing(self._db()) as db, db:
            db.execute("UPDATE mcp_clients SET level = ?, cap = ?, repos = ? WHERE id = ?", (level, cap, rj, cid))
            if pj is not None:
                db.execute("UPDATE mcp_clients SET profile = ? WHERE id = ?", (pj, cid))
        return self.get(cid)

    # ---------------------------------------------------------------- Loop 51c: sessions lent by the owner
    @staticmethod
    def _loan_out(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["attached"] = bool(d["attached_at"])
        return d

    def loans(self, cid: str = "", sid: str = "") -> list[dict]:
        """The active loans (not taken back, not expired), of a client or of a session."""
        q, args = "SELECT * FROM mcp_delegations WHERE revoked_at = 0 AND (expires_at = 0 OR expires_at > ?)", [time.time()]
        if cid:
            q, args = q + " AND client_id = ?", args + [cid]
        if sid:
            q, args = q + " AND session_id = ?", args + [sid]
        with closing(self._db()) as db:
            return [self._loan_out(r) for r in db.execute(q + " ORDER BY granted_at", args).fetchall()]

    def lend(self, cid: str, sid: str, hours: float = 0) -> dict:
        self.get(cid)
        if self.loans(sid=sid):
            raise ValueError("this session is already lent: take it back first")
        lid = secrets.token_hex(5)
        now = time.time()
        with closing(self._db()) as db, db:
            db.execute("INSERT INTO mcp_delegations (id, client_id, session_id, granted_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                       (lid, cid, sid, now, now + float(hours) * 3600 if hours and float(hours) > 0 else 0))
            return self._loan_out(db.execute("SELECT * FROM mcp_delegations WHERE id = ?", (lid,)).fetchone())

    def take_back(self, sid: str, cid: str = "") -> int:
        with closing(self._db()) as db, db:
            q, args = "UPDATE mcp_delegations SET revoked_at = ? WHERE session_id = ? AND revoked_at = 0", [time.time(), sid]
            if cid:
                q, args = q + " AND client_id = ?", args + [cid]
            return db.execute(q, args).rowcount

    def set_attached(self, cid: str, sid: str, on: bool) -> dict:
        loan = next(iter(self.loans(cid=cid, sid=sid)), None)
        if not loan:
            raise PermissionError("this session is not lent to you (list_delegations shows those that are)")
        with closing(self._db()) as db, db:
            db.execute("UPDATE mcp_delegations SET attached_at = ? WHERE id = ?", (time.time() if on else 0, loan["id"]))
        return self.loans(cid=cid, sid=sid)[0]

    def revoke(self, cid: str) -> dict:
        self.get(cid)
        with closing(self._db()) as db, db:
            db.execute("UPDATE mcp_clients SET revoked = ? WHERE id = ?", (time.time(), cid))
            db.execute("UPDATE mcp_delegations SET revoked_at = ? WHERE client_id = ? AND revoked_at = 0", (time.time(), cid))
        try:
            os.remove(self.token_path(cid))
        except OSError:
            pass
        return {"ok": True, "clients": self.all()}

    def authenticate(self, header: str) -> dict | None:
        """The client a « Bearer <token> » header belongs to, or None (unknown or revoked)."""
        if not header.startswith("Bearer "):
            return None
        got = _sha(header[7:].strip())
        with closing(self._db()) as db:
            rows = db.execute("SELECT * FROM mcp_clients WHERE revoked = 0").fetchall()
        for r in rows:
            if hmac.compare_digest(r["token_sha256"], got):
                with closing(self._db()) as db, db:
                    db.execute("UPDATE mcp_clients SET last_call = ?, calls = calls + 1 WHERE id = ?", (time.time(), r["id"]))
                return self._out(r)
        return None


# ------------------------------------------------------------------ masking secrets in what a client reads
_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_\-]{16,}"),                 # OpenAI, Anthropic (sk-ant-…), Stripe
    re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),          # GitHub
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),                   # Slack
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                              # AWS access key id
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),                         # Google API key
    re.compile(r"\bFlyV1 [A-Za-z0-9_+/=,\-]{20,}"),                   # Fly.io
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),   # a JWT
]
_BEARER = re.compile(r"(?i)\b(bearer|token|authorization:)\s+[A-Za-z0-9._~+/=\-]{12,}")
_ASSIGN = re.compile(r"(?i)\b([A-Z0-9_]*(KEY|TOKEN|SECRET|PASSWORD|PASSWD|PWD|CREDENTIALS?)[A-Z0-9_]*)(\s*[=:]\s*)(['\"]?)([^\s'\"]{6,})")
_WORD = re.compile(r"[^\s'\"=:,;()\[\]{}<>`]{8,}")
MASK = "••••"


def mask(text: str, known: set[str] | None = None) -> str:
    """The text with what looks like a secret replaced by ••••: known values (by their SHA-256, never kept in clear),
    then the well-known shapes (API keys, tokens, private keys, NAME_KEY=value). Best effort, never a guarantee."""
    if not text:
        return text
    if known:
        def hide(m: re.Match) -> str:
            w = m.group(0)
            core = w.rstrip(".!?")   # a value at the end of a sentence
            return MASK + w[len(core):] if _sha(w) in known or _sha(core) in known else w
        text = _WORD.sub(hide, text)
    for p in _PATTERNS:
        text = p.sub(MASK, text)
    text = _BEARER.sub(lambda m: m.group(1) + " " + MASK, text)
    return _ASSIGN.sub(lambda m: m.group(1) + m.group(3) + m.group(4) + MASK, text)
