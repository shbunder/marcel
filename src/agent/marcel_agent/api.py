"""What the app talks to."""

import asyncio
import json
from collections.abc import AsyncGenerator, Callable, Coroutine, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Annotated, Any, NotRequired, TypedDict

from ag_ui.core import AssistantMessage, RunAgentInput, TextInputContent, ToolMessage, UserMessage
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, StringConstraints
from pydantic_ai import CancellationToken, UsageLimits
from pydantic_ai.conversation_store import ConversationEntry, ConversationRecord, ConversationStore
from pydantic_ai.exceptions import RunCancelled
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.models import Model
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from marcel_agent import attachments, history, pairing_page
from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.at_the_limit import WorkClock
from marcel_agent.backup_watch import BackupWatch, watching
from marcel_agent.connections import (
    NO_SUCH_CONNECTION,
    NO_SUCH_ENTRY,
    KitService,
    Relayed,
    a_connection_id,
    a_list_and_entry,
    asked_card,
    says_not_known,
)
from marcel_agent.conversations import MemberConversations
from marcel_agent.conversations import page_of as conversations_page
from marcel_agent.cut_off import LOOK_EVERY as CUT_OFFS_EVERY
from marcel_agent.cut_off import SHOWN_WITHIN, CutOffTurns
from marcel_agent.cut_off import Said as Typed
from marcel_agent.errors import PlainAdapter, TookTooLongError, questions_answered, questions_said_yes
from marcel_agent.family import FamilyFile, Member, hash_token
from marcel_agent.files import folder_of
from marcel_agent.introduction import introduce, words
from marcel_agent.island import Doing, Island, Tokens, doing_after
from marcel_agent.job_runs import JobRuns, owes_an_answer, running_every
from marcel_agent.jobs import Jobs, Outcome, UnreadableJobsError
from marcel_agent.live import Live
from marcel_agent.proofs import Proofs
from marcel_agent.push import ANSWERED, GO_ON, Push, PushAddress, PushAddresses
from marcel_agent.questions import Card, asked_in
from marcel_agent.sent_before import CannotKeepError, SentBefore
from marcel_agent.side_chats import LONGEST_NOTE, SideChats, WaitingForAnAnswerError
from marcel_agent.stopped import keep_what_was_written
from marcel_agent.task_watch import LOOK_EVERY, TaskWatch
from marcel_agent.turns import SEEN_WITHIN, Turn, Turns, Unheard, cannot_be_stopped
from marcel_agent.view_changes import Change
from marcel_agent.words import Language, Said, language_of

LARGEST_BODY = 40 * 1024 * 1024
"""The most bytes one request may bring (MAR-203): the words, and the photos and files a message may carry (MAR-242),
which come written as text, a third larger than they are. Together about 37 MB. Each has its own limit as well:
`attachments.LARGEST_WORDS` for the words (MAR-343), `attachments.LARGEST_FILE` for each file."""

_bearer = HTTPBearer(auto_error=False)
_Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def _language(request: Request) -> Language:
    """The language the app or browser asked for (MAR-250): what the member reads is in it."""
    # Header names are the same in any case (RFC 9110), so a planted change of case changes nothing.
    return language_of(request.headers.get('accept-language'))  # pragma: no mutate


_InTheirLanguage = Annotated[Language, Depends(_language)]


async def _in_their_language(request: Request, error: Exception) -> Response:
    """A refusal whose sentence is given in both languages is sent in the one the request asked for. Otherwise as
    FastAPI's own answer to a refusal: the sentence as `detail`, with the refusal's headers (a 405 says `Allow`)."""
    assert isinstance(error, StarletteHTTPException)
    detail = error.detail.in_(_language(request)) if isinstance(error.detail, Said) else error.detail
    return JSONResponse({'detail': detail}, status_code=error.status_code, headers=error.headers)


class _PairingRequest(BaseModel):
    # Anyone on the internet can send this. A real code is 43 characters.
    code: str = Field(max_length=200)


class _AssistantShown(TypedDict):
    name: str
    tone: str
    # The app's code for the avatar; None until the member has picked one.
    avatar: str | None


class _AssistantChange(BaseModel):
    """What the member changes about their assistant. What is left out stays as it was."""

    name: str | None = None
    tone: str | None = None
    avatar: str | None = None


class _Latest(TypedDict):
    # The number of the newest change to the conversation the app is shown, and the entry it put in (MAR-161).
    # Number 0 and no entry when there has been no change yet.
    number: int
    entry: str | None


class _ConversationSoFar(history.SoFar):
    # The member's own assistant as it is now, which the app shows wherever it speaks of it.
    assistant: _AssistantShown
    # The cards of Marcel's questions among these messages, each with what was answered (MAR-10).
    questions: list[Card]
    # Where the next older part begins (its `before`), or None when this is the very first message (MAR-107).
    older: str | None
    # The newest page says it (MAR-161); the older pages leave it out.
    latest: NotRequired[_Latest]


def _assistant(member: Member) -> _AssistantShown:
    assistant = member.assistant
    return {'name': assistant.name, 'tone': assistant.tone, 'avatar': assistant.avatar}


@dataclass(frozen=True)
class Answering:
    """What answers the member: the one agent, how long a turn may take, the models side chats and jobs use,
    and what the server does on its own while it runs.

    `side_chat_model` and `job_model`: None is the agent's own model. `jobs`: the members' jobs (JOB-1), run every
    `run_jobs_every` seconds while the server runs; None: not on their own. `backups`: looks at the
    nightly backups from the start and every hour after, and tells the owner of one that stopped
    (OPS-8); None: nobody looks. `tasks_told`: the file that keeps what the owner was told of the connection
    services' background tasks (KIT-13b), looked at from the start and every `look_at_tasks_every` seconds
    after; None: not on its own.
    """

    agent: MarcelAgent
    max_seconds_per_turn: float
    side_chat_model: Model | str | None = None
    job_model: Model | str | None = field(default=None, kw_only=True)
    jobs: Jobs = field(kw_only=True)
    run_jobs_every: float | None = 60.0
    backups: BackupWatch | None = field(default=None, kw_only=True)
    tasks_told: Path = field(kw_only=True)
    look_at_tasks_every: float | None = field(default=LOOK_EVERY, kw_only=True)
    # How long after a reply's end the app has to say it showed it, before the phone is told (PUSH-3).
    seen_within: float = field(default=SEEN_WITHIN, kw_only=True)
    # The one line the pairing page shows on how to get the app (MARCEL_GET_THE_APP). Empty: no line.
    get_the_app: str = field(default='', kw_only=True)
    # How long after a restart the app has to load the line about a turn that was cut off, before the phone is
    # told, and how often what could not be told is tried again; None: not on its own (BE-7).
    cut_off_shown_within: float = field(default=SHOWN_WITHIN, kw_only=True)
    look_at_cut_offs_every: float | None = field(default=CUT_OFFS_EVERY, kw_only=True)
    # Says in the Dynamic Island and on the lock screen what Marcel does (MAR-372). None: no island, and a phone's
    # tokens are refused.
    island: Island | None = field(default=None, kw_only=True)


def create_app(
    *,
    answering: Answering,
    family: FamilyFile,
    proofs: Proofs,
    conversations: MemberConversations,
    push: Push,
    services: Sequence[KitService] = (),
) -> FastAPI:
    """`services`: the family's connection service built with the kit, if it has one. Its tools are read once
    when the server starts, before the first request is answered. The app's connection screens are relayed to it.

    `push`: tells a member's phone when a reply ends with no app following it (PUSH-1). Without Apple's
    key it keeps the phones' addresses and sends nothing."""
    main_turns = Turns(seen_within=answering.seen_within)
    runs = JobRuns(
        jobs=answering.jobs,
        agent=answering.agent,
        family=family,
        conversations=conversations,
        turns=main_turns,
        push=push,
        max_seconds=answering.max_seconds_per_turn,
        model=answering.job_model,
    )
    tasks = TaskWatch(
        services=services,
        told=answering.tasks_told,
        family=family,
        conversations=conversations,
        turns=main_turns,
        push=push,
    )

    cut_off = CutOffTurns(
        conversations=conversations,
        family=family,
        turns=main_turns,
        # One turn at a time per side chat, by side chat id.
        side_turns=Turns(),
        push=push,
        zone=answering.jobs.zone,
        shown_within=answering.cut_off_shown_within,
    )

    # The phones' open connections (MAR-164). Ended when the server stops, so the stop does not wait for them.
    live = Live(conversations, family)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        for service in services:
            await service.refresh()
        await cut_off.start()

        async def turns_kept() -> None:
            await asyncio.gather(main_turns.all_recorded(), cut_off.side_turns.all_recorded())

        with live.closed_at_the_stop_signal(after=turns_kept):
            async with (
                running_every(runs, answering.run_jobs_every),
                watching(answering.backups),
                watching(tasks, answering.look_at_tasks_every, at="the connection services' tasks"),
                watching(cut_off, answering.look_at_cut_offs_every, at='the turns that were cut off'),
            ):
                yield
        live.close()

    # No generated API pages: this address is reachable from the internet through the tunnel.
    app = FastAPI(openapi_url=None, lifespan=lifespan, max_body_size=LARGEST_BODY)
    app.add_exception_handler(StarletteHTTPException, _in_their_language)
    app.add_middleware(_SignInBeforeBody, family=family)
    app.include_router(_without_a_token(family, proofs, answering.get_the_app))
    app.include_router(_own_assistant(family))
    app.include_router(_introduction(family, conversations, main_turns, services[0] if services else None))
    # Reachable from outside, so a test can wait for a turn the app no longer follows, run due jobs, or
    # look at the connection services' tasks.
    app.state.turns = main_turns
    app.state.jobs = runs
    app.state.tasks = tasks
    app.state.live = live
    app.state.cut_off = cut_off
    app.include_router(_conversation(answering, family, conversations, main_turns, cut_off, services))
    app.include_router(_stopping(family, main_turns))
    app.include_router(_this_phone(family, cut_off.push.addresses, answering.island))
    if answering.island is not None:
        app.include_router(_island(family, answering.island))
    app.include_router(_changes_stream(family, live))
    side = _SideChatDoor(family, conversations, cut_off)
    app.include_router(_side_chats(conversations, side))
    app.include_router(_side_chat_turns(answering, conversations, side, main_turns))
    app.include_router(_connection_screens(family, services[0] if services else None))
    app.include_router(_inbox(family, conversations))
    return app


_NO_SERVICE = Said(
    'This family has no connection service set up, so there is nothing to sign in to or switch off.',
    'Dit gezin heeft geen verbindingsdienst, dus er is niets om je bij aan te melden of uit te zetten.',
)


def _member_for(family: FamilyFile, credentials: HTTPAuthorizationCredentials | None) -> Member:
    member = family.authenticate(credentials.credentials) if credentials else None
    if member is None:
        raise HTTPException(status_code=401, detail='unknown or missing app token')
    return member


_NO_TOKEN_NEEDED = frozenset({'/pair', '/health', '/.well-known/jwks.json'})
"""The addresses of `_without_a_token`."""


class _SignInBeforeBody:
    """Refuses a request that brings a body and no known app token before any of the body is read (MAR-203).

    FastAPI reads a body before it calls the endpoint, which is where the token is otherwise checked.
    """

    def __init__(self, app: ASGIApp, family: FamilyFile) -> None:
        self._app = app
        self._family = family

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] == 'http' and scope['path'] not in _NO_TOKEN_NEEDED:
            request = Request(scope)
            if _brings_a_body(request):
                try:
                    _member_for(self._family, await _bearer(request))
                except HTTPException as refused:
                    answer = JSONResponse({'detail': refused.detail}, status_code=refused.status_code)
                    await answer(
                        scope,
                        # Equivalent without it: the refusal is sent without reading the body. MAR-312.
                        receive,  # pragma: no mutate
                        send,
                    )
                    return
        await self._app(scope, receive, send)


def _brings_a_body(request: Request) -> bool:
    # Equivalent in capitals: header names are looked up in any letter case. MAR-312.
    chunked = 'transfer-encoding' in request.headers  # pragma: no mutate
    length = request.headers.get(
        # Equivalent in capitals here too. MAR-312.
        'content-length',  # pragma: no mutate
        '0',
    )
    return chunked or length != '0'


@dataclass(frozen=True)
class _Relay:
    """Sends the app's connection screens on to the family's connection service, for the member asking."""

    family: FamilyFile
    service: KitService | None

    async def listed(self, request: Request, credentials: _Credentials) -> Response:
        member = _member_for(self.family, credentials)
        if self.service is None:
            return JSONResponse({'connections': []})
        said = await self.service.screens(
            '/connections', member=member.id, role=member.role, language=_language(request)
        )
        return _sent(said)

    async def change(
        self, connection: str, action: str, request: Request, credentials: _Credentials, *, names_fit: bool = True
    ) -> Response:
        """Send one change on. `names_fit`: whether the list and entry ids in `action` could be the kit's."""
        member = _member_for(self.family, credentials)
        language = _language(request)
        if self.service is None:
            return JSONResponse({'error': _NO_SERVICE.in_(language)}, status_code=404)
        if not a_connection_id(connection):
            return JSONResponse({'error': NO_SUCH_CONNECTION.in_(language)}, status_code=404)
        if not names_fit:
            return JSONResponse({'error': NO_SUCH_ENTRY.in_(language)}, status_code=404)
        body = await request.body()
        path = f'/connections/{connection}/{action}'
        return _sent(await self.service.screens(path, member=member.id, role=member.role, body=body, language=language))


def _sent(relayed: Relayed) -> Response:
    return Response(relayed.content, status_code=relayed.status, media_type='application/json')


def _connection_screens(family: FamilyFile, service: KitService | None) -> APIRouter:
    """The app's connection screens, relayed to the family's connection services for the member.

    Plain web requests, not tools: nothing of them reaches the model, the conversation or memory.
    """
    door = APIRouter()
    relay = _Relay(family, service)

    @door.get('/connections')
    async def connections(request: Request, credentials: _Credentials) -> Response:
        """The member's connections, with the state of each, as the services list them."""
        return await relay.listed(request, credentials)

    @door.post('/connections/{connection}/sign-in')
    async def sign_in(connection: str, request: Request, credentials: _Credentials) -> Response:
        return await relay.change(connection, 'sign-in', request, credentials)

    @door.post('/connections/{connection}/switch-off')
    async def switch_off(connection: str, request: Request, credentials: _Credentials) -> Response:
        return await relay.change(connection, 'switch-off', request, credentials)

    # A connection's lists (KIT-12): the member's own entries, such as calendar links.

    @door.post('/connections/{connection}/lists/{listed}/entries')
    async def add_entry(connection: str, listed: str, request: Request, credentials: _Credentials) -> Response:
        action, fits = f'lists/{listed}/entries', a_list_and_entry(listed)
        return await relay.change(connection, action, request, credentials, names_fit=fits)

    @door.post('/connections/{connection}/lists/{listed}/entries/{entry}/rename')
    async def rename_entry(
        connection: str, listed: str, entry: str, request: Request, credentials: _Credentials
    ) -> Response:
        action, fits = f'lists/{listed}/entries/{entry}/rename', a_list_and_entry(listed, entry)
        return await relay.change(connection, action, request, credentials, names_fit=fits)

    @door.post('/connections/{connection}/lists/{listed}/entries/{entry}/remove')
    async def remove_entry(
        connection: str, listed: str, entry: str, request: Request, credentials: _Credentials
    ) -> Response:
        action, fits = f'lists/{listed}/entries/{entry}/remove', a_list_and_entry(listed, entry)
        return await relay.change(connection, action, request, credentials, names_fit=fits)

    return door


def _stopped_or_took_too_long(
    store: ConversationStore, member_id: str, clock: WorkClock
) -> Callable[[RunCancelled], Coroutine[Any, Any, None]]:
    """What ends a turn of the member's conversation that was cut short: by the member (MAR-259), or by its time limit
    (MAR-226). Either keeps what was done and written so far."""

    async def cut_short(cancelled: RunCancelled) -> None:
        hung = await keep_what_was_written(store, member_id, cancelled, hung=clock.ran_out)
        if clock.ran_out:
            raise TookTooLongError(_took_too_long_and_kept(hung))

    return cut_short


_KEPT_AFTER_TOO_LONG = Said(
    'Marcel took too long to answer and was stopped. What it did and wrote so far is kept.',
    'Marcel deed er te lang over en is gestopt. Wat hij tot nu toe deed en schreef, is bewaard.',
)
_ONE_BROKEN_OFF = Said(
    ' This step did not finish, so it is not known whether they were done: {names}.',
    ' Deze stap is niet afgemaakt, dus het is niet bekend of hij gedaan is: {names}.',
)
_SOME_BROKEN_OFF = Said(
    ' These steps did not finish, so it is not known whether they were done: {names}.',
    ' Deze stappen zijn niet afgemaakt, dus het is niet bekend of ze gedaan zijn: {names}.',
)


def _took_too_long_and_kept(hung: Sequence[ToolCallPart]) -> Said:
    """What the member reads of a turn that ran out of time, with the steps that hung named as not finished."""
    if not hung:
        return _KEPT_AFTER_TOO_LONG
    names = list(dict.fromkeys(step.tool_name.replace('_', ' ') for step in hung))
    broken_off = (_ONE_BROKEN_OFF if len(names) == 1 else _SOME_BROKEN_OFF).format(names=', '.join(names))
    return Said(_KEPT_AFTER_TOO_LONG.en + broken_off.en, _KEPT_AFTER_TOO_LONG.nl + broken_off.nl)


def _took_too_long(_: RunCancelled) -> None:
    """What the app is told when a side chat's turn is ended for running out of time.

    Raising is how the model library is asked to end the reply with an error. Left alone, it
    ends a stopped turn exactly as it ends a finished one, and the app could not tell.
    """
    raise TookTooLongError(_SIDE_CHAT_TOOK_TOO_LONG)


_SIDE_CHAT_TOOK_TOO_LONG = Said(
    'Marcel took too long to answer and was stopped. Its words were not kept, and what it did may have been done.',
    'Marcel deed er te lang over en is gestopt. Zijn woorden zijn niet bewaard, en wat hij deed kan gedaan zijn.',
)


def _without_a_token(family: FamilyFile, proofs: Proofs, get_the_app: str) -> APIRouter:
    """What answers a caller with no app token: the health check, pairing, and the public key."""
    door = APIRouter()

    @door.get('/.well-known/jwks.json')
    async def public_keys() -> dict[str, object]:
        """The key connection services check marcel-agent's proofs with. Public by design."""
        return proofs.public_keys()

    @door.get('/health')
    async def health() -> dict[str, str]:
        return {'status': 'ok'}

    @door.get('/pair')
    async def pairing_link_in_a_browser(language: _InTheirLanguage) -> HTMLResponse:
        """What a member sees who taps the pairing link instead of pasting it in the app, in the browser's language."""
        return HTMLResponse(pairing_page.page(get_the_app, language), headers=pairing_page.HEADERS)

    @door.post('/pair')
    async def pair(request: _PairingRequest) -> dict[str, object]:
        """A new phone hands in its one-time code and gets the app token it will use from then on."""
        paired = family.pair(request.code)
        if paired is None:
            raise HTTPException(status_code=404, detail='unknown, used or expired pairing code')
        member, app_token = paired
        return {
            'token': app_token,
            'member': {'id': member.id, 'name': member.name, 'role': member.role},
            'assistant': _assistant(member),
        }

    return door


def _own_assistant(family: FamilyFile) -> APIRouter:
    """What the member makes their own: their assistant's name, tone and avatar."""
    door = APIRouter()

    @door.patch('/assistant')
    async def change_assistant(change: _AssistantChange, credentials: _Credentials) -> _AssistantShown:
        """Change the member's own assistant. Answers with it as it is now."""
        member = _member_for(family, credentials)
        try:
            changed = family.change_assistant(member.id, name=change.name, tone=change.tone, avatar=change.avatar)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        return _assistant(changed)

    return door


def _introduction(
    family: FamilyFile, conversations: MemberConversations, turns: Turns, service: KitService | None
) -> APIRouter:
    """The first win (MAR-6): the member's assistant introduces itself when they finish "Create your Marcel"."""
    door = APIRouter()

    @door.post('/assistant/introduction', status_code=201)
    async def introduce_yourself(credentials: _Credentials, language: _InTheirLanguage) -> Response:
        """Start the member's conversation with their assistant's introduction, in fixed words, with no model call.
        Answers 201 with the message as `/conversation` shows it from now on, or 204 when the conversation has begun
        already: then nothing is written, so it is written only once."""
        member = _member_for(family, credentials)
        connected = await _connected(service, member)
        if turns.running(member.id):
            return Response(status_code=204)
        # No wait between the check above and being kept busy, so no turn starts in between.
        with turns.kept_busy(member.id):
            entry = await introduce(conversations, member.id, words(member.assistant.name, connected, language))
        if entry is None:
            return Response(status_code=204)
        [shown] = history.for_the_app([entry])['messages']
        return JSONResponse(shown, status_code=201)

    return door


async def _connected(service: KitService | None, member: Member) -> str | None:
    """The name of the first of the member's connections that is on, as the connection service lists it. None when
    there is none, no service, or an answer that cannot be read: the introduction then points to Connections."""
    if service is None:
        return None
    relayed = await service.screens('/connections', member=member.id, role=member.role)
    try:
        listed = json.loads(relayed.content)['connections'] if relayed.status == 200 else []
    except (ValueError, TypeError, KeyError):
        return None
    on = (
        name
        for connection in (listed if isinstance(listed, list) else [])
        if isinstance(connection, dict)
        and connection.get('state') == 'on'
        and isinstance(name := connection.get('name'), str)
        and name
    )
    return next(on, None)


def _deps(
    member: Member, sent_before: SentBefore, conversation_id: str, clock: WorkClock, language: Language
) -> MemberDeps:
    """What a turn of this conversation knows of the member, where it looks whether a yes to a question began, and
    the language the member reads (MAR-250)."""
    return replace(
        MemberDeps.of(member, language=language),
        yes_began=lambda question: sent_before.begun(member.id, conversation_id, {question}),
        clock=clock,
    )


_HAD_BEFORE = Said(
    'Marcel already has this message. Load the conversation to see it, or send it as a new message.',
    'Marcel heeft dit bericht al. Laad het gesprek om het te zien, of stuur het als een nieuw bericht.',
)
_ANSWER_HAD_BEFORE = Said(
    'Marcel already acted on a yes to this, and what it was for may have been done. This answer was not carried out.',
    'Marcel heeft al gedaan wat je hier ja op zei, en dat kan gebeurd zijn. Dit antwoord is niet uitgevoerd.',
)
_NOT_WAITED_FOR = Said(
    'Marcel no longer waits for this answer. Load the conversation to see what was answered.',
    'Marcel wacht niet meer op dit antwoord. Laad het gesprek om te zien wat er geantwoord is.',
)
_CANNOT_KEEP = Said(
    'Marcel cannot keep track of messages right now, so this one was not answered. Try again later.',
    'Marcel kan nu geen berichten bijhouden, dus dit bericht kreeg geen antwoord. Probeer het later opnieuw.',
)


@dataclass(frozen=True)
class _Conversation:
    """Where a turn is asked for: the member's one conversation or one of their side chats."""

    id: str
    member_id: str
    turns: Turns
    sent_before: SentBefore
    # What a new message is refused with while the one before it is being answered.
    still_answering: Said
    # Keeps that a turn runs, so the member is told if a restart cuts it off (BE-7).
    cut_off: CutOffTurns

    @property
    def side_chat(self) -> str | None:
        return None if self.id == self.member_id else self.id

    async def answer(
        self,
        request: Request,
        response: StreamingResponse,
        *,
        when_unheard: Unheard | None = None,
        stop: Callable[[], None] = cannot_be_stopped,
        phone: str | None = None,
        started: Callable[[Turn], None] | None = None,
    ) -> Response:
        """Start the turn that `response` would stream, and listen to it. One that was had before is not started
        again (MAR-110): of the latest turn the reply there already is is given, any other is refused. `stop` ends
        it early (MAR-259). `phone`: the token hash of the phone that asks, which has seen the turn before it.
        `started` is given the turn once it started, and only then."""
        # The adapter has read the request and found it a valid run, so this reads it again as one.
        run = RunAgentInput.model_validate(await request.json())
        new = _new_messages(run)
        new_ids = [message.id for message in new]
        # A yes to a question carries no message: the question's own id stands for it (MAR-200). A yes that was had
        # before is not carried out again, whatever run id the app sends it with. A no carries out nothing, so it is
        # not kept; but a no to a question whose yes already began comes too late, and is refused as a second yes is.
        asked = questions_said_yes(run)
        answers = questions_answered(run)
        ids = {run.run_id, *new_ids, *asked}
        # What says which turn this is. A client may send along an earlier message whose turn failed.
        own = {run.run_id, *new_ids[:1], *asked}
        # Any of them, not only the newest: the library goes back to the first one the conversation holds.
        answered = await self.sent_before.answered(self.member_id, self.id, ids)
        waited_for = await self._waited_for(run)
        # Nothing waits from here to the start below, so two messages cannot both pass these checks.
        latest = self.turns.latest(self.id)
        if latest is not None and not latest.ids.isdisjoint(own):
            return StreamingResponse(latest.follow(), media_type=latest.media_type)
        try:
            if answered or self.sent_before.begun(self.member_id, self.id, {*own, *answers}):
                raise HTTPException(status_code=409, detail=_ANSWER_HAD_BEFORE if answers else _HAD_BEFORE)
            if self.turns.running(self.id):
                raise HTTPException(status_code=409, detail=self.still_answering)
            if not waited_for:
                raise HTTPException(status_code=409, detail=_NOT_WAITED_FOR)
            self._begin(run.run_id, ids, new, yes=bool(asked), language=_language(request))
        except CannotKeepError:
            # Not answered rather than perhaps carried out twice.
            raise HTTPException(status_code=503, detail=_CANNOT_KEEP) from None
        reply = self.cut_off.until_ended(self.member_id, run.run_id, response.body_iterator, side_chat=self.side_chat)
        # The turn runs on the server and this connection only listens to it. If the connection
        # drops, the turn still finishes and is saved, and the app can ask for it again.
        turn = self.turns.start(
            self.id,
            reply,
            media_type=response.media_type,
            run_id=run.run_id,
            when_unheard=when_unheard,
            phone=phone,
        )
        turn.ids |= {*new_ids, *asked}
        turn.stopping = stop
        if started is not None:
            started(turn)
        response.body_iterator = turn.follow()
        return response

    async def _waited_for(self, run: RunAgentInput) -> bool:
        """False for a phone's answer to a question that is no longer open, as when another phone of the member
        answered it first (MAR-162). The model library drops such an answer, and the turn then fails."""
        answers = _phones_answers(run)
        while answers:
            before = self.turns.latest(self.id), self.turns.running(self.id)
            waiting = await self.sent_before.waiting_for(self.member_id, self.id)
            # A turn that began or ended meanwhile may have answered the question: look again.
            if before == (self.turns.latest(self.id), self.turns.running(self.id)):
                return not answers.isdisjoint(waiting)
        return True

    def _begin(self, run_id: str, ids: set[str], new: Sequence[UserMessage], *, yes: bool, language: Language) -> None:
        """Keep that this turn begins. Raises CannotKeepError, and then nothing of it is kept. `yes`: it carries out
        a yes to a question."""
        # The fingerprints last: once they are kept, the same message is refused.
        # What was typed is kept only for a side chat: the conversation's line stands alone.
        said = [] if self.side_chat is None else _typed(new)
        self.cut_off.begin(self.member_id, run_id, side_chat=self.side_chat, said=said, yes=yes, language=language)
        try:
            self.sent_before.begin(self.member_id, self.id, ids)
        except CannotKeepError:
            self.cut_off.ended(self.member_id, run_id, side_chat=self.side_chat)
            raise


async def _take_in(request: Request, conversations: MemberConversations, member: Member, language: Language) -> None:
    """Checks the photos and files the member's message carries, and keeps them in their inbox/ (MAR-242). Raises the
    refusal, said plainly, of one Marcel does not take: then nothing is kept and no turn begins."""
    try:
        taken = attachments.taken_from(await request.body())
    except attachments.RefusedError as refused:
        raise HTTPException(status_code=refused.status, detail=refused.said.in_(language)) from None
    await asyncio.to_thread(attachments.keep, folder_of(conversations.members_dir, member.id), taken)


_NO_SUCH_FILE = Said('There is no such photo or file.', 'Die foto of dat bestand bestaat niet.')


def _inbox(family: FamilyFile, conversations: MemberConversations) -> APIRouter:
    """The photos and files the member sent with their messages, for the app to show them again (MAR-242)."""
    door = APIRouter()

    @door.get(attachments.ADDRESS + '{name}')
    async def sent_file(name: str, credentials: _Credentials) -> Response:
        """One photo or file of the member's own inbox, by the address `GET /conversation` gives it. Another member's
        is not there: the same answer as for none at all."""
        member = _member_for(family, credentials)
        found = attachments.kept(folder_of(conversations.members_dir, member.id), name)
        if found is None:
            raise HTTPException(status_code=404, detail=_NO_SUCH_FILE)
        path, media_type = found
        # Named by its checksum, so it never changes; kept by the phone, and by nobody between.
        return FileResponse(
            path, media_type=media_type, headers={'Cache-Control': 'private, max-age=31536000, immutable'}
        )

    return door


def _new_messages(run: RunAgentInput) -> list[UserMessage]:
    """The member's messages a turn answers, the newest first: those after Marcel's last words. An answer without
    words does not count: the model library passes over it too."""
    new: list[UserMessage] = []
    for message in reversed(run.messages):
        if isinstance(message, AssistantMessage) and (message.content or message.tool_calls):
            break
        if isinstance(message, UserMessage):
            new.append(message)
    return new


def _phones_answers(run: RunAgentInput) -> set[str]:
    """The calls a turn answers for the phone, when that is all it brings: no message and no yes or no."""
    if run.resume or _new_messages(run):
        return set()
    return {message.tool_call_id for message in run.messages if isinstance(message, ToolMessage)}


def _typed(newest_first: Sequence[UserMessage]) -> list[Typed]:
    """The words of these messages, oldest first. One without words is left out."""
    said = [Typed(id=message.id, text=_words_of(message)) for message in reversed(newest_first)]
    return [one for one in said if one.text.strip()]


class _Seen(BaseModel):
    # The id the app gave the turn when it sent the message.
    run_id: str = Field(alias='runId')


class _PushAddressGiven(BaseModel):
    # Apple's device token, as hex. Today's are 64 characters; Apple says they may grow.
    address: Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{32,400}$')]
    # True for an app built from Xcode, which Apple reaches at its test address.
    sandbox: bool


@dataclass(frozen=True)
class _Questions:
    """Marcel's questions in a member's conversation, as the app draws them (MAR-10)."""

    services: Sequence[KitService]
    sent_before: SentBefore

    def on_an_older_page(self, member: Member, entries: Sequence[ConversationEntry]) -> list[Card]:
        """The cards of the questions on a page that is not the newest. Nothing there is still open, or being carried
        out: the member said something after it."""
        return [{**card, 'answer': card.get('answer') or 'no'} for card in self.among(member, entries)]

    def among(self, member: Member, entries: Sequence[ConversationEntry], *, running: bool = False) -> list[Card]:
        """The cards of the questions among these stored messages. `running`: a turn runs now."""

        def said_yes(question: str) -> bool:
            try:
                return self.sent_before.begun(member.id, member.id, {question})
            except CannotKeepError:
                # Shown as open; a yes is refused there all the same.
                return False

        return asked_in(
            [entry.message for entry in entries],
            card_of=lambda call, after_outside: asked_card(self.services, call, after_outside),
            said_yes=said_yes,
            not_known=says_not_known,
            running=running,
        )


@dataclass(frozen=True)
class _Pages:
    """Where the pages of a member's conversation come from, and the questions on them."""

    conversations: MemberConversations
    questions: _Questions


async def _so_far(
    answering: Answering,
    cut_off: CutOffTurns,
    pages: _Pages,
    member: Member,
    *,
    limit: int,
    before: str | None,
) -> _ConversationSoFar:
    """The part of the conversation the app asks for: the newest, or with `before` the part just before it (MAR-107).
    The newest ends with the lines about turns that were cut off, and counts as shown to the member (BE-7)."""
    if before is not None:
        return await _earlier_so_far(pages.conversations, pages.questions, member, limit=limit, before=before)
    # Before the conversation, as with a job's note: a line that moves into it meanwhile is then never in neither.
    waiting = cut_off.waiting(member.id)
    so_far = await _newest_so_far(answering, pages, cut_off.turns, member, limit=limit)
    cut_off.shown(member.id, waiting_too=True)
    return {**so_far, **history.with_waiting_cut_offs(so_far, waiting)}


async def _newest_so_far(
    answering: Answering,
    pages: _Pages,
    turns: Turns,
    member: Member,
    *,
    limit: int,
) -> _ConversationSoFar:
    """The newest part of the conversation, with what is waiting for it and whether Marcel is still answering."""
    conversations = pages.conversations
    # Before the conversation: a job's note that moves into it meanwhile is then in one of the two or in
    # both, never in neither (JOB-2b).
    waiting = _waiting(answering.jobs, member)
    # The newest change is read before the page: what is saved meanwhile is then on the page or after the number,
    # never in neither (MAR-161).
    latest = await asyncio.to_thread(conversations.changes.latest, member.id)
    # Also before it: of a turn that ends meanwhile the app then hears "still answering", never "not there, and not
    # answering", after which it would send the message again (MAR-98).
    running = turns.running(member.id)
    entries, older = await conversations_page(
        conversations.of(member.id), member.id, scope=member.id, limit=limit, before=None
    )
    so_far = history.for_the_app(entries, running=running)
    so_far = history.with_waiting_jobs(so_far, waiting, entries)
    asked = pages.questions.among(member, entries, running=running)
    # Read again on every load, so the app shows a change made by the owner or on another phone.
    return {
        **so_far,
        'older': older,
        'assistant': _assistant(member),
        'questions': asked,
        'latest': _latest_shown(latest),
    }


async def _earlier_so_far(
    conversations: MemberConversations, questions: _Questions, member: Member, *, limit: int, before: str
) -> _ConversationSoFar:
    """The page of messages just before `before`, as `GET /conversation` gives the newest one (MAR-107)."""
    page, older = await conversations_page(
        conversations.of(member.id), member.id, scope=member.id, limit=limit, before=before
    )
    asked = questions.on_an_older_page(member, page)
    return {**history.for_the_app(page), 'older': older, 'assistant': _assistant(member), 'questions': asked}


def _latest_shown(change: Change | None) -> _Latest:
    return {'number': 0, 'entry': None} if change is None else {'number': change.number, 'entry': change.entry}


class _ChangesSince(TypedDict):
    # Whether the app's copy is the server's (MAR-161). When not, `changes` is empty and the app fills its copy again.
    fits: bool
    latest: _Latest
    changes: list[dict[str, object]]


async def _changes_since(
    conversations: MemberConversations, member: Member, *, after: int, after_entry: str | None
) -> _ChangesSince:
    """What came after the number `after` (MAR-161). `fits` is false when the phone's copy is not the server's: it
    then drops the copy and fills it again from the newest page."""
    since = await asyncio.to_thread(conversations.changes.since, member.id, after, after_entry)
    latest = _latest_shown(since.latest)
    if since.changes is None:
        return {'fits': False, 'latest': latest, 'changes': []}
    store = conversations.of(member.id)
    # The conversation is read once, not an entry at a time: a store call per change is slow for a long one. No scope
    # is needed here: a change whose entry is not in this read is read on its own, by id.
    current = {entry.id: entry for entry in await store.load_entries(member.id) or []}
    shown = [await _change_shown(store, change, current) for change in since.changes]
    return {'fits': True, 'latest': latest, 'changes': shown}


async def _change_shown(store: Any, change: Change, current: dict[str, Any]) -> dict[str, object]:
    """One change as the app is given it: an entry that came in with its messages, one that left with the ids of
    the messages it showed. An entry the store no longer holds has no messages to name."""
    entry = current.get(change.entry)
    if entry is None:
        try:
            entry = await store.read_entry(change.entry)
        except KeyError:
            entry = None
    shown = history.for_the_app([] if entry is None else [entry])
    base: dict[str, object] = {'number': change.number, 'op': change.op, 'entry': change.entry}
    if change.op == 'add':
        return {**base, 'messages': shown['messages'], 'times': shown['times']}
    return {**base, 'messages': [message['id'] for message in shown['messages']]}


def _waiting(jobs: Jobs, member: Member) -> list[Outcome]:
    """What the member's jobs did that waits to be added to the conversation. A job file that cannot be read
    leaves the conversation as it is: the job loop logs it."""
    try:
        return jobs.outcomes(member.id)
    except UnreadableJobsError:
        return []


async def _announce(
    push: Push, conversations: MemberConversations, member: Member, shown_on: frozenset[str] = frozenset()
) -> None:
    """A reply that ended while not every phone watched: told on each phone but those it was `shown_on` (MAR-306).
    One that waits for the phone or the member's yes says to open the app (PUSH-2): until then nothing goes on."""
    waits = await owes_an_answer(conversations, member.id)
    await push.answered(member, body=GO_ON if waits else ANSWERED, not_to=shown_on)


def _on_the_island(
    island: Island | None, conversations: MemberConversations, member: Member
) -> Callable[[Turn], None] | None:
    """What shows a turn of the member's conversation on their island: working, then what it waits for (MAR-372)."""
    if island is None:
        return None
    return lambda turn: island.follow(member, turn, lambda: _doing_after(conversations, member))


async def _doing_after(conversations: MemberConversations, member: Member) -> Doing:
    """What Marcel does once the member's turn ended: waits for their answer, or is free (MAR-372)."""
    # The member's main conversation is stored under their id and their scope only. Kept as a second lock. JOB-1.
    main = await conversations.of(member.id).load(member.id, scope=member.id)  # pragma: no mutate
    waiting = None if main is None else main.deferred_tool_requests
    return doing_after(None if waiting is None else [*waiting.approvals, *waiting.calls])


def _phone(credentials: HTTPAuthorizationCredentials | None) -> str:
    """Which phone asks: the hash of its app token, as the family file and the push addresses know it (MAR-306).
    Only after `_member_for` let the request in."""
    assert credentials is not None
    return hash_token(credentials.credentials)


def _conversation(
    answering: Answering,
    family: FamilyFile,
    conversations: MemberConversations,
    turns: Turns,
    cut_off: CutOffTurns,
    services: Sequence[KitService],
) -> APIRouter:
    door = APIRouter()
    sent_before = SentBefore(conversations)
    pages = _Pages(conversations, _Questions(services, sent_before))

    def member_for(credentials: HTTPAuthorizationCredentials | None) -> Member:
        return _member_for(family, credentials)

    @door.post('/agent')
    async def run_agent(request: Request, credentials: _Credentials) -> Response:
        """One turn of the member's conversation, streamed back as AG-UI events."""
        member = member_for(credentials)
        language = _language(request)
        await _take_in(request, conversations, member, language)
        store = conversations.for_the_model(member.id)
        # What the member's stop fires (MAR-259), and the turn's time limit. A turn belongs to the server and
        # outlives the connection, so nothing else ends one that is stuck. And while it runs, the member cannot
        # send another message. Not the library's own time limit: that would hold a helper's task to it (MAR-278).
        stopping = CancellationToken()
        clock = WorkClock(answering.max_seconds_per_turn, stopping.cancel)
        response = await PlainAdapter.where(answering.jobs.zone, language).dispatch_request(
            request,
            agent=answering.agent,
            deps=_deps(member, sent_before, member.id, clock, language),
            # The history lives here, not in the app. One conversation per member, named by the
            # server, so an app can neither read nor fork someone else's.
            conversation_store=store,
            conversation_scope=member.id,
            conversation_id=member.id,
            # The library's default cap counts requests over the whole conversation, which would
            # end an endless conversation after 50. Spending is capped by the agent's budgets instead.
            usage_limits=UsageLimits(request_limit=None),
            cancellation_token=stopping,
            on_cancel=_stopped_or_took_too_long(store, member.id, clock),
        )
        if not isinstance(response, StreamingResponse):
            # The request was refused before a turn began; the answer says why.
            return response
        here = _Conversation(member.id, member.id, turns, sent_before, _STILL_ANSWERING, cut_off)
        # A reply that ends after the app hung up is announced on the phone, and on each other phone of the member
        # that did not show it (PUSH-1, MAR-306).
        return await here.answer(
            request,
            response,
            when_unheard=Unheard(
                lambda shown_on: _announce(cut_off.push, conversations, member, shown_on),
                lambda: family.phones_of(member.id),
            ),
            stop=stopping.cancel,
            phone=_phone(credentials),
            # In the Dynamic Island and on the lock screen: working, then whether it waits for the member (MAR-372).
            started=_on_the_island(answering.island, conversations, member),
        )

    @door.post('/agent/seen', status_code=204)
    async def saw(seen: _Seen, credentials: _Credentials) -> Response:
        """The app has shown the end of the member's turn by this id, so it is not announced (PUSH-3)."""
        turns.seen(member_for(credentials).id, seen.run_id, _phone(credentials))
        return Response(status_code=204)

    @door.put('/push', status_code=204)
    async def give_push_address(
        given: _PushAddressGiven, credentials: _Credentials, language: _InTheirLanguage
    ) -> Response:
        """Where Apple reaches this phone of the member, kept with the phone it came from (MAR-306) and its language,
        which the notifications are in (MAR-250)."""
        member = member_for(credentials)
        to = PushAddress(given.address, sandbox=given.sandbox, language=language)
        cut_off.push.addresses.keep(member.id, to, token_sha256=_phone(credentials))
        return Response(status_code=204)

    @door.get('/agent')
    async def latest_turn(credentials: _Credentials) -> Response:
        """The member's latest turn again, from its first event to its last.

        For an app that lost its connection. If Marcel is still answering, the rest follows as it comes.
        """
        turn = turns.latest(member_for(credentials).id)
        if turn is None:
            return Response(status_code=204)
        return StreamingResponse(turn.follow(), media_type=turn.media_type)

    @door.get('/conversation')
    async def conversation_so_far(
        credentials: _Credentials,
        response: Response,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        before: Annotated[str | None, Query(max_length=64)] = None,
        after: Annotated[int | None, Query(ge=0)] = None,
        after_entry: Annotated[str | None, Query(max_length=64)] = None,
    ) -> _ConversationSoFar | _ChangesSince:
        """The newest part of the member's conversation, for an app that is starting or has been away.

        Nothing is asked of the model. `limit` counts stored messages, newest last. With `before` (an `older` of an
        earlier answer), the part just before it, so the app can scroll back to the very first message (MAR-107).
        `older` is where the next older part begins, or null when there is nothing older. `latest` is the number of
        the newest change and its entry (MAR-161).

        With `after` (a number, and `after_entry`, the entry that number put in the app's copy), only what came
        after it: each change, added (`add`, with its messages) or left (`remove`, with the ids of its messages).
        `fits` is false when the app's copy is not the server's (a restore from an older backup); then the app
        drops its copy and fills it again. `limit` and `before` are not used then.
        """
        # The member's words: no cache on the way, nor the phone's own, may keep them (MAR-205).
        response.headers['Cache-Control'] = 'no-store'
        member = member_for(credentials)
        if after is not None:
            since = await _changes_since(conversations, member, after=after, after_entry=after_entry)
            cut_off.shown(member.id, waiting_too=False)
            return since
        return await _so_far(answering, cut_off, pages, member, limit=limit, before=before)

    return door


def _this_phone(family: FamilyFile, addresses: PushAddresses, island: Island | None) -> APIRouter:
    door = APIRouter()

    @door.delete('/phone', status_code=204)
    async def disconnect(credentials: _Credentials) -> Response:
        """This phone disconnects: its app token is let in no longer and its push address is told nothing (MAR-261).
        The member's other phones, and every other member, are untouched."""
        _member_for(family, credentials)
        phone = _phone(credentials)
        addresses.forget_phone(phone)
        if island is not None:
            island.tokens.forget_phone(phone)
        family.disconnect(phone)
        return Response(status_code=204)

    return door


_APPLES_TOKEN = Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{32,400}$')]
"""A token Apple gave the phone, as hex."""


class _IslandTokensGiven(BaseModel):
    # Changes the Live Activity running now; given each time the app starts one, which starts Apple's hours again.
    update: _APPLES_TOKEN | None = None
    # Starts a new one, after Apple's hours.
    start: _APPLES_TOKEN | None = None
    # True for an app built from Xcode, which Apple reaches at its test address.
    sandbox: bool


def _island(family: FamilyFile, island: Island) -> APIRouter:
    door = APIRouter()

    @door.put('/island', status_code=204)
    async def give_island_tokens(
        given: _IslandTokensGiven, credentials: _Credentials, language: _InTheirLanguage
    ) -> Response:
        """Where Apple reaches this phone's Live Activity, in the Dynamic Island and on the lock screen (MAR-372).
        A token left out stays as it was."""
        member = _member_for(family, credentials)
        given_now = Tokens(given.update, given.start, given.sandbox, since=island.clock(), language=language)
        island.tokens.keep(member.id, _phone(credentials), given_now)
        return Response(status_code=204)

    @door.delete('/island', status_code=204)
    async def no_island(credentials: _Credentials) -> Response:
        """The switch on "This phone" went off: this phone's island is told nothing more (MAR-372)."""
        _member_for(family, credentials)
        island.tokens.forget_phone(_phone(credentials))
        return Response(status_code=204)

    return door


def _stopping(family: FamilyFile, turns: Turns) -> APIRouter:
    door = APIRouter()

    @door.post('/agent/stop', status_code=204)
    async def stop(credentials: _Credentials) -> Response:
        """Stops the member's running turn, and answers once it is over (MAR-259). What Marcel wrote so far is kept,
        marked as stopped, and the model is asked for nothing more. When no turn runs, nothing happens."""
        await turns.stop(_member_for(family, credentials).id)
        return Response(status_code=204)

    return door


def _changes_stream(family: FamilyFile, live: Live) -> APIRouter:
    door = APIRouter()

    @door.get('/conversation/changes')
    async def changes_stream(credentials: _Credentials) -> Response:
        """A stream of `changed` events, one whenever the member's conversation has a newer change: the number of
        the newest one. The app then asks `GET /conversation` after its own number (MAR-164, ADR-026 point 8).

        Sent once at the start too. The stream ends when the token is taken back or the server stops.
        """
        member = _member_for(family, credentials)
        assert credentials is not None
        return StreamingResponse(
            live.stream(member, credentials.credentials),
            media_type='text/event-stream',
            headers={'Cache-Control': 'no-cache'},
        )

    return door


_NO_SIDE_CHAT = Said('There is no side chat with that id.', 'Er is geen zijgesprek met die id.')

# One line of plain text or more, without the spaces around it.
_NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST_NOTE)]


class _Note(BaseModel):
    text: _NoteText


class _SideChatShown(TypedDict):
    id: str
    # The first words of its first message; None until one is sent.
    title: str | None
    # When it last changed, as an ISO 8601 time with its time zone.
    updated: str


class _SideChatSoFar(history.SoFar, _SideChatShown):
    pass


def _shown(record: ConversationRecord) -> _SideChatShown:
    return {'id': record.conversation_id, 'title': record.title, 'updated': record.updated_at.isoformat()}


def _first_words_typed(body: bytes) -> str | None:
    """What the member typed in a turn's request the model library has accepted, or None if it holds none."""
    typed = [
        message for message in RunAgentInput.model_validate_json(body).messages if isinstance(message, UserMessage)
    ]
    if not typed:
        return None
    return _words_of(typed[-1])


def _words_of(message: UserMessage) -> str:
    content = message.content
    return content if isinstance(content, str) else ' '.join(_texts_in(content))


def _texts_in(content: Sequence[object]) -> list[str]:
    return [part.text for part in content if isinstance(part, TextInputContent)]


class _SideChatDoor:
    """What the side chat endpoints share: who may see which side chat, and the side chats' turns."""

    def __init__(self, family: FamilyFile, conversations: MemberConversations, cut_off: CutOffTurns) -> None:
        self.family = family
        self.side_chats = SideChats(conversations)
        self.turns = cut_off.side_turns
        self.cut_off = cut_off

    async def found(
        self, credentials: HTTPAuthorizationCredentials | None, side_chat_id: str
    ) -> tuple[Member, ConversationRecord]:
        member = _member_for(self.family, credentials)
        record = await self.side_chats.find(member.id, side_chat_id)
        if record is None:
            # The same answer for another member's side chat as for none at all: nothing is given away.
            raise HTTPException(status_code=404, detail=_NO_SIDE_CHAT)
        return member, record


def _side_chats(conversations: MemberConversations, side: _SideChatDoor) -> APIRouter:
    """A member's side chats (ADR-017), kept until deleted, apart from the one conversation: list,
    start, read and delete."""
    door = APIRouter()
    side_chats, turns, found = side.side_chats, side.turns, side.found

    @door.get('/side-chats')
    async def list_side_chats(credentials: _Credentials) -> dict[str, list[_SideChatShown]]:
        """The member's side chats, the one changed last first."""
        member = _member_for(side.family, credentials)
        return {'side_chats': [_shown(record) for record in await side_chats.of(member.id)]}

    @door.post('/side-chats', status_code=201)
    async def start_side_chat(credentials: _Credentials) -> _SideChatShown:
        """A new side chat, told where the main conversation stands now."""
        member = _member_for(side.family, credentials)
        return _shown(await side_chats.start(member.id))

    @door.get('/side-chats/{side_chat_id}')
    async def side_chat_so_far(
        side_chat_id: str, credentials: _Credentials, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> _SideChatSoFar:
        """The newest part of a side chat, shaped like `/conversation`."""
        member, record = await found(credentials, side_chat_id)
        # Before the side chat, as for the conversation: a line that moves into it meanwhile is never in neither.
        waiting = side.cut_off.waiting(member.id, side_chat=side_chat_id)
        entries = await conversations.of(member.id).load_entries(side_chat_id, scope=member.id, limit=limit)
        so_far = history.for_the_app(entries or [], running=turns.running(side_chat_id))
        return {**history.with_waiting_cut_offs(so_far, waiting), **_shown(record)}

    @door.delete('/side-chats/{side_chat_id}', status_code=204)
    async def delete_side_chat(side_chat_id: str, credentials: _Credentials) -> Response:
        member, _ = await found(credentials, side_chat_id)
        if turns.running(side_chat_id):
            raise HTTPException(status_code=409, detail=_STILL_ANSWERING_ON_THE_SIDE)
        await side_chats.delete(member.id, side_chat_id)
        return Response(status_code=204)

    return door


def _side_chat_turns(
    answering: Answering, conversations: MemberConversations, side: _SideChatDoor, main_turns: Turns
) -> APIRouter:
    """A side chat's turns, and "Send this to the conversation"."""
    door = APIRouter()
    sent_before = SentBefore(conversations)
    side_chats, turns, found = side.side_chats, side.turns, side.found

    @door.post('/side-chats/{side_chat_id}/agent')
    async def run_side_chat(side_chat_id: str, request: Request, credentials: _Credentials) -> Response:
        """One turn of a side chat, streamed back as AG-UI events, handled like a turn of `/agent`."""
        member, record = await found(credentials, side_chat_id)
        language = _language(request)
        await _take_in(request, conversations, member, language)
        stopping = CancellationToken()
        clock = WorkClock(answering.max_seconds_per_turn, stopping.cancel)
        response = await PlainAdapter.where(answering.jobs.zone, language).dispatch_request(
            request,
            agent=answering.agent,
            deps=_deps(member, sent_before, side_chat_id, clock, language),
            model=answering.side_chat_model,
            conversation_store=conversations.for_the_model(member.id),
            conversation_scope=member.id,
            conversation_id=side_chat_id,
            usage_limits=UsageLimits(request_limit=None),
            cancellation_token=stopping,
            on_cancel=_took_too_long,
        )
        if not isinstance(response, StreamingResponse):
            return response
        here = _Conversation(side_chat_id, member.id, turns, sent_before, _STILL_ANSWERING_ON_THE_SIDE, side.cut_off)
        answer = await here.answer(request, response)
        if record.title is None and (typed := _first_words_typed(await request.body())):
            await side_chats.name_after(member.id, record, typed)
        return answer

    @door.get('/side-chats/{side_chat_id}/agent')
    async def latest_side_turn(side_chat_id: str, credentials: _Credentials) -> Response:
        """The side chat's latest turn again, from its first event to its last, like `GET /agent`."""
        await found(credentials, side_chat_id)
        turn = turns.latest(side_chat_id)
        if turn is None:
            return Response(status_code=204)
        return StreamingResponse(turn.follow(), media_type=turn.media_type)

    @door.post('/side-chats/{side_chat_id}/to-conversation', status_code=201)
    async def send_to_the_conversation(side_chat_id: str, note: _Note, credentials: _Credentials) -> dict[str, object]:
        """ "Send this to the conversation": a note from this side chat, added to the end of the main
        conversation. Answers with the note as `/conversation` shows it from now on."""
        member, record = await found(credentials, side_chat_id)
        if main_turns.running(member.id):
            raise HTTPException(status_code=409, detail=_MAIN_STILL_ANSWERING)
        with main_turns.kept_busy(member.id):
            try:
                entry = await side_chats.send_to_the_conversation(member.id, record, note.text)
            except WaitingForAnAnswerError:
                raise HTTPException(status_code=409, detail=_MAIN_WAITS_FOR_AN_ANSWER) from None
        [shown] = history.for_the_app([entry])['messages']
        return shown

    return door


_STILL_ANSWERING = Said('Marcel is still answering your last message', 'Marcel is nog bezig met je vorige bericht')
_STILL_ANSWERING_ON_THE_SIDE = Said(
    'Marcel is still answering your last message in this side chat',
    'Marcel is nog bezig met je vorige bericht in dit zijgesprek',
)
_MAIN_STILL_ANSWERING = Said(
    'Marcel is still answering in your conversation. Send it again when the answer is done.',
    'Marcel is nog aan het antwoorden in je gesprek. Stuur het opnieuw als dat antwoord klaar is.',
)
_MAIN_WAITS_FOR_AN_ANSWER = Said(
    'Your conversation is waiting for your answer to a question. Answer it, then send this again.',
    'Je gesprek wacht op je antwoord op een vraag. Beantwoord die, en stuur dit dan opnieuw.',
)
