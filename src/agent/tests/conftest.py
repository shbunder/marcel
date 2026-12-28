import os
from collections.abc import Generator

# Quiet start-up, and no daily "is there a new version" call from the model library.
os.environ.setdefault('PYDANTIC_AI_NO_BANNER', '1')
os.environ.setdefault('PYDANTIC_AI_NO_VERSION_CHECK', '1')
# marcel-agent refuses to start without a key (SETTINGS-1). This one is never sent: no test reaches a real model.
os.environ.setdefault('ANTHROPIC_API_KEY', 'not-a-real-key')
# The family's connection service has a name, which marcel-agent refuses to start without.
os.environ.setdefault('MARCEL_CONNECTIONS_SERVICE', 'family')

import pytest
from hypothesis import settings
from pydantic_ai import models

from tests.support.app_driver import AppDriver, start_marcel

# What a test run writes goes with it, also when it is killed.
pytest_plugins = ['tests.support.own_folder']

# No test may reach a real model. A test that tries fails at once instead of costing money.
models.ALLOW_MODEL_REQUESTS = False  # pyrefly: ignore[bad-assignment]  (the library types this flag as always-True)

# Randomised tests use the same examples every run, with no time limit and no saved state,
# so a test result never depends on luck or on what else the machine is doing.
settings.register_profile('steady', deadline=None, database=None, derandomize=True)
settings.load_profile('steady')


@pytest.fixture
def marcel() -> Generator[AppDriver]:
    """A running Marcel with a small family and a scripted model. See tests/support/app_driver.py."""
    with start_marcel() as driver:
        yield driver


@pytest.fixture(autouse=True)
def _proofs_of_this_test_only(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """`make prove` writes what it passed for the whole computer (factory/prove.py). A test writes it in a
    throwaway folder of its own, never in the record the real `make deploy-prod` reads."""
    monkeypatch.setenv('MARCEL_PROOFS', str(tmp_path_factory.mktemp('proofs') / 'proofs.json'))
