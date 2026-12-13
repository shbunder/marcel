"""The reMarkable tablet, and the one write Harry does to it.

## Why this is so small

The device token is complete read and write over every document on the tablet, with no
scopes. remarkapy offers delete, bulk_delete, move, rename and download; this connector
offers *add a document* and *say what is there*. What Harry can reach and what Harry does
are two different lists, and the gap is the point.

## Why the client is built lazily

`remarkapy.Client.__init__` calls `discover_endpoints()` and then mints a user token — two
network calls, in the constructor. Building it in `register()` would make Harry's start-up
wait on reMarkable's cloud, and a cloud that was down would skip this connector on a morning
when the page only needed somewhere to be written to disk.

## Why the retry is one, and inline

A push either works on the second try or is not going to. A loop would spend the morning
page's build time discovering that, and a background queue would need somewhere to keep the
queue. Two failures raise, so the caller knows, and one line goes to Slack, so a person
knows — those two together are what stop a page quietly not arriving for three weeks.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from remarkapy import Client, ExpiredToken, RemarkableAPIError

from marcel_conn.sdk import Context, Registry

TIMEOUT = 30.0
"""Seconds per call. A page is a few hundred kilobytes and the upload is the slow part;
remarkapy's own default of 20 has been enough in practice, and this is the ceiling for a
call that runs once a morning."""

ATTEMPTS = 2
"""One try, then one retry. Not three: a push that fails twice is a protocol change or a
revoked token, and neither gets better on a third attempt inside the same minute."""

PDF = '.pdf'

REPAIR = 'the tablet refused the token — pair this machine again with make remarkable-pair'
"""What to tell somebody whose token has lapsed. Said from two places — a call that failed
outright, and a replacement that could not be made after the page itself went up — and a
sentence written twice is a sentence that will disagree with itself."""

MOST = 50
"""Documents in one listing. The folder holds a page a day and the free tier drops untouched
ones after fifty, so this is a ceiling rather than a limit anybody meets — and a listing that
grew without one would be a whole year of mornings in the caller's context."""

PAGE = (509.34, 679.13)
"""Points, width by height — the reMarkable Paper Pro's page, measured in September 2026.

At any other size the tablet rescales what it is given and the type goes soft. The number
lives here because the tablet is the thing that has a page size; anything rendering *for*
the tablet asks the tablet.
"""

MARKDOWN_CSS = (
    """
@page { size: %fpt %fpt; margin: 42pt 36pt; }
body { font-family: Georgia, 'Times New Roman', serif; font-size: 11pt; line-height: 1.45; }
h1 { font-size: 19pt; margin: 0 0 12pt; }
h2 { font-size: 14pt; margin: 18pt 0 6pt; }
h3 { font-size: 12pt; margin: 14pt 0 4pt; }
p, li { orphans: 2; widows: 2; }
code, pre { font-family: 'SF Mono', Menlo, monospace; font-size: 9.5pt; }
pre { white-space: pre-wrap; background: #f4f4f4; padding: 8pt; }
blockquote { margin: 10pt 0 10pt 18pt; font-style: italic; }
table { border-collapse: collapse; } td, th { border: 0.5pt solid #999; padding: 3pt 6pt; }
"""
    % PAGE
)
"""Enough to read a page of prose at arm's length, and nothing more.

This is not the morning page's stylesheet. That page has a front sheet, an outline and a
layout somebody designed; this is "put what I just wrote on the tablet", which wants one
readable column and no decisions.
"""


class Refused(Exception):
    """The tablet would not take it. Carries what to do, never why in protocol terms."""


class Tablet:
    """One folder on one tablet, and the one thing Harry puts in it."""

    def __init__(
        self,
        token: str,
        folder: str,
        log: logging.Logger,
        alert: Callable[..., bool],
        connect: Callable[[str], Any] | None = None,
    ) -> None:
        self._token = token
        self.folder = folder
        self._log = log
        self._alert = alert
        self._connect = connect or _reach_remarkable
        self._client: Any | None = None
        # Per folder, not one. Two callers in one process now ask for two — the daily page
        # and whatever else Harry is asked to deliver — and a single slot would hand the
        # second one the first one's id.
        self._folder_ids: dict[str, str] = {}

    # -- what the digest calls ------------------------------------------------

    def push(self, path: str | Path, name: str, folder: str | None = None) -> dict:
        """Put a PDF on the tablet under `name`, in `folder`.

        **The folder is the caller's, and the setting is only a default.** The connector owns
        the tablet — the credential, the client, the two attempts, the rule that a push
        replaces what it supersedes. Where a given document belongs is something only the
        thing producing it knows: a weekly digest goes beside the daily one rather than into
        it, and a book Claude was asked to deliver belongs somewhere else again.

        Raises rather than returning a failure shape: a page that did not arrive is not
        information the caller can use, it is a thing that did not happen.
        """
        document = Path(path)
        if document.suffix.lower() != PDF:
            raise Refused(f'{document.name} is not a PDF, and the tablet only takes PDFs from here')
        if not document.is_file():
            raise Refused(f'there is no file at {document}')
        return self.push_bytes(document.read_bytes(), name, folder)

    def push_bytes(self, payload: bytes, name: str, folder: str | None = None) -> dict:
        """The same push, for something that was rendered rather than read off disk.

        Pushing a name that is already there **replaces** it. The morning page is built at
        06:30 and again whenever something needed fixing, and two documents both called
        `2026-09-15` with no timestamp between them is a reader opening one of them and not
        knowing whether it has the correction in it.
        """
        where = folder or self.folder
        entry = self._trying(
            f'push {name!r}',
            lambda client: client.put_pdf(name, payload, parent=self._where(client, where)),
            key='push',
        )
        return {'where': where, 'id': entry.id, 'name': name, 'replaced': self._retire(name, entry.id, where)}

    def _retire(self, name: str, keeping: str, folder: str) -> int:
        """Send the copies this push replaces to the tablet's trash. Returns how many.

        **After the push, never before.** A push that fails must leave yesterday's page where
        it is; the worst this order can do is leave two copies, which is exactly what this
        connector did before and is a thing a person can see.

        Bounded four ways, because the device token has no scopes and this is the only call
        Harry makes that removes anything: inside **the folder this document was pushed to**,
        a document rather than a folder, matching the name just written **exactly**, and never
        the document just created. The folder is the one the caller named, not the configured
        one — otherwise a second caller's push could retire a document in somebody else's. `delete` is reMarkable's soft delete — what it takes goes to
        the tablet's trash rather than away.
        """
        older: list[str] = []
        try:
            client = self._reach()
            where = self._find_folder(client, folder)
            if where is None:
                return 0
            # Asked of the tablet, not of the client's memory. The client lives as long as Harry
            # does and answers from what it last saw unless told to look again; on 2026-09-19 it
            # did not see a copy pushed two and a half hours earlier, and a second one sat beside
            # it on the tablet with nothing said. One extra request a day is the whole cost.
            older = [
                entry.id
                for entry in client.list_directory_hydrated(where, refresh=True)
                if entry.type == 'DocumentType' and entry.visibleName == name and entry.id != keeping
            ]
            for one in older:
                self._twice(lambda c, item=one: c.delete(item))
        except ExpiredToken:
            # `ExpiredToken` is a `RemarkableAPIError`, so the catch below would swallow it and
            # send somebody to tidy a folder when the answer is to pair again. The page itself
            # went up before the token lapsed, so this still does not raise.
            self._client, self._folder_ids = None, {}
            self._log.warning('could not retire the older %r: the tablet refused the token', name)
            self._alert(f'reMarkable: {REPAIR}', key='refused')
            return 0
        except (RemarkableAPIError, httpx.HTTPError, OSError) as error:
            # The page arrived, which is the thing that mattered, so this does not raise.
            # But it does not go quiet either: two copies is visible, a folder quietly
            # filling up over weeks is what nobody notices.
            #
            # The client goes too. `_trying` drops a dead one so the next call builds fresh;
            # this path reaches the client directly, so it has to do that job itself or the
            # next push inherits the corpse and burns both attempts on it.
            self._client, self._folder_ids = None, {}
            self._log.warning('could not retire the older %r: %s', name, _why(error))
            self._alert(
                f'reMarkable: there is more than one {name!r} in {folder!r} — the older copy could not be removed',
                key='retire',
            )
            return 0
        if older:
            self._log.info(
                'replaced %d older cop%s of %r in %r',
                len(older),
                'y' if len(older) == 1 else 'ies',
                name,
                folder,
            )
        return len(older)

    # -- what the tools call --------------------------------------------------

    def push_markdown(self, markdown: str, name: str, folder: str | None = None) -> dict:
        """Render markdown to a page the tablet will not rescale, then push it."""
        return self.push_bytes(render_markdown(markdown, name), name, folder)

    def documents(self, limit: int = MOST, folder: str | None = None) -> list[dict]:
        """What is already in the folder, newest first, capped.

        A folder nobody has created yet is empty rather than an error: it is the true answer,
        and the first push will make it.
        """
        found = self._trying('list the folder', lambda c: self._read_folder(c, folder or self.folder), key='list')
        newest = sorted(found, key=lambda item: item['modified'] or '', reverse=True)
        return newest[: max(1, min(limit, MOST))]

    def _read_folder(self, client: Any, folder: str) -> list[dict]:
        where = self._find_folder(client, folder)
        if where is None:
            return []
        return [
            {'id': entry.id, 'name': entry.visibleName, 'modified': _when(getattr(entry, 'lastModified', None))}
            for entry in client.list_directory_hydrated(where)
            if entry.type == 'DocumentType'
        ]

    # -- the work -------------------------------------------------------------

    def _twice(self, call: Callable[[Any], Any]) -> Any:
        """One attempt, then one more, and then let it raise.

        The same `ATTEMPTS` a push gets, for the same reason: reMarkable answers a transient
        error often enough that giving up on the first one is giving up too early. `_trying`
        cannot be reused here — it alerts and converts the failure into `Refused`, and this
        caller has already put the page on the tablet and must not raise.

        A removal that fails twice is caught by `_retire`, which keeps the page, says so and
        alerts. What this stops is a single blip leaving a duplicate **forever**: nothing
        revisits yesterday's name, because tomorrow's is different.
        """
        last: Exception | None = None
        for _ in range(ATTEMPTS):
            try:
                return call(self._reach())
            except (RemarkableAPIError, httpx.HTTPError, OSError) as error:
                last = error
        raise last if last is not None else RuntimeError('unreachable')

    def _trying(self, what: str, call: Callable[[Any], Any], key: str) -> Any:
        """One attempt, then one more, then say so to the caller and to a person.

        A revoked token is not retried. It will be refused exactly as fast the second time,
        and the sentence a person needs is different — there is something to *do* about it.

        **`key` is the operation, not the connector.** An alert is said once per key per
        day, so one key for everything would let a failed listing — which Claude can ask for
        at any hour — spend the day's budget, and the 06:30 push would then fail in silence.
        That is the three-week silence this connector exists to prevent, arriving through
        the thing meant to prevent it.
        """
        last: Exception | None = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return call(self._reach())
            except ExpiredToken as error:
                self._give_up(REPAIR, key)
                raise Refused(REPAIR) from error
            except (RemarkableAPIError, httpx.HTTPError, OSError) as error:
                last = error
                self._client, self._folder_ids = None, {}
                self._log.warning('could not %s (attempt %d of %d)', what, attempt, ATTEMPTS)

        why = _why(last)
        self._give_up(why, key)
        raise Refused(f'could not {what}: {why}') from last

    def _give_up(self, why: str, key: str) -> None:
        """One line, once a day per operation, naming the tablet. Never the token, never
        the response body."""
        self._alert(f'reMarkable: {why}', key=key)

    def _reach(self) -> Any:
        """The client, built on first use rather than at start-up."""
        if self._client is None:
            self._client = self._connect(self._token)
        return self._client

    def _where(self, client: Any, folder: str) -> str:
        """One folder's id, making it the first time and remembering it after.

        **Top level, always.** `put_folder` is called with no parent, so a caller naming a
        folder can put documents in a new folder beside the others and never inside one of
        yours.
        """
        if folder not in self._folder_ids:
            found = self._find_folder(client, folder)
            self._folder_ids[folder] = found if found is not None else client.put_folder(folder).id
            self._log.info('documents go into %r on the tablet', folder)
        return self._folder_ids[folder]

    def _find_folder(self, client: Any, folder: str) -> str | None:
        """The top-level folder by name, or None. Name rather than id, because a person
        configured it and a person reads it off the tablet."""
        for item in client.list_directory(''):
            if item.type == 'CollectionType' and item.visibleName == folder:
                return item.id
        return None


def render_markdown(markdown: str, title: str) -> bytes:
    """Markdown to a PDF at the tablet's exact page size.

    Imported here rather than at module scope: WeasyPrint pulls in a font stack and takes
    about a second to import, and most of Harry's runs never render anything.
    """
    from weasyprint import HTML

    document = f'<title>{_plain(title)}</title><style>{MARKDOWN_CSS}</style>{to_html(markdown)}'
    return HTML(string=document).write_pdf()


def to_html(markdown: str) -> str:
    """Markdown to the HTML that gets rendered.

    `html: False` is the whole security posture of this function: raw HTML inside the
    markdown is shown as text rather than interpreted, so a document Claude was asked to
    forward cannot bring markup of its own into the page.
    """
    from markdown_it import MarkdownIt

    return MarkdownIt('commonmark', {'html': False}).enable('table').render(markdown)


def _plain(text: str) -> str:
    """For the one place a caller's string lands inside markup. `html: False` above keeps
    the markdown itself inert; the title does not go through that renderer."""
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _when(stamp: str | None) -> str | None:
    """reMarkable's `lastModified` into something a person can read.

    The wire carries epoch milliseconds as a string — `"1789384626339"` — which sorts
    correctly by accident and tells a reader nothing. Recorded from a real listing; the
    fixture in `tests/fixtures/remarkable/` is where that shape is kept honest.
    """
    if not stamp:
        return None
    try:
        at = datetime.fromtimestamp(int(stamp) / 1000, timezone.utc)
    except (TypeError, ValueError):
        return str(stamp)
    return at.isoformat().replace('+00:00', 'Z')


def _reach_remarkable(token: str) -> Client:
    """A remarkapy client that touches nothing outside this process.

    `interactive` stays off because there is nobody at the keyboard at 06:30, and a client
    with no token would otherwise call `register_device_wizard()` and block on `input()`.

    `persist_config` is belt and braces: remarkapy already refuses to persist when a token
    is injected, which it always is here. It is written out because the day somebody changes
    this function to read a config file instead, the default flips and a credential that can
    rewrite every document on the tablet lands in `~/.rmapi` in plaintext.
    """
    return Client(device_token=token, timeout=TIMEOUT, interactive=False, persist_config=False)


def _why(error: Exception | None) -> str:
    """What to tell somebody, from what went wrong. No traceback, no URL, no response body.

    This sentence goes to Slack. remarkapy raises `ResponseError(status, response.text)`, so
    its message carries whatever reMarkable's server said — somebody else's JSON, in front of
    a person reading a phone at 06:30. The sentence here is written instead.
    """
    if isinstance(error, httpx.TimeoutException):
        return f'the tablet did not answer within {TIMEOUT:g}s'
    if isinstance(error, httpx.HTTPError | OSError):
        return 'the tablet could not be reached'
    return 'the tablet rejected the request — if every write is failing, reMarkable changed the protocol'


def register(registry: Registry, context: Context) -> None:
    registry.connector(
        Tablet(
            token=str(context.config['device_token']),
            folder=str(context.config['folder']),
            log=context.log,
            alert=context.alert,
        )
    )
