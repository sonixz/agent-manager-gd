# ⇄ Tunnels: MCP Tunnel Manager inside Agent Manager (Loop 59)

Agent Manager shows the tunnels that **MCP Tunnel Manager** (sonixz/mcp-tunnel-manager) knows, and drives the ones
you allow. It is a window onto that manager, not a second one: every fact comes from the manager's own command line,
every action is the manager's own command, with its own refusals and its own audit. Your tunnels and the manager keep
running whatever Agent Manager does; nothing is imported, migrated or retired.

## What you see

- one card per registered tunnel: a health light (healthy, stopped, MCP down, crashed…), its health **port**, what it
  serves, who runs it (managed by the manager, or watched/adopted: read-only), where its key lives **by kind only**
  (keyring, asked, a variable, a file — never the variable's name, the file's path or the key), its tunnel-client
  version, and the reason when it is not healthy;
- the other tunnel-clients running on this computer that the manager found but did not register: shown, never adopted
  from here;
- the last actions taken from here.

## Doing something

Start, stop and restart appear only when all of these hold:

1. MCP Tunnel Manager **manages** the tunnel (watched and adopted ones stay read-only here);
2. you ticked **« may be started and stopped here »** on its card (none by default);
3. the manager says it may (`can_stop`, `can_restart`) and, for start, no instance already serves it (one instance only);
4. you type the tunnel's name back in the confirmation.

Agent Manager then runs `mcp-tunnel-manager start|stop|restart NAME --yes`. If the manager refuses (another client
already serves the tunnel, for one), its answer is shown and nothing else is tried. Each action and refusal goes to
`audit/tunnels.jsonl` in Agent Manager's data folder (names and results only), besides the manager's own audit.

## How the manager is found

No path with a version in it is written anywhere. In order: the program you choose on the page; the
`AGMGD_TUNNEL_MANAGER` environment variable; `mcp-tunnel-manager` on the PATH; a connected repository named
`mcp-tunnel-manager` (its `.venv/bin/mcp-tunnel-manager`). The file must be yours and executable, and not writable by
other users. The manager itself finds tunnel-client (its own rules: `MCP_TUNNEL_MANAGER_CLIENT`, the PATH, …).

## What it reads

`list --json`, `external --json` and `status NAME --json`, the shapes the manager's code and tests fix today (no
versioned schema yet). Note: even these commands create or update the manager's own state folder (its log and its
database), as they do from a terminal. Tests and captures use a stand-in (`tools/showcase/fake_tunnel_manager.py`,
fictional tunnels) and never the real manager.

## Not here

No MCP tool and no client route reach tunnels: only you, in the app (and the owner's local API). The module
(`app/modules/tunnels/`: a service and a panel) needs only an object that calls the engine, so it can be reused later;
today it is part of Agent Manager only.
