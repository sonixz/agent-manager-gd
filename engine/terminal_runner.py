"""Loop 56: what runs in a governed terminal's tmux pane. Never a shell.

The engine checks a client's command against the owner's terminal policy (engine/terminal.py), then drops it as a
JSON file in this terminal's private spool folder (0700). This runner takes each file, runs that one program
directly (no shell: pipes, redirections, `$(…)`, globs mean nothing) on the pane's terminal as its foreground
process group, so curses and Textual programs draw and take keys like in any terminal, and Ctrl-C reaches the
program, not the runner. It writes what it does in status.json and history.jsonl beside the spool.

Checked again here, whatever the engine said: the program is an absolute path to an executable file, the folder is
inside the root this runner was started with, and the environment is rebuilt from a short list of names (no token,
no key, no SSH agent, no deploy key command). A command over its time limit is stopped (TERM, then KILL, the whole
process group).

While nothing runs, what is typed in the pane is read and dropped: this terminal takes commands from Agent Manager
only. The owner's own shell is a Shell session.

Usage: terminal_runner.py <folder> <root>   (folder holds spool/, status.json, history.jsonl)
"""
from __future__ import annotations

import json
import os
import select
import signal
import subprocess
import sys
import time

KEEP_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "LC_NUMERIC",
            "LC_TIME", "LC_COLLATE", "LC_MONETARY", "TZ", "TERM", "COLORTERM", "TERM_PROGRAM", "TMPDIR")
DIM, BOLD, RESET = "\x1b[2m", "\x1b[1m", "\x1b[0m"
TERM_GRACE_S = 3.0


def clean_env(src: dict) -> dict:
    """The child's environment: only well-known harmless names; PATH without relative entries."""
    env = {k: src[k] for k in KEEP_ENV if k in src}
    env["PATH"] = os.pathsep.join(p for p in (env.get("PATH") or "/usr/local/bin:/usr/bin:/bin").split(os.pathsep)
                                  if p.startswith("/"))
    env.setdefault("TERM", "xterm-256color")
    env.update({"PAGER": "cat", "GIT_PAGER": "cat", "GIT_TERMINAL_PROMPT": "0", "AGMGD_TERMINAL": "1"})
    return env


def inside(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip("/") + "/")


class Runner:
    def __init__(self, folder: str, root: str):
        self.folder, self.root = os.path.realpath(folder), os.path.realpath(root)
        self.spool = os.path.join(self.folder, "spool")
        self.tty = sys.stdin.fileno()
        self.last: dict = {}
        self.told = False

    # ------------------------------------------------------------------ state written for the engine
    def _write(self, name: str, data: dict) -> None:
        tmp = os.path.join(self.folder, f".{name}.{os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(self.folder, name))

    def status(self, state: str, current: dict | None = None) -> None:
        self._write("status.json", {"state": state, "pid": os.getpid(), "at": time.time(), "current": current,
                                    "last": self.last})

    def history(self, entry: dict) -> None:
        fd = os.open(os.path.join(self.folder, "history.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def say(self, text: str) -> None:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()

    # ------------------------------------------------------------------ the loop
    def next_command(self) -> dict | None:
        try:
            names = sorted(n for n in os.listdir(self.spool) if n.startswith("cmd-") and n.endswith(".json"))
        except OSError:
            return None
        for n in names:
            path = os.path.join(self.spool, n)
            try:
                with open(path, encoding="utf-8") as f:
                    cmd = json.load(f)
            except (OSError, ValueError):
                cmd = None
            try:
                os.remove(path)
            except OSError:
                pass
            if isinstance(cmd, dict):
                return cmd
        return None

    def drain_typing(self) -> None:
        """Nothing runs: what is typed here is dropped (once said why)."""
        try:
            ready, _, _ = select.select([self.tty], [], [], 0.2)
        except (OSError, ValueError):
            time.sleep(0.2)
            return
        if ready:
            try:
                data = os.read(self.tty, 4096)
            except OSError:
                data = b""
            if data and not self.told:
                self.told = True
                self.say(f"{DIM}This terminal runs only what Agent Manager sends it (a client's checked command). "
                         f"For your own shell, open a Shell session.{RESET}")

    def loop(self) -> None:
        for sig in (signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP, signal.SIGTTOU, signal.SIGTTIN):
            signal.signal(sig, signal.SIG_IGN)
        self.say(f"{BOLD}Governed terminal{RESET} {DIM}· Agent Manager GD · in {self.root}{RESET}")
        self.say(f"{DIM}Runs one allowlisted program at a time, without a shell. Every command is checked and logged.{RESET}")
        self.status("idle")
        while True:
            cmd = self.next_command()
            if cmd is None:
                self.drain_typing()
                continue
            self.run(cmd)
            self.status("idle")

    # ------------------------------------------------------------------ one command
    def refuse(self, cmd: dict, why: str) -> None:
        self.say(f"{DIM}── refused here: {why}{RESET}")
        self.last = {"seq": cmd.get("seq"), "line": cmd.get("line", ""), "exit": None, "refused": why, "at": time.time()}
        self.history({**self.last, "by": cmd.get("by", "")})

    def run(self, cmd: dict) -> None:
        argv, cwd = cmd.get("argv"), str(cmd.get("cwd") or "")
        timeout = float(cmd.get("timeout_s") or 0)
        if not (isinstance(argv, list) and argv and all(isinstance(a, str) and "\x00" not in a for a in argv)):
            return self.refuse(cmd, "not a command")
        if not (os.path.isabs(argv[0]) and os.path.isfile(argv[0]) and os.access(argv[0], os.X_OK)):
            return self.refuse(cmd, "the program is not an executable file")
        if not (os.path.isdir(cwd) and inside(cwd, self.root)):
            return self.refuse(cmd, "the folder is outside this terminal's repository")
        stamp = time.strftime("%H:%M:%S")
        self.say(f"\n{DIM}── {stamp} · {cmd.get('by_name') or cmd.get('by') or 'a client'} runs:{RESET} {BOLD}{cmd.get('line', '')}{RESET}"
                 f"{DIM}  (in {os.path.relpath(cwd, self.root) if cwd != self.root else '.'}"
                 f"{f', at most {int(timeout)} s' if timeout else ''}){RESET}")
        try:
            saved = __import__("termios").tcgetattr(self.tty)
        except Exception:
            saved = None
        started = time.monotonic()

        def child_setup() -> None:   # in the child, before exec: its own group, in the foreground, default signals
            os.setpgid(0, 0)
            try:
                os.tcsetpgrp(self.tty, os.getpgrp())
            except OSError:
                pass
            for sig in (signal.SIGINT, signal.SIGQUIT, signal.SIGTTOU, signal.SIGTTIN):
                signal.signal(sig, signal.SIG_DFL)
            # SIGTSTP stays ignored: Ctrl-Z would leave a stopped program the runner cannot get back to

        try:
            p = subprocess.Popen(argv, cwd=cwd, env=clean_env(os.environ), preexec_fn=child_setup, close_fds=True)
        except OSError as e:
            return self.refuse(cmd, f"could not start: {e.strerror or e}")
        try:
            os.tcsetpgrp(self.tty, p.pid)   # the same as the child does: whichever comes first
        except OSError:
            pass
        self.status("running", {"seq": cmd.get("seq"), "line": cmd.get("line", ""), "program": os.path.basename(argv[0]),
                                "interactive": bool(cmd.get("interactive")), "since": time.time(), "timeout_s": timeout})
        timed_out = False
        while True:
            try:
                rc = p.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if timeout and time.monotonic() - started > timeout:
                    timed_out = True
                    self._stop_group(p)
        try:
            os.tcsetpgrp(self.tty, os.getpgrp())
        except OSError:
            pass
        if saved is not None:
            try:
                __import__("termios").tcsetattr(self.tty, __import__("termios").TCSANOW, saved)
            except Exception:
                pass
        # colours reset and the cursor shown again (a program that died may leave them off). Not « leave the
        # alternate screen » (?1049l): outside it, tmux moves the cursor back and the footer covers the last lines.
        sys.stdout.write("\x1b[0m\x1b[?25h")
        took = time.monotonic() - started
        sig = -rc if rc < 0 else 0
        end = (f"stopped after {int(timeout)} s (its time limit)" if timed_out else
               f"ended by signal {sig}" if sig else f"exit {rc}")
        self.say(f"{DIM}── {end} · {took:.1f} s{RESET}")
        self.last = {"seq": cmd.get("seq"), "line": cmd.get("line", ""), "exit": None if sig else rc, "signal": sig or None,
                     "timed_out": timed_out, "seconds": round(took, 2), "at": time.time()}
        self.history({**self.last, "by": cmd.get("by", "")})

    @staticmethod
    def _stop_group(p: subprocess.Popen) -> None:
        for sig, wait in ((signal.SIGTERM, TERM_GRACE_S), (signal.SIGKILL, 5.0)):
            try:
                os.killpg(p.pid, sig)
            except OSError:
                return
            try:
                p.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                continue


def main() -> int:
    if len(sys.argv) != 3:
        sys.stderr.write("usage: terminal_runner.py <folder> <root>\n")
        return 2
    folder, root = sys.argv[1], sys.argv[2]
    if not os.path.isdir(os.path.join(folder, "spool")) or not os.path.isdir(root):
        sys.stderr.write("terminal_runner: no such folder\n")
        return 2
    Runner(folder, root).loop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
