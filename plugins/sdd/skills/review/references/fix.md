# Fix what the reviews found

Task: $ARGUMENTS

`sdd task show` lists the findings; `task.json` in the task's folder has the full text of each: why it is wrong and what to do.

**First judge, then change.** Go through all of them before you touch code:
- Reproduce it, in your head or better with a test. Reviewers are sometimes wrong. A finding you can prove wrong is rejected, with the proof.
- Two findings about the same lines get one fix that satisfies both.
- If a finding shows that the design itself can't work, stop: that is more than a fix. Say so.

**For each critical, high and medium finding**
1. Write a test that fails because of it, if one can.
2. Fix the cause, not the symptom, with the smallest change that does it. Don't use the occasion for other improvements.
3. Run that test and its neighbours: `sdd run test_one "<filter>"`.
4. Record it: `sdd review resolve F1 --as fixed --note "<what you did>"`. Or `--as rejected --note "<the evidence that it is wrong>"`; for a serious one, a person will be asked to confirm that. Or `--as deferred --note "<why later is fine, and where it is written down>"`, for medium ones only.

Low findings: fix them when it takes a minute and touches only lines this task changed anyway.

**An untested criterion** gets its test. If no automated test can prove it, say what a person must check.

**Then**: `sdd check` until green. Commit: `fix(<scope>): <what> (review)`.

**Leave something behind.** For a mistake the next person in this codebase could make the same way (a missing tenant filter, the wrong error type, a hand-made calculation where a helper exists), not for a slip like a typo: look whether the precedent catalog or `precedent-added/` already warns about it. If not, add a row to `<precedent_added>/<date>-<task>.md` (path: `sdd config get paths.precedent_added`), at most three per task:

| Section | Concern | Do this | Evidence | Don't copy |
|---|---|---|---|---|
| 5 | Lists for one customer | filter by the caller's customer id, as in … | `path/file.ext#name` | reading the id from the request |

Leave the review step open: `sdd next` decides whether somebody has to look at the fixes. Report what was fixed, rejected and deferred.
