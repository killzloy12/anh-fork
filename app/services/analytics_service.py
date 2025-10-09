#!/usr/bin/env python3
"""Analytics and karma tracking helpers."""

from __future__ import annotations

import asyncio
import csv
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import aiosqlite


class AnalyticsService:
    """Tracks user activity, karma, and provides export utilities."""

    def __init__(self, db_path: str = "data/bot.db") -> None:
        self._db_path = db_path
        self._connection: Optional[aiosqlite.Connection] = None
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        if self._connection:
            return

        self._connection = await aiosqlite.connect(self._db_path)
        self._connection.row_factory = aiosqlite.Row
        await self._connection.execute("PRAGMA foreign_keys=ON")
        await self._create_tables()

    async def close(self) -> None:
        if self._connection:
            await self._connection.close()
            self._connection = None

    async def record_message(
        self,
        chat_id: int,
        chat_title: Optional[str],
        user_id: int,
        username: Optional[str],
        message_text: str,
    ) -> None:
        await self._ensure_connection()
        now = datetime.utcnow().isoformat()
        normalized_username = username or "Unknown"
        chat_name = chat_title or "Private Chat"
        karma_delta = self._calculate_karma_delta(message_text)

        async with self._lock:
            await self._connection.execute(
                """
                INSERT INTO message_logs(chat_id, user_id, username, message_text, created_at)
                VALUES(?, ?, ?, ?, ?)
                """,
                (chat_id, user_id, normalized_username, message_text, now),
            )

            await self._connection.execute(
                """
                INSERT OR IGNORE INTO chat_stats(
                    chat_id, title, total_messages, unique_users, first_message_at, last_message_at
                ) VALUES(?, ?, 0, 0, ?, ?)
                """,
                (chat_id, chat_name, now, now),
            )

            await self._connection.execute(
                "UPDATE chat_stats SET title = ?, total_messages = total_messages + 1, last_message_at = ? WHERE chat_id = ?",
                (chat_name, now, chat_id),
            )

            cursor = await self._connection.execute(
                "INSERT OR IGNORE INTO chat_user_stats(chat_id, user_id, total_messages, last_message_at) VALUES(?, ?, 0, ?)",
                (chat_id, user_id, now),
            )
            new_participant = cursor.rowcount > 0

            await self._connection.execute(
                "UPDATE chat_user_stats SET total_messages = total_messages + 1, last_message_at = ? WHERE chat_id = ? AND user_id = ?",
                (now, chat_id, user_id),
            )

            if new_participant:
                await self._connection.execute(
                    "UPDATE chat_stats SET unique_users = unique_users + 1 WHERE chat_id = ?",
                    (chat_id,),
                )

            await self._connection.execute(
                """
                INSERT INTO user_stats(user_id, username, total_messages, karma, first_message_at, last_message_at, last_chat_id)
                VALUES(?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    total_messages = user_stats.total_messages + 1,
                    karma = user_stats.karma + ?,
                    last_message_at = excluded.last_message_at,
                    last_chat_id = excluded.last_chat_id
                """,
                (
                    user_id,
                    normalized_username,
                    karma_delta,
                    now,
                    now,
                    chat_id,
                    karma_delta,
                ),
            )

            await self._connection.commit()

    async def get_user_karma(self, user_id: int) -> Optional[Dict[str, object]]:
        await self._ensure_connection()
        query = "SELECT username, karma, total_messages, last_message_at FROM user_stats WHERE user_id = ?"
        cursor = await self._connection.execute(query, (user_id,))
        row = await cursor.fetchone()
        if row is None:
            return None

        level = self._determine_level(row["karma"])
        rank = await self._determine_rank(user_id)
        return {
            "username": row["username"],
            "karma": row["karma"],
            "messages": row["total_messages"],
            "last_message_at": row["last_message_at"],
            "level": level,
            "rank": rank,
        }

    async def get_top_karma(self, limit: int = 10) -> List[Dict[str, object]]:
        await self._ensure_connection()
        query = """
            SELECT user_id, username, karma, total_messages
            FROM user_stats
            ORDER BY karma DESC, total_messages DESC
            LIMIT ?
        """
        cursor = await self._connection.execute(query, (limit,))
        rows = await cursor.fetchall()
        results: List[Dict[str, object]] = []
        for idx, row in enumerate(rows, start=1):
            level = self._determine_level(row["karma"])
            results.append(
                {
                    "position": idx,
                    "user_id": row["user_id"],
                    "username": row["username"],
                    "karma": row["karma"],
                    "messages": row["total_messages"],
                    "level": level,
                }
            )
        return results

    async def get_chat_stats(self, chat_id: int) -> Optional[Dict[str, object]]:
        await self._ensure_connection()
        cursor = await self._connection.execute(
            "SELECT title, total_messages, unique_users, first_message_at, last_message_at FROM chat_stats WHERE chat_id = ?",
            (chat_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        day_ago = (datetime.utcnow() - timedelta(days=1)).isoformat()
        cursor = await self._connection.execute(
            "SELECT COUNT(*) FROM message_logs WHERE chat_id = ? AND created_at >= ?",
            (chat_id, day_ago),
        )
        messages_24h = (await cursor.fetchone())[0]

        return {
            "title": row["title"],
            "total_messages": row["total_messages"],
            "unique_users": row["unique_users"],
            "first_message_at": row["first_message_at"],
            "last_message_at": row["last_message_at"],
            "messages_24h": messages_24h,
        }

    async def get_user_stats(self, user_id: int) -> Optional[Dict[str, object]]:
        await self._ensure_connection()
        cursor = await self._connection.execute(
            """
            SELECT user_id, username, total_messages, karma, first_message_at, last_message_at, last_chat_id
            FROM user_stats
            WHERE user_id = ?
            """,
            (user_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        level = self._determine_level(row["karma"])
        return {
            "user_id": row["user_id"],
            "username": row["username"],
            "total_messages": row["total_messages"],
            "karma": row["karma"],
            "first_message_at": row["first_message_at"],
            "last_message_at": row["last_message_at"],
            "last_chat_id": row["last_chat_id"],
            "level": level,
        }

    async def export_chat_statistics(self, chat_id: int, directory: Path = Path("data/exports")) -> Optional[Path]:
        await self._ensure_connection()
        directory.mkdir(parents=True, exist_ok=True)
        filename = directory / f"chat_{chat_id}_stats.csv"

        cursor = await self._connection.execute(
            """
            SELECT cus.user_id, us.username, cus.total_messages, us.karma
            FROM chat_user_stats AS cus
            LEFT JOIN user_stats AS us ON us.user_id = cus.user_id
            WHERE cus.chat_id = ?
            ORDER BY cus.total_messages DESC
            """,
            (chat_id,),
        )
        rows = await cursor.fetchall()
        if not rows:
            return None

        with filename.open("w", encoding="utf-8", newline="") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["user_id", "username", "messages", "karma"])
            for row in rows:
                writer.writerow([row["user_id"], row["username"], row["total_messages"], row["karma"]])

        return filename

    async def _ensure_connection(self) -> None:
        if self._connection is None:
            await self.initialize()

    async def _create_tables(self) -> None:
        assert self._connection is not None
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS message_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                message_text TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_stats (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                total_messages INTEGER NOT NULL DEFAULT 0,
                karma INTEGER NOT NULL DEFAULT 0,
                first_message_at TEXT,
                last_message_at TEXT,
                last_chat_id INTEGER
            )
            """
        )
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_stats (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                total_messages INTEGER NOT NULL DEFAULT 0,
                unique_users INTEGER NOT NULL DEFAULT 0,
                first_message_at TEXT,
                last_message_at TEXT
            )
            """
        )
        await self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_user_stats (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                total_messages INTEGER NOT NULL DEFAULT 0,
                last_message_at TEXT,
                PRIMARY KEY(chat_id, user_id)
            )
            """
        )
        await self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_message_logs_chat ON message_logs(chat_id, created_at)"
        )
        await self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_stats_karma ON user_stats(karma DESC)"
        )
        await self._connection.commit()

    async def _determine_rank(self, user_id: int) -> Optional[int]:
        cursor = await self._connection.execute(
            "SELECT user_id FROM user_stats ORDER BY karma DESC, total_messages DESC",
        )
        rows = await cursor.fetchall()
        for index, row in enumerate(rows, start=1):
            if row["user_id"] == user_id:
                return index
        return None

    def _determine_level(self, karma: int) -> Dict[str, object]:
        thresholds = [
            (0, "Новичок", "🌱"),
            (25, "Участник", "🧭"),
            (75, "Активист", "🔥"),
            (150, "Ветеран", "🛡️"),
            (300, "Легенда", "👑"),
        ]
        current = thresholds[0]
        for threshold in thresholds:
            if karma >= threshold[0]:
                current = threshold
            else:
                break
        return {"name": current[1], "emoji": current[2], "threshold": current[0]}

    def _calculate_karma_delta(self, message_text: str) -> int:
        base = 1
        length_bonus = 1 if len(message_text) > 120 else 0
        question_bonus = 1 if "?" in message_text else 0
        return base + length_bonus + question_bonus


__all__ = ["AnalyticsService"]
