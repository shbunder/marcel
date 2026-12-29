"""One image per landing (MAR-78): real git in throwaway folders, with a stand-in for docker. The stand-in
keeps images and containers the way docker does, so a test can say exactly what is left."""

import json
import os
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import factory.image as factory_image
from factory.image import BUILT, COMMIT, Images, main, run_docker
from tests.unit.test_land import git

REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
START = datetime(2026, 12, 18, 9, 5, 7, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _away_from_the_real_repository_and_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A planted bug may run git where the tests are started, or ask the real docker, which runs the family's
    live Marcel. So the tests stand in a throwaway folder, and docker's address leads nowhere."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('DOCKER_HOST', f'unix://{tmp_path}/no-docker-here')
    for name in [name for name in os.environ if name.startswith('GIT_')]:
        monkeypatch.delenv(name)


@dataclass
class Docker:
    """Stands in for the docker program."""

    images: dict[str, dict[str, Any]] = field(default_factory=dict)
    """By name: the image's id and labels."""
    containers: list[str] = field(default_factory=list)
    """The id of the image each container uses."""
    asked: list[list[str]] = field(default_factory=list)
    built_from: dict[str, str] = field(default_factory=dict)
    refuses: str = ''
    """Fails every command that starts with these words."""

    def __call__(self, words: Sequence[str]) -> str:
        self.asked.append(list(words))
        if self.refuses and ' '.join(words).startswith(self.refuses):
            raise subprocess.CalledProcessError(1, ['docker', *words])
        match list(words):
            case ['build', '--build-arg', arg, '--label', one, '--label', two, '--tag', name, folder]:
                self.built_from = {
                    str(file.relative_to(folder)): file.read_text()
                    for file in Path(folder).rglob('*')
                    if file.is_file()
                }
                self.add(name, dict([one.split('=', 1), two.split('=', 1)]))
                self.images[name]['arg'] = arg
            case ['images', '--format', '{{.Tag}}', repository]:
                tags = [name.split(':')[1] for name in self.images if name.split(':')[0] == repository]
                return '\n'.join([*tags, '<none>']) + '\n'
            case ['image', 'inspect', name]:
                image = self.images[name]
                return json.dumps([{'Id': image['id'], 'Config': {'Labels': image['labels']}}])
            case ['tag', old, new]:
                self.images[new] = self.images[old]
            case ['ps', '--all', '--quiet', '--filter', wanted]:
                return ''.join('c0ffee\n' for image in self.containers if wanted == f'ancestor={image}')
            case ['rmi', '--no-prune', name]:
                image = self.images[name]
                # Docker refuses to take the last name of an image in use. With another name left, it does not.
                if image['id'] in self.containers and [*self.images.values()].count(image) == 1:
                    raise subprocess.CalledProcessError(1, ['docker', *words])
                del self.images[name]
            case _:
                raise AssertionError(f'The stand-in does not know: docker {" ".join(words)}')
        return 'done\n'

    def add(self, name: str, labels: dict[str, str] | None) -> None:
        self.images[name] = {'id': f'sha256:{len(self.asked)}-{name}', 'labels': labels}

    def use(self, name: str) -> None:
        self.containers.append(self.images[name]['id'])

    @property
    def removed(self) -> list[str]:
        return [words[-1] for words in self.asked if words[0] == 'rmi']


class Marcel:
    """A copy of the repository with an origin, and the images made from it, each a minute after the last."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder / 'marcel'
        git(folder, 'init', '--bare', '-b', 'main', str(folder / 'origin.git'))
        git(folder, 'clone', str(folder / 'origin.git'), str(self.folder))
        git(self.folder, 'config', 'user.name', 'Test')
        git(self.folder, 'config', 'user.email', 'test@example.com')
        git(self.folder, 'checkout', '-B', 'main')
        self.docker = Docker()
        self.time = START

    def commit(self, path: str = 'src/agent/code.py', *, push: bool = True) -> str:
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f'{file.read_text() if file.exists() else ""}more\n')
        git(self.folder, 'add', path)
        git(self.folder, 'commit', '-m', f'change {path}')
        if push:
            git(self.folder, 'push', 'origin', 'main')
        return git(self.folder, 'rev-parse', 'HEAD')

    def build(self, commit: str | None = None, *, only_if_changed: bool = False) -> list[str]:
        self.time += timedelta(minutes=1)
        # From this folder, as the Makefile starts it.
        images = Images(self.folder / 'src/agent', self.docker, lambda: self.time)
        return images.build(commit, only_if_changed=only_if_changed)

    def land_and_build(self, times: int) -> list[str]:
        names = []
        for _ in range(times):
            names.append(image_of(self.commit()))
            self.build()
        return names


def image_of(commit: str) -> str:
    return f'marcel-agent:{commit[:8]}'


@pytest.fixture
def marcel(tmp_path: Path) -> Marcel:
    return Marcel(tmp_path)


def test_the_image_is_named_by_its_commit_and_holds_commit_and_date(marcel: Marcel) -> None:
    commit = marcel.commit()

    said = marcel.build(commit)

    assert said == [f'Built {image_of(commit)}.', f'marcel-agent:main is {image_of(commit)}.']
    assert set(marcel.docker.images) == {image_of(commit), 'marcel-agent:main'}
    image = marcel.docker.images[image_of(commit)]
    assert image['labels'] == {COMMIT: commit, BUILT: '2026-12-18T09:06:07Z'}
    assert image['arg'] == f'MARCEL_COMMIT={commit}'
    assert marcel.docker.images['marcel-agent:main'] is image
    assert (COMMIT, BUILT) == ('org.opencontainers.image.revision', 'org.opencontainers.image.created')


def test_it_is_built_from_the_commit_and_not_from_the_folder(marcel: Marcel) -> None:
    commit = marcel.commit('src/agent/marcel_agent/main.py')
    marcel.commit('src/agent/marcel_agent/main.py')
    marcel.commit('src/kit/kit.py')
    (marcel.folder / 'src/agent/unfinished.py').write_text('mine')
    (marcel.folder / 'src/agent/.env.local').write_text('secret')

    marcel.build(commit)

    assert marcel.docker.built_from == {'marcel_agent/main.py': 'more\n'}
    assert git(marcel.folder, 'status', '--short', '-uall').splitlines() == [
        '?? src/agent/.env.local',
        '?? src/agent/unfinished.py',
    ]
    assert not Path(marcel.docker.asked[1][-1]).exists()


def test_the_newest_main_is_read_from_what_git_fetched(marcel: Marcel, monkeypatch: pytest.MonkeyPatch) -> None:
    # On a Mac 'fetch_head' finds the same file as 'FETCH_HEAD', so only the words sent to git tell them apart.
    real_git = factory_image._git
    asked: list[tuple[str, ...]] = []

    def watch(folder: Path, *words: str) -> bytes:
        asked.append(words)
        return real_git(folder, *words)

    monkeypatch.setattr(factory_image, '_git', watch)
    commit = marcel.commit()

    assert marcel.build()[0] == f'Built {image_of(commit)}.'
    assert ('rev-parse', 'FETCH_HEAD') in asked


def test_the_archive_is_unpacked_by_a_program_called_tar(marcel: Marcel, monkeypatch: pytest.MonkeyPatch) -> None:
    # On a Mac 'TAR' starts the same program as 'tar', so only the name sent to the system tells them apart.
    real_run = subprocess.run
    run: list[list[str]] = []

    def watch(command: Sequence[str], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        run.append(list(command))
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(factory_image.subprocess, 'run', watch)
    marcel.commit()

    marcel.build()

    assert [command[:3] for command in run if '-x' in command] == [['tar', '-x', '-C']]


def test_without_a_commit_it_is_the_newest_main_also_when_this_copy_is_behind(marcel: Marcel, tmp_path: Path) -> None:
    marcel.commit()
    git(tmp_path, 'clone', str(tmp_path / 'origin.git'), 'other')
    theirs = marcel.commit()

    Images(tmp_path / 'other', marcel.docker).build(None, only_if_changed=False)

    assert image_of(theirs) in marcel.docker.images
    built = datetime.fromisoformat(marcel.docker.images[image_of(theirs)]['labels'][BUILT])
    assert timedelta(0) <= datetime.now(UTC) - built < timedelta(minutes=5)


def test_the_newest_main_is_meant_also_when_this_copy_is_on_a_branch(marcel: Marcel) -> None:
    landed = marcel.commit()
    git(marcel.folder, 'checkout', '-b', 'story')
    marcel.commit(push=False)
    git(marcel.folder, 'push', '-u', 'origin', 'story')

    assert marcel.build()[0] == f'Built {image_of(landed)}.'


def test_nothing_is_built_from_files_that_did_not_unpack(
    marcel: Marcel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marcel.commit()
    _program(tmp_path / 'bin', 'tar', 'cat > /dev/null; exit 2')
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')

    with pytest.raises(subprocess.CalledProcessError):
        marcel.build()
    assert 'build' not in [words[0] for words in marcel.docker.asked]


def test_a_commit_that_is_not_on_main_gets_no_image(marcel: Marcel) -> None:
    marcel.commit()
    mine = marcel.commit(push=False)

    with pytest.raises(SystemExit, match=rf'^{mine} is not on main\. Only what is on main gets an image\.$'):
        marcel.build(mine)
    with pytest.raises(SystemExit, match=r'^git rev-parse --verify .*nope.* failed: fatal: '):
        marcel.build('nope')
    assert marcel.docker.asked == []


def test_a_commit_that_has_an_image_is_not_built_again(marcel: Marcel) -> None:
    commit = marcel.commit()
    marcel.build()
    before = dict(marcel.docker.images)

    assert marcel.build(commit[:10])[0] == f'{image_of(commit)} was there already.'
    assert marcel.docker.images == before


def test_an_older_commit_does_not_take_main_back(marcel: Marcel) -> None:
    old, new = marcel.commit(), marcel.commit()
    marcel.build()

    assert marcel.build(old) == [f'Built {image_of(old)}.']
    assert marcel.docker.images['marcel-agent:main'] is marcel.docker.images[image_of(new)]


def test_main_moves_on_with_a_newer_commit(marcel: Marcel) -> None:
    names = marcel.land_and_build(2)

    assert marcel.docker.images['marcel-agent:main'] is marcel.docker.images[names[1]]


@pytest.mark.parametrize('path', ['src/agent/marcel_agent/main.py', 'src/kit/marcel_kit/kit.py'])
def test_after_a_landing_that_changed_the_agent_or_the_kit_there_is_a_new_image(marcel: Marcel, path: str) -> None:
    marcel.commit('src/agent/code.py')
    assert marcel.build(only_if_changed=True)[0].startswith('Built ')
    commit = marcel.commit(path)
    # What landed last says nothing of the one before it.
    newest = marcel.commit('docs/guide.md')

    assert marcel.build(only_if_changed=True)[0] == f'Built {image_of(newest)}.'
    assert image_of(commit) not in marcel.docker.images


@pytest.mark.parametrize('path', ['docs/guide.md', 'src/ios/App.swift', 'src/agent.md'])
def test_after_a_landing_that_changed_something_else_there_is_none(marcel: Marcel, path: str) -> None:
    (image,) = marcel.land_and_build(1)
    marcel.commit(path)
    # Unfinished work in this copy is not on main.
    (marcel.folder / 'src/agent/code.py').write_text('mine')
    before = dict(marcel.docker.images)

    said = marcel.build(only_if_changed=True)
    assert said == [f'No new image: marcel-agent has not changed since {image}.']
    assert marcel.docker.images == before


def test_after_a_landing_an_image_of_a_commit_git_does_not_know_counts_as_changed(marcel: Marcel) -> None:
    commit = marcel.commit()
    marcel.docker.add('marcel-agent:main', {COMMIT: 'f' * 40, BUILT: '2026-12-01T00:00:00Z'})

    assert marcel.build(only_if_changed=True) == [
        f'Built {image_of(commit)}.',
        f'marcel-agent:main is {image_of(commit)}.',
    ]


def test_ten_stay_and_the_eleventh_removes_the_oldest_and_nothing_else(marcel: Marcel) -> None:
    names = marcel.land_and_build(10)
    assert marcel.docker.removed == []

    newest = image_of(marcel.commit())
    said = marcel.build()

    assert said[-1] == f'Removed {names[0]}.'
    assert marcel.docker.removed == [names[0]]
    assert set(marcel.docker.images) == {*names[1:], newest, 'marcel-agent:main'}


def test_the_oldest_is_the_one_built_first_not_the_oldest_commit(marcel: Marcel) -> None:
    old = marcel.commit()
    names = marcel.land_and_build(9)
    marcel.build(old)

    marcel.land_and_build(1)

    assert marcel.docker.removed == [names[0]]
    assert image_of(old) in marcel.docker.images


def test_an_image_in_use_stays_and_the_next_oldest_goes(marcel: Marcel) -> None:
    names = marcel.land_and_build(10)
    marcel.docker.use(names[0])
    marcel.docker.use(names[1])

    marcel.land_and_build(1)

    assert marcel.docker.removed == [names[2]]
    assert {names[0], names[1]} < set(marcel.docker.images)


def test_more_than_ten_in_use_all_stay_and_go_once_they_are_free(marcel: Marcel) -> None:
    names = marcel.land_and_build(10)
    for name in names:
        marcel.docker.use(name)

    names += marcel.land_and_build(2)
    # The eleventh was nobody's, so the twelfth took its place. The one just built is never the one to go.
    assert marcel.docker.removed == [names[10]]

    marcel.docker.containers.clear()
    names += marcel.land_and_build(1)
    assert marcel.docker.removed == [names[10], names[0], names[1]]


def test_the_image_just_asked_for_stays_also_when_every_other_is_in_use(marcel: Marcel) -> None:
    old = marcel.commit()
    for name in marcel.land_and_build(10):
        marcel.docker.use(name)

    marcel.build(old)

    assert marcel.docker.removed == []
    assert image_of(old) in marcel.docker.images


def test_a_run_that_stopped_before_main_moved_is_made_good_by_the_next(marcel: Marcel) -> None:
    marcel.land_and_build(1)
    new = marcel.commit()
    marcel.docker.refuses = 'tag'
    with pytest.raises(subprocess.CalledProcessError):
        marcel.build()
    marcel.docker.refuses = ''

    marcel.build(only_if_changed=True)

    assert marcel.docker.images['marcel-agent:main'] is marcel.docker.images[image_of(new)]


def test_started_by_a_git_hook_it_still_reads_its_own_repository(
    marcel: Marcel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit = marcel.commit()
    monkeypatch.setenv('GIT_DIR', str(tmp_path / 'nowhere'))

    assert marcel.build()[0] == f'Built {image_of(commit)}.'


def test_the_newest_main_stays_also_when_it_was_built_first(marcel: Marcel) -> None:
    commits = [marcel.commit() for _ in range(12)]
    marcel.build(commits[-1])
    for commit in commits[:10]:
        marcel.build(commit)

    assert marcel.docker.removed == [image_of(commits[0])]
    assert marcel.docker.images['marcel-agent:main'] is marcel.docker.images[image_of(commits[-1])]


def test_an_image_with_another_name_always_stays(marcel: Marcel) -> None:
    long_ago = '2020-01-01T00:00:00Z'
    others: dict[str, dict[str, str] | None] = {
        # Made by this command's labels or not, old or not: none is called marcel-agent:<its commit>.
        'marcel-marcel-agent:latest': None,
        'marcel-agent-live:0badc0de': {COMMIT: '0badc0de' * 5, BUILT: long_ago},
        'marcel-agent:latest': {COMMIT: '0badc0de' * 5, BUILT: long_ago},
        'marcel-agent:before-the-move': {COMMIT: '0badc0de' * 5, BUILT: long_ago},
        'marcel-agent:0badc0de-mine': {COMMIT: '0badc0de' * 5, BUILT: long_ago},
        'marcel-agent:0badc0d': {COMMIT: '0badc0de' * 5, BUILT: long_ago},
        'marcel-agent:deadbeef': None,
        'marcel-agent:deadbee1': {},
        'marcel-agent:deadbee2': {COMMIT: '0badc0de' * 5, BUILT: long_ago},
        'marcel-agent:deadbee3': {COMMIT: 'deadbee3' * 5},
        'marcel-agent:deadbee4': {BUILT: long_ago},
    }
    for name, labels in others.items():
        marcel.docker.add(name, labels)

    names = marcel.land_and_build(12)

    assert marcel.docker.removed == names[:2]
    assert set(marcel.docker.images) == {*others, *names[2:], 'marcel-agent:main'}


def test_one_that_docker_will_not_remove_stays_and_the_next_goes_on_its_turn(marcel: Marcel) -> None:
    """A container may have taken it since we looked: it is asked without force, so docker refuses."""
    names = marcel.land_and_build(10)
    marcel.docker.refuses = f'rmi --no-prune {names[0]}'

    newest = marcel.commit()
    said = marcel.build()

    assert said == [
        f'Built {image_of(newest)}.',
        f'marcel-agent:main is {image_of(newest)}.',
        f'{names[0]} could not be removed and stays.',
        f'Removed {names[1]}.',
    ]


def test_it_never_starts_stops_or_forces_anything(marcel: Marcel) -> None:
    marcel.land_and_build(12)

    assert {words[0] for words in marcel.docker.asked} == {'build', 'images', 'image', 'tag', 'ps', 'rmi'}
    assert not {'-f', '--force'} & {word for words in marcel.docker.asked for word in words}


def test_a_failed_build_changes_nothing_and_says_so(
    marcel: Marcel, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    marcel.land_and_build(10)
    before = dict(marcel.docker.images)
    marcel.commit()
    marcel.docker.refuses = 'build'
    monkeypatch.chdir(marcel.folder)

    assert main([], docker=marcel.docker) == 1
    assert capsys.readouterr().out.startswith('No image was built, or the work on it stopped halfway: Command ')
    assert marcel.docker.images == before


def test_the_command(marcel: Marcel, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    old, new = marcel.commit(), marcel.commit()
    monkeypatch.chdir(marcel.folder / 'src/agent')

    assert main([old], docker=marcel.docker) == 0
    assert capsys.readouterr().out == f'Built {image_of(old)}.\nmarcel-agent:main is {image_of(old)}.\n'
    assert main(['--after-landing'], docker=marcel.docker, platform='linux') == 0
    assert capsys.readouterr().out.startswith(f'Built {image_of(new)}.\n')
    assert main(['--after-landing'], docker=marcel.docker, platform='linux') == 0
    assert capsys.readouterr().out.startswith('No new image: ')
    # Asked for by hand, it is looked at whether or not anything changed.
    assert main([], docker=marcel.docker) == 0
    assert capsys.readouterr().out.startswith(f'{image_of(new)} was there already.\n')


def test_a_landing_on_the_mac_builds_no_image(marcel: Marcel, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['--after-landing'], docker=marcel.docker, platform='darwin') == 0
    assert capsys.readouterr().out == 'No image: those are built on the home server.\n'
    assert marcel.docker.asked == []


def _program(folder: Path, name: str, script: str) -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(f'#!/bin/sh\n{script}\n')
    (folder / name).chmod(0o755)


MALLOC_NOISE = re.compile(r'^\S+\(\d+\) MallocStackLogging: .*\n?', re.MULTILINE)
"""What macOS's allocator may add to any process's stderr when the machine is busy (MAR-342)."""

NOISE_LINE = "python(99190) MallocStackLogging: can't turn off malloc stack logging because it was not enabled.\n"


def _docker_said(err: str) -> str:
    """stderr without the allocator's line: only that known line is passed over, any other still shows."""
    return MALLOC_NOISE.sub('', err)


@pytest.mark.parametrize(
    ('err', 'said'),
    [
        ('progress\n', 'progress\n'),
        (NOISE_LINE + 'progress\n', 'progress\n'),
        ('progress\n' + NOISE_LINE, 'progress\n'),
        (NOISE_LINE, ''),
        ('progress\nsomething else\n', 'progress\nsomething else\n'),
        ('MallocStackLogging: no process named\nprogress\n', 'MallocStackLogging: no process named\nprogress\n'),
    ],
)
def test_only_the_allocators_line_is_passed_over(err: str, said: str) -> None:
    assert _docker_said(err) == said


@pytest.mark.parametrize('noise', ['', 'before', 'after'])
def test_the_real_one_gives_what_docker_prints_and_stops_when_it_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], noise: str
) -> None:
    # The stand-in tells the name it was called by too. A planted bug that calls DOCKER finds this same file on a
    # Mac, so a second stand-in named DOCKER sits beside the first: only the name sent tells them apart (MAR-172).
    # It may print macOS's allocator line before or after its own, as a busy Mac does (MAR-342).
    extra = f'printf \'%s\' "{NOISE_LINE.rstrip()}" >&2; echo >&2'
    progress = 'echo progress >&2'
    said = {'': progress, 'before': f'{extra}; {progress}', 'after': f'{progress}; {extra}'}[noise]
    script = f'echo "asked: $(basename "$0") $*"; {said}; [ "$1" != fail ]'
    _program(tmp_path / 'bin', 'docker', script)
    _program(tmp_path / 'bin', 'DOCKER', script)
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')

    assert run_docker(['images', 'one']) == 'asked: docker images one\n'
    assert _docker_said(capfd.readouterr().err) == 'progress\n'
    with pytest.raises(subprocess.CalledProcessError):
        run_docker(['fail'])


@pytest.mark.parametrize('landed', [0, 1])
def test_make_land_runs_the_landing_and_no_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, landed: int) -> None:
    """The Makefile itself, with a stand-in for uv. The landing puts branches on next; the image comes with promote
    (main only), so make land builds none. A failure shows in the exit code."""
    ran = tmp_path / 'ran'
    _program(tmp_path / 'bin', 'uv', f'echo "$*" >> {ran}\ncase "$*" in *.land*) exit {landed};; esac\nexit 9')
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')
    (tmp_path / 'src/agent').mkdir(parents=True)
    make = ['make', '-f', str(REPO / 'Makefile')]

    done = subprocess.run([*make, 'land', 'BRANCHES=story/a story/b'], capture_output=True, cwd=tmp_path)

    assert (done.returncode != 0) == (landed != 0)
    assert ran.read_text().splitlines() == ['run python -m factory.land story/a story/b']


def test_make_promote_takes_the_proven_commit_or_the_one_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = tmp_path / 'ran'
    _program(tmp_path / 'bin', 'uv', f'echo "$*" >> {ran}\nexit 0')
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')
    (tmp_path / 'src/agent').mkdir(parents=True)
    make = ['make', '-f', str(REPO / 'Makefile')]

    subprocess.run([*make, 'promote'], capture_output=True, cwd=tmp_path, check=True)
    subprocess.run([*make, 'promote', 'COMMIT=1a2b3c4d'], capture_output=True, cwd=tmp_path, check=True)

    assert ran.read_text().splitlines() == ['run python -m factory.promote', 'run python -m factory.promote 1a2b3c4d']
    subprocess.run([*make, 'image', 'COMMIT=1a2b3c4d'], capture_output=True, cwd=tmp_path)
    assert ran.read_text().splitlines()[-1] == 'run python -m factory.image 1a2b3c4d'


def test_the_dockerfile_hands_the_commit_to_marcel_agent_and_the_guide_says_where_to_see_it() -> None:
    lines = (REPO / 'src/agent/Dockerfile').read_text().splitlines()
    assert lines.index('ENV MARCEL_COMMIT=$MARCEL_COMMIT') == lines.index('ARG MARCEL_COMMIT=') + 1

    guide = (REPO / 'docs/running-on-a-home-server.md').read_text()
    assert 'make image' in guide
    assert COMMIT in guide


def test_the_live_marcel_keeps_its_own_image_name() -> None:
    """Moving it to these images is the owner's decision (OPS-6)."""
    assert not re.search(r'^\s*image:', (REPO / 'docker-compose.yml').read_text(), re.MULTILINE)
