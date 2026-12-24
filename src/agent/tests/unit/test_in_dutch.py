"""MAR-250: what marcel-agent writes for the member comes in the language their phone asks for, English or Dutch.

The app sends `Accept-Language` with every request. The English is what it always was: the other tests check it
without the header, and these check it with `en` asked for as well.
"""

from collections.abc import Generator
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent import api, backup_watch, connections, errors, job_runs, jobs, pairing_page, push, task_watch
from marcel_agent.errors import TookTooLongError, plainly
from marcel_agent.jobs import Job
from marcel_agent.notes import Notes
from marcel_agent.push import PushAddress, PushAddresses
from tests.support.app_driver import AppDriver, events_in, start_marcel, turn_body
from tests.unit.test_backup_watch import Home
from tests.unit.test_files import streaming
from tests.unit.test_task_watch import Harry, phone_of, row

ANN = {'Authorization': 'Bearer ann-app-token'}
DUTCH = {'Accept-Language': 'nl-BE;q=1, en-BE;q=0.9'}
ENGLISH = {'Accept-Language': 'en-BE;q=1, nl-BE;q=0.9'}
BINS = 'Zet de vuilnisbakken buiten.'


# Every sentence in both languages: the Dutch the owner reads.

EVERY_SENTENCE = [
    (
        errors.TOOK_TOO_LONG,
        'Marcel took too long to answer and was stopped. Nothing from this turn was kept.',
        'Marcel deed er te lang over en is gestopt. Van dit antwoord is niets bewaard.',
    ),
    (
        errors.TOO_MUCH_FOR_ONE_MESSAGE,
        'This needed more work than Marcel may do for one message, so it was stopped. '
        'Try again, or ask for less at once.',
        'Dit vroeg meer werk dan Marcel voor één bericht mag doen, dus het is gestopt. '
        'Probeer opnieuw, of vraag minder tegelijk.',
    ),
    (
        errors.DAILY_LIMIT,
        "You have reached today's spending limit. A parent can raise it.",
        'Je hebt de uitgavenlimiet van vandaag bereikt. Een ouder kan ze verhogen.',
    ),
    (
        errors.FAILED,
        "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment.",
        'Er ging iets mis bij Marcel, dus dit bericht kreeg geen antwoord. Probeer het zo meteen opnieuw.',
    ),
    (
        api._HAD_BEFORE,
        'Marcel already has this message. Load the conversation to see it, or send it as a new message.',
        'Marcel heeft dit bericht al. Laad het gesprek om het te zien, of stuur het als een nieuw bericht.',
    ),
    (
        api._CANNOT_KEEP,
        'Marcel cannot keep track of messages right now, so this one was not answered. Try again later.',
        'Marcel kan nu geen berichten bijhouden, dus dit bericht kreeg geen antwoord. Probeer het later opnieuw.',
    ),
    (api._STILL_ANSWERING, 'Marcel is still answering your last message', 'Marcel is nog bezig met je vorige bericht'),
    (
        api._STILL_ANSWERING_ON_THE_SIDE,
        'Marcel is still answering your last message in this side chat',
        'Marcel is nog bezig met je vorige bericht in dit zijgesprek',
    ),
    (
        api._MAIN_STILL_ANSWERING,
        'Marcel is still answering in your conversation. Send it again when the answer is done.',
        'Marcel is nog aan het antwoorden in je gesprek. Stuur het opnieuw als dat antwoord klaar is.',
    ),
    (
        api._MAIN_WAITS_FOR_AN_ANSWER,
        'Your conversation is waiting for your answer to a question. Answer it, then send this again.',
        'Je gesprek wacht op je antwoord op een vraag. Beantwoord die, en stuur dit dan opnieuw.',
    ),
    (api._NO_SIDE_CHAT, 'There is no side chat with that id.', 'Er is geen zijgesprek met die id.'),
    (
        api._NO_SERVICE,
        'This family has no connection service set up, so there is nothing to sign in to or switch off.',
        'Deze familie heeft geen verbindingsdienst, dus er is niets om je bij aan te melden of uit te zetten.',
    ),
    (
        connections.SCREENS_NOT_ANSWERING,
        'The connection service is not answering right now. Nothing was changed. Try again in a moment.',
        'De verbindingsdienst antwoordt nu niet. Er is niets veranderd. Probeer het zo meteen opnieuw.',
    ),
    (
        connections.SCREENS_CANNOT_USE,
        'The connection service gave an answer Marcel could not use. Nothing is known to have changed. '
        'If it keeps happening, tell whoever looks after the family server.',
        'De verbindingsdienst gaf een antwoord waar Marcel niets mee kan. Voor zover bekend is er niets veranderd. '
        'Blijft het gebeuren, laat het dan weten aan wie de server van de familie beheert.',
    ),
    (connections.NO_SUCH_CONNECTION, 'There is no connection with that name.', 'Er is geen verbinding met die naam.'),
    (connections.NO_SUCH_ENTRY, 'There is no list or entry with that name.', 'Er is geen lijst of item met die naam.'),
    (push.ANSWERED, 'Answered your message.', 'Heeft je bericht beantwoord.'),
    (push.GO_ON, 'Open Marcel to go on.', 'Open Marcel om verder te gaan.'),
    (job_runs._ON_THE_PHONE[job_runs.JOB_DONE], 'Did something you asked for.', 'Heeft iets gedaan wat je vroeg.'),
    (
        job_runs._ON_THE_PHONE[job_runs.NEEDS_YOU],
        'Something you asked for needs you.',
        'Iets wat je vroeg, heeft jou nodig.',
    ),
    (
        job_runs._ON_THE_PHONE[job_runs.JOB_FAILED],
        'Something you asked for could not be done.',
        'Iets wat je vroeg, kon niet gebeuren.',
    ),
    (
        job_runs._ON_THE_PHONE[job_runs.JOB_UNSURE],
        'Something you asked for may not have been done.',
        'Iets wat je vroeg, is misschien niet gebeurd.',
    ),
    (
        backup_watch._LATE,
        'The nightly backup of {name} has not worked since {en}.',
        'De nachtelijke back-up van {name} werkt niet meer sinds {nl}.',
    ),
    (
        backup_watch._AGAIN,
        'The nightly backup of {name} works again.',
        'De nachtelijke back-up van {name} werkt weer.',
    ),
    (
        task_watch._SILENT,
        'The connection service {service} has not answered for an hour.',
        'De verbindingsdienst {service} antwoordt al een uur niet.',
    ),
    (
        task_watch._ANSWERS_AGAIN,
        'The connection service {service} answers again.',
        'De verbindingsdienst {service} antwoordt weer.',
    ),
]


@pytest.mark.parametrize(('said', 'english', 'dutch'), EVERY_SENTENCE)
def test_every_sentence_in_both_languages(said: Any, english: str, dutch: str) -> None:
    assert (said.in_('en'), said.in_('nl')) == (english, dutch)


# Turn errors, in both languages.


@pytest.mark.parametrize(
    ('error', 'code', 'sentence'),
    [
        (TookTooLongError(), 'took_too_long', errors.TOOK_TOO_LONG),
        (SpendLimitExceeded("Budget 'turn' of $1 is spent"), 'failed', errors.TOO_MUCH_FOR_ONE_MESSAGE),
        (SpendLimitExceeded("Budget 'daily' of $1 is spent"), 'daily_limit', errors.DAILY_LIMIT),
        (UsageLimitExceeded('anything else'), 'failed', errors.FAILED),
    ],
)
def test_a_turn_error_in_either_language(error: Exception, code: str, sentence: Any) -> None:
    assert plainly(error, 'nl') == (code, sentence.nl)
    assert plainly(error, 'en') == (code, sentence.en)
    assert plainly(error) == (code, sentence.en)


def test_a_turn_that_ran_out_of_time_keeps_its_english_text_for_the_log() -> None:
    assert str(TookTooLongError()) == errors.TOOK_TOO_LONG.en


def test_the_app_is_told_of_a_turn_error_in_its_language(marcel: AppDriver) -> None:
    marcel.family.change('ben', daily_budget_usd=Decimal('0'))
    for language, sentence in ((DUTCH, errors.DAILY_LIMIT.nl), (ENGLISH, errors.DAILY_LIMIT.en)):
        headers = {'Authorization': 'Bearer ben-app-token', **language}
        told = events_in(marcel.client.post('/agent', json=turn_body('Hallo'), headers=headers).text)[-1]
        assert (told['type'], told['code'], told['message']) == ('RUN_ERROR', 'daily_limit', sentence)


def test_a_failed_side_chat_turn_is_told_in_its_language_too(marcel: AppDriver) -> None:
    side_chat = marcel.start_side_chat('ann')
    marcel.model.break_next_reply()

    answer = marcel.client.post(f'/side-chats/{side_chat}/agent', json=turn_body('Hallo'), headers=ANN | DUTCH)

    assert events_in(answer.text)[-1]['message'] == errors.FAILED.nl


# Refusals, in both languages.


def test_a_refusal_comes_in_the_language_asked_for(marcel: AppDriver) -> None:
    dutch = marcel.client.get('/side-chats/nothing-here', headers=ANN | DUTCH)
    english = marcel.client.get('/side-chats/nothing-here', headers=ANN | ENGLISH)
    neither = marcel.client.get('/side-chats/nothing-here', headers=ANN)

    assert (dutch.status_code, dutch.json()) == (404, {'detail': api._NO_SIDE_CHAT.nl})
    assert english.json() == neither.json() == {'detail': api._NO_SIDE_CHAT.en}


def test_a_refusal_with_only_one_sentence_is_sent_as_it_is(marcel: AppDriver) -> None:
    refused = marcel.client.get('/conversation', headers=DUTCH)

    assert (refused.status_code, refused.json()) == (401, {'detail': 'unknown or missing app token'})


def test_a_refusal_keeps_its_headers(marcel: AppDriver) -> None:
    refused = marcel.client.delete('/conversation', headers=ANN | DUTCH)

    assert (refused.status_code, refused.json()) == (405, {'detail': 'Method Not Allowed'})
    assert refused.headers['allow'] == 'GET'


def test_a_message_sent_twice_is_refused_in_dutch(marcel: AppDriver) -> None:
    hello = turn_body('Hallo')
    assert marcel.client.post('/agent', json=hello, headers=ANN).status_code == 200
    assert marcel.client.post('/agent', json=turn_body('Iets anders'), headers=ANN).status_code == 200

    again = marcel.client.post('/agent', json=hello, headers=ANN | DUTCH)

    assert (again.status_code, again.json()) == (409, {'detail': api._HAD_BEFORE.nl})


# Job lines, in both languages.


def test_a_job_line_is_in_the_language_of_the_turn_that_added_it(marcel: AppDriver) -> None:
    call = ('schedule_job', {'instruction': BINS, 'first_time': '2026-12-21 08:00', 'repeat': 'weekly'})
    with marcel.agent.override(model=streaming(call)):
        events = events_in(marcel.client.post('/agent', json=turn_body('Graag'), headers=ANN | DUTCH).text)

    [line] = [event['content']['text'] for event in events if event.get('activityType') == 'job_change']
    assert line == f'Taak toegevoegd: elke maandag om 08:00, voor het eerst op maandag 21 december 2026. {BINS}'


def test_a_cancelled_job_line_is_in_dutch(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', BINS, datetime(2026, 12, 21, 8, 0), 'daily')
    with marcel.agent.override(model=streaming(('cancel_job', {'job_id': job.id}))):
        events = events_in(marcel.client.post('/agent', json=turn_body('Stop'), headers=ANN | DUTCH).text)

    [line] = [event['content']['text'] for event in events if event.get('activityType') == 'job_change']
    assert line == f'Taak geschrapt: elke dag om 08:00. {BINS}'


@pytest.mark.parametrize(
    ('repeat', 'english', 'dutch'),
    [
        (
            'once',
            'Job added: once, on Monday 21 December 2026 at 08:00. {i}',
            'Taak toegevoegd: één keer, op maandag 21 december 2026 om 08:00. {i}',
        ),
        (
            'daily',
            'Job added: every day at 08:00, first on Monday 21 December 2026. {i}',
            'Taak toegevoegd: elke dag om 08:00, voor het eerst op maandag 21 december 2026. {i}',
        ),
        (
            'weekly',
            'Job added: every Monday at 08:00, first on Monday 21 December 2026. {i}',
            'Taak toegevoegd: elke maandag om 08:00, voor het eerst op maandag 21 december 2026. {i}',
        ),
    ],
)
def test_each_kind_of_job_line_in_both_languages(repeat: jobs.Repeat, english: str, dutch: str) -> None:
    job = Job('j1', BINS, datetime(2026, 12, 21, 8, 0), repeat)

    assert job.added('en') == job.added() == english.format(i=BINS)
    assert job.added('nl') == dutch.format(i=BINS)


def test_a_cancelled_job_once_in_both_languages() -> None:
    job = Job('j1', '{not a place}', datetime(2026, 12, 21, 8, 0), 'once')

    assert job.cancelled() == 'Job cancelled: once, on Monday 21 December 2026 at 08:00. {not a place}'
    assert job.cancelled('nl') == 'Taak geschrapt: één keer, op maandag 21 december 2026 om 08:00. {not a place}'
    # What the model reads stays English.
    assert job.listed() == 'j1: once, on Monday 21 December 2026 at 08:00. {not a place}'


# Notifications, in both languages.


def give_address(marcel: AppDriver, language: dict[str, str], member: str = 'ann') -> None:
    headers = {'Authorization': f'Bearer {member}-app-token', **language}
    given = marcel.client.put('/push', json={'address': phone_of(member), 'sandbox': True}, headers=headers)
    assert given.status_code == 204, given.text


def test_a_notification_is_in_the_language_the_phone_gave_with_its_address(marcel: AppDriver) -> None:
    give_address(marcel, DUTCH)

    marcel.say_and_lose_the_connection('ann', 'Plan mijn week')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(PushAddress(phone_of('ann'), sandbox=True, language='nl'), 'Marcel', push.ANSWERED.nl)]


def test_a_phone_that_asks_for_english_again_is_told_in_english(marcel: AppDriver) -> None:
    give_address(marcel, DUTCH)
    give_address(marcel, ENGLISH)

    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert [body for _, _, body in marcel.pushed] == [push.ANSWERED.en]


def test_the_language_is_kept_with_the_address_across_a_restart(tmp_path: Path) -> None:
    dutch = PushAddress('a1' * 32, sandbox=False, language='nl')
    PushAddresses(tmp_path / 'push.json').keep('ann', dutch, token_sha256='t1')

    assert PushAddresses(tmp_path / 'push.json').of('ann', token_sha256='t1') == dutch


def test_an_address_kept_before_there_was_dutch_is_told_in_english(tmp_path: Path) -> None:
    (tmp_path / 'push.json').write_text('{"ann": {"address": "a1", "sandbox": true, "token_sha256": "t1"}}')

    assert PushAddresses(tmp_path / 'push.json').of('ann', token_sha256='t1') == PushAddress('a1', sandbox=True)


def test_a_job_that_ran_is_told_on_the_phone_in_dutch(marcel: AppDriver) -> None:
    give_address(marcel, DUTCH)
    marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'once')

    marcel.run_due_jobs()

    assert [body for _, _, body in marcel.pushed] == ['Heeft iets gedaan wat je vroeg.']


@pytest.fixture
def harry() -> Harry:
    return Harry()


@pytest.fixture
def marcel_with_harry(harry: Harry) -> Generator[AppDriver]:
    with start_marcel(kit=harry.service) as driver:
        give_address(driver, DUTCH)
        yield driver


def test_the_owner_is_told_of_a_failing_task_in_dutch(marcel_with_harry: AppDriver, harry: Harry) -> None:
    marcel = marcel_with_harry
    harry.rows = [row(failed=3, success=marcel.clock.now), row(failed=3, member='ben')]
    marcel.look_at_the_tasks()
    harry.rows = [row(success=marcel.clock.now), row(success=marcel.clock.now, member='ben')]
    marcel.look_at_the_tasks()

    assert sorted(body for _, _, body in marcel.pushed) == [
        'De achtergrondtaak bank_fetch van harry blijft mislukken.',
        'De achtergrondtaak bank_fetch van harry werkt weer.',
        'De achtergrondtaak mail_sync van harry blijft mislukken voor een gezinslid.',
        'De achtergrondtaak mail_sync van harry werkt weer voor een gezinslid.',
    ]


def test_the_owner_is_told_of_a_silent_service_in_dutch(marcel_with_harry: AppDriver, harry: Harry) -> None:
    marcel = marcel_with_harry
    harry.instead = httpx2.ConnectError('down')
    marcel.look_at_the_tasks()
    marcel.clock.passes(hours=1)
    marcel.look_at_the_tasks()
    harry.instead = None
    marcel.look_at_the_tasks()

    assert [body for _, _, body in marcel.pushed] == [
        'De verbindingsdienst harry antwoordt al een uur niet.',
        'De verbindingsdienst harry antwoordt weer.',
    ]


def test_a_notice_kept_before_there_was_dutch_is_told_in_english() -> None:
    kept = task_watch._Notice(owner='ann', body='The connection service harry answers again.')

    assert kept.said().in_('nl') == 'The connection service harry answers again.'


@pytest.mark.anyio
async def test_the_owner_is_told_of_a_late_backup_in_dutch(tmp_path: Path) -> None:
    home = Home(tmp_path)
    [ann] = [member for member in home.family.members() if member.id == 'ann']
    dutch = PushAddress('ann-phone', sandbox=True, language='nl')
    PushAddresses(home.data / 'push.json').keep('ann', dutch, token_sha256=ann.token_sha256)
    home.copy(hours_ago=27)
    await home.watch().look()
    home.copy(hours_ago=1)
    await home.watch().look()

    assert home.told() == [
        ('ann-phone', 'Marcel', 'De nachtelijke back-up van Marcel werkt niet meer sinds zaterdag 12 december.'),
        ('ann-phone', 'Marcel', 'De nachtelijke back-up van Marcel werkt weer.'),
    ]


# The pairing page, in both languages.


def test_the_pairing_page_is_in_the_browsers_language(marcel: AppDriver) -> None:
    dutch = marcel.client.get('/pair', headers=DUTCH)
    english = marcel.client.get('/pair', headers={'Accept-Language': 'en'})

    assert '<html lang="nl">' in dutch.text
    assert '<h1>Open de Marcel-app en plak deze link</h1>' in dutch.text
    assert '<p>Het is de link waarop je tikte om hier te komen.</p>' in dutch.text
    assert '<html lang="en">' in english.text
    assert '<h1>Open the Marcel app and paste this link</h1>' in english.text
    assert '<p>It is the link you tapped to get here.</p>' in english.text
    assert dutch.headers['Vary'] == 'Accept-Language'
    assert dutch.headers['Content-Security-Policy'] == "default-src 'none'; style-src 'unsafe-inline'"


def test_the_pairing_page_keeps_its_style_whole() -> None:
    page = pairing_page.page('nl')

    assert ':root { color-scheme: light dark; font: 100%/1.5 system-ui, sans-serif; }' in page
    assert 'h1 { font-size: 1.5rem; line-height: 1.3; }' in page
    assert '{{' not in page


# The connection screens, in both languages.


@pytest.fixture
def kit_requests() -> list[httpx2.Request]:
    return []


@pytest.fixture
def marcel_with_a_kit(kit_requests: list[httpx2.Request]) -> Generator[AppDriver]:
    def answer(request: httpx2.Request) -> httpx2.Response:
        kit_requests.append(request)
        if request.url.path.endswith('sign-in'):
            raise httpx2.ConnectError('down')
        return httpx2.Response(500 if request.method == 'POST' else 200, json={'connections': []})

    def service(notes: Notes) -> connections.KitService:
        return connections.KitService(
            'http://127.0.0.1:9/mcp', service='our-family', notes=notes, transport=httpx2.MockTransport(answer)
        )

    with start_marcel(kit=service) as driver:
        yield driver


def test_the_members_language_goes_on_to_the_connection_service(
    marcel_with_a_kit: AppDriver, kit_requests: list[httpx2.Request]
) -> None:
    marcel_with_a_kit.client.get('/connections', headers=ANN | DUTCH)
    marcel_with_a_kit.client.get('/connections', headers=ANN)

    assert [request.headers['Accept-Language'] for request in kit_requests] == ['nl', 'en']
    assert kit_requests[0].headers['Content-Type'] == 'application/json'


def test_the_connection_screens_own_sentences_are_in_dutch(marcel_with_a_kit: AppDriver) -> None:
    client = marcel_with_a_kit.client
    not_answering = client.post('/connections/vault/sign-in', json={}, headers=ANN | DUTCH)
    cannot_use = client.post('/connections/vault/switch-off', json={}, headers=ANN | DUTCH)
    no_such = client.post('/connections/No-Such/sign-in', json={}, headers=ANN | DUTCH)
    no_entry = client.post('/connections/vault/lists/keys/entries/X!/remove', json={}, headers=ANN | DUTCH)

    assert (not_answering.status_code, not_answering.json()) == (503, {'error': connections.SCREENS_NOT_ANSWERING.nl})
    assert (cannot_use.status_code, cannot_use.json()) == (503, {'error': connections.SCREENS_CANNOT_USE.nl})
    assert (no_such.status_code, no_such.json()) == (404, {'error': connections.NO_SUCH_CONNECTION.nl})
    assert (no_entry.status_code, no_entry.json()) == (404, {'error': connections.NO_SUCH_ENTRY.nl})


def test_without_a_connection_service_it_says_so_in_dutch(marcel: AppDriver) -> None:
    refused = marcel.client.post('/connections/vault/sign-in', json={}, headers=ANN | DUTCH)

    assert (refused.status_code, refused.json()) == (404, {'error': api._NO_SERVICE.nl})
