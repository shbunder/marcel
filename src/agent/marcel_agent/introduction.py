"""The first win (MAR-6): the member's own assistant introduces itself when they finish "Create your Marcel".

Two lines in fixed words, written by the server with no model call: who it is with the two things to know about it
(ADR-025), then one useful thing to do (with nothing connected: a pointer to Connections). Written once, as the very
first message of an empty conversation; a conversation that has begun gets none.

It is kept as a part of its own in a request, not as a reply of the model: the model's conversation then still starts
with something said to it, and it reads the words as its own introduction. The app is shown it as Marcel's message.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.messages import DataCapabilityPart, ModelMessage, ModelRequest, ModelSource

from marcel_agent.conversations import MemberConversations


@dataclass(kw_only=True)
class IntroductionPart(
    DataCapabilityPart[str],
    namespace='marcel',
    name='introduction',
    tag='introduction',
    note=(
        'The accompanying {frame} is how you introduced yourself to this person, in fixed words, when they had just '
        'set you up. They saw it as your first message.'
    ),
):
    """The assistant's introduction, at the start of the member's conversation."""


def introduction_in(message: ModelMessage) -> IntroductionPart | None:
    """The introduction a stored message carries, if it is one."""
    return next((part for part in message.parts if isinstance(part, IntroductionPart)), None)


def words(name: str, connected: str | None) -> str:
    """The two lines, in the assistant's own name. `connected`: the name of a connection that is on, if there is one."""
    who = (
        f"Hi, I'm {name}, your own assistant. I remember what you tell me, and I ask before I change anything for you."
    )
    if connected is None:
        offer = (
            'One thing to start with: tap my picture at the top and open Connections, and I can help with whatever '
            'you connect there.'
        )
    else:
        offer = f'{connected} is connected already, so you can ask me about it right away.'
    return f'{who}\n{offer}'


async def introduce(conversations: MemberConversations, member_id: str, text: str) -> ConversationEntry | None:
    """Start the member's conversation with `text`. None when it has begun already: then nothing is written. The
    caller keeps the conversation busy meanwhile, so no turn starts in between."""
    store = conversations.for_the_model(member_id)
    # The member's conversation is stored under their id and their scope only, so the scope here cannot change what
    # is read: no test can tell. Kept as a second lock, as side chats do. MAR-6.
    kept = await store.load(member_id, scope=member_id)  # pragma: no mutate
    if kept is not None and kept.messages:
        return None
    part = IntroductionPart(content=text, source=ModelSource('introduction'))
    started = kept or Conversation(conversation_id=member_id)
    started.messages.append(ModelRequest(parts=[part], timestamp=datetime.now(UTC)))
    [entry] = await store.save(started, scope=member_id)
    return entry
