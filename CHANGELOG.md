# Changelog

## 1.1.0

- Pull requests are written for the person who reviews them: what is different, what is asked of them, how to try it, where to look, how sure we are. About 300 words at most, the rest is folded away, and the program checks it.
- New skill `/sdd:pr-description` writes or rewrites the text of any pull request that way.
- Questions for a person are one plain sentence that can be answered without opening a file.
- The README shows the whole process in one picture.

## 1.0.0

First release.

- Setup writes the rules and documents a repository is missing, or keeps them out of it entirely (`--private`).
- Autopilot takes one ticket, or several side by side, to pull requests that a person merges.
- GitHub, Azure DevOps Services and GitLab; tickets from their boards or from Jira.
- The optional `sdd-progress` plugin shows how far a batch is.
