# Loop 56 · demo transcript: MCP Tunnel Manager in a governed terminal

Run on 2026-12-05 with `python3 tools/demo_terminal.py <mcp-tunnel-manager's .venv/bin/mcp-tunnel-manager> mcp-tunnel-manager`:
an isolated engine (port 18793, tmux socket `agmgd-demo56`, temporary data folder and HOME, Second Brain off), the
real MCP Tunnel Manager (tunnel-client 0.0.21 seen), the calls made through `mcp_agents.py --client` as OpenAI's
tunnel does. Redacted: temporary paths shortened to `<tmp>`, process ids to `<pid>`, the owner's local health ports and tunnel profile name to `<port>` and `<name>`. The dashboard's read-only
discovery (`/proc`, then GET /health) saw the owner's two running tunnel-client processes; nothing was started,
stopped, adopted or imported (the client only pressed `q`). The owner's tmux server had 11 sessions before and after.

## my_profile before the owner allows anything

```json
{
 "on": false,
 "why": "the owner has not ticked « opens terminals » in this client's card",
 "programs": [],
 "basics": [],
 "git_subcommands": [],
 "repos": [],
 "rules": "one program and its arguments per command, no shell: no pipes, redirections, ; && $(…) ` * ? ~ or several lines; paths stay inside the repository; secret files are refused"
}
```

## start_terminal before

```json
{
 "error": "terminals are off for you: the owner has not ticked « opens terminals » in this client's card"
}
```

## my_profile after

```json
{
 "on": true,
 "why": "",
 "programs": [
  {
   "name": "mcp-tunnel-manager",
   "args": false,
   "interactive": true,
   "timeout_s": 0
  }
 ],
 "basics": [
  "cat",
  "git",
  "head",
  "ls",
  "pwd",
  "tail",
  "wc"
 ],
 "git_subcommands": [
  "status",
  "log",
  "diff",
  "show",
  "branch",
  "rev-parse",
  "ls-files",
  "remote"
 ],
 "repos": [
  "06f20072"
 ],
 "rules": "one program and its arguments per command, no shell: no pipes, redirections, ; && $(…) ` * ? ~ or several lines; paths stay inside the repository; secret files are refused"
}
```

## start_terminal

```json
{
 "id": "25935039",
 "name": "Tunnels",
 "running": true,
 "state": "idle",
 "folder": ".",
 "repo": "06f20072",
 "current": null,
 "last": {},
 "history": [],
 "screen": "Governed terminal · Agent Manager GD · in <tmp>/home/code/ops\nRuns one allowlisted program at a time, without a shell. Every command is checked and logged.\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n",
 "programs": [
  "mcp-tunnel-manager",
  "cat",
  "git",
  "head",
  "ls",
  "pwd",
  "tail",
  "wc"
 ],
 "note": "a governed terminal, not a shell: terminal_run sends one allowlisted program and its arguments; read_screen shows it; terminal_keys presses keys in a program that runs"
}
```

## terminal_run ls | sh

```json
{
 "error": "no pipes, redirections or chaining (|): one program per command, there is no shell here"
}
```

## terminal_run git log --oneline

```json
{
 "accepted": true,
 "seq": 1796489766280,
 "program": "git",
 "timeout_s": 30,
 "interactive": false,
 "state": "ended",
 "screen": "Governed terminal · Agent Manager GD · in <tmp>/home/code/ops\nRuns one allowlisted program at a time, without a shell. Every command is checked and logged.\n\n── 11:56:06 · ChatGPT runs: git log --oneline  (in ., at most 30 s)\n945b234 (HEAD -> main) start\n── exit 0 · 0.0 s\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n",
 "exit": 0,
 "timed_out": false,
 "seconds": 0.01
}
```

## terminal_run mcp-tunnel-manager

```json
{
 "accepted": true,
 "seq": 1796489766668,
 "program": "mcp-tunnel-manager",
 "timeout_s": null,
 "interactive": true,
 "state": "running",
 "screen": " ⭘                 MCP Tunnel Manager — local MCP servers → ChatGPT, through OpenAI's tunnel-client                     \n                                                                                                                        \n  No tunnel registered yet. 2 tunnel-client running here: shown below, read-only and not registered.                    \n                                                                                                                        \n────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n Discovered here, not registered · read-only · 2 tunnel-client · e rescans · never started, stopped or imported from    \n here                                                                                                                   \n PID      Verdict    Live  Ready  Version  Health                  Found by                  Tunnel                     \n <pid>  ● healthy  yes   yes    0.0.21   http://127.0.0.1:<port>  its own listening socket                             \n <pid>  ● healthy  yes   yes    0.0.21   http://127.0.0.1:<port>   its own listening socket                             \n────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n pid <pid>  discovered · not registered · read-only                                                                   \n   health    http://127.0.0.1:<port> (its own listening socket)                                                          \n   verdict   healthy  live yes  ready yes  tunnel-client 0.0.21                                                         \n   tunnel    profile <name> · `run`                                                                                      \n   watch it  mcp-tunnel-manager add <name> tunnel_YOUR_TUNNEL_ID --health-url http://127.0.0.1:<port>                     \n   import it mcp-tunnel-manager import <pid> <name> --mcp-url URL --key SOURCE                                         \n────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n Not registered: no timeline is kept for it.                                                                            \n To watch it (read-only), type in a terminal:                                                                           \n   mcp-tunnel-manager add <name> tunnel_YOUR_TUNNEL_ID --health-url http://127.0.0.1:<port>                               \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n r Refresh  s Start  x Stop  R Restart  n Add  m Edit  d Remove  u Undo  a Adopt  i Import  D Delete on Open▏^p palette \n"
}
```

## read_screen

```json
{
 "text": " ⭘                 MCP Tunnel Manager — local MCP servers → ChatGPT, through OpenAI's tunnel-client                     \n                                                                                                                        \n  No tunnel registered yet. 2 tunnel-client running here: shown below, read-only and not registered.                    \n                                                                                                                        \n────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n Discovered here, not registered · read-only · 2 tunnel-client · e rescans · never started, stopped or imported from    \n here                                                                                                                   \n PID      Verdict    Live  Ready  Version  Health                  Found by                  Tunnel                     \n <pid>  ● healthy  yes   yes    0.0.21   http://127.0.0.1:<port>  its own listening socket                             \n <pid>  ● healthy  yes   yes    0.0.21   http://127.0.0.1:<port>   its own listening socket                             \n────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n pid <pid>  discovered · not registered · read-only                                                                   \n   health    http://127.0.0.1:<port> (its own listening socket)                                                          \n   verdict   healthy  live yes  ready yes  tunnel-client 0.0.21                                                         \n   tunnel    profile <name> · `run`                                                                                      \n   watch it  mcp-tunnel-manager add <name> tunnel_YOUR_TUNNEL_ID --health-url http://127.0.0.1:<port>                     \n   import it mcp-tunnel-manager import <pid> <name> --mcp-url URL --key SOURCE                                         \n────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n Not registered: no timeline is kept for it.                                                                            \n To watch it (read-only), type in a terminal:                                                                           \n   mcp-tunnel-manager add <name> tunnel_YOUR_TUNNEL_ID --health-url http://127.0.0.1:<port>                               \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n                                                                                                                        \n r Refresh  s Start  x Stop  R Restart  n Add  m Edit  d Remove  u Undo  a Adopt  i Import  D Delete on Open▏^p palette \n"
}
```

## terminal_keys q

```json
{
 "ok": true,
 "state": "idle",
 "last": {
  "seq": 1796489766668,
  "line": "mcp-tunnel-manager",
  "exit": 0,
  "signal": null,
  "timed_out": false,
  "seconds": 8.73,
  "at": 1796489775.5609996
 },
 "screen": "Governed terminal · Agent Manager GD · in <tmp>/home/code/ops\nRuns one allowlisted program at a time, without a shell. Every command is checked and logged.\n\n── 11:56:06 · ChatGPT runs: git log --oneline  (in ., at most 30 s)\n945b234 (HEAD -> main) start\n── exit 0 · 0.0 s\n\n── 11:56:06 · ChatGPT runs: mcp-tunnel-manager  (in .)\n── exit 0 · 8.7 s\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n"
}
```

## terminal_status

```json
{
 "id": "25935039",
 "name": "Tunnels",
 "running": true,
 "state": "idle",
 "folder": ".",
 "repo": "06f20072",
 "current": null,
 "last": {
  "seq": 1796489766668,
  "line": "mcp-tunnel-manager",
  "exit": 0,
  "signal": null,
  "timed_out": false,
  "seconds": 8.73,
  "at": 1796489775.5609996
 },
 "history": [
  {
   "seq": 1796489766280,
   "line": "git log --oneline",
   "exit": 0,
   "signal": null,
   "timed_out": false,
   "seconds": 0.01,
   "at": 1796489766.4302187,
   "by": "client:4514491ab7"
  },
  {
   "seq": 1796489766668,
   "line": "mcp-tunnel-manager",
   "exit": 0,
   "signal": null,
   "timed_out": false,
   "seconds": 8.73,
   "at": 1796489775.5609996,
   "by": "client:4514491ab7"
  }
 ],
 "screen": "Governed terminal · Agent Manager GD · in <tmp>/home/code/ops\nRuns one allowlisted program at a time, without a shell. Every command is checked and logged.\n\n── 11:56:06 · ChatGPT runs: git log --oneline  (in ., at most 30 s)\n945b234 (HEAD -> main) start\n── exit 0 · 0.0 s\n\n── 11:56:06 · ChatGPT runs: mcp-tunnel-manager  (in .)\n── exit 0 · 8.7 s\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n"
}
```

## stop_session

```json
{
 "stopped": [
  {
   "id": "25935039",
   "name": "Tunnels",
   "at": 1796489777.9824548,
   "by_name": "ChatGPT",
   "reason": "demo done",
   "final": {
    "activity": "idle",
    "message": "last: exit 0",
    "conversation": "",
    "pending_approval": false,
    "screen": "Governed terminal · Agent Manager GD · in <tmp>/home/code/ops\nRuns one allowlisted program at a time, without a shell. Every command is checked and logged.\n\n── 11:56:06 · ChatGPT runs: git log --oneline  (in ., at most 30 s)\n945b234 (HEAD -> main) start\n── exit 0 · 0.0 s\n\n── 11:56:06 · ChatGPT runs: mcp-tunnel-manager  (in .)\n── exit 0 · 8.7 s"
   }
  }
 ],
 "note": "ended, nothing deleted: resume or restart_session brings each one back on its conversation"
}
```

## audit (owner)

```json
{
 "answer": [
  {
   "at": 1796489765.6404245,
   "owner": true,
   "policy": {
    "programs": [
     "mcp-tunnel-manager"
    ],
    "basics": true,
    "repos": [
     "06f20072"
    ]
   }
  },
  {
   "at": 1796489765.989202,
   "client": "4514491ab7",
   "client_name": "ChatGPT",
   "session": "25935039",
   "started": true,
   "repo": "06f20072",
   "folder": "."
  },
  {
   "at": 1796489766.2594135,
   "client": "4514491ab7",
   "session": "25935039",
   "line": "ls | sh",
   "accepted": false,
   "rule": "no pipes, redirections or chaining (|): one program per command, there is no shell here"
  },
  {
   "at": 1796489766.2803836,
   "client": "4514491ab7",
   "session": "25935039",
   "line": "git log --oneline",
   "accepted": true,
   "program": "git",
   "seq": 1796489766280,
   "timeout_s": 30
  },
  {
   "at": 1796489766.668682,
   "client": "4514491ab7",
   "session": "25935039",
   "line": "mcp-tunnel-manager",
   "accepted": true,
   "program": "mcp-tunnel-manager",
   "seq": 1796489766668,
   "timeout_s": 0
  },
  {
   "at": 1796489775.2688544,
   "client": "4514491ab7",
   "session": "25935039",
   "keys": [],
   "text_chars": 1,
   "line": "q",
   "program": "mcp-tunnel-manager"
  }
 ]
}
```
