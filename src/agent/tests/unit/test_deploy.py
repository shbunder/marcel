"""`make deploy-dev`, `make deploy-prod` and `make rollback` (OPS-6): real git in throwaway folders, with a
stand-in for docker. No test starts, stops or asks the real docker, which runs the family's live Marcel."""

import fcntl
import http.server
import json
import os
import re
import stat
import subprocess
import threading
from collections.abc import Generator
from decimal import Decimal
from pathlib import Path

import pytest

from factory import deploy_dev, deploy_prod, deploying, marcel_test
from factory.deploying import DeployError, health, one_at_a_time, run
from factory.prove import PROVEN, _write_proven, all_proven, proofs_file, remember, repository_of
from factory.prove import prove as run_prove
from marcel_agent.config import Settings
from marcel_agent.family import FamilyFile
from tests.support.stand_in_docker import StandInDocker

REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
COMPOSE = """
name: marcel
services:
  marcel-agent:
    container_name: marcel-agent
    build: src/agent
    ports: ["127.0.0.1:7420:7420"]
"""
CHANGES = 'src/agent/data-changes.md'


def git(folder: Path, *words: str) -> str:
    return subprocess.run(['git', *words], cwd=folder, capture_output=True, text=True, check=True).stdout.strip()


class Repo:
    """A copy of the repository with an origin. The live Marcel is started from this folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder / 'marcel'
        git(folder, 'init', '--bare', '-b', 'main', str(folder / 'origin.git'))
        git(folder, 'clone', str(folder / 'origin.git'), str(self.folder))
        git(self.folder, 'config', 'user.name', 'Test')
        git(self.folder, 'config', 'user.email', 'test@example.com')
        git(self.folder, 'checkout', '-B', 'main')
        (self.folder / '.gitignore').write_text((REPO / '.gitignore').read_text())
        (self.folder / 'docker-compose.yml').write_text(COMPOSE)
        (self.folder / '.env').write_text('export MARCEL_MODEL=one\n')
        git(self.folder, 'add', '.gitignore', 'docker-compose.yml', '.env')
        self.old = self.commit('src/agent/code.py')
        self.first = self.commit(CHANGES, '# Changes\n')

    def commit(self, path: str, text: str = 'more\n') -> str:
        """One more commit, on main and on next."""
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text((file.read_text() if file.exists() else '') + text)
        git(self.folder, 'add', path)
        git(self.folder, 'commit', '-m', f'change {path}')
        git(self.folder, 'push', 'origin', 'HEAD:main', 'HEAD:next')
        return git(self.folder, 'rev-parse', 'HEAD')


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Not the real home folder, not the real docker, and not the session these tests are run in."""
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    monkeypatch.setenv('DOCKER_HOST', f'unix://{tmp_path}/no-docker-here')
    for name in [name for name in os.environ if name.startswith(('GIT_', 'KAIROS_', 'CLAUDE'))]:
        monkeypatch.delenv(name)
    return tmp_path / 'home'


@pytest.fixture
def docker(monkeypatch: pytest.MonkeyPatch) -> StandInDocker:
    docker = StandInDocker()
    monkeypatch.setattr(deploying, 'health', docker.well)
    return docker


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    repo = Repo(tmp_path)
    (repo.folder / 'src/kit/made_up_family').mkdir(parents=True)
    repo.commit('src/kit/made_up_family/Dockerfile')
    # As the Makefile starts them.
    monkeypatch.chdir(repo.folder / 'src/agent')
    return repo


# What both share.


def test_a_command_gives_what_it_printed_and_a_failure_tells_what_it_said() -> None:
    assert run(['sh', '-c', 'echo out; echo err >&2']) == 'out\n'
    assert run(['sh', '-c', 'echo out; echo err >&2'], both=True) == 'out\nerr\n'
    with pytest.raises(DeployError, match=r'(?s)`sh -c .* failed:\nwrong') as failed:
        run(['sh', '-c', 'echo wrong >&2; exit 3'])
    assert not failed.value.retry


def test_a_failure_of_the_network_is_worth_another_try() -> None:
    with pytest.raises(DeployError) as failed:
        run(['sh', '-c', 'echo "dial tcp 1.2.3.4: i/o timeout" >&2; exit 1'])
    assert failed.value.retry


def test_another_project_named_in_the_shell_is_not_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('COMPOSE_PROJECT_NAME', 'marcel')
    monkeypatch.setenv('MARCEL_DATA_FOLDER', '/elsewhere')
    assert run(['sh', '-c', 'echo "$COMPOSE_PROJECT_NAME-$MARCEL_DATA_FOLDER"']) == '-/elsewhere\n'


def test_the_real_docker_is_asked_with_the_words_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / 'docker').write_text('#!/bin/sh\necho "$@"; echo err >&2\n')
    (tmp_path / 'docker').chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:{os.environ["PATH"]}')
    assert deploying.run_docker(['version']) == 'version\n'
    assert deploying.run_docker(['logs', 'x']) == 'logs x\nerr\n'


@pytest.fixture
def answering() -> Generator[tuple[str, list[bytes]]]:
    """A server that gives the answers in the list, one for each request."""
    answers: list[bytes] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200 if self.path == '/health' else 404)
            self.end_headers()
            self.wfile.write(answers.pop(0))

    with http.server.HTTPServer(('127.0.0.1', 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f'127.0.0.1:{server.server_port}', answers
        server.shutdown()


def test_health_is_what_marcel_says_and_is_asked_again_a_few_times(
    answering: tuple[str, list[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deploying.time, 'sleep', lambda seconds: None)
    address, answers = answering
    answers.extend([b'not yet', b'{"status": "ok"}', b'{"status": "ill"}'])

    assert health(address)
    assert not health(address)
    assert not health('127.0.0.1:1')


def test_a_second_deploy_waits_and_then_asks_to_be_tried_again(home: Path) -> None:
    with one_at_a_time(home):
        pass
    with (home / '.local/state/marcel/deploy.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(DeployError, match='Another deploy is running') as refused, one_at_a_time(home, wait=0.02):
            pass
    assert refused.value.retry


def test_docker_out_of_reach_is_not_taken_for_a_container_that_is_not_there(docker: StandInDocker) -> None:
    assert deploying.inspect(docker, 'container', 'nobody') is None
    docker.refuses['container inspect'] = DeployError('gone', retry=True)
    with pytest.raises(DeployError, match='gone'):
        deploying.inspect(docker, 'container', 'nobody')


# make deploy-dev


@pytest.fixture
def dev(home: Path, repo: Repo, docker: StandInDocker, monkeypatch: pytest.MonkeyPatch) -> StandInDocker:
    """The members are added by a command in a container: here, straight into the file."""

    class Dev(StandInDocker):
        def _inside(self, services, words):
            name, _, member_id = words[words.index('add') + 1 :][:3]
            family = FamilyFile(home / '.marcel-test/family.json')
            family.add(name=name, member_id=member_id, daily_budget_usd=Decimal(words[-1]))
            return ''

    dev = Dev()
    monkeypatch.setattr(deploying, 'health', dev.well)
    return dev


def on_dev(docker: StandInDocker) -> tuple[str, str]:
    return docker.runs('marcel-test'), docker.runs('marcel-test-family')


def test_the_newest_next_goes_on_the_test_marcel(
    repo: Repo, dev: StandInDocker, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit = repo.commit('src/agent/code.py')

    assert deploy_dev.main([], docker=dev) == 0

    assert on_dev(dev) == (commit, commit)
    assert f'The test Marcel runs {commit[:8]}, the newest next' in capsys.readouterr().out
    # The names cannot be taken for those of main's images, marcel-agent and marcel-agent-live.
    assert set(dev.images) == {f'marcel-agent-next:{commit[:8]}', f'marcel-family-next:{commit[:8]}'}
    assert [member.id for member in FamilyFile(home / '.marcel-test/family.json').members()] == [
        'ann',
        'pieter',
        'noor',
    ]
    settings = marcel_test.settings_file(home)
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    assert 'ANTHROPIC_API_KEY=made-up-key\n' in settings.read_text()


def test_every_command_of_the_dev_deploy_names_the_test_marcel_only(repo: Repo, dev: StandInDocker) -> None:
    deploy_dev.main([], docker=dev)

    composed = dev.did('compose')
    assert composed
    assert all(command.startswith('compose -p marcel-test -f ') for command in composed)
    assert dev.did('container inspect') == ['container inspect marcel-test', 'container inspect marcel-test-family']


def test_the_members_are_readied_with_the_new_images_and_not_with_a_build(
    repo: Repo, dev: StandInDocker, home: Path
) -> None:
    deploy_dev.main([], docker=dev)
    added = dev.did(' run ')
    FamilyFile(home / '.marcel-test/family.json').change('ann', no_daily_limit=True)
    repo.commit('src/agent/code.py')
    dev.asked.clear()
    dev._inside = lambda services, words: ''

    assert deploy_dev.main([], docker=dev) == 0

    (limited,) = dev.did(' run ')
    assert limited.endswith('marcel_agent.members change ann --daily-budget 2')
    assert len(added) == 3
    # The second file names the images. Without it compose would build them from this folder.
    assert all(command.count(' -f ') == 2 and 'images.yml' in command for command in [*added, limited])


def test_a_settings_file_that_is_there_is_left_as_it_is(repo: Repo, dev: StandInDocker, home: Path) -> None:
    settings = marcel_test.settings_file(home)
    settings.parent.mkdir(parents=True)
    settings.write_text('ANTHROPIC_API_KEY=its-own\n')

    assert deploy_dev.main([], docker=dev) == 0
    assert settings.read_text() == 'ANTHROPIC_API_KEY=its-own\n'


def test_a_commit_that_is_on_dev_already_changes_nothing(
    repo: Repo, dev: StandInDocker, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy_dev.main([], docker=dev)
    dev.asked.clear()

    assert deploy_dev.main([], docker=dev) == 0

    assert 'already, the newest next. Nothing was changed.' in capsys.readouterr().out
    assert not dev.did('build') + dev.did(' up ')


def test_changed_settings_are_taken_in_although_the_commit_is_on_dev_already(
    repo: Repo, dev: StandInDocker, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy_dev.main([], docker=dev)
    before = on_dev(dev)
    settings = marcel_test.settings_file(home)
    settings.write_text('ANTHROPIC_API_KEY=its-own\n')
    # Docker writes the time to the billionth of a second, and in UTC.
    dev.containers['marcel-test']['Created'] = '2026-12-24T12:00:00.123456789Z'
    os.utime(settings, (1798113601, 1798113601))  # 2026-12-24T12:00:01Z
    dev.asked.clear()

    assert deploy_dev.main([], docker=dev) == 0

    assert len(dev.did(' up ')) == 1
    assert on_dev(dev) == before
    assert not dev.did('build --build-arg')
    assert settings.read_text() == 'ANTHROPIC_API_KEY=its-own\n'
    assert f'{settings} was changed since the test Marcel started, so it is started again.' in capsys.readouterr().out


def test_without_a_settings_file_what_runs_already_is_left_alone(repo: Repo, dev: StandInDocker, home: Path) -> None:
    deploy_dev.main([], docker=dev)
    marcel_test.settings_file(home).unlink()
    dev.asked.clear()

    assert deploy_dev.main([], docker=dev) == 0
    assert not dev.did(' up ')


def test_a_ticket_that_changed_no_code_needs_no_new_image(
    repo: Repo, dev: StandInDocker, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy_dev.main([], docker=dev)
    before = on_dev(dev)
    commit = repo.commit('docs/guide.md')

    assert deploy_dev.main([], docker=dev) == 0

    assert on_dev(dev) == before
    said = capsys.readouterr().out
    assert 'No new image: nothing in src/agent or src/kit changed' in said
    assert commit[:8] in said


@pytest.mark.parametrize('container', ['marcel-test', 'marcel-test-family'])
def test_a_test_marcel_that_is_not_whole_is_started_again(repo: Repo, dev: StandInDocker, container: str) -> None:
    deploy_dev.main([], docker=dev)
    before = on_dev(dev)
    if container == 'marcel-test':
        dev.containers[container]['up'] = False
    else:
        del dev.containers[container]
    dev.asked.clear()

    assert deploy_dev.main([], docker=dev) == 0

    assert on_dev(dev) == before
    assert not dev.did('build --build-arg')  # The images were there.


def test_a_next_that_does_not_start_fails_and_the_version_before_answers_again(
    repo: Repo, dev: StandInDocker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('KAIROS_RESULT', str(tmp_path / 'result'))
    deploy_dev.main([], docker=dev)
    before = on_dev(dev)
    bad = repo.commit('src/agent/code.py')
    dev.does_not_start.add(bad)

    assert deploy_dev.main([], docker=dev) == 1

    assert on_dev(dev) == before
    said = capsys.readouterr().err
    assert f'{bad[:8]} is not on dev. The version before is back, and answers.' in said
    assert f'Its log ends with:\nINFO marcel_agent.main: marcel-agent starts, commit {bad}' in said
    # The cause is the change: the ticket goes back.
    assert not (tmp_path / 'result').exists()


def test_a_log_that_names_another_commit_fails(
    repo: Repo, dev: StandInDocker, capsys: pytest.CaptureFixture[str]
) -> None:
    dev.says_another_commit = True

    assert deploy_dev.main([], docker=dev) == 1

    said = capsys.readouterr().err
    assert 'does not name commit' in said
    assert 'There was no version before, so the test Marcel is stopped.' in said
    assert dev.containers == {}


def test_a_version_before_that_does_not_answer_either_is_said(
    repo: Repo, dev: StandInDocker, capsys: pytest.CaptureFixture[str]
) -> None:
    deploy_dev.main([], docker=dev)
    dev.does_not_start |= {on_dev(dev)[0], repo.commit('src/agent/code.py')}
    dev.refuses['logs'] = DeployError('no log')

    assert deploy_dev.main([], docker=dev) == 1
    said = capsys.readouterr().err
    assert 'was put back, but does not answer either' in said
    assert 'Its log cannot be read: no log' in said


@pytest.mark.parametrize('cause', ['docker', 'github'])
def test_a_cause_outside_the_change_asks_for_another_try(
    repo: Repo, dev: StandInDocker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cause: str
) -> None:
    monkeypatch.setenv('KAIROS_RESULT', str(tmp_path / 'result'))
    if cause == 'docker':
        dev.refuses['version'] = DeployError('no daemon')
    else:
        git(repo.folder, 'remote', 'set-url', 'origin', str(tmp_path / 'nowhere.git'))

    assert deploy_dev.main([], docker=dev) == 1
    assert (tmp_path / 'result').read_text() == 'retry'
    assert dev.containers == {}


# make deploy-prod and make rollback


def another_copy(folder: Path, origin: str = 'origin.git') -> Path:
    """Another copy of a repository on this computer, as the one Kairos lands and proves in. Gives its git folder."""
    copy = folder / f'kairos-{origin}'
    if not (folder / origin).exists():
        git(folder, 'init', '--bare', '-b', 'main', str(folder / origin))
    git(folder, 'clone', '-q', str(folder / origin), str(copy))
    return copy / '.git'


class Family:
    """The live Marcel of a family, first with an image built by hand, as it was before OPS-6."""

    def __init__(self, repo: Repo, docker: StandInDocker) -> None:
        self.repo, self.docker = repo, docker
        image = docker.add_image('marcel-marcel-agent:latest', repo.old, labelled=False)
        live = docker.container(image, repo.old, '127.0.0.1:7420:7420', folder=str(repo.folder))
        live['Config']['Env'] = ['PATH=/bin', f'MARCEL_COMMIT={repo.old}', 'ANTHROPIC_API_KEY=a $key', 'OLD=1']
        docker.containers['marcel-agent'] = live
        self.kairos = another_copy(repo.folder.parent)

    def built(self, commit: str) -> str:
        """As `make promote` leaves it: on main, and with an image."""
        self.docker.add_image(f'marcel-agent:{commit[:8]}', commit)
        self.docker.images['marcel-agent:main'] = self.docker.images[f'marcel-agent:{commit[:8]}']
        return commit

    def proven(self, commit: str) -> str:
        """As `make prove` and `make promote` leave it: proven in the copy Kairos proves in, not in the folder the
        live Marcel is started from, on main, and with an image."""
        _write_proven(self.kairos, commit, [])
        return self.built(commit)

    def new(self, path: str = 'src/agent/code.py', text: str = 'more\n') -> str:
        return self.proven(self.repo.commit(path, text))

    def deploy(self, *words: str) -> int:
        return deploy_prod.main(['deploy', *words], docker=self.docker)

    def rollback(self, *words: str) -> int:
        return deploy_prod.main(['rollback', *words], docker=self.docker)

    @property
    def live(self) -> str:
        return self.docker.runs('marcel-agent')

    @property
    def override(self) -> str:
        return (self.repo.folder / 'docker-compose.override.yml').read_text()


@pytest.fixture
def family(repo: Repo, docker: StandInDocker) -> Family:
    return Family(repo, docker)


def test_a_proven_commit_of_main_goes_live_without_a_build(family: Family, capsys: pytest.CaptureFixture[str]) -> None:
    commit = family.new()

    assert family.deploy() == 0

    assert family.live == commit
    assert not family.docker.did('build --build-arg')
    said = capsys.readouterr().out
    copy = r'/home/ann/marcel-backups/before-deploy/\d{4}-\d\d-\d\dT\d{6}-' + commit[:8] + '/2026-12-24'
    assert re.search(f'Copied the data and checked the copy: {copy}, 2 members', said)
    assert f'The live Marcel runs {commit[:8]}: it answers' in said


def test_the_data_is_copied_before_anything_of_the_live_marcel_changes(family: Family) -> None:
    family.new()
    family.docker.refuses['marcel_agent.backup'] = DeployError('the copy failed its integrity check')

    assert family.deploy() == 1
    assert family.live == family.repo.old
    assert not family.docker.did(' up ')
    assert not (family.repo.folder / 'docker-compose.override.yml').exists()


@pytest.mark.parametrize('nothing', ['copies', 'members'])
def test_a_copy_without_a_family_in_it_stops_the_deploy(
    family: Family, capsys: pytest.CaptureFixture[str], nothing: str
) -> None:
    family.new()
    setattr(family.docker, nothing, 'Nobody yet. Add the first member: python -m marcel_agent.members add "<name>"\n')

    assert family.deploy() == 1
    assert 'The copy of the data has no family in it' in capsys.readouterr().err
    assert family.live == family.repo.old


def test_settings_the_new_version_refuses_stop_the_deploy_beforehand(family: Family) -> None:
    family.new()
    family.docker.refuses['connection_service()'] = DeployError('MARCEL_CONNECTIONS is gone')

    assert family.deploy() == 1
    assert not family.docker.did(' up ') + family.docker.did('marcel_agent.backup')


def test_the_check_of_the_settings_is_one_marcel_agent_knows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'harry')
    exec(deploy_prod._SETTINGS_ARE_RIGHT, {})
    assert Settings().connection_service().service == 'harry'


def test_the_folder_keeps_every_docker_compose_command_on_the_version_that_is_live(family: Family) -> None:
    commit = family.new('.env', 'export MARCEL_NEW=2\n')
    family.deploy()

    assert f'image: marcel-agent-live:{commit[:8]}\n    build: !reset null' in family.override
    # The settings that came with that version, and then the owner's own, which win.
    assert f'path: .marcel-live/{commit[:8]}.env\n      - path: .env.local' in family.override
    kept = family.repo.folder / f'.marcel-live/{commit[:8]}.env'
    assert kept.read_text() == 'export MARCEL_MODEL=one\nexport MARCEL_NEW=2\n'
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert git(family.repo.folder, 'status', '--porcelain') == ''


def test_what_is_live_already_is_left_alone(family: Family, capsys: pytest.CaptureFixture[str]) -> None:
    family.new()
    family.deploy()
    family.docker.asked.clear()

    assert family.deploy() == 0
    assert 'already, and answers. Nothing was changed.' in capsys.readouterr().out
    assert not family.docker.did(' up ') + family.docker.did(' run ')


def test_what_is_live_but_does_not_answer_is_started_again(family: Family) -> None:
    commit = family.new()
    family.deploy()
    family.docker.containers['marcel-agent']['up'] = False

    assert family.deploy() == 0
    assert family.live == commit


def test_a_main_with_only_words_changed_has_the_image_of_the_same_code(family: Family) -> None:
    code = family.new()
    words = family.repo.commit('docs/guide.md')
    _write_proven(family.kairos, words, [])

    assert family.deploy() == 0
    assert family.live == code
    assert f'marcel-agent-live:{words[:8]}' in family.override


@pytest.mark.parametrize(
    ('why', 'says'),
    [
        ('unproven', 'did not pass `make prove`'),
        ('not on main', 'is not on main. Only what is on main goes live.'),
        ('unknown', 'Git knows no commit 1234abcd'),
        ('an option', 'Git knows no commit --all'),
        ('no image', 'There is no image of'),
        ('too old', 'is from before `make deploy-prod`'),
    ],
)
def test_any_other_commit_is_refused(family: Family, capsys: pytest.CaptureFixture[str], why: str, says: str) -> None:
    family.new()
    folder = family.repo.folder
    words: tuple[str, ...] = ()
    match why:
        case 'unproven':
            family.repo.commit('src/agent/code.py')
        case 'not on main':
            git(folder, 'commit', '--allow-empty', '-m', 'only here')
            words = (family.proven(git(folder, 'rev-parse', 'HEAD')),)
        case 'unknown':
            words = ('1234abcd',)
        case 'an option':
            words = ('--', '--all')
        case 'no image':
            _write_proven(family.kairos, family.repo.commit('src/agent/code.py'), [])
        case _:
            words = (family.proven(family.repo.old),)

    assert family.deploy(*words) == 1
    assert says in capsys.readouterr().err
    assert family.live == family.repo.old
    assert not family.docker.did(' up ')


def test_an_earlier_proven_commit_can_go_live_too(family: Family) -> None:
    earlier = family.new()
    family.new()

    assert family.deploy(earlier[:8]) == 0
    assert family.live == earlier


@pytest.mark.parametrize('proof', ['by make prove', 'as before MAR-337'])
def test_a_commit_proven_in_another_copy_on_this_computer_goes_live(family: Family, proof: str) -> None:
    commit = family.built(family.repo.commit('src/agent/code.py'))
    assert family.deploy() == 1
    if proof == 'by make prove':
        _write_proven(family.kairos, commit, [])
    else:
        # Written in that copy's own git folder only, as `make prove` did before MAR-337. Any later run of
        # `make prove` there, also one with nothing to prove, makes it count.
        record = {'commit': commit, 'proved': 'x', 'planted_in': [], 'earlier': []}
        (family.kairos / PROVEN).write_text(json.dumps(record))
        assert family.deploy() == 1
        assert run_prove(family.kairos.parent) == 0

    assert family.deploy() == 0
    assert family.live == commit
    assert not (family.repo.folder / '.git' / PROVEN).exists()


@pytest.mark.parametrize('why', ['never proven', 'another repository', 'unreadable', 'not a record'])
def test_a_commit_not_proven_for_this_repository_on_this_computer_is_refused(
    family: Family, tmp_path: Path, capsys: pytest.CaptureFixture[str], why: str
) -> None:
    family.new()
    commit = family.built(family.repo.commit('src/agent/code.py'))
    says = 'did not pass `make prove` for this repository on this computer'
    match why:
        case 'another repository':
            _write_proven(another_copy(tmp_path, 'other.git'), commit, [])
        case 'unreadable':
            _write_proven(family.kairos, commit, [])
            proofs_file().write_text('{not json')
            says = 'cannot be read'
        case 'not a record':
            _write_proven(family.kairos, commit, [])
            proofs_file().write_text('[]')
            says = 'is not one'

    assert family.deploy(commit[:8]) == 1
    assert says in capsys.readouterr().err
    assert family.live == family.repo.old
    assert not family.docker.did(' up ')


def test_a_record_that_cannot_be_read_is_not_written_over_and_nothing_is_proven(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    proofs_file().write_text('{not json')

    assert run_prove(family.kairos.parent) == 1
    assert 'cannot be read' in capsys.readouterr().out
    assert proofs_file().read_text() == '{not json'


@pytest.mark.parametrize(
    ('address', 'name'),
    [
        ('git@github.com:Ann/Marcel.git', 'github.com/ann/marcel'),
        ('https://ann:token@github.com/ann/marcel.git', 'github.com/ann/marcel'),
        ('https://github.com/ann/marcel/', 'github.com/ann/marcel'),
        ('ssh://git@github.com/ann/marcel', 'github.com/ann/marcel'),
        ('/srv/git/marcel.git', '/srv/git/marcel'),
    ],
)
def test_a_repository_is_named_by_its_origin_however_it_is_reached(tmp_path: Path, address: str, name: str) -> None:
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'remote', 'add', 'origin', address)
    assert repository_of(tmp_path / '.git') == name


def test_a_copy_without_an_origin_is_a_repository_of_its_own(tmp_path: Path) -> None:
    git(tmp_path, 'init', '-q')
    assert repository_of(tmp_path / '.git') == str((tmp_path / '.git').resolve())


def test_the_record_of_proofs_is_in_the_home_folder_unless_named(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.delenv('MARCEL_PROOFS')
    monkeypatch.delenv('XDG_STATE_HOME', raising=False)
    assert proofs_file() == home / '.local/state/marcel/proofs.json'
    monkeypatch.setenv('XDG_STATE_HOME', '/state')
    assert proofs_file() == Path('/state/marcel/proofs.json')


def test_a_version_that_does_not_start_goes_back_by_itself(family: Family, capsys: pytest.CaptureFixture[str]) -> None:
    bad = family.new()
    family.docker.does_not_start.add(bad)

    assert family.deploy() == 1

    assert family.live == family.repo.old
    said = capsys.readouterr().err
    assert f'{bad[:8]} did not start.' in said
    assert 'is back, and answers. The data was not changed back.' in said
    # On the settings it had, for they may be others in the folder by now, but without what its image brings.
    by_hand = next((family.repo.folder / '.marcel-live').glob('by-hand-*.env'))
    assert by_hand.read_text() == 'ANTHROPIC_API_KEY=a $key\nOLD=1\n'
    assert f'path: .marcel-live/{by_hand.name}\n        format: raw\n' in family.override


@pytest.mark.parametrize('members', ['ann: Ann, owner, no daily limit\n', ''])
def test_a_version_that_does_not_read_the_whole_family_goes_back(
    family: Family, capsys: pytest.CaptureFixture[str], members: str
) -> None:
    family.docker.members_of[family.new()] = members

    assert family.deploy() == 1
    assert 'does not read the same members in family.json' in capsys.readouterr().err
    assert family.live == family.repo.old


def test_a_version_before_that_does_not_come_back_is_said(family: Family, capsys: pytest.CaptureFixture[str]) -> None:
    family.docker.does_not_start |= {family.new(), family.repo.old}

    assert family.deploy() == 1
    assert 'was put back, but does not answer either' in capsys.readouterr().err


def test_rollback_goes_back_one_and_no_further(family: Family, capsys: pytest.CaptureFixture[str]) -> None:
    first, second = family.new(), family.new()
    family.deploy(first)
    family.deploy(second)

    assert family.rollback() == 0
    assert family.live == first
    assert f'back on {first[:8]}, and answers. The data was not changed back.' in capsys.readouterr().out
    assert family.rollback() == 1
    assert 'no version before this one' in capsys.readouterr().err
    assert family.live == first


def test_the_first_time_rollback_goes_back_to_the_image_built_by_hand(family: Family) -> None:
    family.new()
    family.deploy()

    assert family.rollback() == 0
    assert family.live == family.repo.old


def test_only_what_is_live_and_the_one_before_it_keep_their_names(family: Family) -> None:
    commits = [family.new() for _ in range(3)]
    for commit in commits:
        family.deploy(commit)

    names = {commit[:8] for commit in commits[1:]}
    assert {name for name in family.docker.images if name.startswith('marcel-agent-live')} == {
        f'marcel-agent-live:{name}' for name in names
    }
    assert {file.stem for file in (family.repo.folder / '.marcel-live').glob('*.env')} == names


LINE = '- MAR-1: the notes moved. To go back, put the copy back.\n'


def test_a_change_to_the_data_is_said_and_never_gone_back_over_by_itself(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    good = family.new()
    family.deploy()
    changed = family.new(CHANGES, LINE)
    family.docker.does_not_start.add(changed)

    assert family.deploy() == 1

    out, err = capsys.readouterr()
    assert 'This version changes how data is stored. MAR-1: the notes moved.' in out
    assert 'going back is yours to decide' in err
    assert re.search(f'The copy from before it: .*-{changed[:8]}/', err)
    assert 'make rollback DESPITE_DATA_CHANGE=yes' in err
    assert f'marcel-agent-live:{changed[:8]}' in family.override

    assert family.rollback() == 1
    said = capsys.readouterr().err
    assert 'MAR-1: the notes moved.' in said
    assert re.search(f'The copy from before .*-{changed[:8]}/', said)
    assert family.rollback('--despite-data-change') == 0
    assert family.live == good


def test_a_repair_over_a_version_that_never_answered_keeps_the_last_good_one_to_go_back_to(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    good = family.new()
    family.deploy()
    changed = family.new(CHANGES, LINE)
    family.docker.does_not_start.add(changed)
    family.deploy()
    repair = family.new()

    assert family.deploy() == 0
    assert family.live == repair
    capsys.readouterr()
    # The copy named is the one from before the data changed, not the one made of the changed data.
    assert family.rollback() == 1
    assert re.search(f'The copy from before .*-{changed[:8]}/', capsys.readouterr().err)
    assert family.rollback('--despite-data-change') == 0
    assert family.live == good


def test_an_earlier_commit_over_a_change_to_the_data_needs_the_owners_word(family: Family) -> None:
    earlier = family.new()
    changed = family.new(CHANGES, LINE)
    family.deploy()

    assert family.deploy(earlier) == 1
    assert family.live == changed
    assert family.deploy(earlier, '--despite-data-change') == 0
    assert family.live == earlier


@pytest.mark.parametrize('has_it', [True, False])
def test_a_change_from_before_the_file_is_known_by_its_commit(
    family: Family, capsys: pytest.CaptureFixture[str], has_it: bool
) -> None:
    """The image built by hand can have the change without the line that tells of it."""
    came = family.repo.old if has_it else family.repo.first
    family.new(CHANGES, f'- MAR-2 (commit {came[:8]}): moved.\n')

    assert family.deploy() == 0
    assert ('MAR-2' in capsys.readouterr().out) is not has_it


def test_an_image_that_does_not_say_its_commit_can_be_moved_from(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    image = family.docker.add_image('marcel-marcel-agent:latest', '', labelled=False)
    family.docker.containers['marcel-agent']['Image'] = image
    family.new(CHANGES, f'- MAR-2 (commit {family.repo.old[:8]}): moved.\n')

    assert family.deploy() == 0
    assert 'MAR-2' in capsys.readouterr().out
    assert family.rollback('--despite-data-change') == 0


@pytest.mark.parametrize('ran', ['before', 'new', 'by hand'])
def test_what_really_runs_wins_over_what_was_written_down(family: Family, ran: str) -> None:
    """A deploy broken off halfway has written the new version down, and the one before may still run."""
    first, second = family.new(), family.new()
    family.deploy(first)
    running = family.docker.containers['marcel-agent']
    family.deploy(second)
    if ran == 'before':
        family.docker.containers['marcel-agent'] = running
    elif ran == 'by hand':
        image = family.docker.add_image('marcel-marcel-agent:latest', family.repo.old)
        family.docker.containers['marcel-agent']['Image'] = image

    third = family.new()
    assert family.deploy() == 0
    assert family.live == third
    assert family.rollback() == 0
    assert family.live == {'before': first, 'new': second, 'by hand': family.repo.old}[ran]


def test_the_deploy_runs_only_where_the_live_marcel_is_started_from(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    family.new()
    family.docker.containers['marcel-agent']['Config']['Labels'] = {
        'com.docker.compose.project.working_dir': '/home/ann/marcel'
    }

    assert family.deploy() == 1
    assert 'is started from /home/ann/marcel, not from this folder' in capsys.readouterr().err
    assert family.rollback() == 1
    assert not family.docker.did(' up ')


def test_without_a_live_marcel_there_is_nothing_to_deploy_over(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    family.new()
    family.docker.containers.clear()

    assert family.deploy() == 1
    assert 'There is no live Marcel here yet' in capsys.readouterr().err


def test_the_deploy_never_moves_the_family_to_another_data_folder(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    family.new()
    family.docker.volumes = {**family.docker.volumes, '/data': '/elsewhere'}

    assert family.deploy() == 1
    assert 'set them here too' in capsys.readouterr().err
    assert not family.docker.did(' run ') + family.docker.did(' up ')


def test_a_folder_with_another_compose_file_has_to_be_brought_up_to_date(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    family.new()
    (family.repo.folder / 'docker-compose.yml').write_text(COMPOSE + '# mine\n')

    assert family.deploy() == 1
    assert 'Run `git pull` in this folder first.' in capsys.readouterr().err


def test_an_override_file_of_the_owners_own_is_not_written_over(
    family: Family, capsys: pytest.CaptureFixture[str]
) -> None:
    family.new()
    (family.repo.folder / 'docker-compose.override.yml').write_text('mine')

    assert family.deploy() == 1
    assert 'Move it.' in capsys.readouterr().err
    assert family.override == 'mine'


@pytest.mark.parametrize('sign', ['CLAUDECODE', 'KAIROS_KEY', 'KAIROS_RESULT'])
@pytest.mark.parametrize('action', ['deploy', 'rollback'])
def test_no_session_and_no_step_of_the_flow_changes_the_live_marcel(
    family: Family, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sign: str, action: str
) -> None:
    family.new()
    monkeypatch.setenv(sign, str(tmp_path / 'x'))

    assert deploy_prod.main([action], docker=family.docker) == 1
    assert family.docker.asked == []


# What is around them.


def test_every_commit_that_was_ever_proven_is_kept(tmp_path: Path) -> None:
    assert all_proven(tmp_path) == []
    (tmp_path / 'marcel-proven.json').write_text(json.dumps({'commit': 'a', 'proved': 'x', 'planted_in': []}))
    _write_proven(tmp_path, 'b', [])
    _write_proven(tmp_path, 'c', [])
    assert all_proven(tmp_path) == ['c', 'b', 'a']


def test_the_record_of_the_computer_keeps_each_proof_and_each_copy_once(tmp_path: Path) -> None:
    kairos = another_copy(tmp_path)
    (kairos / PROVEN).write_text(json.dumps({'commit': 'a', 'earlier': ['z']}))
    remember(kairos)
    _write_proven(kairos, 'b', [])
    _write_proven(kairos, 'c', [])
    remember(kairos)
    live = tmp_path / 'live'
    git(tmp_path, 'clone', '-q', str(tmp_path / 'origin.git'), str(live))

    assert all_proven(live / '.git') == ['c', 'b', 'a', 'z']
    record = json.loads(proofs_file().read_text())
    assert record == {
        'repositories': {repository_of(kairos): {'commits': ['c', 'b', 'a', 'z'], 'copies': [str(kairos)]}}
    }
    assert [file.name for file in proofs_file().parent.iterdir()] == [proofs_file().name]


def test_the_changes_to_the_data_are_one_line_each() -> None:
    lines = [line for line in (REPO / CHANGES).read_text().splitlines() if line.startswith('- ')]
    assert lines
    assert all(re.match(r'- [A-Z]+-\w+( \(commit [0-9a-f]{8}\))?: ', line) for line in lines)


@pytest.mark.parametrize(
    ('target', 'command'),
    [
        ('deploy-dev', 'factory.deploy_dev'),
        ('deploy-prod', 'factory.deploy_prod deploy $(COMMIT) $(DESPITE)'),
        ('rollback', 'factory.deploy_prod rollback $(DESPITE)'),
    ],
)
def test_each_has_one_command_in_the_makefile_and_the_guide(target: str, command: str) -> None:
    makefile = (REPO / 'Makefile').read_text()
    rule = re.findall(rf'^{target}:(.*?) +##.*\n((?:\t.*\n)+)', makefile, re.MULTILINE)
    assert rule == [('', f'\tcd $(AGENT) && uv run python -m {command}\n')]
    assert f'make {target}' in (REPO / 'docs/running-on-a-home-server.md').read_text()


@pytest.mark.parametrize(('given', 'passed'), [('yes', True), ('no', False), ('', False)])
def test_only_yes_goes_back_over_a_change_to_the_data(given: str, passed: bool) -> None:
    made = run(['make', '-n', 'rollback', f'DESPITE_DATA_CHANGE={given}'], folder=REPO)
    assert ('--despite-data-change' in made) is passed
