# Loop 056a — Consolidation of Loops 55 and 56, and git run by the engine without the repository's programs · agent-manager-gd

> Mission rendered by loop0 · 2026-12-20 · saved as `docs/loops/loop-056a-mission.md` (this project keeps its loop files in `docs/loops/`; there is no `LOOP.md` at the root, the contract below is followed as written)
> Project: `agent-manager-gd` · Loop: `loop-056a` · Repository: existing — inspect before changing · Size: medium
> Go: the owner's green light of 2026-12-20 for Loops 55–59 (Second Brain 429440bd3c6a4290); no merge to main, no deploy, no engine restart.

## Objective
Bring Loop 55 (ef8318f, opt-in workspace trust) and Loop 56 (546a13e, governed terminals) onto one isolated branch from local main, keep both whole, and close their technical gates: every git the engine runs on a folder an agent can write (diff review, worktree status, finish, repos, workspace trust, governed terminal) runs none of the repository's own programs (fsmonitor, filters, external diff, textconv, hooks, pager, merge drivers), and a folder that only claims to be a worktree is never trusted.

## Context
- Local main aae331a is one commit ahead of origin/main 6af2abb; 55 and 56 are both based on 6af2abb and unmerged.
- Loop 56 already turned core.fsmonitor off in engine/repos.py and in the governed terminal's git; review.py and sessions._git (worktree_status, finish) ran plain git.
- A worktree shares its repository's .git: an agent working in one can write .git/config, hooks and .gitattributes.

## Request (user’s words)
> PY, 20 déc 2026 : « Consolide les travaux existants sur branche isolée, commits et tests par loop […] 55 : auto-trust Claude Code sur répertoires explicitement autorisés par propriétaire, off par défaut, pas de désactivation globale des permissions; valider paths/worktrees, refus hors scope. 56 : terminer terminaux MCP gouvernés (programmes allowlist, sans shell arbitraire, ACL dédiées), durcir review.py/worktree_status face aux git hooks/config/fsmonitor; valider branches et intégration isolée. »

## Decisions
### Assumed — revisit if the environment says otherwise
- **Merge driver in config at finish:** refuse the engine-run merge and name the keys; never run it without the repository's programs (that could produce a wrong merge silently) — owner away; refusing is reversible and explicit.
- **Hooks on engine-run git:** core.hooksPath=/dev/null for every git the engine runs, merge included — hooks in a shared .git are writable by the session's agent.

## Scope
- Merge ef8318f then 546a13e into am/agent-manager-gd-loops-55-59-autonomie-m-2, conflicts resolved keeping both.
- engine/safegit.py: git with fsmonitor, hooks, pager, external diff, signatures, untracked cache off on the command line; filter drivers named by the config neutralised; no inherited GIT_* variables.
- review.py, Sessions._git/_read_branch/worktree removal, Repos._git, workspace_trust git calls and the governed terminal's git through it.
- finish(merge): refused, with the key names only, when the repository's config names a filter, merge or diff driver.
- Workspace trust: a folder outside the checkout must be listed by git worktree list of the ticked repository.

## Out of scope
- Merging into main, pushing main, engine restart, enabling anything on the owner's machine.
- E2E-18..23 through ChatGPT (after merge and restart, owner's OK).

## Loop contract
Mission → Discover → Plan → Build → Validate → Document → Report.

## Acceptance criteria
- [ ] Full Python suite green after the merges and after the hardening.
- [ ] A planted fsmonitor/filter/textconv/external diff/hook/pager program provably runs with plain git and does not run through the review, the worktree reads or a worktree add.
- [ ] A finish with merge is refused with the driver key named; HEAD unchanged.
- [ ] A forged .git file pointing at a ticked repository is refused by the trust check; the configuration file is not written.
- [ ] Godot scripts touched by the merge parse headless.
- [ ] Real use: the application launched and its main flows used through its window; if that cannot run here, the check is `not_run`, carried over and named in the summary.
- [ ] This mission is saved as `docs/loops/loop-056a-mission.md` and the report as `docs/loops/loop-056a-report.json`.

## Risks and unknowns
- Neutralised filters make an LFS file look modified in the review when its stat is racy (display only).
- A repository that really uses a merge driver cannot be finished from the app: the owner merges it by hand.

## Honest reporting
A test is `passed` only if it was run and seen to pass; anything not executed is `not_run`. Only the owner accepts a loop.
