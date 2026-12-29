"""MAR-227: Marcel shows a card in the conversation, described in A2UI.

The `show` tool takes an A2UI description of the card (its components, the one with the id `root` at the top), checks
it against the one A2UI version marcel-agent pins, and sends it to the app as an AG-UI activity with the tool's result.
The card stays in the conversation the app loads. A card that is not valid is refused with the reason, no card is
shown, and the turn goes on. A card holds only A2UI's basic parts, so never a field to type in; it never asks for a
password or a code, and never looks like a question that asks the member's yes.
"""

import itertools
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


def text(key: str, words: object, variant: object = None) -> dict[str, Any]:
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


def test_a_card_with_a_choice_given_as_a_list_is_refused_without_breaking_the_turn(marcel: AppDriver) -> None:
    events = show(marcel, [text('root', 'hi', variant=['h1'])])

    assert cards_in(events) == []
    assert events[-1]['type'] == 'RUN_FINISHED'
    assert told_marcel(events).startswith('The card was not shown: root: variant is one of')


def label_is(words: str) -> list[dict[str, Any]]:
    return [column('root', 'b'), button('b', 'l'), text('l', words)]


def with_button(**props: object) -> list[dict[str, Any]]:
    return [column('root', 'b'), {'id': 'b', 'component': 'Button', 'child': 'l', **props}, text('l', 'Go')]


FIELD = 'button\'s action is {"event": {"name": "...", "userMessage": "<what it puts in the message>"}}.'
SECRET = 'A card never asks for a password or a code: the person signs in in the app itself. Leave out "{}".'
YES = (
    'b: "{}" would make the card look like a question asking the person\'s yes, which a card never is. '
    'Name what the button puts in their message instead.'
)
KINDS = 'Text, Image, Row, Column, List, Button'
PLAIN = '{}: {} is plain words: a card has no data to bind to and calls no function.'


def row(key: str, *children: str, **props: object) -> dict[str, Any]:
    return {'id': key, 'component': 'Row', 'children': list(children), **props}


def a_list(key: str, *children: str, **props: object) -> dict[str, Any]:
    return {'id': key, 'component': 'List', 'children': list(children), **props}


def nested(depth: int) -> list[dict[str, Any]]:
    """A card of this many components inside each other."""
    keys = ['root', *(f'c{n}' for n in range(1, depth))]
    return [*(column(outer, inner) for outer, inner in itertools.pairwise(keys)), text(keys[-1], 'deep')]


@pytest.mark.parametrize(
    ('card', 'refused'),
    [
        ([], 'A card needs at least one component.'),
        ('root', '`components` must be a list of components.'),
        ([text('a', 'Hi')], 'There is no component with the id root: the card starts there.'),
        ([text('root', 'Hi'), text('root', 'Again')], 'two components have the id root.'),
        ([{'id': 'root'}], 'root: a component is {"id": "...", "component": "<Kind>", ...its properties}.'),
        (
            [{'id': 'root', 'component': {'Text': {}}}],
            'root: a component is {"id": "...", "component": "<Kind>", ...its properties}.',
        ),
        (['root'], 'Each component needs an id, a word of its own.'),
        ([{'id': '', 'component': 'Text', 'text': 'x'}], 'Each component needs an id, a word of its own.'),
        (
            [{'id': 'root', 'component': 'TextField'}],
            f'root: TextField is not one of the parts a card can have: {KINDS}.',
        ),
        ([text('root', {'@path': '/name'})], PLAIN.format('root', 'text')),
        ([text('root', {'@call': 'formatDate'})], PLAIN.format('root', 'text')),
        ([{**text('root', 'x'), 'color': 'red', 'size': 3}], 'root: color, size is not taken here.'),
        ([text('root', 'x', variant='h9')], 'root: variant is one of body, caption, h1, h2, h3, h4, h5.'),
        ([{'id': 'root', 'component': 'Text'}], 'root: text is missing.'),
        ([{'id': 'root', 'component': 'Button'}], 'root: action, child is missing.'),
        ([column('root', 'missing')], 'There is no component missing.'),
        (
            [column('root', 'a'), column('a', 'root')],
            'root is used more than once: each component has one place in the card.',
        ),
        (
            [column('root', 'a', 'a'), text('a', 'x')],
            'a is used more than once: each component has one place in the card.',
        ),
        (
            [text('root', 'x'), text('stray', 'y'), text('lost', 'z')],
            'Every component must be under the root; these are not: stray, lost.',
        ),
        (
            [{'id': 'root', 'component': 'Column', 'children': {'componentId': 'a', 'path': '/x'}}],
            'root: children is a list of ids, ["<id>", ...]: a card has no data to repeat.',
        ),
        (
            [column('root', 'l'), {'id': 'l', 'component': 'List', 'children': {'componentId': 'a', 'path': '/x'}}],
            'l: children is a list of ids, ["<id>", ...]: a card has no data to repeat.',
        ),
        (
            [column('root', 'r'), row('r', 'a', justify='wide'), text('a', 'x')],
            'r: justify is one of center, end, spaceAround, spaceBetween, spaceEvenly, start, stretch.',
        ),
        (
            [column('root', 'r'), row('r', 'a', align='top'), text('a', 'x')],
            'r: align is one of center, end, start, stretch.',
        ),
        ([column('root', 'r'), row('r', 'a', direction='up'), text('a', 'x')], 'r: direction is not taken here.'),
        ([column('root', 'l'), {'id': 'l', 'component': 'List'}], 'l: children is missing.'),
        (
            [column('root', 'l'), a_list('l', 'a', direction='up'), text('a', 'x')],
            'l: direction is one of horizontal, vertical.',
        ),
        (
            [column('root', 'l'), a_list('l', 'a', align='top'), text('a', 'x')],
            'l: align is one of center, end, start, stretch.',
        ),
        ([column('root', 'l'), a_list('l', 'a', justify='start'), text('a', 'x')], 'l: justify is not taken here.'),
        ([column('root', 'l'), a_list('l', 'a', children2=1), text('a', 'x')], 'l: children2 is not taken here.'),
        (
            [column('root', 'l'), a_list('l', 'a', 'b'), text('a', 'x'), image('b', 'http://a.b/c.png')],
            'b: an image is shown from an https:// address only.',
        ),
        ([column('root', 'i'), image('i', 'file:///etc')], 'i: an image is shown from an https:// address only.'),
        ([column('root', 'i'), image('i', 7)], PLAIN.format('i', 'url')),
        (
            [column('root', 'i'), {**image('i', 'https://a.b/c.png'), 'fit': 'stretch'}],
            'i: fit is one of contain, cover, fill, none, scaleDown.',
        ),
        (
            [column('root', 'i'), {**image('i', 'https://a.b/c.png'), 'variant': 'huge'}],
            'i: variant is one of avatar, header, icon, largeFeature, mediumFeature, smallFeature.',
        ),
        ([column('root', 'i'), {**image('i', 'https://a.b/c.png'), 'alt': 'x'}], 'i: alt is not taken here.'),
        # A choice given as a list or an object is refused like any other wrong choice.
        ([text('root', 'hi', variant=['h1'])], 'root: variant is one of body, caption, h1, h2, h3, h4, h5.'),
        (
            [column('root', 'i'), {**image('i', 'https://a.b/c.png'), 'fit': {'x': 1}}],
            'i: fit is one of contain, cover, fill, none, scaleDown.',
        ),
        (
            [column('root', 'r'), row('r', 'a', justify=['start']), text('a', 'x')],
            'r: justify is one of center, end, spaceAround, spaceBetween, spaceEvenly, start, stretch.',
        ),
        (
            [column('root', 'r'), row('r', 'a', align={'v': 'top'}), text('a', 'x')],
            'r: align is one of center, end, start, stretch.',
        ),
        (
            [column('root', 'l'), a_list('l', 'a', direction=['up']), text('a', 'x')],
            'l: direction is one of horizontal, vertical.',
        ),
        (
            with_button(action={'event': {'name': 'go'}}, variant=['primary']),
            'b: variant is one of borderless, default, primary.',
        ),
        ([button('root', 'l')], "root: there is no component l for the button's words."),
        ([button('root', 'l'), column('l')], "root: a button's child is a Text, its words."),
        ([column('root', 'b'), button('b', 'l'), text('l', {'@path': '/x'})], PLAIN.format('l', 'text')),
        (
            with_button(action={'event': {'name': 'go'}}, variant='loud'),
            'b: variant is one of borderless, default, primary.',
        ),
        (with_button(action={'event': {'name': 'go'}}, size='big'), 'b: size is not taken here.'),
        (with_button(action='go'), f'b: a {FIELD}'),
        (with_button(action={'functionCall': {'@call': 'openUrl', 'args': {'url': 'https://x'}}}), f'b: a {FIELD}'),
        (with_button(action={'event': {'name': 'go'}, 'functionCall': {}}), f'b: a {FIELD}'),
        (with_button(action={'event': {'name': 3}}), f'b: a {FIELD}'),
        (with_button(action={'event': {'name': 'go', 'url': 'https://x'}}), f'b: a {FIELD}'),
        (with_button(action={'event': {'name': 'go', 'userMessage': {'@path': '/x'}}}), f'b: a {FIELD}'),
        (with_button(action={'event': {'name': 'go', 'context': ['x']}}), f'b: a {FIELD}'),
        (with_button(action={'event': {'name': 'go', 'context': {'a': {'@path': '/x'}}}}), f'b: a {FIELD}'),
        (label_is('Approve'), YES.format('Approve')),
        (label_is(' yes '), YES.format(' yes ')),
        (label_is('Ja!'), YES.format('Ja!')),
        (label_is('OK.'), YES.format('OK.')),
        (label_is('Allow?'), YES.format('Allow?')),
        ([text('root', 'Type your password below')], SECRET.format('Type your password below')),
        ([text('root', 'What is the code we sent you?')], SECRET.format('What is the code we sent you?')),
        ([text('root', 'Je pincode alsjeblieft')], SECRET.format('Je pincode alsjeblieft')),
        (
            [column('root', 'b'), button('b', 'l', fills='My password is'), text('l', 'Go')],
            SECRET.format('My password is'),
        ),
        ([text('root', 'x' * 4001)], 'The card is too long: at most 4000 characters of words.'),
        (
            [column('root', 'a', 'b'), text('a', 'x' * 2000), text('b', 'y' * 2001)],
            'The card is too long: at most 4000 characters of words.',
        ),
        (
            [column('root', *(f'c{n}' for n in range(60))), *(text(f'c{n}', 'x') for n in range(60))],
            'A card has at most 60 components.',
        ),
        (nested(9), 'The card is too deep: at most 8 components inside each other.'),
    ],
)
def test_a_card_that_is_not_valid_says_why(card: object, refused: str) -> None:
    assert check_card(card) == refused


@pytest.mark.parametrize(
    'card',
    [
        TRAINS,
        [text('root', 'Just words')],
        # At the limits.
        [text('root', 'x' * 4000)],
        [column('root', *(f'c{n}' for n in range(59))), *(text(f'c{n}', 'x') for n in range(59))],
        nested(8),
        [column('root', 'l'), a_list('l', 'a', align='center'), text('a', 'x')],
        [column('root', 'b'), button('b', 'l', fills=''), text('l', 'Go on')],
        [text('root', 'x', variant='caption')],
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
