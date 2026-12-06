# 05 — Git Workflow

**Status:** Binding.

## 1. Branches

| Prefix | Used for | Example |
|---|---|---|
| `spec/` | Design specs and implementation plans | `spec/fuel-route-design` |
| `feature/` | New behaviour | `feature/fuel-optimizer` |
| `fix/` | Bug fixes (always with a failing regression test first) | `fix/etag-on-304` |
| `chore/` | Tooling, CI, standards, dependencies | `chore/engineering-standards` |
| `docs/` | Documentation-only changes | `docs/readme-benchmarks` |

1. Names are lowercase kebab-case, short and descriptive.
2. Every branch starts from an up-to-date `main` and does one thing.
3. `main` is protected: pull requests only, required checks, linear history, no force
   pushes, no deletion. Nobody commits to `main` directly.

## 2. Commits

1. **Small and focused.** In test-first work, one commit per meaningful step: the failing
   test, the code that passes it, the refactor (or one commit per green cycle when the
   steps are tiny).
2. Every commit on a pull request builds and passes tests at the time of merging.
3. Commits carry only the author's own identity. No `Co-authored-by` or tool-generated
   trailers or footers.

## 3. Commit messages — Conventional Commits

```
<type>(<optional scope>): <subject>

<optional body: what and why, wrapped at 72>
```

- `type` ∈ `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `build`, `ci`, `chore`,
  `style`, `revert`.
- `scope` is a lowercase area, e.g. `optimizer`, `api`, `stations`, `cache`, `docker`.
- Subject: imperative mood, lowercase start, no trailing period, at most 72 characters.
- A breaking change adds `!` after the type/scope and a `BREAKING CHANGE:` footer.

Enforced by `.githooks/commit-msg` locally (enable with `git config core.hooksPath .githooks`)
and by the `commit-messages` CI job on every pull request.

## 4. Pull requests

1. One pull request per branch; it targets `main`.
2. The description follows `.github/pull_request_template.md`: summary, why, how it was
   tested (with real command output), standards compliance (00 §4), risks and follow-ups.
3. All required CI checks are green before merging. A red check is fixed, never bypassed.
4. Review comments are resolved before merging.
5. Merge method: **rebase and merge** (keeps the test-first commit history and a linear
   `main`). The branch is deleted after merging.
6. After merging, the next branch starts from the updated `main`.

## 5. Standing approvals

The repository owner has approved the following for this repository (details and expiry in
[exceptions.md](exceptions.md)):

- EX-003 — commits on a working branch without per-commit approval.
- EX-004 — pushing working branches and opening pull requests without per-action approval.
- EX-005 — no required approving review count on `main` (single-maintainer repository).
- EX-006 — autonomous delivery: merge a pull request once CI is green and the standards
  compliance section has no open findings, then continue with the next planned branch.

Never covered by any approval: force pushes, pushing or committing to `main`, rewriting
published history, `--no-verify`, deleting unmerged branches.
