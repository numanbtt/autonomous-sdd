---
name: spec
description: Write the spec of an SDD task - what is built, how done is proven, and which requirements change. No design, no code.
disable-model-invocation: true
argument-hint: '[<task name>]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git log *)
---

Write the spec for task $ARGUMENTS.

You decide *what* and *how we will know*. Not how it is built.

**Before you start**: this folder must be the task's worktree (`sdd task show`). If it isn't, find it with `sdd task list` and enter it with `EnterWorktree`.

## Read
1. `task.md` in the task's folder: brief, scope notes, tickets.
2. The rows of the requirements document it names, and their neighbours. Nothing there about this: that is worth knowing, and the spec adds the requirement.
3. The part of the code the change is about, enough to know what happens today. Most wrong specs describe a system that doesn't exist.

## Write `spec.md` next to `task.md`
Start from `sdd template spec`. Under one page; if it doesn't fit, the task should be split, so say how.

- **Criteria** decide everything that follows: the tests are written from them by someone who sees nothing else. Each one is a situation, an action and a result somebody can observe. Cover the main path; each way it can fail for a user, with the exact outcome; who may not do it; empty, missing, twice, at the limit; what must stay as it is. By type: a bug starts with the reported case; a refactor lists the behaviours that must not change; infrastructure names the state you can look at afterwards. Several tickets: tag each criterion, `AC3 (#14)`.
- **Silence**: where the request doesn't say something that changes the result, write `[NEEDS CLARIFICATION: question]` right there. Don't guess, and don't collect the questions at the bottom.
- **Requirement deltas**: the requirements document describes the system as it is; this says how it changes. For each row that is added, modified, removed or resolved, one entry in the template's grammar. `before:` rows are copied exactly, which is how a change somebody else made meanwhile gets noticed. A repaired defect is RESOLVED. "None." is normal for refactors.
- **Other documents this changes**: only what will really be wrong after the merge.

## Clear up the questions
Ask what you marked, in one go with AskUserQuestion:
- At most four, the ones that change the result most: scope first, then data, security and money, then what users see.
- Two to four concrete answers each, your recommendation first with its reason.
- For the rest, take the answer you would have recommended.

Put every answer in the text where the marker was, and one line in "Clarifications": `- <date> Q: … → A: … (person | assumed)`.

## Close
`sdd deltas check`, then show the criteria and the deltas and ask whether that is what they want. Change what they say; count a round with `sdd step redo spec` when they send it back. Then `sdd step done spec`: it refuses a spec with blanks, open questions, or a ticket without a criterion, and otherwise commits the documents.

End with one line: how many criteria, what changes in the requirements, and the command `sdd next` names.
