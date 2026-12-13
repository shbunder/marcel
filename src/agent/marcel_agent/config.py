"""Settings, read from MARCEL_* environment variables.

The Anthropic API key is not here: the model library reads ANTHROPIC_API_KEY itself.
"""

from pathlib import Path

from pydantic import PositiveFloat, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='MARCEL_', extra='ignore')

    model: str = 'anthropic:claude-opus-5-5'
    # Used when the main model refuses or is unavailable. Empty string turns the fallback off.
    fallback_model: str = 'anthropic:claude-opus-4-8'
    # Where the family lives, as a time zone name such as Europe/Brussels. Marcel is told the
    # day and the hour in this zone.
    timezone: str = 'UTC'
    # Where the family file, conversations and memory live.
    data_dir: Path = Path('data')
    # Where the nightly copies of the data folder go, one folder per day, and how many days are kept.
    backup_dir: Path = Path('backups')
    backups_to_keep: PositiveInt = 14
    # The address phones reach this backend at, for example https://marcel.example.org.
    # Needed to make a pairing link when a member is added.
    public_url: str = ''
    # The connections gateway (Harry). Marcel knows this address and nothing else about connections.
    connections_url: str = 'http://localhost:7430/mcp'
    # Older history is summarised once a conversation grows past this many tokens.
    compaction_token_threshold: int = 150_000
    # Stops one runaway turn, whatever the member's daily budget is.
    max_tokens_per_turn: int = 400_000
    # Ends a turn that is still not finished after this long. Without it, a model or a tool
    # that never answers would keep that member from sending another message.
    max_seconds_per_turn: PositiveFloat = 900
