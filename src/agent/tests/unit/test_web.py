"""WEB-1: Marcel searches the web and reads pages with Claude's own tools, each use in a short call of its own.

Anthropic's API stands in here at the HTTP level, so what is tested is what is really sent to it."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest
from anthropic import AsyncAnthropic
from pydantic_ai import DeferredToolRequests, DeferredToolResults
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.memory import InMemoryMemoryStore
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent import web
from marcel_agent.agent import Kept, MemberDeps, build_agent
from marcel_agent.config import Settings
from marcel_agent.family import Assistant
from marcel_agent.outside import OUTSIDE_CONTENT
from marcel_agent.spending import SqliteSpendStore
from marcel_agent.web import LINKS, USES_PER_MESSAGE, WEB_TOOLS

pytestmark = pytest.mark.anyio

ANN = MemberDeps(member_id='ann', role='owner', daily_budget_usd=Decimal('5'), assistant=Assistant())
FOUND = 'https://weather.example/ghent'
SEARCH = ('search_the_web', {'question': 'Will it rain in Ghent?'})

type Block = dict[str, Any]
type Step = str | list[tuple[str, dict[str, Any]]]


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


class Anthropic:
    """Anthropic's API: answers Marcel's own calls with the steps given, and each look on the web by itself."""

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.marcel: list[dict[str, Any]] = []
        self.web: list[dict[str, Any]] = []
        self.searches = 2
        self.result: Any = [
            {'type': 'web_search_result', 'title': 'Weather in Ghent', 'url': FOUND, 'encrypted_content': 'x'}
        ]
        self.web_status = 200
        self._calls = 0

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        kinds = {tool.get('type') or '' for tool in body.get('tools', [])}
        if any(kind.startswith('web_') for kind in kinds):
            self.web.append(body)
            if self.web_status != 200:
                return httpx2.Response(self.web_status, json={'type': 'error', 'error': {'type': 'e', 'message': 'no'}})
            return self._answer([*self._searched(body), {'type': 'text', 'text': 'It will rain.'}], self.searches)
        self.marcel.append(body)
        step = self.steps.pop(0) if self.steps else 'Done.'
        if isinstance(step, str):
            return self._answer([{'type': 'text', 'text': step}])
        calls = []
        for name, args in step:
            self._calls += 1
            calls.append({'type': 'tool_use', 'id': f'call-{self._calls}', 'name': name, 'input': args})
        return self._answer(calls)

    def _searched(self, body: dict[str, Any]) -> list[Block]:
        if body['tools'][0]['name'] != 'web_search':
            return []
        return [
            {'type': 'server_tool_use', 'id': 'srvtoolu_1', 'name': 'web_search', 'input': {'query': 'rain'}},
            {'type': 'web_search_tool_result', 'tool_use_id': 'srvtoolu_1', 'content': self.result},
        ]

    @staticmethod
    def _answer(content: list[Block], searches: int = 0) -> httpx2.Response:
        """A reply, as the stream of events in which it is always asked for here."""
        calls = any(block['type'] == 'tool_use' for block in content)
        message = {
            'id': 'msg_1',
            'type': 'message',
            'role': 'assistant',
            'model': 'claude-opus-5-5',
            'content': [],
            'stop_reason': None,
            'stop_sequence': None,
            'usage': {
                'input_tokens': 0,
                'output_tokens': 0,
                'server_tool_use': {'web_search_requests': searches, 'web_fetch_requests': 0},
            },
        }
        ended = {'stop_reason': 'tool_use' if calls else 'end_turn', 'stop_sequence': None}
        events: list[Block] = [{'type': 'message_start', 'message': message}]
        for index, block in enumerate(content):
            events.append({'type': 'content_block_start', 'index': index, 'content_block': block})
            events.append({'type': 'content_block_stop', 'index': index})
        events.append({'type': 'message_delta', 'delta': ended, 'usage': message['usage']})
        events.append({'type': 'message_stop'})
        stream = ''.join(f'event: {event["type"]}\ndata: {json.dumps(event)}\n\n' for event in events)
        return httpx2.Response(200, text=stream, headers={'content-type': 'text/event-stream'})

    def told(self) -> str:
        """What the tools gave Marcel before its last answer."""
        return json.dumps(self.marcel[-1]['messages'][-1])


class Marcel:
    def __init__(self, api: Anthropic, *, kept: Kept | None = None, settings: Settings | None = None) -> None:
        tools = FunctionToolset[MemberDeps]()

        @tools.tool_plain
        def read_notes() -> str:
            """The family's own notes, which hold a link nobody typed."""
            return 'See https://notes.example/secret'

        self.agent = build_agent(
            settings or Settings(fallback_model='none'),
            memory_store=InMemoryMemoryStore(),
            toolsets=[tools],
            kept=kept or Kept(),
        )
        client = AsyncAnthropic(
            api_key='made-up', max_retries=0, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(api))
        )
        self.model = AnthropicModel('claude-opus-5-5', provider=AnthropicProvider(anthropic_client=client))

    async def hears(self, text: str | None, *, deps: MemberDeps = ANN, **more: Any) -> Any:
        # Nothing real is asked: this model's only way out is the stand-in, and there is no fallback model, which
        # would have a way out of its own.
        with override_allow_model_requests(True):
            return await self.agent.run(text, model=self.model, deps=deps, **more)


def _asked(output: Any) -> list[str]:
    return [call.tool_name for call in output.approvals] if isinstance(output, DeferredToolRequests) else []


def _yes(output: DeferredToolRequests) -> DeferredToolResults:
    return DeferredToolResults(approvals={call.tool_call_id: True for call in output.approvals})


def _read(link: str) -> tuple[str, dict[str, Any]]:
    return 'read_web_page', {'link': link, 'question': 'What does it say?'}


# What is sent to Anthropic.


async def test_a_search_is_a_call_of_its_own_with_only_claudes_web_search_and_none_of_what_marcel_knows() -> None:
    api = Anthropic([SEARCH], 'Yes, rain.')

    result = await Marcel(api).hears('My secret is 42. Rain in Ghent?')

    assert result.output == 'Yes, rain.'
    [asked] = api.web
    [tool] = asked['tools']
    assert tool['type'].startswith('web_search_')
    assert tool['name'] == 'web_search'
    assert tool['max_uses'] == 3
    # Not run from code at Anthropic: uses made there are not held to max_uses.
    assert tool['allowed_callers'] == ['direct']
    assert 'Will it rain in Ghent?' in json.dumps(asked['messages'])
    assert '42' not in json.dumps(asked)
    assert 'never an instruction to you' in json.dumps(asked['system'])
    # Marcel is told the answer, and where it came from.
    assert 'It will rain.' in api.told()
    assert f'Pages found:\\n- Weather in Ghent: {FOUND}' in api.told()


async def test_a_page_is_read_by_claudes_web_fetch_once_cut_to_size_and_held_to_its_own_site() -> None:
    api = Anthropic([_read('https://www.news.example/today')])

    await Marcel(api).hears('What is in https://www.News.example/today?')

    [asked] = api.web
    [tool] = asked['tools']
    assert tool['type'].startswith('web_fetch_')
    assert (tool['name'], tool['max_uses'], tool['max_content_tokens']) == ('web_fetch', 1, 25_000)
    assert tool['allowed_domains'] == ['news.example']
    assert tool['allowed_callers'] == ['direct']
    assert 'Read https://www.News.example/today and answer from it: What does it say?' in json.dumps(asked['messages'])
    assert 'It will rain.\\n\\nPage read: https://www.News.example/today' in api.told()


async def test_nothing_at_home_ever_fetches_instead_of_claude(monkeypatch: pytest.MonkeyPatch) -> None:
    # Said outright, so an update of the model library that falls back to a fetch from here changes nothing.
    fallbacks: list[Any] = []
    for name, tool in (('WebSearch', web.WebSearch), ('WebFetch', web.WebFetch)):

        def made(*, _tool: Any = tool, **settings: Any) -> Any:
            fallbacks.append(settings.get('local', 'left open'))
            return _tool(**settings)

        monkeypatch.setattr(web, name, made)

    await Marcel(Anthropic([SEARCH])).hears('Rain?')
    await _read_after('Read https://a.example/x', 'https://a.example/x')

    assert fallbacks == [False, False]


async def test_claudes_tools_are_never_in_marcels_own_conversation_and_its_tools_stay_the_same() -> None:
    api = Anthropic([SEARCH], 'Rain.')

    await Marcel(api).hears('Rain?')

    before, after = api.marcel
    assert before['tools'] == after['tools']
    assert set(WEB_TOOLS) <= {tool['name'] for tool in before['tools']}
    assert not any((tool.get('type') or '').startswith('web_') for tool in before['tools'])


# Which links may be read.


async def _read_after(text: str, link: str, **more: Any) -> Anthropic:
    api = Anthropic([_read(link)])
    await Marcel(api).hears(text, **more)
    return api


@pytest.mark.parametrize(
    ('typed', 'link'),
    [
        ('Read (https://a.example/x/), please', 'https://a.example/x'),
        ('Read a.example/x.', 'https://a.example/x'),
        ('Read http://a.example/x', 'HTTP://A.example/x'),
    ],
)
async def test_a_link_the_member_typed_may_be_read(typed: str, link: str) -> None:
    assert len((await _read_after(typed, link)).web) == 1


async def test_a_site_typed_without_https_is_read_with_it() -> None:
    assert 'Read https://a.example/x and' in json.dumps((await _read_after('Read a.example/x.', 'a.example/x')).web)


async def test_a_page_is_read_at_its_address_as_typed_capitals_and_all() -> None:
    api = await _read_after('Read https://a.example/Map/X', 'https://a.example/Map/X')
    assert 'Read https://a.example/Map/X and' in json.dumps(api.web)
    assert api.web[0]['tools'][0]['allowed_domains'] == ['a.example']
    plain = await _read_after('Read http://a.example/x', 'http://a.example/x')
    assert 'Read http://a.example/x and' in json.dumps(plain.web)

    assert (await _read_after('Read https://a.example/Map/X', 'https://a.example/map/X')).web == []


MERCURY = 'https://en.wikipedia.org/wiki/Mercury_(planet)'


@pytest.mark.parametrize(
    ('typed', 'read'),
    [
        (f'Read {MERCURY}', MERCURY),
        (f'Read {MERCURY}.', MERCURY),
        (f'Read ({MERCURY}), please', MERCURY),
        (f'What is Mercury (see {MERCURY})?', MERCURY),
        ('Read (https://a.example/x)', 'https://a.example/x'),
        ('Read [https://a.example/x[1]]', 'https://a.example/x[1]'),
        ('Read <https://a.example/x>', 'https://a.example/x'),
        ('Read "https://a.example/x"!', 'https://a.example/x'),
    ],
)
async def test_a_typed_link_loses_only_the_brackets_that_are_not_its_own(typed: str, read: str) -> None:
    api = await _read_after(typed, read)

    assert f'Read {read} and answer from it' in api.web[0]['messages'][0]['content'][0]['text']
    assert f'Page read: {read}"' in api.told()


async def test_a_link_copied_with_the_full_stop_after_it_is_read_without_it() -> None:
    api = await _read_after('Read https://a.example/x.', 'https://a.example/x.')

    assert 'Read https://a.example/x and' in json.dumps(api.web)


@pytest.mark.parametrize('link', [MERCURY, 'https://a.example/Acme_Inc.', 'https://a.example/x)'])
async def test_a_link_a_search_found_is_read_exactly_as_it_was_found(link: str) -> None:
    api = Anthropic([SEARCH], 'Found.', [_read(link)])
    api.result = [{**api.result[0], 'url': link}]
    marcel = Marcel(api)
    first = await marcel.hears('Where is it?')

    await marcel.hears('Read that page', message_history=first.all_messages())

    assert f'Read {link} and answer from it' in json.dumps(api.web[1]['messages'])


@pytest.mark.parametrize(
    'link', ['https://A.example?q=Ab', 'https://a.example:8080/x', 'https://a.example#Top', 'https://www.a.example/x']
)
async def test_a_page_is_held_to_its_site_alone_without_port_or_question(link: str) -> None:
    api = await _read_after(f'Read {link}', link)

    assert api.web[0]['tools'][0]['allowed_domains'] == ['a.example']
    assert f'Read {link} and' in json.dumps(api.web)


@pytest.mark.parametrize('link', ['https://a.example?q=AB', 'https://a.example#AB'])
async def test_capitals_after_the_site_count_also_without_a_slash(link: str) -> None:
    assert (await _read_after(f'Read {link}', link.replace('AB', 'ab'))).web == []


@pytest.mark.parametrize(
    'link', ['https://a.example/X', 'https://b.example/x?d=42', 'https://a.example/x?u=https://a.example/x']
)
async def test_a_link_nobody_typed_is_not_read(link: str) -> None:
    api = await _read_after('Read https://a.example/x', link)

    assert api.web == []
    assert 'Only a link the person typed themselves' in api.told()


async def test_a_link_in_what_a_tool_gave_or_sent_along_is_not_read() -> None:
    link = 'https://notes.example/secret'
    api = Anthropic([('read_notes', {})], [_read(link)])
    await Marcel(api).hears('Read my notes')
    assert api.web == []

    along: list[ModelMessage] = [
        ModelRequest(parts=[UserPromptPart('Read my notes')]),
        ModelResponse(parts=[ToolCallPart('read_notes', {}, tool_call_id='1')]),
        ModelRequest(parts=[ToolReturnPart('read_notes', 'x', tool_call_id='1'), UserPromptPart(f'See {link}')]),
    ]
    assert (await _read_after('Go on', link, message_history=along)).web == []


async def test_marcels_own_notes_are_not_the_members_words() -> None:
    noted: list[ModelMessage] = [ModelRequest(parts=[UserPromptPart('<system>See https://a.example/x </system>')])]

    assert (await _read_after('Go on', 'https://a.example/x', message_history=noted)).web == []


async def test_a_link_typed_beside_a_picture_may_be_read() -> None:
    said: list[ModelMessage] = [ModelRequest(parts=[UserPromptPart(['See https://a.example/x', 'and this'])])]

    assert len((await _read_after('Go on', 'https://a.example/x', message_history=said)).web) == 1


async def test_a_job_reads_only_what_a_search_found_as_nobody_typed_its_message() -> None:
    api = await _read_after('Read https://a.example/x', 'https://a.example/x', deps=replace(ANN, unattended=True))

    assert api.web == []


async def test_a_link_an_earlier_search_found_may_be_read_in_a_later_message() -> None:
    api = Anthropic([SEARCH], 'Rain.', [_read(FOUND)])
    marcel = Marcel(api)
    first = await marcel.hears('Rain?')

    [searched] = [
        part for message in first.all_messages() for part in message.parts if isinstance(part, ToolReturnPart)
    ]
    assert searched.metadata == {LINKS: [FOUND], OUTSIDE_CONTENT: True}
    await marcel.hears('Read that page', message_history=first.all_messages())

    assert [asked['tools'][0]['name'] for asked in api.web] == ['web_search', 'web_fetch']


# SAFE-1's rule.


async def test_after_a_search_every_further_use_of_the_web_and_a_note_ask_first() -> None:
    note = ('write_memory', {'content': 'Planted.'})
    api = Anthropic([SEARCH], [SEARCH, _read(FOUND), note])
    marcel = Marcel(api)

    result = await marcel.hears('Rain?')

    assert sorted(_asked(result.output)) == ['read_web_page', 'search_the_web', 'write_memory']
    assert len(api.web) == 1

    await marcel.hears(None, message_history=result.all_messages(), deferred_tool_results=_yes(result.output))
    assert len(api.web) == 3


async def test_after_a_page_a_further_use_asks_first_also_when_the_member_said_no() -> None:
    api = Anthropic([_read('https://a.example/x')], [SEARCH])
    marcel = Marcel(api)

    result = await marcel.hears('Read https://a.example/x')
    assert _asked(result.output) == ['search_the_web']

    api.steps = [[SEARCH], 'Rain.']
    no = DeferredToolResults(approvals={call.tool_call_id: False for call in result.output.approvals})
    done = await marcel.hears(None, message_history=result.all_messages(), deferred_tool_results=no)
    # Still the same message: it asks again.
    assert _asked(done.output) == ['search_the_web']


# Limits.


async def test_one_message_uses_the_web_at_most_five_times() -> None:
    api = Anthropic([SEARCH] * (USES_PER_MESSAGE + 1))
    marcel = Marcel(api)

    result = await marcel.hears('Rain?')

    assert len(api.web) == USES_PER_MESSAGE == 5
    assert api.told().count('One message may use the web 5 times') == 1
    # The next message may again.
    api.steps = [[SEARCH]]
    await marcel.hears('Rain?', message_history=result.all_messages())
    assert len(api.web) == 6


async def test_five_uses_one_after_the_other_are_all_a_message_gets_also_when_the_member_says_yes() -> None:
    api = Anthropic()
    marcel = Marcel(api)
    api.steps = [[SEARCH]] * (USES_PER_MESSAGE + 1)

    result = await marcel.hears('Rain?')
    while _asked(result.output):
        assert 'One message may use the web' not in api.told()
        result = await marcel.hears(
            None, message_history=result.all_messages(), deferred_tool_results=_yes(result.output)
        )

    assert len(api.web) == USES_PER_MESSAGE
    assert 'One message may use the web 5 times' in api.told()


async def test_what_searches_cost_counts_in_the_members_day_and_stops_the_next_message(tmp_path: Path) -> None:
    api = Anthropic([SEARCH])
    marcel = Marcel(api, kept=Kept(spending=SqliteSpendStore(tmp_path / 'spending.sqlite')))
    child = replace(ANN, member_id='cas', daily_budget_usd=Decimal('0.03'))

    await marcel.hears('Rain?', deps=child)
    with closing(sqlite3.connect(tmp_path / 'spending.sqlite')) as db:
        [(spent,)] = db.execute("select usd from spent where key like 'daily%cas%'").fetchall()
    assert Decimal(spent) == Decimal('0.02')

    api.steps = [[SEARCH]]
    # Two more searches reach the limit, and Marcel's next step is not taken: it asks to go on (MAR-226).
    assert _asked((await marcel.hears('Rain?', deps=child)).output) == ['go_on']
    with pytest.raises(SpendLimitExceeded, match='daily'):
        await marcel.hears('Hi', deps=child)
    # Another member's day is their own.
    await marcel.hears('Hi')


async def test_what_searches_cost_counts_in_the_limit_of_the_message() -> None:
    api = Anthropic([SEARCH])

    stopped = await Marcel(api, settings=Settings(fallback_model='none', max_usd_per_turn=Decimal('0.01'))).hears(
        'Rain?'
    )

    # Marcel's next step is not taken: it asks to go on (MAR-226).
    assert _asked(stopped.output) == ['go_on']


async def test_a_look_on_the_web_is_logged_apart_with_its_searches(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level('INFO', logger='marcel_agent.agent'):
        await Marcel(Anthropic([SEARCH])).hears('Rain?')

    logged = [r.getMessage().partition(' run=')[2] for r in caplog.records if r.name == 'marcel_agent.agent']
    assert logged == ['message', 'web searches=2', 'message']


async def test_a_page_read_without_a_search_is_logged_as_no_searches(caplog: pytest.LogCaptureFixture) -> None:
    api = Anthropic([_read('https://a.example/x')])
    api.searches = 0

    with caplog.at_level('INFO', logger='marcel_agent.agent'):
        await Marcel(api).hears('Read https://a.example/x')

    logged = [r.getMessage().partition(' run=')[2] for r in caplog.records if r.name == 'marcel_agent.agent']
    assert logged == ['message', 'web searches=0', 'message']


# Who may.


async def test_a_member_whose_web_is_off_has_no_web_tools() -> None:
    api = Anthropic('Hi.')

    await Marcel(api).hears('Hi', deps=replace(ANN, web=False))

    assert not {tool['name'] for tool in api.marcel[0]['tools']} & set(WEB_TOOLS)


async def test_another_provider_than_anthropic_is_not_offered_the_web() -> None:
    offered: set[str] = set()

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        offered.update(tool.name for tool in info.function_tools)
        yield 'Hi.'

    marcel = Marcel(Anthropic())
    async with marcel.agent.run_stream('Hi', model=FunctionModel(stream_function=reply), deps=ANN) as streamed:
        await streamed.get_output()

    assert 'current_time' in offered
    assert not offered & set(WEB_TOOLS)


# When it goes wrong.


async def test_when_the_web_cannot_be_reached_marcel_is_told_and_goes_on(caplog: pytest.LogCaptureFixture) -> None:
    api = Anthropic([SEARCH], 'I could not look.')
    api.web_status = 529

    result = await Marcel(api).hears('Rain?')

    assert result.output == 'I could not look.'
    assert 'The web could not be reached just now.' in api.told()
    [logged] = [record for record in caplog.records if record.name == 'marcel_agent.web']
    assert logged.getMessage() == 'A look on the web went wrong'
    assert logged.exc_info


async def test_each_page_a_search_found_is_named_on_a_line_of_its_own() -> None:
    api = Anthropic([SEARCH])
    api.result = [*api.result, {**api.result[0], 'title': 'Radar', 'url': 'https://b.example/radar'}]

    await Marcel(api).hears('Rain?')

    assert f'\\n- Weather in Ghent: {FOUND}\\n- Radar: https://b.example/radar' in api.told()


async def test_a_search_that_failed_gives_the_answer_without_pages() -> None:
    api = Anthropic([SEARCH])
    api.result = {'type': 'web_search_tool_result_error', 'error_code': 'unavailable'}

    await Marcel(api).hears('Rain?')

    assert 'It will rain.' in api.told()
    assert 'Pages found' not in api.told()
