---
name: pr-description
description: Write or rewrite the title and description of a pull request or merge request for the person who has to review it - what is different now, what they should decide, how to try it, where to look. Use when asked to write, improve, shorten or humanise a PR description.
argument-hint: '[<task> | <pull request number or link> | <branch>]'
allowed-tools: Bash(sdd *) PowerShell(sdd *) Bash(git log *) Bash(git diff *) Bash(git show *) Bash(git merge-base *) Bash(git branch *) Bash(gh pr view *) Bash(gh pr diff *) Bash(gh issue view *) Bash(glab mr view *) Bash(az repos pr show *)
---

Write the pull request text for: $ARGUMENTS

## Your reader
Somebody with ten minutes between two meetings. They know the product, but not this change, and they weren't there when it was made. They have five questions, in this order:

1. What is different now, and for whom?
2. What do you want from me?
3. How can I see it work?
4. Where could it go wrong?
5. How sure are you?

Answer them in this order, then stop. Whoever has to search for the point approves without reading, and that is worse than no description at all.

## The format
| Part | What belongs there | At most |
|---|---|---|
| **Title** | what is different, in the words of a user, in this project's form | 90 characters |
| **In short** | what people can do now, or what no longer goes wrong, and why it was needed | 3 sentences, 70 words |
| **What I need from you** | the kind of look: a quick check, a close look at one place, a decision about the product. Then the open questions | 2 sentences, plus questions |
| **Try it** | steps with real values, each with what one should see: the main way through, then the case that must be refused or used to fail. A picture for anything visible | 6 steps |
| **What behaves differently** | before and now, only for things that already existed | 5 rows |
| **Look closely at** | the riskiest places first, each with what could be wrong there | 4 places |
| **After merging** | migration, settings, whom to tell, how to undo it. Only if there is something | |
| **How sure are we** | tests, reviews, and just as plainly what nobody has checked | 5 lines |
| Folded away | criteria with their tests, smaller decisions, review results | |

Everything a person sees stays under 300 words. In an SDD task your own parts get 220 of them, because the program adds the questions and results. Don't skip "What I need from you": in a study of 80,000 pull requests, saying what kind of feedback is wanted went together with being merged more than anything else, and only one in six did it.

## How to write it
- **People first, code second.** "Customers can cancel an order until it ships", not "Adds a cancel endpoint". The first sentence should make sense to somebody from another team, read aloud.
- **Drop your private vocabulary.** AC1, FR-ORD-008, T2, "the ledger", "decision 3" mean nothing to the reader. Say the thing itself.
- **A question has an answer.** One sentence that can be answered with yes, no or one word, without opening a file. Then what holds for now.
- **Say what you don't know.** One honest doubt earns more trust than ten ticked boxes. Never "should work", never "thoroughly tested".
- **No list of files, no list of commits.** They see those next to your text. Name a file only where they should look twice.
- **Cut** praise ("robust", "clean", "comprehensive"), throat-clearing ("This PR aims to"), and every sentence nobody would miss.
- A small change gets a small text. Two sentences are a fine description of a corrected label.

What the first sentence is about, and what to show:

| Change | In short | Try it |
|---|---|---|
| Bug | what went wrong, for whom, and that it no longer does | the exact steps that used to fail |
| Feature | what people can do now | the main way through, and one refusal |
| Refactor | that nothing changes for anybody, and what gets easier | that there is nothing to see, and how you know |
| Stored data | what happens to what is already there, how long it takes, how to go back | the numbers before and after |
| Security | what could have happened, without a recipe for it | that it is refused now |

`sdd guide pr-description/examples` prints three good texts and one that was rewritten. Read them before your first one.

## In an SDD task
`sdd template pr` is the form; it becomes `pr.md` in the task's folder. Write only the parts in it. The program adds the ticket, the size, open questions, checks by hand, test and review results and everything that is folded away, and refuses a text that is too long or speaks in ids. Look at the result as its reader: `sdd pr open --dry-run`.

The open questions come from `sdd decide`. If one of them can't be understood by somebody who wasn't there, write it again with `sdd decide` and `--replaces N`.

## For any other pull request or branch
1. Read what there is: the description and comments people already wrote (`gh pr view <n>`, `glab mr view <n>`), the ticket, `git log <base>..<branch>`, `git diff <base>...<branch>`. If a claim in the old text isn't true in the code, the code wins.
2. Write the whole text in the format above, with `##` headings. Fold the last part with `<details><summary>…</summary>`, with an empty line after the summary. Azure DevOps documents that for wikis only: leave the last part out there, and stay under 4,000 characters.
3. Keep what people wrote that is still true: test notes, links, pictures, names.
4. Show it. Put it on the pull request only after a clear yes, and say what you replaced.

## Before you hand it over
Read only the title and the first two sentences. Does a colleague from another team know what changed, and whether it concerns them? Then read the rest as somebody who wants to say no: which question would they ask first? Answer that one, and cut something else.
