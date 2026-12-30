# Troubleshooting the engine, MCP and clients from outside

Last reviewed: 2026-12-04. The website's [Troubleshooting](../public/docs.html#troubleshooting) has the everyday
cases; this page is for the moving parts behind MCP. Every command here only reads, or stops the one process it
names. None prints a key.

## First, know what is what

| Part | What it is | Lives in |
| --- | --- | --- |
| The engine | `python3 -m engine`, on `127.0.0.1:8790` | WSL (Windows) or Linux |
| Your sessions | one tmux session each, on Agent Manager's private tmux server | `tmux -L agmgd` |
| Agent Manager's MCP server, inside | `engine/mcp_agents.py`, started by each Claude Code or Codex session (stdio) | a child process of that session |
| Agent Manager's MCP server, for a client | `engine/mcp_agents.py --client <id>`, started by OpenAI's `tunnel-client` | a child of `tunnel-client run` |
| The tunnel | `tunnel-client run`, OpenAI's program, calling out to api.openai.com | the terminal you started it in |
| The Second Brain, loop0 | other programs, given to sessions as MCP servers | not Agent Manager's |

The engine and tmux are separate on purpose: **restarting the engine never stops a session**, and stopping tmux
stops every session. Never use `tmux kill-server` (with or without `-L agmgd`) or *Restart WSL* to fix the engine.

## Read the state (nothing changes)

```bash
curl -s http://127.0.0.1:8790/health          # {"ok": true, "version": …, "tmux": …}: the engine answers (no token needed)
tmux -L agmgd ls                              # your sessions, on Agent Manager's own tmux server
pgrep -af '^python3 -m engine'                # the engine's process
pgrep -af 'mcp_agents.py --client'            # the MCP processes a tunnel started for clients
pgrep -af tunnel-client                       # the tunnel (and the shell that started it)
```

## The engine does not answer, or runs old code

1. Quit the app. The app stops the engine it started; an engine it did not start is left running.
2. If `pgrep -af '^python3 -m engine'` still shows one on port 8790, stop that one only:
   `pkill -f '^python3 -m engine --port 8790'`.
3. Start the app: it starts the engine. `curl -s http://127.0.0.1:8790/health` answers again; `tmux -L agmgd ls`
   shows the same sessions as before.

What survives a restart: every session (tmux), every conversation, Brain keys, clients and their keys, repository
keys, provisioning records. What a client asked while the engine was down was refused; it can ask again.

## Every session is « missing » after WSL or tmux crashed

Nothing is lost: the records, folders and conversations are on disk. See [RECOVERY.md](RECOVERY.md): **Resume** in the
app, or `resume_session` for a client you allow.

## ChatGPT sees old tools, or too few

- **4 tools instead of 27**: the client's level is « Reads ». Set it to « Drives » in its card, then refresh the
  tools on ChatGPT's side.
- **No tool at all, or « revoked or unknown »**: the client was removed; make a new one and use its new command in
  the tunnel.
- **A tool you know exists is missing after an update of Agent Manager**: two caches stand between the code and
  ChatGPT.
  1. *The MCP process.* `mcp_agents.py --client <id>` reads its tool list from the code it started with. If
     `pgrep -af 'mcp_agents.py --client'` shows a process older than the update (`ps -o lstart= -p <its pid>` gives
     when it started; one process lives as long as the tunnel), stop the tunnel (Ctrl+C in the
     terminal of `tunnel-client run`) and run it again the same way you started it. Its command line holds no key;
     the key it needs stays where you keep it (dotenvx, or the hidden prompt of the How-to).
  2. *ChatGPT's list.* ChatGPT keeps the tool list it read when the connector was made or last refreshed. Refresh
     the connector in ChatGPT's settings for that server (OpenAI's screens change; if no refresh is offered, remove
     the connector and add it again with the same tunnel).
- **Provisioning tools are listed but refused**: they are listed for every « Drives » client. `my_profile`'s
  `provisioning.note` says what is missing: the card's « provisions repositories », or a root folder in Repos ›
  Provisioning by clients.
- **ChatGPT says the tool does not answer**: the terminal of `tunnel-client run` was closed, or the engine is down.
  The client's card shows its last call: if nothing came through, the tunnel is the place to look
  (`./tunnel-client doctor` ends with `RESULT ok` when its key and tunnel are right).

## A Claude Code session lacks an MCP server or its new tools

- In the session, `/mcp` lists its servers and their state, and can reconnect one.
- A session's MCP servers are written when it starts. A server ticked later, or a tool added to Agent Manager since,
  reaches it after **Restart** in the app (its conversation is kept).
- `session_status` says what the session was given (`applied.mcps`, `applied.loop0`). « unverified » there is
  normal: Agent Manager cannot see the agent's MCP handshake. The agent calling the server is the proof.
- loop0 refused under `require`: it must be in ⌁ MCP under the name `loop0`, and allowed for the client (its card) or
  given to every session. ⌁ MCP › **Test** says whether it answers.

## The Second Brain

- `require: ["brain"]` refused with « the Second Brain is not answering »: start Second Brain GD on the same
  computer, then ask again. Nothing was made by the refused call.
- `second_brain: unverified` with `calls: 0`: the key is valid and the session has not used it yet.
- `document: unverified`: nothing proposed yet; it becomes `verified` once the Brain received an item it proposed.

## A new session « asks to trust its folder »

Claude Code asks « Yes, I trust this folder » the first time it starts in a repository it does not trust, and does
nothing until it is answered. Agent Manager shows that session as « asks to trust its folder » (`awaiting_trust` in
`list_sessions` and `session_status` › `launch.workspace_trust`), never as working.

- Answer it once: **Trust this folder** in the app (it checks that the question names this session's folder), or in
  the session's terminal choose « Yes, I trust this folder » (Enter alone answers « No, exit »).
- So that it never asks for a repository: Repos › Claude Code's trust, tick it (and « repositories provisioned for a
  client too » for new projects made by a client). Worktrees and subfolders follow their repository.
- Ticked and it still asks: `GET /sessions/<id>/trust` (or the audit log `audit/workspace-trust.jsonl` in the engine's
  data folder) says why: `not_covered` (not ticked, or not in a connected repository), `refused` with the reason (a
  link on the path, not the main checkout, Claude Code's file missing or unreadable, the folder changed meanwhile).

## Remote Control

Agent Manager starts Claude Code with `--remote-control` and the name *Group · Session*. Whether claude.ai/code or the
Claude app shows it can only be checked there, by the account's owner: `session_status` always says
`unverified` for it. If it does not show, check that the Claude account has Remote Control, and that the session is
Claude Code (not Codex).

## Git in a provisioned or connected repository

- Check access from the session with `git ls-remote origin`. `ssh -T git@github.com` ignores the session's key and
  answers with your own account.
- Push refused: the deploy key is read-only. Provisioning gives write access only when asked and your policy allows
  it; a connected repository needs *Allow write access* ticked on GitHub.
- `provision_repo` stopped (`partial`): `provision_status` says which step and what to do; call `provision_repo`
  again with the same name once it is fixed.
