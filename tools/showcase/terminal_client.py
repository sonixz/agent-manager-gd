#!/usr/bin/env python3
"""Loop 56 showcase: what ChatGPT does, through the same MCP server OpenAI's tunnel starts (mcp_agents.py --client).
Starts a governed terminal, runs a refused command and an allowed one, opens the stand-in TUI and moves in it.
Usage: terminal_client.py <client id> <repo id>   (AGMGD_HOME and AGMGD_PORT from the environment)"""
import json
import os
import subprocess
import sys

AGENTS_MCP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine", "mcp_agents.py")


def mcp(cid, calls):
    msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}]
    msgs += [{"jsonrpc": "2.0", "id": i + 1, "method": "tools/call", "params": {"name": n, "arguments": a}} for i, (n, a) in enumerate(calls)]
    out = subprocess.run([sys.executable, AGENTS_MCP, "--client", cid], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                         capture_output=True, text=True, timeout=120)
    replies = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
    return [json.loads(replies[i + 1]["result"]["content"][0]["text"]) for i in range(len(calls))]


def main():
    cid, rid = sys.argv[1], sys.argv[2]
    start, = mcp(cid, [("start_terminal", {"repo": rid, "name": "Tunnels", "cols": 110, "rows": 30})])
    sid = start["id"]
    results = mcp(cid, [("terminal_run", {"id": sid, "command": "cat README.md | head"}),
                        ("terminal_run", {"id": sid, "command": "git log --oneline -3"}),
                        ("terminal_run", {"id": sid, "command": "tunnels", "wait_s": 2}),
                        ("terminal_keys", {"id": sid, "keys": ["Down"]})])
    print(json.dumps({"session": sid, "refused": results[0].get("error", ""), "git_exit": results[1].get("exit"),
                      "tui": results[2].get("state"), "keys": results[3].get("ok")}))


if __name__ == "__main__":
    main()
