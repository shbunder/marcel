"""MAR-250: what marcel-agent writes for the member comes in the language their phone asks for, English or Dutch.

The app sends `Accept-Language` with every request. The English is what it always was: the other tests check it
without the header, and these check it with `en` asked for as well.
"""

import functools
import json
import re
from collections.abc import Generator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
import pytest
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    ModelSource,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import FunctionModel
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent import (
    api,
    attachments,
    backup_watch,
    connections,
    cut_off,
    errors,
    history,
    introduction,
    job_runs,
    jobs,
    pairing_page,
    push,
    task_watch,
)
from marcel_agent.at_the_limit import GO_ON
from marcel_agent.config import Settings
from marcel_agent.errors import TookTooLongError, after_a_yes, plainly
from marcel_agent.family import Member, Phone
from marcel_agent.jobs import Job
from marcel_agent.outside import OUTSIDE_CONTENT
from marcel_agent.proofs import Proofs
from marcel_agent.push import PushAddress, PushAddresses
from marcel_agent.questions import MARCELS_OWN_QUESTIONS, own_card
from tests.support import app_driver
from tests.support.app_driver import AppDriver, events_in, start_marcel, turn_body
from tests.unit.test_at_the_limit import TINY, Work, working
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
        api._KEPT_AFTER_TOO_LONG,
        'Marcel took too long to answer and was stopped. What it did and wrote so far is kept.',
        'Marcel deed er te lang over en is gestopt. Wat hij tot nu toe deed en schreef, is bewaard.',
    ),
    (
        api._SIDE_CHAT_TOOK_TOO_LONG,
        'Marcel took too long to answer and was stopped. Its words were not kept, and what it did may have been done.',
        'Marcel deed er te lang over en is gestopt. Zijn woorden zijn niet bewaard, en wat hij deed kan gedaan zijn.',
    ),
    (
        errors.NOT_FINISHED,
        "Something went wrong on Marcel's side, so this was not finished.",
        'Er ging iets mis bij Marcel, dus dit is niet afgemaakt.',
    ),
    (
        errors.MAY_HAVE_BEEN_DONE,
        'What you said yes to may have been done, and it will not be done again.',
        'Waar je ja op zei, kan gedaan zijn, en het wordt niet nog eens gedaan.',
    ),
    (
        api._ANSWER_HAD_BEFORE,
        'Marcel already acted on a yes to this, and what it was for may have been done. '
        'This answer was not carried out.',
        'Marcel heeft al gedaan wat je hier ja op zei, en dat kan gebeurd zijn. Dit antwoord is niet uitgevoerd.',
    ),
    (
        api._NOT_WAITED_FOR,
        'Marcel no longer waits for this answer. Load the conversation to see what was answered.',
        'Marcel wacht niet meer op dit antwoord. Laad het gesprek om te zien wat er geantwoord is.',
    ),
    (api._NO_SUCH_FILE, 'There is no such photo or file.', 'Die foto of dat bestand bestaat niet.'),
    (
        attachments.TOO_LARGE,
        'This file is larger than 5 MB, so Marcel cannot take it. Send a smaller one.',
        'Dit bestand is groter dan 5 MB, dus Marcel kan het niet aannemen. Stuur een kleiner bestand.',
    ),
    (
        attachments.TOO_MANY,
        'A message can carry at most 5 photos or files. Send the rest in another one.',
        "Een bericht kan hoogstens 5 foto's of bestanden meenemen. Stuur de rest in een volgend bericht.",
    ),
    (
        attachments.UNKNOWN_KIND,
        'Marcel takes photos (JPEG, PNG, GIF or WebP) and PDF files. This one is another kind, so it was not sent.',
        "Marcel neemt foto's (JPEG, PNG, GIF of WebP) en pdf-bestanden aan. Dit is een andere soort, dus het is niet "
        'verstuurd.',
    ),
    (
        attachments.TOO_LONG,
        'This message is longer than Marcel can read at once, about 4 MB of text. Send it in shorter parts.',
        'Dit bericht is langer dan Marcel in één keer kan lezen, ongeveer 4 MB tekst. Stuur het in kortere delen.',
    ),
    (
        attachments.UNREADABLE,
        'This photo or file could not be read, so it was not sent. Try it again.',
        'Deze foto of dit bestand kon niet gelezen worden, dus het is niet verstuurd. Probeer het opnieuw.',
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
        'Dit gezin heeft geen verbindingsdienst, dus er is niets om je bij aan te melden of uit te zetten.',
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
        'Blijft het gebeuren, laat het dan weten aan wie Marcel thuis beheert.',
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
        (TookTooLongError(api._SIDE_CHAT_TOOK_TOO_LONG), 'took_too_long', api._SIDE_CHAT_TOOK_TOO_LONG),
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
    assert str(TookTooLongError(api._SIDE_CHAT_TOOK_TOO_LONG)) == api._SIDE_CHAT_TOOK_TOO_LONG.en


@pytest.mark.parametrize(
    ('names', 'english', 'dutch'),
    [
        ([], '', ''),
        (
            ['find_it'],
            ' This step did not finish, so it is not known whether they were done: find it.',
            ' Deze stap is niet afgemaakt, dus het is niet bekend of hij gedaan is: find it.',
        ),
        (
            ['find_it', 'read_it', 'find_it'],
            ' These steps did not finish, so it is not known whether they were done: find it, read it.',
            ' Deze stappen zijn niet afgemaakt, dus het is niet bekend of ze gedaan zijn: find it, read it.',
        ),
    ],
)
def test_a_turn_that_ran_out_of_time_names_its_hung_steps_in_both_languages(
    names: list[str], english: str, dutch: str
) -> None:
    hung = [ToolCallPart(name, {}) for name in names]

    said = api._took_too_long_and_kept(hung)

    assert said.en == api._KEPT_AFTER_TOO_LONG.en + english
    assert said.nl == api._KEPT_AFTER_TOO_LONG.nl + dutch


def test_after_a_yes_the_error_says_the_yes_may_have_been_done_in_both_languages() -> None:
    failed = after_a_yes(errors.FAILED)
    limit = after_a_yes(errors.DAILY_LIMIT)

    assert failed.en == f'{errors.NOT_FINISHED.en} {errors.MAY_HAVE_BEEN_DONE.en}'
    assert failed.nl == f'{errors.NOT_FINISHED.nl} {errors.MAY_HAVE_BEEN_DONE.nl}'
    assert limit.nl == f'{errors.DAILY_LIMIT.nl} {errors.MAY_HAVE_BEEN_DONE.nl}'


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
        (
            'weekdays',
            'Job added: every weekday at 08:00, first on Monday 21 December 2026. {i}',
            'Taak toegevoegd: elke werkdag om 08:00, voor het eerst op maandag 21 december 2026. {i}',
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


def test_a_family_job_line_in_both_languages() -> None:
    job = Job('j1', BINS, datetime(2026, 12, 21, 8, 0), 'daily', by='ann')

    assert job.added() == f'Family job added: every day at 08:00, first on Monday 21 December 2026. {BINS}'
    assert (
        job.added('nl')
        == f'Gezinstaak toegevoegd: elke dag om 08:00, voor het eerst op maandag 21 december 2026. {BINS}'
    )
    assert job.cancelled() == f'Family job cancelled: every day at 08:00. {BINS}'
    assert job.cancelled('nl') == f'Gezinstaak geschrapt: elke dag om 08:00. {BINS}'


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


def ann_with_phones(*token_sha256: str) -> Member:
    return Member(
        id='ann', name='Ann', role='owner', phones=tuple(Phone(str(i), t) for i, t in enumerate(token_sha256))
    )


def test_the_language_is_kept_with_the_address_across_a_restart(tmp_path: Path) -> None:
    dutch = PushAddress('a1' * 32, sandbox=False, language='nl')
    PushAddresses(tmp_path / 'push.json').keep('ann', dutch, token_sha256='t1')

    assert PushAddresses(tmp_path / 'push.json').of(ann_with_phones('t1')) == {'t1': dutch}


def test_each_phone_of_a_member_keeps_its_own_language(tmp_path: Path) -> None:
    addresses = PushAddresses(tmp_path / 'push.json')
    dutch = PushAddress('a1', sandbox=True, language='nl')
    english = PushAddress('a2', sandbox=True, language='en')
    addresses.keep('ann', dutch, token_sha256='t1')
    addresses.keep('ann', english, token_sha256='t2')

    assert addresses.of(ann_with_phones('t1', 't2')) == {'t1': dutch, 't2': english}


@pytest.mark.parametrize(
    'kept',
    [
        '{"ann": {"address": "a1", "sandbox": true, "token_sha256": "t1"}}',
        '{"t1": {"member": "ann", "address": "a1", "sandbox": true}}',
    ],
)
def test_an_address_kept_before_there_was_dutch_is_told_in_english(tmp_path: Path, kept: str) -> None:
    (tmp_path / 'push.json').write_text(kept)

    assert PushAddresses(tmp_path / 'push.json').of(ann_with_phones('t1')) == {'t1': PushAddress('a1', sandbox=True)}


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
    PushAddresses(home.data / 'push.json').keep('ann', dutch, token_sha256=ann.phones[0].token_sha256)
    home.copy(hours_ago=27)
    await home.watch().look()
    home.copy(hours_ago=1)
    await home.watch().look()

    assert home.told() == [
        ('ann-phone', 'Marcel', 'De nachtelijke back-up van Marcel werkt niet meer sinds zaterdag 12 december.'),
        ('ann-phone', 'Marcel', 'De nachtelijke back-up van Marcel werkt weer.'),
    ]


# The assistant's introduction, in both languages.


def introduced(marcel: AppDriver, language: dict[str, str]) -> str:
    response = marcel.client.post('/assistant/introduction', headers=ANN | language)
    assert response.status_code == 201, response.text
    return response.json()['content']


def test_the_introduction_is_in_the_language_of_the_phone_that_finished_create_your_marcel(marcel: AppDriver) -> None:
    assert introduced(marcel, DUTCH) == (
        'Hoi, ik ben Marcel, je eigen assistent. Ik onthoud wat je me vertelt, en ik vraag het voor ik iets voor je '
        'verander.\n'
        'Om te beginnen: tik bovenaan op mijn afbeelding en open Verbindingen, dan kan ik helpen met alles wat je daar '
        'verbindt.'
    )


def test_the_introduction_in_english_is_as_it_was(marcel: AppDriver) -> None:
    assert introduced(marcel, ENGLISH) == introduction.words('Marcel', None)
    assert introduction.words('Marcel', None).startswith("Hi, I'm Marcel, your own assistant.")


def test_the_introduction_names_a_connection_that_is_on_in_dutch() -> None:
    said = introduction.words('Mar{cel}', 'Ag{enda}', 'nl')

    assert said == (
        'Hoi, ik ben Mar{cel}, je eigen assistent. Ik onthoud wat je me vertelt, en ik vraag het voor ik iets voor je '
        'verander.\nAg{enda} is al verbonden, dus je kunt me er meteen iets over vragen.'
    )
    assert introduction.words('Marcel', 'Agenda').endswith(
        '\nAgenda is connected already, so you can ask me about it right away.'
    )


# A reply cut off by a restart, in both languages.


@pytest.mark.parametrize(
    ('language', 'line', 'pushed'),
    [
        (
            'nl',
            r'Mijn antwoord op je bericht van \w+dag \d+ \w+ om \d\d:\d\d is afgebroken doordat de server thuis '
            r'opnieuw opstartte, dus wat je vroeg, is misschien wel en misschien niet gedaan\.',
            'Een antwoord aan jou is afgebroken.',
        ),
        (
            'en',
            r'My reply to your message of \w+day \d+ \w+ at \d\d:\d\d was cut off by a restart of the home server, '
            r'so what you asked may or may not have been done\.',
            'A reply to you was cut off.',
        ),
    ],
)
def test_a_reply_cut_off_by_a_restart_is_told_in_the_language_of_its_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, language: str, line: str, pushed: str
) -> None:
    monkeypatch.setattr(app_driver, 'members_folder', lambda: tmp_path)
    with start_marcel() as before:
        before.say_and_lose_the_connection('ann', 'Bel de loodgieter', marcel_finishes=False, language=language)
        with start_marcel() as restarted:
            give_address(restarted, {'Accept-Language': language})
            portal = restarted.client.portal
            assert portal is not None
            kept = portal.call(restarted.conversations.of('ann').load, 'ann')
            assert kept is not None
            [told] = [found.content for message in kept.messages if (found := cut_off.cut_off_in(message))]
            assert re.fullmatch(line, told), told
            restarted.look_at_the_cut_offs()
            assert [body for _, _, body in restarted.pushed] == [pushed]


def test_a_turn_kept_before_there_was_dutch_is_told_in_english() -> None:
    [begun] = cut_off._KEPT.validate_json('[{"run": "r1", "at": "2026-12-21T08:00:00Z"}]')

    assert begun.language == 'en'


def test_a_reply_after_a_yes_cut_off_by_a_restart_in_dutch() -> None:
    at = datetime(2026, 12, 21, 8, 0, tzinfo=UTC)
    turns = cut_off.CutOffTurns.__new__(cut_off.CutOffTurns)
    turns.zone = ZoneInfo('Europe/Brussels')

    said = turns._line(cut_off.Begun(run='r1', at=at, yes=True, language='nl'))

    assert said == (
        'Mijn antwoord op je ja van maandag 21 december om 09:00 is afgebroken doordat de server thuis opnieuw '
        'opstartte, dus waar je ja op zei, kan gedaan zijn, en het wordt niet nog eens gedaan.'
    )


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


def test_without_the_owners_line_nothing_stands_after_the_page_says_where_the_link_came_from() -> None:
    assert '<p>Het is de link waarop je tikte om hier te komen.</p>\n</main>' in pairing_page.page('  ', 'nl')


def test_a_refusal_of_a_photo_keeps_its_english_for_the_log() -> None:
    refused = attachments.RefusedError(413, attachments.TOO_LARGE)

    assert (str(refused), refused.status, refused.said) == (attachments.TOO_LARGE.en, 413, attachments.TOO_LARGE)


def test_the_owners_line_on_getting_the_app_stands_as_written_in_either_language() -> None:
    page = pairing_page.page('Ask Ann for <the app>', 'nl')

    assert '<h1>Open de Marcel-app en plak deze link</h1>' in page
    assert '<p>Ask Ann for &lt;the app&gt;</p>\n</main>' in page


def test_the_pairing_page_keeps_its_style_whole() -> None:
    page = pairing_page.page('', 'nl')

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

    def service(proofs: Proofs) -> connections.KitService:
        return connections.KitService(
            'http://127.0.0.1:9/mcp', service='our-family', proofs=proofs, transport=httpx2.MockTransport(answer)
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


# MAR-355: Marcel's own question cards, the question at a message's limit, and the notes of jobs.

OWN_QUESTIONS = [
    ('write_memory', 'Keep this in your memory?', 'Keep it', 'Dit in je geheugen bewaren?', 'Bewaar het'),
    ('delete_memory', 'Take this out of your memory?', 'Take it out', 'Dit uit je geheugen halen?', 'Haal het eruit'),
    ('phone_location', 'Look where this phone is?', 'Look', 'Kijken waar deze telefoon is?', 'Kijk'),
    (
        'phone_calendar',
        'Look in your calendar and reminders?',
        'Look',
        'In je agenda en herinneringen kijken?',
        'Kijk',
    ),
    ('phone_contacts', 'Look in your contacts?', 'Look', 'In je contacten kijken?', 'Kijk'),
    (
        'schedule_job',
        'Make this job, which runs later on its own?',
        'Make it',
        'Deze taak maken, die later vanzelf loopt?',
        'Maak het',
    ),
    (
        GO_ON,
        'This is taking more than usual. Shall I go on?',
        None,
        'Dit duurt langer dan gewoonlijk. Zal ik doorgaan?',
        None,
    ),
]


@pytest.mark.parametrize(('tool', 'english', 'button', 'dutch', 'knop'), OWN_QUESTIONS)
def test_each_of_marcels_own_questions_in_both_languages(
    tool: str, english: str, button: str | None, dutch: str, knop: str | None
) -> None:
    details = [{'name': 'note', 'value': 'Tulpen'}]

    assert own_card(tool, {'note': 'Tulpen'}) == {'says': [{'words': english}], 'button': button, 'details': details}
    assert own_card(tool, {'note': 'Tulpen'}, 'en') == own_card(tool, {'note': 'Tulpen'})
    assert own_card(tool, {'note': 'Tulpen'}, 'nl') == {'says': [{'words': dutch}], 'button': knop, 'details': details}


def test_every_tool_with_words_of_marcels_own_is_in_the_list() -> None:
    assert sorted(MARCELS_OWN_QUESTIONS) == sorted(tool for tool, *_ in OWN_QUESTIONS)


def test_a_tool_nobody_put_in_words_is_asked_about_in_dutch_by_its_name() -> None:
    assert own_card('mail_search', {}, 'nl')['says'] == [
        {'words': 'Nu '},
        {'value': 'mail_search'},
        {'words': ' gebruiken?'},
    ]
    assert own_card('mail_search', {}, 'en')['says'] == [
        {'words': 'Use '},
        {'value': 'mail_search'},
        {'words': ' now?'},
    ]


def test_the_question_to_go_on_with_a_task_is_in_dutch_without_a_card_too() -> None:
    asked = connections.tasks_question([], {}, 'nl')

    assert asked['undeclared'] == 'Dit duurt langer dan gewoonlijk. Zal ik doorgaan?'
    assert asked['card']['says'] == [{'words': 'Dit duurt langer dan gewoonlijk. Zal ik doorgaan?'}]
    assert connections.tasks_question([], {})['undeclared'] == 'This is taking more than usual. Shall I go on?'


def _after_a_page_marcel_asks_to_keep_a_note(marcel: AppDriver) -> None:
    page = ToolReturnPart('fetch', 'A page', tool_call_id='c1', metadata={OUTSIDE_CONTENT: True})
    kept = Conversation(
        conversation_id='ann',
        messages=[
            ModelRequest(parts=[UserPromptPart('Read this')]),
            ModelResponse(parts=[ToolCallPart('fetch', {}, tool_call_id='c1')]),
            ModelRequest(parts=[page]),
            ModelResponse(parts=[ToolCallPart('write_memory', {'content': 'Tulips'}, tool_call_id='c2')]),
        ],
    )
    portal = marcel.client.portal
    assert portal is not None
    portal.call(functools.partial(marcel.conversations.of('ann').save, kept, scope='ann'))


@pytest.mark.parametrize(
    ('language', 'says', 'button'),
    [(DUTCH, 'Dit in je geheugen bewaren?', 'Bewaar het'), (ENGLISH, 'Keep this in your memory?', 'Keep it')],
)
def test_a_card_kept_in_the_conversation_opens_in_the_language_of_the_load(
    marcel: AppDriver, language: dict[str, str], says: str, button: str
) -> None:
    _after_a_page_marcel_asks_to_keep_a_note(marcel)

    newest = marcel.client.get('/conversation', headers={**ANN, **language}).json()
    [card] = newest['questions']

    assert (card['says'], card['button'], card['answer']) == ([{'words': says}], button, None)


def test_the_question_at_a_messages_limit_comes_in_dutch_live_and_after_a_load() -> None:
    work = Work()
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        response = marcel.client.post('/agent', json=turn_body('Zoek het allemaal'), headers={**ANN, **DUTCH})
        assert response.status_code == 200, response.text
        marcel.saw('ann', response.text)
        in_dutch = marcel.client.get('/conversation', headers={**ANN, **DUTCH}).json()['questions']
        in_english = marcel.client.get('/conversation', headers={**ANN, **ENGLISH}).json()['questions']

    [question] = events_in(response.text)[-1]['outcome']['interrupts']
    assert question['metadata']['card']['says'] == [{'words': 'Dit duurt langer dan gewoonlijk. Zal ik doorgaan?'}]
    assert [card['says'] for card in in_dutch] == [[{'words': 'Dit duurt langer dan gewoonlijk. Zal ik doorgaan?'}]]
    assert [card['says'] for card in in_english] == [[{'words': 'This is taking more than usual. Shall I go on?'}]]


def _notes_in(messages: list[dict[str, Any]]) -> list[str]:
    return [message['content']['text'] for message in messages if message.get('activityType') == 'job_note']


def _job_notes(marcel: AppDriver, language: dict[str, str]) -> list[str]:
    return _notes_in(marcel.client.get('/conversation', headers={**ANN, **language}).json()['messages'])


def _notes_the_model_reads(marcel: AppDriver) -> list[str]:
    portal = marcel.client.portal
    assert portal is not None
    kept = portal.call(functools.partial(marcel.conversations.of('ann').load, 'ann', scope='ann'))
    assert kept is not None
    return [note.content for message in kept.messages if (note := job_runs.job_note_in(message))]


def test_a_missed_job_is_noted_in_the_language_of_the_load_and_in_english_for_the_model(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'daily')
    marcel.clock.passes(hours=3, minutes=1)

    marcel.run_due_jobs()

    english = f'This job was missed: it was due on Sunday 13 December at 09:00. {BINS}'
    assert _job_notes(marcel, DUTCH) == [f'Deze taak is gemist: hij stond op zondag 13 december om 09:00. {BINS}']
    assert _job_notes(marcel, ENGLISH) == [english]
    assert _notes_the_model_reads(marcel) == [english]


def test_a_job_cut_off_by_a_restart_is_noted_in_dutch(marcel: AppDriver) -> None:
    marcel.jobs.start('ann', marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'once'))

    marcel.run_due_jobs()

    assert _job_notes(marcel, DUTCH) == [
        'Deze taak is begonnen, maar het antwoord kon niet bewaard worden, dus het is niet zeker of hij gedaan is: '
        f'{BINS}'
    ]
    assert _notes_the_model_reads(marcel) == [
        f'This job was started, but its answer could not be kept, so it may or may not have been done: {BINS}'
    ]


def test_a_job_that_failed_is_noted_in_dutch_also_while_it_waits_for_the_conversation(marcel: AppDriver) -> None:
    def goes_away(messages: list[Any], info: Any) -> Any:
        raise RuntimeError('the model went away')

    marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'once')
    with marcel.agent.override(model=FunctionModel(goes_away)), marcel.server.state.turns.kept_busy('ann'):
        # A turn of Ann's runs: the note waits on the job list, and the app is shown it from there.
        marcel.run_due_jobs()
        waiting = _job_notes(marcel, DUTCH)
    marcel.run_due_jobs()

    assert waiting == [f'Deze taak kon deze keer niet gedaan worden: {BINS}']
    assert _job_notes(marcel, DUTCH) == [f'Deze taak kon deze keer niet gedaan worden: {BINS}']
    assert _job_notes(marcel, ENGLISH) == [f'This job could not be done this time: {BINS}']


def test_a_job_stopped_at_its_limit_names_the_job_in_dutch() -> None:
    with working(Work(), Settings(max_usd_per_job=TINY)) as marcel:
        marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'once')
        marcel.run_due_jobs()
        [dutch], [english] = _job_notes(marcel, DUTCH), _job_notes(marcel, ENGLISH)
        read = _notes_the_model_reads(marcel)

    how_far, _, job = english.partition(' The job was: ')
    assert how_far.startswith('I stopped before I was done')
    assert job == BINS
    assert dutch == f'{how_far} De taak was: {BINS}'
    assert read == [english]


MISSED = {
    'nl': f'Deze taak is gemist: hij stond op zondag 13 december om 09:00. {BINS}',
    'en': f'This job was missed: it was due on Sunday 13 December at 09:00. {BINS}',
}


def _a_job_is_missed(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'once')
    marcel.clock.passes(hours=3, minutes=1)
    marcel.run_due_jobs()


@pytest.mark.parametrize(('language', 'note'), [(DUTCH, MISSED['nl']), (ENGLISH, MISSED['en'])])
def test_a_job_note_on_an_older_page_is_in_the_language_of_the_load(
    marcel: AppDriver, language: dict[str, str], note: str
) -> None:
    _a_job_is_missed(marcel)
    marcel.say('ann', 'Hello')

    newest = marcel.client.get('/conversation?limit=2', headers={**ANN, **language}).json()
    older = marcel.client.get(f'/conversation?before={newest["older"]}', headers={**ANN, **language}).json()

    assert _notes_in(newest['messages']) == []
    assert _notes_in(older['messages']) == [note]


@pytest.mark.parametrize(
    ('language', 'says', 'button'),
    [(DUTCH, 'Dit in je geheugen bewaren?', 'Bewaar het'), (ENGLISH, 'Keep this in your memory?', 'Keep it')],
)
def test_a_card_on_an_older_page_is_in_the_language_of_the_load(
    marcel: AppDriver, language: dict[str, str], says: str, button: str
) -> None:
    _after_a_page_marcel_asks_to_keep_a_note(marcel)
    marcel.say('ann', 'Never mind')

    newest = marcel.client.get('/conversation?limit=1', headers={**ANN, **language}).json()
    older = marcel.client.get(f'/conversation?before={newest["older"]}', headers={**ANN, **language}).json()
    [card] = older['questions']

    assert newest['questions'] == []
    # The member said something after it, so it is no longer open.
    assert (card['says'], card['button'], card['answer']) == ([{'words': says}], button, 'no')


@pytest.mark.parametrize(('language', 'note'), [(DUTCH, MISSED['nl']), (ENGLISH, MISSED['en'])])
def test_a_job_note_among_the_changes_is_in_the_language_of_the_load(
    marcel: AppDriver, language: dict[str, str], note: str
) -> None:
    marcel.say('ann', 'Hello')
    latest = marcel.client.get('/conversation', headers=ANN).json()['latest']
    _a_job_is_missed(marcel)

    since = marcel.client.get(
        f'/conversation?after={latest["number"]}&after_entry={latest["entry"]}', headers={**ANN, **language}
    ).json()

    assert since['fits'] is True
    assert [text for change in since['changes'] for text in _notes_in(change['messages'])] == [note]


def test_what_a_job_answered_itself_is_shown_as_it_was_written(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, datetime(2026, 12, 13, 9, 0), 'once')

    marcel.run_due_jobs()

    assert _job_notes(marcel, DUTCH) == _job_notes(marcel, ENGLISH) == _notes_the_model_reads(marcel)
    portal = marcel.client.portal
    assert portal is not None
    kept = portal.call(functools.partial(marcel.conversations.of('ann').load, 'ann', scope='ann'))
    assert kept is not None
    # Its answer is kept once: no copy for Dutch.
    assert [note.dutch for message in kept.messages if (note := job_runs.job_note_in(message))] == [None]


def test_a_job_note_kept_before_there_was_dutch_opens_in_english() -> None:
    note = job_runs.JobNotePart(content='Bins tonight.', source=ModelSource('job'), instruction=BINS, run='run-1')
    entry = ConversationEntry(id='e1', parent_id=None, message=ModelRequest(parts=[note]))

    [shown] = history.for_the_app([entry], language='nl')['messages']

    assert shown['content'] == {'instruction': BINS, 'text': 'Bins tonight.'}


def test_an_outcome_kept_before_there_was_dutch_still_reads(tmp_path: Path) -> None:
    (tmp_path / 'ann').mkdir()
    kept = {'jobs': [], 'outcomes': [{'id': 'run-1', 'instruction': BINS, 'text': 'Done.'}], 'phone': {}}
    (tmp_path / 'ann' / 'jobs.json').write_text(json.dumps(kept))

    assert jobs.Jobs(tmp_path, 'Europe/Brussels').outcomes('ann') == [jobs.Outcome('run-1', BINS, 'Done.')]
