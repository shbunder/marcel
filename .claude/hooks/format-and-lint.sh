#!/bin/sh
# Runs after every file edit. Formats Python files in marcel-agent and reports lint problems
# straight back to Claude, so they are fixed while the change is fresh.

. "$(dirname "$0")/which-tree.sh"
file=$(jq -r '.tool_input.file_path // empty')
[ -z "$file" ] && exit 0
root=$(tree_of "$(dirname "$file")")

case "$file" in
    "$root"/src/agent/*.py) ;;
    *) exit 0 ;;
esac
[ -f "$file" ] || exit 0

cd "$root/src/agent" || exit 0
uv run --quiet ruff format --quiet "$file"
if ! output=$(uv run --quiet ruff check --fix --quiet "$file" 2>&1); then
    echo "Lint problems in ${file#"$root"/} (fix them now):" >&2
    echo "$output" | head -40 >&2
    exit 2
fi
exit 0
