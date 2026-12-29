"""CTX-2: Marcel searches the member's own stored conversation for exact words.

Through the app's endpoint. The stand-in model calls the search, then answers with what it found.
"""

import asyncio
import json
import warnings
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

from pydantic_ai import Conversation
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import Kept, build_agent
from marcel_agent.config import Settings
from marcel_agent.conversations import MemberConversations
from tests.support.app_driver import AppDriver, start_marcel

SEARCH = 'search_conversation_history'


def searching_for(query: str) -> FunctionModel:
    """A model that searches for `query`, then answers with exactly what the search gave back."""

    async def search_then_say(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        last = messages[-1]
        found = [
            part.content
            for part in (last.parts if isinstance(last, ModelRequest) else [])
            if isinstance(part, ToolReturnPart) and part.tool_name == SEARCH
        ]
        if found:
            yield str(found[0])
        else:
            yield {0: DeltaToolCall(name=SEARCH, json_args=json.dumps({'query': query}))}

    return FunctionModel(stream_function=search_then_say)


def test_marcel_finds_the_members_own_earlier_words(marcel: AppDriver) -> None:
    marcel.say('ann', 'The restaurant in March was Chez Lola.')
    marcel.say('ann', 'And the wine was a Brouilly.')

    with marcel.agent.override(model=searching_for('restaurant Lola')):
        found = marcel.say('ann', 'What was that restaurant again?')

    assert found.startswith("Found 1 match(es) for 'restaurant Lola' in 4 persisted messages:")
    assert 'The restaurant in March was Chez Lola.' in found


async def _said_on(conversations: MemberConversations, moment: datetime) -> None:
    """Two messages of Ann's stored conversation, as they were sent at `moment`."""
    said: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart('The restaurant was Chez Lola.')], timestamp=moment),
        ModelResponse(parts=[TextPart('Noted: Chez Lola.')], timestamp=moment),
    ]
    await conversations.of('ann').save(Conversation(conversation_id='ann', messages=said), scope='ann')


def test_what_is_found_has_the_day_it_was_said_where_the_family_lives() -> None:
    settings = Settings(model='anthropic:claude-opus-5-5', fallback_model='none', timezone='Europe/Brussels')
    with start_marcel(settings) as marcel:
        # Half past eleven in the evening of the 2nd in UTC is the 3rd in Brussels.
        asyncio.run(_said_on(marcel.conversations, datetime(2026, 3, 2, 23, 30, tzinfo=UTC)))
        with marcel.agent.override(model=searching_for('restaurant Lola')):
            found = marcel.say('ann', 'What was that restaurant again?')

    assert 'Sent on Tuesday 3 March 2026.\nUser: The restaurant was Chez Lola.' in found
    assert 'Sent on Tuesday 3 March 2026.\nAssistant: Noted: Chez Lola.' in found


def test_one_member_never_finds_anothers_words(marcel: AppDriver) -> None:
    marcel.say('ann', 'The restaurant in March was Chez Lola.')
    marcel.say('ben', 'Hello')

    with marcel.agent.override(model=searching_for('restaurant Lola')):
        found = marcel.say('ben', 'What was that restaurant again?')

    assert found == "No matches for 'restaurant Lola' in 2 persisted messages."


def test_a_side_chat_does_not_search_the_main_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'The restaurant in March was Chez Lola.')
    side_chat = marcel.start_side_chat('ann')

    with marcel.agent.override(model=searching_for('restaurant Lola')):
        found = marcel.say_on_the_side('ann', side_chat, 'What was that restaurant again?')

    assert 'Chez Lola' not in found
    assert found.startswith('No persisted history in this conversation yet.')


def test_the_search_is_set_up_without_a_warning(tmp_path: Path) -> None:
    """Left to its default, the library warns at every start that the default changed."""
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        build_agent(
            Settings(),
            memory_store=InMemoryMemoryStore(),
            toolsets=[],
            kept=Kept(conversations=MemberConversations(tmp_path)),
        )


def test_a_member_whose_app_looked_before_they_said_anything_finds_nothing(marcel: AppDriver) -> None:
    # Opening the app reads the conversation, which makes the member's own database (DATA-2)
    # before there is a conversation in it.
    opened = marcel.client.get('/conversation', headers={'Authorization': 'Bearer ann-app-token'})
    assert opened.status_code == 200

    with marcel.agent.override(model=searching_for('restaurant Lola')):
        found = marcel.say('ann', 'What was that restaurant again?')

    assert found.startswith('No persisted history in this conversation yet.')
