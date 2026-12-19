"""Known security holes in the pinned libraries (MAR-77). No test here asks the network: the report of
pip-audit is a stand-in, and the real export of the lock files runs offline."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

import factory.audit as audit
from factory.audit import Accepted, AuditError, Hole, judge, load_accepted, main, parse_report

REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
TODAY = date(2026, 12, 19)

JINJA = {
    'name': 'Jinja2',
    'version': '3.1.2',
    'vulns': [{'id': 'PYSEC-2024-1', 'aliases': ['CVE-2024-1'], 'fix_versions': ['3.1.4'], 'description': 'x'}],
}
CLEAN = {'name': 'httpx', 'version': '0.28.1', 'vulns': []}
REPORT = {'dependencies': [JINJA, CLEAN], 'fixes': []}


def report_text(*dependencies: dict) -> str:
    return json.dumps({'dependencies': list(dependencies), 'fixes': []})


def hole(package: str = 'jinja2', ident: str = 'PYSEC-2024-1', aliases: tuple[str, ...] = ()) -> Hole:
    return Hole(package, '3.1.2', ident, frozenset(aliases), ('3.1.4',))


def accepted(package: str = 'jinja2', ident: str = 'PYSEC-2024-1', review_by: date = date(2027, 3, 19)) -> Accepted:
    return Accepted(package, ident, 'the app never renders templates', review_by)


def test_the_report_names_each_hole_with_its_version_and_other_names():
    holes = parse_report(json.dumps(REPORT), '')

    assert holes == [Hole('jinja2', '3.1.2', 'PYSEC-2024-1', frozenset({'CVE-2024-1'}), ('3.1.4',))]


def test_a_clean_report_has_no_holes():
    assert parse_report(report_text(CLEAN), '') == []


def test_a_hole_listed_twice_is_one_hole():
    assert parse_report(report_text(JINJA, JINJA), '') == parse_report(report_text(JINJA), '')


def test_no_report_is_an_error_not_a_clean_result():
    with pytest.raises(AuditError, match='connection refused'):
        parse_report('', 'connection refused')


def test_a_report_that_is_not_a_dependency_list_is_an_error():
    with pytest.raises(AuditError, match='no dependency list'):
        parse_report('[]', '')


def test_a_dependency_that_could_not_be_checked_is_an_error():
    skipped = {'name': 'made-up', 'version': '1.0', 'skip_reason': 'not on PyPI'}

    with pytest.raises(AuditError, match='could not check made-up: not on PyPI'):
        parse_report(report_text(skipped), '')


def test_an_accepted_hole_is_accepted_until_its_date():
    failures, passed = judge([hole()], [accepted()], TODAY)

    assert failures == []
    assert passed == [hole()]


def test_a_hole_is_matched_by_one_of_its_other_names():
    failures, _ = judge([hole(ident='PYSEC-2024-1', aliases=('CVE-2024-1',))], [accepted(ident='CVE-2024-1')], TODAY)

    assert failures == []


def test_a_hole_not_in_the_accepted_list_fails():
    failures, passed = judge([hole()], [], TODAY)

    assert passed == []
    assert len(failures) == 1
    assert 'jinja2 3.1.2: PYSEC-2024-1' in failures[0]
    assert 'not accepted' in failures[0]


def test_an_accepted_hole_fails_once_its_date_has_passed():
    failures, passed = judge([hole()], [accepted(review_by=date(2026, 12, 18))], TODAY)

    assert passed == []
    assert 'look again' in failures[0]


def test_an_accepted_hole_for_another_library_does_not_count():
    failures, _ = judge([hole()], [accepted(package='urllib3')], TODAY)

    assert len(failures) == 1


def test_the_accepted_file_needs_a_reason_and_a_date(tmp_path: Path):
    path = tmp_path / 'accepted.toml'
    path.write_text('[[accepted]]\npackage = "jinja2"\nid = "PYSEC-2024-1"\nreason = "  "\nreview_by = "2027-03-19"\n')

    with pytest.raises(AuditError, match='accepted hole needs'):
        load_accepted(path)


def test_the_accepted_file_dates_must_be_dates(tmp_path: Path):
    path = tmp_path / 'accepted.toml'
    path.write_text('[[accepted]]\npackage = "jinja2"\nid = "P"\nreason = "x"\nreview_by = "soon"\n')

    with pytest.raises(AuditError, match='review_by'):
        load_accepted(path)


def test_the_accepted_file_loads_its_entries(tmp_path: Path):
    path = tmp_path / 'accepted.toml'
    path.write_text('[[accepted]]\npackage = "Jinja2"\nid = "PYSEC-2024-1"\nreason = "x"\nreview_by = "2027-03-19"\n')

    assert load_accepted(path) == [Accepted('jinja2', 'PYSEC-2024-1', 'x', date(2027, 3, 19))]


def test_the_shipped_accepted_file_loads():
    assert load_accepted(audit.ACCEPTED) == []


def test_the_real_lock_exports_pinned_requirements_offline():
    requirements = audit.export_requirements(REPO / 'src' / 'kit')

    assert 'aiofile==3.12.3\n' in requirements
    assert all('==' in line for line in requirements.splitlines() if line and not line.startswith((' ', '#')))


def test_a_folder_without_a_project_cannot_be_exported(tmp_path: Path):
    with pytest.raises(AuditError, match='uv export failed'):
        audit.export_requirements(tmp_path)


def test_pip_audit_resolves_nothing_because_the_lock_pins_every_version():
    assert '--no-deps' in audit.PIP_AUDIT
    assert '--disable-pip' in audit.PIP_AUDIT


def test_scan_runs_pip_audit_on_the_file_and_keeps_both_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fake = tmp_path / 'fake.py'
    fake.write_text('import sys\nprint("seen " + sys.argv[1])\nprint("noise", file=sys.stderr)\n')
    monkeypatch.setattr(audit, 'PIP_AUDIT', [sys.executable, str(fake)])

    done = audit.scan(tmp_path / 'req.txt')

    assert done.stdout.startswith('seen ')
    assert done.stderr.strip() == 'noise'


def test_main_passes_when_nothing_is_found(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(audit, 'scan', lambda _: subprocess.CompletedProcess([], 0, report_text(CLEAN), ''))

    assert main([str(REPO / 'src' / 'kit')], today=TODAY) == audit.EXIT_CLEAN
    assert 'no hole not accepted' in capsys.readouterr().out


def test_main_fails_on_a_hole_not_accepted(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(audit, 'scan', lambda _: subprocess.CompletedProcess([], 1, json.dumps(REPORT), ''))

    assert main([str(REPO / 'src' / 'kit')], today=TODAY) == audit.EXIT_HOLES
    assert 'PYSEC-2024-1' in capsys.readouterr().out


def test_main_says_it_could_not_run_when_there_is_no_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(audit, 'scan', lambda _: subprocess.CompletedProcess([], 1, '', 'no network'))

    assert main([str(REPO / 'src' / 'kit')], today=TODAY) == audit.EXIT_CANNOT
    assert 'could not run' in capsys.readouterr().err


def test_main_without_a_folder_says_how_to_run_it(capsys: pytest.CaptureFixture[str]):
    assert main([], today=TODAY) == audit.EXIT_CANNOT
    assert 'usage' in capsys.readouterr().err
