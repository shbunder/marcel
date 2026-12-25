"""Which files a landing plants bugs in, and whether the tests caught them. The last tests run the real tool."""

import json
import os
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from factory.plant import files_to_plant, main

AGENT, KIT = 'src/agent', 'src/kit'
OURS = Path(__file__).parents[2]
SETTINGS = '[tool.mutmut]\nsource_paths = [{}]\nprocess_isolation = "forkserver"\n'


@pytest.fixture(autouse=True)
def command_line_is_not_ours(monkeypatch: pytest.MonkeyPatch) -> None:
    """`main` is given its arguments. Under the full run the command line is mutmut's, and a planted bug that
    reads it would plant bugs with the real tool inside a test, until the tool runs out of CPU (MAR-123)."""
    monkeypatch.setattr(sys, 'argv', ['not-ours', '--not-an-option'])


def write(file: Path, text: str = '') -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    write(tmp_path / AGENT / 'pyproject.toml', SETTINGS.format('"marcel_agent", "factory"'))
    write(tmp_path / KIT / 'pyproject.toml', SETTINGS.format('"marcel_kit", "made_up_family"'))
    for name in ('agent', 'api', 'conversations', 'files', 'job_runs', 'jobs', 'deep/inner'):
        write(tmp_path / AGENT / f'marcel_agent/{name}.py')
    write(tmp_path / AGENT / 'factory/crap.py')
    for name in (
        'marcel_kit/signins',
        'marcel_kit/app',
        'marcel_kit/connections',
        'marcel_kit/declare',
        'marcel_kit/testing',
        'made_up_family/service',
        'made_up_family/world',
    ):
        write(tmp_path / KIT / f'{name}.py')
    write(tmp_path / KIT / 'example/service.py')
    return tmp_path


@pytest.mark.parametrize(
    ('package', 'changed', 'files'),
    [
        (AGENT, ['src/agent/marcel_agent/api.py'], ('marcel_agent/api.py',)),
        (AGENT, ['src/agent/factory/crap.py'], ('factory/crap.py',)),
        (AGENT, ['src/agent/marcel_agent/deep/inner.py'], ('marcel_agent/deep/inner.py',)),
        (KIT, ['src/kit/made_up_family/world.py'], ('made_up_family/world.py',)),
        # In name order, each once, however often the group touched it.
        (
            AGENT,
            ['src/agent/tests/unit/test_api.py', 'src/agent/marcel_agent/jobs.py', 'src/agent/marcel_agent/api.py'],
            ('marcel_agent/api.py', 'marcel_agent/jobs.py'),
        ),
        # A test file stands for each product file its name holds.
        (AGENT, ['src/agent/tests/acceptance/test_conversation.py'], ('marcel_agent/conversations.py',)),
        (AGENT, ['src/agent/tests/unit/test_job_runs.py'], ('marcel_agent/job_runs.py', 'marcel_agent/jobs.py')),
        (KIT, ['src/kit/tests/test_sign_ins.py'], ('marcel_kit/signins.py',)),
        (KIT, ['src/kit/tests/test_declaring_sign_ins.py'], ('marcel_kit/declare.py', 'marcel_kit/signins.py')),
        (
            KIT,
            ['src/kit/tests/test_made_up_family_files.py'],
            ('made_up_family/service.py', 'made_up_family/world.py'),
        ),
        # These names tell nothing, so they are written down.
        (AGENT, ['src/agent/tests/unit/test_fallback.py'], ('marcel_agent/agent.py',)),
        (AGENT, ['src/agent/tests/unit/test_long_results.py'], ('marcel_agent/files.py',)),
        (KIT, ['src/kit/tests/test_check.py'], ('marcel_kit/testing.py',)),
        (KIT, ['src/kit/tests/test_connectors.py'], ('marcel_kit/connections.py', 'marcel_kit/declare.py')),
        (AGENT, ['src/agent/tests/unit/test_phone.py', 'src/agent/tests/unit/test_rapid.py'], ()),
        # Not a test file, not planted in by the full run either, gone, or of the other package.
        (AGENT, ['src/agent/tests/evals/api.py', 'src/agent/Dockerfile', 'docs/api.py'], ()),
        (KIT, ['src/kit/marcel_kit/icon.png'], ()),
        (AGENT, ['src/agent/marcel_agent/deleted.py'], ()),
        (AGENT, ['src/kit/marcel_kit/app.py', 'src/kit/tests/conftest.py', 'src/kit/uv.lock'], ()),
        (AGENT, [], ()),
    ],
)
def test_bugs_are_planted_where_the_group_changed_code(
    tree: Path, package: str, changed: list[str], files: tuple[str, ...]
) -> None:
    assert files_to_plant(tree, package, changed) == files


@pytest.mark.parametrize('package', [AGENT, KIT])
@pytest.mark.parametrize(
    'changed',
    [
        '{}/pyproject.toml',
        '{}/uv.lock',
        '{}/Makefile',
        '{}/tests/conftest.py',
        '{}/tests/unit/conftest.py',
        # Nearly every test goes through these helpers (owner, 2026-12-18).
        '{}/tests/support/app_driver.py',
        '{}/tests/support/kept/conversations.sqlite',
        # The kit is measured with these scripts too.
        'src/agent/factory/plant.py',
        'src/agent/factory/mutation_gate.py',
        'src/agent/factory/land.py',
    ],
)
def test_a_change_to_the_planting_or_the_shared_test_set_up_does_every_file(
    tree: Path, package: str, changed: str
) -> None:
    assert files_to_plant(tree, package, [changed.format(package)]) is None


def test_a_change_to_the_example_service_does_every_file_of_the_kit(tree: Path) -> None:
    """The kit's conftest.py hands that service to about 50 tests (MAR-93)."""
    assert files_to_plant(tree, KIT, ['src/kit/example/service.py']) is None
    assert files_to_plant(tree, AGENT, ['src/kit/example/service.py']) == ()


def test_every_file_is_done_when_nobody_knows_what_changed(tree: Path) -> None:
    assert files_to_plant(tree, AGENT, None) is None


def test_every_file_is_done_when_a_file_name_cannot_be_passed_on_safely(tree: Path) -> None:
    write(tree / AGENT / 'marcel_agent/a b.py')

    assert files_to_plant(tree, AGENT, ['src/agent/marcel_agent/a b.py']) is None


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of a package, without what a planted bug of our own full run leaves in the environment."""
    monkeypatch.chdir(tmp_path)
    for name in [name for name in os.environ if name.startswith(('MUTANT', 'MUTMUT', 'PYTEST', 'PY_IGNORE'))]:
        monkeypatch.delenv(name)
    return tmp_path


StandIn = Callable[..., None]


def bugs(*names: str) -> str:
    """The tool's list of the bugs it planted in one file."""
    return json.dumps({'exit_code_by_key': dict.fromkeys(names)})


ONE, TWO = 'app.a.x_one__mutmut_1', 'app.a.x_two__mutmut_1'


@pytest.fixture
def mutmut(package: Path, monkeypatch: pytest.MonkeyPatch) -> StandIn:
    """A stand-in for the tool: it notes what it is asked, leaves its list of planted bugs for each
    file, and answers with the results it is given, one per run."""

    def stand_in(*results: str, planted: dict[str, str], results_code: int = 0) -> None:
        for number, result in enumerate(results, 1):
            write(package / f'results{number}', result)
        for file, kept in planted.items():
            write(package / f'kept/{file}.meta', kept)
        write(
            package / 'bin/mutmut',
            '#!/bin/sh\necho "$(basename "$0") $@" >> asked\n'
            'if [ "$1" = results ]; then cat "results$(grep -c "^mutmut run" asked)"; '
            f'exit {results_code}; fi\nmkdir -p mutants\ncp -R kept/. mutants/\n',
        )
        (package / 'bin/mutmut').chmod(0o755)
        monkeypatch.setenv('PATH', f'{package / "bin"}:{os.environ["PATH"]}')

    return stand_in


def test_only_the_named_files_are_done_and_counted(
    package: Path, mutmut: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    write(package / 'mutants/app/old.py.meta')
    mutmut(
        '    app.a.x_one__mutmut_1: killed\n    app.a.xǁBoxǁopen__mutmut_1: skipped\n'
        '    app.x_start__mutmut_1: killed\n    app.b.x_two__mutmut_1: not checked\n',
        planted={
            'app/a.py': bugs(ONE, 'app.a.xǁBoxǁopen__mutmut_1'),
            'app/__init__.py': bugs('app.x_start__mutmut_1'),
            'app/b.py': bugs('app.b.x_two__mutmut_1'),
        },
    )

    assert main(['app/a.py', 'app/__init__.py']) == 0
    assert (package / 'asked').read_text() == 'mutmut run app.a.x* app.x*\nmutmut results --all true\n'
    assert not (package / 'mutants/app/old.py.meta').exists()
    assert capsys.readouterr().out == (
        'Mutation testing, only in app/a.py, app/__init__.py:\n3 of 3 planted bugs caught or exempt.\n'
    )


@pytest.mark.parametrize('outcome', ['survived', 'no tests', 'segfault', 'not checked'])
def test_any_other_outcome_fails_and_is_named(
    mutmut: StandIn, capsys: pytest.CaptureFixture[str], outcome: str
) -> None:
    mutmut(f'    {ONE}: killed\n    {TWO}: {outcome}\n', planted={'app/a.py': bugs(ONE, TWO)})

    assert main(['app/a.py']) == 1
    assert capsys.readouterr().out.splitlines()[1:] == [
        '1 of 2 planted bugs caught or exempt.',
        f'  {TWO}: {outcome}',
    ]


@pytest.mark.parametrize(('second', 'code'), [('killed', 0), ('suspicious', 1)])
def test_a_suspicious_one_is_run_once_more(package: Path, mutmut: StandIn, second: str, code: int) -> None:
    first = '    app.a.x_one__mutmut_1: suspicious\n    app.a.x_two__mutmut_1: killed\n'
    mutmut(first, first.replace('suspicious', second), planted={'app/a.py': bugs(ONE, TWO)})

    assert main(['app/a.py']) == code
    assert (package / 'asked').read_text().splitlines() == [
        'mutmut run app.a.x*',
        'mutmut results --all true',
        'mutmut run app.a.x_one__mutmut_1',
        'mutmut results --all true',
    ]


def test_a_planted_bug_that_ran_out_of_time_is_tried_once_more_alone(
    package: Path, mutmut: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """MAR-123: the owner said yes to one more try. Only the one that timed out runs again."""
    first = f'    {ONE}: timeout\n    {TWO}: killed\n'
    mutmut(first, f'    {ONE}: killed\n    {TWO}: killed\n', planted={'app/a.py': bugs(ONE, TWO)})

    assert main(['app/a.py']) == 0
    assert (package / 'asked').read_text().splitlines() == [
        'mutmut run app.a.x*',
        'mutmut results --all true',
        f'mutmut run {ONE}',
        'mutmut results --all true',
    ]
    assert capsys.readouterr().out == (
        f'Ran out of time, app/a.py: {ONE}: caught on the one more try\n'
        'Mutation testing, only in app/a.py:\n2 of 2 planted bugs caught or exempt.\n'
    )


@pytest.mark.parametrize('again', ['timeout', 'survived'])
def test_out_of_time_again_or_missed_fails_and_is_named(
    mutmut: StandIn, capsys: pytest.CaptureFixture[str], again: str
) -> None:
    """Out of time twice, or missed on the try: the group fails as it does without the try."""
    first = f'    {ONE}: timeout\n    {TWO}: killed\n'
    mutmut(first, f'    {ONE}: {again}\n    {TWO}: killed\n', planted={'app/a.py': bugs(ONE, TWO)})

    assert main(['app/a.py']) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f'Ran out of time, app/a.py: {ONE}: {again}'
    assert lines[2:] == ['1 of 2 planted bugs caught or exempt.', f'  {ONE}: {again}']


def test_the_full_run_names_and_tries_again_the_ones_out_of_time(
    package: Path, mutmut: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """MAR-123: `make mutation` has already planted every file in mutants/. Its list of out-of-time bugs is
    named with its file, and each is tried once more alone, before the gate reads the results."""
    first = f'    {ONE}: timeout\n    {TWO}: killed\n'
    mutmut(first, f'    {ONE}: killed\n    {TWO}: killed\n', planted={'app/a.py': bugs(ONE, TWO)})
    write(package / 'asked', 'mutmut run\n')  # the full run, done before this
    write(package / 'mutants/app/a.py.meta', bugs(ONE, TWO))

    assert main(['--again']) == 0
    assert (package / 'asked').read_text().splitlines() == [
        'mutmut run',
        'mutmut results --all true',
        f'mutmut run {ONE}',
        'mutmut results --all true',
    ]
    assert capsys.readouterr().out == f'Ran out of time, app/a.py: {ONE}: caught on the one more try\n'


def test_the_full_run_names_a_bug_out_of_time_again(
    package: Path, mutmut: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Out of time on the try as well: it is named, and the gate reads it as the full run always has."""
    first = f'    {ONE}: timeout\n    {TWO}: killed\n'
    mutmut(first, f'    {ONE}: timeout\n    {TWO}: killed\n', planted={'app/a.py': bugs(ONE, TWO)})
    write(package / 'asked', 'mutmut run\n')
    write(package / 'mutants/app/a.py.meta', bugs(ONE, TWO))

    assert main(['--again']) == 0
    assert capsys.readouterr().out == f'Ran out of time, app/a.py: {ONE}: timeout\n'


def test_a_file_the_tool_never_came_to_fails(mutmut: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    mutmut(f'    {ONE}: killed\n', planted={'app/a.py': bugs(ONE)})

    assert main(['app/a.py', 'app/b.py']) == 1
    assert capsys.readouterr().out.splitlines()[1:] == [
        '1 of 1 planted bugs caught or exempt.',
        '  app/b.py: the planting did not get to this file',
    ]


def test_a_list_of_planted_bugs_that_was_cut_off_fails(mutmut: StandIn) -> None:
    mutmut('', planted={'app/a.py': bugs(ONE)[:-5]})

    assert main(['app/a.py']) == 1


@pytest.mark.parametrize('results', ['', f'    {ONE}: killed\n'])
def test_a_planted_bug_without_a_result_fails(
    mutmut: StandIn, capsys: pytest.CaptureFixture[str], results: str
) -> None:
    """The tool died while it listed the results: what it did not say is not taken for good."""
    mutmut(results, planted={'app/a.py': bugs(ONE, TWO)}, results_code=1)

    assert main(['app/a.py']) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f'  {TWO}: no result'


def test_it_wants_to_know_which_files(mutmut: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    mutmut('', planted={})
    with pytest.raises(SystemExit):
        main([])
    assert 'error: name the files to plant bugs in, or pass --again' in ' '.join(capsys.readouterr().err.split())


def test_the_help_says_what_again_is_for(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['--help'])
    assert '--again after the full run: name and retry the out-of-time ones' in ' '.join(
        capsys.readouterr().out.split()
    )


def test_main_reads_the_arguments_it_is_given_not_the_command_line(
    package: Path, mutmut: StandIn, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, 'argv', ['mutmut', 'run'])
    mutmut(f'    {ONE}: killed\n', planted={'app/a.py': bugs(ONE)})
    write(package / 'mutants/app/a.py.meta', bugs(ONE))

    assert main(['--again']) == 0
    assert capsys.readouterr().out == ''


def test_a_timed_out_bug_that_gets_no_result_on_the_try_is_named_so_and_fails(
    package: Path, mutmut: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    first = f'    {ONE}: timeout\n    {TWO}: killed\n'
    mutmut(first, f'    {TWO}: killed\n', planted={'app/a.py': bugs(ONE, TWO)})

    assert main(['app/a.py']) == 1
    assert capsys.readouterr().out.splitlines()[0] == f'Ran out of time, app/a.py: {ONE}: no result'


def test_a_timed_out_bug_no_file_planted_is_named_with_a_question_mark(
    package: Path, mutmut: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    first = f'    {ONE}: timeout\n    {TWO}: killed\n'
    mutmut(first, f'    {ONE}: killed\n    {TWO}: killed\n', planted={'app/a.py': bugs(TWO)})

    assert main(['app/a.py']) == 0
    assert capsys.readouterr().out.splitlines()[0] == f'Ran out of time, ?: {ONE}: caught on the one more try'


@pytest.mark.parametrize(
    ('file', 'code', 'says'),
    [
        # The surviving bug in weak.py is not seen when only good.py changed, and fails it when weak.py did.
        ('app/good.py', 0, '2 of 2 planted bugs caught or exempt.'),
        ('app/weak.py', 1, '0 of 2 planted bugs caught or exempt.'),
        # A method, and a function of the package itself, have names of another shape.
        ('app/box.py', 1, '0 of 2 planted bugs caught or exempt.'),
        ('app/__init__.py', 1, '0 of 2 planted bugs caught or exempt.'),
        ('app/names.py', 0, '0 of 0 planted bugs caught or exempt.'),
    ],
)
def test_with_the_real_tool(package: Path, capsys: pytest.CaptureFixture[str], file: str, code: int, says: str) -> None:
    write(package / 'pyproject.toml', SETTINGS.format('"app"') + '[tool.pytest.ini_options]\npythonpath = ["."]\n')
    write(package / 'app/__init__.py', 'def start(n: int) -> int:\n    return n * 2\n')
    write(package / 'app/box.py', 'class Box:\n    def size(self, n: int) -> int:\n        return n * 2\n')
    write(package / 'app/good.py', 'def more(n: int) -> int:\n    return n + 1\n')
    write(package / 'app/weak.py', 'def less(n: int) -> int:\n    return n - 1\n')
    write(package / 'app/names.py', "NAME = 'Marcel'\n")
    write(
        package / 'tests/test_app.py',
        'from app import start\nfrom app.box import Box\nfrom app.good import more\nfrom app.weak import less\n\n\n'
        'def test_more() -> None:\n    assert more(1) == 2\n\n\ndef test_less() -> None:\n    less(1)\n'
        '    start(1)\n    Box().size(1)\n',
    )

    assert main([file]) == code
    assert says in capsys.readouterr().out.splitlines()


def test_only_the_tests_of_the_real_model_checks_are_left_out_of_the_planted_bugs() -> None:
    """They go through nearly all of marcel-agent, slowly, but test the checks and not the product (MAR-303).
    The tool says nothing about a file that is not there, so one that is renamed would come back unnoticed."""
    settings = tomllib.loads((OURS / 'pyproject.toml').read_text())['tool']
    left_out = 'tests/pair/test_evals_with_the_made_up_family.py'

    assert settings['mutmut']['pytest_add_cli_args_test_selection'] == [f'--ignore={left_out}']
    assert (OURS / left_out).is_file()
    assert left_out not in str(settings['pytest']), 'make check still runs it'


@pytest.mark.parametrize('selection', ['', 'pytest_add_cli_args_test_selection = ["--ignore=tests/test_slow.py"]\n'])
def test_the_real_tool_leaves_out_a_test_file_named_in_its_settings(
    package: Path, capsys: pytest.CaptureFixture[str], selection: str
) -> None:
    write(
        package / 'pyproject.toml',
        SETTINGS.format('"app"') + selection + '[tool.pytest.ini_options]\ntestpaths = ["tests"]\npythonpath = ["."]\n',
    )
    write(package / 'app/__init__.py')
    write(package / 'app/good.py', 'def more(n: int) -> int:\n    return n + 1\n')
    write(package / 'tests/test_app.py', 'from app.good import more\n\n\ndef test_runs() -> None:\n    more(1)\n')
    write(
        package / 'tests/test_slow.py',
        'from app.good import more\n\n\ndef test_more() -> None:\n    assert more(1) == 2\n',
    )

    # Only the file that is left out would notice the bugs.
    assert main(['app/good.py']) == (1 if selection else 0)
    caught = 0 if selection else 2
    assert f'{caught} of 2 planted bugs caught or exempt.' in capsys.readouterr().out.splitlines()
