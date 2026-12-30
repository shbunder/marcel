"""Drives Marcel the way the phone app does: over HTTP, with an app token.

The model is scripted, so tests are free and repeatable. It answers with how many messages it
has heard in this conversation and what the last one was, which is enough to show whose
conversation a turn ran in and whether the conversation continued.
"""

import asyncio
import json
import tempfile
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Generator, MutableMapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio.to_thread
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic_ai import ApprovalRequired, RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import BinaryContent, ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.memory import InMemoryMemoryStore
from pydantic_ai_harness.spend_limits import InMemorySpendStore

from marcel_agent.agent import Kept, MarcelAgent, MemberDeps, build_agent
from marcel_agent.api import Answering, create_app
from marcel_agent.config import Settings
from marcel_agent.connections import KitService
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile, Member, Phone, hash_token
from marcel_agent.island import Island, IslandTokens
from marcel_agent.jobs import Jobs
from marcel_agent.members import pairing_link
from marcel_agent.proofs import Proofs
from marcel_agent.push import Outcome, Push, PushAddress, PushAddresses
from marcel_agent.summaries import writes_its_own
from marcel_agent.turns import Turn

FAMILY = (
    Member('ann', 'Ann', 'owner', (Phone('1', hash_token('ann-app-token')),), None),
    Member('ben', 'Ben', 'member', (Phone('1', hash_token('ben-app-token')),), Decimal('2.50')),
)


class ScriptedModel:
    """Marcel's stand-in brain. A test can keep it waiting between its first and its last words."""

    def __init__(self) -> None:
        self._held: asyncio.Event | None = None
        self._holds_next_reply: asyncio.Event | None = None
        self.stopped_mid_reply = False
        self._breaks_next_reply = False
        # What each request handed the model: its instructions and the messages, as the model got them.
        self.sent: list[tuple[str | None, list[ModelMessage]]] = []
        # The names of the tools each request offered the model.
        self.offered: list[set[str]] = []

    def break_next_reply(self) -> None:
        """Make the next reply fail after its first words, as when the model's service goes down."""
        self._breaks_next_reply = True

    def hold(self) -> None:
        """Keep the next reply waiting after its first words. Replies after that one are not held."""
        self._held = self._holds_next_reply = asyncio.Event()

    def release(self) -> None:
        if self._held is not None:
            self._held.set()
            self._held = None

    def answer(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        """A short answer in one piece, as a request that is not streamed gets, such as a summary. Without
        the last message: a summary that repeated what it summarises would be longer than it."""
        heard = self._heard(messages, info)
        return ModelResponse(parts=[TextPart(f'Heard {len(heard)}.')])

    async def reply(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        heard = self._heard(messages, info)
        held, self._holds_next_reply = self._holds_next_reply, None
        breaks, self._breaks_next_reply = self._breaks_next_reply, False
        yield f'Heard {len(heard)}. '
        if breaks:
            raise RuntimeError('the model went away')
        if held is not None:
            try:
                await held.wait()
            except asyncio.CancelledError:
                self.stopped_mid_reply = True
                raise
        yield f'Last: {heard[-1]}'

    def _heard(self, messages: list[ModelMessage], info: AgentInfo) -> list[str]:
        """What the member typed, in order. Keeps what the request handed the model."""
        self.sent.append((info.instructions, list(messages)))
        self.offered.append({tool.name for tool in info.function_tools})
        return [
            said
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            # Only what the member typed. Marcel's own memory excerpt also arrives as user text, marked <system>.
            if type(part) is UserPromptPart and (said := _said(part)) is not None and not said.startswith('<system>')
        ]


def _said(part: UserPromptPart) -> str | None:
    """What the member sent in one message: their words, then each photo or file they sent with it by its media type,
    as `What is this? [image/jpeg]` (MAR-242). None when it holds neither."""
    if isinstance(part.content, str):
        return part.content
    pieces = [
        item if isinstance(item, str) else f'[{item.media_type}]'
        for item in part.content
        if isinstance(item, str | BinaryContent)
    ]
    return ' '.join(pieces) if pieces else None


MAIN_MODEL = 'scripted-main'
SIDE_CHAT_MODEL = 'scripted-side-chat'
JOB_MODEL = 'scripted-job'
"""The names the stand-in model answers under, in the main conversation, in side chats and in jobs."""

ADDRESS = 'https://marcel.test'
"""Where phones reach this Marcel, as the owner would set it."""

SEEN_WITHIN = 3600
"""A reply the test does not say was shown is announced after this many seconds of the server's own clock.

More than a test ever takes, so how slow the machine is between a reply's end and the app's word decides nothing
(MAR-301). `AppDriver.wait_for` moves the server's clock on by it once the reply has ended and nothing else moves:
everything the test says about the reply has been said by then."""


ISLAND_MOMENT = 300
"""Seconds of the server's own clock a turn runs before the island shows Marcel working (MAR-372). More than a reply
takes on the slowest machine, so how slow it is decides nothing; less than a turn's time limit, so a test that moves
the clock past it with `let_the_server_wait` does not end the turn as well."""


class StandInApple:
    """Apple's push service: keeps what it was asked to show, and answers that addresses it was told of are gone.
    For the sender's own behaviour, see `AppleOverHttp`."""

    def __init__(self) -> None:
        self.sent: list[tuple[PushAddress, str, str]] = []
        # What the Dynamic Island was told (MAR-372): the token and the push's `aps`, in order, and which were urgent.
        self.island: list[tuple[str, dict[str, Any]]] = []
        self.urgent: list[bool] = []
        self.gone: set[str] = set()

    async def send(self, to: PushAddress, *, title: str, body: str) -> Outcome:
        self.sent.append((to, title, body))
        return Outcome.GONE if to.address in self.gone else Outcome.SENT

    async def send_island(self, token: str, *, sandbox: bool, aps: dict[str, Any], urgent: bool) -> Outcome:
        self.island.append((token, aps))
        self.urgent.append(urgent)
        return Outcome.GONE if token in self.gone else Outcome.SENT


class SecondsClock:
    """Seconds since 1970, as the island goes by them (MAR-372). A test can let time pass."""

    def __init__(self) -> None:
        self.now = 1_798_000_000.0

    def __call__(self) -> float:
        return self.now

    def passes(self, seconds: float) -> None:
        self.now += seconds


class Clock:
    """The time, as the backend sees it. A test can let time pass."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def passes(self, **how_long: float) -> None:
        self.now += timedelta(**how_long)


PATIENCE = 120
"""How many seconds a request, or a wait for a turn's end, may take before the test fails instead of hanging.

Only a guard against a mistake that keeps a reply going for ever, never what a test decides on: a very busy
machine can take many seconds over a request that a quiet one answers at once (MAR-196). Five seconds was
too few: with the agent's tests running side by side on a loaded machine, ordinary requests ran out of it."""


@dataclass
class Patience:
    """How long a request may stay unanswered before it fails, see `impatient`."""

    seconds: float = PATIENCE


@dataclass
class AppDriver:
    client: TestClient
    agent: MarcelAgent
    conversations: MemberConversations
    model: ScriptedModel
    family: FamilyFile
    clock: Clock
    # What Marcel has really done with its tools that need the member's say-so.
    outbox: list[str]
    # What marcel-agent signs its proofs to connection services with.
    proofs: Proofs
    # Apple's push service, standing in: what it was asked to show on which phone.
    apple: 'StandInApple'
    # The app as create_app made it, before the test's own wrapping.
    server: FastAPI
    # Marcel in the Dynamic Island (MAR-372), and the clock its eight hours go by.
    island: Island
    island_clock: SecondsClock
    # The members' jobs (JOB-1), on the test's clock.
    jobs: Jobs
    patience: Patience
    # How long the server waits for the app's word that a reply was shown (`SEEN_WITHIN`).
    seen_within: float = SEEN_WITHIN

    @property
    def pushed(self) -> list[tuple[PushAddress, str, str]]:
        return self.apple.sent

    def settle(self) -> None:
        """Wait until everything the server is doing now is done, or waits for something that has not happened.
        Counted in turns of its event loop, not in seconds, so a busy machine changes how long, not the result.
        What waits on the loop's clock is not due by this: `let_the_server_wait` makes it so."""
        portal = self.client.portal
        assert portal is not None
        portal.call(nothing_else_moves)

    def run_due_jobs(self) -> None:
        """What the server does every minute: run the jobs whose time has come, and wait for them."""
        portal = self.client.portal
        assert portal is not None
        portal.call(self.server.state.jobs.run_due)

    def look_at_the_tasks(self) -> None:
        """What the server does every five minutes: read how the connection services' background tasks went."""
        portal = self.client.portal
        assert portal is not None
        portal.call(self.server.state.tasks.look)

    def look_at_the_cut_offs(self) -> None:
        """What the server does every minute: tell what could not be told yet of turns a restart cut off."""
        portal = self.client.portal
        assert portal is not None
        portal.call(_within, self.server.state.cut_off.look, self.patience.seconds)

    def apple_forgets(self, address: str) -> None:
        """Apple no longer knows this phone's address, as when the app was deleted."""
        self.apple.gone.add(address)

    def add_member(self, name: str) -> str:
        """What the owner does: add someone to the family. Returns the pairing link the command shows."""
        code = self.family.add(name=name)
        return pairing_link(ADDRESS, code)

    def pair(self, link: str) -> str:
        """What a new phone does with the link. Returns its app token."""
        response = self.try_to_pair(link)
        assert response.status_code == 200, response.text
        return response.json()['token']

    def tap(self, link: str) -> Response:
        """Open the pairing link in a browser. What follows the # stays in the browser, as on a real phone."""
        return self.client.get(link.partition('#')[0].removeprefix(ADDRESS))

    def try_to_pair(self, link: str) -> Response:
        address, _, code = link.partition('/pair#')
        assert address == ADDRESS, link
        return self.client.post('/pair', json={'code': code})

    def ask_marcel_to_send_a_mail(self, member: str) -> str:
        """Have Marcel want to send a mail, which it may not do unasked. Says the question was shown, as the
        app does. Returns what the app is handed to answer with: the id of the question."""
        with self.agent.override(model=TestModel(call_tools=['send_mail'])):
            response = self.post_turn('Mail the plumber', token=f'{member}-app-token')
        self.saw(member, response.text)
        outcome = events_in(response.text)[-1]['outcome']
        assert outcome['type'] == 'interrupt', outcome
        [question] = outcome['interrupts']
        assert question['message'].startswith('Approve send_mail('), question
        return question['id']

    def ask_marcel_to_book_the_plumber(self, member: str) -> dict[str, Any]:
        """Have Marcel want to use a tool that declared its own question and button, as a kit
        service's writing tool does. Returns the question exactly as the app receives it."""
        with self.agent.override(model=TestModel(call_tools=['book_plumber'])):
            response = self.post_turn('Book the plumber', token=f'{member}-app-token')
        outcome = events_in(response.text)[-1]['outcome']
        assert outcome['type'] == 'interrupt', outcome
        [question] = outcome['interrupts']
        return question

    def answer(self, member: str, question: str, *, approve: bool, tool: str = 'send_mail') -> dict[str, Any]:
        """Send the member's yes or no to a question and say the reply was shown, as the app does. Returns the
        last event of the reply."""
        body = turn_body('')
        body['messages'] = []
        body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': approve}}]
        headers = {'Authorization': f'Bearer {member}-app-token'}
        with self.agent.override(model=TestModel(call_tools=[tool])):
            response = self.client.post('/agent', json=body, headers=headers)
        assert response.status_code == 200, response.text
        self.saw(member, response.text)
        return events_in(response.text)[-1]

    def say_with(self, app_token: str, text: str) -> str:
        """Send one message from a phone holding this app token and return Marcel's full reply. Says the reply was
        shown, as the app does when it shows a reply's end."""
        response = self.post_turn(text, token=app_token)
        assert response.status_code == 200, response.text
        self.saw_with(app_token, response.text)
        return reply_text(response.text)

    def say(self, member: str, text: str) -> str:
        """Send one message as a family member and return Marcel's full reply, shown, as `say_with` does."""
        return self.say_with(f'{member}-app-token', text)

    def saw(self, member: str, event_stream: str) -> None:
        """Say, as the member's app does, that the reply in this event stream was shown to its end (PUSH-3)."""
        self.saw_with(f'{member}-app-token', event_stream)

    def saw_with(self, app_token: str, event_stream: str) -> None:
        [run_id] = [event['runId'] for event in events_in(event_stream) if event['type'] == 'RUN_STARTED']
        response = self.client.post(
            '/agent/seen', json={'runId': run_id}, headers={'Authorization': f'Bearer {app_token}'}
        )
        assert response.status_code == 204, response.text

    def post_turn(self, text: str, *, token: str | None, thread: str = 'from-the-app') -> Response:
        headers = {} if token is None else {'Authorization': f'Bearer {token}'}
        body = turn_body(text, thread=thread)
        return self.client.post('/agent', json=body, headers=headers)

    def say_and_lose_the_connection(
        self,
        member: str,
        text: str,
        *,
        marcel_finishes: bool = True,
        token: str | None = None,
        language: str | None = None,
    ) -> str:
        """Send a message and hang up as soon as Marcel's first words arrive. Returns those words.

        Marcel is kept mid-sentence until the connection is gone, so the cut is always mid-reply.
        With `marcel_finishes=False` it stays mid-sentence until `let_marcel_finish()`. `language`: the phone's, sent
        as `Accept-Language`.
        """
        self.model.hold()
        headers = {'Authorization': f'Bearer {token or f"{member}-app-token"}'}
        if language is not None:
            headers['Accept-Language'] = language
        arrived = ''
        with self.client.stream('POST', '/agent', json=turn_body(text), headers=headers) as response:
            assert response.status_code == 200, response.read()
            for piece in response.iter_text():
                arrived += piece
                if 'TEXT_MESSAGE_CONTENT' in arrived:
                    break
        if marcel_finishes:
            self.let_marcel_finish()
        return reply_text(arrived)

    def let_marcel_finish(self) -> None:
        # Marcel waits inside the app's own event loop, so that is where it has to be told.
        portal = self.client.portal
        assert portal is not None
        portal.call(self.model.release)

    def let_the_server_wait(self, seconds: float) -> None:
        """Let the server's own waits (time limits, pauses) be this much further on, at once. How long the test
        itself has taken then decides nothing. `clock` is something else: the date and time Marcel goes by."""
        portal = self.client.portal
        assert portal is not None
        portal.call(move_the_loops_clock, seconds)

    def wait_for_the_reply(self, member: str) -> None:
        """Wait, as a phone in a pocket does, until Marcel's latest reply has ended, without asking for it."""
        portal = self.client.portal
        assert portal is not None
        self.wait_for(self.server.state.turns.latest(member))

    def wait_for(self, turn: Turn) -> None:
        """Wait until this turn has ended and what its end set off is done. A reply the test has not said was shown
        is then announced (`SEEN_WITHIN`). A turn that would never end fails the test after the patience
        (`PATIENCE`) rather than hold it up."""
        portal = self.client.portal
        assert portal is not None
        portal.call(_until_told, turn, self.seen_within, self.patience.seconds)

    def catch_up(self, member: str, *, token: str | None = None) -> str:
        """Ask, as the app does after reconnecting, for Marcel's latest reply. Waits until it is complete, and says it
        was shown."""
        response = self.get_turn(token=token or f'{member}-app-token')
        assert response.status_code == 200, response.text
        self.saw_with(token or f'{member}-app-token', response.text)
        return reply_text(response.text)

    def get_turn(self, *, token: str | None) -> Response:
        headers = {} if token is None else {'Authorization': f'Bearer {token}'}
        return self.client.get('/agent', headers=headers)

    def start_side_chat(self, member: str) -> str:
        """Open a new side chat, as the app does behind the swipe. Returns its id."""
        response = self.client.post('/side-chats', headers={'Authorization': f'Bearer {member}-app-token'})
        assert response.status_code == 201, response.text
        return response.json()['id']

    def say_on_the_side(self, member: str, side_chat: str, text: str) -> str:
        """Send one message in a side chat and return the full reply."""
        response = self.post_side_turn(side_chat, text, token=f'{member}-app-token')
        assert response.status_code == 200, response.text
        return reply_text(response.text)

    def post_side_turn(self, side_chat: str, text: str, *, token: str | None) -> Response:
        headers = {} if token is None else {'Authorization': f'Bearer {token}'}
        return self.client.post(f'/side-chats/{side_chat}/agent', json=turn_body(text), headers=headers)

    def send_to_the_conversation(self, member: str, side_chat: str, text: str) -> Response:
        """Press "Send this to the conversation" under an answer in a side chat."""
        headers = {'Authorization': f'Bearer {member}-app-token'}
        return self.client.post(f'/side-chats/{side_chat}/to-conversation', json={'text': text}, headers=headers)


def move_the_loops_clock(seconds: float) -> None:
    """Every timer of an event loop goes by the loop's `time`, so moving that on makes them due. Also for a test that
    runs its own event loop."""
    loop = asyncio.get_running_loop()
    so_far = loop.time
    loop.time = lambda: so_far() + seconds


async def _within(wait: Callable[[], Awaitable[None]], seconds: float) -> None:
    await asyncio.wait_for(wait(), seconds)


async def _until_told(turn: Turn, seen_within: float, patience: float) -> None:
    """The turn's end, and what it set off. When its end then only waits for the app's word that it was shown,
    the server's clock is moved past that wait, so a reply nobody said was shown is announced now (MAR-301)."""
    ending = asyncio.ensure_future(turn.ended())
    async with asyncio.timeout(patience):
        async for _ in turn.follow():
            pass
    await nothing_else_moves()
    if not ending.done():
        move_the_loops_clock(seen_within)
    await asyncio.wait_for(ending, patience)


async def nothing_else_moves() -> None:
    """Returns once everything else in the server waits for the caller, however slow the machine is (TEST-1).

    Counted in turns of the event loop, not in seconds. A busy machine makes each one longer, not more of them.
    Only work in a worker thread (the conversation store's) takes a number of turns that depends on the
    machine, so while there is any the count starts again.
    """
    threads = anyio.to_thread.current_default_thread_limiter()
    quiet_turns = 0
    while quiet_turns < 1000:
        await asyncio.sleep(0)
        quiet_turns = 0 if threads.borrowed_tokens else quiet_turns + 1


def turn_body(text: str, *, thread: str = 'from-the-app') -> dict[str, object]:
    """The request the app sends for one message. Like the real app, every message and turn gets a fresh id."""
    return {
        'threadId': thread,
        'runId': str(uuid.uuid4()),
        'state': None,
        'messages': [{'id': str(uuid.uuid4()), 'role': 'user', 'content': text}],
        'tools': [],
        'context': [],
        'forwardedProps': None,
    }


def members_folder() -> Path:
    """Where a Marcel keeps its members' folders: a new place each. A test of a restart replaces this, so the
    second Marcel finds what the first one left. In a data folder of its own, where the family's jobs go (JOB-6)."""
    folder = Path(tempfile.mkdtemp()) / 'members'
    folder.mkdir()
    return folder


CUT_OFF_SHOWN_WITHIN = 0.0
"""Seconds an open app has to show the line of a turn a restart cut off, before the phone is told. A test of that wait
replaces this."""


type _Connections = (
    Sequence[AbstractCapability[MemberDeps]] | Callable[[InMemorySpendStore], Sequence[AbstractCapability[MemberDeps]]]
)


@contextmanager
def start_marcel(
    settings: Settings | None = None,
    *,
    kit: Callable[[Proofs], KitService] | None = None,
    run_jobs_every: float | None = None,
    window: int | None = None,
    connections: _Connections = (),
    seen_within: float = SEEN_WITHIN,
) -> Generator[AppDriver]:
    """`kit`: makes the family's connection service the app's connection screens are relayed to,
    given the proofs marcel-agent signs with. Left out, the family has none.
    `run_jobs_every`: seconds between the server's own runs of due jobs. Left out, a test runs them
    itself with `run_due_jobs`. `window`: the stand-in model's window in tokens, as a real model's is
    known; left out, none is known. `connections`: capabilities handed to the agent, as main.py does,
    or what makes them, given where the members' spending is counted.
    `seen_within`: seconds the server waits for the app's word that a reply was shown (`SEEN_WITHIN`)."""
    settings = settings or Settings()
    outbox: list[str] = []
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain(requires_approval=True)
    def send_mail(to: str) -> str:
        """Send a mail. The one thing this Marcel can do that changes something outside."""
        outbox.append(to)
        return 'sent'

    @tools.tool
    def book_plumber(ctx: RunContext[MemberDeps], day: str) -> str:
        """Book the plumber. Asks first in its own words, as a kit service's writing tool does."""
        if not ctx.tool_call_approved:
            raise ApprovalRequired(metadata={'question': f'Book the plumber for {day}?', 'button': 'Book'})
        outbox.append(f'plumber on {day}')
        return 'booked'

    clock = Clock()
    # The members' folders: their jobs, and each one's own conversation (DATA-2).
    members = members_folder()
    jobs = Jobs(members, settings.timezone, now=clock)
    conversations = MemberConversations(members, two_copies=writes_its_own(settings.model))
    spending = InMemorySpendStore()
    agent = build_agent(
        settings,
        memory_store=InMemoryMemoryStore(),
        toolsets=[tools],
        connections=connections(spending) if callable(connections) else connections,
        kept=Kept(jobs=jobs, conversations=conversations, spending=spending),
    )
    model = ScriptedModel()
    # The agent's own model, not an override: an override would also replace the model a side
    # chat is given, and a test could not tell which one answered.
    profile: ModelProfile | None = None if window is None else {'context_window': window}
    agent.model = FunctionModel(model.answer, stream_function=model.reply, model_name=MAIN_MODEL, profile=profile)
    family = FamilyFile(family_file(FAMILY), clock=clock)
    proofs = Proofs.in_folder(Path(tempfile.mkdtemp()))
    side_chat_model = FunctionModel(model.answer, stream_function=model.reply, model_name=SIDE_CHAT_MODEL)
    job_model = FunctionModel(model.answer, stream_function=model.reply, model_name=JOB_MODEL)
    apple = StandInApple()
    island_clock = SecondsClock()
    island = Island(
        IslandTokens(Path(tempfile.mkdtemp()) / 'island.json'), apple, clock=island_clock, moment=ISLAND_MOMENT
    )
    app = create_app(
        answering=Answering(
            agent,
            settings.max_seconds_per_turn,
            side_chat_model=side_chat_model,
            job_model=job_model,
            jobs=jobs,
            run_jobs_every=run_jobs_every,
            seen_within=seen_within,
            # A test looks at the connection services' tasks itself, with `look_at_the_tasks`.
            tasks_told=Path(tempfile.mkdtemp()) / 'tasks-told.json',
            look_at_tasks_every=None,
            get_the_app=settings.get_the_app,
            cut_off_shown_within=CUT_OFF_SHOWN_WITHIN,
            # A test looks itself, with `look_at_the_cut_offs`.
            look_at_cut_offs_every=None,
            island=island,
        ),
        family=family,
        proofs=proofs,
        conversations=conversations,
        push=Push(PushAddresses(Path(tempfile.mkdtemp()) / 'push.json'), apple),
        services=[] if kit is None else [kit(proofs)],
    )
    app.state.tasks.clock = clock
    # Entering the client keeps one event loop for the whole test, as the real server has, so a
    # turn that outlives its request is still there for the next request. It also starts and
    # stops the app the way the server does.
    patience = Patience()
    with TestClient(impatient(app, patience)) as client:
        yield AppDriver(
            client=client,
            agent=agent,
            conversations=conversations,
            model=model,
            family=family,
            clock=clock,
            outbox=outbox,
            proofs=proofs,
            apple=apple,
            server=app,
            island=island,
            island_clock=island_clock,
            jobs=jobs,
            patience=patience,
            seen_within=seen_within,
        )


def family_file(members: tuple[Member, ...]) -> Path:
    """A family file as the backend keeps it, holding these members."""
    path = Path(tempfile.mkdtemp()) / 'family.json'
    records = [
        {
            **asdict(member),
            'daily_budget_usd': None if member.daily_budget_usd is None else str(member.daily_budget_usd),
        }
        for member in members
    ]
    path.write_text(json.dumps(records))
    return path


type _Message = MutableMapping[str, object]
type _App = Callable[
    [_Message, Callable[[], Awaitable[_Message]], Callable[[_Message], Awaitable[None]]], Awaitable[None]
]


def impatient(app: FastAPI, patience: Patience | None = None) -> _App:
    """The app, except that a request still unanswered when its patience is over (`PATIENCE`) fails.

    A mistake in the code that keeps a turn going shows up as a reply that never ends. Without
    this, such a mistake would hang the test run instead of failing a test.
    """

    patience = patience or Patience()

    async def within_patience(
        scope: _Message, receive: Callable[[], Awaitable[_Message]], send: Callable[[_Message], Awaitable[None]]
    ) -> None:
        if scope['type'] != 'http':
            await app(scope, receive, send)
            return
        async with asyncio.timeout(patience.seconds):
            await app(scope, receive, send)

    return within_patience


def events_in(event_stream: str) -> list[dict[str, Any]]:
    """The AG-UI events of a reply, in the order they were sent."""
    return [json.loads(line.removeprefix('data: ')) for line in event_stream.splitlines() if line.startswith('data: ')]


def reply_text(event_stream: str) -> str:
    """Join the text pieces of an AG-UI event stream into the reply the member reads."""
    return ''.join(event['delta'] for event in events_in(event_stream) if event['type'] == 'TEXT_MESSAGE_CONTENT')
