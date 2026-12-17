#!/bin/sh
# Runs before every file edit. Blocks edits to the files that define the bar:
# the owner's acceptance tests, the gate numbers, these hooks, and CI.
# refs/ is never editable: it links into other projects.
#
# The owner lifts the lock, in every copy of the code, from the main folder with:
#   touch .claude/guard-unlocked      and puts it back with:  rm .claude/guard-unlocked

. "$(dirname "$0")/which-tree.sh"
file=$(jq -r '.tool_input.file_path // empty')
[ -z "$file" ] && exit 0
root=$(tree_of "$(dirname "$file")")
rel="${file#"$root"/}"

case "$rel" in
    refs/*)
        echo "Blocked: refs/ links to other projects and is read-only here. Make the change in that project instead." >&2
        exit 2
        ;;
        .claude/hooks/* | .claude/settings.json | .github/workflows/* | .githooks/*)
        if [ -f "$(main_folder)/.claude/guard-unlocked" ]; then
            exit 0
        fi
        echo "Blocked: $rel is protected. It holds the owner's acceptance tests or the quality bar." >&2
        echo "Do not work around this. Stop and tell the owner what you want to change and why." >&2
        echo "(To add a library use 'uv add', which edits pyproject.toml for you.)" >&2
        exit 2
        ;;
esac
exit 0
