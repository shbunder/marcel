"""Puts the pieces together. Start with: uvicorn marcel_agent.main:build --factory"""

from collections.abc import Sequence
from dataclasses import dataclass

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


@dataclass(frozen=True)
class Backend:
    app: FastAPI
    agent: MarcelAgent
    services: tuple[KitService, ...] = ()


def build() -> FastAPI:
    return build_backend().app


def build_backend() -> Backend:
    """The backend as the server starts it, with the connections at the configured address."""
    settings = Settings()
    if not settings.connections_service:
        return assemble(settings, toolsets=[connections_toolset(settings.connections_url)])
    # Signs with the key assemble() makes at the start, in the same folder.
    notes = Notes.in_folder(settings.data_dir)
    # One kit service today. Several would each be one KitService in this list, each with its own
    # address and name; the AI sees every group as `<service>/<group>`, so their groups never clash.
    services = [KitService(settings.connections_url, service=settings.connections_service, notes=notes)]
    return assemble(settings, services=services)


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
    app = create_app(
        answering=Answering(agent, settings.max_seconds_per_turn, side_chat_model=settings.side_chat_model),
        family=family,
        notes=notes,
        conversations=SqliteConversationStore(database=data / 'conversations.sqlite'),
        services=services,
    )
    return Backend(app=app, agent=agent, services=tuple(services))
