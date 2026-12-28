# ‹project› — product requirements

> Written from the code on ‹date› (commit ‹sha›). It says what the system does today, not what it should do. Where this and the code disagree, the code wins; report the difference.

<!-- Requirement ids: FR-AREA-001. Quality: NFR-AREA-001. Defects: D-AREA-01. AREA is a short module code. Never renumber or reuse an id.
     Every row cites the code that implements it, as `path/file.ext#name`. Tasks change this file only through requirement deltas.
     What the code can't answer: [TO CONFIRM: question]. Pipes inside a cell: \| -->

## 1. The product
### 1.1 What it is and who uses it
‹two or three paragraphs›
### 1.2 Words used here
| Term | Meaning |
|---|---|
| ‹term› | ‹meaning› |

## 2. Roles
| Role | May | May not | Defined in |
|---|---|---|---|
| ‹role› | ‹actions› | ‹limits› | ‹`path#name`› |

## 3. ‹First capability, in the order a user meets them›
<!-- One numbered section like this per capability. -->
‹One paragraph: what it is for.›

| ID | Requirement, as implemented | Rules and limits | Evidence |
|---|---|---|---|
| FR-‹AREA›-001 | ‹The system does X when Y.› | ‹validation, permissions, states› | ‹`path#name`› |

‹States and transitions as a mermaid diagram, when there are any.›

## Qualities
| ID | Characteristic, as implemented | Rules and limits | Evidence |
|---|---|---|---|
| NFR-‹AREA›-001 | ‹speed, security, availability, privacy, accessibility: what the code really does› | ‹limits› | ‹`path#name`› |

## Known defects and gaps
| ID | Severity | Area | Finding | Evidence | Status |
|---|---|---|---|---|---|
| D-‹AREA›-01 | ‹critical, high, medium or low› | ‹area› | ‹what goes wrong and when› | ‹`path#name`› | open |

## Open questions
| # | Question | Why it matters | Who can answer |
|---|---|---|---|
| 1 | ‹[TO CONFIRM: question]› | ‹effect› | ‹role› |
