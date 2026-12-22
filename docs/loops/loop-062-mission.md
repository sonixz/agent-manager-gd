# Loop 062 — Session Explorer: supervision, only what is known; quiet alerts · agent-manager-gd

> Mission written with loop0's structure · 2026-12-22 · saved as `docs/loops/loop-062-mission.md`
> Project: `agent-manager-gd` · Loop: `loop-062` · Branch: am/agent-manager-gd-loops-55-59-autonomie-m-2 (no merge)
> Go: the owner's explicit authorisation of 2026-12-22 for Loops 60–62 on this session and branch.

## Objective
Each session's activity, model, loop progress and MCP state shown only from data the app has, the unknown said plainly, alerts that never interrupt.

## Request (user's words)
> PY, 22 déc 2026 : « Session Explorer: panneau gauche Godot dense, groupes repo rétractables, standard/compact/ultra-compact, redimensionnable, prototype local et captures, identité existante; 61 organisation: recherche, filtres, tri, favoris, archives séparées, persistance non destructive; 62 supervision: activité, modèle, progression loop et état MCP uniquement si données disponibles, inconnus explicites, alertes non intrusives. Réutiliser architecture/backend, tester 50 sessions synthétiques, accessibilité et régressions. Si Fable 5.2 disponible dans le workflow existant sans nouvelle session ni changement de profil, utiliser pour design, sinon Claude actuel. »

## Scope
- explorer_model.gd: supervise (model, loop from the session's own words, MCP names with « health not reported »), alert (word + colour role), shape_of (a shape per state).
- explorer_panel.gd: state marks with shapes, the standard second line, quiet left edge, tooltips in words, ◌ still mode, ellipsis.
- docs/EXPLORER.md, README, CHANGELOG (60, 61, 62), E2E-VALIDATION (UI-60..62).

## Out of scope
- Any engine change, any action on real sessions, tunnels or secrets; merge, restart, deployment.

## Decisions (assumed, for the owner to confirm)
- Loop progress read only from the session's name or last words, never inferred (assumed)
- MCP health is not reported by the engine: said as such, no coloured dot (assumed)
- « Working for over an hour » is a quiet note, not an alert to act on (assumed)

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
