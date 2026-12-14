"""What the app talks to."""

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, TypedDict

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from pydantic_ai import UsageLimits
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.exceptions import RunCancelled
from starlette.responses import JSONResponse, Response, StreamingResponse

from marcel_agent import history
from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.connections import KitService, Relayed, a_connection_id
from marcel_agent.errors import PlainAdapter, TookTooLongError
from marcel_agent.family import FamilyFile, Member
from marcel_agent.notes import Notes
from marcel_agent.turns import Turns

_bearer = HTTPBearer(auto_error=False)
_Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


class _PairingRequest(BaseModel):
    # Anyone on the internet can send this. A real code is 43 characters.
    code: str = Field(max_length=200)


class _AssistantShown(TypedDict):
    name: str
    tone: str


class _ConversationSoFar(history.SoFar):
    # The member's own assistant as it is now, which the app shows wherever it speaks of it.
    assistant: _AssistantShown


def _assistant(member: Member) -> _AssistantShown:
    return {'name': member.assistant.name, 'tone': member.assistant.tone}


def create_app(
    *,
    agent: MarcelAgent,
    family: FamilyFile,
    notes: Notes,
    conversations: ConversationStore,
    max_seconds_per_turn: float,
    services: Sequence[KitService] = (),
) -> FastAPI:
    """`services`: the family's connection services built with the kit. Each one's tools are read once
    when the server starts, before the first request is answered. The app's connection screens are
    relayed to the first; there is one today."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        for service in services:
            await service.refresh()
        yield

    # No generated API pages: this address is reachable from the internet through the tunnel.
    app = FastAPI(openapi_url=None, lifespan=lifespan)
    app.include_router(_without_a_token(family, notes))
    app.include_router(_conversation(agent, family, conversations, max_seconds_per_turn))
    app.include_router(_connection_screens(family, services[0] if services else None))
    return app


_NO_SERVICE = 'This family has no connection service set up, so there is nothing to sign in to or switch off.'
_NO_SUCH = 'There is no connection with that name.'


def _member_for(family: FamilyFile, credentials: HTTPAuthorizationCredentials | None) -> Member:
    member = family.authenticate(credentials.credentials) if credentials else None
    if member is None:
        raise HTTPException(status_code=401, detail='unknown or missing app token')
    return member


def _connection_screens(family: FamilyFile, kit: KitService | None) -> APIRouter:
    """The app's connection screens, relayed to the family's connection service for the member.

    Plain web requests, not tools: nothing of them reaches the model, the conversation or memory.
    """
    door = APIRouter()

    def sent(relayed: Relayed) -> Response:
        return Response(relayed.content, status_code=relayed.status, media_type='application/json')

    async def change(connection: str, action: str, request: Request, credentials: _Credentials) -> Response:
        member = _member_for(family, credentials)
        if kit is None:
            return JSONResponse({'error': _NO_SERVICE}, status_code=404)
        if not a_connection_id(connection):
            return JSONResponse({'error': _NO_SUCH}, status_code=404)
        path = f'/connections/{connection}/{action}'
        return sent(await kit.screens(path, member=member.id, role=member.role, body=await request.body()))

    @door.get('/connections')
    async def connections(credentials: _Credentials) -> Response:
        """The member's connections, with the state of each, as the service lists them."""
        member = _member_for(family, credentials)
        if kit is None:
            return JSONResponse({'connections': []})
        return sent(await kit.screens('/connections', member=member.id, role=member.role))

    @door.post('/connections/{connection}/sign-in')
    async def sign_in(connection: str, request: Request, credentials: _Credentials) -> Response:
        return await change(connection, 'sign-in', request, credentials)

    @door.post('/connections/{connection}/switch-off')
    async def switch_off(connection: str, request: Request, credentials: _Credentials) -> Response:
        return await change(connection, 'switch-off', request, credentials)

    return door


def _took_too_long(_: RunCancelled) -> None:
    """What the app is told when a turn is ended for running out of time.

    Raising is how the model library is asked to end the reply with an error. Left alone, it
    ends a stopped turn exactly as it ends a finished one, and the app could not tell.
    """
    raise TookTooLongError('Marcel took too long to answer and was stopped. Nothing from this turn was kept.')


def _without_a_token(family: FamilyFile, notes: Notes) -> APIRouter:
    """What answers a caller with no app token: the health check, pairing, and the public key."""
    door = APIRouter()

    @door.get('/.well-known/jwks.json')
    async def public_keys() -> dict[str, object]:
        """The key connection services check marcel-agent's notes with. Public by design."""
        return notes.public_keys()

    @door.get('/health')
    async def health() -> dict[str, str]:
        return {'status': 'ok'}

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


def _conversation(
    agent: MarcelAgent, family: FamilyFile, conversations: ConversationStore, max_seconds_per_turn: float
) -> APIRouter:
    door = APIRouter()
    turns = Turns()

    def member_for(credentials: HTTPAuthorizationCredentials | None) -> Member:
        return _member_for(family, credentials)

    @door.post('/agent')
    async def run_agent(request: Request, credentials: _Credentials) -> Response:
        """One turn of the member's conversation, streamed back as AG-UI events."""
        member = member_for(credentials)
        response = await PlainAdapter.dispatch_request(
            request,
            agent=agent,
            deps=MemberDeps(
                member_id=member.id,
                role=member.role,
                connections_token=member.connections_token,
                daily_budget_usd=member.daily_budget_usd,
                assistant=member.assistant,
            ),
            # The history lives here, not in the app. One conversation per member, named by the
            # server, so an app can neither read nor fork someone else's.
            conversation_store=conversations,
            conversation_scope=member.id,
            conversation_id=member.id,
            # The library's default cap counts requests over the whole conversation, which would
            # end an endless conversation after 50. Spending is capped by the agent's budgets instead.
            usage_limits=UsageLimits(request_limit=None),
            # A turn belongs to the server and outlives the connection, so nothing else ends one
            # that is stuck. And while it runs, the member cannot send another message.
            timeout=max_seconds_per_turn,
            on_cancel=_took_too_long,
        )
        if not isinstance(response, StreamingResponse):
            # The request was refused before a turn began; the answer says why.
            return response
        # Nothing waits between this check and the start below, so two messages cannot both pass it.
        if turns.running(member.id):
            raise HTTPException(status_code=409, detail='Marcel is still answering your last message')
        # The turn runs on the server and this connection only listens to it. If the connection
        # drops, the turn still finishes and is saved, and the app can ask for it again below.
        turn = turns.start(member.id, response.body_iterator, media_type=response.media_type)
        response.body_iterator = turn.follow()
        return response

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
        credentials: _Credentials, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> _ConversationSoFar:
        """The newest part of the member's conversation, for an app that is starting or has been away.

        Nothing is asked of the model. `limit` counts stored messages, newest last.
        """
        member = member_for(credentials)
        entries = await conversations.load_entries(member.id, scope=member.id, limit=limit)
        so_far = history.for_the_app(entries or [], running=turns.running(member.id))
        # Read again on every load, so the app shows a new name as soon as the owner has changed it.
        return {**so_far, 'assistant': _assistant(member)}

    return door
