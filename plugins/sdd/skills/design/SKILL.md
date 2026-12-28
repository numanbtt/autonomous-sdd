---
name: design
description: Write the design of an SDD task - how this codebase already does it, who is affected, data, contract, tests, and a checklist to build from. No code.
disable-model-invocation: true
argument-hint: '[<task name>]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git log *) Bash(git grep *)
---

Design task $ARGUMENTS.

Fit it into the system that exists. This is not the place to improve the system, and no application code is written here.

**Before you start**: this folder must be the task's worktree (`sdd task show`). If it isn't, find it with `sdd task list` and enter it with `EnterWorktree`.

## Read
`spec.md`; the scope notes in `task.md`; the sections of the architecture document for the parts involved; titles in the ADR folder; the precedent catalog, its Concern column first and then the rows you need, together with `precedent-added/`.

## Write `design.md` next to the spec
Start from `sdd template design`. Under two pages.

### Precedent: how is this already done here?
List what the change needs (reading and writing data, validation, errors, permissions, dates, money, files, background work, calls to other systems, screens). For each:
- **In the catalog**: that is the design. Check that the cited code still does it. "Don't copy" is forbidden in new code.
- **Not in the catalog**: find out how the code does it today. Send these questions out together, one Explore agent each: *"How does this codebase do <concern> today? The files, the pattern, one example call. Under 10 lines."* Fill in the evidence yourself after opening it.

The existing way wins over a better-known one. If it can't work, or would repeat a known defect, write a decision record (`sdd template adr`, in the ADR folder, status proposed) and say so.

### Impact: who will notice?
For every function, field, endpoint, table, event or component the change alters, find everyone who uses it: a text search for its name, an Explore agent for the ones that aren't found by name (jobs, configuration, other clients of an endpoint, SQL in strings), and `sdd graph affected "<Type.member>"` if the graph is on (it exits 10 when it isn't; that is fine). Each consumer gets a line: adapted here, with the task that does it, or unaffected and why. A consumer discovered after the merge is the most expensive kind.

### The rest
- **Data**: what happens to rows that already exist, and how to go back.
- **Contract**: request, response and every error. Removing or renaming something others use needs a person's yes.
- **Tests**: every criterion with the kind of test that proves it and the file it goes in. What no test here can prove, a person checks: say what exactly.
- **Tasks**: `- [ ] T1 — …`. Each is one commit that builds and has a result you can check. Shared types first, then back end, front end, consumers.

## Check your own design
- Does anything contradict the spec? Does every criterion have a test? Does every consumer marked "adapt" have a task?
- Does it need something the route didn't expect: a schema change, a permission change, a contract change, much more code? Then `sdd task escalate --size … --risk … --why "…"` now.
- Is there a simpler design that meets the same criteria? If yes, take it.

## Close
Show precedent, impact, data and contract, and ask whether to go ahead. Change what they say; count a round with `sdd step redo design` when they send it back. Then `sdd step done design`, which commits the documents.

End with one line: number of tasks, consumers to adapt, whether there is a decision record, and the command `sdd next` names.
