# Standards Audit Log

Every blocking finding (00 §5) is recorded here with its resolution.

| Date | Stage | Branch | Rule | Finding | Resolution |
|---|---|---|---|---|---|
| 2026-12-07 | 1. Design | spec/fuel-route-design | 01 §4.2 | Spec drops the `geometry` parameter without an exception | Owner approved amendment 1: parameter removed from 01 §4.2 |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 04 §9.2 | Version bump in a post-commit listener can leave data and version out of step after a crash | Owner approved amendment 2: version bumped inside the import transaction; listener only mirrors to Redis |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 01 §10.3–§10.4 | `Last-Modified` = dataset import time allows a wrong `304` via `If-Modified-Since` | Owner approved amendment 3: `Last-Modified` = representation generation time |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 01 §15.3 | Placement builder used Nominatim, which is not on the outbound allowlist | Spec changed to use the routing provider's geocoder (already allowlisted) |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 02 §2.1, 04 §2.2 | Result-cache lookup and ETag check placed in the view | Moved to `RoutePlanRepresentationService` behind the `RepresentationStore` port (ADR 0007) |
