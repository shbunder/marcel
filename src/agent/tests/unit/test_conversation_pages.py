"""MAR-107: the app loads the conversation a page at a time, from the newest back to the very first message.

`GET /conversation?limit=N` gives the newest N messages and says where the older ones start (`older`). `GET
/conversation?limit=N&before=<that>` gives the N before it. A page starts where a reply starts, so a reply is never
cut in two between pages.
"""

import asyncio

import pytest
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

from tests.support.app_driver import AppDriver

ANN = {'Authorization': 'Bearer ann-app-token'}


def _page(marcel: AppDriver, limit: int, before: str | None = None) -> dict:
    query = f'limit={limit}' if before is None else f'limit={limit}&before={before}'
    return marcel.client.get(f'/conversation?{query}', headers=ANN).json()


def _ids(page: dict) -> list[str]:
    return [message['id'] for message in page['messages']]


def test_paging_back_from_the_newest_reaches_the_very_first_message_once(marcel: AppDriver) -> None:
    for turn in range(30):
        marcel.say('ann', f'Question {turn}')
    everything = _ids(_page(marcel, 200))
    assert len(everything) == 60  # each exchange is the member's message and Marcel's reply

    pages: list[dict] = []
    page = _page(marcel, 7)
    pages.append(page)
    while page['older'] is not None:
        page = _page(marcel, 7, before=page['older'])
        pages.append(page)

    # Read from the first page back to the newest, the pages make up the whole conversation, each message once.
    joined = [message_id for page in reversed(pages) for message_id in _ids(page)]
    assert joined == everything
    # Asked for 7, a page starts at the member's message, so it holds 8: seven pages of 8 and one of 4.
    assert [len(page['messages']) for page in reversed(pages)] == [4, 8, 8, 8, 8, 8, 8, 8]


def test_a_page_begins_where_a_reply_begins_so_no_reply_is_cut_in_two(marcel: AppDriver) -> None:
    for turn in range(12):
        marcel.say('ann', f'Question {turn}')

    page = _page(marcel, 5)
    while page['older'] is not None:
        # The first message of every page is the member's own: the reply before it is whole on the page after.
        assert page['messages'][0]['role'] == 'user'
        page = _page(marcel, 5, before=page['older'])
    assert page['messages'][0]['role'] == 'user'


def test_the_newest_page_says_nothing_is_older_when_the_whole_conversation_fits(marcel: AppDriver) -> None:
    marcel.say('ann', 'Only one')

    page = _page(marcel, 50)

    assert page['older'] is None
    assert len(page['messages']) == 2  # the member's message and Marcel's reply


def test_a_message_that_arrives_while_paging_is_not_shown_twice(marcel: AppDriver) -> None:
    for turn in range(10):
        marcel.say('ann', f'Question {turn}')
    first = _page(marcel, 6)
    marcel.say('ann', 'A new one, after the first page')

    older = _page(marcel, 6, before=first['older'])

    assert set(_ids(older)).isdisjoint(_ids(first))
    assert _ids(older)[-1] not in _ids(first)


def test_an_unknown_point_in_a_short_conversation_gives_nothing(marcel: AppDriver) -> None:
    marcel.say('ann', 'Only one')

    page = _page(marcel, 5, before='no-such-message')

    assert page['messages'] == []
    assert page['older'] is None


def test_a_long_conversation_is_paged_past_the_first_read_window(marcel: AppDriver) -> None:
    # 120 messages: more than the first read of 100, so the pages back to the start read further.
    for turn in range(60):
        marcel.say('ann', f'Question {turn}')
    everything = _ids(_page(marcel, 200))
    assert len(everything) == 120

    pages: list[dict] = []
    page = _page(marcel, 9)
    pages.append(page)
    while page['older'] is not None:
        page = _page(marcel, 9, before=page['older'])
        pages.append(page)

    joined = [message_id for page in reversed(pages) for message_id in _ids(page)]
    assert joined == everything


def _exchange(said: str, answered: str) -> list:
    return [ModelRequest(parts=[UserPromptPart(content=said)]), ModelResponse(parts=[TextPart(content=answered)])]


def test_a_conversation_saved_under_another_scope_is_not_shown_to_the_member(marcel: AppDriver) -> None:
    # A conversation kept under another scope is not the member's, so it is not shown (private by default).
    store = marcel.conversations.of('ann')
    other = Conversation(conversation_id='ann', messages=_exchange('Not for Ann', 'Words'))
    saved = asyncio.run(store.save(other, scope='bob'))

    page = _page(marcel, 50)
    assert page['messages'] == []
    assert page['older'] is None
    # Also for a page before one of its messages: the other scope's entries are not the member's to page through.
    earlier = _page(marcel, 50, before=saved[1].id)
    assert earlier['messages'] == []
    assert earlier['older'] is None


def test_a_page_that_starts_at_the_second_entry_still_reaches_the_very_first_message(marcel: AppDriver) -> None:
    # Entries: a note (a request), then a request and its answer. The second page starts at the second entry, so the
    # first entry is still ahead, and its cursor must be given.
    store = marcel.conversations.of('ann')
    messages = [ModelRequest(parts=[UserPromptPart(content='The very first note')]), *_exchange('Second', 'Answer')]
    asyncio.run(store.save(Conversation(conversation_id='ann', messages=messages), scope='ann'))

    first = _page(marcel, 1)
    assert first['older'] is not None, 'the first entry is still ahead, so there is an older page'
    earlier = _page(marcel, 1, before=first['older'])

    assert 'The very first note' in str(earlier['messages'])
    assert earlier['older'] is None


def test_paging_back_through_a_long_conversation_reads_the_store_a_bounded_number_of_times(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    for turn in range(60):
        marcel.say('ann', f'Question {turn}')
    everything = _ids(_page(marcel, 200))
    reads: list[int | None] = []
    original = ConversationStore.load_entries

    async def counting(self: ConversationStore, conversation_id: str, **kwargs: object) -> object:
        reads.append(kwargs.get('limit'))  # type: ignore[arg-type]
        assert len(reads) <= 200, 'paging keeps reading the store'
        return await original(self, conversation_id, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ConversationStore, 'load_entries', counting)

    pages = [_page(marcel, 7)]
    while pages[-1]['older'] is not None:
        pages.append(_page(marcel, 7, before=pages[-1]['older']))

    joined = [message_id for page in reversed(pages) for message_id in _ids(page)]
    assert joined == everything
    assert None not in reads, 'a page never reads the whole conversation at once'


def test_a_read_that_brings_nothing_more_than_the_one_before_ends_the_paging(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A store that keeps giving the same two entries, whatever is asked: the paging reads twice, then stops.
    for turn in range(2):
        marcel.say('ann', f'Question {turn}')
    two = (asyncio.run(marcel.conversations.of('ann').load_entries('ann', scope='ann')) or [])[:2]
    reads: list[int | None] = []

    async def same_again(self: ConversationStore, conversation_id: str, **kwargs: object) -> object:
        reads.append(kwargs.get('limit'))  # type: ignore[arg-type]
        assert len(reads) <= 2, 'paging keeps asking for more from a store that gives nothing more'
        return two

    monkeypatch.setattr(ConversationStore, 'load_entries', same_again)

    page = _page(marcel, 1, before='no-such-message')

    assert page['messages'] == []
    assert page['older'] is None
    assert reads == [1, 2]
