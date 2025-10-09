#!/usr/bin/env python3
"""Async helpers for generating AI powered replies."""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Dict, List, Optional, Sequence

import aiohttp


logger = logging.getLogger(__name__)


class AIService:
    """Thin client for OpenAI and Anthropic chat completions."""

    def __init__(self, config) -> None:
        self._config = config.ai
        self._session: Optional[aiohttp.ClientSession] = None
        self._lock = asyncio.Lock()
        self._daily_usage = 0
        self._user_usage: Dict[int, int] = {}
        self._usage_date = date.today()

    async def initialize(self) -> None:
        if self._session is None:
            timeout = aiohttp.ClientTimeout(total=30)
            self._session = aiohttp.ClientSession(timeout=timeout)

    async def close(self) -> None:
        if self._session:
            await self._session.close()
            self._session = None

    async def generate_reply(
        self,
        chat_id: int,
        user_id: int,
        user_message: str,
        persona: Optional[str],
        context: Sequence[Dict[str, str]],
    ) -> Optional[str]:
        has_openai = bool(self._config.openai_api_key)
        has_anthropic = bool(self._config.anthropic_api_key)
        if not (has_openai or has_anthropic):
            return None

        if not await self._within_limits(user_id):
            logger.warning("AI daily limit reached, fallback to contextual reply")
            return None

        await self.initialize()
        assert self._session is not None

        system_prompt = self._build_system_prompt(persona)
        messages = self._build_messages(system_prompt, context, user_message)

        if has_openai:
            response = await self._call_openai(messages)
        elif has_anthropic:
            response = await self._call_anthropic(system_prompt, context, user_message)
        else:
            response = None

        if response:
            await self._increment_usage(user_id)
            return response

        return None

    async def _within_limits(self, user_id: int) -> bool:
        async with self._lock:
            today = date.today()
            if today != self._usage_date:
                self._usage_date = today
                self._daily_usage = 0
                self._user_usage.clear()

            if self._daily_usage >= self._config.daily_limit:
                return False

            user_requests = self._user_usage.get(user_id, 0)
            if user_requests >= self._config.user_limit:
                return False

            return True

    async def _increment_usage(self, user_id: int) -> None:
        async with self._lock:
            self._daily_usage += 1
            self._user_usage[user_id] = self._user_usage.get(user_id, 0) + 1

    def _build_system_prompt(self, persona: Optional[str]) -> str:
        if persona:
            return (
                "Ты — продвинутый Telegram ассистент, говорящий на русском языке. "
                "Поддерживай стиль и характер, описанный ниже, и отвечай лаконично.\n\n"
                f"Описание персонажа: {persona}"
            )
        return (
            "Ты — дружелюбный Telegram ассистент. Отвечай по существу, учитывая "
            "предыдущий контекст беседы и помогая пользователю."
        )

    def _build_messages(
        self,
        system_prompt: str,
        context: Sequence[Dict[str, str]],
        user_message: str,
    ) -> List[Dict[str, str]]:
        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for item in context:
            if item.get("role") in {"user", "bot"}:
                role = "assistant" if item["role"] == "bot" else "user"
                messages.append({"role": role, "content": item.get("content", "")})
        messages.append({"role": "user", "content": user_message})
        return messages

    async def _call_openai(self, messages: Sequence[Dict[str, str]]) -> Optional[str]:
        assert self._session is not None
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": self._config.default_model,
            "temperature": self._config.temperature,
            "max_tokens": self._config.max_tokens,
            "messages": list(messages),
        }
        headers = {
            "Authorization": f"Bearer {self._config.openai_api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with self._session.post(url, json=payload, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    choices = data.get("choices") or []
                    if choices:
                        message = choices[0].get("message", {})
                        return message.get("content")
                else:
                    logger.error("OpenAI API error: %s", await resp.text())
        except Exception as error:  # noqa: BLE001
            logger.error("OpenAI request failed: %s", error)
        return None

    async def _call_anthropic(
        self,
        system_prompt: str,
        context: Sequence[Dict[str, str]],
        user_message: str,
    ) -> Optional[str]:
        assert self._session is not None
        url = "https://api.anthropic.com/v1/messages"
        messages: List[Dict[str, str]] = []
        for item in context:
            role = "assistant" if item.get("role") == "bot" else "user"
            messages.append({"role": role, "content": item.get("content", "")})
        messages.append({"role": "user", "content": user_message})
        payload = {
            "model": "claude-3-haiku-20240307",
            "max_tokens": self._config.max_tokens,
            "temperature": self._config.temperature,
            "system": system_prompt,
            "messages": messages,
        }
        headers = {
            "x-api-key": self._config.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        try:
            async with self._session.post(url, json=payload, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    content = data.get("content") or []
                    if content:
                        text_block = content[0]
                        if isinstance(text_block, dict):
                            return text_block.get("text")
                else:
                    logger.error("Anthropic API error: %s", await resp.text())
        except Exception as error:  # noqa: BLE001
            logger.error("Anthropic request failed: %s", error)
        return None


__all__ = ["AIService"]
