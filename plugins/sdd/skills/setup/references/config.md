# The rules in `.sdd/config.json`

A first version is there, filled from what the repository shows. Go through it part by part, correct it, and delete what doesn't hold. Only what differs from the plugin's defaults belongs in the file. `sdd config show` prints both together, `sdd config defaults` the defaults with an explanation of each setting. Comments (`//`) are allowed. A list replaces the default list; put a `+` before its name to add to it instead: `"+write_patterns": ["…"]`, `"+ask_first": ["…"]`. Change values in the file, or with `sdd config set 'key=value'`, which drops the comments.

## `repo`, `host`, `tracker`
Check the base branch against how people really work: `git log --oneline -15 origin/<branch>` and the newest branch names. Look at five recent branch names and set `repo.branch_pattern` to what this team does: `{type}/{date}/{name}`, `feature/{ticket}-{name}` and so on. `{name}` is required. `repo.protected` lists every other long-lived branch: the guard only stops pushes to branches it knows.
Tracker by kind: `github-issues` and `gitlab-issues` need `repository`; `azure-boards` needs `org_url` and `project`; `jira` needs `base_url` and `key`. Tickets elsewhere: `none`; they are handed over with `sdd ticket import`. Try one if you can: `sdd ticket show <a recent id>`.

## `pr_stages`
One entry when changes go straight into the base branch; that is the default, so leave it out. With environment branches, one entry per pull request, in order:
```json
"pr_stages": [
  { "flag": "",      "source": "{branch}-dev", "target": "dev",  "title_prefix": "[dev] " },
  { "flag": "uat",   "source": "{branch}-uat", "target": "uat",  "title_prefix": "[uat] ", "gate": "verified on dev" },
  { "flag": "prod",  "source": "{branch}",     "target": "main", "gate": "signed off by the business" }
]
```
`-dev` and `-uat` are copies of the work branch that only receive merges. Work is always cut from the base branch, never from an environment.

## `commands`
Each runs from the root of a worktree, on every machine the team uses. A value can differ by system: `{"default": "…", "windows": "…"}`.
- `setup` installs dependencies in a fresh worktree.
- `check` is everything that must pass before a pull request: types, lint, build, tests. Look at what the pipeline runs and match it, minus what needs secrets or a deployment. Make it quiet with the tools' own options (`-q`, `--silent`, `-v q`), so that only errors and failing tests print. Never with a pipe, `|| true` or `;`: they turn a failure into success, and `sdd config check` refuses them. It must not need a running service nobody told you about, and must never touch a shared or live system.
- `build`, `test`, `test_one` (with `{}` where the filter goes) for quick feedback while building.
- `smoke`: only if there is a command that exercises the running application and is safe for an agent. Otherwise leave it out.
Try each of them once: `sdd run setup`, `sdd run build`, `sdd run test`, `sdd run test_one "<something small>"`.

If tests need files git doesn't track, such as a `.env.test`, list them in `.worktreeinclude` at the repository root: they are copied into each new worktree.

## `tests`
Patterns of the files that are tests. The defaults cover the usual layouts. `git ls-files` through them: if this project keeps tests elsewhere, set the list. A folder called `spec` or `test` that holds product code must not match.

## `risk_paths`
The most important part. A change in one of these places gets a security review, and a second look at money and data. The draft was made from folder names, so it is wrong in both directions.
1. Per flag, ask what would hurt: `auth` who gets in and who may do what; `money` amounts, prices, payments, taxes; `pii` personal data; `data` schema and migrations; `integration` calls to other systems; `infra` pipelines, deployment, configuration, secrets.
2. Open the files the draft names. Remove what only sounds sensitive.
3. Find what it missed: start at the routes, the models and the migrations, and follow the sensitive data.
4. A big file that mixes sensitive and everyday work belongs in `risk_scan.shared_files` instead. It is then judged function by function; as a path it would put every small task on the long route.

## `risk_scan`
Finds code outside those paths that writes sensitive data. What counts is read from the types and functions in the `money` and `pii` files. Look at how this codebase saves data and make sure one of `write_patterns` matches it (`(?P<target>…)` captures the entity), or add one with `+write_patterns`. Entities that are only declared in a schema file go in `flags.<flag>.extra_types`.

Then `sdd risk --explain`: which functions count today, and why? If everyday code is on the list, narrow it. If you know a function that moves money and it is missing, find out why.

## `autopilot.ask_first`
What an agent must never decide alone. The defaults are broad. Add what the team told you is off limits with `"+ask_first": ["billing exports: never without Dana"]`.

## `commits`
`scopes`: the parts of this project, for commit subjects. Follow the history if it has them. If this team doesn't write Conventional Commits, set `title_pattern` with `title_example` (pull request titles) and `docs_message` (commits of the process's documents, such as `"{ticket}: {what}"`) to what their history and their commit hooks expect.

At the end: `sdd config check` without errors, and `sdd init apply`.
