"""The sites a member keeps a password for (MAR-359): how they are kept, how long, and when they stop."""

from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from marcel_kit import sites as kept_sites
from marcel_kit.kept import DATA, SECRET_KEY, KeyChangedError
from marcel_kit.sites import A_DAY, SESSION_DAYS, WAIT, NotTakenError, Site, Sites, site_id

KEY = Fernet.generate_key()
DAY = 24 * 3600.0


class Clock:
    def __init__(self) -> None:
        self.at = 1_800_000_000.0

    def __call__(self) -> float:
        return self.at


def a_site(name: str = 'shop.test', **more: object) -> Site:
    told: dict[str, object] = {
        'name': name,
        'page': f'https://{name}/login',
        'names': [name],
        'user': 'anna@example.test',
        'password': 'Tulp&Kaas 42!',
        'sendings': [],
        'session': {'cookies': [{'name': 'sid', 'value': 's1'}]},
        **more,
    }
    return Site(**told)  # type: ignore[arg-type]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def kept(tmp_path: Path, clock: Clock) -> Sites:
    return Sites(tmp_path, KEY, now=clock)


def test_a_site_is_kept_per_member_and_replaced_by_its_name(kept: Sites, clock: Clock) -> None:
    kept.keep('anna', a_site(used=clock()))
    kept.keep('anna', a_site(user='other@example.test', used=clock()))
    kept.keep('ben', a_site('other.test', used=clock()))

    assert [(site.name, site.user) for site in kept.all_of('anna')] == [('shop.test', 'other@example.test')]
    assert [site.name for site in kept.all_of('ben')] == ['other.test']
    assert kept.get('anna', site_id('shop.test')) == kept.get('anna', 'shop.test')
    assert kept.get('ben', 'shop.test') is None


def test_what_the_app_is_shown_holds_neither_password_nor_session(kept: Sites, clock: Clock) -> None:
    shown = a_site(used=clock()).shown(clock())

    assert shown == {
        'id': site_id('shop.test'),
        'name': 'shop.test',
        'signInNames': ['shop.test'],
        'userName': 'anna@example.test',
        'state': 'ready',
        'waitUntil': None,
    }
    assert 'Tulp' not in repr(a_site())


def test_a_session_unused_for_30_days_goes_and_the_password_stays(kept: Sites, clock: Clock) -> None:
    kept.keep('anna', a_site(used=clock()))
    clock.at += SESSION_DAYS * DAY - 60
    assert kept.all_of('anna')[0].session is not None

    clock.at += 120

    [site] = kept.all_of('anna')
    assert site.session is None
    assert site.password == 'Tulp&Kaas 42!'


def test_the_daily_sweep_forgets_every_members_old_sessions(kept: Sites, clock: Clock) -> None:
    kept.keep('anna', a_site(used=clock()))
    kept.keep('ben', a_site(used=clock() + 20 * DAY))
    clock.at += 31 * DAY

    kept.forget_old_sessions()

    raw = {path.name: path.read_bytes() for path in kept.files()}
    assert len(raw) == 2
    assert Sites(kept.folder.parent, KEY, now=lambda: 0.0).all_of('anna')[0].session is None
    assert Sites(kept.folder.parent, KEY, now=lambda: 0.0).all_of('ben')[0].session is not None


def test_one_refusal_stops_it_and_a_second_in_a_row_waits_an_hour(kept: Sites, clock: Clock) -> None:
    site = a_site()
    site.went(signed_in=False, now=clock())
    assert (site.state(clock()), site.session) == ('type-again', None)
    kept.keep('anna', site)
    kept.new_password('anna', 'shop.test', 'Another one 9')
    site = kept.get('anna', 'shop.test')
    assert site is not None and site.state(clock()) == 'ready'

    site.went(signed_in=False, now=clock())
    kept.keep('anna', site)

    assert site.state(clock()) == 'wait'
    assert site.shown(clock())['waitUntil'] is not None
    with pytest.raises(NotTakenError):
        kept.new_password('anna', 'shop.test', 'Yet another 10')
    clock.at += WAIT + 1
    assert kept.new_password('anna', 'shop.test', 'Yet another 10').state(clock()) == 'ready'


def test_a_sign_in_that_works_counts_the_refusals_from_nothing_again(clock: Clock) -> None:
    site = a_site(refusals=1)

    site.went(signed_in=True, now=clock())

    assert site.refusals == 0


def test_at_most_three_sign_ins_in_a_day_and_one_where_nothing_went_does_not_count(clock: Clock) -> None:
    site = a_site()
    for _ in range(A_DAY - 1):
        site.tried(clock())
    site.tried(clock())
    site.nothing_went()

    assert site.may_sign_in(clock())
    site.tried(clock())
    assert not site.may_sign_in(clock())
    assert site.may_sign_in(clock() + DAY + 1)


def test_a_new_password_for_a_site_that_is_not_kept_is_refused(kept: Sites) -> None:
    with pytest.raises(KeyError):
        kept.new_password('anna', 'shop.test', 'Tulp&Kaas 42!')


def test_forgetting_deletes_the_site_and_the_last_one_its_file(kept: Sites, clock: Clock) -> None:
    kept.keep('anna', a_site(used=clock()))

    assert kept.forget('anna', 'shop.test')
    assert not kept.forget('anna', 'shop.test')
    assert kept.files() == []


def test_the_files_cannot_be_read_with_another_key_and_hold_nothing_readable(kept: Sites, clock: Clock) -> None:
    kept.keep('anna', a_site(used=clock()))

    assert all(b'Tulp' not in path.read_bytes() for path in kept.files())
    with pytest.raises(KeyChangedError):
        Sites(kept.folder.parent, Fernet.generate_key()).all_of('anna')


def test_the_salt_is_made_once_and_kept(tmp_path: Path, clock: Clock) -> None:
    Sites(tmp_path, KEY, now=clock).keep('anna', a_site(used=clock()))
    salt = (tmp_path / 'sites' / 'salt').read_bytes()

    Sites(tmp_path, KEY, now=clock).keep('ben', a_site(used=clock()))

    assert (tmp_path / 'sites' / 'salt').read_bytes() == salt
    assert len(salt) == 16


def test_the_sites_are_where_the_settings_say(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SECRET_KEY, KEY.decode())
    monkeypatch.setenv(DATA, str(tmp_path))

    assert kept_sites.sites().folder == tmp_path / 'sites'
    monkeypatch.delenv(DATA)
    with pytest.raises(ValueError, match='needs'):
        kept_sites.sites()
