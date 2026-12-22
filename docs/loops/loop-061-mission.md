# Loop 061 — Session Explorer: search, filters, sort, favourites, archives, non-destructive persistence · agent-manager-gd

> Mission written with loop0's structure · 2026-12-22 · saved as `docs/loops/loop-061-mission.md`
> Project: `agent-manager-gd` · Loop: `loop-061` · Branch: am/agent-manager-gd-loops-55-59-autonomie-m-2 (no merge)
> Go: the owner's explicit authorisation of 2026-12-22 for Loops 60–62 on this session and branch.

## Objective
Organise many sessions without losing anything: search every word, filters with counts, four sorts, favourites, closed sessions apart and restorable, everything remembered locally and nothing written to the engine.

## Request (user's words)
> PY, 22 déc 2026 : « Session Explorer: panneau gauche Godot dense, groupes repo rétractables, standard/compact/ultra-compact, redimensionnable, prototype local et captures, identité existante; 61 organisation: recherche, filtres, tri, favoris, archives séparées, persistance non destructive; 62 supervision: activité, modèle, progression loop et état MCP uniquement si données disponibles, inconnus explicites, alertes non intrusives. Réutiliser architecture/backend, tester 50 sessions synthétiques, accessibilité et régressions. Si Fable 5.2 disponible dans le workflow existant sans nouvelle session ni changement de profil, utiliser pour design, sinon Claude actuel. »

## Scope
- explorer_model.gd: matches, keep, sort keys, favourites first, archives section, result_line « n of N », clean_prefs (a value saved wrong falls back).
- explorer_panel.gd: search (/ and Esc), filter chips with counts (wrapping), sort, favourite star and F, archives toggle, Restore on an archived row.
- main.gd: prefs saved in the app's settings file (ui/explorer); closed sessions read from History when the archives are open, at most every 30 s.

## Out of scope
- Any engine change, any action on real sessions, tunnels or secrets; merge, restart, deployment.

## Decisions (assumed, for the owner to confirm)
- Favourites lead their repository rather than forming a separate group (departure from the design spec, assumed)
- Prefs live in the app's settings file only, never in the engine (assumed: non-destructive)

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
