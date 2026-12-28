# ‹project› — architecture

> Written from the code on ‹date› (commit ‹sha›). Where this and the code disagree, the code wins; report the difference.
> Known defects are marked `[Defect D-AREA-01]` and listed in the requirements document.

<!-- Keep the section numbers: other documents point at them. A section that doesn't apply says "Not applicable."
     Every statement about behaviour cites its evidence as `path/file.ext#name`: the file, and a name that stands in it
     (function, class, route, setting). Names don't move when lines do, and `sdd docs check` looks for them. Configuration: names of keys, never values.
     What the code can't answer: [TO CONFIRM: question]. Diagrams: mermaid. -->

## 1. Overview
### 1.1 What kind of system this is
‹style, entry point, how it is hosted›
### 1.2 Who and what it talks to
‹users, clients, other systems; a mermaid diagram›

## 2. Structure
### 2.1 Parts
| Folder or project | Responsibility | Uses |
|---|---|---|
| ‹path› | ‹what it does› | ‹what it depends on› |
### 2.2 Layers as they really are
‹who may call whom, and where the code breaks that›
### 2.3 Unused parts
‹what nobody should build on›

## 3. From request to response
‹start-up, wiring, middleware in order, serialization, how errors become responses›

## 4. Security
‹sign-in, sessions or tokens, who may do what, keeping customers apart, secrets, public endpoints›

## 5. Data
### 5.1 How data is read and written
‹ORM or driver, transactions, deletes, audit fields, keys›
### 5.2 Main entities
| Entity | Meaning | Where |
|---|---|---|
| ‹name› | ‹what it stands for› | ‹`path#name`› |
### 5.3 Schema changes
‹tool, naming, how they reach production, whether they can be undone›

## 6. Interfaces
‹conventions, then the inventory: endpoints, events, commands, public functions›

## 7. Domain
‹one subsection per main process: its states, rules and the files that implement it›

## 8. Background work
‹jobs, queues, schedules, what happens when one fails›

## 9. Other systems
‹one subsection each: what is sent, when, how it signs in, what happens when it is down›

## 10. Configuration and environments
‹sources and their order, names of the keys that matter, differences between environments›

## 11. Build and deployment
‹build, pipelines, hosting, how a release happens and how it is undone›

## 12. Tests
‹framework, how to run all or one, what is covered, what isn't›

## 13. Speed and scale
‹known slow paths, caches, limits›

## 14. Risks
| Risk | Where | What could happen | Defect |
|---|---|---|---|
| ‹risk› | ‹`path#name`› | ‹effect› | ‹id or –› |
