# Changelog

Agent Manager GD is built in short loops. Each one ships something you can use, with its tests and screenshots.
Newest first.

## Unreleased: alpha

### Sessions back after a crash, one call each (Loop 64, on its branch)
- When WSL or tmux dies, a client you allow (Lifecycle on its card, off by default) can bring a session back with
  `resume_session`: the same session, folder, branch, worktree and profile, on its own Claude Code or Codex conversation.
  `check_only` says first whether it would work, and changes nothing.
- It never pretends: without the agent's own log of the conversation it refuses and says why. A new conversation that
  reads the Second Brain and git is a separate choice, asked for by name, and it is told that it is new.
- A start that fails is undone; a session that runs is never touched; two starts at once open one terminal, in the app
  as well.
- [docs/RECOVERY.md](docs/RECOVERY.md): what to do after a crash.

### What is running, and updating without losing a session (Loop 63)
- The setup page (**WSL** in the top bar; **Computer** on Linux) › **What is running**: the app, the engine and the MCP servers, each as it measured itself when it started
  (source or export, version, commit, and « same as commit » only when the files it loaded are exactly that commit's).
  « unknown » when it was not measured; a band when the app and the engine run different commits. The engine's
  `/health` carries its build; release builds carry `BUILD.json`, and `tools/release.sh` checks it.
- `tools/update_check.py`: before and after an update, it lists the tmux sessions with their panes and pids, the
  engine, every MCP server and where it hangs, the tunnels' health; plans the restart with the real pids or refuses when
  it is ambiguous; `--compare` says what survived. It reads only and has no « apply ».
- [docs/UPDATE.md](docs/UPDATE.md): the exact way to update the app and the engine on Windows with WSL, keep every
  session and tunnel, check, and go back. An engine restart that keeps every session and pane is tested on an isolated
  engine, socket and data folder.

### New cloud machines go where Fly.io moves a closing region (2026-12-22)
- Fly.io keeps six regions and closes eleven, Toronto among them: a volume asked in Toronto was refused with
  « region yyz not found », so no Online machine could be made any more. New machines and their volumes now go
  straight to the region Fly.io moves a closing one to (Toronto → Ashburn, `iad`); nothing to click. ☁ Cloud
  shows the region really used, and the line under the sizes says why. Machines that exist keep their region.
- The default region is Ashburn (`iad`). « Rebuild » keeps the region in use: it used to put Toronto back.
- When Fly.io refuses a region this table does not know yet, the message says so and how to choose another.
- Not done here: a region chooser in the interface, and moving the machines that are still in a closing region.

### Session Explorer: supervision, only what is known (Loop 62)
- Each session's activity as a colour and a shape; its model, its loop and its MCP servers when known, « — » when not
  (MCP health: « not reported »). Alerts are a thin edge and a word, never a popup or a sound; ◌ stills the motion.

### Session Explorer: search, filters, sort, favourites, archives (Loop 61)
- Search every word, filters with counts, four sorts, favourites (★ or F), closed sessions apart at the bottom with
  Restore. Everything is remembered in the app's settings on this computer; nothing is written to the engine.

### Session Explorer: a dense left panel by repository (Loop 60)
- Groups | Explorer above the list: the Explorer groups sessions by repository (folding), in standard, compact or
  ultra-compact rows, drawn so fifty or five hundred cost the same. The left column can be resized (drag its edge).

### ⇄ Tunnels: MCP Tunnel Manager inside Agent Manager (Loop 59)
- A new page shows the tunnels MCP Tunnel Manager knows: health, port, what each serves, who runs it, where its key
  lives (by kind only), errors; the other tunnel-clients running here are shown, never adopted.
- Start, stop and restart only for a managed tunnel you tick, the name typed back; the manager's own command does it,
  with its refusals (one instance only) and its audit, plus Agent Manager's `audit/tunnels.jsonl`.
- The manager is found without any versioned path (your choice, a variable, the PATH, a connected repository).
  No MCP tool reaches tunnels. See docs/TUNNELS.md.

### Credentials by name, configured or verified (Loop 58)
- A client's card lists your vault's secrets by name: tick the ones it may give its sessions (none by default).
  `start_session` with `secrets` gives them by name; the value goes from your vault to the session at its start,
  never through MCP.
- `session_credentials`: each credential of a session, configured or verified (its Second Brain key, each secret,
  its repository's own SSH key, Remote Control, document, loop0); a secret changed in Keys since its start says
  `stale`. `rotate_brain_key`: a new Brain key for a stopped session, the old one revoked at once.
- Restoring a closed session answers with what it came back with (a new Brain key, configured).

### Sessions' lifecycle: close, restore, clean up, never delete (Loop 57)
- **History › Clean up**: how idle your sessions really are (a chart by days, closable and protected), a plan that
  changes nothing (what it would close, what it leaves and why), then « Close N sessions… ». Closing = stop + History:
  nothing is deleted, Restore brings a session back (with a new Second Brain key).
- Protected, never closed by a cleanup or a client: busy sessions, sessions running under it, services (tunnels,
  Second Brain…), Remote Control unless included, uncommitted, unpushed or unmerged work, cloud machines, loans, and
  the sessions you pin with **Keep** (the session's menu).
- A client you allow (its card: « closes its sessions » or « closes its and yours ») gets `close_session`,
  `restore_session`, `cleanup_plan` and `cleanup_apply`, and `list_sessions` filters (state, activity, idle, age)
  with each session's real last activity and protections. `stop_session` on an ended session now says
  `already_stopped` instead of an error. Every decision in `audit/lifecycle.jsonl`.

### Loops 55 and 56 together, and git that runs none of the repository's programs (Loop 56a)
- Loops 55 and 56 now live on one branch from main, both whole.
- The diff review, a worktree's status, finishing a session, Repos and the trust check run git with the repository's
  fsmonitor, hooks, filters, external diff, textconv and pager turned off, and without inherited `GIT_*` variables:
  an agent that writes its repository's config can no longer make the app run a program. Finishing with a merge is
  refused, with the reason, when the config names a merge, filter or diff driver.
- Claude Code's trust: a folder that only points at a ticked repository with a `.git` file is refused; a real
  worktree (listed by the repository) is still covered.

### Governed terminals for clients you allow (Loop 56)
- A client whose card says « opens terminals » (off by default) can open a **governed terminal** in a repository you
  opened to terminals, run the programs you allowlisted (MCP Tunnel Manager's dashboard, for one), read its screen,
  press keys in it and stop it, without Claude Code or Codex: `start_terminal`, `terminal_run`, `terminal_keys`,
  `terminal_status`, with `read_screen`, `wait_for_session` and `stop_session`.
- It is not a shell: one program per command, run directly by a runner in the terminal (no pipes, redirections,
  substitution, chaining, wildcards); paths stay inside the repository, links followed; secret files refused; the
  environment rebuilt without tokens or keys; time limits; every command printed in the terminal and logged.
- Repos › Terminals for clients: the programs (a shell or an interpreter is always refused), the read-only basics
  (`ls`, `cat`, `git status`/`log`/`diff`…), the repositories. Sessions show « Terminal (governed) ».
- Agents' own shells, Claude Code and Codex sessions are unchanged; agents cannot make a governed terminal.

### Claude Code's trust question, answered by your policy or shown as such (Loop 55)
- A new session no longer looks active while Claude Code asks « Yes, I trust this folder »: it says « asks to trust
  its folder » (`awaiting_trust` in `list_sessions`, `session_status` and `wait_for_session`), and the app shows
  « Trust this folder », which answers that question only, for that session's folder, after reading it on the screen.
  (Enter alone would answer « No, exit »: Claude Code 2.1.337's default.)
- Repos › Claude Code's trust (off by default): tick the connected repositories Claude Code may trust without asking,
  and optionally « repositories provisioned for a client too ». Before a Claude Code session starts in one (its
  folder, a subfolder or a worktree), Agent Manager checks the repository's main checkout (no link on its path, its
  own `.git` folder, owned by you, not a home or a root) and sets that one key in Claude Code's own file
  (`projects["<repository root>"].hasTrustDialogAccepted`, the method Claude Code's documentation gives), nothing
  else in the file changed. Every decision is written to `audit/workspace-trust.jsonl`. Never
  `--dangerously-skip-permissions`: levels and permissions are unchanged.

### Practical docs for driving Agent Manager from outside (Loop 54)
- Two new How-to guides, with screenshots of the real app: « Let ChatGPT start a session with everything on » (what
  its sessions start with, `require`, what was asked, applied and verified) and « Let ChatGPT make a new project »
  (where it may make one, the permission on its card, plan first, resuming, undoing by hand). The ChatGPT guide says
  what to do when ChatGPT shows four tools, or misses one after an update.
- New in `docs/`: [MCP.md](docs/MCP.md) (the 16 tools of a client at « Drives » and the 17 of an agent, with their
  parameters, real examples, and who may do what), [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) (restarting the
  engine without touching tmux, a tunnel or a ChatGPT tool list older than the code, reconnecting),
  [ARCHITECTURE.md](docs/ARCHITECTURE.md) (the Second Brain and loop0 as companions, never requirements) and
  [E2E-VALIDATION.md](docs/E2E-VALIDATION.md) (the plan for the real end-to-end test, results kept apart: real,
  observed, automated, not run).
- The Docs: MCP examples, troubleshooting the engine and the tunnel, « What is verified, and what is not yet ». The
  home page: one line under « Connect other tools » with links, and its MCP drawing says 17 tools, not 6.
- README (fifteen How-to guides; it said twelve), SECURITY.md (clients from outside, what Agent Manager cannot see)
  and docs/REPOSITORIES.md follow.

### New projects, provisioned by a client you allow (Loop 53)
- A client whose card says « provisions repositories » (off by default) makes a new project through MCP:
  `provision_plan` checks everything and changes nothing; `provision_repo` creates the GitHub repository (private
  unless your policy allows public and it asks), makes its folder in one of your root folders, connects it with its
  own key, adds only the public key as its deploy key, checks GitHub's host key against what GitHub publishes, clones
  it (an empty repository has no branch yet, and that is said), checks it, and ticks it for that client.
- Repos › Provisioning by clients: the root folders (none: off), public allowed or not, deploy keys that write or not.
- Each step is recorded: a provisioning that stopped says where and why, and is taken up again by calling it again.
  Nothing existing is taken over, written over or deleted. The private key and gh's token never appear.

### What a session starts with, required and verified (Loop 52)
- `start_session` (agents and clients) names its launch options as New session does: `remote` (Remote Control),
  `brain` (the Second Brain's MCP server), `document` (files its journal in the Brain) and the new `loop0` (⌁ MCP's
  server named loop0). `require` lists those that must really be on: the session starts with each, or is not started
  at all, and the error says why. Without it, nothing changes.
- `session_status` says what a launch asked for, what the session really got, the differences, and each connection:
  verified (the Brain answered its key; it filed an item), unverified (Remote Control and MCP servers: not visible
  from Agent Manager), failed or off. Never a key. A client reads this for its own sessions only.
- `my_profile` gives a client its `launch_options`: each option's default and whether it may turn it on.

### Sessions under control: what they start with, stopping, lending, filing in the Brain (Loop 51)
- What a session starts with is said out loud. A client from outside has a launch profile in its card: level (at most
  its cap), Second Brain, documenting, Remote Control, and the MCP servers and experts it may give its sessions. A call
  may narrow it, never widen it, and `start_session` answers with what the session really got. New clients start with
  Remote Control and documenting on; a client made before keeps what it had until you click « Use the new defaults ».
  An agent's child documents itself when its parent does, and may get MCP servers its parent has.
- `stop_session`, for agents (the sessions they started and theirs) and clients (the same): interrupt, or stop with a
  reason. Nothing is deleted: what it was doing is kept, its conversation and Second Brain key stay, its header says who
  stopped it, when and why, and resume brings it back. A session with sessions still running under it is not stopped
  unless asked to cascade. Your own Stop keeps the same record.
- Lend a session you already have to a client (« Lend a session… » in its card): it takes it (`attach_session`) and
  writes to it in words, in the same terminal and conversation, at the same level; its parent agent waits meanwhile.
  « Take back » ends it at once.
- Second Brain keys say where their session comes from (« ChatGPT › Work #ab12cd »). Keys › Second Brain keys:
  « Documenting sessions file their journals and notes without waiting for you », off by default: new items only,
  never a change or a deletion; off again, taken back from every key.
- An archived session holds no Second Brain key: archiving revokes it in the Brain (sessions archived before get theirs
  revoked within ten minutes), and Resume gives it a new one, documenting as before.

### ChatGPT drives Agent Manager, through OpenAI's tunnel (Loop 50)
- Clients from outside, in ◐ › Connect other tools: make one (ChatGPT), choose what it may do, copy the command for
  OpenAI's tunnel (`tunnel-client`). No port is opened. The Second Brain's model: its own key, a level the engine
  checks on every call, removed in one click.
- « Reads »: sessions, their state and their screens, with secrets masked. « Drives »: also starts Claude Code or
  Codex sessions of its own, only in the repositories you tick, at most the level you choose (edits by default), and
  writes only to those, in words (no slash command, no « ! » line, no control keys). Never a shell, a cloud machine
  or a port.
- No agent can read a client's key.

### Experts that bring their MCP servers (Loop 49c)
- An expert can start with MCP servers from ⌁ MCP, ticked in its editor and shown as chips on its card; launched, the
  session has them ticked. An expert whose server is gone says so and waits.
- Add the Loop 0 expert, offered when a server named loop0 is in ⌁ MCP: an expert made of that server rather than
  skills.

### MCP servers on cloud machines (Loop 49b)
- A session on a cloud machine gets the MCP servers ticked for it, and those for every agent session, when they are
  on the internet; each session of the machine has its own. A server on this computer stays behind, and New session
  says so.

### Your MCP servers (Loop 49a)
- ⌁ MCP, in the top bar: add an MCP server once, by its address (HTTPS) or by the command that starts it, and Test it
  to see whether it answers, its tools and prompts, and how fast. Each one is a drawn card.
- New session has a box per server and a First message: tick loop0, write `/mcp__loop0__start "my idea"`, and the
  agent starts with the server connected and on its prompt. A server can also go to every agent session.
- A slash command as the first message is typed once Claude Code is ready: on its command line, it came too early and
  Claude Code answered « Unknown command ».

### Agents can bring back a session that has ended
- A new tool in Agent Manager's MCP server, `restart_session`, starts again a session that has ended or is gone (any
  session, yours too), on its own conversation so nothing is lost, or a fresh one. You keep control: a session that
  runs is never stopped nor restarted by an agent, an archived one stays archived, only a session of Agent Manager can
  ask, and the session's header says which session brought it back, and when.

### Fix: new cloud machines run the image last built
- Every build of the image was pushed under the same label (v1), and new machines kept getting the very first one
  (seen on a machine made after a rebuild: the image of Loop 12, without the door). Each build now has its own label
  and new machines run the latest. An image built before this fix shows as outdated in ☁ Cloud: rebuild it once.

### Fix: binding a machine's port when its door had stopped
- A machine made after the image's rebuild could say « this machine's image has no door » when its port was bound to
  its public URL: the door (port 8443) was in the image but not running. Binding now starts it again; « no door » is
  said only when the image really lacks it, and a door that will not stay up says why (its log on the machine,
  `/var/log/agmgd_door.log`, written from the next image rebuild on).

### Fix: the session list follows at once (closed sessions leave, new ones appear)
- The list took 7 to 15 seconds to answer with sessions on connected repositories: to show each one's repository
  name, the engine read its folder with two git commands, every 2 seconds. A closed session stayed long after, a new
  one did not seem to appear (the app gives up after 10 s). The name is now read without git: the list answers in
  about 0.05 s (measured on the owner's 9 sessions, 16.7 s before).

### Fix: a session opens without the « pop »
- Opening a session no longer makes its terminal jump: it took three sizes (where it started, 0×0 in its frame not
  laid out yet, which tmux saw as 2 columns, then its own), and changed size at each switch between sessions, so tmux
  and the agent drew everything again. Now it starts and waits at the size of its frame: measured on the private
  display, one size when opened, none when switching back and forth (nine before, for three round trips).

### The session list answers clicks and keeps up
- Fix: a click on a session in the list could be lost: a session whose card changed (an agent at work changes it
  every refresh) had its card replaced between the press and the release of the click, so nothing happened. Its card
  is now drawn again in place. Measured: 5 clicks out of 5 taken during a refresh (before: 0 out of 5).
- Fix: the list asked the engine again every 2 seconds even when the last answer had not come; slow answers piled up
  and an older one could draw the list as it was before. Now one question at a time: 11 refreshes asked at once
  answered in 108 ms (before: 999 ms).
- The engine reads each session's git branch aside when it is old, instead of one after the other in the list's
  answer (up to about a second every 15 s with 11 sessions on /mnt/c).

### Persistent or sandbox, chosen at the making (after Loop 48)
- A new machine's form (☁ Cloud, step 2) asks for its disk: **Sandbox** (it starts again from the image after a
  pause, the default) or **Persistent** (its whole disk is kept across pauses, with Fly.io's root disk persistence).
  The card says which one it is; an agent's `create_machine` takes `persistent`.

### One Cloud page, a public URL per machine (Loop 48)
- **☁ Cloud** replaces the two pages ☁ Sandboxes and ⬡ Online: every cloud machine (ours, on Fly.io) on one page,
  its line showing its gate and **PUBLIC → :port** when a port of it is public. A tile counts the public URLs.
- **Bind to a public URL**, beside **Bring it to my localhost** on each port of a machine (and **Bind a port to the
  public URL…** on its card): on your confirmation, `https://<its app>.fly.dev` reaches that port over HTTPS, live,
  without restarting the machine. Another port moves it; **Unbind** gives the addresses back. One per machine.
- Every machine made now has its own Fly.io app and a door (port 8443) in our image: rebuild the image (☁ Cloud,
  step 1) for it. The service it reaches may listen on `127.0.0.1`. Sandboxes made before stay private; Online
  machines made before keep their door toward their own port.
- **+ A machine with a name, a volume, a repository…** (☁ Cloud, step 2) takes the Online form: the name and the
  volume are optional now (no volume: a sandbox in its own app).
- Agents: `expose_machine` takes the `port` to bind; `create_machine` no longer needs a name.
- Said now, found in the live test: a paused machine that starts again has its image's disk again (only a volume,
  `/data`, is kept). The Docs and the Stop button say so; Fly.io's setting to keep the whole disk is not used yet.

### Small fixes (after Loop 47)
- Fix: **Remove and forget**, **Archive**, **Stop** and **Restart** no longer do nothing silently when Agent Manager
  refuses: the reason is said. A session that holds a cloud machine opens that machine's line (Online or Sandboxes),
  to destroy the machine first.
- The **⬡ Online** form has a **size** (the same sizes as the sandboxes, with their price), the smallest chosen first.
  Before, it took the sandboxes' default size without showing it.

### Online, one service per line (Loop 47)
- The ⬡ Online page scales: tiles for the whole (public, private, running, today), then one line per service with
  its gate, address, port, size, sessions, start script and cost; a click unfolds its door and its card. The form to
  make one folds away behind **+ New Online machine**.

### Agents ask for cloud machines, you decide (Loop 46)
- New on Agent Manager's MCP server: `list_machines`, `create_machine`, `machine_status`, `stop_machine`,
  `start_machine`, `destroy_machine`, `expose_machine`, `unexpose_machine`. An agent (loop0, for instance) can get a
  private cloud sandbox (ours, on Fly.io) or an Online machine, start sessions there and drive them like any session.
- Creating, destroying and exposing are **requests**: they show in **They wait for you** with **Approve…** and
  **Refuse**, saying exactly what and what it costs; nothing happens before you approve.
- An agent acts only on its own machines, at most two per root session; its sessions in a machine never get more than
  its own level, and only read on an exposed machine; it passes only secrets it holds.
- **Cloud machines without asking**, in an agent's Permissions: for when you drive it from afar. Its requests are done
  at once (the limits stay), and kept with who allowed them.

### Experts remember, and work everywhere (Loop 45)
- An expert's **memory** is in the Second Brain: launched with it, an expert reads what it learned on other projects
  (« Expert · its title ») and proposes each lesson that will serve its trade again. Its card counts its lessons.
- Experts **in the cloud**: launch one in a new cloud sandbox, or choose one for an Online machine's first session;
  its skills and role are sent to the machine.
- **For agents**: `list_experts` and `start_session` with `expert` on Agent Manager's MCP server; the orchestrator is
  told to use them. An agent never gets a secret by launching an expert.

### Experts (Loop 44)
- New: **✦ Experts** in the top bar. An expert knows a trade (frontend, documents, an API) and works on any project:
  a short role, skills of the open Agent Skills format, the secrets it needs, a tool by default.
- **Skills**: Anthropic's public skills added in one click, pinned to a commit; a card per skill with its licence and
  its scripts; updates shown skill by skill and applied on your OK. **Import a folder…** (your own skills) and
  **Add a git source…** (any public repository of skills).
- **Experts**: three starters made of Anthropic's skills (Frontend, Documents, MCP builder), or your own; **▶ Launch**
  in a repository or a folder, with Claude Code or Codex: the same expert, each tool getting it its own way.
- No repository is needed: experts work in Agent Manager's data folder. They can also live in a repository of yours
  (for instance a private `agent-experts`), versioned with `sources.lock`.

### Online machines, ready for a real service (Loop 43)
- New: the Online form takes a **repository** (cloned on the volume with its own key) and **secrets** from
  Keys › Secrets.
- A service **comes back by itself**: the agent writes `/data/start.sh`, run at every start with the machine's
  secrets (log in `/data/start.log`); Fly.io starts the machine again if it stops. The card shows whether the start
  script is there and the log's last lines. Rebuild the image once (☁ Sandboxes) for this.
- An agent on an Online machine is told how to build for it: its port on `0.0.0.0`, the rest on `127.0.0.1`, what
  lasts on `/data`, test on the owner's localhost first, never expose it itself.
- Changed: Keys › Secrets can now go to cloud sandboxes and Online machines (root-only file there; every session on
  the machine can read them).
- Fix (found by a live test on Fly.io): the first session of a new cloud machine now has the machine's secrets in its
  environment, and a first session whose terminal was gone in the machine comes back with its tool and its secrets
  instead of a bare shell.

### GitHub's CLI under Repos (Loop 42)
- New: a **GitHub CLI** band at the top of ⎇ Repos: your `gh`, its version, the account, the token's scopes, and
  where gh keeps its token (in orange when it is a plain file every program can read). **Log in with gh…** and
  **Log out…** open a terminal with the command; you answer there.
- **Add it with gh** on a GitHub repository's line adds its deploy key in one click (write access by default), checks
  it, and reads back from GitHub whether it may push.
- **+ New repository on GitHub**: private unless you choose Public, connected here with its own key, its deploy key
  added. Agent Manager never reads gh's token and never changes an existing repository's visibility.

### Online machines, for a service on the internet (Loop 41)
- New: **⬡ Online** in the top bar. An Online machine is a Fly.io machine for a website or an API, with its own app
  and address, a volume on `/data`, and one door: port 443 (HTTPS, Fly.io's certificate) toward the port its service
  listens on. Everything else in it stays on `127.0.0.1`. It is made private.
- **Expose to the internet…** (confirmed) gives it free public addresses, so `https://<its app>.fly.dev` reaches the
  service; **Close to the internet** gives them back. The door is drawn on its card, lit when public.
- Managed like a sandbox (terminal, sessions, tunnel and ports, Stop, Destroy), but never paused by the budget, and
  never listed among the sandboxes. Sessions on it show ⬡ instead of ☁.

### Several sessions on one cloud sandbox (Loop 40)
- New: a sandbox's card lists **Sessions on this machine**, and **+ Claude Code**, **+ Codex** or **+ Shell** opens one
  more on the same Fly.io machine, with no new machine. Each has its own terminal there and its own connection; an
  agent added to a sandbox with a repository works in its own git worktree, on its own branch. Up to 8 per machine.
- An added session can be archived or removed; the one that made the sandbox stays until the sandbox is destroyed,
  which closes every session on it. The pause after idle time now looks at all the sessions of a cloud sandbox.
- For agents: `start_session` on Agent Manager's MCP server takes a `sandbox` (a cloud sandbox's id), to add a session there (an agent never
  makes a machine).

## 0.39.1-alpha · 2026-11-13

Download for Windows: `AgentManagerGD-0.39.1-alpha-win64.zip` on the
[Releases page](https://github.com/sonixz/agent-manager-gd/releases). It holds everything below this line.

### Lighter on the processor
- Fix: the app kept about two cores busy on Windows. The main cause: each call to the engine went through Godot's
  HTTPRequest in thread mode, whose thread loops with a one-microsecond pause while it waits for the answer, so every
  call in flight held a whole core, and the app asks the engine several things every 2 seconds. Each call now runs in
  a thread that sleeps while it waits: about ten times less processor per call, and three times faster (7 ms instead
  of 24 for a call on this computer, measured).
- The app also draws only what changes (Godot's low-processor mode, the one its own editor uses), and the small
  animations of Repos and Sandboxes draw 30 times a second, only while they are seen. Terminals still draw as soon as
  text arrives.

### Keys, step by step
- New: a **⚷ Keys** button in the top bar, between WSL and Sandboxes.
- The Keys page is now three numbered steps, each needed only for what it opens: **1 · Voice dictation** (the OpenAI
  key, what F8 does with it, where to get one, what it costs), **2 · Cloud sandboxes** (the Fly.io token, the
  Anthropic key for Claude Code inside a sandbox), **3 · Your projects' secrets, with dotenvx** (how dotenvx keeps a
  `.env` encrypted, why its private key belongs in the vault rather than in a file of WSL, and what the vault does
  not do). A step's disc fills with a ✓ when its key is there; a dashed disc is a step you can skip.

## 0.39.0-alpha · 2026-11-13 · the first public pre-release

Download for Windows: `AgentManagerGD-0.39.0-alpha-win64.zip` on the
[Releases page](https://github.com/sonixz/agent-manager-gd/releases). It holds everything below this line.

### Secrets for your projects, given session by session · Loop 39
- New: **Keys › Secrets**. Keep the keys of your projects (an ElevenLabs key, a GitHub token, a dotenvx private key)
  under a name like `ELEVENLABS_API_KEY`, encrypted for your Windows user, never shown again. Each goes only to the
  sessions you give it to: tick it in **New session**, or **Give to a session…** on its card. The session's program
  gets it in its environment when it starts; the other sessions do not, and it is written in no file.
- Each secret is drawn as a card: a padlock (closed when Windows encrypts it), a chip per session that holds it, and
  fourteen bars for how often it was handed over. **Take back from…**, **Replace**, **Delete…**.
- With dotenvx: put the project's private key in the vault as `DOTENV_PRIVATE_KEY` and give it to the session;
  `dotenvx run --` works as it is.
- Said plainly: an agent can read a secret it is given. The vault keeps a key from being everywhere in WSL; it is not
  a wall between agents.

### Website: « Your agent lab », a new home page
- The home page opens on a 48-second film of the real apps, muted and in a loop, with a **Sound** button that plays
  it from the start with its English narration: the control room, an approval from the list, WSL, repositories,
  cloud sandboxes and their tunnel, your own keys, then Agent Manager with **Second Brain GD**: a real Claude Code
  session proposes a decision, the Brain shows it waiting for your approval, its archivist files it in a project.
  Filmed on private virtual displays with demonstration data; Fly.io and the sandboxes are stand-ins there, nothing
  was deployed. How it is made and remade: `video-production/README.md`.
- « Bring your own keys » up front: your agents' own logins, your keys for the voice, the cloud and your projects.
- Then one section per feature, with new screenshots: launching an agent ready to work (a connected repository and its
  key, its own branch, its rights, the Second Brain, a secret), the views and themes to try in place, the control
  room, continuity, the Second Brain, the built-in MCP server and the orchestrator built on it, repositories, the
  machine and WSL, cloud sandboxes and their tunnel, voice, and keys, secrets and safety (Keys › Secrets, Loop 39).
- On the pictures: numbered points with a card per point beside the picture, joined by a line (launching a session,
  approving from the list); five pictures zoom inside their frame towards a detail and come back, with a button to
  switch by hand. The MCP server is drawn as a map played step by step beside its calls, with a card per tool.
- One header on the home page, How-to and Docs. A bar follows you down the home page.
- The loops: a dot per loop on a line, a filter by theme, a search, the latest six and « Show all »: it holds any
  number of loops.
- README: the film's poster, linked to the website where it plays with sound.
- A « Compare » band: « Others » on one row, Agent Manager GD going further on the next (Godot, themes, built-in MCP,
  Second Brain, cloud sandbox management, BYOK); no product named, no score kept.
- The hero no longer shows its four figures nor the filming note; the footer says « part of the GD Project », with a
  link, on the three pages.
- Docs › Install: « Download the source (zip) » beside the clone, under « Linux, from the source ».

### Sandboxes: the inventory, always · Loop 38 (first steps)
- **Bring it to my localhost** no longer takes a port a Windows program already holds (the engine runs in WSL and
  could not see it: the browser landed on the Windows program). It reads Windows' listeners, read only, and takes
  the next free number; the port's line then says why, in orange: « 8000 is held by a Windows program, so 8001 »
  (or « taken on this computer »).
- Fixed: a cloud sandbox listed no port at all, so no **Bring it to my localhost**: its image has no `ss`. The
  ports are now read from the kernel's own list. Tried on a real Fly.io sandbox: a web server on 8000 reached from
  Windows.
- New, on a running sandbox: **Tunnel and ports**. **Connect** opens one lasting SSH connection to the sandbox,
  apart from its terminal. The block lists what listens in the sandbox (a web server, a dashboard) and
  **Bring it to my localhost** opens that port on `127.0.0.1` of this computer, on the same number when it is
  free; **Open in the browser** shows it. A wire is drawn for each port brought here, with dots running each way
  for what is sent and received, both rates and the totals. **Pause**, **Close**, **Disconnect**. It also says how
  the sandbox is doing: memory, load, disk, the time of a round trip. Nothing is made public; the sandbox's host
  key is remembered and a changed one refuses; a paused sandbox is never started. Not tried against a real sandbox
  yet: only against stand-ins for Fly.io and SSH.
- A connection that falls comes back by itself, with what it carried, and the block says why it fell and when it
  tries again. What you opened for a sandbox is remembered and comes back on the same address at the next
  connection. A failure says its family: the key refused, the SSH server not up yet, no answer in time, the port
  already taken on the other side, the host key changed.
- The way back from a cloud sandbox to the Second Brain, through its SSH tunnel, is narrowed: it reaches only the
  Second Brain's route and the engine's health, request by request; anything else is refused before the engine, and
  counted. When the lasting SSH connection is open it carries that way too, so an agent in the cloud sandbox keeps
  the Second Brain when its terminal is closed; the block says who carries it.
- A sandbox's terminal now checks the sandbox's host key too, against the one remembered at the first connection.
  Before, it accepted any.
- Fixed: a cloud sandbox's session started again (after WSL was restarted, or with Restart or Resume) ran a shell
  of this computer instead of reaching its cloud sandbox, while it still said « in a cloud sandbox ». It now
  reaches its cloud sandbox, where tmux kept the agent and its conversation.
- **A click on a session answers at once.** The list marks it and the header names it straight away; where its
  terminal will be, a small turning sign says « Opening … » while the terminal starts (a second or two on Windows).
  Before, nothing moved until the terminal had started. The Sandboxes page shows « Asking Fly.io for your
  sandboxes… » until its first answer, and the app asks Fly.io once at start, so the page usually opens at once.
- **The Sandboxes page no longer piles up work.** Every time it was drawn it started a timer of its own that
  asked the engine again thirty seconds later; each click added one more, so eight clicks made ten reloads in
  thirty seconds, each one rebuilding the page. One clock now asks every thirty seconds. And the tunnel block's
  frequent question is answered from what the engine last read (every five seconds) instead of going to the cloud
  sandbox twice over SSH each time.
- **Clicks answer at once on the Sandboxes and Repos pages.** Unfolding a cloud sandbox, opening the image's contents
  or choosing a size waited for the engine to ask Fly.io again (up to a few seconds) before anything moved; they now
  draw at once. The engine keeps Fly.io's list of machines ten seconds and refreshes it aside. The tunnel block and
  the repository lines were rebuilt every few seconds, which swallowed a click that came meanwhile; now only their
  figures move, and they are rebuilt only when something they show changed. A tunnel action says « connecting… »
  at once.
- **A running sandbox's health, like htop**: in its card, four charts over the last fifteen minutes (processors,
  memory, network in and out, load), each with the figure of now and a word when it is busy or nearly full, and its
  busiest programs with their processor and memory. Read every five seconds through its lasting connection.
- **The size of a sandbox is yours to choose**: one card per Fly.io size (shared 1 CPU from 256 MB to 1 GB, shared
  2 CPU with 2 GB, performance 1 and 2 CPU), each with its price a month and an hour and a bar against the dearest.
  The next sandboxes get the one chosen, and the estimate follows. Prices are Fly.io's published ones, read
  2026-11-12, for its cheapest regions; elsewhere they are said to be floors. Before, every sandbox had 1 shared CPU
  and 1 GB.
- Two sandboxes that listen on the same port each get their own address on this computer: the first keeps the
  number, the second takes the next free one, and each keeps its own afterwards.
- **Open a SOCKS proxy**: one address on this computer through which a program set on it reaches everything inside
  the cloud sandbox.
- **Let the sandbox reach a port of this computer…**: a rule, for one port and one cloud sandbox. Without a rule a
  cloud sandbox reaches nothing of this computer but its way back to the Second Brain. The rule has its wire, with what is asked
  and answered, and stays until you close it.
- The tab is denser: four tiles across, then two columns. On the left what you use to make one: deploy with the
  sizes, the costs, the image (one line once it is built). On the right the sandboxes, one per line like the
  repositories, the destroyed ones too, each with its life over thirty days; a line unfolds to everything about
  its sandbox, its tunnel and ports included. In a narrow window the columns stack.
- The **☁ Sandboxes** tab opens on an **Inventory** that is always there: every sandbox made from this computer,
  the destroyed ones too. Before, a destroyed sandbox left the page, and with all of them destroyed the page listed
  nothing. Four tiles: running now, paused, destroyed and kept (with what was measured in all), and **At Fly.io
  now**, the machines Fly.io holds at this moment, marked when one is unknown to Agent Manager.
- One line per sandbox, drawn: its state, its name, its size and region, and its life over the last 30 days as a
  bar: filled where its machine ran, a mark where it was made, a cross where it was destroyed; then how long it ran
  in all and what that cost at Fly.io's published price. The runs come from Fly.io's own machine history, kept
  after the machine is gone. When Fly.io cannot be reached, what was last known is shown, and said to be so.

### Repositories, a line each, and Azure DevOps · Loop 37
- New, in a repository's unfolded line: **Branches and their folders**, a map drawn like a metro's. The base branch
  is the line at the top, its latest commits as stations, now at the right. Each branch that has commits of its
  own, a folder of its own (a worktree) or an open session leaves it where it was made and runs under it, one
  station per commit, in its own colour. At the right of each line: its name, its commits, what the base made
  since, a small folder for a worktree, and a dot per session working there, breathing while it works. Rest the
  pointer on a line for its words; click a line whose session runs to show that session. Read from the disk:
  nothing is fetched.
- The **⎇ Repos** page is drawn, like the engine room. Four tiles on top: the keys that work, the repositories
  that need a hand, the sessions running, the hosts. Then one repository per line, each column a small drawing: the
  host as a chip; the key's state (a disc, a ring, a cross) with a thin bar that empties in ten minutes, and a sign
  that turns while the key is checked; what the key opens (one square, or a pile of them for a whole account); the
  folder's branch in a chip with what is not pushed and what changed; a dot per open session in the colour of its
  state, breathing while it works, and a click shows it; the sessions started day by day over fourteen days. The repositories that need a hand come first and
  are unfolded. A click on a name or its arrow unfolds the rest: the public key, where to add it, **Check**,
  **Rotate the key**, **Disconnect**, the folder. In a narrow window some columns leave, the host last.
- **Azure DevOps** repositories can be connected: `git@ssh.dev.azure.com:v3/organization/project/repository`
  (names with spaces too). Agent Manager makes the RSA key Azure DevOps asks for, says where to add it (User
  settings › SSH public keys) and explains a key that does not work in Azure's own terms (not on the profile,
  expired, repository not known). Azure DevOps has no key per repository: **the key opens everything your account
  reaches**, and the line says so. Not tried yet against a real Azure DevOps repository.
- The form says, as you type, which host an address names and what its key will open. A web address
  (`https://…`) is answered with its SSH form, filled in for you.
- Opening the page reads each folder again and checks again the keys checked more than ten minutes ago; each line
  says *checking…*, then how old its answer is. **Check all** does it at once. Nothing is checked while the page is
  closed, and a repository still waiting for its key is left alone until you press **Check**.
- The page no longer waits on git: listing the repositories ran two git commands each (about a second for four
  repositories on a Windows disk); it now takes a few milliseconds, and the folders are read aside.
- The **⎇ Repos** button of the top bar carries a **!** or a **✗** when a repository needs a hand; its tooltip says
  which.
- Corrected on the website: it said a check tells read and write access. A check tells that the key reaches the
  repository; whether it may push is known at the first push.

### The setup check reads from the ground up, and its engine room · Loop 36 (first steps)
- The themes moved from the ◐ menu into the **View ▾** panel: seven chips, each drawn in its own colours. Click one
  and the window changes at once; the panel stays open, so you can try them one after the other. ◐ keeps the
  settings (the list, usage, agent permissions, keys, shortcuts, connections, setup check).
- The top bar is arranged for more to come. **View ▾** replaces the five buttons Focus, Grid, Board, History and
  Review: it names the way the sessions are shown and opens the list of the five, each with its shortcut (the
  shortcuts have not changed). Beside it stand the managers, one button each: **WSL** (on Linux: **Computer**),
  **☁ Sandboxes**, **⎇ Repos**. A click opens a manager's page; a second click on it comes back to the sessions as
  they were shown. In a narrow window the managers show their sign alone.
- The **WSL** button is alive: **●** when everything stands, **!** when something deserves a look (a disk nearly
  full), **✗** when something is missing or the engine does not answer, then the memory in use; its tooltip says
  why. It opens the page that was only under ◐ › Setup check (still there too), now titled **WSL**. For it, the
  ground is read once a few seconds after the app starts, aside, and the engine is asked every 30 seconds.
- The **Engine room** is now a dashboard, under the Setup check. Five tiles say the moment: memory in use, sessions
  running, how busy the processors are, the room left on the disk, how long it has been up. Under them, **Memory in
  use, by session**: one bar per slice of time, one colour per session, over the last hour, 6 hours, 24 hours or
  7 days. Point at a bar and it says the time and what each session held. A time when the engine was not running
  stays empty; a small mark under the axis says where WSL (or the computer) started anew.
- Under the bars, the sessions in a table: how long each has been open, when its screen last changed, its memory
  now and at the most in the span, its share of a processor, and whether it works on the Windows disk. The sessions
  that ended within the span are listed after the running ones. Click a running session to open it.
- For that, the engine now keeps what it reads: one reading every 30 seconds, seven days of them, in a file of its
  own in its data folder (`data/host_history.sqlite3`). Older readings are deleted. Measured here: a reading takes
  about 6 ms of processor, a full week with five sessions is 5 MB. `AGMGD_HOST_SAMPLE=0` stops the readings. The
  bars begin when the engine starts with this version (it starts anew with the app): nothing is known of before.
- On Windows the memory tile also says how much memory Windows gives WSL at that moment, which is more than what
  Linux uses: Linux keeps files in memory, and Windows counts that too.
- When everything the app needs is there, the ladder is one line of marks; **Show every line** brings the lines
  back, and they come back by themselves when something is missing.
- Not seen in the real Windows window yet: the dashboard was checked on the test display, with real readings every
  2 seconds for its plumbing and made-up figures for its pictures.
- Also in the Engine room: the sessions that work on the Windows disk, where git is slower, and the limits your
  `.wslconfig` sets (read, never changed).
- On Windows the disk line tells the true room: WSL keeps a distribution's disk in one file on a Windows drive, and
  Linux may report hundreds of gigabytes free on a drive that has few left. The line is a warning when that drive is
  nearly full.
- When python3, tmux, git or ssh is missing, the check offers to install them: it shows the exact command, and
  **Install …** runs it in a terminal on the page, with the distribution's own package manager. Inside WSL it needs
  no Windows administrator and no password; on Linux `sudo` asks for yours in that terminal. Then the check reads
  again and starts the engine. Not tried for real yet: only against a stand-in for the package manager.
- **Restart WSL…** stops WSL and starts the engine again. It names the sessions that would stop, then asks you to
  type « restart ». Not tried for real yet: only against a stand-in for WSL's command.
- On Windows, the Setup check now starts with Windows itself (its version, virtualization), then WSL, then the Linux
  distribution, before the programs, the engine and the agents. It stops at the first thing that is missing and
  says what to run; the lines under it are marked « · ».
- When the engine does not answer, it says why: not running (« Check again » starts it), starting or stuck, another
  program on its port, or running inside WSL where Windows cannot reach it. Before, the app only said « engine
  unreachable ».
- The window no longer freezes while the check reads: the reading takes about three seconds on Windows and is done
  aside. On the test display the page opens in 7 ms while a three-second reading goes on.
- WSL's own command is never run where WSL is not installed: Windows keeps a stand-in there that offers to install
  it, and a check that only looks must not start that.
- Corrected: the app, the install guide and the Docs said that the app downloads flyctl itself (pinned version,
  checksum checked). It never did: it looks for a flyctl you installed. The sentence is gone until it is true.
- Not tried: a Windows without WSL, without a distribution, or in another language. Those cases are checked against
  outputs written by hand from the documentation; only « everything is there » was read on a real Windows.

### What you do shows at once · Loop 35
- Creating a group, folding one, moving a session or a group: the list changes at once, and the engine is told after.
  Before, nothing moved until the engine had answered twice. Measured with twenty sessions on the test display: a
  moved session was on screen after 250 ms, now after 10.
- The list keeps every row that did not change, also when rows change place.
- A dictation said in several pieces is written down once more, in one piece, when you release the key: that text
  replaces what was shown while you spoke, which was written piece by piece and read badly. If the final writing
  fails, the pieces stay.

### The dictation box · Loop 34
- Hold F8 and speak: a small see-through box at the bottom shows what you say, phrase by phrase, a moment after each
  pause. On release the text stays in the box: read it, correct it, hold F8 again to add more. Enter sends all of it
  to the selected session; nothing goes to an agent before your Enter. Into a shell it is only written at the prompt.
- The box's text is saved on your computer and survives closing the app; Earlier brings back what you sent or emptied.
- F9 uses the same box: a command runs (it still asks first), anything else joins the text.
- A dictation is written down piece by piece, cut at each pause, each piece with the words said just before: a long
  one never waits for one long transcription.
- The box goes where you want: drag it by its top line, anywhere in the window; it remembers its place, and a double
  click sends it back. See-through while it waits, solid while you use it.
- A pause in the middle of a sentence no longer leaves a full stop there.
- The box grows: drag its bottom right corner to see more of a long text; its size is remembered, and a double
  click on the corner gives it its own size back.
- The words follow the voice more closely: a phrase is shown after half a second of quiet, or at the first dip of
  the voice once it is four seconds long. What is kept still comes from the whole recording, written in one piece.
- The last words are no longer lost. The box goes on listening for a moment after you release the key, and the end
  of the recording, however short or low, is always written down: the text that is kept now always comes from the
  whole recording. Before, what was said between the last pause and the release was dropped when it was short or
  said low. The text is in the box as soon as the whole recording is written, without waiting for a piece still on
  its way.

### Faster · Loop 33
- Picking a session, changing view and the 2-second refresh no longer stutter. Measured with twenty sessions on the
  test display: opening a session again 80 ms → 8 ms, for the first time 216 ms → 51 ms, the Board 140 ms → 61 ms, a
  refresh that found a change 290 ms → 75 ms.
- Why: each bold text made a new font (3 to 5 ms each, a dozen per click); every click redrew every row of the list;
  the engine wrote to its database once per agent at every refresh and read each working agent's screen with its own
  tmux call; each call to the engine advanced one step per drawn frame. Fonts are now made once, only the rows that
  changed are redrawn, the engine looks everybody up together, and calls to it run in their own thread.
- A view no longer fades in from nothing (0.18 s): it is there at once.

### One session per line · Loop 32
- The session list shows one session per line: state dot, tool, name, short marks and the state in a word. Twenty
  sessions fit where eight tiles did; the rest is in the line's tooltip. ◐ › One session per line (or the palette)
  switches back to the tiles; your choice is remembered.
- « They wait for you » follows: one request per line, the agent's name (it opens the session), Approve and Refuse
  or Reply… beside it, what it asks in the tooltip. Up to eight requests show, where four tiles did.

### Website
- The home page shows the orchestrator and the permissions, tells the dictation box and the list in lines, and its
  list of loops goes up to Loop 35. Every screenshot is retaken with the session list in lines.

### Agent permissions · Loop 31
- ◐ › Agent permissions…: every agent with its level, file access, Claude Code's sandbox and git rights, and Edit…
  for each; a default file access per group (right click the group), beside its default level.

### Shell commands contained · Loop 30 (ready, waiting for bubblewrap)
- In Permissions…: « Contain shell commands too », Claude Code's own sandbox, filled from the file access (its home
  closed except its folder, keys never readable, read-only folders not writable), never a silent fallback. Offered only
  when bubblewrap and socat are installed (by you: they need administrator rights); otherwise greyed out with the command.

### File access · Loop 29
- In New session and Permissions…: Open, Contained (its file tools stay in its folder) or Read only, plus extra folders
  (read and write, or read only). Filled with Claude Code's own settings; Codex read only is its read-only sandbox.
  A child is never less restricted than its parent. A guard rail on file tools, not a sandbox for shell commands.

### Git rights per session · Loop 28
- In Permissions…: « Enable git push » and « Enable git merge and rebase », per session. The orchestrator's sessions
  start without them, yours with them; a box lifts or adds Claude Code's deny rules, applied on the same conversation.

### Permissions on an open agent · Loop 27
- Right click a session › Permissions…: change its level and apply it on the same conversation, at once when it is
  idle, at the end of its turn when it works, or at its next start. Its sessions above the new level come down to it.
- A new level, « Per my config »: Agent Manager passes no level option and your own Claude Code or Codex settings
  decide (sessions you start only).
- Each change is logged; the engine's API token is now refused to the agents' file tools too.

### Fixed
- Folding or opening a group by a click waited for the engine before anything moved: its header acted on an old copy
  of the list. It now folds at once.
- When the microphone gives nothing (Windows changed the audio device, a headset went off), the dictation box says so
  after a few seconds and opens the microphone again once. Before, it listened, nothing came, and nothing said why.
- The first session started on a fresh tmux server (after a reboot) could fail with « server exited unexpectedly »:
  the server and its first session are now started in one tmux call, and asked once more if the server was dying.
- A long dictation was thrown away: the app waited 10 seconds for the text while the writing of a long recording
  takes longer, then said « engine unreachable ». It now waits as long as the writing may take. A recording that
  cannot be written down is kept (Ctrl+K › Send my last recording again); the panel shows how long it has been
  listening and stops by itself after 5 minutes; nothing heard, or a terminal closed meanwhile, is said.
- The same 10 seconds applied to every action (a merge, a clone, a restart on a slow disk): actions now get 60.
- The voice panel (F8, F9) kept the theme the app had started with; it now follows a theme change at once, like
  three dialog texts that kept the old text colour.
- A cloud sandbox whose terminal could not connect ended on « Pane is dead », sometimes with a Python error, and the
  session looked ended although the machine was there. Its terminal now says what it does (« connecting… », « still
  waiting… »), reopens its tunnel when it fell, tries three times, then waits for Enter: the session stays alive. A
  lost connection reconnects by itself, to the same session in the sandbox. A sandbox paused by a cap or by you is
  never started again without you: its terminal asks first.
- An `ask_owner` question clears as soon as you answer, also when you type in the session's terminal; the state reads
  « asks you something » (the header: « asks you: … »).
- Claude Code's idle reminder after a turn no longer shows a session as asking you something.
- The orchestrator and the sessions it starts have Remote Control (a child follows its parent; `start_session` can
  force it); a child without a group is named « Parent · Session » in claude.ai/code.
- Under WSL the wall clock can step back; the engine now orders the agents' events with the system's monotonic clock,
  so a finished wrap-up is always archived and an answered approval always unsticks (it was the flaky test).

### Orchestrator (beta) · Loops 25–26
- One orchestrator session for all your connected repositories, in a floating window (◆ Orchestrator · beta, or
  Ctrl+O): its terminal, its plan, its sessions; move it, resize it, minimise it.
- It reads the Second Brain, proposes a plan and waits for your OK, then starts sessions in worktrees on the right
  repository with the right tool and model, follows them and hands you each result to review.
- Routing rules you edit (which tool and model for which kind of task), a live plan, a daily token budget read from
  the agents' own logs.
- Guard rails: it and its sessions are refused `git push`, `git merge` and `git rebase`; at most 4 sessions at once,
  2 levels deep, never more permissions than their parent; Stop all.

### Permission levels · Loop 24
- Ask before acting, Auto edits, Auto (default), No permission; a default per group.
- At every level, agents' file tools cannot read or change `~/.ssh`, `~/.aws`, `~/.gnupg`, `.env` files, Agent
  Manager's keys or the Second Brain's tokens.

### Approvals that unstick · Loop 23
- Approve and Refuse answer at once; ✕ hides a request from the queue (it stays on the agent's card).
- One notification per request: a soft sound (♪ mutes it), a taskbar flash, the count in the window title.

### The Second Brain, visible · Loop 22
- A live badge (connected, agents linked, proposals today) and a ✦ light per session: its own key, documenting, a
  pulse when it uses the Brain, a warning when it should document and does not.

### Website · Loops 17–21
- An index with an animated control room, twelve How-to guides with a real screenshot per step, the Docs, all
  regenerated and checked by `tools/site.sh`.

### Sandboxes, usage and installer · Loops 12–16
- Claude Code or Codex in a throw-away Fly.io machine, reached through an SSH tunnel; a manager with costs, caps that
  only pause, leftovers and keys to clean up.
- Token usage per session, day and tool, from the agents' own logs.
- A Windows installer for your user only, without administrator rights; a Setup check.
- Copy from any terminal, sign-in links included; repositories in your own folders.

### Voice · Loops 10–11
- Hold F8 to dictate into a session; hold F9 for a voice command (approve, refuse, go to, who waits for me).
- Your own API keys, encrypted on Windows, never shown again.

### Repositories, review and context · Loops 7–9
- Connect a repository: Agent Manager makes a deploy key for it only; agents use it for git.
- Review a session's diff and comment lines; the comments go to the agent as one request.
- Wrap up a session into a summary; brief the next one with it.

### Agents and the Second Brain · Loops 5–6
- Resume, fork, worktrees, and a history that never forgets.
- Each agent session gets its own Second Brain key; sessions can document themselves.
- Agents pilot agents through Agent Manager's own MCP server.

### The control room · Loops 1–4
- A real terminal in Godot on libghostty-vt, on Linux and native Windows.
- Sessions that survive in a private tmux server; a project tree with groups; live states (working, waits for your
  OK, waits for an answer, done); a queue of what waits for you; themes.
