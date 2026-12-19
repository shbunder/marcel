"""A marcel-agent to try the iPhone app against on this laptop (APP-TEST-1).

The real backend with the tests' scripted stand-in model: free, and the same answer every time
("Heard 1. Last: <what you typed>"). A family of one, Tess, in a new empty folder, and no connection service.
That folder goes when the backend stops, unless you named one with --folder.
It listens on 127.0.0.1 only, the one plain-http address the app accepts.

    cd src/agent && uv run python -m tests.support.stand_in_backend [--port 7466] [--folder <an empty folder>]

    uv run python -m tests.support.stand_in_backend --folder <its folder> --add-note "The bins go out tonight."

The second adds a job's note to Tess's conversation, as when a job ran while the app was in the background (MAR-67).

Prints the pairing link, then serves until stopped. It refuses a folder that already holds a family, so it never
runs on a real family's data.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import ModelRequest, ModelSource
from pydantic_ai.models.function import FunctionModel

from marcel_agent.config import Settings
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile
from marcel_agent.files import MEMBERS
from marcel_agent.job_runs import JobNotePart
from marcel_agent.main import assemble
from marcel_agent.members import pairing_link
from marcel_agent.summaries import writes_its_own
from tests.support.app_driver import MAIN_MODEL, ScriptedModel
from tests.support.own_folder import own_folder

HOST = '127.0.0.1'
PORT = 7466
MODEL = 'test'


def start(folder: Path, *, port: int) -> tuple[FastAPI, str]:
    """The backend, with its data in `folder`, and the link that pairs the app with it as Tess."""
    family = folder / 'family.json'
    if family.exists():
        raise FileExistsError(f'{family} holds a family already. The stand-in backend starts in an empty folder.')
    address = f'http://{HOST}:{port}'
    code = FamilyFile(family).add(name='Tess', connections_token='no-connection-service')
    settings = Settings(
        data_dir=folder,
        backup_dir=folder / 'backups',
        # Each model named here, so that none named in the shell is used. Side chats, which the app does not have,
        # get the model library's own stand-in: it costs nothing, but it uses every tool, so it says nothing useful.
        model=MODEL,
        side_chat_model='test',
        fallback_model='none',
        public_url=address,
    )
    backend = assemble(settings)
    model = ScriptedModel()
    backend.agent.model = FunctionModel(model.answer, stream_function=model.reply, model_name=MAIN_MODEL)
    return backend.app, pairing_link(address, code)


async def add_note(folder: Path, text: str) -> None:
    """Adds a job's note to Tess's conversation, beside the backend that runs on `folder`."""
    [tess] = FamilyFile(folder / 'family.json').members()
    store = MemberConversations(folder / MEMBERS, two_copies=writes_its_own(MODEL)).for_the_model(tess.id)
    main_one = await store.load(tess.id, scope=tess.id) or Conversation(conversation_id=tess.id)
    note = JobNotePart(content=text, source=ModelSource('job'), instruction='Remind me of things')
    main_one.messages.append(ModelRequest(parts=[note], timestamp=datetime.now(UTC)))
    await store.save(main_one, scope=tess.id)


def main(argv: Sequence[str] | None = None, *, serve: Callable[..., object] = uvicorn.run) -> None:
    parser = argparse.ArgumentParser(prog='python -m tests.support.stand_in_backend')
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument(
        '--folder', help='an empty folder for its data; left out, a temporary one that goes when it stops'
    )
    parser.add_argument('--add-note', metavar='TEXT', help='add this note to the conversation in --folder, and stop')
    args = parser.parse_args(argv)
    if args.add_note is not None:
        if not args.folder:
            parser.error('--add-note needs --folder, the folder of the backend')
        asyncio.run(add_note(Path(args.folder), args.add_note))
        return
    with nullcontext(Path(args.folder)) if args.folder else own_folder('marcel-stand-in-') as folder:
        app, link = start(folder, port=args.port)
        sys.stdout.write(f'Pair the app with: {link}\nIts data is in {folder}\n')
        sys.stdout.flush()
        serve(app, host=HOST, port=args.port)


if __name__ == '__main__':
    main()
