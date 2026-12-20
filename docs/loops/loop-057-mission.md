# Loop 057 — Sessions' lifecycle: close, restore, clean up — never delete · agent-manager-gd

> Mission rendered by loop0 · 2026-12-20 · saved as `docs/loops/loop-057-mission.md` (loop files live in `docs/loops/`; there is no `LOOP.md` at the root)
> Project: `agent-manager-gd` · Loop: `loop-057` · Repository: existing — inspect before changing · Size: large
> Go: the owner's green light of 2026-12-20 for Loops 55–59 (Second Brain 429440bd3c6a4290); no merge, no deploy, no engine restart, no real session closed.

## Objective
The owner and a client they allow control sessions' lifecycle without ever deleting: real last activity and filters, idempotent stop, close (stop + History, Brain key revoked) and restore (new key, optional start), a cleanup that is a dry-run plan first and is applied only with its id, hash and an exact phrase within ten minutes, every session checked again; protected sessions are never closed; everything audited; History › Clean up in the app.

## Request (user’s words)
> Owner 2026-12-06 (Brain 889d0bde214f4fed): lifecycle from ChatGPT and the app; list by activity and age; safe stop; close/archive without destructive deletion; recovery; optional cleanup with express confirmation; « Ne traite PAS stop comme delete ». Owner 2026-12-20: « 57 : reprise plan Brain eb658fab0dfa4f15 + directive 889d0bde214f4fed. Filtres/last_activity réelle, stop idempotent, close/archive, restore/restart, cleanup_plan dry-run expirant, cleanup_apply confirmation/revalidation, audit et UI Sessions/History. Protéger busy, services/tunnels/Brain, cloud, prêts, self/ancêtres/descendants, Remote Control (inclusion explicite), worktree dirty/unpushed/unmerged; aucune suppression données ou Git via MCP. Sessions du client par défaut, sessions propriétaire sur autorisation explicite. Tests fixtures/engine isolé. »

## Decisions
### Assumed — revisit if the environment says otherwise
- **Owner sessions:** a per-client card choice « closes its and yours » is the explicit authorisation; never another client's sessions — owner 2026-12-20: « sessions propriétaire sur autorisation explicite »; a per-action approval queue is heavier and can follow.
- **Services:** protected by name (tunnel, Second Brain, MCP Test Server, IPO, service) plus the owner's Keep pin — over-protecting is the safe side; the pin covers the rest.
- **last_activity:** seen busy (written at most every 30 s), a message or start, or the agent's hook event; a stop is not activity.
- **Plans:** in memory, ten minutes on the steady clock, at most 50 sessions; an engine restart forgets them.

## Carried over — not finished
- Owner review of 55, 56, 56a; merge with push-main; engine restart.
- E2E-18..23 through ChatGPT.
- Wall-clock flake in test_engine.

## Scope
- engine/lifecycle.py: last_activity (seen busy, acted on, agent's hook event; not alive, not a stop), git state via safegit, protections, access by client profile lifecycle off|own|owner, close, restore, keep pin, plan/apply, audit/lifecycle.jsonl.
- store: last_activity and keep columns; stop_by idempotent (already_stopped).
- API owner: GET /lifecycle, POST /lifecycle/plan|apply, POST /sessions/<id>/keep|close|restore. Client: filters on GET /client/sessions, POST …/close|restore, /client/cleanup/plan|apply, whoami.lifecycle.
- MCP client: list_sessions filters, close_session, restore_session, cleanup_plan, cleanup_apply (Drives: 24 tools).
- App: History › Clean up (idle chart, filters, plan, apply with confirmation, Keep from the plan), Restore in History rows, Keep in the session menu, Lifecycle selector on the client card.

## Out of scope
- Deleting sessions, files, worktrees or branches through MCP.
- Merge into main, engine restart, acting on the owner's real sessions.
- Per-action owner approval in the app for owner sessions.

## Loop contract
Mission → Discover → Plan → Build → Validate → Document → Report.

## Acceptance criteria
- [ ] Experience: the owner sees in one screen how idle sessions really are and which ones stay, with why, before anything happens.
- [ ] Experience: two clicks and one confirmation close a plan; a closed session comes back with one click (Restore).
- [ ] Off by default for every client; refused with why; nothing changes.
- [ ] Close is idempotent, keeps the record, revokes the Brain key; restore gives a new key; start resumes; never on a running session.
- [ ] Each protection is named and refuses a close; Remote Control only with explicit include.
- [ ] Plan changes nothing; apply needs id, hash and the exact phrase, within ten minutes, by its maker; a session changed since is skipped; applying twice does nothing.
- [ ] No MCP tool deletes anything.
- [ ] Full suite green except known wall-clock flakes, named.
- [ ] Real app on a private display: Clean up panel with a plan, after apply, and the client card's Lifecycle selector captured.
- [ ] Mission and report saved in `docs/loops/`.

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
