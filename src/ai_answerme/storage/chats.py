"""The student's chats, one private file per chat.

``<directory>/<chat id>.jsonl``: the first line holds the chat's ID, title and time of last
change, and each further line holds one question with its answer. The list of chats therefore
needs only the first lines. ``data/chats/`` is gitignored: answers quote private notes.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger("ai_answerme.chats")

FORMAT_VERSION = 1
_ID = re.compile(r"[0-9a-f]{32}")


@dataclass
class Chat:
    title: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    updated: str = ""
    turns: list[dict] = field(default_factory=list)


class ChatStore:
    """Failures are logged and reported as False or None, so a full disk or a damaged file
    never stops an answer."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def _path(self, chat_id: str) -> Path:
        if not _ID.fullmatch(chat_id):  # never build a path from anything else
            raise ValueError("invalid chat ID")
        return self.directory / f"{chat_id}.jsonl"

    def list(self) -> list[Chat]:
        """All chats without their questions, most recently changed first."""
        chats = []
        for path in self.directory.glob("*.jsonl"):
            try:
                with path.open(encoding="utf-8") as f:
                    head = json.loads(f.readline())
                if head["id"] == path.stem and _ID.fullmatch(path.stem):
                    chats.append(Chat(str(head["title"]), head["id"], str(head["updated"])))
            except (OSError, ValueError, KeyError, TypeError):
                log.warning("skipped unreadable chat file %s", path.name)
        return sorted(chats, key=lambda c: c.updated, reverse=True)

    def load(self, chat_id: str) -> Chat | None:
        try:
            lines = self._path(chat_id).read_text(encoding="utf-8").split("\n")
            head, *turns = [json.loads(line) for line in lines if line]
            return Chat(head["title"], head["id"], head["updated"], turns)
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("could not read a chat", exc_info=True)
            return None

    def save(self, chat: Chat, touch: bool = True) -> bool:
        """Replace the file in one step. ``touch=False`` keeps the chat's place in the list."""
        if touch or not chat.updated:
            chat.updated = datetime.now(UTC).isoformat()
        head = asdict(chat)
        turns = head.pop("turns")
        rows = [{"version": FORMAT_VERSION, **head}, *turns]
        try:
            path = self._path(chat.id)
            self.directory.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
            part.write_text(text, encoding="utf-8", newline="")
            os.replace(part, path)
            return True
        except (OSError, ValueError, TypeError):
            log.warning("could not save a chat", exc_info=True)
            return False

    def delete(self, chat_id: str) -> bool:
        try:
            self._path(chat_id).unlink(missing_ok=True)
            return True
        except (OSError, ValueError):
            log.warning("could not delete a chat", exc_info=True)
            return False


class MemoryChatStore(ChatStore):
    """Chats kept until the app closes (``--no-chats``). Same behaviour, no files."""

    def __init__(self) -> None:
        super().__init__(Path())
        self._chats: dict[str, Chat] = {}

    def list(self) -> list[Chat]:
        heads = [Chat(c.title, c.id, c.updated) for c in self._chats.values()]
        return sorted(heads, key=lambda c: c.updated, reverse=True)

    def load(self, chat_id: str) -> Chat | None:
        return copy.deepcopy(self._chats.get(chat_id))

    def save(self, chat: Chat, touch: bool = True) -> bool:
        if touch or not chat.updated:
            chat.updated = datetime.now(UTC).isoformat()
        self._chats[chat.id] = copy.deepcopy(chat)
        return True

    def delete(self, chat_id: str) -> bool:
        self._chats.pop(chat_id, None)
        return True
