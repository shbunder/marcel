"""The template a family copies to start its own connection service: `template/`.

It is a separate project, with its own `pyproject.toml` that takes the kit from Marcel's git
repository. The proof that it works: copy it to a fresh folder, point its kit at this one, install
it the way a family does (`uv sync`), and run its own tests there. Its settings files are checked
too: every setting the kit reads is in `settings.env` with a safe default, and no secret is.
"""

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from marcel_kit import caller, kept

KIT = Path(__file__).resolve().parents[1]
TEMPLATE = KIT / 'template'
SETTINGS = {caller.AGENT_KEYS, caller.PERSONAL_TOKENS, kept.SECRET_KEY, kept.DATA}
SECRETS = {caller.PERSONAL_TOKENS, kept.SECRET_KEY}
MARCEL = 'https://github.com/shbunder/marcel'


def written(file: str) -> str:
    return (TEMPLATE / file).read_text()


def test_the_templates_own_tests_pass_when_installed_against_this_kit(tmp_path: Path) -> None:
    family = tmp_path / 'our-family'
    shutil.copytree(TEMPLATE, family, ignore=shutil.ignore_patterns('.venv', '__pycache__', '*_cache', 'uv.lock'))
    # The one change: the kit from this folder, as it is now, in place of the tag on GitHub.
    pyproject = family / 'pyproject.toml'
    pyproject.write_text(re.sub(r'(?m)^marcel-kit = \{.*\}$', f'marcel-kit = {{ path = "{KIT}" }}', written_toml()))

    # Offline: every library is already in uv's cache from installing the kit, so nothing is fetched.
    environ = {key: value for key, value in os.environ.items() if not key.startswith(('VIRTUAL_ENV', 'MARCEL_'))}
    for step in (
        ['uv', 'sync', '--offline', '--quiet'],
        ['uv', 'run', '--offline', 'pytest', '-p', 'no:cacheprovider'],
    ):
        done = subprocess.run(step, cwd=family, env=environ, capture_output=True, text=True, check=False)
        assert done.returncode == 0, f'{" ".join(step)} failed:\n{done.stdout}\n{done.stderr}'
    assert re.search(r'\b6 passed\b', done.stdout), done.stdout


def written_toml() -> str:
    return written('pyproject.toml')


def test_the_template_takes_the_kit_from_marcels_repository_pinned_to_a_tag() -> None:
    project = tomllib.loads(written_toml())

    assert 'marcel-kit' in project['project']['dependencies']
    assert project['tool']['uv']['sources']['marcel-kit'] == {
        'git': MARCEL,
        'subdirectory': 'src/kit',
        'tag': 'kit-0.1.0',
    }


def test_the_tag_names_the_kits_own_version() -> None:
    kit = tomllib.loads((KIT / 'pyproject.toml').read_text())['project']['version']
    template = tomllib.loads(written_toml())['tool']['uv']['sources']['marcel-kit']['tag']

    assert template == f'kit-{kit}'


def settings_in(env: str) -> dict[str, str | None]:
    """Each setting named in the file: its value, or None when the line is there but commented out."""
    found: dict[str, str | None] = {}
    for line in env.splitlines():
        if match := re.fullmatch(r'(#\s*)?([A-Z][A-Z0-9_]*)=(.*)', line.strip()):
            commented, name, value = match.groups()
            found[name] = None if commented else value
    return found


def test_settings_env_names_every_setting_the_kit_reads_with_a_safe_default() -> None:
    settings = settings_in(written('settings.env'))

    assert set(settings) == SETTINGS
    assert settings[kept.DATA] == '/data'
    # Empty is no one: no token is let in, and without the key the service refuses to start.
    assert {settings[name] for name in SECRETS} == {''}
    # The door refuses to start on an empty key set, so it stays commented out until it is given.
    assert settings[caller.AGENT_KEYS] is None


def test_secrets_go_in_env_local_which_git_keeps_out() -> None:
    ignored = written('.gitignore').splitlines()

    assert '.env.local' in ignored
    assert 'settings.env' not in ignored
    assert '.env.local' in written('settings.env')


def test_compose_reads_env_local_after_env_and_joins_marcels_network() -> None:
    compose = written('compose.yml')

    assert compose.index('path: settings.env\n') < compose.index('path: .env.local')
    assert 'name: marcel_default' in compose
    assert 'external: true' in compose
