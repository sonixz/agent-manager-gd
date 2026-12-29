# Loop 063 — Consolidation and operational reliability: provenance, non-destructive update, gate 55–63 · Agent Manager GD

> Mission rendered by loop0 · 2026-12-28 · saved as `docs/loops/loop-063-mission.md`
> Project: `agent-manager-gd` · Loop: `loop-063` · Branch: am/agent-manager-gd-loops-55-59-autonomie-m-2 (no merge into main)
> Go: the owner's GO of 2026-12-28 for the consolidation phase on this session and branch.

## Objective
Bring local main into the candidate branch, make what runs provable (app, engine, MCP: version and commit measured at their start), give the owner a read-only update check and an exact runbook that keeps every tmux session and tunnel, prove engine restart survival on isolated engines, and close the gate 55–63 with evidence, a candidate build and a release proposal.

## Request (user's words)
> GO de PY le 28 décembre : lance la phase de consolidation/fiabilité opérationnelle, sur la même session et branche candidate, en suivant Loop0. Priorité 1 : intégrer le plus récent main local (dont a268bea et aae331a, ne perdre aucun changement) DANS la branche candidate uniquement, résoudre CHANGELOG proprement. Priorité 2 : rendre explicite et fiable la provenance du build App Godot, engine Python et MCP (version ET SHA capturés au lancement, source vs export, inconnu explicite, aucun SHA déduit seulement du HEAD disque après démarrage, pas de secret). Priorité 3 : procédure/outil de mise à jour non destructif : préflight lecture seule avec inventaire tmux socket agmgd (IDs, panes et PID), 35 tmux vs 33 MCP à réconcilier; runbook Windows/WSL exact, app et engine/MCP séparés, validation après et rollback; un script éventuel doit par défaut planifier/diagnostiquer uniquement et refuser actions ambiguës. Test de survie et réadoption sur moteur/sockets/DATA ISOLÉS. Priorité 4 : gate complet 55–62 + consolidation, artefact candidat isolé si faisable, stratégie release alpha (0.62.0-alpha proposé mais numéro à vérifier). Commit/push UNIQUEMENT branche candidate.

## Decisions
### Proposed — recommendations, not confirmed
- **Release number:** 0.63.0-alpha rather than 0.62.0-alpha — the release skill: 0.<loop>.0-alpha, the loop being the highest the commit holds; the candidate holds Loop 63.
- **Integration into main:** git merge --ff-only of the candidate branch through push-main — the branch contains main, so main moves forward without a merge commit.

### Assumed — revisit if the environment says otherwise
- **Provenance proof:** digest of loaded files at start compared with the commit's blobs — a commit read later from disk proves nothing; a digest taken at start and checked against git's own blobs does, without filters or hooks.
- **update_check apply:** no apply mode: the plan is commands for the owner — the owner: a script must plan/diagnose by default and refuse ambiguity.

## Carried over — not finished
- E2E-24..32 through ChatGPT and with the real Tunnel Manager: after merge and engine restart
- UI-60..62 with real sessions: after the app restart
- Four intermittent tests seen once each in Loops 56a–59

## Scope
- Merge local main (aae331a, a268bea) into the candidate branch; CHANGELOG conflict resolved keeping both sides
- engine/provenance.py: digest of loaded files at start, commit from git HEAD or BUILD.json, verified against the commit's blobs, unknown explicit; records in <home>/provenance
- Engine /health build; owner routes GET /provenance, POST /provenance/app; MCP servers write their record
- App: AppProvenance.measure() at _ready, reported to the engine; Setup › What is running card
- tools/update_check.py: read-only inventory (tmux sessions, panes, pids; engine; MCP servers and where they hang; tunnels), reconcile, plan with pids or refuse, --save/--compare
- docs/UPDATE.md runbook: Windows/WSL exact commands, app and engine separately, MCP, validation, rollback, dangers
- tests/python/test_loop63.py incl. engine restart survival and main's MCP server against the new engine, all isolated
- BUILD.json in release builds, checked by tools/release.sh; a candidate build in the worktree if feasible
- Gate 55–63: full Python suite, headless checks, captures, checklist, release proposal

## Out of scope
- Merge or push to main, a release, restarting the owner's app, engine or tunnels, acting on real sessions or Fly.io
- Restarting the ChatGPT tunnel or reading its key
- An apply mode in update_check.py

## Experience
- Before an update, one command shows every session with its panes and pids, and the plan with the real engine pid — nothing to look up by hand.
- After the update, one command says PASS or FAIL for each thing that had to survive.
- The setup page (WSL button) shows what the app and the engine really run, and says « unknown » instead of guessing.

## Loop contract
Follow `LOOP.md`: Mission → Discover → Plan → Build → Validate → Document → Report.

## Acceptance criteria
- [ ] The branch contains local main (git merge-base --is-ancestor main HEAD) and every CHANGELOG line of both sides
- [ ] Engine, MCP and app report kind, version, commit and verified as measured at their start; unknown when not measured; no secret
- [ ] The app's digest computed in GDScript equals the engine's for the same files
- [ ] update_check.py reads only, names the real pids in its plan, refuses ambiguity, and --compare reports PASS after an isolated engine restart
- [ ] An isolated engine stopped with SIGTERM and replaced keeps every session and pane pid, and the new engine drives them
- [ ] Full Python suite and headless checks green; captures of What is running; docs/UPDATE.md, CHANGELOG, E2E rows
- [ ] Commits pushed on the candidate branch only; main and origin/main unchanged
- [ ] Real use: the app launched on a private display and its Setup page captured; what is handed to the owner (update_check, the runbook) tried as written where it can run here; the rest `not_run` and named.
- [ ] This mission saved as `docs/loops/loop-063-mission.md` and the report as `docs/loops/loop-063-report.json`.

## Risks and unknowns
- Engines and MCP servers started before Loop 63 have no record: their code stays unknown (reflog hint only)
- WSL wall clock steps back: start times are approximate
- The tunnel MCP server keeps old code until the owner restarts the tunnel

## Honest reporting
A test is `passed` only if it ran and was seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
