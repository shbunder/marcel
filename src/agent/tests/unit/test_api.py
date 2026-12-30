import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from html.parser import HTMLParser

import pytest
from httpx2 import Response
from pydantic_ai import Conversation
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent.config import Settings
from marcel_agent.errors import plainly
from marcel_agent.family import Assistant
from marcel_agent.outside import OUTSIDE_CONTENT
from marcel_agent.sent_before import FINGERPRINTS
from tests.support.app_driver import AppDriver, events_in, start_marcel, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}


def test_the_token_must_be_sent_as_a_bearer_token(marcel: AppDriver) -> None:
    body = {'threadId': 't', 'runId': 'r', 'messages': [], 'tools': [], 'context': []}

    bare = marcel.client.post('/agent', json=body, headers={'Authorization': 'ann-app-token'})
    basic = marcel.client.post('/agent', json=body, headers={'Authorization': 'Basic ann-app-token'})

    assert bare.status_code == 401
    assert basic.status_code == 401
    assert bare.json() == {'detail': 'unknown or missing app token'}


def test_the_reply_is_an_event_stream(marcel: AppDriver) -> None:
    response = marcel.post_turn('Hello', token='ann-app-token')

    assert response.headers['content-type'].startswith('text/event-stream')
    assert '"type":"RUN_FINISHED"' in response.text


def test_the_conversation_is_stored_on_the_server_in_the_members_own_database(marcel: AppDriver) -> None:
    marcel.say('ben', 'Hello')

    # DATA-2: only Ben has a database, in his own folder.
    assert marcel.conversations.members() == ['ben']
    assert asyncio.run(marcel.conversations.of('ben').load('ben', scope='ben')) is not None
    assert asyncio.run(marcel.conversations.of('ann').load('ben')) is None
    assert asyncio.run(marcel.conversations.of('ben').load('from-the-app', scope='ben')) is None


def test_no_cache_may_keep_the_conversation(marcel: AppDriver) -> None:
    """MAR-205: neither a cache on the way nor the phone's own keeps the member's words."""
    marcel.say('ann', 'Hello')
    sign_in = {'Authorization': 'Bearer ann-app-token'}

    for asked in ('/conversation', '/conversation?after=0'):
        assert marcel.client.get(asked, headers=sign_in).headers['Cache-Control'] == 'no-store'


def test_a_long_conversation_is_not_cut_off_by_a_request_cap(marcel: AppDriver) -> None:
    # The library's default cap is 50 model requests over the whole conversation.
    for turn in range(52):
        marcel.say('ann', f'Message {turn}')

    assert marcel.say('ann', 'Still there?') == 'Heard 53. Last: Still there?'


def test_the_backend_does_not_publish_a_description_of_itself(marcel: AppDriver) -> None:
    assert marcel.client.get('/openapi.json').status_code == 404
    assert marcel.client.get('/docs').status_code == 404


def test_the_bearer_scheme_is_accepted_in_any_letter_case(marcel: AppDriver) -> None:
    body = {'threadId': 't', 'runId': 'r', 'messages': [], 'tools': [], 'context': []}

    response = marcel.client.post('/agent', json=body, headers={'Authorization': 'bearer nobody'})

    assert response.json() == {'detail': 'unknown or missing app token'}


def test_a_phone_that_pairs_is_told_who_it_belongs_to(marcel: AppDriver) -> None:
    marcel.say('ann', 'Something of my own')
    marcel.say('ben', 'And something of mine')
    link = marcel.add_member('Cas')

    response = marcel.try_to_pair(link)

    assert response.status_code == 200
    answer = response.json()
    assert answer == {
        'token': answer['token'],
        'member': {'id': 'cas', 'name': 'Cas', 'role': 'member'},
        'assistant': {'name': 'Marcel', 'tone': 'plain', 'avatar': None},
    }
    # A conversation of its own: Ann and Ben have each been heard once already.
    assert marcel.say_with(answer['token'], 'Hello') == 'Heard 1. Last: Hello'
    assert marcel.say_with(answer['token'], 'Again') == 'Heard 2. Last: Again'
    assert marcel.say('ann', 'Me again') == 'Heard 2. Last: Me again'


def test_a_wrong_used_or_late_pairing_code_gets_the_same_plain_answer(marcel: AppDriver) -> None:
    used = marcel.add_member('Cas')
    marcel.pair(used)
    late = marcel.add_member('Dee')
    marcel.clock.passes(hours=24, seconds=1)

    for link in (used, late, 'https://marcel.test/pair#never-given-out'):
        response = marcel.try_to_pair(link)
        assert response.status_code == 404
        assert response.json() == {'detail': 'unknown, used or expired pairing code'}


def test_pairing_needs_a_code(marcel: AppDriver) -> None:
    assert marcel.client.post('/pair', json={}).status_code == 422
    assert marcel.client.post('/pair', json={'code': 7}).status_code == 422


def test_a_pairing_code_far_longer_than_any_real_one_is_refused_unread(marcel: AppDriver) -> None:
    # Anyone on the internet can call this address, so it does not take in whatever it is sent.
    assert marcel.client.post('/pair', json={'code': 'x' * 200}).status_code == 404
    assert marcel.client.post('/pair', json={'code': 'x' * 201}).status_code == 422


class _Page(HTMLParser):
    """The tags and attributes of a page, as a browser reads them."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.attributes: set[str] = set()
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        self.attributes.update(name for name, _ in attrs)


def test_the_page_at_the_pairing_link_is_not_kept_and_does_not_pass_its_address_on(marcel: AppDriver) -> None:
    page = marcel.client.get('/pair')

    assert page.status_code == 200
    assert page.headers['content-type'] == 'text/html; charset=utf-8'
    assert page.headers['cache-control'] == 'no-store'
    assert page.headers['referrer-policy'] == 'no-referrer'


def test_the_page_at_the_pairing_link_holds_no_script_and_loads_nothing(marcel: AppDriver) -> None:
    page = marcel.client.get('/pair')

    # Only these: no script, image, frame, form or link to anything, and no attribute that names an address
    # or runs something, such as src, href or onload.
    shown = _Page(page.text)
    assert shown.tags == {'html', 'head', 'meta', 'title', 'style', 'body', 'main', 'h1', 'p'}
    assert shown.attributes == {'lang', 'charset', 'name', 'content'}
    assert 'url(' not in page.text
    assert '@import' not in page.text
    # And the browser is told to refuse them, whatever the page says.
    assert page.headers['content-security-policy'] == "default-src 'none'; style-src 'unsafe-inline'"


def test_the_page_at_the_pairing_link_is_readable_on_a_phone_in_light_and_dark(marcel: AppDriver) -> None:
    page = marcel.client.get('/pair').text

    assert '<h1>Open the Marcel app and paste this link</h1>' in page
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in page
    assert 'color-scheme: light dark;' in page


def test_the_pairing_page_says_how_to_get_the_app_in_the_line_the_owner_sets() -> None:
    with start_marcel(Settings(get_the_app='Get Marcel from TestFlight: https://testflight.example/marcel')) as driver:
        page = driver.client.get('/pair').text

    assert '<p>Get Marcel from TestFlight: https://testflight.example/marcel</p>' in page
    assert 'It is the link you tapped to get here.' in page


def test_the_pairing_page_escapes_the_line_the_owner_sets() -> None:
    with start_marcel(Settings(get_the_app='<script>alert(1)</script>')) as driver:
        page = driver.client.get('/pair').text

    assert '<script>' not in page
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in page


def test_the_pairing_page_has_no_line_on_getting_the_app_until_the_owner_sets_one(marcel: AppDriver) -> None:
    page = marcel.client.get('/pair').text

    assert page.count('<p>') == 1
    assert '<p>It is the link you tapped to get here.</p>\n</main>' in page


def test_the_page_at_the_pairing_link_is_the_same_for_everyone(marcel: AppDriver) -> None:
    before = marcel.client.get('/pair')
    link = marcel.add_member('Cas')
    waiting = marcel.tap(link)
    token = marcel.pair(link)
    used = marcel.tap(link)
    from_a_paired_phone = marcel.client.get('/pair', headers={'Authorization': f'Bearer {token}'})

    for page in (waiting, used, from_a_paired_phone):
        assert page.status_code == before.status_code
        assert page.text == before.text
        assert page.headers == before.headers


def test_a_member_added_while_the_backend_runs_does_not_disturb_the_others(marcel: AppDriver) -> None:
    marcel.say('ann', 'Before')

    marcel.pair(marcel.add_member('Cas'))

    assert marcel.say('ann', 'After') == 'Heard 2. Last: After'
    assert marcel.say('ben', 'Hello') == 'Heard 1. Last: Hello'


def test_a_tool_that_declared_its_question_is_asked_in_those_words_with_its_button(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_book_the_plumber('ann')

    assert question['message'] == 'Book the plumber for a?'
    assert question['metadata']['question'] == 'Book the plumber for a?'
    assert question['metadata']['button'] == 'Book'
    assert marcel.outbox == []


def test_a_declared_question_is_answered_like_any_other(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_book_the_plumber('ann')

    marcel.answer('ann', question['id'], approve=False, tool='book_plumber')
    assert marcel.outbox == []

    # In Ben's conversation: in Ann's the stand-in model has already had its answer.
    question = marcel.ask_marcel_to_book_the_plumber('ben')
    marcel.answer('ben', question['id'], approve=True, tool='book_plumber')
    assert marcel.outbox == ['plumber on a']


def test_a_question_without_declared_words_keeps_the_libraries_message(marcel: AppDriver) -> None:
    with marcel.agent.override(model=TestModel(call_tools=['send_mail'])):
        response = marcel.post_turn('Mail the plumber', token='ann-app-token')

    [question] = events_in(response.text)[-1]['outcome']['interrupts']
    assert question['message'] == 'Approve send_mail({"to":"a"})?'
    # MAR-10: the card names the tool as a value, with what it would be given, and has no button of its own.
    assert question['metadata'] == {
        'card': {
            'says': [{'words': 'Use '}, {'value': 'send_mail'}, {'words': ' now?'}],
            'button': None,
            'details': [{'name': 'to', 'value': 'a'}],
        }
    }


def _questions(marcel: AppDriver, member: str = 'ann') -> list[dict[str, object]]:
    """The questions in the member's conversation as the app loads it."""
    response = marcel.client.get('/conversation', headers={'Authorization': f'Bearer {member}-app-token'})
    return response.json()['questions']


SEND_MAIL_CARD = {
    'says': [{'words': 'Use '}, {'value': 'send_mail'}, {'words': ' now?'}],
    'button': None,
    'details': [{'name': 'to', 'value': 'a'}],
}


def test_an_open_question_is_in_the_conversation_with_its_card(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    # After a restart, or on a second phone, the app loads it from here (MAR-10).
    assert _questions(marcel) == [{**SEND_MAIL_CARD, 'id': question, 'answer': None}]
    assert _questions(marcel, 'ben') == []


def test_a_question_answered_no_is_shown_as_answered_no(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    marcel.answer('ann', question, approve=False)

    assert _questions(marcel) == [{**SEND_MAIL_CARD, 'id': question, 'answer': 'no'}]


MEMBER_SAID_NO = 'The member said no to this, so it was not done: nothing was sent or changed.'


def _what_the_model_is_told(marcel: AppDriver, question: str, payload: dict[str, object]) -> list[str]:
    """What the model gets back from the asked tool, when the member answers the question with this payload."""
    told: list[str] = []

    async def heard(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        told.extend(
            str(part.content)
            for part in messages[-1].parts
            if isinstance(part, ToolReturnPart) and part.tool_name == 'send_mail'
        )
        yield 'All right.'

    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': payload}]
    with marcel.agent.override(model=FunctionModel(stream_function=heard)):
        marcel.client.post('/agent', json=body, headers={'Authorization': 'Bearer ann-app-token'})
    return told


def test_after_a_no_the_model_is_told_the_member_said_no_and_nothing_was_done(marcel: AppDriver) -> None:
    """MAR-366: not the library's "The tool call was denied.", which the model read as the service refusing."""
    question = marcel.ask_marcel_to_send_a_mail('ann')

    told = _what_the_model_is_told(marcel, question, {'approved': False})

    assert told == [MEMBER_SAID_NO]
    assert marcel.outbox == []


def test_after_a_yes_the_model_gets_what_the_tool_returned(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    told = _what_the_model_is_told(marcel, question, {'approved': True})

    assert told == ['sent']
    assert marcel.outbox == ['a']


def test_a_question_answered_yes_is_shown_as_answered_yes(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    marcel.answer('ann', question, approve=True)

    assert _questions(marcel) == [{**SEND_MAIL_CARD, 'id': question, 'answer': 'yes'}]
    assert marcel.outbox == ['a']


def test_typing_instead_of_answering_counts_as_a_no(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    marcel.say('ann', 'No, send it to Ben instead')

    assert _questions(marcel) == [{**SEND_MAIL_CARD, 'id': question, 'answer': 'no'}]
    assert marcel.outbox == []


def test_a_question_on_an_older_page_is_never_open(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    marcel.say('ann', 'Hello')
    newest = marcel.client.get('/conversation?limit=2', headers={'Authorization': 'Bearer ann-app-token'}).json()

    older = marcel.client.get(
        f'/conversation?limit=50&before={newest["older"]}', headers={'Authorization': 'Bearer ann-app-token'}
    ).json()

    assert newest['questions'] == []
    assert older['questions'] == [{**SEND_MAIL_CARD, 'id': question, 'answer': 'no'}]


def test_an_older_page_that_ends_with_a_question_nobody_answered_shows_a_no(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    marcel.say('ann', 'Hello')
    # Three stored messages: what was typed instead, what Marcel remembers, and the reply.
    newest = marcel.client.get('/conversation?limit=3', headers=ANN).json()

    older = marcel.client.get(f'/conversation?before={newest["older"]}', headers=ANN).json()

    assert [message['role'] for message in newest['messages']] == ['user', 'assistant']
    assert older['questions'] == [{**SEND_MAIL_CARD, 'id': question, 'answer': 'no'}]


def test_a_yes_being_carried_out_is_shown_as_a_yes(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': True}}]
    marcel.model.hold()
    with marcel.client.stream('POST', '/agent', json=body, headers=ANN) as reply:
        next(piece for piece in reply.iter_text() if 'TEXT_MESSAGE_CONTENT' in piece)

        # On another phone, while Marcel still writes what came of it.
        shown = marcel.client.get('/conversation', headers=ANN).json()
        marcel.let_marcel_finish()

    assert shown['running'] is True
    assert shown['questions'] == [{**SEND_MAIL_CARD, 'id': question, 'answer': 'yes'}]


def test_a_question_stays_open_when_what_was_answered_cannot_be_read(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    begun = marcel.conversations.members_dir / 'ann' / FINGERPRINTS
    begun.unlink()
    begun.mkdir()

    assert _questions(marcel) == [{**SEND_MAIL_CARD, 'id': question, 'answer': None}]


@pytest.mark.parametrize('outside', [True, False])
def test_a_tool_of_marcels_own_is_a_question_only_after_outside_content(marcel: AppDriver, outside: bool) -> None:
    page = ToolReturnPart('fetch', 'A page', tool_call_id='c1', metadata={OUTSIDE_CONTENT: outside})
    kept = Conversation(
        conversation_id='ann',
        messages=[
            ModelRequest(parts=[UserPromptPart('Read this')]),
            ModelResponse(parts=[ToolCallPart('fetch', {}, tool_call_id='c1')]),
            ModelRequest(parts=[page]),
            ModelResponse(parts=[ToolCallPart('write_memory', {'content': 'Tulips'}, tool_call_id='c2')]),
        ],
    )
    asyncio.run(marcel.conversations.of('ann').save(kept, scope='ann'))

    says = [question['says'] for question in _questions(marcel)]

    assert says == ([[{'words': 'Keep this in your memory?'}]] if outside else [])


def test_the_public_key_connection_services_check_proofs_with_is_published(marcel: AppDriver) -> None:
    response = marcel.client.get('/.well-known/jwks.json')

    assert response.status_code == 200
    assert response.json() == marcel.proofs.public_keys()
    [key] = response.json()['keys']
    assert 'd' not in key


def test_a_phone_that_pairs_is_told_the_name_and_tone_of_its_members_assistant(marcel: AppDriver) -> None:
    juno = Assistant('Juno', 'warm', 'frog-00k8-0jeq')
    code = marcel.family.add(name='Cas', assistant=juno)

    answer = marcel.client.post('/pair', json={'code': code}).json()

    assert answer['assistant'] == {'name': 'Juno', 'tone': 'warm', 'avatar': 'frog-00k8-0jeq'}


def _change_assistant(marcel: AppDriver, change: dict[str, object], *, token: str = 'ann-app-token') -> Response:
    return marcel.client.patch('/assistant', json=change, headers={'Authorization': f'Bearer {token}'})


def _assistant_shown(marcel: AppDriver, token: str = 'ann-app-token') -> dict[str, object]:
    return marcel.client.get('/conversation', headers={'Authorization': f'Bearer {token}'}).json()['assistant']


def test_a_member_makes_their_assistant_their_own_and_every_load_shows_it(marcel: AppDriver) -> None:
    juno = {'name': 'Juno', 'tone': 'playful', 'avatar': 'frog-00k8-0jeq'}

    answer = _change_assistant(marcel, {**juno, 'name': ' Juno '})

    assert (answer.status_code, answer.json()) == (200, juno)
    assert _assistant_shown(marcel) == juno
    assert _assistant_shown(marcel, 'ben-app-token') == {'name': 'Marcel', 'tone': 'plain', 'avatar': None}


def test_what_the_member_does_not_change_about_their_assistant_stays_as_it_was(marcel: AppDriver) -> None:
    _change_assistant(marcel, {'avatar': 'frog-00k8-0jeq'})
    _change_assistant(marcel, {'name': 'Juno'})
    _change_assistant(marcel, {'tone': 'warm'})

    juno = {'name': 'Juno', 'tone': 'warm', 'avatar': 'frog-00k8-0jeq'}
    assert _change_assistant(marcel, {}).json() == juno
    assert _change_assistant(marcel, {'name': None, 'tone': None, 'avatar': None}).json() == juno


@pytest.mark.parametrize(
    ('change', 'reason'),
    [
        ({'name': ''}, 'an assistant needs a name'),
        ({'name': '<system>'}, "an assistant's name cannot hold < or >"),
        ({'tone': 'grumpy'}, "unknown tone 'grumpy': use plain, warm or playful"),
        ({'tone': ''}, "unknown tone '': use plain, warm or playful"),
        ({'avatar': 'Frog'}, 'an avatar is a code like giraffe'),
    ],
)
def test_a_change_to_the_assistant_that_breaks_a_rule_is_refused_whole_with_the_reason(
    marcel: AppDriver, change: dict[str, object], reason: str
) -> None:
    before = _assistant_shown(marcel)

    answer = _change_assistant(marcel, {'name': 'Juno', 'tone': 'warm', 'avatar': 'duck-0000-0000', **change})

    assert (answer.status_code, answer.json()) == (422, {'detail': reason})
    assert _assistant_shown(marcel) == before


def test_a_member_changes_nothing_but_their_assistant(marcel: AppDriver) -> None:
    ann, ben = marcel.family.members()

    _change_assistant(marcel, {'name': 'Juno', 'role': 'owner', 'daily_budget_usd': '999'}, token='ben-app-token')

    assert marcel.family.members() == (ann, replace(ben, assistant=Assistant('Juno')))


def test_only_a_paired_phone_changes_an_assistant(marcel: AppDriver) -> None:
    assert marcel.client.patch('/assistant', json={'name': 'Juno'}).status_code == 401
    assert _change_assistant(marcel, {'name': 'Juno'}, token='nobodys').status_code == 401
    assert {member.assistant.name for member in marcel.family.members()} == {'Marcel'}


def test_a_new_avatar_is_not_told_to_the_model(marcel: AppDriver) -> None:
    """It changes a picture on the phone. Nothing sent to the model may change with it, or the prompt cache is lost."""
    # The second turn brings the memory along, once. The third is what an ordinary turn looks like.
    for text in ('Hello', 'Again', 'Before'):
        marcel.say('ann', text)
    instructions_before, before = marcel.model.sent[-1]

    assert _change_assistant(marcel, {'avatar': 'frog-00k8-0jeq'}).status_code == 200
    marcel.say('ann', 'After')

    instructions, after = marcel.model.sent[-1]
    assert instructions == instructions_before
    assert [type(part) for part in after[-1].parts] == [type(part) for part in before[-1].parts], 'a line was added'
    assert 'frog' not in (instructions or '') + ModelMessagesTypeAdapter.dump_json(after).decode()


def _stored(marcel: AppDriver, member: str) -> bytes:
    """The member's conversation exactly as the server keeps it."""
    conversation = asyncio.run(marcel.conversations.of(member).load(member, scope=member))
    assert conversation is not None
    return ModelMessagesTypeAdapter.dump_json(conversation.messages)


def test_a_rename_is_announced_in_the_conversation_and_what_was_sent_before_is_not_rewritten(
    marcel: AppDriver,
) -> None:
    """The prompt cache holds, and Claude accepts the stored conversation, only if what was sent stays as it was."""
    marcel.say('ann', 'Hello')
    marcel.say('ann', 'Who are you?')
    stored_before = _stored(marcel, 'ann')
    instructions_before, sent_before = marcel.model.sent[-1]
    assert 'Your name is Marcel. Your tone is plain:' in (instructions_before or '')

    marcel.family.change('ann', assistant_name='Juno', tone='playful')
    assert marcel.say('ann', 'And now?') == 'Heard 3. Last: And now?'

    instructions_after, sent_after = marcel.model.sent[-1]
    # The start of every request, the part the prompt cache holds, is byte for byte what it was.
    assert instructions_after == instructions_before
    assert ModelMessagesTypeAdapter.dump_json(sent_after[: len(sent_before)]) == ModelMessagesTypeAdapter.dump_json(
        sent_before
    )
    # So is the conversation as the server keeps it.
    assert _stored(marcel, 'ann').startswith(stored_before[:-1])
    # The new name reaches the model as a line added to the conversation, in the newest request only.
    newest = ModelMessagesTypeAdapter.dump_json(sent_after[-1:]).decode()
    assert 'Your name is Juno. Your tone is playful:' in newest
    assert 'Juno' not in ModelMessagesTypeAdapter.dump_json(sent_after[:-1]).decode()


def test_after_a_rename_the_new_name_is_announced_once_and_not_again(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    marcel.family.change('ann', assistant_name='Juno')
    marcel.say('ann', 'Renamed')

    marcel.say('ann', 'Still Juno?')

    _, sent = marcel.model.sent[-1]
    said = ModelMessagesTypeAdapter.dump_json(sent).decode()
    assert said.count('Your name is Juno.') == 1


def test_a_rename_in_one_members_conversation_leaves_anothers_alone(marcel: AppDriver) -> None:
    marcel.say('ben', 'Hello')
    marcel.family.change('ann', assistant_name='Juno')

    marcel.say('ben', 'Still Marcel?')

    instructions, sent = marcel.model.sent[-1]
    assert 'Your name is Marcel.' in (instructions or '')
    assert 'Juno' not in (instructions or '') + ModelMessagesTypeAdapter.dump_json(sent).decode()


def test_a_turn_stopped_by_the_per_turn_cap_is_not_called_todays_limit_and_can_be_tried_again() -> None:
    """The per-message dollar cap and the daily budget raise the same error; only the daily one is "today's limit".
    Between steps Marcel asks to go on at the cap instead (MAR-226); a look on the web can still reach it mid-step."""
    turn = SpendLimitExceeded("Budget 'turn' exhausted for this run: spent 0.02 of 0.01 USD.")
    daily = SpendLimitExceeded("Budget 'daily' exhausted for this day: spent 3 of 2.50 USD.")

    assert plainly(turn) == (
        'failed',
        'This needed more work than Marcel may do for one message, so it was stopped. '
        'Try again, or ask for less at once.',
    )
    assert plainly(daily) == ('daily_limit', "You have reached today's spending limit. A parent can raise it.")
