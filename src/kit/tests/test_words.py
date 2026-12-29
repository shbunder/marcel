"""MAR-294: the connection screens speak the member's language.

The app's `Accept-Language` picks it. The kit's own sentences are in English and Dutch. A family's own words are a
plain text, the same for everyone, or `Words(en='...', nl='...')`. The AI reads one language, whatever the header.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, TypedDict

import httpx2
import pytest
from cryptography.fernet import Fernet

from marcel_kit import (
    Caller,
    Connector,
    DeclarationError,
    Door,
    Entries,
    Field,
    Form,
    Keep,
    OAuth,
    Service,
    SignIn,
    SignInRefused,
    Words,
    serve,
)
from marcel_kit.connections import Look, sentence
from marcel_kit.testing import check, connect

PNG = Path(__file__).with_name('icon.png')
KEY = Fernet.generate_key()
ANN, BEN, CAS = Caller('ann', 'owner'), Caller('ben', 'member'), Caller('cas', 'child')

pytestmark = pytest.mark.anyio


class Read(TypedDict):
    lines: list[str]


mail = Connector(
    'mail',
    Words(en='Your mail', nl='Je mail'),
    for_='adults',
    png=PNG,
    name=Words(en='Mail', nl='Post'),
    sign_in=Form(
        fields=[
            Field(
                'user',
                Words(en='User name', nl='Gebruikersnaam'),
                Words(en='What you sign in with', nl='Waarmee je inlogt'),
                example=Words(en='name@example.com', nl='naam@example.com'),
            ),
            Field('password', 'Password', 'The one for the mail', secret=True),
        ]
    ),
    lists=[
        Entries(
            'folders',
            Words(en='Folders', nl='Mappen'),
            Words(en='The folders I read', nl='De mappen die ik lees'),
            value=Words(en='Folder', nl='Map'),
            value_help=Words(en='As the mail calls it', nl='Zoals de mail hem noemt'),
            example=Words(en='Inbox', nl='Postvak IN'),
        )
    ],
)


@mail.tool(read_only=True, summary=Words(en='I read your mail', nl='Ik lees je mail'))
def mail_read(sign_in: SignIn) -> Read:
    """Read the mail."""
    raise SignInRefused('the password was refused')


@mail.tool(
    read_only=False, summary=Words(en='I send a mail', nl='Ik verstuur een mail'), ask='Send {text}?', button='Send'
)
def mail_send(text: str) -> Read:
    """Send a mail."""
    return {'lines': [text]}


plain = Connector('plain', 'Plain words', for_='everyone', png=PNG, name='Plain')


@plain.tool(read_only=True, summary='I read plain words')
def plain_read() -> Read:
    """Read plain words."""
    return {'lines': []}


dutch_first = Connector(
    'dutch', Words(nl='Eerst Nederlands', en='Dutch first'), for_='owner', png=PNG, name=Words(nl='Nederlands')
)
oauth = Connector(
    'oauth', 'Later', for_='everyone', png=PNG, sign_in=OAuth('https://a.example/authorize', 'https://a.example/token')
)
SERVICE = serve('our-family', mail, plain, dutch_first, oauth, kit=1)


@pytest.fixture
def keep(tmp_path: Path) -> Keep:
    return Keep(tmp_path, KEY)


@asynccontextmanager
async def web(keep: Keep, service: Service = SERVICE) -> AsyncGenerator[httpx2.AsyncClient]:
    app = service.app(door=Door('our-family', personal_tokens={'ann': ANN, 'ben': BEN, 'cas': CAS}), keep=keep)
    transport = httpx2.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=transport, base_url='http://service.test') as client,
    ):
        yield client


def asking(who: str, language: str | None) -> dict[str, str]:
    return {'Authorization': f'Bearer {who}'} | ({} if language is None else {'Accept-Language': language})


async def listed(keep: Keep, language: str | None) -> dict[str, dict[str, Any]]:
    async with web(keep) as client:
        answer = await client.get('/connections', headers=asking('ann', language))
    return {connection['id']: connection for connection in answer.json()['connections']}


def words_of(connection: dict[str, Any]) -> list[str]:
    """Every text of the mail connection, in the order the screens give them."""
    [field, _], [folders] = connection['signIn']['fields'], connection['lists']
    return [
        connection['name'],
        connection['description'],
        connection['reads'][0]['summary'],
        connection['writes'][0]['summary'],
        *(field[key] for key in ('label', 'help', 'example')),
        *(folders[key] for key in ('label', 'help')),
        *(folders['value'][key] for key in ('label', 'help', 'example')),
    ]


ENGLISH_WORDS = [
    'Mail', 'Your mail', 'I read your mail', 'I send a mail', 'User name', 'What you sign in with',
    'name@example.com', 'Folders', 'The folders I read', 'Folder', 'As the mail calls it', 'Inbox',
]  # fmt: skip
DUTCH_WORDS = [
    'Post', 'Je mail', 'Ik lees je mail', 'Ik verstuur een mail', 'Gebruikersnaam', 'Waarmee je inlogt',
    'naam@example.com', 'Mappen', 'De mappen die ik lees', 'Map', 'Zoals de mail hem noemt', 'Postvak IN',
]  # fmt: skip


# A family's own words.


async def test_every_text_of_a_connection_comes_in_the_language_asked_for(keep: Keep) -> None:
    assert words_of((await listed(keep, 'nl'))['mail']) == DUTCH_WORDS
    assert words_of((await listed(keep, 'en'))['mail']) == ENGLISH_WORDS


@pytest.mark.parametrize(
    ('header', 'name', 'description'),
    [
        # Without a language the kit has, the first one the family gave.
        (None, 'Mail', 'Eerst Nederlands'),
        ('', 'Mail', 'Eerst Nederlands'),
        ('fr', 'Mail', 'Eerst Nederlands'),
        ('*', 'Mail', 'Eerst Nederlands'),
        ('en', 'Mail', 'Dutch first'),
        ('nl', 'Post', 'Eerst Nederlands'),
        ('NL-be', 'Post', 'Eerst Nederlands'),
        ('fr, nl;q=0.5', 'Post', 'Eerst Nederlands'),
        ('nl-BE;q=1, en-BE;q=0.9', 'Post', 'Eerst Nederlands'),
        ('nl;q=0.8, en;q=0.9', 'Mail', 'Dutch first'),
        ('nl ; q=0.8 , en ; q=0.9', 'Mail', 'Dutch first'),
        ('en;q=0.9, nl', 'Post', 'Eerst Nederlands'),
        ('nl, en', 'Post', 'Eerst Nederlands'),
        ('en, nl', 'Mail', 'Dutch first'),
        # Without a weight a language weighs 1, as much as q=1: then the first one counts.
        ('nl;q=1, en', 'Post', 'Eerst Nederlands'),
        # Weighing nothing is not wanted, and neither is a weight that is no number.
        ('nl;q=0', 'Mail', 'Eerst Nederlands'),
        ('nl;q=high, en;q=0.1', 'Mail', 'Dutch first'),
    ],
)
async def test_the_language_is_the_one_the_header_wants_most(
    keep: Keep, header: str | None, name: str, description: str
) -> None:
    shown = await listed(keep, header)

    assert (shown['mail']['name'], shown['dutch']['description']) == (name, description)


async def test_a_header_sent_in_two_lines_counts_as_one(keep: Keep) -> None:
    lines = [('Authorization', 'Bearer ann'), ('Accept-Language', 'en;q=0.5'), ('Accept-Language', 'nl')]
    async with web(keep) as client:
        answer = await client.get('/connections', headers=lines)

    assert answer.json()['connections'][0]['name'] == 'Post'


async def test_a_plain_text_is_the_same_in_both_and_so_are_words_in_one_language(keep: Keep) -> None:
    dutch, english = await listed(keep, 'nl'), await listed(keep, 'en')

    assert dutch['plain'] == english['plain']
    assert (dutch['plain']['name'], dutch['plain']['description']) == ('Plain', 'Plain words')
    assert dutch['plain']['reads'] == [{'tool': 'plain_read', 'summary': 'I read plain words'}]
    assert dutch['mail']['signIn']['fields'][1] == english['mail']['signIn']['fields'][1]
    assert dutch['mail']['signIn']['fields'][1]['label'] == 'Password'
    assert english['dutch']['name'] == 'Nederlands'


async def test_a_change_is_answered_in_the_language_asked_for_too(keep: Keep) -> None:
    changes: list[tuple[str, dict[str, Any]]] = [
        ('sign-in', {'values': {'user': 'ann', 'password': 'x'}}),
        ('lists/folders/entries', {'name': 'Work', 'value': 'work'}),
        ('lists/folders/entries/{entry}/rename', {'name': 'Office'}),
        ('lists/folders/entries/{entry}/remove', {}),
        ('switch-off', {}),
    ]
    entry = ''
    async with web(keep) as client:
        for path, body in changes:
            answer = await client.post(
                f'/connections/mail/{path.format(entry=entry)}', json=body, headers=asking('ann', 'nl')
            )
            assert words_of(answer.json()['connection']) == DUTCH_WORDS, path
            entry = next((kept['id'] for kept in answer.json()['connection']['lists'][0]['entries']), '')


# The kit's own sentences.

FOLDERS = '/connections/mail/lists/folders/entries'
REFUSALS: list[tuple[str, str, Any, int, str, str]] = [
    ('ann', '/connections/nope/sign-in', {}, 404, "there is no connection 'nope'", "er is geen verbinding 'nope'"),
    ('ben', '/connections/dutch/sign-in', {}, 403, 'Nederlands is for the owner only.',
     'Nederlands is alleen voor de eigenaar.'),
    ('cas', '/connections/mail/sign-in', {}, 403, 'Mail is not for children.', 'Post is niet voor kinderen.'),
    ('ann', '/connections/mail/sign-in', {'values': {'user': 'ann'}}, 400,
     'Mail takes exactly these fields: password, user', 'Post vraagt precies deze velden: password, user'),
    ('ann', '/connections/mail/sign-in', {}, 400, 'values must be an object of field names and text',
     'values moet een object met veldnamen en tekst zijn'),
    ('ann', '/connections/plain/sign-in', {}, 400, 'Plain needs no sign-in', 'Bij Plain hoef je niet in te loggen'),
    ('ann', '/connections/oauth/sign-in', {}, 400, 'Oauth signs in with OAuth, which is not built yet',
     'Inloggen bij Oauth gaat met OAuth, en dat is nog niet gebouwd'),
    ('ann', '/connections/mail/lists/nope/entries', {}, 404, "Mail has no list 'nope'", "Post heeft geen lijst 'nope'"),
    ('ann', FOLDERS, {'name': 'Work', 'value': 'x'}, 400, "Folders already has an entry named 'Work'",
     "Mappen heeft al iets met de naam 'Work'"),
    ('ann', FOLDERS, {'name': '', 'value': 'x'}, 400, 'name must be text of 1 to 60 characters on one line',
     'De naam moet tekst van 1 tot 60 tekens op één regel zijn'),
    ('ann', FOLDERS, {'name': 'New', 'value': ''}, 400, 'value must be text, not empty',
     'De waarde moet tekst zijn, en niet leeg'),
    ('ann', FOLDERS + '/nope/remove', {}, 404, "Folders has no entry 'nope'", "Mappen heeft niets met het id 'nope'"),
    ('ann', '/connections/mail/switch-off', {'forget': 'yes'}, 400, 'forget must be true or false',
     'forget moet true of false zijn'),
    ('ann', '/connections/mail/sign-in', [], 400, 'the body must be a JSON object',
     'de inhoud moet een JSON-object zijn'),
    ('nobody', '/connections/mail/sign-in', {}, 401,
     'who is calling? Send a signed note from marcel-agent or a personal token',
     'wie vraagt dit? Stuur een ondertekend briefje van marcel-agent of een persoonlijk token'),
]  # fmt: skip


@pytest.mark.parametrize(('who', 'path', 'body', 'status', 'english', 'dutch'), REFUSALS)
async def test_the_kits_refusals_are_in_the_language_asked_for(  # noqa: PLR0913 -- fixtures and parameters
    keep: Keep, who: str, path: str, body: Any, status: int, english: str, dutch: str
) -> None:
    async with web(keep) as client:
        await client.post(FOLDERS, json={'name': 'Work', 'value': 'work'}, headers=asking('ann', None))
        answers = [
            await client.post(path, json=body, headers=asking(who, language)) for language in ('nl', None, 'en', 'fr')
        ]

    assert [(answer.status_code, answer.json()) for answer in answers] == [
        (status, {'error': dutch}),
        *3 * [(status, {'error': english})],
    ]


async def test_a_body_that_is_no_json_is_refused_in_dutch_too(keep: Keep) -> None:
    async with web(keep) as client:
        answer = await client.post('/connections/mail/sign-in', content=b'{', headers=asking('ann', 'nl'))

    assert (answer.status_code, answer.json()) == (400, {'error': 'de inhoud moet een JSON-object zijn'})


async def test_a_changed_key_is_said_in_the_language_asked_for(tmp_path: Path, keep: Keep) -> None:
    async with web(keep) as client:
        await client.post(FOLDERS, json={'name': 'Work', 'value': 'work'}, headers=asking('ann', None))
    async with web(Keep(tmp_path, Fernet.generate_key())) as client:
        dutch = await client.get('/connections', headers=asking('ann', 'nl'))
        english = await client.get('/connections', headers=asking('ann', None))

    assert (dutch.status_code, dutch.json()) == (
        500,
        {
            'error': 'De dienst kan de bewaarde inloggegevens niet lezen: de sleutel van de dienst is veranderd. '
            'De eigenaar moet de oude terugzetten, of iedereen logt opnieuw in.'
        },
    )
    assert english.json() == {
        'error': "The service cannot read its kept sign-ins: the service's key changed. "
        'The owner needs to set it back, or everyone signs in again.'
    }


STOPPED = Look('stopped', stopped={'at': '2026-12-17T10:00:00+00:00', 'reason': 'the password was refused'})


@pytest.mark.parametrize(
    ('seen', 'english', 'dutch'),
    [
        (
            STOPPED,
            "ben's sign-in to Mail stopped working on 2026-12-17: the password was refused. "
            'They can sign in again in the Marcel app.',
            'Het inloggen van ben bij Post werkt niet meer sinds 2026-12-17: the password was refused. '
            'Opnieuw inloggen kan in de Marcel-app.',
        ),
        (
            Look('waiting-for-owner'),
            'Mail is not set up for the family yet. The owner switches it on first.',
            'Post is nog niet ingesteld voor het gezin. De eigenaar zet het eerst aan.',
        ),
        (
            Look('off'),
            'ben has not connected Mail yet. They can switch it on in the Marcel app.',
            'ben heeft Post nog niet verbonden. Aanzetten kan in de Marcel-app.',
        ),
    ],
)
def test_why_a_connection_is_not_on_is_said_in_both_languages(seen: Look, english: str, dutch: str) -> None:
    said = sentence(mail, BEN, seen)

    assert (said.pick(['en']), said.pick(['nl'])) == (english, dutch)


def test_a_name_is_in_the_language_of_its_sentence_whichever_was_given_first() -> None:
    ours = Connector('mail', 'Mail', for_='owner', png=PNG, name=Words(nl='Post', en='Mail'))

    said = sentence(ours, BEN, Look('owner-only'))

    assert (said.pick(['en']), said.pick(['nl'])) == ('Mail is for the owner only.', 'Post is alleen voor de eigenaar.')


# What the AI reads.


async def test_the_ai_reads_one_language_whatever_the_words(keep: Keep) -> None:
    async with connect(SERVICE, caller=BEN, keep=keep) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        refused = await client.call_tool('mail_read', {}, raise_on_error=False)
        instructions, capabilities = client.instructions, client.server_capabilities

    assert (tools['mail_read'].meta or {})['marcel/summary'] == 'I read your mail'
    assert instructions == 'Mail: Your mail\nPlain: Plain words\nNederlands: Eerst Nederlands\nOauth: Later'
    assert capabilities is not None and capabilities.experimental is not None
    assert [group['description'] for group in capabilities.experimental['marcel/kit']['groups']] == [
        'Your mail', 'Plain words', 'Eerst Nederlands', 'Later',
    ]  # fmt: skip
    assert 'ben has not connected Mail yet. They can switch it on in the Marcel app.' in str(refused.content)


# The kit's checks, on each language.


def test_a_service_in_two_languages_follows_the_kits_rules() -> None:
    check(SERVICE)


def test_a_dutch_summary_given_first_or_alone_follows_the_rules_a_client_sees() -> None:
    ours = Connector('ours', 'Van ons', for_='everyone', png=PNG)

    @ours.tool(read_only=True, summary=Words(nl='Ik lees wat van ons is', en='I read what is ours'))
    def ours_read() -> Read:
        """Read."""
        return {'lines': []}

    check(serve('our-family', ours, kit=1))


@pytest.mark.parametrize('wrong', ['', ' ', 'twee\nregels'])
def test_each_language_is_one_line_that_is_not_empty(wrong: str) -> None:
    words = Words(en='Fine', nl=wrong)
    field = Field('user', 'User', 'Help')
    entries = Entries('folders', 'Folders', 'Help', value='Folder')

    def declared(name: Words | None = None, description: Words | str = 'Fine', **more: Any) -> None:
        Connector('mail', description, for_='everyone', png=PNG, name=name, **more)

    tries: dict[str, dict[str, Any]] = {
        'name (nl)': {'name': words},
        'description (nl)': {'description': words},
        "field 'user': label (nl)": {'sign_in': Form([replace(field, label=words)])},
        "field 'user': help (nl)": {'sign_in': Form([replace(field, help=words)])},
        "field 'user': example (nl)": {'sign_in': Form([replace(field, example=words)])},
        "list 'folders': label (nl)": {'lists': [replace(entries, label=words)]},
        "list 'folders': help (nl)": {'lists': [replace(entries, help=words)]},
        "list 'folders': value (nl)": {'lists': [replace(entries, value=words)]},
        "list 'folders': value_help (nl)": {'lists': [replace(entries, value_help=words)]},
        "list 'folders': example (nl)": {'lists': [replace(entries, example=words)]},
    }
    for where, given in tries.items():
        with pytest.raises(DeclarationError) as refused:
            declared(**given)
        assert str(refused.value) == f"connector 'mail': {where} must be one line that is not empty"


def test_an_example_is_short_in_each_language() -> None:
    long = Field('user', 'User', 'Help', example=Words(en='x' * 80, nl='x' * 81))

    with pytest.raises(DeclarationError) as refused:
        Connector('mail', 'Mail', for_='everyone', png=PNG, sign_in=Form([long]))

    assert str(refused.value) == "connector 'mail': field 'user': example (nl) must be at most 80 characters, it has 81"


@pytest.mark.parametrize(
    ('summary', 'problem'),
    [
        (Words(en='I read', nl='Leest'), 'summary (nl) must start with "Ik ", in Marcel\'s voice'),
        (Words(en='I read', nl='I read'), 'summary (nl) must start with "Ik ", in Marcel\'s voice'),
        (Words(en='Ik lees', nl='Ik lees'), 'summary (en) must start with "I ", in Marcel\'s voice'),
        (Words(en='I read', nl='Ik ' + 'x' * 158), 'summary (nl) must be at most 160 characters, it has 161'),
        (Words(en='I read', nl='Ik\nlees'), 'summary (nl) must be one line that is not empty; '
         'summary (nl) must start with "Ik ", in Marcel\'s voice'),
        ('Reads', 'summary must start with "I ", in Marcel\'s voice'),
    ],
)  # fmt: skip
def test_a_summary_is_in_marcels_voice_in_each_language(summary: Words | str, problem: str) -> None:
    ours = Connector('ours', 'Ours', for_='everyone', png=PNG)

    def ours_read() -> Read:
        """Read."""
        return {'lines': []}

    with pytest.raises(DeclarationError) as refused:
        ours.tool(read_only=True, summary=summary)(ours_read)
    assert str(refused.value) == f'ours.ours_read: {problem}'


def test_words_are_in_english_dutch_or_both() -> None:
    with pytest.raises(ValueError, match=r"^Words takes en=, nl= or both, and was given: 'de', 'fr'$"):
        Words(en='Mail', fr='Courrier', de='Post')  # type: ignore[call-arg]
    with pytest.raises(ValueError, match=r'^Words takes en=, nl= or both, and was given: nothing$'):
        Words()
