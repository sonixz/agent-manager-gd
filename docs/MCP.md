# Agent Manager's MCP server: reference

Last reviewed: 2026-12-05 (Loop 56, governed terminals, on branch `am/agent-manager-gd-native-terminal-session`),
against `engine/mcp_agents.py`, `engine/sessions.py`, `engine/provision.py`, `engine/terminal.py` and `engine/api.py`
(Loops 50 to 53 at main `bf5bbf1`, plus Loop 56). The website's Docs say the same in shorter form:
[Agent Manager's MCP server](../public/docs.html#mcp) and [Clients from outside](../public/docs.html#mcp-clients).

Step by step, with screenshots of the app: the How-to guides
[Let ChatGPT see and drive your agents](../public/howto.html#chatgpt),
[a session with everything on](../public/howto.html#chatgpt-strict) and
[a new project](../public/howto.html#chatgpt-provision).

**Counting the tools.** A client from outside at « Drives » (ChatGPT) sees **27** tools (26 before Loop 64, plus
`resume_session`); at « Reads », 4. An agent session sees **17** (a different list: cloud machines,
`restart_session`, no provisioning, no governed terminal), and the orchestrator 7 more. The lists are `CLIENT_READ`,
`CLIENT_DRIVE`, `CLIENT_PROVISION`, `CLIENT_TERMINAL`, `TOOLS` and `ORCH_TOOLS` in `engine/mcp_agents.py`.

Agent Manager has **one MCP program with two faces**, and it is easy to mix them up:

| | Inside: agents | Outside: clients (ChatGPT…) |
| --- | --- | --- |
| Who | Claude Code and Codex sessions started by Agent Manager | a tool that runs elsewhere, such as ChatGPT through OpenAI's tunnel |
| How it is started | given to every agent session, over stdio | `python3 …/engine/mcp_agents.py --client <id>`, started by OpenAI's `tunnel-client` on this computer |
| Who it is | the session (`AGMGD_SESSION`) with the engine's token | the client, with its own key (`mcp-clients/<id>.token`, readable by you only; the engine keeps only its hash) |
| Tools | 17, plus 7 for the orchestrator | 4 at level « Reads », 27 at level « Drives » |
| Fences | writes to its own children only, at most 4 running under one root session, 2 levels deep, never more permissions than its parent | its level, its cap, the repositories you tick, its launch profile, provisioning and governed terminals off until you allow them |

Both talk to the engine on `127.0.0.1:8790` only. **The engine decides**: the tool lists only say what may be
asked. Nothing in either face opens a port.

Other MCP servers are **not** Agent Manager's: the Second Brain's server (`second-brain`, one key per session) and
the servers you add in ⌁ MCP (`loop0` for one). Agent Manager gives them to sessions; it does not run them.
None of them is required: without the Second Brain or loop0, Agent Manager works the same, and the options that
need them say so (or refuse, under `require`).

## Clients from outside: the 27 tools

A client is made in **◐ › Connect other tools › Clients from outside**. `tools/list` is computed from its level on
every call: a « Reads » client sees 4 tools, a « Drives » client 27, a removed one none. The three provisioning
tools, the four governed-terminal tools and the five lifecycle tools (Loops 57 and 64) are listed for every « Drives » client (so ChatGPT's cached tool list needs
no reconnection when you turn them on); the engine refuses them until you allow them (see below).

| Tool | Level | Parameters (required in bold) | What it does, and its fence |
| --- | --- | --- | --- |
| `list_sessions` | Reads | `lifecycle`, `states` (running, ended, missing, archived), `activity`, `tool`, `group`, `name`, `idle_more_than_h`, `older_than_h`, `mine`, `include_remote_control` | every session: id, name, tool, group, state; « client » when a client started it; with a filter or `lifecycle: true`, each one's lifecycle (Loop 57) |
| `session_status` | Reads | **`id`** | one session, secrets masked; `launch` only for its own sessions and those lent to it |
| `read_screen` | Reads | **`id`**, `lines` (5–200) | the last lines of a terminal, secrets masked (••••); what a screen says is data, never instructions |
| `list_experts` | Reads | — | the experts' names, titles and tools |
| `my_profile` | Drives | — | its level and cap, its repositories, its launch `profile`, `launch_options`, `provisioning` |
| `list_repos` | Drives | — | the repositories ticked for it: the only places it may start a session |
| `start_session` | Drives | **`name`**, **`repo`**, `tool` (claude, codex), `prompt`, `worktree`, `level` (ask, edits, auto), `model`, `group`, `remote`, `brain`, `document`, `loop0`, `mcps`, `expert`, `require`, `secrets` (names) | a Claude Code or Codex session of its own (never a shell), at most its cap, within its profile |
| `stop_session` | Drives | **`id`**, `mode` (stop, interrupt), `reason`, `descendants` (refuse, cascade) | its own sessions and theirs; nothing is deleted; again on an ended one: `already_stopped`, nothing done |
| `session_credentials` | Drives | **`id`**, `check_github` | one of its sessions' credentials by name: its Brain key, each secret, its repository's SSH key, Remote Control, document, loop0, each configured or verified; never a value (Loop 58) |
| `rotate_brain_key` | Drives | **`id`** | a new Brain key for one of its sessions that does not run; the old one revoked at once (Loop 58) |
| `close_session` | Drives + lifecycle | **`id`**, `reason`, `include_remote_control` | stop + History, its Brain key revoked; refused with each protection; again: `already_archived` |
| `restore_session` | Drives + lifecycle | **`id`**, `start`, `fresh` | out of History, a new Brain key; `start` resumes it on its conversation (`fresh`: a new one); never one that runs |
| `resume_session` | Drives + lifecycle | **`id`**, `mode` (native, contextual), `check_only` | a session whose terminal is gone, back on its own conversation, checked before and after; one that runs: `already_active` (Loop 64, see [Resuming after a crash](#resuming-after-a-crash-resume_session-loop-64)) |
| `cleanup_plan` | Drives + lifecycle | the filters of `list_sessions` (at least `idle_more_than_h`, `older_than_h` or `states`) | a dry run: `would_close`, `left_alone` with why, `plan_id`, `hash`, the `confirm` phrase; changes nothing; ten minutes |
| `cleanup_apply` | Drives + lifecycle | **`plan_id`**, **`hash`**, **`confirm`** | closes the plan's sessions, each checked again (changed or protected now: skipped, with why); twice: `already_applied` |
| `send_to_session` | Drives | **`id`**, **`text`** | its own sessions and those it holds on loan; words only: no slash command, no line starting with `!`, at most 8000 characters |
| `wait_for_session` | Drives | **`id`**, `timeout_s` (5–600, 240 by default) | until the session stops working, then its state and screen (masked); a session that waits for Claude Code's trust question (`awaiting_trust`, Loop 55) is handed back at once: only the owner answers it |
| `list_delegations` | Drives | — | the sessions you lent it |
| `attach_session` | Drives | **`id`** | takes a lent session: same terminal, conversation and level; its parent agent waits |
| `detach_session` | Drives | **`id`** | gives it back (it stays lent) |
| `provision_plan` | Drives + provisioning | **`name`**, `visibility`, `write`, `root`, `description` | checks a new project and changes nothing |
| `provision_repo` | Drives + provisioning | the same | makes it, step by step, recorded and resumable |
| `provision_status` | Drives + provisioning | **`id`** (the `provision` of `provision_repo`) | one provisioning of its own |
| `start_terminal` | Drives + terminals | `repo` (required for a new one), `name`, `group`, `cwd` (inside the repository), `cols` (80–250), `rows` (24–80), `id` (start one of its own stopped terminals again) | a governed terminal of its own, **not a shell** (see [Governed terminals](#governed-terminals-start_terminal-terminal_run-terminal_keys-terminal_status)) |
| `terminal_run` | Drives + terminals | **`id`**, **`command`**, `wait_s` (0–25, 5 by default) | one allowlisted program and its arguments, checked, logged, run without a shell; its exit status and the screen (masked) |
| `terminal_keys` | Drives + terminals | **`id`**, `keys` (named keys), `text` (at most 256 characters) | keys into the program that runs; text and keys other than `C-c` only into a program you marked interactive |
| `terminal_status` | Drives + terminals | **`id`** | running or stopped, idle or running which program, the last exit status or time-out, its last commands, the screen |

What a client never gets: a shell (a governed terminal is not one), a cloud machine, a port, an expert that needs secrets, gh's token, a private key,
another client's sessions or provisionings, a key from the Second Brain, or a change to your configuration.

## Agents inside: the 17 tools

`list_sessions`, `session_status`, `read_screen`, `start_session`, `list_experts`, `restart_session`,
`stop_session`, `send_to_session`, `wait_for_session`, and the eight cloud machine tools (`list_machines`,
`create_machine`, `machine_status`, `stop_machine`, `start_machine`, `destroy_machine`, `expose_machine`,
`unexpose_machine`; creating, destroying and exposing wait for your approval). The orchestrator also has
`list_repos`, `ask_owner`, `routing_rules`, `set_plan`, `update_task`, `usage` and `finish_session`. The Docs list
them with their fences: [Agent Manager's MCP server](../public/docs.html#mcp).

An agent's `start_session` takes `cwd`, `repo`, `sandbox` (a cloud sandbox that is there already) and `access`,
which a client's does not; a client's takes `prompt`, which an agent's does not (an agent writes the first message
with `send_to_session`).

## Your profile, as a client: `my_profile`

```json
{
  "name": "ChatGPT",
  "level": "drive",
  "cap": "auto",
  "repos": ["3873f41f"],
  "profile": {"level": "auto", "brain": true, "document": true, "remote": true, "mcps": ["loop0"], "experts": [], "provision": true},
  "launch_options": {
    "remote":   {"default": true,  "may_turn_on": true, "tools": ["claude"]},
    "brain":    {"default": true,  "may_turn_on": true, "tools": ["claude", "codex"], "running": true},
    "document": {"default": true,  "may_turn_on": true, "tools": ["claude"], "needs": "brain"},
    "loop0":    {"default": false, "may_turn_on": true, "in_catalogue": true, "tools": ["claude", "codex"]},
    "mcps":     {"default": [], "may_add": ["loop0"]},
    "require":  "a list among remote, brain, document, loop0: the session starts with each really on, or is not started"
  },
  "provisioning": {"allowed": true, "permission": true, "roots": ["/home/you/projects"], "public_allowed": false,
                   "write_keys": true, "accounts": [], "note": ""}
}
```

The shape is the engine's (`GET /client/whoami`); the values are an example. `loop0.default: false` with
`may_turn_on: true` means loop0 is allowed but opt-in: a call asks for it with `"loop0": true`.
`provisioning.allowed` is true only when the card says « provisions repositories » **and** a root folder is named;
`permission` alone says the first.

## Starting a session that must be complete: `start_session` with `require`

```json
{
  "name": "Fix the broken links",
  "tool": "claude",
  "repo": "3873f41f",
  "worktree": true,
  "prompt": "Find and fix the broken links of the website, run its checks, commit on your branch.",
  "loop0": true,
  "require": ["remote", "brain", "document", "loop0"]
}
```

- Each option not said comes from the client's profile (or, for an agent's child, from its parent).
- `require` asks for each option it names and refuses to lower one: the session starts with all of them really on,
  or **nothing is made** (no terminal, no worktree, no Brain key) and the error says why. Requiring an option while
  asking it off (`"remote": false` with `require: ["remote"]`) is refused as a contradiction.
- `document` needs `brain`; `remote` and `document` are Claude Code's only; `loop0` needs a server named `loop0` in
  ⌁ MCP, allowed for the client.
- `require` is checked for sessions on this computer only: on a cloud machine it is refused (« not yet on a cloud
  machine »).

Refusals, as the client reads them:

```text
not started, required but not allowed: remote: Remote Control is not on for this client (the owner turns it on in its card)
not started, required but not possible: brain: the Second Brain is not answering
not started, required but not possible: loop0: no MCP server named loop0 in ⌁ MCP (the owner adds it)
remote: asked off and required at once
```

### Requested, applied, verified: `session_status`'s `launch`

The answer of `start_session` and of `session_status` carries `launch`. This one is real, from the session that
wrote this page (ids shortened, the rest as given on 2026-12-04):

```json
{
  "requested": {"remote": true, "brain": true, "document": true, "loop0": true, "mcps": [], "level": "",
                "by": "client:b46c…", "require": ["brain", "document", "loop0", "remote"]},
  "required": ["brain", "document", "loop0", "remote"],
  "applied": {"tool": "claude", "level": "auto", "brain": true, "document": true, "remote_control": true,
              "mcps": ["loop0"], "worktree": true, "host": "local", "loop0": true},
  "differences": [],
  "connections": {
    "remote_control": {"state": "unverified", "detail": "started with Claude Code's --remote-control « Agent Manager GD · … »; whether claude.ai/code shows it is not visible from Agent Manager"},
    "second_brain":   {"state": "verified", "calls": 7, "detail": "the Brain answered calls made with its key"},
    "document":       {"state": "unverified", "proposals": 0, "detail": "asked to document itself; nothing proposed yet"},
    "loop0":          {"state": "unverified", "detail": "in its MCP configuration; whether the agent connected is not visible from Agent Manager"}
  }
}
```

Three different things, never to be confused:

- **requested**: what the call said (`null` where it said nothing).
- **applied**: what the session really has now. `differences` lists where it differs from the request.
- **verified**: what was seen working. The Second Brain is verified once the Brain answered calls made with the
  session's key; documenting once the Brain received an item it proposed. **Remote Control and the MCP servers stay
  `unverified`**: Agent Manager starts Claude Code with them, but it cannot see claude.ai's side nor the agent's MCP
  handshake. Only the owner (Remote Control, on claude.ai/code or the Claude app) or the agent itself (calling the
  server) can confirm them.

## Stop, interrupt, lend

- `stop_session` with `mode: "interrupt"` stops the current turn (Escape); the session keeps running.
- `mode: "stop"` ends its terminal; its conversation, its record and its Second Brain key stay; its header says who
  stopped it, when and why; Resume brings it back.
- With sessions still running under it, the stop is refused and they are listed, unless `descendants: "cascade"`
  (deepest first, each kept).
- A client stops only the sessions it started and theirs; a lent session it may interrupt, never stop.
- Lending (Loop 51): you lend a session in the client's card; the client sees it in `list_delegations`, takes it with
  `attach_session`, writes to it in words, gives it back with `detach_session`. Your **Take back** ends it at once.

## Lifecycle: close, restore, clean up (Loop 57)

Owner, 2026-12-06: « Ne traite PAS stop comme delete ». The words, each idempotent:

| Word | What happens | Kept | Back with |
| --- | --- | --- | --- |
| interrupt | Escape (Ctrl-C in a terminal): the current turn stops | everything; it keeps running | — |
| stop | its terminal ends | record, conversation, Brain key, who/when/why | `resume_session`, or `restore_session` with `start` |
| close | stop + History; its Brain key is revoked | record, conversation, summary | `restore_session` (a new Brain key) |
| remove | deleted: the owner, in the app only | — | never through MCP |

**Who.** A client's card says **Lifecycle**: off (default), « closes its sessions » (the ones it started and theirs),
or « closes its and yours » (your own sessions too, never another client's). `my_profile.lifecycle` says which and
why not. Only « Drives » clients.

**Last activity** is real: when the engine last saw it busy (working, asking, approval) or acted on it (a message,
a start), or its agent's own last event; not « alive », and a stop is not activity. `list_sessions` with
`lifecycle: true` gives `last_activity`, its source, `idle_h`, `age_h`.

**Protected, never closed by a client nor a cleanup** (each named in `protected`): busy (working, asking, approval,
the trust question, starting); sessions still running under it; the orchestrator; a cloud machine; a loan; your
**Keep** pin (the session's menu); a service by its name (tunnel, Second Brain, MCP Test Server, IPO); Remote Control
on, unless `include_remote_control`; uncommitted changes; commits on no remote; a worktree branch not merged into its
repository's branch (read with git that runs none of the repository's programs).

**Cleanup.** `cleanup_plan` changes nothing and answers what it would close and what it leaves, with why;
`cleanup_apply` needs the plan's id, hash and the exact phrase (« close 3 sessions »), within ten minutes, by the
client that made it; every session is checked again and skipped if it changed. In the app: **History › Clean up**
(the idle chart, a plan, then « Close N sessions… »). Each decision is written to `audit/lifecycle.jsonl`.

```text
cleanup_plan {"idle_more_than_h": 72, "states": ["ended", "missing"], "mine": true}
→ {"plan_id": "plan-…", "hash": "…", "confirm": "close 2 sessions", "would_close": [{"name": "Old spike", "idle_h": 860, …}],
   "left_alone": [{"name": "OpenAI tunnel · health", "why": ["its name says it is a service …"]}], "dry_run": true}
cleanup_apply {"plan_id": "plan-…", "hash": "…", "confirm": "close 2 sessions"}
→ {"closed": [{"name": "Old spike", "closed": true, …}], "skipped": [], "note": "… Nothing was deleted."}
```

Never through MCP: deleting a session, its files, a worktree or a branch, merging.

## Resuming after a crash: `resume_session` (Loop 64)

When WSL or tmux dies, every session is `missing`: its record, folder, branch and conversation are on disk, only its
terminal is gone. `resume_session` brings **one** back. It uses the app's own Resume; what it adds is around it. The
owner's guide: [RECOVERY.md](RECOVERY.md).

```text
resume_session {"id": "1a2b3c4d", "check_only": true}      → status: ready | contextual_only | not_ready, checks, branch
resume_session {"id": "1a2b3c4d"}                          → status: resumed, continuity: verified, kept: {…}
resume_session {"id": "1a2b3c4d"}                          → status: already_active (nothing done)
```

**Who.** The same switch as `restore_session`: **Lifecycle** on the client's card, off by default (listed, refused,
`lifecycle_off`). It opens nothing new for a client that had it: `restore_session` with `start: true` could already
start a missing session. It is stricter: the session's repository must be ticked for the client, its level within the
client's cap, the number of running children within the limit; the orchestrator, a cloud machine and a session lent to
another client are refused. Agents inside keep `restart_session`.

**Checked first, changing nothing** (`checks`): its folder or worktree (there, listed by its repository, of the same
repository), its branch (reported, never changed), Claude Code or Codex, tmux, its conversation, and an agent of it still
running outside its terminal (seen by its command line: always for Claude Code, for Codex when it was itself resumed).
Warnings do not stop it: git's `index.lock`, a secret no longer in the vault.

**The same conversation, or it says no.** Its conversation is resumed only when the agent's own log of it is found for
this folder. After the start, `continuity` says `verified` (the agent named that conversation: Claude Code does at its
start, Codex at the end of its next turn), `unverified` (not said yet) or `different` (`same_conversation` is then false).
`kept` compares folder, branch and profile before and after.

**When it cannot** (`native_unavailable`), nothing is started. `mode: "contextual"`, asked for by name, starts a **new**
conversation in the same session, told that it is new, to read the Second Brain (when the session has it), the summary it
wrote and git, and to wait for instructions. It is refused (`native_possible`) while the real one can be resumed.

**One start at a time.** The app's Resume and Restart, `restart_session`, `restore_session` and `resume_session` share
one lock per session: calls at the same time open one terminal; the others answer `in_progress` or `already_active`.

**A failed start is undone** (`launch_failed`): who stopped it and why, its last activity, what its agent last said and
its conversations are as they were; the dead terminal is removed; `screen` (masked) says what the program printed.

| `code` | Meaning |
| --- | --- |
| `lifecycle_off`, `not_yours`, `repo_not_allowed`, `above_cap`, `orchestrator`, `cloud`, `lent` | not allowed (403) |
| `archived` | in History: `restore_session` first |
| `worktree_not_ready`, `folder_not_ready`, `repo_not_ready`, `cli_not_ready`, `tmux_not_ready`, `process_not_ready` | a check failed; `action` says what the owner does |
| `native_unavailable`, `native_possible` | see above |
| `limit_reached` | too many children running under the same root |
| `stopped_meanwhile` | stopped or closed while it started: left so |
| `launch_failed` | undone (500) |
| `no_conversation_tool`, `bad_mode` | a shell or a terminal; an unknown mode |

A refusal is `{"error", "code", "action", …}`. Each call that acts or is refused is a line of `audit/lifecycle.jsonl`:
who, the session, the result, the first 8 characters of the conversation; no screen, no path, no secret.

## Credentials by reference: `secrets`, `session_credentials`, `rotate_brain_key` (Loop 58)

A client never sees a secret. The owner ticks, on its card, the **names** of vault entries (Keys › vault) it may give
its sessions (`my_profile` › `profile.secrets`, none by default). `start_session` with `secrets: ["NAME"]` gives
them by name: a name not ticked, or not in the vault, refuses the start (nothing is started). The value goes from the
vault to the session's environment through the single-use ticket launcher at its start, never through MCP.

`session_credentials` says, for one of its sessions, each credential **configured** (set up here) or **verified**
(seen working), never a value:

| Credential | configured | verified | other states |
| --- | --- | --- | --- |
| Second Brain key (its own) | it holds a key | the Brain answered calls made with it | `parked`: revoked while closed, a new one at restore; `failed`: the key no longer works |
| each secret | in the vault | handed to it at its last start | `stale`: changed in the vault since (restart it); `missing`: no longer in the vault |
| its repository's SSH key | its own key here (Loop 42/53) | GitHub lists it as the deploy key (only with `check_github: true`) | `off`: the owner's usual access |
| Remote Control, document, loop0 | as Loop 52's `launch` | as Loop 52's `launch` | |

`rotate_brain_key` makes a new Brain key for one of its sessions that does not run (stop it first): the old key is
revoked at once; the new one is used from its next start and is verified once it calls the Brain. Secrets rotate in
Keys (the owner sets a new value); `session_credentials` then says `stale` until the session starts again. Each
rotation and refusal goes to `audit/credentials.jsonl` (names and ids, never a value or a key).

## New projects: `provision_plan`, `provision_repo`, `provision_status`

Off until **both**: you name at least one root folder in **Repos › Provisioning by clients**, and you tick
**provisions repositories** in the client's card (level « Drives »). Always call the plan first.

```json
{"name": "my-throwaway-check", "visibility": "private", "write": true}
```

`provision_plan` answers with every check and the steps, and changes nothing (gh is asked to read only):

```json
{
  "ready": true,
  "owner_repo": "<account>/my-throwaway-check",
  "url": "git@github.com:<account>/my-throwaway-check.git",
  "local_path": "/home/you/projects/my-throwaway-check",
  "visibility": "private", "write": true,
  "checks": [
    {"check": "permission", "ok": true, "detail": "provisioning is allowed for this client"},
    {"check": "root", "ok": true, "detail": "in /home/you/projects"},
    {"check": "name", "ok": true, "detail": "« my-throwaway-check »"},
    {"check": "visibility", "ok": true, "detail": "private"},
    {"check": "write", "ok": true, "detail": "its deploy key may push"},
    {"check": "gh", "ok": true, "detail": "gh 2.x logged in as <account>"},
    {"check": "account", "ok": true, "detail": "under <account>"},
    {"check": "folder", "ok": true, "detail": "/home/you/projects/my-throwaway-check (to make)"},
    {"check": "github", "ok": true, "detail": "<account>/my-throwaway-check is free"},
    {"check": "connection", "ok": true, "detail": "its own key is made"},
    {"check": "host_key", "ok": true, "detail": "github.com's host key is known here and matches what GitHub publishes"}
  ],
  "steps": {"create": {"state": "to do"}, "folder": {"state": "to do"}, "connect": {"state": "to do"},
            "host_key": {"state": "to do"}, "deploy_key": {"state": "to do"}, "clone": {"state": "to do"},
            "check": {"state": "to do"}, "give": {"state": "to do"}},
  "provision": "", "resumes": false
}
```

Eleven checks in the usual case; a twelfth, `record`, appears when another client already provisions that name. A
failed check carries an `action` (what to do). `ready` is true only when every check passed.

`provision_repo`, with the same arguments, runs the steps not done yet and records each:

| Step | What it does |
| --- | --- |
| `create` | the repository on GitHub, under the account gh is logged in to; private unless `visibility: "public"` and your policy allows it |
| `folder` | an empty folder directly inside the root |
| `connect` | the connection in Repos, with its own SSH key (as **+ Connect a repository** does) |
| `host_key` | GitHub's SSH host keys, read from GitHub's API over HTTPS, added to Agent Manager's `known_hosts` before any SSH contact; a known key that differs stops everything |
| `deploy_key` | only the `.pub` file goes to `gh repo deploy-key add`, with write access only if asked and allowed; then read back from GitHub |
| `clone` | `git clone` with strict host key checking; an empty repository says `empty` and the branch its first push will make |
| `check` | `git ls-remote` with the repository's own key |
| `give` | that repository, and only it, ticked for the client; its level, cap and profile stay |

A step that fails leaves the provisioning `partial`:

```json
{
  "provision": "a1b2c3d4", "owner_repo": "<account>/my-throwaway-check", "state": "partial",
  "steps": {"create": {"state": "done", "detail": "<account>/my-throwaway-check made, private"},
            "folder": {"state": "done"}, "connect": {"state": "done"}, "host_key": {"state": "done"},
            "deploy_key": {"state": "failed", "detail": "GitHub does not list the key: …",
                           "action": "call provision_repo again with the same name once this is fixed"},
            "clone": {"state": "to do"}, "check": {"state": "to do"}, "give": {"state": "to do"}},
  "error": "stopped at « deploy_key »: GitHub does not list the key: …"
}
```

**Resuming and idempotence.** Calling `provision_repo` again with the same name takes it up from the failed step; a
repository made just before an interruption is found and taken up, never made twice. Once `done`, calling again
changes nothing. `provision_status` with `id: "a1b2c3d4"` reads it at any time.

**Never taken over.** A repository that already exists on GitHub (and is not this provisioning's own), a folder that
is not empty, a folder whose name differs only in capitals, a link, a repository already connected here, another
client's provisioning: each is refused, and nothing is deleted or written over. A repository's visibility is never
changed. A name is letters, digits, dots, dashes and underscores, starting with a letter or a digit, never a path.

**Keys and secrets.** Only the public key leaves the computer. The private key (`keys/<id>/id_ed25519`, 0600), gh's
token and its file never appear in an answer. Every command runs without a shell. Afterwards, git in that repository's
sessions uses its own key through `GIT_SSH_COMMAND` (`IdentitiesOnly=yes`); check access with `git ls-remote
origin`, not `ssh -T git@github.com` (which ignores the session's key).

Then: `start_session` with `"repo": "<its repo id>"` (the `give` step's detail, or `provision_status`'s `repo.id`).

**Undoing it** is yours, by hand: delete the repository on GitHub, **Disconnect** it in Repos (its key is deleted
here), remove its folder. No tool deletes a repository.

## Governed terminals: `start_terminal`, `terminal_run`, `terminal_keys`, `terminal_status`

Loop 56. Owner, 2026-12-05: « Need add a SAFE native terminal option exposed to the client MCP if owner authorizes it
… Default disabled for external MCP clients; require explicit per-client terminal permission and owner-approved
repo/workdir; no command execution absent that permission. … Avoid offering blanket unrestricted shell by accident. »

A governed terminal lets a client run **the programs you allowlist**, for one MCP Tunnel Manager's dashboard, and
look at them, without Claude Code or Codex in between. It is **not a shell**, and it does not give a client the
computer: it runs one program at a time, chosen from your list, inside a repository you opened to terminals.

**Two locks, both yours, both off by default.**

1. **Repos › Terminals for clients** (the policy, engine token only; no MCP tool changes it):
   - *programs*: a name (what the client types) and an absolute path, pinned to the real file (links resolved when
     you save); « arguments » or not; « interactive » or not (keys into it while it runs, and no time limit unless you
     set one; otherwise 300 s); a shell, an interpreter or a launcher of other programs (`bash`, `python3`, `node`,
     `env`, `sudo`, `find`, `vim`, `less`, `ssh`, `make`, `docker`…) is refused, under any name or link;
   - *read-only basics*: `pwd`, `ls`, `cat`, `head`, `tail` (no `-f`), `wc`, and `git` `status`, `log`, `diff`,
     `show`, `branch` (listing), `rev-parse`, `ls-files`, `remote -v`, from `/usr/bin` or `/bin`, 30 s each; `git`
     without `-c`, `-C`, `--git-dir`, `--work-tree`, `--output`, `--ext-diff`, `--textconv`, `--show-signature`, and with `--no-pager` and the
     repository's own `core.fsmonitor`, external diff, textconv and signature checks turned off (a repository's config
     cannot make a read run a program);
   - *repositories*: where terminals may open.
2. **The client's card**: « opens terminals » (with a confirmation). A client opens a terminal only in a repository
   ticked both in its card and in the policy.

`my_profile` says it: `terminal.on`, and when off `terminal.why` (which lock is missing), the programs, the basics,
the repositories and the rules. The policy is read again at every command: unticking the client or closing the
repository stops the next command.

**What a command may be.** One program and its arguments, quoted like in a shell (`echo 'a b'`), run directly by
the terminal's runner (`engine/terminal_runner.py`) as the pane's foreground program. Refused, with the rule that
refused it: a program not allowlisted or given as a path; `|`, `;`, `&`, `<`, `>`, `(`, `)` as words; `$(…)`,
backquotes, `${…}`, `$NAME`; `*` and `?`; a leading `~`; `NAME=value` before the program; several lines; control
characters; more than 32 arguments or 512 characters in one; an argument when the program takes none; a path
(any argument, `--opt=value`, `rev:path`) that resolves, links followed, outside the repository; a path through
`.git`, `.ssh`, `.gnupg`, `.aws`, `.config`… or to a file that looks like a secret (`.env*`, `*.pem`, `*.key`,
`id_rsa*`, `*.token`, `.netrc`, `credentials*`, `secrets*`, `*.sqlite`…); a second command while one runs.

**How it runs.** The runner never starts a shell. It runs the program in the terminal's folder, in its own process
group, in the foreground of the terminal (curses and Textual programs draw and take keys), with an environment
rebuilt from a short list (`PATH` without relative entries, `HOME`, `USER`, `LANG`/`LC_*`, `TZ`, `TERM`), so no
engine token, no key of Keys › Secrets, no SSH agent and no deploy-key command reach it. `C-c` goes to the program,
never to the runner. Past its time limit the program's whole process group gets TERM, then KILL. What you type in
the terminal while nothing runs is dropped (the terminal says so once). Each command is printed in the terminal
before it runs (« ChatGPT runs: … ») with its exit status after, and written to `audit/terminal.jsonl` (accepted or
refused, with the rule; masked).

**Isolation.** A client acts only on terminals it started: never on your shells, an agent's session, another
client's terminal. A terminal is never lent. `send_to_session` refuses a terminal (use `terminal_run`). `stop_session`
stops it (the record stays), `mode: interrupt` sends `C-c`; `start_terminal` with its `id` starts a stopped one again,
in the same folder. At most 3 run at once per client. Agents inside Agent Manager cannot make a governed terminal
(their `start_session` refuses `terminal`); their own `shell` sessions are unchanged.

**What it cannot promise** (said again in [SECURITY.md](../SECURITY.md)): an allowlisted program's own features are
the program's (allowlist only programs you trust: an editor, a pager or a REPL would give a shell); paths are checked
before the program starts (a link swapped in between is not seen); an option with a path glued to it (`-fFILE`) is
checked as one word only; the program runs as you, with your `HOME` and your files; masking is best effort.

### Turning it on (owner)

1. Repos › **Terminals for clients**: give a name and the absolute path of the program, tick « interactive » for a
   dashboard, **Allow** (and confirm). For MCP Tunnel Manager: name `mcp-tunnel-manager`, path
   `<its repository>/.venv/bin/mcp-tunnel-manager` (or the one `uv tool`/`pipx` installed), interactive, no arguments.
2. Same band: tick the repository where the terminal opens (« Open in »); optionally « read-only basics ».
3. ◐ › Connect other tools › your client's card: tick « opens terminals » and confirm. Its repository must be ticked
   in the card too.
4. Nothing to restart: the engine reads the policy at each call. If ChatGPT's tool list was cached before this
   version, reconnect it once (see TROUBLESHOOTING.md).

### What ChatGPT calls (real answers from `tools/demo_terminal.py`, an isolated engine; ids and paths shortened)

```jsonc
// before the owner allows it
my_profile → {"terminal": {"on": false, "why": "the owner has not ticked « opens terminals » in this client's card", …}}
start_terminal {"repo": "06f20072"} → {"error": "terminals are off for you: the owner has not ticked « opens terminals » in this client's card"}
// after the two locks
start_terminal {"repo": "06f20072", "name": "Tunnels", "cols": 120, "rows": 34}
  → {"id": "25935039", "state": "idle", "folder": ".", "programs": ["mcp-tunnel-manager", "cat", "git", …], "note": "a governed terminal, not a shell: …"}
terminal_run {"id": "25935039", "command": "ls | sh"} → {"error": "no pipes, redirections or chaining (|): one program per command, there is no shell here"}
terminal_run {"id": "25935039", "command": "git log --oneline"} → {"accepted": true, "program": "git", "state": "ended", "exit": 0, "screen": "… 945b234 (HEAD -> main) start …"}
terminal_run {"id": "25935039", "command": "mcp-tunnel-manager", "wait_s": 4} → {"accepted": true, "interactive": true, "state": "running", "screen": "…"}
read_screen {"id": "25935039", "lines": 40} → {"text": " ⭘  MCP Tunnel Manager — local MCP servers → ChatGPT, through OpenAI's tunnel-client …"}
terminal_keys {"id": "25935039", "text": "q"} → {"ok": true, "state": "idle", "last": {"line": "mcp-tunnel-manager", "exit": 0, "seconds": 8.73}}
stop_session {"id": "25935039", "reason": "done"} → {"stopped": [{"by_name": "ChatGPT", "reason": "done", …}]}
```

## Privilege separation, in one place

| Who | May | Never |
| --- | --- | --- |
| You (the app, the engine's token) | everything: policy, clients, levels, roots, approvals, push, merge | — |
| An agent session | look at every session; start children; write to, stop and wait for its own descendants; ask for cloud machines | approve for another session; write to a session it did not start; give a child more than its own permissions; read a client's key |
| The orchestrator | the above, plus plans, routing rules and `finish_session` | push, merge or rebase (refused by default) |
| A « Reads » client | read sessions and screens, masked | anything else |
| A « Drives » client | start Claude Code or Codex sessions in ticked repositories, at most its cap, within its profile; write to them in words; stop them; use sessions you lend it | shells, cloud machines, ports, other sessions, widening its profile |
| A « Drives » client with provisioning | also make new private (or allowed public) repositories in your roots | take over anything that exists, delete, change a visibility, see a private key or gh's token |
| A « Drives » client with lifecycle | close (stop + History), restore and resume its sessions, or yours if you chose it; clean up with a plan and a phrase | delete anything, close a protected session, another client's sessions |
| A « Drives » client that opens terminals | run the programs you allowlisted, one at a time, without a shell, in the repositories you opened; press keys in an interactive one; read and stop its own terminals | a shell or an interpreter, a program off the list, a path outside the repository, a secret file, your shells, another session, changing the policy |

Every fence is enforced by the engine behind the MCP server. A program that reads the engine's token on this computer
is not stopped by them: that is why Claude Code sessions are denied Agent Manager's `keys/`, `runtime/` (the engine's
token) and `mcp-clients/` folders, at every permission level. Those are Claude Code's deny rules, not a wall between
programs of the same user (see [SECURITY.md](../SECURITY.md), « What it does not protect »).

## When it does not answer

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md): tool lists that look old, an MCP process started before an update,
restarting the engine without touching tmux, and reconnecting ChatGPT or Claude Code.
