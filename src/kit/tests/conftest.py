import importlib
import signal
from collections.abc import Generator
from types import ModuleType

import pytest

from marcel_kit import Service

_TEST_WITHIN = 60.0
"""Seconds a test may take: many times what the slowest needs on a busy computer."""


@pytest.fixture(autouse=True)
def ends_in_time() -> Generator[None]:
    """A test that waits for what never comes fails, and does not hang. A planted bug can make it wait, and the tool
    that plants them counts only the time a test works (MAR-357). Said again every few seconds, for what a test tidies
    up can hang as well."""

    def too_long(*_: object) -> None:
        pytest.fail(f'This test was not over in {_TEST_WITHIN:.0f} seconds')

    before = signal.signal(signal.SIGALRM, too_long)
    signal.setitimer(signal.ITIMER_REAL, _TEST_WITHIN, 5)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.fixture
def example() -> ModuleType:
    """The example service's module, loaded afresh for this test: its tools declared again, its notes empty.

    Declared inside the test, not once when the test file loads, so a mistake in declaring shows
    up in the tests that look at what was declared. Mutation testing links a planted bug only to
    the tests it saw run that code.
    """
    return importlib.reload(importlib.import_module('example.service'))


@pytest.fixture
def service(example: ModuleType) -> Service:
    return example.service
