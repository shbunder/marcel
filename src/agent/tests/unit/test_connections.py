import asyncio
import inspect
import threading
import time
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import AbstractContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

import fastmcp
import httpx2
import jwt
import mcp.types as mcp_types
import pytest
import uvicorn
from fastmcp.client.mixins.tools import ClientToolsMixin
from mcp import MCPError
from mcp.server import MCPServer
from pydantic_ai import Agent, ApprovalRequired, RunContext
from pydantic_ai.mcp import MCPToolset, ServerCapabilities
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults, ToolAnnotations, ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, DeferredLoadingToolset, WrapperToolset
from pydantic_ai.usage import RunUsage
from pydantic_ai_harness.memory import InMemoryMemoryStore
from starlette.applications import Starlette

from marcel_agent.agent import MemberDeps, build_agent
from marcel_agent.config import Settings
from marcel_agent.connections import (
    KIT,
    MANY_GROUPS,
    NOT_ANSWERING_LINE,
    Copy,
    Declaration,
    Group,
    KitService,
    MembersToken,
    SignedNote,
    _Gateway,
    connections_toolset,
    declared,
    gateway_not_answering,
    members_token,
)
from marcel_agent.family import Assistant, Role
from marcel_agent.notes import Notes
from tests.support.held_port import address_of, hold_a_port, never_accepting, silent
from tests.support.listing_service import LEFT, SLOW_TOOL_TAKES, listing_service


def _ctx(token: str = 'ann-gateway', member: str = 'ann', role: Role = 'owner') -> RunContext[MemberDeps]:
    deps = MemberDeps(
        member_id=member,
        role=role,
        connections_token=token,
        daily_budget_usd=Decimal('1'),
        assistant=Assistant(),
    )
    # Only .deps is read by the code under test.
    return cast(RunContext[MemberDeps], type('Ctx', (), {'deps': deps})())


READER = {
    'marcel/summary': 'I look up films',
    'marcel/group': 'media',
    'marcel/for': 'everyone',
    'marcel/startsLoaded': False,
}
WRITER = {
    'marcel/summary': 'I ask for a film',
    'marcel/group': 'media',
    'marcel/for': 'everyone',
    'marcel/startsLoaded': False,
    'marcel/asks': 'Request {title}[ as a {kind}] for the family?',
    'marcel/button': 'Request',
    'marcel/mayStand': False,
}


def _tool(*, read_only: bool | None = None, meta: dict[str, Any] | None = None) -> ToolDefinition:
    """A tool as the MCP toolset hands it on: the standard hints, and the tool's `_meta` as it arrived."""
    annotations = None if read_only is None else ToolAnnotations(read_only=read_only)
    return ToolDefinition(name='media_request', annotations=annotations, metadata={'meta': meta})


def test_a_gateway_is_called_with_the_members_own_token() -> None:
    assert members_token(_ctx('ben-gateway')) == 'ben-gateway'


def test_a_members_token_goes_with_each_request_and_is_remembered_as_refused_only_once_it_is() -> None:
    token = MembersToken('ben-gateway')

    def answered(status: int) -> bool:
        flow = token.auth_flow(httpx2.Request('POST', NOBODY))
        assert next(flow).headers['Authorization'] == 'Bearer ben-gateway'
        with pytest.raises(StopIteration):
            flow.send(httpx2.Response(status))
        return token.refused

    assert token.refused is False
    assert [answered(status) for status in (200, 500, 401, 200)] == [False, False, True, True]
    assert token.refusals == 1


def test_a_note_names_the_member_their_role_and_the_service(tmp_path: Path) -> None:
    notes = Notes.in_folder(tmp_path)

    note = _bearer(SignedNote(notes, member='ben', role='member', audience='our-family'))
    claims = jwt.decode(note, _public_key(notes), algorithms=['EdDSA'], audience='our-family')
    assert (claims['sub'], claims['role'], claims['aud']) == ('ben', 'member', 'our-family')


def test_every_request_gets_a_note_made_at_that_moment(tmp_path: Path) -> None:
    notes = Notes.in_folder(tmp_path)
    clock = [datetime(2026, 12, 13, 9, 0, tzinfo=UTC).timestamp()]
    auth = SignedNote(notes, member='ann', role='owner', audience='our-family', clock=lambda: clock[0])

    first = _bearer(auth)
    clock[0] += 600.5
    later = _bearer(auth)

    options: Any = {'verify_exp': False, 'verify_iat': False}
    read = [
        jwt.decode(n, _public_key(notes), algorithms=['EdDSA'], audience='our-family', options=options)
        for n in (first, later)
    ]
    assert read[1]['iat'] - read[0]['iat'] == 600
    assert read[1]['exp'] - read[1]['iat'] == 60


def _bearer(auth: httpx2.Auth) -> str:
    request = next(auth.auth_flow(httpx2.Request('POST', 'http://our-family.test/mcp')))
    scheme, _, note = request.headers['Authorization'].partition(' ')
    assert scheme == 'Bearer'
    return note


def _public_key(notes: Notes) -> Any:
    return jwt.PyJWKSet.from_dict(notes.public_keys()).keys[0]


# A server that is not a kit service: as before KIT-1b, only the standard read-only hint counts.


def test_a_tool_of_another_server_marked_read_only_runs_without_asking() -> None:
    assert declared(_tool(read_only=True), kit=False).reads is True


@pytest.mark.parametrize('read_only', [None, False])
def test_a_tool_of_another_server_not_marked_read_only_asks_first(read_only: bool | None) -> None:
    assert declared(_tool(read_only=read_only), kit=False).reads is False


def test_a_tool_of_another_server_asks_in_the_libraries_words_and_is_offered_to_everyone() -> None:
    declaration = declared(_tool(read_only=False, meta=WRITER), kit=False)

    # Its `_meta` is not read: only a kit service's is.
    assert declaration.approval({'title': 'Up'}) is None
    assert declaration.offered_to('member') is True


# A kit service: its declarations are read, cautiously.


def test_a_kit_tool_that_reads_and_says_so_completely_runs_without_asking() -> None:
    assert declared(_tool(read_only=True, meta=READER), kit=True).reads is True


@pytest.mark.parametrize(
    'meta',
    [
        None,
        {},
        {**READER, 'marcel/summary': None},
        {key: value for key, value in READER.items() if key != 'marcel/summary'},
        {**READER, 'marcel/group': 7},
        {key: value for key, value in READER.items() if key != 'marcel/group'},
        {**READER, 'marcel/for': 'grown-ups'},
        {key: value for key, value in READER.items() if key != 'marcel/for'},
        {**READER, 'marcel/startsLoaded': 'false'},
        {**READER, 'marcel/startsLoaded': 0},
        {key: value for key, value in READER.items() if key != 'marcel/startsLoaded'},
        {**READER, 'marcel/asks': 'Look it up?'},
        {**READER, 'marcel/button': 'Look'},
        {**READER, 'marcel/mayStand': True},
    ],
    ids=[
        'no meta',
        'empty meta',
        'summary not text',
        'no summary',
        'group not text',
        'no group',
        'unknown for',
        'no for',
        'startsLoaded as a string',
        'startsLoaded as a number',
        'no startsLoaded',
        'carries a question',
        'carries a button',
        'carries mayStand',
    ],
)
def test_a_kit_tool_marked_read_only_whose_declaration_is_not_exactly_right_asks_first(
    meta: dict[str, Any] | None,
) -> None:
    assert declared(_tool(read_only=True, meta=meta), kit=True).reads is False


@pytest.mark.parametrize('read_only', [None, False])
def test_a_kit_tool_not_marked_read_only_asks_first_whatever_it_declares(read_only: bool | None) -> None:
    assert declared(_tool(read_only=read_only, meta=READER), kit=True).reads is False


def test_a_writing_kit_tool_asks_with_its_question_filled_in_and_its_button() -> None:
    declaration = declared(_tool(read_only=False, meta=WRITER), kit=True)

    assert declaration.approval({'title': 'Up', 'kind': 'series'}) == {
        'question': 'Request Up as a series for the family?',
        'button': 'Request',
    }


@pytest.mark.parametrize(
    ('arguments', 'question'),
    [
        ({'title': 'Up'}, 'Request Up for the family?'),
        ({'title': 'Up', 'kind': None}, 'Request Up for the family?'),
        ({'title': 'Up', 'kind': ''}, 'Request Up for the family?'),
        ({'title': 'Up', 'kind': 'film'}, 'Request Up as a film for the family?'),
    ],
)
def test_an_optional_part_of_the_question_is_kept_only_when_its_blanks_have_values(
    arguments: dict[str, Any], question: str
) -> None:
    approval = declared(_tool(meta=WRITER), kit=True).approval(arguments)

    assert approval == {'question': question, 'button': 'Request'}


def test_an_optional_part_with_two_blanks_needs_both() -> None:
    meta = {**WRITER, 'marcel/asks': 'Book it[ from {start} to {end}]?'}

    assert declared(_tool(meta=meta), kit=True).approval({'start': 'Mon'}) == {
        'question': 'Book it?',
        'button': 'Request',
    }
    assert declared(_tool(meta=meta), kit=True).approval({'start': 'Mon', 'end': 'Fri'}) == {
        'question': 'Book it from Mon to Fri?',
        'button': 'Request',
    }


def test_a_blank_that_is_not_text_is_filled_with_its_value_written_as_json() -> None:
    meta = {**WRITER, 'marcel/asks': 'Set {count} timers, {loud}, for {names} at {place}?'}
    arguments = {'count': 3, 'loud': True, 'names': ['Ann', 'Ben'], 'place': {'room': 'kitchen'}}

    approval = declared(_tool(meta=meta), kit=True).approval(arguments)

    assert approval == {
        'question': 'Set 3 timers, true, for ["Ann","Ben"] at {"room":"kitchen"}?',
        'button': 'Request',
    }


def test_a_question_whose_required_blank_has_no_value_is_not_used() -> None:
    # The library's own question, which shows every argument, is then the honest one.
    assert declared(_tool(meta=WRITER), kit=True).approval({'kind': 'film'}) is None


@pytest.mark.parametrize(
    'meta',
    [
        {key: value for key, value in WRITER.items() if key != 'marcel/asks'},
        {key: value for key, value in WRITER.items() if key != 'marcel/button'},
        {**WRITER, 'marcel/asks': ['Request it?']},
        {**WRITER, 'marcel/button': True},
    ],
    ids=['no question', 'no button', 'question not text', 'button not text'],
)
def test_a_writing_kit_tool_without_both_its_question_and_button_asks_in_the_libraries_words(
    meta: dict[str, Any],
) -> None:
    declaration = declared(_tool(read_only=False, meta=meta), kit=True)

    assert declaration.reads is False
    assert declaration.approval({'title': 'Up'}) is None


# Who may have it.

ROLES: tuple[Role, ...] = ('owner', 'parent', 'member')


@pytest.mark.parametrize(
    ('audience', 'offered'),
    [
        ('everyone', {'owner', 'parent', 'member'}),
        # Today every role is an adult. When ADR-014 adds a child, a child is left out of these two.
        ('adults', {'owner', 'parent', 'member'}),
        ('children-with-permission', {'owner', 'parent', 'member'}),
        ('owner', {'owner'}),
        ('the-owner', {'owner'}),
        (None, {'owner'}),
        (3, {'owner'}),
    ],
)
def test_a_kit_tool_is_offered_to_the_roles_its_group_is_for(audience: object, offered: set[str]) -> None:
    declaration = declared(_tool(read_only=True, meta={**READER, 'marcel/for': audience}), kit=True)

    assert {role for role in ROLES if declaration.offered_to(role)} == offered


def test_a_declaration_says_plainly_what_it_found() -> None:
    assert declared(_tool(read_only=False, meta=WRITER), kit=True) == Declaration(
        reads=False,
        audience='everyone',
        asks='Request {title}[ as a {kind}] for the family?',
        button='Request',
    )


def test_a_gateways_tools_are_found_by_search() -> None:
    toolset = connections_toolset('http://gateway.test/mcp')

    assert isinstance(toolset, DeferredLoadingToolset)
    service = toolset.wrapped
    assert isinstance(service, MCPToolset)
    assert service.id == 'connections'
    # A failing tool is reported to the model as a failed result, so it can tell the member.
    assert service.tool_error_behavior == 'failed'


# A kit service, one group at a time. The pair tests prove it against the real example service;
# these show what the AI is offered for copies the example service cannot make.

NOBODY = 'http://127.0.0.1:9/mcp'
"""An address where nothing answers."""


def _kit_tool(name: str, group: str, *, audience: str = 'everyone', starts_loaded: object = False) -> mcp_types.Tool:
    meta = {**READER, 'marcel/group': group, 'marcel/for': audience, 'marcel/startsLoaded': starts_loaded}
    return mcp_types.Tool(
        name=name,
        description=f'{name}, for the AI',
        input_schema={'type': 'object'},
        meta=meta,
        annotations=mcp_types.ToolAnnotations(read_only_hint=True),
    )


def _described(*groups: object) -> dict[str, object]:
    return {KIT: {'kit': 1, 'groups': list(groups)}}


def _entry(group: str, audience: object = 'everyone', description: object = None) -> dict[str, object]:
    return {'id': group, 'description': description or f'The {group} group', 'for': audience}


def test_a_copy_keeps_the_services_groups_in_its_own_order() -> None:
    copy = Copy.of(_described(_entry('media'), _entry('admin', 'owner')), [_kit_tool('media_search', 'media')])

    assert copy.groups == (
        Group(id='media', description='The media group', audience='everyone'),
        Group(id='admin', description='The admin group', audience='owner'),
    )
    assert [tool.name for tool in copy.tools] == ['media_search']


def test_a_copy_leaves_out_every_group_that_is_not_exactly_as_the_kit_writes_it() -> None:
    copy = Copy.of(
        _described(
            'media',
            {'description': 'no id'},
            {'id': 3},
            _entry('Media'),
            _entry('9lives'),
            _entry('a' * 33),
            _entry('notes/admin'),
            _entry('a' * 32),
            _entry('notes', description=7),
            _entry('notes', description='a second notes'),
            _entry('odd', audience='the-owner'),
        ),
        [],
    )

    assert copy.groups == (
        Group(id='a' * 32, description=f'The {"a" * 32} group', audience='everyone'),
        Group(id='notes', description=None, audience='everyone'),
        Group(id='odd', description='The odd group', audience='owner'),
    )


@pytest.mark.parametrize(
    'experimental',
    [None, [], {}, {KIT: None}, {KIT: {'groups': {'id': 'media'}}}, {'marcel/other': {'groups': [_entry('media')]}}],
    ids=['nothing', 'a list', 'empty', 'kit is empty', 'groups not a list', 'another key'],
)
def test_a_service_that_does_not_describe_its_groups_has_none(experimental: object) -> None:
    assert Copy.of(experimental, [_kit_tool('media_search', 'media')]).groups == ()


def test_a_copy_gives_the_tools_of_one_group() -> None:
    tools = [_kit_tool('media_search', 'media'), _kit_tool('notes_list', 'notes'), _kit_tool('media_request', 'media')]

    assert [tool.name for tool in Copy.of(None, tools).tools_of('media')] == ['media_search', 'media_request']


@dataclass
class Seen:
    instructions: list[str] = field(default_factory=list[str])
    offered: list[set[str]] = field(default_factory=list[set[str]])
    answers: list[object] = field(default_factory=list[object])


def _offered(kit: KitService, role: Role, *calls: tuple[str, dict[str, Any]]) -> Seen:
    """Runs one turn for a member with this role. The model makes these calls in turn, then ends."""
    seen = Seen()

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.instructions.append(info.instructions or '')
        seen.offered.append({tool.name for tool in info.function_tools})
        seen.answers.extend(
            part.content
            for part in getattr(messages[-1], 'parts', [])
            if isinstance(part, ToolReturnPart) and part.tool_name != 'load_capability'
        )
        step = len(seen.offered) - 1
        if step < len(calls):
            return ModelResponse(parts=[ToolCallPart(*calls[step])])
        return ModelResponse(parts=[TextPart('done')])

    agent = Agent(
        FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset())),
        deps_type=MemberDeps,
        capabilities=[kit.capability()],
    )
    deps = MemberDeps(
        member_id='ben',
        role=role,
        connections_token='',
        daily_budget_usd=None,
        assistant=Assistant(),
    )
    agent.run_sync('hello', deps=deps)
    return seen


def _kit(copy: Copy, key: Path) -> KitService:
    kit = KitService(NOBODY, service='fam', notes=Notes(key))
    kit.copy = copy
    return kit


def _lines(instructions: str) -> list[str]:
    return [line for line in instructions.splitlines() if line.startswith('- fam')]


def test_a_member_is_shown_only_the_groups_for_them_and_a_tool_marked_exactly_to_start_loaded(tmp_path: Path) -> None:
    copy = Copy.of(
        _described(_entry('media'), _entry('admin', 'owner'), _entry('notes')),
        [
            _kit_tool('media_search', 'media', starts_loaded=True),
            _kit_tool('media_request', 'media'),
            _kit_tool('admin_status', 'admin', audience='everyone', starts_loaded=True),
            _kit_tool('notes_list', 'notes', starts_loaded='yes'),
        ],
    )

    seen = _offered(_kit(copy, tmp_path / 'key.pem'), 'member')

    assert _lines(seen.instructions[0]) == ['- fam/media: The media group', '- fam/notes: The notes group']
    assert seen.offered[0] == {'load_capability', 'media_search'}


def test_a_tool_for_the_owner_in_a_group_for_everyone_is_not_offered_to_a_member_even_when_loaded(
    tmp_path: Path,
) -> None:
    copy = Copy.of(
        _described(_entry('notes')),
        [_kit_tool('notes_list', 'notes'), _kit_tool('notes_wipe', 'notes', audience='owner')],
    )

    seen = _offered(_kit(copy, tmp_path / 'key.pem'), 'member', ('load_capability', {'id': 'fam/notes'}))

    assert seen.offered[1] == {'load_capability', 'notes_list'}


def test_a_tool_whose_group_the_service_did_not_describe_is_never_offered(tmp_path: Path) -> None:
    copy = Copy.of(_described(_entry('media')), [_kit_tool('media_search', 'media'), _kit_tool('loose_end', 'loose')])

    seen = _offered(_kit(copy, tmp_path / 'key.pem'), 'owner', ('load_capability', {'id': 'fam/media'}))

    assert seen.offered[1] == {'load_capability', 'media_search'}


def _groups(count: int) -> Copy:
    names = [f'group{number:02}' for number in range(count)]
    return Copy.of(_described(*(_entry(name) for name in names)), [_kit_tool(f'{name}_look', name) for name in names])


def test_up_to_fifteen_groups_are_shown_with_their_description_and_no_search(tmp_path: Path) -> None:
    seen = _offered(_kit(_groups(MANY_GROUPS), tmp_path / 'key.pem'), 'member')

    assert _lines(seen.instructions[0])[-1] == '- fam/group14: The group14 group'
    assert len(_lines(seen.instructions[0])) == 15
    assert seen.offered[0] == {'load_capability'}


def test_above_fifteen_groups_only_their_names_are_shown_and_the_ai_can_search_them(tmp_path: Path) -> None:
    copy = _groups(MANY_GROUPS + 1)
    last = (
        Group(id='group14', description=None, audience='everyone'),
        Group(id='group15', description='Films and Series', audience='everyone'),
    )
    copy = Copy((*copy.groups[:-2], *last), copy.tools)

    seen = _offered(
        _kit(copy, tmp_path / 'key.pem'),
        'member',
        ('find_groups', {'words': 'series BOOKS'}),
        ('find_groups', {'words': 'group01'}),
        ('find_groups', {'words': ''}),
        ('find_groups', {'words': 'xx'}),
    )

    assert _lines(seen.instructions[0])[:2] == ['- fam/group00', '- fam/group01']
    assert len(_lines(seen.instructions[0])) == 16
    assert seen.offered[0] == {'load_capability', 'find_groups'}
    films, group01, every, nothing = seen.answers
    assert films == [{'id': 'fam/group15', 'description': 'Films and Series'}]
    assert group01 == [{'id': 'fam/group01', 'description': 'The group01 group'}]
    assert len(every) == 16  # pyrefly: ignore[bad-argument-type]  (a list of groups)
    assert nothing == []


def test_the_groups_a_member_may_not_have_do_not_count_towards_the_fifteen(tmp_path: Path) -> None:
    copy = _groups(MANY_GROUPS)
    copy = Copy((*copy.groups, Group(id='admin', description='Admin', audience='owner')), copy.tools)

    seen = _offered(_kit(copy, tmp_path / 'key.pem'), 'member')

    assert seen.offered[0] == {'load_capability'}


def test_loading_a_capability_that_is_not_one_of_the_services_groups_asks_the_service_nothing(tmp_path: Path) -> None:
    kit = _kit(Copy.of(_described(_entry('media')), []), tmp_path / 'key.pem')
    ben = _ctx(member='ben', role='member')

    assert asyncio.run(kit.loaded('memory', ben)) is None
    assert asyncio.run(kit.loaded('fam/notes', ben)) is None
    assert asyncio.run(kit.loaded(None, ben)) is None
    kit.copy = None
    assert asyncio.run(kit.loaded('fam/media', ben)) is None


def test_a_group_whose_service_does_not_answer_says_so_when_it_is_loaded_and_is_logged(
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    # Only the slash at the end of the address is dropped.
    kit = KitService('http://127.0.0.1:9/X/', service='fam', notes=Notes(tmp_path / 'key.pem'))
    kit.copy = Copy.of(_described(_entry('media')), [])

    said = asyncio.run(kit.loaded('fam/media', _ctx(member='ben', role='member')))

    assert said == (
        'The fam service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )
    assert caplog.messages == ['The tools of fam/media could not be read at http://127.0.0.1:9/X/media']
    assert caplog.records[0].exc_info is not None


# Several connection services at once (KIT-8).


@dataclass
class Turns:
    """What the model was shown on each request of several turns, and what each tool call answered."""

    shown: list[tuple[str, tuple[ToolDefinition, ...]]] = field(
        default_factory=list[tuple[str, tuple[ToolDefinition, ...]]]
    )
    answers: list[object] = field(default_factory=list[object])
    sent: list[list[ModelMessage]] = field(default_factory=list[list[ModelMessage]])


def _turns(
    capabilities: list[Any],
    toolsets: list[Any],
    *turns: list[tuple[str, dict[str, Any]]],
    member: str = 'ben',
    members: tuple[str, ...] = (),
    before_turn: Callable[[int], None] = lambda _: None,
) -> Turns:
    """Runs these turns one after another. In each, the model makes its calls in order, then ends. `members`,
    when given, is who makes each turn: each member has their own conversation, and their own connections token,
    `<member>-gateway`. Otherwise every turn is `member`'s, in one conversation. `before_turn` is called with each
    turn's number before it starts."""
    seen = Turns()
    script: list[tuple[str, dict[str, Any]]] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.shown.append((info.instructions or '', tuple(info.function_tools)))
        seen.sent.append(list(messages))
        seen.answers.extend(
            part.content
            for part in getattr(messages[-1], 'parts', [])
            if isinstance(part, ToolReturnPart) and part.tool_name != 'load_capability'
        )
        if script:
            return ModelResponse(parts=[ToolCallPart(*script.pop(0))])
        return ModelResponse(parts=[TextPart('done')])

    agent = Agent(
        FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset())),
        deps_type=MemberDeps,
        capabilities=capabilities,
        toolsets=toolsets,
    )
    histories: dict[str, list[ModelMessage]] = {}
    for number, calls in enumerate(turns):
        who = members[number] if members else member
        deps = MemberDeps(
            member_id=who,
            role='member',
            connections_token=f'{who}-gateway',
            daily_budget_usd=None,
            assistant=Assistant(),
        )
        before_turn(number)
        script.extend(calls)
        histories[who] = agent.run_sync('hello', deps=deps, message_history=histories.get(who, [])).all_messages()
    return seen


def _weather(name: str, key: Path, *tools: str, earlier: tuple[KitService, ...] = ()) -> KitService:
    kit = KitService(NOBODY, service=name, notes=Notes(key), earlier=earlier)
    kit.copy = Copy.of(_described(_entry('weather')), [_kit_tool(tool, 'weather') for tool in tools])
    return kit


def _not_answering(service: str) -> str:
    return (
        f'The {service} service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )


def test_a_tool_name_two_kit_services_share_belongs_to_the_one_listed_first_and_the_clash_is_logged_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    new = _weather('new', tmp_path / 'key.pem', 'weather_forecast')
    old = _weather('old', tmp_path / 'key.pem', 'weather_forecast', 'weather_alerts', earlier=(new,))
    loads = [('load_capability', {'id': 'new/weather'}), ('load_capability', {'id': 'old/weather'})]

    seen = _turns(
        [new.capability(), old.capability()],
        [],
        [*loads, ('weather_forecast', {})],
        [*loads, ('weather_alerts', {})],
    )

    assert {tool.name for tool in seen.shown[2][1]} == {'load_capability', 'weather_forecast', 'weather_alerts'}
    # The call reached the first service: it is the one said not to answer (nothing listens at its address).
    assert seen.answers == [_not_answering('new'), _not_answering('old')]
    clashes = [record for record in caplog.records if record.levelname == 'WARNING' and 'offer' in record.message]
    assert [record.getMessage() for record in clashes] == [
        'Two connection services offer a tool named weather_forecast: it is taken from new, not from old.'
    ]


def test_the_clash_is_decided_by_the_order_the_services_are_listed_in(tmp_path: Path) -> None:
    old = _weather('old', tmp_path / 'key.pem', 'weather_forecast')
    new = _weather('new', tmp_path / 'key.pem', 'weather_forecast', earlier=(old,))

    seen = _turns(
        [old.capability(), new.capability()],
        [],
        [
            ('load_capability', {'id': 'new/weather'}),
            ('load_capability', {'id': 'old/weather'}),
            ('weather_forecast', {}),
        ],
    )

    assert seen.answers == [_not_answering('old')]


def test_a_service_listed_earlier_that_is_down_leaves_the_name_to_the_next(tmp_path: Path) -> None:
    down = KitService(NOBODY, service='down', notes=Notes(tmp_path / 'key.pem'))
    up = _weather('up', tmp_path / 'key.pem', 'weather_forecast', earlier=(down,))

    seen = _turns(
        [down.capability(), up.capability()],
        [],
        [('load_capability', {'id': 'up/weather'}), ('weather_forecast', {})],
    )

    assert seen.answers == [_not_answering('up')]


def test_what_the_model_is_sent_with_two_services_is_the_same_from_one_turn_to_the_next(tmp_path: Path) -> None:
    new = _weather('new', tmp_path / 'key.pem', 'weather_forecast', 'weather_alerts')
    films = KitService(NOBODY, service='films', notes=Notes(tmp_path / 'key.pem'), earlier=(new,))
    films.copy = Copy.of(
        _described(_entry('media'), _entry('notes')),
        [_kit_tool('media_search', 'media', starts_loaded=True), _kit_tool('notes_list', 'notes')],
    )

    seen = _turns([new.capability(), films.capability()], [], [], [], [])

    first, second, third = seen.shown
    assert first == second == third
    instructions, tools = first
    assert [line for line in instructions.splitlines() if line.startswith('- ')] == [
        '- new/weather: The weather group',
        '- films/media: The media group',
        '- films/notes: The notes group',
    ]
    assert {tool.name for tool in tools} == {'load_capability', 'media_search'}


GATEWAY_DOWN = (
    'The connection service at http://127.0.0.1:9/mcp is not answering, so the tools it gives cannot be '
    'found or used right now. Tell the person if they ask for something it does.'
)


def test_a_gateway_that_is_down_leaves_marcel_answering_with_the_other_services_and_says_so_plainly(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    new = _weather('new', tmp_path / 'key.pem', 'weather_forecast')

    seen = _turns(
        [new.capability()],
        [connections_toolset(NOBODY, kits=[new])],
        [('load_capability', {'id': 'new/weather'}), ('weather_forecast', {})],
        [],
    )

    first_instructions, first_tools = seen.shown[0]
    assert GATEWAY_DOWN in first_instructions
    assert '- new/weather: The weather group' in first_instructions
    assert {tool.name for tool in first_tools} == {'load_capability'}
    assert seen.answers == [_not_answering('new')]
    # The next turn is shown the same, so the prompt cache holds while it stays down.
    assert seen.shown[-1][0] == first_instructions
    logged = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    unreached = [record for record in logged if 'gateway' in record.getMessage()]
    assert [record.getMessage() for record in unreached] == [
        'The gateway at http://127.0.0.1:9/mcp could not be reached'
    ] * 2
    assert all(record.exc_info is not None for record in unreached)


@pytest.mark.parametrize('wrapped', [False, True], ids=['wrapped once', 'wrapped twice, as a time-out is'])
def test_a_gateway_that_fails_for_another_reason_than_not_being_reached_still_ends_the_turn(
    wrapped: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fails(self: MCPToolset[MemberDeps]) -> None:
        # As the library would report a session it opened but could not use: not a network failure.
        reason: Exception = ValueError('a bad answer')
        if wrapped:
            inner = RuntimeError('closed unexpectedly')
            inner.__cause__ = reason
            reason = inner
        raise RuntimeError('the session could not be used') from reason

    monkeypatch.setattr(MCPToolset, '__aenter__', fails)

    with pytest.raises(RuntimeError, match='the session could not be used'):
        _turns([], [connections_toolset(NOBODY)], [])


# A service that hangs: it takes the connection and never answers, or never even takes it (MAR-58).
# It is handed a short time to answer in. Without it the library waits five seconds or more.

HANGS = pytest.mark.parametrize('hanging', [silent, never_accepting])


def _soon[T](step: Callable[[], T]) -> T:
    """What `step` gives, if it takes less than the library's own five seconds. A busy computer can slow
    one try, so it gets three; a service not given the short time is too slow every time. Run beside the
    test, so a step that would wait for minutes is left behind instead of waited for."""
    for _ in range(3):
        given: list[T] = []
        running = threading.Thread(target=lambda given=given: given.append(step()), daemon=True)
        running.start()
        running.join(timeout=4)
        if given:
            return given[0]
        assert running.is_alive(), 'the step failed; its error is in the output'
    pytest.fail('the short time to answer in was not used')


def test_a_service_is_given_five_seconds_to_answer_unless_told_otherwise() -> None:
    for made in (connections_toolset, KitService):
        assert inspect.signature(made).parameters['answers_within'].default == 5.0


@HANGS
def test_a_gateway_that_hangs_is_given_up_on_and_the_model_is_told(
    hanging: Callable[[], AbstractContextManager[str]], caplog: pytest.LogCaptureFixture
) -> None:
    with hanging() as address:
        seen = _soon(lambda: _turns([], [connections_toolset(address, answers_within=0.2)], []))

    assert gateway_not_answering(address) in seen.shown[0][0]
    logged = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert {record.getMessage() for record in logged} == {f'The gateway at {address} could not be reached'}


@HANGS
def test_a_kit_service_that_hangs_is_given_up_on_at_the_start_at_a_load_and_at_a_call(
    hanging: Callable[[], AbstractContextManager[str]], tmp_path: Path
) -> None:
    with hanging() as address:
        kit = KitService(address, service='fam', notes=Notes(tmp_path / 'key.pem'), answers_within=0.2)
        assert _soon(lambda: asyncio.run(kit.refresh())) is False

        kit.copy = Copy.of(_described(_entry('media')), [_kit_tool('media_search', 'media', starts_loaded=True)])
        said = _soon(lambda: asyncio.run(kit.loaded('fam/media', _ctx(member='ben', role='member'))))
        seen = _soon(lambda: _turns([kit.capability()], [], [('media_search', {})]))

    assert said == _not_answering('fam')
    assert seen.answers == [_not_answering('fam')]


# A service that opens its session and only then hangs, on its list of tools (MAR-59). Only the listing
# is handed a short time; opening keeps its five seconds, so a busy computer does not change what is tested.

ERAS = pytest.mark.parametrize('era', ['modern', 'older'])
AT_ONCE = 0.05
"""Seconds a hanging list is waited for in these tests."""
AMPLY = 60.0
"""Seconds a healthy list gets in these tests: never reached."""


def _ended[T](step: Callable[[], T]) -> T:
    """What `step` gives. Run beside the test, so that one that waits for the library's five minutes fails
    the test instead. The twenty seconds are only that guard: no step comes near it, on a busy computer either."""
    given: list[T] = []
    running = threading.Thread(target=lambda: given.append(step()), daemon=True)
    running.start()
    running.join(timeout=20)
    assert not running.is_alive(), 'still waiting for the list of tools'
    assert given, 'the step failed; its error is in the output'
    return given[0]


FIND_THE_WEATHER: list[tuple[str, dict[str, Any]]] = [('search_tools', {'queries': ['weather']})]
ASK_THE_WEATHER: list[tuple[str, dict[str, Any]]] = [('weather_forecast', {})]
ASK_ANOTHER_TOOL: list[tuple[str, dict[str, Any]]] = [('weather_slowly', {})]


def _with_weather(url: str, key: Path, *, lists_within: float) -> KitService:
    """A kit service whose tools were read before, with one group."""
    kit = KitService(url, service='fam', notes=Notes(key), answers_within=AMPLY)
    kit.lists_within = lists_within
    kit.copy = Copy.of(
        _described(_entry('weather')),
        [_kit_tool(name, 'weather', starts_loaded=True) for name in ('weather_forecast', 'weather_slowly')],
    )
    return kit


def test_a_gateway_that_describes_itself_as_a_kit_service_asks_with_its_question_filled_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    described = property(lambda _: ServerCapabilities(experimental=[KIT]))
    monkeypatch.setattr(MCPToolset, 'capabilities', described)
    definition = _tool(meta={**READER, 'marcel/asks': 'Add "{line}"?', 'marcel/button': 'Add'})

    async def called() -> None:
        ctx = RunContext(deps=_ctx().deps, model=TestModel(), usage=RunUsage())
        gateway = _the_gateway_in(await connections_toolset(NOBODY).for_run(ctx))
        tool = gateway.tool_for_tool_def(definition, ctx=ctx)
        await gateway.call_tool(definition.name, {'line': 'milk'}, ctx, tool)

    with pytest.raises(ApprovalRequired) as asked:
        asyncio.run(called())
    assert asked.value.metadata == {'question': 'Add "milk"?', 'button': 'Add'}


def test_a_service_is_given_five_seconds_to_list_its_tools_unless_told_otherwise(tmp_path: Path) -> None:
    assert inspect.signature(connections_toolset).parameters['lists_within'].default == 5.0
    assert KitService(NOBODY, service='fam', notes=Notes(tmp_path / 'key.pem')).lists_within == 5.0


@ERAS
def test_a_gateway_that_hangs_on_its_list_is_given_up_on_and_the_other_services_tools_stay(
    era: Literal['modern', 'older'], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    other = _weather('other', tmp_path / 'key.pem', 'weather_alerts')
    with listing_service(era=era) as service:
        service.listing = 'hangs'
        gateway = connections_toolset(service.url, kits=[other], lists_within=AT_ONCE)
        seen = _ended(lambda: _turns([other.capability()], [gateway], [('load_capability', {'id': 'other/weather'})]))

    for instructions, _ in seen.shown:
        assert gateway_not_answering(service.url) in instructions
    assert 'weather_alerts' in {tool.name for tool in seen.shown[-1][1]}
    # The session that did open is closed like any other. Only the older kind has something to close.
    assert service.asked.count('DELETE') == (1 if era == 'older' else 0)
    # Given up on once, not again at every step of the same turn.
    told = [record for record in caplog.records if 'list of tools' in record.getMessage()]
    assert [record.getMessage() for record in told] == [
        f'The gateway at {service.url} opened a session but did not give its list of tools'
    ]
    assert told[0].exc_info is not None


@ERAS
def test_a_gateway_that_hangs_on_its_list_after_a_good_turn_is_told_as_a_line(era: Literal['modern', 'older']) -> None:
    with listing_service(era=era) as service:
        toolset = connections_toolset(service.url, lists_within=AMPLY)

        def hang_from_the_second(turn: int) -> None:
            if turn == 1:
                service.listing = 'hangs'
                _the_gateway_in(toolset).lists_within = AT_ONCE

        seen = _ended(lambda: _turns([], [toolset], [], [], before_turn=hang_from_the_second))

    down = gateway_not_answering(service.url)
    (first_instructions, first_tools), (second_instructions, second_tools) = seen.shown
    # What was sent before stays the same, so the prompt cache holds.
    assert first_instructions == second_instructions == ''
    assert [tool.name for tool in first_tools] == ['search_tools']
    assert [tool.name for tool in second_tools] == []
    assert down not in _lines_said(seen.sent[0])
    assert down in _lines_said(seen.sent[1])


@ERAS
@pytest.mark.parametrize('answer', ['fails', 500, 404])
def test_a_gateway_that_answers_its_list_with_an_error_is_treated_like_one_that_does_not_answer(
    answer: Any, era: Literal['modern', 'older'], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    other = _weather('other', tmp_path / 'key.pem', 'weather_alerts')
    with listing_service(era=era) as service:
        service.listing = answer
        gateway = connections_toolset(service.url, kits=[other], lists_within=AMPLY)
        seen = _turns([other.capability()], [gateway], [('load_capability', {'id': 'other/weather'})])

    for instructions, _ in seen.shown:
        assert gateway_not_answering(service.url) in instructions
    assert 'weather_alerts' in {tool.name for tool in seen.shown[-1][1]}
    assert service.asked.count('tools/list') == 1
    assert f'The gateway at {service.url} opened a session but did not give its list of tools' in [
        record.getMessage() for record in caplog.records
    ]


@ERAS
@pytest.mark.parametrize('status', [401, 403])
def test_a_token_the_gateway_refuses_only_at_its_list_still_ends_the_turn(
    status: int, era: Literal['modern', 'older']
) -> None:
    """To the MCP library this is the same error as any other answer that is not a list."""
    with listing_service(era=era) as service:
        service.listing = status
        with pytest.raises(MCPError):
            _turns([], [connections_toolset(service.url, lists_within=AMPLY)], [])


# Every way a gateway can go wrong while it opens its session or lists its tools (MAR-71). At `server/discover`
# most of these only tell the library to open the older way, so there only a broken connection counts.

BREAKS = ['closes', 'resets', 'breaks halfway']
WRONG_ANSWERS = ['breaks a stream', 'no json', 'a page', 'no list', 202, 307]
GOES_WRONG = [
    *[('modern', 'server/discover', way) for way in BREAKS],
    *[('older', 'initialize', way) for way in [*BREAKS, *WRONG_ANSWERS, 'fails', 500, 404, 'unknown version']],
    *[('older', 'notifications/initialized', way) for way in BREAKS[:2]],
    *[(era, 'tools/list', way) for era in ('modern', 'older') for way in [*BREAKS, *WRONG_ANSWERS]],
]


@pytest.mark.parametrize(('era', 'step', 'way'), GOES_WRONG)
def test_a_gateway_that_goes_wrong_in_any_way_leaves_the_member_an_answer_and_the_other_services_tools(
    era: Literal['modern', 'older'], step: str, way: Any, tmp_path: Path
) -> None:
    other = _weather('other', tmp_path / 'key.pem', 'weather_alerts')
    with listing_service(era=era) as service:
        service.goes_wrong[step] = way
        gateway = connections_toolset(service.url, kits=[other], answers_within=AMPLY, lists_within=AMPLY)
        seen = _ended(lambda: _turns([other.capability()], [gateway], [('load_capability', {'id': 'other/weather'})]))

    assert service.asked.count(step) == 1
    for instructions, _ in seen.shown:
        assert gateway_not_answering(service.url) in instructions
    assert 'weather_alerts' in {tool.name for tool in seen.shown[-1][1]}


def test_a_gateway_whose_list_never_ends_is_treated_like_one_that_does_not_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The library gives up after 250 pages; here after three, or the test would take ten seconds.
    monkeypatch.setattr(ClientToolsMixin.list_tools, '__defaults__', (3,))
    with listing_service(era='older') as service:
        service.goes_wrong['tools/list'] = 'no end'
        seen = _turns([], [connections_toolset(service.url, lists_within=AMPLY)], [])

    assert gateway_not_answering(service.url) in seen.shown[0][0]
    assert service.asked.count('tools/list') == 3


@pytest.mark.parametrize('way', BREAKS)
def test_a_gateway_whose_connection_broke_at_its_list_is_closed_without_an_error(
    way: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """The library can report one broken connection twice: at the list, and again when the session is closed."""
    ctx = RunContext(deps=_ctx().deps, model=TestModel(), usage=RunUsage())

    async def listed(url: str) -> object:
        toolset = await connections_toolset(url, lists_within=AMPLY).for_run(ctx)
        async with toolset:
            return await toolset.get_tools(ctx)

    with listing_service() as service:
        service.goes_wrong['tools/list'] = way
        assert asyncio.run(listed(service.url)) == {}

    told = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert [record.getMessage() for record in told] == [
        f'The gateway at {service.url} opened a session but did not give its list of tools',
        f'The session of the connection service at {service.url} broke before it was closed',
    ]
    assert all(record.exc_info is not None for record in told)


def test_an_error_of_the_turn_itself_is_not_hidden_by_a_gateway_whose_connection_broke() -> None:
    ctx = RunContext(deps=_ctx().deps, model=TestModel(), usage=RunUsage())

    async def goes_wrong_itself(url: str) -> None:
        toolset = await connections_toolset(url, lists_within=AMPLY).for_run(ctx)
        async with toolset:
            await toolset.get_tools(ctx)
            raise KeyError('from the turn')

    with listing_service() as service, pytest.raises(KeyError, match='from the turn'):
        service.goes_wrong['tools/list'] = 'closes'
        asyncio.run(goes_wrong_itself(service.url))


@pytest.mark.parametrize('way', [*BREAKS, 500])
def test_a_gateway_that_goes_wrong_only_when_it_is_closed_takes_nothing_from_the_turn(way: Any) -> None:
    with listing_service(era='older') as service:
        service.goes_wrong['DELETE'] = way
        seen = _turns([], [connections_toolset(service.url, lists_within=AMPLY)], [])

    assert service.asked.count('DELETE') == 1
    assert gateway_not_answering(service.url) not in seen.shown[0][0]
    assert [tool.name for tool in seen.shown[0][1]] == ['search_tools']


def test_a_fault_in_marcels_own_code_while_the_gateway_is_closed_still_ends_the_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    close = MCPToolset.__aexit__

    async def broken(self: MCPToolset[MemberDeps], *args: Any) -> None:
        await close(self, *args)
        if not self.is_running:
            raise KeyError('a mistake of our own')

    monkeypatch.setattr(MCPToolset, '__aexit__', broken)
    with listing_service() as service, pytest.raises(KeyError, match='a mistake of our own'):
        _turns([], [connections_toolset(service.url, lists_within=AMPLY)], [])


@pytest.mark.parametrize('then', ['answers', *BREAKS])
@pytest.mark.parametrize('status', [401, 403])
def test_a_token_the_gateway_refuses_while_it_opens_ends_the_turn_even_if_the_connection_then_breaks(
    status: int, then: Any
) -> None:
    with listing_service(era='older') as service:
        service.goes_wrong = {'server/discover': status, 'initialize': status if then == 'answers' else then}
        with pytest.raises(MCPError if then == 'answers' else RuntimeError):
            _turns([], [connections_toolset(service.url, answers_within=AMPLY)], [])


@pytest.mark.parametrize('step', ['server/discover', 'tools/list', 'tools/call'])
def test_a_fault_in_marcels_own_code_while_it_asks_the_gateway_still_ends_the_turn(
    step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Here our own code runs inside the library, which can report it like a broken connection."""
    sign = MembersToken.auth_flow

    def broken(self: MembersToken, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        if step.encode() in request.content:
            raise KeyError('a mistake of our own')
        yield from sign(self, request)

    monkeypatch.setattr(MembersToken, 'auth_flow', broken)
    with listing_service() as service, pytest.raises((KeyError, RuntimeError), match='a mistake of our own'):
        gateway = connections_toolset(service.url, answers_within=AMPLY, lists_within=AMPLY)
        _turns([], [gateway], [*FIND_THE_WEATHER, *ASK_THE_WEATHER])


def test_a_fault_in_marcels_own_code_while_the_gateway_lists_still_ends_the_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise KeyError('a mistake of our own')

    monkeypatch.setattr('marcel_agent.connections.declared', broken)
    with listing_service() as service, pytest.raises(KeyError):
        _turns([], [connections_toolset(service.url, lists_within=AMPLY)], [])


def _the_gateway_in(toolset: AbstractToolset[MemberDeps]) -> Any:
    """The gateway itself, inside the library's layer that makes its tools found by search."""
    assert isinstance(toolset, WrapperToolset)
    return toolset.wrapped


# In the next two, the service is made with a time for the list that is shorter than the call, and given more
# only while it lists. So a call cut off by that time fails them on a fast and on a slow computer.
SHORTER_THAN_THE_CALL = SLOW_TOOL_TAKES / 10


def test_a_call_to_a_gateway_may_take_longer_than_its_list_may() -> None:
    ctx = RunContext(deps=_ctx().deps, model=TestModel(), usage=RunUsage())

    async def called(url: str) -> object:
        toolset = await connections_toolset(url, lists_within=SHORTER_THAN_THE_CALL).for_run(ctx)
        _the_gateway_in(toolset).lists_within = AMPLY
        async with toolset:
            tools = await toolset.get_tools(ctx)
            _the_gateway_in(toolset).lists_within = SHORTER_THAN_THE_CALL
            return await toolset.call_tool('weather_slowly', {}, ctx, tools['weather_slowly'])

    with listing_service() as service:
        answer = asyncio.run(called(service.url))

    assert 'sunny at last' in str(answer)


def test_a_call_to_a_kit_service_may_take_longer_than_its_list_may(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Any] = []
    enter = MCPToolset.__aenter__

    async def noted(self: MCPToolset[MemberDeps]) -> MCPToolset[MemberDeps]:
        opened.append(self)
        return await enter(self)

    def give(seconds: float) -> None:
        for service in opened:
            service.lists_within = seconds

    def model(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
        answers = [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
        give(SHORTER_THAN_THE_CALL if answers else AMPLY)  # The first call lists the tools.
        if len(answers) == 2:
            return ModelResponse(parts=[TextPart(str(answers[1].content))])
        return ModelResponse(parts=[ToolCallPart('weather_slowly' if answers else 'weather_forecast', {})])

    monkeypatch.setattr(MCPToolset, '__aenter__', noted)
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=SHORTER_THAN_THE_CALL)
        agent = Agent(FunctionModel(model), deps_type=MemberDeps, capabilities=[kit.capability()])
        answer = agent.run_sync('hello', deps=_ctx().deps).output

    assert 'sunny at last' in answer


@ERAS
def test_a_kit_service_that_hangs_on_its_list_is_given_up_on_at_the_start_and_at_a_load(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    with listing_service(era=era) as service:
        service.listing = 'hangs'
        kit = KitService(service.url, service='fam', notes=Notes(tmp_path / 'key.pem'))
        kit.lists_within = AT_ONCE
        assert _ended(lambda: asyncio.run(kit.refresh())) is False
        first = _ended(lambda: _turns([kit.capability()], [], []))

        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AT_ONCE)
        said = _ended(lambda: asyncio.run(kit.loaded('fam/weather', _ctx(member='ben', role='member'))))

    assert f'- fam: {NOT_ANSWERING_LINE}' in first.shown[0][0]
    assert said == _not_answering('fam')
    # It opened its session each time: what hung is the list.
    assert service.asked.count('server/discover') == 3


@ERAS
def test_a_tool_of_a_kit_service_that_hangs_on_its_list_is_not_called_and_the_model_is_told(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    """The MCP library lists the tools by itself after the first call of a session. With a list that hangs,
    the tool had done its work, and the member waited, and the model heard that the call had failed."""
    with listing_service(era=era) as service:
        service.listing = 'hangs'
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AT_ONCE)
        seen = _ended(lambda: _turns([kit.capability()], [], [('weather_forecast', {})]))

    assert seen.answers == [_not_answering('fam')]
    assert 'tools/call' not in service.asked


@ERAS
def test_a_kit_service_that_opens_slowly_is_not_cut_off_by_the_time_for_the_list(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    with listing_service(era=era) as service:
        service.opens_slowly = True
        service.listing = 'hangs'
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AT_ONCE)
        _ended(lambda: _turns([kit.capability()], [], [('weather_forecast', {})]))

    assert 'server/discover' in service.asked
    assert LEFT not in service.asked


def test_a_writing_tool_of_a_kit_service_that_hangs_asks_the_member_before_anything_reaches_the_service(
    tmp_path: Path,
) -> None:
    writing = _kit_tool('weather_change', 'weather', starts_loaded=True).model_copy(update={'annotations': None})
    with listing_service() as service:
        service.listing = 'hangs'
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AT_ONCE)
        kit.copy = Copy.of(_described(_entry('weather')), [writing])
        agent = Agent(
            FunctionModel(lambda _, __: ModelResponse(parts=[ToolCallPart('weather_change', {})])),
            deps_type=MemberDeps,
            output_type=[str, DeferredToolRequests],
            capabilities=[kit.capability()],
        )
        output = _ended(lambda: agent.run_sync('hello', deps=_ctx().deps).output)

    assert isinstance(output, DeferredToolRequests)
    assert [call.tool_name for call in output.approvals] == ['weather_change']
    assert service.asked == []


def test_a_kit_service_that_fails_on_its_list_is_said_not_to_answer(tmp_path: Path) -> None:
    with listing_service() as service:
        service.listing = 'fails'
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        seen = _turns([kit.capability()], [], [('weather_forecast', {})])

    assert seen.answers == [_not_answering('fam')]
    assert 'tools/call' not in service.asked


def test_a_kit_service_that_answers_is_called_and_lists_its_tools_once_in_a_turn(tmp_path: Path) -> None:
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        seen = _turns([kit.capability()], [], [('weather_forecast', {}), ('weather_forecast', {})])

    assert 'sunny, says the service' in str(seen.answers)
    assert [method for method in service.asked if method.startswith('tools/')] == [
        'tools/list',
        'tools/call',
        'tools/call',
    ]


# A service that goes wrong at a tool call, or a kit service at the list asked for just before it (MAR-91).

type Kind = Literal['gateway', 'kit']
KINDS = pytest.mark.parametrize('kind', ['gateway', 'kit'])
ANSWERS_WRONGLY = [*WRONG_ANSWERS, 'fails', 'refuses', 404, 500]


def _named(kind: Kind, url: str) -> str:
    return 'fam service' if kind == 'kit' else f'connection service at {url}'


def _not_known(who: str) -> str:
    return (
        f'The {who} did not answer this call as it should, so it is not known whether what was asked was done. '
        'Do not ask for it again on your own: tell the person, who can decide whether to try again.'
    )


def _not_sent(who: str) -> str:
    return (
        f'The connection to the {who} broke earlier, so this call was not sent. '
        'Tell the person, who can try again with their next message.'
    )


def _asked_of(kind: Kind, url: str, key: Path, *calls: tuple[str, dict[str, Any]]) -> Turns:
    """One turn in which the model makes these calls to the tools of a service of this kind."""
    if kind == 'kit':
        return _ended(lambda: _turns([_with_weather(url, key, lists_within=AMPLY).capability()], [], [*calls]))
    gateway = connections_toolset(url, answers_within=AMPLY, lists_within=AMPLY)
    return _ended(lambda: _turns([], [gateway], [*FIND_THE_WEATHER, *calls]))


def _told(seen: Turns) -> list[object]:
    """What the model was told of each of its calls for the weather."""
    return [
        part.content
        for message in seen.sent[-1]
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name in ('weather_forecast', 'weather_slowly')
    ]


@KINDS
@ERAS
@pytest.mark.parametrize('way', BREAKS)
@pytest.mark.parametrize('then', [ASK_THE_WEATHER, ASK_ANOTHER_TOOL], ids=['the same tool again', 'another tool'])
def test_a_service_that_breaks_the_connection_at_a_call_leaves_the_member_an_answer_and_the_model_is_told(
    then: list[tuple[str, dict[str, Any]]],
    way: Any,
    era: Literal['modern', 'older'],
    kind: Kind,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = way
        seen = _asked_of(kind, service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER, *then)

    who = _named(kind, service.url)
    first, second = _told(seen)
    # Which of the two it is depends on what the library notices first: the broken connection, or its own end.
    assert first in (_not_known(who), f'{_not_known(who)} What was reported: Connection closed')
    assert second == _not_sent(who)
    assert service.asked.count('tools/call') == 1
    told = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert told[0].getMessage() == f'The call of weather_forecast went wrong at the {who}'
    assert told[0].exc_info is not None


@KINDS
@ERAS
@pytest.mark.parametrize('way', ANSWERS_WRONGLY)
def test_a_service_that_answers_a_call_with_something_else_leaves_it_not_known_whether_it_was_done(
    way: Any, era: Literal['modern', 'older'], kind: Kind, tmp_path: Path
) -> None:
    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = way
        # More often than the library lets a model try again before it ends the turn.
        seen = _asked_of(kind, service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER * 3, *ASK_ANOTHER_TOOL)

    told = _told(seen)
    assert len(told) == 4
    assert all(str(answer).startswith(_not_known(_named(kind, service.url))) for answer in told)
    assert not any('validation error' in str(answer) for answer in told)


@KINDS
@pytest.mark.parametrize('way', ['no content', 'wrong content'])
def test_a_tool_that_did_its_work_and_answered_without_what_it_promised_is_not_said_to_have_done_nothing(
    way: Any, kind: Kind, tmp_path: Path
) -> None:
    with listing_service(era='older') as service:
        service.goes_wrong['tools/call'] = way
        seen = _asked_of(kind, service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == [_not_known(_named(kind, service.url))]


@KINDS
@pytest.mark.parametrize(
    ('way', 'reported'),
    [
        ('fails', ' What was reported: Method not found'),
        ('refuses', ' What was reported: There is no such place'),
        (500, ' What was reported: Server returned an error response'),
        ('breaks a stream', ' What was reported: SSE stream ended without a response'),
        ('no json', ''),
    ],
)
def test_what_was_reported_of_a_call_that_went_wrong_is_told_too_unless_it_is_only_for_developers(
    way: Any, reported: str, kind: Kind, tmp_path: Path
) -> None:
    with listing_service() as service:
        service.goes_wrong['tools/call'] = way
        seen = _asked_of(kind, service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == [_not_known(_named(kind, service.url)) + reported]


@KINDS
@ERAS
def test_a_tool_whose_promise_cannot_be_read_is_not_said_to_have_done_nothing(
    era: Literal['modern', 'older'], kind: Kind, tmp_path: Path
) -> None:
    """The library finds out only once the tool has done its work and answered."""
    with listing_service(era=era) as service:
        service.listing = 'bad schema'
        seen = _asked_of(kind, service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == [_not_known(_named(kind, service.url))]
    assert service.asked.count('tools/call') == 1


@KINDS
def test_what_a_tool_itself_says_went_wrong_is_told_in_its_own_words(kind: Kind, tmp_path: Path) -> None:
    with listing_service() as service:
        service.goes_wrong['tools/call'] = 'says no'
        seen = _asked_of(kind, service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == ['No such city']


@KINDS
@ERAS
def test_of_two_actions_at_the_same_moment_each_that_was_sent_is_not_known_to_be_done(
    era: Literal['modern', 'older'], kind: Kind, tmp_path: Path
) -> None:
    def asks_for_two(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
        part = messages[-1].parts[-1]
        if isinstance(part, ToolReturnPart) and part.tool_name == 'weather_change':
            return ModelResponse(parts=[TextPart('done')])
        if kind == 'gateway' and len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart(*FIND_THE_WEATHER[0])])
        return ModelResponse(parts=[ToolCallPart('weather_change', {}), ToolCallPart('weather_change', {})])

    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = 'closes'
        agent = _agent_with(kind, service.url, tmp_path / 'key.pem', asks_for_two)
        asked = _ended(lambda: agent.run_sync('change the weather twice', deps=_ctx().deps))
        yes = DeferredToolResults(approvals={call.tool_call_id: True for call in asked.output.approvals})
        history = asked.all_messages()
        answered = _ended(lambda: agent.run_sync(deps=_ctx().deps, message_history=history, deferred_tool_results=yes))

    who = _named(kind, service.url)
    told = [
        str(part.content)
        for message in answered.new_messages()
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == 'weather_change'
    ]
    not_known = [answer for answer in told if answer.startswith(_not_known(who))]
    assert len(told) == 2
    assert len(not_known) >= service.asked.count('tools/call') >= 1
    # Whatever else is said, is said of a call that did not go out: after the break, or still at the kit's list.
    assert {answer for answer in told if answer not in not_known} <= {_not_sent(who), _not_answering('fam')}


@KINDS
@pytest.mark.parametrize('step', ['direct_call_tool', 'list_tools'])
def test_a_fault_in_marcels_own_code_around_a_call_is_not_taken_for_the_services(
    step: str, kind: Kind, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Here the session stays whole, so closing it does not show the fault either."""

    async def broken(*_: object, **__: object) -> None:
        raise KeyError('a mistake of our own')

    monkeypatch.setattr(MCPToolset, step, broken)
    with listing_service() as service, pytest.raises(KeyError, match='a mistake of our own'):
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        if kind == 'kit':
            _turns([kit.capability()], [], ASK_THE_WEATHER)
        else:
            gateway = connections_toolset(service.url, answers_within=AMPLY, lists_within=AMPLY)
            _turns([], [gateway], [*FIND_THE_WEATHER, *ASK_THE_WEATHER])


@KINDS
@pytest.mark.parametrize('status', [401, 403])
def test_a_caller_refused_only_at_a_call_is_told_as_refused_and_what_follows_is_not(
    status: int, kind: Kind, tmp_path: Path
) -> None:
    told: list[object] = []
    with listing_service() as service:
        service.goes_wrong['tools/call'] = status

        def then_goes_wrong(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
            part = messages[-1].parts[-1]
            if isinstance(part, ToolReturnPart) and part.tool_name == 'weather_forecast':
                told.append(part.content)
                service.goes_wrong['tools/call'] = status if len(told) == 1 else 500
            if len(told) == 3:
                return ModelResponse(parts=[TextPart('done')])
            found = kind == 'kit' or len(messages) > 1
            return ModelResponse(parts=[ToolCallPart(*(ASK_THE_WEATHER if found else FIND_THE_WEATHER)[0])])

        _ended(
            lambda: _agent_with(kind, service.url, tmp_path / 'key.pem', then_goes_wrong).run_sync(
                'hi', deps=_ctx().deps
            )
        )

    not_known = _not_known(_named(kind, service.url))
    refused = f'{not_known} What was reported: the service refused the sign-in it was called with'
    assert told == [
        refused,
        refused,
        f'{not_known} What was reported: Server returned an error response',
    ]


def _agent_with(kind: Kind, url: str, key: Path, model: Callable[..., ModelResponse]) -> Agent[MemberDeps, Any]:
    """An agent with the tools of this service, weather_change among them, which asks the member first."""
    kit = _with_weather(url, key, lists_within=AMPLY)
    changes = _kit_tool('weather_change', 'weather', starts_loaded=True).model_copy(update={'annotations': None})
    assert kit.copy is not None
    kit.copy = Copy(kit.copy.groups, (*kit.copy.tools, changes))
    return Agent(
        FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset())),
        deps_type=MemberDeps,
        output_type=[str, DeferredToolRequests],
        capabilities=[kit.capability()] if kind == 'kit' else [],
        toolsets=[] if kind == 'kit' else [connections_toolset(url, answers_within=AMPLY, lists_within=AMPLY)],
    )


@KINDS
@ERAS
@pytest.mark.parametrize('way', [*BREAKS, *ANSWERS_WRONGLY])
def test_an_action_that_may_have_been_done_is_never_sent_again_unless_the_member_says_yes_again(
    way: Any, era: Literal['modern', 'older'], kind: Kind, tmp_path: Path
) -> None:
    """The model here does the worst it can: it asks for the same action again, at once, every time."""
    told: list[str] = []

    def insists(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
        part = messages[-1].parts[-1]
        if isinstance(part, ToolReturnPart) and part.tool_name == 'weather_change':
            told.append(str(part.content))
        found = kind == 'kit' or len(messages) > 1
        return ModelResponse(
            parts=[ToolCallPart('weather_change', {}) if found else ToolCallPart(*FIND_THE_WEATHER[0])]
        )

    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = way
        agent = _agent_with(kind, service.url, tmp_path / 'key.pem', insists)

        def said_yes_to(asked: Any) -> Any:
            assert isinstance(asked.output, DeferredToolRequests)
            (call,) = asked.output.approvals
            yes = DeferredToolResults(approvals={call.tool_call_id: True})
            history = asked.all_messages()
            return _ended(lambda: agent.run_sync(deps=_ctx().deps, message_history=history, deferred_tool_results=yes))

        first = _ended(lambda: agent.run_sync('change the weather', deps=_ctx().deps))
        sent = [service.asked.count('tools/call')]
        again = said_yes_to(first)
        sent.append(service.asked.count('tools/call'))
        # Only a question to the member came of asking again. Their yes is a new one, and is followed.
        said_yes_to(again)
        sent.append(service.asked.count('tools/call'))

    assert sent == [0, 1, 2]
    assert len(told) == 2
    assert all(answer.startswith(_not_known(_named(kind, service.url))) for answer in told)


@pytest.mark.parametrize(
    ('era', 'step', 'way'),
    [
        *GOES_WRONG,
        *[(era, 'tools/list', way) for era in ('modern', 'older') for way in ('fails', 500, 404, 401)],
    ],
)
def test_a_kit_service_that_goes_wrong_before_a_call_is_said_not_to_answer_and_the_call_is_not_made(
    era: Literal['modern', 'older'], step: str, way: Any, tmp_path: Path
) -> None:
    with listing_service(era=era) as service:
        service.goes_wrong[step] = way
        seen = _asked_of('kit', service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER * 3)

    assert _told(seen) == [_not_answering('fam')] * 3
    assert step in service.asked
    assert 'tools/call' not in service.asked


@pytest.mark.parametrize('step', ['server/discover', 'tools/list', 'tools/call'])
def test_a_fault_in_marcels_own_code_while_it_asks_a_kit_service_ends_the_turn(
    step: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sign = SignedNote.auth_flow

    def broken(self: SignedNote, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        if step.encode() in request.content:
            raise KeyError('a mistake of our own')
        yield from sign(self, request)

    monkeypatch.setattr(SignedNote, 'auth_flow', broken)
    with listing_service() as service, pytest.raises((KeyError, RuntimeError), match='a mistake of our own'):
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        _turns([kit.capability()], [], ASK_THE_WEATHER)


def test_a_kit_service_whose_connection_breaks_while_its_tools_are_read_is_named_in_the_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with listing_service() as service:
        service.listing = 'closes'
        kit = KitService(service.url, service='fam', notes=Notes(tmp_path / 'key.pem'), answers_within=AMPLY)
        assert asyncio.run(kit.refresh()) is False

    assert 'The session of the fam service broke before it was closed' in caplog.messages


# A gateway that hangs where nothing is asked of it: at the notice that the session is open, and at closing. The
# library waits 5 seconds for each; here it is handed a short time, long enough for a busy computer to get there.


@pytest.mark.parametrize('step', ['notifications/initialized', 'DELETE'])
def test_a_gateway_that_hangs_at_the_opening_notice_or_at_closing_does_not_keep_the_member_from_an_answer(
    step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fastmcp.settings, 'client_disconnect_timeout', 1.0)
    monkeypatch.setattr('mcp.shared.jsonrpc_dispatcher._ABANDON_WRITE_TIMEOUT', AT_ONCE)
    at_the_notice = step == 'notifications/initialized'
    with listing_service(era='older') as service:
        service.goes_wrong[step] = 'hangs'
        gateway = connections_toolset(service.url, lists_within=AT_ONCE if at_the_notice else AMPLY)
        seen = _ended(lambda: _turns([], [gateway], []))

    assert service.asked.count(step) == 1
    assert (gateway_not_answering(service.url) in seen.shown[0][0]) is at_the_notice


class StandInGateway:
    """A gateway, the outside world here: a real MCP server in this process, with two read-only tools,
    weather_forecast and read_file. It can be stopped."""

    def __init__(self) -> None:
        server = MCPServer('gateway')

        @server.tool(annotations=mcp_types.ToolAnnotations(read_only_hint=True))
        def weather_forecast() -> str:
            """The weather where the family lives."""
            return 'sunny, says the gateway'

        @server.tool(annotations=mcp_types.ToolAnnotations(read_only_hint=True))
        def read_file(path: str) -> str:
            """A file, as the gateway reads it: named like one of Marcel's own tools (KIT-8b)."""
            return 'a file, says the gateway'

        held = hold_a_port()
        self.url = f'{address_of(held)}/mcp'
        self._server = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level='warning'))
        # The web server closes the socket when it stops.
        self._running = threading.Thread(target=self._server.run, kwargs={'sockets': [held]}, daemon=True)
        self._running.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            assert time.monotonic() < deadline, 'the stand-in gateway did not start'
            time.sleep(0.02)

    def stop(self) -> None:
        self._server.should_exit = True
        self._running.join(timeout=10)


@pytest.fixture
def gateway() -> Generator[StandInGateway]:
    running = StandInGateway()
    try:
        yield running
    finally:
        running.stop()


def _lines_said(messages: list[ModelMessage]) -> str:
    """Everything the model library added to the conversation in the user's place, as one text."""
    return ' '.join(
        str(getattr(part, 'content', ''))
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
    )


def test_a_gateway_that_goes_down_between_two_messages_is_told_as_a_line_and_what_was_sent_stays_the_same(
    gateway: StandInGateway,
) -> None:
    down = gateway_not_answering(gateway.url)

    seen = _turns(
        [], [connections_toolset(gateway.url)], [], [], before_turn=lambda turn: gateway.stop() if turn == 1 else None
    )

    (first_instructions, first_tools), (second_instructions, second_tools) = seen.shown
    # A gateway that answers adds nothing to what the model is told; going down changes none of it.
    assert first_instructions == second_instructions == ''
    assert down not in _lines_said(seen.sent[0])
    assert down in _lines_said(seen.sent[1])
    # The search tool is offered before and after: while it is down, the tools it gave the last time it
    # answered are still there to be found, and a call to one is answered in words (MAR-170). Before, nothing
    # was offered, so a call to a tool the member's earlier turns used ended the turn as an unknown tool.
    assert [tool.name for tool in first_tools] == ['search_tools']
    assert [tool.name for tool in second_tools] == ['search_tools']


class OwnersGateway:
    """A gateway in this process with one tool for the owner alone, which marks it as a kit's (its audience
    is read from `marcel/for` only then), and one tool for everyone. It can be stopped."""

    def __init__(self) -> None:
        server = MCPServer('owners-gateway')

        @server.tool(
            annotations=mcp_types.ToolAnnotations(read_only_hint=True),
            meta={'marcel/for': 'owner', 'marcel/group': 'admin', 'marcel/summary': 'Owner only'},
        )
        def owner_tool() -> str:
            """Only the owner may have this."""
            return 'secret, says the gateway'

        @server.tool(
            annotations=mcp_types.ToolAnnotations(read_only_hint=True),
            meta={'marcel/for': 'everyone', 'marcel/group': 'weather', 'marcel/summary': 'Weather'},
        )
        def weather_forecast() -> str:
            """The weather where the family lives."""
            return 'sunny, says the gateway'

        held = hold_a_port()
        self.url = f'{address_of(held)}/mcp'
        self._server = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level='warning'))
        self._running = threading.Thread(target=self._server.run, kwargs={'sockets': [held]}, daemon=True)
        self._running.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            assert time.monotonic() < deadline, 'the owners gateway did not start'
            time.sleep(0.02)

    def stop(self) -> None:
        self._server.should_exit = True
        self._running.join(timeout=10)


def test_a_gateway_that_is_down_keeps_offering_only_what_its_kit_audience_allows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """While the gateway is down, its remembered tools keep the audience it declared when it answered: a
    kit's owner-only tool is not found by a member (MAR-170). A gateway that is not a kit reads every tool as
    for everyone, so the same tool would be found: the test tells the two apart."""
    monkeypatch.setattr(_Gateway, '_is_kit', lambda self: True)
    gateway = OwnersGateway()
    search = ('search_tools', {'queries': ['weather', 'owner']})
    try:
        seen = _turns(
            [],
            [connections_toolset(gateway.url)],
            [search],
            [search],
            before_turn=lambda turn: gateway.stop() if turn == 1 else None,
        )
    finally:
        gateway.stop()

    up, down = seen.answers
    assert "{'name': 'weather_forecast'}" in str(up)
    assert 'owner_tool' not in str(up)
    assert "{'name': 'weather_forecast'}" in str(down)
    assert 'owner_tool' not in str(down)


def test_while_the_gateway_is_down_a_name_a_kit_service_holds_is_answered_by_the_kit(tmp_path: Path) -> None:
    """A tool name a kit service offers is the kit's, and its answer is the kit's, while the gateway is down as
    well as up (MAR-170). The gateway's own tool of that name is not offered beside it."""
    new = _weather('new', tmp_path / 'key.pem', 'weather_forecast')
    load = ('load_capability', {'id': 'new/weather'})
    call = ('weather_forecast', {})
    gateway = OwnersGateway()
    try:
        seen = _turns(
            [new.capability()],
            [connections_toolset(gateway.url, kits=[new])],
            [load, call],
            [call],
            before_turn=lambda turn: gateway.stop() if turn == 1 else None,
        )
    finally:
        gateway.stop()

    assert seen.answers == [_not_answering('new'), _not_answering('new')]


class ListsByMember:
    """A gateway in this process that gives each member's own token its own list of tools, as a real one does: the
    list is picked by the bearer token of the request. Each list is (name, description, answer) per tool. It can be
    stopped."""

    def __init__(self, lists: dict[str, tuple[tuple[str, str, str], ...]]) -> None:
        apps: dict[str, Starlette] = {}
        for who, entries in lists.items():
            server = MCPServer(f'gateway-for-{who}')
            for tool_name, description, answer in entries:
                server.tool(
                    name=tool_name,
                    description=description,
                    annotations=mcp_types.ToolAnnotations(read_only_hint=True),
                )(_answering(answer))
            apps[f'{who}-gateway'] = server.streamable_http_app()
        held = hold_a_port()
        self.url = f'{address_of(held)}/mcp'
        self._server = uvicorn.Server(uvicorn.Config(_ByToken(apps), log_level='warning'))
        self._running = threading.Thread(target=self._server.run, kwargs={'sockets': [held]}, daemon=True)
        self._running.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            assert time.monotonic() < deadline, 'the gateway with a list for each member did not start'
            time.sleep(0.02)

    def stop(self) -> None:
        self._server.should_exit = True
        self._running.join(timeout=10)


def _answering(answer: str) -> Callable[[], str]:
    def tool() -> str:
        return answer

    return tool


class _ByToken:
    """Sends each request to the app of the token it carries, and starts every app's own lifespan."""

    def __init__(self, apps: dict[str, Starlette]) -> None:
        self._apps = apps
        self._lifespan = Starlette(lifespan=self._started)

    @asynccontextmanager
    async def _started(self, _app: Starlette) -> AsyncGenerator[None]:
        async with AsyncExitStack() as stack:
            for app in self._apps.values():
                await stack.enter_async_context(app.router.lifespan_context(app))
            yield

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope['type'] == 'lifespan':
            await self._lifespan(scope, receive, send)
            return
        authorization = dict(scope['headers']).get(b'authorization', b'').decode()
        for token, app in self._apps.items():
            if token in authorization:
                await app(scope, receive, send)
                return
        raise AssertionError(f'no list for the token in {authorization!r}')


_ANN_AND_BEN: dict[str, tuple[tuple[str, str, str], ...]] = {
    # Each member has one tool of their own, and both lists share weather_forecast.
    'ann': (
        ('weather_forecast', 'The weather where the family lives.', 'sunny, says the gateway'),
        ('ann_tool', 'Opens the garden gate for Ann.', 'the gate is open, says the gateway'),
    ),
    'ben': (
        ('weather_forecast', 'The weather where the family lives.', 'sunny, says the gateway'),
        ('ben_tool', 'Opens the shed for Ben.', 'the shed is open, says the gateway'),
    ),
}


@pytest.mark.parametrize('order', [('ann', 'ben'), ('ben', 'ann')], ids=['ann-first', 'ben-first'])
def test_a_gateway_that_gives_each_member_their_own_list_keeps_each_list_while_it_is_down(
    order: tuple[str, str],
) -> None:
    """Each member's remembered tools are their own (MAR-170): after both members had a turn and the gateway goes
    down, Ben does not find Ann's tool, by its name or by its description, and a call to Ben's own tool is
    answered in words. The control search (for Ben's own tool, by its description) shows the search works."""
    gateway = ListsByMember(_ANN_AND_BEN)

    def own(who: str) -> list[tuple[str, dict[str, Any]]]:
        return [('search_tools', {'queries': [f'{who}_tool']}), (f'{who}_tool', {})]

    # Ann lists last before the gateway goes down, so the list it last gave is hers in both orders: that is
    # what a shared list would keep, and Ben would then find Ann's tool and not his own.
    try:
        seen = _turns(
            [],
            [connections_toolset(gateway.url)],
            own(order[0]),
            own(order[1]),
            [],
            [
                ('search_tools', {'queries': ['shed']}),
                ('search_tools', {'queries': ['garden', 'ann_tool']}),
                ('ben_tool', {}),
            ],
            members=(order[0], order[1], 'ann', 'ben'),
            before_turn=lambda turn: gateway.stop() if turn == 3 else None,
        )
    finally:
        gateway.stop()

    shed, garden, own_call = seen.answers[-3:]
    assert "{'name': 'ben_tool'}" in str(shed)
    assert "{'name': 'ann_tool'}" not in str(garden)
    # Not sent while the gateway is down: the answer is the words for that, not the tool's own answer.
    assert own_call == gateway_not_answering(gateway.url)


def test_a_tool_the_gateway_shares_with_a_kit_service_is_the_kit_services_and_the_clash_is_logged_once(
    gateway: StandInGateway, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    new = _weather('new', tmp_path / 'key.pem', 'weather_forecast')
    search = ('search_tools', {'queries': ['weather']})

    seen = _turns(
        [new.capability()],
        [connections_toolset(gateway.url, kits=[new])],
        [search, ('load_capability', {'id': 'new/weather'}), ('weather_forecast', {})],
        [search],
    )

    # The call went to the kit service: it is the one said not to answer (nothing listens at its address).
    assert _not_answering('new') in seen.answers
    assert 'sunny, says the gateway' not in str(seen.answers)
    clashes = [record.getMessage() for record in caplog.records if 'offer a tool' in record.getMessage()]
    assert clashes == [
        'Two connection services offer a tool named weather_forecast: '
        f'it is taken from new, not from the gateway at {gateway.url}.'
    ]


def test_without_a_clash_the_gateways_tool_is_found_and_called(gateway: StandInGateway, tmp_path: Path) -> None:
    other = _weather('other', tmp_path / 'key.pem', 'weather_alerts')

    seen = _turns(
        [other.capability()],
        [connections_toolset(gateway.url, kits=[other])],
        [('search_tools', {'queries': ['weather']}), ('weather_forecast', {})],
    )

    assert 'sunny, says the gateway' in str(seen.answers)


def test_a_tool_named_like_one_of_marcels_own_is_left_out_and_the_rest_of_the_service_works(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Two tools of one name stop every message, so the service's read_file gives way to Marcel's (KIT-8b)."""
    kit = _weather('harry', tmp_path / 'key.pem', 'weather_forecast', 'read_file')
    shown: list[list[str]] = []
    script = [('load_capability', {'id': 'harry/weather'}), ('weather_forecast', {})]

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        shown.append([tool.name for tool in info.function_tools])
        return ModelResponse(parts=[ToolCallPart(*script.pop(0))] if script else [TextPart('done')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[], connections=[kit.capability()])
    with agent.override(model=FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset()))):
        agent.run_sync('hello', deps=_ctx(member='ben', role='member').deps)

    assert shown[-1].count('read_file') == 1
    assert 'weather_forecast' in shown[-1]
    left_out = [record.getMessage() for record in caplog.records if 'one of Marcel' in record.getMessage()]
    assert left_out == [
        "The connection service harry offers a tool named read_file, like one of Marcel's own: that tool is left out."
    ]


@pytest.mark.parametrize('name', ['read_tool_result', 'grep_tool_result'])
def test_a_tool_named_like_the_librarys_hidden_long_result_tools_is_left_out_too(
    name: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The model library's tools for long results are hidden behind read_file, yet still take their
    names: a service's tool by one of them would stop every message (WS-1c, KIT-8b)."""
    kit = _weather('harry', tmp_path / 'key.pem', 'weather_forecast', name)
    shown: list[list[str]] = []
    script = [('load_capability', {'id': 'harry/weather'}), ('weather_forecast', {})]

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        shown.append([tool.name for tool in info.function_tools])
        return ModelResponse(parts=[ToolCallPart(*script.pop(0))] if script else [TextPart('done')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[], connections=[kit.capability()])
    with agent.override(model=FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset()))):
        result = agent.run_sync('hello', deps=_ctx(member='ben', role='member').deps)

    assert result.output == 'done'
    assert name not in shown[-1]
    left_out = [record.getMessage() for record in caplog.records if 'one of Marcel' in record.getMessage()]
    assert left_out == [
        f"The connection service harry offers a tool named {name}, like one of Marcel's own: that tool is left out."
    ]


def test_a_gateway_tool_named_like_one_of_marcels_own_is_left_out_and_logged_once(
    gateway: StandInGateway, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    script = [('search_tools', {'queries': ['file']}), ('read_file', {'path': 'notes.md'})]
    answers: list[str] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        answers.extend(str(part.content) for part in messages[-1].parts if isinstance(part, ToolReturnPart))
        return ModelResponse(parts=[ToolCallPart(*script.pop(0))] if script else [TextPart('done')])

    settings = Settings(data_dir=tmp_path)
    agent = build_agent(settings, memory_store=InMemoryMemoryStore(), toolsets=[connections_toolset(gateway.url)])
    with agent.override(model=FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset()))):
        agent.run_sync('hello', deps=_ctx().deps)
        agent.run_sync('hello again', deps=_ctx().deps)

    assert 'a file, says the gateway' not in str(answers)
    left_out = [record.getMessage() for record in caplog.records if 'one of Marcel' in record.getMessage()]
    assert left_out == [
        f"The gateway at {gateway.url} offers a tool named read_file, like one of Marcel's own: that tool is left out."
    ]
