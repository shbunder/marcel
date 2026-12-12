#!/bin/sh
# Runs before every shell command. Blocks a few git commands that skip the rules.
# It reacts to a real git command only, not to the words appearing inside text or a file being written.

command=$(jq -r '.tool_input.command // empty')

block() {
    echo "Blocked: $1" >&2
    exit 2
}

if echo "$command" | grep -Eq '(^|[;&|(] *)git +add +(-A|--all|\.( |$))'; then
    block "stage files by name, not everything at once (git add <file> ...)."
fi
if echo "$command" | grep -Eq '(^|[;&|(] *)git +commit[^;&|]*(--no-verify| -n( |$))'; then
    block "commits must pass the gate. Fix what 'make check' reports instead of skipping it."
fi
if echo "$command" | grep -Eq '(^|[;&|(] *)git +push[^;&|]*(--force|-f( |$))'; then
    block "no force pushes."
fi
exit 0
