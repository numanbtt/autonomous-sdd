# Git rules

For everyone who commits here, people and agents alike. Setup wrote this from the repository's history and the team's answers; the team owns it from now on.

## 1. Branches and environments
| Branch | What it is | Who may push to it |
|---|---|---|
| `‹main branch›` | ‹production, or the integration branch›; the only base for new work | nobody directly: pull requests only |
| `‹environment branch, or delete this row›` | ‹environment› | nobody directly |
| work branches | one per task | their owner |

‹One sentence on how code moves between these branches. If there are environment branches: they receive code and are never a source for work branches or for production.›

## 2. From branch to production
‹Numbered steps from creating the branch to the last merge, one pull request per stage, with who confirms each stage.›

## 3. Branch names
`‹pattern, e.g. {type}/{date}/{short-name}›` with types `feat`, `fix`, `refactor`, `chore`, `docs`, `test`. Example: `‹example›`.

### 3a. One worktree per task
Every task gets its own folder under `‹.claude/worktrees›/`, cut from the freshly fetched main branch. Nobody switches branches in the main checkout to work on a task. That way tasks run side by side without disturbing each other. `sdd clean` removes the folders of merged tasks.

## 4. Commits
Conventional Commits: `type(scope): imperative summary`, at most 72 characters; the body says why.

| Scope | Covers |
|---|---|
| `‹scope›` | ‹folder or module› |

One logical change per commit. The project builds at every commit, with one exception: a task's tests are committed before its code. A schema migration gets its own commit. Tickets are linked as `‹#12, AB#12 or KEY-12›`.

## 5. Pull requests
Title: a Conventional Commits subject with the ticket at the end. Small enough to review in about fifteen minutes. Merge method: ‹merge commit, squash or rebase›. A person reviews and merges every pull request.

## 6. Keeping up and conflicts
When the main branch moves on, merge it into the work branch. No force-push to a branch others can see. Conflicts are resolved on the work branch.

## 7. Never commit
Secrets (they belong in ‹where secrets live here›), build output, personal editor settings. If a secret gets in: stop, tell a person, rotate it. Don't rewrite history.

## 8. What the server enforces
‹Required reviews, status checks, who may bypass. "[TO CONFIRM: which branch rules are switched on?]" if unknown.›

## 9. Agents
**May:** create work branches from the main branch, each in its own worktree; commit to them; push them once the full check passes; open pull requests. A later stage only after a person confirmed the one before.

**Must not:** approve, vote on, merge, close or auto-complete a pull request; push to a branch from the first table; branch from an environment branch or merge one into a work branch; force-push, amend or rebase pushed commits, delete remote branches, create tags; skip hooks; work on two tasks in one worktree; change pipelines or repository settings unasked; commit secrets.

**Before every commit:** the build and tests pass (except for tests committed before their code), the staged diff holds no secrets, build output or unrelated changes, and the branch is the task's own.
