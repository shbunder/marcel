---
paths:
  - "src/**"
---
# Test first

**Never** write or change product code before a test fails for the right reason.
**Never** delete, skip or loosen a test to get to green. If a test is wrong, say so and fix the test on its own.

**Always** run the new test and see it fail, then write the least code that passes, then tidy.
**Always** test what the code does for its caller, through its public entry point, not how it does it.

**Why:** tests written after the code tend to describe the code, bugs included. Mutation testing
on this repo found 50 uncaught planted bugs behind 100% coverage on day one.
