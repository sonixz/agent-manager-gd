"""The How-to guides as data: their text, step by step. Each step's screenshot is captured by the real app on a
private virtual display (tools/showcase.sh howto-<id>, steps in app/tools_showcase.gd, same step numbers) into
public/assets/howto/<id>/NN.webp. tools/howto/build_page.py turns this file into public/howto.html.

Agents in the screenshots replay real recorded screens of Claude Code and Codex (tools/showcase/scenes): « Real
screens ». Guides that only show the app are « App only ».
  python3 tools/howto/guides.py --ids          the guide ids, in page order
  python3 tools/howto/guides.py --check        each guide has one screenshot per step?
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDES: list[dict] = []


def guide(id: str, title: str, group: str, minutes: int, goal: str, needs: list[str],
          steps: list[tuple[str, str]], trouble: list[tuple[str, str]], docs: list[tuple[str, str]],
          real: bool = True) -> None:
    """steps: (what you do, what you see). trouble: (symptom, what to do). docs: (label, link)."""
    GUIDES.append({"id": id, "title": title, "group": group, "minutes": minutes, "goal": goal, "needs": needs,
                   "steps": steps, "trouble": trouble, "docs": docs, "real": real})


K = lambda *keys: "+".join(f"<kbd>{k}</kbd>" for k in keys)  # noqa: E731

# ---------------------------------------------------------------- the guides, in page order
guide(
    "first-minutes", "Your first five minutes", "Start", 5,
    "Start a Claude Code session in a project, give it a task, and follow it from the list without watching it.",
    ["Agent Manager GD installed, with Claude Code or Codex already installed and signed in "
     "(<a href=\"docs.html#install\">Install</a>)"],
    [(f"Click <b>+ New session</b> at the top of the list (or press {K('Ctrl', 'Shift', 'N')}). Give it a name, "
      "pick <b>Claude Code</b>, a group and the project's folder.",
      "The New session dialog. Below the folder, what the session gets: its own git branch, the Second Brain, a "
      "journal in the Brain, Remote Control. The defaults are fine to start."),
     ("Click <b>Start</b>.",
      "The session opens in Focus view: Claude Code itself, in a real terminal, with your own login and settings. "
      "Its card in the list says <i>ready</i>."),
     ("Type what you want in the terminal, as you always do, and press <kbd>Enter</kbd>.",
      "Its state turns to <i>working</i>, in the header and on its card. You can leave it: the list keeps telling "
      "you where it is."),
     ("Work on something else, in another session. When an agent needs you, you see it without looking for it.",
      "The card moves up into <b>They wait for you</b>, in orange for an OK, in yellow for a question, with what "
      "the agent asks. A toast says it too."),
     ("When it is finished, its card says <i>done</i>.",
      "Close the app if you like: the session lives on in its own terminal server. Open the app again and every "
      "agent is where you left it."),
     ],
    [("Claude Code is not found.", "Open <b>◐ › Setup check</b>: it says what is missing and the command to run "
      "yourself (<a href=\"docs.html#setup-check\">Setup check</a>)."),
     ("The state stays on <i>ready</i> while the agent works.", "States come from the agent's own hooks, which "
      "Agent Manager installs for that session only. A session started before an update needs <b>Restart</b>."),
     ("The text looks wrong in the terminal.", "That is a bug: tell us. The terminal must be impeccable "
      "(accents, colours, emoji, mouse).")],
    [("Sessions and states", "docs.html#states"), ("The terminal", "docs.html#terminal")])

guide(
    "answer-fast", "Answer without opening a terminal", "Start", 3,
    "Approve a command or answer a question from the list, while you keep reading something else.",
    ["Two or more sessions running (<a href=\"#first-minutes\">Your first five minutes</a>)"],
    [("Look at the top of the list.",
      "<b>They wait for you</b> holds every session that needs you, first come first: here, one waits for your OK "
      "to run a command, another asks a question."),
     (f"Click <b>Approve</b> on the one that waits for your OK (or press {K('Ctrl', 'Shift', 'A')} for the first "
      "one).",
      "Agent Manager presses the agent's highlighted choice for you (its <i>Yes</i>). The card leaves the queue and "
      "the session is <i>working</i> again."),
     ("On the one with a question, click <b>Reply…</b>.",
      "A small box: write your answer and press <kbd>Enter</kbd>. It goes to that agent's terminal as if you had "
      "typed it there."),
     ("Want to read before you answer? Click <b>Open</b>.",
      "The session opens in Focus view on its question: here, a choice between three ways to identify a client, "
      "which you answer with the arrow keys."),
     ],
    [("Approve picked the wrong choice.", "Approve presses <kbd>Enter</kbd>, the agent's highlighted choice. When "
      "you want another one, use <b>Open</b> and choose yourself."),
     ("A session waits but is not in the queue.", "Only agents with hooks report a state (Claude Code, Codex). A "
      "shell has no state.")],
    [("Live states", "docs.html#states"), ("Shortcuts", "docs.html#shortcuts")])

guide(
    "views", "Focus, Grid and Board", "Start", 3,
    "See one agent, four at once, or a live tile for every session, and move between them with the keyboard.",
    [],
    [(f"<b>Focus</b> ({K('Ctrl', 'Shift', 'F')}): one session, full size.",
      "The terminal takes the whole space; the header says its tool, folder, branch, whether it shares the Second "
      "Brain, and its state."),
     (f"<b>Grid</b> ({K('Ctrl', 'Shift', 'G')}): up to four sessions side by side.",
      "Each terminal is real and live: type in any of them. Its title bar shows its state. Choose which ones from "
      "the list."),
     (f"<b>Board</b> ({K('Ctrl', 'Shift', 'B')}): a tile per session.",
      "A live preview of each terminal and its state. Click a tile to open it in Focus."),
     (f"{K('Ctrl', 'Shift', '↓')} and {K('Ctrl', 'Shift', '↑')} go to the next and the previous session; "
      f"{K('Ctrl', 'Shift', 'K')} opens the command palette.",
      "Type a few letters of any action or session name: <i>gr</i> finds Grid view and the sessions in a group."),
     ],
    [("A shortcut does nothing in a terminal.", "In a terminal, plain <kbd>Ctrl</kbd> keys belong to its programs: "
      "add <kbd>Shift</kbd>. You can change any shortcut in <b>◐ › Shortcuts</b>.")],
    [("Views", "docs.html#views"), ("Shortcuts", "docs.html#shortcuts")], real=True)

guide(
    "review", "Review a diff and send comments", "Work", 4,
    "Read what an agent changed, file by file, comment on lines, and send your comments to it in one go.",
    ["A session that changed files in a git repository"],
    [(f"Select the session, click <b>View ▾</b> at the top and choose <b>Review</b> ({K('Ctrl', 'Shift', 'R')}).",
      "The files the agent changed since its branch started, with their added and removed lines, and the diff of "
      "the first file."),
     ("Click a file in the list.",
      "Its diff, line by line, in the terminal's font. New files show whole."),
     ("Click a line (or <b>Comment the file…</b>) and write what you think of it.",
      "Your comment sits under the line, with the code it is about. Add as many as you like, on any file."),
     ("Click <b>Send review</b>.",
      "Every comment goes to the agent at once, each with its file, line and code, as one message in its terminal, "
      "and is marked <i>sent to the agent</i>. When the agent has dealt with one, mark it <b>Handled</b>."),
     ],
    [("Review is empty.", "The folder is not a git repository, or nothing changed yet. A session in its own branch "
      "(worktree) shows only its own changes.")],
    [("Review", "docs.html#review"), ("Worktrees", "docs.html#worktrees")])


guide(
    "history", "Resume, fork and find any conversation", "Work", 4,
    "Find an old session in the History, pick up its conversation where it stopped, or try another way on a copy.",
    [],
    [(f"Click <b>View ▾</b> at the top and choose <b>History</b> ({K('Ctrl', 'Shift', 'H')}).",
      "Every session ever made, the archived ones too, with each conversation the agent had in it. Nothing is "
      "forgotten: removing a session keeps its conversations here."),
     ("Type in the search box: a name, a folder, a group or a conversation id.",
      "The list narrows as you type. Each session shows its tool, folder and its conversations, newest first."),
     ("Click <b>Fork…</b> on a Claude Code session and name the copy.",
      "A new session starts on a copy of the conversation: the original stays as it was. Use it to try another "
      "approach without losing the first one."),
     ("To work without touching the main branch, tick <b>In its own git branch</b> in the New session dialog.",
      "The session gets a worktree beside the repository, on its own branch: its header shows the branch. Review "
      "shows only its changes."),
     ],
    [("Resume starts an empty conversation.", "The agent did not save that conversation (it ended before its "
      "first message). Pick another one under the session: <b>Resume this one</b>.")],
    [("History", "docs.html#history"), ("Worktrees", "docs.html#worktrees")])

guide(
    "connect-repo", "Connect a repository (its own SSH key)", "Git", 5,
    "Give a GitHub or Azure DevOps repository an SSH key made and checked by Agent Manager, so sessions push without "
    "your own keys.",
    ["A repository you can administer on GitHub, or an Azure DevOps account that reaches it"],
    [("Click <b>⎇ Repos</b> at the top.",
      "The connected repositories, one per line, and a form: the repository's SSH address, and whether to use your "
      "own clone or let Agent Manager clone it. Once you have a repository, <b>+ Connect a repository</b> opens the "
      "form."),
     ("Paste the address (<code>git@github.com:owner/repo.git</code>), choose your folder, and click "
      "<b>+ Add the repository</b>.",
      "The form says which host it is and what the key will open. Agent Manager makes a key for this repository. "
      "For Azure DevOps the address is the one under <i>Clone › SSH</i> "
      "(<code>git@ssh.dev.azure.com:v3/organization/project/repository</code>)."),
     ("On GitHub, add the key (tick <i>Allow write access</i> if sessions should push), then click <b>Check</b>.",
      "Unfold the line (its name or its arrow): the public key with a button to copy it, the link to the "
      "repository's Deploy keys page, <b>Check</b>, <b>Rotate the key</b>, <b>Disconnect</b>. Once checked, the line "
      "says <i>works</i> and when. On Azure DevOps the key goes on your profile (<i>User settings › SSH public "
      "keys</i>) and opens everything your account reaches: the line says <i>your whole account</i>."),
     ("Start a session on it: <b>New session</b> on its line, or in New session pick it under <b>Repository</b>.",
      "The session's git uses this key only, through <code>GIT_SSH_COMMAND</code>. Nothing is written in your "
      "<code>~/.ssh</code>, and the agent is told how git authenticates here."),
     ],
    [("Check says write is refused.", "On GitHub, the deploy key needs <i>Allow write access</i>."),
     ("On Azure DevOps the key does not work.", "It must be on your profile (<i>User settings › SSH public keys</i>), "
      "SSH must be allowed for the organization, and the key must not have expired: the line says which."),
     ("<code>ssh -T git@github.com</code> shows another account.", "That command ignores the session's key. Check "
      "with <code>git ls-remote origin</code> instead.")],
    [("Repositories and their keys", "docs.html#repos")], real=False)

guide(
    "voice", "Talk to your agents", "Voice", 4,
    "Dictate with F8 into a box you send with Enter, and drive the app with F9: approve, go to a session, ask who waits.",
    ["An OpenAI key in <b>◐ › Keys</b>, for the transcription (<a href=\"docs.html#keys\">Keys</a>)"],
    [("Open <b>◐ › Keys</b> and paste your OpenAI key.",
      "On Windows it is encrypted for your Windows user (DPAPI); on Linux, the file is readable by you only. It is "
      "never shown again, never written to a log. Your Second Brain keys are listed below it."),
     ("In a session, hold <kbd>F8</kbd> and speak. Release it when you are done.",
      "A small box at the bottom shows what you say, phrase by phrase. On release the text stays in the box: read "
      "it, correct it, hold <kbd>F8</kbd> again to add more, then press <kbd>Enter</kbd>: all of it goes to the "
      "session. Nothing is sent before your Enter."),
     ("Hold <kbd>F9</kbd> and give a command: <span class=\"say\">approve Flaky tests</span>.",
      "Agent Manager asks before acting, with what it heard: « Approve “Flaky tests”? ». Other commands: <i>go to "
      "…</i>, <i>grid view</i>, <i>who is waiting</i>, <i>wrap up …</i>, <i>new session …</i>."),
     ("Click <b>OK</b>.",
      "The OK goes to that agent, and it carries on. A soft sound tells you when an agent waits for you; <b>♪</b> at "
      "the top right mutes it."),
     ],
    [("Nothing is written after F8.", "Check the key in <b>◐ › Keys</b>, and that the microphone is allowed for "
      "Agent Manager. The toast says what went wrong."),
     ("F9 put my words in the box.", "When what you say is not a command, it is dictation: it joins the text of "
      "the box, and <kbd>Enter</kbd> sends it."),
     ("I closed the box.", "Its text is kept. <b>Ctrl+K › Dictation box</b> opens it again; <b>Earlier</b> brings "
      "back what you sent or emptied.")],
    [("Voice", "docs.html#voice"), ("Keys", "docs.html#keys")], real=False)

guide(
    "agents", "Let an agent start helpers (MCP)", "Agents", 4,
    "Have a lead agent split a job and start helper sessions of its own, which you can watch and take over.",
    ["Claude Code or Codex (each session is offered Agent Manager's MCP server)"],
    [("Ask a lead agent for a job that splits well: <span class=\"say\">prepare the release: run the tests in one "
      "helper and draft the changelog in another</span>.",
      "The agent sees Agent Manager's tools: list the sessions, read a screen, start a session, send to its own "
      "children, wait for one."),
     ("Watch the list.",
      "Its helpers appear under it, marked <i>↳ Release lead</i>, in real terminals. Open any of them: you can type "
      "in it, stop it, take over."),
     ("Open the Grid view on the lead and its helpers.",
      "The lead reads its helpers' screens and waits for them; it never types into a session that is not its own, "
      "and never approves anything."),
     ],
    [("The agent says it has no such tool.", "The session was started before the MCP server was offered: "
      "<b>Restart</b> it."),
     ("You want the same tools outside the app.", "<b>◐ › Connect other tools</b> gives the command for Claude "
      "Code, Codex or any MCP client.")],
    [("The MCP server", "docs.html#mcp")])

guide(
    "chatgpt", "Let ChatGPT see and drive your agents", "Agents", 8,
    "Connect ChatGPT to Agent Manager through OpenAI's tunnel: it reads your sessions, and if you let it, starts "
    "agents of its own in the repositories you choose. No port is opened: a small program from OpenAI runs on your "
    "computer and calls out. What ChatGPT reads goes to OpenAI and into your ChatGPT conversation. Tried in December "
    "2026 with <code>tunnel-client</code> 0.0.21, a young program: OpenAI's screens change.",
    ["The app open, with its engine in WSL",
     "A ChatGPT account that offers <b>Add custom MCP server</b> (<a href=\"https://chatgpt.com/plugins\">"
     "chatgpt.com/plugins</a>, the plus button)",
     "An <a href=\"https://platform.openai.com/settings/organization/tunnels\">OpenAI Platform</a> organisation where "
     "you may create a tunnel, and an API key of that organisation. It does not call any model: it proves to OpenAI "
     "that your computer holds the tunnel. OpenAI advises a restricted key (Tunnels: Read and Use).",
     "OpenAI's <code>tunnel-client</code> for Linux, from <a href=\"https://github.com/openai/tunnel-client/releases/latest\">"
     "its releases</a> (<code>tunnel-client-…-linux-amd64</code>), checked against <code>SHA256SUMS.txt</code>"],
    [("Open <b>◐ › Connect other tools</b> and scroll to <b>Clients from outside</b>. Name a client <i>ChatGPT</i>, "
      "keep <b>◉ Reads</b>, and press <b>+ Make a client</b>.",
      "Its card: a cloud, a tunnel and this computer, its level, <i>never called yet</i>. Under it, the command the "
      "tunnel starts, with <b>Copy</b>. The client's key stays in Agent Manager's folder; no agent can read it, and "
      "the line holds none."),
     ("On <a href=\"https://platform.openai.com/settings/organization/tunnels\">platform.openai.com › Tunnels</a>, "
      "create a tunnel (a name, your organisation and your ChatGPT workspace; leave <b>Restrict client network "
      "access</b> off) and copy its id (<code>tunnel_…</code>). Then in a WSL terminal, in the folder where "
      "<code>tunnel-client</code> is, paste these lines with your tunnel's id and the line you copied:",
      "The terminal asks for your OpenAI key without showing it; it stays in that window. <code>doctor</code> ends "
      "with <b>RESULT ok</b>, then <code>run</code> keeps going: leave the window open. It calls out to "
      "api.openai.com and waits; nothing listens on the internet (its own page is on 127.0.0.1 only). With dotenvx, "
      "<code>dotenvx run -- sh -c 'CONTROL_PLANE_API_KEY=\"$OPENAI_API_KEY\" ./tunnel-client run'</code> passes the key "
      "from your <code>.env</code> instead.",
      "read -rsp \"OpenAI API key: \" CONTROL_PLANE_API_KEY && echo && export CONTROL_PLANE_API_KEY\n"
      "export CONTROL_PLANE_TUNNEL_ID=\"tunnel_PASTE_YOUR_ID\"\n"
      "export MCP_COMMAND='PASTE THE LINE FROM AGENT MANAGER'\n"
      "./tunnel-client doctor\n"
      "./tunnel-client run"),
     ("In ChatGPT, open <a href=\"https://chatgpt.com/plugins\">Plugins</a>, press the plus button, then <b>Add "
      "custom MCP server</b>. Under <b>Connection</b> choose <b>Tunnel</b> and your tunnel; choose <b>No "
      "authentication</b>, accept the warning, <b>Create as a plugin</b> and install it. In a conversation, type "
      "<b>@</b>, pick it and ask: <span class=\"say\">Which of my agents are working right now?</span>",
      "ChatGPT lists your sessions and reads a screen, secrets masked (••••). On its card the dots run through the "
      "tunnel and the calls add up. <i>No authentication</i> is right here: the door is your tunnel, which only "
      "your OpenAI organisation can serve, and Agent Manager checks the client's level on every call."),
     ("When you want it to work, set the card to <b>▶ Drives</b>, tick the repositories where it may start "
      "sessions, and choose the most it may do (<b>at most « edits »</b> by default). Then ask ChatGPT: "
      "<span class=\"say\">Start a session in the website repository and have it fix the broken links.</span>",
      "Its sessions are Claude Code or Codex, never a shell, in a group named after it; you approve what they ask, "
      "as for any agent. It writes only to its own sessions, and in words (no slash command, no « ! » line), or to "
      "one you lend it. <b>Remove…</b> cuts it at once; closing the terminal stops the tunnel too."),
     ],
    [("<code>doctor</code> says the key is refused.", "The key must belong to the organisation that owns the "
      "tunnel, with the right to use tunnels."),
     ("ChatGPT says the tool does not answer.", "The terminal where <code>run</code> runs was closed, or the app "
      "is closed: start them again. The card's last call says whether anything came through."),
     ("ChatGPT sees the sessions but cannot start one.", "Its level is <b>◉ Reads</b>, or no repository is ticked "
      "for it, or it asked for a shell: the answer it got says which."),
     ("ChatGPT shows four tools, or misses one after an update.", "Four is the « Reads » level; « Drives » has "
      "sixteen. After an update of Agent Manager, the tunnel's MCP process still runs the old code: stop "
      "<code>run</code> with Ctrl+C and start it again, then refresh the connector in ChatGPT's settings, which keeps "
      "the list it read last.")],
    [("Clients from outside", "docs.html#mcp-clients"), ("MCP examples", "docs.html#mcp-examples"),
     ("Agent Manager's MCP server", "docs.html#mcp")])

guide(
    "chatgpt-strict", "Let ChatGPT start a session with everything on", "Agents", 4,
    "Have ChatGPT start a Claude Code session that must have Remote Control, the Second Brain, its journal and "
    "Loop0, or not start at all, and check afterwards what it really got.",
    ["ChatGPT connected at <b>▶ Drives</b>, with a repository ticked "
     "(<a href=\"#chatgpt\">Let ChatGPT see and drive your agents</a>)",
     "Second Brain GD running; a server named <code>loop0</code> in <b>⌁ MCP</b>, if you want Loop0"],
    [("In <b>◐ › Connect other tools</b>, on ChatGPT's card, tick what its sessions start with: <b>Second "
      "Brain</b>, <b>documents itself</b>, <b>Remote Control</b>, and <b>loop0</b> under <i>MCP servers it may "
      "give them</i>.",
      "These are its defaults and its ceiling: ChatGPT may turn one off for a session, never on beyond them. It "
      "reads them with <code>my_profile</code>, where loop0 is allowed and opt-in."),
     ("Ask ChatGPT: <span class=\"say\">Start a Claude Code session in acme-store to add gift cards to the "
      "checkout, with Remote Control, the Second Brain, documenting and Loop0 required.</span>",
      "It calls <code>start_session</code> with <code>\"loop0\": true</code> and <code>require</code>: the session "
      "starts with all four on, in a group named after ChatGPT, or it is not started at all and ChatGPT says why. "
      "Then ask <span class=\"say\">What did that session really get?</span>: <code>session_status</code> keeps "
      "apart what was requested, what was applied, and each connection, verified or not."),
     ],
    [("ChatGPT says « not started, required but not allowed: remote ».", "Remote Control is not ticked on its "
      "card: tick it and ask again. The refused call made nothing: no terminal, no branch, no key."),
     ("« loop0: no MCP server named loop0 ».", "Add it in <b>⌁ MCP</b> under exactly that name, then tick it on "
      "the card."),
     ("« the Second Brain is not answering ».", "Start Second Brain GD on the same computer, then ask again."),
     ("Remote Control and loop0 stay « unverified ».", "By design: Agent Manager cannot see claude.ai's side nor "
      "the agent's MCP connection. Look on claude.ai/code or the Claude app; the agent calling loop0 is the proof. "
      "The Second Brain turns « verified » once its key was used.")],
    [("Launch options asked, required, verified", "docs.html#launch-options"), ("MCP examples", "docs.html#mcp-examples"),
     ("What its sessions start with", "docs.html#client-profile")])

guide(
    "chatgpt-provision", "Let ChatGPT make a new project", "Agents", 5,
    "Let ChatGPT create a private GitHub repository in a folder you chose, connected with its own deploy key, "
    "then start a session there. Off until you allow it, twice.",
    ["ChatGPT connected at <b>▶ Drives</b> (<a href=\"#chatgpt\">Let ChatGPT see and drive your agents</a>)",
     "Your own <code>gh</code> logged in: the band at the top of <b>⎇ Repos</b> says so (<b>Log in with gh…</b>)"],
    [("In <b>⎇ Repos</b>, under <b>⤓ Provisioning by clients</b>, type the folder where new projects go (for "
      "example <code>C:\\Git2026</code>), keep <b>public allowed</b> off, and press <b>Save</b>.",
      "The band says where, private only, and whether deploy keys may push. With no folder, provisioning is off "
      "for every client."),
     ("On ChatGPT's card in <b>◐ › Connect other tools</b>, tick <b>provisions repositories</b> and confirm. "
      "Then ask ChatGPT: <span class=\"say\">Plan a private repository named status-page, and make it if the "
      "plan is ready.</span>",
      "The question says what you allow: new repositories under your account, in your folders, each with its own "
      "key, nothing existing touched. ChatGPT calls <code>provision_plan</code> (eleven checks, nothing changed), "
      "then <code>provision_repo</code>: the repository, its folder, its key (only the public key goes to GitHub), "
      "GitHub's host key, the clone. The repository is then ticked for it, ready for <code>start_session</code>."),
     ],
    [("The plan is not ready.", "Each failed check says what to do: tick <b>provisions repositories</b>, name a "
      "folder, log gh in, or choose a name that is free on GitHub and in the folder."),
     ("It stopped midway (« partial »).", "The answer names the step and why. Fix it, then ask ChatGPT to call "
      "<code>provision_repo</code> again with the same name: it goes on from that step, and never makes the "
      "repository twice."),
     ("A session there cannot push.", "Its deploy key reads only: <b>deploy keys write</b> was off. Check it in "
      "the band for the next projects; for this one, tick <i>Allow write access</i> on GitHub."),
     ("You want it gone.", "That is yours, by hand: delete the repository on GitHub, <b>Disconnect</b> it in "
      "Repos, remove its folder. No tool deletes a repository.")],
    [("New projects", "docs.html#client-provision"), ("MCP examples", "docs.html#mcp-examples"),
     ("Repositories and their keys", "docs.html#repos")],
    real=False)

guide(
    "brain-document", "A session that documents itself in the Brain", "Second Brain", 4,
    "Start an agent that reads where the project stands in your Second Brain, then proposes your words, its decisions "
    "and a journal as it works.",
    ["<b>Second Brain GD</b> running on the same "
     "computer: the status bar says <i>✦ Second Brain connected</i>"],
    [("In New session, keep <b>Share the Second Brain</b> ticked and tick <b>↳ Document this session in the Brain as "
      "it works</b>.",
      "The session gets a Brain key of its own, at the « propose » level: it can read and search, and what it "
      "proposes waits for the Brain's archivist."),
     ("Start it.",
      "Its card shows <i>✦ Brain</i> and its header <i>shares the Second Brain</i>. Before changing anything, the "
      "agent reads the project card, the last journal and the open questions, and checks them against "
      "<code>git log</code>."),
     ("Open <b>◐ › Keys</b>.",
      "Under <i>Second Brain keys made by Agent Manager</i>, one key per session, with its calls. A key nothing uses "
      "any more can be revoked; removing a session revokes its key."),
     ("In your Second Brain, open <b>AI tools and your Brain</b>.",
      "What sessions proposed: your directives, their decisions, a journal at each commit, each with who proposed it "
      "and why. Approve, reject, or let the archivist file them with your rules."),
     ],
    [("The Brain options are greyed out.", "Second Brain is not running, or not found: the status bar says why."),
     ("Document is greyed out.", "Claude Code only for now, on this computer.")],
    [("Second Brain", "docs.html#brain")])

guide(
    "remote-control", "Follow a session from your phone", "Agents", 2,
    "Keep an eye on a Claude Code session, and answer it, from claude.ai/code or the Claude app while you are away.",
    ["Claude Code signed in with a Claude account that has Remote Control"],
    [("In New session, keep <b>Remote Control: also on claude.ai/code and the Claude app</b> ticked (it is on by "
      "default for Claude Code).",
      "The session is started with Claude Code's own Remote Control, under the name <i>Group · Session</i>, so you "
      "recognise it on the other side."),
     ("Start it, then open claude.ai/code or the Claude app on your phone.",
      "Its card shows <i>⇄ claude.ai</i>. The same conversation is there, live: read it, answer it. Back at your "
      "desk, the terminal shows what happened."),
     ],
    [("The session is not on claude.ai.", "Remote Control is Claude Code's own feature and needs your Claude "
      "account to have it. Untick it for sessions that should stay on this computer only.")],
    [("Remote Control", "docs.html#remote-control")])

guide(
    "sandbox", "Run an agent in a cloud sandbox", "Cloud", 6,
    "Give an agent a throw-away machine on Fly.io, see what it costs as it runs, and keep a budget that only pauses.",
    ["A Fly.io account and its API token in <b>◐ › Keys</b>",
     "An Anthropic API key (Claude Code) or OpenAI key (Codex) in Keys, for the agent in the cloud"],
    [("Open <b>☁ Cloud</b>.",
      "Three steps: the image (what it holds: Ubuntu, tmux, git, Claude Code, Codex), deploy with an estimate first, "
      "and this month's costs against your budget. Below, a live card per sandbox: the machine, the SSH tunnel and "
      "its latency, the branch, files not committed, commits not pushed, and what it cost today."),
     ("Click <b>A machine + an agentic coding session</b>, or pick <b>☁ A cloud sandbox</b> under <b>Where</b> in New "
      "session.",
      "The same dialog as for this computer. The machine starts in about 30 seconds; the session's terminal is the "
      "agent's terminal in the cloud, through an SSH tunnel. It reaches your Second Brain through that tunnel, with a "
      "key of its own."),
     ],
    [("Deploy is refused.", "The month's budget is reached: raise it, or wait. Budgets and caps only pause machines, "
      "never destroy them."),
     ("Costs differ from Fly's invoice.", "Agent Manager measures running time from Fly's machine history × the "
      "published price. The invoice stays on Fly's dashboard.")],
    [("Cloud sandboxes", "docs.html#sandboxes"), ("Keys", "docs.html#keys")], real=False)

guide(
    "make-it-yours", "Themes and shortcuts", "Start", 2,
    "Pick a look among seven themes and change any shortcut.",
    [],
    [("Click <b>View ▾</b> at the top (it reads <b>Focus ▾</b> or <b>Grid ▾</b>) and pick a theme, or type "
      "<span class=\"say\">theme</span> in the command palette.",
      "Seven themes, the same as Second Brain's, each shown in its own colours. The window changes at once and the "
      "panel stays open, so you can try them one after the other. Interface and terminal colours change together. "
      "Here, Neon."),
     ("Open <b>◐ › Shortcuts</b>, click an action, and press the new key.",
      "Every shortcut, and the voice keys (hold to talk). With <kbd>Shift</kbd> added, they also work inside a "
      "terminal."),
     ],
    [], [("Shortcuts", "docs.html#shortcuts")], real=False)

def by_id(gid: str) -> dict:
    for g in GUIDES:
        if g["id"] == gid:
            return g
    raise SystemExit(f"no guide {gid}")


if __name__ == "__main__":
    if "--ids" in sys.argv:
        print(" ".join(g["id"] for g in GUIDES))
    elif "--check" in sys.argv:
        bad = 0
        for g in GUIDES:
            have = len(list((ROOT / "public" / "assets" / "howto" / g["id"]).glob("*.webp")))
            ok = have == len(g["steps"])
            bad += not ok
            print(f"{'ok ' if ok else 'BAD'} {g['id']}: {have} screenshots, {len(g['steps'])} steps")
        sys.exit(1 if bad else 0)
