# Loop 056 — Governed terminal sessions for clients from outside · agent-manager-gd

> Mission rendered by loop0 · 2026-12-05 · saved as `docs/loops/loop-056-mission.md` (this project keeps its loop files in `docs/loops/`)
> Project: `agent-manager-gd` · Loop: `loop-056` · Repository: existing — inspect before changing · Size: large
> Go: given in the owner's mandate itself (« Owner explicitly authorizes immediate Claude Code DEVELOPMENT SESSION … No merge to main/deploy without separate explicit approval »).

## Objective
A client from outside (ChatGPT through OpenAI's tunnel) that the owner explicitly allows can open a governed terminal session in an owner-approved repository, run only the programs the owner allowlisted (for one, MCP Tunnel Manager's TUI), read its screen, press keys in it, and stop it; with no such permission nothing runs, and no blanket shell is ever offered.

## Context
- Agents inside Agent Manager can already start `shell` sessions (sessions.TOOLS, the agent MCP face's start_session enum claude|codex|shell); Online cloud machines run `shell` sessions; the owner opens shells from the app. These are unrestricted login shells.
- The client MCP face (Loop 50) refuses shells on purpose: sessions.client_start 'never a shell', lend 'never a shell', client_text refuses '!' lines (engine/sessions.py).
- Loop 55 (trust) lives on am/agent-manager-gd-loop-55-trusted-workspa (ef8318f), not in main; it touches sessions.py, api.py, mcp_agents.py and main.gd: this loop keeps its own logic in a new module to ease the merge.
- MCP Tunnel Manager is a Textual TUI (mcp-tunnel-manager, .venv/bin/mcp-tunnel-manager in its repository).

## Request (user’s words)
> NATIVE TERMINAL / OPERATIONAL SHELL SESSIONS […] The user explicitly tried to ask ChatGPT to start a Terminal-only session in Agent Manager, launch their local MCP Tunnel Manager TUI, and inspect the screen WITHOUT using Claude Code or Codex. Existing MCP start_session exposes tool claude|codex ONLY. […] Need add a SAFE native terminal option exposed to the client MCP if owner authorizes it, plus read screen, send commands and stop/resume as appropriate. […] EXPLICIT SECURITY: native shell access is more privileged than coding agent instruction. Default disabled for external MCP clients; require explicit per-client terminal permission and owner-approved repo/workdir; no command execution absent that permission. […] Avoid offering blanket unrestricted shell by accident. […] Keep existing Claude/Codex paths unchanged, with full regression tests. […] Do NOT claim this allows arbitrary host shell if restricted.

## The promise — mandatory
- Default deny: no client can run anything in a terminal unless the owner both ticked « opens terminals » in its card and allowlisted programs and repositories in the terminal policy.
- No shell in between: a command is one program and its arguments, run directly (no pipes, redirections, substitution, chaining, globbing); the program must be on the owner's allowlist, pinned to its absolute path.
- Confinement: the working folder and every path argument stay inside the approved repository after resolving links; secret-looking files are refused as arguments.
- Isolation: a client acts only on terminal sessions it started; never on the owner's shells, agent sessions or another client's terminal; terminals are never lent.
- Every command, accepted or refused, is audited (who, what, where, result) and shown to the owner in the session's own terminal.
- Bounded and masked output: what a client reads is the screen, at most 200 lines, secrets masked as for every client read.
- Claude Code / Codex paths and the agents' own shell sessions are unchanged; the full suite stays green.

## Decisions (ADR)
### Proposed — recommendations, not confirmed by the owner
- **What runs a client's command:** a runner in the tmux pane (`engine/terminal_runner.py`) that receives commands from the engine through a private spool folder (0700) and runs each program directly on the pane's TTY as the foreground process group; never bash. Policy on shell text is unsound (quoting, expansions, aliases); a direct exec makes metacharacters inert and keeps a real TTY for curses/Textual. *Rejected:* send-keys into a login shell after a text filter (bypassable); respawn-pane per command (the pane dies between commands, the state looks ended).
- **Permission model:** owner terminal policy (programs, read-only basics on/off, repositories) + per-client profile key `terminal` (false by default). Same shape as Loop 53 provisioning; two locks, both explicit.
- **Tool name:** new tool `terminal` (label « Terminal (governed) »), separate from `shell`. `shell` stays the owner's and agents' unrestricted login shell; mixing them would widen it by accident.
- **MCP surface:** `start_terminal`, `terminal_run`, `terminal_keys`, `terminal_status` for drive clients; `read_screen`, `stop_session`, `wait_for_session` reused. `start_session` keeps its claude|codex enum and meaning.
### Assumed
- **Loop number:** Loop 56 (Loop 55 exists on its branch; no branch or commit named Loop 56).

## Scope
- engine/terminal.py: policy store, command parsing and checks, audit log, spool to the runner; engine/terminal_runner.py: the pane's runner (foreground process group, timeout, clean environment, exit status).
- Sessions: tool terminal (create, activity idle/working, interrupt = Ctrl-C, stop, restart), client checks; send_to_session refused on a terminal; never lent.
- API: owner-only /terminal-policy; client routes /client/terminals…; mcp_agents client tools start_terminal, terminal_run, terminal_keys, terminal_status; my_profile.terminal.
- App: client card « opens terminals » checkbox with confirmation; Repos page band « Terminals for clients » (programs, basics, repositories); session label.
- Tests: unauthorized clients, injection, traversal and links, secrets, isolation, failure, timeout, masking, status, a curses fixture, read-only commands, Claude/Codex regression.
- Docs: mission/ADR, docs/MCP.md, SECURITY.md (threat model), CHANGELOG, E2E plan, website card, report; a demo of MCP Tunnel Manager's TUI in an isolated test engine (temporary HOME).

## Out of scope
- Terminals on cloud machines (Online/sandboxes): they already run root shells under the owner's machine rules; not a client surface.
- Lending an owner's shell to a client: refusing it entirely is the safer default and keeps the promise.
- Merging into main, pushing main, deploying, a release: separate owner approval.
- Touching production tunnels, OpenAI credentials, the running engine or MCP Test Server: owner's explicit refusals; the demo runs in an isolated engine.

## Loop contract
This project has no `LOOP.md`; the steps are followed anyway: Mission → Discover → Plan → Build → Validate → Document → Report.

## Acceptance criteria
- [ ] Experience: with the permission off, my_profile says terminal: off and why; start_terminal answers a clear refusal naming what the owner must tick.
- [ ] Experience: after the owner allows MCP Tunnel Manager, ChatGPT calls start_terminal, terminal_run mcp-tunnel-manager, read_screen, and sees the dashboard as text; terminal_keys q quits it.
- [ ] Experience: a refused command says which rule refused it in one sentence (not on the allowlist, a pipe, a path outside the repository, a secret file).
- [ ] Experience: the owner sees the terminal session in the session list with its own label, the client that started it, and each command in its terminal header.
- [ ] With the client permission or the policy off, no terminal starts and no command runs (automated).
- [ ] Pipes, redirections, substitution, chaining, newlines, a program off the allowlist, a path outside the repository or through a link, and secret files are refused, each with its rule (automated).
- [ ] A client cannot run, press keys, or stop another client's terminal or an owner shell (automated).
- [ ] A command that fails reports its exit status; a command past its timeout is killed and says so (automated).
- [ ] A curses program renders and takes keys through terminal_keys (automated); MCP Tunnel Manager's real TUI renders in an isolated engine and quits with q (demo, transcript in the report).
- [ ] Every command is in the audit log and in the pane header (automated).
- [ ] Full Python suite green; Claude/Codex client tests unchanged and passing.
- [ ] Docs and the owner's enable steps written; branch pushed, main untouched.
- [ ] Real use: the product used the way its user will use it, with transcripts in the report; what is handed to the owner is tried as written; what cannot run here is `not_run`, carried over and named.
- [ ] This mission is saved as `docs/loops/loop-056-mission.md` and the report as `docs/loops/loop-056-report.json`.

## Risks and unknowns
- An allowlisted program's own features are the program's: an editor or pager with a shell escape would give a shell. The policy says so; the owner allowlists programs, not commands.
- Path checks are done before exec: a link swapped in between (TOCTOU) is not caught; options with glued paths (-fPATH) are only partly checked.
- Masking is best effort.
- The child environment is cleaned, but HOME is the real one: a program reads the owner's own config, as when the owner runs it.

## Honest reporting
A test is `passed` only if it ran and was seen passing; anything not executed is `not_run`. Only the owner accepts a loop.
