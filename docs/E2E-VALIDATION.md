# End-to-end validation: clients from outside, provisioning, strict sessions

Plan version **1** · written 2026-12-04 (Loop 54) · against main `bf5bbf1` (Loops 50 to 53).

This plan checks, on the owner's real computer and a real GitHub account, the path that the engine's tests check
with stand-ins: a client from outside (ChatGPT, through OpenAI's tunnel) reads its profile, plans and provisions a
throw-away private repository, starts a session there that must be complete, and that session works for real with
loop0 and the Second Brain, then commits and pushes a small change. It also checks the refusals, a resumed
provisioning, and the manual parts (Remote Control, cleaning up).

**Who runs it.** The owner, or a session the owner directs, with the owner's OK for each step that creates
something. Loop 54 wrote this plan and ran **none** of the steps that create or change something remote. The
results below keep three kinds of evidence apart, and never mix them:

- **real**: run on the owner's computer, against the real services, with its evidence;
- **observed**: seen by another actor (ChatGPT, the owner) and recorded in the Second Brain, not run again here;
- **automated**: covered by the engine's tests with stand-ins (fake gh, bare git repositories, temporary keys), which
  prove the rules, not the real services;
- **not run**: nothing proves it yet.

## Before starting

1. main holds Loops 50 to 53 (`git log --oneline -1` shows `bf5bbf1` or newer) and the engine runs that code:
   `curl -s http://127.0.0.1:8790/health` answers, and the tunnel's MCP process started after the update
   ([TROUBLESHOOTING.md](TROUBLESHOOTING.md)). In ChatGPT, the connector's tools are refreshed: 16 tools (20 with Loop 56's governed terminals).
2. In Agent Manager: the client is « Drives »; its card has Remote Control, the Second Brain, documenting and
   `loop0` ticked, and « provisions repositories »; Repos › Provisioning by clients names one root; public is off.
3. Second Brain GD runs; loop0 is in ⌁ MCP and its **Test** is green.
4. A name for the throw-away repository, chosen once and written in the run's record, for example
   `agent-manager-mcp-validation`. It must not exist on GitHub.
5. A run record: a copy of the results table below, in the Second Brain or in a file outside the repository.

Nothing in this plan opens a port, changes a tunnel, or touches another repository.

## The matrix

| ID | Check | How | Expected | Automated cover |
| --- | --- | --- | --- | --- |
| E2E-01 | Preflight | ChatGPT calls `my_profile` | `launch_options`: remote, brain, document allowed; loop0 allowed, opt-in; `provisioning.allowed` and `permission` true, one root, `public_allowed` false | `test_loop52 …my_profile_says_each_option…`, `test_loop53 test_off_by_default_and_said` |
| E2E-02 | Plan, positive | `provision_plan` with the throw-away name, private | `ready: true`, 11 checks ok, every step « to do », nothing made (GitHub and the root unchanged) | `test_the_plan_changes_nothing` |
| E2E-03 | Refused: permission | untick « provisions repositories », `provision_plan` again; tick it back | `permission` false with its action; `provision_repo` refuses; nothing made | `test_the_owners_policy_and_the_permission` |
| E2E-04 | Refused: require | with Remote Control unticked in the card, `start_session` with `require: ["remote"]`; tick it back | « not started, required but not allowed: remote … »; no session, no worktree, no Brain key | `test_required_but_not_allowed_starts_nothing` |
| E2E-05 | Refused: path and name | `provision_plan` with `root` not in the policy, then with a name holding `/` | `root` or `name` fails with its action; nothing made | `test_collisions_are_never_taken_over`, `test_the_owners_policy_and_the_permission` |
| E2E-06 | Refused: public | `provision_plan` with `visibility: "public"` | `visibility` fails: the owner's policy | `test_public_and_write_only_as_the_owner_allows` |
| E2E-07 | Create the throw-away repository | owner's OK, then `provision_repo` | `state: done`; the repository exists on GitHub, **private**; folder in the root | `test_provisioned_end_to_end_then_a_session_starts_there` |
| E2E-08 | Public key only, SSH | on GitHub › Settings › Deploy keys: one key « Agent Manager GD · <name> », write as asked; from the folder, `git ls-remote origin` with the repository's key | the key is the `.pub` Repos shows (same fingerprint); `ls-remote` answers (empty) | the same test; `test_a_host_key_that_differs_stops_everything` |
| E2E-09 | Clone | `provision_status` | `clone` step: `empty: true`, the unborn branch named | `test_provisioned_end_to_end…`, `test_a_clone_with_commits_says_its_branch` |
| E2E-10 | Strict session | `start_session` in the new repo with `"loop0": true, "require": ["remote", "brain", "document", "loop0"]` | started; `launch.differences` empty; `applied` has all four | `test_the_standard_required_starts_with_all_four_on_and_says_it` |
| E2E-11 | Real MCP calls | the session calls loop0 (`loop0_guide`) and the Brain (`search`, then `propose_item`) | `session_status`: `second_brain` and `document` become **verified**; the Brain shows the proposal and its receipt | not automatable: real servers |
| E2E-12 | Small deliverable | the session writes a README line, commits, pushes its branch | the commit is on GitHub under the branch; nothing on any other repository | not automatable |
| E2E-13 | Partial, then resumed | a second throw-away name; stop it midway (for example log gh out just before `deploy_key`), then fix and call again | first `partial` at the step, with its action; then `done`, the repository made once | `test_stopped_midway_it_is_taken_up_again` |
| E2E-14 | Idempotence | `provision_repo` again on the done name | nothing changes; same `provision` id | `test_called_again_it_does_nothing_twice` |
| E2E-15 | Stop and interrupt | `stop_session` `mode: interrupt`, then `mode: stop` with a reason | interrupt keeps it running; stop keeps its conversation and Brain key, header says who and why | `test_loop51` stop tests |
| E2E-16 | Remote Control | the owner opens claude.ai/code or the Claude app | a session named « <group> · <name> » is there and answers | not automatable: claude.ai's side (`session_status` stays `unverified` by design) |
| E2E-18 | Trust, not pre-authorized (Loop 55) | a new repository not ticked in Repos › Claude Code's trust; `start_session` there | `list_sessions`: `awaiting_trust`, never `working`; `session_status` › `launch.workspace_trust.state: awaiting_trust`; **Trust this folder** in the app, then it starts | `test_loop55 test_not_ticked_it_awaits_trust_never_working_then_the_owner_approves` |
| E2E-19 | Trust, pre-authorized (Loop 55) | tick the repository (or « provisioned too » before E2E-07), then `start_session` there | no question; `launch.workspace_trust.launch.state: pre_trusted` (or `trusted`); a worktree session asks nothing either | `test_ticked_the_first_session_starts_without_a_question`, `test_a_worktree_of_a_ticked_repository_uses_its_main_checkout` |
| E2E-17 | Cleaning up | owner's OK, by hand: delete the repository on GitHub, **Disconnect** it in Repos, remove its folder | none of them left; the client's other repositories untouched | none: no tool deletes a repository |
| E2E-20 | Governed terminal off by default | ChatGPT calls `my_profile`, then `start_terminal` | `terminal.on` false with `why`; `start_terminal` refused; no session | `test_loop56 test_off_until_both_locks_and_said_why` |
| E2E-21 | Governed terminal: injection refused | after the two locks, `terminal_run` `ls \| sh`, `cat ../x`, `cat .env` | each refused with its rule; nothing ran; each in the audit | `test_injection_is_refused_with_its_rule`, `test_paths_stay_inside_the_repository` |
| E2E-22 | Governed terminal: MCP Tunnel Manager | `start_terminal`, `terminal_run mcp-tunnel-manager`, `read_screen`, `terminal_keys` `q`, `stop_session` | its dashboard as text; `q` → exit 0; the terminal shows « ChatGPT runs: mcp-tunnel-manager » | `test_a_curses_program_draws_and_takes_keys`; `tools/demo_terminal.py` (real program, isolated engine) |
| E2E-23 | Governed terminal: isolation | a second client, or an agent, on that terminal; the client on your shell | refused every time | `IsolationTest` |
| E2E-24 | Lifecycle off by default (Loop 57) | ChatGPT calls `my_profile`, then `close_session` on its own session | `lifecycle.on` false with `why`; refused; nothing changes; one « refused » line in `audit/lifecycle.jsonl` | `test_loop57 test_off_by_default_said_why_and_nothing_changes` |
| E2E-25 | Close and restore (Loop 57) | « closes its sessions » on its card; `close_session` twice, then `restore_session`, then with `start` | closed then `already_archived`; its Brain key revoked; restored with a new key; started on its conversation | `test_close_is_stop_plus_history_idempotent_and_restore_brings_a_new_brain_key` |
| E2E-26 | Cleanup plan and apply (Loop 57) | `cleanup_plan` `idle_more_than_h: 72`, `mine: true`; `cleanup_apply` with a wrong phrase, then the right one | the plan changes nothing; protected ones in `left_alone` with why; wrong phrase refused; a session used meanwhile skipped; nothing deleted | `test_plan_is_a_dry_run_apply_needs_the_phrase_and_checks_again` |
| E2E-28 | Secrets by name (Loop 58) | tick a vault name on ChatGPT's card; `start_session` with `secrets` (ticked, not ticked, not in the vault) | given by name; refused with why, nothing started; the value appears in no answer or audit | `test_loop58 SecretsByName` |
| E2E-29 | Configured vs verified (Loop 58) | `session_credentials` before and after its start; change the value in Keys | configured, then verified once handed; `stale` after the change | `test_handed_at_start_is_verified_then_stale_after_a_rotation_in_the_vault` |
| UI-60 | Session Explorer (Loop 60) | Explorer with your real sessions; fold a repository; each density; drag the edge | grouped by repository; folding instant; rows readable in each density; width kept after restart | headless cases `explorer:` (50 synthetic sessions), captures `docs/loops/loop-060/` |
| UI-61 | Organise (Loop 61) | search, each filter, each sort, star two sessions, open archives, restart the app | the list narrows with « n of N »; favourites lead; archives apart and restorable; everything as you left it; nothing changed in the engine | headless cases, captures `docs/loops/loop-061/` |
| UI-62 | Supervision (Loop 62) | standard density on real sessions; one waiting for your OK; keyboard only | model, loop and MCP only when known, « — » otherwise; a quiet edge and a word for the waiting one; focus ring; every state also a shape | headless cases, capture `docs/loops/loop-062/` |
| E2E-33 | Update without losing a session (Loop 63) | `update_check.py --save`, close the app, `kill -TERM` the engine pid it names, reopen the app, `--compare` | every line PASS: sessions N/N, panes same pid N/N, tmux server pid, new engine with its build, tunnels ready with the same pids | `test_loop63` (isolated), docs/UPDATE.md |
| UI-63 | What is running (Loop 63) | setup page (WSL button), after the restart | app, engine: source · version · commit · same as commit; MCP servers counted; no band when app and engine agree | headless `provenance:` cases, capture `docs/loops/loop-063/` |
| E2E-31 | Tunnels seen (Loop 59) | open ⇄ Tunnels with the real MCP Tunnel Manager | each tunnel with health, port and errors as `mcp-tunnel-manager list`/`status` say; key sources by kind only; the external ones read-only | `test_loop59 Seeing` (stand-in) |
| E2E-32 | Tunnels driven (Loop 59) | tick a managed test tunnel, restart it, name typed back; try an unticked or watched one | done through the manager, audited; refused with why; never a second instance | `test_loop59 Acting` (stand-in) |
| E2E-30 | Brain key rotation and restore (Loop 58) | `rotate_brain_key` running, then stopped; close and restore | refused while running; rotated (old revoked); restored with a new key, configured | `BrainKey` |
| E2E-27 | Protections (Loop 57) | a busy session, a service, Remote Control, a dirty or unpushed folder, a kept one | `close_session` refused, each reason named | `Protections` |
| E2E-34 | Resume refused while lifecycle is off (Loop 64) | ChatGPT calls `resume_session` with `check_only: true`, then without, on a throw-away session of its own that is stopped | both `lifecycle_off` with why; still stopped; one « refused » line each in `audit/lifecycle.jsonl` | `test_loop64 Refusals.test_access` |
| E2E-35 | Claude Code resumed (Loop 64) | a throw-away Claude Code session of ChatGPT's in a worktree, told a word to remember; the owner sets « closes its sessions » and stops it; `check_only`, `resume_session`, then ask for the word | `ready`; `resumed`, `continuity: verified`, `kept` all true; it knows the word; again: `already_active` | `test_claude_code_comes_back…` (stand-in) |
| E2E-36 | Codex resumed (Loop 64) | the same with Codex | `resumed`, `unverified`, then `verified` after its next turn; it knows the word | `test_codex_comes_back…` (stand-in) |
| E2E-37 | No conversation to resume (Loop 64) | a throw-away session stopped before anything was said; `resume_session`, then `mode: contextual` | `native_unavailable`, nothing started; then `resumed_contextual`, and the agent says it is new | `NoNativeWay` |
| E2E-38 | After a real crash (Loop 64) | not provoked: at the next real WSL crash, on one session the owner picks, `check_only` then `resume_session` | as E2E-35; the other sessions stay `missing` until asked | `AfterACrash` (tmux killed with SIGKILL, isolated) |

E2E-13 creates a second repository: run it only if the owner wants the resume tested for real; the automated test
covers the rule.

## Results

Fill one line per check, with its kind of evidence. A check is « passed » only with real evidence.

| ID | Status | Kind | Evidence (redacted) | Date |
| --- | --- | --- | --- | --- |
| E2E-01 | observed | ChatGPT, recorded in the Second Brain | 16 tools; remote, brain, document allowed; loop0 allowed, opt-in; `provisioning.allowed` and `permission` true, a root named, `public_allowed` false, `write_keys` true | 2026-12-04 |
| E2E-02 | observed | ChatGPT, recorded in the Second Brain | private throw-away name: `ready: true`, 11 of 11 checks; nothing created | 2026-12-04 |
| E2E-03 to E2E-06 | automated only | engine tests, stand-ins | full suite run in Loop 54 (see its report) | 2026-12-04 |
| E2E-07 to E2E-09 | not run | — | waits for the owner's run | — |
| E2E-10 | real, on an existing repository | this repository, not a provisioned one | the Loop 54 session itself was started by ChatGPT with the four options required: `differences` empty, `applied` remote, brain, document, loop0 all on (session_status, 2026-12-04) | 2026-12-04 |
| E2E-11 | real, partly | the same session | `second_brain: verified` (the Brain answered its calls); loop0 answered `loop0_guide`, `doc_template`, `lint_diagrams`, `validate_report` from the session; after its first proposal, `document: verified` (1 proposal received, waiting for the owner's approval in the Brain). loop0 and Remote Control stay `unverified` in `session_status` by design |  2026-12-04 |
| E2E-12 | real, on an existing repository | this repository | Loop 54's commit pushed to its branch `am/agent-manager-gd-loop-54-documentation-v` (not main) | 2026-12-04 |
| E2E-13 to E2E-15 | automated only | engine tests | — | — |
| E2E-16 | observed, not proven automatically | the owner, on the session's terminal | the Loop 54 session's terminal shows Claude Code's Remote Control confirmation for claude.ai (reported by the owner, 2026-12-04). Agent Manager's `session_status` still says `unverified`, by design: it cannot see claude.ai. Open it on claude.ai/code or the Claude app to close this check | 2026-12-04 |
| E2E-17 | not run | — | nothing to clean: nothing was created | — |
| E2E-18, E2E-19 | real, disposable local repositories | the real Claude Code 2.1.337 and the owner's real `~/.claude.json`, an engine of its own (temporary data folder, private tmux socket), two throw-away local repositories (nothing on GitHub) | ticked: `pre_trusted`, started with no question, `idle`; its worktree: no question; not ticked: `awaiting_trust`, nothing written by the engine; **Approve**: Claude Code started and recorded the trust itself. To be run again on a repository provisioned by ChatGPT | 2026-12-05 |
| E2E-20 to E2E-23 | automated, and real in an isolated engine | `test_loop56`; `tools/demo_terminal.py` with the real MCP Tunnel Manager (temporary HOME, own engine and tmux; no tunnel started or stopped) | see `docs/loops/loop-056-report.json` | 2026-12-05 |
| E2E-20 to E2E-23 through ChatGPT | not run | — | waits for the owner to enable it after review | — |
| E2E-24 to E2E-27 | automated, and the real app on a private display | `test_loop57`; `tools/showcase.sh loop57-cleanup` (fictional workspace, own engine and tmux) | see `docs/loops/loop-057-report.json` and `docs/loops/loop-057/` | 2026-12-20 |
| E2E-28 to E2E-30 | automated | `test_loop58` (an engine and a vault of its own) | see `docs/loops/loop-058-report.json` | 2026-12-20 |
| UI-60 to UI-62 | automated (headless) and captured | `tools_setup_check.gd` (`explorer:` cases), `tools/showcase.sh loop60-explorer loop61-organise loop62-supervise` | see `docs/loops/loop-060/061/062-report.json` | 2026-12-22 |
| UI-60 to UI-62 with real sessions | not run | — | after merge and the app restarted by the owner | — |
| E2E-33, UI-63 | automated on an isolated engine, socket and data; captured | `test_loop63` (`EngineRestartKeepsSessions`, `OldMcpWithNewEngine`); `tools/showcase.sh loop63-provenance` | see `docs/loops/loop-063-report.json` | 2026-12-28 |
| E2E-33, UI-63 for real | not run | — | the owner, at the update (docs/UPDATE.md); the read-only check ran on the real install on 2026-12-28 | — |
| E2E-31, E2E-32 | automated | `test_loop59` (a stand-in of the manager's command line) | see `docs/loops/loop-059-report.json` | 2026-12-20 |
| E2E-31, E2E-32 with the real manager | not run | — | after merge, engine restart; E2E-32 only on a test tunnel the owner chooses, never an active one without their OK | — |
| E2E-28 to E2E-30 through ChatGPT | not run | — | after merge, engine restart and the owner ticking a secret on ChatGPT's card | — |
| E2E-24 to E2E-27 through ChatGPT | not run | — | after merge, engine restart and the owner choosing Lifecycle on ChatGPT's card | — |
| E2E-34 to E2E-38 | automated on an isolated tmux, engine and data | `test_loop64` (stand-ins of Claude Code and Codex) | see `docs/loops/loop-064-report.json` | 2026-12-30 |
| E2E-34 to E2E-37 through ChatGPT, E2E-38 for real | not run | — | after merge and engine restart, with the owner's OK for each, on throw-away sessions ([RECOVERY.md](RECOVERY.md), « Trying it for real ») | — |

E2E-10 to E2E-12 count for the strict launch and real MCP use, **not** for a provisioned repository: they must be run
again there.

## Evidence: what to keep, what to hide

Keep: the tool's answer (JSON) or a screenshot of it; `session_status`'s `launch`; `git log --oneline -1`; the GitHub
page of the repository and of its deploy key (title, fingerprint, read or write).

Hide before keeping anything: API keys and tokens (`sk-…`, `ghp_…`, `gho_…`, `github_pat_…`, `CONTROL_PLANE_API_KEY`),
tunnel ids, client ids and Brain key ids (keep the first four characters), private keys (never copy a file under
`keys/`), e-mail addresses, home folder paths (`/home/<you>` → `~`). Agent Manager masks known secret shapes on
screens (••••); that is best effort, so look again. Screenshots of the app are taken on the private virtual display
(Xvfb), never by opening a window on the owner's desktop.

## Re-running the plan

Bump the plan version when a check changes. Keep each run's results as a new table with its date and the commit it
ran against; never overwrite an earlier run.
