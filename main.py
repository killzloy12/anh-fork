#!/usr/bin/env python3
import asyncio
import logging
import os
from datetime import datetime
from dataclasses import dataclass
from typing import List, Optional
from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

from app.services.trigger_memory_service import TriggerMemoryService

load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

@dataclass
class BotConfig:
    bot_token: str
    admin_ids: List[int]

    def __post_init__(self):
        if not self.bot_token:
            raise ValueError("❌ BOT_TOKEN обязателен")

class EnhancedTelegramBot:
    def __init__(self):
        self.config = self._load_config()
        self.bot = Bot(token=self.config.bot_token)
        self.dp = Dispatcher(storage=MemoryStorage())
        self.stats = {'messages': 0, 'users': set(), 'start_time': datetime.now()}
        self.trigger_memory = TriggerMemoryService()
        self.bot_id: Optional[int] = None
        self.bot_username: Optional[str] = None
        self._register_handlers()
        logger.info("🚀 Enhanced Telegram Bot v3.0 готов к работе")

    def _load_config(self):
        bot_token = os.getenv('BOT_TOKEN')
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        try:
            admin_ids = [int(x.strip()) for x in admin_ids_str.split(',') if x.strip()]
        except ValueError:
            admin_ids = []
        return BotConfig(bot_token=bot_token, admin_ids=admin_ids)

    def _register_handlers(self):
        self.dp.message(CommandStart())(self._handle_start)
        self.dp.message(Command('help'))(self._handle_help)
        self.dp.message(Command('about'))(self._handle_about)
        self.dp.message(Command('stats'))(self._handle_stats)
        self.dp.message(Command('ping'))(self._handle_ping)
        self.dp.message(Command('wake_add'))(self._handle_wake_add)
        self.dp.message(Command('wake_remove'))(self._handle_wake_remove)
        self.dp.message(Command('wake_list'))(self._handle_wake_list)
        self.dp.message(Command('trigger_add'))(self._handle_trigger_add)
        self.dp.message(Command('trigger_remove'))(self._handle_trigger_remove)
        self.dp.message(Command('trigger_list'))(self._handle_trigger_list)
        self.dp.message(Command('memory'))(self._handle_memory_summary)
        self.dp.message()(self._handle_all_messages)

    async def _handle_start(self, message: Message):
        user = message.from_user
        self.stats['users'].add(user.id)
        welcome = f"""🚀 <b>Добро пожаловать, {user.first_name}!</b>

🤖 <b>Enhanced Telegram Bot v3.0 - Production Ready</b>

📋 <b>Команды:</b>
• /help - Справка
• /about - О боте  
• /stats - Статистика
• /ping - Проверить отклик

💡 <i>Полностью рабочий бот готов к использованию!</i>"""
        await message.answer(welcome, parse_mode="HTML")
        logger.info(f"Новый пользователь: {user.first_name} [{user.id}]")

    async def _handle_help(self, message: Message):
        help_text = """📚 <b>Справка Enhanced Bot v3.0</b>

🎯 <b>Команды:</b>
• /start - Приветствие
• /help - Эта справка
• /about - Информация о боте
• /stats - Статистика использования
• /ping - Проверить отклик

🔥 <b>Особенности:</b>
• Production-ready архитектура
• Comprehensive logging
• Error handling
• Statistics tracking

📖 github.com/killzloy12/anh-fork"""
        await message.answer(help_text, parse_mode="HTML")

    async def _handle_about(self, message: Message):
        uptime = datetime.now() - self.stats['start_time']
        about_text = f"""🚀 <b>Enhanced Telegram Bot v3.0</b>

📊 <b>Статистика:</b>
• Сообщений: {self.stats['messages']:,}
• Пользователей: {len(self.stats['users']):,}
• Время работы: {uptime.days}д {uptime.seconds//3600}ч

👨‍💻 <b>Разработчик:</b> @killzloy12
🔗 <b>GitHub:</b> github.com/killzloy12/anh-fork
📊 <b>Версия:</b> 3.0.0

⭐ Поставьте звезду на GitHub!"""
        await message.answer(about_text, parse_mode="HTML")

    async def _handle_stats(self, message: Message):
        uptime = datetime.now() - self.stats['start_time']
        stats_text = f"""📊 <b>Статистика бота</b>

💬 Сообщений обработано: {self.stats['messages']:,}
👥 Уникальных пользователей: {len(self.stats['users']):,}
⏱️ Время работы: {uptime.days}д {uptime.seconds//3600}ч
🔥 Статус: Онлайн

👤 Ваш ID: <code>{message.from_user.id}</code>"""
        await message.answer(stats_text, parse_mode="HTML")

    async def _handle_ping(self, message: Message):
        start = datetime.now()
        sent = await message.answer("🏓 Понг!")
        latency = (datetime.now() - start).total_seconds() * 1000
        await sent.edit_text(f"🏓 Понг! Задержка: {latency:.1f}ms\n✅ Бот работает исправно")

    async def _handle_all_messages(self, message: Message):
        self.stats['messages'] += 1
        self.stats['users'].add(message.from_user.id)
        if not message.text:
            return

        if message.from_user and self.bot_id and message.from_user.id == self.bot_id:
            return

        await self.trigger_memory.record_message(
            message.chat.id,
            message.from_user.id,
            'user',
            message.text,
        )

        # 1. Проверяем пользовательские триггеры
        trigger_response = await self.trigger_memory.find_trigger_response(
            message.chat.id,
            message.text,
        )
        if trigger_response:
            reply = trigger_response.replace('{user}', message.from_user.first_name)
            await message.answer(reply)
            await self.trigger_memory.record_message(message.chat.id, self.bot_id or 0, 'bot', reply)
            return

        # 2. Проверяем слова-пробуждения и обращение к боту
        should_reply = False
        text_lower = message.text.lower()

        if await self.trigger_memory.has_wake_word(message.chat.id, text_lower):
            should_reply = True
        elif self.bot_username and f"@{self.bot_username.lower()}" in text_lower:
            should_reply = True
        elif message.reply_to_message and message.reply_to_message.from_user and self.bot_id:
            if message.reply_to_message.from_user.id == self.bot_id:
                should_reply = True
        elif text_lower.startswith('бот') or 'привет' in text_lower:
            should_reply = True

        if should_reply:
            reply = await self.trigger_memory.build_contextual_reply(
                message.chat.id,
                message.from_user.id,
                message.from_user.first_name,
                message.text,
            )
            await message.answer(reply)
            await self.trigger_memory.record_message(message.chat.id, self.bot_id or 0, 'bot', reply)

    async def start(self):
        try:
            os.makedirs('data/logs', exist_ok=True)
            await self.trigger_memory.initialize()
            bot_info = await self.bot.get_me()
            self.bot_id = bot_info.id
            self.bot_username = bot_info.username
            logger.info(f"✅ Подключен как @{bot_info.username}")
            await self.dp.start_polling(self.bot)
        except Exception as e:
            logger.error(f"Ошибка: {e}")
        finally:
            await self.trigger_memory.close()
            await self.bot.session.close()

    async def _ensure_admin(self, message: Message) -> bool:
        if message.chat.type in {'group', 'supergroup'}:
            try:
                member = await self.bot.get_chat_member(message.chat.id, message.from_user.id)
                return member.status in {'creator', 'administrator'}
            except Exception as err:
                logger.warning(f"Не удалось проверить права: {err}")
                return False
        return True

    async def _handle_wake_add(self, message: Message):
        if not await self._ensure_admin(message):
            await message.answer("❌ Только администраторы могут управлять словами-пробуждениями в группах")
            return

        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("ℹ️ Использование: /wake_add <слово или фраза>")
            return

        added = await self.trigger_memory.add_wake_word(message.chat.id, parts[1], message.from_user.id)
        if added:
            await message.answer(f"✅ Фраза «{parts[1].strip()}» добавлена в список призывов")
        else:
            await message.answer("⚠️ Не удалось добавить фразу. Возможно, она пустая или уже существует")

    async def _handle_wake_remove(self, message: Message):
        if not await self._ensure_admin(message):
            await message.answer("❌ Только администраторы могут управлять словами-пробуждениями в группах")
            return

        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("ℹ️ Использование: /wake_remove <слово или фраза>")
            return

        removed = await self.trigger_memory.remove_wake_word(message.chat.id, parts[1])
        if removed:
            await message.answer(f"🗑️ Фраза «{parts[1].strip()}» удалена")
        else:
            await message.answer("⚠️ Такая фраза не найдена")

    async def _handle_wake_list(self, message: Message):
        words = await self.trigger_memory.list_wake_words(message.chat.id)
        if not words:
            await message.answer("🛌 Слова-пробуждения ещё не настроены. Добавьте их через /wake_add")
            return

        formatted = "\n".join(f"• {word}" for word in words)
        await message.answer(f"🔔 Активные фразы-призовы:\n{formatted}")

    async def _handle_trigger_add(self, message: Message):
        if not await self._ensure_admin(message):
            await message.answer("❌ Только администраторы могут управлять триггерами в группах")
            return

        parts = message.text.split(maxsplit=1)
        if len(parts) < 2 or '|' not in parts[1]:
            await message.answer("ℹ️ Использование: /trigger_add ключевая фраза | ответ")
            return

        trigger_text, response = [segment.strip() for segment in parts[1].split('|', 1)]
        if not trigger_text or not response:
            await message.answer("⚠️ Укажите и фразу, и ответ")
            return

        success = await self.trigger_memory.add_trigger(
            message.chat.id,
            trigger_text,
            response,
            message.from_user.id,
        )

        if success:
            await message.answer(f"✅ Триггер для «{trigger_text}» сохранён")
        else:
            await message.answer("⚠️ Не удалось сохранить триггер")

    async def _handle_trigger_remove(self, message: Message):
        if not await self._ensure_admin(message):
            await message.answer("❌ Только администраторы могут управлять триггерами в группах")
            return

        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("ℹ️ Использование: /trigger_remove ключевая фраза")
            return

        success = await self.trigger_memory.remove_trigger(message.chat.id, parts[1])
        if success:
            await message.answer(f"🗑️ Триггер «{parts[1].strip()}» удалён")
        else:
            await message.answer("⚠️ Такой триггер не найден")

    async def _handle_trigger_list(self, message: Message):
        triggers = await self.trigger_memory.list_triggers(message.chat.id)
        if not triggers:
            await message.answer("📭 В этом чате пока нет пользовательских триггеров")
            return

        lines = ["📄 Активные триггеры:"]
        for trigger in triggers:
            lines.append(f"• {trigger.trigger_text} → {trigger.response_text} (использован {trigger.usage_count} раз)")
        await message.answer("\n".join(lines))

    async def _handle_memory_summary(self, message: Message):
        summary = await self.trigger_memory.context_summary(message.chat.id, message.from_user.id)
        if not summary:
            await message.answer("🧠 Пока что нет сохранённого контекста для вашего диалога")
            return

        await message.answer(f"🧠 Недавний контекст:\n{summary}")

if __name__ == '__main__':
    try:
        bot = EnhancedTelegramBot()
        asyncio.run(bot.start())
    except ValueError as e:
        logger.error(f"Ошибка конфигурации: {e}")
        print("💡 Добавьте BOT_TOKEN в .env файл")
    except KeyboardInterrupt:
        logger.info("👋 Бот остановлен")
