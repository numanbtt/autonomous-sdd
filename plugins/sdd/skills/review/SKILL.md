---
name: review
description: Review an SDD task with fresh eyes - correctness against its criteria, behaviour lost by accident, and security - then fix what was found.
disable-model-invocation: true
argument-hint: '[<task name>]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *) Bash(git show *)
---

Review task $ARGUMENTS.

The reviews are done by agents that haven't seen the code being written. You launch them, and you fix what they find. You don't review it yourself in this conversation: you, or a session like you, wrote it.

**Before you start**: this folder must be the task's worktree (`sdd task show`). If it isn't, find it with `sdd task list` and enter it with `EnterWorktree`.

Repeat until `sdd next` says the review can be closed:
1. `sdd next --agents`
2. It asks for reviewers: launch exactly those, unchanged, all in one message, and wait.
   It asks for a fix: run `sdd guide review/fix` and follow it yourself.
3. `sdd review status` shows what was found and what is still open.

With a person at hand, show them the medium findings you would rather not fix, with your reason, before you defer any.

Then `sdd step done review`.

End with a few lines: which reviews ran, what they found, what became of it, and the command `sdd next` names.
