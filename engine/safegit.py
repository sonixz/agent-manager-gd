"""Git run by the engine on folders an agent can write to (Loops 55–56 hardening).

A repository's own config (`.git/config`, `config.worktree`, the shared `.git` of a worktree, an `include.path`) and its
`.gitattributes` can make an ordinary read run a program: `core.fsmonitor` at status, `filter.<x>.clean`/`process` when
status re-reads a file, `diff.external` and `diff.<x>.textconv` in diff, `gpg.program` through `log.showSignature`,
hooks on merge and worktree add, `core.pager`. A session's agent can write all of these (a worktree shares its
repository's `.git`). So every git the engine runs for the owner goes through here:

- `run()`: the read and write commands Agent Manager uses, with those programs turned off on the command line (which
  wins over every config file) and an environment without inherited `GIT_*` variables;
- `programs_in_config()`: what the repository's own config names as a program, so a merge the engine would run for
  the owner can be refused with the reason instead of running it.

Nothing here reads or prints a secret; it only lists config keys."""
from __future__ import annotations

import os
import re
import subprocess

# Always on the command line: these win over the system, global, local and worktree config files.
SAFE = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.pager=cat",
        "-c", "log.showSignature=false", "-c", "diff.external=", "-c", "core.untrackedCache=false",
        "-c", "protocol.ext.allow=never", "-c", "core.sshCommand=false"]
# diff, show and log: never an external diff or a textconv program
NO_EXT = ("--no-ext-diff", "--no-textconv")
_DRIVER = re.compile(r"^(filter)\.(.+)\.(clean|smudge|process)$|^(merge)\.(.+)\.driver$|^(diff)\.(.+)\.(command|textconv)$",
                     re.I)


def env() -> dict:
    """The engine's environment without inherited GIT_* variables (GIT_DIR, GIT_EXTERNAL_DIFF, GIT_CONFIG_*...)."""
    e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    e.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_PAGER="cat", PAGER="cat")
    return e


def _config_keys(cwd: str) -> list[str]:
    out = subprocess.run(["git", "-C", cwd, *SAFE, "config", "--includes", "--name-only", "--get-regexp",
                          r"^(filter|merge|diff)\."], capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=20, env=env())
    return [k.strip() for k in out.stdout.splitlines() if k.strip()] if out.returncode == 0 else []


def programs_in_config(cwd: str) -> list[str]:
    """Config keys (from any level the repository sees) that name a program git may run: filter drivers, merge
    drivers, diff drivers. Only the key names, never their values."""
    return sorted({k for k in _config_keys(cwd) if _DRIVER.match(k)})


def neutral(cwd: str) -> list[str]:
    """`-c` options that turn off every filter driver the repository's config names (an empty driver is no driver;
    `required=false` so a file is read as it is, not refused)."""
    args: list[str] = []
    names = set()
    for k in _config_keys(cwd):
        m = _DRIVER.match(k)
        if m and m.group(1):
            names.add(m.group(2))
    for n in sorted(names):
        args += ["-c", f"filter.{n}.clean=", "-c", f"filter.{n}.smudge=", "-c", f"filter.{n}.process=",
                 "-c", f"filter.{n}.required=false"]
    return args


def argv(cwd: str, *args: str, filters: bool = True) -> list[str]:
    """The full command line: git -C cwd, the safe options, the filters turned off, then the command."""
    sub = args[0] if args else ""
    extra = list(NO_EXT) if sub in ("diff", "show", "log") else []
    return ["git", "-C", cwd, "--no-pager", *SAFE, *(neutral(cwd) if filters else []), sub, *extra, *args[1:]]


def run(cwd: str, *args: str, timeout: int = 60, filters: bool = True) -> subprocess.CompletedProcess:
    """Runs git in `cwd` with no program of the repository's own: text output, never raises on a git error."""
    return subprocess.run(argv(cwd, *args, filters=filters), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env=env())
