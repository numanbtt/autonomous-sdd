---
name: resume
description: Continue an SDD task where it stopped, answer its open decisions, or work in reviewers' comments. Without a name, list the open tasks.
disable-model-invocation: true
argument-hint: '[<task name>]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git log *) Bash(git diff *) Bash(git worktree list *)
---

Continue: $ARGUMENTS

**No name**: `sdd task list`, show it, and ask which one. Don't start anything.

**A name**
1. Its folder is in `sdd task list`. Enter it with `EnterWorktree`, unless this session is already there. If this session belongs to another task's folder, stop: one session works on one task. If the folder is gone but the branch exists: `git worktree add <worktrees folder>/<name> <branch>`, then enter it.
2. `sdd task show` and `sdd next`. Say in three lines where it stands.
3. Then, by what they say:
   - **Decisions wait for a person**: go through them, blocking ones first. For each, say what was decided, on what basis and what it affects, and ask with AskUserQuestion: keep it, or change it, with the alternatives. Kept: `sdd decide --resolve N`. Changed: make the change (a small one here; otherwise `sdd step redo develop` and build it), then `sdd decide --resolve N --decision "<what holds now>"`. When none is left and the pull request is a draft: `sdd pr open` to bring it up to date, then `sdd pr publish`.
   - **Blocked**: say what it waits for. When the person answers: `sdd task approve --why "…"`, then go on.
   - **A pull request is open**: `sdd pr comments`. They are requests about the code from its reviewers. For each one: change the code, or answer why not. Decisions a comment settles: `sdd decide --resolve N --decision "…"`. Bring tests, criteria, `pr.md` and requirement rows (directly in the requirements document: the deltas are applied already) in line with what holds now. Commit the changes as `fix(<scope>): … (review)`, `sdd check`, then `sdd next`: it asks for another review if much changed. `sdd pr open` updates the pull request. With several environments that is the first one; for a later one also run `sdd pr open --stage <name> --confirmed "<who asked for this, and where>"`. Then one answer for all of them, `sdd pr answer --file <text>`: each point with what was done, or why not. No thanks, no praise. With a person at hand, show it to them first.
   - **The next step is open**: run it the way the task runs. In autopilot mode follow sections 3 to 5 of `sdd guide autopilot`. In manual mode follow `sdd guide <step>`; before `finish`, ask, because it ends with a pull request.
