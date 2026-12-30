"""MAR-359: a helper's task at a site the member keeps a sign-in for. Marcel names the site when it starts the task;
the service signs in there, by code, before the helper takes a step. The helper is never offered that step, so no page
can talk it into a sign-in."""

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import ModelRetry
from pydantic_ai_harness.spend_limits import InMemorySpendStore

from marcel_agent.config import Settings
from marcel_agent.connections import KIT, Copy, HelpersGroup, KitService, MemberDeps
from marcel_agent.family import Assistant
from marcel_agent.helper_tasks import HelpWithTasks
from marcel_agent.proofs import Proofs
from tests.support.app_driver import start_marcel
from tests.unit.test_helper_tasks import HELPER, TOOLS, Garden, Reply, Script, Setup, Spending, Watched, look, tool

AT_A_SITE = {**HELPER, 'starts': 'garden_start'}


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


def described_at_a_site(helper: dict[str, Any]) -> dict[str, Any]:
    return {KIT: {'groups': [{'id': 'garden', 'description': 'The garden', 'for': 'adults', 'helper': helper}]}}


class SignedIn(Garden):
    """A garden whose service signs in at a kept site before a task: as told, or not."""

    def __init__(self, proofs: Proofs) -> None:
        super().__init__(proofs)
        self.copy = Copy.of(described_at_a_site(AT_A_SITE), [*TOOLS, tool('garden_start')])
        self.refuses: str | None = None

    async def start_task(self, group: Any, member: MemberDeps, site: str) -> str | None:
        self.did.append(f'{member.member_id} signed in at {site}' + (' alone' if member.unattended else ''))
        return self.refuses


@contextmanager
def digging_at_a_site(*, marcel: Sequence[Reply], helper: Sequence[Reply]) -> Generator[Setup]:
    garden = SignedIn(Proofs(Path('unused')))
    script = Script(marcel=marcel, helper=helper)
    spending = Spending()
    made: list[Watched] = []

    def helps(store: InMemorySpendStore) -> list[HelpWithTasks]:
        spending.watch(store)
        made.append(Watched([garden], Settings(), store))
        return [*made]

    with (
        start_marcel(Settings(), kit=lambda _: garden, connections=helps) as driver,
        driver.agent.override(model=script.model()),
    ):
        yield Setup(driver, garden, script, spending, made[0])


def test_a_group_that_can_start_at_a_site_says_so_and_one_that_cannot_does_not() -> None:
    at_a_site = Copy.of(described_at_a_site(AT_A_SITE), TOOLS).groups[0].helper
    without = Copy.of(described_at_a_site(HELPER), TOOLS).groups[0].helper
    wrong = Copy.of(described_at_a_site({**HELPER, 'starts': 'Not A Tool!'}), TOOLS).groups[0].helper

    assert at_a_site is not None and at_a_site.starts == 'garden_start'
    assert without is not None and without.starts is None
    assert wrong is not None and wrong.starts is None


def test_marcel_names_the_site_and_the_service_signs_in_before_the_helper_takes_a_step() -> None:
    with digging_at_a_site(
        marcel=[('dig', {'goal': 'Where is my parcel?', 'site': 'shop.test'}), 'It comes on Tuesday.'],
        helper=[look('orders'), 'Tuesday.'],
    ) as setup:
        setup.say('Where is my parcel?')

        assert setup.garden.did[:3] == ['ann stopped', 'ann signed in at shop.test', 'ann looked at orders']
        assert 'site' in setup.script.tools['dig'].parameters_json_schema['properties']
        assert 'garden_start' not in setup.script.helper_offered[0]


def test_without_a_site_nobody_signs_in() -> None:
    with digging_at_a_site(
        marcel=[('dig', {'goal': 'Find boots'}), 'Found.'], helper=[look('boots'), 'Boots.']
    ) as setup:
        setup.say('Find boots')

        assert not [did for did in setup.garden.did if 'signed in' in did]


def test_a_sign_in_that_does_not_go_tells_marcel_the_services_words_and_the_helper_takes_no_step() -> None:
    with digging_at_a_site(
        marcel=[('dig', {'goal': 'Where is my parcel?', 'site': 'shop.test'}), 'It did not work.'], helper=[]
    ) as setup:
        assert isinstance(setup.garden, SignedIn)
        setup.garden.refuses = 'shop.test did not take the password.'
        setup.say('Where is my parcel?')

        assert setup.told() == ['shop.test did not take the password.']
        assert setup.script.helper_saw == []
        assert setup.garden.did[-1] == 'ann stopped'


class Reader:
    """The service's tools, read outside any turn: the call to the step that starts a task, answered as told."""

    def __init__(self, answers: Any) -> None:
        self.answers = answers
        self.called: list[tuple[str, dict[str, Any]]] = []

    async def __aenter__(self) -> 'Reader':
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def direct_call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.called.append((name, arguments))
        if isinstance(self.answers, Exception):
            raise self.answers
        return self.answers


def a_service(reader: Reader) -> KitService:
    service = KitService('http://127.0.0.1:9/mcp', service='fam', proofs=Proofs(Path('unused')))
    service._reader = lambda *_: reader  # type: ignore[method-assign,assignment]
    service._proof = lambda *_: None  # type: ignore[method-assign,assignment]
    return service


def a_group(service: KitService, helper: dict[str, Any] = AT_A_SITE) -> HelpersGroup:
    group = Copy.of(described_at_a_site(helper), TOOLS).groups[0]
    assert group.helper is not None
    return HelpersGroup(service, group, group.helper, outside=True)


ANNA = MemberDeps(member_id='anna', role='member', daily_budget_usd=None, assistant=Assistant())


@pytest.mark.anyio
async def test_the_service_is_asked_to_start_at_the_site_with_whether_nobody_is_there() -> None:
    reader = Reader({'site': 'shop.test', 'signedIn': True})
    service = a_service(reader)

    assert await a_group(service).start(ANNA, 'shop.test') is None
    assert await a_group(service).start(replace(ANNA, unattended=True), 'shop.test') is None
    assert reader.called == [
        ('garden_start', {'site': 'shop.test', 'alone': False}),
        ('garden_start', {'site': 'shop.test', 'alone': True}),
    ]


@pytest.mark.anyio
async def test_what_the_service_says_when_it_does_not_sign_in_is_what_marcel_is_told() -> None:
    said = await a_group(a_service(Reader(ModelRetry('shop.test did not take the password.')))).start(ANNA, 'shop.test')

    assert said == 'shop.test did not take the password.'


@pytest.mark.anyio
async def test_a_service_that_says_nothing_is_told_as_not_started() -> None:
    assert 'could not be started' in (await a_group(a_service(Reader(ModelRetry('')))).start(ANNA, 'x.test') or '')
    assert 'could not be started' in (await a_group(a_service(Reader(None))).start(ANNA, 'x.test') or '')


@pytest.mark.anyio
async def test_a_group_without_a_step_to_start_at_a_site_says_so() -> None:
    reader = Reader({})

    said = await a_group(a_service(reader), HELPER).start(ANNA, 'shop.test')

    assert said is not None and 'Leave out the site' in said
    assert reader.called == []
