"""PHONE-1: Marcel asks the member's phone for its calendar and reminders. Declared here, answered by the app."""

from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import build_agent
from marcel_agent.config import Settings
from tests.support.app_driver import AppDriver, events_in
from tests.unit.test_agent import ANN


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


DESCRIPTION = (
    "The member's own calendar and reminders, from every account on their phone. "
    'Gives the events of one or more days, each with its title, start, end, calendar and place, and the '
    'reminders not yet done that are due by the last of those days, or have no date. What the member asked you '
    'to remind them of or to do later is not in it, so each time you look here, call list_jobs as well. The phone '
    'answers this itself. The first time, it asks the member for permission; it may answer that it is not allowed.'
)
SCHEMA = {
    'type': 'object',
    'properties': {
        'first_day': {
            'type': 'string',
            'format': 'date',
            'description': 'The first day, as 2026-12-15. Today when left out.',
        },
        'days': {
            'type': 'integer',
            'minimum': 1,
            'maximum': 31,
            'description': 'How many days from the first one. 1 when left out.',
        },
        'words': {
            'type': 'string',
            'description': 'Only events and reminders whose title, place or notes contain these words.',
        },
    },
    'additionalProperties': False,
}


@pytest.mark.anyio
async def test_marcel_is_offered_the_phones_calendar_with_a_fixed_description() -> None:
    offered: list[Any] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.extend(tool for tool in info.function_tools if tool.name == 'phone_calendar')
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('What do I have tomorrow?', deps=ANN)

    [tool] = offered
    assert tool.description == DESCRIPTION
    assert tool.parameters_json_schema == SCHEMA
    # With the phone's other tools, under one fixed id, so the prompt cache holds.
    assert tool.capability_id == 'phone'


def test_marcel_asks_the_phone_for_its_calendar_and_the_turn_ends_waiting_for_its_answer(marcel: AppDriver) -> None:
    with marcel.agent.override(model=TestModel(call_tools=['phone_calendar'])):
        response = marcel.post_turn('What do I have tomorrow?', token='ann-app-token')
    assert response.status_code == 200, response.text
    events = events_in(response.text)

    [asked] = [event for event in events if event['type'] == 'TOOL_CALL_START']
    assert asked['toolCallName'] == 'phone_calendar'
    assert [event for event in events if event['type'] == 'TOOL_CALL_RESULT'] == []
    assert events[-1]['type'] == 'RUN_FINISHED'
