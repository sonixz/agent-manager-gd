# Loop 064 — MCP Session Recovery: resume_session after a WSL or tmux crash · Agent Manager GD

> Mission rendered by loop0 · 2026-12-30 · saved as `docs/loops/loop-064-mission.md`
> Project: `agent-manager-gd` · Loop: `loop-064` · Branch: am/agent-manager-gd-loop-64-mcp-session-rec (no merge into main)
> Go: the owner's explicit mandate of 2026-12-30 (« Confirme le démarrage puis exécute »).

## Objective
Give a client the owner allows one MCP call, resume_session(id), that brings back a Claude Code or Codex session whose terminal is gone after a WSL or tmux crash: same id, folder, branch, worktree, profile and conversation, checked before and after, or a clear structured refusal that changes nothing.

## Context
- HEAD = main = origin/main = 5300923 at the start (revalidated); GitHub's tests are green on it
- restore_session with start: true (Loop 57) already starts a missing session, with no preflight, no check that the conversation exists, no lock and no way back
- Sessions.resume with no conversation known opens Codex's picker or a blank Claude Code conversation; revive and restore check the state, then start, without a lock
- Agents inside have restart_session for any ended session (owner, 2026-11-16)
- Claude Code writes <projects>/<folder slug>/<conversation>.jsonl (slug rule checked on 138 local logs, names only); Codex writes rollout-*<thread>.jsonl whose first line holds its id and cwd

## Request (user's words)
> Mandat explicite PY 30 décembre : exécuter Loop 64 — MCP Session Recovery. […] Objectif : exposer un parcours MCP resume_session(id) cohérent avec la reprise native existante pour missing/stopped après crash WSL/tmux; conserver même ID, repo/branche/worktree et profil, conversation Claude/Codex quand identifiant vérifiable. Respecter strictement lifecycle, propriété/délégation, repo autorisé, limites, approval/trust/auth et accès aux secrets existants. Profil ChatGPT lifecycle OFF : refuser/masquer l'opération selon contrat existant, ne pas modifier les permissions réelles. Préflight worktree/CLI/tmux, verrou atomique et idempotence (already-active, concurrent calls), rollback sur échec sans perdre metadata, erreurs structurées, audit sans secrets. Si reprise native impossible, signaler clairement, proposer reprise contextuelle explicite via Brain sans prétendre à la même conversation. […] commit et push uniquement branche worktree, pas de merge main, déploiement, redémarrage, publication ni changement live. Arrêter si ambiguïté de sécurité, divergence ou autorisation requise. […] Pas d'automatisation/suivi périodique. Confirme le démarrage puis exécute.

## The promise — mandatory
- Nothing is lost by trying: a failed resume leaves the record, its stop note and its conversations as they were
- Never says « same conversation » unless the agent's own log was found for it
- A running session is never cut nor started twice
- No permission, level, secret or trust is widened

## Decisions
### Confirmed by the user — requirements
- **Mandate and limits:** Loop 64 on the worktree branch only; no real session restored; ChatGPT's lifecycle stays off — owner, 2026-12-30

### Assumed — revisit if the environment says otherwise
- **Who gets the tool:** clients at Drives; agents inside keep restart_session — the backlog item is about ChatGPT's MCP; restart_session already serves agents by the owner's decision; no second tool for the same thing
- **Lifecycle off:** listed and refused with why, like close_session and restore_session — the Loop 57 contract: the cached tool list needs no reconnection
- **Fences beyond restore_session:** repository ticked for the client, level within its cap, limit of running children, loans, orchestrator and cloud machines refused — the mandate asks for each
- **Contextual resume:** mode: contextual, only when the native way is impossible; same session, a new conversation told it is one — explicit, never a silent fallback

## Carried over — not finished
- From Loop 63: E2E-33 and UI-63 on the real install; E2E-24..32 through ChatGPT; UI-60..62 with real sessions: the owner's, not part of this loop

## Scope
- engine/recovery.py: access, preflight, lock, launch through Sessions' own resume, watch, rollback, audit
- One start lock per session shared by resume, restart, revive, restore and recovery
- POST /client/sessions/<id>/resume and the MCP tool resume_session; structured errors carried by the MCP server
- The agents' logs found and matched to the session's folder (engine/usage.py)
- tests/python/test_loop64.py: simulated crash on an isolated tmux, engine and data, with a safety guard
- docs/MCP.md, a recovery guide, TROUBLESHOOTING, ARCHITECTURE, CHANGELOG, E2E rows with a controlled plan

## Out of scope
- Restoring any real session, 5519f5b2 included: refused by the owner
- Merge to main, deployment, restart of the engine, app or tunnel, release, website and devlog (push-main does them)
- Recreating a missing worktree: the engine says what is missing, the owner decides
- Bringing back every session at once, or by itself after a crash: no automation (owner)

## Acceptance criteria
- [ ] One call with the session's id is enough after a crash; the answer says what was kept (id, folder, branch, profile) and whether the conversation was seen again
- [ ] check_only: true answers the same preflight and changes nothing
- [ ] Each refusal has a code and, when the caller or the owner can do something, an action in words; the contextual way is only ever taken when asked for by name
- [ ] After a simulated crash (tmux server killed with SIGKILL, engine replaced), resume_session brings back a Claude Code and a Codex session with the same id, folder, worktree branch, profile and conversation id
- [ ] A running session answers already_active and keeps its pane pid; ten concurrent calls start one terminal
- [ ] Lifecycle off, a reader, the owner's session, another client's, a repository not ticked, a level above the cap, a loan: refused, nothing started; audited
- [ ] Worktree missing, CLI missing, conversation unknown or its log missing: refused with a code and an action, record unchanged
- [ ] A launch that fails leaves the record, stop note, state file and conversations as before, and no terminal behind
- [ ] mode contextual starts a new conversation that says it is new, and is refused while the native way is possible
- [ ] No secret value in any answer or in audit/lifecycle.jsonl
- [ ] The owner's tmux inventory (sessions, panes, pids) is the same before and after, except what others did
- [ ] Full Python suite and headless checks green; GitHub's tests on the branch reported as seen
- [ ] main and origin/main unchanged
- [ ] Real use with the real Claude Code, Codex and ChatGPT: `not_run` here, named, with a controlled plan (E2E-34..38)
- [ ] This mission saved as `docs/loops/loop-064-mission.md` and the report as `docs/loops/loop-064-report.json`.

## Risks and unknowns
- The real CLIs are played by stand-ins in the tests: a real crash and a real conversation stay to be seen (controlled E2E)
- Codex says its thread only at the end of a turn: continuity stays unverified until then
- The lock is in the engine's process: one engine per port and socket is assumed

## Honest reporting
A test is `passed` only if it ran and was seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
