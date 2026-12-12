"""Drives Marcel the way the phone app does: over HTTP, with an app token.

The model is scripted, so tests are free and repeatable. It answers with how many messages it
has heard in this conversation and what the last one was, which is enough to show whose
conversation a turn ran in and whether the conversation continued.
"""

import json
import uuid
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal

from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic_ai.conversation_store import InMemoryConversationStore
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import MarcelAgent, build_agent
from marcel_agent.api import create_app
from marcel_agent.config import Settings
from marcel_agent.family import Family, Member, hash_token

FAMILY = (
    Member('ann', 'Ann', 'owner', hash_token('ann-app-token'), 'ann-gateway-token', None),
    Member('ben', 'Ben', 'member', hash_token('ben-app-token'), 'ben-gateway-token', Decimal('2.50')),
)


@dataclass
class AppDriver:
    client: TestClient
    agent: MarcelAgent
    conversations: InMemoryConversationStore

    def say(self, member: str, text: str) -> str:
        """Send one message as a family member and return Marcel's full reply."""
        response = self.post_turn(text, token=f'{member}-app-token')
        assert response.status_code == 200, response.text
        return reply_text(response.text)

    def post_turn(self, text: str, *, token: str | None, thread: str = 'from-the-app') -> Response:
        headers = {} if token is None else {'Authorization': f'Bearer {token}'}
        body = turn_body(text, thread=thread)
        return self.client.post('/agent', json=body, headers=headers)


def turn_body(text: str, *, thread: str = 'from-the-app') -> dict[str, object]:
    """The request the app sends for one message. Like the real app, every message and turn gets a fresh id."""
    return {
        'threadId': thread,
        'runId': str(uuid.uuid4()),
        'state': None,
        'messages': [{'id': str(uuid.uuid4()), 'role': 'user', 'content': text}],
        'tools': [],
        'context': [],
        'forwardedProps': None,
    }


@contextmanager
def start_marcel(settings: Settings | None = None) -> Generator[AppDriver]:
    agent = build_agent(settings or Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    conversations = InMemoryConversationStore()
    app = create_app(agent=agent, family=Family(FAMILY), conversations=conversations)
    with agent.override(model=FunctionModel(stream_function=_scripted_reply)):
        yield AppDriver(client=TestClient(app), agent=agent, conversations=conversations)


def reply_text(event_stream: str) -> str:
    """Join the text pieces of an AG-UI event stream into the reply the member reads."""
    events = [
        json.loads(line.removeprefix('data: ')) for line in event_stream.splitlines() if line.startswith('data: ')
    ]
    return ''.join(event['delta'] for event in events if event['type'] == 'TEXT_MESSAGE_CONTENT')


async def _scripted_reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    heard = [
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        # Only what the member typed. Marcel's own memory excerpt also arrives as user text, marked <system>.
        if type(part) is UserPromptPart and isinstance(part.content, str) and not part.content.startswith('<system>')
    ]
    yield f'Heard {len(heard)}. '
    yield f'Last: {heard[-1]}'
