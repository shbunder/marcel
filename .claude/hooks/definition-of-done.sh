#!/bin/sh
# Runs every time Claude wants to finish a turn. If code under src/ changed, the fast gate must
# pass first: lint, types, tests with coverage, CRAP score, layering rules. A failure sends Claude
# back to work with the reason. Mutation testing is slower and runs in `make check-all` and CI.

root="${CLAUDE_PROJECT_DIR:-$(pwd)}"
cd "$root" || exit 0
git rev-parse --git-dir >/dev/null 2>&1 || exit 0

# Fingerprint of every changed or new file under src/. Nothing changed: nothing to check.
changed=$(git ls-files -mo --exclude-standard -- src)
[ -z "$changed" ] && exit 0
fingerprint=$(echo "$changed" | tr '\n' '\0' | xargs -0 shasum 2>/dev/null | shasum | cut -d' ' -f1)

# Already passed for exactly this state: do not run it again.
mkdir -p .claude/.cache
passed=".claude/.cache/gate-passed"
[ -f "$passed" ] && [ "$(cat "$passed")" = "$fingerprint" ] && exit 0

if output=$(make check 2>&1); then
    echo "$fingerprint" > "$passed"
    exit 0
fi

echo "Not done yet: 'make check' fails. Fix the cause; do not weaken a test or a limit." >&2
echo "$output" | grep -v '^make' | tail -40 >&2
exit 2
