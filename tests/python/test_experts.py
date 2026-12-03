"""Loop 44: experts and their skills. The outside source is a local git repository reached through an https address
that git itself redirects (url.<base>.insteadOf): the real download path, nothing leaves this computer."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from engine.experts import Experts, front_matter
from engine.sessions import Sessions
from engine.store import Store
from engine.tmux import Tmux

URL = "https://skills.example.test/anthropics/skills.git"
APACHE = "                                 Apache License\n                           Version 2.0, January 2004\n"


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)


def skill_md(name, desc):
    return f"---\nname: {name}\ndescription: {desc}\nlicense: Complete terms in LICENSE.txt\n---\n\n# {name}\n\nDo it well.\n"


class FrontMatterTest(unittest.TestCase):
    def test_the_standard_fields_quoted_and_folded(self):
        fm = front_matter('---\nname: pdf\ndescription: "Read: and write PDFs"\nlicense: >\n  Proprietary.\n  See LICENSE.txt\n---\nbody')
        self.assertEqual(fm, {"name": "pdf", "description": "Read: and write PDFs", "license": "Proprietary. See LICENSE.txt"})
        self.assertEqual(front_matter("no front matter"), {})


class ExpertsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-exp-")
        self.upstream = os.path.join(self.tmp, "upstream")
        os.makedirs(self.upstream)
        git(self.upstream, "init", "-q", "-b", "main")
        write(os.path.join(self.upstream, "skills", "frontend-design", "SKILL.md"), skill_md("frontend-design", "Design interfaces"))
        write(os.path.join(self.upstream, "skills", "frontend-design", "LICENSE.txt"), APACHE)
        write(os.path.join(self.upstream, "skills", "pdf", "SKILL.md"), skill_md("pdf", "PDF files"))
        write(os.path.join(self.upstream, "skills", "pdf", "scripts", "fill.py"), "print('x')\n")
        write(os.path.join(self.upstream, "skills", "pdf", "LICENSE.txt"), "All rights reserved.\n")
        write(os.path.join(self.upstream, "README.md"), "skills\n")
        git(self.upstream, "add", "-A")
        git(self.upstream, "commit", "-q", "-m", "first")
        # git sends the https address to the local repository: the clone path is the real one
        self.old_env = {k: os.environ.get(k) for k in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0")}
        os.environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{self.upstream}.insteadOf", GIT_CONFIG_VALUE_0=URL)
        self.home = os.path.join(self.tmp, "home")
        self.x = Experts(self.home)
        self.src = {"id": "anthropic", "url": URL, "path": "skills", "title": "Anthropic's skills"}

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_source_is_downloaded_only_when_confirmed_and_pinned(self):
        with self.assertRaises(ValueError):
            self.x.add_source(self.src, confirmed=False)
        with self.assertRaises(ValueError):
            self.x.add_source({**self.src, "url": "git@github.com:a/b.git"}, confirmed=True)   # https only
        st = self.x.add_source(self.src, confirmed=True)
        head = subprocess.run(["git", "-C", self.upstream, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(st["sources"][0]["commit"], head)
        lock = json.load(open(os.path.join(self.x.root(), "sources.lock")))
        self.assertEqual(lock["sources"][0]["url"], URL)
        by = {s["id"]: s for s in st["skills"]}
        self.assertEqual(set(by), {"anthropic/frontend-design", "anthropic/pdf"})
        self.assertEqual(by["anthropic/frontend-design"]["license"], "Apache-2.0")
        self.assertEqual(by["anthropic/pdf"]["license"], "its own terms (LICENSE.txt)")
        self.assertEqual((by["anthropic/pdf"]["script_count"], by["anthropic/pdf"]["scripts"]), (1, ["scripts/fill.py"]))
        self.assertEqual(by["anthropic/frontend-design"]["script_count"], 0)
        self.assertIn("Do it well", self.x.skill("anthropic/pdf")["text"])
        write(os.path.join(self.x.root(), "skills", "discord-moderation", "SKILL.md"), skill_md("discord-moderation", "Moderate"))
        self.assertIn("own/discord-moderation", {s["id"] for s in self.x.skills()})

    def test_updates_are_shown_skill_by_skill_and_applied_only_on_ok(self):
        self.x.add_source(self.src, confirmed=True)
        pinned = self.x.sources()[0]["commit"]
        write(os.path.join(self.upstream, "skills", "frontend-design", "run.sh"), "echo hi\n")    # a script appears
        write(os.path.join(self.upstream, "skills", "xlsx", "SKILL.md"), skill_md("xlsx", "Sheets"))  # a new skill
        shutil.rmtree(os.path.join(self.upstream, "skills", "pdf"))                                  # one goes
        git(self.upstream, "add", "-A")
        git(self.upstream, "commit", "-q", "-m", "second")
        up = self.x.check_updates("anthropic")
        kinds = {c["skill"]: c for c in up["changes"]}
        self.assertEqual(kinds["xlsx"]["kind"], "new skill")
        self.assertEqual(kinds["pdf"]["kind"], "removed")
        self.assertEqual((kinds["frontend-design"]["kind"], kinds["frontend-design"]["scripts"]), ("changed", ["run.sh"]))
        self.assertEqual(self.x.sources()[0]["commit"], pinned)                     # nothing used has changed yet
        self.assertIn("anthropic/pdf", {s["id"] for s in self.x.skills()})
        with self.assertRaises(ValueError):
            self.x.update("anthropic", up["latest"], confirmed=False)
        self.x.update("anthropic", up["latest"], confirmed=True)
        self.assertEqual(self.x.sources()[0]["commit"], up["latest"])
        self.assertEqual({s["id"] for s in self.x.skills()}, {"anthropic/frontend-design", "anthropic/xlsx"})
        self.assertEqual(self.x.check_updates("anthropic")["changes"], [])

    def test_experts_are_made_of_known_skills_and_the_starters_take_what_is_there(self):
        self.x.add_source(self.src, confirmed=True)
        with self.assertRaises(ValueError):
            self.x.save("Bad Name", "x", "", [])
        with self.assertRaises(ValueError):
            self.x.save("web", "Web", "ctx", ["anthropic/nothing"])
        with self.assertRaises(ValueError):
            self.x.save("web", "Web", "ctx", ["anthropic/pdf"], ["lowercase"])
        e = self.x.save("web", "Web", "You build the web.", ["anthropic/frontend-design"], ["FIGMA_TOKEN"])
        self.assertEqual((e["skills"], e["secrets"], e["context"].strip()), (["anthropic/frontend-design"], ["FIGMA_TOKEN"], "You build the web."))
        made = self.x.add_starters()["made"]
        self.assertEqual(made, ["frontend", "documents"])          # mcp-builder's skills are not in this library
        self.assertEqual(self.x.expert("documents")["skills"], ["anthropic/pdf"])
        self.assertEqual(self.x.add_starters()["made"], [])          # never made twice, never overwritten
        with self.assertRaises(ValueError):
            self.x.remove_source("anthropic", confirmed=True)       # experts use it
        with self.assertRaises(ValueError):
            self.x.delete("web", confirmed=False)
        self.x.delete("web", confirmed=True)
        self.assertNotIn("web", {e["name"] for e in self.x.experts()})
        self.assertEqual({s["id"]: s["used_by"] for s in self.x.skills()}["anthropic/pdf"], ["documents"])

    def test_skills_are_imported_from_a_folder_one_or_many_never_overwritten_unless_asked(self):
        one = os.path.join(self.tmp, "mine", "Release Notes")
        write(os.path.join(one, "SKILL.md"), skill_md("release-notes", "Write release notes"))
        write(os.path.join(one, ".git", "HEAD"), "ref: x\n")                       # never copied
        st = self.x.import_folder(one)
        self.assertEqual(st["imported"], ["release-notes"])                         # named by its SKILL.md
        self.assertFalse(os.path.exists(os.path.join(self.x.root(), "skills", "release-notes", ".git")))
        many = os.path.join(self.tmp, "pack")
        write(os.path.join(many, "a", "SKILL.md"), skill_md("alpha", "A"))
        write(os.path.join(many, "b", "SKILL.md"), skill_md("release-notes", "Changed"))
        write(os.path.join(many, "notes.txt"), "not a skill\n")
        st = self.x.import_folder(many)
        self.assertEqual((st["imported"], st["kept"]), (["alpha"], ["release-notes"]))
        self.assertIn("Write release notes", self.x.skill("own/release-notes")["description"])
        self.assertEqual(self.x.import_folder(many, replace=True)["imported"], ["alpha", "release-notes"])
        self.assertEqual(self.x.skill("own/release-notes")["description"], "Changed")
        with self.assertRaises(ValueError):
            self.x.import_folder(os.path.join(self.tmp, "upstream", "README.md"))
        with self.assertRaises(ValueError):
            self.x.import_folder(self.tmp + "/nothing-here")

    def test_claude_gets_a_plugin_of_the_session_and_codex_links_out_of_git(self):
        self.x.add_source(self.src, confirmed=True)
        self.x.save("web", "Web", "You build the web.", ["anthropic/frontend-design", "anthropic/pdf"])
        c = self.x.claude_parts("web", "s1")
        self.assertEqual(c["args"][0], "--plugin-dir")
        plugin = c["folder"]
        self.assertEqual(json.load(open(os.path.join(plugin, ".claude-plugin", "plugin.json")))["name"], "expert-web")
        self.assertTrue(os.path.isfile(os.path.join(plugin, "skills", "pdf", "SKILL.md")))
        self.assertIn("« Web »", c["note"])
        if shutil.which("claude"):   # Claude Code's own check of the folder, offline
            v = subprocess.run(["claude", "plugin", "validate", plugin], capture_output=True, text=True, timeout=60)
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)
        work = os.path.join(self.tmp, "work")
        os.makedirs(work)
        git(work, "init", "-q")
        git(work, "commit", "-q", "--allow-empty", "-m", "x")
        p = self.x.codex_parts("web", work)
        self.assertEqual(p["args"][0], "-c")
        self.assertTrue(p["args"][1].startswith("developer_instructions="))
        json.loads(p["args"][1].split("=", 1)[1])                   # a quoted string Codex's TOML reads
        self.assertTrue(os.path.isfile(os.path.join(work, ".agents", "skills", "frontend-design", "SKILL.md")))
        status = subprocess.run(["git", "-C", work, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(status, "")                                  # never committed, never even seen by git
        self.x.codex_parts("web", work)                               # again: one exclude line, links in place
        ex = open(os.path.join(work, ".git", "info", "exclude")).read()
        self.assertEqual(ex.count(".agents/skills/"), 1)


@unittest.skipUnless(shutil.which("tmux"), "tmux is needed")
class LaunchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-exl-")
        os.environ["AGMGD_KEYS_PLAIN"] = "1"
        # stand-ins for Claude Code and Codex: never the real tools (on GitHub there are none, and a command that ends
        # at once took the tmux server with it before the session was set up: « no server running »)
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        for tool in ("claude", "codex"):
            write(os.path.join(bin_dir, tool), "#!/usr/bin/env python3\nimport sys\nfor line in sys.stdin:\n    pass\n")
            os.chmod(os.path.join(bin_dir, tool), 0o755)
        self.old_path = os.environ["PATH"]
        os.environ["PATH"] = bin_dir + os.pathsep + self.old_path
        self.tmux = Tmux("agmgd-exl-test", tmpdir=self.tmp)
        self.s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), self.tmux, self.tmp, None)
        own = os.path.join(self.s.experts.root(), "skills", "discord-api")
        write(os.path.join(own, "SKILL.md"), skill_md("discord-api", "Discord's API"))
        self.s.experts.save("discord", "Discord", "You run Discord bots.", ["own/discord-api"], ["DISCORD_BOT_TOKEN"])
        self.work = os.path.join(self.tmp, "bot")
        os.makedirs(self.work)
        git(self.work, "init", "-q")
        git(self.work, "commit", "-q", "--allow-empty", "-m", "x")

    def tearDown(self):
        os.environ.pop("AGMGD_KEYS_PLAIN", None)
        os.environ["PATH"] = self.old_path
        self.tmux.kill_server()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_an_expert_launch_needs_its_secrets_then_carries_them_and_its_skills(self):
        with self.assertRaises(ValueError) as e:
            self.s.create("Bot", "claude", self.work, expert="discord", brain=False)
        self.assertIn("DISCORD_BOT_TOKEN", str(e.exception))
        self.s.vault.set("DISCORD_BOT_TOKEN", "t0ken", "")
        d = self.s.create("Bot", "claude", self.work, expert="discord", brain=False)
        rec = self.s.store.get(d["id"])
        self.assertEqual((rec["expert"], json.loads(rec["secrets"])), ("discord", ["DISCORD_BOT_TOKEN"]))
        cmd = self.s.command_for(rec)
        self.assertIn("--plugin-dir", cmd)
        self.assertIn("You run Discord bots.", cmd[cmd.index("--append-system-prompt") + 1])
        self.assertFalse(any("t0ken" in a for a in cmd))             # a value never on a command line

    def test_the_loop0_expert_comes_with_its_mcp_server(self):
        # Loop 49c (owner, 2026-11-16: « Comment je peux plugger le MCP de Loop 0? Ou caler un expert de Loop 0 »)
        self.assertNotIn("loop0", self.s.experts.add_starters(self.s.mcp.names())["made"])   # not without its server
        self.s.mcp.add("loop0", url="https://loop0.example/mcp")
        self.assertIn("loop0", self.s.experts.add_starters(self.s.mcp.names())["made"])
        e = self.s.experts.expert("loop0")
        self.assertEqual((e["skills"], e["mcps"], e["title"]), ([], ["loop0"], "Loop 0"))
        d = self.s.create("Habits", "claude", self.work, expert="loop0", brain=False)
        rec = self.s.store.get(d["id"])
        self.assertEqual(self.s.mcps_of(d["id"]), ["loop0"])                       # ticked by the expert
        self.assertEqual(self.s._servers(rec)["loop0"], {"type": "http", "url": "https://loop0.example/mcp"})
        prompt = (lambda c: c[c.index("--append-system-prompt") + 1])(self.s.command_for(rec))
        self.assertIn("loop0 (its tools are mcp__loop0__…)", prompt)
        self.s.mcp.remove("loop0")
        with self.assertRaises(ValueError) as gone:
            self.s.create("Again", "claude", self.work, expert="loop0", brain=False)
        self.assertIn("⌁ MCP", str(gone.exception))

    def test_codex_as_an_expert_gets_its_own_worktree(self):
        self.s.vault.set("DISCORD_BOT_TOKEN", "t0ken", "")
        d = self.s.create("Bot codex", "codex", self.work, expert="discord", brain=False)
        rec = self.s.store.get(d["id"])
        self.assertTrue(rec["worktree"])                              # no other session sees its skills
        self.assertTrue(os.path.isfile(os.path.join(rec["cwd"], ".agents", "skills", "discord-api", "SKILL.md")))
        self.assertFalse(os.path.exists(os.path.join(self.work, ".agents")))
        cmd = self.s.command_for(rec)
        self.assertTrue(any(a.startswith("developer_instructions=") for a in cmd))
        with self.assertRaises(ValueError):
            self.s.create("Shell", "shell", self.work, expert="discord", brain=False)


class MemoryAndOrchestraTest(unittest.TestCase):
    """Loop 45: an expert's memory in the Second Brain, experts for agents (MCP), experts on cloud machines."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agmgd-ex45-")
        os.environ["AGMGD_KEYS_PLAIN"] = "1"
        self.x = Experts(self.tmp)
        own = os.path.join(self.x.root(), "skills")
        write(os.path.join(own, "discord-api", "SKILL.md"), skill_md("discord-api", "Discord's API"))
        write(os.path.join(own, "discord-api", "scripts", "ping.py"), "print(1)\n")
        write(os.path.join(own, "discord-api", ".git", "HEAD"), "x\n")
        self.x.save("discord", "Discord", "You run Discord bots.", ["own/discord-api"], ["DISCORD_BOT_TOKEN"])

    def tearDown(self):
        os.environ.pop("AGMGD_KEYS_PLAIN", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_with_the_brain_an_expert_reads_and_writes_its_memory_and_the_page_counts_its_lessons(self):
        e = self.x.expert("discord")
        self.assertNotIn("Second Brain", self.x.note(e, brain=False))
        note = self.x.note(e, brain=True)
        self.assertIn("search it for « Expert · Discord »", note)
        self.assertIn("titled « Expert · Discord · ", note)
        self.assertIn("Never a secret", note)
        mem = self.x.memory([{"title": "Expert · Discord · rate limits come per route"}, {"title": "Expert · Discord · test server first"},
                             {"title": "Expert · Frontend · something"}, {"title": "Session journal · x"}])
        self.assertEqual(mem["discord"], {"lessons": 2, "latest": "rate limits come per route"})

    def test_agents_list_experts_and_pass_one_to_start_session(self):
        from engine import mcp_agents as m
        calls = []

        class Eng:
            me = "parent1"

            def call(self, method, path, body=None):
                calls.append((method, path, body))
                if path == "/experts":
                    return {"experts": [{"name": "discord", "title": "Discord", "tool": "claude", "skills": ["own/discord-api"],
                                         "secrets": ["DISCORD_BOT_TOKEN"], "context": "You run Discord bots."}]}
                if path.startswith("/sessions/parent1"):
                    return {"cwd": "/w", "grp": ""}
                return {"id": "c1", "name": "x"}

            def role(self):
                return ""

            @staticmethod
            def brief(s):
                return s
        out = m.run_tool(Eng(), "list_experts", {})
        self.assertEqual(out["experts"][0]["name"], "discord")
        self.assertEqual(out["experts"][0]["secrets"], ["DISCORD_BOT_TOKEN"])
        m.run_tool(Eng(), "start_session", {"name": "Bot", "tool": "claude", "expert": "discord"})
        self.assertEqual([c[2] for c in calls if c[0] == "POST"][-1]["expert"], "discord")
        self.assertIn("list_experts", [t["name"] for t in m.TOOLS])

    @unittest.skipUnless(shutil.which("tmux"), "tmux is needed")
    def test_an_agent_never_gets_a_secret_by_launching_an_expert(self):
        tmux = Tmux("agmgd-ex45-test", tmpdir=self.tmp)
        try:
            s = Sessions(Store(os.path.join(self.tmp, "s.sqlite3")), tmux, self.tmp, None)
            s.vault.set("DISCORD_BOT_TOKEN", "t0ken", "")
            work = os.path.join(self.tmp, "w")
            os.makedirs(work)
            parent = s.create("Lead", "shell", work, brain=False)
            with self.assertRaises(ValueError) as e:
                s.create("Bot", "claude", work, parent=parent["id"], expert="discord", brain=False)
            self.assertIn("DISCORD_BOT_TOKEN", str(e.exception))
            s.set_secrets(parent["id"], ["DISCORD_BOT_TOKEN"])            # the owner gave it to the parent
            child = s.create("Bot", "claude", work, parent=parent["id"], expert="discord", brain=False)
            self.assertEqual(s.store.get(child["id"])["expert"], "discord")
            d = s.create("Owner's bot", "claude", work, expert="discord", brain=False)   # the owner: no parent, no limit
            self.assertEqual(json.loads(s.store.get(d["id"])["secrets"]), ["DISCORD_BOT_TOKEN"])
        finally:
            tmux.kill_server()

    def test_a_cloud_machine_gets_its_experts_skills_and_roles(self):
        from engine import sandbox_attach as sa
        import base64
        import io
        import tarfile

        class Sbs:
            home = self.tmp

            @staticmethod
            def sessions_on(sbid):
                return ["s1", "s2"]

        class St:
            @staticmethod
            def get(sid):
                return {"s1": {"expert": "discord"}, "s2": {"expert": ""}}[sid]
        sent = []
        real = sa.subprocess.run
        sa.subprocess.run = lambda cmd, **kw: (sent.append((cmd[-1], kw.get("input", ""))), real(["true"]))[1]
        try:
            text = sa.give_experts(Sbs(), {"id": "m1"}, St(), ["ssh"])
        finally:
            sa.subprocess.run = real
        cmd, payload = sent[-1]
        self.assertIn("/root/.claude/skills", cmd)
        self.assertIn("/root/.agents/skills", cmd)
        names = tarfile.open(fileobj=io.BytesIO(base64.b64decode(payload)), mode="r:gz").getnames()
        self.assertIn("discord-api/SKILL.md", names)
        self.assertIn("discord-api/scripts/ping.py", names)
        self.assertFalse(any(".git" in n for n in names))             # never the skill's git folder
        self.assertIn("Expert « Discord »", text)
        self.assertEqual(sa.give_experts(Sbs(), {"id": "m1"}, type("E", (), {"get": staticmethod(lambda sid: {})})(), ["ssh"]), "")
