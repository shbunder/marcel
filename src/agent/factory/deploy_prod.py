"""Puts a version on the family's live Marcel, or goes back one. For the owner, by hand, in the folder the live
Marcel is started from. No step of the flow and no session runs these:

    make deploy-prod                    the newest commit on main
    make deploy-prod COMMIT=1a2b3c4d    this commit on main
    make rollback                       the version that was live before

Only a commit that is on main and passed `make prove` on this computer goes live, with the image `make promote`
built. The proof is read from the computer's record (factory/prove.py), not from this folder: Kairos proves in
another copy of the repository. Nothing is built or tested again. First the family's data is copied, and the
copy is checked. Afterwards the new version must answer, name its commit in its log, and read every member in
family.json. If not, the one before is put back.

Going back does not undo a change to the data. Such a change has a line in src/agent/data-changes.md. It is said
beforehand, and going back over it is the owner's decision: it never happens by itself, and by hand only with
DESPITE_DATA_CHANGE=yes.

What is live stands in two places in that folder, both kept out of git. `docker-compose.override.yml` names the
image, so every `docker compose` command keeps to it. `.marcel-live/` holds which version that is, which was
before it, and for each the settings it came with. The images also get a name of their own, `marcel-agent-live`:
then the tidying up of old images (factory/image.py) cannot take away the version to go back to.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from factory.deploying import (
    PYTHON,
    START_LIMIT,
    DeployError,
    Docker,
    commit_in,
    docker_answers,
    ending,
    git,
    git_agrees,
    inspect,
    log_end,
    newest_on,
    one_at_a_time,
    refuse_unless_it_answers,
    run_docker,
    same_code,
    say,
)
from factory.image import NAME, NEWEST
from factory.prove import UnreadableProofsError, all_proven, proofs_file

LIVE = 'marcel-agent-live'
SERVICE = 'marcel-agent'
COMPOSE = 'docker-compose.yml'
OVERRIDE = 'docker-compose.override.yml'
KEPT = '.marcel-live'
DATA_CHANGES = 'src/agent/data-changes.md'
COPIES = 'before-deploy'
"""In the backups folder. Not a folder named after a day: the nightly backup leaves it alone."""
_SESSION = ('CLAUDECODE', 'KAIROS_KEY', 'KAIROS_RESULT')
_CAME_WITH = re.compile(r'\(commit ([0-9a-f]{8,40})\)')
_SETTINGS_ARE_RIGHT = 'from marcel_agent.config import Settings; Settings().connection_service()'


@dataclass(frozen=True)
class Version:
    """One version of the live Marcel."""

    name: str
    """The short commit on main it was asked for, or by-hand-... : the tag of its image under
    marcel-agent-live, and the name of its settings file."""
    commit: str
    """The commit its log names: that one, or an earlier one with the same code. Empty for an image built by
    hand that does not say it."""
    checked: bool = False
    """It answered after it was put live."""

    @property
    def image(self) -> str:
        return f'{LIVE}:{self.name}'

    @property
    def settings(self) -> str:
        return f'{KEPT}/{self.name}.env'


@dataclass(frozen=True)
class State:
    now: Version
    before: Version | None = None
    copy: str = ''
    """The copy of the data from before `now` went live."""

    @property
    def to_return_to(self) -> 'State':
        """What is put back when the next version fails: this, or the one before when this never answered."""
        return self if self.now.checked or not self.before else State(self.before)


@dataclass(frozen=True)
class Live:
    """The live Marcel, as the folder it is started from describes it."""

    folder: Path
    docker: Docker

    def compose(self, *words: str, override: str = OVERRIDE) -> str:
        files = ('-f', str(self.folder / COMPOSE), '-f', str(self.folder / override))
        return self.docker(['compose', *files, *words])

    def container(self) -> dict[str, Any]:
        """The one that is there now, running or not. Refused when it is not this folder's."""
        listed = self.docker(['compose', '-f', str(self.folder / COMPOSE), 'ps', '--all', '--quiet', SERVICE]).split()
        found = inspect(self.docker, 'container', listed[0]) if listed else None
        if found is None:
            raise DeployError('There is no live Marcel here yet. Install it first: docs/running-on-a-home-server.md.')
        started_from = found['Config']['Labels'].get('com.docker.compose.project.working_dir')
        if started_from != str(self.folder):
            raise DeployError(f'The live Marcel is started from {started_from}, not from this folder. Run this there.')
        return found

    def state(self, container: dict[str, Any]) -> State:
        """What is live. An image put there another way, as the first time, gets a name to go back to."""
        file = self.folder / KEPT / 'state.json'
        if not file.exists():
            if (self.folder / OVERRIDE).exists():
                raise DeployError(
                    f'{OVERRIDE} in this folder is not from `make deploy-prod`, which writes that file. Move it.'
                )
            return State(self._by_hand(container))
        kept = json.loads(file.read_text())
        before = Version(**kept['before']) if kept['before'] else None
        state = State(Version(**kept['now']), before, kept['copy'])
        # Broken off halfway, what runs can still be the version before.
        for known in (state, State(before) if before else None):
            image = inspect(self.docker, 'image', known.now.image) if known else None
            if known and image and image['Id'] == container['Image']:
                return known
        return State(self._by_hand(container))

    def _by_hand(self, container: dict[str, Any]) -> Version:
        image = inspect(self.docker, 'image', container['Image']) or {'Config': {}}
        commit = commit_in(image)
        version = Version(f'by-hand-{container["Image"].removeprefix("sha256:")[:8]}', commit, checked=True)
        self.docker(['tag', container['Image'], version.image])
        # The settings it runs with, without what its image brings: .env in this folder can be a newer one by now.
        own = set(image['Config'].get('Env') or [])
        self.keep(version.settings, ''.join(f'{line}\n' for line in container['Config']['Env'] if line not in own))
        return version

    def keep(self, name: str, text: str) -> None:
        """Written whole or not at all, and open to the owner only: settings can hold a key."""
        (self.folder / KEPT).mkdir(mode=0o700, exist_ok=True)
        fresh = self.folder / KEPT / '.new'
        fresh.unlink(missing_ok=True)
        fresh.touch(mode=0o600)
        fresh.write_text(text)
        fresh.replace(self.folder / name)

    def write_override(self, version: Version, name: str) -> None:
        """What makes `docker compose` run this version: its image, and the settings that came with it. The owner's
        own settings (.env.local) still win, and are read as they are now."""
        self.keep(
            name,
            f'# What `make deploy-prod` put live. Written by it and by `make rollback`: do not edit.\n'
            f'services:\n'
            f'  {SERVICE}:\n'
            f'    image: {version.image}\n'
            f'    build: !reset null\n'
            f'    env_file: !override\n'
            f'      - path: {version.settings}\n'
            f'{"        format: raw" + chr(10) if version.name.startswith("by-hand-") else ""}'
            f'      - path: .env.local\n'
            f'        required: false\n',
        )

    def write(self, state: State) -> None:
        self.keep(f'{KEPT}/state.json', json.dumps(asdict(state), indent=2) + '\n')
        self.write_override(state.now, OVERRIDE)

    def start(self, version: Version) -> None:
        words = ('--wait', '--wait-timeout', str(START_LIMIT), '--no-build', '--pull', 'never')
        try:
            self.compose('up', '-d', *words, SERVICE)
        except DeployError as failed:
            log = log_end(self.docker, self.container()['Id'])
            raise DeployError(f'{version.name} did not start. {failed}\n{log}') from None

    def check(self, version: Version, members: set[str] | None = None) -> None:
        """It answers, its log names its commit, and it reads family.json: `members` are who must be in it."""
        address = self.compose('port', SERVICE, '7420').strip()
        refuse_unless_it_answers(self.docker, self.container()['Id'], address, version.commit)
        read = _ids(self.compose('exec', '-T', SERVICE, PYTHON, '-m', 'marcel_agent.members', 'list'))
        if not read or (members is not None and read != members):
            raise DeployError(f'{version.name} does not read the same members in family.json as before.')

    def once(self, *words: str, override: str, **settings: str) -> str:
        """Runs a command in a container of its own, with the image and settings of that override."""
        given = (word for name, value in settings.items() for word in ('-e', f'{name}={value}'))
        return self.compose('run', '--rm', '-T', '--no-deps', *given, SERVICE, *words, override=override)


def _ids(listed: str) -> set[str]:
    """The ids in what `members list` prints: `ann: Ann, the owner, ...`. No members gives a line without one."""
    return {line.split(': ')[0] for line in listed.splitlines() if ', ' in line and ': ' in line}


def deploy(live: Live, asked: str | None, *, despite: bool) -> None:
    container = live.container()
    source = _commit_to_deploy(live, asked)
    target, image = _with_its_image(live, source)
    state = live.state(container)
    if _is_live(live, state, target):
        return
    _refuse_another_setup(live, container, source)
    _refuse_going_back_over(live, state, target, despite)
    old = state.to_return_to
    changes = _data_changes(live, target, since=old.now)
    for change in changes:
        say(f'This version changes how data is stored. {change}')
    live.docker(['tag', image, target.image])
    live.keep(target.settings, git(live.folder, 'show', f'{source}:.env') + '\n')
    copy, members = _copy_the_data(live, container, target)
    # Over a version that never answered, the copy to go back to is still the one from before that version.
    new = State(target, old.now, copy if state.now.checked else state.copy or copy)
    _replace(live, new, old, members, may_return=not changes)
    say(
        f'The live Marcel runs {target.name}: it answers, its log names commit {target.commit[:8]}, '
        'and it reads family.json.'
    )
    _tidy(live, new)


def rollback(live: Live, *, despite: bool) -> None:
    state = live.state(live.container())
    if state.before is None:
        raise DeployError(
            'There is no version before this one to go back to. `make deploy-prod COMMIT=...` takes any other.'
        )
    _refuse_going_back_over(live, state, state.before, despite)
    new = State(state.before)
    _replace(live, new, state, None, may_return=True)
    say(f'The live Marcel is back on {state.before.name}, and answers. The data was not changed back.')
    _tidy(live, new)


def _commit_to_deploy(live: Live, asked: str | None) -> str:
    """The commit asked for, or the newest main. Refused when it is not on main or not proven."""
    main = newest_on(live.folder, 'main')
    commit = main
    if asked:
        if asked.startswith('-') or not git_agrees(live.folder, 'rev-parse', '--verify', f'{asked}^{{commit}}'):
            raise DeployError(f'Git knows no commit {asked}.')
        commit = git(live.folder, 'rev-parse', '--verify', f'{asked}^{{commit}}')
        if not git_agrees(live.folder, 'merge-base', '--is-ancestor', commit, main):
            raise DeployError(f'{asked} is not on main. Only what is on main goes live.')
    short = commit[:8]
    try:
        proven = all_proven(Path(git(live.folder, 'rev-parse', '--path-format=absolute', '--git-common-dir')))
    except UnreadableProofsError as error:
        raise DeployError(f'{error} Only a proven commit goes live, so none does until it is repaired.') from error
    if commit not in proven:
        raise DeployError(
            f'{short} did not pass `make prove` for this repository on this computer (record: {proofs_file()}). '
            'Only a proven commit goes live.'
        )
    if not git_agrees(live.folder, 'cat-file', '-e', f'{commit}:{DATA_CHANGES}'):
        raise DeployError(f'{short} is from before `make deploy-prod`: it cannot say whether it changes the data.')
    return commit


def _with_its_image(live: Live, commit: str) -> tuple[Version, str]:
    """The version, and the name of the image `make promote` built of it."""
    short = commit[:8]
    # `make promote` builds no image when only words changed: then the newest image has the same code.
    for name in (f'{NAME}:{short}', f'{NAME}:{NEWEST}'):
        built_from = commit_in(inspect(live.docker, 'image', name))
        if built_from and same_code(live.folder, built_from, commit):
            return Version(short, built_from), name
    raise DeployError(f'There is no image of {short}. `make image COMMIT={short}` builds it.')


def _is_live(live: Live, state: State, target: Version) -> bool:
    """Whether this very version runs and answers. Then nothing is done, and it is said."""
    if state.now.name != target.name:
        return False
    try:
        live.check(state.now)
    except DeployError:
        return False
    live.write(replace(state, now=replace(state.now, checked=True)))
    say(f'The live Marcel runs {target.name} already, and answers. Nothing was changed.')
    return True


def _refuse_another_setup(live: Live, container: dict[str, Any], commit: str) -> None:
    """The new container must be made as this version means it, and on the folders the family's data is in."""
    if not git_agrees(live.folder, 'diff', '--quiet', commit, '--', COMPOSE):
        raise DeployError(f'{COMPOSE} here is not the one of {commit[:8]}. Run `git pull` in this folder first.')
    meant = json.loads(live.docker(['compose', '-f', str(live.folder / COMPOSE), 'config', '--format', 'json']))
    wanted = {mount['target']: mount['source'] for mount in meant['services'][SERVICE]['volumes']}
    if wanted != _folders(container):
        raise DeployError(
            f'The live Marcel keeps its data in {_folders(container)}, but would get {wanted}. If you set '
            'MARCEL_DATA_FOLDER or MARCEL_BACKUP_FOLDER when you started it, set them here too.'
        )


def _folders(container: dict[str, Any]) -> dict[str, str]:
    return {mount['Destination']: mount['Source'] for mount in container['Mounts']}


def _data_changes(live: Live, new: Version, *, since: Version) -> list[str]:
    """The changes to how data is stored that `new` has and `since` has not."""
    known = _lines(live, since)
    return [line for line in _lines(live, new) if line not in known and not _came_before(live, line, since)]


def _lines(live: Live, version: Version) -> list[str]:
    """None for a version that does not say its commit, or from before that file."""
    if not version.commit or not git_agrees(live.folder, 'cat-file', '-e', f'{version.commit}:{DATA_CHANGES}'):
        return []
    lines = git(live.folder, 'show', f'{version.commit}:{DATA_CHANGES}').splitlines()
    return [line.removeprefix('- ') for line in lines if line.startswith('- ')]


def _came_before(live: Live, line: str, version: Version) -> bool:
    """A change older than the file names its commit: `(commit 1a2b3c4d)`. A version can have it and not the line."""
    came = _CAME_WITH.search(line)
    if came is None or not version.commit:
        return False
    return git_agrees(live.folder, 'merge-base', '--is-ancestor', came[1], version.commit)


def _refuse_going_back_over(live: Live, state: State, to: Version, despite: bool) -> None:
    undone = _data_changes(live, state.now, since=to)
    if undone and not despite:
        raise DeployError(
            f'{state.now.name} changed how data is stored, and {to.name} does not know that:\n'
            + '\n'.join(undone)
            + f'\nThe copy from before {state.now.name}: {state.copy or "none was made"}'
            + '\nTo go back all the same, add DESPITE_DATA_CHANGE=yes.'
        )


def _copy_the_data(live: Live, container: dict[str, Any], target: Version) -> tuple[str, set[str]]:
    """Copies the family's data and checks the copy, with the new image: that works also when the live one does
    not run. Gives the folder on the server and the members in it. Nothing of the live Marcel has changed yet."""
    trial = f'{KEPT}/trying.yml'
    live.write_override(target, trial)
    live.once(PYTHON, '-c', _SETTINGS_ARE_RIGHT, override=trial)
    place = f'{COPIES}/{datetime.now(UTC):%Y-%m-%dT%H%M%S}-{target.name}'
    backup = (PYTHON, '-m', 'marcel_agent.backup')
    made = live.once(*backup, override=trial, MARCEL_BACKUP_DIR=f'/backup/{place}')
    inside = made.partition('Backed up to ')[2].partition(', files:')[0]
    listing = (PYTHON, '-m', 'marcel_agent.members', 'list')
    members = _ids(live.once(*listing, override=trial, MARCEL_DATA_DIR=inside)) if inside else set()
    if not members:
        raise DeployError('The copy of the data has no family in it, so nothing was put live.')
    copy = inside.replace('/backup', _folders(container)['/backup'], 1)
    say(f'Copied the data and checked the copy: {copy}, {len(members)} members.')
    return copy, members


def _replace(live: Live, new: State, old: State, members: set[str] | None, *, may_return: bool) -> None:
    """Puts `new` live. When it does not pass its check, `old` is put back, unless that is the owner's to decide."""
    live.write(new)
    try:
        live.start(new.now)
        live.check(new.now, members)
    except DeployError as failed:
        raise DeployError(f'{failed}\n{_after_a_failure(live, new, old, may_return)}') from None
    live.write(replace(new, now=replace(new.now, checked=True)))


def _after_a_failure(live: Live, new: State, old: State, may_return: bool) -> str:
    if not may_return:
        return (
            f'{new.now.name} is still in place: it changes how data is stored, so going back is yours to decide. '
            f'The copy from before it: {new.copy}\n'
            'To go back: make rollback DESPITE_DATA_CHANGE=yes'
        )
    live.write(old)
    try:
        live.start(old.now)
        live.check(old.now)
    except DeployError as failed:
        return f'{old.now.name} was put back, but does not answer either: {failed}'
    return f'{old.now.name} is back, and answers. The data was not changed back.'


def _tidy(live: Live, state: State) -> None:
    """Keeps the names and settings of what is live and of the one before it. Copies of the data all stay."""
    keep = {version.name for version in (state.now, state.before) if version}
    for name in live.docker(['images', '--format', '{{.Tag}}', LIVE]).split():
        if name not in keep:
            live.docker(['rmi', '--no-prune', f'{LIVE}:{name}'])
    for file in (live.folder / KEPT).glob('*.env'):
        if file.stem not in keep:
            file.unlink()


def main(argv: Sequence[str] | None = None, *, docker: Docker = run_docker) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['deploy', 'rollback'])
    parser.add_argument('commit', nargs='?')
    parser.add_argument('--despite-data-change', action='store_true')
    asked = parser.parse_args(argv)

    def work() -> None:
        if any(name in os.environ for name in _SESSION):
            raise DeployError(
                'The live Marcel is for the owner, by hand. No session and no step of the flow changes it.'
            )
        docker_answers(docker)
        live = Live(Path(git(Path.cwd(), 'rev-parse', '--show-toplevel')), docker)
        with one_at_a_time(Path.home()):
            if asked.action == 'rollback':
                rollback(live, despite=asked.despite_data_change)
            else:
                deploy(live, asked.commit, despite=asked.despite_data_change)

    return ending(work)


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
