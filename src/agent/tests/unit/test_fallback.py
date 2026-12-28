"""When the fallback model is tried, and what it is sent (AUDIT-4). Both models are stand-ins."""

import contextlib
import json
from collections.abc import AsyncIterator

import httpx2
import pytest
from anthropic import AsyncAnthropic
from openai import AsyncOpenAI
from pydantic_ai import models
from pydantic_ai.capabilities import ResolveModelId
from pydantic_ai.exceptions import (
    FallbackExceptionGroup,
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelEmptyResponseError,
    ModelHTTPError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelSchemaTooComplexError,
    ModelServerError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from pydantic_ai.messages import (
    FinishReason,
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    UserPromptPart,
)
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import MarcelAgent, MemberDeps, build_agent
from marcel_agent.config import Settings
from marcel_agent.family import Assistant
from tests.support.app_driver import events_in, start_marcel

pytestmark = pytest.mark.anyio

ANN = MemberDeps(member_id='ann', role='owner', daily_budget_usd=None, assistant=Assistant())

MAIN = 'anthropic:claude-opus-5-5'
SAME_PROVIDER = 'anthropic:claude-opus-4-8'
OTHER_PROVIDER = 'openai:gpt-6.1-sol'


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


def _name(model: str) -> str:
    return model.partition(':')[2]


def _http(category: type[ModelAPIError], status: int, model: str = MAIN) -> ModelHTTPError:
    return ModelHTTPError.for_category(category, status_code=status, model_name=_name(model))  # pyrefly: ignore[bad-argument-type]  (every category used here is one it takes)


CANNOT_ANSWER_NOW: dict[str, ModelAPIError] = {
    'overloaded': _http(ModelOverloadedError, 529),
    'unavailable': _http(ModelUnavailableError, 503),
    'rate limited': _http(ModelRateLimitError, 429),
    'server error': _http(ModelServerError, 500),
    'timeout': ModelTimeoutError(_name(MAIN), 'timed out'),
    'our own deadline': ModelRequestTimeout(_name(MAIN), 30),
    'no connection': ModelConnectionError(_name(MAIN), 'no route to host'),
    'model gone': _http(ModelNotFoundError, 404),
    'empty reply': ModelEmptyResponseError(_name(MAIN), 'nothing came'),
    'unknown error': ModelAPIError(_name(MAIN), 'something else'),
}
REQUEST_REFUSED: dict[str, ModelAPIError] = {
    'wrong': _http(ModelRequestRejectedError, 400),
    'too long': _http(ModelContextWindowExceededError, 400),
    'too large': _http(ModelRequestRejectedError, 413),
    'tools too complex': _http(ModelSchemaTooComplexError, 400),
}
ACCOUNT_REFUSED: dict[str, ModelAPIError] = {
    'refused key': _http(ModelAuthenticationError, 401),
    'not allowed': _http(ModelAuthenticationError, 403),
    'empty account': _http(ModelQuotaExceededError, 402),
}


def _cases(errors: dict[str, ModelAPIError]) -> pytest.MarkDecorator:
    return pytest.mark.parametrize('error', list(errors.values()), ids=list(errors))


class StandIn:
    """A model that fails with this error, or answers with its own name. Keeps what it was sent."""

    def __init__(self, model: str, error: Exception | None = None, finish: FinishReason = 'stop') -> None:
        self.model_id = model
        self.error = error
        self.finish: FinishReason = finish
        self.sent: list[list[ModelMessage]] = []
        self.model = FunctionModel(self._answer, stream_function=self._stream, model_name=_name(model))

    def _answer(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.sent.append(list(messages))
        if self.error is not None:
            raise self.error
        return ModelResponse(parts=[TextPart(f'{self.model_id} answers')], finish_reason=self.finish)

    async def _stream(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        self.sent.append(list(messages))
        if self.error is not None:
            raise self.error
        yield f'{self.model_id} answers'


def _resolving(stand_ins: dict[str, Model]) -> ResolveModelId[MemberDeps]:
    """The models Marcel is set to use, by name, as these stand-ins."""
    return ResolveModelId(lambda ctx, model_id: stand_ins[model_id])


def _agent(*stand_ins: StandIn, main: str = MAIN, fallback: str, side_chat: str = '', job: str = '') -> MarcelAgent:
    return build_agent(
        Settings(model=main, fallback_model=fallback, side_chat_model=side_chat, job_model=job),
        memory_store=InMemoryMemoryStore(),
        toolsets=[],
        connections=[_resolving({stand_in.model_id: stand_in.model for stand_in in stand_ins})],
    )


@pytest.mark.parametrize('fallback', [SAME_PROVIDER, OTHER_PROVIDER])
@_cases(CANNOT_ANSWER_NOW)
async def test_the_fallback_answers_when_the_main_model_cannot_answer_now(error: ModelAPIError, fallback: str) -> None:
    main, second = StandIn(MAIN, error), StandIn(fallback)

    result = await _agent(main, second, fallback=fallback).run('Hi', deps=ANN)

    assert result.output == f'{fallback} answers'
    assert (len(main.sent), len(second.sent)) == (1, 1)


@pytest.mark.parametrize('fallback', [SAME_PROVIDER, OTHER_PROVIDER])
@_cases(REQUEST_REFUSED)
async def test_the_fallback_is_not_tried_when_the_request_itself_is_refused(
    error: ModelAPIError, fallback: str
) -> None:
    main, second = StandIn(MAIN, error), StandIn(fallback)

    with pytest.raises(ModelRequestRejectedError) as raised:
        await _agent(main, second, fallback=fallback).run('Hi', deps=ANN)

    assert raised.value is error
    assert second.sent == []


@_cases(ACCOUNT_REFUSED)
async def test_a_refused_key_or_empty_account_is_not_tried_again_at_the_same_provider(error: ModelAPIError) -> None:
    main, second = StandIn(MAIN, error), StandIn(SAME_PROVIDER)

    with pytest.raises(type(error)) as raised:
        await _agent(main, second, fallback=SAME_PROVIDER).run('Hi', deps=ANN)

    assert raised.value is error
    assert second.sent == []


@_cases(ACCOUNT_REFUSED)
async def test_a_refused_key_or_empty_account_is_answered_by_a_fallback_at_another_provider(
    error: ModelAPIError,
) -> None:
    main, second = StandIn(MAIN, error), StandIn(OTHER_PROVIDER)

    result = await _agent(main, second, fallback=OTHER_PROVIDER).run('Hi', deps=ANN)

    assert result.output == f'{OTHER_PROVIDER} answers'


MISTRAL = 'mistral:mistral-large-latest'


@pytest.mark.parametrize(
    ('main', 'side_chat', 'refused', 'tried'),
    [
        (MAIN, MISTRAL, MISTRAL, True),
        (MISTRAL, MAIN, MAIN, False),
        (MAIN, MISTRAL, MAIN, False),
        (MISTRAL, MAIN, MISTRAL, True),
        # One model at two providers: the error does not say which of the two refused, so the fallback is tried.
        ('openrouter:claude-opus-5-5', MAIN, 'openrouter:claude-opus-5-5', True),
    ],
)
async def test_the_key_that_counts_is_that_of_the_model_that_was_asked(
    main: str, side_chat: str, refused: str, tried: bool
) -> None:
    """A side chat can be answered by a model at another provider than the main conversation's (ADR-017)."""
    asked = StandIn(refused, _http(ModelAuthenticationError, 401, refused))
    second = StandIn(SAME_PROVIDER)
    agent = _agent(asked, second, main=main, fallback=SAME_PROVIDER, side_chat=side_chat)

    if tried:
        assert (await agent.run('Hi', deps=ANN, model=refused)).output == f'{SAME_PROVIDER} answers'
    else:
        with pytest.raises(ModelAuthenticationError):
            await agent.run('Hi', deps=ANN, model=refused)

    assert len(second.sent) == int(tried)


@pytest.mark.parametrize(('main', 'job', 'tried'), [(MAIN, MISTRAL, True), (MISTRAL, MAIN, False)])
async def test_the_key_that_counts_for_a_job_is_that_of_the_job_model(main: str, job: str, tried: bool) -> None:
    asked = StandIn(job, _http(ModelAuthenticationError, 401, job))
    second = StandIn(SAME_PROVIDER)
    agent = _agent(asked, second, main=main, fallback=SAME_PROVIDER, job=job)

    with contextlib.nullcontext() if tried else pytest.raises(ModelAuthenticationError):
        await agent.run('Hi', deps=ANN, model=job)

    assert len(second.sent) == int(tried)


@pytest.mark.parametrize(
    ('main', 'fallback'),
    [
        ('openai:gpt-6.1-sol', 'openai-chat:gpt-5-mini'),
        ('google:gemini-2.5-pro', 'google-interactions:gemini-2.5-flash'),
        ('bedrock:anthropic.claude-one-v1:0', 'bedrock:anthropic.claude-two-v1:0'),
    ],
)
async def test_one_provider_under_two_names_is_still_one_key(main: str, fallback: str) -> None:
    asked, second = StandIn(main, _http(ModelAuthenticationError, 401, main)), StandIn(fallback)

    with pytest.raises(ModelAuthenticationError):
        await _agent(asked, second, main=main, fallback=fallback).run('Hi', deps=ANN)

    assert second.sent == []


async def test_a_mistake_in_marcel_itself_is_not_hidden_by_the_fallback() -> None:
    main, second = StandIn(MAIN, RuntimeError('a bug')), StandIn(SAME_PROVIDER)

    with pytest.raises(RuntimeError, match='a bug'):
        await _agent(main, second, fallback=SAME_PROVIDER).run('Hi', deps=ANN)

    assert second.sent == []


@pytest.mark.parametrize('finish', ['content_filter', 'length'])
async def test_a_safety_refusal_or_a_reply_cut_off_still_goes_to_the_fallback_when_not_streamed(
    finish: FinishReason,
) -> None:
    """As before AUDIT-4. Whether the fallback may answer after a refusal is the owner's to decide (ARCH-2)."""
    main, second = StandIn(MAIN, finish=finish), StandIn(SAME_PROVIDER)

    result = await _agent(main, second, fallback=SAME_PROVIDER).run('Hi', deps=ANN)

    assert result.output == f'{SAME_PROVIDER} answers'


async def test_an_empty_reply_that_ended_in_an_error_still_goes_to_the_fallback_when_not_streamed() -> None:
    main = FunctionModel(lambda messages, info: ModelResponse(parts=[], finish_reason='error'))
    second = StandIn(SAME_PROVIDER)
    agent = build_agent(
        Settings(model=MAIN, fallback_model=SAME_PROVIDER),
        memory_store=InMemoryMemoryStore(),
        toolsets=[],
        connections=[_resolving({MAIN: main, SAME_PROVIDER: second.model})],
    )

    assert (await agent.run('Hi', deps=ANN)).output == f'{SAME_PROVIDER} answers'


# What the member's app sees. Its turns are streamed.


def _say_hello(*stand_ins: StandIn, fallback: str) -> list[dict[str, object]]:
    """Ann says hello in the app, to a Marcel with these models. Returns the events her app receives."""
    settings = Settings(model=MAIN, fallback_model=fallback)
    resolving = _resolving({stand_in.model_id: stand_in.model for stand_in in stand_ins})
    with start_marcel(settings, connections=[resolving]) as marcel, marcel.agent.override(model=MAIN):
        return events_in(marcel.post_turn('Hello', token='ann-app-token').text)


def test_in_the_app_the_fallbacks_answer_arrives_when_the_main_model_is_overloaded() -> None:
    main, second = StandIn(MAIN, CANNOT_ANSWER_NOW['overloaded']), StandIn(SAME_PROVIDER)

    events = _say_hello(main, second, fallback=SAME_PROVIDER)

    said = ''.join(str(event['delta']) for event in events if event['type'] == 'TEXT_MESSAGE_CONTENT')
    assert said == f'{SAME_PROVIDER} answers'
    assert events[-1]['type'] == 'RUN_FINISHED'


@pytest.mark.parametrize(
    ('error', 'asked_of_the_fallback'),
    [(CANNOT_ANSWER_NOW['overloaded'], 1), (REQUEST_REFUSED['too long'], 0), (ACCOUNT_REFUSED['refused key'], 0)],
    ids=['both overloaded', 'too long', 'refused key'],
)
def test_in_the_app_the_member_gets_the_plain_error_when_nothing_can_answer(
    error: ModelAPIError, asked_of_the_fallback: int
) -> None:
    main, second = StandIn(MAIN, error), StandIn(SAME_PROVIDER, _http(ModelOverloadedError, 529, SAME_PROVIDER))

    told = _say_hello(main, second, fallback=SAME_PROVIDER)[-1]

    assert (told['type'], told['code']) == ('RUN_ERROR', 'failed')
    assert (
        told['message']
        == "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment."
    )
    assert len(second.sent) == asked_of_the_fallback


async def test_when_both_fail_the_error_holds_what_each_said() -> None:
    main = StandIn(MAIN, CANNOT_ANSWER_NOW['overloaded'])
    second = StandIn(SAME_PROVIDER, _http(ModelServerError, 500, SAME_PROVIDER))

    with pytest.raises(FallbackExceptionGroup) as raised:
        await _agent(main, second, fallback=SAME_PROVIDER).run('Hi', deps=ANN)

    assert raised.value.exceptions == (main.error, second.error)


# A conversation in which the main model has thought.


def _thought_before() -> list[ModelMessage]:
    return [
        ModelRequest(parts=[UserPromptPart('What is for dinner?')]),
        ModelResponse(
            parts=[
                ThinkingPart('They like soup.', signature='signed-by-opus-5-5', provider_name='anthropic'),
                ThinkingPart('', id='redacted_thinking', signature='hidden-thought', provider_name='anthropic'),
                TextPart('Soup.'),
            ],
            model_name=_name(MAIN),
            provider_name='anthropic',
        ),
    ]


class Provider:
    """A provider's address, standing in: keeps the request it got, and answers it."""

    def __init__(self, answer: httpx2.Response) -> None:
        self.requests: list[dict[str, object]] = []
        self._answer = answer

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self._handle))

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return self._answer

    def sent(self, field: str) -> list[dict[str, object]]:
        """The conversation in the one request it got."""
        [request] = self.requests
        conversation = request[field]
        assert isinstance(conversation, list)
        return conversation


def openai_says(words: str) -> httpx2.Response:
    """OpenAI's answer to one request, as it comes over the wire."""
    text = {'type': 'output_text', 'text': words, 'annotations': []}
    said = {'type': 'message', 'id': 'said-1', 'role': 'assistant', 'status': 'completed', 'content': [text]}
    reply = {
        'id': 'answer-1',
        'object': 'response',
        'created_at': 1797500000,
        'model': _name(OTHER_PROVIDER),
        'status': 'completed',
        'output': [said],
        'parallel_tool_calls': True,
        'tool_choice': 'auto',
        'tools': [],
        'usage': {
            'input_tokens': 10,
            'input_tokens_details': {'cached_tokens': 0},
            'output_tokens': 3,
            'output_tokens_details': {'reasoning_tokens': 0},
            'total_tokens': 13,
        },
    }
    return httpx2.Response(200, json=reply)


def anthropic_says(words: str) -> httpx2.Response:
    """Claude's answer to one request, streamed, as it comes over the wire."""
    message = {'id': '1', 'type': 'message', 'role': 'assistant', 'model': _name(SAME_PROVIDER), 'content': []}
    events: list[dict[str, object]] = [
        {'type': 'message_start', 'message': {**message, 'usage': {'input_tokens': 10, 'output_tokens': 1}}},
        {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}},
        {'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': words}},
        {'type': 'content_block_stop', 'index': 0},
        {'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}, 'usage': {'output_tokens': 3}},
        {'type': 'message_stop'},
    ]
    stream = ''.join(f'event: {event["type"]}\ndata: {json.dumps(event)}\n\n' for event in events)
    return httpx2.Response(200, text=stream, headers={'content-type': 'text/event-stream'})


async def _answer_after_thinking(fallback: str, model: Model) -> str:
    """The fallback's answer to a message after the stored thinking, which must stay stored as it was."""
    stored = _thought_before()
    before = ModelMessagesTypeAdapter.dump_json(stored)
    agent = build_agent(
        Settings(model=MAIN, fallback_model=fallback),
        memory_store=InMemoryMemoryStore(),
        toolsets=[],
        connections=[_resolving({MAIN: StandIn(MAIN, CANNOT_ANSWER_NOW['overloaded']).model, fallback: model})],
    )
    # The real model class, with a stand-in for the provider behind it: nothing leaves this computer.
    with models.override_allow_model_requests(True):
        result = await agent.run('And dessert?', deps=ANN, message_history=stored)
    assert ModelMessagesTypeAdapter.dump_json(stored) == before
    assert ModelMessagesTypeAdapter.dump_json(result.all_messages()[:2]) == before
    return str(result.output)


async def test_a_fallback_at_another_provider_is_sent_stored_thinking_without_its_signatures() -> None:
    openai = Provider(openai_says('Ice cream.'))
    client = AsyncOpenAI(api_key='not-a-real-key', http_client=openai.client())

    answer = await _answer_after_thinking(
        OTHER_PROVIDER, OpenAIResponsesModel(_name(OTHER_PROVIDER), provider=OpenAIProvider(openai_client=client))
    )

    assert answer == 'Ice cream.'
    sent = json.dumps(openai.sent('input'))
    assert 'They like soup.' in sent
    assert 'Soup.' in sent
    assert 'signed-by-opus-5-5' not in sent
    assert 'hidden-thought' not in sent


async def test_a_claude_fallback_is_sent_the_stored_thinking_as_it_was_signed() -> None:
    """Anthropic drops a thinking block the model it is sent to cannot read, and never refuses it
    (platform.claude.com, Troubleshooting thinking). So it goes along unchanged, as the API asks."""
    anthropic = Provider(anthropic_says('Ice cream.'))
    client = AsyncAnthropic(api_key='not-a-real-key', http_client=anthropic.client())

    answer = await _answer_after_thinking(
        SAME_PROVIDER, AnthropicModel(_name(SAME_PROVIDER), provider=AnthropicProvider(anthropic_client=client))
    )

    assert answer == 'Ice cream.'
    [thought] = [message for message in anthropic.sent('messages') if message['role'] == 'assistant']
    assert thought['content'] == [
        {'type': 'thinking', 'thinking': 'They like soup.', 'signature': 'signed-by-opus-5-5'},
        {'type': 'redacted_thinking', 'data': 'hidden-thought'},
        {'type': 'text', 'text': 'Soup.'},
    ]
