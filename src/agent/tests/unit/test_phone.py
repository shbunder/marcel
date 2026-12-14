"""LOC-1: Marcel asks the member's phone where it is. The tool is declared here, answered by the app."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import build_agent
from marcel_agent.config import Settings
from tests.support.app_driver import AppDriver, events_in, reply_text, turn_body
from tests.unit.test_agent import ANN


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


DESCRIPTION = (
    "Where the member's phone is now: its town, its position to about a kilometre, and its time zone. "
    'The phone answers this itself. The first time, it asks the member for permission; it may answer '
    'that it is not allowed, or that it does not know.'
)
PLACE = {'place': 'Gent, Belgium', 'latitude': 51.05, 'longitude': 3.72, 'time_zone': 'Europe/Brussels'}
WHERE = json.dumps(PLACE)


@pytest.mark.anyio
async def test_marcel_is_offered_the_phones_location_with_a_fixed_description() -> None:
    offered: list[Any] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.extend(tool for tool in info.function_tools if tool.name == 'phone_location')
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Where am I?', deps=ANN)

    [tool] = offered
    assert tool.description == DESCRIPTION
    assert tool.parameters_json_schema == {'type': 'object', 'properties': {}, 'additionalProperties': False}
    # Sent with the same id every turn, so what the model is sent does not change and the prompt cache holds.
    assert tool.capability_id == 'phone'


def _ask_where(marcel: AppDriver) -> list[dict[str, Any]]:
    with marcel.agent.override(model=TestModel(call_tools=['phone_location'])):
        response = marcel.post_turn('Where am I?', token='ann-app-token')
    assert response.status_code == 200, response.text
    return events_in(response.text)


def test_marcel_asks_the_phone_and_the_turn_ends_waiting_for_its_answer(marcel: AppDriver) -> None:
    events = _ask_where(marcel)

    [asked] = [event for event in events if event['type'] == 'TOOL_CALL_START']
    assert asked['toolCallName'] == 'phone_location'
    # Nothing on the server answers it: the app does.
    assert [event for event in events if event['type'] == 'TOOL_CALL_RESULT'] == []
    assert events[-1]['type'] == 'RUN_FINISHED'


def test_the_phones_answer_reaches_marcel_who_carries_on(marcel: AppDriver) -> None:
    [asked] = [event for event in _ask_where(marcel) if event['type'] == 'TOOL_CALL_START']
    heard: list[ToolReturnPart] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        heard.extend(part for message in messages for part in message.parts if isinstance(part, ToolReturnPart))
        yield 'You are in Gent.'

    body = turn_body('')
    body['messages'] = [{'id': str(uuid.uuid4()), 'role': 'tool', 'toolCallId': asked['toolCallId'], 'content': WHERE}]
    with marcel.agent.override(model=FunctionModel(stream_function=reply)):
        response = marcel.client.post('/agent', json=body, headers={'Authorization': 'Bearer ann-app-token'})

    assert response.status_code == 200, response.text
    assert reply_text(response.text) == 'You are in Gent.'
    assert [(part.tool_name, part.content) for part in heard] == [('phone_location', PLACE)]


def test_a_new_message_instead_of_the_phones_answer_is_still_answered(marcel: AppDriver) -> None:
    """An app from before LOC-1 does not answer the question; the member's next message must still work."""
    _ask_where(marcel)

    assert marcel.say('ann', 'Never mind') == 'Heard 2. Last: Never mind'
