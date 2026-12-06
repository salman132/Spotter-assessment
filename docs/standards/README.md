# Engineering Standards

These standards are **binding** for every change in this repository. They are not guidance
and they are not defaults that a change may trade away for speed or convenience.

| File | Governs |
|---|---|
| [00-enforcement.md](00-enforcement.md) | How the standards are applied, checked and recorded |
| [01-api-contract.md](01-api-contract.md) | Everything observable at the HTTP boundary |
| [02-engineering-standards.md](02-engineering-standards.md) | Architecture, code quality, data, testing, delivery |
| [03-guardrails.md](03-guardrails.md) | Actions on files, git, data, secrets and environments |
| [04-caching.md](04-caching.md) | Redis, cache keys, TTLs, stampede protection, invalidation |
| [05-git-workflow.md](05-git-workflow.md) | Branches, commits, pull requests, merging |
| [06-delivery-process.md](06-delivery-process.md) | The stage-by-stage process every change follows |
| [exceptions.md](exceptions.md) | Approved, time-boxed deviations |
| [audit-log.md](audit-log.md) | Standards findings and how they were resolved |

Where these documents conflict, **03 prevails**, then 04 over 01/02 for the cache tier.
Where they are silent: follow HTTP semantics, choose the least surprising behaviour, and
record the decision in `docs/adr/`.
