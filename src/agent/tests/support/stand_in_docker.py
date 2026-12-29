"""Stands in for the docker program, for the tests of the two deploys. It keeps images and containers the way
docker does, and reads the compose files it is given, so a test can say which version runs at the end."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from factory.deploying import DeployError
from factory.image import COMMIT


class _Compose(yaml.SafeLoader):
    """Knows compose's own two marks, which plain YAML does not."""


_Compose.add_constructor('!reset', lambda _loader, _node: None)
_Compose.add_constructor('!override', lambda loader, node: loader.construct_sequence(node, deep=True))

type Image = dict[str, Any]
type Container = dict[str, Any]


class StandInDocker:
    def __init__(self) -> None:
        self.images: dict[str, Image] = {}
        self.containers: dict[str, Container] = {}
        self.asked: list[str] = []
        self.does_not_start: set[str] = set()
        """The commits whose Marcel stops as soon as it starts."""
        self.says_another_commit = False
        self.members = 'ann: Ann, owner, no daily limit\nben: Ben, member, no daily limit\n'
        self.members_of: dict[str, str] = {}
        """What a version, by its commit, prints instead."""
        self.copies = 'Backed up to {}/2026-12-24, files: 3\n'
        self.refuses: dict[str, DeployError] = {}
        """By words in the command: what docker says instead."""
        self.volumes = {'/data': '/home/ann/.marcel', '/backup': '/home/ann/marcel-backups'}

    # What a test sets up and looks at.

    def add_image(self, name: str, commit: str, *, labelled: bool = True) -> str:
        labels = {COMMIT: commit} if labelled else None
        env = ['PATH=/bin', *([f'MARCEL_COMMIT={commit}'] if commit else [])]
        self.images[name] = {'Id': f'sha256:{len(self.images):08d}{name}', 'Config': {'Labels': labels, 'Env': env}}
        return self.images[name]['Id']

    def runs(self, container: str) -> str:
        """The commit this container runs, or an empty text when it is not up."""
        found = self.containers.get(container)
        if not found or not found['up']:
            return ''
        return self._commit(self.image(found['Image']))

    def image(self, name: str) -> Image:
        for known, image in self.images.items():
            if name in (known, image['Id']):
                return image
        raise DeployError(f'no such image: {name}')

    def well(self, address: str) -> bool:
        return any(container['up'] and container['address'] == address for container in self.containers.values())

    def did(self, words: str) -> list[str]:
        return [command for command in self.asked if words in command]

    @staticmethod
    def _commit(image: Image) -> str:
        env = image['Config']['Env']
        return next((line.partition('=')[2] for line in env if line.startswith('MARCEL_COMMIT=')), '')

    # What the commands do.

    def __call__(self, words: Sequence[str]) -> str:
        command = ' '.join(words)
        self.asked.append(command)
        for part, refusal in self.refuses.items():
            if part in command:
                raise refusal
        match list(words):
            case ['compose', *rest]:
                return self._compose(rest)
            case ['logs', *_, name]:
                return f'{self._container(name)["log"]}\nmore\n'
            case ['container', 'inspect', name]:
                return json.dumps([self._container(name)])
            case ['ps', *_] | ['version']:
                return ''
            case _:
                return self._with_images(words)

    def _with_images(self, words: Sequence[str]) -> str:
        match list(words):
            case ['image', 'inspect', name]:
                return json.dumps([self.image(name)])
            case ['build', *_, '--tag', name, _folder]:
                self.add_image(name, next(word for word in words if word.startswith('MARCEL_COMMIT='))[14:])
            case ['tag', old, new]:
                self.images[new] = self.image(old)
            case ['images', '--format', _, repository]:
                return '\n'.join(name.split(':')[1] for name in self.images if name.split(':')[0] == repository)
            case ['rmi', '--no-prune', name]:
                del self.images[name]
            case _:
                raise AssertionError(f'The stand-in does not know: docker {" ".join(words)}')
        return ''

    def _container(self, name: str) -> Container:
        for known, container in self.containers.items():
            if name in (known, container['Id']):
                return container
        raise DeployError(f'no such container: {name}')

    def _compose(self, words: list[str]) -> str:
        files = []
        while words[0] in ('-p', '-f'):
            if words[0] == '-f':
                files.append(words[1])
            words = words[2:]
        services = self._services(files)
        match words:
            case ['up', *_]:
                self._up(services, words)
            case ['down']:
                self.containers = {}
            case ['ps', '--all', '--quiet', service]:
                return self.containers.get(service, {}).get('Id', '')
            case ['port', service, '7420']:
                return f'{self.containers[service]["address"]}\n'
            case ['config', '--format', 'json']:
                mounts = [{'target': target, 'source': source} for target, source in self.volumes.items()]
                return json.dumps({'services': {'marcel-agent': {'volumes': mounts}}})
            case ['run', *_] | ['exec', *_]:
                return self._inside(services, words)
        return ''

    @staticmethod
    def _services(files: list[str]) -> dict[str, dict[str, Any]]:
        services: dict[str, dict[str, Any]] = {}
        for file in files:
            for name, service in yaml.load(Path(file).read_text(), _Compose)['services'].items():
                services[name] = services.get(name, {}) | service
        return services

    def _up(self, services: dict[str, dict[str, Any]], words: list[str]) -> None:
        assert '--no-build' in words
        assert words[words.index('--pull') + 1] == 'never'
        for service, meant in services.items():
            image = self.image(meant['image'])
            commit = self._commit(image)
            name = meant.get('container_name', service)
            self.containers[name] = self.container(image['Id'], commit, meant['ports'][0] if 'ports' in meant else '')
            if commit in self.does_not_start:
                self.containers[name]['up'] = False
                raise DeployError(f'container {name} is unhealthy')

    def container(self, image: str, commit: str, port: str = '', *, folder: str = '') -> Container:
        old = self.containers.get('marcel-agent', {'Config': {'Labels': {}, 'Env': []}})
        said = 'another' if self.says_another_commit else commit or 'not known'
        return {
            'Id': f'id-{len(self.asked)}-{port}',
            'Image': image,
            'Created': datetime.now(UTC).isoformat(),
            'Config': {
                'Labels': {'com.docker.compose.project.working_dir': folder} if folder else old['Config']['Labels'],
                'Env': old['Config']['Env'],
            },
            'Mounts': [{'Destination': target, 'Source': source} for target, source in self.volumes.items()],
            'address': port.removesuffix(':7420'),
            'log': f'INFO marcel_agent.main: marcel-agent starts, commit {said}',
            'up': True,
        }

    def _inside(self, services: dict[str, dict[str, Any]], words: list[str]) -> str:
        if 'marcel_agent.backup' in words:
            (place,) = [word.partition('=')[2] for word in words if word.startswith('MARCEL_BACKUP_DIR=')]
            return self.copies.format(place)
        if words[-2:] == ['marcel_agent.members', 'list']:
            return self.members_of.get(self.runs('marcel-agent') if words[0] == 'exec' else '', self.members)
        return ''
