from pathlib import Path

import pytest

from marcel_agent.config import Settings


def test_defaults_point_at_claude_and_the_local_gateway() -> None:
    settings = Settings()

    assert settings.model == 'anthropic:claude-opus-5-5'
    assert settings.fallback_model == 'anthropic:claude-opus-4-8'
    assert settings.data_dir == Path('data')
    assert settings.connections_url == 'http://localhost:7430/mcp'
    # Empty: the service at that address is marcel-conn, which takes each member's own token.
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
