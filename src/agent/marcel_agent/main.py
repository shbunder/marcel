"""Puts the pieces together. Start with: uvicorn marcel_agent.main:build --factory"""

import logging
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import httpx2
from fastapi import FastAPI
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai_harness.conversation_store import SqliteConversationStore
from pydantic_ai_harness.memory import SqliteMemoryStore

from marcel_agent.agent import MarcelAgent, MemberDeps, build_agent
from marcel_agent.api import Answering, create_app
from marcel_agent.config import Settings
from marcel_agent.connections import KitService, connections_toolset
from marcel_agent.family import FamilyFile
from marcel_agent.notes import Notes
from marcel_agent.push import ApplePush, Push, PushAddresses


@dataclass(frozen=True)
class Backend:
    app: FastAPI
    agent: MarcelAgent
    services: tuple[KitService, ...] = ()
    push: Push | None = None


def build() -> FastAPI:
    show_marcels_log()
    refuse_to_start_without_a_key(Settings())
    return build_backend().app


def refuse_to_start_without_a_key(settings: Settings) -> None:
    """Stops at the start, in one sentence, when Claude is to answer and its key is missing: otherwise
    every message would fail later. The model library reads the key itself (SETTINGS-1)."""
    models = (settings.model, settings.fallback_model, settings.side_chat_model)
    if any(model.startswith('anthropic:') for model in models) and not os.environ.get('ANTHROPIC_API_KEY'):
        raise RuntimeError(
            'ANTHROPIC_API_KEY is empty. On the home server put it in .env.local beside docker-compose.yml; '
            'elsewhere export it in your shell. Then start Marcel again.'
        )


class _ToStandardError(logging.Handler):
    """Writes each line to the standard error of the moment, the way Python's own last-resort
    handler does."""

    def emit(self, record: logging.LogRecord) -> None:
        sys.stderr.write(self.format(record) + '\n')


def show_marcels_log() -> None:
    """Writes marcel_agent's own lines, from INFO up, with their level and source. Uvicorn sets up only
    its own loggers; without this, Python prints warnings only and the usage lines are lost."""
    marcels = logging.getLogger('marcel_agent')
    marcels.setLevel(logging.INFO)
    if not any(isinstance(handler, _ToStandardError) for handler in marcels.handlers):
        handler = _ToStandardError()
        handler.setFormatter(logging.Formatter('%(levelname)s %(name)s: %(message)s'))
        marcels.addHandler(handler)


def build_backend() -> Backend:
    """The backend as the server starts it, with the connections at the configured address."""
    settings = Settings()
    listed = settings.connection_services()
    # Signs with the key assemble() makes at the start, in the same folder.
    notes = Notes.in_folder(settings.data_dir)
    # The AI sees every group as `<service>/<group>`, so groups never clash. A tool named the same
    # in two kit services is taken from the one listed first.
    services: list[KitService] = []
    for kit in (entry for entry in listed if entry.service):
        services.append(KitService(kit.url, service=kit.service, notes=notes, earlier=tuple(services)))
    # At most one gateway, which connection_services() makes sure of. Its tools give way to the kit services'.
    toolsets = [connections_toolset(entry.url, kits=services) for entry in listed if not entry.service]
    return assemble(settings, toolsets=toolsets, services=services)


APPLE_PUSH_KEY = 'apple-push-key.p8'


def apple_push(settings: Settings) -> ApplePush | None:
    """Apple's push service, when the family's key (`apple-push-key.p8` in the data folder) and its two
    ids are there. Without them, no phone is told anything (PUSH-1)."""
    key = settings.data_dir / APPLE_PUSH_KEY
    if not (key.exists() and settings.push_key_id and settings.push_team_id):
        return None
    return ApplePush(
        key_pem=key.read_text(),
        key_id=settings.push_key_id,
        team_id=settings.push_team_id,
        topic=settings.push_topic,
        # Apple's push service speaks HTTP/2 only.
        client=httpx2.AsyncClient(http2=True),
    )


def assemble(
    settings: Settings, *, toolsets: Sequence[AbstractToolset[MemberDeps]] = (), services: Sequence[KitService] = ()
) -> Backend:
    """Everything kept on disk lives in the data folder: the family, conversations, memory, and the
    key marcel-agent signs its notes to connection services with.

    `services`: kit services. Each one's tools are read when the server starts."""
    data = settings.data_dir
    family_file = data / 'family.json'
    if not family_file.exists():
        # Started on the wrong folder, a backend would otherwise look like a family with nobody in it.
        raise FileNotFoundError(
            f'{family_file} is missing. Add the first family member: python -m marcel_agent.members add "<name>"'
        )
    family = FamilyFile(family_file)
    # Read once now, so that a family file that cannot be read stops the start. Otherwise the
    # backend would report itself healthy and then fail every member's request.
    family.members()
    # The key is made now if there is none yet, and a key that cannot be read stops the start.
    notes = Notes.in_folder(data)
    notes.public_keys()
    agent = build_agent(
        settings,
        memory_store=SqliteMemoryStore(database=data / 'memory.sqlite'),
        toolsets=toolsets,
        connections=[service.capability() for service in services],
    )
    push = Push(PushAddresses(data / 'push.json'), apple_push(settings))
    app = create_app(
        answering=Answering(agent, settings.max_seconds_per_turn, side_chat_model=settings.side_chat_model),
        family=family,
        notes=notes,
        conversations=SqliteConversationStore(database=data / 'conversations.sqlite'),
        services=services,
        push=push,
    )
    return Backend(app=app, agent=agent, services=tuple(services), push=push)
