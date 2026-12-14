"""Our service's tests. `check` tests every tool against the kit's rules, so a new tool is checked
without a test of its own. The rest call the service through a real MCP client, as Marcel does.

Run them with:  uv run pytest
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from marcel_kit import Keep
from marcel_kit.testing import check, connect, running

import service as ours

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.fixture(autouse=True)
def no_notes() -> Iterator[None]:
    ours.NOTES.clear()
    yield
    ours.NOTES.clear()


@pytest.fixture
def keep(tmp_path: Path) -> Keep:
    """Where the members' sign-ins are kept during one test: a fresh folder and key."""
    return Keep(tmp_path, Fernet.generate_key())


def test_every_tool_follows_the_kits_rules() -> None:
    check(ours.service)


async def test_a_line_added_is_in_the_notes() -> None:
    async with connect(ours.service, '/mcp/notes') as client:
        added = await client.call_tool('notes_add', {'line': 'Buy milk'})
        listed = await client.call_tool('notes_list', {})

    assert added.structured_content == {'line': 'Buy milk', 'count': 1}
    assert listed.structured_content == {'lines': ['Buy milk']}


async def test_the_library_is_not_connected_before_signing_in(keep: Keep) -> None:
    async with connect(ours.service, '/mcp/library', keep=keep) as client:
        answer = await client.call_tool('library_loans', {}, raise_on_error=False)

    assert answer.is_error
    assert 'has not connected Library yet' in str(answer.content)


async def test_after_signing_in_the_library_shows_the_loans(keep: Keep) -> None:
    async with running(ours.service, keep=keep) as web:
        signed_in = await web.post('/connections/library/sign-in', json={'values': {'card': '2000', 'pin': '0000'}})
    async with connect(ours.service, '/mcp/library', keep=keep) as client:
        loans = await client.call_tool('library_loans', {})

    assert signed_in.status_code == 200
    assert signed_in.json()['connection']['state'] == 'on'
    assert loans.structured_content == {'titles': ['The Hobbit', 'Matilda']}


async def test_a_wrong_pin_is_refused_with_the_librarys_reason(keep: Keep) -> None:
    async with running(ours.service, keep=keep) as web:
        refused = await web.post('/connections/library/sign-in', json={'values': {'card': '2000', 'pin': '1234'}})

    assert refused.status_code == 422
    assert refused.json() == {'refused': 'the library did not accept that card number and PIN'}


def test_a_tool_is_a_plain_function_too() -> None:
    assert ours.notes_add('Call grandma') == {'line': 'Call grandma', 'count': 1}
