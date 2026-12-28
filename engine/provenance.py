"""Where the running code comes from, captured once when a process starts (Loop 63).

The engine, each MCP server (mcp_agents.py) and the app say what they loaded, measured at their own start, never
guessed later from the checkout on disk (which moves while they run: a merge into main does not change a running
engine). For one component:

- `code_sha256`: a digest of the files it loads, read at start (engine/*.py for the engine and the MCP servers;
  app/**/*.gd, *.tscn and project.godot for the app). Carriage returns are left out, so a Windows checkout and the
  commit agree.
- `commit`: the commit the checkout was on at start (`git rev-parse HEAD`), or the one an exported build recorded in
  BUILD.json beside it; `null` when neither is known.
- `verified`: whether the files read at start are exactly that commit's files (the same digest computed from git's own
  blobs, without a filter, hook or fsmonitor): "same as commit", "differs from commit" (edited, or a checkout that
  moved between start and the measure), or "unknown".
- `kind`: "source" (a git checkout), "export" (a release folder with BUILD.json) or "unknown".

Nothing here reads a secret: only code files, HEAD and git's blobs. Standard library only (mcp_agents.py imports it
without the package)."""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import subprocess
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT_SAFE = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.pager=cat"]
APP_SUFFIXES = (".gd", ".tscn")


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(root: str, *args: str, data: bytes | None = None) -> bytes | None:
    try:
        r = subprocess.run(["git", *GIT_SAFE, "-C", root, *args], input=data, capture_output=True, timeout=20,
                           env=_clean_env())
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def wanted(component: str, rel: str) -> bool:
    """The files a component loads, as paths relative to the repository root (or the release folder)."""
    if component in ("engine", "mcp"):
        return rel.startswith("engine/") and rel.count("/") == 1 and rel.endswith(".py")
    if component == "app":
        if not rel.startswith("app/") or "/." in rel:
            return False
        return rel == "app/project.godot" or rel.endswith(APP_SUFFIXES)
    return False


def digest(files: dict[str, bytes]) -> str:
    """One digest for a set of files {relative path: content}; \\r removed, order fixed."""
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(files[rel].replace(b"\r", b"")).digest())
    return h.hexdigest()


def files_on_disk(component: str, root: str = ROOT) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    top = os.path.join(root, "app" if component == "app" else "engine")
    for base, dirs, names in os.walk(top):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for n in names:
            rel = os.path.relpath(os.path.join(base, n), root).replace(os.sep, "/")
            if wanted(component, rel):
                try:
                    with open(os.path.join(base, n), "rb") as f:
                        out[rel] = f.read()
                except OSError:
                    pass
    return out


def files_at_commit(component: str, commit: str, root: str = ROOT) -> dict[str, bytes] | None:
    """The same files read from git's blobs at a commit (no checkout, no filter)."""
    top = "app" if component == "app" else "engine"
    listing = _git(root, "ls-tree", "-r", "-z", commit, "--", top)
    if listing is None:
        return None
    entries = []
    for item in listing.split(b"\0"):
        if not item:
            continue
        meta, _, path = item.partition(b"\t")
        parts = meta.split()
        rel = path.decode("utf-8", "replace")
        if len(parts) == 3 and parts[1] == b"blob" and wanted(component, rel):
            entries.append((rel, parts[2].decode()))
    if not entries:
        return {}
    raw = _git(root, "cat-file", "--batch", data="".join(sha + "\n" for _, sha in entries).encode())
    if raw is None:
        return None
    out: dict[str, bytes] = {}
    pos = 0
    for rel, _sha in entries:
        nl = raw.index(b"\n", pos)
        size = int(raw[pos:nl].split()[2])
        out[rel] = raw[nl + 1:nl + 1 + size]
        pos = nl + 1 + size + 1
    return out


def commit_digest(component: str, commit: str, root: str = ROOT) -> str | None:
    f = files_at_commit(component, commit, root)
    return None if f is None else digest(f)


def head(root: str = ROOT) -> str | None:
    out = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    return out.decode().strip() if out else None


def describe(root: str = ROOT) -> str | None:
    out = _git(root, "describe", "--tags", "--always", "--abbrev=7")
    return out.decode().strip() if out else None


def describe_commit(commit: str, root: str = ROOT) -> str | None:
    out = _git(root, "describe", "--tags", "--always", "--abbrev=7", commit)
    return out.decode().strip() if out else None


def build_file(root: str = ROOT) -> dict | None:
    """BUILD.json, written by tools/build_release.sh beside an exported build: {version, commit, built}."""
    try:
        with open(os.path.join(root, "BUILD.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def verdict(code: str, at_commit: str | None) -> str:
    if not at_commit:
        return "unknown"
    return "same as commit" if code == at_commit else "differs from commit"


def capture(component: str, root: str = ROOT) -> dict:
    """What this process loaded, measured now (call it once, at start): the files' digest, at once."""
    started = time.time()
    info = {"component": component, "pid": os.getpid(), "started": round(started, 3),
            "started_iso": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(started)), "root": root,
            "code_sha256": digest(files_on_disk(component, root)), "kind": "unknown", "version": None, "commit": None,
            "commit_from": None, "verified": "measuring"}
    return info


def complete(info: dict) -> dict:
    """The git part (a second or two on a Windows disk): HEAD, its tag, and whether the files read at start are that
    commit's. Run it in a thread so a server answers at once; HEAD read here, if the checkout moved in between, shows
    as « differs from commit »."""
    root, component = info["root"], info["component"]
    t0 = time.monotonic()
    b = build_file(root)
    commit = head(root) if os.path.exists(os.path.join(root, ".git")) else None
    if commit:
        info.update(kind="source", commit=commit, version=describe(root),
                    commit_from="git HEAD, read %d ms after start" % max(0, int((time.time() - info["started"]) * 1000)))
    elif b:
        info.update(kind="export", commit=b.get("commit") or None, commit_from="BUILD.json" if b.get("commit") else None,
                    version=b.get("version"))
    if info["kind"] == "export":
        # a release folder has no git: its files are checked against the digest the build recorded beside them
        built = (b or {}).get("engine_sha256" if component in ("engine", "mcp") else "app_sha256")
        info["verified"] = ("same as build" if built == info["code_sha256"] else "differs from build") if built else "unknown"
    else:
        info["verified"] = verdict(info["code_sha256"], commit_digest(component, info["commit"], root)) if info["commit"] else "unknown"
    info["measured_ms"] = int((time.monotonic() - t0) * 1000)
    return info


def start(component: str, home: str | None, root: str = ROOT) -> dict:
    """capture() now, complete() and write() in a background thread; returns the dict that thread fills in."""
    import threading
    info = capture(component, root)

    def _rest() -> None:
        complete(info)
        if home:
            write(home, info)
    threading.Thread(target=_rest, daemon=True, name="provenance").start()
    return info


def check_report(report: dict, root: str = ROOT) -> dict:
    """The app's own report (it has no git on Windows): checked here against the commit it read from .git."""
    code = str(report.get("code_sha256") or "")
    commit = str(report.get("commit") or "")
    out = {k: report.get(k) for k in ("kind", "version", "commit", "commit_from", "code_sha256", "started_iso", "root")}
    out["component"] = "app"
    out["verified"] = "unknown"
    if code and commit and all(c in "0123456789abcdef" for c in commit) and 7 <= len(commit) <= 64:
        out["verified"] = verdict(code, commit_digest("app", commit, root))
        if not out.get("version"):
            out["version"] = describe_commit(commit, root)
    return out


def write(home: str, info: dict) -> str | None:
    """<home>/provenance/<component>-<pid>.json, removed when the process ends normally; read by tools/update_check.py."""
    try:
        d = os.path.join(home, "provenance")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"{info['component']}-{info['pid']}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(info, f, indent=1)
    except OSError:
        return None

    def _gone() -> None:
        try:
            os.remove(path)
        except OSError:
            pass
    atexit.register(_gone)
    return path


def alive(rec: dict) -> bool | None:
    """Whether the process a record names still runs, and is the same program (a reused pid is not it)."""
    try:
        with open(f"/proc/{int(rec.get('pid'))}/cmdline", "rb") as f:
            cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except (OSError, TypeError, ValueError):
        return False if os.path.isdir("/proc") else None
    want = "mcp_agents.py" if rec.get("component") == "mcp" else "engine" if rec.get("component") == "engine" else ""
    return bool(want) and want in cmd


def short(info: dict | None) -> str:
    """One line for people: « source v0.39.1-alpha-140-g2de18bd · 2de18bd · same as commit »."""
    if not info:
        return "unknown"
    c = info.get("commit")
    return " · ".join([str(info.get("kind") or "unknown"), str(info.get("version") or "version unknown"),
                       c[:7] if c else "commit unknown", str(info.get("verified") or "unknown")])
