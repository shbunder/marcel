"""Settings, read from MARCEL_* environment variables.

The Anthropic API key is not here: the model library reads ANTHROPIC_API_KEY itself.
"""

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Self

from pydantic import PositiveFloat, PositiveInt, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class ConnectionService:
    """The family's one connection service: its MCP address, and the name it was built with."""

    url: str
    service: str


FALLBACKS = {'anthropic': 'anthropic:claude-opus-4-8'}
"""The fallback a family gets when it sets none, by the main model's provider. A provider not here gets none."""

JOB_MODELS = {'anthropic': 'anthropic:claude-sonnet-5-5'}
"""The model jobs run on when a family sets none, by the main model's provider: a cheaper one, because jobs
repeat and nobody watches them (JOB-4). A provider not here gets the main model."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='MARCEL_', extra='ignore')

    model: str = 'anthropic:claude-opus-5-5'
    # The model side chats are answered by (ADR-017), for example a lighter one. Empty: the same
    # model as the main conversation.
    side_chat_model: str = ''
    # Used when the main model cannot answer (agent.py, _fallback). Empty: the default for the main model's
    # provider (FALLBACKS), so a family on another provider needs no Anthropic key. `none` turns it off.
    fallback_model: str = ''
    # The model jobs run on (JOB-4). Empty: the default for the main model's provider (JOB_MODELS), so a
    # family on another provider needs no Anthropic key.
    job_model: str = ''
    # The model a helper works with that does a task in the browser (MAR-278). Empty: the model of the
    # conversation, or of the job, that asked for it.
    helper_model: str = ''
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
    # The one line the pairing page shows a member who taps the link in Messages, on how to get the app, for
    # example where to install it. Empty: the page shows no such line.
    get_the_app: str = ''
    # The family's connection service, built with the connection kit (ADR-016). Marcel knows this
    # address and nothing else about connections.
    connections_url: str = 'http://localhost:7430/mcp'
    # The name it was built with (serve('<name>', ...)). Marcel sends it a signed proof naming the
    # member on every call, for that name.
    connections_service: str = ''
    # Apple's push service (PUSH-1): the key's id and the developer team's id, from the Apple developer
    # account. The key itself is the file apple-push-key.p8 in the data folder. Empty: no notifications.
    push_key_id: str = ''
    push_team_id: str = ''
    # The app, as Apple knows it: its bundle id.
    push_topic: str = 'com.shbunder.marcel'
    # Older history is summarised once a conversation grows past this many tokens.
    compaction_token_threshold: int = 150_000
    # Stops one runaway message, whatever the member's daily budget is: the dollars it costs in model calls,
    # where tokens read from the prompt cache cost a tenth of the rest (AUDIT-2).
    max_usd_per_turn: Decimal = Decimal('5')
    # The same for one run of a job (JOB-4). What it spends counts in its member's daily limit too.
    max_usd_per_job: Decimal = Decimal('0.50')
    # Ends a turn that is still not finished after this long. Without it, a model or a tool
    # that never answers would keep that member from sending another message.
    max_seconds_per_turn: PositiveFloat = 900
    # One task of a helper, such as one in the browser (MAR-278): at either, whichever comes first, Marcel asks
    # whether to go on. The dollars count in the member's daily limit too, and the message's own clock stands still.
    max_usd_per_task: Decimal = Decimal('5')
    max_seconds_per_task: PositiveFloat = 1200

    @model_validator(mode='after')
    def _side_chats_use_the_main_model_unless_told(self) -> Self:
        if not self.side_chat_model:
            self.side_chat_model = self.model
        return self

    @model_validator(mode='after')
    def _the_fallback_follows_the_main_models_provider_unless_told(self) -> Self:
        if self.fallback_model == 'none':
            self.fallback_model = ''
        elif not self.fallback_model:
            self.fallback_model = FALLBACKS.get(self.model.partition(':')[0], '')
        return self

    @model_validator(mode='after')
    def _the_job_model_follows_the_main_models_provider_unless_told(self) -> Self:
        if not self.job_model:
            self.job_model = JOB_MODELS.get(self.model.partition(':')[0], self.model)
        return self

    @model_validator(mode='after')
    def _a_message_and_a_job_may_cost_something(self) -> Self:
        for setting, dollars in (
            ('MARCEL_MAX_USD_PER_TURN', self.max_usd_per_turn),
            ('MARCEL_MAX_USD_PER_JOB', self.max_usd_per_job),
            ('MARCEL_MAX_USD_PER_TASK', self.max_usd_per_task),
        ):
            if dollars <= 0:
                raise NoSpendingAllowedError(
                    f'{setting} is {dollars}, but it must be more than 0 dollars: change it in .env.local and '
                    'start Marcel again.'
                )
        return self

    def connection_service(self) -> ConnectionService:
        """The family's one connection service. Refused with one sentence when a setting is left over
        from before one service only, or when it has no name."""
        # Not a setting any more: read here only to refuse a file that still has it.
        if os.environ.get('MARCEL_CONNECTIONS'):
            raise OneServiceOnlyError(ONE_SERVICE)
        if not self.connections_service.strip():
            raise ValueError(
                "MARCEL_CONNECTIONS_SERVICE is empty. Name the family's connection service as it was built "
                "(serve('<name>', ...)) in MARCEL_CONNECTIONS_SERVICE."
            )
        return ConnectionService(self.connections_url, self.connections_service)


class OneServiceOnlyError(ValueError):
    """A setting from before one connection service: the start stops with its sentence, no traceback."""


class NoSpendingAllowedError(Exception):
    """A dollar cap of 0 or less: every message, job or task would fail, so the start stops with its sentence, no
    traceback. Not a ValueError: pydantic would wrap that in lines of its own."""


ONE_SERVICE = (
    'MARCEL_CONNECTIONS is no longer read: Marcel uses one connection service, named by MARCEL_CONNECTIONS_URL and '
    'MARCEL_CONNECTIONS_SERVICE. Remove MARCEL_CONNECTIONS from .env.local and start again.'
)
