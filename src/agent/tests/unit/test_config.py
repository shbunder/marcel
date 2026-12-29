import re
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from marcel_agent.config import ConnectionService, NoSpendingAllowedError, Settings


@pytest.fixture(autouse=True)
def _the_default_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about Marcel's defaults: not the model a test run or the shell names."""
    monkeypatch.delenv('MARCEL_MODEL', raising=False)
    monkeypatch.delenv('MARCEL_CONNECTIONS_SERVICE', raising=False)


def test_defaults_point_at_claude_and_the_local_service() -> None:
    settings = Settings()

    assert settings.model == 'anthropic:claude-opus-5-5'
    assert settings.fallback_model == 'anthropic:claude-opus-4-8'
    assert settings.data_dir == Path('data')
    assert settings.connections_url == 'http://localhost:7430/mcp'
    # Empty until the family names its service: connection_service() refuses that.
    assert settings.connections_service == ''
    assert settings.compaction_token_threshold == 150_000
    assert settings.max_usd_per_turn == Decimal('5')
    assert settings.job_model == 'anthropic:claude-sonnet-5-5'
    assert settings.max_usd_per_job == Decimal('0.50')
    assert settings.backup_dir == Path('backups')
    assert settings.backups_to_keep == 14
    assert settings.public_url == ''
    assert settings.max_seconds_per_turn == 900
    assert settings.timezone == 'UTC'


def test_settings_come_from_marcel_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_MODEL', 'anthropic:claude-sonnet-5-5')
    monkeypatch.setenv('MARCEL_DATA_DIR', '/var/lib/marcel')
    monkeypatch.setenv('MARCEL_SOMETHING_UNKNOWN', 'ignored')

    settings = Settings()

    assert settings.model == 'anthropic:claude-sonnet-5-5'
    assert settings.data_dir == Path('/var/lib/marcel')


def test_variables_without_the_marcel_prefix_are_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MODEL', 'something-else')

    assert Settings().model == 'anthropic:claude-opus-5-5'


def test_at_least_one_day_of_backups_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_BACKUPS_TO_KEEP', '0')

    with pytest.raises(ValueError, match='backups_to_keep'):
        Settings()


@pytest.mark.parametrize('seconds', ['0', '-5'])
def test_a_turn_must_be_given_some_time(monkeypatch: pytest.MonkeyPatch, seconds: str) -> None:
    monkeypatch.setenv('MARCEL_MAX_SECONDS_PER_TURN', seconds)

    with pytest.raises(ValueError, match='max_seconds_per_turn'):
        Settings()


@pytest.mark.parametrize('amount', ['0', '-1'])
@pytest.mark.parametrize('setting', ['MARCEL_MAX_USD_PER_TURN', 'MARCEL_MAX_USD_PER_JOB', 'MARCEL_MAX_USD_PER_TASK'])
def test_a_message_and_a_job_must_be_allowed_to_cost_something(
    monkeypatch: pytest.MonkeyPatch, setting: str, amount: str
) -> None:
    monkeypatch.setenv(setting, amount)

    with pytest.raises(NoSpendingAllowedError) as refused:
        Settings()

    assert str(refused.value) == (
        f'{setting} is {amount}, but it must be more than 0 dollars: change it in .env.local and start Marcel again.'
    )


def test_the_fallback_model_follows_the_main_models_provider_unless_told(monkeypatch: pytest.MonkeyPatch) -> None:
    # MODEL-1: a family on another provider needs no Anthropic key for the fallback either.
    assert Settings().fallback_model == 'anthropic:claude-opus-4-8'
    assert Settings(model='anthropic:claude-sonnet-5-5').fallback_model == 'anthropic:claude-opus-4-8'
    assert Settings(model='openai:gpt-5').fallback_model == ''
    assert Settings(model='test').fallback_model == ''
    # Docker passes a setting that was left out as an empty value: the default for the provider.
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', '')
    assert Settings().fallback_model == 'anthropic:claude-opus-4-8'
    assert Settings(model='google:gemini-2.5-pro').fallback_model == ''

    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    assert Settings().fallback_model == ''
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'openai:gpt-5-mini')
    assert Settings().fallback_model == 'openai:gpt-5-mini'


def test_the_fallback_follows_the_main_model_not_the_side_chat_model() -> None:
    assert Settings(model='openai:gpt-5', side_chat_model='anthropic:claude-haiku-5-5').fallback_model == ''
    assert Settings(side_chat_model='openai:gpt-5-mini').fallback_model == 'anthropic:claude-opus-4-8'


def test_side_chats_use_the_main_model_unless_told_otherwise(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().side_chat_model == 'anthropic:claude-opus-5-5'
    assert Settings(model='anthropic:claude-sonnet-5-5').side_chat_model == 'anthropic:claude-sonnet-5-5'
    # Docker passes a setting that was left out as an empty value.
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', '')
    assert Settings().side_chat_model == 'anthropic:claude-opus-5-5'

    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', 'anthropic:claude-haiku-5')
    assert Settings().side_chat_model == 'anthropic:claude-haiku-5'
    assert Settings().model == 'anthropic:claude-opus-5-5'


def test_jobs_use_claude_sonnet_for_a_family_on_claude_and_else_the_main_model_unless_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings(model='anthropic:claude-opus-4-8').job_model == 'anthropic:claude-sonnet-5-5'
    # A family on another provider needs no Anthropic key for its jobs either (MODEL-1).
    assert Settings(model='openai:gpt-5').job_model == 'openai:gpt-5'
    # Docker passes a setting that was left out as an empty value.
    monkeypatch.setenv('MARCEL_JOB_MODEL', '')
    assert Settings().job_model == 'anthropic:claude-sonnet-5-5'

    monkeypatch.setenv('MARCEL_JOB_MODEL', 'anthropic:claude-haiku-5-5')
    monkeypatch.setenv('MARCEL_MAX_USD_PER_JOB', '0.25')
    assert Settings().job_model == 'anthropic:claude-haiku-5-5'
    assert Settings().max_usd_per_job == Decimal('0.25')
    assert Settings().model == 'anthropic:claude-opus-5-5'


# The one connection service: its address and its name.

ONE_SERVICE = (
    'MARCEL_CONNECTIONS is no longer read: Marcel uses one connection service, named by MARCEL_CONNECTIONS_URL and '
    'MARCEL_CONNECTIONS_SERVICE. Remove MARCEL_CONNECTIONS from .env.local and start again.'
)


def test_the_one_connection_service_is_the_address_and_the_name_in_the_two_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://kit:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'our-family')
    # Docker passes a setting that was left out as an empty value.
    monkeypatch.setenv('MARCEL_CONNECTIONS', '')

    assert Settings().connection_service() == ConnectionService('http://kit:7430/mcp', 'our-family')


def test_marcel_connections_stops_the_start_with_one_sentence_saying_what_to_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://kit:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'our-family')
    monkeypatch.setenv('MARCEL_CONNECTIONS', '[{"url": "http://harry:7430/mcp", "service": "harry"}]')

    with pytest.raises(ValueError) as refused:
        Settings().connection_service()

    assert str(refused.value) == ONE_SERVICE


@pytest.mark.parametrize('name', ['', '   '])
def test_a_service_without_a_name_stops_the_start_with_one_sentence(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://kit:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', name)

    with pytest.raises(ValueError) as refused:
        Settings().connection_service()

    assert str(refused.value) == (
        "MARCEL_CONNECTIONS_SERVICE is empty. Name the family's connection service as it was built "
        "(serve('<name>', ...)) in MARCEL_CONNECTIONS_SERVICE."
    )


def _repo() -> Path:
    # Searched for, not counted: mutation testing runs the tests from a copy one folder deeper.
    return next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())


REPO = _repo()

# Settings Marcel keeps to itself: the image sets the folders, and the rest are tuned in code.
# Every other setting is the owner's to change, and has a line in the committed .env (SETTINGS-1).
INTERNAL = {
    'data_dir',
    'backup_dir',
    'backups_to_keep',
    'push_topic',
    'compaction_token_threshold',
    'max_usd_per_turn',
}
OWNERS_SETTINGS = {f'MARCEL_{name.upper()}' for name in Settings.model_fields if name not in INTERNAL}


def _committed_env() -> dict[str, str]:
    """The committed .env, line by line: blank, a comment, or `export NAME=value`."""
    committed: dict[str, str] = {}
    for line in (REPO / '.env').read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        assert line.startswith('export '), f'{line!r} does not start with "export "'
        name, _, value = line.removeprefix('export ').partition('=')
        committed[name] = value
    return committed


def test_the_committed_env_lists_what_the_owner_may_change_and_no_secret() -> None:
    committed = _committed_env()

    assert 'MARCEL_PUSH_KEY_ID' in OWNERS_SETTINGS
    assert committed.keys() == OWNERS_SETTINGS | {'ANTHROPIC_API_KEY', 'MARCEL_DATA_FOLDER', 'MARCEL_BACKUP_FOLDER'}
    # Secrets and this family's own ids go in .env.local, which git keeps out.
    assert committed['ANTHROPIC_API_KEY'] == ''
    assert committed['MARCEL_PUSH_KEY_ID'] == committed['MARCEL_PUSH_TEAM_ID'] == ''


def test_the_committed_env_names_the_two_folders_on_the_server() -> None:
    committed = _committed_env()

    # Plain folders in the home folder of whoever runs Marcel, so they can be opened without root.
    assert committed['MARCEL_DATA_FOLDER'] == '${HOME}/.marcel'
    assert committed['MARCEL_BACKUP_FOLDER'] == '${HOME}/marcel-backups'


def test_marcel_agent_starts_from_the_committed_values_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in _committed_env().items():
        # The shell and Docker Compose both take the quotes off a quoted value.
        monkeypatch.setenv(name, value.strip("'"))

    settings = Settings()

    assert settings.timezone == 'Europe/Brussels'
    assert settings.side_chat_model == settings.model == 'anthropic:claude-opus-5-5'
    assert settings.fallback_model == 'anthropic:claude-opus-4-8'
    assert settings.job_model == 'anthropic:claude-sonnet-5-5'
    assert settings.max_usd_per_job == Decimal('0.50')
    assert settings.max_seconds_per_turn == 900
    assert settings.connection_service() == ConnectionService('http://host.docker.internal:7440/mcp', 'harry')
    # The image puts the data and the backups in its own folders; the committed file leaves them there.
    assert settings.data_dir == Path('data')


def test_the_guide_names_the_connection_services_port_that_the_committed_env_has() -> None:
    guide = (REPO / 'docs/running-on-a-home-server.md').read_text()
    port = urlsplit(_committed_env()['MARCEL_CONNECTIONS_URL']).port

    assert re.findall(r'The default is port (\d+) on the server', guide) == [str(port)]


def test_marcel_agent_reads_the_committed_env_and_then_the_local_one() -> None:
    compose = (REPO / 'docker-compose.yml').read_text()
    marcel_agent = compose.split('\n  marcel-agent:\n')[1].split('\nvolumes:')[0]

    # .env.local comes second, so its values win. A server without one still starts.
    assert '    env_file:\n      - path: .env\n      - path: .env.local\n        required: false\n' in marcel_agent
    # A setting written into docker-compose.yml would be taken over both files; only the two
    # folders are, because Docker Compose needs them to mount, before the container exists.
    assert re.findall(r'\$\{((?:MARCEL|ANTHROPIC)_\w+)', marcel_agent) == ['MARCEL_DATA_FOLDER', 'MARCEL_BACKUP_FOLDER']


def test_marcel_agent_keeps_its_data_in_a_folder_on_the_server_that_docker_does_not_make() -> None:
    compose = (REPO / 'docker-compose.yml').read_text()

    # A folder, not a Docker volume: the owner can open it, and removing Docker's volumes cannot
    # remove it. Docker must not create it if it is missing: it would belong to root, and Marcel
    # could not write to it. Starting fails instead, and the guide says to create it first.
    assert (
        '      - type: bind\n'
        '        source: ${MARCEL_DATA_FOLDER:-${HOME}/.marcel}\n'
        '        target: /data\n'
        '        bind:\n'
        '          create_host_path: false\n'
    ) in compose
    assert 'marcel-data' not in compose
    assert '\nvolumes:' not in compose


def test_a_helpers_task_may_take_five_dollars_or_twenty_minutes_unless_told(monkeypatch: pytest.MonkeyPatch) -> None:
    """The owner's answers to questions 33 and 34 (MAR-278)."""
    unset = Settings()
    monkeypatch.setenv('MARCEL_MAX_USD_PER_TASK', '2')
    monkeypatch.setenv('MARCEL_MAX_SECONDS_PER_TASK', '60')
    monkeypatch.setenv('MARCEL_HELPER_MODEL', 'anthropic:claude-haiku-5-5')
    told = Settings()

    assert (unset.max_usd_per_task, unset.max_seconds_per_task, unset.helper_model) == (Decimal('5'), 1200, '')
    assert (told.max_usd_per_task, told.max_seconds_per_task) == (Decimal('2'), 60)
    assert told.helper_model == 'anthropic:claude-haiku-5-5'
