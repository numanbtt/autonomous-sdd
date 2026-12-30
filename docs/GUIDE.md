# How it works

## One task

[![From ticket to pull request](images/sdd-flow.png)](images/sdd-flow.svg)

Everything about a task is in `docs/features/<task>/`: `task.md` (what was asked, state, decisions), `spec.md`, `design.md`, `pr.md`. Close the terminal whenever you like; `/sdd:resume <task>` goes on from there.

## Size decides the steps, risk adds reviews

| Size | Typical | Steps | Reviews |
|---|---|---|---|
| XS | text, a label, a setting | build, finish | none |
| S | a bug, a change in one place | tests, build, review, finish | code |
| M | a new endpoint, page or feature | spec, design, tests, build, review, finish | code, lost behaviour |
| L | schema change, several modules | the same | all three |

Money, sign-in, personal data, data changes, other systems and infrastructure always get a security review. The files that count are in `.sdd/config.json` under `risk_paths`; `sdd risk --explain` shows which functions elsewhere count, and why. `--lite` and `--full` choose the shortest or longest way yourself.

## Drafts and decisions

Nobody answers questions while autopilot works, so it decides: from the spec, earlier decisions, the catalog, the documents, then the code. Each decision is in the pull request with its reason and what to change if it is wrong. Without a source it takes the most careful option, marks it **blocking**, and opens a draft.

Go through them with `/sdd:resume <task>`. It updates the pull request, lists what you settled, and takes it out of draft. Whatever people write into the pull request, above or below the generated text, stays.

If the work turns out to need something you haven't approved, such as a schema change, the task stops and says what it found.

## The pull request text

It is written for somebody with ten minutes who wasn't there: what is different, what you are asked, how to try it, where to look, how sure we are. A person sees about 300 words at most; the rest is folded away. The program refuses a text that is too long or speaks in internal ids.

`/sdd:pr-description 42` rewrites the text of any pull request that way, also one that had nothing to do with SDD. It shows you the text before it changes anything.

## Review comments

`/sdd:resume <task>` reads the open comments, changes the code or explains why not, checks and reviews again if much changed, and updates the pull request.

## Several environments

With `pr_stages` in the config, a task gets one pull request per environment, in order. Each later one needs a person's word: `/sdd:finish --stage uat`. Work always starts from the main branch, never from an environment.

## The documents

| File | Holds | Changes |
|---|---|---|
| `.sdd/config.json` | the rules of this project | by hand or `/sdd:calibrate` |
| `docs/prd.md` | what the product does, by id, and its known defects | each task merges its own rows |
| `docs/architecture.md` | how it is built | when a task changes it |
| `docs/conventions/precedent.md` | how the code does things, with evidence | `/sdd:calibrate` |
| `docs/gitrules.md` | branches, commits, who may do what | by the team |

They only help while they are true. `sdd docs check` finds citations that no longer hold, `sdd docs questions` lists what only the team can answer.

## Running without anyone there

For a schedule or a pipeline, one ticket per run:

```
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 claude -p "/sdd:autopilot #12 --yes" --permission-mode auto
```

The variable matters: without it Claude Code stops waiting for an agent after ten minutes, and the run ends without a pull request and without an error. It asks nothing; tickets that need a person's yes are left alone and reported.

## When something is stuck

| You see | Do |
|---|---|
| anything about signing in | `sdd doctor` names the problem and the command that fixes it |
| "the check has not passed" | `sdd check` shows the failing tests |
| a push is refused | the message says why; `sdd pr open` is the normal way out |
| tests that were red before you came | `sdd check --baseline` runs the untouched main branch and remembers what fails there: only new failures count then |
| a batch session failed | `sdd batch status` prints how to take it over |
| the disk fills up | `sdd clean` removes the folders of merged tasks; nothing unpushed is lost |
| no idea | `sdd next` in the task's folder says what is missing |

`sdd` is available inside Claude Code while the plugin is on, not in an ordinary terminal. Just ask for it: "run sdd doctor".
