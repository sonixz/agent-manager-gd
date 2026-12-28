#!/usr/bin/env python3
"""Before and after updating Agent Manager GD (Loop 63): reads, plans, compares. It never acts.

    python3 tools/update_check.py                      # inventory + verdict + the plan, for the default install
    python3 tools/update_check.py --save before.json   # the same, and the snapshot kept for after
    python3 tools/update_check.py --compare before.json  # after the update: what survived, what changed
    options: --socket agmgd --port 8790 --home ~/.local/share/agent-manager-gd --checkout <repo> --tunnel 8080,18771 --json

What it reads: the private tmux server (`tmux -L <socket>`: sessions, panes, their pids), /proc (the engine and the MCP
servers: pid, start, folder, parent chain; never a process's environment), the engine's /health (no token), the
records the engine and MCP servers write at their start (<home>/provenance), the tunnels' health pages, and the
checkout's HEAD and reflog (git with hooks, fsmonitor and pager turned off).

What it never does: stop, start or signal anything, write to tmux, touch a tunnel, read a token or a key. There is no
« apply »: the plan is commands for the owner to run, each named with its pid. When the picture is ambiguous (two
engines on one port, an engine from another folder, no tmux server, an engine that does not answer) it refuses to
plan and says why (exit 2)."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT_SAFE = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.pager=cat"]
SECRETISH = re.compile(r"((?:KEY|TOKEN|SECRET|PASSWORD)[A-Z_]*=)\S+|(sk-[A-Za-z0-9_-]{6})[A-Za-z0-9_-]+", re.I)


def redact(s: str) -> str:
    return SECRETISH.sub(lambda m: (m.group(1) or m.group(2)) + "…", s)


def tmux_env() -> dict:
    # never the owner's own tmux: $TMUX would win over -L; TMUX_TMPDIR (a private server folder) is kept
    return {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}


def tmux(socket: str, *args: str) -> str | None:
    try:
        r = subprocess.run(["tmux", "-L", socket, *args], capture_output=True, text=True, timeout=10, env=tmux_env())
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def tmux_inventory(socket: str) -> dict:
    out = tmux(socket, "list-sessions", "-F", "#{session_name}\t#{session_created}\t#{session_attached}\t#{session_windows}")
    if out is None:
        return {"server": False, "sessions": [], "panes": []}
    sessions = []
    for line in out.splitlines():
        n, created, attached, windows = (line.split("\t") + ["", "", "", ""])[:4]
        sessions.append({"name": n, "created": int(created or 0), "attached": int(attached or 0), "windows": int(windows or 0)})
    panes = []
    for line in (tmux(socket, "list-panes", "-a", "-F",
                      "#{session_name}\t#{pane_id}\t#{pane_pid}\t#{pane_dead}\t#{pane_current_command}") or "").splitlines():
        n, pid_, ppid, dead, cmd = (line.split("\t") + [""] * 5)[:5]
        panes.append({"session": n, "pane": pid_, "pid": int(ppid or 0), "dead": dead == "1", "command": cmd})
    server = [p for p in procs() if re.search(r"(^|/)tmux\b.*-L " + re.escape(socket) + r"\b", p["cmd"]) and
              ("new-session" in p["cmd"] or "start-server" in p["cmd"])]
    return {"server": True, "server_pid": server[0]["pid"] if server else None, "sessions": sessions, "panes": panes}


_BOOT = None


def boot_time() -> float:
    global _BOOT
    if _BOOT is None:
        with open("/proc/stat") as f:
            _BOOT = float(next(l for l in f if l.startswith("btime")).split()[1])
    return _BOOT


def procs() -> list[dict]:
    """Every process: pid, ppid, start (wall seconds), command line. Never its environment."""
    hz = os.sysconf("SC_CLK_TCK")
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            with open(f"/proc/{d}/stat") as f:
                st = f.read()
            fields = st[st.rindex(")") + 2:].split()
            out.append({"pid": int(d), "ppid": int(fields[1]), "start": round(boot_time() + int(fields[19]) / hz, 1), "cmd": cmd})
        except (OSError, ValueError, IndexError):
            continue
    return out


def cwd_of(pid: int) -> str | None:
    try:
        return os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return None


def http_json(url: str, timeout: float = 3.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception:
        return None


def http_text(url: str, timeout: float = 3.0) -> str | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return None


def listening_pids(port: int) -> list[int]:
    """The pids holding a listening socket on 127.0.0.1:<port> (/proc/net/tcp, then each process's fd links)."""
    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(table) as f:
                next(f)
                for line in f:
                    c = line.split()
                    if c[3] == "0A" and int(c[1].rsplit(":", 1)[1], 16) == port:
                        inodes.add(c[9])
        except (OSError, StopIteration, IndexError, ValueError):
            continue
    pids = []
    for d in os.listdir("/proc") if inodes else []:
        if not d.isdigit():
            continue
        try:
            for fd in os.listdir(f"/proc/{d}/fd"):
                link = os.readlink(f"/proc/{d}/fd/{fd}")
                if link.startswith("socket:[") and link[8:-1] in inodes:
                    pids.append(int(d))
                    break
        except OSError:
            continue
    return sorted(pids)


def record(home: str, component: str, pid: int) -> dict | None:
    try:
        with open(os.path.join(home, "provenance", f"{component}-{pid}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def reflog(checkout: str) -> list[tuple[float, str]]:
    try:
        r = subprocess.run(["git", *GIT_SAFE, "-C", checkout, "reflog", "--date=unix", "--format=%gd %H", "HEAD"],
                           capture_output=True, text=True, timeout=20,
                           env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in r.stdout.splitlines():
        m = re.match(r"HEAD@\{(\d+)\} ([0-9a-f]{40})", line)
        if m:
            out.append((float(m.group(1)), m.group(2)))
    return sorted(out)


def at(log: list[tuple[float, str]], when: float) -> str | None:
    """The commit the checkout was on at a time, by its reflog: a hint, not a proof (the wall clock can step back)."""
    c = None
    for t, sha in log:
        if t <= when:
            c = sha
    return c


def ancestors(pid: int, by_pid: dict) -> list[int]:
    chain, seen = [], set()
    while pid in by_pid and pid not in seen and pid > 1:
        seen.add(pid)
        chain.append(pid)
        pid = by_pid[pid]["ppid"]
    return chain


def inventory(a) -> dict:
    ps = procs()
    by_pid = {p["pid"]: p for p in ps}
    tm = tmux_inventory(a.socket)
    pane_of = {p["pid"]: p for p in tm["panes"]}
    log = reflog(a.checkout)
    # the engine(s) for this port
    health = http_json(f"http://127.0.0.1:{a.port}/health")
    build = (health or {}).get("build") if isinstance(health, dict) else None
    engines = []
    for p in ps:
        if re.search(r"python[0-9.]*\s+-m\s+engine\b", p["cmd"]):
            m = re.search(r"--port\s+(\d+)", p["cmd"])
            port = int(m.group(1)) if m else 8790
            if port != a.port:
                continue
            rec = record(a.home, "engine", p["pid"])
            if not rec and isinstance(build, dict) and build.get("pid") == p["pid"]:
                rec = {**build, "from": "/health"}   # its record is not written yet (git still measuring) or not readable
            engines.append({"pid": p["pid"], "ppid": p["ppid"], "start": p["start"], "cwd": cwd_of(p["pid"]),
                            "cmd": redact(p["cmd"])[:160], "record": rec,
                            "checkout_at_start_hint": None if rec else at(log, p["start"])})

    # every MCP server of Agent Manager, and where it hangs
    mcps = []
    for p in ps:
        if "mcp_agents.py" not in p["cmd"] or p["cmd"].startswith(("bash", "sh ", "/bin/sh")) or "dotenvx" in p["cmd"]:
            continue
        chain = ancestors(p["pid"], by_pid)
        where, session = "outside Agent Manager", None
        for q in chain[1:]:
            if q in pane_of:
                where, session = "in a session", pane_of[q]["session"]
                break
            exe = os.path.basename(by_pid[q]["cmd"].split(" ", 1)[0])
            if exe == "tunnel-client":
                where = "a tunnel"
                break
            if exe == "tmux":   # a pane of another tmux server: not this socket's
                break
        m = re.search(r"--client\s+([A-Za-z0-9]+)", p["cmd"])
        rec = record(a.home, "mcp", p["pid"])
        mcps.append({"pid": p["pid"], "start": p["start"], "client": m.group(1) if m else None, "where": where,
                     "session": session, "record": rec, "checkout_at_start_hint": None if rec else at(log, p["start"])})
    tunnels = []
    for port in [int(x) for x in a.tunnel.split(",") if x.strip()]:
        ready = http_text(f"http://127.0.0.1:{port}/readyz")
        metrics = http_text(f"http://127.0.0.1:{port}/metrics") or ""
        m = re.search(r"commands_poll_last_successful_timestamp_seconds\{[^}]*\}\s+([0-9.e+]+)", metrics)
        owner = listening_pids(port)
        tunnels.append({"health_port": port, "ready": (ready or "").strip() == "ready",
                        "last_poll_age_s": round(time.time() - float(m.group(1)), 1) if m else None, "pids": owner})
    head = None
    try:
        head = subprocess.run(["git", *GIT_SAFE, "-C", a.checkout, "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=20).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"taken": time.time(), "socket": a.socket, "port": a.port, "checkout": a.checkout, "checkout_head": head,
            "tmux": tm, "engines": engines, "health": health, "mcp": mcps, "tunnels": tunnels}


def reconcile(inv: dict) -> dict:
    """Sessions against MCP servers: which sessions have none (a shell, Codex, an ended pane), which servers hang
    outside a session (a tunnel, a Claude Code started elsewhere)."""
    names = [s["name"] for s in inv["tmux"]["sessions"]]
    with_mcp = {m["session"] for m in inv["mcp"] if m["session"]}
    per = {}
    for m in inv["mcp"]:
        if m["session"]:
            per[m["session"]] = per.get(m["session"], 0) + 1
    commands = {}
    for p in inv["tmux"]["panes"]:
        commands.setdefault(p["session"], []).append("ended" if p["dead"] else p["command"])
    return {"tmux_sessions": len(names), "mcp_servers": len(inv["mcp"]),
            "mcp_in_sessions": sum(per.values()), "sessions_with_mcp": len(with_mcp),
            "sessions_without_mcp": [{"session": n, "panes": commands.get(n, [])} for n in names if n not in with_mcp],
            "sessions_with_several": {k: v for k, v in per.items() if v > 1},
            "mcp_outside_sessions": [{"pid": m["pid"], "where": m["where"], "client": m["client"]} for m in inv["mcp"] if not m["session"]]}


def verdict(inv: dict) -> tuple[list[str], list[str]]:
    refusals, notes = [], []
    if not inv["tmux"]["server"]:
        refusals.append(f"no tmux server on socket « {inv['socket']} »: nothing to keep, or the wrong socket")
    if len(inv["engines"]) > 1:
        refusals.append("several engines for port %d (pids %s): which one to stop is not clear" %
                        (inv["port"], ", ".join(str(e["pid"]) for e in inv["engines"])))
    for e in inv["engines"]:
        if e["cwd"] and os.path.realpath(e["cwd"]) != os.path.realpath(inv["checkout"]):
            refusals.append(f"the engine (pid {e['pid']}) runs from {e['cwd']}, not from {inv['checkout']}")
    if inv["engines"] and not (inv["health"] or {}).get("ok"):
        refusals.append("the engine does not answer /health: look first, do not stop it blind")
    if not inv["engines"]:
        notes.append("no engine runs for this port: the app will start one from the checkout")
    for t in inv["tunnels"]:
        if not t["ready"]:
            notes.append(f"the tunnel behind :{t['health_port']} is not ready (before any change): note it, do not touch it here")
    for e in inv["engines"]:
        r = e["record"]
        if r and r.get("commit") and inv["checkout_head"] and r["commit"] != inv["checkout_head"]:
            notes.append(f"the engine runs {r['commit'][:7]}, the checkout is at {inv['checkout_head'][:7]}: an engine restart takes the checkout's")
        if not r:
            h = e["checkout_at_start_hint"]
            notes.append("the engine (pid %d) predates provenance records: its code is unknown%s" %
                         (e["pid"], f"; the reflog hints {h[:7]} at its start (a hint, not a proof)" if h else ""))
    old = [m for m in inv["mcp"] if not m["record"]]
    if old:
        notes.append(f"{len(old)} MCP servers predate provenance records: their code is unknown (each keeps what it loaded until its session or tunnel restarts)")
    return refusals, notes


def plan(inv: dict) -> list[str]:
    e = inv["engines"][0] if inv["engines"] else None
    steps = [
        "1. Keep this snapshot: python3 tools/update_check.py --save ~/agmgd-before.json",
        "2. Close the Agent Manager GD window (the app). Sessions, tunnels and MCP servers keep running.",
    ]
    if e:
        steps.append(f"3. Stop this engine only: kill -TERM {e['pid']}   (python3 -m engine --port {inv['port']}; never pkill, "
                     "never tmux kill-server, never wsl --shutdown)")
        steps.append(f"4. Check it ended and tmux did not: ps -p {e['pid']} (gone) ; tmux -L {inv['socket']} ls (still "
                     f"{len(inv['tmux']['sessions'])} sessions)")
    else:
        steps.append("3. (no engine to stop)")
        steps.append(f"4. tmux -L {inv['socket']} ls: still {len(inv['tmux']['sessions'])} sessions")
    steps += [
        "5. Open the app again (it starts the new engine from the checkout): see docs/UPDATE.md for the exact Windows command.",
        "6. Compare: python3 tools/update_check.py --compare ~/agmgd-before.json (sessions, panes, tunnels unchanged; new engine; its commit).",
        "Rollback: the same steps after git checkout of the previous commit in the checkout (or a revert on main), see docs/UPDATE.md.",
    ]
    return steps


def compare(before: dict, now: dict) -> list[tuple[bool, str]]:
    out = []
    b_names = {s["name"] for s in before["tmux"]["sessions"]}
    n_names = {s["name"] for s in now["tmux"]["sessions"]}
    gone = sorted(b_names - n_names)
    out.append((not gone, f"tmux sessions kept: {len(b_names & n_names)}/{len(b_names)}" + (f"; gone: {', '.join(gone)}" if gone else "")))
    b_p = {(p["session"], p["pane"]): p["pid"] for p in before["tmux"]["panes"]}
    n_p = {(p["session"], p["pane"]): p["pid"] for p in now["tmux"]["panes"]}
    changed = [f"{k[0]}{k[1]}" for k, v in b_p.items() if k in n_p and n_p[k] != v]
    lost = [f"{k[0]}{k[1]}" for k in b_p if k not in n_p]
    out.append((not changed and not lost, f"panes with the same pid: {len(b_p) - len(changed) - len(lost)}/{len(b_p)}" +
                (f"; changed: {', '.join(changed[:8])}" if changed else "") + (f"; lost: {', '.join(lost[:8])}" if lost else "")))
    if before["tmux"].get("server_pid") and now["tmux"].get("server_pid"):
        out.append((before["tmux"]["server_pid"] == now["tmux"]["server_pid"], f"tmux server pid {before['tmux']['server_pid']} → {now['tmux']['server_pid']}"))
    b_e = [e["pid"] for e in before["engines"]]
    n_e = [e["pid"] for e in now["engines"]]
    out.append((bool(n_e) and (now["health"] or {}).get("ok") is True, f"engine pid {b_e or '—'} → {n_e or '—'}; /health {'ok' if (now['health'] or {}).get('ok') else 'no answer'}"))
    build = (now["health"] or {}).get("build") or {}
    out.append((bool(build.get("commit")), "engine build: " + (" · ".join(str(build.get(k)) for k in ("kind", "version", "commit", "verified"))
                                                             if build else "not reported (an engine older than Loop 63)")))
    for bt in before["tunnels"]:
        nt = next((t for t in now["tunnels"] if t["health_port"] == bt["health_port"]), None)
        ok = bool(nt and nt["ready"] and nt["pids"] == bt["pids"])
        out.append((ok, f"tunnel :{bt['health_port']} ready {bt['ready']} → {nt['ready'] if nt else '—'}; pids {bt['pids']} → {nt['pids'] if nt else '—'}"))
    b_m = {m["pid"] for m in before["mcp"] if m["where"] == "a tunnel"}
    n_m = {m["pid"] for m in now["mcp"] if m["where"] == "a tunnel"}
    out.append((b_m <= n_m, f"tunnel MCP servers kept: {sorted(b_m & n_m)}" + (f"; gone: {sorted(b_m - n_m)}" if b_m - n_m else "")))
    return out


def text(inv: dict, rec: dict, refusals: list[str], notes: list[str], steps: list[str]) -> str:
    L = [f"Agent Manager GD · update check · {time.strftime('%Y-%m-%d %H:%M:%S')} (reads only)",
         f"checkout {inv['checkout']} at {(inv['checkout_head'] or 'unknown')[:7]}",
         f"tmux -L {inv['socket']}: " + (f"{len(inv['tmux']['sessions'])} sessions, {len(inv['tmux']['panes'])} panes, server pid "
                                          f"{inv['tmux'].get('server_pid') or 'unknown'}" if inv["tmux"]["server"] else "no server")]
    for s in inv["tmux"]["sessions"]:
        panes = [p for p in inv["tmux"]["panes"] if p["session"] == s["name"]]
        L.append("  %-14s %s" % (s["name"], ", ".join(f"{p['pane']} pid {p['pid']}{' (ended)' if p['dead'] else ''} {p['command']}" for p in panes)))
    for e in inv["engines"]:
        r = e["record"]
        L.append(f"engine pid {e['pid']} since {time.strftime('%Y-%m-%d %H:%M', time.localtime(e['start']))} in {e['cwd']}: " +
                 (f"{r.get('kind')} · {r.get('version')} · {str(r.get('commit'))[:7]} · {r.get('verified')}" if r else
                  "code unknown (no record)" + (f", reflog hint {e['checkout_at_start_hint'][:7]}" if e["checkout_at_start_hint"] else "")))
    if not inv["engines"]:
        L.append(f"engine: none on port {inv['port']}")
    L.append(f"MCP servers: {rec['mcp_servers']} ({rec['mcp_in_sessions']} in {rec['sessions_with_mcp']} sessions, "
             f"{len(rec['mcp_outside_sessions'])} outside); sessions without one: {len(rec['sessions_without_mcp'])}")
    for s in rec["sessions_without_mcp"]:
        L.append(f"  no MCP: {s['session']} ({', '.join(s['panes']) or 'no pane'})")
    for m in rec["mcp_outside_sessions"]:
        L.append(f"  outside a session: pid {m['pid']} ({m['where']}{', client ' + m['client'] if m['client'] else ''})")
    for k, v in rec["sessions_with_several"].items():
        L.append(f"  several MCP servers in {k}: {v}")
    for t in inv["tunnels"]:
        L.append(f"tunnel :{t['health_port']}: {'ready' if t['ready'] else 'NOT ready'}, last poll "
                 f"{t['last_poll_age_s'] if t['last_poll_age_s'] is not None else '?'} s ago, pids {t['pids'] or 'unknown'}")
    for n in notes:
        L.append("note: " + n)
    if refusals:
        L.append("REFUSED: no plan while this is unclear:")
        L += ["  - " + r for r in refusals]
    else:
        L.append("Plan (for you to run; this tool runs none of it):")
        L += ["  " + s for s in steps]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--socket", default=os.environ.get("AGMGD_TMUX_SOCKET", "agmgd"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("AGMGD_PORT", "8790")))
    ap.add_argument("--home", default=os.environ.get("AGMGD_HOME") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "agent-manager-gd"))
    ap.add_argument("--checkout", default=os.environ.get("AGMGD_CHECKOUT", HERE))
    ap.add_argument("--tunnel", default="8080,18771", help="health ports of the tunnels, comma separated ('' for none)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--save", help="also write the snapshot here (for --compare after)")
    ap.add_argument("--compare", help="a snapshot taken before: say what survived")
    a = ap.parse_args(argv)
    inv = inventory(a)
    rec = reconcile(inv)
    refusals, notes = verdict(inv)
    steps = [] if refusals else plan(inv)
    if a.save:
        with open(a.save, "w", encoding="utf-8") as f:
            json.dump(inv, f, indent=1)
    if a.compare:
        with open(a.compare, encoding="utf-8") as f:
            before = json.load(f)
        # a new engine measures its code aside (git, a second or more on a busy machine): wait for it, bounded
        t0 = time.monotonic()
        while (((inv["health"] or {}).get("build") or {}).get("verified") == "measuring") and time.monotonic() - t0 < 60:
            time.sleep(1)
            inv["health"] = http_json(f"http://127.0.0.1:{a.port}/health")
        res = compare(before, inv)
        if a.json:
            print(json.dumps({"compare": [{"ok": ok, "what": w} for ok, w in res]}, indent=1))
        else:
            for ok, w in res:
                print(("PASS " if ok else "FAIL ") + w)
        return 0 if all(ok for ok, _ in res) else 1
    if a.json:
        print(json.dumps({"inventory": inv, "reconcile": rec, "refusals": refusals, "notes": notes, "plan": steps}, indent=1))
    else:
        print(text(inv, rec, refusals, notes, steps))
    return 2 if refusals else 0


if __name__ == "__main__":
    sys.exit(main())
