"""The test Marcel (ENV-1a): its setup shares nothing with the live one, and its commands touch only its own."""

import re
import stat
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from factory import marcel_test
from factory.marcel_test import MEMBERS, main
from marcel_agent.config import ConnectionService, Settings
from marcel_agent.family import FamilyFile

# Searched for, not counted: mutation testing runs the tests from a copy one folder deeper.
REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
SETUP = REPO / 'src/agent/factory/marcel-test'
HOME = '/home/someone'


def compose(file: Path) -> dict[str, Any]:
    return yaml.safe_load(file.read_text())


LIVE = compose(REPO / 'docker-compose.yml')
TEST = compose(SETUP / 'compose.yml')


def names(setup: dict[str, Any]) -> set[str]:
    """Every name Docker knows the setup by: the project, its services and their containers."""
    services = setup['services']
    return {setup['name'], *services, *(service['container_name'] for service in services.values())}


def ports(setup: dict[str, Any]) -> list[str]:
    return [port for service in setup['services'].values() for port in service.get('ports', [])]


def folders(setup: dict[str, Any]) -> set[str]:
    """The folders on the server the setup uses, as they are when nothing is set in the shell."""
    mounts = [mount for service in setup['services'].values() for mount in service.get('volumes', [])]
    sources = [mount['source'] if isinstance(mount, dict) else mount.rpartition(':')[0] for mount in mounts]
    return {re.sub(r'\$\{MARCEL_\w+:-(.*)\}$', r'\1', source).replace('${HOME}', HOME) for source in sources}


def settings_files(setup: dict[str, Any], beside: Path) -> set[Path]:
    files = [file for service in setup['services'].values() for file in service.get('env_file', [])]
    return {(beside / file['path'].replace('${HOME}', HOME)).resolve() for file in files}


def test_the_test_marcel_has_names_of_its_own() -> None:
    assert TEST['name'] == 'marcel-test'
    assert {service['container_name'] for service in TEST['services'].values()} == {'marcel-test', 'marcel-test-family'}
    assert names(LIVE) == {'marcel', 'marcel-agent'}
    assert not names(TEST) & names(LIVE)


def test_the_test_marcel_listens_on_a_port_of_its_own_on_the_server_only() -> None:
    assert ports(LIVE) == ['127.0.0.1:7420:7420']
    assert ports(TEST) == ['127.0.0.1:7421:7420']


def test_the_test_marcel_keeps_its_data_and_backups_in_folders_of_its_own() -> None:
    assert folders(LIVE) == {f'{HOME}/.marcel', f'{HOME}/marcel-backups'}
    assert folders(TEST) == {f'{HOME}/.marcel-test', f'{HOME}/marcel-test-backups'}
    # Written out, with nothing the shell can change but HOME: the live folders cannot end up here by a setting.
    assert set(re.findall(r'\$\{(\w+)', (SETUP / 'compose.yml').read_text())) == {'HOME'}


def test_the_test_marcel_reads_settings_files_of_its_own() -> None:
    live, test = settings_files(LIVE, REPO), settings_files(TEST, SETUP)

    assert live == {REPO / '.env', REPO / '.env.local'}
    # Both sides resolved: on macOS /home is /System/Volumes/Data/home.
    assert test == {SETUP / 'settings.env', marcel_test.settings_file(Path(HOME)).resolve()}
    # The made-up family gets neither: it has no use for the model's key.
    assert 'env_file' not in TEST['services']['made-up-family']


def test_the_made_up_family_is_its_only_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    # `environment` wins over both settings files, so a private file copied from the live Marcel's changes nothing.
    fixed = TEST['services']['marcel-test']['environment']
    assert fixed.keys() == {'MARCEL_CONNECTIONS_URL', 'MARCEL_CONNECTIONS_SERVICE'}
    for name, value in fixed.items():
        monkeypatch.setenv(name, value)

    assert Settings().connection_service() == ConnectionService('http://made-up-family:7430/mcp', 'made-up-family')


def test_the_setup_says_nothing_else() -> None:
    """What could bring in something of the live one under another word (extends, include, networks,
    extra_hosts, image, a build's tags) is refused by naming what may be there."""
    marcel, family = TEST['services']['marcel-test'], TEST['services']['made-up-family']

    assert set(TEST) == {'name', 'services'}
    assert set(TEST['services']) == {'marcel-test', 'made-up-family'}
    both = {'container_name', 'build', 'restart', 'healthcheck'}
    assert set(marcel) == both | {'ports', 'env_file', 'environment', 'volumes'}
    assert set(family) == both | {'depends_on', 'command'}
    assert marcel['build'] == '../..'
    assert family['build'] == {'context': '../../../kit', 'dockerfile': 'made_up_family/Dockerfile'}


def test_the_folders_and_files_are_each_in_their_place() -> None:
    marcel = TEST['services']['marcel-test']

    assert [(mount['source'], mount['target']) for mount in marcel['volumes']] == [
        ('${HOME}/.marcel-test', '/data'),
        ('${HOME}/marcel-test-backups', '/backup'),
    ]
    # The last one wins.
    assert [file['path'] for file in marcel['env_file']] == [
        'settings.env',
        '${HOME}/.config/marcel-test/env.local',
    ]


def test_the_committed_settings_hold_no_secret_and_nothing_of_the_live_one() -> None:
    lines = (SETUP / 'settings.env').read_text().splitlines()

    assert dict(line.split('=', 1) for line in lines if line and not line.startswith('#')) == {
        'ANTHROPIC_API_KEY': '',
        'MARCEL_PUBLIC_URL': 'http://127.0.0.1:7421',
        'MARCEL_TIMEZONE': 'Europe/Brussels',
    }


def test_the_members_are_the_made_up_ones() -> None:
    world = (REPO / 'src/kit/made_up_family/world.py').read_text()
    known = re.search(r'^NAMES = (\{.*\})$', world, re.MULTILINE)

    assert known is not None
    assert {member.id: member.name for member in MEMBERS} == yaml.safe_load(known[1])
    assert [member.role for member in MEMBERS] == ['owner', 'parent', 'member']


@pytest.fixture(autouse=True)
def _never_the_real_home_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real test Marcel may live in the home folder of whoever runs this. A planted bug that looks
    there instead of in the folder a test gives must find a stand-in."""
    monkeypatch.setenv('HOME', str(tmp_path / 'own-home'))


class Docker:
    """Stands in for the docker program: notes each command, and adds the member it is asked to add."""

    def __init__(self, home: Path, fails_at: str = '') -> None:
        self.home = home
        self.fails_at = fails_at
        self.asked: list[str] = []

    def __call__(self, command: Sequence[str]) -> int:
        assert command[:6] == ('docker', 'compose', '-p', 'marcel-test', '-f', str(marcel_test.SETUP / 'compose.yml'))
        rest = command[6:]
        self.asked.append(' '.join(rest))
        if self.fails_at and self.fails_at in rest:
            return 3
        if 'add' in rest:
            name, _, member_id = rest[rest.index('add') + 1 :][:3]
            family = FamilyFile(self.home / '.marcel-test/family.json')
            family.add(name=name, member_id=member_id, daily_budget_usd=Decimal(rest[-1]))
        return 0


ADD = 'run --rm -T --no-deps marcel-test /app/.venv/bin/python -m marcel_agent.members add'
ADDED = [
    f'{ADD} Ann De Smet --id ann --role owner --daily-budget 2',
    f'{ADD} Pieter Claes --id pieter --role parent --daily-budget 2',
    f'{ADD} Noor Claes --id noor --role member --daily-budget 2',
]
UP = 'up -d --wait'


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home folder with the private settings in it, and a setup folder."""
    monkeypatch.setattr(marcel_test, 'SETUP', tmp_path / 'setup')
    home = tmp_path / 'home'
    marcel_test.settings_file(home).parent.mkdir(parents=True)
    marcel_test.settings_file(home).touch()
    return home


def made_in(home: Path) -> list[str]:
    """What stands in the home folder beside the settings the owner made."""
    return sorted(folder.name for folder in home.iterdir() if folder.name != '.config')


def test_the_first_start_makes_the_folders_and_the_members(home: Path) -> None:
    docker = Docker(home)

    assert main(['start'], home=home, run=docker) == 0

    assert docker.asked == [*ADDED, UP]
    assert made_in(home) == ['.marcel-test', 'marcel-test-backups']
    assert {stat.S_IMODE((home / folder).stat().st_mode) for folder in made_in(home)} == {0o700}


def test_left_out_the_home_folder_is_the_one_of_whoever_starts_it(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('HOME', str(home))

    assert main(['start'], run=Docker(home)) == 0
    assert made_in(home) == ['.marcel-test', 'marcel-test-backups']


def test_who_is_there_already_is_read_from_the_file_marcel_agent_keeps(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The exact path, not whether something is found there: a Mac's disk takes FAMILY.JSON for family.json."""
    read: list[Path] = []

    def family_file(path: Path) -> FamilyFile:
        read.append(path)
        return FamilyFile(path)

    monkeypatch.setattr(marcel_test, 'FamilyFile', family_file)

    assert main(['start'], home=home, run=Docker(home)) == 0
    assert read == [home / '.marcel-test' / 'family.json']


def test_a_later_start_adds_nobody_twice(home: Path) -> None:
    main(['start'], home=home, run=Docker(home))
    docker = Docker(home)

    assert main(['start'], home=home, run=docker) == 0
    assert docker.asked == [UP]


def test_a_member_without_a_daily_limit_gets_one_and_another_limit_stays(home: Path) -> None:
    main(['start'], home=home, run=Docker(home))
    family = FamilyFile(home / '.marcel-test/family.json')
    family.change('ann', no_daily_limit=True)
    family.change('noor', daily_budget_usd=Decimal(0))
    docker = Docker(home)

    assert main(['start'], home=home, run=docker) == 0
    assert docker.asked == [f'{ADD.removesuffix("add")}change ann --daily-budget 2', UP]


def test_a_first_start_that_stopped_halfway_is_finished_by_the_next(home: Path) -> None:
    assert main(['start'], home=home, run=Docker(home, fails_at='pieter')) == 3
    docker = Docker(home)

    assert main(['start'], home=home, run=docker) == 0
    assert docker.asked == [*ADDED[1:], UP]


def test_an_update_builds_the_code_of_this_folder_before_it_starts(home: Path) -> None:
    main(['start'], home=home, run=Docker(home))
    docker = Docker(home)

    assert main(['update'], home=home, run=docker) == 0
    assert docker.asked == ['build', f'{UP} --force-recreate']


def test_an_update_that_does_not_build_leaves_what_runs_alone(home: Path) -> None:
    docker = Docker(home, fails_at='build')

    assert main(['update'], home=home, run=docker) == 3
    assert docker.asked == ['build']


def test_stop_takes_the_containers_away_and_keeps_the_folders(home: Path) -> None:
    main(['start'], home=home, run=Docker(home))
    docker = Docker(home)

    assert main(['stop'], home=home, run=docker) == 0
    assert docker.asked == ['down']
    assert (home / '.marcel-test/family.json').exists()


@pytest.mark.parametrize('action', ['start', 'update'])
def test_without_private_settings_it_says_what_to_make_and_does_nothing(home: Path, action: str) -> None:
    settings = marcel_test.settings_file(home)
    settings.unlink()
    docker = Docker(home)

    with pytest.raises(SystemExit) as stopped:
        main([action], home=home, run=docker)

    assert stopped.value.code == (
        f"{settings} is missing. Make it, readable by you only, with the test Marcel's own ANTHROPIC_API_KEY in it."
    )
    assert docker.asked == []
    assert made_in(home) == []


def test_stop_needs_no_private_settings_of_its_own_making(home: Path) -> None:
    marcel_test.settings_file(home).unlink()

    assert main(['stop'], home=home, run=Docker(home)) == 0


def test_an_unknown_command_is_refused(home: Path) -> None:
    docker = Docker(home)

    with pytest.raises(SystemExit):
        main(['restart'], home=home, run=docker)

    assert docker.asked == []


def test_a_command_gives_its_exit_code() -> None:
    assert marcel_test.run_command(['sh', '-c', 'exit 7']) == 7
    assert marcel_test.run_command(['true']) == 0


def test_the_real_setup_folder_is_the_one_beside_the_command() -> None:
    assert Path(marcel_test.__file__).with_name('marcel-test') == marcel_test.SETUP


@pytest.mark.parametrize('action', ['start', 'update', 'stop'])
def test_each_has_one_command_in_the_makefile_and_the_guide(action: str) -> None:
    makefile = (REPO / 'Makefile').read_text()

    # The whole rule: nothing before its one command, and nothing after it.
    rule = re.findall(rf'^test-marcel-{action}:(.*?) +##.*\n((?:\t.*\n)+)', makefile, re.MULTILINE)
    assert rule == [('', f'\tcd $(AGENT) && uv run python -m factory.marcel_test {action}\n')]
    assert f'make test-marcel-{action}' in (REPO / 'docs/running-on-a-home-server.md').read_text()
