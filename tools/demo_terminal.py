"""Loop 56 demo: a client opens a governed terminal, runs a TUI in it and reads its screen, through the same MCP server
OpenAI's tunnel starts (mcp_agents.py --client). Everything is throw-away and isolated from the owner's own setup:

- its own engine (port 18793), data folder, tmux server (socket agmgd-demo56) and HOME, all in a temporary folder;
- no Second Brain (AGMGD_BRAIN=off), no network, no key, no OpenAI credential;
- the program runs with that temporary HOME, so a tunnel manager sees no tunnel of the owner's and starts none.

  python3 tools/demo_terminal.py <absolute path of the TUI program> [its name]
  e.g. python3 tools/demo_terminal.py ~/git/mcp-tunnel-manager/.venv/bin/mcp-tunnel-manager mcp-tunnel-manager

It prints the transcript (each MCP call and its answer, screens included) as JSON lines, then removes everything."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_MCP = os.path.join(REPO, "engine", "mcp_agents.py")
PORT, SOCKET = 18793, "agmgd-demo56"


def owner(home, method, path, body=None):
    with open(os.path.join(home, "runtime", "api_token")) as f:
        token = f.read().strip()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def client(env, cid, calls):
    msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}]
    msgs += [{"jsonrpc": "2.0", "id": i + 1, "method": "tools/call", "params": {"name": n, "arguments": a}}
             for i, (n, a) in enumerate(calls)]
    out = subprocess.run([sys.executable, AGENTS_MCP, "--client", cid], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                         capture_output=True, text=True, env=env, timeout=120)
    replies = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
    return [json.loads(replies[i + 1]["result"]["content"][0]["text"]) for i in range(len(calls))]


def main():
    if len(sys.argv) < 2 or not os.path.isabs(sys.argv[1]):
        print(__doc__)
        return 2
    program, name = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "tui")
    tmp = tempfile.mkdtemp(prefix="agmgd-demo56-")
    home = os.path.join(tmp, "home")
    data = os.path.join(tmp, "data")
    work = os.path.join(home, "code", "ops")
    os.makedirs(work)
    git = ["git", "-C", work, "-c", "user.name=demo", "-c", "user.email=demo@example.com"]
    subprocess.run(git[:3] + ["init", "-q", "-b", "main"], check=True)
    with open(os.path.join(work, "README.md"), "w") as f:
        f.write("# ops\nA throw-away repository for the governed terminal demo.\n")
    subprocess.run(git + ["add", "."], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "start"], check=True)
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": home, "USER": os.environ.get("USER", "demo"),
           "LANG": "C.UTF-8", "TERM": "xterm-256color", "AGMGD_HOME": tmp, "AGMGD_PORT": str(PORT),
           "AGMGD_TMUX_SOCKET": SOCKET, "AGMGD_BRAIN": "off", "AGMGD_KEYS_PLAIN": "1"}
    eng = subprocess.Popen([sys.executable, "-m", "engine", "--port", str(PORT), "--socket", SOCKET], cwd=REPO, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log = []

    def say(step, data):
        log.append({"step": step, **({"answer": data} if not isinstance(data, dict) else data)})
        print(json.dumps(log[-1], ensure_ascii=False), flush=True)

    try:
        for line in eng.stdout:
            if "engine ready" in line:
                break
        repo = owner(tmp, "POST", "/repos", {"url": "git@github.com:example/ops.git", "local_path": work})
        rid = repo["id"]
        gpt = owner(tmp, "POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "edits", "repos": [rid]})
        cid = gpt["id"]
        cenv = {**env, "AGMGD_HOME": tmp}
        say("my_profile before the owner allows anything", client(cenv, cid, [("my_profile", {})])[0].get("terminal"))
        say("start_terminal before", client(cenv, cid, [("start_terminal", {"repo": rid})])[0])
        owner(tmp, "POST", "/terminal-policy", {"policy": {"programs": [{"name": name, "path": program, "interactive": True}],
                                                           "basics": True, "repos": [rid]}})
        owner(tmp, "POST", f"/mcp-clients/{cid}/set", {"profile": {"terminal": True}})
        say("my_profile after", client(cenv, cid, [("my_profile", {})])[0].get("terminal"))
        start = client(cenv, cid, [("start_terminal", {"repo": rid, "name": "Tunnels", "cols": 120, "rows": 34})])[0]
        sid = start["id"]
        say("start_terminal", start)
        r = client(cenv, cid, [("terminal_run", {"id": sid, "command": "ls | sh"}),
                               ("terminal_run", {"id": sid, "command": "git log --oneline"}),
                               ("terminal_run", {"id": sid, "command": name, "wait_s": 4})])
        for step, x in zip(("terminal_run ls | sh", "terminal_run git log --oneline", "terminal_run " + name), r):
            say(step, x)
        time.sleep(4)   # a Textual app draws in a second or two
        say("read_screen", client(cenv, cid, [("read_screen", {"id": sid, "lines": 40})])[0])
        say("terminal_keys q", client(cenv, cid, [("terminal_keys", {"id": sid, "text": "q"})])[0])
        time.sleep(2)
        say("terminal_status", client(cenv, cid, [("terminal_status", {"id": sid})])[0])
        say("stop_session", client(cenv, cid, [("stop_session", {"id": sid, "reason": "demo done"})])[0])
        say("audit (owner)", owner(tmp, "GET", "/terminal-policy")["audit"])
    finally:
        eng.terminate()
        try:
            eng.wait(timeout=10)
        except subprocess.TimeoutExpired:
            eng.kill()
        # its own tmux server only: never the owner's (no TMUX variable, its own socket name)
        subprocess.run(["tmux", "-L", SOCKET, "kill-server"], env={k: v for k, v in os.environ.items() if not k.startswith("TMUX")},
                       capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
