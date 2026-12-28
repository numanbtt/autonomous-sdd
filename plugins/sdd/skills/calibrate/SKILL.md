---
name: calibrate
description: Improve the SDD process from what finished tasks taught - propose changes to sizes, risk paths, templates and the precedent catalog, with evidence, and apply what a person approves. Run it every five tasks.
disable-model-invocation: true
argument-hint: '[--dry-run]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git log *) Bash(git diff *)
---

Calibrate the process. $ARGUMENTS

You improve the rules, not the code, and every change needs a person's yes. A process that edits itself unwatched drifts, and nobody can say afterwards why it behaves the way it does.

## Read
- `sdd stats`: the tables and signals. `.sdd/learnings/*.json` for the details behind a signal.
- `.sdd/config.json`, and `sdd config show` for the defaults behind it.
- The files in `precedent-added/`.

## Propose, at most six, strongest evidence first
Each with its evidence (which tasks, how many), the exact change as a diff, and in one line what should get better.

- **Sizes** guessed too small again and again → signals or caps in `size`.
- **A risk** found only while building → its paths in `risk_paths`, or a word in `risk_signals`.
- **Reviews** that keep finding serious things on small tasks → an extra review on that route. Reviews that never find anything → test them before trusting or dropping them: plant a known bug in a scratch branch.
- **The same finding twice** → a "Don't copy" row, or one line in `CLAUDE.md`, phrased as an instruction.
- **A spec or design that keeps coming back** → say what its template lacks.
- **Precedent**: fold every row of `precedent-added/` into its section of the catalog: same concern → merge; a mistake → into that row's "Don't copy". Then look at each row you touched and drop what no longer resolves (`sdd docs check`). The catalog should not grow except for new concerns: nobody reads a list that only gets longer.

Fewer than three tasks behind a signal is a hunch, not evidence (two are enough for the same finding twice). Say so, and leave it.

With `--dry-run`, stop here.

## Apply
Ask with AskUserQuestion which ones to apply (several can be chosen). This changes the rules for everybody, so it is a task of its own: `sdd task new --type chore --size XS --title "Calibrate the process" --why "sdd stats"`. Enter its worktree, make the changes, `sdd config check`, delete the folded files, and note each change with its evidence in the build notes. Commit, then `sdd check`, `sdd step done develop` and `/sdd:finish`.

End with: what was applied, what was turned down, and what to watch over the next five tasks.
