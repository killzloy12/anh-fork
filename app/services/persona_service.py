#!/usr/bin/env python3
"""Persistence helpers for managing chat personas."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import aiosqlite


@dataclass
class PersonaRecord:
    """Dataclass describing a stored persona."""

    chat_id: int
    persona_text: str
    created_by: int
    created_at: str
    updated_at: Optional[str]


class PersonaService:
    """Service that stores and retrieves personas per chat."""

    def __init__(self, db_path: str = "data/bot.db") -> None:
        self._db_path = db_path
        self._connection: Optional[aiosqlite.Connection] = None
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        if self._connection:
            return

        self._connection = await aiosqlite.connect(self._db_path)
        await self._connection.execute("PRAGMA foreign_keys=ON")
        await self._ensure_tables()

    async def close(self) -> None:
        if self._connection:
            await self._connection.close()
            self._connection = None

    async def set_persona(self, chat_id: int, persona_text: str, created_by: int) -> bool:
        persona = persona_text.strip()
        if not persona:
            return False

        await self._ensure_connection()
        now = datetime.utcnow().isoformat()
        async with self._lock:
            await self._connection.execute(
                """
                INSERT INTO personas(chat_id, persona_text, created_by, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    persona_text = excluded.persona_text,
                    created_by = excluded.created_by,
                    updated_at = excluded.updated_at
                """,
                (chat_id, persona, created_by, now, now),
            )
            await self._connection.commit()
        return True

    async def get_persona(self, chat_id: int) -> Optional[PersonaRecord]:
        await self._ensure_connection()
        query = """
            SELECT chat_id, persona_text, created_by, created_at, updated_at
            FROM personas
            WHERE chat_id = ?
        """
        cursor = await self._connection.execute(query, (chat_id,))
        row = await cursor.fetchone()
        if row is None:
            return None
        return PersonaRecord(*row)

    async def reset_persona(self, chat_id: int) -> bool:
        await self._ensure_connection()
        async with self._lock:
            cursor = await self._connection.execute(
                "DELETE FROM personas WHERE chat_id = ?",
                (chat_id,),
            )
            await self._connection.commit()
            return cursor.rowcount > 0

    async def describe_persona(self, chat_id: int) -> Optional[str]:
        persona = await self.get_persona(chat_id)
        if not persona:
            return None
        timestamp = persona.updated_at or persona.created_at
        return (
            f"🧬 Текущий персонаж:\n{persona.persona_text}\n\n"
            f"Назначен пользователем {persona.created_by} {timestamp} UTC"
        )

    async def _ensure_tables(self) -> None:
        assert self._connection is not None
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS personas (
                chat_id INTEGER PRIMARY KEY,
                persona_text TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT
            )
            """
        )
        await self._connection.commit()

    async def _ensure_connection(self) -> None:
        if self._connection is None:
            await self.initialize()


__all__ = ["PersonaService", "PersonaRecord"]
