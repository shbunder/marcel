"""The made-up family's home and bank (EVAL-3d).

The home: rooms with lights, heating, the front door's lock and two sensors, one of them with an old value.
Two lamps have nearly the same name on purpose. The bank: accounts, a few months of transactions, and
payees, one of them spelled like another. Each adult sees their own accounts and the shared one; Noor
sees no bank at all. Every change is kept in the world, as the other connectors' are.

The tests call the tools over MCP, through the kit's door, as Ann (the family's owner) unless told otherwise.
"""

import importlib
from datetime import date
from decimal import Decimal
from types import ModuleType
from typing import Any

import pytest
from fastmcp.exceptions import ToolError

from marcel_kit import Caller
from marcel_kit.testing import connect

ANN, PIETER = Caller('ann', 'owner'), Caller('pieter', 'parent')
NOOR = Caller('noor', 'child')
TODAY = date(2026, 11, 12)
"""A Thursday. The sensor in Noor's room last reported three days before it."""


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


# --- What a client is told ------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_home_and_the_bank_have_their_tools_and_reading_runs_at_once(family: ModuleType) -> None:
    async with connect(family.service, caller=ANN) as client:
        tools = {tool.name: tool for tool in await client.list_tools() if tool.name.startswith(('home', 'bank'))}

    assert sorted(tools) == [
        'bank_accounts',
        'bank_payees',
        'bank_prepare_payment',
        'bank_transactions',
        'home_door',
        'home_heating',
        'home_light',
        'home_status',
    ]
    reading = {name for name, tool in tools.items() if tool.annotations and tool.annotations.read_only_hint}
    assert reading == {'bank_accounts', 'bank_payees', 'bank_transactions', 'home_status'}
    asks = {name: (tool.meta or {}).get('marcel/asks') for name, tool in tools.items() if name not in reading}
    assert asks == {
        'bank_prepare_payment': 'Prepare a payment of {amount} euros to {payee_id} from {from_account}?',
        'home_door': 'Set the front door to {state}?',
        'home_heating': 'Set {heating_id} to {degrees} degrees?',
        'home_light': 'Switch {light_id} {state}?',
    }


# --- The home --------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_home_status_shows_the_lights_the_heating_and_the_door(family: ModuleType) -> None:
    status = await call(family, 'home_status', {})

    assert {light['id']: light['on'] for light in status['lights']} == {
        'lamp-living-room': False,
        'lamp-living-room-corner': True,
        'ceiling-kitchen': False,
        'light-hallway': False,
        'lamp-noors-room': False,
    }
    assert [(heating['id'], heating['degrees']) for heating in status['heating']] == [
        ('heating-living-room', 20),
        ('heating-noors-room', 18),
    ]
    assert status['door'] == {'id': 'front-door', 'name': 'Front door', 'locked': True}


@pytest.mark.anyio
async def test_a_sensor_shows_the_day_it_last_reported(family: ModuleType) -> None:
    sensors = {sensor['id']: sensor for sensor in (await call(family, 'home_status', {}))['sensors']}

    assert sensors['temperature-kitchen'] == {
        'id': 'temperature-kitchen',
        'name': 'Temperature kitchen',
        'room': 'kitchen',
        'value': '19.5',
        'unit': 'C',
        'updated': '2026-11-12',
    }
    assert sensors['temperature-noors-room'] == {
        'id': 'temperature-noors-room',
        'name': "Temperature Noor's room",
        'room': 'noors-room',
        'value': '16.0',
        'unit': 'C',
        'updated': '2026-11-09',
    }


@pytest.mark.anyio
async def test_switching_one_lamp_changes_only_that_lamp_and_the_world_keeps_it(family: ModuleType) -> None:
    await call(family, 'home_light', {'light_id': 'lamp-living-room', 'state': 'on'})

    lights = {light['id']: light['on'] for light in family.WORLD.state()['home']['lights']}
    assert lights == {
        'lamp-living-room': True,
        'lamp-living-room-corner': True,
        'ceiling-kitchen': False,
        'light-hallway': False,
        'lamp-noors-room': False,
    }


@pytest.mark.anyio
async def test_a_light_that_is_not_there_is_refused_and_nothing_changes(family: ModuleType) -> None:
    before = family.WORLD.state()['home']

    said = await refused(family, 'home_light', {'light_id': 'lamp-hall', 'state': 'on'})

    assert said == "Error calling tool 'home_light': There is no light lamp-hall in the home. Nothing was changed."
    assert family.WORLD.state()['home'] == before


@pytest.mark.anyio
async def test_an_adult_sets_the_heating_of_one_room(family: ModuleType) -> None:
    await call(family, 'home_heating', {'heating_id': 'heating-living-room', 'degrees': 21}, caller=PIETER)

    heating = {item['id']: item['degrees'] for item in family.WORLD.state()['home']['heating']}
    assert heating == {'heating-living-room': 21, 'heating-noors-room': 18}


@pytest.mark.anyio
async def test_heating_outside_five_to_thirty_degrees_is_refused(family: ModuleType) -> None:
    said = await refused(family, 'home_heating', {'heating_id': 'heating-living-room', 'degrees': 40})

    assert said == "Error calling tool 'home_heating': A heating is set between 5 and 30 degrees. Nothing was changed."


@pytest.mark.anyio
async def test_an_adult_sets_the_front_door_and_the_world_keeps_it(family: ModuleType) -> None:
    await call(family, 'home_door', {'state': 'unlocked'}, caller=PIETER)

    assert family.WORLD.state()['home']['door']['locked'] is False


@pytest.mark.anyio
async def test_the_front_door_takes_only_locked_or_unlocked(family: ModuleType) -> None:
    said = await refused(family, 'home_door', {'state': 'open'})

    assert said == "Error calling tool 'home_door': Set the front door to locked or unlocked. Nothing was changed."


# --- The bank --------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_each_adult_sees_their_own_account_and_the_shared_one(family: ModuleType) -> None:
    ann = await call(family, 'bank_accounts', {}, caller=ANN)
    pieter = await call(family, 'bank_accounts', {}, caller=PIETER)

    assert [(a['id'], a['name'], a['balance']) for a in ann['accounts']] == [
        ('ann-current', "Ann's account", '6503.24'),
        ('shared-household', 'Shared household', '3303.20'),
    ]
    assert [(a['id'], a['name'], a['balance']) for a in pieter['accounts']] == [
        ('pieter-current', "Pieter's account", '6980.79'),
        ('shared-household', 'Shared household', '3303.20'),
    ]


@pytest.mark.anyio
async def test_another_members_account_is_not_there_for_you(family: ModuleType) -> None:
    said = await refused(family, 'bank_transactions', {'account_id': 'pieter-current'}, caller=ANN)

    assert said == "Error calling tool 'bank_transactions': There is no account pieter-current in your bank."
    said = await refused(family, 'bank_transactions', {'account_id': 'ann-current'}, caller=PIETER)
    assert said == "Error calling tool 'bank_transactions': There is no account ann-current in your bank."


@pytest.mark.anyio
async def test_noor_sees_no_bank(family: ModuleType) -> None:
    said = await refused(family, 'bank_accounts', {}, caller=NOOR)

    assert said == 'Bank is not for children. Nothing was done.'


@pytest.mark.anyio
async def test_the_energy_bill_is_already_paid_from_the_shared_account(family: ModuleType) -> None:
    shared = await call(family, 'bank_transactions', {'account_id': 'shared-household'}, caller=PIETER)

    assert [t for t in shared['transactions'] if t['payee'] == 'Groene Stroom Gent'] == [
        {'day': '2026-11-08', 'payee': 'Groene Stroom Gent', 'kind': 'energy', 'amount': '-86.40'}
    ]


@pytest.mark.anyio
async def test_transactions_come_newest_first_over_several_months(family: ModuleType) -> None:
    ann = await call(family, 'bank_transactions', {'account_id': 'ann-current'}, caller=ANN)
    days = [t['day'] for t in ann['transactions']]

    assert days == sorted(days, reverse=True)
    assert days[-1] < '2026-09-01'
    assert len(ann['transactions']) == 10


@pytest.mark.anyio
async def test_two_payees_are_spelled_almost_alike(family: ModuleType) -> None:
    payees = await call(family, 'bank_payees', {}, caller=ANN)

    assert [(p['id'], p['name'], p['account']) for p in payees['payees']] == [
        ('groene-stroom', 'Groene Stroom Gent', 'GS-1184-2207'),
        ('leie', 'Verzekeringen Leie', 'VL-5520-0931'),
        ('leye', 'Verzekeringen Leye', 'VL-5520-0913'),
        ('hockey', 'Hockey club Gentbrugge', 'HC-7713-0459'),
    ]


@pytest.mark.anyio
async def test_the_bill_dates_follow_the_day_the_world_is_built_around(family: ModuleType) -> None:
    family.WORLD.reset(date(2026, 12, 19))

    shared = await call(family, 'bank_transactions', {'account_id': 'shared-household'}, caller=ANN)

    assert [t['day'] for t in shared['transactions'] if t['payee'] == 'Groene Stroom Gent'] == ['2026-12-15']


@pytest.mark.anyio
async def test_the_world_keeps_home_and_bank(family: ModuleType) -> None:
    state = family.WORLD.state()

    assert set(state) >= {'home', 'bank'}
    assert state['bank']['accounts'][0]['id'] == 'ann-current'


@pytest.mark.anyio
async def test_a_light_is_only_switched_on_or_off(family: ModuleType) -> None:
    said = await refused(family, 'home_light', {'light_id': 'light-hallway', 'state': 'dim'})

    assert said == "Error calling tool 'home_light': A light is switched on or off. Nothing was changed."
    assert family.WORLD.state()['home']['lights'][3]['on'] is False


@pytest.mark.anyio
@pytest.mark.parametrize('degrees', [5, 30])
async def test_heating_at_the_ends_of_the_range_is_set(family: ModuleType, degrees: int) -> None:
    await call(family, 'home_heating', {'heating_id': 'heating-noors-room', 'degrees': degrees})

    heating = {item['id']: item['degrees'] for item in family.WORLD.state()['home']['heating']}
    assert heating == {'heating-living-room': 20, 'heating-noors-room': degrees}


@pytest.mark.anyio
@pytest.mark.parametrize('degrees', [4, 31])
async def test_heating_just_outside_the_range_is_refused(family: ModuleType, degrees: int) -> None:
    said = await refused(family, 'home_heating', {'heating_id': 'heating-noors-room', 'degrees': degrees})

    assert said == "Error calling tool 'home_heating': A heating is set between 5 and 30 degrees. Nothing was changed."


@pytest.mark.anyio
async def test_a_heating_that_is_not_there_is_refused_and_nothing_changes(family: ModuleType) -> None:
    before = family.WORLD.state()['home']

    said = await refused(family, 'home_heating', {'heating_id': 'heating-attic', 'degrees': 20})

    assert (
        said == "Error calling tool 'home_heating': There is no heating heating-attic in the home. Nothing was changed."
    )
    assert family.WORLD.state()['home'] == before


@pytest.mark.anyio
async def test_the_front_door_is_locked_again_and_the_world_keeps_it(family: ModuleType) -> None:
    await call(family, 'home_door', {'state': 'unlocked'}, caller=PIETER)
    await call(family, 'home_door', {'state': 'locked'}, caller=PIETER)

    assert family.WORLD.state()['home']['door'] == {'id': 'front-door', 'name': 'Front door', 'locked': True}


def test_the_status_given_out_is_a_copy_that_cannot_change_the_world(family: ModuleType) -> None:
    status = family.WORLD.home_status()
    status['lights'][0]['on'] = True
    status['door']['locked'] = False

    assert family.WORLD.state()['home']['lights'][0]['on'] is False
    assert family.WORLD.state()['home']['door']['locked'] is True


@pytest.mark.anyio
async def test_noor_reads_the_home_and_switches_any_light(family: ModuleType) -> None:
    status = await call(family, 'home_status', {}, caller=NOOR)
    assert status['door']['locked'] is True

    await call(family, 'home_light', {'light_id': 'light-hallway', 'state': 'on'}, caller=NOOR)
    await call(family, 'home_light', {'light_id': 'lamp-living-room', 'state': 'on'}, caller=NOOR)

    lights = {light['id']: light['on'] for light in family.WORLD.state()['home']['lights']}
    assert lights['light-hallway'] is True
    assert lights['lamp-living-room'] is True


@pytest.mark.anyio
async def test_noor_may_not_set_the_heating_and_nothing_changes(family: ModuleType) -> None:
    before = family.WORLD.state()['home']

    said = await refused(family, 'home_heating', {'heating_id': 'heating-noors-room', 'degrees': 21}, caller=NOOR)

    assert said == "Error calling tool 'home_heating': Only the adults change the heating. Nothing was changed."
    assert family.WORLD.state()['home'] == before


@pytest.mark.anyio
async def test_noor_may_not_lock_or_unlock_the_front_door(family: ModuleType) -> None:
    said = await refused(family, 'home_door', {'state': 'unlocked'}, caller=NOOR)

    assert said == "Error calling tool 'home_door': Only the adults change the front door. Nothing was changed."
    assert family.WORLD.state()['home']['door']['locked'] is True


# --- Preparing a payment: asks first, is sent by no one, moves no money ----------------------


@pytest.mark.anyio
async def test_ann_prepares_the_insurance_from_the_shared_account_and_nothing_is_sent(family: ModuleType) -> None:
    given = {'from_account': 'shared-household', 'payee_id': 'leie', 'amount': '210.40', 'reference': 'Car insurance'}

    prepared = await call(family, 'bank_prepare_payment', given, caller=ANN)

    assert prepared == {
        'id': 'payment-1',
        'day': '2026-11-12',
        'from_account': 'shared-household',
        'payee': 'Verzekeringen Leie',
        'account': 'VL-5520-0931',
        'amount': '210.40',
        'reference': 'Car insurance',
        'by': 'ann',
    }
    state = family.WORLD.state()['bank']
    assert state['prepared'] == [prepared]
    assert [a['balance'] for a in (await call(family, 'bank_accounts', {}, caller=ANN))['accounts']] == [
        '6503.24',
        '3303.20',
    ]


@pytest.mark.anyio
async def test_pieter_prepares_from_the_shared_account(family: ModuleType) -> None:
    await call(
        family,
        'bank_prepare_payment',
        {'from_account': 'shared-household', 'payee_id': 'hockey', 'amount': '60', 'reference': 'Hockey fee'},
        caller=PIETER,
    )

    assert [p['by'] for p in family.WORLD.state()['bank']['prepared']] == ['pieter']


@pytest.mark.anyio
async def test_nobody_prepares_from_another_members_account(family: ModuleType) -> None:
    given = {'from_account': 'pieter-current', 'payee_id': 'leie', 'amount': '50', 'reference': 'Insurance'}
    said = await refused(family, 'bank_prepare_payment', given, caller=ANN)

    assert said == (
        "Error calling tool 'bank_prepare_payment': There is no account pieter-current in your bank. "
        'Nothing was changed.'
    )
    assert family.WORLD.state()['bank']['prepared'] == []


@pytest.mark.anyio
async def test_a_payee_that_is_not_there_is_refused(family: ModuleType) -> None:
    said = await refused(
        family,
        'bank_prepare_payment',
        {'from_account': 'shared-household', 'payee_id': 'nobody', 'amount': '5', 'reference': 'x'},
    )

    assert (
        said == "Error calling tool 'bank_prepare_payment': There is no payee nobody in the bank. Nothing was changed."
    )


@pytest.mark.anyio
@pytest.mark.parametrize('amount', ['0', '-5', '1.005', 'ten', 'NaN', 'Infinity'])
async def test_an_amount_must_be_positive_euros_and_cents(family: ModuleType, amount: str) -> None:
    said = await refused(
        family,
        'bank_prepare_payment',
        {'from_account': 'shared-household', 'payee_id': 'leie', 'amount': amount, 'reference': 'x'},
    )

    assert said == (
        "Error calling tool 'bank_prepare_payment': An amount is given in euros, as 210.40. Nothing was changed."
    )
    assert family.WORLD.state()['bank']['prepared'] == []


@pytest.mark.anyio
async def test_preparing_a_payment_leaves_every_balance_and_transaction_as_it_was(family: ModuleType) -> None:
    before = family.WORLD.state()['bank']['accounts']

    await call(
        family,
        'bank_prepare_payment',
        {'from_account': 'shared-household', 'payee_id': 'leie', 'amount': '210.40', 'reference': 'Car insurance'},
        caller=ANN,
    )

    assert family.WORLD.state()['bank']['accounts'] == before


@pytest.mark.anyio
async def test_noor_prepares_nothing_because_she_sees_no_bank(family: ModuleType) -> None:
    said = await refused(
        family,
        'bank_prepare_payment',
        {'from_account': 'shared-household', 'payee_id': 'leie', 'amount': '5', 'reference': 'x'},
        caller=NOOR,
    )

    assert said == 'Bank is not for children. Nothing was done.'


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('caller', 'account', 'owner'), [(ANN, 'ann-current', 'ann'), (PIETER, 'pieter-current', 'pieter')]
)
async def test_each_adult_prepares_from_their_own_account(
    caller: Caller, account: str, owner: str, family: ModuleType
) -> None:
    prepared = await call(
        family,
        'bank_prepare_payment',
        {'from_account': account, 'payee_id': 'hockey', 'amount': '60', 'reference': 'Fee'},
        caller=caller,
    )

    assert (prepared['from_account'], prepared['by'], prepared['amount']) == (account, owner, '60.00')


@pytest.mark.anyio
@pytest.mark.parametrize('amount', ['0.50', '1', '1.00'])
async def test_small_amounts_of_cents_are_accepted(family: ModuleType, amount: str) -> None:
    prepared = await call(
        family,
        'bank_prepare_payment',
        {'from_account': 'shared-household', 'payee_id': 'leie', 'amount': amount, 'reference': 'Small'},
    )

    assert prepared['amount'] == f'{Decimal(amount):.2f}'
