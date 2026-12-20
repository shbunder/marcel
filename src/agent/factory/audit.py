"""Known security holes in the pinned libraries (MAR-77).

Exports the pinned requirements of each folder from its uv.lock, asks pip-audit about them (pip-audit
asks osv.dev, a public list of known holes), and fails on any known hole that is not accepted in
accepted_holes.toml. An accepted hole has a reason and a date to look again. It passes up to and including
that date (review_by is the last day it is accepted), and from the day after it fails again.

It needs the network, so it is not part of the fast gate. Run it with `make audit`.

    cd src/agent && uv run python -m factory.audit . ../kit
"""

import json
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

EXIT_CLEAN = 0
EXIT_HOLES = 1
EXIT_CANNOT = 2

ACCEPTED = Path(__file__).with_name('accepted_holes.toml')
PIP_AUDIT = [
    sys.executable,
    '-m',
    'pip_audit',
    '--format',
    'json',
    '--progress-spinner',
    'off',
    '--vulnerability-service',
    'osv',
    # The lock pins every version, so nothing is resolved: without these pip-audit builds a venv
    # with ensurepip, which the uv-managed Python does not have.
    '--no-deps',
    '--disable-pip',
    '--requirement',
]


class AuditError(Exception):
    """The audit could not give an answer. That is never the same as a clean result."""


@dataclass(frozen=True)
class Hole:
    package: str
    version: str
    ident: str
    aliases: frozenset[str]
    fix_versions: tuple[str, ...]


@dataclass(frozen=True)
class Accepted:
    package: str
    ident: str
    reason: str
    review_by: date


def canonical(name: str) -> str:
    """The name of a library as PyPI writes it: lower case, runs of - _ . become one -."""
    return re.sub(r'[-_.]+', '-', name).lower()


def parse_report(stdout: str, stderr: str) -> list[Hole]:
    """The holes in one pip-audit JSON report. No report at all is an error, not a clean result."""
    if not stdout.strip():
        raise AuditError(stderr.strip() or 'pip-audit printed no report')
    try:
        report: Any = json.loads(stdout)
    except json.JSONDecodeError as error:
        raise AuditError(f'pip-audit printed no report: {error}') from error
    if not isinstance(report, dict) or not isinstance(report.get('dependencies'), list):
        raise AuditError('pip-audit gave no dependency list')

    holes: dict[tuple[str, str, str], Hole] = {}
    for dependency in report['dependencies']:
        if 'skip_reason' in dependency:
            raise AuditError(f'could not check {dependency["name"]}: {dependency["skip_reason"]}')
        for vuln in dependency['vulns']:
            hole = Hole(
                canonical(dependency['name']),
                dependency['version'],
                vuln['id'],
                frozenset(vuln['aliases']),
                tuple(vuln['fix_versions']),
            )
            holes.setdefault((hole.package, hole.version, hole.ident), hole)
    return list(holes.values())


def judge(holes: list[Hole], accepted: list[Accepted], today: date) -> tuple[list[str], list[Hole]]:
    """Split the holes into failures (not accepted, or accepted but past the date) and passed ones."""
    failures: list[str] = []
    passed: list[Hole] = []
    for hole in holes:
        label = f'{hole.package} {hole.version}: {hole.ident}'
        names = {hole.ident, *hole.aliases}
        matches = [a for a in accepted if a.package == hole.package and a.ident in names]
        if not matches:
            failures.append(f'{label} is not accepted')
        elif any(a.review_by >= today for a in matches):
            passed.append(hole)
        else:
            failures.append(f'{label} is accepted, but its date to look again has passed: look again')
    return failures, passed


def load_accepted(path: Path) -> list[Accepted]:
    entries = tomllib.loads(path.read_bytes().decode()).get('accepted', [])
    return [_accepted(entry) for entry in entries]


def _accepted(entry: dict[str, Any]) -> Accepted:
    package = canonical(str(entry.get('package', '')).strip())
    ident = str(entry.get('id', '')).strip()
    reason = str(entry.get('reason', '')).strip()
    if not package or not ident or not reason or 'review_by' not in entry:
        raise AuditError(f'accepted hole needs a package, an id, a reason and a review_by date: {entry}')
    return Accepted(package, ident, reason, _date(entry['review_by']))


def _date(value: Any) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as error:
        raise AuditError(f'review_by must be a date (YYYY-MM-DD): {value!r}') from error


def export_requirements(folder: Path) -> str:
    """The pinned requirements of the project in folder, read from its uv.lock. Makes no network call."""
    done = subprocess.run(
        ['uv', 'export', '--frozen', '--no-hashes', '--no-emit-project', '--all-groups'],
        cwd=folder,
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise AuditError(f'uv export failed in {folder}: {done.stderr.strip()}')
    return done.stdout


def scan(requirements: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([*PIP_AUDIT, str(requirements)], capture_output=True, text=True)


def main(argv: list[str], today: date | None = None) -> int:
    if not argv:
        print('usage: python -m factory.audit FOLDER...', file=sys.stderr)  # noqa: T201
        return EXIT_CANNOT
    try:
        accepted = load_accepted(ACCEPTED)
    except (AuditError, OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        print(f'could not run: {ACCEPTED.name}: {error}', file=sys.stderr)  # noqa: T201
        return EXIT_CANNOT
    today = today or date.today()
    return max(_check(Path(folder), accepted, today) for folder in argv)


def _check(folder: Path, accepted: list[Accepted], today: date) -> int:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            requirements = Path(tmp) / 'requirements.txt'
            requirements.write_bytes(export_requirements(folder).encode())
            done = scan(requirements)
        holes = parse_report(done.stdout, done.stderr)
    except AuditError as error:
        print(f'{folder}: could not run the audit: {error}', file=sys.stderr)  # noqa: T201
        return EXIT_CANNOT

    failures, _ = judge(holes, accepted, today)
    for line in failures:
        print(f'{folder}: {line}')  # noqa: T201
    if failures:
        return EXIT_HOLES
    print(f'{folder}: no hole not accepted ({len(holes)} known, all accepted)')  # noqa: T201
    return EXIT_CLEAN


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
