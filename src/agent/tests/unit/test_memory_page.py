"""The Memory page (MAR-240): the member sees and forgets what their Marcel remembers, and a "remembered" mark shows in
the conversation where Marcel wrote a note, also after a reload.

The model is scripted: in each turn it writes the notes the test names, then says "Noted."
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from functools import partial
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.notes import INDEX, REMEMBERED, Note, grouped, is_a_name, learned_in
from tests.support.app_driver import AppDriver, events_in, start_marcel

type Write = dict[str, str]


def writing(*writes: Write, sent: list[ModelMessage] | None = None) -> FunctionModel:
    """A model that writes these notes, one call each, and then says it noted them. `sent`: given what it was sent."""

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if sent is not None:
            sent[:] = messages
        last = messages[-1]
        if isinstance(last, ModelRequest) and any(isinstance(part, ToolReturnPart) for part in last.parts):
            yield 'Noted.'
            return
        yield {
            index: DeltaToolCall(name='write_memory', json_args=json.dumps(write)) for index, write in enumerate(writes)
        }

    return FunctionModel(stream_function=stream)


@pytest.fixture
def marcel() -> Iterator[AppDriver]:
    with start_marcel() as marcel:
        yield marcel


def call(marcel: AppDriver, function: Callable[..., Awaitable[Any]], *args: object, **options: object) -> Any:
    """Calls this on the server's own event loop."""
    portal = marcel.client.portal
    assert portal is not None
    return portal.call(partial(function, *args, **options))


def headers(member: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {member}-app-token'}


def remember(marcel: AppDriver, member: str, *writes: Write) -> str:
    """The member says something; Marcel writes these notes. Returns the reply's event stream."""
    with marcel.agent.override(model=writing(*writes)):
        response = marcel.post_turn('Remember this', token=f'{member}-app-token')
    assert response.status_code == 200, response.text
    marcel.saw(member, response.text)
    return response.text


def marks_in(messages: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    return [(message['id'], message['content']) for message in messages if message.get('activityType') == REMEMBERED]


def conversation(marcel: AppDriver, member: str) -> dict[str, Any]:
    response = marcel.client.get('/conversation', headers=headers(member))
    assert response.status_code == 200, response.text
    return response.json()


def memory(marcel: AppDriver, member: str) -> list[dict[str, Any]]:
    response = marcel.client.get('/memory', headers=headers(member))
    assert response.status_code == 200, response.text
    return response.json()['groups']


def note(marcel: AppDriver, member: str, name: str) -> dict[str, Any]:
    response = marcel.client.get(f'/memory/{name}', headers=headers(member))
    assert response.status_code == 200, response.text
    return response.json()


# The mark in the conversation


def test_a_note_marcel_writes_shows_a_remembered_mark_at_once_and_after_a_reload(marcel: AppDriver) -> None:
    stream = remember(marcel, 'ann', {'content': '- Ann likes tea (2026-12-30).', 'file': 'drinks.md'})

    live = [event for event in events_in(stream) if event.get('activityType') == REMEMBERED]
    assert [event['content'] for event in live] == [{'note': 'drinks.md', 'text': 'Ann likes tea (2026-12-30).'}]
    assert live[0]['type'] == 'ACTIVITY_SNAPSHOT'
    [(mark_id, content)] = marks_in(conversation(marcel, 'ann')['messages'])
    assert content == {'note': 'drinks.md', 'text': 'Ann likes tea (2026-12-30).'}
    assert mark_id in conversation(marcel, 'ann')['times']


def test_the_model_is_sent_what_the_tool_answered_and_not_the_mark(marcel: AppDriver) -> None:
    sent: list[ModelMessage] = []
    with marcel.agent.override(model=writing({'content': 'Ann likes tea.'}, sent=sent)):
        marcel.say('ann', 'Remember this')

    [answer] = [
        part
        for message in sent
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == 'write_memory'
    ]
    told: Any = answer.content
    assert told['status'] == 'created'
    assert told['file'] == INDEX
    assert REMEMBERED not in str(told)


def test_a_write_that_only_takes_text_out_remembers_nothing(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': 'Ann likes tea. Ann likes cake.'})

    stream = remember(marcel, 'ann', {'content': '', 'old_text': ' Ann likes cake.'})

    assert [event for event in events_in(stream) if event.get('activityType') == REMEMBERED] == []
    assert len(marks_in(conversation(marcel, 'ann')['messages'])) == 1


# Listing


def test_the_memory_page_lists_only_the_members_own_notes(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': '- Ann likes tea.', 'file': 'drinks.md'})
    remember(marcel, 'ben', {'content': '- Ben plays football on Saturday.', 'file': 'sport.md'})

    assert memory(marcel, 'ann') == [{'title': None, 'notes': [{'name': 'drinks.md', 'line': 'Ann likes tea.'}]}]
    assert memory(marcel, 'ben') == [
        {'title': None, 'notes': [{'name': 'sport.md', 'line': 'Ben plays football on Saturday.'}]}
    ]


def test_a_member_without_notes_has_an_empty_memory_page(marcel: AppDriver) -> None:
    assert memory(marcel, 'ann') == []


def test_notes_stand_in_the_groups_of_the_index(marcel: AppDriver) -> None:
    index = '# Index\n- sport.md\n## People\n- ben.md: her brother\n- sport.md again\n## Places\n- home.md\n'
    remember(
        marcel,
        'ann',
        {'content': index},
        {'content': 'Ben is her brother.', 'file': 'ben.md'},
        {'content': 'Home is in Gent.', 'file': 'home.md'},
        {'content': 'Tennis on Tuesday.', 'file': 'sport.md'},
        {'content': 'A note the index does not name.', 'file': 'loose.md'},
    )

    assert memory(marcel, 'ann') == [
        {
            'title': None,
            'notes': [
                {'name': 'MEMORY.md', 'line': 'Index'},
                {'name': 'loose.md', 'line': 'A note the index does not name.'},
            ],
        },
        {
            'title': 'People',
            'notes': [
                {'name': 'ben.md', 'line': 'Ben is her brother.'},
                {'name': 'sport.md', 'line': 'Tennis on Tuesday.'},
            ],
        },
        {'title': 'Places', 'notes': [{'name': 'home.md', 'line': 'Home is in Gent.'}]},
    ]


def test_the_memory_page_needs_the_members_token(marcel: AppDriver) -> None:
    assert marcel.client.get('/memory').status_code == 401
    assert marcel.client.get('/memory/MEMORY.md').status_code == 401
    assert marcel.client.delete('/memory/MEMORY.md').status_code == 401
    assert marcel.client.get('/memory', headers=headers('nobody')).status_code == 401


# One note


def test_a_note_says_where_in_the_conversation_it_was_last_written(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': '- Ann likes tea.', 'file': 'drinks.md'})
    remember(marcel, 'ann', {'content': '- Ben is her brother.', 'file': 'people.md'})
    remember(marcel, 'ann', {'content': '- Ann likes coffee too.', 'file': 'drinks.md'})

    shown = note(marcel, 'ann', 'drinks.md')

    so_far = conversation(marcel, 'ann')
    marks = [mark_id for mark_id, content in marks_in(so_far['messages']) if content['note'] == 'drinks.md']
    assert shown == {
        'name': 'drinks.md',
        'line': 'Ann likes tea.',
        'text': '- Ann likes tea.\n- Ann likes coffee too.\n',
        'learned': {'message_id': marks[-1], 'at': so_far['times'][marks[-1]]},
        'side_chat_id': None,
    }


def test_a_note_written_in_a_side_chat_says_which(marcel: AppDriver) -> None:
    side_chat = marcel.start_side_chat('ann')
    with marcel.agent.override(model=writing({'content': 'Ann flies on Friday.', 'file': 'trips.md'})):
        marcel.say_on_the_side('ann', side_chat, 'Remember my flight')

    shown = note(marcel, 'ann', 'trips.md')

    assert shown['side_chat_id'] == side_chat
    assert shown['learned'] is not None
    side = marcel.client.get(f'/side-chats/{side_chat}', headers=headers('ann')).json()
    assert [mark_id for mark_id, _ in marks_in(side['messages'])] == [shown['learned']['message_id']]


def test_a_note_from_before_the_marks_says_nothing_of_where(marcel: AppDriver) -> None:
    call(marcel, marcel.memory.write, 'ann/memory/old.md', 'An old note.', expected_version=None)

    assert note(marcel, 'ann', 'old.md') == {
        'name': 'old.md',
        'line': 'An old note.',
        'text': 'An old note.',
        'learned': None,
        'side_chat_id': None,
    }


def test_another_members_note_cannot_be_read(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': 'Ann likes tea.', 'file': 'drinks.md'})

    response = marcel.client.get('/memory/drinks.md', headers=headers('ben'))

    assert response.status_code == 404
    assert response.json()['detail'] == 'There is no note of that name in your memory.'
    nl = marcel.client.get('/memory/drinks.md', headers={**headers('ben'), 'Accept-Language': 'nl'})
    assert nl.json()['detail'] == 'Er is geen notitie met die naam in je geheugen.'


@pytest.mark.parametrize('name', ['..%2Fann%2Fmemory%2Fdrinks.md', '..drinks.md', '.hidden.md', 'a%2Fb.md'])
def test_a_name_that_is_no_notes_finds_nothing(marcel: AppDriver, name: str) -> None:
    remember(marcel, 'ann', {'content': 'Ann likes tea.', 'file': 'drinks.md'})

    assert marcel.client.get(f'/memory/{name}', headers=headers('ben')).status_code == 404
    assert marcel.client.delete(f'/memory/{name}', headers=headers('ben')).status_code == 404
    assert note(marcel, 'ann', 'drinks.md')['text'] == 'Ann likes tea.\n'


# Forget this


def test_forget_this_deletes_the_note_and_the_index_lines_that_name_it(marcel: AppDriver) -> None:
    remember(
        marcel,
        'ann',
        {'content': '# Index\n- drinks.md: what Ann drinks\n- people.md: her family\n'},
        {'content': 'Ann likes tea.', 'file': 'drinks.md'},
        {'content': 'Ben is her brother.', 'file': 'people.md'},
    )

    response = marcel.client.delete('/memory/drinks.md', headers=headers('ann'))

    assert response.status_code == 204
    assert marcel.client.get('/memory/drinks.md', headers=headers('ann')).status_code == 404
    assert note(marcel, 'ann', INDEX)['text'] == '# Index\n- people.md: her family\n'
    assert note(marcel, 'ann', 'people.md')['text'] == 'Ben is her brother.\n'
    assert marcel.client.delete('/memory/drinks.md', headers=headers('ann')).status_code == 404


def test_forgetting_the_index_deletes_it_and_leaves_the_notes(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': '- people.md'}, {'content': 'Ben is her brother.', 'file': 'people.md'})

    assert marcel.client.delete(f'/memory/{INDEX}', headers=headers('ann')).status_code == 204

    assert memory(marcel, 'ann') == [{'title': None, 'notes': [{'name': 'people.md', 'line': 'Ben is her brother.'}]}]


def test_a_note_the_index_does_not_name_is_forgotten_and_the_index_stays_as_it_was(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': '- Ann likes tea.'}, {'content': 'Loose.', 'file': 'loose.md'})
    before = call(marcel, marcel.memory.read, f'ann/memory/{INDEX}', max_chars=1000)

    assert marcel.client.delete('/memory/loose.md', headers=headers('ann')).status_code == 204

    after = call(marcel, marcel.memory.read, f'ann/memory/{INDEX}', max_chars=1000)
    assert after == before


def test_forgetting_a_note_without_an_index_needs_none(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': 'Ann likes tea.', 'file': 'drinks.md'})

    assert marcel.client.delete('/memory/drinks.md', headers=headers('ann')).status_code == 204

    assert memory(marcel, 'ann') == []


def test_a_member_can_only_forget_their_own_notes(marcel: AppDriver) -> None:
    remember(marcel, 'ann', {'content': 'Ann likes tea.', 'file': 'drinks.md'})
    remember(marcel, 'ben', {'content': 'Ben likes milk.', 'file': 'milk.md'})

    assert marcel.client.delete('/memory/drinks.md', headers=headers('ben')).status_code == 404
    assert marcel.client.delete('/memory/milk.md', headers=headers('ben')).status_code == 204

    assert note(marcel, 'ann', 'drinks.md')['text'] == 'Ann likes tea.\n'
    assert memory(marcel, 'ben') == []


# The parts


@pytest.mark.parametrize(
    ('text', 'line'),
    [
        ('# Drinks\nTea.', 'Drinks'),
        ('\n\n  - * Tea, with milk  \nmore', 'Tea, with milk'),
        ('> quoted', 'quoted'),
        ('+ plus', 'plus'),
        ('\t-\ttabbed', 'tabbed'),
        ('', 'drinks'),
        ('#\n---\n', 'drinks'),
        ('x' * 300, 'x' * 200),
    ],
)
def test_a_notes_line_is_its_first_words(text: str, line: str) -> None:
    assert Note('drinks.md', text).line == line


def test_a_heading_of_the_first_level_ends_a_group_and_an_empty_one_starts_none() -> None:
    notes = [
        Note(INDEX, '## Food\n- a.md\n# Other\n- b.md\n##\n- c.md\n## Drink\n- d.md'),
        Note('a.md', 'A'),
        Note('b.md', 'B'),
        Note('c.md', 'C'),
        Note('d.md', 'D'),
    ]

    assert [(group['title'], [shown['name'] for shown in group['notes']]) for group in grouped(notes)] == [
        (None, ['MEMORY.md', 'b.md', 'c.md']),
        ('Food', ['a.md']),
        ('Drink', ['d.md']),
    ]


def test_groups_and_their_notes_keep_the_order_of_the_index() -> None:
    notes = [
        Note(INDEX, '## Zed\n- z.md\n- a.md\n## Alpha\n- b.md'),
        Note('a.md', 'A'),
        Note('b.md', 'B'),
        Note('z.md', 'Z'),
    ]

    assert [(group['title'], [shown['name'] for shown in group['notes']]) for group in grouped(notes)] == [
        (None, ['MEMORY.md']),
        ('Zed', ['z.md', 'a.md']),
        ('Alpha', ['b.md']),
    ]


def test_only_named_notes_have_a_group() -> None:
    assert grouped([Note('b.md', 'B'), Note('a.md', 'A')]) == [
        {'title': None, 'notes': [{'name': 'a.md', 'line': 'A'}, {'name': 'b.md', 'line': 'B'}]}
    ]
    assert grouped([]) == []
    only = grouped([Note(INDEX, '## Food\n- a.md'), Note('a.md', 'A')])
    assert only == [
        {'title': None, 'notes': [{'name': INDEX, 'line': 'Food'}]},
        {'title': 'Food', 'notes': [{'name': 'a.md', 'line': 'A'}]},
    ]


@pytest.mark.parametrize(
    ('name', 'fits'),
    [
        ('MEMORY.md', True),
        ('a', True),
        ('a' * 80, True),
        ('a' * 81, False),
        ('', False),
        ('.a', False),
        ('a/b', False),
        ('a..b', False),
        ('a b', False),
    ],
)
def test_a_notes_name_is_never_a_path(name: str, fits: bool) -> None:
    assert is_a_name(name) is fits


def test_where_a_note_was_learned_is_its_newest_mark() -> None:
    messages: list[dict[str, object]] = [
        {'id': '1', 'activityType': REMEMBERED, 'content': {'note': 'a.md'}},
        {'id': '2', 'activityType': REMEMBERED, 'content': {'note': 'b.md'}},
        {'id': '3', 'activityType': 'job_change', 'content': {'note': 'a.md'}},
        {'id': '4', 'activityType': REMEMBERED, 'content': 'a.md'},
        {'id': '5', 'activityType': REMEMBERED, 'content': {'note': 'a.md'}},
    ]

    assert learned_in(messages, {'1': 'then', '5': 'now'}, 'a.md') == {'message_id': '5', 'at': 'now'}
    assert learned_in(messages, {}, 'b.md') == {'message_id': '2', 'at': None}
    assert learned_in(messages, {}, 'c.md') is None
