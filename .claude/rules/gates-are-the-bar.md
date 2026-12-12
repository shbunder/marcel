# The gates are the bar

**Never** lower a limit (coverage, CRAP, complexity), add a lint exception, or exempt code from
a gate to get past a failure.
**Never** add a new gate, hook or rule file on your own either. Propose it.

**Always** fix the cause the gate points at. If the gate itself is wrong, stop and tell the owner.
**Always** give a suppression a reason on the same or previous line.

**Why:** the gates are how the owner trusts code they did not read. A gate that bends is not a gate.
A pile of gates nobody understands is not one either: each exists because of a real failure.
