---
name: finish
description: Close an SDD task - prove every criterion, bring the project documents up to date, write the pull request text, record what was learned, and open the pull request.
disable-model-invocation: true
argument-hint: '[<task name>] [--stage <name>]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *) Bash(git grep *)
---

Finish task $ARGUMENTS.

**Before you start**: this folder must be the task's worktree (`sdd task show`). If it isn't, find it with `sdd task list` and enter it with `EnterWorktree`.

If the task already has a pull request (`sdd pr show`), this is an update or a later stage: go straight to 6.

## 1. Prove the criteria
`sdd ac list`. For each: open the test and make sure it would fail if the criterion were broken. Then `sdd ac prove AC1 --by "<test file>: <test name>"`, with the name exactly as it stands in the file. One that no automated test can prove here: `sdd ac open AC4 --why "<exactly what a person has to do and what they should see>"`. Never claim a proof you haven't looked at.

If a smoke command exists (`sdd config get commands.smoke`), run `sdd run smoke`. Don't start the application any other way: its settings may point at a shared or live system.

## 2. Bring the requirements up to date
If the build changed what a requirement says, correct the deltas first. Replace every `TBD` with the real `path/file.ext#name`. Then `sdd deltas apply`. If it calls a row stale, somebody changed that requirement in the meantime: merge the base branch, read their change, decide whether yours still holds, copy the new `before:` row and apply again.

## 3. Bring the other documents up to date
Apply the table "Other documents this changes" from the spec, exactly that. Then two things a table can't foresee: a decision record that was followed becomes `accepted`; a new pattern, dependency or setting the build notes mention goes into the architecture document. Change nothing else there: a citation whose code only moved is still right.

New precedent: for each concern in the design's precedent table that wasn't in the catalog, or whose evidence is gone, add a row to `<precedent_added>/<date>-<task>.md` (path: `sdd config get paths.precedent_added`) with the columns `| Section | Concern | Do this | Evidence | Don't copy |`. Don't edit the catalog itself; tasks running side by side would collide there.

`sdd docs check <the documents you changed>`

## 4. Write for the person who reviews
`pr.md` in the task's folder, from `sdd template pr`. They have ten minutes and don't know what you know. What is different after this merge, why, and where they should look twice. No list of files, no praise. The criteria, review results, decisions and links are added automatically. If this session ends pull request texts with a fixed line, add it under a last heading `## Footer`.

## 5. Record what this taught
With a person at hand, ask: "Was there anything you had to correct?" Then `sdd learn --note "<one line: what went differently than planned, or what went smoothly>"`. Time and tokens are measured, not estimated.

`sdd step done finish`, which commits the documents.

## 6. The pull request
*In a task that runs without a person, stop here: whoever orchestrates opens it.*

`sdd pr open --dry-run` shows the text. Then `sdd pr open`. It merges the base branch if that moved on, checks again, pushes, and opens or updates the pull request. When it refuses, it says why, and `sdd next` names the step.

A later stage: `sdd pr open --stage <name> --confirmed "<who confirmed the stage before, and what they checked>"`. Ask the person for that; it is theirs to say.

End with: the link, whether it is a draft and which decisions wait for a person, and what happens next. A person reviews and merges. After the last merge, `sdd clean` in the main checkout removes the task's folder.
