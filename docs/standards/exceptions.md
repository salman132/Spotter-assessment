# Exceptions Register

Approved, time-boxed deviations from the standards (00 §6). Each was approved in writing by
the repository owner. An undocumented deviation is a defect.

| ID | Rule | Deviation and scope | Rationale | Approved | Expiry |
|---|---|---|---|---|---|
| EX-001 | 04 §1.2 — TLS to Redis in every environment | Redis on the local Docker Compose network uses password authentication without TLS | The network is private to the Compose project; certificate management for a local demo adds cost with no security benefit there | 2026-12-07, repository owner | Before any deployment outside a developer machine |
| EX-002 | 02 §8.1 — standard API latency ≤ 500 ms | A cold request that must call the external routing provider may take up to 1.5 s p95 | The provider round trip alone is typically 0.3–1 s and is outside our control; cached responses (≤ 50 ms) and `304` (≤ 20 ms) stay within budget | 2026-12-07, repository owner | When a self-hosted routing engine is introduced |
| EX-003 | 03 §4 — no commit without per-action approval | Commits on a working branch (never `main`) may be made without per-commit approval once the task is approved | Test-first delivery produces many small commits; per-commit approval would stall delivery | 2026-12-07, repository owner | 2026-12-10 (assessment deadline) |
| EX-004 | 03 §4 — no push without per-action approval | Working branches may be pushed and pull requests opened without per-action approval | Delivery deadline | 2026-12-07, repository owner | 2026-12-10 |
| EX-005 | 02 §15 — required reviews on `main` | `main` requires pull requests and checks but zero approving reviews | Single-maintainer repository; the platform does not allow approving one's own pull request | 2026-12-07, repository owner | When a second maintainer joins |
| EX-006 | 03 §4 / 05 §4 — merge on owner approval | Pull requests may be merged once all required checks are green and the compliance summary has no open findings; delivery then continues on the next planned branch | Owner requested autonomous delivery to meet the deadline | 2026-12-07, repository owner | 2026-12-10 |

Never covered by any exception: force pushes, direct commits or pushes to `main`, rewriting
published history, bypassing hooks or CI, exposing secrets, destructive commands in 03 §13.
