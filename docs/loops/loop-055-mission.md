# Loop 055 — Safe auto-trust for owner-authorized workspaces · agent-manager-gd

> Mission rendered by loop0 · 2026-12-05 · saved as `docs/loops/loop-055-mission.md` (this project keeps its loop files in `docs/loops/`)
> Project: `agent-manager-gd` · Loop: `loop-055` · Repository: existing — inspect before changing · Size: medium

## Objective
A Claude Code session started by Agent Manager in a repository the owner authorized starts without Claude Code's workspace trust question, through the officially documented method, with path and TOCTOU checks and an audit log; anywhere else, a session blocked on that question is shown as awaiting_trust (never working) and the owner answers it explicitly.

## Context
- Second Brain 6396526a39924084: the incident note; Loop 54 deferred auto-trust to Loop 55.
- Claude Code 2.1.337: no CLI flag trusts a folder interactively; its docs (code.claude.com/docs/en/permissions) give projects["<repo root>"].hasTrustDialogAccepted in ~/.claude.json as the manual method; worktrees use the main checkout's root.
- Before this loop, Sessions.activity() reported a Claude session blocked on the trust question as working (no hook state yet, the terminal's command was running).

## Request (user’s words)
> LOOP 55 — SAFE AUTO-TRUST FOR OWNER-AUTHORIZED WORKSPACES. Incident 2026-12-05: first session c005fe48 in freshly provisioned PUBLIC sonixz/mcp-test-server repo presented `Yes, I trust this folder`, forcing user approval and blocking unattended bootstrap. […] Implement SAFE pre-authorization only for canonical paths inside selected owner-approved connected repo/worktree, with path verification, symlink/TOCTOU protections, explicit owner policy, no blanket bypass and NEVER use --dangerously-skip-permissions. Prefer officially supported method […] If no supported secure non-interactive mechanism exists, implement detection/state `awaiting_trust` and explicit user-facing approval required, rather than fake autonomy. Ensure initial agent session cannot be reported as actively working while blocked on trust […] Report exactly whether auto trust worked and all caveats.

## Decisions
### Proposed — recommendations, not confirmed; you may revisit them with a stated reason
- **Mechanism:** Documented projects[root].hasTrustDialogAccepted key, written by the engine for ticked repositories; screen detection and explicit owner approval otherwise — The only documented method; no CLI flag exists; Enter alone answers No, exit
- **Default:** Off; per-repository ticks; no blanket option

## Scope
- Owner policy (off by default): ticked connected repositories, optional provisioned ones; API owner-only, Repos page band.
- Pre-trust before every Claude Code launch path (create, restart, resume, fork) for the main checkout, with canonical-path, no-link, main-checkout, ownership and inode re-checks; one-key atomic write of Claude Code's file; revert on change.
- awaiting_trust / starting activities; session_status launch.workspace_trust; wait_for_session returns; send refused while asking; app button « Trust this folder » that verifies the folder on screen.
- Audit log audit/workspace-trust.jsonl.
- Tests with a stand-in Claude Code; a real check with the real Claude Code on disposable local repositories.
- Docs: CHANGELOG, SECURITY, MCP, TROUBLESHOOTING, E2E-VALIDATION, website card.

## Out of scope
- Codex's own trust (its config.toml).
- Cloud sandboxes (their own Claude Code config).
- Merging into main, pushing main, the website online, a release.

## Loop contract
Follow the loop described in `LOOP.md` at the repository root: **Mission** → **Discover** → **Plan** → **Build** → **Validate** → **Document** → **Report**. If `LOOP.md` is missing, say so in your report and follow these steps anyway.

## Acceptance criteria
- [ ] A Claude session blocked on the trust question is never reported as working (automated and real).
- [ ] A ticked repository's first session and worktree sessions start with no question (real check).
- [ ] Nothing is written for an unticked repository, a link, a subfolder or worktree as target, a non-git folder, home or root; a swapped folder is reverted.
- [ ] Claude Code's file keeps every other key; a concurrent write is not lost; an unreadable or missing file is never written.
- [ ] Never --dangerously-skip-permissions; no MCP tool can set the policy or answer the question.
- [ ] Full Python suite green; nothing created on GitHub; main untouched.
- [ ] Real use: the application launched and its main flows used through its window (not only through tests that call the code directly), with screenshots or transcripts in the devlog; what is handed to the user to use (a link, a command, a password) is tried exactly as it is written to them; if that cannot run here, the check is `not_run`, carried over and named in the summary.
- [ ] This mission is saved as `loops/055-mission.md` and the report as `loops/055-report.json`.
- [ ] The project documents listed in `LOOP.md` and their diagrams are updated wherever this loop changed what they describe.
- [ ] If the devlog standard is on: `devlog/loop-055.html` tells this loop and is linked from `devlog/index.html`.

## Risks and unknowns
- The key is documented as a manual method; its stability across Claude Code versions is not promised.
- Claude Code does not appear to lock ~/.claude.json: a race window remains between the last check and the replace.
- Screen detection depends on the question's wording (2.1.337).

## Honest reporting
The honest reporting rules in `LOOP.md` apply: a test is `passed` only if you ran it and saw it pass; anything not executed is `not_run`. Only the user accepts a loop.
