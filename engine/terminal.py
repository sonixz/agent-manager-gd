"""Loop 56: governed terminals for clients from outside (ChatGPT through OpenAI's tunnel).

Owner, 2026-12-05: « Need add a SAFE native terminal option exposed to the client MCP if owner authorizes it, plus
read screen, send commands and stop/resume as appropriate. EXPLICIT SECURITY: native shell access is more privileged
than coding agent instruction. Default disabled for external MCP clients; require explicit per-client terminal
permission and owner-approved repo/workdir; no command execution absent that permission. … Avoid offering blanket
unrestricted shell by accident. »

What a governed terminal is, and is not:
- Not a shell. A command is one program and its arguments, parsed here and run directly by engine/terminal_runner.py
  in the session's tmux pane. Pipes, redirections, `;`, `&&`, `$(…)`, backquotes, wildcards, `~`, variable
  assignments and several lines are refused, with the rule that refused them.
- Two locks, both the owner's, both off by default: the terminal policy (Repos › Terminals for clients: the programs
  allowlisted, each pinned to its absolute path; the read-only basics on or off; the repositories where terminals may
  open) and the client's own « opens terminals » tick in its card. A client starts a terminal only in a repository
  that is both ticked for it and in the policy.
- Confinement: the folder and every path in the arguments resolve (links followed) inside the repository; files that
  look like secrets (.env, keys, tokens, .git, .ssh…) are refused as arguments.
- Every decision, accepted or refused, is written to <home>/audit/terminal.jsonl (masked) and the runner prints each
  command in the pane before it runs, so the owner sees it.
- No shell or interpreter can be allowlisted (bash, python, node, env, sudo…): one would run anything.

What it cannot promise: an allowlisted program's own features are the program's (an editor or pager with a shell
escape would give a shell); paths are checked before the program starts (a link swapped in between is not seen);
options with a path glued to them (-fPATH) are only checked as a whole word; the program runs as the owner, with the
owner's HOME.
"""
from __future__ import annotations

import json
import os
import re
import secrets as _rand
import shlex
import sys
import time

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "terminal_runner.py")
NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,39}$")
MAX_LINE, MAX_ARGS, MAX_ARG = 2000, 32, 512
MAX_RUNNING = 3            # running terminals per client
BASICS_TIMEOUT_S = 30
DEFAULT_TIMEOUT_S = 300
MAX_TIMEOUT_S = 86400
DEFAULT_POLICY = {"programs": [], "basics": False, "repos": []}

# Never allowlisted: each runs whatever it is told (a shell, an interpreter, a launcher of other programs).
NEVER = re.compile(r"^(sh|bash|zsh|dash|ksh|mksh|fish|csh|tcsh|ash|busybox|toybox|nu|pwsh|powershell(\.exe)?|cmd(\.exe)?|"
                   r"python[0-9.]*|pypy[0-9.]*|perl[0-9.]*|ruby[0-9.]*|node|nodejs|deno|bun|php[0-9.]*|lua[0-9.]*|"
                   r"tclsh[0-9.]*|wish|osascript|env|sudo|su|doas|pkexec|runuser|setsid|nohup|xargs|parallel|"
                   r"find|awk|gawk|mawk|nawk|sed|vim?|nvim|emacs|nano|less|more|man|ssh|scp|sftp|tmux|screen|script|"
                   r"expect|watch|timeout|nice|ionice|strace|gdb|make|docker|podman|kubectl|wsl(\.exe)?)$")

# The read-only basics (one switch in the policy): fixed programs from the system's own folders, short time limit.
BASICS = ("pwd", "ls", "cat", "head", "tail", "wc", "git")
GIT_SUBCOMMANDS = ("status", "log", "diff", "show", "branch", "rev-parse", "ls-files", "remote")
GIT_DENIED = ("-c", "-C", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env", "--output",
              "--ext-diff", "--textconv", "--upload-pack", "--receive-pack", "--exec", "-o", "--show-signature")
# A repository's own config can make a read run a program (core.fsmonitor in status, diff.external and textconv in
# diff/show/log, gpg.program through log.showSignature): those are turned off for every basics git command.
GIT_SAFE = ["--no-pager", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "core.pager=cat",
            "-c", "core.hooksPath=/dev/null", "-c", "diff.external="]   # filters: safegit.neutral(cwd), added per command
SYSTEM_BIN = ("/usr/bin", "/bin")

SECRET_NAME = re.compile(r"(?i)^(\.env(\..*)?|.*\.(pem|key|p12|pfx|jks|keystore|token|kdbx|asc|gpg)|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?|"
                         r"\.netrc|\.npmrc|\.pypirc|\.git-credentials|\.pgpass|credentials(\..*)?|secrets?(\..*)?|"
                         r"\.dockercfg|config\.json|known_hosts|authorized_keys|.*\.sqlite3?)$")
SECRET_DIRS = {".git", ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".config"}
OPERATORS = set("|&;<>()")


class Refused(ValueError):
    """A command or a start the policy refuses; the message names the rule."""


def inside(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip("/") + "/")


class Terminals:
    def __init__(self, sessions):
        self.s = sessions
        self.folder = os.path.join(sessions.home, "terminals")
        self.audit_path = os.path.join(sessions.home, "audit", "terminal.jsonl")

    # ---------------------------------------------------------------- the owner's policy
    def policy(self) -> dict:
        try:
            p = json.loads(self.s.store.setting("terminal_policy", "") or "{}")
        except ValueError:
            p = {}
        return {**DEFAULT_POLICY, **{k: v for k, v in p.items() if k in DEFAULT_POLICY}}

    @staticmethod
    def _program(p: dict) -> dict:
        if not isinstance(p, dict):
            raise ValueError("a program: name and path")
        name = str(p.get("name") or "").strip()
        path = os.path.expanduser(str(p.get("path") or "").strip())
        if not NAME_OK.match(name):
            raise ValueError(f"program name « {name} »: letters, digits, dots, dashes (what the client types)")
        if not os.path.isabs(path):
            raise ValueError(f"{name}: an absolute path to the program")
        real = os.path.realpath(path)
        if not os.path.isfile(real) or not os.access(real, os.X_OK):
            raise ValueError(f"{name}: {path} is not an executable file")
        for n in (name, os.path.basename(path), os.path.basename(real)):
            if NEVER.match(n):
                raise ValueError(f"{name}: « {n} » is a shell, an interpreter or a launcher of other programs: "
                                 "it would run anything, so it is never allowlisted")
        interactive = bool(p.get("interactive", False))
        t = p.get("timeout_s", 0 if interactive else DEFAULT_TIMEOUT_S)
        if not isinstance(t, int) or isinstance(t, bool) or not 0 <= t <= MAX_TIMEOUT_S:
            raise ValueError(f"{name}: timeout_s between 0 (none) and {MAX_TIMEOUT_S}")
        return {"name": name, "path": real, "args": bool(p.get("args", False)), "interactive": interactive, "timeout_s": t}

    def set_policy(self, p: dict) -> dict:
        """The owner's terminal policy (engine token only, never a client)."""
        if not isinstance(p, dict) or any(k not in DEFAULT_POLICY for k in p):
            raise ValueError("policy: programs, basics, repos")
        out = {**self.policy(), **p}
        if not isinstance(out["basics"], bool):
            raise ValueError("policy basics: true or false")
        if not isinstance(out["programs"], list) or len(out["programs"]) > 32:
            raise ValueError("policy programs: a list (at most 32)")
        progs = [self._program(x) for x in out["programs"]]
        names = [x["name"] for x in progs]
        if len(set(names)) != len(names):
            raise ValueError("policy programs: each name once")
        clash = [n for n in names if n in BASICS]
        if clash:
            raise ValueError("policy programs: " + ", ".join(clash) + " are among the read-only basics (their switch)")
        if not isinstance(out["repos"], list) or not all(isinstance(r, str) for r in out["repos"]):
            raise ValueError("policy repos: repository ids")
        known = {r["id"] for r in self.s.repos.all()}
        missing = [r for r in out["repos"] if r not in known]
        if missing:
            raise ValueError("policy repos: no repository " + ", ".join(missing))
        out = {"programs": progs, "basics": out["basics"], "repos": list(dict.fromkeys(out["repos"]))}
        self.s.store.set_setting("terminal_policy", json.dumps(out))
        self.audit({"owner": True, "policy": {"programs": names, "basics": out["basics"], "repos": out["repos"]}})
        return out

    def basics(self) -> dict:
        """The read-only basics found in the system's own folders: name -> absolute path."""
        out = {}
        for n in BASICS:
            for d in SYSTEM_BIN:
                path = os.path.join(d, n)
                if os.path.isfile(path) and os.access(path, os.X_OK):
                    out[n] = os.path.realpath(path)
                    break
        return out

    def allowed(self, client: dict) -> dict:
        """What this client may do with terminals: on or off and why, programs, repositories (my_profile)."""
        pol = self.policy()
        progs = [{k: p[k] for k in ("name", "args", "interactive", "timeout_s")} for p in pol["programs"]]
        basics = sorted(self.basics()) if pol["basics"] else []
        repos = [r for r in pol["repos"] if r in client.get("repos", [])]
        why = ""
        if client.get("level") != "drive":
            why = "this client only reads (level read)"
        elif not (client.get("profile") or {}).get("terminal"):
            why = "the owner has not ticked « opens terminals » in this client's card"
        elif not progs and not basics:
            why = "no program is allowlisted (Repos › Terminals for clients)"
        elif not repos:
            why = "no repository of yours is open to terminals (Repos › Terminals for clients)"
        return {"on": not why, "why": why, "programs": progs, "basics": basics,
                "git_subcommands": list(GIT_SUBCOMMANDS) if "git" in basics else [], "repos": repos,
                "rules": "one program and its arguments per command, no shell: no pipes, redirections, ; && $(…) ` * ? ~ "
                         "or several lines; paths stay inside the repository; secret files are refused"}

    def check_start(self, client: dict, repo: str, sub: str = "") -> tuple[str, str]:
        """The repository's root and the terminal's folder, when this client may open one there."""
        a = self.allowed(client)
        if not a["on"]:
            raise PermissionError("terminals are off for you: " + a["why"])
        if repo not in a["repos"]:
            raise PermissionError("this repository is not open to your terminals (my_profile terminal.repos lists those that are)")
        running = [r for r in self.s.store.all() if r.get("client") == client["id"] and r["tool"] == "terminal"
                   and self.s._running(r["id"])]
        if len(running) >= MAX_RUNNING:
            raise PermissionError(f"at most {MAX_RUNNING} terminals of yours run at once: stop one first (stop_session)")
        root = os.path.realpath(self.s.repos.ensure_clone(repo))
        cwd = root
        if sub:
            sub = str(sub)
            if os.path.isabs(sub) or "\x00" in sub:
                raise Refused("cwd: a folder inside the repository, relative to it")
            cwd = os.path.realpath(os.path.join(root, sub))
            if not inside(cwd, root):
                raise Refused("cwd: outside the repository (after following links)")
            if not os.path.isdir(cwd):
                raise Refused("cwd: no such folder in the repository")
            self._no_secret_path(cwd, root)
        return root, cwd

    # ---------------------------------------------------------------- one command
    def parse(self, line: str) -> list[str]:
        if not isinstance(line, str) or not line.strip():
            raise Refused("an empty command")
        if len(line) > MAX_LINE:
            raise Refused(f"a command of at most {MAX_LINE} characters")
        if "\n" in line or "\r" in line:
            raise Refused("one line, one command: no several lines")
        if any(ord(c) < 32 and c != "\t" or ord(c) == 127 or 0x80 <= ord(c) < 0xA0 for c in line):
            raise Refused("no control characters (keys go through terminal_keys)")
        if "$(" in line or "`" in line or "${" in line:
            raise Refused("no substitution ($(…), `…`, ${…}): there is no shell here")
        lex = shlex.shlex(line, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""
        try:
            argv = list(lex)
        except ValueError as e:
            raise Refused(f"cannot read the command: {e}") from None
        if not argv:
            raise Refused("an empty command")
        ops = [a for a in argv if a and set(a) <= OPERATORS]
        if ops:
            raise Refused(f"no pipes, redirections or chaining ({ops[0]}): one program per command, there is no shell here")
        if len(argv) > MAX_ARGS + 1:
            raise Refused(f"at most {MAX_ARGS} arguments")
        for a in argv:
            if len(a) > MAX_ARG:
                raise Refused(f"an argument of at most {MAX_ARG} characters")
            if "*" in a or "?" in a:
                raise Refused("no wildcards (* ?): nothing expands them here; name the files")
            if a.startswith("~"):
                raise Refused("no ~: paths are inside the repository, relative to the terminal's folder")
            if "$" in a:
                raise Refused("no variables ($…): there is no shell here")
        if "=" in argv[0]:
            raise Refused("no variable assignment before the program")
        return argv

    def _no_secret_path(self, real: str, root: str) -> None:
        rel = os.path.relpath(real, root)
        parts = [] if rel == "." else rel.split(os.sep)
        hit = next((p for p in parts if p in SECRET_DIRS or SECRET_NAME.match(p)), None)
        if hit:
            raise Refused(f"« {hit} » looks like a secret or a credential folder: not readable from a terminal")

    def _check_paths(self, args: list[str], cwd: str, root: str) -> None:
        for a in args:
            for cand in ([a] + ([a.split("=", 1)[1]] if a.startswith("-") and "=" in a else [])):
                if not cand:
                    continue
                real = os.path.realpath(os.path.join(cwd, cand))
                if not inside(real, root):
                    raise Refused(f"« {cand} » is outside the repository (after following links)")
                if not cand.startswith("-") or cand != a:
                    self._no_secret_path(real, root)
                if ":" in cand:   # git show HEAD:.env reads a file from history
                    tail = cand.split(":", 1)[1]
                    if tail:
                        self._no_secret_path(os.path.realpath(os.path.join(root, tail)), root)

    def check(self, client: dict, sid: str, line: str) -> dict:
        """The command as the runner will run it, or Refused naming the rule. Policy read now (not at start)."""
        meta = self.meta(sid)
        root, cwd = meta["root"], meta["cwd"]
        a = self.allowed(client)
        if not a["on"]:
            raise PermissionError("terminals are off for you: " + a["why"])
        if meta.get("repo") not in a["repos"]:
            raise PermissionError("this terminal's repository is no longer open to your terminals")
        argv = self.parse(line)
        name = argv[0]
        if "/" in name:
            raise Refused("give the program's name as the owner allowlisted it, not a path")
        pol = self.policy()
        prog = next((p for p in pol["programs"] if p["name"] == name), None)
        if prog:
            if not (os.path.isfile(prog["path"]) and os.access(prog["path"], os.X_OK)):
                raise Refused(f"{name}: the allowlisted program is gone from {prog['path']} (the owner fixes the policy)")
            if len(argv) > 1 and not prog["args"]:
                raise Refused(f"{name} takes no arguments here (the owner allowlisted it without)")
            self._check_paths(argv[1:], cwd, root)
            return {"argv": [prog["path"]] + argv[1:], "program": name, "interactive": prog["interactive"],
                    "timeout_s": prog["timeout_s"], "cwd": cwd}
        basics = self.basics() if pol["basics"] else {}
        if name in basics:
            if name == "git":
                if len(argv) < 2 or argv[1] not in GIT_SUBCOMMANDS:
                    raise Refused("git: only " + ", ".join(GIT_SUBCOMMANDS) + " (read-only), the subcommand first")
                bad = next((x for x in argv[2:] if any(x == d or x.startswith(d + "=") or (d.startswith("--") and x.startswith(d))
                                                       for d in GIT_DENIED)), None)
                if bad:
                    raise Refused(f"git: « {bad} » is not allowed (it writes, runs a program or leaves the repository)")
                if argv[1] == "remote" and any(x not in ("-v", "--verbose") for x in argv[2:]):
                    raise Refused("git remote: only -v (read-only)")
                if argv[1] == "branch" and any(x in ("-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy",
                                                     "--set-upstream-to", "-u", "--unset-upstream", "--edit-description")
                                               or not x.startswith("-") for x in argv[2:]):
                    raise Refused("git branch: listing only")
                from . import safegit
                git_user_args = argv[1:]
                argv = [argv[0], *GIT_SAFE, *safegit.neutral(cwd), argv[1], *(["--no-ext-diff", "--no-textconv"] if argv[1] in ("diff", "show", "log") else []),
                        *argv[2:]]
            if name in ("tail",) and any(x in ("-f", "-F", "--follow") or x.startswith("--follow") for x in argv[1:]):
                raise Refused("tail: no -f (it never ends)")
            self._check_paths(argv[1:] if name != "git" else git_user_args, cwd, root)
            return {"argv": [basics[name]] + argv[1:], "program": name, "interactive": False,
                    "timeout_s": BASICS_TIMEOUT_S, "cwd": cwd}
        raise Refused(f"« {name} » is not on the owner's allowlist (my_profile terminal.programs and terminal.basics)")

    # ---------------------------------------------------------------- a terminal's folder, spool and state
    def dir(self, sid: str) -> str:
        return os.path.join(self.folder, sid)

    def prepare(self, sid: str, meta: dict) -> list[str]:
        d = self.dir(sid)
        os.makedirs(os.path.join(d, "spool"), mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
        os.chmod(os.path.join(d, "spool"), 0o700)
        with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
        return self.command(sid)

    def command(self, sid: str) -> list[str]:
        """What the session's pane runs: the runner, with this terminal's folder and root."""
        meta = self.meta(sid)
        os.makedirs(os.path.join(self.dir(sid), "spool"), mode=0o700, exist_ok=True)
        return [sys.executable or "python3", RUNNER, self.dir(sid), meta["root"]]

    def meta(self, sid: str) -> dict:
        try:
            with open(os.path.join(self.dir(sid), "meta.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            raise KeyError(sid) from None

    def status(self, sid: str) -> dict:
        try:
            with open(os.path.join(self.dir(sid), "status.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"state": "starting", "current": None, "last": {}}

    def history(self, sid: str, n: int = 10) -> list[dict]:
        try:
            with open(os.path.join(self.dir(sid), "history.jsonl"), encoding="utf-8") as f:
                lines = f.readlines()[-n:]
        except OSError:
            return []
        out = []
        for x in lines:
            try:
                out.append(json.loads(x))
            except ValueError:
                continue
        return out

    def spool(self, sid: str, cmd: dict) -> int:
        seq = int(time.time() * 1000)
        d = os.path.join(self.dir(sid), "spool")
        tmp = os.path.join(d, f".tmp-{_rand.token_hex(6)}")
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump({**cmd, "seq": seq}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(d, f"cmd-{seq:015d}.json"))
        return seq

    def audit(self, entry: dict) -> None:
        from .mcp_clients import mask
        os.makedirs(os.path.dirname(self.audit_path), mode=0o700, exist_ok=True)
        e = {"at": time.time(), **entry}
        if "line" in e:
            e["line"] = mask(str(e["line"]), self.s.known_secret_hashes())
        fd = os.open(self.audit_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    def audit_tail(self, n: int = 50) -> list[dict]:
        try:
            with open(self.audit_path, encoding="utf-8") as f:
                return [json.loads(x) for x in f.readlines()[-n:] if x.strip()]
        except (OSError, ValueError):
            return []


    # ---------------------------------------------------------------- what a client does (MCP: start_terminal…)
    KEYS = {"Enter": "Enter", "Escape": "Escape", "Tab": "Tab", "BTab": "BTab", "Up": "Up", "Down": "Down",
            "Left": "Left", "Right": "Right", "Home": "Home", "End": "End", "PageUp": "PPage", "PageDown": "NPage",
            "Space": "Space", "Backspace": "BSpace", "Delete": "DC", "C-c": "C-c", "C-d": "C-d", "C-l": "C-l",
            **{f"F{i}": f"F{i}" for i in range(1, 13)}}

    def own(self, client: dict, sid: str) -> dict:
        rec = self.s.store.get(sid)
        if not rec:
            raise KeyError(sid)
        if rec["tool"] != "terminal":
            raise PermissionError("not a governed terminal: start one with start_terminal (an agent session takes "
                                  "send_to_session; an owner's shell is never yours)")
        if client.get("level") != "drive" or rec.get("client") != client["id"]:
            raise PermissionError("you may only use terminals you started (start_terminal)")
        if rec.get("archived"):
            raise PermissionError("this terminal is archived: the owner put it away")
        return rec

    def _screen(self, sid: str, lines: int = 40) -> str:
        try:
            return self.s.client_screen(sid, lines)
        except Exception:
            return ""

    def _wait_idle(self, sid: str, seconds: float) -> dict:
        end = time.monotonic() + seconds
        st = self.status(sid)
        while st.get("state") != "idle" and time.monotonic() < end:
            time.sleep(0.1)
            st = self.status(sid)
        return st

    def view(self, client: dict, sid: str, lines: int = 0) -> dict:
        rec = self.own(client, sid)
        meta, st = self.meta(sid), self.status(sid)
        running = self.s._running(sid)
        out = {"id": sid, "name": rec["name"], "running": running,
               "state": (st.get("state") if running else "stopped"),
               "folder": os.path.relpath(meta["cwd"], meta["root"]) if meta["cwd"] != meta["root"] else ".",
               "repo": meta.get("repo", ""), "current": st.get("current") if running else None,
               "last": st.get("last") or {}, "history": self.history(sid)}
        if lines:
            out["screen"] = self._screen(sid, lines)
        return out

    def start(self, client: dict, a: dict) -> dict:
        """start_terminal: a governed terminal in a repository open to this client's terminals; with id, one of its
        own stopped terminals started again (same folder)."""
        if client.get("level") != "drive":
            raise PermissionError("this client may only read (level read)")
        if a.get("id"):
            sid = str(a["id"])
            rec = self.own(client, sid)
            meta = self.meta(sid)
            self.check_start(client, meta.get("repo", ""), os.path.relpath(meta["cwd"], meta["root"]) if meta["cwd"] != meta["root"] else "")
            if self.s._running(sid):
                raise ValueError("this terminal is running")
            self.s.restart(sid)
            self.audit({"client": client["id"], "session": sid, "restarted": True})
            self._wait_idle(sid, 3.0)
            return {**self.view(client, sid, 20), "note": "started again; terminal_run sends a command"}
        repo = str(a.get("repo") or "")
        root, cwd = self.check_start(client, repo, str(a.get("cwd") or ""))
        name = str(a.get("name") or "Terminal").strip()[:60] or "Terminal"
        if any(ord(c) < 32 for c in name):
            raise ValueError("a name without control characters")
        cols = max(80, min(250, int(a.get("cols") or 120)))
        rows = max(24, min(80, int(a.get("rows") or 36)))
        grp = str(a.get("group") or client["name"])[:40]
        rec = self.s.store.add(name, "terminal", cwd, grp, repo_id=repo)
        sid = rec["id"]
        self.s.store.update(sid, client=client["id"], level="ask")
        try:
            cmd = self.prepare(sid, {"client": client["id"], "client_name": client["name"], "repo": repo,
                                     "root": root, "cwd": cwd, "cols": cols, "rows": rows, "created": time.time()})
            self.s.tmux.new_session(self.s.tmux_name(sid), cwd, cmd, env={"AGMGD_SESSION": sid}, width=cols, height=rows)
        except Exception:
            self.s.store.delete(sid)
            raise
        self.s._log(sid, {"by": "client:" + client["id"], "terminal": {"repo": repo, "folder": cwd}})
        self.audit({"client": client["id"], "client_name": client["name"], "session": sid, "started": True,
                    "repo": repo, "folder": os.path.relpath(cwd, root)})
        self._wait_idle(sid, 3.0)
        allowed = self.allowed(client)
        return {**self.view(client, sid, 20), "programs": [p["name"] for p in allowed["programs"]] + allowed["basics"],
                "note": "a governed terminal, not a shell: terminal_run sends one allowlisted program and its arguments; "
                        "read_screen shows it; terminal_keys presses keys in a program that runs"}

    def run(self, client: dict, sid: str, line: str, wait_s: float = 5.0) -> dict:
        """terminal_run: one checked command; waits up to wait_s for it to end, then says how and shows the screen."""
        self.own(client, sid)
        if not self.s._running(sid):
            raise ValueError("this terminal is not running: start_terminal with its id starts it again")
        st = self._wait_idle(sid, 3.0) if self.status(sid).get("state") == "starting" else self.status(sid)
        if st.get("state") == "running":
            cur = st.get("current") or {}
            raise Refused(f"« {cur.get('line', 'a program')} » still runs: wait_for_session, terminal_keys "
                          "(C-c interrupts it), or stop_session")
        base = {"client": client["id"], "session": sid, "line": line}
        try:
            c = self.check(client, sid, line)
        except (Refused, PermissionError) as e:
            self.audit({**base, "accepted": False, "rule": str(e)})
            raise
        seq = self.spool(sid, {**c, "line": line, "by": "client:" + client["id"], "by_name": client["name"]})
        self.audit({**base, "accepted": True, "program": c["program"], "seq": seq, "timeout_s": c["timeout_s"]})
        end = time.monotonic() + max(0.0, min(25.0, float(wait_s)))   # under the MCP server's 30 s call
        started = False
        while time.monotonic() < end:
            st = self.status(sid)
            if (st.get("last") or {}).get("seq") == seq:
                break
            started = started or (st.get("current") or {}).get("seq") == seq
            time.sleep(0.1)
        st = self.status(sid)
        last = st.get("last") or {}
        done = last.get("seq") == seq
        time.sleep(0.15 if done else 0.3)   # its last lines reach the screen
        out = {"accepted": True, "seq": seq, "program": c["program"], "timeout_s": c["timeout_s"] or None,
               "interactive": c["interactive"], "state": "ended" if done else "running", "screen": self._screen(sid, 40)}
        if done:
            out.update({k: last.get(k) for k in ("exit", "signal", "timed_out", "seconds", "refused") if last.get(k) is not None})
        return out

    def keys(self, client: dict, sid: str, keys: list | None = None, text: str = "") -> dict:
        """terminal_keys: named keys and plain text, only into a program that runs (an interactive one; C-c to any)."""
        self.own(client, sid)
        if not self.s._running(sid):
            raise ValueError("this terminal is not running")
        keys = list(keys or [])
        text = str(text or "")
        if not keys and not text:
            raise Refused("keys or text")
        if len(keys) > 16:
            raise Refused("at most 16 keys per call")
        bad = [k for k in keys if k not in self.KEYS]
        if bad:
            raise Refused("keys among " + ", ".join(self.KEYS) + " (letters and words go in text)")
        if len(text) > 256:
            raise Refused("text of at most 256 characters")
        if any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) < 0xA0 for c in text):
            raise Refused("text without control characters or new lines (Enter is a key)")
        st = self.status(sid)
        cur = st.get("current") or {}
        if st.get("state") != "running":
            raise Refused("nothing runs in this terminal: terminal_run starts a program (keys typed now would be dropped)")
        if not cur.get("interactive") and (text or any(k != "C-c" for k in keys)):
            raise Refused(f"« {cur.get('program', 'this program')} » is not marked interactive by the owner: only C-c")
        name = self.s.tmux_name(sid)
        if text:
            self.s.tmux.run("send-keys", "-t", name, "-l", text)
        if keys:
            self.s.tmux.run("send-keys", "-t", name, *[self.KEYS[k] for k in keys])
        self.audit({"client": client["id"], "session": sid, "keys": keys, "text_chars": len(text),
                    "line": text, "program": cur.get("program", "")})
        time.sleep(0.4)
        st = self.status(sid)
        return {"ok": True, "state": st.get("state"), "last": st.get("last") or {}, "screen": self._screen(sid, 40)}
