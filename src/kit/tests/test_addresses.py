"""One app: an MCP address per connector, one for everything, and a health check."""

import pytest

from marcel_kit import Service
from marcel_kit.testing import connect, running

pytestmark = pytest.mark.anyio


async def names_at(service: Service, path: str) -> list[str]:
    async with connect(service, path) as client:
        return sorted(tool.name for tool in await client.list_tools())


async def test_the_address_for_everything_lists_every_tool(service: Service) -> None:
    assert await names_at(service, '/mcp') == [
        'admin_status',
        'media_request',
        'media_search',
        'notes_add',
        'notes_list',
        'vault_add',
        'vault_list',
    ]


async def test_each_connector_has_its_own_address_with_only_its_tools(service: Service) -> None:
    assert await names_at(service, '/mcp/media') == ['media_request', 'media_search']
    assert await names_at(service, '/mcp/notes') == ['notes_add', 'notes_list']
    assert await names_at(service, '/mcp/admin') == ['admin_status']
    assert await names_at(service, '/mcp/vault') == ['vault_add', 'vault_list']


async def test_a_connector_address_describes_only_its_own_connector(service: Service) -> None:
    async with connect(service, '/mcp/notes') as client:
        capabilities = client.session.server_capabilities

    assert capabilities is not None
    assert capabilities.experimental is not None
    [connector] = capabilities.experimental['marcel/kit']['groups']
    assert connector['id'] == 'notes'


async def test_a_tool_of_another_connector_cannot_be_called_at_a_connector_address(service: Service) -> None:
    async with connect(service, '/mcp/media') as client:
        result = await client.call_tool('notes_list', {}, raise_on_error=False)

    assert result.is_error is True


async def test_a_tool_called_at_its_connector_address_answers(service: Service) -> None:
    async with connect(service, '/mcp/notes') as client:
        await client.call_tool('notes_add', {'line': 'milk'})
        result = await client.call_tool('notes_list', {})

    assert result.structured_content == {'lines': ['milk']}


async def test_health_says_ok(service: Service) -> None:
    async with running(service) as http:
        answer = await http.get('/health')

    assert (answer.status_code, answer.json()) == (200, {'status': 'ok'})


async def test_an_address_for_a_connector_that_does_not_exist_is_not_found(service: Service) -> None:
    async with running(service) as http:
        answer = await http.post('/mcp/nothing', json={})

    assert answer.status_code == 404
