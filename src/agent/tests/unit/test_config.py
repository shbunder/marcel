import json
import re
from pathlib import Path

import pytest

from marcel_agent.config import ConnectionService, Settings


def test_defaults_point_at_claude_and_the_local_gateway() -> None:
    settings = Settings()

    assert settings.model == 'anthropic:claude-opus-5-5'
    assert settings.fallback_model == 'anthropic:claude-opus-4-8'
    assert settings.data_dir == Path('data')
    assert settings.connections_url == 'http://localhost:7430/mcp'
    # Empty: the service at that address is a gateway, which takes each member's own token.
    assert settings.connections_service == ''
    assert settings.compaction_token_threshold == 150_000
    assert settings.max_tokens_per_turn == 400_000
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


def test_side_chats_use_the_main_model_unless_told_otherwise(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().side_chat_model == 'anthropic:claude-opus-5-5'
    assert Settings(model='anthropic:claude-sonnet-5-5').side_chat_model == 'anthropic:claude-sonnet-5-5'
    # Docker passes a setting that was left out as an empty value.
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', '')
    assert Settings().side_chat_model == 'anthropic:claude-opus-5-5'

    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', 'anthropic:claude-haiku-5')
    assert Settings().side_chat_model == 'anthropic:claude-haiku-5'
    assert Settings().model == 'anthropic:claude-opus-5-5'


# More than one connection service (KIT-8).

HARRY = '{"url": "http://harry:7430/mcp", "service": "harry"}'


def test_without_marcel_connections_the_one_service_is_the_one_in_the_two_old_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings().connection_services() == (ConnectionService('http://localhost:7430/mcp', ''),)
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://kit:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'our-family')
    # Docker passes a setting that was left out as an empty value.
    monkeypatch.setenv('MARCEL_CONNECTIONS', '')

    assert Settings().connection_services() == (ConnectionService('http://kit:7430/mcp', 'our-family'),)


def test_marcel_connections_adds_services_after_the_one_in_the_two_old_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://old-harry:7430/mcp')
    monkeypatch.setenv(
        'MARCEL_CONNECTIONS', f'[{HARRY}, {{"url": "https://films.example.org/mcp", "service": "films"}}]'
    )

    assert Settings().connection_services() == (
        ConnectionService('http://old-harry:7430/mcp', ''),
        ConnectionService('http://harry:7430/mcp', 'harry'),
        ConnectionService('https://films.example.org/mcp', 'films'),
    )


@pytest.mark.parametrize(
    'entry', ['{"url": "http://old-harry:7430/mcp"}', '{"url": "http://old-harry:7430/mcp", "service": ""}']
)
def test_an_entry_without_a_service_name_is_reached_with_each_members_token(
    monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://harry:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'harry')
    monkeypatch.setenv('MARCEL_CONNECTIONS', f'[{entry}]')

    assert Settings().connection_services() == (
        ConnectionService('http://harry:7430/mcp', 'harry'),
        ConnectionService('http://old-harry:7430/mcp', ''),
    )


SHAPE = (
    'MARCEL_CONNECTIONS must be a JSON list of connection services, each written as '
    '{"url": "<its MCP address>", "service": "<its name>"}, with the name left out for a service '
    "reached with each member's own connections token."
)


@pytest.mark.parametrize(
    'listed',
    [
        'harry',
        '{"url": "http://harry:7430/mcp"}',
        '[{"url": "http://harry:7430/mcp"',
        '["http://harry:7430/mcp"]',
        '[{"service": "harry"}]',
        '[{"url": 7}]',
        '[{"url": "http://harry:7430/mcp", "service": null}]',
        '[{"url": "http://harry:7430/mcp", "service": "harry", "token": "secret"}]',
        '[{"url": "http://harry:7430/mcp", "name": "harry"}]',
    ],
)
def test_marcel_connections_that_is_not_a_list_of_services_stops_the_start_with_one_sentence(
    monkeypatch: pytest.MonkeyPatch, listed: str
) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS', listed)

    with pytest.raises(ValueError) as refused:
        Settings().connection_services()

    assert str(refused.value) == SHAPE


@pytest.mark.parametrize('url', ['harry:7430/mcp', 'ftp://harry/mcp', 'http:///mcp', '', 'http//harry/mcp'])
def test_a_listed_service_whose_address_is_not_a_web_address_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS', json.dumps([{'url': url, 'service': 'harry'}]))

    with pytest.raises(ValueError) as refused:
        Settings().connection_services()

    assert str(refused.value) == (
        f'MARCEL_CONNECTIONS lists {url!r}, which is not a web address starting with http:// or https://.'
    )


@pytest.mark.parametrize('again', ['http://harry:7430/mcp', 'http://harry:7430/mcp/'])
def test_a_service_listed_twice_stops_the_start(monkeypatch: pytest.MonkeyPatch, again: str) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://harry:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS', json.dumps([{'url': again, 'service': 'harry'}]))

    with pytest.raises(ValueError) as refused:
        Settings().connection_services()

    assert str(refused.value) == 'The connection service at http://harry:7430/mcp is listed twice. List it once.'


def test_two_kit_services_with_the_same_name_stop_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://harry:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'harry')
    monkeypatch.setenv('MARCEL_CONNECTIONS', '[{"url": "http://other:7430/mcp", "service": "harry"}]')

    with pytest.raises(ValueError) as refused:
        Settings().connection_services()

    assert str(refused.value) == (
        "Two connection services are named 'harry'. Each service built with the connection kit needs a name of its own."
    )


def test_two_services_without_a_name_stop_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'http://old-harry:7430/mcp')
    monkeypatch.setenv('MARCEL_CONNECTIONS', f'[{HARRY}, {{"url": "http://second-gateway:7430/mcp"}}]')

    with pytest.raises(ValueError) as refused:
        Settings().connection_services()

    assert str(refused.value) == (
        "Marcel can use one connection service without a name (reached with each member's own connections "
        'token), and both http://old-harry:7430/mcp and http://second-gateway:7430/mcp have none.'
    )


def test_the_two_old_settings_are_taken_as_they_always_were(monkeypatch: pytest.MonkeyPatch) -> None:
    """An existing .env behaves exactly as before: the old address is not checked like a listed one."""
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', 'harry:7430/mcp')

    assert Settings().connection_services() == (ConnectionService('harry:7430/mcp', ''),)


def test_every_setting_the_owner_can_put_in_env_reaches_marcel_agent() -> None:
    # Compose reads .env only to fill in docker-compose.yml: a setting with no line there never
    # reaches the container. PUSH-1's two ids were missed this way on the home server.
    # Looked for upwards, because mutation testing runs the tests from a copy one folder deeper.
    repo = next(folder for folder in Path(__file__).resolve().parents if (folder / 'env.example').is_file())
    offered = set(re.findall(r'^#? ?(MARCEL_[A-Z_]+)=', (repo / 'env.example').read_text(), re.MULTILINE))
    marcel_agents = {f'MARCEL_{name.upper()}' for name in Settings.model_fields}
    compose = (repo / 'docker-compose.yml').read_text()

    missing = sorted(name for name in offered & marcel_agents if f'{name}: ${{{name}:' not in compose)

    assert {'MARCEL_PUSH_KEY_ID', 'MARCEL_TIMEZONE'} <= offered & marcel_agents
    assert missing == []
