# Updating Agent Manager GD without losing a session (Loop 63)

Your sessions live in a private tmux server (`tmux -L agmgd`), not in the app and not in the engine. An update replaces
the code of the app and of the engine; the tmux server, its sessions, their panes and the tunnels keep running. This
page is the exact way to do it on Windows with WSL, and to check it worked, and to go back.

```mermaid
flowchart LR
  App["App (Godot, Windows)"] -->|HTTP 127.0.0.1:8790| Engine["Engine (python3 -m engine, WSL)"]
  Engine -->|tmux -L agmgd| Tmux["Private tmux server"]
  Tmux --> S1["Session panes: Claude Code, Codex, shells"]
  S1 --> M1["Their MCP servers (mcp_agents.py)"]
  Tunnel["ChatGPT tunnel (tunnel-client)"] --> M2["Its MCP server (mcp_agents.py --client)"]
  M1 -->|HTTP| Engine
  M2 -->|HTTP| Engine
```

The tmux server outlives the engine: the engine finds every session again by its name (`am_<id>`) the first time it
looks. There is no « adopt » step. Tested on an isolated engine, socket and data folder
(`tests/python/test_loop63.py`, `EngineRestartKeepsSessions`); seen on the owner's computer on 2026-12-22 (the tmux
server, 13 days old, survived that day's engine restart).

## What each part runs, and how to know

Each one measures what it loaded when it starts, never later from the disk:

| Part | Where it says it | What it says |
| --- | --- | --- |
| Engine | `GET /health` → `build`, and setup page (WSL button) › What is running | kind (source or export), version (`git describe`), commit, verified |
| App | setup page (WSL button) › What is running (the engine checks the app's report) | the same; the app reads its commit from `.git`, its files' digest at start |
| MCP servers | `<data>/provenance/mcp-<pid>.json`, and the same card | one record per server still running |

`verified` is « same as commit » only when the files read at start are exactly that commit's (a digest of
`engine/*.py`, or of `app/**/*.gd`, `*.tscn` and `project.godot`, computed again from git's own blobs). A release build has no git: its engine says « same as build » when its files
match the digest `BUILD.json` recorded at build time; its app cannot hash its packed scripts and says « unknown » for
that, with the version and commit `BUILD.json` names. An engine or
MCP server started before Loop 63 writes no record: its code is **unknown**. `tools/update_check.py` then shows the
commit the checkout was on when it started, read from the reflog, and calls it a hint, not a proof.

## Never

- `wsl --shutdown`, « Restart WSL », or restarting Windows: every session and both tunnels end.
- `tmux kill-server` (on `-L agmgd`), or a test run without `TMUX`, `TMUX_PANE` removed: the sessions end.
- `pkill python3`, `pkill -f engine`, `pkill -f mcp_agents`: these also hit the MCP servers of your sessions, the
  tunnel's MCP server and the sandbox links. Stop the engine by its pid, once.
- Starting the engine from a terminal or a Claude Code session: it ends when that terminal ends. Let the app start it.

## Before: the check (reads only)

In WSL, in the main checkout (`/mnt/c/git-2026/agent-manager-gd`):

```bash
python3 tools/update_check.py --save ~/agmgd-before.json
```

It lists every tmux session with its panes and their pids, the engine (pid, start, folder, what it runs), every MCP
server and where it hangs (in which session, the tunnel, or outside Agent Manager), the tunnels' health and their
pids. Then a plan with the real pids, or **REFUSED** with the reason when the picture is ambiguous: two engines on one
port, an engine from another folder, no tmux server, an engine that does not answer. It never stops, starts or signals
anything, never reads a token or a process's environment, and has no « apply ».

Read the line `MCP servers: N (… in … sessions, … outside); sessions without one: …`. A shell or a sandbox link has
no MCP server; an ended pane neither. So sessions and MCP servers are not expected to be equal (on 2026-12-28: 35
sessions, 31 servers = 30 in sessions + 1 for the ChatGPT tunnel; 5 sessions without one: 3 sandbox links, 2 ended
shells).

## Update the code in the checkout

The update arrives in the main checkout through the push-main workflow, with your OK (AGENTS.md). For the candidate
branch of Loops 55–63, it contains main, so main moves forward without a merge commit:

```bash
cd /mnt/c/git-2026/agent-manager-gd
git merge --ff-only am/agent-manager-gd-loops-55-59-autonomie-m-2   # retry if index.lock: the engine reads this checkout
git log -1 --format='%h %s'                                         # the branch's last commit
```

The running app and engine keep the code they started with; nothing changes for them until they restart.

## Restart the app only

Close the Agent Manager GD window, open it again. The engine it did not start keeps running (an engine the app
started itself stops with it). From source, the app is opened with (as it ran on 2026-12-28):

```powershell
& "C:\Users\pyfor\dust\qa-win\Godot_v4.7.2-stable_win64.exe" --path "C:\git-2026\agent-manager-gd\app"
```

A release build: the Start menu entry « Agent Manager GD ». setup page (WSL button) › What is running then shows the new app; if the
engine is older, a band says « The app and the engine run different commits ».

## Restart the engine (and the app)

1. `python3 tools/update_check.py --save ~/agmgd-before.json` (above). Note the engine pid it names.
2. Close the app.
3. Stop that engine only: `kill -TERM <engine pid>`.
4. `ps -p <engine pid>` shows nothing; `tmux -L agmgd ls | wc -l` gives the same count as before.
5. Open the app (the command above). It finds no engine on 8790 and starts one from the checkout, with
   `wsl.exe --cd <checkout> -e bash -lc "exec env python3 -m engine --port 8790"` and the same token file.
6. `python3 tools/update_check.py --compare ~/agmgd-before.json`: every line **PASS** — sessions kept N/N, panes with
   the same pid N/N, tmux server pid unchanged, a new engine pid with `/health` ok, its build (source, version, commit,
   same as commit), tunnels ready with the same pids, the tunnel's MCP server kept.

## The MCP servers

They are separate processes and keep the code they loaded:

- **In a session** (Claude Code starts one for itself): it keeps its old code until that session restarts. Nothing to
  do for the update; the routes it calls still exist (Loops 55–63 added routes and options and removed none: checked
  in the diff of `engine/api.py` from aae331a); main's own `mcp_agents.py` (before these loops) was run against the new engine on an isolated
  one: it lists, reads a status and a screen (`test_loop63`, `OldMcpWithNewEngine`). The tunnel's client tools were not
  tested that way. Check one after the restart: in a Claude Code session,
  `list_sessions` answers.
- **The ChatGPT tunnel's**: it keeps its old code until the tunnel restarts. Restarting a tunnel is a separate decision
  of yours (its key goes through dotenvx), not part of this update. ⇄ Tunnels shows it; it does not restart it unless
  you allow that tunnel and type its name.

## Going back (rollback)

- **Before the merge into main**: nothing to undo.
- **After the merge, before the engine restart**: `git revert` the merged commits on main (or reset the checkout to
  the previous commit, with your OK), through push-main. The running engine never had the new code.
- **After the engine restart**: go back on main as above, then the engine restart again (steps 1–6).
- The data stays readable by the older code: the columns Loop 57 added have defaults and are ignored; the
  permissions Loops 56–58 added to client profiles are dropped by the older code, so they come back more restrictive;
  `<data>/provenance/` is ignored. Nothing is deleted either way.

## What is not covered here

The tunnels' own update (MCP Tunnel Manager), a release build's installation (README, Install), cloud sandboxes.
