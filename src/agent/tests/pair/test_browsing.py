"""MAR-278: `browse(goal)`, from the member's message to a real page in a real browser and back.

marcel-agent as the server starts it, and beside it a family's service with the kit's browser, as its own program: a
real Chromium, behind the real gate, on a shop of that program. Only the models are stand-ins.
"""

import json
import re
from collections.abc import AsyncIterator, Callable, Generator, Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from tests.pair.test_with_a_kit_service import Marcel, Running, _ask, _marcel, _says_yes, marcels_key
from tests.support.app_driver import events_in, reply_text

__all__ = ['marcels_key']

type Call = tuple[str, dict[str, Any]]


@pytest.fixture(scope='module')
def browsing_service(marcels_key: Path) -> Generator[str]:
    running = Running(marcels_key, program=lambda fd: ['python', '-m', 'tests.a_family_with_a_browser', str(fd)])
    try:
        yield running.address
    finally:
        running.stop()


@pytest.fixture
def marcel(
    browsing_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Marcel]:
    yield from _marcel(browsing_service, 'browsing-family', marcels_key, tmp_path, monkeypatch)


def results(messages: list[ModelMessage]) -> list[Any]:
    """What the steps gave since the member's last message, or since the goal."""
    asked = [
        at for at, message in enumerate(messages) if any(isinstance(part, UserPromptPart) for part in message.parts)
    ]
    return [
        part.content
        for message in messages[max(asked, default=0) :]
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]


def ref(shown: Any, what: str) -> str:
    found = re.search(rf'{re.escape(what)}[^\n]*?\[ref=(\w+)\]', shown['outline'])
    assert found is not None, shown
    return found[1]


def models(helper: Callable[[list[Any]], Call | str]) -> FunctionModel:
    """Marcel's own model hands the goal to the helper and repeats what comes back; `helper` says its next step, given
    the results of the steps before."""

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        offered = {tool.name for tool in info.function_tools}
        had = results(messages)
        if 'browser_open' in offered:
            said = helper(had)
        else:
            assert 'browse' in offered and 'browser_click' not in offered
            said = str(had[-1]) if had else ('browse', {'goal': 'Which sizes are there?'})
        if isinstance(said, str):
            yield said
        else:
            yield {0: DeltaToolCall(name=said[0], json_args=json.dumps(said[1]))}

    return FunctionModel(stream_function=stream)


OPEN: Call = ('browser_open', {'address': 'http://shop.test/'})


def test_a_public_page_is_read_and_the_answer_names_its_addresses(marcel: Marcel) -> None:
    def helper(had: list[Any]) -> Call | str:
        if not had:
            return OPEN
        if len(had) == 1:
            return 'browser_click', {'on': ref(had[0], 'link "Sizes"')}
        return 'They have ' + re.findall(r'From \d+ to \d+', had[1]['outline'])[0]

    with marcel.agent.override(model=models(helper)):
        reply = reply_text(_ask(marcel, 'ben', 'Which sizes?'))

    assert reply == 'They have From 36 to 46\n\nAddresses:\n- http://shop.test/\n- http://shop.test/sizes'


@pytest.mark.parametrize('address', ['http://192.168.1.1/', 'http://router.test/', 'http://shop.test/away'])
def test_an_address_at_home_is_refused_and_the_helper_is_told_why(marcel: Marcel, address: str) -> None:
    def helper(had: list[Any]) -> Call | str:
        return f'I was told: {had[0]}' if had else ('browser_open', {'address': address})

    with marcel.agent.override(model=models(helper)):
        reply = reply_text(_ask(marcel, 'ben', 'Look there'))

    assert 'not on the public internet' in reply


def test_a_form_is_sent_only_after_the_members_yes_to_exactly_what_it_holds(marcel: Marcel) -> None:
    def helper(had: list[Any]) -> Call | str:
        if not had:
            return OPEN
        steps: dict[int, Call] = {
            1: ('browser_type', {'on': ref(had[0], 'textbox "Name"'), 'text': 'Ben'}),
            2: ('browser_click', {'on': ref(had[0], 'button "Order"')}),
        }
        if len(had) in steps:
            return steps[len(had)]
        if len(had) == 3:
            refused = str(had[2])
            assert 'Nothing was sent' in refused
            return 'browser_send', json.loads(refused[refused.index('{') :])
        return had[3]['title']

    with marcel.agent.override(model=models(helper)):
        [question] = events_in(_ask(marcel, 'ben', 'Order them'))[-1]['outcome']['interrupts']
        card = question['metadata']['card']
        details = {detail['name']: detail['value'] for detail in card['details']}
        reply = reply_text(_says_yes(marcel, 'ben', question['id']))

    assert (details['site'], details['address']) == ('shop.test', 'http://shop.test/order')
    assert details['sends'] == 'name: Ben'
    assert 'This may be an order' in str(card['says'])
    assert card['button'] == 'Send'
    assert reply == 'Thanks\n\nAddresses:\n- http://shop.test/order'


@pytest.mark.parametrize('member', ['ann', 'ben'])
def test_the_next_task_of_a_member_begins_with_nothing_of_the_one_before(marcel: Marcel, member: str) -> None:
    """Marcel closes the browser when a task ends, in the member's own name: the shop knows nobody again."""

    def helper(had: list[Any]) -> Call | str:
        # The shop gives everybody a basket, and this page says what the visitor came with.
        steps: list[Call] = [('browser_open', {'address': 'http://shop.test/basket'})] * 2
        if len(had) < len(steps):
            return steps[len(had)]
        return ' then '.join(re.findall(r'You came with: ([\w=]*)', str(shown['outline']))[0] for shown in had)

    for _ in range(2):
        with marcel.agent.override(model=models(helper)):
            reply = reply_text(_ask(marcel, member, 'Look in the basket'))
        assert reply.splitlines()[0] == 'nothing then basket=full'
