# 00 — Enforcement

**Status:** Binding. This document cannot be disabled, and a missing or contrary note
elsewhere does not switch it off.

## 1. Scope

Standards 01–06 apply to every stage of every change: design, planning, implementation,
review, verification and merge. They are read in full before work on a change starts.

## 2. Precedence

1. **03 Guardrails** prevail over everything, including a request to move faster or to
   finish a task without interruption. When a guardrail requires approval, the correct
   behaviour is to stop and ask, even if that leaves the task unfinished.
2. **04 Caching** governs the cache tier where it is more specific than 01 or 02.
3. 01, 02, 05 and 06 are otherwise equally binding.

## 3. Stage applicability

Each stage of [06-delivery-process.md](06-delivery-process.md) evaluates which rules apply to
its purpose and artifacts and enforces every one of them. The table is a routing aid, not a
limit: a rule that applies at a stage not listed against it is still enforced.

| Stage | Primarily enforces |
|---|---|
| 1. Design | 01 (whole contract), 02 §1–§4, 04 §2–§4 |
| 2. Plan | 02 §13 (test strategy), 02 §14 (dependencies), 05 |
| 3. Implement | 01, 02, 04 in full; 03 in full; 05 |
| 4. Review | 01 §19, 02 §16, 04 §11 checklists |
| 5. Verify | 02 §13, §15, §17; 03 §10 |
| 6. Pull request and merge | 05 in full; 02 §15 |

## 4. Standards compliance summary

Every stage completion message and every pull request description contains a
**Standards compliance** section with three parts:

1. **Applied** — the rules that applied, each with its file and section (e.g. `01 §7.1`).
2. **N/A** — rules judged not applicable, each with a one-line reason based on the nature of
   the change. "Not applicable" is never justified by the effort required to comply.
3. **Findings** — every violation, with file, section and what must change.

## 5. Blocking findings

A violation of any applicable rule:

1. MUST be listed under **Findings**, naming the file and section.
2. MUST block progress to the next stage. The only valid next step is to fix it.
3. MUST be recorded in [audit-log.md](audit-log.md) with the rule, a description, the stage,
   and how it was resolved.

## 6. Exceptions

A deviation is allowed only with written approval from the repository owner, recorded in
[exceptions.md](exceptions.md) with a rationale, a defined scope and an expiry. An
undocumented deviation is a defect. Guardrails in 03 admit no standing exceptions except
those listed there explicitly; everything else in 03 needs per-action approval.

## 7. Definition of Done

No stage and no pull request is complete while an unresolved finding remains. The Definition
of Done in 01 §20, 02 §17 and 04 §12 applies in addition to each stage's own criteria.
