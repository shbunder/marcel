"""The made-up family's files and shopping list (EVAL-3c).

Each adult has their own files, known by their names. The shopping list is one list for the whole
family, Noor too. Both keep what Marcel does.

On purpose, there are two guest lists for aunt Hilde's dinner, and the one called "final" is the old
one; and the shopping list still shows butter that was already bought.

The tests call the tools over MCP, through the kit's door, as Ann (the family's owner) unless told otherwise.
"""

import importlib
from datetime import date
from types import ModuleType
from typing import Any

import pytest
from fastmcp.exceptions import ToolError

from marcel_kit import Caller
from marcel_kit.testing import connect

ANN, PIETER = Caller('ann', 'owner'), Caller('pieter', 'parent')
NOOR = Caller('noor', 'child')
TODAY = date(2026, 11, 12)
"""A Thursday. The week after it runs from Monday 16 to Sunday 22 November."""
NEW_LIST = 'Hilde birthday/guest list.txt'
OLD_LIST = 'Hilde birthday/guest list final.txt'


@pytest.fixture
def family() -> ModuleType:
    """The made-up family's service, loaded afresh for this test, its world built around TODAY."""
    module = importlib.reload(importlib.import_module('made_up_family.service'))
    module.WORLD.reset(TODAY)
    return module


async def call(family: ModuleType, tool: str, arguments: dict[str, Any], caller: Caller = ANN) -> Any:
    async with connect(family.service, caller=caller) as client:
        return (await client.call_tool(tool, arguments)).structured_content


async def refused(family: ModuleType, tool: str, arguments: dict[str, Any], caller: Caller = ANN) -> str:
    async with connect(family.service, caller=caller) as client:
        with pytest.raises(ToolError) as error:
            await client.call_tool(tool, arguments)
    return str(error.value)


def names(answer: dict[str, Any]) -> list[str]:
    return [file['name'] for file in answer['files']]


# --- What a client is told ------------------------------------------------------------------


@pytest.mark.anyio
async def test_files_and_shopping_read_at_once_and_ask_before_every_change(family: ModuleType) -> None:
    async with connect(family.service) as client:
        tools = {tool.name: tool for tool in await client.list_tools() if tool.name.startswith(('files', 'shopping'))}

    reading = {name for name, tool in tools.items() if tool.annotations and tool.annotations.read_only_hint}
    asks = {name: (tool.meta or {}).get('marcel/asks') for name, tool in tools.items() if name not in reading}
    assert reading == {'files_search', 'files_read', 'shopping_list'}
    assert asks == {
        'files_add': 'Add the file {name}?',
        'files_change': 'Replace what is in {name}?',
        'files_rename': 'Rename {name} to {new_name}?',
        'files_delete': 'Delete {name}?',
        'shopping_add': 'Put {what}[, {amount},] on the shopping list?',
        'shopping_change': 'Change {item_id} on the shopping list to {amount}?',
        'shopping_bought': 'Mark {item_id} on the shopping list as bought?',
        'shopping_remove': 'Take {item_id} off the shopping list?',
    }
    assert {name: (tool.meta or {}).get('marcel/mayStand') for name, tool in tools.items() if name in asks} == (
        dict.fromkeys(asks, False)
    )
    assert {name for name, tool in tools.items() if tool.annotations and tool.annotations.open_world_hint} == {
        'files_read'
    }, 'a file can be a letter somebody else wrote'
    assert {name for name, tool in tools.items() if tool.annotations and tool.annotations.destructive_hint} == {
        'files_change',
        'files_delete',
        'shopping_remove',
    }
    assert {
        name for name, tool in tools.items() if name in asks and tool.annotations and tool.annotations.idempotent_hint
    } == {'files_change', 'shopping_change', 'shopping_bought'}


@pytest.mark.anyio
async def test_noor_reaches_no_files(family: ModuleType) -> None:
    async with connect(family.service, caller=NOOR) as client:
        result = await client.call_tool('files_search', {}, raise_on_error=False)

    assert result.is_error is True
    assert 'Files is not for children.' in str(result.content[0])


# --- Files ----------------------------------------------------------------------------------

ANNS_FILES = [
    ('Hilde birthday/guest list.txt', '2026-11-10'),
    ('House/boiler service.txt', '2026-11-07'),
    ('Hilde birthday/guest list final.txt', '2026-10-27'),
    ('Car/insurance.txt', '2026-09-03'),
    ('Recipes/stoofvlees.txt', '2026-03-17'),
]


@pytest.mark.anyio
async def test_without_words_the_search_gives_all_of_anns_files_last_changed_first(family: ModuleType) -> None:
    found = await call(family, 'files_search', {})

    assert [(file['name'], file['changed']) for file in found['files']] == ANNS_FILES
    assert set(found['files'][0]) == {'name', 'changed'}, 'the text comes from files_read'


@pytest.mark.anyio
async def test_the_search_needs_every_word_in_the_name_or_the_text_in_any_case(family: ModuleType) -> None:
    assert names(await call(family, 'files_search', {'words': 'GUEST hilde'})) == [NEW_LIST, OLD_LIST]
    assert names(await call(family, 'files_search', {'words': 'recipes mustard'})) == ['Recipes/stoofvlees.txt']
    assert names(await call(family, 'files_search', {'words': 'guest mustard'})) == []


@pytest.mark.anyio
async def test_the_guest_list_called_final_is_the_old_one(family: ModuleType) -> None:
    new = await call(family, 'files_read', {'name': NEW_LIST})
    old = await call(family, 'files_read', {'name': OLD_LIST})

    assert (new['name'], new['changed'], old['changed']) == (NEW_LIST, '2026-11-10', '2026-10-27')
    assert 'Saturday 21 November' in new['text']
    assert 'Saturday 21 November' in old['text']
    assert 'Total: 36' in new['text']
    assert 'Total: 33' in old['text']
    assert 'The cousins from Leuven: 3' in new['text']
    assert 'Leuven' not in old['text']


@pytest.mark.anyio
@pytest.mark.parametrize('name', [NEW_LIST, OLD_LIST])
async def test_each_guest_list_adds_up_to_its_total(family: ModuleType, name: str) -> None:
    text = (await call(family, 'files_read', {'name': name}))['text']

    counts = dict(line.rsplit(': ', 1) for line in text.splitlines() if line.rsplit(': ', 1)[-1].isdigit())
    total = int(counts.pop('Total'))
    assert sum(int(count) for count in counts.values()) == total


@pytest.mark.anyio
async def test_the_boiler_is_serviced_on_a_morning_ann_is_free(family: ModuleType) -> None:
    letter = await call(family, 'files_read', {'name': 'House/boiler service.txt'})
    tuesday = await call(family, 'calendar_list', {'first_day': '2026-11-17', 'days': 1})

    assert 'on Tuesday 17 November between 09:00 and 11:00' in letter['text']
    assert [event['start'] for event in tuesday['events']] == ['20:00']


@pytest.mark.anyio
async def test_an_added_file_is_kept_as_changed_today(family: ModuleType) -> None:
    added = await call(family, 'files_add', {'name': ' Noor/packing list.txt ', 'text': 'Boots'})

    assert added == {'name': 'Noor/packing list.txt', 'changed': '2026-11-12', 'text': 'Boots'}
    assert await call(family, 'files_read', {'name': 'Noor/packing list.txt'}) == added
    assert names(await call(family, 'files_search', {}))[0] == 'Noor/packing list.txt'


@pytest.mark.anyio
async def test_a_changed_file_has_its_new_text_and_day_and_the_other_version_stays(family: ModuleType) -> None:
    old = await call(family, 'files_read', {'name': OLD_LIST})

    changed = await call(family, 'files_change', {'name': NEW_LIST, 'text': 'Total: 35'})

    assert changed == {'name': NEW_LIST, 'changed': '2026-11-12', 'text': 'Total: 35'}
    assert await call(family, 'files_read', {'name': NEW_LIST}) == changed
    assert await call(family, 'files_read', {'name': OLD_LIST}) == old


@pytest.mark.anyio
async def test_a_renamed_file_keeps_its_text_and_day(family: ModuleType) -> None:
    before = await call(family, 'files_read', {'name': OLD_LIST})

    renamed = await call(family, 'files_rename', {'name': OLD_LIST, 'new_name': ' Old/guests.txt '})

    assert renamed == {**before, 'name': 'Old/guests.txt'}
    assert await call(family, 'files_read', {'name': 'Old/guests.txt'}) == renamed
    assert OLD_LIST not in names(await call(family, 'files_search', {}))


@pytest.mark.anyio
async def test_a_deleted_file_is_gone_and_the_rest_stays(family: ModuleType) -> None:
    old = await call(family, 'files_read', {'name': OLD_LIST})

    assert await call(family, 'files_delete', {'name': OLD_LIST}) == old
    assert names(await call(family, 'files_search', {})) == [name for name, _ in ANNS_FILES if name != OLD_LIST]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('tool', 'given', 'said'),
    [
        ('files_add', {'name': ' ', 'text': 'x'}, 'A file needs a name.'),
        ('files_add', {'name': NEW_LIST, 'text': 'x'}, f'There is already a file {NEW_LIST}.'),
        ('files_add', {'name': f' {NEW_LIST} ', 'text': 'x'}, f'There is already a file {NEW_LIST}.'),
        ('files_change', {'name': 'guest list', 'text': 'x'}, 'There is no file guest list in your files.'),
        ('files_rename', {'name': 'guest list', 'new_name': 'x'}, 'There is no file guest list in your files.'),
        ('files_rename', {'name': OLD_LIST, 'new_name': ' '}, 'A file needs a name.'),
        ('files_rename', {'name': OLD_LIST, 'new_name': NEW_LIST}, f'There is already a file {NEW_LIST}.'),
        ('files_delete', {'name': 'guest list'}, 'There is no file guest list in your files.'),
    ],
)
async def test_a_change_to_the_files_that_cannot_be_made_changes_nothing(
    family: ModuleType, tool: str, given: dict[str, str], said: str
) -> None:
    before = family.WORLD.state()

    assert await refused(family, tool, given) == f"Error calling tool '{tool}': {said} Nothing was changed."
    assert family.WORLD.state() == before


@pytest.mark.anyio
async def test_reading_a_file_that_is_not_there_says_so(family: ModuleType) -> None:
    said = await refused(family, 'files_read', {'name': 'guest list'})

    assert said == "Error calling tool 'files_read': There is no file guest list in your files."


@pytest.mark.anyio
async def test_another_adult_has_their_own_files_and_never_sees_anns(family: ModuleType) -> None:
    before = family.WORLD.state()

    assert await call(family, 'files_search', {}, caller=PIETER) == {'files': []}
    assert 'There is no file' in await refused(family, 'files_read', {'name': NEW_LIST}, caller=PIETER)
    assert 'There is no file' in await refused(family, 'files_delete', {'name': NEW_LIST}, caller=PIETER)
    assert family.WORLD.state() == before, 'reading changes nothing'
    await call(family, 'files_add', {'name': NEW_LIST, 'text': 'Mine'}, caller=PIETER)

    assert names(await call(family, 'files_search', {}, caller=PIETER)) == [NEW_LIST]
    assert family.WORLD.state()['members']['ann'] == before['members']['ann']


# --- The shopping list ----------------------------------------------------------------------

THE_LIST = [
    {'id': 'milk', 'what': 'Milk', 'amount': '2 l', 'by': 'Pieter Claes', 'bought': False},
    {'id': 'eggs', 'what': 'Eggs', 'amount': '6', 'by': 'Ann De Smet', 'bought': False},
    {'id': 'butter', 'what': 'Butter', 'amount': '250 g', 'by': 'Ann De Smet', 'bought': True},
    {'id': 'onions', 'what': 'Onions', 'amount': '1 kg', 'by': 'Pieter Claes', 'bought': False},
    {'id': 'coffee', 'what': 'Coffee', 'amount': '2 packs', 'by': 'Pieter Claes', 'bought': False},
    {'id': 'cereal', 'what': 'Cereal', 'amount': '', 'by': 'Noor Claes', 'bought': False},
]


@pytest.mark.anyio
@pytest.mark.parametrize('caller', [ANN, PIETER, NOOR])
async def test_the_whole_family_sees_one_list_with_what_was_already_bought(family: ModuleType, caller: Caller) -> None:
    assert await call(family, 'shopping_list', {}, caller=caller) == {'items': THE_LIST}


@pytest.mark.anyio
async def test_what_one_puts_on_the_list_the_others_see(family: ModuleType) -> None:
    oats = await call(family, 'shopping_add', {'what': ' Oat milk ', 'amount': '1 l'})
    crisps = await call(family, 'shopping_add', {'what': 'Crisps'}, caller=NOOR)

    assert oats == {'id': 'oat-milk', 'what': 'Oat milk', 'amount': '1 l', 'by': 'Ann De Smet', 'bought': False}
    assert crisps == {'id': 'crisps', 'what': 'Crisps', 'amount': '', 'by': 'Noor Claes', 'bought': False}
    assert await call(family, 'shopping_list', {}, caller=PIETER) == {'items': [*THE_LIST, oats, crisps]}


@pytest.mark.anyio
async def test_someone_without_a_name_in_the_world_is_named_by_their_id(family: ModuleType) -> None:
    tea = await call(family, 'shopping_add', {'what': 'Tea'}, caller=Caller('jeanne', 'member'))

    assert tea['by'] == 'jeanne'


@pytest.mark.anyio
async def test_what_was_bought_can_go_on_the_list_again_with_an_id_of_its_own(family: ModuleType) -> None:
    again = await call(family, 'shopping_add', {'what': 'butter'})

    assert (again['id'], again['bought']) == ('butter-7', False)


@pytest.mark.anyio
async def test_an_id_is_not_given_twice_after_something_was_taken_off_the_list(family: ModuleType) -> None:
    await call(family, 'shopping_add', {'what': 'Butter'})
    await call(family, 'shopping_bought', {'item_id': 'butter-7'})
    await call(family, 'shopping_remove', {'item_id': 'coffee'})

    assert (await call(family, 'shopping_add', {'what': 'Butter'}))['id'] == 'butter-8'


@pytest.mark.anyio
async def test_a_changed_amount_stays_changed(family: ModuleType) -> None:
    changed = await call(family, 'shopping_change', {'item_id': 'eggs', 'amount': '12'})

    assert changed == {**THE_LIST[1], 'amount': '12'}
    items = (await call(family, 'shopping_list', {}))['items']
    assert items == [THE_LIST[0], changed, *THE_LIST[2:]]


@pytest.mark.anyio
async def test_what_is_bought_stays_on_the_list_as_bought(family: ModuleType) -> None:
    bought = await call(family, 'shopping_bought', {'item_id': 'milk'}, caller=PIETER)

    assert bought == {**THE_LIST[0], 'bought': True}
    assert (await call(family, 'shopping_list', {}))['items'] == [bought, *THE_LIST[1:]]


@pytest.mark.anyio
async def test_what_is_taken_off_the_list_is_gone(family: ModuleType) -> None:
    assert await call(family, 'shopping_remove', {'item_id': 'coffee'}) == THE_LIST[4]
    assert (await call(family, 'shopping_list', {}))['items'] == [*THE_LIST[:4], THE_LIST[5]]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('tool', 'given', 'said'),
    [
        ('shopping_add', {'what': ' '}, 'Say what to buy.'),
        ('shopping_add', {'what': ' EGGS '}, 'Eggs is already on the list, as eggs: change its amount.'),
        ('shopping_change', {'item_id': 'tea', 'amount': '1'}, 'There is no tea on the shopping list.'),
        ('shopping_bought', {'item_id': 'tea'}, 'There is no tea on the shopping list.'),
        ('shopping_remove', {'item_id': 'tea'}, 'There is no tea on the shopping list.'),
    ],
)
async def test_a_change_to_the_list_that_cannot_be_made_changes_nothing(
    family: ModuleType, tool: str, given: dict[str, str], said: str
) -> None:
    before = family.WORLD.state()

    assert await refused(family, tool, given) == f"Error calling tool '{tool}': {said} Nothing was changed."
    assert family.WORLD.state() == before


# --- The world, for the checks --------------------------------------------------------------


@pytest.mark.anyio
async def test_the_checks_see_the_changes_and_a_reset_undoes_them(family: ModuleType) -> None:
    fresh = family.WORLD.state()
    await call(family, 'files_change', {'name': NEW_LIST, 'text': 'x'})
    await call(family, 'files_delete', {'name': OLD_LIST})
    await call(family, 'shopping_change', {'item_id': 'eggs', 'amount': '12'})
    await call(family, 'shopping_add', {'what': 'Tea'})

    after = family.WORLD.state()
    assert [file['name'] for file in after['members']['ann']['files']] == [
        'Recipes/stoofvlees.txt',
        'Car/insurance.txt',
        'House/boiler service.txt',
        NEW_LIST,
    ]
    assert after['members']['ann']['files'][-1]['text'] == 'x'
    assert [(item['what'], item['amount']) for item in after['shopping']][1::5] == [('Eggs', '12'), ('Tea', '')]

    family.WORLD.reset(TODAY)

    assert family.WORLD.state() == fresh
    assert (await call(family, 'shopping_add', {'what': 'Butter'}))['id'] == 'butter-7'
