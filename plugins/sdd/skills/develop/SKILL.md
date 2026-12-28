---
name: develop
description: Build an SDD task from its design (or its criteria on small routes) - tests first, one commit per task, full check green.
disable-model-invocation: true
argument-hint: '[<task name>]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *) Bash(git show *) Bash(git restore *)
---

Build task $ARGUMENTS.

**Before you start**: this folder must be the task's worktree (`sdd task show`), and `git status` must be clean. If it isn't the worktree, find it with `sdd task list` and enter it with `EnterWorktree`. If it isn't clean, somebody stopped half way: read `git diff`, commit what fits the design and builds, `git restore` the rest, and go on from there.

**Every task is ticked already?** Then this step is being repeated: `sdd task show` says why under "Route changes", usually because the main branch moved on. Merge it (`git merge <remote>/<main branch>`), resolve conflicts so that both changes keep their effect, commit, and go to 4.

## 1. The tests come first
If `sdd next` says the current step is `tests`: run `sdd next --agents`, launch the agent it prints and wait. Somebody who hasn't seen the code writes the tests from the criteria; that is what makes them worth something. Then commit its files (`test(<scope>): …`; check that `git status` shows them, some projects ignore new test files and need `git add -f`), and close the step as `sdd next` says.

## 2. Read
- `design.md`: tasks, precedent, impact, contract. On small routes `task.md`: criteria and scope notes. Then derive the tasks (one is fine) and write them there as `- [ ] T1 — …`.
- The test files that were just written. They define names and signatures the design left open.
- The catalog rows for what you touch, and `CLAUDE.md` files of the folders you work in.
- `sdd config get commands`.

**See the new tests fail first**, for the right reason: `sdd run test_one "<filter>"` (or `sdd run test`); it installs what a fresh folder lacks. A test for a bug that already passes doesn't reproduce the bug: find out why before you change anything. For a refactor it is the other way round: the tests must pass now and still pass at the end.

## 3. Build, one task at a time
1. Write the least code that does it, in the style of the code around it. Follow the precedent named in the design even if you would choose differently. No abstractions for later, no unrelated clean-up, no left-over TODOs, no commented-out code. The plain solution that meets the criteria is the right one: an exotic case nobody asked about is a line in the build notes at most, never more code.
2. **Every existing line you remove or change needs a reason from the criteria or the design.** If you replace a block, account for each thing it did: saving, logging, notifying, checking, releasing. If you add an early return, know which cases now skip the rest.
3. Adapt the consumers the design lists.
4. Run the narrow check: `sdd run build`, then `sdd run test_one "<filter>"`.
5. A failing criteria test means the code is wrong. Change the test only if it misreads its criterion, and say so in the build notes. Never loosen, skip or delete a test to get past it.
6. Tick the task and commit, in this project's form (`sdd config get commits`, `git log`), for example `fix(<scope>): <what> (T2)`. A schema migration gets its own commit. Before each commit look at `git diff --staged`: no secrets, no build output, nothing unrelated.

## 4. Look at the whole
- `sdd check` runs everything. Fix until it is green. It remembers what passed, so running it again on the same code costs nothing. If it can take more than a few minutes, run it in the background with `timeout` 7200000 and wait for it; without that number a run nobody watches is cut off.
- `sdd review brief --kind regression` prints a ledger of every place where existing behaviour could have changed. Go through it now, as if somebody else had written this. Whatever has no good answer: restore it. This is the cheapest moment to find it.
- `sdd risk` and `sdd size` measure what the change really is. If they find more than was planned: `sdd task escalate --risk … --size … --why "…"`. That adds the review it needs; it isn't a failure. If the task now needs a schema change, a permission change or a broken contract nobody planned, stop and say so.

## 5. Close
Write "Build notes" in `task.md`: where you deviated from the design and why; what you found but left alone; what a reviewer should look at first. Then `sdd step done develop`, which commits the documents.

End with a few lines: tasks done, check result, deviations, and the command `sdd next` names.
