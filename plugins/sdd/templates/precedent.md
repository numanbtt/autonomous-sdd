# Precedent catalog

How this codebase already does each recurring thing. Designs start here: a concern on this page needs no research, only a look at whether the cited code still does it.

- **Follow "Do this"**, even where a textbook would do it differently. Deviating needs a decision record in the ADR folder.
- **Never repeat "Don't copy".** Those are known mistakes that exist in the code. Fixing the old ones is separate work.
- Evidence is `path/file.ext#name`: the file, and a name in it (function, class, setting). If the code now does something else, the code wins; correct the row.
- Finished tasks add rows in `precedent-added/`, one file per task; `/sdd:calibrate` folds them in here and removes what no longer holds.

Checked against the code: ‹date›

<!-- Every row needs evidence that was opened. No single way in the code? Say "no precedent; decide in the design".
     Keep the section numbers; drop rows for things this system doesn't have. -->

## 1. Structure and wiring
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Where logic goes | ‹entry point → service → data access› | ‹`path#name`› | ‹or –› |
| Adding a service or component | ‹how it is created and registered› | ‹`path#name`› | ‹or –› |
| Configuration and secrets | ‹how settings are read; where secrets live› | ‹`path#name`› | ‹or –› |

## 2. Interfaces
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Routes and versions | ‹pattern› | ‹`path#name`› | ‹or –› |
| Request and response shape | ‹pattern, paging, casing, dates› | ‹`path#name`› | ‹or –› |
| Validation | ‹where and how› | ‹`path#name`› | ‹or –› |

## 3. Access and data protection
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Who is calling | ‹how code learns the user› | ‹`path#name`› | ‹or –› |
| Who may do this | ‹permission check› | ‹`path#name`› | ‹or –› |
| Keeping customers apart | ‹tenant filter, or "single tenant"› | ‹`path#name`› | ‹or –› |

## 4. Errors
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Expected errors | ‹type, status, message› | ‹`path#name`› | ‹or –› |
| Unexpected errors | ‹where they are caught and logged› | ‹`path#name`› | ‹or –› |

## 5. Data access
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Reading and writing | ‹repository, ORM, query style› | ‹`path#name`› | ‹or –› |
| Deleting | ‹soft or hard› | ‹`path#name`› | ‹or –› |
| Several writes at once | ‹transactions› | ‹`path#name`› | ‹or –› |
| Lists | ‹paging, sorting› | ‹`path#name`› | ‹or –› |

## 6. Schema changes
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Migrations | ‹tool, naming, going back› | ‹`path#name`› | ‹or –› |
| What changes together | ‹model, migration, seed data, types› | ‹`path#name`› | ‹or –› |

## 7. Background work and other systems
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Work after a request | ‹queue, job, event› | ‹`path#name`› | ‹or –› |
| Calling other systems | ‹client, timeouts, retries› | ‹`path#name`› | ‹or –› |
| Caching | ‹where, how long, how it is cleared› | ‹`path#name`› | ‹or –› |

## 8. Values
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Dates and time zones | ‹pattern› | ‹`path#name`› | ‹or –› |
| Money and rounding | ‹type, rounding, splitting› | ‹`path#name`› | ‹or –› |
| Logging | ‹logger, what never goes in› | ‹`path#name`› | ‹or –› |

## 9. Tests
| Concern | Do this | Evidence | Don't copy |
|---|---|---|---|
| Framework and style | ‹tool; one existing file to imitate› | ‹`path#name`› | ‹or –› |
| Where test files go | ‹folder and naming› | ‹`path#name`› | ‹or –› |
| Test data and fakes | ‹factories, mocks, database› | ‹`path#name`› | ‹or –› |
| What these tests can't show | ‹and how that is checked instead› | ‹`path#name`› | ‹or –› |
