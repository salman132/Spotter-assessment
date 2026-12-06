# 03 — Guardrails

**Status:** Binding operational guardrails. They constrain actions, not designs.
Applies to every contributor and every automated tool or pipeline acting on this repository.

## 1. Precedence

Where this document conflicts with any other standard, instruction, plan or convenience,
**this document prevails**. An instruction to work faster or to finish without interruption
never overrides a guardrail. When a guardrail requires approval, stop and ask, even if that
leaves the task unfinished. A destructive action is governed by its **effect**, not by the
tool that performs it; the absence of a command from a list is not permission.

## 2. Explicit approval

Explicit approval is a direct, unambiguous instruction from the repository owner to perform
the specific action, on the specific target, at that time. It is **not** silence, earlier
permission for a different action, approval of a plan that mentioned the action in passing,
or an inference that the owner "obviously wants" it. Approval does not persist to the next
occurrence, except for the standing approvals recorded in [exceptions.md](exceptions.md).

An approval request states:

```text
Action:      <exact command or operation>
Target:      <exact path, branch, table, resource or environment>
Effect:      <what changes, what is lost>
Reversible:  <yes — how | no>
Reason:      <why this is necessary now>
Alternative: <the safest option that does not require this action>
```

## 3. File system

- No `rm`, `rm -rf` or other destructive delete without approval. Inspect the target first.
- Never delete, overwrite or move files outside the repository.
- Never modify `.env` files, secrets, certificates or credential files unless instructed.
- Never alter the `.git` directory or remove history.
- Expand and review any glob before acting on it.

## 4. Git

- Never force push (`--force`, `--force-with-lease`).
- Never rewrite published history (`rebase` of pushed branches, `reset --hard`) unless
  explicitly requested. Rebasing a local, unpushed feature branch onto `main` before its
  first push is allowed.
- Never delete branches or tags without approval, except deleting a feature branch after
  its pull request has been merged.
- Never commit on `main`. Branch first (05).
- Never discard uncommitted work to make an operation succeed.
- Commits, pushes, pull requests and merges follow the standing approvals in
  [exceptions.md](exceptions.md) (EX-003 to EX-006). Anything outside them needs approval.

## 5. Credentials and secrets

- Never expose, print, log, transmit or commit secrets (passwords, API keys, tokens, SSH
  keys, certificates). Mask them whenever displayed.
- Never write a secret into a file that is not an approved secret store (`.env`, which is
  git-ignored).
- If a secret is found in source control or output: stop, report it, recommend rotation.
  Never quietly rewrite history to hide it.

## 6. Command execution

- No `sudo` without approval. No system package installs unless requested.
- Never change firewall, DNS or network configuration.
- Never pipe a remote resource into a shell or interpreter; read a script before running it.
- Never disable or bypass a sandbox, hook, permission prompt or safety check. A denied
  command is not retried verbatim or reworded to evade the denial.
- `git commit --no-verify` is forbidden.

## 7. Database

- Never drop databases or tables; never truncate shared tables.
- No destructive SQL (`DROP`, `DELETE`, `TRUNCATE`, `ALTER`) without confirmation, except
  inside migrations and inside test databases created and destroyed by the test runner.
- Every mutating statement has an explicit predicate. Verify the target environment first.
- Schema changes go through migrations only.

## 8. Environments

- Never deploy to production; never restart or modify production services or
  infrastructure without approval.
- Confirm the active environment before any command with side effects. If it cannot be
  determined, treat it as production and stop.

## 9. Code changes

- Make the smallest change that achieves the task. Preserve the architecture and
  conventions; match the surrounding code.
- No unrelated refactoring. Unrelated improvements are reported, not performed.
- No new framework or major dependency without approval (02 §14).
- Never delete or disable a test, assertion, lint rule or type check to make a build pass.

## 10. Testing and verification

- Run the relevant tests before declaring work complete; paste the evidence.
- If tests cannot be run, say why. A failing test is reported as failing; a skipped step is
  reported as skipped. "It should work" is not a completion criterion.

## 11. Documentation

- Record architectural decisions and their reasoning in `docs/adr/`.
- Record assumptions, limitations and what was deliberately left undone.
- Update the README and the OpenAPI document whenever behaviour changes.

## 12. Honesty

- Never fabricate test results, benchmarks or implementation status.
- Clearly separate assumptions from verified facts; state uncertainty plainly.
- When a guardrail blocks progress, say so and stop. Silently choosing a permitted but
  wrong alternative is a violation of intent.

## 13. High-risk commands (always need approval)

`rm`, `rm -rf`, `mv` outside the repository, `chmod -R`, `chown -R`, `git reset --hard`,
`git clean -fd`, `git rebase` of a pushed branch, `git push --force`, `docker system prune`,
`docker volume prune`, `docker image prune -a`, `docker compose down -v`, `kubectl delete`,
`terraform apply`. This list is a floor: equivalents and wrappers count, and composition
does not launder risk.

## 14. Violation handling

If a guardrail is violated: stop immediately; report exactly what was executed and what it
affected; preserve evidence; state what is recoverable; wait for direction. Concealing or
quietly repairing a violation is worse than the violation.

## 15. Definition of compliance

No irreversible action without approval; no secret exposed or committed; no production
change; no commit, push or merge outside the standing approvals; every completion claim
backed by evidence; every assumption stated; every skipped step disclosed.
