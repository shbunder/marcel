"""BE-17: what the model library wrote in an older version is still read by today's.

The library owns the form of the stored conversation and of the memory notes, and it releases every
few days. `tests/support/kept/` holds a short conversation and a note, made once on 2026-12-16 with
pydantic-ai-slim 2.81.0 and pydantic-ai-harness 0.81.0 through Marcel's own agent, and never made
again: Ann asked the time (Marcel used `current_time`) and asked Marcel to remember a wine (it used
`write_memory`). After an upgrade these tests say whether a family's kept conversations still open.

The conversation was kept as it was then, in one database for the family. Each test first splits it
into Ann's own database (DATA-2), as the server does at its first start after that change.
"""

import shutil
from pathlib import Path

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from marcel_agent.agent import Kept, MarcelAgent, build_agent
from marcel_agent.config import Settings
from marcel_agent.conversations import MemberConversations, split_shared_conversations
from marcel_agent.files import MEMBERS, memory_store
from tests.unit.test_files import ANN

pytestmark = pytest.mark.anyio

KEPT = Path(__file__).parent.parent / 'support' / 'kept'

WORDS_KEPT = [
    ('Ann', 'What time is it?'),
    ('Marcel calls', 'current_time'),
    ('Marcel', 'It is a quarter past nine.'),
    ('Ann', 'Remember that I like Brouilly.'),
    ('Marcel calls', 'write_memory'),
    ('Marcel', 'Noted.'),
]


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A copy, so no test changes the kept files, split as the server splits it."""
    data = Path(shutil.copytree(KEPT, tmp_path / 'data'))
    split_shared_conversations(data)
    return data


@pytest.fixture
def conversations(data_dir: Path) -> MemberConversations:
    return MemberConversations(data_dir / MEMBERS)


def _words(messages: list[ModelMessage]) -> list[tuple[str, str]]:
    said: list[tuple[str, str]] = []
    for message in messages:
        for part in message.parts:
            # The library adds its own notes as messages too (the memory, the hour): only the member's words.
            if isinstance(part, UserPromptPart) and isinstance(part.content, str) and not part.content.startswith('<'):
                said.append(('Ann', part.content))
            elif isinstance(part, ToolCallPart):
                said.append(('Marcel calls', part.tool_name))
            elif isinstance(part, TextPart):
                said.append(('Marcel', part.content))
    return said


def _marcel(data_dir: Path, conversations: MemberConversations) -> MarcelAgent:
    return build_agent(
        Settings(data_dir=data_dir),
        memory_store=memory_store(data_dir / MEMBERS),
        toolsets=[],
        kept=Kept(conversations=conversations),
    )


async def test_the_kept_conversation_reads_back_word_for_word(conversations: MemberConversations) -> None:
    store = conversations.of('ann')

    kept = await store.load('ann', scope='ann')

    assert kept is not None
    assert _words(kept.messages) == WORDS_KEPT


async def test_marcel_carries_on_from_the_kept_conversation_and_keeps_it(
    data_dir: Path, conversations: MemberConversations
) -> None:
    store = conversations.of('ann')
    shown: list[list[ModelMessage]] = []

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        shown.append(messages)
        return ModelResponse(parts=[TextPart('Brouilly, as you said.')])

    kept = await store.load('ann', scope='ann')
    assert kept is not None
    agent = _marcel(data_dir, conversations)
    with agent.override(model=FunctionModel(answer)):
        result = await agent.run('Which wine do I like?', deps=ANN, conversation=kept)
    await store.save(result, scope='ann')

    [seen] = shown
    assert _words(seen) == [*WORDS_KEPT, ('Ann', 'Which wine do I like?')]
    assert 'Ann likes Brouilly.' in str(seen[-1])
    again = await store.load('ann', scope='ann')
    assert again is not None
    assert _words(again.messages) == [
        *WORDS_KEPT,
        ('Ann', 'Which wine do I like?'),
        ('Marcel', 'Brouilly, as you said.'),
    ]


async def test_the_kept_note_is_read_by_todays_memory_tools(data_dir: Path, conversations: MemberConversations) -> None:

    def read_the_note(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1]
        returned = (
            [part for part in last.parts if isinstance(part, ToolReturnPart)] if isinstance(last, ModelRequest) else []
        )
        if returned:
            return ModelResponse(parts=[TextPart(str(returned[0].content))])
        return ModelResponse(parts=[ToolCallPart('read_memory', {'file': 'MEMORY.md'})])

    agent = _marcel(data_dir, conversations)
    with agent.override(model=FunctionModel(read_the_note)):
        result = await agent.run('What do you know about me?', deps=ANN)

    assert result.output == 'Ann likes Brouilly.\n'
