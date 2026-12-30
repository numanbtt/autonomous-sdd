# Working on this repository

A marketplace (`.claude-plugin/marketplace.json`) with the plugin `sdd` in `plugins/sdd/`.

| Where | What |
|---|---|
| `plugins/sdd/bin/` | launchers; Claude Code puts them on PATH, so skills call `sdd …` |
| `plugins/sdd/lib/sdd/` | the program: Python 3.8+, standard library only, start at `cli.py` |
| `plugins/sdd/skills/`, `agents/` | the texts agents follow; `sdd guide <skill>[/<reference>]` prints them |
| `plugins/sdd/templates/`, `config/` | document templates, default rules |
| `plugins/sdd/hooks/` | runs `sdd hook pre-tool` before shell commands |
| `docs/images/flow.py` | draws the picture in the README; run it after the process changed |
| `tests/` | `python tests/run.py [part of a name]`, about 20 seconds. With `SDD_TEST_AZURE_EXTENSIONS=<folder of the azure-devops extension>` the Azure path also runs through the real `az` |

## Principles
- **What a rule can decide belongs in the program; what needs judgement belongs in a skill.** An agent's claim is never evidence: the program looks for itself.
- `sdd next` alone decides the order of work. Skills must not repeat it.
- A refusal says what is missing and which command comes next.
- Pull request texts follow `skills/pr-description`; the program composes and measures them in `pr.py`.
- Texts are short, in plain words, and say why. An example beats a rule. Each text is paid for in every session that loads it.
- Nothing may approve, merge, or print a secret.
- Defaults in `config/defaults.json`; a project's config holds only differences, so updates improve every project.

## Before every commit
- `python tests/run.py` is green. It also checks that every command, guide and agent named in a text exists.
- `claude plugin validate plugins/sdd --strict` and `claude plugin validate . --strict`.
- **No client's name, code, ticket or document, anywhere, ever**, also not in examples, tests or commit messages.

## Releasing
Same version in `plugins/sdd/.claude-plugin/plugin.json`, `plugins/sdd/lib/sdd/__init__.py` and `CHANGELOG.md`. Installed copies update only when it changes.

## Trying it for real
`claude --plugin-dir plugins/sdd` in a throwaway repository with a remote. A headless run: `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 claude -p "/sdd:autopilot #1 --yes" --plugin-dir … --permission-mode auto`. Changes to the texts are only proven by a run like that.
