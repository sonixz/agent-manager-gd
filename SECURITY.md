# Security

Agent Manager GD runs coding agents on your computer, can let them start other agents, and holds a few keys. This
page says what it protects, what it does not, and how to report a problem.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting (the repository's **Security** tab ›
*Report a vulnerability*). You will get an answer as soon as possible; a fix comes before any public detail.

## What it protects

- **The local engine** listens on 127.0.0.1 only and answers only with its token (a file readable by your user only).
- **Your keys** (OpenAI, Fly.io, Anthropic) are encrypted with Windows DPAPI for your user on Windows; on Linux they are
  files readable by your user only (0600). They are never shown again and never written to a log.
- **Your project secrets** (Keys › Secrets: an ElevenLabs key, a GitHub token, a dotenvx private key) are kept the
  same way and go only to the sessions you give them to: at its start, a session's program trades a single-use ticket
  (90 seconds, 127.0.0.1) with the engine for them. No file, nothing in tmux's environment, no value on a command line;
  the API never returns a value; a journal records which session received which secret and when, never the value.
- **Repository keys**: each connected repository gets its own key; your personal SSH key is never used or read.
  On GitHub it is a deploy key, which opens that repository only. Azure DevOps has no key per repository: the key
  goes on your profile and opens everything your account reaches there, and the repository's line says so; to keep
  agents to chosen repositories, add it to an account made for them. A key is checked by one SSH connection to the
  repository's host with that key (`git ls-remote`), when you open the Repos page, on « Check all » or on
  « Check »; never while the page is closed.
- **Secrets on cloud machines**: a secret of Keys › Secrets given to a session on a cloud sandbox or an Online machine
  is sent through that machine's SSH tunnel when its terminal connects (on standard input, never on a command line)
  into one file only root reads there; on an Online machine a copy on its volume lets its start script use it after a
  restart. Every session on that machine can read it. Taking it back empties the file at the next connection.
- **Experts' skills**: a source of skills (for instance Anthropic's public repository) is downloaded only when you
  click to add it, over https, pinned to a commit; an update is shown skill by skill (scripts added in colour) and
  applied only on your OK. A skill can hold scripts the agent runs: each card says how many. An expert's secrets go
  only to the sessions launched as it, and an agent launching an expert (MCP) gets only the expert's secrets it holds
  already: never more. Skills reach Claude Code as a plugin of that session; for Codex they are
  linked into its own worktree and kept out of git.
- **Claude Code's workspace trust** (Loop 55): off by default. Only for the connected repositories you tick in Repos ›
  Claude Code's trust (and, if you say so, those provisioned for a client), Agent Manager sets
  `projects["<repository root>"].hasTrustDialogAccepted` in Claude Code's own `~/.claude.json` before a Claude Code
  session starts there: the method Claude Code's documentation gives for trusting a folder by hand. Before writing,
  the repository's main checkout is checked: an absolute path with no link at any level, its own `.git` folder (not
  a worktree, not a subfolder), owned by your user, not your home or a root, not writable by other users (on a
  Windows drive seen from WSL the mode bits mean nothing: Windows' own rights apply and are not checked). The file is
  changed one key at a time: read, written beside it, replaced at once, read back; if Claude Code wrote it meanwhile
  the change is made again on its new content; an unreadable file is never written. The folder is checked again
  after the write (same device and inode): if it changed, the key is put back as it was and the session asks as
  before. Trusting a repository means its `.claude/settings.json`, hooks and `.mcp.json` servers load without that
  question: tick only repositories whose content you trust. A session that still asks is shown as « asks to trust
  its folder », never as working; the app's « Trust this folder » answers only when the screen names that session's
  folder. No MCP tool sets the policy or answers the question: only the app (the engine's token). Every decision is
  in `audit/workspace-trust.jsonl` (paths, ids, results; no secret). `--dangerously-skip-permissions` is never used.
- **GitHub's CLI**: Agent Manager runs your own `gh`, with your login, to read its state (`gh auth status`, which
  masks the token), add a repository's deploy key and create a repository (private unless you choose public). It
  never reads gh's token, never passes one to gh (a `GH_TOKEN` in its environment is removed), and never changes an
  existing repository's visibility. Logging in and out happen in a terminal you see.
- **Clients from outside** (Loop 50: ChatGPT through OpenAI's tunnel): OpenAI's `tunnel-client`, run by you,
  calls out to api.openai.com; no port is opened. It starts Agent Manager's MCP server as one client, with that
  client's own key (a file readable by you only, closed to Claude Code sessions; the engine keeps only its hash).
  The engine checks the client's level on every call and answers it on the client routes only: « Reads » sees
  sessions and screens with secrets masked; « Drives » also starts Claude Code or Codex sessions of its own in the
  repositories you tick, at most its cap and within the launch profile of its card, writes to them in words only,
  and stops only those. It never gets a shell, a cloud machine, a port, an expert's secrets, a private key or gh's
  token, and a call never widens what its card allows. **Remove…** cuts it at once.
- **New projects made by a client** (Loop 53): off until you name a root folder (Repos › Provisioning by clients)
  and tick « provisions repositories » in that client's card. Then it may create a repository under your gh account
  (private unless your policy allows public and it asks), directly inside one of your roots (no path, no link, never
  a folder that is not empty), with its own key: only the public key goes to GitHub. GitHub's SSH host keys are read
  from GitHub's API over HTTPS before the first contact, and a different one stops everything. Nothing that exists
  is taken over, written over or deleted; the client gets that repository and nothing more.
- **Governed terminals for clients** (Loop 56): off until you allowlist programs and open repositories (Repos ›
  Terminals for clients) **and** tick « opens terminals » in that client's card. A governed terminal is not a shell:
  each command is one allowlisted program, pinned to its real path, run without a shell (pipes, redirections,
  substitution, wildcards, `~`, variables, several lines are refused), in its own process group, with an environment
  rebuilt from a short list (no engine token, no secret, no SSH agent, no deploy key). The folder and every path in
  the arguments stay inside the repository, links followed; credential folders and secret-looking files are refused.
  A shell, an interpreter or a launcher of other programs can never be allowlisted. Each command, accepted or refused,
  is printed in the terminal and written to `audit/terminal.jsonl`, masked. A client reaches only the terminals it
  started; your shells, agents and other clients' terminals never; a terminal is never lent. Threat model:
  [docs/MCP.md › Governed terminals](docs/MCP.md#governed-terminals-start_terminal-terminal_run-terminal_keys-terminal_status).
- **Git the engine runs in a session's folder** (Loops 55–56 consolidation): a worktree shares its repository's
  `.git`, so a session's agent can write its config, hooks and `.gitattributes`. Every git the engine runs there (the
  diff review, a worktree's status, finishing a session, the Repos page, the trust check, a governed terminal's
  `git`) turns off on its command line what would run a program: `core.fsmonitor`, hooks, the pager, external diff and
  textconv, signature checks, and every filter driver the config names; inherited `GIT_*` variables are dropped
  (`engine/safegit.py`). A finish that would merge is refused, with the key names, when the repository's config names
  a filter, merge or diff driver: you merge such a branch yourself. A folder outside a ticked repository is trusted
  only if that repository lists it in `git worktree list`: a `.git` file that merely points at it is refused.
- **Tunnels** (Loop 59): Agent Manager reads MCP Tunnel Manager through its own command line, with a reduced
  environment, and shows key sources by kind only. It acts only on a managed tunnel you ticked, with its name typed
  back, through the manager's own command (its refusals and audit kept). The program must be yours, executable and not
  writable by others; no versioned path is written. No MCP tool or client route reaches tunnels.
- **Credentials for clients' sessions** (Loop 58): a client names secrets, it never receives one. You tick on its
  card which vault entries (by name) it may give its sessions; a name not ticked or not in the vault refuses the
  start. The value reaches the session's environment through the single-use ticket launcher. `session_credentials`
  answers configured/verified/stale/missing, never a value, a key or a key id; `rotate_brain_key` revokes the old
  key at once and only for a session that does not run; each rotation is in `audit/credentials.jsonl`.
- **Sessions' lifecycle for clients** (Loop 57): off for every client. Its card says whether it may close (stop +
  History) and restore its own sessions, or yours too, never another client's. Nothing is ever deleted through MCP
  (no session removed, no file, worktree or branch). A cleanup is a plan first (it changes nothing), then applied
  with its id, hash and an exact phrase within ten minutes, by the client that made it, each session checked again.
  Busy sessions, services, Remote Control (unless included), uncommitted/unpushed/unmerged work, cloud machines,
  loans and the sessions you keep are never closed this way. Every decision is in `audit/lifecycle.jsonl`.
- **Agents and cloud machines**: through Agent Manager's MCP server an agent can only *ask* for a machine, its
  destruction or its exposure: the request waits in « They wait for you » and the engine does it only on your
  approval. It acts at once only on its own machines (pause, start within the budget, close to the internet), at most
  two per root session; a session it starts in a machine never gets more than its own level, and only reads on an
  exposed machine; it can pass only secrets its own session holds, by name. « Cloud machines without asking » (an
  agent's Permissions, your choice, for when you drive it from afar) skips the approval for that agent and the
  sessions under it, never the other limits. Like every agent tool, this is enforced by
  the engine behind the MCP server; a program that reads the engine's token on this computer is not stopped by it.
- **A public URL per cloud machine (the only public door)**: every machine of ☁ Cloud (ours, on Fly.io) made since
  Loop 48 is made private, in its own Fly.io app, with Fly.io's HTTPS declared toward one door inside it (port 8443)
  and no public address. It gets public addresses only when you bind one of its ports (*Bind to a public URL*) and
  confirm; then `https://<its app>.fly.dev` reaches that one port (HTTPS with Fly.io's certificate; no plain HTTP),
  through the door, and nothing else: its SSH (port 2222) stays on Fly.io's private network, and every other port is
  never reachable. *Unbind* gives the addresses back and closes the door at any time. The service there sees the
  machine's files: it is yours to make sure it shows only what it should. The budget's automatic pauses never stop a
  machine with a volume; destroying a machine destroys its app, its volume and its addresses. A cloud sandbox made
  before Loop 48 (in the shared app) can never be exposed; an Online machine made before keeps its door toward its
  own port only. An agent can only *ask* for a machine or a public URL through Agent Manager's MCP server: you approve
  it in « They wait for you », unless you turned on « Cloud machines without asking » for that agent.
- **A sandbox's ports on this computer**: a port of a sandbox is brought here only when asked, through one lasting
  SSH connection per sandbox. It listens on `127.0.0.1` and nowhere else; what passes is counted, never read; it can
  be paused or closed. A sandbox never gets a public address. The sandbox's host key is remembered at that connection's
  first use, and a key that changed refuses. Opening a connection never starts a paused machine. A SOCKS proxy toward
  a cloud sandbox, when you open one, is on `127.0.0.1` too. In the other direction, a cloud sandbox reaches nothing
  of this computer except its way back to the Second Brain, through its SSH tunnel. That way lands on a relay that
  lets through, request by request, only the engine's health and the Second Brain route (which the engine guards
  with that cloud sandbox's own secret); any other request is answered « refused » there and never reaches the
  engine, even when it follows an allowed one on the same connection. The cloud sandbox's host key is checked by its
  terminal too, against the one remembered at the first connection. Anything else
  needs a rule you make for one port of this computer and one cloud sandbox; it is listed, counted, and stays until you close it. You ask for it in
  ☁ Cloud, « Tunnel and ports ». Not tried against a real sandbox yet.
- **Agents' logins**: agent CLIs run with their own login; Agent Manager never reads, copies or relays those tokens.
- **Second Brain keys**: one per session, at the « propose » level (read, search, propose; the Brain's archivist files
  proposals with your rules); removing a session revokes its key.
- **Paths no agent may touch**: at every permission level, *No permission* included, Claude Code sessions get deny
  rules for `~/.ssh`, `~/.aws`, `~/.gnupg`, the GitHub CLI's login, `.env` files, Agent Manager's keys and the Second
  Brain's tokens.
- **File access per session**: *Contained* and *Read only* keep Claude Code's file tools inside the session's folder
  and the extra folders you list; a session started by an agent is never less restricted than its parent.
- **Agents that start agents**: a session started by an agent never gets more permissions than its parent; by default
  the orchestrator and its sessions are refused `git push`, `git merge` and `git rebase`; at most 4 run at once under
  one root session, 2 levels deep. An agent can only write to sessions it started, and never presses keys (approvals) for
  another session.
- **What it reads of your system** (the WSL page: Setup check, Engine room; read when that page opens and once a
  few seconds after the app starts, for the top bar's button): Windows' version and whether virtualization is on,
  WSL's version and distributions, the size and drive of a distribution's disk file, the lines of your `.wslconfig`
  that set limits, memory and disk figures. None of it is sent anywhere, and what Windows tells stays in the window.
  One thing is kept on your disk: every 30 seconds the engine writes down the memory in use, how busy the
  processors are and what each running session weighs (its name, its memory, its share of a processor), for seven
  days, in `data/host_history.sqlite3` in the engine's data folder. Older readings are deleted; deleting the file
  loses the curves and nothing else; `AGMGD_HOST_SAMPLE=0` stops the readings. The app changes nothing of your
  system by itself. Two actions exist there, each on your click only. **Install …** installs python3, tmux, git or
  openssh-client, and nothing else, with the distribution's own package manager: the command is shown first and
  runs in a terminal you see, as the distribution's root inside WSL (no Windows administrator) or through `sudo` on
  Linux. **Restart WSL…** runs WSL's own `wsl --shutdown` after you typed « restart ».

## What it does not protect

- **A secret given to a session.** Its program, and what it starts, can read and print it; the sessions run as the
  same Linux user, so a determined program could read another session's memory too. The vault keeps a key from lying
  everywhere in WSL; it is not a wall between agents. Give each secret to the sessions that need it, with the
  smallest rights it can have (a fine-grained GitHub token for one repository, for example).

- **Scripts an agent writes and runs.** Deny rules cover Claude Code's file tools and the file commands it recognises
  in a shell, not a program that opens files itself. Only an operating-system sandbox stops that (Claude Code's
  own sandbox; on Linux and WSL it needs bubblewrap and socat, which you install yourself). Use *No permission* only
  on projects you trust, ideally in a worktree.
- **Codex** has no deny rules: its own sandbox limits where it writes, not what it reads.
- **What agents send to their providers.** Your prompts and the files agents read go to their providers under your
  account, as with the CLIs alone.
- **Cloud sandboxes** run on your Fly.io account; destroying them is always your action.
- **What a client from outside reads.** It goes through OpenAI and into the ChatGPT conversation. Masking secrets on
  screens is best effort (known values and the usual shapes of keys). With « No authentication » on ChatGPT's side,
  whoever uses that connector in your ChatGPT account acts as the client: its level, cap, repositories and Remove
  are the fences.
- **An allowlisted program in a governed terminal.** It runs as you, with your `HOME`, your files and its own
  features: a program that can open a shell (an editor, a pager, a REPL, a « run command » menu) gives the client a
  shell. Allowlist only programs you trust, without that kind of escape. Paths are checked before the program
  starts: a link swapped in between, or a path glued to an option (`-fFILE`), is not seen. What a client reads of the
  terminal goes to OpenAI, masked on a best-effort basis, like every screen.
- **What Agent Manager cannot see.** It starts Claude Code with Remote Control and with the MCP servers you chose,
  but it cannot see claude.ai's side nor the agent's MCP handshake: `session_status` says « unverified » for them
  rather than guess.
