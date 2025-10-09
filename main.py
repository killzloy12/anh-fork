#!/usr/bin/env python3
import asyncio
import logging
import os
from datetime import datetime
from typing import Any, Dict, Optional
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

from app.services.crypto_service import CryptoService
from app.services.trigger_memory_service import TriggerMemoryService
from config import load_config

load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class EnhancedTelegramBot:
    def __init__(self):
        self.config = self._load_config()
        self.bot = Bot(token=self.config.bot.token)
        self.dp = Dispatcher(storage=MemoryStorage())
        self.stats = {'messages': 0, 'users': set(), 'start_time': datetime.now()}
        self.trigger_memory = TriggerMemoryService(db_path=self.config.database.path)
        self.crypto_service = CryptoService(self.config)
        self.bot_id: Optional[int] = None
        self.bot_username: Optional[str] = None
        self._alert_task: Optional[asyncio.Task] = None
        self._alert_interval_seconds = 60
        self._register_handlers()
        logger.info("🚀 Enhanced Telegram Bot v3.0 готов к работе")

    def _load_config(self):
        config = load_config()
        if not config.bot.token:
            raise ValueError("❌ BOT_TOKEN обязателен")
        return config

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
        self.dp.message(Command('crypto'))(self._handle_crypto_price)
        self.dp.message(Command('crypto_price'))(self._handle_crypto_price)
        self.dp.message(Command('crypto_trending'))(self._handle_crypto_trending)
        self.dp.message(Command('crypto_alert'))(self._handle_crypto_alert)
        self.dp.message(Command('crypto_alerts'))(self._handle_crypto_alerts)
        self.dp.message(Command('crypto_alert_remove'))(self._handle_crypto_alert_remove)
        self.dp.message(Command('portfolio_add'))(self._handle_portfolio_add)
        self.dp.message(Command('portfolio_remove'))(self._handle_portfolio_remove)
        self.dp.message(Command('portfolio'))(self._handle_portfolio_summary)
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
• /crypto &lt;монета&gt; - Актуальная цена
• /crypto_trending - Трендовые монеты
• /crypto_alert - Настройка алерта
• /portfolio - Портфель пользователя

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

    def _format_crypto_price(self, info: Dict[str, Any]) -> str:
        lines = [
            f"💹 <b>{info['coin_name']}</b> ({info['symbol']})",
            f"Цена: <b>{info['price']}</b> {info.get('trend_emoji', '')}",
            f"Изменение 24ч: {info.get('change_24h_formatted', 'N/A')}",
            f"Капитализация: {info.get('market_cap', 'N/A')} · Объём: {info.get('volume_24h', 'N/A')}",
            f"Ранг: #{info.get('market_cap_rank', '—')} · Обновлено: {info.get('last_updated', 'недавно')}",
        ]

        analysis = info.get('price_analysis')
        if analysis:
            lines.append(f"\nАналитика: {analysis}")

        insights = info.get('personal_insights') or []
        if insights:
            lines.append("\nСоветы:")
            for tip in insights:
                lines.append(f"• {tip}")

        return "\n".join(lines)

    def _is_direction(self, value: str) -> bool:
        normalized = value.lower()
        return normalized in {'>', '<', '>=', '<=', 'above', 'below', 'выше', 'ниже', 'up', 'down', 'rise'}

    def _format_currency(self, value: Optional[float]) -> str:
        if value is None:
            return '—'
        if value >= 1000:
            return f"${value:,.2f}"
        if value >= 1:
            return f"${value:,.2f}"
        if value >= 0.01:
            return f"${value:.4f}"
        return f"${value:.6f}"

    async def _ensure_crypto_enabled(self, message: Message) -> bool:
        if self.config.crypto.enabled:
            return True
        await message.answer("₿ Криптовалютные функции сейчас отключены администратором")
        return False

    async def _price_alert_worker(self):
        try:
            while True:
                try:
                    if not self.config.crypto.enabled:
                        await asyncio.sleep(self._alert_interval_seconds)
                        continue

                    alerts = await self.crypto_service.check_price_alerts()
                    for alert in alerts:
                        direction_label = 'выше' if alert['direction'] == 'above' else 'ниже'
                        message_text = (
                            f"🔔 <b>Алерт по {alert['coin_symbol']}</b>\n"
                            f"Текущая цена: {self._format_currency(alert['current_price'])}\n"
                            f"Цель: {direction_label} {self._format_currency(alert['target_price'])}"
                        )
                        try:
                            await self.bot.send_message(alert['chat_id'], message_text, parse_mode="HTML")
                        except Exception as send_error:
                            logger.error(f"Не удалось отправить алерт: {send_error}")
                except Exception as err:
                    logger.error(f"❌ Ошибка фонового мониторинга алертов: {err}")

                await asyncio.sleep(self._alert_interval_seconds)
        except asyncio.CancelledError:
            logger.info("⏹️ Мониторинг алертов остановлен")
            raise

    async def start(self):
        try:
            os.makedirs('data/logs', exist_ok=True)
            await self.trigger_memory.initialize()
            if self.config.crypto.enabled:
                await self.crypto_service.initialize()
            bot_info = await self.bot.get_me()
            self.bot_id = bot_info.id
            self.bot_username = bot_info.username
            logger.info(f"✅ Подключен как @{bot_info.username}")
            if self.config.crypto.enabled:
                self._alert_task = asyncio.create_task(self._price_alert_worker())
            await self.dp.start_polling(self.bot)
        except Exception as e:
            logger.error(f"Ошибка: {e}")
        finally:
            if self._alert_task:
                self._alert_task.cancel()
                with suppress(asyncio.CancelledError):
                    await self._alert_task
            await self.crypto_service.close()
            await self.trigger_memory.close()
            await self.bot.session.close()

    async def _ensure_admin(self, message: Message) -> bool:
        if message.from_user and message.from_user.id in self.config.bot.admin_ids:
            return True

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

    async def _handle_crypto_price(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("ℹ️ Использование: /crypto &lt;монета&gt; (например, /crypto btc)")
            return

        query = parts[1].strip()
        info = await self.crypto_service.get_crypto_price(query, message.from_user.id)
        if info.get('error'):
            await message.answer(f"❌ {info.get('message', 'Не удалось получить данные.')}")
            return

        await message.answer(self._format_crypto_price(info), parse_mode="HTML")

    async def _handle_crypto_trending(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        info = await self.crypto_service.get_trending_crypto(limit=self.config.crypto.trending_limit)
        if info.get('error'):
            await message.answer(f"❌ {info.get('message', 'Не удалось получить тренды.')}")
            return

        if not info.get('trending_coins'):
            await message.answer("📭 Нет данных о трендовых монетах прямо сейчас")
            return

        lines = ["🔥 <b>Трендовые криптовалюты</b>"]
        for coin in info['trending_coins']:
            lines.append(
                f"• <b>{coin['name']}</b> ({coin['symbol']}) — {coin['price']} ({coin['change_24h']})"
                f"\n  Ранг: #{coin['market_cap_rank']} · Капитализация: {coin['market_cap']}"
            )

        lines.append(f"\nОбновлено: {info.get('update_time', 'только что')} · Источник: {info.get('source', 'CoinGecko')}")
        await message.answer("\n".join(lines), parse_mode="HTML")

    async def _handle_crypto_alert(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        args = message.text.split()[1:]
        if len(args) < 2:
            await message.answer(
                "ℹ️ Использование: /crypto_alert &lt;монета&gt; &lt;направление&gt; &lt;цена&gt;\n"
                "Пример: /crypto_alert btc выше 50000 или /crypto_alert eth &lt; 2500"
            )
            return

        coin = args[0]
        direction: Optional[str] = None
        price_part: Optional[str] = None

        if len(args) == 2:
            direction = 'above'
            price_part = args[1]
        else:
            second, third = args[1], args[2]
            if self._is_direction(second):
                direction = second
                price_part = third
            else:
                direction = third
                price_part = second

        try:
            target_price = float(price_part.replace(',', '.')) if price_part else 0
        except (TypeError, ValueError):
            await message.answer("❌ Некорректная цена для алерта")
            return

        if not direction:
            await message.answer("❌ Укажите направление: выше или ниже целевой цены")
            return

        result = await self.crypto_service.create_price_alert(
            message.from_user.id,
            message.chat.id,
            coin,
            target_price,
            direction,
        )

        if result.get('error'):
            await message.answer(f"❌ {result.get('message', 'Не удалось сохранить алерт')}")
            return

        direction_label = 'выше' if result['direction'] == 'above' else 'ниже'
        await message.answer(
            f"🔔 Алерт сохранён: {result['coin_symbol']} {direction_label} {self._format_currency(result['target_price'])}"
        )

    async def _handle_crypto_alerts(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        alerts = await self.crypto_service.list_price_alerts(message.from_user.id, message.chat.id)
        if not alerts:
            await message.answer("🔔 Активных алертов нет")
            return

        lines = ["🔔 <b>Ваши алерты</b>"]
        for alert in alerts:
            direction_label = 'выше' if alert['direction'] == 'above' else 'ниже'
            created = alert.get('created_at', '')
            lines.append(
                f"#{alert['id']}: {alert['coin_symbol']} {direction_label} {self._format_currency(alert['target_price'])}"
                f" (создан {created})"
            )

        await message.answer("\n".join(lines), parse_mode="HTML")

    async def _handle_crypto_alert_remove(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        parts = message.text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip().isdigit():
            await message.answer("ℹ️ Использование: /crypto_alert_remove &lt;ID алерта&gt;")
            return

        alert_id = int(parts[1].strip())
        removed = await self.crypto_service.remove_price_alert(alert_id, message.from_user.id)
        if removed:
            await message.answer(f"🗑️ Алерт #{alert_id} удалён")
        else:
            await message.answer("⚠️ Алерт не найден или уже был удалён")

    async def _handle_portfolio_add(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        args = message.text.split()[1:]
        if len(args) < 2:
            await message.answer(
                "ℹ️ Использование: /portfolio_add &lt;монета&gt; &lt;количество&gt; [средняя_цена]\n"
                "Пример: /portfolio_add btc 0.25 42000"
            )
            return

        coin = args[0]
        try:
            amount = float(args[1].replace(',', '.'))
        except ValueError:
            await message.answer("❌ Некорректное количество")
            return

        buy_price = None
        if len(args) >= 3:
            try:
                buy_price = float(args[2].replace(',', '.'))
            except ValueError:
                await message.answer("❌ Некорректная цена покупки")
                return

        result = await self.crypto_service.add_to_portfolio(
            message.from_user.id,
            coin,
            amount,
            buy_price,
        )

        if result.get('error'):
            await message.answer(f"❌ {result.get('message', 'Не удалось обновить портфель')}")
            return

        await message.answer(
            f"💼 Добавлено {amount:g} {result['coin_symbol']} в портфель"
        )

    async def _handle_portfolio_remove(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        args = message.text.split()[1:]
        if not args:
            await message.answer("ℹ️ Использование: /portfolio_remove &lt;монета&gt; [количество]")
            return

        coin = args[0]
        amount = None
        if len(args) >= 2:
            try:
                amount = float(args[1].replace(',', '.'))
            except ValueError:
                await message.answer("❌ Некорректное количество для удаления")
                return

        result = await self.crypto_service.remove_from_portfolio(message.from_user.id, coin, amount)
        if result.get('error'):
            await message.answer(f"❌ {result.get('message', 'Не удалось обновить портфель')}")
            return

        await message.answer(
            f"🗑️ Удалено {result['removed']:g} {result['coin_symbol']} из портфеля"
        )

    async def _handle_portfolio_summary(self, message: Message):
        if not await self._ensure_crypto_enabled(message):
            return

        summary = await self.crypto_service.get_portfolio_summary(message.from_user.id)
        entries = summary.get('entries', [])
        if not entries:
            await message.answer("💼 Портфель пуст. Добавьте активы через /portfolio_add")
            return

        lines = ["💼 <b>Ваш крипто-портфель</b>"]
        for entry in entries:
            price = self._format_currency(entry['current_price'])
            value = self._format_currency(entry['value']) if entry['value'] is not None else '—'
            avg_price = self._format_currency(entry['avg_price']) if entry['avg_price'] is not None else '—'
            change = entry.get('change_24h')
            change_str = f" ({change:+.2f}%)" if isinstance(change, (int, float)) else ''
            lines.append(
                f"• <b>{entry['coin_symbol']}</b> — {entry['amount']:g} шт."
                f"\n  Текущая цена: {price}{change_str}"
                f"\n  Средняя цена: {avg_price} · Стоимость: {value}"
            )

        total_value = summary.get('total_value')
        lines.append(f"\nИтоговая стоимость: {self._format_currency(total_value)}")
        await message.answer("\n".join(lines), parse_mode="HTML")

if __name__ == '__main__':
    try:
        bot = EnhancedTelegramBot()
        asyncio.run(bot.start())
    except ValueError as e:
        logger.error(f"Ошибка конфигурации: {e}")
        print("💡 Добавьте BOT_TOKEN в .env файл")
    except KeyboardInterrupt:
        logger.info("👋 Бот остановлен")
