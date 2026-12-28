# Setting up at a client

About half a day, most of it reading what setup wrote.

## Before you start

- Written permission to use Claude Code on this code, and which account and plan it runs on.
- Access: a user that may push branches and open pull requests, but not merge into protected branches. Read access to the tickets.
- Three to five open tickets of different kinds, one of them small.
- One person who can answer questions about the product, for an hour.

## On the day

1. **Clone the repository** and make sure its tests run on your machine. If they don't, that is the first piece of work.
2. **Give it its own sign-in**, so clients never mix: `sdd connect gh --isolate` (or `az`, `glab`) prints the command to run.
3. **`/sdd:setup`**, or `/sdd:setup --private` if nothing of the process may enter the repository.
4. **Read what it wrote, with the client.** Start with `risk_paths` in `.sdd/config.json`: what would hurt here? Then the questions it lists. Then the defects it found; they are often the best argument for the whole thing.
5. **Turn on branch protection** at the host: pull request and one approval required. The plugin holds its own agents back; only the host holds everyone back.
6. **Merge the setup pull request.**
7. **A small open ticket first**: `/sdd:autopilot <ticket>`. Go through the pull request together, including what the reviews found.
8. **Two or three more**, of different kinds, before you promise anything about speed.

## After a week

- `sdd stats`: time, tokens, findings, where size or risk was misjudged.
- `/sdd:calibrate`: turn that into better rules, with your approval.

## Every machine after the first

Install the plugin, open the repository, `/sdd:setup`. It sees that the repository is ready and only connects the machine. To offer the plugin to everyone who opens the project: `sdd init apply --team numanbtt/autonomous-sdd`.

## What to tell the client

- Code is read and written by Claude Code under their own agreement with Anthropic. The plugin sends nothing anywhere else: only to their code host and their tracker.
- No password or token passes through it. Signing in happens in the browser.
- It can't merge. Every change still goes past a person.
- To remove it: uninstall the plugin and delete `.sdd/`. The documents are theirs and stay useful without it.
