"""A family service is a list of connectors, each with its own tools (KIT-10).

A connector is what a member connects: one audience, one sign-in, its own tools. It stands alone,
built in its own module, and `serve` puts the family's connectors together. A connector may name
a client: how it reaches the outside, built for each call from the calling member's sign-in and
handed to any tool that asks for it by its type.
"""

import functools
import re
import subprocess
import sys
import textwrap
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self, TypedDict

import pytest
from cryptography.fernet import Fernet

from marcel_kit import Caller, Connector, DeclarationError, Field, Form, Keep, SignIn, SignInRefused, serve
from marcel_kit.testing import connect, running

PNG = Path(__file__).with_name('icon.png')

KIT = Path(__file__).parent.parent
ANN, BEN = Caller('ann', 'owner'), Caller('ben', 'member')


class Answer(TypedDict):
    ok: bool


class Seen(TypedDict):
    who: str


def refusal(declare: Callable[[], Any]) -> str:
    with pytest.raises(DeclarationError) as refused:
        declare()
    return str(refused.value)


def notes() -> Connector:
    return Connector('notes', 'The family notes', for_='everyone', png=PNG)


# --- A connector stands alone ----------------------------------------------------------------


def test_a_connector_is_built_without_a_service_and_keeps_its_tools() -> None:
    connector = notes()

    @connector.tool(read_only=True, summary='I read the notes')
    def notes_list() -> Answer:
        """All the notes."""
        return {'ok': True}

    @connector.tool(read_only=False, summary='I add a note', ask='Add "{line}"?', button='Add it')
    def notes_add(line: str) -> Answer:
        """Add a note."""
        return {'ok': True}

    assert [(tool.name, tool.kind) for tool in connector.tools] == [('notes_list', 'reads'), ('notes_add', 'writes')]
    assert (connector.tools[1].asks, connector.tools[1].button) == ('Add "{line}"?', 'Add it')


@pytest.mark.parametrize(
    'asking', [{'ask': 'Read?'}, {'button': 'Read'}, {'may_stand': True}, {'destructive': False}, {'idempotent': True}]
)
def test_a_read_only_tool_that_asks_is_refused(asking: dict[str, Any]) -> None:
    def notes_list() -> Answer:
        """All the notes."""
        return {'ok': True}

    tool: Any = notes().tool
    assert refusal(lambda: tool(read_only=True, summary='I read the notes', **asking)(notes_list)) == (
        'notes.notes_list: only reads, so it takes no ask=, button=, may_stand=, destructive= or idempotent='
    )


def test_a_tool_that_changes_something_may_not_start_loaded() -> None:
    def notes_add(line: str) -> Answer:
        """Add a note."""
        return {'ok': True}

    tool: Any = notes().tool
    declare = tool(read_only=False, summary='I add a note', ask='Add "{line}"?', button='Add', starts_loaded=True)
    assert refusal(lambda: declare(notes_add)) == (
        'notes.notes_add: changes something, and only a reading tool may start loaded'
    )


def test_a_tool_that_changes_something_without_its_question_is_refused() -> None:
    def notes_add(line: str) -> Answer:
        """Add a note."""
        return {'ok': True}

    tool: Any = notes().tool
    assert refusal(lambda: tool(read_only=False, summary='I add a note')(notes_add)) == (
        'notes.notes_add: needs ask=, the question the member is asked; needs button=, the words on the yes button'
    )


def test_read_only_must_be_said() -> None:
    tool: Any = notes().tool

    with pytest.raises(TypeError, match='read_only'):
        tool(summary='I read the notes')


# --- What the type checker refuses -----------------------------------------------------------


def type_errors(tmp_path: Path, code: str) -> tuple[list[int], int]:
    """The lines the kit's type checker finds errors on, with its usual settings (not the loose "basic"),
    and the line of the last `@notes.tool(`: where a wrong declaration should be pointed at."""
    # Without settings beside the file, pyrefly reads the whole temporary folder: 19 seconds a check.
    (tmp_path / 'pyrefly.toml').touch()
    written = tmp_path / 'family.py'
    text = textwrap.dedent(code)
    written.write_text(text)
    checked = subprocess.run(
        [sys.executable, '-m', 'pyrefly', 'check', '--preset', 'default', str(written)],
        cwd=KIT,
        capture_output=True,
        text=True,
        check=False,
    )
    errors = [int(line) for line in re.findall(r'family\.py:(\d+):\d+', checked.stdout + checked.stderr)]
    declared = [number for number, line in enumerate(text.splitlines(), 1) if line.startswith('@notes.tool(')]
    return errors, declared[-1]


HEADER = """
    from pathlib import Path
    from typing import TypedDict
    from marcel_kit import Connector

    class Answer(TypedDict):
        ok: bool

    notes = Connector('notes', 'The family notes', for_='everyone', png=Path(__file__).with_name('notes.png'))
"""


@pytest.mark.parametrize(
    'asking', ["ask='Read?'", "button='Read'", 'may_stand=True', 'destructive=False', 'idempotent=True']
)
def test_the_type_checker_refuses_a_read_only_tool_that_asks(tmp_path: Path, asking: str) -> None:
    errors, declared = type_errors(
        tmp_path,
        HEADER
        + f"""
    @notes.tool(read_only=True, summary='I read the notes', {asking})
    def notes_list() -> Answer:
        '''All the notes.'''
        return {{'ok': True}}
    """,
    )

    assert errors, 'the type checker found nothing wrong'
    assert set(errors) == {declared}


@pytest.mark.parametrize('given', ["button='Add it'", "ask='Add {line}?'", ''])
def test_the_type_checker_refuses_a_tool_that_changes_something_without_its_question(
    tmp_path: Path, given: str
) -> None:
    errors, declared = type_errors(
        tmp_path,
        HEADER
        + f"""
    @notes.tool(read_only=False, summary='I add a note', {given})
    def notes_add(line: str) -> Answer:
        '''Add a note.'''
        return {{'ok': True}}
    """,
    )

    assert errors, 'the type checker found nothing wrong'
    assert set(errors) == {declared}


def test_the_type_checker_accepts_both_kinds_said_properly(tmp_path: Path) -> None:
    errors, _ = type_errors(
        tmp_path,
        HEADER
        + """
    @notes.tool(read_only=True, summary='I read the notes')
    def notes_list() -> Answer:
        '''All the notes.'''
        return {'ok': True}

    @notes.tool(read_only=False, summary='I add a note', ask='Add "{line}"?', button='Add it')
    def notes_add(line: str) -> Answer:
        '''Add a note.'''
        return {'ok': True}
    """,
    )

    assert errors == []


# --- serve: the rules that span connectors ---------------------------------------------------


def reader(connector: Connector, name: str, *, starts_loaded: bool = False) -> None:
    def tool() -> Answer:
        """Read."""
        return {'ok': True}

    tool.__name__ = name
    connector.tool(read_only=True, summary='I read', starts_loaded=starts_loaded)(tool)


def test_serve_puts_the_connectors_together_in_the_order_given() -> None:
    weather, news = (
        Connector('weather', 'The weather', for_='everyone', png=PNG),
        Connector('news', 'News', for_='everyone', png=PNG),
    )

    service = serve('our-family', weather, news, kit=1)

    assert (service.name, service.kit, service.connectors) == ('our-family', 1, [weather, news])


def test_two_connectors_with_one_id_are_refused() -> None:
    assert refusal(lambda: serve('our-family', notes(), notes(), kit=1)) == (
        "service 'our-family': two connectors are named 'notes'"
    )


def test_a_tool_name_used_twice_is_refused() -> None:
    notes_one, notes_extra = notes(), Connector('notes_extra', 'More notes', for_='everyone', png=PNG)
    reader(notes_one, 'notes_extra_list')
    reader(notes_extra, 'notes_extra_list')

    assert refusal(lambda: serve('our-family', notes_one, notes_extra, kit=1)) == (
        "service 'our-family': two tools are named 'notes_extra_list'"
    )


def test_only_one_tool_in_the_service_may_start_loaded() -> None:
    weather, news = (
        Connector('weather', 'The weather', for_='everyone', png=PNG),
        Connector('news', 'News', for_='everyone', png=PNG),
    )
    reader(weather, 'weather_today', starts_loaded=True)
    reader(news, 'news_today', starts_loaded=True)

    assert refusal(lambda: serve('our-family', weather, news, kit=1)) == (
        "service 'our-family': only one tool may start loaded, and these do: weather_today, news_today"
    )


def test_only_one_connector_may_be_the_main_one() -> None:
    weather = Connector('weather', 'The weather', for_='everyone', png=PNG, main=True)
    news = Connector('news', 'News', for_='everyone', png=PNG, main=True)

    assert refusal(lambda: serve('our-family', weather, news, kit=1)) == (
        "service 'our-family': a service has at most one main connector"
    )


def test_every_problem_with_a_service_is_named_at_once() -> None:
    assert refusal(lambda: serve('', notes(), notes(), kit=2)) == (
        "service '': built for kit 2, and this kit speaks kit 1; name must be one line that is not empty; "
        "two connectors are named 'notes'"
    )


def test_a_tool_is_named_after_its_own_connector() -> None:
    def weather_today() -> Answer:
        """Read."""
        return {'ok': True}

    assert refusal(lambda: notes().tool(read_only=True, summary='I read')(weather_today)) == (
        "notes.weather_today: tool name 'weather_today' must be notes_<verb>: lowercase letters, digits and _"
    )


# --- The client ------------------------------------------------------------------------------


@dataclass
class Vault:
    """A pretend outside service, opened with one member's sign-in."""

    who: str
    built: list[str]

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> 'Vault':
        if sign_in['password'] != 'open-sesame':
            raise SignInRefused('the vault did not accept that password')
        BUILT.append(sign_in['username'])
        return cls(sign_in['username'], BUILT)


BUILT: list[str] = []


def vault_connector(**form: Any) -> Connector:
    fields = [Field('username', 'Username', 'Your name'), Field('password', 'Password', 'Yours', secret=True)]
    return Connector(
        'vault',
        'The family vault',
        for_='everyone',
        png=PNG,
        sign_in=Form(fields=fields, **form),
        client=Vault.from_sign_in,
    )


def with_whoami(connector: Connector) -> Connector:
    @connector.tool(read_only=True, summary='I look at whose vault this is')
    def vault_whoami(vault: Vault) -> Seen:
        """Whose vault this is."""
        return {'who': vault.who}

    return connector


@pytest.fixture
def keep(tmp_path: Path) -> Keep:
    return Keep(tmp_path / 'data', Fernet.generate_key())


@pytest.fixture(autouse=True)
def nothing_built() -> None:
    BUILT.clear()


@pytest.mark.anyio
async def test_a_tool_asking_for_the_client_gets_the_calling_members_own(keep: Keep) -> None:
    service = serve('our-family', with_whoami(vault_connector()), kit=1)
    keep.put('ann', 'vault', {'username': 'ann', 'password': 'open-sesame'})
    keep.put('ben', 'vault', {'username': 'ben', 'password': 'open-sesame'})

    seen = []
    for caller in (ANN, BEN, ANN):
        async with connect(service, '/mcp/vault', caller=caller, keep=keep) as client:
            seen.append((await client.call_tool('vault_whoami', {})).structured_content)

    assert seen == [{'who': 'ann'}, {'who': 'ben'}, {'who': 'ann'}]
    assert BUILT == ['ann', 'ben', 'ann'], 'built for every call, never kept from one member to the next'


@pytest.mark.anyio
async def test_the_ai_never_sees_the_client(keep: Keep) -> None:
    service = serve('our-family', with_whoami(vault_connector()), kit=1)

    async with connect(service, '/mcp/vault', keep=keep) as client:
        listed = await client.list_tools()

    assert listed[0].input_schema.get('properties', {}) == {}


@pytest.mark.anyio
async def test_a_client_that_refuses_the_sign_in_stops_the_connection(keep: Keep) -> None:
    service = serve('our-family', with_whoami(vault_connector()), kit=1)
    keep.put('ann', 'vault', {'username': 'ann', 'password': 'changed-since'})

    async with connect(service, '/mcp/vault', caller=ANN, keep=keep) as client:
        answer = await client.call_tool('vault_whoami', {}, raise_on_error=False)

    assert answer.is_error
    assert (answer.meta or {})['marcel/notConnected'] == {
        'connection': 'vault',
        'state': 'stopped',
        'stopped': keep.entry('ann', 'vault')['stopped'],
    }
    assert keep.entry('ann', 'vault')['stopped']['reason'] == 'the vault did not accept that password'


@pytest.mark.anyio
async def test_a_connector_without_a_sign_in_builds_its_client_from_nothing(keep: Keep) -> None:
    def weather_client() -> Vault:
        return Vault('the family', BUILT)

    weather = Connector('weather', 'The weather', for_='everyone', png=PNG, client=weather_client)

    @weather.tool(read_only=True, summary='I look at the weather')
    def weather_where(vault: Vault) -> Seen:
        """Where the weather is for."""
        return {'who': vault.who}

    async with connect(serve('our-family', weather, kit=1), '/mcp/weather', keep=keep) as client:
        answer = await client.call_tool('weather_where', {})

    assert answer.structured_content == {'who': 'the family'}


@pytest.mark.anyio
async def test_an_async_client_is_waited_for(keep: Keep) -> None:
    async def weather_client() -> Vault:
        return Vault('the family', BUILT)

    weather = Connector('weather', 'The weather', for_='everyone', png=PNG, client=weather_client)

    @weather.tool(read_only=True, summary='I look at the weather')
    async def weather_where(vault: Vault) -> Seen:
        """Where the weather is for."""
        return {'who': vault.who}

    async with connect(serve('our-family', weather, kit=1), '/mcp/weather', keep=keep) as client:
        answer = await client.call_tool('weather_where', {})

    assert answer.structured_content == {'who': 'the family'}


@pytest.mark.anyio
async def test_a_sign_in_check_may_ask_for_the_client(keep: Keep) -> None:
    checked: list[str] = []

    def check(vault: Vault) -> None:
        checked.append(vault.who)

    service = serve('our-family', with_whoami(vault_connector(check=check)), kit=1)

    async with running(service, caller=ANN, keep=keep) as web:
        good = await web.post(
            '/connections/vault/sign-in', json={'values': {'username': 'ann', 'password': 'open-sesame'}}
        )
        bad = await web.post('/connections/vault/sign-in', json={'values': {'username': 'ann', 'password': 'wrong'}})

    assert (good.status_code, checked) == (200, ['ann'])
    assert (bad.status_code, bad.json()) == (422, {'refused': 'the vault did not accept that password'})


def test_a_client_without_a_return_type_is_refused() -> None:
    def build(sign_in: SignIn):
        return Vault(sign_in['username'], BUILT)

    expected = (
        "connector 'vault': client= needs a return type, so a tool can ask for the client by it "
        '(a lambda has none: write a def, or give the class itself)'
    )
    assert (
        refusal(lambda: Connector('vault', 'The vault', for_='everyone', png=PNG, client=lambda: Vault('x', BUILT)))
        == expected
    )
    assert refusal(lambda: Connector('vault', 'The vault', for_='everyone', png=PNG, client=build)) == expected

    def maybe() -> Vault | None:
        return None

    assert refusal(lambda: Connector('vault', 'The vault', for_='everyone', png=PNG, client=maybe)) == expected


def test_a_client_takes_the_sign_in_exactly_when_the_connector_has_one() -> None:
    def from_nothing() -> Vault:
        return Vault('x', BUILT)

    def from_sign_in(sign_in: SignIn) -> Vault:
        return Vault(sign_in['username'], BUILT)

    fields = [Field('username', 'Username', 'Your name')]
    assert refusal(lambda: Connector('vault', 'The vault', for_='everyone', png=PNG, client=from_sign_in)) == (
        "connector 'vault': without a sign-in or a list, client= takes no argument"
    )
    assert (
        refusal(
            lambda: Connector(
                'vault', 'The vault', for_='everyone', png=PNG, sign_in=Form(fields=fields), client=from_nothing
            )
        )
        == "connector 'vault': client= takes one argument, the member's SignIn"
    )


@dataclass
class Shelf:
    """A client whose builder says it returns `Self`, as a classmethod often does."""

    who: str

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> Self:
        return cls(sign_in['username'])


@pytest.mark.anyio
async def test_a_client_that_returns_self_is_asked_for_by_its_own_class(keep: Keep) -> None:
    shelf = Connector(
        'shelf',
        'The shelf',
        for_='everyone',
        png=PNG,
        sign_in=Form(fields=[Field('username', 'Username', 'Your name')]),
        client=Shelf.from_sign_in,
    )

    @shelf.tool(read_only=True, summary='I look at whose shelf this is')
    def shelf_whose(it: Shelf) -> Seen:
        """Whose shelf this is."""
        return {'who': it.who}

    keep.put('ann', 'shelf', {'username': 'ann'})
    async with connect(serve('our-family', shelf, kit=1), '/mcp/shelf', caller=ANN, keep=keep) as client:
        answer = await client.call_tool('shelf_whose', {})

    assert answer.structured_content == {'who': 'ann'}


@pytest.mark.anyio
async def test_an_async_switched_off_is_waited_for(keep: Keep) -> None:
    told: list[tuple[str, bool]] = []

    async def switched_off(caller: Caller, forget: bool) -> None:
        told.append((caller.member, forget))

    service = serve('our-family', with_whoami(vault_connector(switched_off=switched_off)), kit=1)
    keep.put('ann', 'vault', {'username': 'ann', 'password': 'open-sesame'})

    async with running(service, caller=ANN, keep=keep) as web:
        answer = await web.post('/connections/vault/switch-off', json={'forget': True})

    assert (answer.status_code, told) == (200, [('ann', True)])


# --- From the review: the client and the check, in more shapes ---------------------------------


def a_vault_with(tool: Callable[[Connector], object], **form: Any) -> Connector:
    connector = vault_connector(**form)
    tool(connector)
    return connector


@pytest.mark.anyio
async def test_a_check_that_asks_for_the_sign_in_gets_it_even_when_there_is_a_client(keep: Keep) -> None:
    checked: list[str] = []

    def check(sign_in: SignIn) -> None:
        checked.append(sign_in['username'])

    service = serve('our-family', with_whoami(vault_connector(check=check)), kit=1)

    async with running(service, caller=ANN, keep=keep) as web:
        answer = await web.post(
            '/connections/vault/sign-in', json={'values': {'username': 'ann', 'password': 'open-sesame'}}
        )

    assert (answer.status_code, checked, BUILT) == (200, ['ann'], [])


@pytest.mark.anyio
async def test_a_check_without_types_to_read_still_works_on_a_connector_without_a_client(keep: Keep) -> None:
    checked: list[tuple[str, str]] = []

    def check(where: str, sign_in: SignIn) -> None:
        checked.append((where, sign_in['username']))

    fields = [Field('username', 'Username', 'Your name')]
    shelf = Connector(
        'shelf',
        'The shelf',
        for_='everyone',
        png=PNG,
        sign_in=Form(fields=fields, check=functools.partial(check, 'home')),
    )

    @shelf.tool(read_only=True, summary='I look at the shelf')
    def shelf_look(sign_in: SignIn) -> Seen:
        """Whose shelf this is."""
        return {'who': sign_in['username']}

    async with running(serve('our-family', shelf, kit=1), caller=ANN, keep=keep) as web:
        answer = await web.post('/connections/shelf/sign-in', json={'values': {'username': 'ann'}})

    assert (answer.status_code, checked) == (200, [('home', 'ann')])


@pytest.mark.anyio
async def test_no_client_is_built_for_a_member_who_has_not_connected(keep: Keep) -> None:
    service = serve('our-family', with_whoami(vault_connector()), kit=1)

    async with connect(service, '/mcp/vault', caller=BEN, keep=keep) as client:
        answer = await client.call_tool('vault_whoami', {}, raise_on_error=False)

    assert answer.is_error
    assert str(answer.content[0].text).endswith(  # type: ignore[union-attr] -- the first part is text
        'ben has not connected Vault yet. They can switch it on in the Marcel app. Nothing was done.'
    )
    assert BUILT == []


class Everything(TypedDict):
    item: str
    vault: str
    caller: str
    sign_in: str


@pytest.mark.anyio
async def test_the_ai_sees_only_the_real_arguments_and_each_hidden_one_lands_in_its_place(keep: Keep) -> None:
    def put(connector: Connector) -> None:
        @connector.tool(read_only=False, summary='I put an item in your vault', ask='Put {item}?', button='Put it in')
        def vault_put(item: str, vault: Vault, caller: Caller, sign_in: SignIn) -> Everything:
            """Put one item in the vault."""
            return {'item': item, 'vault': vault.who, 'caller': caller.member, 'sign_in': sign_in['username']}

    service = serve('our-family', a_vault_with(put), kit=1)
    keep.put('ann', 'vault', {'username': 'ann-at-the-vault', 'password': 'open-sesame'})

    async with connect(service, '/mcp/vault', caller=ANN, keep=keep) as client:
        listed = (await client.list_tools())[0]
        answer = await client.call_tool('vault_put', {'item': 'a key'})

    assert (sorted(listed.input_schema['properties']), listed.input_schema['required']) == (['item'], ['item'])
    assert answer.structured_content == {
        'item': 'a key',
        'vault': 'ann-at-the-vault',
        'caller': 'ann',
        'sign_in': 'ann-at-the-vault',
    }


@pytest.mark.anyio
async def test_a_changing_tool_may_say_it_is_safe_to_repeat(keep: Keep) -> None:
    def put(connector: Connector) -> None:
        @connector.tool(
            read_only=False, summary='I put an item', ask='Put {item}?', button='Put it in', idempotent=True
        )
        def vault_put(item: str) -> Answer:
            """Put one item in the vault."""
            return {'ok': True}

    async with connect(serve('our-family', a_vault_with(put), kit=1), '/mcp/vault', keep=keep) as client:
        listed = (await client.list_tools())[0]

    assert listed.annotations is not None
    assert (listed.annotations.idempotent_hint, listed.annotations.destructive_hint) == (True, True)


@dataclass
class Settings:
    """The family's settings, which build a client for the connectors that need no sign-in."""

    place: str

    def weather(self) -> Vault:
        return Vault(self.place, BUILT)


@pytest.mark.anyio
async def test_a_client_may_be_built_by_a_method_of_an_object(keep: Keep) -> None:
    weather = Connector('weather', 'The weather', for_='everyone', png=PNG, client=Settings('Ghent').weather)

    @weather.tool(read_only=True, summary='I look at the weather')
    def weather_where(vault: Vault) -> Seen:
        """Where the weather is for."""
        return {'who': vault.who}

    async with connect(serve('our-family', weather, kit=1), '/mcp/weather', keep=keep) as client:
        answer = await client.call_tool('weather_where', {})

    assert answer.structured_content == {'who': 'Ghent'}


@dataclass
class Library:
    """A client that is its own builder: the class itself, made from the sign-in."""

    sign_in: SignIn


@pytest.mark.anyio
async def test_a_client_may_be_the_class_itself_and_a_builder_may_have_optional_arguments(keep: Keep) -> None:
    def from_sign_in(sign_in: SignIn, timeout: float = 5.0) -> Vault:
        return Vault(f'{sign_in["username"]} within {timeout}', BUILT)

    fields = [Field('username', 'Username', 'Your name')]
    library = Connector('library', 'The library', for_='everyone', png=PNG, sign_in=Form(fields=fields), client=Library)
    shelf = Connector('shelf', 'The shelf', for_='everyone', png=PNG, sign_in=Form(fields=fields), client=from_sign_in)

    @library.tool(read_only=True, summary='I look at your card')
    def library_card(it: Library) -> Seen:
        """Whose card this is."""
        return {'who': it.sign_in['username']}

    @shelf.tool(read_only=True, summary='I look at your shelf')
    def shelf_whose(it: Vault) -> Seen:
        """Whose shelf this is."""
        return {'who': it.who}

    service = serve('our-family', library, shelf, kit=1)
    keep.put('ann', 'library', {'username': 'ann'})
    keep.put('ann', 'shelf', {'username': 'ann'})
    async with connect(service, caller=ANN, keep=keep) as client:
        card = await client.call_tool('library_card', {})
        whose = await client.call_tool('shelf_whose', {})

    assert (card.structured_content, whose.structured_content) == ({'who': 'ann'}, {'who': 'ann within 5.0'})


@pytest.mark.anyio
async def test_a_plain_client_is_built_away_from_the_services_own_loop(keep: Keep) -> None:
    where: list[bool] = []

    def weather_client() -> Vault:
        where.append(threading.current_thread() is threading.main_thread())
        return Vault('the family', BUILT)

    weather = Connector('weather', 'The weather', for_='everyone', png=PNG, client=weather_client)

    @weather.tool(read_only=True, summary='I look at the weather')
    async def weather_where(vault: Vault) -> Seen:
        """Where the weather is for."""
        return {'who': vault.who}

    async with connect(serve('our-family', weather, kit=1), '/mcp/weather', keep=keep) as client:
        await client.call_tool('weather_where', {})

    assert where == [False], 'built in a worker thread, so a slow sign-in holds up no other call'


def test_a_tool_asking_for_a_client_its_connector_does_not_build_is_refused() -> None:
    fields = [Field('username', 'Username', 'Your name')]
    icloud = Connector(
        'icloud', 'iCloud', for_='everyone', png=PNG, sign_in=Form(fields=fields), client=Vault.from_sign_in
    )
    calendar = Connector('calendar', 'A calendar link', for_='everyone', png=PNG)

    @calendar.tool(read_only=True, summary='I read the calendar')
    def calendar_today(vault: Vault) -> Seen:
        """Today."""
        return {'who': vault.who}

    assert refusal(lambda: serve('our-family', icloud, calendar, kit=1)) == (
        "service 'our-family': calendar_today asks for Vault, "
        "which connector 'calendar' does not build: give it client="
    )
