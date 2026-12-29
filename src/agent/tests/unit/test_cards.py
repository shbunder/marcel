"""MAR-227: Marcel shows a card in the conversation, described in A2UI.

The `show` tool takes an A2UI description of the card (its components, the one with the id `root` at the top), checks
it against the one A2UI version marcel-agent pins, and sends it to the app as an AG-UI activity with the tool's result.
The card stays in the conversation the app loads. A card that is not valid is refused with the reason, no card is
shown, and the turn goes on. A card holds only A2UI's basic parts, so never a field to type in; it never asks for a
password or a code, and never looks like a question that asks the member's yes.
"""

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.messages import ModelRequest, ToolReturnPart

from marcel_agent.agent import HIDDEN_WHEN_UNATTENDED, MARCELS_OWN_TOOLS
from marcel_agent.cards import A2UI_VERSION, CARD, SHOW, check_card
from marcel_agent.export import as_markdown
from tests.support.app_driver import AppDriver, events_in, reply_text
from tests.unit.test_files import streaming

ANN = {'Authorization': 'Bearer ann-app-token'}


def text(key: str, words: object, variant: str | None = None) -> dict[str, Any]:
    return {'id': key, 'component': 'Text', 'text': words, **({'variant': variant} if variant else {})}


def column(key: str, *children: str) -> dict[str, Any]:
    return {'id': key, 'component': 'Column', 'children': list(children)}


def button(key: str, label: str, fills: str | None = None, **event: object) -> dict[str, Any]:
    said = {'name': 'fill', **({'userMessage': fills} if fills is not None else {}), **event}
    return {'id': key, 'component': 'Button', 'child': label, 'action': {'event': said}}


def image(key: str, url: object) -> dict[str, Any]:
    return {'id': key, 'component': 'Image', 'url': url}


TRAINS = [
    column('root', 'title', 'times', 'ask'),
    text('title', 'Trains to Ghent', 'h3'),
    {'id': 'times', 'component': 'List', 'children': ['t1', 't2'], 'direction': 'vertical'},
    {'id': 't1', 'component': 'Row', 'children': ['t1a', 't1b']},
    text('t1a', '08:12'),
    text('t1b', 'Platform 4'),
    text('t2', '08:42 Platform 2'),
    button('ask', 'ask-label', fills='Remind me of the 08:12 train'),
    text('ask-label', 'Remind me'),
]


def show(marcel: AppDriver, card: object) -> list[dict[str, Any]]:
    """One turn of Ann's in which Marcel shows this card; the events the app is sent."""
    with marcel.agent.override(model=streaming((SHOW, {'components': card}))):
        response = marcel.post_turn('When are the trains?', token='ann-app-token')
    assert response.status_code == 200, response.text
    return events_in(response.text)


def cards_in(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event for event in events if event.get('activityType') == CARD]


def cards_kept(marcel: AppDriver) -> list[dict[str, Any]]:
    messages = marcel.client.get('/conversation', headers=ANN).json()['messages']
    return [message['content'] for message in messages if message.get('activityType') == CARD]


def told_marcel(events: list[dict[str, Any]]) -> str:
    return reply_text('\n'.join(f'data: {json.dumps(event)}' for event in events))


# A card shown.


def test_a_valid_card_arrives_in_the_stream_right_after_the_tools_result(marcel: AppDriver) -> None:
    events = show(marcel, TRAINS)

    [card] = cards_in(events)
    assert card['type'] == 'ACTIVITY_SNAPSHOT'
    [call] = [event for event in events if event['type'] == 'TOOL_CALL_START']
    assert card['messageId'] == f'{call["toolCallId"]}-card'
    assert events[events.index(card) - 1]['type'] == 'TOOL_CALL_RESULT'
    assert card['content']['version'] == A2UI_VERSION == '1.0'
    assert card['content']['components'] == TRAINS


def test_the_card_comes_back_from_the_conversation_after_a_reload(marcel: AppDriver) -> None:
    [shown] = cards_in(show(marcel, TRAINS))

    assert cards_kept(marcel) == [shown['content']]


def test_the_card_carries_its_words_as_a_line_for_whatever_cannot_draw_it(marcel: AppDriver) -> None:
    [card] = cards_in(show(marcel, TRAINS))

    assert card['content']['text'] == 'Trains to Ghent\n08:12\nPlatform 4\n08:42 Platform 2\nRemind me'


def test_marcel_is_told_the_card_is_shown_and_that_its_buttons_send_nothing(marcel: AppDriver) -> None:
    told = told_marcel(show(marcel, TRAINS))

    assert 'card is shown' in told
    assert 'message field' in told
    assert 'never sends' in told


def test_the_turn_goes_on_after_the_card(marcel: AppDriver) -> None:
    events = show(marcel, TRAINS)

    assert events[-1]['type'] == 'RUN_FINISHED'


def test_an_exported_conversation_holds_the_cards_words(marcel: AppDriver) -> None:
    [card] = cards_in(show(marcel, TRAINS))
    result = ToolReturnPart(SHOW, 'shown', tool_call_id='c', metadata=card)
    entries = [ConversationEntry(id='e', parent_id=None, message=ModelRequest(parts=[result]))]

    written = as_markdown(entries, member='Ann', assistant='Marcel', timezone=ZoneInfo('Europe/Brussels'), title='Ann')

    assert '> Trains to Ghent\n> 08:12' in written


# Refused, and the turn goes on.


def test_an_invalid_card_is_refused_without_breaking_the_turn(marcel: AppDriver) -> None:
    events = show(marcel, [column('root', 'f'), {'id': 'f', 'component': 'TextField', 'label': 'Name'}])

    assert cards_in(events) == []
    assert cards_kept(marcel) == []
    assert events[-1]['type'] == 'RUN_FINISHED'
    told = told_marcel(events)
    assert told.startswith('The card was not shown:')
    assert 'TextField' in told


def label_is(words: str) -> list[dict[str, Any]]:
    return [column('root', 'b'), button('b', 'l'), text('l', words)]


def with_button(**props: object) -> list[dict[str, Any]]:
    return [column('root', 'b'), {'id': 'b', 'component': 'Button', 'child': 'l', **props}, text('l', 'Go')]


@pytest.mark.parametrize(
    ('card', 'reason'),
    [
        ([], 'at least one component'),
        ('root', 'a list of components'),
        ([text('a', 'Hi')], 'no component with the id root'),
        ([text('root', 'Hi'), text('root', 'Again')], 'two components have the id root'),
        ([{'id': 'root'}], 'root: a component is'),
        ([{'id': 'root', 'component': {'Text': {}}}], 'root: a component is'),
        (['root'], 'an id'),
        ([{'id': '', 'component': 'Text', 'text': 'x'}], 'an id'),
        ([{'id': 'root', 'component': 'TextField'}], 'TextField is not one of'),
        ([text('root', {'@path': '/name'})], 'plain words'),
        ([text('root', {'@call': 'formatDate'})], 'plain words'),
        ([{**text('root', 'x'), 'color': 'red'}], 'color'),
        ([text('root', 'x', variant='h9')], 'variant'),
        ([{'id': 'root', 'component': 'Text'}], 'text is missing'),
        ([column('root', 'missing')], 'missing'),
        ([column('root', 'a'), column('a', 'root')], 'more than once'),
        ([column('root', 'a', 'a'), text('a', 'x')], 'more than once'),
        ([text('root', 'x'), text('stray', 'y')], 'stray'),
        ([{'id': 'root', 'component': 'Column', 'children': {'componentId': 'a', 'path': '/x'}}], 'list of ids'),
        ([{'id': 'root', 'component': 'Row', 'children': ['a'], 'justify': 'wide'}, text('a', 'x')], 'justify'),
        ([{'id': 'root', 'component': 'List', 'children': ['a'], 'direction': 'up'}, text('a', 'x')], 'direction'),
        ([image('root', 'http://a.b/c.png')], 'https'),
        ([image('root', 'file:///etc')], 'https'),
        ([{**image('root', 'https://a.b/c.png'), 'fit': 'stretch'}], 'fit'),
        ([button('root', 'l')], 'no component l'),
        ([button('root', 'l'), column('l')], 'a Text'),
        ([column('root', 'b'), {'id': 'b', 'component': 'Button', 'child': 'l'}, text('l', 'x')], 'action'),
        (with_button(action={'event': {'name': 'go'}}, variant='loud'), 'variant'),
        (with_button(action='go'), "button's action is"),
        (with_button(action={'functionCall': {'@call': 'openUrl', 'args': {'url': 'https://x'}}}), "button's action"),
        (with_button(action={'event': {'name': 'go'}, 'functionCall': {}}), "button's action is"),
        (with_button(action={'event': {'name': 3}}), "button's action is"),
        (with_button(action={'event': {'name': 'go', 'url': 'https://x'}}), "button's action is"),
        (with_button(action={'event': {'name': 'go', 'userMessage': {'@path': '/x'}}}), "button's action is"),
        (with_button(action={'event': {'name': 'go', 'context': ['x']}}), "button's action is"),
        (with_button(action={'event': {'name': 'go', 'context': {'a': {'@path': '/x'}}}}), "button's action is"),
        (label_is('Approve'), 'a question'),
        (label_is('yes'), 'a question'),
        (label_is('Ja!'), 'a question'),
        (label_is('Allow'), 'a question'),
        ([text('root', 'Type your password below')], 'password'),
        ([text('root', 'What is the code we sent you?')], 'password'),
        ([text('root', 'Je pincode alsjeblieft')], 'password'),
        ([column('root', 'b'), button('b', 'l', fills='My password is'), text('l', 'Go')], 'password'),
        ([text('root', 'x' * 5000)], 'too long'),
        ([column('root', *(f'c{n}' for n in range(80))), *(text(f'c{n}', 'x') for n in range(80))], 'at most'),
    ],
)
def test_a_card_that_is_not_valid_says_why(card: object, reason: str) -> None:
    refused = check_card(card)

    assert refused is not None
    assert reason in refused


def test_a_card_too_deep_is_refused() -> None:
    nested = [column('root', 'c1'), *(column(f'c{n}', f'c{n + 1}') for n in range(1, 12)), text('c12', 'deep')]

    refused = check_card(nested)

    assert refused is not None
    assert 'too deep' in refused


@pytest.mark.parametrize(
    'card',
    [
        TRAINS,
        [text('root', 'Just words')],
        [{**image('root', 'https://example.org/a.png'), 'fit': 'cover', 'variant': 'header'}],
        [
            {'id': 'root', 'component': 'Row', 'children': ['a'], 'justify': 'spaceBetween', 'align': 'center'},
            text('a', 'x'),
        ],
        [{'id': 'root', 'component': 'List', 'children': ['a'], 'direction': 'horizontal'}, text('a', 'x')],
        # A button without a userMessage of its own fills the field with its words.
        [column('root', 'b'), button('b', 'l'), text('l', 'Tell me more')],
        # A2UI's own context and variant are taken; the app draws every button the same, quiet way all the same.
        [
            column('root', 'b'),
            {**button('b', 'l', context={'train': '08:12'}), 'variant': 'primary'},
            text('l', 'More'),
        ],
    ],
)
def test_a_valid_card_passes(card: list[dict[str, Any]]) -> None:
    assert check_card(card) is None


# Where it is offered.


def test_show_is_one_of_marcels_own_tools() -> None:
    assert SHOW == 'show'
    assert SHOW in MARCELS_OWN_TOOLS


def test_a_job_running_on_its_own_cannot_show_a_card(marcel: AppDriver) -> None:
    # Nobody is looking, and a job's tool results are not in the conversation.
    assert SHOW in HIDDEN_WHEN_UNATTENDED
    marcel.say('ann', 'Hello')
    marcel.jobs.add('ann', 'Check the trains.', datetime(2026, 12, 13, 9, 0), 'once')

    marcel.run_due_jobs()

    in_conversation, in_job = marcel.model.offered
    assert SHOW in in_conversation
    assert SHOW not in in_job
