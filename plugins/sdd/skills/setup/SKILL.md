---
name: setup
description: Set a repository up for spec-driven development - connect the machine, find out how the project works, and write every document and rule that is missing (architecture, requirements, precedent catalog, git rules, CLAUDE.md, permissions). Run once per repository, and once per machine to connect it.
disable-model-invocation: true
argument-hint: '[--auto] [--private] [quick | standard | full]'
allowed-tools: Bash(sdd *) Bash(git status *) Bash(git log *) Bash(git diff *) Bash(git show *) Bash(git ls-files *) Bash(git branch *) Bash(git grep *) Bash(git fetch *) Bash(git rev-parse *) Bash(git add *) Bash(git commit *) Bash(claude --version)
---

Set this repository up. $ARGUMENTS

When you are done, the repository holds everything the process needs to work well: rules in `.sdd/config.json`, an architecture document, a requirements document with ids, a catalog of how this codebase does things, git rules, a section in `CLAUDE.md`, and permissions. What exists is used as it is and never overwritten. You write no application code.

- `--auto`: ask nothing. Take what the repository shows, or your recommendation, and list the assumptions at the end.
- `--private`: nothing of this process enters the repository. For customers who want to see product code only.
- `quick`, `standard` (default) or `full`: how long and detailed the documents get. Expect about ten minutes for a small codebase and an hour or more for a large one; say so before starting.

A document that exists under another name is used where it is (`paths`), if it can do the job: the requirements document needs an id per row, the catalog evidence per row and a part on tests. `sdd init start` adopts only those. The others are listed at the top of the config: read them while writing ours, and link to them.

## 1. Where do we stand
`sdd doctor`, then `sdd init status`.
- Something is marked NO: fix what you can without a password, and give the person the exact command for the rest. `sdd connect gh|az|glab` prints the sign-in command; with `--isolate` this repository gets a sign-in of its own, for git too, which is right for anyone who works for more than one customer. Never sign in for them, and never ask for a password or token.
- Set up already: then this is only a new machine. When `sdd doctor` says ready, say so and stop. "never seen green here" is normal: the first task runs the check in its own folder. You are on the main branch, so change and commit nothing. If a rule or document is really missing, that is a task of its own: `sdd guide docs`.
- It says to `git pull`: this checkout is behind. Ask the person to do that and to open a new session, and stop.
- `--private` on a second machine: the person copies `~/.sdd/private/<repository>` from the first one to the same place here; `sdd init start --private` then brings the documents back, and `sdd init apply` does the rest.

## 2. What the repository shows
`sdd detect`. Look at the odd ones yourself: more than one build system, no tests, long-lived branches besides the main one, tracked files that may hold secrets (tell the person which files, never the content).

## 3. What only the team knows
Unless `--auto`: one AskUserQuestion, at most four questions, each with what you found as the recommended answer. Ask only what the code can't tell:
1. Where do tickets live? (`sdd detect` guesses from remotes and commit messages.)
2. How does a change reach production? One pull request into the main branch, or one per environment?
3. May SDD's documents be part of the repository, or should it be `--private`?
4. Anything off limits, or anything people always get wrong here?

## 4. The rules
`sdd init start` creates a setup branch in its own worktree and a first `.sdd/config.json`; enter it with `EnterWorktree` and its `path`. With `--private` there is no branch and no worktree: the file is in `.sdd/` right here, ignored by git on this machine, and you stay where you are.

Then run `sdd guide setup/config` and follow it: commands, stages, risk paths, tests. When it is done, `sdd config check` shows no error, and `sdd init apply` has written permissions, ignore rules, the `CLAUDE.md` section and folders.

## 5. Prove the check
`sdd check --baseline` runs the full check on the untouched code. Green: good. Red: it records which tests already fail, so that later work is judged on what it breaks itself; tell the person which. If it says the failures can't be told apart, choose a check command that passes today and say what it leaves out. No tests at all: the build is the check for now, and the first task should add some.

## 6. The documents
`sdd docs missing`, then `sdd guide setup/documents` and follow it. It writes what is missing, in an order where each document helps the next, with several agents side by side.

## 7. Check everything
- `sdd docs check` until it finds nothing: every citation resolves, no blank is left, every table is whole.
- `sdd init status` until it says complete. Lines marked "worth a look" may stay once you have looked; don't invent a risk path to silence one.
- Read each document once yourself, as someone who will rely on it. Open five citations at random and see whether they say what the text claims. If one doesn't, check that whole section.

## 8. Hand over
Commit in pieces: the rules, then one commit per document (`docs: add the architecture document`). In private mode: `sdd save -m "set up"`.

Shared mode: write the pull request text to a file outside the worktree, the way `sdd guide pr-description` says: what this adds and why; what you need from the team, with the three or four questions that matter most (`sdd docs questions` has them all); suspected defects, most serious first; what merging it changes for them (nothing runs by itself; `CLAUDE.md` and permissions apply to Claude Code sessions). Then `sdd init pr --body <file>`.

End with:
- the pull request, or where the private documents are;
- what the team has to answer or correct, most important first;
- defects worth a ticket right away;
- how to start once it is merged: `git pull` in the main checkout, open a new session there, `/sdd:autopilot <ticket>`. For another machine: install the plugin and run `/sdd:setup` there.
