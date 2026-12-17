#!/bin/sh
# Runs every time Claude wants to finish a turn. If code in a service changed, that service's
# fast gate must pass first. A failure sends Claude back to work with the reason.
#   src/agent  ->  make check-agent   lint, types, tests with coverage, CRAP score, layering rules
#   src/kit    ->  make check-kit     lint, types, tests with coverage, CRAP score, layering rules (seconds)
#                                     also when src/agent/factory changed: the kit runs those scripts
# Mutation testing is slower and runs when a story lands (`make land`) and in CI.
# It checks the copy of the code this session works in, never another session's.

. "$(dirname "$0")/which-tree.sh"
root=$(tree_of "$(jq -r '.cwd // empty')")
cd "$root" || exit 0
git rev-parse --git-dir >/dev/null 2>&1 || exit 0
mkdir -p .claude/.cache

for service in agent kit; do
    # Fingerprint of every changed or new file in this service. Nothing changed: nothing to check.
    paths="src/$service"
    [ "$service" = kit ] && paths="src/kit src/agent/factory"
    # shellcheck disable=SC2086  # two paths on purpose
    changed=$(git ls-files -mo --exclude-standard -- $paths)
    [ -z "$changed" ] && continue
    fingerprint=$(echo "$changed" | tr '\n' '\0' | xargs -0 shasum 2>/dev/null | shasum | cut -d' ' -f1)

    # Already passed for exactly this state: do not run it again.
    passed=".claude/.cache/gate-passed-$service"
    [ -f "$passed" ] && [ "$(cat "$passed")" = "$fingerprint" ] && continue

    if output=$(make "check-$service" 2>&1); then
        echo "$fingerprint" > "$passed"
        continue
    fi

    echo "Not done yet: 'make check-$service' fails. Fix the cause; do not weaken a test or a limit." >&2
    echo "$output" | grep -v '^make' | tail -40 >&2
    exit 2
done
exit 0
