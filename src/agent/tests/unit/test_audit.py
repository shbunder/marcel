"""Known security holes in the pinned libraries (MAR-77). No test here asks the network: the report of
pip-audit is a stand-in, and the real export of the lock files runs offline."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

import factory.audit as audit
from factory.audit import Accepted, AuditError, Hole, canonical, judge, load_accepted, main, parse_report

REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
TODAY = date(2026, 12, 19)

JINJA = {
    'name': 'Jinja2',
    'version': '3.1.2',
    'vulns': [{'id': 'PYSEC-2024-1', 'aliases': ['CVE-2024-1'], 'fix_versions': ['3.1.4'], 'description': 'x'}],
}
CLEAN = {'name': 'httpx', 'version': '0.28.1', 'vulns': []}
REPORT = {'dependencies': [JINJA, CLEAN], 'fixes': []}

ACCEPTED_TEXT = (
    '[[accepted]]\npackage = "jinja2"\nid = "PYSEC-2024-1"\nreason = "the app never renders templates"\n'
    'review_by = {review_by}\n'
)


def report_text(*dependencies: dict) -> str:
    return json.dumps({'dependencies': list(dependencies), 'fixes': []})


def completed(stdout: str = '', stderr: str = '', code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


def hole(package: str = 'jinja2', ident: str = 'PYSEC-2024-1', aliases: tuple[str, ...] = ()) -> Hole:
    return Hole(package, '3.1.2', ident, frozenset(aliases), ('3.1.4',))


def accepted(package: str = 'jinja2', ident: str = 'PYSEC-2024-1', review_by: date = date(2027, 3, 19)) -> Accepted:
    return Accepted(package, ident, 'the app never renders templates', review_by)


def write_accepted(path: Path, text: str) -> Path:
    path.write_text(text, encoding='utf-8')
    return path


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Stand-ins for the outside world: `uv export` and pip-audit. A folder named clean, holes or broken
    exports one pinned library of that name, and pip-audit answers for that library. Returns the
    file names and texts that pip-audit was handed."""
    handed: list[tuple[str, str]] = []
    replies = {
        'clean': (report_text(CLEAN), '', 0),
        'holes': (json.dumps(REPORT), '', 1),
        'broken': ('', 'connection refused', 1),
    }

    def export(folder: Path) -> str:
        return f'{Path(folder).name}==1.0\n'

    def pip_audit(requirements: Path) -> subprocess.CompletedProcess[str]:
        text = requirements.read_text(encoding='utf-8')
        handed.append((requirements.name, text))
        stdout, stderr, code = replies[text.split('==')[0]]
        return completed(stdout, stderr, code)

    monkeypatch.setattr(audit, 'export_requirements', export)
    monkeypatch.setattr(audit, 'scan', pip_audit)
    return handed


@pytest.fixture
def accepted_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Points the audit at an accepted file of the test's own. Returns a function that writes it."""

    def write(text: str) -> Path:
        path = write_accepted(tmp_path / 'accepted.toml', text)
        monkeypatch.setattr(audit, 'ACCEPTED', path)
        return path

    return write


def test_the_report_names_each_hole_with_its_version_and_other_names():
    holes = parse_report(json.dumps(REPORT), '')

    assert holes == [Hole('jinja2', '3.1.2', 'PYSEC-2024-1', frozenset({'CVE-2024-1'}), ('3.1.4',))]


def test_a_dependency_with_two_different_holes_keeps_both():
    two_holes = {
        'name': 'jinja2',
        'version': '3.1.2',
        'vulns': [
            {'id': 'PYSEC-2024-1', 'aliases': [], 'fix_versions': ['3.1.4']},
            {'id': 'PYSEC-2024-2', 'aliases': [], 'fix_versions': []},
        ],
    }

    assert [h.ident for h in parse_report(report_text(two_holes), '')] == ['PYSEC-2024-1', 'PYSEC-2024-2']


def test_a_clean_report_has_no_holes():
    assert parse_report(report_text(CLEAN), '') == []


def test_a_hole_listed_twice_is_one_hole():
    assert parse_report(report_text(JINJA, JINJA), '') == parse_report(report_text(JINJA), '')


def test_canonical_names_are_lower_case_with_runs_of_separators_joined():
    assert canonical('Foo_Bar.Baz--x') == 'foo-bar-baz-x'
    assert canonical('Jinja2') == 'jinja2'


def test_no_report_is_an_error_not_a_clean_result():
    with pytest.raises(AuditError) as error:
        parse_report('', 'connection refused')

    assert str(error.value) == 'connection refused'


def test_an_empty_report_with_no_error_text_says_pip_audit_printed_nothing():
    with pytest.raises(AuditError) as error:
        parse_report('', '')

    assert str(error.value) == 'pip-audit printed no report'


def test_a_report_that_is_not_json_says_so_with_the_parser_error():
    with pytest.raises(AuditError) as error:
        parse_report('oops', '')

    assert str(error.value) == 'pip-audit printed no report: Expecting value: line 1 column 1 (char 0)'


def test_a_report_that_is_not_a_dependency_list_is_an_error():
    with pytest.raises(AuditError) as error:
        parse_report('[]', '')

    assert str(error.value) == 'pip-audit gave no dependency list'


def test_a_dependency_that_could_not_be_checked_is_an_error():
    skipped = {'name': 'made-up', 'version': '1.0', 'skip_reason': 'not on PyPI'}

    with pytest.raises(AuditError) as error:
        parse_report(report_text(skipped), '')

    assert str(error.value) == 'could not check made-up: not on PyPI'


def test_an_accepted_hole_is_accepted_until_its_date():
    failures, passed = judge([hole()], [accepted()], TODAY)

    assert failures == []
    assert passed == [hole()]


def test_an_accepted_hole_still_passes_on_its_last_day():
    """review_by is the last day the hole is accepted: on that day it passes, from the next day it fails."""
    failures, passed = judge([hole()], [accepted(review_by=TODAY)], TODAY)

    assert failures == []
    assert passed == [hole()]


def test_a_hole_is_matched_by_one_of_its_other_names():
    failures, _ = judge([hole(ident='PYSEC-2024-1', aliases=('CVE-2024-1',))], [accepted(ident='CVE-2024-1')], TODAY)

    assert failures == []


def test_a_hole_not_in_the_accepted_list_fails():
    failures, passed = judge([hole()], [], TODAY)

    assert passed == []
    assert failures == ['jinja2 3.1.2: PYSEC-2024-1 is not accepted']


def test_an_accepted_hole_fails_from_the_day_after_its_review_by_day():
    failures, passed = judge([hole()], [accepted(review_by=date(2026, 12, 18))], TODAY)

    assert passed == []
    assert failures == ['jinja2 3.1.2: PYSEC-2024-1 is accepted, but its date to look again has passed: look again']


def test_an_accepted_hole_for_another_library_does_not_count():
    failures, _ = judge([hole()], [accepted(package='urllib3')], TODAY)

    assert failures == ['jinja2 3.1.2: PYSEC-2024-1 is not accepted']


def test_the_accepted_file_needs_a_reason_and_a_date(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml',
        ACCEPTED_TEXT.format(review_by='"2027-03-19"').replace('the app never renders templates', '  '),
    )

    with pytest.raises(AuditError, match='accepted hole needs'):
        load_accepted(path)


def test_an_accepted_entry_without_a_package_is_refused(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml',
        '[[accepted]]\nid = "PYSEC-2024-1"\nreason = "x"\nreview_by = "2027-03-19"\n',
    )

    with pytest.raises(AuditError) as error:
        load_accepted(path)

    assert str(error.value) == (
        'accepted hole needs a package, an id, a reason and a review_by date: '
        "{'id': 'PYSEC-2024-1', 'reason': 'x', 'review_by': '2027-03-19'}"
    )


def test_an_accepted_entry_without_an_id_is_refused(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml',
        '[[accepted]]\npackage = "jinja2"\nreason = "x"\nreview_by = "2027-03-19"\n',
    )

    with pytest.raises(AuditError) as error:
        load_accepted(path)

    assert str(error.value) == (
        'accepted hole needs a package, an id, a reason and a review_by date: '
        "{'package': 'jinja2', 'reason': 'x', 'review_by': '2027-03-19'}"
    )


def test_an_accepted_entry_without_a_reason_is_refused(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml',
        '[[accepted]]\npackage = "jinja2"\nid = "PYSEC-2024-1"\nreview_by = "2027-03-19"\n',
    )

    with pytest.raises(AuditError) as error:
        load_accepted(path)

    assert str(error.value) == (
        'accepted hole needs a package, an id, a reason and a review_by date: '
        "{'package': 'jinja2', 'id': 'PYSEC-2024-1', 'review_by': '2027-03-19'}"
    )


def test_an_accepted_entry_without_a_review_date_is_refused(tmp_path: Path):
    path = write_accepted(tmp_path / 'accepted.toml', '[[accepted]]\npackage = "jinja2"\nid = "P"\nreason = "x"\n')

    with pytest.raises(AuditError, match='accepted hole needs'):
        load_accepted(path)


def test_the_accepted_file_dates_must_be_dates(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml', '[[accepted]]\npackage = "jinja2"\nid = "P"\nreason = "x"\nreview_by = "soon"\n'
    )

    with pytest.raises(AuditError) as error:
        load_accepted(path)

    assert str(error.value) == "review_by must be a date (YYYY-MM-DD): 'soon'"


def test_the_accepted_file_loads_its_entries(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml',
        '[[accepted]]\npackage = "Jinja2"\nid = "PYSEC-2024-1"\nreason = "x"\nreview_by = "2027-03-19"\n',
    )

    assert load_accepted(path) == [Accepted('jinja2', 'PYSEC-2024-1', 'x', date(2027, 3, 19))]


def test_the_accepted_file_keeps_a_reason_with_non_ascii_letters(tmp_path: Path):
    path = write_accepted(
        tmp_path / 'accepted.toml',
        '[[accepted]]\npackage = "jinja2"\nid = "PYSEC-2024-1"\nreason = "café"\nreview_by = 2027-03-19\n',
    )

    assert load_accepted(path) == [Accepted('jinja2', 'PYSEC-2024-1', 'café', date(2027, 3, 19))]


def test_the_shipped_accepted_file_loads():
    assert load_accepted(audit.ACCEPTED) == []


def test_the_real_lock_exports_pinned_requirements_offline():
    requirements = audit.export_requirements(REPO / 'src' / 'kit')

    assert 'aiofile==3.12.3\n' in requirements
    assert all('==' in line for line in requirements.splitlines() if line and not line.startswith((' ', '#')))


def test_a_folder_without_a_project_cannot_be_exported(tmp_path: Path):
    with pytest.raises(AuditError, match='uv export failed'):
        audit.export_requirements(tmp_path)


def test_the_export_is_read_from_the_folder_it_is_given_with_frozen_pins(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    ran: list[tuple[list[str], dict]] = []

    def fake_run(command, **options):
        ran.append((command, options))
        return completed('pinned==1.0\n')

    monkeypatch.setattr(audit.subprocess, 'run', fake_run)

    assert audit.export_requirements(tmp_path / 'kit') == 'pinned==1.0\n'
    command, options = ran[0]
    assert command == ['uv', 'export', '--frozen', '--no-hashes', '--no-emit-project', '--all-groups']
    assert options['cwd'] == tmp_path / 'kit'


def test_a_failed_export_says_which_folder_and_what_uv_said(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(audit.subprocess, 'run', lambda *_, **__: completed('', 'no lock here', 2))

    with pytest.raises(AuditError) as error:
        audit.export_requirements(tmp_path)

    assert str(error.value) == f'uv export failed in {tmp_path}: no lock here'


def test_pip_audit_gets_the_fixed_options_and_nothing_to_resolve():
    assert audit.PIP_AUDIT[1:] == [
        '-m',
        'pip_audit',
        '--format',
        'json',
        '--progress-spinner',
        'off',
        '--vulnerability-service',
        'osv',
        '--no-deps',
        '--disable-pip',
        '--requirement',
    ]


def test_scan_runs_pip_audit_on_the_file_and_keeps_both_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fake = tmp_path / 'fake.py'
    fake.write_text('import sys\nprint("seen " + sys.argv[1])\nprint("noise", file=sys.stderr)\n')
    monkeypatch.setattr(audit, 'PIP_AUDIT', [sys.executable, str(fake)])

    done = audit.scan(tmp_path / 'req.txt')

    assert done.stdout == f'seen {tmp_path / "req.txt"}\n'
    assert done.stderr.strip() == 'noise'


def test_pip_audit_finding_a_hole_is_not_an_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fake = tmp_path / 'fake.py'
    fake.write_text('import sys\nprint("{}")\nsys.exit(1)\n')
    monkeypatch.setattr(audit, 'PIP_AUDIT', [sys.executable, str(fake)])

    done = audit.scan(tmp_path / 'req.txt')

    assert done.returncode == 1
    assert done.stdout == '{}\n'


def test_the_export_and_pip_audit_get_the_folder_and_the_export_in_turn(world: list[tuple[str, str]], tmp_path: Path):
    assert main([str(tmp_path / 'clean')], today=TODAY) == audit.EXIT_CLEAN

    assert world == [('requirements.txt', 'clean==1.0\n')]


def test_main_reports_each_folder_and_keeps_the_highest_exit_code(
    world: list[tuple[str, str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    clean, holes, broken = (str(tmp_path / name) for name in ('clean', 'holes', 'broken'))

    assert main([clean, holes, broken], today=TODAY) == audit.EXIT_CANNOT

    captured = capsys.readouterr()
    assert captured.out == (
        f'{clean}: no hole not accepted (0 known, all accepted)\n{holes}: jinja2 3.1.2: PYSEC-2024-1 is not accepted\n'
    )
    assert captured.err == f'{broken}: could not run the audit: connection refused\n'


@pytest.mark.parametrize(
    ('folders', 'expected'),
    [
        (['clean'], audit.EXIT_CLEAN),
        (['clean', 'holes'], audit.EXIT_HOLES),
        (['holes', 'clean'], audit.EXIT_HOLES),
        (['clean', 'broken'], audit.EXIT_CANNOT),
        (['holes', 'broken'], audit.EXIT_CANNOT),
    ],
)
def test_the_exit_code_is_the_highest_over_all_folders(
    world: list[tuple[str, str]], tmp_path: Path, folders: list[str], expected: int
):
    assert main([str(tmp_path / name) for name in folders], today=TODAY) == expected


def test_main_passes_when_nothing_is_found(
    world: list[tuple[str, str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert main([str(tmp_path / 'clean')], today=TODAY) == audit.EXIT_CLEAN

    assert capsys.readouterr().out == f'{tmp_path / "clean"}: no hole not accepted (0 known, all accepted)\n'


def test_main_fails_on_a_hole_not_accepted(
    world: list[tuple[str, str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert main([str(tmp_path / 'holes')], today=TODAY) == audit.EXIT_HOLES

    assert capsys.readouterr().out == f'{tmp_path / "holes"}: jinja2 3.1.2: PYSEC-2024-1 is not accepted\n'


def test_main_counts_an_accepted_hole_as_known_and_accepted(
    world: list[tuple[str, str]], accepted_file, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    accepted_file(ACCEPTED_TEXT.format(review_by='2099-01-01'))

    assert main([str(tmp_path / 'holes')]) == audit.EXIT_CLEAN

    assert capsys.readouterr().out == f'{tmp_path / "holes"}: no hole not accepted (1 known, all accepted)\n'


def test_a_hole_accepted_until_today_still_passes_today(
    world: list[tuple[str, str]], accepted_file, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    accepted_file(ACCEPTED_TEXT.format(review_by='2026-12-19'))

    assert main([str(tmp_path / 'holes')], today=TODAY) == audit.EXIT_CLEAN


def test_the_date_is_today_when_none_is_given(
    world: list[tuple[str, str]], accepted_file, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    accepted_file(ACCEPTED_TEXT.format(review_by='2000-01-01'))

    assert main([str(tmp_path / 'holes')]) == audit.EXIT_HOLES
    assert capsys.readouterr().out == (
        f'{tmp_path / "holes"}: jinja2 3.1.2: PYSEC-2024-1 is accepted, '
        'but its date to look again has passed: look again\n'
    )


def test_main_says_it_could_not_run_when_there_is_no_report(
    world: list[tuple[str, str]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert main([str(tmp_path / 'broken')], today=TODAY) == audit.EXIT_CANNOT

    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == f'{tmp_path / "broken"}: could not run the audit: connection refused\n'


def test_main_without_a_folder_says_how_to_run_it(capsys: pytest.CaptureFixture[str]):
    assert main([], today=TODAY) == audit.EXIT_CANNOT

    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'usage: python -m factory.audit FOLDER...\n'


def test_an_accepted_file_that_is_wrong_says_so_on_stderr_and_exits_cannot(
    world: list[tuple[str, str]], accepted_file, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    accepted_file('[[accepted]]\npackage = "jinja2"\nreason = "x"\nreview_by = "2027-03-19"\n')

    assert main([str(tmp_path / 'clean')], today=TODAY) == audit.EXIT_CANNOT

    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == (
        'could not run: accepted.toml: accepted hole needs a package, an id, a reason and a review_by date: '
        "{'package': 'jinja2', 'reason': 'x', 'review_by': '2027-03-19'}\n"
    )


def test_an_accepted_file_that_is_not_utf8_says_so_and_exits_cannot(
    world: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    raw = b'[[accepted]]\nreason = "\xff"\n'
    path = tmp_path / 'accepted.toml'
    path.write_bytes(raw)
    monkeypatch.setattr(audit, 'ACCEPTED', path)
    with pytest.raises(UnicodeDecodeError) as decode_error:
        raw.decode()

    assert main([str(tmp_path / 'clean')], today=TODAY) == audit.EXIT_CANNOT

    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == f'could not run: accepted.toml: {decode_error.value}\n'


def test_an_accepted_file_that_is_missing_says_so_and_exits_cannot(
    world: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    missing = tmp_path / 'accepted.toml'
    monkeypatch.setattr(audit, 'ACCEPTED', missing)
    with pytest.raises(OSError) as os_error:
        missing.read_bytes()

    assert main([str(tmp_path / 'clean')], today=TODAY) == audit.EXIT_CANNOT

    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == f'could not run: accepted.toml: {os_error.value}\n'
