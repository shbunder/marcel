"""What the app talks to."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic_ai import UsageLimits
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.ui.ag_ui import AGUIAdapter
from starlette.responses import Response

from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.family import Family

_bearer = HTTPBearer(auto_error=False)
_Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def create_app(*, agent: MarcelAgent, family: Family, conversations: ConversationStore) -> FastAPI:
    # No generated API pages: this address is reachable from the internet through the tunnel.
    app = FastAPI(openapi_url=None)

    @app.get('/health')
    async def health() -> dict[str, str]:
        return {'status': 'ok'}

    @app.post('/agent')
    async def run_agent(request: Request, credentials: _Credentials) -> Response:
        """One turn of the member's conversation, streamed back as AG-UI events."""
        member = family.authenticate(credentials.credentials) if credentials else None
        if member is None:
            raise HTTPException(status_code=401, detail='unknown or missing app token')
        return await AGUIAdapter.dispatch_request(
            request,
            agent=agent,
            deps=MemberDeps(
                member_id=member.id,
                connections_token=member.connections_token,
                daily_budget_usd=member.daily_budget_usd,
            ),
            # The history lives here, not in the app. One conversation per member, named by the
            # server, so an app can neither read nor fork someone else's.
            conversation_store=conversations,
            conversation_scope=member.id,
            conversation_id=member.id,
            # The library's default cap counts requests over the whole conversation, which would
            # end an endless conversation after 50. Spending is capped by the agent's budgets instead.
            usage_limits=UsageLimits(request_limit=None),
        )

    return app
