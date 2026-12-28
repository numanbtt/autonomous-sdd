# Setting up at a client

About half a day, most of it reading what setup wrote.

## Before you start

- Written permission to use Claude Code on this code, and which account and plan it runs on.
- Access: a user that may push branches and open pull requests, but not merge into protected branches. Read access to the tickets.
- Three to five open tickets of different kinds, one of them small.
- One person who can answer questions about the product, for an hour.
- While this plugin's repository is private: read access to it for everyone who will use it.

## On the day

1. **Clone the repository** and make sure its tests run on your machine. If they don't, that is the first piece of work.
2. **Install the plugin** (see the README) and open Claude Code in the repository.
3. **Give it its own sign-in**, so clients never mix. Ask Claude to run `sdd connect gh --isolate` (or `az`, `glab`); it prints the command for you to run. From then on tickets, pull requests and git in this repository use that account. If the repository is cloned over ssh, git keeps using your ssh key.
4. **`/sdd:setup`**, or `/sdd:setup --private` if nothing of the process may enter the repository. To offer the plugin to everyone who opens the project, have it run `sdd init apply --team numanbtt/autonomous-sdd` before the pull request.
5. **Read what it wrote, with the client.** Start with `risk_paths` in `.sdd/config.json`: what would hurt here? Then the questions it lists. Then the defects it found; they are often the best argument for the whole thing.
6. **Turn on branch protection** at the host: pull request and one approval required. The plugin holds its own agents back; only the host holds everyone back. On GitHub and GitLab `sdd doctor` says whether it is on.
7. **Merge the setup pull request**, then `git pull` in the main checkout.
8. **A small open ticket first**: `/sdd:autopilot <ticket>`. Go through the pull request together, including what the reviews found.
9. **Two or three more**, of different kinds, before you promise anything about speed.

## After a week

- `sdd stats`: time, tokens, findings, where size or risk was misjudged. Time and tokens stay on your machine; they are not in the client's repository.
- `/sdd:calibrate`: turn that into better rules, with your approval.

## Every machine after the first

Install the plugin, open the repository, `/sdd:setup`. It sees that the repository is ready and only connects the machine. In private mode the documents exist only on the first machine: copy `~/.sdd/private/<repository>` to the same place on the new one first, then `/sdd:setup --private` brings them back.

## What to tell the client

- Code is read and written by Claude Code under their own agreement with Anthropic. The plugin sends nothing anywhere else: only to their code host and their tracker.
- It never prints or stores a password or token. Signing in happens in the browser; only Jira needs an API token in the environment, or a connected Jira tool.
- It doesn't merge, and it stops Claude from merging on the command line. Branch protection (step 6) is what makes that certain.
- To remove it: uninstall the plugin, delete `.sdd/`, and take the part between `sdd:start` and `sdd:end` out of `CLAUDE.md`. The documents are theirs and stay useful without it.
