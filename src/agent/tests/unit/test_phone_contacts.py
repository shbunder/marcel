"""MAR-231: Marcel finds a person in the phone's contacts and hands off a filled-in message, mail, call or route.
Declared here, answered by the app; the member sends it, never Marcel."""

from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import HIDDEN_WHEN_UNATTENDED, MARCELS_OWN_TOOLS, build_agent
from marcel_agent.config import Settings
from tests.support.app_driver import AppDriver, events_in
from tests.unit.test_agent import ANN


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


CONTACTS_DESCRIPTION = (
    "People in the member's own contacts, from every account on their phone, found by name. "
    'Gives only the people whose name contains the words asked, each with their phone numbers, mail addresses, '
    'birthday and addresses; never the whole address book. The phone answers this itself. The first time, it asks '
    'the member for permission; it may answer that it is not allowed.'
)
CONTACTS_SCHEMA = {
    'type': 'object',
    'properties': {
        'name': {
            'type': 'string',
            'minLength': 1,
            'description': 'A name or part of one, as Anna or Anna Peeters.',
        },
    },
    'required': ['name'],
    'additionalProperties': False,
}
HAND_OFF_DESCRIPTION = (
    "Opens, on the member's phone, a message, a mail or a call filled in by you, or a route in Maps, for the "
    'member to send or start themselves. Nothing is sent and no call is made by you: the member sees it and '
    'decides. The phone answers that it opened it, never whether the member sent it.'
)
HAND_OFF_SCHEMA = {
    'type': 'object',
    'properties': {
        'kind': {
            'type': 'string',
            'enum': ['message', 'mail', 'call', 'route'],
            'description': 'A text message, a mail, a phone call, or a route in Maps.',
        },
        'to': {
            'type': 'string',
            'minLength': 1,
            'description': 'The phone number for a message or a call, the mail address for a mail, the place or '
            'address for a route.',
        },
        'text': {'type': 'string', 'description': 'The words of the message or the mail.'},
        'subject': {'type': 'string', 'description': "The mail's subject."},
        'travel': {
            'type': 'string',
            'enum': ['driving', 'walking', 'transit'],
            'description': 'How the route goes. Driving when left out.',
        },
    },
    'required': ['kind', 'to'],
    'additionalProperties': False,
}


@pytest.mark.anyio
async def test_marcel_is_offered_contacts_and_hand_off_with_fixed_descriptions() -> None:
    offered: dict[str, Any] = {}

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.update({tool.name: tool for tool in info.function_tools})
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Text Anna I am late', deps=ANN)

    contacts, hand_off = offered['phone_contacts'], offered['phone_hand_off']
    assert (contacts.description, contacts.parameters_json_schema) == (CONTACTS_DESCRIPTION, CONTACTS_SCHEMA)
    assert (hand_off.description, hand_off.parameters_json_schema) == (HAND_OFF_DESCRIPTION, HAND_OFF_SCHEMA)
    # With the phone's other tools, under one fixed id, so the prompt cache holds.
    assert contacts.capability_id == hand_off.capability_id == 'phone'


def test_both_are_marcels_own_and_a_job_nobody_watches_has_neither() -> None:
    """A job runs while nobody holds the phone: it cannot wait for it, nor hand anything to the member."""
    assert {'phone_contacts', 'phone_hand_off'} <= MARCELS_OWN_TOOLS
    assert {'phone_contacts', 'phone_hand_off'} <= HIDDEN_WHEN_UNATTENDED


@pytest.mark.parametrize('tool', ['phone_contacts', 'phone_hand_off'])
def test_marcel_asks_the_phone_and_the_turn_ends_waiting_for_its_answer(marcel: AppDriver, tool: str) -> None:
    with marcel.agent.override(model=TestModel(call_tools=[tool])):
        response = marcel.post_turn('Text Anna I am late', token='ann-app-token')
    assert response.status_code == 200, response.text
    events = events_in(response.text)

    [asked] = [event for event in events if event['type'] == 'TOOL_CALL_START']
    assert asked['toolCallName'] == tool
    # Nothing on the server answers it: only the phone does, and only the member sends.
    assert [event for event in events if event['type'] == 'TOOL_CALL_RESULT'] == []
    assert events[-1]['type'] == 'RUN_FINISHED'
