"""Settings, read from MARCEL_* environment variables.

The Anthropic API key is not here: the model library reads ANTHROPIC_API_KEY itself.
"""

from pathlib import Path
from typing import Self

from pydantic import PositiveFloat, PositiveInt, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='MARCEL_', extra='ignore')

    model: str = 'anthropic:claude-opus-5-5'
    # The model side chats are answered by (ADR-017), for example a lighter one. Empty: the same
    # model as the main conversation.
    side_chat_model: str = ''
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
    # The connection service: marcel-conn, or a family's own service built with the connection kit.
    # Marcel knows this address and nothing else about connections.
    connections_url: str = 'http://localhost:7430/mcp'
    # The name of the kit service at that address (the name it was made with: Service('<name>', ...)).
    # Set, Marcel sends it a signed note naming the member on every call. Empty, the service is
    # marcel-conn, and Marcel sends it the member's own connections token instead.
    connections_service: str = ''
    # Older history is summarised once a conversation grows past this many tokens.
    compaction_token_threshold: int = 150_000
    # Stops one runaway turn, whatever the member's daily budget is.
    max_tokens_per_turn: int = 400_000
    # Ends a turn that is still not finished after this long. Without it, a model or a tool
    # that never answers would keep that member from sending another message.
    max_seconds_per_turn: PositiveFloat = 900

    @model_validator(mode='after')
    def _side_chats_use_the_main_model_unless_told(self) -> Self:
        if not self.side_chat_model:
            self.side_chat_model = self.model
        return self
