# This task runs without a person

Nobody can answer a question. Wherever the text above says to ask, to show something for approval or to wait:

**Asking becomes deciding.** Look for the answer in this order and stop at the first source that settles it:
1. this task's own spec and design;
2. accepted decision records in the ADR folder;
3. the precedent catalog and `precedent-added/`, including "Don't copy";
4. the architecture document, then the requirements document;
5. specs and designs of earlier tasks, for their reasons only: what a requirement says today is in the requirements document;
6. the code itself.

If two disagree: the code and accepted decisions beat the documents, the documents beat earlier specs.

If nothing settles it, take the most careful option that can be undone: behaviour unchanged where in doubt, nothing deleted, no field or endpoint broken. That choice is *blocking*: a person confirms it before the merge.

**Write it down**, one per question a person would have been asked:
`sdd decide --question "…" --decision "…" --basis "<file § section, or path#name>" --confidence high|medium|low --if-wrong "<which file or criterion to change>" [--blocking]`
Without `--basis`, or with low confidence, it is blocking automatically. If a later decision replaces an earlier one: `--replaces N`; it stays blocking if that one was.

A blocking decision is put to a person in the pull request, who has to answer it without opening a file: question and decision in one plain sentence each, no ids. The background belongs in `--basis`.

Record what the person asking for this could have wanted differently: what users see, what is stored, what is refused, what is left out. They read each one in the pull request. Don't record how you followed the process, which document you updated, or names and places that follow precedent.

**Approval becomes a check.** Go through your own result against the list in the text above, fix what doesn't hold, then close the step. `sdd step done` refuses what isn't finished.

**Some things are not yours to decide.** `sdd config get autopilot.ask_first` lists them, `sdd task show` ("Approved by a person") and the Scope notes say which were approved. If the work turns out to need one that wasn't: commit what is finished and builds, and report `STOPPED ask-first: <item>: <what you found>`.

**A check that stays red**: if what fails has nothing to do with your change, `sdd check --baseline` runs the untouched main branch and remembers what fails there too; then only new failures count. Say so in the build notes, and don't repair it. Otherwise fix and run again, at most `sdd config get autopilot.max_fix_attempts` times. Then commit only what builds, as `wip(<scope>): …, check red`, and report `STOPPED: …` with the failing tests. Never change a test to get past it, unless the test contradicts its criterion; then record that as a decision.
