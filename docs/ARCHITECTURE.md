# Architecture · Agent Manager GD

> How the system is built and why. Read this before changing structure. Last reviewed: 2026-12-04 · Loop 54
> (documentation), against main `bf5bbf1`.

Agent Manager GD is a Godot app in front of a Python engine that runs your coding agents in a private tmux server,
on your computer. Two companions are often seen with it and are **not** part of it: **Second Brain GD** (a memory the
sessions read and propose to) and **loop0** (an MCP server that gives agents a method in loops). Agent Manager works
without either; when they are there, it gives them to sessions as MCP servers and says which ones each session got.

## System context

```mermaid
---
title: System context — Agent Manager GD (Last reviewed 2026-12-04)
---
flowchart LR
  owner(["You, the owner"])
  subgraph pc["Your computer"]
    app["Godot app"]
    engine["Engine<br/>127.0.0.1:8790, token"]
    tmux["Private tmux server<br/>tmux -L agmgd"]
    agents["Claude Code, Codex, shells"]
    amcp["agent-manager MCP<br/>mcp_agents.py"]
    tunnel["tunnel-client<br/>(OpenAI's, optional)"]
    brain["Second Brain GD<br/>(optional)"]
  end
  loop0[("loop0 MCP server<br/>(optional, in ⌁ MCP)")]
  providers[("Agent providers<br/>Anthropic, OpenAI")]
  github[("GitHub, Azure DevOps<br/>over SSH, one key per repository")]
  fly[("Fly.io machines<br/>(optional)")]
  openai[("api.openai.com<br/>ChatGPT")]
  owner --> app
  app -->|"local API"| engine
  engine --> tmux --> agents
  agents -->|"stdio"| amcp -->|"local API"| engine
  agents -->|"MCP, own key"| brain
  agents -->|"MCP"| loop0
  agents -->|"your login"| providers
  agents -->|"git, its key"| github
  engine -.->|"SSH tunnel"| fly
  tunnel -->|"HTTPS, calls out"| openai
  tunnel -->|"stdio, --client id"| amcp
```

*Scope: what Agent Manager talks to.* The engine listens on 127.0.0.1 only and every call carries a token; nothing
on this diagram opens a port to the internet. Agents talk to their providers with your own login. The tunnel is
OpenAI's program, run by you: it calls out to api.openai.com and starts Agent Manager's MCP server as a client with
its own key. The Second Brain, loop0, Fly.io and the tunnel are each optional. Left out: voice, usage, the
orchestrator, experts.

## The two faces of the MCP server

```mermaid
---
title: One MCP program, two faces (Last reviewed 2026-12-04)
---
flowchart TB
  subgraph inside["Inside: agent sessions"]
    s1["Claude Code session"] -->|"AGMGD_SESSION + engine token"| m1["mcp_agents.py"]
  end
  subgraph outside["Outside: clients"]
    c1["ChatGPT"] --> t1["OpenAI tunnel"] --> m2["mcp_agents.py --client id"]
  end
  m1 -->|"/sessions, /machine-requests"| e["Engine checks every call"]
  m2 -->|"/client/... with the client's key"| e
```

*Scope: `engine/mcp_agents.py` and the engine routes behind it.* Inside, a session acts as itself: it may look at
every session and drive only its own descendants. Outside, a client acts with its own key and level, on the
`/client/` routes only; the engine refuses every other route to that key. The full catalogue, examples and fences
are in [MCP.md](MCP.md).

## Components

```mermaid
---
title: Components — Agent Manager GD (Last reviewed 2026-12-20)
---
flowchart TB
  ui["app/ · Godot, terminal, views"] --> api["engine/api.py · local HTTP API"]
  mcp["engine/mcp_agents.py · MCP server"] --> api
  api --> sessions["engine/sessions.py · sessions, launch options, clients' sessions"]
  sessions --> tmuxm["engine/tmux.py"]
  sessions --> repos["engine/repos.py, gh.py, keys.py · repositories and keys"]
  sessions --> prov["engine/provision.py · new projects"]
  sessions --> brainm["engine/brain.py · Second Brain keys"]
  sessions --> cat["engine/mcp_catalog.py · ⌁ MCP servers"]
  sessions --> clients["engine/mcp_clients.py · clients, loans"]
  sessions --> sbx["engine/sandboxes.py · cloud machines"]
  sessions --> trust["engine/workspace_trust.py · Claude Code's trust"]
  sessions --> term["engine/terminal.py, terminal_runner.py · governed terminals"]
  sessions --> life["engine/lifecycle.py · close, restore, cleanup plan/apply"]
  sessions --> rec["engine/recovery.py · resume_session: preflight, one start at a time, watch, rollback"]
  rec --> life
  rec --> sgit
  sessions --> creds["engine/credentials.py · credentials by name, configured or verified"]
  sessions --> tun["engine/tunnels.py · MCP Tunnel Manager through its command line"]
  life --> sgit
  sessions --> store[("store.py · SQLite in AGMGD_HOME")]
  repos --> sgit["engine/safegit.py · git without the repository's programs"]
  trust --> sgit
  term --> sgit
```

*Scope: this repository.* The app and the MCP server only call the API; neither touches tmux, keys or the store.
`sessions.py` holds the rules (levels, caps, `require`, who may write where); `provision.py` reuses the Repos
workflow (`gh`, `repos.add`, deploy key, `git ls-remote`) step by step. Every git the engine runs in a folder a session can write goes through
`safegit.py` (no fsmonitor, hook, filter, external diff or pager of the repository's own config). Data lives in `AGMGD_HOME`
(`~/.local/share/agent-manager-gd` by default); see the Docs' [Where your data lives](../public/docs.html#data).

## A typical outside journey: ChatGPT makes a project and starts a session there

```mermaid
---
title: Provision, then start a session that must be complete (Last reviewed 2026-12-04)
---
sequenceDiagram
  actor O as Owner
  participant C as ChatGPT
  participant M as mcp_agents.py client
  participant E as Engine
  participant G as GitHub (gh over HTTPS, git over SSH)
  O->>E: name a root, tick provisions repositories, tick loop0, Brain, Remote Control
  C->>M: my_profile
  M->>E: GET /client/whoami
  E-->>C: launch_options, provisioning
  C->>M: provision_plan name
  E-->>C: checks and ready, nothing changed
  C->>M: provision_repo name
  E->>G: create private repository
  E->>G: add the public key as deploy key
  E->>G: clone and ls-remote with its own key
  E-->>C: done, repo id ticked for the client
  C->>M: start_session repo, require all four
  E-->>C: session, profile, launch with requested, applied, connections
  O->>O: confirms Remote Control on claude.ai
```

What can fail, and what happens: a failed check makes `ready` false and `provision_repo` refuses with the reasons;
a failed step leaves the provisioning `partial` and the same call takes it up again; a required option that cannot
be on makes `start_session` refuse before anything is made. Remote Control is confirmed by the owner, never by
Agent Manager.

## Where Loop0 and the Second Brain fit

- **Second Brain GD** runs on the same computer. Each Claude Code or Codex session gets an MCP server entry for it
  with a key of its own (reads, proposes). The Brain's archivist files what sessions propose by the owner's rules.
  Off with `AGMGD_BRAIN=off`, or `brain: false` per session.
- **loop0** is an MCP server you add in ⌁ MCP under the name `loop0` (by address or by command). A session gets it
  when ticked, when it is given to every session, or with `loop0: true`. It gives the agent a method (mission,
  report, validation of the report); it never calls a model and Agent Manager does not depend on it.
- Neither is needed by Agent Manager's tests, which use stand-ins.

## Constraints and trade-offs

| Choice | Why | Cost we accept |
| --- | --- | --- |
| Engine on 127.0.0.1 with a token | local-first; nothing exposed | reaching it from elsewhere needs a tunnel the owner runs |
| tmux, separate from the engine | sessions survive the app and the engine | two processes to tell apart when troubleshooting |
| One SSH key per repository | a leaked key opens one repository | Azure DevOps has no key per repository (said in Repos) |
| Clients through OpenAI's tunnel, « No authentication » on ChatGPT's side | no port, the client's key and level are the fences | whoever uses that connector in the ChatGPT account acts as the client |
| `require` before anything is made | no half-configured session | a refusal when the Brain or loop0 is away |
| Remote Control and MCP left `unverified` | Agent Manager cannot see them | the owner or the agent confirms them |

## Where things live

| Path | Responsibility |
| --- | --- |
| `app/` | the Godot app |
| `engine/` | the engine, the MCP server, the rules |
| `native/` | the terminal extension (libghostty-vt) |
| `tests/python/` | the engine's tests (stand-ins for agents, gh and git hosts) |
| `public/` | the website: home, How-to, Docs |
| `tools/` | site, push-main and release workflows, screenshots |
| `docs/` | install, repositories, this page, MCP, troubleshooting, E2E validation |
