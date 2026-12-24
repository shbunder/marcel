"""One image of marcel-agent per landing, named by its commit. On the home server, from the repo root:

    make image COMMIT=1a2b3c4d     build the image of this commit on main; without COMMIT, of the newest main

`make promote` runs it with `--after-landing`: then it builds only if the code in the image's folders changed
since the last image. It builds from main only, never from `next`: the live Marcel runs what main has.
(`make deploy-dev` builds the test Marcel's images from `next`, under names of their own: factory/deploy_dev.py.)
The image is `marcel-agent:<short commit>`, and `marcel-agent:main` is the newest one.

It keeps the last ten. An older one is removed by its name, without force, and only if no container, running
or stopped, uses it. Images with any other name are never touched, and no container is started or stopped.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

NAME = 'marcel-agent'
NEWEST = 'main'
KEEP = 10
COMMIT = 'org.opencontainers.image.revision'
BUILT = 'org.opencontainers.image.created'
"""The two labels, by the names the Open Container Initiative gives them."""

_A_COMMIT = re.compile(r'[0-9a-f]{8,40}')

type Docker = Callable[[Sequence[str]], str]
"""Runs docker with these words and gives what it printed. Raises CalledProcessError when docker refuses."""


def run_docker(words: Sequence[str]) -> str:
    """What docker says of a build or a refusal goes straight to the screen: it uses standard error for that."""
    # Not mutated: a Mac's disk ignores letter case, so DOCKER is docker there (MAR-78).
    command = ['docker', *words]  # pragma: no mutate
    return subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True).stdout


def _try_git(folder: Path, *words: str) -> subprocess.CompletedProcess[bytes]:
    """Inside a git hook, git names its own folder and index to everything it starts. Not to us."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
    # Not mutated: a Mac's disk ignores letter case, so GIT is git there (MAR-78).
    command = ['git', '-C', str(folder), *words]  # pragma: no mutate
    return subprocess.run(command, env=environment, capture_output=True)


def _git(folder: Path, *words: str) -> bytes:
    done = _try_git(folder, *words)
    if done.returncode != 0:
        raise SystemExit(f'git {" ".join(words)} failed: {done.stderr.decode().strip()}')
    return done.stdout


@dataclass(frozen=True)
class _Image:
    repository: str
    tag: str
    id: str
    commit: str
    built: str

    @property
    def name(self) -> str:
        return f'{self.repository}:{self.tag}'


def build_image(repo: Path, docker: Docker, name: str, source: tuple[str, str], *, built: datetime, file: str) -> None:
    """Builds `source` (a commit and a folder in it) in a folder of its own with only what is in that commit,
    whatever is checked out here."""
    commit, part = source
    with tempfile.TemporaryDirectory() as folder:
        # From the top: started in a folder of the repository, git packs only that folder of what it is given.
        top = Path(_git(repo, 'rev-parse', '--show-toplevel').decode().strip())
        files = _git(top, 'archive', f'{commit}:{part}')
        subprocess.run(['tar', '-x', '-C', folder], input=files, check=True)
        date = built.strftime('%Y-%m-%dT%H:%M:%SZ')
        labels = ('--label', f'{COMMIT}={commit}', '--label', f'{BUILT}={date}')
        dockerfile = ('--file', f'{folder}/{file}') if file else ()
        docker(['build', '--build-arg', f'MARCEL_COMMIT={commit}', *labels, *dockerfile, '--tag', name, folder])


@dataclass(frozen=True)
class Images:
    """marcel-agent's images on this server, and the repository they are built from."""

    repo: Path
    docker: Docker
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    name: str = NAME

    def build(self, asked: str | None, *, only_if_changed: bool) -> list[str]:
        """Builds the image of a commit on main (none: the newest) and says what it did, line by line."""
        commit = self._on_main(asked)
        short = _git(self.repo, 'rev-parse', '--short=8', commit).decode().strip()
        ours = self._ours()
        newest = ours.get(NEWEST)
        if only_if_changed and newest and not self._changed(newest.commit, commit):
            return [f'No new image: marcel-agent has not changed since {self.name}:{newest.commit[:8]}.']
        if short in ours:
            said = [f'{self.name}:{short} was there already.']
        else:
            self._build(commit, short)
            said = [f'Built {self.name}:{short}.']
        if newest is None or not self._goes_back(newest.commit, commit):
            self.docker(['tag', f'{self.name}:{short}', f'{self.name}:{NEWEST}'])
            said.append(f'{self.name}:{NEWEST} is {self.name}:{short}.')
        return said + self.remove_old(keeping=short)

    def _on_main(self, asked: str | None) -> str:
        _git(self.repo, 'fetch', 'origin', 'main')
        main = _git(self.repo, 'rev-parse', 'FETCH_HEAD').decode().strip()
        if not asked:
            return main
        commit = _git(self.repo, 'rev-parse', '--verify', f'{asked}^{{commit}}').decode().strip()
        if _try_git(self.repo, 'merge-base', '--is-ancestor', commit, main).returncode != 0:
            raise SystemExit(f'{asked} is not on main. Only what is on main gets an image.')
        return commit

    def _changed(self, old: str, new: str) -> bool:
        """A commit git does not know counts as changed."""
        folders = (':/src/agent', ':/src/kit')
        return _try_git(self.repo, 'diff', '--quiet', old, new, '--', *folders).returncode != 0

    def _goes_back(self, newest: str, commit: str) -> bool:
        older = _try_git(self.repo, 'merge-base', '--is-ancestor', commit, newest).returncode == 0
        return older and commit != newest

    def _build(self, commit: str, short: str) -> None:
        name = f'{self.name}:{short}'
        build_image(self.repo, self.docker, name, (commit, 'src/agent'), built=self.now(), file='')

    def _ours(self) -> dict[str, _Image]:
        """The images this command made, by tag. Another image of that name has no label that fits its tag."""
        listed = self.docker(['images', '--format', '{{.Tag}}', self.name]).split()
        tags = [tag for tag in listed if tag == NEWEST or _A_COMMIT.fullmatch(tag)]
        found = {}
        for tag in tags:
            (image,) = json.loads(self.docker(['image', 'inspect', f'{self.name}:{tag}']))
            labels = image['Config'].get('Labels') or {}
            if {COMMIT, BUILT} <= labels.keys() and (tag == NEWEST or labels[COMMIT].startswith(tag)):
                found[tag] = _Image(self.name, tag, image['Id'], labels[COMMIT], labels[BUILT])
        return found

    def remove_old(self, keeping: str) -> list[str]:
        """Removes the oldest until ten are left. Not the one just asked for, not the newest main, and not
        one a container uses. If a container took it since we looked, docker refuses to take its last name."""
        ours = self._ours()
        stays = {ours[tag].id for tag in (keeping, NEWEST) if tag in ours}
        commits = sorted((image for tag, image in ours.items() if tag != NEWEST), key=lambda image: image.built)
        too_many = len(commits) - KEEP
        said = []
        for image in commits:
            if too_many <= 0:
                break
            if image.id in stays or self._in_use(image):
                continue
            try:
                self.docker(['rmi', '--no-prune', image.name])
            except subprocess.CalledProcessError:
                said.append(f'{image.name} could not be removed and stays.')
                continue
            said.append(f'Removed {image.name}.')
            too_many -= 1
        return said

    def _in_use(self, image: _Image) -> bool:
        """By a container, running or stopped, also one started under another name of the same image."""
        return bool(self.docker(['ps', '--all', '--quiet', '--filter', f'ancestor={image.id}']).strip())


def main(argv: Sequence[str] | None = None, *, docker: Docker = run_docker, platform: str = sys.platform) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('commit', nargs='?')
    parser.add_argument('--after-landing', action='store_true')
    asked = parser.parse_args(argv)
    if asked.after_landing and platform != 'linux':
        print('No image: those are built on the home server.')  # noqa: T201
        return 0
    try:
        said = Images(Path.cwd(), docker).build(asked.commit, only_if_changed=asked.after_landing)
    except (subprocess.CalledProcessError, FileNotFoundError) as error:
        print(f'No image was built, or the work on it stopped halfway: {error}')  # noqa: T201
        return 1
    for line in said:
        print(line)  # noqa: T201
    return 0


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
