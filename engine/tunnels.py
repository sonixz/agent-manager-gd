"""Loop 59: MCP Tunnel Manager, seen and driven from Agent Manager, through its own command line.

Owner, 2026-12-20: « auditer en lecture seule repo MCP Tunnel Manager … réutiliser contrats/API/CLI/backend existants
plutôt que réécrire. Module Godot autonome (scene/panel + service/adapter) intégré uniquement à Agent Manager … UI
native liste tunnels, état/health, port, erreur, diagnostics, adoption lecture seule; start/stop/restart seulement
tunnels explicitement gérés/autorisé, confirmation et audit, pas de double instance. Découverte WSL robuste
(tunnel-client), aucun chemin versionné codé en dur, clés locales non affichées. Conserver manager externe et tunnels
actifs intacts, aucune migration/décommissionnement automatique. »

This is an adapter, not a second manager: every fact comes from `mcp-tunnel-manager <cmd> --json` (its contract as
its code and tests fix it today: list, external, status NAME, audit), every action is its own `start|stop|restart NAME
--yes`, which keeps its own refusals (a tunnel another client already serves, a watched or adopted one it cannot
start again) and its own audit. Agent Manager adds a second lock and a second audit:
- the manager program is found, never guessed by version: the owner's choice, $AGMGD_TUNNEL_MANAGER, PATH, then a
  connected repository named mcp-tunnel-manager (its .venv/bin); the file must be the user's, executable, not
  writable by others;
- an action needs the tunnel ticked by the owner in Agent Manager (none by default), the manager saying it may (managed,
  can_stop/can_restart), no other instance serving it (external --json), and the tunnel's name typed back;
- key sources are never shown: only their kind (keyring, ask, env, file);
- nothing is imported, migrated or decommissioned: watched, adopted and external tunnels are shown, read-only.
audit/tunnels.jsonl holds every action and refusal (names only)."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import threading
import time

POLICY_KEY = "tunnels_policy"
DEFAULT_POLICY = {"cli": "", "allowed": []}
READ_TIMEOUT = 20
ACT_TIMEOUT = 90
PROG = "mcp-tunnel-manager"
SAFE_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ", "XDG_STATE_HOME", "XDG_CONFIG_HOME",
            "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "WSL_DISTRO_NAME", "WSL_INTEROP", "MCP_TUNNEL_MANAGER_STATE_DIR",
            "MCP_TUNNEL_MANAGER_PROFILE", "MCP_TUNNEL_MANAGER_CLIENT", "MCP_TUNNEL_MANAGER_KEYSTORE")


def key_kind(source) -> str:
    """keyring | ask | env | file | '' — never the variable's name or the file's path."""
    s = str(source or "")
    return s.split(":", 1)[0] if s else ""


def trusted_program(path: str) -> str:
    """'' when the file may be run as the manager, otherwise why not."""
    if not path or not os.path.isabs(path):
        return "not an absolute path"
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
    except OSError:
        return "not found"
    if not stat.S_ISREG(st.st_mode) or not os.access(real, os.X_OK):
        return "not an executable file"
    if st.st_uid not in (os.getuid(), 0):
        return "not owned by you"
    if st.st_mode & stat.S_IWOTH and not real.startswith("/mnt/"):
        return "writable by other users"
    return ""


class Tunnels:
    def __init__(self, sessions):
        self.s = sessions
        self._lock = threading.Lock()
        self._acting: set[str] = set()
        self._cache: tuple[float, dict] = (0.0, {})
        self.audit_path = os.path.join(sessions.home, "audit", "tunnels.jsonl")

    # ------------------------------------------------------------------ the owner's policy
    def policy(self) -> dict:
        try:
            p = json.loads(self.s.store.setting(POLICY_KEY, "") or "{}")
        except ValueError:
            p = {}
        return {**DEFAULT_POLICY, **{k: v for k, v in p.items() if k in DEFAULT_POLICY}}

    def set_policy(self, change: dict) -> dict:
        p = self.policy()
        if "cli" in change:
            cli = str(change["cli"] or "").strip()
            if cli:
                why = trusted_program(cli)
                if why:
                    raise ValueError(f"{cli}: {why}")
            p["cli"] = cli
        if "allowed" in change:
            names = change["allowed"]
            if not isinstance(names, list) or not all(isinstance(n, str) and 0 < len(n) <= 80 for n in names):
                raise ValueError("allowed: a list of tunnel names")
            p["allowed"] = list(dict.fromkeys(names))
        self.s.store.set_setting(POLICY_KEY, json.dumps(p))
        self.audit({"event": "policy", "by": "owner", "cli_set": bool(p["cli"]), "allowed": p["allowed"]})
        self._cache = (0.0, {})
        return p

    def audit(self, entry: dict) -> None:
        line = json.dumps({"time": time.time(), **entry}, ensure_ascii=False)
        with self._lock:
            os.makedirs(os.path.dirname(self.audit_path), mode=0o700, exist_ok=True)
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def history(self, limit: int = 20) -> list[dict]:
        try:
            with open(self.audit_path, encoding="utf-8") as f:
                rows = f.readlines()[-limit:]
        except OSError:
            return []
        out = []
        for r in rows:
            try:
                out.append(json.loads(r))
            except ValueError:
                pass
        return out

    # ------------------------------------------------------------------ finding the manager
    def find(self) -> dict:
        """Where the manager program is, and how it was found; never a path with a version in it written here."""
        cands: list[tuple[str, str]] = []
        p = self.policy()
        if p["cli"]:
            cands.append((p["cli"], "your choice"))
        env = os.environ.get("AGMGD_TUNNEL_MANAGER", "")
        if env:
            cands.append((env, "AGMGD_TUNNEL_MANAGER"))
        on_path = shutil.which(PROG)
        if on_path:
            cands.append((on_path, "PATH"))
        try:
            for r in self.s.repos.all():
                lp = r.get("local_path") or ""
                if lp and os.path.basename(lp.rstrip("/")) == PROG:
                    cands.append((os.path.join(lp, ".venv", "bin", PROG), f"the connected repository {r.get('name') or r['id']}"))
        except Exception:
            pass
        refused = []
        for path, how in cands:
            why = trusted_program(path)
            if not why:
                return {"found": True, "path": path, "how": how, "refused": refused}
            refused.append({"path": path, "how": how, "why": why})
        return {"found": False, "path": "", "how": "", "refused": refused,
                "hint": "install MCP Tunnel Manager, connect its repository in Repos, or choose its program here"}

    def _env(self) -> dict:
        e = {k: v for k, v in os.environ.items() if k in SAFE_ENV}
        e.update(NO_COLOR="1", TERM="dumb")
        return e

    def _run(self, path: str, args: list[str], timeout: int) -> tuple[int, str, str]:
        # files, not pipes: a tunnel-client the manager starts must never hold our read open (start would hang)
        import tempfile
        with tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
            try:
                rc = subprocess.run([path, *args], stdout=o, stderr=e, timeout=timeout, env=self._env(),
                                    stdin=subprocess.DEVNULL, start_new_session=True).returncode
            except subprocess.TimeoutExpired:
                return 124, "", f"no answer within {timeout} s"
            except OSError as ex:
                return 127, "", str(ex)
            o.seek(0)
            e.seek(0)
            return rc, o.read(1 << 20).decode("utf-8", "replace"), e.read(1 << 16).decode("utf-8", "replace")

    def _json(self, path: str, args: list[str]):
        rc, out, err = self._run(path, args, READ_TIMEOUT)
        try:
            return json.loads(out), ""
        except ValueError:
            from .mcp_clients import mask
            return None, mask((err or out).strip().splitlines()[-1] if (err or out).strip() else f"exit {rc}")[:300]

    # ------------------------------------------------------------------ what is there
    def state(self, fresh: bool = False) -> dict:
        at, cached = self._cache
        if not fresh and cached and time.monotonic() - at < 5:
            return cached
        f = self.find()
        pol = self.policy()
        out = {"manager": {k: f[k] for k in ("found", "path", "how", "refused", "hint") if k in f},
               "policy": pol, "tunnels": [], "external": [], "errors": [], "audit": self.history(10),
               "note": "read from the manager's own command line; key sources shown by kind only"}
        if not f["found"]:
            self._cache = (time.monotonic(), out)
            return out
        rows, err = self._json(f["path"], ["list", "--json"])
        if err:
            out["errors"].append("list: " + err)
        ext, err2 = self._json(f["path"], ["external", "--json"])
        if err2:
            out["errors"].append("external: " + err2)
        instances = (ext or {}).get("instances", []) if isinstance(ext, dict) else []
        for t in rows if isinstance(rows, list) else []:
            name = str(t.get("name", ""))
            stn = t.get("standing") or {}
            st, err3 = self._json(f["path"], ["status", name, "--json"]) if t.get("health_url") or t.get("managed") else (None, "")
            mine = [i for i in instances if i.get("registered_as") == name]
            health = st if isinstance(st, dict) else {}
            port = ""
            url = str(t.get("health_url") or "")
            for i in mine:
                url = url or str(i.get("health_url") or "")
            if url.rsplit(":", 1)[-1].split("/")[0].isdigit():
                port = url.rsplit(":", 1)[-1].split("/")[0]
            out["tunnels"].append({
                "name": name, "tunnel": str(t.get("tunnel_id") or "")[:14], "kind": t.get("kind") or stn.get("how", ""),
                "managed": bool(t.get("managed")), "adopted_pid": t.get("adopted_pid"), "lapsed": t.get("lapsed"),
                "mcp": t.get("mcp"), "key": key_kind(t.get("key_source")), "health_url": url, "port": port,
                "stage": stn.get("stage", ""), "label": stn.get("label", ""), "missing": stn.get("missing", []),
                "can_stop": bool(stn.get("can_stop")), "can_restart": bool(stn.get("can_restart")),
                "verdict": health.get("verdict", ""), "live": health.get("live"), "ready": health.get("ready"),
                "version": health.get("version", ""), "uptime_s": health.get("uptime_seconds"),
                "reason": health.get("reason", "") or (err3 if err3 else ""),
                "instances": len(mine), "pids": [i.get("pid") for i in mine],
                "allowed": name in pol["allowed"]})
        known = {t["name"] for t in out["tunnels"]}
        for i in instances:
            if i.get("registered_as") not in known:
                out["external"].append({k: i.get(k) for k in ("pid", "kind", "tunnel", "health_url", "verdict", "live", "ready",
                                                              "version", "reason", "found_by")})
        for t in out["tunnels"]:
            t["actions"] = self._actions(t)
        self._cache = (time.monotonic(), out)
        return out

    @staticmethod
    def _actions(t: dict) -> list[str]:
        if not t["allowed"] or not t["managed"]:
            return []
        acts = []
        if t["instances"] == 0 and not t["live"]:
            acts.append("start")
        if t["can_stop"] and (t["instances"] or t["live"]):
            acts.append("stop")
        if t["can_restart"]:
            acts.append("restart")
        return acts

    # ------------------------------------------------------------------ actions
    def act(self, name: str, action: str, confirm: str) -> dict:
        """start | stop | restart one tunnel the owner ticked, that the manager manages, through the manager's own
        command. The name must be typed back. One action at a time per tunnel."""
        if action not in ("start", "stop", "restart"):
            raise ValueError("action: start, stop or restart")
        why = ""
        if str(confirm).strip() != name:
            why = "type the tunnel's name to confirm"
        st = self.state(fresh=True)
        t = next((x for x in st["tunnels"] if x["name"] == name), None)
        if not why and not st["manager"]["found"]:
            why = "MCP Tunnel Manager was not found"
        elif not why and t is None:
            why = f"no tunnel named {name} in MCP Tunnel Manager"
        elif not why and not t["allowed"]:
            why = "not ticked in Agent Manager: tick it first (Tunnels › may be started and stopped here)"
        elif not why and not t["managed"]:
            why = "watched or adopted by MCP Tunnel Manager, not managed: read-only here"
        elif not why and action not in t["actions"]:
            why = {"start": "it already runs (one instance only)", "stop": "it does not run, or the manager may not stop it",
                   "restart": "the manager may not restart it"}[action]
        if why:
            self.audit({"event": action, "tunnel": name, "by": "owner", "result": "refused", "why": why})
            raise PermissionError(why)
        with self._lock:
            if name in self._acting:
                raise ValueError("an action on this tunnel is already running")
            self._acting.add(name)
        try:
            rc, out, err = self._run(st["manager"]["path"], [action, name, "--yes"], ACT_TIMEOUT)
        finally:
            with self._lock:
                self._acting.discard(name)
        from .mcp_clients import mask
        said = mask((out + "\n" + err).strip())[-600:]
        result = "done" if rc == 0 else ("refused by the manager" if rc == 2 else "failed")
        self.audit({"event": action, "tunnel": name, "by": "owner", "result": result, "exit": rc})
        self._cache = (0.0, {})
        return {"tunnel": name, "action": action, "result": result, "exit": rc, "said": said}
