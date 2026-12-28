---
name: docs
description: Write or refresh one project document SDD relies on (architecture, requirements, precedent catalog, git rules) from the code, with evidence for every statement.
disable-model-invocation: true
argument-hint: 'architecture | prd | precedent | gitrules   [quick | standard | full]'
allowed-tools: Bash(sdd *) Bash(git ls-files *) Bash(git log *) Bash(git branch *) Bash(git status *) Bash(git grep *)
---

Write or refresh: $ARGUMENTS

Run `sdd guide setup/documents` and follow its section for that document. Differences from a first setup:

- **It exists already**: keep its structure, ids and everything people wrote. Never renumber or reuse an id. Correct what the code contradicts, add what is missing, and mark a statement you can't confirm with `[TO CONFIRM: …]` instead of deleting it. `sdd docs check` lists the citations that no longer hold: start there.
- **Where**: a document change is a change like any other. Outside a task, start one: `sdd task new --type docs --size XS --title "Refresh the <document>"`, enter its worktree, make the change and commit it, then `sdd check`, `sdd step done develop` and `/sdd:finish`.
- `sdd docs questions` lists what only the team can answer. Ask the person those they can answer now, with AskUserQuestion, and put the answers in.

End with: what changed, how many statements were corrected, how many questions are left.
