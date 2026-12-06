#!/usr/bin/env bash
# Validates one commit message against docs/standards/05-git-workflow.md §2-§3.
# Usage: check-commit-msg.sh <file-containing-message>
set -euo pipefail

message_file="${1:?usage: check-commit-msg.sh <message-file>}"

# Ignore comment lines that git adds to the editor template.
message="$(grep -v '^#' "$message_file" || true)"
subject="$(printf '%s\n' "$message" | head -n 1)"

types='feat|fix|perf|refactor|test|docs|build|ci|chore|style|revert'
pattern="^(${types})(\([a-z0-9-]+\))?!?: [^A-Z].{0,}[^.]$"

fail() {
  printf 'commit-msg: %s\n  subject: %s\n  see docs/standards/05-git-workflow.md\n' "$1" "$subject" >&2
  exit 1
}

if [[ -z "$subject" ]]; then
  fail "empty commit message"
fi

if ! [[ "$subject" =~ $pattern ]]; then
  fail "subject must follow '<type>(<scope>): <subject>' with a lowercase start and no trailing period"
fi

if (( ${#subject} > 72 )); then
  fail "subject is ${#subject} characters; the limit is 72"
fi

if printf '%s\n' "$message" | grep -Eiq '^co-authored-by:|generated with|🤖'; then
  fail "co-author trailers and tool-generated footers are not allowed"
fi
