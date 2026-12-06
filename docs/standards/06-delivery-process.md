# 06 — Delivery Process

**Status:** Binding. Every change goes through these stages in order. A stage is complete
only when its exit criteria are met and its standards compliance summary (00 §4) has no
open findings.

## 1. Design

- **Input:** the requirement.
- **Work:** clarify intent, constraints and non-goals; compare two or three approaches and
  record why one was chosen; define the API contract (01), data model (02 §7) and cache
  design (04).
- **Output:** `docs/specs/YYYY-MM-DD-<topic>-design.md` and, for API changes, the OpenAPI
  document; ADRs in `docs/adr/` for significant decisions.
- **Exit:** the spec is reviewed by a second reader who could build from it without asking
  questions; open questions are answered; merged via a `spec/` pull request.

## 2. Plan

- **Input:** the approved spec.
- **Work:** break the spec into tasks of a few minutes to an hour each. For every task: the
  files touched, the tests to write first, the exact commands to run and their expected
  result, and the commit message. Group tasks into feature branches (05 §1).
- **Output:** `docs/plans/YYYY-MM-DD-<topic>-plan.md`, merged via the `spec/` pull request.
- **Exit:** every requirement in the spec maps to at least one task and one test.

## 3. Branch

Create the feature branch from an up-to-date `main` (05 §1).

## 4. Implement — test first

For every task in the plan:

1. **Red** — write the test; run it; confirm it fails for the expected reason.
2. **Green** — write the minimum code to pass; run it; confirm it passes.
3. **Refactor** — improve names and structure with the tests green.
4. **Commit** (05 §2–§3).

No production code is written without a failing test that requires it.

## 5. Review

Before opening the pull request, review the whole branch diff against the checklists:
01 §19, 02 §16, 04 §11, plus the spec. Every finding is fixed (test first) or recorded in
`audit-log.md` with its resolution.

## 6. Verify

Run, and keep the output for the pull request:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy .
uv run pytest --cov
uv run python manage.py spectacular --validate --file /tmp/openapi.yaml && diff -u docs/api/openapi.yaml /tmp/openapi.yaml
```

Plus `docker compose up --build` and a smoke request when the branch touches runtime
behaviour. Completion is claimed only with this evidence (03 §10).

## 7. Pull request and merge

1. Push the branch and open the pull request with the template filled in, including the
   verification output and the standards compliance summary.
2. Wait for every required CI check to be green.
3. Merge with "rebase and merge" (05 §4), delete the branch, update local `main`.
4. Continue with the next branch in the plan.

## 8. Stop conditions

Stop and ask the repository owner when:

- a guardrail in 03 requires approval;
- the spec is ambiguous in a way that changes what gets built;
- a planned approach proves wrong and the fix changes the design;
- a check fails for a reason that cannot be fixed within the branch's scope;
- an external dependency (an API key, a service) is missing.
