# Session Explorer (Loops 60–62)

A second way to see your sessions in the left column, beside the groups you arrange yourself. Switch with
**Groups | Explorer** above the list; the choice is remembered. Groups stay exactly as they were.

## Loop 60 — a dense panel, by repository

- Sessions grouped by **repository** (its connected repository, else the folder it runs in; a worktree goes with
  its repository). Click a group, or Space or ← → on it, to fold it. Groups that need you come first.
- Three densities: **standard** (two lines: what it does, then model, loop, MCP, branch and its last words),
  **compact** (one line) and **ultra-compact** (the most sessions on screen). D cycles them.
- The column is **resizable**: drag its right edge (220 to 560 px, 45 % of the window at most), double click or
  Enter on the edge for the usual 312 px, ← → by 8 px (Shift: 32). Its narrowest is also set by the « They wait for
  you » card above (about 290 px today).
- The list is drawn, not built from one widget per session: only what is on screen is drawn, so fifty or five hundred
  sessions cost the same (laid out in well under 150 ms for 500 in the headless check).
- Same identity as the cards: tool glyphs and colours, state colours, the theme's palettes.

## Loop 61 — organise without losing anything

- **Search** (/ to reach it, Esc to clear): every word must match name, repository, branch, tool, model, loop or
  last words. « 12 of 50 · Esc clears » says how much the list is narrowed.
- **Filters**: All, Needs you, Working, ★ Favourites, Ended, each with its count. **Sort**: needs you first, most
  recent, name, state. Favourites lead their repository.
- **Favourites**: the star at the end of a row, or F. **Archives** are apart at the bottom, closed until you open
  them: closed sessions from History, Enter or double click restores one to the sidebar (not started).
- **Non-destructive persistence**: density, sort, filter, search, folded repositories, favourites, the archives
  section and the width are saved in the app's own settings file on this computer. Nothing is written to the engine;
  nothing is deleted, renamed or moved; a setting saved wrong falls back to its default.

## Loop 62 — supervision, only what is known

- Each row says its **activity** (colour **and** shape: filled = working, diamond = your OK, triangle = asks you,
  half ring = starting or writing its summary, check = done, ring = ready, dash = ended, cross = gone).
- **Model**: the one the session was started with, else « — » (and « model unknown » in its tooltip).
- **Loop progress**: only when the session says it (« Loop 57 » in its name or last words), else « — ». Never guessed.
- **MCP**: how many servers it was given and their names; their health is not reported by the engine, so it says
  « health not reported » — never a green dot.
- **Alerts are quiet**: a thin coloured edge on the row, a word, the count on its repository and on the Needs you chip.
  No popup, no sound, no scrolling, no focus taken. « Working for over an hour » is shown, not alarmed. ◌ turns off
  the breathing dots (still: shapes and words remain).

## Accessibility

Keyboard: ↑ ↓ Home End PageUp PageDown move; Enter opens; Space or ← → fold; ← on a session goes to its repository;
F stars; D density; Menu key or Shift+F10 opens the session's menu; / search; Esc clears. Ctrl+F stays the Focus
view's key. The focused row has a ring, not only a colour; every colour is also a shape or a word; tooltips say
everything in words. A drawn list is one node for a screen reader: where Godot offers an accessibility name, the
focused row's words are given to it (not verified with a screen reader).

## Design

The layout follows a spec written for this loop by Claude Fable 5.2 (a design pass inside the same work session):
row heights 40/24/18, a shape for each state, Ctrl+F left to the Focus view, quiet alerts, a focusable resize
handle. Departures: favourites lead their repository rather than a separate group; the archives scroll with the list.
