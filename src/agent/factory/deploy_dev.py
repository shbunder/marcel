"""Puts the newest `next` on the test Marcel. A step of the flow, and harmless to start again:

    make deploy-dev

Both images, of marcel-agent and of the made-up family, are built from the newest commit on origin/next, in a
clean copy. They are called `marcel-agent-next` and `marcel-family-next`, so neither can be taken for an image
from main (`marcel-agent`), which is what goes live. Then the test Marcel (factory/marcel_test.py, port 7421)
is replaced. It succeeds only when the new one is healthy, answers, and the first line of its log names that
commit. If not, the version before is put back and the command fails.

When the test Marcel already runs that commit, or nothing in src/agent and src/kit changed since the one it
runs, it says so and changes nothing, unless its private settings changed since it started: then it is started
again with them. The live Marcel is not looked at, let alone touched.
"""

import argparse
import json
import sys
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from factory import marcel_test
from factory.deploying import (
    START_LIMIT,
    DeployError,
    Docker,
    commit_in,
    docker_answers,
    ending,
    git,
    inspect,
    log_end,
    newest_on,
    one_at_a_time,
    refuse_unless_it_answers,
    run_docker,
    same_code,
    say,
)
from factory.image import COMMIT, Images, build_image

BRANCH = 'next'
AGENT = 'marcel-agent-next'
FAMILY = 'marcel-family-next'
ADDRESS = '127.0.0.1:7421'
CONTAINERS = {'marcel-test': 'marcel-test', 'made-up-family': 'marcel-test-family'}
"""The container of each service in marcel-test/compose.yml."""
_NO_KEY = """# The test Marcel's own settings. `make deploy-dev` made this file, with a made-up key: the test Marcel
# starts, and every message ends in an error until a real key of its own stands here. Never the live one.
ANTHROPIC_API_KEY=made-up-key
"""

type Pair = dict[str, str]
"""The image of each service."""


def deploy(repo: Path, home: Path, docker: Docker) -> None:
    docker_answers(docker)
    commit = newest_on(repo, BRANCH)
    before = _running(docker)
    if before and not _has_new_settings(home, docker) and _is_enough(repo, docker, before, commit):
        return
    short = commit[:8]
    images = {'marcel-test': f'{AGENT}:{short}', 'made-up-family': f'{FAMILY}:{short}'}
    _build(repo, docker, images, commit)
    _prepare(home, docker, images)
    try:
        _start(docker, images)
        refuse_unless_it_answers(docker, 'marcel-test', ADDRESS, commit)
    except DeployError as failed:
        log = log_end(docker, 'marcel-test')  # Read now: the version before gets a log of its own.
        raise DeployError(
            f'{failed}\n{log}\n{short} is not on dev. {_put_back(docker, before)}', retry=failed.retry
        ) from None
    say(f'The test Marcel runs {short}, the newest {BRANCH}: it answers, and its log names that commit.')
    for name in (AGENT, FAMILY):
        for line in Images(repo, docker, name=name).remove_old(keeping=short):
            say(line)


def _running(docker: Docker) -> Pair | None:
    """The images the test Marcel's two containers were made from, also when they are stopped."""
    found = {service: inspect(docker, 'container', name) for service, name in CONTAINERS.items()}
    images = {service: container['Image'] for service, container in found.items() if container}
    return images if len(images) == len(CONTAINERS) else None


def _has_new_settings(home: Path, docker: Docker) -> bool:
    """Whether the private settings changed since the test Marcel started: it reads them only then."""
    settings = marcel_test.settings_file(home)
    container = inspect(docker, 'container', 'marcel-test')
    if not container or not settings.exists():
        return False
    changed = datetime.fromtimestamp(settings.stat().st_mtime, UTC)
    if changed <= datetime.fromisoformat(container['Created']):
        return False
    say(f'{settings} was changed since the test Marcel started, so it is started again.')
    return True


def _is_enough(repo: Path, docker: Docker, running: Pair, commit: str) -> bool:
    """Whether what runs is this commit, or has the same code, and answers. Says which of the two."""
    here, familys = (_built_from(docker, image) for image in running.values())
    if not here or here != familys or not same_code(repo, here, commit):
        return False
    try:
        refuse_unless_it_answers(docker, 'marcel-test', ADDRESS, here)
    except DeployError:
        return False
    if here == commit:
        say(f'The test Marcel runs {commit[:8]} already, the newest {BRANCH}. Nothing was changed.')
    else:
        say(
            f'No new image: nothing in src/agent or src/kit changed between {here[:8]}, which the test Marcel '
            f'runs, and {commit[:8]}, the newest {BRANCH}.'
        )
    return True


def _build(repo: Path, docker: Docker, images: Pair, commit: str) -> None:
    for service, part, file in (
        ('marcel-test', 'src/agent', ''),
        ('made-up-family', 'src/kit', 'made_up_family/Dockerfile'),
    ):
        name = images[service]
        if _built_from(docker, name) == commit:
            say(f'{name} was there already.')
            continue
        say(f'Building {name} ...')
        build_image(repo, docker, name, (commit, part), built=datetime.now(UTC), file=file)


def _built_from(docker: Docker, name: str) -> str:
    """The commit in the image's label. Empty when it was built another way, or is not there."""
    return ((inspect(docker, 'image', name) or {}).get('Config', {}).get('Labels') or {}).get(COMMIT, '')


def _prepare(home: Path, docker: Docker, images: Pair) -> None:
    """The first time: its settings, its folders and its members."""
    settings = marcel_test.settings_file(home)
    if not settings.exists():
        settings.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        settings.touch(mode=0o600)
        settings.write_text(_NO_KEY)
        say(f'Made {settings} with a made-up model key: the test Marcel gives no real answers until it has its own.')
    marcel_test.make_folders(home)
    with _naming(images) as file:
        for command in marcel_test.readying_members(home, file):
            docker(command[1:])


@contextmanager
def _naming(images: Pair) -> Generator[Path]:
    """A second compose file that names the images, so that compose builds nothing."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder, 'images.yml')
        file.write_text(json.dumps({'services': {service: {'image': image} for service, image in images.items()}}))
        yield file


def _start(docker: Docker, images: Pair) -> None:
    words = ('up', '-d', '--wait', '--wait-timeout', str(START_LIMIT), '--no-build', '--pull', 'never')
    with _naming(images) as file:
        # Both, also when only one changed: marcel-agent keeps a copy of the family's tools from when it started.
        docker(marcel_test.compose(*words, '--force-recreate', images=file)[1:])


def _put_back(docker: Docker, before: Pair | None) -> str:
    if before is None:
        docker(marcel_test.compose('down')[1:])
        return 'There was no version before, so the test Marcel is stopped.'
    try:
        _start(docker, before)
        refuse_unless_it_answers(
            docker, 'marcel-test', ADDRESS, commit_in(inspect(docker, 'image', before['marcel-test']))
        )
    except DeployError as failed:
        return f'The version before was put back, but does not answer either: {failed}'
    return 'The version before is back, and answers.'


def main(argv: Sequence[str] | None = None, *, docker: Docker = run_docker) -> int:
    argparse.ArgumentParser().parse_args(argv)
    home = Path.home()

    def work() -> None:
        with one_at_a_time(home):
            deploy(Path(git(Path.cwd(), 'rev-parse', '--show-toplevel')), home, docker)

    return ending(work)


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
