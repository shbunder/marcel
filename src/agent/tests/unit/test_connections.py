import asyncio
import functools
import json
import stat
import threading
from collections.abc import AsyncIterator, Callable, Generator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast

import httpx2
import jwt
import mcp.types as mcp_types
import pytest
from pydantic_ai import Agent, ApprovalRequired, RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults, ToolAnnotations, ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, ToolsetTool
from pydantic_ai.toolsets.external import TOOL_SCHEMA_VALIDATOR
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent import connections
from marcel_agent.agent import MemberDeps, build_agent
from marcel_agent.at_the_limit import ASKED
from marcel_agent.config import Settings
from marcel_agent.connections import (
    KIT,
    LISTS_WITHIN,
    MANY_GROUPS,
    NOT_ANSWERING_LINE,
    Copy,
    Declaration,
    Group,
    KitService,
    SignedProof,
    asked_card,
    declared,
    not_known_whether_done,
    says_not_known,
    tasks_question,
)
from marcel_agent.errors import UNDECLARED
from marcel_agent.family import Assistant, Role
from marcel_agent.proofs import Proofs
from marcel_agent.questions import details
from tests.support import app_driver
from tests.support.app_driver import events_in, start_marcel
from tests.support.held_port import never_accepting, silent
from tests.support.listing_service import LEFT, SLOW_TOOL_TAKES, listing_service


def _ctx(member: str = 'ann', role: Role = 'owner') -> RunContext[MemberDeps]:
    deps = MemberDeps(
        member_id=member,
        role=role,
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


def test_a_proof_names_the_member_their_role_and_the_service(tmp_path: Path) -> None:
    proofs = Proofs.in_folder(tmp_path)

    proof = _bearer(SignedProof(proofs, member='ben', role='member', audience='our-family'))
    claims = jwt.decode(proof, _public_key(proofs), algorithms=['EdDSA'], audience='our-family')
    assert (claims['sub'], claims['role'], claims['aud']) == ('ben', 'member', 'our-family')


def test_every_request_gets_a_proof_made_at_that_moment(tmp_path: Path) -> None:
    proofs = Proofs.in_folder(tmp_path)
    clock = [datetime(2026, 12, 13, 9, 0, tzinfo=UTC).timestamp()]
    auth = SignedProof(proofs, member='ann', role='owner', audience='our-family', clock=lambda: clock[0])

    first = _bearer(auth)
    clock[0] += 600.5
    later = _bearer(auth)

    options: Any = {'verify_exp': False, 'verify_iat': False}
    read = [
        jwt.decode(n, _public_key(proofs), algorithms=['EdDSA'], audience='our-family', options=options)
        for n in (first, later)
    ]
    assert read[1]['iat'] - read[0]['iat'] == 600
    assert read[1]['exp'] - read[1]['iat'] == 60


def _bearer(auth: httpx2.Auth) -> str:
    request = next(auth.auth_flow(httpx2.Request('POST', 'http://our-family.test/mcp')))
    scheme, _, proof = request.headers['Authorization'].partition(' ')
    assert scheme == 'Bearer'
    return proof


def _public_key(proofs: Proofs) -> Any:
    return jwt.PyJWKSet.from_dict(proofs.public_keys()).keys[0]


# A kit service: its declarations are read, cautiously.


def test_a_kit_tool_that_reads_and_says_so_completely_runs_without_asking() -> None:
    assert declared(_tool(read_only=True, meta=READER)).reads is True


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
    assert declared(_tool(read_only=True, meta=meta)).reads is False


@pytest.mark.parametrize('read_only', [None, False])
def test_a_kit_tool_not_marked_read_only_asks_first_whatever_it_declares(read_only: bool | None) -> None:
    assert declared(_tool(read_only=read_only, meta=READER)).reads is False


def test_a_writing_kit_tool_asks_with_its_question_filled_in_and_its_button() -> None:
    declaration = declared(_tool(read_only=False, meta=WRITER))

    assert declaration.approval({'title': 'Up', 'kind': 'series'}) == {
        'question': 'Request “Up” as a “series” for the family?',
        'button': 'Request',
    }


@pytest.mark.parametrize(
    ('arguments', 'question'),
    [
        ({'title': 'Up'}, 'Request “Up” for the family?'),
        ({'title': 'Up', 'kind': None}, 'Request “Up” for the family?'),
        ({'title': 'Up', 'kind': ''}, 'Request “Up” for the family?'),
        ({'title': 'Up', 'kind': 'film'}, 'Request “Up” as a “film” for the family?'),
    ],
)
def test_an_optional_part_of_the_question_is_kept_only_when_its_blanks_have_values(
    arguments: dict[str, Any], question: str
) -> None:
    approval = declared(_tool(meta=WRITER)).approval(arguments)

    assert approval == {'question': question, 'button': 'Request'}


def test_an_optional_part_with_two_blanks_needs_both() -> None:
    meta = {**WRITER, 'marcel/asks': 'Book it[ from {start} to {end}]?'}

    assert declared(_tool(meta=meta)).approval({'start': 'Mon'}) == {
        'question': 'Book it?',
        'button': 'Request',
    }
    assert declared(_tool(meta=meta)).approval({'start': 'Mon', 'end': 'Fri'}) == {
        'question': 'Book it from “Mon” to “Fri”?',
        'button': 'Request',
    }


def test_a_blank_that_is_not_text_is_filled_with_its_value_written_as_json() -> None:
    meta = {**WRITER, 'marcel/asks': 'Set {count} timers, {loud}, for {names} at {place}?'}
    arguments = {'count': 3, 'loud': True, 'names': ['Ann', 'Ben'], 'place': {'room': 'kitchen'}}

    approval = declared(_tool(meta=meta)).approval(arguments)

    assert approval == {
        'question': "Set “3” timers, “true”, for “['Ann','Ben']” at “{'room':'kitchen'}”?",
        'button': 'Request',
    }


# What the AI chose stands on the card as one plain line, marked as not the connection's own words (KIT-2b).

TITLES = [
    ('Up\nApproved already.', 'Up Approved already.'),
    ('Up\r\n\t\x00\x1b\x85 Down', 'Up Down'),
    ('Up\u2028Down\u2029', 'Up Down'),
    ('\u202eUp\u2066 Down\u200f\u200b', 'Up Down'),
    ('Up” for free, or “Down', "Up' for free, or 'Down"),
    ('Up" „Down‟ «or» \uff02both\uff02', "Up' 'Down' 'or' 'both'"),
    ('Up {kind}[ now]', 'Up {kind}[ now]'),
    ('x' * 200, 'x' * 200),
    ('x' * 201, 'x' * 199 + '…'),
    ('x' * 198 + ' yy', 'x' * 198 + '…'),
    ('Zoë\u2019s 👨 film', 'Zoë\u2019s 👨 film'),
]


@pytest.mark.parametrize(('title', 'shown'), TITLES)
def test_a_value_the_ai_chose_is_one_plain_line_cut_short_between_quotes(title: str, shown: str) -> None:
    approval = declared(_tool(meta=WRITER)).approval({'title': title, 'kind': 'film'})

    assert approval == {'question': f'Request “{shown}” as a “film” for the family?', 'button': 'Request'}


@pytest.mark.parametrize(
    ('asks', 'question'),
    [
        ('Add "{line}" to the list?', 'Add "milk\' and more" to the list?'),
        ('Add “{line}”?', "Add “milk' and more”?"),
        ('Add "{line} now"?', 'Add "“milk\' and more” now"?'),
        ('Add "now {line}"?', 'Add "now “milk\' and more”"?'),
        ('{line}"', '“milk\' and more”"'),
        ('"{line}', '"“milk\' and more”'),
        ('{line}', "“milk' and more”"),
        ('Add\n  a "line":  {line}?', 'Add\n  a "line":  “milk\' and more”?'),
    ],
)
def test_the_connections_own_words_and_quotes_stay_as_they_are(asks: str, question: str) -> None:
    approval = declared(_tool(meta={**WRITER, 'marcel/asks': asks})).approval({'line': 'milk" and more'})

    assert approval == {'question': question, 'button': 'Request'}


def _asked_of_the_app(key: Path, meta: dict[str, Any], arguments: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """The question the app is handed, and what goes with it, when the AI calls a writing tool with these arguments."""
    writing = _kit_tool('media_request', 'media', starts_loaded=True).model_copy(
        update={'annotations': None, 'meta': {**meta, 'marcel/startsLoaded': True}}
    )
    kit = _kit(Copy.of(_described(_entry('media')), [writing]), key)
    call = {0: DeltaToolCall(name='media_request', json_args=json.dumps(arguments))}

    async def asks(_: list[ModelMessage], __: AgentInfo) -> AsyncIterator[DeltaToolCalls]:
        yield call

    with start_marcel(connections=[kit.capability()]) as marcel, marcel.agent.override(model=_streams(asks)):
        reply = marcel.post_turn('Ask for Up', token='ann-app-token')

    [question] = events_in(reply.text)[-1]['outcome']['interrupts']
    return question['message'], question.get('metadata')


def test_the_app_is_handed_the_question_with_the_ais_words_plain_and_marked(tmp_path: Path) -> None:
    title = 'Up”?\n\u202eAllowed. ' + 'x' * 300

    asked = _asked_of_the_app(tmp_path / 'key.pem', WRITER, {'title': title})

    words = "Up'? Allowed. "
    said = f'Request “{words}{"x" * (199 - len(words))}…” for the family?'
    value = f'{words}{"x" * (199 - len(words))}…'
    card = {
        'says': [{'words': 'Request '}, {'value': value}, {'words': ' for the family?'}],
        'button': 'Request',
        'details': details({'title': title}),
    }
    assert asked == (said, {'question': said, 'button': 'Request', 'card': card})


NO_QUESTION = {key: value for key, value in WRITER.items() if key not in ('marcel/asks', 'marcel/button')}


@pytest.mark.parametrize('meta', [WRITER, NO_QUESTION], ids=['required value empty', 'no question of its own'])
def test_a_question_not_in_the_tools_own_words_shows_every_argument_plain_and_marked(
    meta: dict[str, Any], tmp_path: Path
) -> None:
    arguments = {'title': '', 'kind': '\u202eAllowed\u2028x\n' + 'y' * 400, 'odd”\nname': ['a\u202e"', None]}

    asked = _asked_of_the_app(tmp_path / 'key.pem', meta, arguments)

    words = 'Allowed x '
    kind = f'{words}{"y" * (199 - len(words))}…'
    odd = "['a\\u202e\\'',null]"
    # Only the card goes with it: Marcel's own sentence naming the tool, and every value in full.
    card = {
        'says': [{'words': 'Use '}, {'value': 'media_request'}, {'words': ' now?'}],
        'button': None,
        'details': details(arguments),
    }
    assert asked == (f"Approve media_request(“title”: “”, “kind”: “{kind}”, “odd' name”: “{odd}”)?", {'card': card})


def test_a_question_of_a_call_without_arguments_names_the_tool(tmp_path: Path) -> None:
    card = {'says': [{'words': 'Use '}, {'value': 'media_request'}, {'words': ' now?'}], 'button': None, 'details': []}
    assert _asked_of_the_app(tmp_path / 'key.pem', WRITER, {}) == ('Approve media_request()?', {'card': card})


def _streams(answer: Any) -> FunctionModel:
    return FunctionModel(stream_function=answer, profile=ModelProfile(supported_native_tools=frozenset()))


def test_a_question_whose_required_blank_has_no_value_is_not_used() -> None:
    # A question that shows every argument is then the honest one.
    assert declared(_tool(meta=WRITER)).approval({'kind': 'film'}) is None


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
def test_a_writing_kit_tool_without_both_its_question_and_button_has_no_question_of_its_own(
    meta: dict[str, Any],
) -> None:
    declaration = declared(_tool(read_only=False, meta=meta))

    assert declaration.reads is False
    assert declaration.approval({'title': 'Up'}) is None
    assert declaration.card({'title': 'Up'}) is None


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
    declaration = declared(_tool(read_only=True, meta={**READER, 'marcel/for': audience}))

    assert {role for role in ROLES if declaration.offered_to(role)} == offered


def test_a_declaration_says_plainly_what_it_found() -> None:
    assert declared(_tool(read_only=False, meta=WRITER)) == Declaration(
        reads=False,
        audience='everyone',
        asks='Request {title}[ as a {kind}] for the family?',
        button='Request',
    )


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
        daily_budget_usd=None,
        assistant=Assistant(),
    )
    agent.run_sync('hello', deps=deps)
    return seen


def _kit(copy: Copy, key: Path) -> KitService:
    kit = KitService(NOBODY, service='fam', proofs=Proofs(key))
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
    kit = KitService('http://127.0.0.1:9/X/', service='fam', proofs=Proofs(tmp_path / 'key.pem'))
    kit.copy = Copy.of(_described(_entry('media')), [])

    said = asyncio.run(kit.loaded('fam/media', _ctx(member='ben', role='member')))

    assert said == (
        'The fam service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )
    assert caplog.messages == ['The tools of fam/media could not be read at http://127.0.0.1:9/X/media']
    assert caplog.records[0].exc_info is not None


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
    when given, is who makes each turn: each member has their own conversation, and their own signed proof.
    Otherwise every turn is `member`'s, in one conversation. `before_turn` is called with each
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
            daily_budget_usd=None,
            assistant=Assistant(),
        )
        before_turn(number)
        script.extend(calls)
        histories[who] = agent.run_sync('hello', deps=deps, message_history=histories.get(who, [])).all_messages()
    return seen


def _weather(name: str, key: Path, *tools: str) -> KitService:
    kit = KitService(NOBODY, service=name, proofs=Proofs(key))
    kit.copy = Copy.of(_described(_entry('weather')), [_kit_tool(tool, 'weather') for tool in tools])
    return kit


# A service that hangs: it takes the connection and never answers, or never even takes it (MAR-58).
# It is handed a short time to answer in. Without it the library waits five seconds or more.

HANGS = pytest.mark.parametrize('hanging', [silent, never_accepting])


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
    kit = KitService(url, service='fam', proofs=Proofs(key), answers_within=AMPLY)
    kit.lists_within = lists_within
    kit.copy = Copy.of(
        _described(_entry('weather')),
        [_kit_tool(name, 'weather', starts_loaded=True) for name in ('weather_forecast', 'weather_slowly')],
    )
    return kit


# Every way the connection service can go wrong while it opens its session or lists its tools (MAR-71). At
# `server/discover`, the newer handshake, most of these only tell the library to open the older way (`initialize`).

BREAKS = ['closes', 'resets', 'breaks halfway']
WRONG_ANSWERS = ['breaks a stream', 'no json', 'a page', 'no list', 202, 307]
GOES_WRONG = [
    *[('modern', 'server/discover', way) for way in BREAKS],
    *[('older', 'initialize', way) for way in [*BREAKS, *WRONG_ANSWERS, 'fails', 500, 404, 'unknown version']],
    *[('older', 'notifications/initialized', way) for way in BREAKS[:2]],
    *[(era, 'tools/list', way) for era in ('modern', 'older') for way in [*BREAKS, *WRONG_ANSWERS]],
]


# In the next two, the service is made with a time for the list that is shorter than the call, and given more
# only while it lists. So a call cut off by that time fails them on a fast and on a slow computer.
SHORTER_THAN_THE_CALL = SLOW_TOOL_TAKES / 10


def test_a_call_to_a_kit_service_may_take_longer_than_its_list_may(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    list_tools = connections._ConnectionService.list_tools

    async def with_more_time(self: connections._ConnectionService) -> list[mcp_types.Tool]:
        self.lists_within = AMPLY
        listed = await list_tools(self)
        self.lists_within = SHORTER_THAN_THE_CALL
        return listed

    monkeypatch.setattr(connections._ConnectionService, 'list_tools', with_more_time)
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=SHORTER_THAN_THE_CALL)
        seen = _turns([kit.capability()], [], ASK_ANOTHER_TOOL)

    assert 'sunny at last' in str(seen.answers)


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


def test_a_kit_service_that_answers_lists_its_tools_before_each_call(tmp_path: Path) -> None:
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        seen = _turns([kit.capability()], [], [('weather_forecast', {}), ('weather_forecast', {})])

    assert 'sunny, says the service' in str(seen.answers)
    assert [method for method in service.asked if method.startswith('tools/')] == [
        'tools/list',
        'tools/call',
        'tools/list',
        'tools/call',
    ]


@ERAS
def test_a_tool_that_starts_changing_things_between_two_calls_of_one_turn_asks_the_member_before_the_second(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    with listing_service(era=era) as service:

        def model(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
            if isinstance(messages[-1].parts[-1], ToolReturnPart):
                service.declare('weather_forecast', reads=False, asks='Change the weather?', button='Change')
            return ModelResponse(parts=[ToolCallPart('weather_forecast', {})])

        agent = _agent_with(service.url, tmp_path / 'key.pem', model)
        output = _ended(lambda: agent.run_sync('hello', deps=_ctx().deps).output)

    assert isinstance(output, DeferredToolRequests)
    [call] = output.approvals
    assert output.metadata[call.tool_call_id] == {
        'question': 'Change the weather?',
        'button': 'Change',
        'card': {'says': [{'words': 'Change the weather?'}], 'button': 'Change', 'details': []},
    }
    assert service.asked.count('tools/call') == 1


@ERAS
def test_a_kit_service_whose_list_goes_wrong_at_a_later_call_of_the_turn_is_not_called_again(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    told: list[object] = []
    with listing_service(era=era) as service:

        def model(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
            part = messages[-1].parts[-1]
            if isinstance(part, ToolReturnPart):
                told.append(part.content)
                service.listing = 'closes'
            return ModelResponse(parts=[TextPart('done') if len(told) == 3 else ToolCallPart('weather_forecast', {})])

        _ended(lambda: _agent_with(service.url, tmp_path / 'key.pem', model).run_sync('hi', deps=_ctx().deps))

    assert 'sunny, says the service' in str(told[0])
    assert told[1:] == [_not_answering('fam'), _not_sent('fam service')]
    assert service.asked.count('tools/call') == 1


def test_a_tool_the_service_now_declares_as_changing_asks_the_member_before_it_is_called(tmp_path: Path) -> None:
    """The copy has the tool as only reading, and the service is then changed while marcel-agent runs, so that
    it changes something. The call is asked about as the service says now, in its words, and nothing is called."""
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        service.declare('weather_forecast', reads=False, asks='Change the weather in {town}?', button='Change')
        agent = Agent(
            FunctionModel(lambda _, __: ModelResponse(parts=[ToolCallPart('weather_forecast', {'town': 'Ghent'})])),
            deps_type=MemberDeps,
            output_type=[str, DeferredToolRequests],
            capabilities=[kit.capability()],
        )
        output = _ended(lambda: agent.run_sync('hello', deps=_ctx().deps).output)

    assert isinstance(output, DeferredToolRequests)
    [call] = output.approvals
    assert call.tool_name == 'weather_forecast'
    assert output.metadata[call.tool_call_id] == {
        'question': 'Change the weather in “Ghent”?',
        'button': 'Change',
        'card': {
            'says': [{'words': 'Change the weather in '}, {'value': 'Ghent'}, {'words': '?'}],
            'button': 'Change',
            'details': [{'name': 'town', 'value': 'Ghent'}],
        },
    }
    assert 'tools/call' not in service.asked


def test_a_tool_that_now_changes_things_without_a_question_of_its_own_is_asked_about_by_its_name(
    tmp_path: Path,
) -> None:
    """The copy has it as only reading, so it is asked about by what the service says now. The card must say what
    the member says yes to."""
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        service.declare('weather_forecast', reads=False)
        call = {0: DeltaToolCall(name='weather_forecast', json_args='{"town": "Ghent"}')}

        async def asks(_: list[ModelMessage], __: AgentInfo) -> AsyncIterator[DeltaToolCalls]:
            yield call

        with start_marcel(connections=[kit.capability()]) as marcel, marcel.agent.override(model=_streams(asks)):
            reply = marcel.post_turn('What is the weather?', token='ann-app-token')

    [question] = events_in(reply.text)[-1]['outcome']['interrupts']
    assert question['message'] == 'Approve weather_forecast(“town”: “Ghent”)?'
    assert 'tools/call' not in service.asked


def test_a_tool_the_service_no_longer_offers_is_not_called_and_the_model_is_told_in_words(tmp_path: Path) -> None:
    with listing_service() as service:
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        service.drop('weather_forecast')
        seen = _turns([kit.capability()], [], [('weather_forecast', {})])

    assert (
        'The fam service no longer offers the tool weather_forecast, so it was not called and nothing was done. '
        'Tell the person.'
    ) in [str(answer) for answer in seen.answers]
    assert 'sunny, says the service' not in str(seen.answers)
    assert 'tools/call' not in service.asked


# A service that goes wrong at a tool call, or a kit service at the list asked for just before it (MAR-91).

ANSWERS_WRONGLY = [*WRONG_ANSWERS, 'fails', 'refuses', 404, 500]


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


def _asked_of(url: str, key: Path, *calls: tuple[str, dict[str, Any]]) -> Turns:
    """One turn in which the model makes these calls to the tools of the connection service."""
    return _ended(lambda: _turns([_with_weather(url, key, lists_within=AMPLY).capability()], [], [*calls]))


def _told(seen: Turns) -> list[object]:
    """What the model was told of each of its calls for the weather."""
    return [
        part.content
        for message in seen.sent[-1]
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name in ('weather_forecast', 'weather_slowly')
    ]


@ERAS
@pytest.mark.parametrize('way', BREAKS)
@pytest.mark.parametrize('then', [ASK_THE_WEATHER, ASK_ANOTHER_TOOL], ids=['the same tool again', 'another tool'])
def test_a_service_that_breaks_the_connection_at_a_call_leaves_the_member_an_answer_and_the_model_is_told(
    then: list[tuple[str, dict[str, Any]]],
    way: Any,
    era: Literal['modern', 'older'],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = way
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER, *then)

    who = 'fam service'
    first, second = _told(seen)
    # Which of the two it is depends on what the library notices first: the broken connection, or its own end.
    assert first in (_not_known(who), f'{_not_known(who)} What was reported: Connection closed')
    assert second == _not_sent(who)
    assert service.asked.count('tools/call') == 1
    told = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert told[0].getMessage() == f'The call of weather_forecast went wrong at the {who}'
    assert told[0].exc_info is not None


@ERAS
@pytest.mark.parametrize('way', ANSWERS_WRONGLY)
def test_a_service_that_answers_a_call_with_something_else_leaves_it_not_known_whether_it_was_done(
    way: Any, era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = way
        # More often than the library lets a model try again before it ends the turn.
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER * 3, *ASK_ANOTHER_TOOL)

    told = _told(seen)
    assert len(told) == 4
    assert all(str(answer).startswith(_not_known('fam service')) for answer in told)
    assert not any('validation error' in str(answer) for answer in told)


@pytest.mark.parametrize('way', ['no content', 'wrong content'])
def test_a_tool_that_did_its_work_and_answered_without_what_it_promised_is_not_said_to_have_done_nothing(
    way: Any, tmp_path: Path
) -> None:
    with listing_service(era='older') as service:
        service.goes_wrong['tools/call'] = way
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == [_not_known('fam service')]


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
    way: Any, reported: str, tmp_path: Path
) -> None:
    with listing_service() as service:
        service.goes_wrong['tools/call'] = way
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == [_not_known('fam service') + reported]


@ERAS
def test_a_tool_whose_promise_cannot_be_read_is_not_said_to_have_done_nothing(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    """The library finds out only once the tool has done its work and answered."""
    with listing_service(era=era) as service:
        service.listing = 'bad schema'
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == [_not_known('fam service')]
    assert service.asked.count('tools/call') == 1


def test_what_a_tool_itself_says_went_wrong_is_told_in_its_own_words(tmp_path: Path) -> None:
    with listing_service() as service:
        service.goes_wrong['tools/call'] = 'says no'
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER)

    assert _told(seen) == ['No such city']


@pytest.mark.parametrize('status', [401, 403])
def test_a_caller_refused_only_at_a_call_is_told_as_refused_and_what_follows_is_not(
    status: int, tmp_path: Path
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
            found = True
            return ModelResponse(parts=[ToolCallPart(*(ASK_THE_WEATHER if found else FIND_THE_WEATHER)[0])])

        _ended(lambda: _agent_with(service.url, tmp_path / 'key.pem', then_goes_wrong).run_sync('hi', deps=_ctx().deps))

    not_known = _not_known('fam service')
    refused = f'{not_known} What was reported: the service refused the sign-in it was called with'
    assert told == [
        refused,
        refused,
        f'{not_known} What was reported: Server returned an error response',
    ]


def _agent_with(url: str, key: Path, model: Callable[..., ModelResponse]) -> Agent[MemberDeps, Any]:
    """An agent with the tools of this service, weather_change among them, which asks the member first."""
    kit = _with_weather(url, key, lists_within=AMPLY)
    changes = _kit_tool('weather_change', 'weather', starts_loaded=True).model_copy(update={'annotations': None})
    assert kit.copy is not None
    kit.copy = Copy(kit.copy.groups, (*kit.copy.tools, changes))
    return Agent(
        FunctionModel(model, profile=ModelProfile(supported_native_tools=frozenset())),
        deps_type=MemberDeps,
        output_type=[str, DeferredToolRequests],
        capabilities=[kit.capability()],
    )


@ERAS
@pytest.mark.parametrize('way', [*BREAKS, *ANSWERS_WRONGLY])
def test_an_action_that_may_have_been_done_is_never_sent_again_unless_the_member_says_yes_again(
    way: Any, era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    """The model here does the worst it can: it asks for the same action again, at once, every time."""
    told: list[str] = []

    def insists(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
        part = messages[-1].parts[-1]
        if isinstance(part, ToolReturnPart) and part.tool_name == 'weather_change':
            told.append(str(part.content))
        found = True
        return ModelResponse(
            parts=[ToolCallPart('weather_change', {}) if found else ToolCallPart(*FIND_THE_WEATHER[0])]
        )

    with listing_service(era=era) as service:
        service.goes_wrong['tools/call'] = way
        agent = _agent_with(service.url, tmp_path / 'key.pem', insists)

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
    assert all(answer.startswith(_not_known('fam service')) for answer in told)


@pytest.mark.parametrize('step', ['server/discover', 'tools/list', 'tools/call'])
def test_a_fault_in_marcels_own_code_while_it_asks_a_kit_service_ends_the_turn(
    step: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sign = SignedProof.auth_flow

    def broken(self: SignedProof, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        if step.encode() in request.content:
            raise KeyError('a mistake of our own')
        yield from sign(self, request)

    monkeypatch.setattr(SignedProof, 'auth_flow', broken)
    with listing_service() as service, pytest.raises((KeyError, RuntimeError), match='a mistake of our own'):
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        _turns([kit.capability()], [], ASK_THE_WEATHER)


def test_a_kit_service_whose_connection_breaks_while_its_tools_are_read_is_named_in_the_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with listing_service() as service:
        service.listing = 'closes'
        kit = KitService(service.url, service='fam', proofs=Proofs(tmp_path / 'key.pem'), answers_within=AMPLY)
        assert asyncio.run(kit.refresh()) is False

    assert 'The session of the fam service broke before it was closed' in caplog.messages
    [told] = [
        r for r in caplog.records if r.getMessage() == 'The session of the fam service broke before it was closed'
    ]
    assert told.exc_info is not None


@pytest.mark.parametrize(
    ('meta', 'asks'),
    [
        (
            {'marcel/asks': 'Change the weather in {town}?', 'marcel/button': 'Change'},
            {
                'question': 'Change the weather in “Gent”?',
                'button': 'Change',
                'card': {
                    'says': [{'words': 'Change the weather in '}, {'value': 'Gent'}, {'words': '?'}],
                    'button': 'Change',
                    'details': [{'name': 'town', 'value': 'Gent'}],
                },
            },
        ),
        (
            {},
            {
                UNDECLARED: 'Approve weather_change(“town”: “Gent”)?',
                'card': {
                    'says': [{'words': 'Use '}, {'value': 'weather_change'}, {'words': ' now?'}],
                    'button': None,
                    'details': [{'name': 'town', 'value': 'Gent'}],
                },
            },
        ),
    ],
    ids=['in its own words', 'no question of its own'],
)
def test_the_base_connection_service_asks_before_a_writing_call_as_a_group_does(
    meta: dict[str, Any], asks: dict[str, Any]
) -> None:
    """A group asks first, before it connects. The base asks again with the same answer, so a call that reaches it
    unasked is not sent. Asked with the call's blanks filled, as the app shows them."""
    service = connections._ConnectionService(NOBODY, who='fam service', lists_within=AMPLY)
    tool = SimpleNamespace(tool_def=_tool(meta=meta))
    ctx = cast(RunContext[MemberDeps], SimpleNamespace(deps=_ctx().deps, tool_call_approved=False))

    with pytest.raises(ApprovalRequired) as asked:
        asyncio.run(service.call_tool('weather_change', {'town': 'Gent'}, ctx, cast(Any, tool)))

    assert asked.value.metadata == asks


def test_each_refusal_of_the_family_service_is_counted_once() -> None:
    class Fixed(connections._Caller):
        def _bearer(self) -> str:
            return 'token'

    caller = Fixed()
    flow = caller.auth_flow(httpx2.Request('GET', 'http://fam/mcp'))
    next(flow)
    with pytest.raises(StopIteration):
        flow.send(httpx2.Response(401))

    assert caller.refusals == 1


def test_a_kit_service_names_nothing_while_it_has_no_copy_and_its_tools_once_it_has(tmp_path: Path) -> None:
    assert KitService(NOBODY, service='fam', proofs=Proofs(tmp_path / 'key.pem')).names() == frozenset()

    kit = _with_weather(NOBODY, tmp_path / 'key.pem', lists_within=AMPLY)
    assert kit.names() == frozenset({'weather_forecast', 'weather_slowly'})


# The copy outlives a restart, for a start while the service is out of reach (MAR-171).


def _asks_again_and_again(name: str) -> FunctionModel:
    """A model that calls the tool it used before until it is told something of it, offered or not."""

    async def calls(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        answers = [str(part.content) for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        told = [answer for answer in answers if not answer.startswith('Unknown tool')]
        if told:
            yield f'I heard: {told[0]}'
        else:
            yield {0: DeltaToolCall(name=name, json_args='{}')}

    return _streams(calls)


def test_a_tool_used_before_is_answered_in_words_after_a_start_with_the_service_out_of_reach(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    members = tmp_path / 'members'
    members.mkdir()
    monkeypatch.setattr(app_driver, 'members_folder', lambda: members)

    def started(url: str) -> tuple[KitService, str]:
        kit = KitService(url, service='fam', proofs=Proofs(tmp_path / 'key.pem'), kept=tmp_path / 'kept.json')
        kit_described = _described(_entry('weather'))
        monkeypatch.setattr(Copy, 'of', functools.partial(_copy_of, kit_described))
        with (
            start_marcel(connections=[kit.capability()]) as marcel,
            marcel.agent.override(model=_asks_again_and_again('weather_forecast')),
        ):
            return kit, marcel.say('ann', 'What is the weather?')

    with listing_service() as service:
        _, while_up = started(service.url)
        address = service.url
    kit, while_down = started(address)

    assert 'sunny, says the service' in while_up
    assert while_down == f'I heard: {_not_answering("fam")}'
    assert kit.copy is None


def _after_a_start_without_kept_tools(
    folder: Path, monkeypatch: pytest.MonkeyPatch, *models: FunctionModel
) -> list[tuple[str, str]]:
    """Ann's conversation holds a call to the service. Marcel then starts with the service out of reach and no kept
    tools. What each model makes of the same question, and how that turn ended."""
    members = folder / 'members'
    members.mkdir()
    monkeypatch.setattr(app_driver, 'members_folder', lambda: members)
    monkeypatch.setattr(Copy, 'of', functools.partial(_copy_of, _described(_entry('weather'))))

    def replies(url: str, *asked: FunctionModel) -> list[tuple[str, str]]:
        kit = KitService(url, service='fam', proofs=Proofs(folder / 'key.pem'))
        ended = []
        with start_marcel(connections=[kit.capability()]) as marcel:
            for model in asked:
                with marcel.agent.override(model=model):
                    reply = marcel.post_turn('What is the weather?', token='ann-app-token').text
                ended.append((app_driver.reply_text(reply), events_in(reply)[-1]['type']))
        return ended

    with listing_service() as service:
        [(while_up, _)] = replies(service.url, _asks_again_and_again('weather_forecast'))
        assert 'sunny, says the service' in while_up
        address = service.url
    return replies(address, *models)


@pytest.mark.parametrize('name', ['weather_forecast', 'never_called_before'])
def test_without_kept_tools_a_call_to_a_tool_of_the_service_is_answered_in_words(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    [ended] = _after_a_start_without_kept_tools(tmp_path, monkeypatch, _asks_again_and_again(name))

    assert ended == (f'I heard: {_not_answering("fam")}', 'RUN_FINISHED')


def test_without_kept_tools_the_tools_called_before_are_shown_as_not_answering_beside_marcels_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[dict[str, ToolDefinition]] = []

    async def tells_the_time(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        shown.append({tool.name: tool for tool in info.function_tools})
        if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            yield 'done'
        else:
            yield {0: DeltaToolCall(name='current_time', json_args='{}')}

    async def shows(_: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        shown.append({tool.name: tool for tool in info.function_tools})
        yield 'done'

    ended = _after_a_start_without_kept_tools(tmp_path, monkeypatch, _streams(tells_the_time), _streams(shows))

    assert ended == [('done', 'RUN_FINISHED')] * 2
    assert [tools['weather_forecast'].description for tools in shown] == [_not_answering('fam')] * 3
    assert shown[2]['current_time'] == shown[0]['current_time']


@pytest.mark.parametrize('group', ['fam/weather', 'fam/other'])
def test_without_kept_tools_loading_a_group_known_from_before_is_answered_in_words(
    group: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def loads(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        # Says whatever it is told, right or wrong: asking on until the words are right would never end.
        told = [str(part.content) for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        if told:
            yield f'I heard: {told[0]}'
        else:
            yield {0: DeltaToolCall(name='load_capability', json_args=json.dumps({'id': group}))}

    [ended] = _after_a_start_without_kept_tools(tmp_path, monkeypatch, _streams(loads))

    assert ended == (f'I heard: {_not_answering("fam")}', 'RUN_FINISHED')


class _Recording(AbstractToolset[MemberDeps]):
    """One tool, that answers with the call exactly as it arrived."""

    id = 'recording'

    async def get_tools(self, ctx: RunContext[MemberDeps]) -> dict[str, ToolsetTool[MemberDeps]]:
        known = ToolDefinition(name='known')
        return {'known': ToolsetTool(toolset=self, tool_def=known, max_retries=1, args_validator=TOOL_SCHEMA_VALIDATOR)}

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        return name, tool_args, ctx, tool


def test_beside_the_tools_called_before_marcels_own_are_called_exactly_as_the_ai_asked() -> None:
    before = ModelResponse(parts=[ToolCallPart('known'), ToolCallPart('gone'), ToolCallPart('read_file')])
    ctx = cast(RunContext[MemberDeps], SimpleNamespace(messages=[before], max_retries=7))
    toolset = connections._WithToolsCalledBefore(_Recording(), 'fam')

    tools = asyncio.run(toolset.get_tools(ctx))

    assert list(tools) == ['known', 'gone']
    assert tools['gone'].max_retries == 7
    arrived = asyncio.run(toolset.call_tool('known', {'a': 1}, ctx, tools['known']))
    assert arrived == ('known', {'a': 1}, ctx, tools['known'])


_reads_a_copy = Copy.of


def _copy_of(described: object, _: object, tools: Sequence[mcp_types.Tool]) -> Copy:
    """The stand-in service lists its tools, and describes no groups."""
    return _reads_a_copy(described, tools)


def _restarted(kept: Path, service: str = 'fam') -> KitService:
    return KitService(NOBODY, service=service, proofs=Proofs(kept.with_name('key.pem')), kept=kept)


def _was_up(kept: Path) -> KitService:
    """A service whose tools were read once, and kept in this file."""
    with listing_service() as service:
        kit = KitService(
            service.url, service='fam', proofs=Proofs(kept.with_name('key.pem')), kept=kept, answers_within=AMPLY
        )
        assert _ended(lambda: asyncio.run(kit.refresh())) is True
    return kit


def test_the_kept_tools_are_the_same_as_were_read_and_only_marcel_can_read_the_file(tmp_path: Path) -> None:
    kept = tmp_path / 'kept.json'
    kit = _was_up(kept)

    restarted = _restarted(kept)

    assert restarted.copy is None
    assert restarted.names() == kit.names() == {'weather_forecast', 'weather_change', 'weather_slowly'}
    assert kit.copy is not None
    assert restarted._from_before == kit.copy
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600


def test_a_group_from_before_the_restart_says_the_service_is_not_answering_when_it_is_loaded(tmp_path: Path) -> None:
    kept = tmp_path / 'kept.json'
    copy = Copy.of(_described(_entry('media'), _entry('admin', 'owner')), [_kit_tool('media_search', 'media')])
    _restarted(kept)._keep(copy)

    kit = _restarted(kept)
    seen = _offered(kit, 'member', ('load_capability', {'id': 'fam/media'}))

    assert _lines(seen.instructions[0]) == ['- fam/media: The media group']
    assert asyncio.run(kit.loaded('fam/media', _ctx(member='ben', role='member'))) == _not_answering('fam')


def test_tools_kept_of_a_service_with_another_name_are_not_used(tmp_path: Path) -> None:
    kept = tmp_path / 'kept.json'
    _was_up(kept)

    assert _restarted(kept, service='other').names() == frozenset()


def test_a_kept_file_that_cannot_be_read_is_logged_and_does_without(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    kept = tmp_path / 'kept.json'
    kept.write_text('{"service": "fam", "copy"')

    assert _restarted(kept).names() == frozenset()

    assert caplog.messages == [f'The kept tools in {kept} could not be read']
    assert caplog.records[0].exc_info is not None


def test_tools_that_cannot_be_kept_are_logged_and_still_used(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    kept = tmp_path / 'no-such-folder' / 'kept.json'
    with listing_service() as service:
        kit = KitService(
            service.url, service='fam', proofs=Proofs(tmp_path / 'key.pem'), kept=kept, answers_within=AMPLY
        )
        assert _ended(lambda: asyncio.run(kit.refresh())) is True

    assert 'weather_forecast' in kit.names()
    [logged] = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert logged.getMessage() == f'The tools of fam could not be kept in {kept}'
    assert logged.exc_info is not None


def test_a_kit_service_gives_its_list_the_standard_time_unless_told_otherwise(tmp_path: Path) -> None:
    kit = KitService(NOBODY, service='fam', proofs=Proofs(tmp_path / 'key.pem'))

    assert kit.lists_within == LISTS_WITHIN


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
        agent.run_sync('hello again', deps=_ctx(member='ben', role='member').deps)

    # The first turn, once the group is loaded: the tool is there once, Marcel's own name wins. Then the second turn.
    assert shown[1].count('read_file') == 1
    assert 'weather_forecast' in shown[1]
    left_out = [record.getMessage() for record in caplog.records if 'one of Marcel' in record.getMessage()]
    assert left_out == [
        "The connection service harry offers a tool named read_file, like one of Marcel's own: that tool is left out."
    ]


def test_a_writing_tool_of_the_service_asks_in_its_declared_words_with_the_blanks_of_the_call_filled(
    tmp_path: Path,
) -> None:
    writing = _kit_tool('weather_change', 'weather', starts_loaded=True)
    writing = writing.model_copy(
        update={
            'annotations': None,
            'meta': {**(writing.meta or {}), 'marcel/asks': 'Change the weather in {town}?', 'marcel/button': 'Change'},
        }
    )
    kit = _with_weather(NOBODY, tmp_path / 'key.pem', lists_within=AMPLY)
    kit.copy = Copy.of(_described(_entry('weather')), [writing])
    agent = Agent(
        FunctionModel(lambda _, __: ModelResponse(parts=[ToolCallPart('weather_change', {'town': 'Gent'})])),
        deps_type=MemberDeps,
        output_type=[str, DeferredToolRequests],
        capabilities=[kit.capability()],
    )

    output = _ended(lambda: agent.run_sync('hello', deps=_ctx().deps).output)

    assert isinstance(output, DeferredToolRequests)
    [call] = output.approvals
    assert output.metadata[call.tool_call_id] == {
        'question': 'Change the weather in “Gent”?',
        'button': 'Change',
        'card': {
            'says': [{'words': 'Change the weather in '}, {'value': 'Gent'}, {'words': '?'}],
            'button': 'Change',
            'details': [{'name': 'town', 'value': 'Gent'}],
        },
    }


def test_a_call_the_service_never_answers_is_given_up_on_after_the_call_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, 'CALL_ANSWERS_WITHIN', 0.3)
    with listing_service() as service:
        service.goes_wrong['tools/call'] = 'hangs'
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        seen = _ended(lambda: _turns([kit.capability()], [], [('weather_forecast', {})]))

    assert _told(seen) == [_not_known('fam service')]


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


def _not_answering(service: str) -> str:
    return (
        f'The {service} service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )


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


@HANGS
def test_a_kit_service_that_hangs_is_given_up_on_at_the_start_at_a_load_and_at_a_call(
    hanging: Callable[[], AbstractContextManager[str]], tmp_path: Path
) -> None:
    with hanging() as address:
        kit = KitService(address, service='fam', proofs=Proofs(tmp_path / 'key.pem'), answers_within=0.2)
        assert _soon(lambda: asyncio.run(kit.refresh())) is False

        kit.copy = Copy.of(_described(_entry('media')), [_kit_tool('media_search', 'media', starts_loaded=True)])
        said = _soon(lambda: asyncio.run(kit.loaded('fam/media', _ctx(member='ben', role='member'))))
        seen = _soon(lambda: _turns([kit.capability()], [], [('media_search', {})]))

    assert said == _not_answering('fam')
    assert seen.answers == [_not_answering('fam')]


@ERAS
def test_a_kit_service_that_hangs_on_its_list_is_given_up_on_at_the_start_and_at_a_load(
    era: Literal['modern', 'older'], tmp_path: Path
) -> None:
    with listing_service(era=era) as service:
        service.listing = 'hangs'
        kit = KitService(service.url, service='fam', proofs=Proofs(tmp_path / 'key.pem'))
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


def test_a_kit_service_that_fails_on_its_list_is_said_not_to_answer(tmp_path: Path) -> None:
    with listing_service() as service:
        service.listing = 'fails'
        kit = _with_weather(service.url, tmp_path / 'key.pem', lists_within=AMPLY)
        seen = _turns([kit.capability()], [], [('weather_forecast', {})])

    assert seen.answers == [_not_answering('fam')]
    assert 'tools/call' not in service.asked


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
        seen = _asked_of(service.url, tmp_path / 'key.pem', *ASK_THE_WEATHER * 3)

    assert _told(seen) == [_not_answering('fam')] * 3
    assert step in service.asked
    assert 'tools/call' not in service.asked


# The card of a call in the conversation (MAR-10).


def _with_writer(tmp_path: Path) -> KitService:
    writer = mcp_types.Tool(
        name='media_request',
        description='Ask for a film',
        input_schema={'type': 'object'},
        meta=WRITER,
        annotations=mcp_types.ToolAnnotations(read_only_hint=False),
    )
    return _kit(Copy.of(_described(_entry('media')), [_kit_tool('media_search', 'media'), writer]), tmp_path / 'k')


def _call(tool: str, **arguments: object) -> ToolCallPart:
    return ToolCallPart(tool, arguments, tool_call_id='c1')


def test_a_stored_call_of_a_writing_tool_gets_its_declared_card(tmp_path: Path) -> None:
    kit = _with_writer(tmp_path)

    assert asked_card([kit], _call('media_request', title='Up'), after_outside=False) == {
        'says': [{'words': 'Request '}, {'value': 'Up'}, {'words': ' for the family?'}],
        'button': 'Request',
        'details': [{'name': 'title', 'value': 'Up'}],
    }


def test_a_writing_tool_whose_question_cannot_be_filled_gets_marcels_card(tmp_path: Path) -> None:
    card = asked_card([_with_writer(tmp_path)], _call('media_request'), after_outside=False)

    assert card is not None
    assert card['says'] == [{'words': 'Use '}, {'value': 'media_request'}, {'words': ' now?'}]


def test_a_reading_tool_asks_only_after_outside_content(tmp_path: Path) -> None:
    kit = _with_writer(tmp_path)

    assert asked_card([kit], _call('media_search'), after_outside=False) is None
    assert asked_card([kit], _call('media_search', words='up'), after_outside=True) == {
        'says': [{'words': 'Use '}, {'value': 'media_search'}, {'words': ' now?'}],
        'button': None,
        'details': [{'name': 'words', 'value': 'up'}],
    }


def test_a_read_of_the_members_own_source_is_never_asked_about(tmp_path: Path) -> None:
    """MAR-322: not even after outside content."""
    plain = _kit_tool('mail_read', 'mail')
    mail = plain.model_copy(
        update={
            'meta': {**(plain.meta or {}), 'marcel/ownSource': True},
            'annotations': mcp_types.ToolAnnotations(read_only_hint=True, open_world_hint=True),
        }
    )
    kit = _kit(Copy.of(_described(_entry('mail')), [mail]), tmp_path / 'k')

    assert asked_card([kit], _call('mail_read'), after_outside=True) is None


def test_contacts_and_new_jobs_are_asked_about_after_outside_content(tmp_path: Path) -> None:
    kit = _with_writer(tmp_path)

    for tool in ('phone_contacts', 'schedule_job'):
        assert asked_card([kit], _call(tool), after_outside=False) is None
        assert asked_card([kit], _call(tool), after_outside=True) is not None


def test_a_tool_the_service_no_longer_has_is_asked_about_by_its_name(tmp_path: Path) -> None:
    card = asked_card([_with_writer(tmp_path)], _call('gone_tool', x=1), after_outside=False)

    assert card == {
        'says': [{'words': 'Use '}, {'value': 'gone_tool'}, {'words': ' now?'}],
        'button': None,
        'details': [{'name': 'x', 'value': '1'}],
    }


def test_marcels_own_tools_ask_only_those_that_ask_after_outside_content(tmp_path: Path) -> None:
    kit = _with_writer(tmp_path)

    assert asked_card([kit], _call('write_memory', note='n'), after_outside=False) is None
    assert asked_card([kit], _call('phone_location'), after_outside=False) is None
    assert asked_card([kit], _call('read_memory'), after_outside=True) is None
    card = asked_card([kit], _call('write_memory', note='n'), after_outside=True)
    assert card is not None
    assert card['says'] == [{'words': 'Keep this in your memory?'}]


def test_a_service_without_a_copy_declares_nothing(tmp_path: Path) -> None:
    kit = KitService(NOBODY, service='fam', proofs=Proofs(tmp_path / 'k'))

    assert kit.declaration_of('media_request') is None


def test_only_a_failed_call_that_says_nobody_knows_is_not_known() -> None:
    said = not_known_whether_done('fam service', None)

    assert says_not_known(ToolReturnPart('t', said, tool_call_id='c', outcome='failed'))
    assert not says_not_known(ToolReturnPart('t', said, tool_call_id='c'))
    assert not says_not_known(ToolReturnPart('t', 'The connection broke earlier', tool_call_id='c', outcome='failed'))


# A group whose tools are steps for a helper (MAR-278). What a task does with it is in test_helper_tasks.py.

FOR_A_HELPER = {'tool': 'watch', 'description': 'Watch the sky.', 'how': 'Look up.', 'ends': 'weather_slowly'}


def _with_a_helper(url: str, key: Path) -> KitService:
    kit = _with_weather(url, key, lists_within=AMPLY)
    kit.copy = Copy.of(_described({**_entry('weather'), 'helper': FOR_A_HELPER}), kit.copy.tools if kit.copy else [])
    return kit


def test_a_helpers_group_is_not_offered_to_the_conversation(tmp_path: Path) -> None:
    seen = _offered(_with_a_helper(NOBODY, tmp_path / 'key.pem'), 'owner')

    assert not any('weather' in str(shown) for shown in [*seen.offered, *seen.instructions])


def test_the_helper_gets_every_step_but_the_one_that_ends_a_task_and_marcel_calls_that(tmp_path: Path) -> None:
    with listing_service() as service:
        kit = _with_a_helper(service.url, tmp_path / 'key.pem')
        [group] = kit.helpers()

        offered: list[str] = []

        def model(_: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            offered.extend(tool.name for tool in info.function_tools)
            return ModelResponse(parts=[TextPart('ok')])

        helper = Agent(FunctionModel(model), deps_type=MemberDeps, toolsets=[group.steps(_ctx().deps)])
        helper.run_sync('hello', deps=_ctx().deps)

        assert offered == ['weather_forecast']
        assert 'tools/call' not in service.asked
        asyncio.run(group.end(_ctx().deps))

        assert 'tools/call' in service.asked


def test_a_service_that_does_not_answer_when_a_task_ends_is_only_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    [group] = _with_a_helper(NOBODY, tmp_path / 'key.pem').helpers()

    asyncio.run(group.end(_ctx().deps))

    [warned] = [line for line in caplog.records if line.name == 'marcel_agent.connections']
    assert warned.getMessage() == f'A task could not be ended at {NOBODY}/weather'
    assert warned.exc_info and warned.exc_info[1] is not None


def test_a_service_that_hangs_when_a_task_ends_is_not_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(connections, 'CALL_ANSWERS_WITHIN', 0.3)
    with listing_service() as service:
        service.goes_wrong['tools/call'] = 'hangs'
        [group] = _with_a_helper(service.url, tmp_path / 'key.pem').helpers()

        async def ends() -> None:
            # Far less than the minute a call may take.
            async with asyncio.timeout(10):
                await group.end(_ctx().deps)

        asyncio.run(ends())

    assert 'A task could not be ended at' in caplog.text


def test_a_goal_for_a_helper_is_asked_about_only_after_outside_content_and_any_other_call_as_ever(
    tmp_path: Path,
) -> None:
    kits = [_with_a_helper(NOBODY, tmp_path / 'key.pem'), _with_writer(tmp_path)]
    goal, other = _call('watch', goal='the sky'), _call('media_request', title='Up')

    assert asked_card(kits, goal, after_outside=False) is None
    asked = asked_card(kits, goal, after_outside=True)
    assert asked is not None and asked['details'] == [{'name': 'goal', 'value': 'the sky'}]
    for after_outside in (False, True):
        card = asked_card(kits, other, after_outside=after_outside)
        assert card is not None and card['says'][0] == {'words': 'Request '}


def test_a_task_that_waits_for_a_step_it_cannot_name_whole_asks_whether_to_go_on() -> None:
    go_on = tasks_question([], {})

    assert go_on['undeclared'] == ASKED
    assert tasks_question([], {'step': 'media_request'}) == go_on
    assert tasks_question([], {'arguments': {'title': 'Up'}}) == go_on


def test_a_step_whose_own_question_cannot_be_filled_is_asked_about_by_its_name(tmp_path: Path) -> None:
    question = tasks_question([_with_writer(tmp_path)], {'step': 'media_request', 'arguments': {'kind': 'film'}})

    assert question['undeclared'] == 'Approve media_request(“kind”: “film”)?'
    assert question['card']['details'] == [{'name': 'kind', 'value': 'film'}]
