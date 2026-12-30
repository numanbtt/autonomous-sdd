# Autonomous SDD

A Claude Code plugin for spec-driven development (SDD): it takes a ticket to a pull request, in the style of your codebase. A person reviews and merges.

[![From ticket to pull request: setup once per repository; then for every ticket start, work, hand over and learn, with the places where a person decides](docs/images/sdd-flow.png)](docs/images/sdd-flow.svg)

## Install

You need [Claude Code](https://code.claude.com) 2.1.300 or newer, git, Python 3.8 or newer, and the command-line tool of your code host: `gh` for GitHub, `az` for Azure DevOps, `glab` for GitLab. Works on Windows (with Git for Windows), macOS and Linux.

In Claude Code:

```
/plugin marketplace add numanbtt/autonomous-sdd
/plugin install sdd@autonomous-sdd
```

While this repository is private, git must be able to read it without asking for a password: run `gh auth login` and `gh auth setup-git` once.

## Use

Open Claude Code in your repository.

1. **Once per repository:** `/sdd:setup`. It studies the code and writes what is missing: the rules, an architecture document, a requirements document, a catalog of how your code does things, git rules, and permissions. You get all of it as a pull request to correct and merge; then `git pull`.
2. **For every ticket:** `/sdd:autopilot #12`. It asks at most one question at the start, and ends with an open pull request or says what stopped it.
3. **Several at once:** `/sdd:autopilot #12 #15 #18`. Tickets that belong together share one pull request; the rest run side by side.

| Command | For |
|---|---|
| `/sdd:setup` | prepare a repository, or connect another machine to it |
| `/sdd:autopilot <ticket or request>` | the whole way to a pull request |
| `/sdd:task` → `spec` → `design` → `develop` → `review` → `finish` | the same way, one step at a time, with your approval in between |
| `/sdd:resume [task]` | continue, answer open decisions, work in review comments |
| `/sdd:pr-description [pull request]` | write or rewrite any pull request text so that a person can take it in within a minute |
| `/sdd:docs <document>` | refresh one project document from the code |
| `/sdd:calibrate` | every five tasks: improve the rules from what happened |
| "run sdd clean" | remove the folders of merged tasks |

## Why it holds up

- **The process fits the task.** A typo takes two steps and no review, a change to payments at least four steps and three reviews. Size and risk are measured again on the finished code, and the process grows if the guess was too small.
- **It follows your code, not its taste.** A catalog of how this codebase already does things, each with the file and the name to look for, plus the mistakes not to copy.
- **Rules are programs, not requests.** Whether a check passed, a review is complete or a push is allowed is decided by a small command-line tool, not by a model's word for it.
- **Nobody checks their own work.** One agent writes the tests from the criteria before the code exists, another builds, others review. Each starts fresh.
- **Lost behaviour is hunted down.** Reviewers get a list of every place where existing code was removed or changed, and must account for each one.
- **Pull requests are written for people.** What is different, what you are asked, how to try it, where to look, how sure we are: about 300 words at most, the rest is folded away.
- **Decisions are visible.** What an agent decided alone is listed in the pull request with its reason. If a person has to confirm it, the pull request stays a draft.

## What it never does

Approve, merge or close a pull request. Push to a protected branch, force-push, rewrite pushed history, delete remote branches, tag. Print or store a password or token.

Its guard watches the commands Claude runs in a repository that uses SDD. Branch protection at your code host is what holds for everyone, so turn that on too.

## Works with

| | Code and pull requests | Tickets | Tested |
|---|---|---|---|
| GitHub | yes | GitHub Issues | on a real repository |
| Azure DevOps Services | yes | Azure Boards | with the real `az` tool against a simulated server |
| GitLab | yes | GitLab Issues | against a simulated server |
| Jira | – | yes | on sample data only |
| Anything else | pushes the branch and writes the text | pass the request as text | – |

Tested on macOS, and its own test-suite on Linux too. The Windows parts have been reviewed independently, but not run on Windows yet.

Signing in happens in your browser. Only Jira needs a token: `JIRA_EMAIL` and `JIRA_API_TOKEN` (or `JIRA_TOKEN`) in your environment, or a connected Jira tool.

If documents of this process may not enter a repository, run `/sdd:setup --private`: they stay on your machine, and pull requests hold product code only.

More: [how it works](docs/GUIDE.md) · [setting up at a client](docs/CLIENT-SETUP.md) · [changelog](CHANGELOG.md)

© 2026 Numan Butt. All rights reserved; see [LICENSE](LICENSE).
