"""The template a family copies to start its own connection service: `template/`.

It is a separate project, with its own `pyproject.toml` that takes the kit from Marcel's git
repository. The proof that it works: copy it to a fresh folder, point its kit at this one, install
it the way a family does (`uv sync`), and run its own tests there. Its settings files are checked
too: every setting the kit reads is in `settings.env` with a safe default, and no secret is.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from marcel_kit import browser, caller, clock, gate, kept

KIT = Path(__file__).resolve().parents[1]
TEMPLATE = KIT / 'template'
SETTINGS = {
    caller.AGENT_KEYS,
    caller.PERSONAL_TOKENS,
    kept.SECRET_KEY,
    kept.DATA,
    clock.TIME_ZONE,
    browser.BROWSER,
    browser.GATE,
    gate.HOME,
    gate.ORDERS,
}
SECRETS = {caller.PERSONAL_TOKENS, kept.SECRET_KEY}
MARCEL = 'https://github.com/shbunder/marcel'


def written(file: str) -> str:
    return (TEMPLATE / file).read_text()


def test_the_templates_own_tests_pass_when_installed_against_this_kit(tmp_path: Path) -> None:
    family = tmp_path / 'our-family'
    shutil.copytree(TEMPLATE, family, ignore=shutil.ignore_patterns('.venv', '__pycache__', '*_cache', 'uv.lock'))
    # Run with this kit's own installed Python, so the template is tried against the kit as it is
    # now and nothing is fetched. (Resolving the template's own libraries offline needs the
    # package index, which a fresh CI machine's cache does not hold; installing it from GitHub at
    # its tag is shown in the guide and was proven by hand for KIT-5.)
    environ = {key: value for key, value in os.environ.items() if not key.startswith('MARCEL_')}
    step = [sys.executable, '-m', 'pytest', '-p', 'no:cacheprovider']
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
        'tag': 'kit-0.6.0',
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
    # Empty is UTC: the family sets its own time zone.
    assert settings[clock.TIME_ZONE] == ''
    # Where compose.yml puts the browser and its gate; the gate finds the home's own address itself.
    assert settings[browser.BROWSER] == browser.BROWSER_ADDRESS
    assert settings[browser.GATE] == browser.GATE_ADDRESS
    assert settings[gate.ORDERS] == gate.ORDERS_AT
    assert settings[gate.HOME] == ''
    # Empty is no one: no token is let in, and without the key the service refuses to start.
    assert {settings[name] for name in SECRETS} == {''}
    # The door refuses to start on an empty key set, so it stays commented out until it is given.
    assert settings[caller.AGENT_KEYS] is None


def test_secrets_go_in_env_local_which_git_keeps_out() -> None:
    ignored = written('.gitignore').splitlines()

    assert '.env.local' in ignored
    assert 'settings.env' not in ignored
    assert '.env.local' in written('settings.env')


def test_each_of_the_templates_connectors_has_its_own_icon() -> None:
    spec = importlib.util.spec_from_file_location('template_service', TEMPLATE / 'service.py')
    assert spec is not None and spec.loader is not None
    template = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(template)

    icons = {connector.id: connector.png for connector in template.service.connectors}

    assert icons == {name: (TEMPLATE / f'{name}.png').read_bytes() for name in ('notes', 'library')}


def test_the_image_takes_the_connectors_icons_along() -> None:
    assert 'COPY service.py *.png ./\n' in written('Dockerfile')


def test_the_image_holds_what_the_browsers_library_does_not_start_without() -> None:
    assert ' libatomic1 ' in written('Dockerfile')


def test_compose_reads_env_local_after_env_and_joins_marcels_network() -> None:
    compose = written('compose.yml')

    assert compose.index('path: settings.env\n') < compose.index('path: .env.local')
    assert 'name: marcel_default' in compose
    assert 'external: true' in compose


def services() -> dict[str, str]:
    """What compose.yml says of each of its services."""
    told = written('compose.yml').split('\nservices:\n')[1].split('\nnetworks:\n')[0]
    names = re.split(r'^  (\S+):$', told, flags=re.MULTILINE)
    return dict(zip(names[1::2], names[2::2], strict=True))


def networks(service: str) -> set[str]:
    return set(re.findall(r'^      - (\S+)$', services()[service].split('    networks:\n')[1], flags=re.MULTILINE))


def test_the_browser_stands_only_on_networks_that_lead_nowhere() -> None:
    told = written('compose.yml').split('\nnetworks:\n')[1]

    assert networks('browser') == {'to-browser', 'to-gate'}
    for name in networks('browser'):
        assert (
            f'  {name}:\n    internal: true\n    driver_opts:\n'
            '      com.docker.network.bridge.gateway_mode_ipv4: isolated\n'
        ) in told


def test_the_gate_is_the_way_out_and_has_no_secret_and_no_way_to_marcel() -> None:
    gate_service = services()['gate']

    assert networks('gate') == {'to-gate', 'way-out'}
    assert 'marcel_kit.gate' in gate_service
    assert '.env.local' not in re.sub('#.*', '', gate_service)
    assert networks('family-kit') == {'marcel', 'to-browser'}


def test_the_service_and_the_gate_share_the_socket_for_orders_and_the_browser_does_not_have_it() -> None:
    """Whoever has it can say yes to a sending."""
    have = {name for name, told in services().items() if 'gate-orders:/gate' in told}

    assert have == {'family-kit', 'gate'}
    assert 'volumes:' not in services()['browser']


@pytest.mark.parametrize('service', ['browser', 'gate'])
def test_the_browser_and_its_gate_start_only_when_asked_for_and_may_do_little(service: str) -> None:
    told = services()[service]

    assert 'profiles: ["browser"]' in told
    assert 'read_only: true' in told
    assert 'cap_drop: [ALL]' in told
    assert '"no-new-privileges:true"' in told


def test_the_browsers_image_holds_the_playwright_the_kit_asks_for() -> None:
    asked = re.search(r'"playwright==([\d.]+)"', (TEMPLATE.parent / 'pyproject.toml').read_text())
    image = written('browser/Dockerfile')

    assert asked is not None
    assert f'FROM mcr.microsoft.com/playwright/python:v{asked[1]}-noble\n' in image
    assert f'playwright=={asked[1]}\n' in image
    assert 'USER pwuser\n' in image
