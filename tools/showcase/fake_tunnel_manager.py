#!/usr/bin/env python3
"""A stand-in for MCP Tunnel Manager's command line, for the showcase captures only (Loop 59): fictional tunnels, the
JSON shapes of `list --json`, `external --json` and `status NAME --json` as the manager's code fixes them
(2026-12-20). It starts, stops and reaches nothing: an action only says what it would do."""
import json
import sys

LIST = [
    {"name": "docs-site", "tunnel_id": "tunnel_6a1f0c2e9d7b", "managed": True, "kind": "managed", "adopted_pid": None,
     "lapsed": None, "mcp": "http://127.0.0.1:7410/mcp", "key_source": "keyring", "health_url": "http://127.0.0.1:41873",
     "standing": {"stage": "managed", "how": "managed", "label": "managed", "ready_to_manage": True, "can_stop": True,
                  "can_restart": True, "missing": [], "lapsed": None}},
    {"name": "recipes-api", "tunnel_id": "tunnel_93be47aa0c15", "managed": True, "kind": "managed", "adopted_pid": None,
     "lapsed": None, "mcp": "http://127.0.0.1:7420/mcp", "key_source": "env:SHOWCASE", "health_url": "http://127.0.0.1:41901",
     "standing": {"stage": "managed", "how": "managed", "label": "managed", "ready_to_manage": True, "can_stop": True,
                  "can_restart": True, "missing": [], "lapsed": None}},
    {"name": "notes-brain", "tunnel_id": "tunnel_0d44c8e1f2a6", "managed": False, "kind": "watched", "adopted_pid": None,
     "lapsed": None, "mcp": None, "key_source": "", "health_url": "http://127.0.0.1:18771",
     "standing": {"stage": "registered", "how": "watched", "label": "watched", "ready_to_manage": False, "can_stop": False,
                  "can_restart": False, "missing": [], "lapsed": None}},
]
EXTERNAL = {"instances": [
    {"pid": 2311, "kind": "managed", "registered_as": "docs-site", "tunnel": "tunnel_6a1f", "health_url": "http://127.0.0.1:41873",
     "verdict": "healthy", "live": True, "ready": True, "version": "0.9.4"},
    {"pid": 2390, "kind": "watched", "registered_as": "notes-brain", "tunnel": "tunnel_0d44", "health_url": "http://127.0.0.1:18771",
     "verdict": "mcp_down", "live": True, "ready": False, "version": "0.9.4", "reason": "its MCP server does not answer"},
    {"pid": 2477, "kind": "external", "registered_as": None, "tunnel": "tunnel_c3d9", "health_url": "http://127.0.0.1:8080",
     "verdict": "healthy", "live": True, "ready": True, "version": "0.9.2", "found_by": "proc"}],
    "limits": [], "requests": []}
STATUS = {"docs-site": {"verdict": "healthy", "live": True, "ready": True, "version": "0.9.4", "uptime_seconds": 18240},
          "recipes-api": {"verdict": "stopped", "live": False, "ready": False, "reason": "not running"},
          "notes-brain": {"verdict": "mcp_down", "live": True, "ready": False, "version": "0.9.4",
                          "reason": "its MCP server does not answer"}}
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "list":
    print(json.dumps(LIST))
elif cmd == "external":
    print(json.dumps(EXTERNAL))
elif cmd == "status":
    print(json.dumps(STATUS.get(sys.argv[2], {"verdict": "unreachable"})))
elif cmd in ("start", "stop", "restart"):
    print(f"(showcase stand-in) would {cmd} {sys.argv[2]}")
else:
    sys.exit(1)
