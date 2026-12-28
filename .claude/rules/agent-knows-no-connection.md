---
paths:
  - "src/agent/marcel_agent/**"
---
# The agent knows no connection

**Never** import a service library (Google, Microsoft, Slack, mail, calendar) anywhere in `marcel_agent/`.
**Never** name a service in the agent's instructions or special-case one in code.
**Never** let `marcel_agent/agent.py` import the family's connection service module, the web endpoint, or the web framework.
**Never** read or write files outside Marcel's own data folder, or start a program on the home
server, from Marcel. Anything outside is a connection's job.

**Always** keep a member's files in their own folder under the data folder (`members/<id>/`),
chosen by sign-in, never by the AI.
**Always** reach the outside through tools handed to the agent. Today those come from `marcel_agent/connections.py`.
**Always** say who is calling: a signed note for the member on every call to a connection
service. One member must never act with another's sign-in.

**Why:** connections live in the family's own connection service, with their own sign-ins
and permissions (ADR-016). Keeping Marcel blind to them is what lets each family and each
member have their own. The members' folders are Marcel's own data, like conversations and
memory (WS-1). `make check` enforces the import rules (`[tool.importlinter]` in `pyproject.toml`).
