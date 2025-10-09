#!/usr/bin/env python3
"""Services for managing wake words, custom triggers, and lightweight dialog memory."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Sequence

import aiosqlite


@dataclass
class TriggerRecord:
    """Dataclass describing a stored trigger."""

    trigger_text: str
    response_text: str
    usage_count: int


class TriggerMemoryService:
    """Persistence layer for wake words, keyword triggers, and dialog memory."""

    def __init__(self, db_path: str = "data/bot.db", memory_limit: int = 50) -> None:
        self._db_path = db_path
        self._connection: Optional[aiosqlite.Connection] = None
        self._lock = asyncio.Lock()
        self._memory_limit = memory_limit

    async def initialize(self) -> None:
        """Open the database connection and ensure required tables exist."""

        self._connection = await aiosqlite.connect(self._db_path)
        await self._connection.execute("PRAGMA foreign_keys=ON")
        await self._connection.execute("PRAGMA journal_mode=WAL")
        await self._create_tables()

    async def close(self) -> None:
        """Close the database connection if it is open."""

        if self._connection:
            await self._connection.close()
            self._connection = None

    async def add_wake_word(self, chat_id: int, word: str, added_by: int) -> bool:
        """Store a new wake word for the given chat."""

        cleaned = word.strip().lower()
        if not cleaned:
            return False

        async with self._lock:
            await self._connection.execute(
                """
                INSERT OR IGNORE INTO wake_words(chat_id, word, added_by, created_at)
                VALUES(?, ?, ?, ?)
                """,
                (chat_id, cleaned, added_by, datetime.utcnow().isoformat()),
            )
            await self._connection.commit()
        return True

    async def remove_wake_word(self, chat_id: int, word: str) -> bool:
        """Remove a wake word if it exists."""

        cleaned = word.strip().lower()
        async with self._lock:
            cursor = await self._connection.execute(
                "DELETE FROM wake_words WHERE chat_id = ? AND word = ?",
                (chat_id, cleaned),
            )
            await self._connection.commit()
            return cursor.rowcount > 0

    async def list_wake_words(self, chat_id: int) -> List[str]:
        """Return wake words configured for the chat."""

        query = "SELECT word FROM wake_words WHERE chat_id = ? ORDER BY word"
        cursor = await self._connection.execute(query, (chat_id,))
        rows = await cursor.fetchall()
        return [row[0] for row in rows]

    async def add_trigger(self, chat_id: int, trigger_text: str, response: str, created_by: int) -> bool:
        """Register a trigger that replies with *response* when *trigger_text* is detected."""

        trigger_cleaned = trigger_text.strip().lower()
        if not trigger_cleaned or not response.strip():
            return False

        async with self._lock:
            await self._connection.execute(
                """
                INSERT OR REPLACE INTO triggers(chat_id, trigger_text, response_text, created_by, created_at)
                VALUES(?, ?, ?, ?, ?)
                """,
                (chat_id, trigger_cleaned, response.strip(), created_by, datetime.utcnow().isoformat()),
            )
            await self._connection.commit()
        return True

    async def remove_trigger(self, chat_id: int, trigger_text: str) -> bool:
        """Remove a stored trigger."""

        trigger_cleaned = trigger_text.strip().lower()
        async with self._lock:
            cursor = await self._connection.execute(
                "DELETE FROM triggers WHERE chat_id = ? AND trigger_text = ?",
                (chat_id, trigger_cleaned),
            )
            await self._connection.commit()
            return cursor.rowcount > 0

    async def list_triggers(self, chat_id: int) -> List[TriggerRecord]:
        """Return triggers registered for the chat."""

        query = """
            SELECT trigger_text, response_text, usage_count
            FROM triggers
            WHERE chat_id = ?
            ORDER BY trigger_text
        """
        cursor = await self._connection.execute(query, (chat_id,))
        rows = await cursor.fetchall()
        return [TriggerRecord(*row) for row in rows]

    async def find_trigger_response(self, chat_id: int, text: str) -> Optional[str]:
        """Return a stored response if the text matches any trigger."""

        normalized = text.lower()
        triggers = await self._load_triggers_for_matching(chat_id)
        for trigger in triggers:
            if trigger.trigger_text in normalized:
                await self._increment_trigger_usage(chat_id, trigger.trigger_text)
                return trigger.response_text
        return None

    async def record_message(self, chat_id: int, user_id: int, role: str, content: str) -> None:
        """Persist a dialog message and keep the number of entries capped."""

        async with self._lock:
            await self._connection.execute(
                """
                INSERT INTO dialog_memory(chat_id, user_id, role, content, created_at)
                VALUES(?, ?, ?, ?, ?)
                """,
                (chat_id, user_id, role, content, datetime.utcnow().isoformat()),
            )
            await self._connection.execute(
                """
                DELETE FROM dialog_memory
                WHERE id IN (
                    SELECT id FROM dialog_memory
                    WHERE chat_id = ? AND user_id = ?
                    ORDER BY id DESC
                    OFFSET ?
                )
                """,
                (chat_id, user_id, self._memory_limit),
            )
            await self._connection.commit()

    async def recent_context(self, chat_id: int, user_id: int, limit: int = 6) -> List[Dict[str, str]]:
        """Return the last *limit* dialog messages for the user in the chat."""

        query = """
            SELECT role, content
            FROM dialog_memory
            WHERE chat_id = ? AND user_id = ?
            ORDER BY id DESC
            LIMIT ?
        """
        cursor = await self._connection.execute(query, (chat_id, user_id, limit))
        rows = await cursor.fetchall()
        return [{"role": row[0], "content": row[1]} for row in reversed(rows)]

    async def context_summary(self, chat_id: int, user_id: int, limit: int = 6) -> Optional[str]:
        """Build a short textual summary of recent conversation context."""

        context = await self.recent_context(chat_id, user_id, limit=limit)
        if not context:
            return None

        user_messages = [item["content"] for item in context if item["role"] == "user"]
        bot_messages = [item["content"] for item in context if item["role"] == "bot"]

        lines: List[str] = []
        if user_messages:
            lines.append("Последние сообщения пользователя:")
            for message in user_messages[-3:]:
                lines.append(f"• {message}")
        if bot_messages:
            lines.append("\nОтветы бота:")
            for message in bot_messages[-2:]:
                lines.append(f"• {message}")
        return "\n".join(lines)

    async def build_contextual_reply(
        self,
        chat_id: int,
        user_id: int,
        user_name: str,
        message_text: str,
        context: Optional[Sequence[Dict[str, str]]] = None,
    ) -> str:
        """Generate a lightweight contextual reply using stored dialog memory."""

        if context is None:
            context = await self.recent_context(chat_id, user_id, limit=8)
        previous_user_messages = [item["content"] for item in context if item["role"] == "user"]

        if previous_user_messages:
            last_reference = previous_user_messages[-1]
            if last_reference == message_text:
                reference_text = None
            else:
                reference_text = last_reference
        else:
            reference_text = None

        if reference_text:
            return (
                f"{user_name}, я помню, что недавно ты говорил: «{reference_text}». "
                "Расскажи, изменилось ли что-то или нужна помощь именно с этим?"
            )

        if "?" in message_text:
            return (
                f"{user_name}, интересный вопрос! Давай подумаем вместе. "
                "Если нужны подробности, расскажи немного больше контекста."
            )

        return (
            f"{user_name}, я на связи. Можешь уточнить, что именно нужно? "
            "Я постараюсь опереться на нашу предыдущую переписку."
        )

    async def has_wake_word(self, chat_id: int, text: str) -> bool:
        """Return True when the text contains a configured wake word."""

        normalized = text.lower()
        wake_words = await self.list_wake_words(chat_id)
        for word in wake_words:
            if word and word in normalized:
                return True
        return False

    async def _create_tables(self) -> None:
        """Create all required tables if they don't exist."""

        assert self._connection is not None
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS wake_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                word TEXT NOT NULL,
                added_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(chat_id, word)
            )
            """
        )
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS triggers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                trigger_text TEXT NOT NULL,
                response_text TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                usage_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE(chat_id, trigger_text)
            )
            """
        )
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS dialog_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        await self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_triggers_chat ON triggers(chat_id)"
        )
        await self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_memory_chat_user ON dialog_memory(chat_id, user_id, id)"
        )
        await self._connection.commit()

    async def _load_triggers_for_matching(self, chat_id: int) -> Sequence[TriggerRecord]:
        """Load triggers for a chat and return TriggerRecord objects."""

        query = """
            SELECT trigger_text, response_text, usage_count
            FROM triggers
            WHERE chat_id = ?
        """
        cursor = await self._connection.execute(query, (chat_id,))
        rows = await cursor.fetchall()
        return [TriggerRecord(*row) for row in rows]

    async def _increment_trigger_usage(self, chat_id: int, trigger_text: str) -> None:
        """Increase usage counter for the trigger."""

        async with self._lock:
            await self._connection.execute(
                """
                UPDATE triggers
                SET usage_count = usage_count + 1
                WHERE chat_id = ? AND trigger_text = ?
                """,
                (chat_id, trigger_text),
            )
            await self._connection.commit()

