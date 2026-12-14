import importlib
from types import ModuleType

import pytest

from marcel_kit import Service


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
