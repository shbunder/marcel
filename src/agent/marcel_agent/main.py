"""Puts the pieces together. Start with: uvicorn marcel_agent.main:build --factory"""

from collections.abc import Sequence
from dataclasses import dataclass

from fastapi import FastAPI
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai_harness.conversation_store import SqliteConversationStore
from pydantic_ai_harness.memory import SqliteMemoryStore

from marcel_agent.agent import MarcelAgent, MemberDeps, build_agent
from marcel_agent.api import create_app
from marcel_agent.config import Settings
from marcel_agent.connections import connections_toolset
from marcel_agent.family import Family


@dataclass(frozen=True)
class Backend:
    app: FastAPI
    agent: MarcelAgent


def build() -> FastAPI:
    settings = Settings()
    # Proving that the gateway address and the member's token really arrive needs a stand-in gateway.
    # Until that test exists (board: CONN-1) this line is exempt from mutation testing.
    return assemble(settings, toolsets=[connections_toolset(settings.connections_url)]).app  # pragma: no mutate


def assemble(settings: Settings, *, toolsets: Sequence[AbstractToolset[MemberDeps]]) -> Backend:
    """Everything kept on disk lives in the data folder: the family, conversations and memory."""
    data = settings.data_dir
    agent = build_agent(
        settings,
        memory_store=SqliteMemoryStore(database=data / 'memory.sqlite'),
        toolsets=toolsets,
    )
    app = create_app(
        agent=agent,
        family=Family.from_file(data / 'family.json'),
        conversations=SqliteConversationStore(database=data / 'conversations.sqlite'),
    )
    return Backend(app=app, agent=agent)
