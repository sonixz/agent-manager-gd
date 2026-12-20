# Loop 058 — Credentials by reference: secrets by name, configured or verified, Brain key rotation · agent-manager-gd

> Mission written with loop0's structure · 2026-12-20 · saved as `docs/loops/loop-058-mission.md` (loop files live in `docs/loops/`; there is no `LOOP.md` at the root)
> Project: `agent-manager-gd` · Loop: `loop-058` · Repository: existing — inspect before changing · Size: medium
> Go: the owner's green light of 2026-12-20 for Loops 55–59 (Second Brain 429440bd3c6a4290), after Loop 57's technical gate.

## Objective
A session a client starts or brings back has its standard launch profile and its credentials by reference: the client names vault entries the owner ticked for it, never values; a diagnosis tells each credential configured or verified (Second Brain key, each secret, the repository's own SSH key, Remote Control, document, loop0); a Brain key is revoked at close and new at restore (Loop 51e, kept), and can be rotated for a stopped session; nothing is ever widened and no value leaves the computer's vault except into the session's own environment.

## Request (user’s words)
> PY, 20 déc 2026 : « 58 : reprise du profil standard, paramètres launch + credentials via références locales sécurisées, clé Brain individuelle révoquée à l'archive et neuve au restore, diagnostic/rotation sans exposer secrets; vérifier remote/brain/document/loop0 et distinguer configuré/vérifié. Pas de widening permissions. Réutiliser provisioning GitHub/SSH existant. »

## What exists (discovered)
- Loop 39: the vault (names, values never out) and the single-use ticket launcher (secret_launch.py) that gives a session its secrets at start.
- Loop 51e: an archived session's Brain key is revoked; resume/restore gives a new one. Loop 52: launch requested/applied/verified (remote, brain, document, loop0). Loop 42/53: a repository's own SSH key and deploy key.

## Scope
- Client profile `secrets` (names; none by default); `start_session` `secrets` (names): a name not ticked or not in the vault refuses the start, nothing started.
- engine/credentials.py: `view` (configured/verified/stale/missing/parked per credential; GitHub asked only with check_github), `rotate_brain_key` (stopped sessions only, old revoked at once), audit/credentials.jsonl.
- API: owner GET /sessions/<id>/credentials, POST /sessions/<id>/rotate-brain-key; client the same under /client, own sessions only.
- MCP client: `session_credentials`, `rotate_brain_key`, `secrets` in start_session (Drives: 26 tools). Restore answers with its credentials.
- App: the client card lists the vault's names to tick.

## Out of scope
- Reading, copying or relaying any subscription login token; a client receiving any value; rotating the owner's GitHub or tunnel keys.

## Decisions
### Assumed
- Secrets are named per client on its card (a list of names), not per repository — the simplest fence that never widens.
- `stale` = the vault value changed after it was last handed to that session (the vault journal), so a restart is needed.
- Brain key rotation only for a session that does not run (its agent holds the old key while running).

## Acceptance criteria
- [ ] None by default; a name not ticked or not in the vault refuses the start; nothing started.
- [ ] A ticked name reaches the session by reference; the value appears in no answer, no audit.
- [ ] Configured vs verified said per credential; stale after a change in the vault.
- [ ] Rotation refused while running; done when stopped, old key revoked; another client cannot read or rotate.
- [ ] Close revokes, restore comes back with a new key and says it.
- [ ] Full suite green except known wall-clock flakes, named; real app capture of the client card.

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
