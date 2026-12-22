# Loop 060 — Session Explorer: a dense left panel by repository · agent-manager-gd

> Mission written with loop0's structure · 2026-12-22 · saved as `docs/loops/loop-060-mission.md`
> Project: `agent-manager-gd` · Loop: `loop-060` · Branch: am/agent-manager-gd-loops-55-59-autonomie-m-2 (no merge)
> Go: the owner's explicit authorisation of 2026-12-22 for Loops 60–62 on this session and branch.

## Objective
A second view of the sessions in the left column (Groups | Explorer, groups kept as they are): sessions grouped by repository and folding, three densities, a resizable column, drawn so that 50 or 500 sessions cost the same, with the cards' identity.

## Request (user's words)
> PY, 22 déc 2026 : « Session Explorer: panneau gauche Godot dense, groupes repo rétractables, standard/compact/ultra-compact, redimensionnable, prototype local et captures, identité existante; 61 organisation: recherche, filtres, tri, favoris, archives séparées, persistance non destructive; 62 supervision: activité, modèle, progression loop et état MCP uniquement si données disponibles, inconnus explicites, alertes non intrusives. Réutiliser architecture/backend, tester 50 sessions synthétiques, accessibilité et régressions. Si Fable 5.2 disponible dans le workflow existant sans nouvelle session ni changement de profil, utiliser pour design, sinon Claude actuel. »

## Scope
- app/modules/explorer/explorer_model.gd: repo_of, rows, layout, synthetic (pure, headless-checked).
- app/modules/explorer/explorer_panel.gd: toolbar, drawn list (only visible rows, binary-search hit test), group fold, densities 40/24/18 px, keyboard, tooltips.
- main.gd: Groups | Explorer switch (remembered, Groups by default), the Explorer fed with the sessions it already has, a resize handle (220–560 px, 45 % max, double click / Enter resets, keyboard, saved on release).
- Design spec by Claude Fable 5.2 in a sub-agent of this session (no new session, no profile change).

## Out of scope
- Any engine change, any action on real sessions, tunnels or secrets; merge, restart, deployment.

## Decisions (assumed, for the owner to confirm)
- Explorer is opt-in (Groups stays the default) until the owner chooses (assumed)
- Group = connected repository, else the folder, worktrees with their repository (assumed)
- No engine change: the Explorer reads the sessions the app already has (assumed, as asked: reuse the backend)

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
