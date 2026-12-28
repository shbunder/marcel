---
paths:
  - "src/agent/tests/**"
---
# Tests must be able to fail

**Never** call a real model or the network from a test. `tests/conftest.py` turns real model calls into errors.
**Never** replace the thing under test with a stand-in. Stand-ins are for the outside world only: the model, the family's connection service.
**Never** assert only that something "ran" or "is not None" when the real answer is known.

**Always** use `tests/support/app_driver.py` for anything that goes through the app's endpoint.
**Always** state the expected value exactly.
**Always** kill a surviving planted bug with a better test. A `# pragma: no mutate` needs a
reason on the line above and a ticket key from Kairos.

**Why:** a test that cannot fail is worse than no test, because it looks like safety.
