"""Conversation memory: private history per person in each chat, and shared history per group.

Memory is saved to one JSON file at STORE_PATH with owner-only permissions.
"""

import asyncio
import json
import logging
import os
import threading
from collections import defaultdict
from pathlib import Path

from config import STORE_PATH

log = logging.getLogger("hannah")


def make_key(chat_id: int, user_id: int) -> str:
    """Private, per-person memory scoped to this chat."""
    return f"user:{chat_id}:{user_id}"


def make_group_key(chat_id: int) -> str:
    """Shared group memory contains only messages explicitly addressed to Hannah."""
    return f"group:{chat_id}"


class ConversationStore:
    """Holds the in-memory conversation data and writes it to disk."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, dict] = {}
        self.locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._save_lock = threading.RLock()
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(loaded, dict):
                    raise ValueError("Conversation store must contain a JSON object")
                self.data = loaded
            except (json.JSONDecodeError, ValueError):
                log.error("Invalid store file; keeping copy as .corrupt and starting fresh")
                corrupt_path = path.with_suffix(".corrupt")
                if corrupt_path.exists():
                    corrupt_path = path.with_name(f"{path.stem}.corrupt-{os.getpid()}{path.suffix}")
                path.rename(corrupt_path)

    def get(self, key: str) -> dict:
        return self.data.setdefault(
            key,
            {"name": None, "full_name": None, "history": [], "participants": {}},
        )

    def lock(self, key: str) -> asyncio.Lock:
        return self.locks[key]

    def save(self) -> None:
        """Write the store atomically. Call from a worker thread, not the event loop."""
        with self._save_lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            # Owner-only read/write so other users on the host cannot read chats.
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                tmp.replace(self.path)
            except Exception:
                tmp.unlink(missing_ok=True)
                raise


store = ConversationStore(STORE_PATH)
