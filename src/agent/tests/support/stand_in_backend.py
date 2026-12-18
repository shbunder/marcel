"""A marcel-agent to try the iPhone app against on this laptop (APP-TEST-1).

The real backend with the tests' scripted stand-in model: free, and the same answer every time
("Heard 1. Last: <what you typed>"). A family of one, Tess, in a new empty folder, and no connection service.
It listens on 127.0.0.1 only, the one plain-http address the app accepts.

    cd src/agent && uv run python -m tests.support.stand_in_backend [--port 7466] [--folder <an empty folder>]

Prints the pairing link, then serves until stopped. It refuses a folder that already holds a family, so it never
runs on a real family's data.
"""

import argparse
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic_ai.models.function import FunctionModel

from marcel_agent.config import Settings
from marcel_agent.family import FamilyFile
from marcel_agent.main import assemble
from marcel_agent.members import pairing_link
from tests.support.app_driver import MAIN_MODEL, ScriptedModel

HOST = '127.0.0.1'
PORT = 7466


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
        model='test',
        side_chat_model='test',
        fallback_model='none',
        public_url=address,
    )
    backend = assemble(settings)
    model = ScriptedModel()
    backend.agent.model = FunctionModel(model.answer, stream_function=model.reply, model_name=MAIN_MODEL)
    return backend.app, pairing_link(address, code)


def main(argv: Sequence[str] | None = None, *, serve: Callable[..., object] = uvicorn.run) -> None:
    parser = argparse.ArgumentParser(prog='python -m tests.support.stand_in_backend')
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument('--folder', help='an empty folder for its data; a new one in the temporary folder if left out')
    args = parser.parse_args(argv)
    folder = Path(args.folder) if args.folder else Path(tempfile.mkdtemp(prefix='marcel-stand-in-'))
    app, link = start(folder, port=args.port)
    sys.stdout.write(f'Pair the app with: {link}\nIts data is in {folder}\n')
    sys.stdout.flush()
    serve(app, host=HOST, port=args.port)


if __name__ == '__main__':
    main()
