# Loop 059 — ⇄ Tunnels: MCP Tunnel Manager inside Agent Manager, through its own command line · agent-manager-gd

> Mission written with loop0's structure · 2026-12-20 · saved as `docs/loops/loop-059-mission.md`
> Project: `agent-manager-gd` · Loop: `loop-059` · Repository: existing — inspect before changing · Size: medium
> Go: the owner's green light of 2026-12-20 for Loops 55–59, after Loop 58's technical gate (052c0e5).

## Objective
A native Tunnels page in Agent Manager that shows every tunnel MCP Tunnel Manager knows (state, health, port, error,
diagnostics), reusing the manager's command line and contracts instead of rewriting them; start/stop/restart only for
tunnels it manages and the owner ticked, with confirmation and audit, never a second instance; the external manager and
the active tunnels left intact.

## Request (user’s words)
> PY, 20 déc 2026 : « 59 : après validation technique 58, auditer en lecture seule repo MCP Tunnel Manager local autorisé sonixz/mcp-tunnel-manager, réutiliser contrats/API/CLI/backend existants plutôt que réécrire. Module Godot autonome (scene/panel + service/adapter) intégré uniquement à Agent Manager; futur réemploi Second Brain GD et Loop0 Mission Control hors scope. UI native liste tunnels, état/health, port, erreur, diagnostics, adoption lecture seule; start/stop/restart seulement tunnels explicitement gérés/autorisé, confirmation et audit, pas de double instance. Découverte WSL robuste (tunnel-client), aucun chemin versionné codé en dur, clés locales non affichées. Conserver manager externe et tunnels actifs intacts, aucune migration/décommissionnement automatique. Tests simulés/isolés et captures UI. »

## What exists (read-only audit, 2026-12-20, mcp-tunnel-manager main 7052cd5)
- CLI `mcp-tunnel-manager` (argparse): `list --json`, `status NAME --json`, `external --json`, `check NAME --json`, `audit --json`; `start|stop|restart NAME --yes`; exit 0 ok, 1 problem, 2 refused.
- Its backend (registry.Actions) already refuses a second client on the same tunnel and audits every change; watched/adopted tunnels cannot be stopped from it; tunnel-client is found by its own rules (env, PATH, ~/.local/bin, versioned folders by pattern).
- No versioned JSON schema; shapes fixed by its code and tests. Even read-only commands write its own state folder (log, database migration).

## Scope
- engine/tunnels.py: an adapter over the CLI (reduced environment, timeouts, key sources by kind only), the owner's policy (program chosen, tunnels allowed), actions with typed-back name, a lock per tunnel, audit/tunnels.jsonl. Owner API only.
- app/modules/tunnels/: tunnels_service.gd (engine calls, words and colours) and tunnels_panel.gd (drawn cards, ticks, confirm). Integrated as ⇄ Tunnels in Agent Manager only.
- Tests with a stand-in of the CLI; headless checks of the service; captures on a private display with a fictional stand-in.

## Out of scope
- Second Brain GD and Loop0 Mission Control reuse; any MCP tool or client route to tunnels; adoption, import, migration, retirement; running the real manager or touching a real tunnel in this loop.

## Decisions
### Assumed
- Reuse through the CLI (subprocess, `--json`) rather than importing its Python package: the manager stays a separate program with its own environment and versions.
- Agent Manager adds its own consent layer (tick + typed name) on top of the manager's `--yes`.

## Acceptance criteria
- [ ] Tunnels, health, port, errors, external instances shown; key sources by kind only; only read commands at load.
- [ ] Nothing actionable by default; unticked, watched/adopted, wrong name, second instance refused with why and audited; the manager's refusal reported.
- [ ] No versioned path; an untrusted program refused; not found explained.
- [ ] No MCP tool reaches tunnels. Full suite green except named timing flakes; captures of the panel and its confirmation.

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
