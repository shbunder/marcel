"""A marcel-agent to try the iPhone app against on this laptop (APP-TEST-1).

The real backend with the tests' scripted stand-in model: free, and the same answer every time
("Heard 1. Last: <what you typed>"). A family of one, Tess, in a new empty folder, and no connection
service unless you ask for one.
That folder goes when the backend stops, unless you named one with --folder.
It listens on 127.0.0.1 only, the one plain-http address the app accepts.

    cd src/agent && uv run python -m tests.support.stand_in_backend [--port 7466] [--connections]
        [--folder <an empty folder>]

--connections also starts the kit's example service (src/kit/example) as its own program and joins the two, to try
connections in the app: its "Vault" takes any username and the password it prints. Both stop together (MAR-185).

    uv run python -m tests.support.stand_in_backend --folder <its folder> --add-note "The bins go out tonight."

The second adds a job's note to Tess's conversation, as when a job ran while the app was in the background (MAR-67).

Its answers can be held back, to see the app while Marcel is still answering (MAR-103): while a file called `held` is
in its folder, an answer stops after as many pieces as the file says. 0: nothing of it comes, 1: only "Heard 1.".
It goes on when the number goes up or the file is gone.

    echo 0 > <its folder>/held

A message with "my calendar" in it makes it ask the phone for the member's calendar (MAR-113), as
Marcel does. It answers as always once the phone has. "Find Anna" asks the phone's contacts for Anna; "Text Anna I am
late" does too, then hands the member a message to Anna's first number, "I am late", to send themselves (MAR-231).
What the phone answers is added to the file `phone-said` in its folder, one line each.

Prints the pairing link, then serves until stopped. It refuses a folder that already holds a family, so it never
runs on a real family's data.
"""

import argparse
import asyncio
import json
import re
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Generator, Sequence
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelSource, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.config import Settings
from marcel_agent.connections import KitService
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile
from marcel_agent.files import MEMBERS
from marcel_agent.job_runs import JobNotePart
from marcel_agent.main import assemble
from marcel_agent.members import pairing_link
from marcel_agent.proofs import KEY_FILE, Proofs
from marcel_agent.summaries import writes_its_own
from tests.support.app_driver import MAIN_MODEL, ScriptedModel
from tests.support.example_service import PASSWORD, SERVICE, Running
from tests.support.own_folder import own_folder

HOST = '127.0.0.1'
PORT = 7466
MODEL = 'test'
HELD = 'held'
"""The file that holds an answer back. What is in it: how many pieces of the answer may come."""

PHONE_SAID = 'phone-said'
"""The file with what the phone last answered, as the model reads it. The replies do not repeat it."""

ASKS_THE_PHONE = {'my calendar': 'phone_calendar', 'where I am': 'phone_location'}
"""Words in a message that make the model ask the phone something before it answers, and what it then asks."""

FIND_OR_TEXT = re.compile(r'^(Find|Text) (\w+) ?(.*)$')
"""A message that asks the phone's contacts for someone: "Find Anna", or "Text Anna I am late", which then hands off
a message to them (MAR-231)."""


class HeldBack(ScriptedModel):
    """The scripted model, whose answers wait while a file says so."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._file = folder / HELD
        self._phone_said = folder / PHONE_SAID

    async def reply(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        said = 0
        async for piece in super().reply(messages, info):
            while self._held_after(said):
                await asyncio.sleep(0.05)
            yield piece
            said += 1

    async def ask_or_reply(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        """Asks the phone first when the message just typed says so; its answer comes without a new message."""
        typed = [part.content for part in messages[-1].parts if isinstance(part, UserPromptPart)]
        for words, tool in ASKS_THE_PHONE.items():
            if any(isinstance(text, str) and words in text for text in typed):
                yield _ask(tool, {})
                return
        for text in typed:
            if isinstance(text, str) and (found := FIND_OR_TEXT.match(text)):
                yield _ask('phone_contacts', {'name': found[2]})
                return
        answers = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        with self._phone_said.open('a') as said:
            said.writelines(part.model_response_str() + '\n' for part in answers)
        if (hand_off := _hand_off(messages, answers)) is not None:
            yield _ask('phone_hand_off', hand_off)
            return
        async for piece in self.reply(messages, info):
            yield piece

    def _held_after(self, said: int) -> bool:
        try:
            # Empty for a moment while it is being written: held until it says how many.
            return said >= int(self._file.read_text() or 0)
        except FileNotFoundError:
            return False


def _ask(tool: str, arguments: dict[str, str]) -> DeltaToolCalls:
    return {0: DeltaToolCall(name=tool, json_args=json.dumps(arguments), tool_call_id=f'ask-{uuid.uuid4()}')}


def _hand_off(messages: list[ModelMessage], answers: list[ToolReturnPart]) -> dict[str, str] | None:
    """After the contacts answered "Text Anna I am late": the message to hand off to Anna's first number. None when
    the message was no "Text", or the phone gave no number."""
    if [part.tool_name for part in answers] != ['phone_contacts']:
        return None
    typed = [
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, UserPromptPart) and isinstance(part.content, str)
    ]
    found = FIND_OR_TEXT.match(typed[-1]) if typed else None
    if found is None or found[1] != 'Text':
        return None
    people = json.loads(answers[0].model_response_str()).get('people') or [{}]
    numbers = people[0].get('phones') or [{}]
    if 'number' not in numbers[0]:
        return None
    return {'kind': 'message', 'to': numbers[0]['number'], 'text': found[3]}


def _family_file(folder: Path) -> Path:
    """Where the family goes. Refused when there is one already."""
    family = folder / 'family.json'
    if family.exists():
        raise FileExistsError(f'{family} holds a family already. The stand-in backend starts in an empty folder.')
    return family


def start(folder: Path, *, port: int, connections: str | None = None) -> tuple[FastAPI, str]:
    """The backend, with its data in `folder`, and the link that pairs the app with it as Tess.
    `connections`: the MCP address of the kit's example service; left out, no connection service."""
    family = _family_file(folder)
    address = f'http://{HOST}:{port}'
    code = FamilyFile(family).add(name='Tess')
    settings = Settings(
        data_dir=folder,
        backup_dir=folder / 'backups',
        # Each model named here, so that none named in the shell is used. Side chats, which the app does not have,
        # get the model library's own stand-in: it costs nothing, but it uses every tool, so it says nothing useful.
        model=MODEL,
        side_chat_model='test',
        job_model='test',
        fallback_model='none',
        public_url=address,
    )
    # The service knows this folder's key, so the proofs are signed with that one.
    proofs = Proofs.in_folder(folder)
    services = [KitService(connections, service=SERVICE, proofs=proofs)] if connections else []
    backend = assemble(settings, services=services)
    model = HeldBack(folder)
    backend.agent.model = FunctionModel(model.answer, stream_function=model.ask_or_reply, model_name=MAIN_MODEL)
    return backend.app, pairing_link(address, code)


@contextmanager
def example_service(folder: Path) -> Generator[str]:
    """The kit's example service, knowing the key of the backend in `folder`. Gives its MCP address."""
    _family_file(folder)
    Proofs.in_folder(folder).public_keys()
    running = Running(folder / KEY_FILE)
    try:
        yield running.address
    finally:
        running.stop()


async def add_note(folder: Path, text: str) -> None:
    """Adds a job's note to Tess's conversation, beside the backend that runs on `folder`."""
    [tess] = FamilyFile(folder / 'family.json').members()
    store = MemberConversations(folder / MEMBERS, two_copies=writes_its_own(MODEL)).for_the_model(tess.id)
    main_one = await store.load(tess.id, scope=tess.id) or Conversation(conversation_id=tess.id)
    note = JobNotePart(content=text, source=ModelSource('job'), instruction='Remind me of things')
    main_one.messages.append(ModelRequest(parts=[note], timestamp=datetime.now(UTC)))
    await store.save(main_one, scope=tess.id)


def main(argv: Sequence[str] | None = None, *, serve: Callable[..., object] = uvicorn.run) -> None:
    parser = argparse.ArgumentParser(prog='python -m tests.support.stand_in_backend')
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument(
        '--folder', help='an empty folder for its data; left out, a temporary one that goes when it stops'
    )
    parser.add_argument('--add-note', metavar='TEXT', help='add this note to the conversation in --folder, and stop')
    parser.add_argument('--connections', action='store_true', help="also start the kit's example service, joined to it")
    args = parser.parse_args(argv)
    if args.add_note is not None:
        if not args.folder:
            parser.error('--add-note needs --folder, the folder of the backend')
        asyncio.run(add_note(Path(args.folder), args.add_note))
        return
    with ExitStack() as running:
        folder = Path(args.folder) if args.folder else running.enter_context(own_folder('marcel-stand-in-'))
        service = running.enter_context(example_service(folder)) if args.connections else None
        app, link = start(folder, port=args.port, connections=service)
        sys.stdout.write(f'Pair the app with: {link}\nIts data is in {folder}\n')
        if service:
            sys.stdout.write(
                f'The example service is at {service}. Its Vault takes any username, password {PASSWORD}\n'
            )
        sys.stdout.flush()
        serve(app, host=HOST, port=args.port)


if __name__ == '__main__':
    main()
