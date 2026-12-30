"""Local API on 127.0.0.1 with a bearer token (standard library HTTP server). JSON in, JSON out."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import provenance
from .recovery import Refused
from .sessions import TOOLS, Sessions

VERSION = "0.1.0"


def load_token(home: str) -> str:
    path = os.path.join(home, "runtime", "api_token")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32))
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def provenance_view(sessions: Sessions) -> dict:
    """Loop 63: the engine's own record, the app's last report, and every MCP server's record in <home>/provenance."""
    mcp = []
    d = os.path.join(sessions.home, "provenance") if sessions.home else ""
    for name in sorted(os.listdir(d)) if d and os.path.isdir(d) else []:
        if name.startswith("mcp-") and name.endswith(".json"):
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            rec["alive"] = provenance.alive(rec)
            mcp.append(rec)
    eng = getattr(sessions, "provenance", None)
    app = getattr(sessions, "app_provenance", None)
    same = None
    if eng and app and eng.get("commit") and app.get("commit"):
        same = eng["commit"] == app["commit"]
    return {"engine": eng, "app": app, "mcp": mcp, "app_and_engine_same_commit": same}


def make_handler(sessions: Sessions, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "agmgd/" + VERSION

        def log_message(self, fmt, *args):  # no request logs (paths only, never the token)
            pass

        def _reply(self, code: int, body) -> None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorised(self) -> bool:
            got = self.headers.get("Authorization", "")
            return hmac.compare_digest(got, "Bearer " + token)

        @staticmethod
        def _lifecycle_filters(q: dict) -> dict:
            """Loop 57: list filters from a query string or a body (states, activity, tool, group, name,
            idle_more_than_h, older_than_h, mine, include_remote_control)."""
            def one(k):
                v = q.get(k)
                return (v[0] if isinstance(v, list) else v) if v not in (None, [], "") else None
            f = {}
            st = q.get("states")
            if st:
                st = st if isinstance(st, list) else [st]
                f["states"] = [x for s in st for x in str(s).split(",") if x]
            for k in ("activity", "tool", "group", "name"):
                if one(k) is not None:
                    f[k] = str(one(k))
            for k in ("idle_more_than_h", "older_than_h"):
                if one(k) is not None:
                    f[k] = float(one(k))
            for k in ("mine", "include_remote_control"):
                if one(k) is not None:
                    f[k] = str(one(k)).lower() in ("1", "true", "yes")
            return f

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > (30_000_000 if self.path.startswith("/voice") else 1_000_000):
                raise ValueError("request too large")
            raw = self.rfile.read(n) if n else b"{}"
            data = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(data, dict):
                raise ValueError("a JSON object")
            return data

        def _route(self, method: str) -> None:
            url = urlparse(self.path)
            parts = [p for p in url.path.split("/") if p]
            if parts == ["health"]:
                # Loop 63: what this engine loaded, measured at its start (no secret: a digest, a commit, a tag)
                prov = getattr(sessions, "provenance", None)
                build = {k: prov.get(k) for k in ("kind", "version", "commit", "verified", "code_sha256", "started_iso", "pid")} if prov else None
                return self._reply(200, {"ok": True, "version": VERSION, "tmux": sessions.tmux.version(), "build": build})
            if len(parts) >= 3 and parts[0] == "sandbox-brain":
                return self._sandbox_brain(method, parts)
            if parts == ["secret-ticket"] and method == "POST":   # a session's launcher: its ticket is its only right
                try:
                    return self._reply(200, sessions.redeem_ticket(str(self._body().get("ticket", ""))))
                except (PermissionError, ValueError, json.JSONDecodeError):
                    return self._reply(403, {"error": "no such ticket"})
            if parts and parts[0] == "client":   # Loop 50: a client from outside, with its own token and level
                return self._client(method, parts[1:], url)
            if not self._authorised():
                return self._reply(401, {"error": "unauthorised"})
            try:
                if parts == ["tools"] and method == "GET":
                    return self._reply(200, {k: v["label"] for k, v in TOOLS.items()})
                if parts == ["sessions"] and method == "GET":
                    return self._reply(200, {"sessions": sessions.list()})
                if parts == ["repos"] and method == "GET":
                    return self._reply(200, {"repos": [{**r, "sessions": sessions.repo_sessions(r["id"])} for r in sessions.repos.all()]})
                if parts == ["repos"] and method == "POST":
                    b = self._body()
                    return self._reply(201, sessions.repos.add(str(b.get("url", "")), str(b.get("local_path", "")), str(b.get("name", ""))))
                if len(parts) == 3 and parts[0] == "repos" and parts[2] == "branches" and method == "GET":  # the map of its branches
                    return self._reply(200, sessions.repo_branches(parts[1]))
                if parts == ["repos", "refresh"] and method == "POST":  # the slow facts, read aside: answers at once
                    b = self._body()
                    if b.get("force"):   # « Check all »: whatever their age
                        return self._reply(200, sessions.repos.refresh(True, key_age=-1.0, folder_age=-1.0))
                    return self._reply(200, sessions.repos.refresh(bool(b.get("keys", False))))
                # Loop 44: experts and their skills
                if parts == ["experts"] and method == "GET":
                    st = sessions.experts.state()
                    if sessions.brain:   # Loop 45: each expert's lessons, as the Second Brain received them
                        st["memory"] = sessions.experts.memory(sessions.brain.proposals())
                    return self._reply(200, st)
                if parts == ["experts"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.experts.save(str(b.get("name", "")), str(b.get("title", "")), str(b.get("context", "")),
                                                                  [str(x) for x in b.get("skills") or []], [str(x) for x in b.get("secrets") or []],
                                                                  str(b.get("tool", "claude")), str(b.get("model", "")), str(b.get("glyph", "◆")),
                                                                  sessions._clean_mcps([str(x) for x in b.get("mcps") or []])))
                if parts == ["experts", "starters"] and method == "POST":
                    return self._reply(200, sessions.experts.add_starters(sessions.mcp.names()))
                if parts == ["experts", "root"] and method == "POST":
                    b = self._body()
                    rid = str(b.get("repo", ""))
                    path = sessions.repos.ensure_clone(rid) if rid else str(b.get("path", ""))
                    return self._reply(200, sessions.experts.set_root(path, rid))
                if parts == ["experts", "sources"] and method == "POST":   # a download: on the owner's click only
                    b = self._body()
                    from .experts import ANTHROPIC
                    src = ANTHROPIC if b.get("preset") == "anthropic" else b
                    return self._reply(200, sessions.experts.add_source(src, bool(b.get("confirmed", False))))
                if len(parts) == 4 and parts[:2] == ["experts", "sources"] and method in ("GET", "POST"):
                    sid, act = parts[2], parts[3]
                    if act == "updates" and method == "GET":
                        return self._reply(200, sessions.experts.check_updates(sid))
                    if act == "update" and method == "POST":
                        b = self._body()
                        return self._reply(200, sessions.experts.update(sid, str(b.get("commit", "")), bool(b.get("confirmed", False))))
                    if act == "remove" and method == "POST":
                        return self._reply(200, sessions.experts.remove_source(sid, bool(self._body().get("confirmed", False))))
                if parts == ["experts", "import"] and method == "POST":   # skills from a folder of this computer
                    from .sessions import host_path
                    b = self._body()
                    return self._reply(200, sessions.experts.import_folder(os.path.expanduser(host_path(str(b.get("path", "")).strip())),
                                                                           bool(b.get("replace", False))))
                if parts == ["experts", "skill"] and method == "GET":
                    return self._reply(200, sessions.experts.skill(parse_qs(url.query).get("id", [""])[0]))
                if len(parts) == 3 and parts[0] == "experts" and parts[2] == "delete" and method == "POST":
                    return self._reply(200, sessions.experts.delete(parts[1], bool(self._body().get("confirmed", False))))
                # Loop 42: GitHub's own CLI, the owner's login; its token never passes here
                if parts == ["github"] and method == "GET":
                    return self._reply(200, sessions.github.status(fresh=parse_qs(url.query).get("fresh", [""])[0] == "1"))
                if parts == ["github", "login"] and method == "POST":
                    return self._reply(201, sessions.github_terminal("login"))
                if parts == ["github", "logout"] and method == "POST":
                    return self._reply(201, sessions.github_terminal("logout"))
                if parts == ["github", "create"] and method == "POST":
                    b = self._body()
                    return self._reply(201, sessions.github_create(str(b.get("name", "")), str(b.get("visibility", "private")),
                                                                   str(b.get("description", "")), str(b.get("local_path", "")),
                                                                   bool(b.get("write", True))))
                if parts == ["provenance"] and method == "GET":   # Loop 63: engine, app and MCP servers, as measured at their start
                    return self._reply(200, provenance_view(sessions))
                if parts == ["provenance", "app"] and method == "POST":
                    sessions.app_provenance = provenance.check_report(self._body())
                    return self._reply(200, sessions.app_provenance)
                if parts == ["tunnels"] and method == "GET":   # Loop 59: owner only; no client route, no MCP tool
                    return self._reply(200, sessions.tunnels.state(fresh=parse_qs(url.query).get("fresh", [""])[0] == "1"))
                if parts == ["tunnels", "policy"] and method == "POST":
                    return self._reply(200, sessions.tunnels.set_policy(self._body()))
                if len(parts) == 3 and parts[0] == "tunnels" and parts[2] in ("start", "stop", "restart") and method == "POST":
                    return self._reply(200, sessions.tunnels.act(__import__("urllib.parse").parse.unquote(parts[1]), parts[2], str(self._body().get("confirm", ""))))
                if parts == ["lifecycle"] and method == "GET":   # Loop 57: sessions by activity and age, protections, audit
                    f = self._lifecycle_filters(parse_qs(url.query))
                    rows = sessions.lifecycle.select(f)
                    return self._reply(200, {"sessions": [{"id": d["id"], "name": d["name"], "grp": d.get("grp", ""), "tool": d.get("tool"),
                                                           "state": d.get("state"), "activity": d.get("activity"), "client": d.get("client", ""),
                                                           "lifecycle": v} for d, v in rows],
                                             "audit": sessions.lifecycle.history(50)})
                if parts == ["lifecycle", "plan"] and method == "POST":
                    return self._reply(200, sessions.lifecycle.plan(self._lifecycle_filters(self._body())))
                if parts == ["lifecycle", "apply"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.lifecycle.apply(str(b.get("plan_id", "")), str(b.get("hash", "")), str(b.get("confirm", ""))))
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "credentials" and method == "GET":   # Loop 58
                    return self._reply(200, sessions.credentials.view(parts[1], parse_qs(url.query).get("check_github", [""])[0] in ("1", "true")))
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "rotate-brain-key" and method == "POST":
                    return self._reply(200, sessions.credentials.rotate_brain_key(parts[1], "owner"))
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] in ("keep", "close", "restore") and method == "POST":
                    b = self._body()
                    if parts[2] == "keep":
                        return self._reply(200, sessions.lifecycle.set_keep(parts[1], bool(b.get("on", True))))
                    if parts[2] == "close":
                        return self._reply(200, sessions.lifecycle.close(parts[1], None, str(b.get("reason", "")),
                                                                         bool(b.get("include_remote_control"))))
                    return self._reply(200, sessions.lifecycle.restore(parts[1], None, bool(b.get("start")), bool(b.get("fresh"))))
                if parts == ["terminal-policy"] and method == "GET":   # Loop 56: the owner's policy for clients' terminals
                    return self._reply(200, {"policy": sessions.terminal.policy(), "basics": sessions.terminal.basics(),
                                             "audit": sessions.terminal.audit_tail(50)})
                if parts == ["terminal-policy"] and method == "POST":
                    return self._reply(200, {"policy": sessions.terminal.set_policy(self._body().get("policy") or {})})
                if parts == ["provisioning"] and method == "GET":   # Loop 53: the owner's policy and what was provisioned
                    return self._reply(200, {"policy": sessions.provisioner.policy(), "provisions": sessions.provisioner.all()})
                if parts == ["provisioning"] and method == "POST":
                    return self._reply(200, {"policy": sessions.provisioner.set_policy(self._body().get("policy") or {})})
                if len(parts) == 3 and parts[0] == "repos" and parts[2] == "deploy-key" and method == "GET":
                    return self._reply(200, sessions.github_key_state(parts[1]))
                if parts == ["repos", "copy", "inspect"] and method == "POST":  # before /repos/<id>/<action>
                    return self._reply(200, sessions.repos.inspect_copy(str(self._body().get("path", ""))))
                if parts == ["repos", "copy", "remove"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.repos.remove_copy(str(b.get("path", "")), bool(b.get("confirmed", False))))
                if len(parts) == 3 and parts[0] == "repos" and method == "POST":
                    rid, act = parts[1], parts[2]
                    if act == "folder":
                        return self._reply(200, sessions.repos.set_folder(rid, str(self._body().get("path", ""))))
                    if act == "origin":
                        return self._reply(200, sessions.repos.set_origin(rid))
                    if act == "check":
                        return self._reply(200, sessions.repos.check(rid))
                    if act == "rotate":
                        return self._reply(200, sessions.repos.rotate(rid))
                    if act == "disconnect":
                        return self._reply(200, sessions.repos.disconnect(rid))
                    if act == "deploy-key":   # Loop 42: added by gh in one click
                        return self._reply(200, sessions.github_deploy_key(rid, bool(self._body().get("write", False))))
                    return self._reply(404, {"error": "not found"})
                if parts == ["keys"] and method == "GET":
                    return self._reply(200, sessions.keys_store.all())
                if parts == ["keys"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.keys_store.set(str(b.get("name", "")), str(b.get("value", ""))))
                if len(parts) == 2 and parts[0] == "keys" and method == "DELETE":
                    return self._reply(200, sessions.keys_store.delete(parts[1]))
                # the owner's MCP servers (Loop 49a): added, tested, given to the sessions where they are ticked
                if parts == ["mcp"] and method == "GET":
                    return self._reply(200, {"servers": sessions.mcp.all()})
                if parts == ["mcp"] and method == "POST":
                    b = self._body()
                    return self._reply(201, sessions.mcp.add(str(b.get("name", "")), str(b.get("url", "")), str(b.get("command", "")),
                                                             bool(b.get("everywhere", False)), str(b.get("note", ""))))
                if len(parts) == 3 and parts[0] == "mcp" and method == "POST" and parts[2] in ("test", "everywhere", "remove"):
                    try:
                        if parts[2] == "test":
                            return self._reply(200, sessions.mcp.test(parts[1]))
                        if parts[2] == "everywhere":
                            return self._reply(200, sessions.mcp.set_everywhere(parts[1], bool(self._body().get("on", False))))
                        sessions.mcp.remove(parts[1])
                        return self._reply(200, {"servers": sessions.mcp.all()})
                    except KeyError:
                        return self._reply(404, {"error": "no such MCP server"})
                # Loop 50: the clients of Agent Manager's MCP from outside (ChatGPT through OpenAI's tunnel), each with a level
                if parts == ["mcp-clients"] and method == "GET":
                    import shlex
                    import sys
                    from .sessions import AGENTS_MCP
                    cmd = shlex.join([sys.executable or "python3", AGENTS_MCP])   # what OpenAI's tunnel-client starts
                    return self._reply(200, {"clients": [{**c, "command": f"{cmd} --client {c['id']}",
                                                          "lent": sessions.mcp_clients.loans(cid=c["id"])} for c in sessions.mcp_clients.all()],
                                             "folder": sessions.mcp_clients.folder})
                if parts == ["mcp-clients"] and method == "POST":
                    b = self._body()
                    return self._reply(201, sessions.mcp_clients.add(str(b.get("name", "")), str(b.get("level", "read")),
                                                                     str(b.get("cap", "edits")), [str(x) for x in b.get("repos") or []]))
                if len(parts) == 3 and parts[0] == "mcp-clients" and method == "POST" and parts[2] in ("lend", "take-back"):
                    b = self._body()   # Loop 51c: the owner lends a session to a client, or takes it back
                    try:
                        if parts[2] == "lend":
                            return self._reply(200, sessions.lend(parts[1], str(b.get("session", "")), float(b.get("hours", 0) or 0)))
                        return self._reply(200, sessions.take_back(str(b.get("session", ""))))
                    except KeyError:
                        return self._reply(404, {"error": "no such client or session"})
                if len(parts) == 3 and parts[0] == "mcp-clients" and method == "POST" and parts[2] in ("set", "revoke"):
                    try:
                        if parts[2] == "revoke":
                            out = sessions.mcp_clients.revoke(parts[1])
                            sessions._loans_seen = (0.0, {})   # its loans end with it
                            return self._reply(200, out)
                        b = self._body()
                        prof = b.get("profile")
                        if prof is not None:   # Loop 51b: MCP servers and experts it may use must exist
                            sessions.check_client_profile(prof)
                        return self._reply(200, sessions.mcp_clients.set(parts[1], b.get("level") or None, b.get("cap") or None,
                                                                         None if b.get("repos") is None else [str(x) for x in b["repos"]],
                                                                         prof))
                    except KeyError:
                        return self._reply(404, {"error": "no such client"})
                # the secrets vault (Loop 39): names, notes, dates and the journal; a value goes in, never out
                if parts == ["secrets"] and method == "GET":
                    return self._reply(200, sessions.vault.all())
                if parts == ["secrets"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.vault.set(str(b.get("name", "")), str(b.get("value", "")), str(b.get("note", ""))))
                if len(parts) == 3 and parts[0] == "secrets" and parts[2] == "note" and method == "POST":
                    try:
                        return self._reply(200, sessions.vault.note(parts[1], str(self._body().get("note", ""))))
                    except KeyError:
                        return self._reply(404, {"error": "no such secret"})
                if len(parts) == 2 and parts[0] == "secrets" and method == "DELETE":
                    return self._reply(200, sessions.vault.delete(parts[1]))
                if parts == ["voice", "transcribe"] and method == "POST":
                    import base64 as _b64
                    from . import voice
                    b = self._body()
                    wav = _b64.b64decode(str(b.get("audio_b64", "")) or b"")
                    key = "" if os.environ.get("AGMGD_VOICE_FAKE") else sessions.keys_store.get("openai")
                    return self._reply(200, voice.transcribe(wav, key, float(b.get("seconds", 0)), str(b.get("language", "")),
                                                             str(b.get("context", "")), bool(b.get("whole", False))))
                if parts == ["voice", "command"] and method == "POST":
                    from . import voice_commands
                    return self._reply(200, voice_commands.parse(str(self._body().get("text", "")), sessions.list()))
                if parts == ["host"] and method == "GET":  # the engine room: memory, disk, what each session weighs
                    from . import host
                    rep = host.report(sessions.store.all(), sessions.tmux.sessions())
                    watch = getattr(sessions, "host_watch", None)
                    last = watch.last if watch else {}
                    # the processor shares come from the last two readings: one look cannot tell them
                    rep["cpu"] = last.get("cpu")
                    rep["engine"] = last.get("engine", {})
                    for x in rep["sessions"]:
                        x["cpu"] = last.get("sessions", {}).get(str(x["id"]))
                    rep["history"] = watch.about() if watch else {}
                    return self._reply(200, rep)
                if parts == ["host", "history"] and method == "GET":  # the same, over time (Loop 36, the dashboard)
                    watch = getattr(sessions, "host_watch", None)
                    if watch is None:
                        return self._reply(200, {"off": True})
                    q = parse_qs(url.query)
                    try:
                        seconds, points = int(q.get("seconds", ["3600"])[0]), int(q.get("points", ["60"])[0])
                    except ValueError:
                        return self._reply(400, {"error": "seconds and points are whole numbers"})
                    return self._reply(200, watch.series(seconds, max(1, min(points, 600))))
                if parts == ["usage"] and method == "GET":
                    from . import usage
                    return self._reply(200, usage.report(sessions.store.history()))
                if parts == ["sandboxes"] and method == "GET":
                    over = sessions.sandboxes.overview()
                    names = {r["id"]: r["name"] for r in sessions.store.history()}   # a destroyed sandbox keeps its session's name
                    for row in over["inventory"]["sandboxes"]:
                        row["name"] = names.get(row["session_id"], "")
                    return self._reply(200, over)
                # Loop 38: a sandbox's lasting connection and its ports brought here (sandbox_carrier.py)
                if len(parts) >= 3 and parts[0] == "sandboxes" and parts[2] in ("tunnel", "ports", "socks", "back"):
                    carrier = getattr(sessions, "carrier", None)
                    if carrier is None:
                        return self._reply(503, {"error": "this engine was started without the carrier"})
                    sbid = parts[1]
                    if parts[2:] == ["tunnel"] and method == "GET":
                        link = carrier.describe(sbid)
                        if link["state"] == "open":
                            # what listens there and how it is doing, as last read (every five seconds); read now only
                            # the first time. Before, each look went to the sandbox twice over SSH.
                            health, listening = carrier.last_read(sbid)
                            if not health:
                                listening = carrier.listening(sbid)
                                health = carrier.health(sbid, sessions.sandboxes.get(sbid).get("workdir") or "/work")
                            link["listening"], link["health"] = listening, health
                        return self._reply(200, link)
                    if parts[2:] == ["tunnel", "connect"] and method == "POST":
                        return self._reply(200, carrier.connect(sbid))
                    if parts[2:] == ["tunnel", "disconnect"] and method == "POST":
                        return self._reply(200, carrier.disconnect(sbid))
                    if parts[2:] == ["socks", "open"] and method == "POST":   # a SOCKS proxy toward the sandbox, on this computer only
                        return self._reply(200, carrier.open_socks(sbid, int(self._body().get("local", 0) or 0)))
                    if parts[2:] == ["socks", "close"] and method == "POST":
                        return self._reply(200, carrier.close_socks(sbid))
                    if len(parts) == 5 and parts[2] == "back" and parts[3].isdigit() and method == "POST":
                        # a rule the owner makes: this port of this computer becomes reachable from inside the sandbox
                        if parts[4] == "open":
                            b = self._body()
                            return self._reply(200, carrier.open_back(sbid, int(parts[3]), int(b.get("there", 0) or 0), str(b.get("label", ""))))
                        if parts[4] == "close":
                            return self._reply(200, carrier.close_back(sbid, int(parts[3])))
                    if len(parts) == 5 and parts[2] == "ports" and parts[3].isdigit() and method == "POST":
                        port, act = int(parts[3]), parts[4]
                        if act == "open":
                            b = self._body()
                            return self._reply(200, carrier.open_port(sbid, port, int(b.get("local", 0) or 0), str(b.get("label", ""))))
                        if act == "close":
                            return self._reply(200, carrier.close_port(sbid, port))
                        if act in ("pause", "resume"):
                            return self._reply(200, carrier.pause_port(sbid, port, act == "pause"))
                if parts == ["online"] and method == "POST":   # Loop 41: a machine for a service online, private until exposed
                    b = self._body()
                    return self._reply(201, sessions.create_online_session(str(b.get("name", "")), str(b.get("tool", "claude")),
                                                                           str(b.get("group", "")), int(b.get("port", 0) or 0),
                                                                           int(b.get("volume_gb", 1) or 0), str(b.get("size", "")),
                                                                           str(b.get("repo", "")), bool(b.get("brain", True)),
                                                                           b.get("secrets") or [], str(b.get("expert", "")),
                                                                           persist=bool(b.get("persistent", False))))
                if parts == ["sandboxes", "size"] and method == "POST":   # the size the next sandboxes get
                    return self._reply(200, sessions.sandboxes.choose_size(str(self._body().get("size", ""))))
                if parts == ["sandboxes", "budget"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.sandboxes.set_budget(float(b.get("monthly_usd", 0)), int(b.get("stop_idle_minutes", 0)),
                                                                          bool(b.get("stop_over_budget", False))))
                if parts == ["sandboxes", "stop-all"] and method == "POST":
                    return self._reply(200, {"stopped": sessions.sandboxes.stop_all()})
                if parts == ["sandboxes", "prepare"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.sandboxes.prepare_async(str(b.get("org", "")), str(b.get("region", ""))))
                if len(parts) == 3 and parts[:2] == ["sandboxes", "orphans"] and method == "GET":
                    return self._reply(200, {"machines": sessions.sandboxes.orphan_contents(parts[2])})
                if parts == ["sandboxes", "orphans", "destroy"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.sandboxes.destroy_orphan(str(b.get("app", "")), str(b.get("machine", "")),
                                                                               bool(b.get("confirmed", False))))
                if len(parts) == 3 and parts[0] == "sandboxes":
                    sbid, act = parts[1], parts[2]
                    sbx = sessions.sandboxes
                    if act == "start" and method == "POST":
                        return self._reply(200, sbx.start(sbid))
                    # Loop 41: an Online machine's public door, only on the owner's confirmed request
                    if act == "expose" and method == "POST":
                        return self._reply(200, sbx.expose(sbid, bool(self._body().get("confirmed", False))))
                    if act == "unexpose" and method == "POST":
                        return self._reply(200, sbx.unexpose(sbid))
                    # Loop 48: one port of the machine bound to its public URL (its door), on the owner's confirmed request
                    if act == "bind" and method == "POST":
                        from .sandbox_ops import ssh_run
                        b = self._body()
                        return self._reply(200, sbx.bind(sbid, int(b.get("port", 0) or 0), bool(b.get("confirmed", False)),
                                                         lambda i, c: ssh_run(sbx, i, c)))
                    if act == "unbind" and method == "POST":
                        from .sandbox_ops import ssh_run
                        return self._reply(200, sbx.unbind(sbid, lambda i, c: ssh_run(sbx, i, c)))
                    if act == "ips" and method == "GET":
                        return self._reply(200, {"ips": sbx.public_ips(sbid), **sbx.online_info(sbid)})
                    if act == "stop" and method == "POST":
                        return self._reply(200, sbx.stop(sbid))
                    if act == "finish" and method == "POST":
                        sbx.mark_finished(sbid, bool(self._body().get("finished", True)))
                        return self._reply(200, sbx.get(sbid) | {"secret": ""})
                    if act == "unpushed" and method == "GET":
                        from .sandbox_ops import ssh_run
                        return self._reply(200, sbx.unpushed(sbid, lambda i, c: ssh_run(sbx, i, c)))
                    if act == "connection" and method == "GET":
                        from .sandbox_ops import health
                        rec = sessions.store.get(sbx.get(sbid)["session_id"]) or {}
                        return self._reply(200, health(sbx, sbid, bool(rec.get("brain_client"))))
                    if act == "destroy" and method == "POST":
                        on = sbx.sessions_on(sbid)   # Loop 40: every session on the machine loses its terminal
                        out = sbx.destroy(sbid, bool(self._body().get("confirmed", False)), sessions.brain)
                        for x in on:
                            sessions.tmux.kill(sessions.tmux_name(x))
                        return self._reply(200, {k: v for k, v in out.items() if k != "secret"})
                if parts == ["brain", "keys"] and method == "GET":
                    return self._reply(200, {"keys": sessions.brain_keys()})
                if len(parts) == 4 and parts[:2] == ["brain", "keys"] and parts[3] == "revoke" and method == "POST":
                    return self._reply(200, sessions.revoke_brain_key(parts[2], bool(self._body().get("confirmed", False))))
                if parts == ["workspace-trust"] and method == "GET":   # Loop 55: the owner's policy, off by default
                    return self._reply(200, {**sessions.trust.policy(), "audit": sessions.trust.history("", 30),
                                             "config": sessions.trust.config.path})
                if parts == ["workspace-trust"] and method == "POST":
                    return self._reply(200, sessions.trust.set_policy(self._body()))
                if parts == ["brain", "trust"] and method == "GET":   # Loop 51d: the owner's choice, off by default
                    return self._reply(200, sessions.brain_trust())
                if parts == ["brain", "trust"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.set_brain_trust(bool(b.get("direct", False)), bool(b.get("confirmed", False))))
                if parts == ["brain", "activity"] and method == "GET":
                    return self._reply(200, sessions.brain_activity())
                if parts == ["brain"] and method == "GET":
                    return self._reply(200, sessions.brain.status() if sessions.brain else {"connected": False, "reason": "off"})
                if parts == ["summaries"] and method == "GET":
                    from .sessions import host_path
                    cwd = os.path.expanduser(host_path(parse_qs(url.query).get("cwd", [""])[0]))
                    return self._reply(200, {"summaries": sessions.store.summaries(cwd=cwd)[:5]})
                if parts == ["history"] and method == "GET":
                    q = parse_qs(url.query).get("q", [""])[0]
                    return self._reply(200, {"sessions": sessions.history(q)})
                if parts == ["permissions"] and method == "GET":   # Loop 31: the Agent Permissions view
                    return self._reply(200, sessions.permissions_overview())
                if parts == ["claude-sandbox"] and method == "GET":   # Loop 30: can Claude Code's own sandbox run here?
                    return self._reply(200, sessions.native_sandbox())
                if parts == ["orchestrator"] and method == "GET":
                    from .sessions import MAX_RUNNING_CHILDREN, MAX_DEPTH
                    o = sessions.orchestrator()
                    kids = [sessions.describe(r) for r in sessions.descendants(o["id"])] if o else []
                    orc = sessions.orchestra
                    return self._reply(200, {"orchestrator": o, "sessions": kids,
                                             "caps": {"running": MAX_RUNNING_CHILDREN, "depth": MAX_DEPTH},
                                             "plan": orc.plan(), "rules": orc.rules(),
                                             "budget": {"daily_tokens": orc.budget(),
                                                        "used_today": sessions.orchestrated_tokens_today()}})
                if parts == ["orchestrator", "plan"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.orchestra.set_plan(str(b.get("goal", "")), b.get("tasks") or []))
                if len(parts) == 4 and parts[:2] == ["orchestrator", "tasks"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.orchestra.update_task(parts[2] if parts[3] == "update" else "", str(b.get("status", "")),
                                                                           str(b.get("session", "")), str(b.get("note", ""))))
                if parts == ["orchestrator", "rules"] and method == "POST":
                    return self._reply(200, {"rules": sessions.orchestra.set_rules(self._body().get("rules") or [])})
                if parts == ["orchestrator", "budget"] and method == "POST":
                    return self._reply(200, {"daily_tokens": sessions.orchestra.set_budget(int(self._body().get("daily_tokens", 0)))})
                if parts == ["orchestrator", "start"] and method == "POST":
                    b = self._body()
                    return self._reply(200, sessions.start_orchestrator(str(b.get("cwd", "~")), str(b.get("level", "auto")),
                                                                        str(b.get("model", ""))))
                if parts == ["orchestrator", "stop"] and method == "POST":
                    if not bool(self._body().get("confirmed", False)):
                        raise ValueError("stopping the orchestrator needs the owner's confirmation")
                    return self._reply(200, {"stopped": sessions.stop_orchestrator()})
                if parts == ["tree"] and method == "GET":
                    return self._reply(200, sessions.tree())
                if parts == ["groups"] and method == "POST":
                    name = str(self._body().get("name", "")).strip()
                    if not name or len(name) > 60:
                        raise ValueError("a group name of 1 to 60 characters")
                    sessions.store.add_group(name)
                    return self._reply(201, sessions.tree())
                if parts == ["groups", "order"] and method == "POST":
                    sessions.store.order_groups([str(n) for n in self._body().get("names", [])])
                    return self._reply(200, sessions.tree())
                if len(parts) == 3 and parts[0] == "groups" and method == "POST":
                    g, act, b = parts[1], parts[2], self._body()
                    from urllib.parse import unquote
                    g = unquote(g)
                    if act == "rename":
                        new = str(b.get("name", "")).strip()
                        if not new or len(new) > 60:
                            raise ValueError("a group name of 1 to 60 characters")
                        sessions.store.rename_group(g, new)
                    elif act == "level":
                        lv = str(b.get("level", ""))
                        if lv and lv not in ("ask", "edits", "auto", "full", "config"):
                            raise ValueError("level must be ask, edits, auto, full or config")
                        sessions.store.set_group_level(g, lv)
                    elif act == "access":
                        ac = str(b.get("access", ""))
                        if ac and ac not in ("open", "contained", "readonly"):
                            raise ValueError("access must be open, contained or readonly")
                        sessions.store.set_group_access(g, ac)
                    elif act == "fold":
                        sessions.store.fold_group(g, bool(b.get("folded", True)))
                    elif act == "delete":
                        sessions.store.delete_group(g)
                    else:
                        return self._reply(404, {"error": "not found"})
                    return self._reply(200, sessions.tree())
                if parts == ["sessions"] and method == "POST":
                    b = self._body()
                    # Loop 52: what the launch asks for is recorded; what it requires is on, or nothing starts
                    requested, need = sessions.parse_launch(b, ("agent:" + str(b["parent"])) if b.get("parent") else "app")
                    b = {**b, **{k: requested[k] for k in ("remote", "document", "brain") if requested[k] is not None}}
                    # Loop 51b: an agent's child documents itself when its parent does, unless told (document None)
                    doc = bool(b["document"]) if "document" in b else (None if b.get("parent") else False)
                    made = (sessions.create(str(b.get("name", "")), str(b.get("tool", "shell")),
                                                            str(b.get("cwd", "~")), str(b.get("group", "")),
                                                            int(b.get("width", 160)), int(b.get("height", 48)),
                                                            bool(b.get("worktree", False)), bool(b.get("brain", True)),
                                                            str(b.get("parent", "")), bool(b.get("brief", False)),
                                                            str(b.get("repo", "")), str(b.get("host", "local")),
                                                            (bool(b["remote"]) if "remote" in b else None), doc,
                                                            str(b.get("level", "")), str(b.get("model", "")), "",
                                                            str(b.get("access", "")), b.get("extra_dirs") or [],
                                                            bool(b.get("os_sandbox", False)), b.get("secrets") or [],
                                                            str(b.get("sandbox", "")), str(b.get("expert", "")),
                                                            sessions.with_loop0(b.get("mcps"), requested["loop0"]),
                                                            str(b.get("first", "")), require=need, requested=requested))
                    return self._reply(201, {**made, "profile": sessions.launch_profile(made["id"]),
                                             "launch": sessions.launch_state(made["id"])})
                # Loop 46: agents and cloud machines; what costs or faces the internet waits for the owner
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "machines" and method == "GET":
                    return self._reply(200, {"machines": sessions.agent_machines(parts[1])})
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "machine-requests" and method == "POST":
                    b = self._body()
                    return self._reply(201, sessions.machine_request(parts[1], str(b.get("kind", "")), b.get("params") or {}))
                if len(parts) == 5 and parts[0] == "sessions" and parts[2] == "machines" and method == "POST":
                    return self._reply(200, sessions.agent_machine_action(parts[1], parts[3], parts[4]))
                if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "machines-auto" and method == "POST":   # the owner's
                    return self._reply(200, sessions.set_machines_auto(parts[1], bool(self._body().get("on", False))))
                if len(parts) == 2 and parts[0] == "machine-requests" and method == "GET":
                    return self._reply(200, sessions.machine_requests.get(parts[1]))
                if len(parts) == 3 and parts[0] == "machine-requests" and parts[2] == "decide" and method == "POST":
                    return self._reply(200, sessions.decide_machine_request(parts[1], bool(self._body().get("approve", False))))
                if len(parts) >= 2 and parts[0] == "sessions":
                    sid = parts[1]
                    action = parts[2] if len(parts) > 2 else ""
                    if method == "GET" and action == "":
                        return self._reply(200, sessions.get(sid))
                    if method == "GET" and action == "attach":
                        return self._reply(200, {"command": sessions.attach_command(sid)})
                    if method == "POST" and action == "trust":   # Loop 55: the owner answers Claude Code's trust question
                        return self._reply(200, sessions.approve_trust(sid))
                    if method == "GET" and action == "trust":
                        return self._reply(200, {**sessions.trust_state(sid), "audit": sessions.trust.history(sid, 20)})
                    if method == "GET" and action == "launch":   # Loop 52: asked, applied, verified
                        return self._reply(200, sessions.launch_state(sid))
                    if method == "GET" and action == "preview":
                        q = parse_qs(url.query)
                        return self._reply(200, {"text": sessions.preview(sid, int(q.get("lines", ["30"])[0]))})
                    if method == "POST" and action == "send":
                        b = self._body()
                        sessions.send(sid, str(b.get("text", "")), bool(b.get("enter", True)))
                        return self._reply(200, {"ok": True})
                    if method == "POST" and action == "ask":
                        b = self._body()
                        return self._reply(200, sessions.ask_owner(sid, str(b.get("question", "")), list(b.get("options") or [])))
                    if method == "POST" and action == "ready":
                        b = self._body()
                        return self._reply(200, sessions.ready_for_review(sid, str(b.get("by", "")), str(b.get("note", ""))))
                    if method == "POST" and action == "keys":
                        sessions.keys(sid, [str(k) for k in self._body().get("keys", [])])
                        return self._reply(200, {"ok": True})
                    if method == "POST" and action == "level":   # Loop 27: the owner, from the app
                        b = self._body()
                        return self._reply(200, sessions.set_level(sid, str(b.get("level", "")), str(b.get("when", "turn"))))
                    if method == "POST" and action == "permissions":   # Loop 28: level and git rights at once
                        b = self._body()
                        opt = lambda k: bool(b[k]) if k in b else None  # noqa: E731
                        return self._reply(200, sessions.set_permissions(sid, str(b.get("level", "")), opt("git_push"),
                                                                         opt("git_merge"), str(b.get("when", "turn")),
                                                                         str(b.get("access", "")),
                                                                         b["extra_dirs"] if isinstance(b.get("extra_dirs"), list) else None,
                                                                         opt("os_sandbox")))
                    if method == "GET" and action == "level":
                        return self._reply(200, {"log": sessions.level_log(sid)})
                    if method == "POST" and action == "revive":   # restart_session (MCP): checks in Sessions.revive
                        b = self._body()
                        return self._reply(200, sessions.revive(sid, str(b.get("by", "")), bool(b.get("fresh", False))))
                    if method == "POST" and action == "resume":
                        return self._reply(200, sessions.resume(sid, str(self._body().get("conversation", ""))))
                    if method == "POST" and action == "fork":
                        b = self._body()
                        return self._reply(201, sessions.fork(sid, str(b.get("name", "")), str(b.get("conversation", ""))))
                    if method == "GET" and action == "diff":
                        q = parse_qs(url.query)
                        return self._reply(200, sessions.diff(sid, q.get("mode", ["uncommitted"])[0]))
                    if method == "GET" and action == "comments":
                        return self._reply(200, {"comments": sessions.store.comments(sid)})
                    if method == "POST" and action == "comments":
                        b = self._body()
                        sessions.get(sid)
                        text = str(b.get("text", "")).strip()
                        if not text or len(text) > 4000:
                            raise ValueError("a comment of 1 to 4000 characters")
                        cid = sessions.store.add_comment(sid, str(b.get("path", ""))[:500], int(b.get("line", 0)),
                                                         str(b.get("code", ""))[:500], text)
                        return self._reply(201, {"id": cid, "comments": sessions.store.comments(sid)})
                    if method == "POST" and action == "comment":
                        b = self._body()
                        cid = int(b.get("id", 0))
                        if b.get("delete"):
                            sessions.store.delete_comment(cid)
                        else:
                            st = str(b.get("status", ""))
                            if st and st not in ("open", "sent", "handled"):
                                raise ValueError("status: open, sent or handled")
                            sessions.store.set_comment(cid, status=st, text=str(b.get("text", "")))
                        return self._reply(200, {"comments": sessions.store.comments(sid)})
                    if method == "POST" and action == "review":
                        return self._reply(200, sessions.send_review(sid))
                    if method == "POST" and action == "wrapup":
                        return self._reply(200, sessions.wrap_up(sid, bool(self._body().get("archive", True))))
                    if method == "GET" and action == "summaries":
                        return self._reply(200, {"summaries": sessions.store.summaries(sid=sid)})
                    if method == "POST" and action == "archive":
                        return self._reply(200, sessions.archive(sid))
                    if method == "GET" and action == "conversations":
                        return self._reply(200, {"conversations": sessions.store.conversations(sid)})
                    if method == "GET" and action == "worktree":
                        return self._reply(200, sessions.worktree_status(sid))
                    if method == "POST" and action == "finish":
                        b = self._body()
                        return self._reply(200, sessions.finish(sid, bool(b.get("merge", False)), bool(b.get("delete_branch", False))))
                    if method == "POST" and action == "restart":
                        return self._reply(200, sessions.restart(sid))
                    if method == "POST" and action == "stop":
                        return self._reply(200, sessions.stop(sid, sessions._reason(str(self._body().get("reason", "")))))
                    if method == "POST" and action == "stop-by":   # stop_session (MCP), by an agent: checked in Sessions.stop_by
                        b = self._body()
                        return self._reply(200, sessions.stop_by(sid, str(b.get("mode", "stop")), str(b.get("reason", "")),
                                                                 str(b.get("descendants", "refuse")), by=str(b.get("by", ""))))
                    if method == "GET" and action == "final":
                        return self._reply(200, sessions.final_state(sid))
                    if method == "POST" and action == "move":
                        b = self._body()
                        sessions.move(sid, str(b.get("group", "")), int(b.get("index", 0)))
                        return self._reply(200, sessions.tree())
                    if method == "POST" and action == "mcps":   # Loop 49a: from its next start
                        return self._reply(200, sessions.set_mcps(sid, list(self._body().get("names") or [])))
                    if method == "POST" and action == "secrets":   # Loop 39: from its next start
                        return self._reply(200, sessions.set_secrets(sid, list(self._body().get("names") or [])))
                    if method == "POST" and action == "rename":
                        return self._reply(200, sessions.rename(sid, str(self._body().get("name", ""))))
                    if method == "DELETE" and action == "":
                        sessions.remove(sid)
                        return self._reply(200, {"ok": True})
                return self._reply(404, {"error": "not found"})
            except KeyError:
                return self._reply(404, {"error": "no such session"})
            except PermissionError as e:   # Loop 46: not one of the agent's machines
                return self._reply(403, {"error": str(e)})
            except (ValueError, json.JSONDecodeError) as e:
                return self._reply(400, {"error": str(e)})
            except RuntimeError as e:
                return self._reply(500, {"error": str(e)})

        def _client(self, method: str, parts: list, url) -> None:
            """Loop 50: the routes a client from outside may call, by its level; nothing else of the API."""
            client = sessions.mcp_clients.authenticate(self.headers.get("Authorization", ""))
            if not client:
                return self._reply(401, {"error": "unauthorised"})
            drive = client["level"] == "drive"
            try:
                if parts == ["whoami"] and method == "GET":
                    return self._reply(200, {**{k: client[k] for k in ("id", "name", "level", "cap", "repos")},
                                             "profile": client["profile"], "profile_legacy": client["profile_legacy"],
                                             **({"launch_options": sessions.client_launch_options(client),
                                                 "provisioning": sessions.provisioner.capability(client),
                                                 "terminal": sessions.terminal.allowed(client),
                                                 "lifecycle": sessions.lifecycle.allowed(client)} if drive else {})})
                if parts == ["sessions"] and method == "GET":
                    q = parse_qs(url.query)
                    f = self._lifecycle_filters(q)
                    if not f and q.get("lifecycle", [""])[0] not in ("1", "true"):
                        return self._reply(200, {"sessions": [sessions.client_view(s) for s in sessions.list()]})
                    # Loop 57: filtered, each with its lifecycle (age, real last activity, protections, actions)
                    return self._reply(200, {"sessions": [{**sessions.client_view(d), "lifecycle": v}
                                                          for d, v in sessions.lifecycle.select(f, client)]})
                if parts == ["cleanup", "plan"] and method == "POST" and drive:   # Loop 57: a dry run, nothing changed
                    return self._reply(200, sessions.lifecycle.plan(self._lifecycle_filters(self._body()), client))
                if parts == ["cleanup", "apply"] and method == "POST" and drive:
                    b = self._body()
                    return self._reply(200, sessions.lifecycle.apply(str(b.get("plan_id", "")), str(b.get("hash", "")),
                                                                     str(b.get("confirm", "")), client))
                if parts == ["experts"] and method == "GET":
                    st = sessions.experts.state()
                    return self._reply(200, {"experts": [{"name": e["name"], "title": e.get("title", ""), "tool": e.get("tool", "")}
                                                         for e in st.get("experts", [])]})
                if parts == ["repos"] and method == "GET":   # only those ticked for it
                    mine = [r for r in sessions.repos.all() if r["id"] in client["repos"]] if drive else []
                    return self._reply(200, {"repos": [{"id": r["id"], "name": r.get("name", "")} for r in mine]})
                if parts == ["sessions"] and method == "POST":
                    return self._reply(201, sessions.client_start(client, self._body()))
                if parts == ["provision", "plan"] and method == "POST" and drive:   # Loop 53: changes nothing
                    return self._reply(200, sessions.provisioner.plan(client, self._body()))
                if parts == ["provision"] and method == "POST" and drive:
                    return self._reply(200, sessions.provisioner.provision(client, self._body()))
                if len(parts) == 2 and parts[0] == "provision" and method == "GET" and drive:
                    try:
                        return self._reply(200, sessions.provisioner._view(sessions.provisioner.get(parts[1], client)))
                    except KeyError:
                        return self._reply(404, {"error": "no such provisioning of yours"})
                if parts and parts[0] == "terminals" and drive:   # Loop 56: governed terminals (engine/terminal.py)
                    b = self._body() if method == "POST" else {}
                    if parts == ["terminals"] and method == "POST":
                        return self._reply(201, sessions.terminal.start(client, b))
                    if len(parts) == 2 and method == "GET":
                        return self._reply(200, sessions.terminal.view(client, parts[1], 40))
                    if len(parts) == 3 and method == "POST" and parts[2] == "run":
                        return self._reply(200, sessions.terminal.run(client, parts[1], str(b.get("command", "")),
                                                                      float(b.get("wait_s", 5) or 0)))
                    if len(parts) == 3 and method == "POST" and parts[2] == "keys":
                        keys = b.get("keys") or []
                        if not isinstance(keys, list):
                            raise ValueError("keys: a list of key names")
                        return self._reply(200, sessions.terminal.keys(client, parts[1], [str(k) for k in keys], str(b.get("text", ""))))
                if parts == ["delegations"] and method == "GET" and drive:   # Loop 51c
                    return self._reply(200, {"sessions": sessions.client_loans(client)})
                if len(parts) >= 2 and parts[0] == "sessions":
                    sid, action = parts[1], (parts[2] if len(parts) > 2 else "")
                    if method == "GET" and action == "":
                        return self._reply(200, sessions.client_view(sessions.get(sid)))
                    if method == "GET" and action == "launch" and drive:   # Loop 52: its own sessions, or one lent to it
                        s = sessions.get(sid)
                        loan = sessions.loan_of(sid)
                        if s.get("client") != client["id"] and not (loan and loan["client_id"] == client["id"]):
                            raise PermissionError("the launch of a session you did not start is not yours to read")
                        return self._reply(200, sessions.launch_state(sid))
                    if method == "GET" and action == "screen":
                        q = parse_qs(url.query)
                        return self._reply(200, {"text": sessions.client_screen(sid, int(q.get("lines", ["40"])[0]))})
                    if method == "POST" and action in ("attach", "detach"):   # Loop 51c: a session the owner lent it
                        return self._reply(200, sessions.client_attach(client, sid, action == "attach"))
                    if method == "POST" and action == "stop":   # Loop 51a: its sessions and theirs
                        b = self._body()
                        return self._reply(200, sessions.stop_by(sid, str(b.get("mode", "stop")), str(b.get("reason", "")),
                                                                 str(b.get("descendants", "refuse")), client=client))
                    if action in ("credentials", "rotate-brain-key") and drive:   # Loop 58: its own sessions; names, never values
                        s = sessions.get(sid)
                        if not sessions.lifecycle.reaches(client, sid):
                            raise PermissionError("the credentials of a session you did not start are not yours to read or rotate")
                        if method == "GET" and action == "credentials":
                            q = parse_qs(url.query)
                            return self._reply(200, sessions.credentials.view(sid, q.get("check_github", [""])[0] in ("1", "true")))
                        if method == "POST" and action == "rotate-brain-key":
                            return self._reply(200, sessions.credentials.rotate_brain_key(sid, "client:" + client["id"]))
                    if method == "POST" and action in ("close", "restore") and drive:   # Loop 57: never a delete
                        b = self._body()
                        if action == "close":
                            return self._reply(200, sessions.lifecycle.close(sid, client, str(b.get("reason", "")),
                                                                             bool(b.get("include_remote_control"))))
                        return self._reply(200, sessions.lifecycle.restore(sid, client, bool(b.get("start")), bool(b.get("fresh"))))
                    if method == "POST" and action == "resume" and drive:   # Loop 64: after a crash, checked before and after
                        b = self._body()
                        return self._reply(200, sessions.recovery.resume(sid, client, str(b.get("mode") or "native"),
                                                                         b.get("check_only") is True))
                    if method == "POST" and action == "send":
                        if sessions.client_owns(client, sid).get("tool") == "terminal":   # Loop 56
                            raise ValueError("a governed terminal takes commands with terminal_run and keys with terminal_keys")
                        sessions.send(sid, sessions.client_text(str(self._body().get("text", ""))))
                        return self._reply(200, {"ok": True})
                return self._reply(404 if drive or method == "GET" else 403,
                                   {"error": "not found" if drive or method == "GET" else "this client may only read (level read)"})
            except KeyError:
                return self._reply(404, {"error": "no such session"})
            except Refused as e:   # Loop 64: a code, what it means, what to do
                return self._reply(e.status, e.body())
            except PermissionError as e:
                return self._reply(403, {"error": str(e)})
            except (ValueError, json.JSONDecodeError) as e:
                return self._reply(400, {"error": str(e)})

        def _sandbox_brain(self, method: str, parts: list) -> None:
            """The Brain for a sandbox, through its reverse tunnel. Authenticated by the sandbox's own secret (in its
            URL), never by the engine's token; answers only for a live sandbox with a Brain key."""
            sb = sessions.sandboxes.by_secret(parts[1])
            if not sb or not sb["brain_client"] or not sessions.brain:
                return self._reply(404, {"error": "unknown sandbox"})
            if parts[2] == "health" and method == "GET":
                return self._reply(200, {"ok": True, "brain": sessions.brain.status().get("connected", False)})
            if parts[2] == "mcp" and method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(min(n, 4_000_000)) if n else b""
                res = sessions.brain.mcp_forward(sb["brain_client"], body, self.headers.get("Mcp-Session-Id", ""))
                data = str(res.get("text", "")).encode("utf-8")
                self.send_response(int(res.get("status", 502)) or 502)
                self.send_header("Content-Type", "application/json")
                if res.get("session"):
                    self.send_header("Mcp-Session-Id", res["session"])
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            return self._reply(404, {"error": "not found"})

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_DELETE(self):
            self._route("DELETE")

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(sessions: Sessions, token: str, port: int) -> Server:
    srv = Server(("127.0.0.1", port), make_handler(sessions, token))
    return srv


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0
