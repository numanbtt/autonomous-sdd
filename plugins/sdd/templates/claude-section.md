## SDD workflow

Changes go from ticket to pull request through the `sdd` plugin. Rules: `.sdd/config.json` (`sdd config show` prints them with the defaults).

**Read before acting.** These are long: search for the section you need instead of reading them whole.

| Document | What it settles |
|---|---|
| `{prd}` | what the product does, by requirement id (`FR-…`), and its known defects (`D-…`). Where it and the code disagree, the code wins; report it. |
| `{architecture}` | how the system is built |
| `{precedent}` | how this codebase already does each recurring thing, with evidence, and the mistakes not to copy. Follow "Do this". |
| `{gitrules}` | branches, commits, pull requests, and what an agent may and may not do |
| `{features}/<task>/` | what was asked, decided, built and reviewed for one task |

**Working on a task**
- One task = one branch = one worktree under `{worktrees}/` = one session. Never switch branches in the main checkout.
- `/sdd:autopilot <ticket>` takes a ticket to an open pull request. Step by step: `/sdd:task` → `/sdd:spec` → `/sdd:design` → `/sdd:develop` → `/sdd:review` → `/sdd:finish`. `/sdd:resume` continues anything.
- `sdd next` says what a task needs now. `sdd check` runs everything that must pass: `{check}`

**What the agent may do on its own:** create work branches from `{base}`, commit to them, push them, and open pull requests into {stages}.
**What it never does:** approve, merge, close or auto-complete a pull request; push to {protected}; force-push, rewrite pushed history, delete remote branches or tag; skip hooks; commit secrets. A person reviews and merges.
