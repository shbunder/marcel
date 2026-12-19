"""MAR-107: the app loads the conversation a page at a time, from the newest back to the very first message.

`GET /conversation?limit=N` gives the newest N messages and says where the older ones start (`older`). `GET
/conversation?limit=N&before=<that>` gives the N before it. A page starts where a reply starts, so a reply is never
cut in two between pages.
"""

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
