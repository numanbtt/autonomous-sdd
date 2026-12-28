# ‹title› — design

<!-- Under two pages. It fits the change into the existing system; it doesn't describe that system again. -->

## Approach
‹One paragraph: the shape of the solution and its main trade-off. One line on the alternative you rejected and why.›

## Precedent
<!-- How this codebase already does each thing the task needs. The existing way is the design. Deviating needs a decision record in the ADR folder. -->
| Concern | How it is done today (`path#name`) | Source | This design |
|---|---|---|---|
| ‹error handling, data access, validation, ...› | ‹where and how› | ‹catalog §n, or found now› | ‹follows it› |

## Impact
<!-- Everyone who uses what this changes: callers, readers of the table or field, other clients of the endpoint, subscribers, jobs. -->
| Consumer (`path#name`) | How it uses it | Action |
|---|---|---|
| ‹consumer› | ‹use› | ‹adapt → T2, or unaffected because ...› |

## Data
‹Entities, fields, migration, what happens to existing rows, how to go back. "No schema change." if none.›

## Contract
‹Per endpoint, event or public function: request, response, errors. "No change." if none.›

## Tests
| Criterion | Test type and place |
|---|---|
| AC1 | ‹unit, integration, end-to-end, or a person: which file› |

## Tasks
<!-- Each one: a single commit with a verifiable end state. Order: shared types → back end → front end → consumers. -->
- [ ] T1 — ‹what›
- [ ] T2 — ‹what›
