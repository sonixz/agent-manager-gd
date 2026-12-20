"""Every test runs with Claude Code's configuration pointed at a file that does not exist (Loop 55): no test can read
or change the owner's ~/.claude.json, whatever it starts."""
import os
import tempfile

os.environ["AGMGD_CLAUDE_CONFIG"] = os.path.join(tempfile.gettempdir(), "agmgd-tests-no-claude-config", "absent.json")
