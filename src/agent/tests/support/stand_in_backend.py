"""A marcel-agent to try the iPhone app against on this laptop (APP-TEST-1).

The real backend with the tests' scripted stand-in model: free, and the same answer every time
("Heard 1. Last: <what you typed>"). A family of one, Tess, in a new empty folder, and no connection service.
That folder goes when the backend stops, unless you named one with --folder.
It listens on 127.0.0.1 only, the one plain-http address the app accepts.

    cd src/agent && uv run python -m tests.support.stand_in_backend [--port 7466] [--folder <an empty folder>]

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

It has no key from Apple, so it sends no notification. Each one it would send is added to the file `pushed` in its
folder instead, one line of JSON each: the phone's push address, its title and its text (MAR-306). To see it arrive on
a simulator, hand it to `xcrun simctl push`. What the Dynamic Island would be told (MAR-372) goes to the file `island`
the same way: the token, the push's `aps` and whether it is urgent.

"Work on it" starts a long piece of work: twenty steps of three seconds each. With --seconds-per-message 10 it reaches
that limit after its third step, keeps what it did and asks with a card whether to go on (MAR-226); a yes gives it ten
seconds more, from where it was.

A second phone or simulator pairs as Tess too, with the owner's own command on its folder (MAR-306):

    MARCEL_DATA_DIR=<its folder> MARCEL_PUBLIC_URL=http://127.0.0.1:7466 \\
      uv run python -m marcel_agent.members another-phone tess

With --made-up-family it also has a connection that asks first (MAR-10): the kit's made-up family, started as its own
program and reached the way a real family's service is. "Mail Ann about <subject>" loads its mail and has it send Ann a
mail, which it asks the member's yes for. Each mail the connection sent is added to the file `sent` in its folder.

Prints the pairing link, then serves until stopped. It refuses a folder that already holds a family, so it never
runs on a real family's data.
"""

import argparse
import asyncio
import json
import re
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic_ai._deferred_capabilities import LoadCapabilityReturnPart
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
from marcel_agent.outside import this_turn
from marcel_agent.proofs import Proofs
from marcel_agent.push import Outcome, PushAddress
from marcel_agent.summaries import writes_its_own
from tests.evals.made_up_family import NAME as MADE_UP_FAMILY
from tests.evals.made_up_family import made_up_family
from tests.support.app_driver import MAIN_MODEL, SIDE_CHAT_MODEL, ScriptedModel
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

PUSHED = 'pushed'
ISLAND = 'island'
"""What the Dynamic Island would be told (MAR-372), one line of JSON a push."""
"""The file each notification the backend would send through Apple is added to, one line of JSON each."""

MAIL = re.compile(r'^Mail (\w+) about (.+)$', re.DOTALL)
"""A message that has the made-up family's mail send someone a mail, after the member's yes (MAR-10)."""

SENT = 'sent'
"""The file with each mail the connection sent, one line each, as the connection answered."""

FIND_OR_TEXT = re.compile(r'^(Find|Text) (\w+) ?(.*)$')
"""A message that asks the phone's contacts for someone: "Find Anna", or "Text Anna I am late", which then hands off
a message to them (MAR-231)."""


WORK = 'Work on it'
"""A message that starts a long piece of work (MAR-226)."""
WORK_STEPS = 20
STEP_SECONDS = 3.0


class HeldBack(ScriptedModel):
    """The scripted model, whose answers wait while a file says so."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._file = folder / HELD
        self._phone_said = folder / PHONE_SAID
        self._sent = folder / SENT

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
        if (work := _work_step(messages)) is not None:
            await asyncio.sleep(STEP_SECONDS)
            yield work
            return
        if (step := _mail_step(messages, self._sent)) is not None:
            yield step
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


def _work_step(messages: list[ModelMessage]) -> str | DeltaToolCalls | None:
    """The next step of "Work on it": the time, until twenty steps are done. None when the member's last message was no
    such message."""
    turn = this_turn(messages)
    typed = [part.content for part in turn[0].parts if isinstance(part, UserPromptPart)]
    if not (typed and typed[-1] == WORK):
        return None
    done = [part for message in turn for part in message.parts if isinstance(part, ToolReturnPart)]
    steps = [part for part in done if part.tool_name == 'current_time']
    return _ask('current_time', {}) if len(steps) < WORK_STEPS else f'Done: all {WORK_STEPS} steps.'


def _mail_step(messages: list[ModelMessage], sent: Path) -> str | DeltaToolCalls | None:
    """The next step of "Mail Ann about <subject>": load the mail, send it, then say what came of it. None when the
    member's last message was no such message."""
    typed = [part.content for part in messages[-1].parts if isinstance(part, UserPromptPart)]
    if typed and isinstance(typed[-1], str) and MAIL.match(typed[-1]):
        return _ask('load_capability', {'id': f'{MADE_UP_FAMILY}/mail'})
    answers = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
    if any(isinstance(part, LoadCapabilityReturnPart) for part in answers):
        asked = _last_mail_asked(messages)
        if asked is not None:
            to, subject = asked
            text = f'Hi {to},\n\nShall we have dinner on Friday at 19:00?\n\nTess'
            return _ask('mail_send', {'to': f'{to.lower()}@example.com', 'subject': subject, 'text': text})
    if [part.tool_name for part in answers] == ['mail_send']:
        [answer] = answers
        if answer.outcome == 'denied':
            return 'All right, I did not send it.'
        if answer.outcome != 'success':
            return f'I could not send it: {answer.model_response_str()}'
        with sent.open('a') as kept:
            kept.write(answer.model_response_str() + '\n')
        return 'Sent.'
    return None


def _last_mail_asked(messages: list[ModelMessage]) -> tuple[str, str] | None:
    """Who and what of the member's last message, when it was "Mail <who> about <what>". The library's own notes, such
    as which tools a load added, are not the member's."""
    typed = [
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, UserPromptPart)
        and isinstance(part.content, str)
        and not part.content.startswith('<system>')
    ]
    found = MAIL.match(typed[-1]) if typed else None
    return None if found is None else (found[1], found[2])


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


class Recorded:
    """Apple's push service as the stand-in has it: what would be sent is written down, and always taken."""

    def __init__(self, folder: Path) -> None:
        self._file = folder / PUSHED

    async def send(self, to: PushAddress, *, title: str, body: str) -> Outcome:
        with self._file.open('a') as pushed:
            pushed.write(json.dumps({'address': to.address, 'sandbox': to.sandbox, 'title': title, 'body': body}))
            pushed.write('\n')
        return Outcome.SENT

    async def send_island(self, token: str, *, sandbox: bool, aps: dict[str, object], urgent: bool) -> Outcome:
        """What the Dynamic Island would be told (MAR-372), in the file `island` beside `pushed`."""
        with (self._file.parent / ISLAND).open('a') as told:
            told.write(json.dumps({'token': token, 'sandbox': sandbox, 'aps': aps, 'urgent': urgent}))
            told.write('\n')
        return Outcome.SENT


def start(
    folder: Path, *, port: int, connection: str | None = None, seconds_per_message: float = 900
) -> tuple[FastAPI, str]:
    """The backend, with its data in `folder`, and the link that pairs the app with it as Tess. `connection`: the
    address of the made-up family's service, which it then has as the family's connection service.
    `seconds_per_message`: how long one message may take."""
    family = folder / 'family.json'
    if family.exists():
        raise FileExistsError(f'{family} holds a family already. The stand-in backend starts in an empty folder.')
    address = f'http://{HOST}:{port}'
    code = FamilyFile(family).add(name='Tess')
    settings = Settings(
        data_dir=folder,
        backup_dir=folder / 'backups',
        # Each model named here, so that none named in the shell is used. Side chats are given the scripted model below,
        # not this name: the library's stand-in for a model calls every tool, which says nothing useful.
        model=MODEL,
        side_chat_model=MODEL,
        job_model='test',
        fallback_model='none',
        public_url=address,
        max_seconds_per_turn=seconds_per_message,
    )
    services = (
        () if connection is None else (KitService(connection, service=MADE_UP_FAMILY, proofs=Proofs.in_folder(folder)),)
    )
    model = HeldBack(folder)
    side_chat = FunctionModel(model.answer, stream_function=model.reply, model_name=SIDE_CHAT_MODEL)
    backend = assemble(settings, services=services, side_chat_model=side_chat)
    if backend.push is not None:
        backend.push.sender = Recorded(folder)
    if backend.island is not None:
        backend.island.sender = Recorded(folder)
    backend.agent.model = FunctionModel(model.answer, stream_function=model.ask_or_reply, model_name=MAIN_MODEL)
    return backend.app, pairing_link(address, code)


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
    parser.add_argument(
        '--made-up-family', action='store_true', help="with the kit's made-up family as a connection that asks first"
    )
    parser.add_argument(
        '--seconds-per-message', type=float, default=900, help='how long one message may take (MAR-226)'
    )
    args = parser.parse_args(argv)
    if args.add_note is not None:
        if not args.folder:
            parser.error('--add-note needs --folder, the folder of the backend')
        asyncio.run(add_note(Path(args.folder), args.add_note))
        return
    with (
        nullcontext(Path(args.folder)) if args.folder else own_folder('marcel-stand-in-') as folder,
        made_up_family(folder) if args.made_up_family else nullcontext() as family,
    ):
        app, link = start(
            folder,
            port=args.port,
            connection=None if family is None else family.address,
            seconds_per_message=args.seconds_per_message,
        )
        sys.stdout.write(f'Pair the app with: {link}\nIts data is in {folder}\n')
        sys.stdout.flush()
        serve(app, host=HOST, port=args.port)


if __name__ == '__main__':
    main()
