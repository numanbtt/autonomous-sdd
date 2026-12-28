# The project documents

Every later task trusts these pages, so each statement about behaviour carries its evidence, `path/file.ext#name`, that somebody opened (a name in the file, not a line number: lines move with every change), and what the code can't tell is marked `[TO CONFIRM: question]`, never guessed. A gap everyone can see is harmless; a confident mistake isn't.

Write only what `sdd docs missing` lists. Paths: `sdd config get paths`. Templates: `sdd template architecture | prd | precedent | gitrules`. Keep their section numbers.

**How much.** The architecture and the requirements document each get about one line per 60 lines of code in *quick*, one per 25 in *standard* (150 at least, 1,500 at most), and as many as it takes in *full*, which also gets a second pass that looks only for what the first one missed. The team has to read this before they trust it, so the most important things win. Under about 5,000 lines of code, one agent per document is enough whatever was asked; above that, one per area.

**Writing in parts.** Split a document into areas from `areas` and `largest_files` in `sdd detect`: 3 to 8 parts of similar weight that follow the product, not the folder tree. Launch one `sdd:doc-writer` per part, all in one message:
> Document: <name>. Your part: <sections, or the capability and its folders>. Write only `.sdd/tmp/<document>-<nn>.md`. Start from these sections of the template: <paste them>. Read first: <documents that exist already>. Length: about <n> lines<, or "as long as it takes">.
> <For the requirements: your ids start with FR-<AREA>-, number them from 001.>

Then put the parts together in the template's order, remove repetition, settle contradictions by opening the code, and delete the parts. What the agents reported as defects goes into the register, once each.

## 1. Architecture
First, because the others lean on it. Parts that work well: structure, request path and security; data and migrations; each large domain area; background work and other systems; build, deployment, configuration and tests. Fill the commit and the date at the top. Defects are marked where they matter, `[Defect D-AREA-01]`, and listed in the requirements document.

## 2. Requirements
What the product does today, in the words of someone who uses it. One part per capability, in the order a user meets them. A good row: "The system refuses a checkout when the cart is empty", its limits, and the line that does it. Not one row per function: one per behaviour somebody would miss. Choose the area codes yourself before you launch the agents (2 to 5 letters) and give each agent its own.

The register of known defects gets everything the agents found, after you opened the cited code and agree. Severity by consequence: *critical* loses data or money or opens access; *high* gives wrong results on a main path; *medium* on a side path; *low* the rest.

## 3. Precedent catalog
The one that saves the most work later. For each row of the template: how does this codebase do it, in most places and in its newer code? Take the evidence from good examples, not from the first hit. No single way: "no precedent; decide in the design". "Don't copy" gets the defects from the register and patterns that are clearly on their way out. Section 9 (tests) must be complete: whoever writes tests has nothing else to go by. One agent for sections 1 to 4, one for 5 to 9, is usually right.

## 4. Git rules
Mostly the team's decision. Take what the history shows (branch names, commit subjects, merge commits or squashes, pipelines) and what the person told you. What is left becomes `[TO CONFIRM]`. Keep 3a and 9 as they are: the process depends on them. They must agree with `.sdd/config.json`.

## 5. CLAUDE.md
`sdd init apply` has written the workflow section. If the file had nothing else, add above it, in under sixty lines: what the system is, in three sentences; the commands to build, test one thing, and run it, with what a local run connects to; and the handful of traps that break things silently here ("every query must filter by tenant yourself"), each with a pointer. Only what every session needs. If the file existed, add nothing except a trap that is missing.

## At the end
`sdd docs check`, and fix what it finds. Then one commit per document.
