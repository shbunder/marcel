#!/bin/sh
# Sourced by the other hooks. Each builder works in its own copy of the code (a git worktree under
# .claude/worktrees/), while CLAUDE_PROJECT_DIR can stay on the folder the session started in.
#
#   tree_of <folder>   prints the top of the copy of Marcel that <folder> is in. Anywhere else, also
#                      in another project, it prints CLAUDE_PROJECT_DIR, as before there were copies.
#   main_folder        prints the main folder, where the owner's unlock file is.

project="${CLAUDE_PROJECT_DIR:-$(pwd)}"

git_home() {
    git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null
}

tree_of() {
    folder="$1"
    # A file about to be written can be in a folder that is not there yet: go up to one that is.
    while [ -n "$folder" ] && [ "$folder" != / ] && [ ! -d "$folder" ]; do
        folder=$(dirname "$folder")
    done
    home=$(git_home "$folder")
    if [ -n "$folder" ] && [ -n "$home" ] && [ "$home" = "$(git_home "$project")" ]; then
        git -C "$folder" rev-parse --show-toplevel
    else
        echo "$project"
    fi
}

main_folder() {
    home=$(git_home "$project")
    if [ -n "$home" ]; then dirname "$home"; else echo "$project"; fi
}
