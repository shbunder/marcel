---
paths:
  - "src/agent/marcel_agent/**"
---
# The agent knows no connection

**Never** import a service library (Google, Microsoft, Slack, mail, calendar) anywhere in `marcel_agent/`.
**Never** name a service in the agent's instructions or special-case one in code.
**Never** let `marcel_agent/agent.py` import the gateway module, the web endpoint, or the web framework.
**Never** read or write files on the home server, or start a program there, from Marcel. That is a connection's job.

**Always** reach the outside through tools handed to the agent. Today those come from `marcel_agent/connections.py`.
**Always** send the member's own gateway token. One member must never act with another's.

**Why:** connections are a separate product (Harry) with its own sign-ins and permissions.
Keeping Marcel blind to them is what lets each member have their own. `make check` enforces
the import rules (`[tool.importlinter]` in `pyproject.toml`).
