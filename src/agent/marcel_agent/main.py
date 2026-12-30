"""Puts the pieces together. Start with: uvicorn marcel_agent.main:build --factory"""

import logging
import os
import re
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
from fastapi import FastAPI
from pydantic_ai.messages import ModelResponse
from pydantic_ai.models import Model, infer_model, parse_model_id
from pydantic_ai.toolsets import AbstractToolset

from marcel_agent.agent import MEMORY, Kept, MarcelAgent, MemberDeps, build_agent
from marcel_agent.api import Answering, create_app
from marcel_agent.backup_watch import BackupWatch
from marcel_agent.config import NoSpendingAllowedError, OneServiceOnlyError, Settings
from marcel_agent.connections import KitService, OfferConnections
from marcel_agent.conversations import MemberConversations, split_shared_conversations
from marcel_agent.family import FamilyFile
from marcel_agent.files import MEMBERS, clear_staged, memory_store, write_whole
from marcel_agent.helper_tasks import HelpWithTasks
from marcel_agent.island import Island, IslandTokens
from marcel_agent.jobs import Jobs
from marcel_agent.proofs import Proofs
from marcel_agent.push import ApplePush, Push, PushAddresses
from marcel_agent.spending import SqliteSpendStore
from marcel_agent.summaries import writes_its_own

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Backend:
    app: FastAPI
    agent: MarcelAgent
    services: tuple[KitService, ...] = ()
    push: Push | None = None
    island: Island | None = None


def build() -> FastAPI:
    show_marcels_log()
    say_the_commit()
    try:
        settings = Settings()
        refuse_to_start_without_a_key(settings)
        refuse_to_start_with_an_unpriced_model(settings)
        return build_backend(settings).app
    except (NoSpendingAllowedError, OneServiceOnlyError) as refused:
        # The sentence alone, and the start stops with an error code: no traceback.
        raise SystemExit(str(refused)) from None


def say_the_commit() -> None:
    """The first line of the log, also of a start that is then refused: which commit this is. The image holds
    it (`make image`). Only in the log: `/health` answers anyone on the internet (MAR-78)."""
    logger.info('marcel-agent starts, commit %s', os.environ.get('MARCEL_COMMIT') or 'not known')


def refuse_to_start_without_a_key(settings: Settings) -> None:
    """Stops at the start, in one sentence, when a model Marcel is set to use cannot be made: most often
    its provider's key is missing, and otherwise every message would fail later. The model library reads
    the key itself (SETTINGS-1) and knows which one each provider needs (MODEL-1)."""
    for setting, model in _models(settings):
        try:
            infer_model(model)
        # A provider's own library may refuse in its own words and type: OpenAI's refuses an empty key.
        except Exception as error:
            raise RuntimeError(_why_not(setting, model, str(error))) from None


def _why_not(setting: str, model: str, error: str) -> str:
    key = _KEY_NAMED.search(error)
    if key is not None:
        return (
            f'{key[1]} is empty, and {setting} ({model!r}) needs it. On the home server put it in .env.local '
            'beside docker-compose.yml; elsewhere export it in your shell. Then start Marcel again.'
        )
    return f'{setting} is {model!r}, which the model library cannot use: {error}. Fix that, then start Marcel again.'


# The libraries name the missing setting between backticks: "Set the `OPENAI_API_KEY` environment variable".
_KEY_NAMED = re.compile(r'`([A-Z][A-Z0-9_]*)`')


def _models(settings: Settings) -> list[tuple[str, str]]:
    """The models Marcel is set to use, by the setting that names them. `test` is the library's stand-in."""
    return [
        (setting, model)
        for setting, model in (
            ('MARCEL_MODEL', settings.model),
            ('MARCEL_FALLBACK_MODEL', settings.fallback_model),
            ('MARCEL_SIDE_CHAT_MODEL', settings.side_chat_model),
            ('MARCEL_JOB_MODEL', settings.job_model),
            ('MARCEL_HELPER_MODEL', settings.helper_model),
        )
        if model not in ('', 'test')
    ]


def refuse_to_start_with_an_unpriced_model(settings: Settings) -> None:
    """Stops at the start, in one sentence, when a model Marcel is set to use has no price in the model
    library's price list: the daily limits would count its replies as free (BE-16). The library's
    stand-in, `test`, costs nothing."""
    for setting, model in _models(settings):
        if not _priced(model):
            raise RuntimeError(
                f'{setting} is {model!r}, a model the price list does not know, so the daily limits would '
                'count it as free. Choose a model it knows, or update marcel-agent. Then start Marcel again.'
            )


def _priced(model: str) -> bool:
    """Whether the daily limits can price a reply of `model`, asked the way they ask."""
    provider, name = parse_model_id(model)
    try:
        ModelResponse(parts=[], model_name=name, provider_name=provider).cost()
    except LookupError:
        return False
    return True


class _ToStandardError(logging.Handler):
    """Writes each line to the standard error of the moment, the way Python's own last-resort
    handler does."""

    def emit(self, record: logging.LogRecord) -> None:
        sys.stderr.write(self.format(record) + '\n')


def show_marcels_log() -> None:
    """Writes marcel_agent's own lines, from INFO up, with their level and source. Uvicorn sets up only
    its own loggers; without this, Python prints warnings only and the usage lines are lost."""
    marcels = logging.getLogger('marcel_agent')
    marcels.setLevel(logging.INFO)
    if not any(isinstance(handler, _ToStandardError) for handler in marcels.handlers):
        handler = _ToStandardError()
        handler.setFormatter(logging.Formatter('%(levelname)s %(name)s: %(message)s'))
        marcels.addHandler(handler)


def build_backend(settings: Settings | None = None) -> Backend:
    """The backend as the server starts it, with the family's connection service at the configured address.
    `settings`: left out, read from the environment, as the server does."""
    settings = settings or Settings()
    service = settings.connection_service()
    # Signs with the key assemble() makes at the start, in the same folder.
    proofs = Proofs.in_folder(settings.data_dir)
    kept = settings.data_dir / CONNECTIONS_KEPT
    kit = KitService(service.url, service=service.service, proofs=proofs, kept=kept)
    return assemble(settings, services=[kit])


APPLE_PUSH_KEY = 'apple-push-key.p8'


def apple_push(settings: Settings) -> ApplePush | None:
    """Apple's push service, when the family's key (`apple-push-key.p8` in the data folder) and its two
    ids are there. Without them, no phone is told anything (PUSH-1)."""
    key = settings.data_dir / APPLE_PUSH_KEY
    if not (key.exists() and settings.push_key_id and settings.push_team_id):
        return None
    return ApplePush(
        key_pem=key.read_text(),
        key_id=settings.push_key_id,
        team_id=settings.push_team_id,
        topic=settings.push_topic,
        # Apple's push service speaks HTTP/2 only.
        client=httpx2.AsyncClient(http2=True),
    )


def assemble(
    settings: Settings,
    *,
    toolsets: Sequence[AbstractToolset[MemberDeps]] = (),
    services: Sequence[KitService] = (),
    side_chat_model: Model | str | None = None,
) -> Backend:
    """Everything kept on disk lives in the data folder: the family, conversations, memory, and the
    key marcel-agent signs its proofs to connection services with.

    `services`: the family's connection service, built with the kit, or none. Its tools are read at the start.
    `side_chat_model`: the model side chats are answered by, given as an object; left out, the one in settings."""
    data = settings.data_dir
    family_file = data / 'family.json'
    if not family_file.exists():
        # Started on the wrong folder, a backend would otherwise look like a family with nobody in it.
        raise FileNotFoundError(
            f'{family_file} is missing. Add the first family member: python -m marcel_agent.members add "<name>"'
        )
    family = FamilyFile(family_file)
    # Read once now, so that a family file that cannot be read stops the start. Otherwise the
    # backend would report itself healthy and then fail every member's request.
    family.members()
    # The key is made now if there is none yet, and a key that cannot be read stops the start.
    proofs = Proofs.in_folder(data)
    proofs.public_keys()
    # Memory's files go here; the library will not make the folder itself.
    (data / MEMBERS).mkdir(mode=0o700, exist_ok=True)
    clear_staged(data / MEMBERS)
    copy_old_notes(data)
    # Before anything reads a conversation: from the database all members shared into each one's own (DATA-2).
    split_shared_conversations(data)
    jobs = Jobs(data / MEMBERS, settings.timezone)
    conversations = MemberConversations(data / MEMBERS, two_copies=writes_its_own(settings.model))
    spending = SqliteSpendStore(data / 'spending.sqlite')
    agent = build_agent(
        settings,
        memory_store=memory_store(data / MEMBERS),
        toolsets=toolsets,
        connections=[
            *(service.capability() for service in services),
            # Marcel offers one of the member's connections with a card (MAR-8), only where there is a service.
            *([OfferConnections(services)] if services else []),
            # A goal for a helper with one connection's steps, such as the browser's (MAR-278).
            # Without a service it offers nothing.
            HelpWithTasks(services, settings, spending),
        ],
        kept=Kept(jobs=jobs, conversations=conversations, spending=spending),
    )
    apple = apple_push(settings)
    push = Push(PushAddresses(data / 'push.json'), apple)
    # Marcel in the Dynamic Island and on the lock screen (MAR-372), through the same key.
    island = Island(IslandTokens(data / ISLAND_TOKENS), apple)
    backups = BackupWatch(
        backups=settings.backup_dir,
        told=data / BACKUPS_TOLD,
        family=family,
        push=push,
        timezone=ZoneInfo(settings.timezone),
    )
    app = create_app(
        answering=Answering(
            agent,
            settings.max_seconds_per_turn,
            side_chat_model=settings.side_chat_model if side_chat_model is None else side_chat_model,
            job_model=settings.job_model,
            jobs=jobs,
            backups=backups,
            tasks_told=data / TASKS_TOLD,
            get_the_app=settings.get_the_app,
            island=island,
        ),
        family=family,
        proofs=proofs,
        conversations=conversations,
        services=services,
        push=push,
    )
    return Backend(app=app, agent=agent, services=tuple(services), push=push, island=island)


CONNECTIONS_KEPT = 'connections-kept.json'
"""The connection service's groups and tools as last read, for a start while it is out of reach (MAR-171)."""


ISLAND_TOKENS = 'island.json'
"""Where each phone's Live Activity is reached (MAR-372)."""

BACKUPS_TOLD = 'backups-told.json'
"""Which backups the owner was last told had stopped (OPS-8), so a restart does not tell them again."""

TASKS_TOLD = 'tasks-told.json'
"""What the owner was last told of the connection services' background tasks (KIT-13b), and what still has to be."""

OLD_NOTES = 'memory.sqlite'
"""Where memory was kept before MEM-1."""

COPIED = 'memory.sqlite.copied'
"""Its name once its notes are copied. Kept, so nothing is lost; on the board to be removed."""


def copy_old_notes(data: Path) -> None:
    """Copies each member's notes from the database memory used before MEM-1 into their own folder,
    as members/<id>/memory/<note>, once: the database is then renamed, so a note forgotten later
    does not come back at the next start. A note already there as a file is left alone.

    Only the note and its text are carried over. The table's other columns (a version, the last
    operation, who wrote it) were the old store's own bookkeeping."""
    database = data / OLD_NOTES
    if not database.exists():
        return
    with closing(sqlite3.connect(database)) as db:
        # SQL reads names in any letter case, so no test can tell this line from one in lower case (MEM-1).
        notes = db.execute('SELECT path, content FROM memory_files ORDER BY path').fetchall()  # pragma: no mutate
    skipped = 0
    for path, content in notes:
        member, _, note = str(path).partition('/main/')
        if not note or '/' in member or '..' in Path(note).parts or Path(note).is_absolute():
            skipped += 1
            continue
        target = data / MEMBERS / member / MEMORY / note
        if target.exists():
            continue
        # Closed to everyone but the service user, like the rest of the member's folder.
        for folder in reversed(target.relative_to(data / MEMBERS).parents[:-1]):
            (data / MEMBERS / folder).mkdir(mode=0o700, exist_ok=True)
        write_whole(target, str(content).encode())
    if skipped:
        logger.warning("%d notes in the old memory database belong to no member's folder and were not copied", skipped)
    database.rename(data / COPIED)
