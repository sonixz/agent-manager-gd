# After a crash: bringing sessions back

Last reviewed: 2026-12-30 (Loop 64), against `engine/recovery.py` and `tests/python/test_loop64.py`.

WSL stopped, Windows restarted, or the tmux server died: the sessions show **missing**. Their terminals are gone. What
is on disk is not: each session's record (id, name, group, level, profile), its folder, worktree, branch and files, and
its Claude Code or Codex conversation up to its last saved message. What was running at that moment (a command, a
turn) is lost.

Nothing comes back by itself. You choose which sessions, one at a time: each one started uses memory and may use tokens.

## You, in the app

1. Start the app; it starts the engine.
2. Choose a session, **Resume**. It starts again on its latest conversation.
3. Read its screen before you send anything: a commit, a merge or a file may have been cut in the middle. `git status`
   in its folder says so.

## ChatGPT, or another client you allow

`resume_session` works only if you set **Lifecycle** on the client's card (◐ › Connect other tools). It is off by default.
« closes its sessions » reaches the ones it started; « closes its and yours » reaches yours too, in the repositories
ticked for it. The same switch lets it close and restore sessions. You can turn it off again afterwards.

What to ask it, in this order:

1. `list_sessions` with `lifecycle: true` and `states: ["missing"]`: which ones, and the `actions` it may take.
2. `resume_session` with `check_only: true` on **one** session: would it work, on which branch, with which warnings.
3. `resume_session` on it, then `read_screen`. `continuity: verified` means the agent said it opened that conversation.
4. The next session.

The answers and refusal codes: [MCP.md](MCP.md#resuming-after-a-crash-resume_session-loop-64).

## When it says no

| It says | What to do |
| --- | --- |
| `worktree_not_ready` | the folder is gone or is not that worktree any more. `git worktree list` in the repository. If the branch is still there, `action` gives the command to make the worktree again at the same place; what was not committed is not in it |
| `process_not_ready` | the agent outlived its terminal. Look at the process it names; end it yourself if it is that session's agent, then ask again |
| `cli_not_ready` | the engine does not find Claude Code or Codex: check the PATH of the shell that starts it |
| `native_unavailable` | no log of its conversation for that folder. Nothing was said in it, or the log is gone. In the app, **History** lists the session's older conversations. Or `mode: contextual`: a **new** conversation in the same session, which reads the Second Brain, its summary and git; it does not remember |
| `launch_failed` | the program ended at once; `screen` says why (not logged in, an option it refuses). Everything was put back |
| git's `index.lock` (a warning) | a git command was cut. If no git runs in that folder, remove that file yourself |

If Claude Code asks whether to trust the folder, only you answer, as at any start.

## Trying it for real (controlled, each step with the owner's OK)

Never on a session that matters, never by crashing WSL on purpose, one session at a time.

1. After the merge and the engine's restart ([UPDATE.md](UPDATE.md)): `tools/update_check.py --save before.json`.
2. With lifecycle still off: E2E-34. It must refuse.
3. ChatGPT starts one throw-away Claude Code session in a worktree of a test repository, and tells it a word to
   remember. You set « closes its sessions » on its card, and stop that session in the app.
4. E2E-35: `check_only`, then `resume_session`, then ask for the word. Compare id, folder, branch and level.
5. The same with Codex (E2E-36), and with a session where nothing was said (E2E-37).
6. Put Lifecycle back as it was. Stop and archive the throw-away sessions. `tools/update_check.py --compare before.json`:
   every other session has the same pane and pid.
7. E2E-38 waits for a real crash. Then one session first, the others after you have read its screen.

Stop at once if `kept` holds a `false`, if `continuity` is `different`, or if another session's pid changed.
The way back: Lifecycle off on the card refuses the tool from the next call.
