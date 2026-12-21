"""Settings, read from MARCEL_* environment variables.

The Anthropic API key is not here: the model library reads ANTHROPIC_API_KEY itself.
"""

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import PositiveFloat, PositiveInt, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class ConnectionService:
    """One connection service Marcel uses: its MCP address, and its name if it is built with the
    connection kit. Without a name it is a gateway such as the older Harry, which
    gets each member's own connections token instead of a signed note."""

    url: str
    service: str


FALLBACKS = {'anthropic': 'anthropic:claude-opus-4-8'}
"""The fallback a family gets when it sets none, by the main model's provider. A provider not here gets none."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='MARCEL_', extra='ignore')

    model: str = 'anthropic:claude-opus-5-5'
    # The model side chats are answered by (ADR-017), for example a lighter one. Empty: the same
    # model as the main conversation.
    side_chat_model: str = ''
    # Used when the main model cannot answer (agent.py, _fallback). Empty: the default for the main model's
    # provider (FALLBACKS), so a family on another provider needs no Anthropic key. `none` turns it off.
    fallback_model: str = ''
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
    # The connection service: a family's own service built with the connection kit, or an older gateway.
    # Marcel knows this address and nothing else about connections.
    connections_url: str = 'http://localhost:7430/mcp'
    # The name of the kit service at that address (the name it was made with: serve('<name>', ...)).
    # Set, Marcel sends it a signed note naming the member on every call. Empty, the service is
    # a gateway, and Marcel sends it the member's own connections token instead.
    connections_service: str = ''
    # Further connection services, used beside the one above, as a JSON list:
    # [{"url": "http://harry:7430/mcp", "service": "harry"}]. Leave "service" out for a gateway.
    # Read by connection_services(), which refuses a list it cannot use.
    connections: str = ''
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
    max_usd_per_turn: Decimal = Decimal('2')
    # Ends a turn that is still not finished after this long. Without it, a model or a tool
    # that never answers would keep that member from sending another message.
    max_seconds_per_turn: PositiveFloat = 900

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

    def connection_services(self) -> tuple[ConnectionService, ...]:
        """Every connection service, in the order the owner listed them: the one in the two older
        settings first, as before, then those in MARCEL_CONNECTIONS. A list Marcel cannot use is
        refused with one sentence saying why."""
        listed = (ConnectionService(self.connections_url, self.connections_service), *_listed(self.connections))
        _check(listed)
        return listed


_SHAPE = (
    'MARCEL_CONNECTIONS must be a JSON list of connection services, each written as '
    '{"url": "<its MCP address>", "service": "<its name>"}, with the name left out for a service '
    "reached with each member's own connections token."
)
_KEYS = frozenset({'url', 'service'})


def _listed(text: str) -> tuple[ConnectionService, ...]:
    if not text:
        return ()
    try:
        entries = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError(_SHAPE) from None
    if not isinstance(entries, list) or not all(_an_entry(entry) for entry in entries):
        raise ValueError(_SHAPE)
    listed = tuple(ConnectionService(entry['url'], entry.get('service', '')) for entry in entries)
    for service in listed:
        address = urlsplit(service.url)
        if address.scheme not in ('http', 'https') or not address.hostname:
            raise ValueError(
                f'MARCEL_CONNECTIONS lists {service.url!r}, which is not a web address starting with http:// or https://.'
            )
    return listed


def _an_entry(entry: object) -> bool:
    return (
        isinstance(entry, dict)
        and set(entry) <= _KEYS
        and isinstance(entry.get('url'), str)
        and isinstance(entry.get('service', ''), str)
    )


def _check(listed: tuple[ConnectionService, ...]) -> None:
    _once_each([service.url.removesuffix('/') for service in listed])
    _named_apart([service.service for service in listed if service.service])
    gateways = [service.url for service in listed if not service.service]
    if len(gateways) > 1:
        raise ValueError(
            "Marcel can use one connection service without a name (reached with each member's own connections "
            f'token), and both {gateways[0]} and {gateways[1]} have none.'
        )


def _once_each(addresses: list[str]) -> None:
    for address in addresses:
        if addresses.count(address) > 1:
            raise ValueError(f'The connection service at {address} is listed twice. List it once.')


def _named_apart(names: list[str]) -> None:
    for name in names:
        if names.count(name) > 1:
            raise ValueError(
                f'Two connection services are named {name!r}. '
                'Each service built with the connection kit needs a name of its own.'
            )
