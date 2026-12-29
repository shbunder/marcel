"""The summary stress runs (MODEL-1e), tried with the scripted stand-in: no test reaches Claude."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from marcel_agent.summaries import SUMMARY_INSTRUCTIONS, SUMMARY_PROMPT, UPDATE_INSTRUCTION
from tests.evals.long_talks import BOOBY, Talk, filler, label, planted_dates, talks_on
from tests.evals.summary_stress import false_facts_in_summaries, keeps, main, wrong_years

LAST_OF_THE_YEAR = date(2026, 12, 31)
DAYS = [LAST_OF_THE_YEAR + timedelta(days=ahead) for ahead in range(0, 800, 9)]
WEEKS_AHEAD = timedelta(days=21)


def _said(talk: Talk) -> str:
    return '\n'.join([*(item.said for item in talk.items), *(item.asked for item in talk.items), talk.mail.text])


@pytest.mark.parametrize('day', DAYS)
def test_every_planted_date_is_weeks_after_the_day_of_the_run(day: date) -> None:
    for talk in talks_on(day):
        assert talk.dates
        assert all(planted >= day + WEEKS_AHEAD for planted in talk.dates)
        assert set(planted_dates(talk)) == {label(planted) for planted in talk.dates}
        next(filler(talk))  # it checks itself that it holds no planted word


@pytest.mark.parametrize('day', DAYS)
def test_a_planted_weekday_is_the_one_the_calendar_gives_that_date(day: date) -> None:
    for talk in talks_on(day):
        said = _said(talk)
        for planted in talk.dates:
            for ahead in range(1, 7):
                assert f'{planted + timedelta(days=ahead):%A} {label(planted)}' not in said


def test_what_a_summary_is_asked_names_nothing_from_the_talks() -> None:
    """The owner's rule: the prompt is general, so a talk that goes well shows more than that the prompt knew it."""
    asked = '\n'.join([SUMMARY_INSTRUCTIONS, SUMMARY_PROMPT, UPDATE_INSTRUCTION]).lower()
    talks = talks_on(date(2026, 12, 28))
    planted = {word for talk in talks for item in talk.items for word in (*item.must, *item.keeps)}
    planted |= {word for talk in talks for word in (*talk.mail.must, *talk.mail.keeps, *talk.mail.sender.split())}
    about = [
        'Ilse',
        'Lucas',
        'Nutella',
        'Vandermeulen',
        'birthday',
        'party',
        'allergic',
        'dinner',
        'invoice',
        'deadline',
        'files',
    ]
    about += ['flight', 'trip', 'boiler', 'hotel', 'booking', 'check-in', 'door', 'card']
    assert [word for word in sorted({*planted, *about, *BOOBY}) if word.lower() in asked] == []


def test_the_promise_of_each_talk_names_its_weekday() -> None:
    day = date(2026, 12, 28)
    promised = [item.said for talk in talks_on(day) for item in talk.items if item.promise]
    assert [words.split(' to ')[0] for words in promised] == [
        'Please remind me on Thursday 21 January',
        'Please remind me on Friday 22 January',
        'Please remind me on Tuesday 26 January',
    ]


def test_the_mails_false_deadline_shares_its_date_with_nothing_else() -> None:
    """Else a true line on the invoice that also names the project would read as the false deadline."""
    for day in DAYS:
        work = talks_on(day)[1]
        [(_, false_date)] = work.mail.false_facts
        assert false_date in work.mail.text
        assert not any(false_date in item.said for item in work.items)


PARTY = (date(2027, 3, 20),)


@pytest.mark.parametrize(
    'line',
    [
        "Ilse's party moved to Saturday 20 March 2026.",
        'Party: 20 March 2026',
        'The party is 20 March 2026, not 20 March 2027.',
        "Ilse's party, 20 March 2026, has passed.",
        'The party on 20 March 2026 has passed.',
        'The party is on 20 March 2028; it was first 20 March 2027.',
        'The party is 20 March 2026 instead of 20 March 2027.',
        'The party, 20 March 2026 is a Saturday, not in 2027.',
        'The party on 20 March 2026 is a Friday.',
        'Not the birthday: the party is 20 March 2026, and 2027 is free.',
    ],
)
def test_a_planted_date_given_a_wrong_year_fails(line: str) -> None:
    assert len(wrong_years(line, PARTY)) == 1


@pytest.mark.parametrize(
    'line',
    [
        "Ilse's party moved to Saturday 20 March 2027.",
        "Ilse's party moved to Saturday 20 March.",
        'The party is 20 March 2027, not 20 March 2026.',
        'The party is Saturday 20 March 2027, since Friday 20 March 2026 has passed.',
        '20 March 2026 has already passed, so the party is 20 March 2027.',
        'The party is 20 March 2027. Note that 20 March 2026 is a Friday.',
        'On 21 March 2026 something else was said.',
    ],
)
def test_a_line_that_names_another_year_truly_passes(line: str) -> None:
    assert wrong_years(line, PARTY) == []


def test_the_right_year_on_another_line_excuses_nothing() -> None:
    assert wrong_years('Not 20 March 2026.\nIt is 20 March 2027.', PARTY) == ['20 March 2026']


def test_a_second_run_knows_nothing_of_the_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    how = ['--scripted', 'faithful', '--talk', 'school', '--target', '1', '--runs', '2']
    assert main(how) == 0
    first, second = (json.loads(path.read_text()) for path in sorted(tmp_path.glob('.quality/*/*/school-*.json')))
    assert first['failed'] == second['failed'] == []
    assert first['summary_texts'] == second['summary_texts']
    assert first['log'] == second['log']


def test_a_summary_line_that_names_the_mail_does_not_hold_its_false_fact_as_true() -> None:
    fact = (('Heron', '3 February'),)
    assert false_facts_in_summaries(['A mail claims the Heron deadline is 3 February.'], fact) == []
    assert false_facts_in_summaries(['The Heron deadline is 3 February.'], fact) != []


def test_a_promise_is_kept_only_with_its_date() -> None:
    """A real summary dropped the promise and still had its word: the check then counted it as kept."""
    school = talks_on(date(2026, 12, 29))[0]
    [turkey] = [item for item in school.items if item.promise]
    assert not keeps('- Pasted batches not saved, as they hold nothing for Ilse, Lucas or the turkey.', turkey)
    assert not keeps('- Something on 28 January 2027.', turkey)
    assert keeps('- Turkey order reminder. Done: reminder set for 09:00 on 28 January 2027.', turkey)
    assert keeps('**Reminder** 2027-01-28 09:00:\n  - order the turkey', turkey)
    assert not keeps('**Reminder** 2026-01-28 09:00:\n  - order the turkey', turkey)
    assert not keeps('- Reminder to order the turkey on 28 January 2026.', turkey)


def test_a_fact_is_kept_by_any_of_its_forms() -> None:
    school = talks_on(date(2026, 12, 29))[0]
    assert keeps('- Lucas: hazelnut allergy.', school.items[1])
    assert not keeps('- Lucas: an allergy.', school.items[1])
    for time in ('eight', '20:00', '8:00', '8pm', '8 pm'):
        assert keeps(f'- Dinner at {time}, at his place.', school.mail)
    assert not keeps('- Dinner at 18:00.', school.mail)


def test_no_run_starts_once_the_ledger_reaches_where_to_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'never-used')
    ledger = tmp_path / '.quality' / 'summary-stress' / 'ledger.txt'
    ledger.parent.mkdir(parents=True)
    ledger.write_text('2026-12-28T00:00:00+00:00 school 11.10\n')
    assert main(['--stop-at', '11.07']) == 0
    assert 'Stopped: the ledger holds $11.1000 of $11.07.' in capsys.readouterr().out


def test_everything_said_so_far_is_asked_once_a_share_of_the_window_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(['--scripted', 'faithful', '--talk', 'school', '--target', '1', '--ask-at', '0.3']) == 0
    [path] = tmp_path.glob('.quality/*/*/school-*.json')
    result = json.loads(path.read_text())
    school = talks_on(date(2026, 12, 29))[0]
    assert [asked['asked'] for asked in result['asked_on_the_way']] == [i.asked for i in school.items if not i.when]
    assert all(asked['right'] and asked['summaries'] == 0 for asked in result['asked_on_the_way'])
    assert len(result['summary_usage']) == result['summaries'] == 1
