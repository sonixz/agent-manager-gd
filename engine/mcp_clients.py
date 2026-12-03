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
  expert's secrets, nor a session it did not start.
Revoking deletes the token at once: the next call gets 401.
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


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class McpClients:
    def __init__(self, path: str, home: str):
        self.path = path
        self.folder = os.path.join(home, "mcp-clients")
        with closing(self._db()) as db, db:
            db.executescript(SCHEMA)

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
        return d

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
            db.execute("INSERT INTO mcp_clients (id, name, level, cap, repos, token_sha256, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (cid, name, level, cap, rj, _sha(token), time.time()))
        return self.get(cid)

    def set(self, cid: str, level: str | None = None, cap: str | None = None, repos: list | None = None) -> dict:
        cur = self.get(cid)
        level, cap, rj = self._check(level or cur["level"], cap or cur["cap"], cur["repos"] if repos is None else repos)
        with closing(self._db()) as db, db:
            db.execute("UPDATE mcp_clients SET level = ?, cap = ?, repos = ? WHERE id = ?", (level, cap, rj, cid))
        return self.get(cid)

    def revoke(self, cid: str) -> dict:
        self.get(cid)
        with closing(self._db()) as db, db:
            db.execute("UPDATE mcp_clients SET revoked = ? WHERE id = ?", (time.time(), cid))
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
